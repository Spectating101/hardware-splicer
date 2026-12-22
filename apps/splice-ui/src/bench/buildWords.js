/** What HS did, in words. The backend's own names stay reachable in the files; a person follows this. */
const TOOLS = {
  suite: "ran the full test suite", simulate: "simulated the machine", ask_judge: "asked a second model to review it",
  snapshot: "saved a version", restore: "went back to a saved version", snapshots: "listed saved versions",
  hs_component_board: "drew and routed a circuit board", hs_krt_route: "routed a circuit board", hs_route_copper: "routed a circuit board",
  hs_review_kicad_schematic: "reviewed the schematic", hs_lint_board_design: "checked the board design", hs_check_board_parts: "checked the board's parts",
  hs_adapter_bracket: "made a printable bracket", hs_step_fit: "checked that the parts fit", hs_print_check: "checked how it prints",
  hs_printed_part_check: "checked a printed part's strength", hs_fem_screen: "checked a part's strength", hs_harness_check: "checked the wiring",
  hs_firmware_compile: "compiled the firmware", hs_firmware_sim: "ran the firmware in simulation", hs_junk_lookup: "looked for parts to salvage",
  hs_salvage_fit: "checked a salvaged part fits", hs_salvage_spec_check: "checked salvaged parts' ratings", hs_price_parts: "looked up part prices",
  hs_identify_part: "identified a part", hs_prior_art_search: "looked for existing designs", hs_bom_check: "added up the parts list",
  hs_clamshell_case: "made a printable folding case", hs_fold_case: "made a printable folding case", hs_fold_deck: "joined two phones on a hinge",
  hs_form_check: "compared it with real products", hs_model_search: "looked for existing 3D models", hs_part_model: "chose real parts to show", hs_machine_model: "built the 3D model of the machine",
  hs_assembly_quality: "checked that the model shows every part", hs_what_can_i_build: "looked at what your things could become",
  hs_buildability_gate: "ran the buildability checks", hs_energy_budget: "worked out the power budget",
};

export function didWhat(turn) {
  if (turn.kind === "submission") return turn.ok ? "Handed in the design. It passed every test." : `Handed in the design. ${turn.failures ?? "Some"} ${turn.failures === 1 ? "check" : "checks"} failed.`;
  if (turn.kind === "designer_failed") return `The designer stopped: ${turn.designer_error || "no reason given"}`;
  if (turn.kind === "review") return "A second model reviewed the design.";
  const said = [...new Set((turn.tools || []).map((t) => TOOLS[t] || `used ${t.replace(/^hs_/, "").replace(/_/g, " ")}`))];
  if (!said.length) return "Worked on the design.";
  const text = said.join(", ");
  return `${text[0].toUpperCase()}${text.slice(1)}.`;
}

const MACHINES = {
  heated_mass: "heats and holds its temperature", liquid_tank: "keeps the level", geared_actuator: "drives its stroke and stops",
  energy_battery: "cuts and reconnects the battery's load",
};

/** Rules in the order given, those from the same words together. */
export function byQuote(rules) {
  const groups = new Map();
  for (const r of rules) groups.set(r.quote, [...(groups.get(r.quote) || []), r]);
  return [...groups].map(([quote, list]) => ({ quote, rules: list }));
}

/** What came of one thing the person asked for. "Not tested" is never a pass. */
export function ruling(rule) {
  if (rule.result === "not tested") return "Not tested";
  const runs = rule.runs ? `, ${rule.runs} ${rule.runs === 1 ? "run" : "runs"}` : ", watched in every run";
  return `${rule.result === "passed" ? "Did it" : "Did not"}${runs}`;
}

export function outcome(build) {
  if (build.state === "running") return { tone: "running", label: "Working" };
  if (build.state === "error" || build.state === "interrupted") return { tone: "error", label: "Stopped on an error" };
  if (build.stage === "question") return { tone: "problems", label: "HS has a question" };
  if (build.stage === "stopped") return { tone: "problems", label: "Stopped" };
  return (build.result?.ok ?? build.ok) ? { tone: "ok", label: "Passed HS's tests" } : { tone: "problems", label: "Did not pass" };
}

/** What a pass or a fail says about the machine, never more than was run. */
export function meaning(build, made) {
  const rules = made?.rules || [];
  const did = rules.filter((r) => r.result === "passed").length;
  const does = build.tests?.class === "behaviour" ? (did ? `did ${did === rules.length ? "all" : `${did} of the`} ${rules.length} things HS could turn into tests` : null) : MACHINES[build.tests?.class];
  if (!build.result?.ok) return "The design below is unfinished. The failed checks say what is still wrong.";
  if (!does) return "The parts, files and circuit checks hold. HS had no test for whether this machine does its job.";
  const open = made?.not_tested?.length || 0;
  const rows = made?.measure_first || [];
  const wrong = rows.filter((r) => r.fits === false).length;
  const left = rows.filter((r) => r.measured == null).length;
  const parts = wrong ? ` ${wrong} of your measurements ${wrong === 1 ? "is" : "are"} outside what it was designed for, so it does not hold as it is.`
    : left ? ` It relies on ${left} ${left === 1 ? "figure" : "figures"} only you can measure.` : rows.length ? " Your measurements are all within what it was designed for." : "";
  return `In simulation, its firmware ${does}.${open ? ` ${open} ${open === 1 ? "thing" : "things"} you asked for ${open === 1 ? "was" : "were"} not tested.` : ""}${parts}`;
}

export function ago(seconds, now = Date.now() / 1000) {
  const s = Math.max(0, now - seconds);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(seconds * 1000).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" });
}

export function lasted(from, to) {
  const s = Math.max(0, Math.round(to - from));
  return s < 60 ? `${s} s` : s < 3600 ? `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s` : `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`;
}

export const size = (bytes) => bytes < 1024 ? `${bytes} B` : bytes < 1048576 ? `${Math.round(bytes / 1024)} KB` : `${(bytes / 1048576).toFixed(1)} MB`;

/** What to call each thing a person said they have: its name, and its state too where two share a name (two phones). */
export function thingNames(have = []) {
  return have.map((h, i) => {
    if (have.filter((o) => o.name === h.name).length === 1) return h.name;
    const state = (h.condition || "").split(/[;.]/)[0].trim();
    const alike = have.some((o, n) => n !== i && o.name === h.name && (o.condition || "").split(/[;.]/)[0].trim() === state);
    return `${h.name}${state ? `, ${state}` : ""}${alike ? ` (${have.slice(0, i + 1).filter((o) => o.name === h.name).length})` : ""}`;
  });
}

/** A model file by what it shows. An STL is left out where the same part is there as STEP: it is the same shape. */
export function modelGroups(models) {
  const stem = (p) => p.replace(/\.[^.]+$/, "");
  const steps = new Set(models.filter((f) => f.edits).map((f) => stem(f.path)));
  const kept = models.filter((f) => f.edits || !steps.has(stem(f.path)));
  const plain = (f) => { const w = stem(f.path.split("/").pop()).replace(/[_-]+/g, " ").trim(); return `${w[0]?.toUpperCase() ?? ""}${w.slice(1)}`; };
  const named = kept.map((f) => ({ path: f.path, name: plain(f), group: f.edited ? "Your edits" : f.path.endsWith(".kicad_pcb") ? "Circuit boards"
    : /_open\.|assembl/i.test(f.path.split("/").pop()) ? "The whole thing" : "Single parts" }));
  for (const f of named) if (named.filter((o) => o.name === f.name).length > 1) f.label = f.path.replace(/^design\//, "");
  return ["The whole thing", "Circuit boards", "Single parts", "Your edits"]
    .map((group) => ({ group, models: named.filter((f) => f.group === group).map((f) => ({ path: f.path, name: f.label || f.name })) })).filter((g) => g.models.length);
}
