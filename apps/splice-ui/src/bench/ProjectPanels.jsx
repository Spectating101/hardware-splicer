import { useState } from "react";
import { Icon } from "./icons.jsx";
import { Markdown } from "./markdown.jsx";
import { sendMeasured } from "./buildsApi.js";
import { StartingFrom } from "./DeviceMap.jsx";
import { billSays, byQuote, costSays, counts, glance, inTheirWords, meaning, knownFaults, outcome, priceSays, ruling, sectionsOf, size, thingNames, whyNot } from "./buildWords.js";
import { Actions, ChangeIdea } from "./Idea.jsx";
import { obstacles, whyPrice } from "./obstacles.js";
import { READS } from "./projectLinks.js";
import { Faults, SecondReader, BuyInstead, StillOpen } from "./Reading.jsx";
import { Wiring } from "./Wiring.jsx";

const sentence = (t = "") => `${t[0]?.toUpperCase() ?? ""}${t.slice(1).replace(/\.$/, "")}.`;
const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

function PartRows({ rows, own }) {
  return (
    <div className="wb-table-scroll"><table className="wb-table bd-parts">
      <colgroup><col /><col className="is-qty" /><col className="is-cost" /></colgroup>
      <thead><tr><th scope="col">Part</th><th scope="col" className="num">Qty</th><th scope="col" className="num">{own ? "Cost" : "NT$ each"}</th></tr></thead>
      <tbody>{rows.map((r, i) => (
        <tr key={i}>
          <th scope="row">{r.name}
            <small>{r.says ?? (r.reused ? r.thing ? `Out of ${/^(?:an?|the|my) /i.test(r.thing) ? "" : "your "}${r.thing}` : r.donor_name || r.donor || "a donor HS does not name" : [r.maker, r.part_number].filter(Boolean).join(" "))}
              {r.link && <> <a href={r.link} target="_blank" rel="noreferrer noopener">Shop page</a></>}</small>
            {r.needed && <small className="bd-needed">No product found, and it does not work without this part. Find it for sale before you buy the rest.</small>}
            {r.price?.look && <small className="bd-needed">{r.price.look}</small>}
            {r.price?.why && r.price.state !== "found" && <small>{whyPrice(r.price.why)}</small>}</th>
          <td className="num">{r.qty}</td>
          {own ? <td className="bd-own">{!r.yours ? "find one, test it first" : r.yours === true ? "yours, test it first" : r.yours}</td>
            : r.old && r.unit_ntd == null ? <td className="num"><small className="bd-price">comes with the device</small></td> : <td className="num">{r.unit_ntd == null ? "unknown" : r.unit_ntd.toLocaleString()}<small className={`bd-price is-${r.price?.state ?? "not_checked"}`}>{priceSays(r)}</small></td>}
        </tr>))}</tbody></table></div>
  );
}

/** What stands between a draft and a finished design: a few plain groups, each opening on its own points. */
export function InTheWay({ failures, open = false }) {
  return <div className="bd-way">{obstacles(failures).map((g) => (
    <details key={g.key} open={open || undefined}>
      <summary><strong>{g.title}</strong><span>{g.count} {g.todo}</span></summary>
      <ul>{g.items.map((x, i) => <li key={i}>{x.name && <strong>{x.name}</strong>}<span>{x.says}{x.more > 0 && ` ${x.more} more like it.`}
        {x.link && <> <a href={x.link} target="_blank" rel="noreferrer noopener">Shop page</a></>}</span></li>)}</ul>
    </details>))}</div>;
}

/** What it costs to have it all in the house: by seller with the delivery, held against the budget, and where a parcel could be saved. */
function Bill({ bill }) {
  if (!bill?.sellers.length) return null;
  const { sellers, no_shop: loose, elsewhere } = bill;
  const ntd = (v) => `NT$${v.toLocaleString()}`;
  return (
    <>
      <details className="bd-fold"><summary>By seller <span className="bd-n">{sellers.length}</span></summary>
        <div className="wb-table-scroll"><table className="wb-table bd-parts"><thead><tr><th scope="col">Seller</th><th scope="col" className="num">Parts</th><th scope="col" className="num">Delivery</th></tr></thead>
          <tbody>{sellers.map((s, i) => <tr key={i}><th scope="row">{s.shop}{s.name && <small>{s.name}</small>}<small>{count(s.parts, "part")}{s.at_least && ". HS does not know whether they are all from one seller"}</small></th>
            <td className="num">{ntd(s.parts_ntd)}</td><td className="num">{ntd(s.delivery_ntd)}{s.estimated && <small className="bd-price is-estimate">{s.at_least ? "an estimate, at least" : "an estimate"}</small>}</td></tr>)}
            {loose.parts > 0 && <tr><th scope="row">No shop yet<small>{count(loose.parts, "part")}, at a guessed price</small></th><td className="num">{ntd(loose.parts_ntd)}</td><td className="num"><small>not counted</small></td></tr>}</tbody></table></div>
        {bill.delivery_estimated > 0 && <p className="bd-quiet">{bill.basis}.</p>}</details>
      {elsewhere.length > 0 && <section><h3>One parcel less</h3><p className="bd-quiet">HS saw these at a seller who is on the list already.</p>
        <ul>{elsewhere.map((e) => <li key={e.part}>{e.part}: {ntd(e.ntd)} at {e.name || e.shop}, saves about {ntd(e.saves_ntd)}. {e.link && <a href={e.link} target="_blank" rel="noreferrer noopener">Shop page</a>}</li>)}</ul></section>}
    </>
  );
}

/** What comes out of things people already have, and what has to be bought. A reused part has no price; it has a test to pass. */
export function Parts({ parts }) {
  if (!parts.rows.length) return <p className="bd-quiet">There is no parts list yet.</p>;
  const mine = parts.rows.filter((r) => r.reused && r.yours !== false);
  const find = parts.rows.filter((r) => r.reused && r.yours === false);
  const old = parts.rows.filter((r) => r.old);
  const buy = parts.rows.filter((r) => !r.reused && !r.old);
  return (
    <>
      {parts.other && <p className={parts.other.total_ntd === parts.total_ntd ? "bd-quiet" : "bd-error"}>This version has two parts lists. The one below has {count(parts.rows.length, "line")} and comes to NT${parts.total_ntd.toLocaleString("en-US")}; the one that HS's tests read has {parts.other.lines} and comes to NT${parts.other.total_ntd.toLocaleString("en-US")}.{parts.other.total_ntd !== parts.total_ntd && " HS does not know which is right."}</p>}
      {(buy.length > 0 || parts.total_ntd > 0) && <>
        {parts.bill?.sellers.length > 0 && <p className={parts.bill.over_ntd ? "bd-wrong" : undefined}><strong>{parts.bill.sellers.some((s) => s.at_least) ? "At least " : parts.bill.delivery_estimated ? "About " : ""}NT${parts.bill.total_ntd.toLocaleString()} with delivery.</strong> {costSays(parts.bill)}</p>}
        <p><strong>NT${parts.total_ntd.toLocaleString()} {parts.bill?.sellers.length ? "for the parts" : "in all"}{old.length > 0 && ", old devices included"}{parts.unpriced ? `, not counting ${count(parts.unpriced, "part")} without a price` : ""}.</strong> {parts.says ?? billSays(parts)}</p>{parts.warns && <p className="bd-error">{parts.warns}</p>}</>}
      {mine.length > 0 && <section><h3>From your own things <span className="bd-n">{mine.length}</span></h3><PartRows rows={mine.map((r) => ({ ...r, yours: r.yours ?? true }))} own /></section>}
      {find.length > 0 && <section><h3>To find second-hand <span className="bd-n">{find.length}</span></h3><p className="bd-quiet">These come out of things you did not say you have.</p><PartRows rows={find} own /></section>}
      {old.length > 0 && <section><h3>Out of old devices <span className="bd-n">{old.length}</span></h3>{old.some((r) => r.unit_ntd != null) && <p className="bd-quiet">The price is what such a device was reckoned to cost.</p>}<PartRows rows={old} /></section>}
      {buy.length > 0 && <section><h3>To buy <span className="bd-n">{buy.length}</span></h3><PartRows rows={buy} /></section>}
      <Bill bill={parts.bill} />
    </>
  );
}

/** The figures the design assumed about the person's own parts: they measure, HS says whether the design still holds. */
function Measure({ build, rows, onMeasured, onRedo }) {
  const [typed, setTyped] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = (r) => `${r.owned} ${r.what}`;
  const values = rows.filter((r) => (typed[key(r)] ?? "").trim() !== "").map((r) => ({ owned: r.owned, what: r.what, value: Number(typed[key(r)].replace(",", ".")) }));
  const wrong = rows.filter((r) => r.fits === false);
  const names = thingNames(build.request.have);
  const things = [...new Set(rows.map((r) => r.owned))].map((owned) => ({ owned, rows: rows.filter((r) => r.owned === owned),
    name: names[Number(String(owned).split("-")[1]) - 1] || rows.find((r) => r.owned === owned).thing }));
  async function check(e) {
    e.preventDefault();
    if (values.some((v) => !Number.isFinite(v.value))) { setError("Give each measurement as a number, for example 2.3."); return; }
    setBusy(true); setError("");
    try { await sendMeasured(build.id, values); setTyped({}); await onMeasured(); } catch (err) { setError(err.message); } finally { setBusy(false); }
  }
  return (
    <form className="bd-measure" onSubmit={check}>
      <p>The design uses parts of your own things. Nobody has measured them yet, so it assumed these figures.</p>
      {things.map((t) => <details key={t.owned} open={things.length === 1 || t.rows.some((r) => r.fits === false) || undefined}>
        <summary>{t.name}: {t.rows.every((r) => r.measured != null) ? "all measured" : `${t.rows.filter((r) => r.measured == null).length} to measure`}</summary>
      <ul>{t.rows.map((r) => (
        <li key={key(r)}>
          <label htmlFor={`m-${key(r)}`}>{sentence(r.what).slice(0, -1)}</label>
          <div className="bd-measure-row"><input id={`m-${key(r)}`} inputMode="decimal" value={typed[key(r)] ?? ""} placeholder={r.measured ?? ""} disabled={busy}
            aria-describedby={`h-${key(r)}`} onChange={(e) => setTyped((t) => ({ ...t, [key(r)]: e.target.value }))} /><span>{r.unit}</span>
            {r.measured != null && <strong className={r.fits ? "is-in" : "is-out"}>{r.fits ? `You measured ${r.measured}. It fits.` : `You measured ${r.measured}. The design cannot use that.`}</strong>}</div>
          <p id={`h-${key(r)}`} className="bd-quiet">Works from {r.works_from} to {r.works_to} {r.unit}; assumed {r.assumed}. {sentence(r.how)}</p>
        </li>))}</ul></details>)}
      {error && <p className="bd-error" role="alert">{error}</p>}
      <div className="bd-start"><button type="submit" className="wb-btn" disabled={busy || !values.length}>{busy ? "Checking…" : "Check my measurements"}</button>
        {wrong.length > 0 && <button type="button" className="wb-btn is-primary" onClick={onRedo}>Redesign with my measurements</button>}</div>
    </form>
  );
}

/** What the machine must do, under the words it comes from. Words that gave many rules (thirteen buttons) are said once. */
export function Rules({ rules, ruled = false }) {
  return <ul className="bd-rules">{byQuote(rules).map((group) => (
    <li key={group.quote}><q>{group.quote}</q>
      <ul>{group.rules.map((r, i) => (
        <li key={i} data-result={r.result}><span>{sentence(r.says)}{r.assumed && <small className="bd-n"> HS assumed this.</small>}</span>{ruled && <span className="bd-ruling">{ruling(r)}</span>}
          {ruled && r.result !== "passed" && r.why && <span className="bd-quiet">{sentence(r.why)}</span>}</li>))}</ul></li>))}</ul>;
}

/** The design beside real products. Whatever stands out is shown with the designer's reason, first; what is in line folds away. */
function Beside({ beside }) {
  if (!beside) return null;
  const odd = beside.lines.filter((x) => x.verdict !== "in line" && x.verdict !== "matched" && x.verdict !== "unknown");
  const rest = beside.lines.filter((x) => !odd.includes(x));
  return (
    <>
      {beside.follows && <p>It follows the {beside.follows}. {beside.why}</p>}
      {odd.length > 0 && <ul className="bd-untested">{odd.map((x) => <li key={x.says}><span>{sentence(x.says)}</span>
        <span className="bd-quiet">{x.reason ? `The designer's reason: ${x.reason}` : "No reason given."}</span></li>)}</ul>}
      {rest.length > 0 && <details><summary>{count(rest.length, "other comparison")}</summary><ul>{rest.map((x) => <li key={x.says}>{sentence(x.says)}{x.verdict === "unknown" && " (not known)"}</li>)}</ul></details>}
      <p className="bd-quiet">These are sizes and weights. Whether it looks good is yours to say.</p>
    </>
  );
}

/** Understood in five seconds: how much ran and worked, how much nothing was run on, how much was only assumed. Then why. */
export function Tests({ build, made, onPanel }) {
  const c = counts(made);
  const ran = c.worked + c.failed;
  const hands = sectionsOf(inTheirWords(made.test_first, build.request.have));
  const failures = [...made.failures, ...made.gate_problems.map((f) => (typeof f === "string" ? f : JSON.stringify(f)))];
  return (
    <>
      <dl className="bd-counts">
        {knownFaults(build) > 0 && <div data-is="failed"><dt>serious {knownFaults(build) === 1 ? "fault" : "faults"} known</dt><dd>{knownFaults(build)}</dd></div>}
        {c.failed > 0 && <div data-is="failed"><dt>did not work</dt><dd>{c.failed}</dd></div>}
        <div data-is={ran && !c.untested && !c.failed && !failures.length && !knownFaults(build) ? "all" : undefined}><dt>ran and worked</dt><dd>{c.worked}</dd></div>
        <div data-is={c.untested ? "open" : undefined}><dt>not tested</dt><dd>{c.untested}</dd></div>
        <div data-is={c.assumed ? "open" : undefined}><dt>{c.assumed === 1 ? "figure" : "figures"} assumed</dt><dd>{c.assumed}</dd></div>
      </dl>
      {failures.length > 0 && <section><h3>What stands in the way</h3><InTheWay failures={failures} />
        <details className="bd-raw"><summary>As HS wrote it for the designer</summary><ul className="wb-problems">{failures.map((f, i) => <li key={i}>{f}</li>)}</ul></details></section>}
      {knownFaults(build) > 0 && <SecondReader build={build} />}
      <section><h3>Not tested</h3>
        {made.not_tested.length ? <ul className="bd-untested">{made.not_tested.map((n, i) => <li key={i}><q>{n.quote}</q><span>{n.why}</span></li>)}</ul>
          : <p>{build.tests?.class && ran ? "Nothing you asked for was left out." : "What the machine must do was not tested."}</p>}</section>
      {(hands.length > 0 || c.assumed > 0) && <section><h3>Check with your own hands before you power it</h3>
        {c.assumed > 0 && <p>{count(c.assumed, "figure")} about your own things {c.assumed === 1 ? "was" : "were"} assumed. <button type="button" className="bd-link" onClick={() => onPanel?.("steps")}>Measure them first</button></p>}
        {hands.length === 1 ? <Markdown text={hands[0].text} /> : hands.map((h, i) => <details key={i} className="bd-fold"><summary>{h.title || "Before you start"}</summary><Markdown text={h.text} /></details>)}</section>}
      {!knownFaults(build) && <SecondReader build={build} />}
      {ran > 0 && <details className="bd-fold"><summary>{made.rules?.length ? "Everything it was asked to do, one by one" : "Everything that ran, one by one"}</summary>
        {made.rules?.length ? <Rules rules={made.rules} ruled />
          : <div className="wb-table-scroll"><table className="wb-table"><thead><tr><th scope="col">Situation</th><th scope="col" className="num">Runs that worked</th></tr></thead>
            <tbody>{made.tested.map((t) => <tr key={t.name}><th scope="row">{sentence(t.name).slice(0, -1)}</th><td className={`num${t.passed < t.runs ? " is-bad" : ""}`}>{t.passed} of {t.runs}</td></tr>)}</tbody></table></div>}</details>}
      {made.beside && <details className="bd-fold"><summary>Beside real products</summary><Beside beside={made.beside} /></details>}
    </>
  );
}

/** Every file by what it is. A document is read here; the rest are taken away. */
export function Files({ store, bundle, files, names, onRead }) {
  const kinds = [["document", "Documents"], ["model", "3D models"], ["board", "Circuit board"], ["firmware", "Firmware"], ["circuit", "Circuit"], ["drawing", "Pictures and drawings"], ["data", "Data"]];
  if (!files.length) return <p className="bd-quiet">There are no files yet.</p>;
  const short = (path) => path.replace(/^design\//, "");
  return <>{bundle && <a className="wb-btn is-primary bd-all" href={bundle} download><Icon name="download" size={14} /> Download everything</a>}{kinds.map(([kind, label]) => {
    const rows = files.filter((f) => f.kind === kind);
    return rows.length > 0 && <section key={kind}><h3>{label}</h3><ul className="bd-files">{rows.map((f) => { const name = names?.get(f.path);
      return <li key={f.path}>{onRead && READS.test(f.path) ? <button type="button" className="bd-link" onClick={() => onRead(f.path)}>{name ?? short(f.path)}</button> : <span>{name ?? short(f.path)}</span>}
        <span className="mono">{size(f.bytes)}</span><a href={store.url(f.path)} download aria-label={`Download ${short(f.path)}`}><Icon name="download" size={14} /></a></li>; })}</ul></section>;
  })}</>;
}

/** Whom the design learned from: products HS found on their own pages, and what they do well. */
function LearnedFrom({ research, form }) {
  if (!research?.ran) return null;
  return (
    <details className="bd-fold"><summary>Designs it learned from</summary>
      <ul className="bd-learned">{research.products.map((p) => (
        <li key={p.name}><a href={p.size_from || p.seen_at} target="_blank" rel="noreferrer">{p.name}</a>
          {p.size_mm && <span className="mono"> {p.size_mm.join(" x ")} mm</span>}<p>{p.why}</p></li>))}</ul>
      {research.lessons.length > 0 && <><h3>What the good ones do</h3>
        <ul>{research.lessons.map((q) => <li key={q.says}>{q.says}{q.basis === "opinion" && <span className="bd-quiet"> (the researcher's opinion)</span>}</li>)}</ul></>}
      {form && <Markdown text={form} />}
    </details>
  );
}

/** The first thing a person reads: where it stands, what it was asked to be, and one line on each of the other parts. */
export function Overview({ build, made, onPanel, onAgain, onMoved, onOpen }) {
  const { ended, failures } = whyNot(build, made);
  const goes = glance(build, made);
  const { goal, have } = build.request;
  const rows = [["parts", "Parts and cost"], ["steps", "Build steps"], ["tests", "Tests"], ["files", "Files"]];
  const failed = outcome(build, made).label === "Not finished"; // HS's own tests, or what is known beside them
  const points = build.open_points ?? [];
  const passes = failed && !outcome(build, made).draft;
  const waits = build.state === "waiting"; // it goes on by itself from the draft it has
  const together = build.status?.kind === "working_together"; // whoever works on it says where it stands
  const acts = build.status && !together && (failed || waits);
  return (
    <>
      {!together && <p className="bd-says">{passes && points.length ? "Not finished. HS's own tests found nothing wrong, but they do not see everything." : acts ? build.status.says : meaning(build, made)}</p>}
      <StillOpen points={points.filter((p) => p.kind !== "fault" || !build.reading).map((p) => ({ ...p, says: inTheirWords(p.says, build.request.have), next: inTheirWords(p.next, build.request.have) }))} />
      <BuyInstead answer={made.buy_instead} now={made.parts?.bill?.total_ntd} />
      {knownFaults(build) > 0 && <section className="bd-wrong"><h3>{count(knownFaults(build), "serious fault")} known</h3><p>{build.reading?.says ?? "A second reader found them; HS's own tests did not."}</p>
        {build.reading && <Faults reading={{ ...build.reading, earlier: [] }} />}
        <button type="button" className="bd-link" onClick={() => onPanel("tests")}>Read what it found</button></section>}
      {ended.length > 0 && !build.status && <section className="bd-wrong"><h3>Why it ended</h3>{ended.map((w) => <p key={w}>{w}</p>)}</section>}
      {failures.length > 0 && <section className="bd-stands"><h3>What stands in the way</h3><InTheWay failures={failures} /></section>}
      {!knownFaults(build) && build.reading && build.files !== 0 && made.files.length > 0 && <p className="bd-quiet">{build.reading.says}</p>}
      {build.move_says && <p className="bd-quiet">{build.move_says}</p>}
      {acts ? <Actions build={build} onMoved={onMoved} onAgain={onAgain} /> : failed && !together && <button type="button" className="wb-btn is-primary" onClick={onAgain}>Change it and try again</button>}
      {made.files.length > 0 && <ul className="bd-goes">{rows.map(([key, name]) => <li key={key}><button type="button" onClick={() => onPanel(key)}>
        <strong>{name}</strong><span>{goes[key]}</span><Icon name="chevron" size={14} /></button></li>)}</ul>}
      <section><h3>What you asked for</h3>
        {goal.length > 260 ? <details className="bd-asked"><summary><span>{goal.slice(0, 220).replace(/\s+\S*$/, "")}…</span></summary><p>{goal}</p></details> : <p>{goal}</p>}
        <StartingFrom have={have} maps={build.maps} /></section>
      {build.idea?.lines?.length > 0 && <details className="bd-fold"><summary>What HS understood by it <span className="bd-n">{build.idea.lines.filter((l) => l.from !== "said").length} assumed</span></summary><div className="bd-inside"><ChangeIdea build={build} onOpen={onOpen} /></div></details>}
      {build.claude_says && <section><h3>What it took of your plan</h3><p>{build.claude_says}</p></section>}
      {!acts && !failed && !together && <button type="button" className="bd-link" onClick={onAgain}>Start a new version from this request</button>}
    </>
  );
}

/** The steps. What must be measured or tested first stands above them, folded, with how much there is of it. */
export function Steps({ build, made, reload, onRedo, drawn }) {
  const rows = made.measure_first || [];
  const left = rows.filter((r) => r.measured == null).length;
  const wrong = rows.some((r) => r.fits === false);
  const words = (text) => inTheirWords(text, build.request.have);
  return (
    <>
      {rows.length > 0 && <details className="bd-fold" id="bd-measure" open={wrong || undefined}><summary>Measure these before you cut or buy <span className="bd-n">{left ? `${left} left` : "all measured"}</span></summary>
        <Measure build={build} rows={rows} onMeasured={reload} onRedo={() => onRedo(rows)} /></details>}
      {made.test_first && <details className="bd-fold"><summary>Test these before you power it</summary><Markdown text={words(made.test_first)} /></details>}
      {made.assembly ? <div id="bd-steps"><Markdown text={words(made.assembly)} /></div> : <p className="bd-quiet">There are no assembly steps yet.</p>}
      {!drawn && <Wiring wiring={made.wiring} hasBoard={made.files.some((f) => f.path.endsWith(".kicad_pcb"))} />}
      <LearnedFrom research={made.research} form={made.form} />
      {made.decisions && <details className="bd-fold"><summary>Why it reuses or buys each part</summary><Markdown text={words(made.decisions)} /></details>}
    </>
  );
}
