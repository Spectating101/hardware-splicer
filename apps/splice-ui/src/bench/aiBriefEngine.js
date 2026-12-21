/**
 * Deterministic hardware brief scoper & AI agent handoff builder.
 * Runs 100% locally in the browser so both static visitors and live hs-serve users
 * get structured engineering gating, salvage-first strategy prompts, and copyable AI prompts.
 */

export const STARTER_BRIEFS = [
  {
    id: "usbc-sensor-node",
    label: "USB-C PD sensor & actuator board",
    brief: "Design a 2-layer USB-C PD 20 V 5 A board with an ESP32-S3, I2C environmental sensor, and a 5 V logic mosfet gate drive under US$25 BOM.",
  },
  {
    id: "three-pump-panel",
    label: "3-pump industrial booster panel",
    brief: "Build a 3x 2.2 kW 220V three-phase booster pump alternation panel with 4-20 mA pressure transmitter, float switch, motor overload protection, and budget NT$30,000.",
  },
  {
    id: "delta-plc-h2-panel",
    label: "Delta PLC hydrogen & HMI panel",
    brief: "Design an industrial hydrogen generator control panel on a Delta DVP20EX200R PLC + DVP06XA-E2 analog expansion + DOP touch HMI in Structured Text with latched setpoints, 4-20 mA broken-wire trips, Zone 2 separation, and budget NT$100,000.",
  },
  {
    id: "seed-homelab",
    label: "Seed Home Lab (salvage-first)",
    brief: "Salvage retired mini-PC Linux host, 12 V 50 A server PSU, broken 3D-printer 24 V rail/frame, server fans, and cracked phone camera into an agent-controlled bench spine with 15 s watchdog, latched E-stop, 70 C thermal cutoff, and a 24 V Machine #2 dock.",
  },
  {
    id: "salvage-fabricator",
    label: "Salvaged Multi-Tool Fabricator (Station 2)",
    brief: "Dock a salvaged broken-printer gantry, copier rods/endstops, cracked phone nozzle camera, and surplus linear rail onto Seed Home Lab 24 V Bay 3 as a dual-mode 3D printer and PCB CNC mill with print/spindle mutex, 12 s watchdog, and door/85 C safety chain.",
  },
  {
    id: "electronics-test-bench",
    label: "Electronics Reflow & Automated Test Bench (Station 3)",
    brief: "Convert a salvaged toaster oven, PC PSU harness, scanner pogo bed, server cooling fans, and cracked phone camera into a dual-mode 235 C reflow oven and automated 12 V Bay 2 DUT load/grading bench with open-thermocouple trip, 12 s watchdog, and E-stop safety interlock.",
  },
  {
    id: "salvage-plotter",
    label: "Salvage-first desktop plotter",
    brief: "Adapt scrapped NEMA 17 steppers and smooth rods from a dead printer into a rigid A5 pen plotter with 0.2 mm repeatability and a hardware E-stop.",
  },
];

const RULES = [
  {
    id: "power_usbc",
    match: /\b(usb[- ]?c|pd|vbus|5v|20v|mosfet|buck|boost|charger|battery|lipo|mppt)\b/i,
    domain: "Power & USB-C",
    checks: [
      "Independent 5.1 kΩ Rd pull-downs on CC1 and CC2 (or PD controller strap check)",
      "Pour width & IPC-2221 temperature rise check at peak current",
      "FET gate clamping / Vgs headroom and switching-loss thermal estimate",
    ],
    cli: "hs-preflight board.kicad_sch --pcb board.kicad_pcb --model-read",
  },
  {
    id: "comms_i2c",
    match: /\b(i2c|sda|scl|spi|uart|rs485|can|esp32|stm32|nrf|sensor|bme280|mcu)\b/i,
    domain: "Digital & Comms",
    checks: [
      "I2C pull-ups to the bus logic rail and 3.3 V vs 5 V pin tolerance check",
      "Strapping/boot pin safety and decoupling distance from chip power pins",
      "Schematic-to-PCB read-back parity and KiCad ERC/DRC",
    ],
    cli: "hs-preflight board.kicad_sch --model-read",
  },
  {
    id: "plc_structured_text",
    match: /\b(plc|delta|dvp|fx5u|mitsubishi|omron|structured\s*text|iec\s*61131|hmi|touch\s*panel|latched|ispsoft|gx\s*works)\b/i,
    domain: "IEC 61131-3 PLC & HMI",
    checks: [
      "Put retained panel setpoints in hardware-latched registers (Delta D408-D599) and keep commands in unlatched registers (D0) so blackouts clear stale starts without wiping settings",
      "Match CPU vs. expansion-module analog scaling (DVP20EX200R -2000..2000 vs. DVP06XA-E2 -32000..32000) and trip on < 3.6 mA failed-low loops with power-up grace",
      "Feed hardwired E-stop safety relay state into a PLC input and confirm PLC/expansion modules are active at distributors",
    ],
    cli: "PYTHONPATH=src python -m hardware_splicer.plc_sim --help",
  },
  {
    id: "industrial_panel",
    match: /\b(pump|panel|plc|contactor|breaker|220v|380v|three[- ]?phase|4[- ]?20\s?ma|e[- ]?stop|mains|heater|motor|chint|schneider)\b/i,
    domain: "Industrial Panel & Closed-Loop Control",
    checks: [
      "Locked-rotor motor overload protection + auxiliary contact in the safety chain",
      "Controller analog input scaling check (data/controllers.json) against transmitter range",
      "Latching E-stop circuit + broken-wire fault handling in ngspice + simavr",
    ],
    cli: "PYTHONPATH=src python -m hardware_splicer.machine_loop --help",
  },
  {
    id: "hazardous_gas",
    match: /\b(hydrogen|h2|gas|atex|iec|zone\s*2|ex\b|electrolyser|electrolyzer|koh|flammable)\b/i,
    domain: "Hazardous Area & Process Safety",
    checks: [
      "Zone 2 / IIC separation distance or Ex-certified field devices on the skid",
      "Pre-start purge before current, hard trip on low-low level, and latching detector cut-out",
      "Valve-channel count cross-check against analog output converters",
    ],
    cli: "PYTHONPATH=src python -m hardware_splicer.bench_jobs",
  },
  {
    id: "mechanics_motion",
    match: /\b(arm|lift|gantry|plotter|stepper|servo|lead[- ]?screw|ball[- ]?screw|weld|beam|repeatability|torque|kg|mm)\b/i,
    domain: "Mechanics & Motion",
    checks: [
      "Stepper/servo torque-at-speed margin and back-driving / brake holding safety",
      "Structural beam & fillet-weld stress at 0.6 of yield plus 3D clash sweep",
      "Simulated firmware step-pulse timing and limit-switch homing in simavr",
    ],
    cli: "hs-tool hs_screw_drive",
  },
  {
    id: "salvage_first",
    match: /\b(salvage|scrap|donor|printer|adapt|reuse|repair|used)\b/i,
    domain: "Salvage-First Strategy",
    checks: [
      "Donor teardown mapping (part origin: salvaged / used / new) via hs_bom_check",
      "Explicit safety exclusion for unknown load-bearing motors or swollen cells",
      "Labour-hours vs new-part savings trade-off",
    ],
    cli: "hs-tool hs_bom_check",
  },
];

function briefSlug(rawText) {
  const text = String(rawText || "").trim();
  const starter = STARTER_BRIEFS.find((s) => s.brief === text);
  if (starter) return starter.id;
  const words = text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 4);
  return words.length ? words.join("-") : "custom-job";
}

function shellQuoteDouble(rawText) {
  return String(rawText || "")
    .replace(/\\/g, "\\\\")
    .replace(/"/g, '\\"')
    .replace(/\r?\n+/g, " ")
    .trim();
}

export function scopeHardwareBrief(rawText) {
  const text = String(rawText || "").trim();
  const matched = RULES.filter((r) => r.match.test(text));
  const active = matched.length ? matched : [RULES[0], RULES[1]];
  const domains = active.map((r) => r.domain);
  const checks = [...new Set(active.flatMap((r) => r.checks))];
  const slug = briefSlug(text);
  const promptArg = shellQuoteDouble(text || "Describe your hardware goal");
  const hsRequestCommand = `hs-request "${promptArg}" --out jobs/${slug} --second-reader --run`;
  const cliCommands = [...new Set([hsRequestCommand, "hs-tool hs_prompt_to_job", ...active.map((r) => r.cli)])];

  const salvagePrompts = [
    "1. Salvage or adapt first: can an existing donor assembly (printer frame, PSU, used PLC, off-the-shelf module) cover >=60% of the mechanics/power safely?",
    "2. Buy second: is there a finished commercial unit under the target budget that beats custom fabrication on warranty and labour hours?",
    "3. Build new last: isolate custom PCBs/brackets strictly to what neither salvage nor off-the-shelf parts satisfy.",
  ];

  const agentPrompt = [
    `Hardware Splicer engineering brief:`,
    `Goal: ${text || "(enter your hardware goal)"}`,
    ``,
    `Detected domains: ${domains.join(", ")}`,
    `Required Hardware Splicer discipline:`,
    `- Apply Salvage -> Buy -> Build order and record origin + labour hours in the BOM.`,
    `- Keep software evidence separate from physical proof (never claim hardware completion or release without physical bench measurements).`,
    `- Pass all relevant acceptance gates:`,
    ...checks.map((c) => `  * ${c}`),
    ``,
    `Canonical CLI command: ${hsRequestCommand}`,
    `Suggested HS checks to run first: ${cliCommands.join("  |  ")}`,
  ].join("\n");

  return {
    empty: !text,
    slug,
    hsRequestCommand,
    domains,
    checks,
    salvagePrompts,
    cliCommands,
    agentPrompt,
  };
}

export function buildContextPrompt({ tab, job, preflight, boardName, question }) {
  const parts = [`Hardware Splicer context (${tab || "workbench"}):`];
  if (tab === "preflight" && preflight?.report) {
    const r = preflight.report;
    parts.push(`File: ${preflight.sourceName} (${r.summary?.format_label})`);
    parts.push(`Findings: ${r.counts?.error ?? 0} errors, ${r.counts?.warning ?? 0} warnings`);
    if (r.findings?.length) {
      parts.push("Top findings:");
      r.findings.slice(0, 6).forEach((f) => parts.push(`- [${f.severity}] ${f.rule} on ${f.subject}: ${f.title}`));
    }
  } else if (tab === "jobs" && job) {
    parts.push(`Job: ${job.title} (${job.name})`);
    parts.push(`Suite: ${job.ok ? "passed" : `${job.failures} failures`} at round ${job.rounds}; quote NT$${job.quote_ntd ?? "?"}; parts NT$${job.parts_ntd ?? "?"}`);
    if (job.controller?.part) parts.push(`Controller: ${job.controller.part}`);
    const stFile = (job.kit || []).find((k) => k.path?.endsWith(".st"));
    if (stFile) parts.push(`PLC program: ${stFile.path}`);
  } else if (boardName) {
    parts.push(`Design-loop board: ${boardName}`);
  }
  if (question) parts.push(`\nQuestion: ${question}`);
  parts.push("\nConstraint: Keep deterministic facts separate from AI hypotheses and flag unverified prices or missing physical bench tests.");
  return parts.join("\n");
}
