/**
 * Zero-upload, in-browser deterministic preflight engine.
 *
 * Parses and checks three real Hardware Splicer input formats right inside the browser:
 *  1. HS board design JSON (`design.json`)
 *  2. KiCad S-expression netlist (`.net`) or schematic (`.kicad_sch`)
 *  3. SPICE control/power netlist (`.cir`, matching HS's circuit_acceptance sandbox rules)
 *
 * Every finding carries a concrete rule id, severity ("error" | "warning" | "info"),
 * plain-language fix, and a `learn` note explaining the underlying physical/electrical failure mode.
 */

const WORLD_MODEL_PREFIXES = [
  "RLY_", "CONTACTOR_", "CTR_", "PSU_", "PTC_", "FUSE_", "TSW_",
  "ESTOP_", "PB_", "BREAKER_", "MPCB_", "MOTOR_", "LAMP_", "FAN_", "DIODE_",
];
const WORLD_MODELS = new Set([
  "RLY_12VDC_10A", "RLY_24VDC_10A", "RLY_220VAC_10A",
  "CONTACTOR_12VDC_50A", "CONTACTOR_24VDC_50A", "CONTACTOR_220VAC_25A", "CONTACTOR_220VAC_40A",
  "CONTACTOR_24VDC_12A", "CONTACTOR_2P_24VDC_25A",
  "CTR_AC_2A",
  "PSU_12V_50A", "PSU_12V_30A", "PSU_24V_10A", "PSU_24V_5A", "PSU_12V_5A",
  "PTC_HOLD_2A5", "PTC_HOLD_3A", "FUSE_3A", "FUSE_50A",
  "TSW_NC_60C", "TSW_NC_70C", "TSW_NC_80C", "TSW_NC_85C", "TSW_NO_45C",
  "ESTOP_NC_10A", "PB_NO_10A",
  "BREAKER_2P_10A", "BREAKER_2P_16A", "BREAKER_2P_20A", "BREAKER_2P_25A",
  "BREAKER_2P_32A", "BREAKER_2P_40A", "BREAKER_2P_50A",
  "BREAKER_3P_32A", "BREAKER_3P_40A",
  "MPCB_3P_4A", "MPCB_3P_6A3", "MPCB_3P_10A", "MPCB_3P_16A",
  "MOTOR_DC12_2A", "LAMP_LED12", "FAN_DC12_1A", "FAN_DC24_0A5", "FAN_AC220_0A3", "DIODE_1N4007",
]);

const GND_RE = /^(?:\/)?(?:GND|AGND|DGND|PGND|VSS|0V|COM|PE)$/i;
const SUPPLY_RE = /(?:VCC|VDD|VBUS|VIN|VOUT|VBAT|VSYS|\+?\d+(?:V\d|\.\d+V|V))/i;
const I2C_RE = /(?:^|[/_-])(?:I2C\d*_?)?(?:SDA|SCL)(?:$|[/_-\d])/i;
const USBC_CC_RE = /(?:^|[/_-])(?:USB_?)?CC([12])(?:$|[/_-])/i;

function parseVoltageFromName(name) {
  const s = String(name || "").toUpperCase();
  if (GND_RE.test(s)) return 0;
  let m = s.match(/(?:^|[^0-9])(\d+)V(\d+)(?:$|[^0-9])/);
  if (m) return Number(`${m[1]}.${m[2]}`);
  m = s.match(/(?:^|[^0-9])(\d+(?:\.\d+)?)V(?:$|[^0-9])/);
  if (m) return Number(m[1]);
  if (/VBUS/.test(s)) return 5.0;
  return null;
}

function parseOhms(val) {
  const s = String(val || "").trim().toUpperCase().replace(/Ω|OHM[S]?/g, "");
  let m = s.match(/^(\d+(?:\.\d+)?)([RKM])$/);
  if (m) return Number(m[1]) * ({ R: 1, K: 1e3, M: 1e6 }[m[2]]);
  m = s.match(/^(\d+)([RKM])(\d+)$/);
  if (m) return Number(`${m[1]}.${m[3]}`) * ({ R: 1, K: 1e3, M: 1e6 }[m[2]]);
  m = s.match(/^(\d+(?:\.\d+)?)$/);
  return m ? Number(m[1]) : null;
}

/** Minimal S-expression parser for KiCad .net and .kicad_sch files. */
export function parseSexpr(text) {
  const tokens = [];
  let i = 0;
  const n = text.length;
  while (i < n) {
    const ch = text[i];
    if (ch <= " ") { i += 1; continue; }
    if (ch === "(" || ch === ")") { tokens.push(ch); i += 1; continue; }
    if (ch === '"') {
      let j = i + 1;
      let buf = "";
      while (j < n && text[j] !== '"') {
        if (text[j] === "\\" && j + 1 < n) { buf += text[j + 1]; j += 2; }
        else { buf += text[j]; j += 1; }
      }
      tokens.push(buf);
      i = j + 1;
      continue;
    }
    let j = i;
    while (j < n && text[j] > " " && text[j] !== "(" && text[j] !== ")") j += 1;
    tokens.push(text.slice(i, j));
    i = j;
  }
  let pos = 0;
  function read() {
    if (pos >= tokens.length) return null;
    const tok = tokens[pos++];
    if (tok !== "(") return tok;
    const list = [];
    while (pos < tokens.length && tokens[pos] !== ")") list.push(read());
    pos += 1; // consume ")"
    return list;
  }
  return read();
}

const kids = (node, tag) => (Array.isArray(node) ? node.filter((c) => Array.isArray(c) && c[0] === tag) : []);
const kid = (node, tag) => kids(node, tag)[0] ?? null;

function isResistor(ref, value = "", libId = "") {
  return /^R\d/i.test(ref) || /:R(?:_|$)/i.test(libId) || parseOhms(value) != null;
}

function checkNetTopology(componentsByRef, netsMap, findings) {
  // Build ref -> connected nets
  const refNets = new Map();
  for (const [netName, ends] of Object.entries(netsMap)) {
    for (const end of ends) {
      const ref = end.ref;
      if (!refNets.has(ref)) refNets.set(ref, new Set());
      refNets.get(ref).add(netName);
    }
  }

  // 1. Dangling single-pin signal nets
  for (const [netName, ends] of Object.entries(netsMap)) {
    if (ends.length === 1 && !GND_RE.test(netName) && !/^unconnected-/i.test(netName) && !/^NC/i.test(netName)) {
      const only = ends[0];
      if (/^(TP|H|MH|FID)\d/i.test(only.ref)) continue;
      findings.push({
        rule: "single_pin_net",
        severity: "warning",
        subject: `${netName} (${only.ref}.${only.pin})`,
        target: { kind: "net", net: netName, refs: [only.ref] },
        title: `Net ${netName} connects to only one pin (${only.ref}.${only.pin})`,
        detail: "A named signal or power net with a single endpoint usually indicates a typo in a net label or a missing return path.",
        fix: `Confirm whether ${only.ref}.${only.pin} should connect to another part or be explicitly marked unused.`,
        learn: "In schematic capture, a one-character label typo (like SDA vs SDA_1) passes basic syntax checks silently and leaves a trace floating on the manufactured board.",
      });
    }
  }

  // 2. USB-C CC1 / CC2 missing 5.1k Rd pull-down (on sink/device boards)
  const ccNets = Object.keys(netsMap).filter((n) => USBC_CC_RE.test(n));
  const hasUsbc = Object.values(componentsByRef).some((c) => /USB_?C/i.test(`${c.value} ${c.libId} ${c.footprint}`));
  const hasPdController = Object.values(componentsByRef).some((c) => /(CYPD|FUSB302|STUSB|TUSB320|TPS659|CH224)/i.test(`${c.value} ${c.libId}`));
  if (hasUsbc && !hasPdController) {
    for (const ccNet of ccNets) {
      const ends = netsMap[ccNet] || [];
      const hasRd = ends.some(({ ref }) => {
        const comp = componentsByRef[ref];
        if (!comp || !isResistor(ref, comp.value, comp.libId)) return false;
        const ohms = parseOhms(comp.value);
        const netsOfR = refNets.get(ref) || new Set();
        const toGnd = [...netsOfR].some((n) => GND_RE.test(n));
        return toGnd && ohms != null && ohms >= 4500 && ohms <= 5600;
      });
      if (!hasRd) {
        findings.push({
          rule: "usbc_missing_rd",
          severity: "error",
          subject: ccNet,
          target: { kind: "net", net: ccNet, refs: ends.map((e) => e.ref) },
          title: `USB-C ${ccNet} has no 5.1 kΩ Rd pull-down to GND`,
          detail: `Connected pins on ${ccNet}: ${ends.map((e) => `${e.ref}.${e.pin}`).join(", ") || "none"}. No ~5.1 kΩ resistor to GND was found.`,
          fix: `Add an independent 5.1 kΩ (1% or 5%) resistor from ${ccNet} to GND.`,
          learn: "A USB-C power source keeps VBUS at 0 V until it senses a 5.1 kΩ Rd pull-down on CC1 or CC2. Without Rd, the board works on USB-A-to-C cables but stays completely dead on USB-C-to-C chargers.",
        });
      }
    }
    // Check shared CC1 + CC2 single resistor trap
    if (ccNets.length === 2) {
      const rOn1 = new Set((netsMap[ccNets[0]] || []).map((e) => e.ref).filter((r) => /^R\d/i.test(r)));
      const shared = (netsMap[ccNets[1]] || []).map((e) => e.ref).filter((r) => rOn1.has(r));
      if (shared.length) {
        findings.push({
          rule: "usbc_shared_rd",
          severity: "error",
          subject: shared.join(", "),
          target: { kind: "part", ref: shared[0] },
          title: `USB-C CC1 and CC2 share one resistor (${shared.join(", ")})`,
          detail: "Tying CC1 and CC2 together through a single Rd resistor violates the USB-C spec and fails with e-marked cables.",
          fix: "Give CC1 and CC2 two separate 5.1 kΩ resistors to GND.",
          learn: "Active e-marked USB-C cables drive VCONN on the unused CC pin; shorting CC1 to CC2 loads VCONN and can prevent power negotiation.",
        });
      }
    }
  }

  // 3. I2C bus missing pull-up resistor to a supply rail
  for (const [netName, ends] of Object.entries(netsMap)) {
    if (!I2C_RE.test(netName) || ends.length < 2) continue;
    const hasPullup = ends.some(({ ref }) => {
      const comp = componentsByRef[ref];
      if (!comp || !isResistor(ref, comp.value, comp.libId)) return false;
      const netsOfR = refNets.get(ref) || new Set();
      return [...netsOfR].some((n) => n !== netName && !GND_RE.test(n) && (SUPPLY_RE.test(n) || (parseVoltageFromName(n) ?? 0) >= 1.2));
    });
    if (!hasPullup) {
      findings.push({
        rule: "i2c_missing_pullup",
        severity: "warning",
        subject: netName,
        target: { kind: "net", net: netName, refs: ends.map((e) => e.ref) },
        title: `I2C line ${netName} has no pull-up resistor to a supply rail`,
        detail: `No resistor linking ${netName} to a positive supply rail was found on this sheet/netlist.`,
        fix: `Add a pull-up resistor (typically 2.2 kΩ–10 kΩ) from ${netName} to the bus logic rail, unless an off-board module guarantees pull-ups.`,
        learn: "I2C drivers are open-drain: they can only pull the wire low. Without a pull-up resistor, the line can never rise to logic HIGH and communication hangs.",
      });
    }
  }

  // 4. Direct supply-rail short check (two distinct named voltages on one net)
  for (const [netName, ends] of Object.entries(netsMap)) {
    const volts = parseVoltageFromName(netName);
    if (volts == null || volts < 4.5) continue;
    // Flag 5V+ net tied to a pin whose part is an explicit 3.3V-only MCU/radio if detectable
    for (const end of ends) {
      const comp = componentsByRef[end.ref];
      if (!comp) continue;
      if (/(ESP32|NRF52|SAMD21|RP2040|RFM95|SX12|STM32)/i.test(`${comp.value} ${comp.libId}`) && !/^(VBUS|5V|VIN)$/i.test(String(end.pinName || ""))) {
        const partVolts = [...(refNets.get(end.ref) || [])].map(parseVoltageFromName).filter((v) => v != null && v > 0);
        const minRail = partVolts.length ? Math.min(...partVolts) : null;
        if (minRail != null && minRail <= 3.4 && volts >= 4.5 && !/^(5V|VIN|VBUS)$/i.test(netName.replace(/^\//, ""))) {
          findings.push({
            rule: "mixed_voltage_pin",
            severity: "warning",
            subject: `${end.ref}.${end.pin} on ${netName}`,
            target: { kind: "part", ref: end.ref, net: netName },
            title: `${volts} V net ${netName} connects directly to ${end.ref} (${comp.value || comp.libId})`,
            detail: `${end.ref} also sits on a ${minRail} V rail; confirm pin ${end.pin} is ${volts} V-tolerant in its datasheet.`,
            fix: "Insert a level shifter or resistor divider if the pin's absolute maximum rating is VDD + 0.3 V.",
            learn: "Exceeding a 3.3 V MCU pin's clamp diode threshold drives current into the 3.3 V rail, causing latch-up or permanent silicon damage.",
          });
        }
      }
    }
  }
}

function checkDesignJson(spec) {
  const findings = [];
  const parts = Array.isArray(spec.parts) ? spec.parts : [];
  const nets = spec.nets && typeof spec.nets === "object" ? spec.nets : {};
  const board = spec.board && typeof spec.board === "object" ? spec.board : {};

  if (!spec.name) {
    findings.push({
      rule: "missing_name",
      severity: "error",
      subject: "design",
      title: "Design JSON is missing top-level 'name'",
      detail: "Hardware Splicer's board pipeline requires a board name.",
      fix: 'Add `"name": "my_board"` at the root of design.json.',
      learn: "The pipeline derives schematic, PCB, and Gerber filenames from the design name.",
    });
  }

  const byRef = {};
  for (const p of parts) {
    const ref = String(p.ref || "");
    if (!ref) continue;
    if (byRef[ref]) {
      findings.push({
        rule: "duplicate_ref",
        severity: "error",
        subject: ref,
        title: `Reference ${ref} is declared more than once`,
        detail: "Duplicate reference designators break netlist read-back parity.",
        fix: `Give each part a unique reference designator instead of reusing ${ref}.`,
        learn: "Every physical component on a PCB needs a unique reference so BOM, pick-and-place, and netlist match one-to-one.",
      });
    }
    byRef[ref] = { ref, value: p.value || "", libId: p.lib_id || "", footprint: p.footprint || "", pcb_xy: p.pcb_xy };
    if (!p.footprint) {
      findings.push({
        rule: "missing_footprint",
        severity: "error",
        subject: ref,
        target: { kind: "part", ref },
        title: `${ref} (${p.value || p.lib_id || "part"}) has no footprint`,
        detail: "A part without a KiCad footprint cannot be placed on a PCB.",
        fix: `Assign a KiCad footprint (e.g. "Resistor_SMD:R_0603_1608Metric") to ${ref}.`,
        learn: "Schematic symbols describe logical connectivity; footprints define the physical copper pads and courtyard on the board.",
      });
    }
  }

  const normalizedNets = {};
  for (const [netName, ends] of Object.entries(nets)) {
    const list = [];
    for (const raw of Array.isArray(ends) ? ends : []) {
      const [ref, pin = ""] = String(raw).split(".");
      if (!byRef[ref]) {
        findings.push({
          rule: "unknown_net_ref",
          severity: "error",
          subject: `${netName}: ${raw}`,
          title: `Net ${netName} references unknown part ${ref}`,
          detail: `${raw} is listed in nets, but ${ref} is not in 'parts'.`,
          fix: `Add ${ref} to 'parts' or fix the typo in net ${netName}.`,
          learn: "A dangling reference in a net table silently drops a wire or fails schematic compilation.",
        });
      } else {
        list.push({ ref, pin });
      }
    }
    normalizedNets[netName] = list;
  }

  // Board pours & edge_parts checks (mirroring design_lint.py)
  const outline = Array.isArray(board.outline_mm) && board.outline_mm.length === 4 ? board.outline_mm.map(Number) : null;
  const pours = Array.isArray(board.pours) ? board.pours : [];
  pours.forEach((pour, idx) => {
    const netKey = String(pour.net || "").replace(/^\//, "");
    if (!nets[netKey] && !nets[`/${netKey}`]) {
      findings.push({
        rule: "pour_unknown_net",
        severity: "error",
        subject: `pour ${idx + 1}`,
        target: { kind: "pour", index: idx },
        title: `Copper pour #${idx + 1} names unknown net "${pour.net}"`,
        detail: "A zone pour must belong to a net defined in 'nets'.",
        fix: "Match the pour's net name to a net in the design.",
        learn: "Unassigned copper islands create floating antennas and violate DRC.",
      });
    }
    const layer = pour.layer || "F.Cu";
    if (layer !== "F.Cu" && layer !== "B.Cu") {
      findings.push({
        rule: "pour_invalid_layer",
        severity: "error",
        subject: `pour ${idx + 1}`,
        target: { kind: "pour", index: idx },
        title: `Copper pour #${idx + 1} targets unsupported layer "${layer}"`,
        detail: "Two-layer pipeline pours must be on F.Cu or B.Cu.",
        fix: 'Change `layer` to "F.Cu" or "B.Cu".',
        learn: "Placing a power pour on silkscreen or a missing inner layer leaves high-current pads starved of copper.",
      });
    }
    const rect = pour.rect;
    if (!Array.isArray(rect) || rect.length !== 4 || rect[0] >= rect[2] || rect[1] >= rect[3]) {
      findings.push({
        rule: "pour_bad_rect",
        severity: "error",
        subject: `pour ${idx + 1}`,
        target: { kind: "pour", index: idx },
        title: `Copper pour #${idx + 1} has an invalid rectangle`,
        detail: "rect must be [x0, y0, x1, y1] with x0 < x1 and y0 < y1.",
        fix: "Fix the rectangle coordinates in mm.",
        learn: "Zero-area or inverted polygons fail KiCad zone filling.",
      });
    } else if (outline && (rect[0] < outline[0] + 0.5 || rect[1] < outline[1] + 0.5 || rect[2] > outline[2] - 0.5 || rect[3] > outline[3] - 0.5)) {
      findings.push({
        rule: "pour_outside_outline",
        severity: "error",
        subject: `pour ${idx + 1} (${pour.net})`,
        target: { kind: "pour", index: idx },
        title: `Copper pour #${idx + 1} (${pour.net}) comes within 0.5 mm of the board edge`,
        detail: `Pour rect [${rect.join(", ")}] breaches the 0.5 mm edge clearance of outline [${outline.join(", ")}].`,
        fix: "Pull the pour rectangle at least 0.5 mm inside the board outline.",
        learn: "V-scoring or routing mills cut right along the board edge; copper too close to the cut can expose live rails or peel.",
      });
    }
  });

  for (const edgeRef of Array.isArray(board.edge_parts) ? board.edge_parts : []) {
    if (!byRef[edgeRef]) {
      findings.push({
        rule: "edge_part_unknown",
        severity: "error",
        subject: String(edgeRef),
        title: `board.edge_parts names unknown part ${edgeRef}`,
        detail: "Every entry in edge_parts must match a part reference.",
        fix: `Remove ${edgeRef} from edge_parts or add the connector to parts.`,
        learn: "Edge connectors need explicit outline placement so plugs and cables can physically mate with the board.",
      });
    } else if (!byRef[edgeRef].pcb_xy) {
      findings.push({
        rule: "edge_part_unplaced",
        severity: "warning",
        subject: String(edgeRef),
        target: { kind: "part", ref: String(edgeRef) },
        title: `Edge connector ${edgeRef} has no explicit pcb_xy position`,
        detail: "Auto-placement does not guarantee an edge connector overhangs the right board side.",
        fix: `Set pcb_xy and pcb_rot on ${edgeRef} so its mating edge sits on the board outline.`,
        learn: "On the LoRa USB stick trial, an unconstrained USB plug ended up facing into the board interior until the edge rule caught it.",
      });
    }
  }

  checkNetTopology(byRef, normalizedNets, findings);

  const edgeSet = new Set(Array.isArray(board.edge_parts) ? board.edge_parts.map(String) : []);
  const artifact = {
    kind: "pcb",
    outline_mm: outline,
    parts: Object.values(byRef).map((p) => ({
      ref: p.ref,
      value: p.value,
      xy: Array.isArray(p.pcb_xy) && p.pcb_xy.length >= 2 ? [Number(p.pcb_xy[0]), Number(p.pcb_xy[1])] : null,
      edge: edgeSet.has(p.ref),
      hasFootprint: Boolean(p.footprint),
    })),
    pours: pours.map((p, idx) => ({
      index: idx,
      net: p.net || "",
      layer: p.layer || "F.Cu",
      rect: Array.isArray(p.rect) && p.rect.length === 4 ? p.rect.map(Number) : null,
    })),
  };

  const summary = {
    format: "design_json",
    format_label: "HS board design JSON",
    board_name: spec.name || spec.title || "unnamed",
    components: Object.keys(byRef).length,
    nets: Object.keys(normalizedNets).length,
    pours: pours.length,
    placed_parts: Object.values(byRef).filter((p) => Array.isArray(p.pcb_xy)).length,
  };
  return finalize(summary, findings, artifact);
}

function checkKicadNetlist(tree, filename) {
  const findings = [];
  const byRef = {};
  const compsNode = kid(tree, "components");
  for (const comp of kids(compsNode, "comp")) {
    const ref = kid(comp, "ref")?.[1] || "";
    const value = kid(comp, "value")?.[1] || "";
    const footprint = kid(comp, "footprint")?.[1] || "";
    const libsource = kid(comp, "libsource");
    const lib = kid(libsource, "lib")?.[1] || "";
    const part = kid(libsource, "part")?.[1] || "";
    if (!ref) continue;
    byRef[ref] = { ref, value, footprint, libId: lib && part ? `${lib}:${part}` : part };
    if (!footprint) {
      findings.push({
        rule: "missing_footprint",
        severity: "warning",
        subject: ref,
        target: { kind: "part", ref },
        title: `${ref} (${value || part || "part"}) has no footprint assigned`,
        detail: "This component has an empty footprint field in the KiCad netlist.",
        fix: `Assign a footprint to ${ref} in KiCad before PCB layout.`,
        learn: "Missing footprints block PCB import and BOM/assembly exports.",
      });
    }
  }
  const netsNode = kid(tree, "nets");
  const netsMap = {};
  for (const net of kids(netsNode, "net")) {
    const name = kid(net, "name")?.[1] || "";
    const ends = kids(net, "node").map((nd) => ({
      ref: kid(nd, "ref")?.[1] || "",
      pin: kid(nd, "pin")?.[1] || "",
      pinName: kid(nd, "pinfunction")?.[1] || "",
    }));
    if (name) netsMap[name] = ends;
  }

  checkNetTopology(byRef, netsMap, findings);

  const artifact = {
    kind: "netlist",
    components: Object.values(byRef).map((c) => ({ ref: c.ref, value: c.value })),
    nets: Object.entries(netsMap).map(([name, ends]) => ({
      name,
      refs: [...new Set(ends.map((e) => e.ref).filter(Boolean))],
    })),
  };

  return finalize({
    format: "kicad_net",
    format_label: "KiCad S-expression netlist",
    board_name: filename || "netlist.net",
    components: Object.keys(byRef).length,
    nets: Object.keys(netsMap).length,
  }, findings, artifact);
}

function checkKicadSchematic(tree, filename) {
  const findings = [];
  const symbols = kids(tree, "symbol");
  const seenRefs = new Set();
  let componentCount = 0;
  const schComponents = [];
  for (const sym of symbols) {
    const libId = kid(sym, "lib_id")?.[1] || "";
    const props = {};
    for (const p of kids(sym, "property")) {
      if (p[1] && p[2] != null) props[String(p[1])] = String(p[2]);
    }
    const ref = props.Reference || "";
    if (!ref || ref.startsWith("#")) continue; // power/flag symbols
    componentCount += 1;
    schComponents.push({ ref, value: props.Value || libId });
    if (seenRefs.has(ref)) {
      findings.push({
        rule: "duplicate_ref",
        severity: "error",
        subject: ref,
        target: { kind: "part", ref },
        title: `Duplicate schematic reference ${ref}`,
        detail: `Symbol ${ref} (${props.Value || libId}) appears more than once on this sheet.`,
        fix: `Re-annotate ${ref} in KiCad (Tools -> Annotate Schematic).`,
        learn: "Duplicate references merge two physical components into one footprint unless they are units of the same multi-unit IC.",
      });
    }
    seenRefs.add(ref);
    if (!props.Footprint) {
      findings.push({
        rule: "missing_footprint",
        severity: "warning",
        subject: ref,
        target: { kind: "part", ref },
        title: `${ref} (${props.Value || libId}) has no footprint assigned`,
        detail: "The Footprint property is blank on this schematic symbol.",
        fix: `Assign a footprint to ${ref} before updating the PCB.`,
        learn: "Every BOM item needs a checked land pattern to generate pick-and-place and Gerber files.",
      });
    }
  }
  const labels = [...kids(tree, "label"), ...kids(tree, "global_label"), ...kids(tree, "hierarchical_label")].map((l) => String(l[1] || ""));
  findings.push({
    rule: "sch_netlist_hint",
    severity: "info",
    subject: filename || "schematic",
    title: "Schematic parsed for symbol/footprint checks; export .net or run hs-preflight for full net connectivity",
    detail: `Found ${componentCount} component symbol${componentCount === 1 ? "" : "s"} and ${labels.length} net label${labels.length === 1 ? "" : "s"}. Full wire-segment connectivity requires kicad-cli netlist export.`,
    fix: "Run `hs-preflight <board.kicad_sch>` locally (or export File -> Export -> Netlist in KiCad and drop the .net file here).",
    learn: "KiCad schematics store graphical wire coordinates rather than resolved nets; kicad-cli resolves wires, buses, and hierarchical sheets into a netlist.",
  });

  return finalize({
    format: "kicad_sch",
    format_label: "KiCad schematic (.kicad_sch)",
    board_name: filename || "board.kicad_sch",
    components: componentCount,
    nets: new Set(labels).size,
  }, findings, {
    kind: "netlist",
    components: schComponents,
    nets: [...new Set(labels)].filter(Boolean).map((name) => ({ name, refs: [] })),
  });
}

const PICTURE = /\.(png|jpe?g|gif|webp|bmp|heic|tiff?|svg|dxf|pdf|step|stp|stl|glb|zip|docx?|xlsx?)$/i;

/** Why a file cannot be a circuit, in one plain sentence, or "" when HS can read it. A picture was once read as a circuit and its bytes listed as errors. */
export function notACircuit(name = "", text = "") {
  const ask = "Give the circuit file itself: KiCad .kicad_sch or .net, SPICE .cir, PLC .st or HS design.json.";
  if (PICTURE.test(name)) return `${name} is ${/\.(png|jpe?g|gif|webp|bmp|heic|tiff?|svg)$/i.test(name) ? "a picture" : /\.(dxf|step|stp|stl|glb)$/i.test(name) ? "a drawing of a shape" : "a document"}, and HS cannot read a circuit from that. ${ask}`;
  const head = String(text).slice(0, 4000);
  if (/\u0000/.test(head) || (head.match(/\uFFFD/g) || []).length > 8) return `${name || "This file"} is not a text file, so there is no circuit in it that HS can read. ${ask}`;
  if (/^\s*\{/.test(head)) {
    try {
      const data = JSON.parse(text);
      if (!Array.isArray(data.parts) && typeof data.nets !== "object") return `${name || "This file"} holds no circuit: it lists neither parts nor connections. ${ask}`;
    } catch { return ""; } // broken JSON is a finding of its own
  }
  return "";
}

const NODES = { R: 2, C: 2, L: 2, V: 2, I: 2, D: 2, F: 2, H: 2, B: 2, Q: 3, J: 3, M: 4, S: 4, E: 4, G: 4, W: 2 };
const MODELLED = { D: 3, Q: 4, J: 4, M: 5, S: 5, W: 4 }; // where the model's name stands

/**
 * A file that runs a simulation by itself: it has its own supply, models and run. The rules for a panel netlist, which HS puts into a simulation of its
 * own, do not hold for it: on 24 Dec 2026 they called a good test box wrong sixteen times. What is looked at is whether the file is whole.
 */
function checkSpiceDeck(logical, filename) {
  const findings = [];
  let control = false; // what stands between .control and .endc are commands to the simulator, not parts
  const body = logical.filter(({ line }) => { if (/^\.control\b/i.test(line)) control = true; const part = !control && !line.startsWith("."); if (/^\.endc\b/i.test(line)) control = false; return part; });
  const outside = logical.some(({ line }) => /^\.(?:include|inc|lib)\b/i.test(line));
  const models = new Set(logical.map(({ line }) => /^\.model\s+(\S+)/i.exec(line)?.[1]?.toUpperCase()).filter(Boolean));
  const subs = new Set(logical.map(({ line }) => /^\.subckt\s+(\S+)/i.exec(line)?.[1]?.toUpperCase()).filter(Boolean));
  const at = new Map();
  let whole = !outside && !subs.size;
  for (const { n, line } of body) {
    const words = line.split(/\s+/);
    const letter = words[0][0].toUpperCase();
    if (letter === "K") continue;
    if (letter === "X") {
      const name = [...words].reverse().find((w) => !w.includes("="))?.toUpperCase() ?? "";
      whole = false;
      if (!outside && !subs.has(name)) findings.push({ rule: "spice_unknown_subckt", severity: "error", subject: `line ${n} (${words[0]})`, target: { kind: "part", ref: words[0] }, title: `${words[0]} uses a part the file does not describe: ${name}`,
        detail: "No .subckt of that name and no included library is in the file, so the simulation cannot run.", fix: `Add the .subckt ${name}, or the .include line of its library.` });
      continue;
    }
    if (!NODES[letter]) { whole = false; continue; }
    const known = MODELLED[letter] ? words.findIndex((w, i) => i > 2 && models.has(w.toUpperCase())) : -1; // a power transistor may have three ends and a chip's four
    const model = MODELLED[letter] && words[known > 0 ? known : MODELLED[letter]];
    if (model && !outside && !models.has(model.toUpperCase())) findings.push({ rule: "spice_unknown_model", severity: "error", subject: `line ${n} (${words[0]})`, target: { kind: "part", ref: words[0] }, title: `${words[0]} uses a model the file does not have: ${model}`,
      detail: "No .model of that name and no included library is in the file, so the simulation cannot run.", fix: `Add the .model line for ${model}, or the .include line of its library.` });
    const ends = "EG".includes(letter) && /=|\bvalue\b|\bvol\b|\bcur\b/i.test(line) ? 2 : known > 0 ? known - 1 : NODES[letter]; // given as a formula, it has no pair of nodes that steers it
    for (const node of words.slice(1, 1 + ends)) at.set(node.toLowerCase(), [...(at.get(node.toLowerCase()) || []), words[0]]);
  }
  for (const { line } of logical) for (const [, pair] of line.matchAll(/\bv\(([^)]+)\)/gi)) for (const node of pair.toLowerCase().split(/[\s,]+/)) if (at.has(node)) at.set(node, [...at.get(node), "a formula"]); // looked at, so it is not a loose end
  if (body.length && !at.has("0") && !at.has("gnd") && whole) findings.push({ rule: "spice_no_ground", severity: "error", subject: filename || "the file", title: "Nothing in it is connected to ground", detail: "A simulation needs one node called 0 that every voltage is counted from.", fix: "Name the ground node 0." });
  if (whole) for (const [node, refs] of at) if (refs.length === 1 && node !== "0" && node !== "gnd") findings.push({ rule: "spice_loose_end", severity: "warning", subject: `${node} (${refs[0]})`, target: { kind: "part", ref: refs[0] },
    title: `One end of ${refs[0]} hangs on nothing: ${node}`, detail: "Only one part is on this node. That is often a slip in a node's name.", fix: `Check the spelling of ${node}.` });
  return { ...finalize({ format: "spice_deck", format_label: "Simulation file (SPICE)", board_name: filename || "simulation.cir", components: body.length, nets: at.size }, findings, {
    kind: "spice", deck: true, instances: body.map(({ line }) => { const w = line.split(/\s+/); const ends = NODES[w[0][0].toUpperCase()] || 2; return { ref: w[0], model: w[1 + ends] || w[0][0], nodes: w.slice(1, 1 + ends) }; }), subcircuits: [...subs],
  }), claim_boundary: "This is a simulation file, not a wiring drawing. HS looked at whether it is whole: every part's model is there, there is a ground, no end is loose. It did not run it, and whether the figures in it are those of the real parts is for a person to check." };
}

function checkSpiceNetlist(text, filename) {
  const findings = [];
  const logical = [];
  text.split(/\r?\n/).forEach((raw, idx) => {
    const line = raw.trim();
    if (!line || line.startsWith("*")) return;
    if (line.startsWith("+") && logical.length) {
      logical[logical.length - 1].line += ` ${line.slice(1).trim()}`;
    } else {
      logical.push({ n: idx + 1, line });
    }
  });

  const runs = logical.some(({ line }) => /^\.(?:tran|ac|dc|op|noise|control|meas(?:ure)?)\b/i.test(line));
  const panel = logical.some(({ line }) => /^x/i.test(line) && line.split(/\s+/).some((w) => WORLD_MODELS.has(w.toUpperCase()) || WORLD_MODEL_PREFIXES.some((p) => w.toUpperCase().startsWith(p))));
  if (runs && !panel) return checkSpiceDeck(logical, filename);

  const ownSubckts = new Set();
  let partCount = 0;
  const subcktCalls = [];
  const spiceInstances = [];

  for (const { n, line } of logical) {
    if (!line.startsWith(".")) continue;
    const words = line.split(/\s+/);
    const cmd = words[0].toLowerCase();
    if (cmd !== ".subckt" && cmd !== ".ends") {
      findings.push({
        rule: "spice_disallowed_dot",
        severity: "error",
        subject: `line ${n}`,
        target: { kind: "subckt", name: words[0] },
        title: `Disallowed SPICE directive "${words[0]}" on line ${n}`,
        detail: "Only .subckt and .ends are permitted in a design netlist (.model, .ic, .include, .control are blocked).",
        fix: `Remove "${words[0]}" and build all active behaviour from world-model parts.`,
        learn: "Allowing .ic or .model inside a design lets a simulation cheat initial conditions or invent ideal switches that do not exist in hardware.",
      });
    } else if (cmd === ".subckt" && words[1]) {
      const name = words[1].toUpperCase();
      if (WORLD_MODELS.has(name) || WORLD_MODEL_PREFIXES.some((p) => name.startsWith(p))) {
        findings.push({
          rule: "spice_shadow_world_model",
          severity: "error",
          subject: `line ${n} (${words[1]})`,
          target: { kind: "subckt", name },
          title: `.subckt ${words[1]} redefines a world-model part`,
          detail: "Redefining a library component name shadows the real breaker/contactor/supply physics.",
          fix: `Rename .subckt ${words[1]} to a design-specific subcircuit name.`,
          learn: "In ngspice, a later .subckt with the same name overrides the library model—so a faulty netlist could silently replace a 6.3 A breaker with a 1 mΩ wire.",
        });
      } else {
        ownSubckts.add(name);
      }
    }
  }

  for (const { n, line } of logical) {
    if (line.startsWith(".")) continue;
    const words = line.split(/\s+/);
    const letter = line[0].toUpperCase();
    if (!"RCLDX".includes(letter)) {
      spiceInstances.push({ ref: words[0], model: "BLOCKED", nodes: words.slice(1, -1) });
      findings.push({
        rule: "spice_disallowed_element",
        severity: "error",
        subject: `line ${n} (${words[0]})`,
        target: { kind: "part", ref: words[0] },
        title: `Element "${words[0]}" is not allowed in a design netlist`,
        detail: "Only R, C, L, D, and X (world-model subcircuits) are allowed—ideal sources (V/I/B/E/G) and bare switches (S) are blocked.",
        fix: `Replace ${words[0]} with a real world-model part (e.g. PSU_24V_5A, RLY_24VDC_10A, CONTACTOR_24VDC_50A).`,
        learn: "Ideal SPICE sources supply infinite current and never trip breakers or droop under load, hiding real control-panel failures.",
      });
      continue;
    }
    partCount += 1;
    if (letter === "X") {
      const ref = [...words].reverse().find((w) => !w.includes("="))?.toUpperCase() || "";
      subcktCalls.push({ n, inst: words[0], ref });
      spiceInstances.push({ ref: words[0], model: ref, nodes: words.slice(1).filter((w) => w.toUpperCase() !== ref && !w.includes("=")) });
    } else if (letter === "D" && words.length >= 4 && !["HS_D_GEN", "HS_D_LED"].includes(words[3].toUpperCase())) {
      spiceInstances.push({ ref: words[0], model: words[3], nodes: words.slice(1, 3) });
      findings.push({
        rule: "spice_unknown_diode",
        severity: "error",
        subject: `line ${n} (${words[0]})`,
        target: { kind: "part", ref: words[0] },
        title: `Diode ${words[0]} uses unknown model "${words[3]}"`,
        detail: "Design diodes must use HS_D_GEN, HS_D_LED, or subcircuit X... DIODE_1N4007.",
        fix: `Use "X${words[0]} <anode> <cathode> DIODE_1N4007" or model HS_D_GEN.`,
        learn: "Using an undefined SPICE diode model causes ngspice to abort or fall back to an ideal default diode.",
      });
    } else {
      spiceInstances.push({ ref: words[0], model: words[3] || letter, nodes: words.slice(1, 3) });
    }
  }

  for (const { n, inst, ref } of subcktCalls) {
    if (!ownSubckts.has(ref) && !WORLD_MODELS.has(ref) && !WORLD_MODEL_PREFIXES.some((p) => ref.startsWith(p))) {
      findings.push({
        rule: "spice_unknown_subckt",
        severity: "error",
        subject: `line ${n} (${inst})`,
        target: { kind: "part", ref: inst },
        title: `${inst} references unknown subcircuit ${ref}`,
        detail: `${ref} is neither defined in this file nor in HS's circuit_world library.`,
        fix: `Check the part name against world_models.lib or define .subckt ${ref}.`,
        learn: "Every active panel device must map to a modelled physical part with rated contact currents and trip curves.",
      });
    }
  }

  return finalize({
    format: "spice_cir",
    format_label: "SPICE panel netlist (.cir)",
    board_name: filename || "panel.cir",
    components: partCount,
    nets: ownSubckts.size,
    subcircuits: [...ownSubckts],
  }, findings, {
    kind: "spice",
    instances: spiceInstances,
    subcircuits: [...ownSubckts],
  });
}

/** Deterministic IEC 61131-3 PLC Structured Text checks (Delta/Mitsubishi latched registers, loops, sensor & safety guards). */
function checkPlcStructuredText(text, filename) {
  const progMatch = text.match(/\b(?:PROGRAM|FUNCTION_BLOCK)\s+([A-Za-z_]\w*)/i);
  const progName = progMatch?.[1] || filename || "main.st";
  const codeOnly = text
    .replace(/\(\*[\s\S]*?\*\)/g, (m) => m.replace(/[^\n]/g, " "))
    .replace(/\/\/[^\n]*/g, "");

  const inputs = [];
  const outputs = [];
  const registers = [];
  const findings = [];

  const rawLines = text.split(/\r?\n/);
  const codeLines = codeOnly.split(/\r?\n/);

  rawLines.forEach((rawLine, idx) => {
    const lineNo = idx + 1;
    const codeLine = codeLines[idx] || "";

    const ioMatch = codeLine.match(/^\s*([A-Za-z_]\w*)\s+AT\s+(%[IQM][XBWD]?\d+(?:\.\d+)?)\s*:\s*([A-Za-z_]\w*)/i);
    if (ioMatch) {
      const [, name, addr, typeName] = ioMatch;
      const upperAddr = addr.toUpperCase();
      if (upperAddr.startsWith("%I")) {
        inputs.push({ name, addr: upperAddr, type: typeName });
      } else if (upperAddr.startsWith("%Q")) {
        outputs.push({ name, addr: upperAddr, type: typeName });
      } else if (upperAddr.startsWith("%M")) {
        const inlineComment = (rawLine.match(/\(\*([\s\S]*?)\*\)/)?.[1] || "");
        const dMatches = [...`${name} ${inlineComment}`.matchAll(/\bD(\d{1,4})\b/gi)].map((m) => Number(m[1]));
        const mwNum = Number(upperAddr.replace(/\D+/g, ""));
        const regInfo = { name, addr: upperAddr, type: typeName, dRegs: dMatches.map((n) => `D${n}`) };
        registers.push(regInfo);

        const isSetpointVar = /(set|setpoint|load|target|pres|param|cfg|limit|sp\b)/i.test(name)
          && !/(cmd|command|start|stop|reset|ack|status|state|flag)/i.test(name);
        const volatileDeltaD = dMatches.length > 0 && dMatches.every((n) => n < 408);
        const volatileBareMw = dMatches.length === 0 && mwNum < 408;
        if (isSetpointVar && (volatileDeltaD || volatileBareMw)) {
          const dispReg = dMatches.length > 0 ? `D${dMatches[0]}` : upperAddr;
          findings.push({
            rule: "plc_volatile_setpoint_register",
            severity: "error",
            subject: `line ${lineNo} (${name} at ${dispReg})`,
            target: { kind: "register", name: upperAddr },
            title: `Operator setpoint "${name}" uses volatile register ${dispReg}`,
            detail: `Delta DVP-ES2/EX2 PLCs clear D0-D407 at every power cut; only D408-D599 and D2000-D3919 are hardware-latched.`,
            fix: `Map retained panel setpoints to D408-D599 (or D2000-D3919) and reserve D0 for transient START/STOP commands.`,
            learn: "A soft-latched register wiped on blackout resets plant pressure or load targets back to 0 without operator notice.",
          });
        }
      }
    }

    const loopMatch = codeLine.match(/^\s*(WHILE|REPEAT)\b/i);
    if (loopMatch) {
      const kw = loopMatch[1].toUpperCase();
      findings.push({
        rule: "plc_unbounded_loop",
        severity: "error",
        subject: `line ${lineNo} (${kw})`,
        target: { kind: "loop", name: kw },
        title: `Unbounded ${kw} loop inside PLC cyclic scan`,
        detail: `${kw} waits inside a single scan cycle instead of advancing cleanly per cyclic tick.`,
        fix: `Replace ${kw} with cyclic IF/ELSIF state transitions and TON/TOF timers so each scan completes within its fixed period.`,
        learn: "Blocking loops starve other I/O updates and trip the PLC hardware watchdog timer on real controllers.",
      });
    }
  });

  const hasAnalogInput = inputs.some((x) => /^%IW/i.test(x.addr)) || /\b(ai_|%IW\d+|pressure_raw|temp_raw)\b/i.test(codeOnly);
  if (hasAnalogInput && !/(sensor_fault|wire_fault|sens_bad|3\.6|0\.9|broken|fault|invalid|open_loop|under_range)/i.test(text)) {
    findings.push({
      rule: "plc_missing_analog_fault_guard",
      severity: "warning",
      subject: "analog inputs (%IW)",
      target: { kind: "io", group: "inputs" },
      title: "No failed-low / broken-wire guard detected on analog inputs",
      detail: "Analog inputs are read without a < 3.6 mA (0.9 V) or sensor-fault trip guard.",
      fix: "Add a NAMUR NE43 under-range check (< 0.9 V after brief power-up grace) that latches a safe fault instead of driving actuators on 0% readings.",
      learn: "A disconnected 4-20 mA pressure or gas transmitter drops to 0 V and looks like low pressure or 0% hazard unless trapped.",
    });
  }

  if (outputs.length > 0 && !/(estop|e_stop|safety|trip|fault|alarm|interlock|overload)/i.test(codeOnly)) {
    findings.push({
      rule: "plc_missing_safety_interlock",
      severity: "warning",
      subject: "digital/analog outputs (%Q)",
      target: { kind: "io", group: "outputs" },
      title: "Outputs have no E-stop, trip, or fault interlock keyword",
      detail: `${outputs.length} PLC outputs are declared, but no safety/trip interlock variable appears in the logic.`,
      fix: "Monitor the hardwired safety relay input and gate pump/rectifier enables on an explicit fault_latched interlock.",
      learn: "Even with a hardwired E-stop, resetting the relay without PLC fault coordination can slam actuators back on immediately.",
    });
  }

  return finalize({
    format: "plc_st",
    format_label: "IEC 61131-3 PLC Structured Text (.st)",
    board_name: `${filename || "main.st"} (${progName})`,
    components: inputs.length + outputs.length,
    nets: registers.length,
  }, findings, {
    kind: "plc",
    program_name: progName,
    inputs,
    outputs,
    registers,
  });
}

function finalize(summary, findings, artifact = null) {
  const rank = { error: 0, warning: 1, info: 2 };
  const sorted = [...findings].sort((a, b) => rank[a.severity] - rank[b.severity]);
  const counts = {
    error: sorted.filter((f) => f.severity === "error").length,
    warning: sorted.filter((f) => f.severity === "warning").length,
    info: sorted.filter((f) => f.severity === "info").length,
  };
  return {
    ok: counts.error === 0 && counts.warning === 0,
    summary,
    counts,
    findings: sorted,
    artifact,
    claim_boundary: "Deterministic browser check only (zero upload). Covers syntax, net topology, USB-C Rd, I2C pull-ups, pour bounds, and SPICE sandbox rules. Does not replace full datasheet review, ERC/DRC, or physical bench testing.",
  };
}

/** Auto-detect format and run deterministic in-browser preflight checks. */
export function runBrowserPreflight(text, filename = "") {
  const trimmed = String(text || "").trim();
  if (!trimmed) {
    return finalize({ format: "empty", format_label: "No input", board_name: filename || "—", components: 0, nets: 0 }, [{
      rule: "empty_input",
      severity: "error",
      subject: "input",
      title: "Input file is empty",
      detail: "Drop a KiCad .net / .kicad_sch file, an HS design.json, or a SPICE .cir netlist.",
      fix: "Choose a sample above or drop a file from your computer.",
      learn: "All parsing happens locally in your browser tab; no file leaves your machine.",
    }]);
  }
  const lower = String(filename || "").toLowerCase();
  if (lower.endsWith(".json") || trimmed.startsWith("{")) {
    try {
      return checkDesignJson(JSON.parse(trimmed));
    } catch (err) {
      return finalize({ format: "design_json", format_label: "Invalid JSON", board_name: filename || "design.json", components: 0, nets: 0 }, [{
        rule: "json_parse_error",
        severity: "error",
        subject: filename || "design.json",
        title: "JSON does not parse",
        detail: err.message,
        fix: "Fix the JSON syntax error and re-check.",
        learn: "Board design files must be strict JSON without trailing commas or comments.",
      }]);
    }
  }
  if (lower.endsWith(".net") || lower.endsWith(".kicad_sch") || trimmed.startsWith("(export") || trimmed.startsWith("(kicad_sch")) {
    const tree = parseSexpr(trimmed);
    if (!Array.isArray(tree)) {
      return finalize({ format: "kicad", format_label: "Unreadable S-expression", board_name: filename || "board", components: 0, nets: 0 }, [{
        rule: "sexpr_parse_error",
        severity: "error",
        subject: filename || "input",
        title: "Could not parse KiCad S-expression",
        detail: "Expected a top-level (export ...) netlist or (kicad_sch ...) schematic.",
        fix: "Confirm the file is an uncompressed KiCad .net or .kicad_sch text file.",
        learn: "KiCad stores schematics and netlists as plain-text S-expressions.",
      }]);
    }
    if (tree[0] === "export") return checkKicadNetlist(tree, filename);
    if (tree[0] === "kicad_sch") return checkKicadSchematic(tree, filename);
  }
  if (lower.endsWith(".st") || (/\b(?:PROGRAM|FUNCTION_BLOCK)\s+\w+/i.test(trimmed) && /\bEND_PROGRAM\b/i.test(trimmed))) {
    return checkPlcStructuredText(trimmed, filename);
  }
  return checkSpiceNetlist(trimmed, filename);
}

/** Built-in zero-install samples demonstrating real defects HS catches immediately. */
export const PREFLIGHT_SAMPLES = [
  {
    id: "usbc-missing-rd",
    title: "A sensor board with a USB-C socket",
    filename: "usbc_sensor_rev1.net",
    kind: "KiCad .net",
    blurb: "Two resistors at the USB-C socket are missing, so many chargers give it no power. The sensor's two signal wires need resistors too.",
    content: `(export (version "E")
  (components
    (comp (ref "J1") (value "USB_C_Receptacle_USB2.0_16P") (footprint "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12") (libsource (lib "Connector") (part "USB_C_Receptacle")))
    (comp (ref "U1") (value "ESP32-S3-WROOM-1") (footprint "RF_Module:ESP32-S3-WROOM-1") (libsource (lib "RF_Module") (part "ESP32-S3")))
    (comp (ref "U2") (value "BME280") (footprint "Package_LGA:Bosch_LGA-8_2.5x2.5mm") (libsource (lib "Sensor") (part "BME280")))
    (comp (ref "U3") (value "AMS1117-3.3") (footprint "Package_TO_SOT_SMD:SOT-223-3_TabPin2") (libsource (lib "Regulator_Linear") (part "AMS1117-3.3"))))
  (nets
    (net (code "1") (name "GND") (node (ref "J1") (pin "A1")) (node (ref "U1") (pin "1")) (node (ref "U2") (pin "1")) (node (ref "U3") (pin "1")))
    (net (code "2") (name "+5V") (node (ref "J1") (pin "A4")) (node (ref "U3") (pin "3")))
    (net (code "3") (name "+3V3") (node (ref "U3") (pin "2")) (node (ref "U1") (pin "2")) (node (ref "U2") (pin "8")))
    (net (code "4") (name "/USB_CC1") (node (ref "J1") (pin "A5")))
    (net (code "5") (name "/USB_CC2") (node (ref "J1") (pin "B5")))
    (net (code "6") (name "/I2C_SDA") (node (ref "U1") (pin "12")) (node (ref "U2") (pin "3")))
    (net (code "7") (name "/I2C_SCL") (node (ref "U1") (pin "13")) (node (ref "U2") (pin "4")))
    (net (code "8") (name "/STATUS_LED_TYPO") (node (ref "U1") (pin "18")))))`,
  },
  {
    id: "spice-sandbox-cheat",
    title: "A motor panel, as a simulation file",
    filename: "lift_panel_bad.cir",
    kind: "SPICE .cir",
    blurb: "It would pass its simulation by cheating: it swaps the breaker for one of its own and starts from a made-up state.",
    content: `* Faulty panel netlist attempting to bypass world-model physics
.subckt MPCB_3P_6A3 l1 l2 l3 t1 t2 t3 x1 x2
Rshort l1 t1 1m
.ends
.ic v(safe_24v)=24
.subckt LIFT l1 l2 l3 pe mu mv mw br_a br_b
XCB l1 l2 l3 mu mv mw x1 x2 MPCB_3P_6A3
Vcheat br_a br_b 24
Xmystery mu mv UNKNOWN_PART_99
.ends LIFT`,
  },
  {
    id: "design-json-pour-bug",
    title: "A power board HS is still drawing",
    filename: "buck_charger_draft.json",
    kind: "design.json",
    blurb: "Copper runs too close to the edge of the board, and a plug that belongs at the edge has no place yet.",
    content: JSON.stringify({
      name: "buck_charger_draft",
      parts: [
        { ref: "J1", value: "USB_C", lib_id: "Connector:USB_C_Receptacle_USB2.0_16P", footprint: "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12" },
        { ref: "U1", value: "CN3791", lib_id: "HS_DesignLoop:CN3791", footprint: "Package_SO:SSOP-10_3.9x4.9mm_P1.0mm", pcb_xy: [120, 118] },
        { ref: "R1", value: "10k", lib_id: "Device:R", footprint: "" },
      ],
      nets: {
        VBUS: ["J1.A4", "U1.9"],
        GND: ["J1.A1", "U1.4", "R1.2"],
        USB_CC1: ["J1.A5"],
        CHRG: ["U1.6", "R1.1"],
      },
      board: {
        outline_mm: [100, 100, 150, 136],
        edge_parts: ["J1"],
        pours: [
          { net: "VBUS", layer: "In1.Cu", rect: [100.1, 110, 125, 122] },
        ],
      },
    }, null, 2),
  },
  {
    id: "delta-plc-latch-bug",
    title: "The program of a pump controller",
    filename: "pump_plc_bad.st",
    kind: "PLC .st",
    blurb: "It forgets its setting when the power goes, can hang in a loop, and does not notice a broken sensor wire.",
    content: `PROGRAM main
  VAR
    pressure_raw AT %IW0   : INT;
    pump_1_out   AT %QX0.0 : BOOL;
    hmi_set_p    AT %MW10  : INT;  (* D10: cleared on power loss! *)
  END_VAR
  VAR
    p_bar : REAL;
  END_VAR

  p_bar := (INT_TO_REAL(pressure_raw) - 200.0) / 80.0;
  WHILE p_bar < (INT_TO_REAL(hmi_set_p) / 100.0) DO
    pump_1_out := TRUE;
  END_WHILE;
END_PROGRAM`,
  },
];
