/** Inspector fields generated from a tool's JSON input schema. Values are kept as text and parsed on Run. */
const PATHLIKE = /(^|_)(pcb|schematic|step|urdf|file|path|cad_file|netlist)$/;

export function fieldKind(spec = {}) {
  if (Array.isArray(spec.enum)) return "enum";
  if (spec.type === "boolean") return "boolean";
  if (spec.type === "number" || spec.type === "integer") return "number";
  if (spec.type === "string") return "string";
  return "json";
}

export function valuesFromArgs(schema, args = {}) {
  const out = {};
  for (const [name, spec] of Object.entries(schema?.properties ?? {})) {
    if (!(name in args)) continue;
    const kind = fieldKind(spec);
    const v = args[name];
    out[name] = kind === "json" ? JSON.stringify(v, null, 1) : kind === "boolean" ? Boolean(v) : String(v);
  }
  return out;
}

const FITS = {
  pcb: /\.kicad_pcb$/i, board: /\.kicad_pcb$/i, schematic: /\.kicad_sch$/i, project: /\.kicad_pro$/i, step: /\.(step|stp)$/i, cad_file: /\.(step|stp)$/i,
  geometry_path: /\.(step|stp)$/i, stl: /\.stl$/i, sketch: /\.ino$/i, urdf: /\.urdf$/i, brd: /\.brd$/i, specification_file: /harness\.json$/i,
};

/** Which of a project's files fit each of a tool's inputs. ``folder`` is the design itself, for tools that read all of it. */
export function filesFor(tool, paths, folder) {
  const out = {};
  for (const name of Object.keys(tool.input_schema?.properties ?? {})) {
    const fits = name === "design_dir" ? (folder ? [folder] : []) : FITS[name] ? paths.filter((p) => FITS[name].test(p)) : [];
    if (fits.length) out[name] = fits;
  }
  return out;
}

/** The tool as it is used from inside a project: the project stands in for the record a tool can otherwise be told to keep. */
export function insideProject(tool) {
  const { project_id: _, ...properties } = tool.input_schema?.properties ?? {};
  return { ...tool, input_schema: { ...tool.input_schema, properties, required: (tool.input_schema?.required ?? []).filter((r) => r !== "project_id") } };
}

const NAMES = {
  pcb: "Circuit board file", board: "Circuit board file", schematic: "Schematic file", project: "KiCad project file", step: "3D model file", cad_file: "3D model file", geometry_path: "3D model of the part",
  stl: "Print file", sketch: "Firmware file", urdf: "Robot description file", brd: "Eagle board file", design_dir: "The design", build_dir: "The build folder", out_dir: "Folder for what it makes", out_step: "File to write",
  near_mm: "Report gaps smaller than (mm)", density_g_cm3: "How heavy each part is (g/cm³)", fqbn: "Which board it runs on", net_currents_a: "Current in each connection (A)", max_rise_c: "Hottest it may get above the room (°C)",
  copper_um: "Copper thickness (µm)", spec: "What to work from", params: "Its sizes", specification: "What to work from", query: "What to look for", limit: "How many answers", needs: "What you need", owned: "What you own", have: "What you have",
  marking: "What is printed on the part", lines: "The parts", bom: "The parts list", boards: "How many boards", qty: "How many", goal: "What it should do", request: "The request, in words", prompt: "The request, in words", brief: "The request, in words",
  parts: "The parts", force_n: "Force on it (N)", mass_kg: "Weight (kg)", mass_g: "Weight (g)", links_mm: "Length of each arm piece (mm)", payload_kg: "What it lifts (kg)", supply_v: "Supply voltage (V)", max_stall_share: "Share of the motor's strength to use",
  capacity_mah: "Battery size (mAh)", period_s: "How often it repeats (s)", phases: "What it does each time", sleep_ua: "Current while asleep (µA)", profiles: "Print settings", offline: "Do not go online", project_id: "Keep the result in project",
  budget_ntd: "Budget (NT$)", budget_usd: "Budget (US$)", script: "What to do, in order", pins: "Which pins to watch", seconds: "How long to run (s)", example: "A ready-made example",
};
const UNITS = { mm: "mm", mm2: "mm²", um: "µm", kg: "kg", g: "g", v: "V", a: "A", ma: "mA", ua: "µA", mah: "mAh", c: "°C", s: "s", h: "h", w: "W", n: "N", nm: "N·m", pa: "Pa", mpa: "MPa", hz: "Hz", khz: "kHz", ntd: "NT$", usd: "US$", pct: "%", deg: "°", rpm: "rpm" };

/** A tool's input in words. Its own name stays beside it, small, for people who know it. */
export function fieldLabel(name) {
  if (NAMES[name]) return NAMES[name];
  const words = name.split("_");
  const unit = words.length > 1 ? UNITS[words[words.length - 1]] : null;
  const text = (unit ? words.slice(0, -1) : words).join(" ").replace(/\bmax\b/, "most").replace(/\bmin\b/, "least").replace(/\bpcb\b/, "circuit board").replace(/\bmcu\b/, "controller");
  return `${text.charAt(0).toUpperCase()}${text.slice(1)}${unit ? ` (${unit})` : ""}`;
}

/** Text values -> arguments. Returns { args, errors } with one message per field that cannot be read. */
export function argsFromValues(schema, values = {}) {
  const args = {};
  const errors = {};
  const required = new Set(schema?.required ?? []);
  for (const [name, spec] of Object.entries(schema?.properties ?? {})) {
    const kind = fieldKind(spec);
    const raw = values[name];
    if (kind === "boolean") { if (raw !== undefined) args[name] = Boolean(raw); continue; }
    if (raw === undefined || String(raw).trim() === "") {
      if (required.has(name)) errors[name] = "Required";
      continue;
    }
    if (kind === "number") {
      const n = Number(raw);
      if (Number.isFinite(n)) args[name] = n; else errors[name] = "Enter a number";
    } else if (kind === "json") {
      try { args[name] = JSON.parse(raw); } catch { errors[name] = "Not valid JSON"; }
    } else {
      args[name] = String(raw);
    }
  }
  return { args, errors };
}

/** ``suggest`` maps an input to the open project's files that fit it: those are picked from a list. */
export function SchemaForm({ tool, values, errors, suggest = {}, onChange, disabled }) {
  const props = Object.entries(tool.input_schema?.properties ?? {});
  const required = new Set(tool.input_schema?.required ?? []);
  if (!props.length) return <p className="wb-muted">This tool takes no inputs.</p>;
  const ordered = [...props].sort(([a], [b]) => Number(required.has(b)) - Number(required.has(a)) || (a === "project_id") - (b === "project_id"));
  const field = ([name, spec]) => {
    const kind = fieldKind(spec);
    const id = `bf-${tool.name}-${name}`;
    const err = errors?.[name];
    const common = { id, disabled, "aria-invalid": err ? true : undefined, "aria-describedby": err ? `${id}-err` : undefined };
    const label = <><span className="wb-field-name">{fieldLabel(name)}</span>{required.has(name) && kind !== "boolean" && <span className="wb-req">needed</span>}<code className="wb-field-key">{name}</code></>;
    return (
      <div className={`wb-field kind-${kind}`} key={name}>
        {kind === "boolean" ? <label className="wb-check" htmlFor={id}><input type="checkbox" {...common} checked={Boolean(values[name])} onChange={(e) => onChange(name, e.target.checked)} />{label}</label>
          : <label className="wb-field-label" htmlFor={id}>{label}</label>}
        {kind === "enum" && <select {...common} value={values[name] ?? ""} onChange={(e) => onChange(name, e.target.value)}><option value="">—</option>{spec.enum.map((v) => <option key={String(v)} value={String(v)}>{String(v)}</option>)}</select>}
        {kind === "string" && suggest[name]?.length > 0 && <select {...common} value={values[name] ?? ""} onChange={(e) => onChange(name, e.target.value)}>
          {!required.has(name) && <option value="">None</option>}{suggest[name].map((path) => <option key={path} value={path}>{path.replace(/^design\//, "")}</option>)}</select>}
        {(kind === "number" || (kind === "string" && !suggest[name]?.length)) && <input {...common} type="text" inputMode={kind === "number" ? "decimal" : undefined} spellCheck={false} className={PATHLIKE.test(name) ? "mono" : ""}
          placeholder={PATHLIKE.test(name) ? "a file path" : ""} value={values[name] ?? ""} onChange={(e) => onChange(name, e.target.value)} />}
        {kind === "json" && <><textarea {...common} className="mono" rows={Math.min(8, Math.max(2, String(values[name] ?? "").split("\n").length))} spellCheck={false} placeholder={spec.type === "array" ? "[ ]" : "{ }"}
          value={values[name] ?? ""} onChange={(e) => onChange(name, e.target.value)} /><p className="wb-field-help">Written as {spec.type === "array" ? "a JSON list" : "JSON"}.</p></>}
        {spec.description && <p className="wb-field-help">{spec.description}</p>}
        {err && <p className="wb-field-err" id={`${id}-err`}>{err}</p>}
      </div>
    );
  };
  const need = ordered.filter(([name]) => required.has(name));
  const more = ordered.filter(([name]) => !required.has(name));
  // what a tool can do without is folded away, unless that is all it has or something in it needs attention
  const folded = need.length > 0 && more.length > 0;
  return (
    <div className="wb-form">
      {(folded ? need : ordered).map(field)}
      {folded && <details className="wb-more" open={more.some(([name]) => errors?.[name] || values[name] !== undefined) || undefined}><summary>{more.length} more {more.length === 1 ? "setting" : "settings"}, if you want them</summary><div className="wb-form">{more.map(field)}</div></details>}
    </div>
  );
}
