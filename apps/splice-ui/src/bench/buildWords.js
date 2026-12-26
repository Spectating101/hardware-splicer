/** What HS did, in words. The backend's own names stay reachable in the files; a person follows this. */
const TOOLS = {
  suite: "ran the full test suite", simulate: "simulated the machine", ask_judge: "asked a second model to review it",
  snapshot: "saved a version", restore: "went back to a saved version", snapshots: "listed saved versions",
  hs_component_board: "drew and routed a circuit board", hs_krt_route: "routed a circuit board", hs_route_copper: "routed a circuit board",
  hs_review_kicad_schematic: "reviewed the schematic", hs_circuit_explain: "read what each component does", hs_lint_board_design: "checked the board design", hs_check_board_parts: "checked the board's parts",
  hs_adapter_bracket: "made a printable bracket", hs_step_fit: "checked that the parts fit", hs_print_check: "checked how it prints",
  hs_printed_part_check: "checked a printed part's strength", hs_fem_screen: "checked a part's strength", hs_harness_check: "checked the wiring",
  hs_firmware_compile: "compiled the firmware", hs_firmware_sim: "ran the firmware in simulation", hs_junk_lookup: "looked for parts to salvage",
  hs_salvage_fit: "checked a salvaged part fits", hs_salvage_spec_check: "checked salvaged parts' ratings", hs_price_parts: "looked up part prices",
  hs_identify_part: "identified a part", hs_prior_art_search: "looked for existing designs", hs_bom_check: "added up the parts list",
  hs_clamshell_case: "made a printable folding case", hs_fold_case: "made a printable folding case", hs_fold_deck: "joined two phones on a hinge",
  hs_form_check: "compared it with real products", hs_model_search: "looked for existing 3D models", hs_part_model: "chose real parts to show", hs_machine_model: "built the 3D model of the machine",
  hs_assembly_quality: "checked that the model shows every part", hs_what_can_i_build: "looked at what your things could become",
  hs_buildability_gate: "ran the buildability checks", hs_energy_budget: "worked out the power budget",
  hs_travel_check: "moved the parts through their travel",
  hs_web_part_check: "pressed the buttons of the machine's page",
  hs_tip_over: "checked that it does not fall over",
  hs_projected_light: "worked out the projected picture",
  hs_part_signal: "checked that each part gives the signal the program reads",
  hs_part_confirm: "read a limit in a maker's data sheet",
  hs_shared_supply: "checked that one supply carries it all",
  hs_delay_chain: "added up the delays between the devices",
};

export function didWhat(turn) {
  if (turn.kind === "submission") return turn.ok ? "Handed in the design. It worked in every test." : `Handed in the design. ${turn.failures ?? "Some"} ${turn.failures === 1 ? "check" : "checks"} failed.`;
  if (turn.kind === "designer_failed") return `The designer stopped: ${turn.designer_error || "no reason given"}`;
  if (turn.kind === "review") return "A second model reviewed the design.";
  if (turn.kind === "final_check") return "HS checked what was there at the end.";
  const said = [...new Set((turn.tools || []).map((t) => TOOLS[t] || `used ${t.replace(/^hs_/, "").replace(/_/g, " ")}`))];
  if (!said.length) return "Worked on the design.";
  const text = said.join(", ");
  return `${text[0].toUpperCase()}${text.slice(1)}.`;
}

const MACHINES = {
  heated_mass: "heats and holds its temperature", liquid_tank: "keeps the level", geared_actuator: "drives its stroke and stops",
  energy_battery: "cuts and reconnects the battery's load",
};

const ntd = (v) => `NT$${Math.round(v).toLocaleString()}`;

/** The one line under each part of a project: what a person finds there. */
export function glance(build, made) {
  const { parts } = made;
  const own = parts.rows.filter((r) => r.reused && r.yours).length;
  const c = counts(made);
  const wrong = made.failures?.length || 0;
  return {
    parts: parts.rows.length ? `${parts.bill?.delivery_ntd ? `About ${ntd(parts.bill.total_ntd)} with delivery` : `${ntd(parts.total_ntd)} to buy`}${own ? `, ${own} from your things` : ""}` : "None listed yet",
    steps: made.assembly ? `How to put it together${c.assumed ? `, ${c.assumed} to measure first` : ""}` : "None written yet",
    tests: wrong ? `${wrong} still to correct` : c.worked + c.failed ? `${c.worked} worked${c.failed ? `, ${c.failed} did not` : ""}${c.untested ? `, ${c.untested} not tested` : ""}` : "Nothing was run",
    files: made.files.length ? things(made.files.length, "file") : "None yet",
  };
}

const PRICES = { wrong: "look it up again", estimate: "an estimate", not_checked: "not checked" };

/** A day as a person writes it: 23 Dec, and the year only where it is not this one. */
export function day(text) {
  const [y, m, d] = String(text ?? "").split(/[T ]/)[0].split("-").map(Number);
  if (!y || !m || !d) return "";
  const month = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][m - 1];
  return `${d} ${month}${y === new Date().getFullYear() ? "" : ` ${y}`}`;
}

/** What a price rests on. A design made before prices were looked up has none of this, and then nothing was checked. */
export function priceSays(row) {
  if (row.unit_ntd == null) return "no price";
  const p = row.price;
  if (!p) return "not checked";
  // shop_name is the shop's own title for the product, a whole sentence; the shop is the word a person wants
  return p.state === "found" ? `found at ${p.shop || "a shop"}${p.seen ? `, ${day(p.seen)}` : ""}` : PRICES[p.state] ?? p.says ?? "not checked";
}

/** What the bill rests on, in one sentence. */
export function billSays(parts) {
  const { found, estimate, not_checked: unchecked, wrong } = parts.prices || {};
  if (!parts.prices) return "None of these prices was checked at a shop.";
  const said = [[found, "found at shops"], [estimate, "estimated"], [unchecked, "not checked"], [wrong, "to look up again"]].filter(([b]) => b?.lines).map(([b, what]) => `${ntd(b.ntd)} ${what}`);
  return said.length ? `${said.join(", ")}.` : "";
}

/** The design's documents call a person's things own-1, own-2. Here they are called what the person called them. */
export function inTheirWords(text, have = []) {
  const name = (n) => { const h = have[n - 1]; if (!h) return null; const alike = have.filter((o) => o.name === h.name); return `your ${h.name}${alike.length > 1 ? ` ${alike.indexOf(h) + 1}` : ""}`; };
  return text && String(text).replace(/(^|[\s(#*:/])`?own-(\d+)`?(?![\w-])/gm, (all, before, n) => (name(Number(n)) ? `${before}${name(Number(n))}` : all));
}

/** A long document as its own sections, so a person sees what is in it before reading it. */
export function sectionsOf(text) {
  const out = [];
  for (const line of String(text || "").split("\n")) {
    const head = /^#{1,4}\s+(.*)$/.exec(line);
    if (head) out.push({ title: head[1].replace(/[`*]/g, "").replace(/^\d+[.)]\s*/, "").replace(/^./, (c) => c.toUpperCase()), text: "" });
    else if (out.length) out[out.length - 1].text += `${line}\n`;
    else if (line.trim()) out.push({ title: "", text: `${line}\n` });
  }
  return out.filter((s) => s.text.trim());
}

/** Rules in the order given, those from the same words together. */
export function byQuote(rules) {
  const groups = new Map();
  for (const r of rules) groups.set(r.quote, [...(groups.get(r.quote) || []), r]);
  return [...groups].map(([quote, list]) => ({ quote, rules: list }));
}

/** What came of one thing the person asked for. "Not tested" is never dressed as done. */
export function ruling(rule) {
  if (rule.result === "not tested") return "Not tested";
  const runs = rule.runs ? `, ${rule.runs} ${rule.runs === 1 ? "run" : "runs"}` : ", watched in every run";
  return `${rule.result === "passed" ? "Did it" : "Did not"}${runs}`;
}

/** How many serious faults are known in a design as it is now: from its readings, or from a record that has only the last one. */
export const knownFaults = (build) => build.reading?.known ?? build.known_faults ?? (build.result?.review ?? build.review)?.blocking ?? 0;

/** The seller, the delivery and the budget in one or two sentences. */
export function costSays(bill) {
  if (!bill) return "";
  const { parts_ntd: parts, delivery_ntd: delivery, total_ntd: total, budget_ntd: budget, over_ntd: over, sellers, delivery_estimated: guessed } = bill;
  const from = `${sellers.length} ${sellers.length === 1 ? "seller" : "sellers"}`;
  const more = sellers.some((s) => s.at_least) ? " HS does not know how many sellers these parts come from, and each one more sends a parcel more: count on more." : "";
  return `${ntd(parts)} for the parts${sellers.length ? ` and ${guessed ? "about " : ""}${ntd(delivery)} for delivery from ${from}${guessed ? guessed === sellers.length ? ", which is an estimate" : `, of which ${guessed} ${guessed === 1 ? "is" : "are"} an estimate` : ""}` : ""}.`
    + (budget ? over ? ` That is ${ntd(over)} over your ${ntd(budget)}.` : ` That is within your ${ntd(budget)}.` : "") + more;
}

/** What a second reader made of the design: "clear", "problems", "changed" (read clean, and changed since), "unread" (asked, but it never read it) or "none" (nobody asked). */
export function reviewed(build) {
  if (build.reading?.lost && !build.reading.known) return "lost"; // HS has had readings of it and cannot find them: neither read nor unread
  if (build.reading) return build.reading.readings ? build.reading.known ? "problems" : build.reading.of_this ? "clear" : "changed" : build.reading.tried ? "unread" : "none";
  const review = build.result?.review ?? build.review;
  if (!review) return "none";
  return review.blocking == null ? "unread" : review.blocking > 0 ? "problems" : "clear";
}

/**
 * How far a design has been shown to work, in plain words. ``made`` is the opened project's own count; a card has it from the list.
 * Green is for a design with nothing that was asked for left untested. The last level, "Built and tested", is a person's to give
 * and is not given anywhere yet; when it is, it belongs first in this list. ``faults`` is the number of serious ones known, in every state;
 * ``draft`` marks a design that HS's own tests do not let through, as against one that is held back by what is known beside them.
 */
const KEPT = { reviewed: "reviewed", design: "unknown", unfinished: "problems" };

export function outcome(build, made) {
  if (build.state !== "running" && (build.reading?.lost || build.lost || build.open_points?.some((p) => p.kind === "papers"))) return { tone: "problems", label: "Papers cannot be found", faults: build.kept ? 0 : knownFaults(build) }; // what is not found is not the same as nothing found
  if (build.kept) return { tone: KEPT[build.standing?.state] ?? "unknown", label: build.standing?.says || "Not reviewed", settle: made?.project?.open.filter((o) => o.blocks).length ?? build.counts?.blocks ?? 0 };
  const faults = knownFaults(build);
  if (build.state === "running") return { tone: "running", label: "Working on it", faults };
  if (build.stage === "question") return { tone: "problems", label: "HS has a question" };
  if (build.state === "waiting") return { tone: "unknown", label: build.stage === "own_agent" ? "With your own agent" : build.stage === "session" ? "Your turn" : "Waiting", faults };
  if (build.stage === "refused") return { tone: "unknown", label: "HS does not make this" };
  const ok = build.stage !== "stopped" && build.state === "done" && (build.result?.ok ?? build.ok);
  if (!ok) return { tone: "problems", label: "Not finished", faults, draft: true };
  if (faults || (build.unfinished ?? build.open_points?.some((p) => p.blocks))) return { tone: "problems", label: "Not finished", faults };
  if (!(build.tested ?? Boolean(build.tests?.class))) return { tone: "unknown", label: "Not tested" };
  const open = made?.not_tested?.length ?? build.untested ?? 0;
  // the moments HS could try worked, but not the thing the machine is for: that is no "worked"
  if (made?.not_tested?.some((n) => n?.kind === "main_job") ?? build.main_job_untested) return { tone: "unknown", label: "Main job not tested", open };
  return { tone: open ? "partly" : "ok", label: `Worked in simulation${reviewed(build) === "clear" ? " and reviewed" : ""}`, open };
}

/** Whether a design is something to show: it worked as far as it was tried. The rest are drafts. */
export const stands = (build) => build.kept || build.state === "done" && !outcome(build).draft && !["HS has a question", "HS does not make this"].includes(outcome(build).label);

/** Where a draft was left, for the list of drafts. */
export function draftSays(build) {
  if (build.status?.says) return build.status.says;
  if (build.stage === "question") return "cannot be built as written";
  if (build.stage === "stopped") return "stopped early";
  return build.error ? "it broke off" : build.picture || build.pins?.length ? "drawn, does not work yet" : "nothing drawn yet";
}

/** Why a project is not finished: how it ended, where it ended early, and what its tests hold against it. Empty for one that worked. */
export function whyNot(build, made) {
  if (build.kept || build.state === "running" || build.stage === "question" || !outcome(build, made).draft) return { ended: [], failures: [] };
  const result = build.result || {};
  const last = [...(build.turns || [])].reverse().find((t) => t.kind === "designer_failed");
  const ended = [];
  if (build.error) ended.push(build.error);
  else if (last && !result.ok) ended.push(`The designer stopped: ${last.designer_error || "no reason given"}`);
  else if (result.submissions === 0) ended.push(`The designer used all ${result.turns ?? "its"} turns before it had a design to hand in.`);
  return { ended, failures: [...(made?.failures || []), ...(made?.gate_problems || []).map((p) => (typeof p === "string" ? p : JSON.stringify(p)))] };
}

/** The same as one list, for a tool that reads it. */
export function whatIsWrong(build, made) {
  const { ended, failures } = whyNot(build, made);
  return [...ended, ...failures];
}

const things = (n, one = "thing") => `${n} ${n === 1 ? one : `${one}s`}`;

/** What the runs showed of the machine, never more than was run. */
export function meaning(build, made) {
  const rules = made?.rules || [];
  const did = rules.filter((r) => r.result === "passed").length;
  const does = build.tests?.class === "behaviour" ? (did ? `it did ${did === rules.length ? "all" : `${did} of the`} ${rules.length} things HS could test` : null)
    : MACHINES[build.tests?.class] && `it ${MACHINES[build.tests?.class]}`;
  if (!build.result?.ok) return made?.files?.length ? "This is a draft. It does not work in HS's tests yet." : "It ended before there was a draft to show.";
  if (!does) return "The parts and files check out. HS had no test for whether this machine does its job.";
  const open = made?.not_tested?.length || 0;
  const rows = made?.measure_first || [];
  const wrong = rows.filter((r) => r.fits === false).length;
  const left = rows.filter((r) => r.measured == null).length;
  const parts = wrong ? ` ${wrong} of your measurements ${wrong === 1 ? "is" : "are"} outside what it was designed for, so it does not hold as it is.`
    : left ? ` It relies on ${things(left, "figure")} only you can measure.` : rows.length ? " Your measurements are all within what it was designed for." : "";
  const second = { problems: ` A second reader knows of ${things(knownFaults(build), "serious fault")} in it, so do not build it yet.`, clear: " A second reader found nothing that stops it.",
    lost: " It was read before, but those readings cannot be found.", changed: " It has changed since a second reader read it.", unread: " Nobody has read it a second time.", none: " Nobody has read it a second time." }[reviewed(build)];
  return `In simulation, ${does}.${open ? ` ${things(open)} you asked for ${open === 1 ? "was" : "were"} not tested.` : ""}${parts}${second}`;
}

/** The three counts a person needs before anything else: what ran and worked, what nothing was run on, what was only assumed. */
export function counts(made) {
  const rules = (made.rules || []).filter((r) => r.result !== "not tested");
  const runs = rules.length ? rules.map((r) => r.result === "passed") : (made.tested || []).map((t) => t.passed === t.runs);
  const worked = runs.filter(Boolean).length;
  return { worked, failed: runs.length - worked, untested: made.not_tested?.length || 0, assumed: (made.measure_first || []).filter((r) => r.measured == null).length };
}

export function ago(seconds, now = Date.now() / 1000) {
  const s = Math.max(0, now - seconds);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  const on = new Date(seconds * 1000);
  return day(`${on.getFullYear()}-${on.getMonth() + 1}-${on.getDate()}`);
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

/** A sum without the sending is no sum one can hold against a budget: said wherever the sum stands. */
export function noDelivery({ cost, budget_ntd: budget, parts = [] }) {
  if (!cost || cost.delivery_ntd !== null || !parts.some((p) => p.from === "buy")) return "";
  return `Delivery is not in this sum${budget && cost.total_ntd <= budget ? `, so nobody knows yet whether it stays within your NT$${Math.round(budget).toLocaleString("en-US")}` : ""}.`;
}
