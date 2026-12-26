import { noDelivery } from "./buildWords.js";
import { Icon } from "./icons.jsx";
import { Markdown } from "./markdown.jsx";
import { brief, toMend } from "./splice.js";

/** Everything that is wrong or open, by who found it, the worst first. */
export function FaultList({ faults, chosen, onPick }) {
  const by = new Map();
  for (const f of [...faults].sort((a, b) => Boolean(b.first) - Boolean(a.first) || b.stops - a.stops)) by.set(f.by, [...(by.get(f.by) ?? []), f]);
  return <section className="dk-list" aria-label="Findings"><h2 className="dk-list-head">What was found</h2><div className="dk-list-body">
    {!faults.length && <p className="dk-none">Nothing is written down. That is not a check.</p>}
    {[...by].map(([name, rows]) => <div key={name} className="dk-group"><h3 className="dk-group-head"><strong>{name}</strong><small>{rows.length}</small></h3>
      <ul>{rows.map((f) => <li key={f.key}><button type="button" className="dk-join" data-drawn="" data-state={f.stops ? "refused" : "open"} aria-pressed={chosen === f.key} onClick={() => onPick(f.key)}><i className="dk-mark" aria-hidden="true">{f.stops ? "!" : "?"}</i><span>{brief(f.says, 90)}</span></button></li>)}</ul></div>)}</div></section>;
}

/** The same as a table: what it is, what it is about, who found it. The worst first. */
export function FaultTable({ faults, model, chosen, onPick, onSettle = null }) {
  const rows = [...faults].sort((a, b) => Boolean(b.first) - Boolean(a.first) || b.stops - a.stops);
  const about = (f) => f.on.map((k) => (model.devices.find((d) => d.key === k) ?? model.parts.find((x) => x.key === k))?.name).filter(Boolean);
  if (!rows.length) return <p className="ide-none">Nothing is written down as wrong or open. That is not a check.</p>;
  return <table className="ide-table"><thead><tr><th scope="col">What</th><th scope="col">On</th><th scope="col">Found by</th><th scope="col"><span className="sr-only">Do</span></th></tr></thead>
    <tbody>{rows.map((f) => { const on = about(f); return <tr key={f.key} data-on={chosen === f.key || undefined} onClick={() => onPick(f.key)}>
      <td><i className={`dk-flag${f.stops ? " is-stop" : ""}`} aria-hidden="true">{f.stops ? "!" : "?"}</i><button type="button" aria-pressed={chosen === f.key} onClick={(e) => { e.stopPropagation(); onPick(f.key); }}>{brief(f.says, 170)}</button></td>
      <td>{on[0]}{on.length > 1 && <small> and {on.length - 1} more</small>}</td><td>{["Can wait", "Settle before you build", "Settle before you buy"].includes(f.by) ? "The design's own notes" : f.by}</td><td>{onSettle && toMend([f]) ? <button type="button" className="ide-act" title="It goes to whoever works on this, who mends it or says why it stays" onClick={(e) => { e.stopPropagation(); onSettle(f); }}>Settle it</button> : f.stops ? "Settle first" : "Can wait"}</td></tr>; })}</tbody></table>;
}

/** One finding in full, with the parts it is about and what to do. */
export function FaultSheet({ fault, model, onPick, onClose, onPanel }) {
  const on = fault.on.map((k) => model.devices.find((d) => d.key === k) ?? model.parts.find((p) => p.key === k)).filter(Boolean);
  const place = { open: ["overview", "All open points"], buy: ["buy", "The check before I buy"], tests: ["tests", "All tests and reviews"], parts: ["parts", "Parts and cost"] }[fault.step];
  return (
    <div className="dk-sheet" data-testid="fault-sheet">
      <header className="dk-sheet-head"><i className={`dk-flag${fault.stops ? " is-stop" : ""}`} aria-hidden="true">{fault.stops ? "!" : "?"}</i><div><h2>{fault.stops ? "To settle before you buy or build" : "Open, and can wait"}</h2><p>{fault.by}</p></div><button type="button" className="wb-btn" aria-label="Close" onClick={onClose}><Icon name="close" size={14} /></button></header>
      <div className="dk-sheet-body">
        <p>{fault.says}</p>
        {(fault.gets != null || fault.stands != null) && <dl className="dk-facts"><div><dt>Arrives</dt><dd>{fault.gets ?? "not known"} {fault.unit}</dd></div><div><dt>Allowed</dt><dd>{fault.stands ?? "not known"} {fault.unit}</dd></div></dl>}
        {fault.more && <Markdown text={fault.more} />}{fault.what && <p>{fault.what}</p>}
        {fault.instead && <section><h3>What to do</h3><p>{fault.instead}</p></section>}
        {fault.first && <button type="button" className="bd-link" onClick={() => onPanel("joins")}>See the joins and HS&apos;s sum</button>}
        {(on.length > 0 || !fault.first && fault.step !== "parts") && <section><h3>It is about</h3>{on.length ? <ul className="dk-plain">{on.map((x) => <li key={x.key}><button type="button" className="bd-link" onClick={() => onPick(x.key)}>{x.name}</button></li>)}</ul> : <p>It does not say which part.</p>}</section>}
        {fault.source && <p className="bd-quiet">{fault.source}</p>}
        {place && <button type="button" className="bd-link" onClick={() => onPanel(place[0])}>{place[1]}</button>}
      </div>
    </div>
  );
}

/** What the reader before buying says against one of HS's own checks. An answer without that field, from before it was asked for, speaks against all of them where it is serious. */
const SPOKEN = { Joins: "joins", Wiring: "wiring", Fit: "fit", Tests: "tests" };
export function against(name, wrong = []) {
  return wrong.filter((w) => w.by === "Claude" && (w.against ? w.against === (SPOKEN[name] ?? "wiring") : ["danger", "stops"].includes(w.harm)));
}

const INSTEAD = { not_asked: ["none", "nobody has looked whether a finished product does this"], none_found: ["open", "none was found by whoever designed it"], unseen: ["open", "one is named, but HS has not seen its page"], answered: ["open", "looked at; you decide"] };
const MARK = { fault: "refused", open: "open", done: "fits", none: "none" };

/** The checks of this design, each with where it stands and the way to it. A check that did not run says so. */
export function Checks({ faults, check, wiring, bill, made, rows, onPanel, onStep, onPick, onMend, judged }) {
  const n = (by, stops) => faults.filter((f) => f.by === by && (stops == null || f.stops === stops)).length;
  const pins = n("Wiring, by the makers' figures", true);
  const held = (wiring?.parts ?? []).filter((p) => p.wired).length; // connections at parts HS knows nothing of are no check
  const tests = made.project ? made.project.tests : null;
  const worked = tests ? tests.filter((t) => t.result === "passed").length : (made.tested ?? []).filter((t) => t.passed === t.runs).length;
  const reader = faults.filter((f) => f.by === "Second reader").length;
  const reviews = made.project?.reviews?.length ?? 0;
  const lost = faults.some((f) => f.lost);
  const money = (v) => `NT$${Math.round(v).toLocaleString("en-US")}`;
  const main = faults.find((f) => f.first);
  const sum = made.project;
  const over = sum?.budget_ntd ? sum.cost.total_ntd - sum.budget_ntd : 0;
  const broken = (what) => (judged?.checks ?? []).find((c) => c.what === what && c.state === "broke")?.says; // HS's own check broke: red, never "not known"
  const list = [
    ...(main ? [["What you asked for", "fault", "the main thing was not tested", () => onPick(main.key)]] : []),
    ["Joins", broken("Joins") ? "fault" : !rows.length ? "none" : rows.some((r) => r.state === "refused") ? "fault" : rows.every((r) => r.state === "fits") ? "done" : "open", broken("Joins") ?? (rows.length ? [rows.some((r) => r.state === "drawn") && `${rows.filter((r) => r.state === "drawn").length} in the design, none measured`, rows.filter((r) => r.state === "reckoned").length && `${rows.filter((r) => r.state === "reckoned").length} hold by the figures`, rows.some((r) => !["fits", "reckoned", "drawn"].includes(r.state)) && `${rows.filter((r) => !["fits", "reckoned", "drawn"].includes(r.state)).length} of ${rows.length} not shown to fit`].filter(Boolean).join(", ") : "nothing written down"), () => onStep("joins")],
    ["Wiring", wiring?.broke || broken("Wiring") ? "fault" : !wiring ? "none" : pins ? "fault" : wiring.connections && held || wiring.ask ? "open" : "none", wiring?.broke ?? broken("Wiring") ?? (!wiring ? "not checked here" : !wiring.connections ? "no connections are written down, so no pin was checked" : !held ? `${wiring.connections} connections are written down; HS knows the pins of none of these parts, so nothing was checked` : `${wiring.connections} connections. HS knows the pins of ${held} ${held === 1 ? "part" : "parts"} in them: ${wiring.wrong} wrong there${wiring.ask ? `, ${wiring.ask} to find out` : ""}. The others it cannot judge`), null],
    // what HS measured or ran itself after the last change: solids against each other, each circuit and board
    ...(judged?.checks ?? []).filter((c) => !["Tests", "Wiring", "Joins"].includes(c.what)).map((c) => [c.what, { clear: "done", faults: "fault", broke: "fault" }[c.state] ?? "open", c.says, null]),
    ["Tests", broken("Tests") || faults.some((f) => f.stops && ["HS's tests", "A test of the design"].includes(f.by)) ? "fault" : worked ? "open" : "none", broken("Tests") ?? (worked ? `${worked} worked in simulation or by figures` : "nothing was tested"), () => onPanel("tests")],
    ["Second reader", reader || lost ? "fault" : check?.read_by ? check.wrong.length ? "fault" : "open" : reviews ? "open" : "none", !reader && check?.read_by ? `read it before buying, ${check.wrong.length} found` : reader ? `${reader} known and not mended` : lost ? "its readings cannot be found" : reviews ? `read ${reviews === 1 ? "once" : `${reviews} times`}` : "nobody, as far as this page knows", () => onPanel("tests")],
    [sum && noDelivery(sum) ? "Cost without delivery" : "Cost with delivery", (bill?.over_ntd ?? over) > 0 ? "fault" : bill || sum ? "open" : "none", bill ? `${bill.sellers?.some((s) => s.at_least) ? "at least " : ""}${money(bill.total_ntd)}${bill.over_ntd > 0 ? `, ${money(bill.over_ntd)} over your budget` : ""}` : sum ? `${money(sum.cost.total_ntd)}${over > 0 ? `, ${money(over)} over your budget` : ""}, as its own list counts it. ${noDelivery(sum)}`.trim() : "delivery is not counted", () => onPanel("parts")],
    ...(made.buy_instead ? [["Buy it finished", ...(INSTEAD[made.buy_instead.state] ?? INSTEAD.not_asked), () => onPanel("overview")]] : []),
    ["Before I buy", check ? check.wrong.length ? "fault" : check.read_by && !check.not_checked?.length ? "done" : "open" : "none", check ? `${check.wrong.length} to put right${check.not_checked?.length ? `, ${check.not_checked.length} it could not settle` : ""}` : `HS has not opened the shops' pages for this version${reviews ? "; what readers did stands under Second reader" : ""}`, () => onPanel("buy")],
  ];
  // a tick beside a finding that says otherwise would be a wrong yes
  const own = ["Joins", "Wiring", "Tests", ...(judged?.checks ?? []).map((c) => c.what)];
  const shown = list.map(([name, state, says, go]) => {
    const said = own.includes(name) && state === "done" ? against(name, check?.wrong) : [];
    return said.length ? [name, "open", `${says}. The reader before buying says otherwise: ${said[0].title}`, () => onPanel("buy")] : [name, state, says, go];
  });
  return <><ul className="dk-rows">{shown.map(([name, state, says, go]) => <li key={name}><button type="button" disabled={!go} onClick={go ?? undefined}><i className="dk-mark dk-check" data-state={MARK[state]} aria-hidden="true">{state === "fault" ? "!" : state === "done" ? <Icon name="tick" size={12} /> : ""}</i><span><strong>{name}</strong><small title={says}>{says}</small></span>{go && <Icon name="chevron" size={14} />}</button></li>)}</ul>
    {onMend && <div className="dk-mend"><button type="button" className="wb-btn is-primary" onClick={onMend}>Have this settled</button><span className="bd-quiet">What was found goes to whoever works on it, point by point.</span></div>}</>;
}
