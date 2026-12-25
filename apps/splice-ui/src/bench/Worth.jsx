import { useCallback, useEffect, useState } from "react";
import "./worth.css";
import { getWorth, lookWorth, setHour, wishWorth } from "./buildsApi.js";

const full = (v) => Math.abs(Math.round(v)).toLocaleString("en-US");
const minus = (v) => (Math.round(v) < 0 ? "−" : "");
/** A figure or a range in NT$, the way a price is written. */
export const money = (r) => (r == null ? "not known" : typeof r === "number" ? `${minus(r)}NT$${full(r)}` : Math.round(r[0]) === Math.round(r[1]) ? `${minus(r[0])}NT$${full(r[0])}` : `${minus(r[0])}NT$${full(r[0])} to ${minus(r[1])}${full(r[1])}`);
const hours = (r) => (r ? (r[0] === r[1] ? `${+r[0].toFixed(1)} h` : `${+r[0].toFixed(1)} to ${+r[1].toFixed(1)} h`) : "not said");
const day = (d) => (d ? new Date(`${d}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(d.slice(0, 4) === String(new Date().getFullYear()) ? {} : { year: "numeric" }) }) : null);
const upper = (t = "") => t.replace(/^./, (c) => c.toUpperCase());
const BASIS = { seen: "seen", told: "told, not checked by HS", estimate: "an estimate" };
export const ASK = "Find out what this is worth and write it into design/worth.json (hs-job help worth has the form): what finished ones sell for, new and used, each with page, price and day; who asked for one or bought one; the hours of each step. Look it up, leave out what you do not find, change nothing in the design, and tell me in two sentences what you found.";

/** Where a figure comes from: its page and its day. Without one it says so. */
function From({ row }) {
  const when = day(row.on);
  return <span className="wo-from">{row.link ? <a href={row.link} target="_blank" rel="noreferrer noopener">{when ? `Page, ${when}` : "Page"}</a> : when ?? "no page"}{row.doubt ? ", HS saw the price, not that it is this" : row.basis && row.basis !== "seen" && `, ${BASIS[row.basis]}`}</span>;
}

/** A figure that is only an estimate looks like one wherever it stands. */
function Money({ is, basis }) {
  const rough = basis === "estimate";
  return <span className={rough ? "wo-money is-rough" : "wo-money"} title={rough ? "An estimate" : undefined}>{rough && is != null ? "about " : ""}{money(is)}</span>;
}

/** The two figures the answer rests on, each opening to its pages. */
function Rests({ row, onParts }) {
  const making = /^(Making|Mending|Each)/.test(row.what);
  return <div className="wo-rest"><dt>{row.what}</dt><dd><strong><Money is={row.ntd} basis={row.basis} /></strong>{row.adds && <span>{row.adds}</span>}
    <small>{making ? <button type="button" className="bd-link" onClick={onParts}>{row.basis === "estimate" ? "From the parts list, some of it guessed" : "From the parts list"}</button> : row.from.slice(0, 3).map((f) => <span key={f.link ?? f.item} title={f.item}>{row.from.length > 1 && `${f.item.split(/[,(]/)[0]}: `}<From row={f} /></span>)}</small></dd></div>;
}

function Left({ answer }) {
  const { left, cost, price, hours: h, yardstick, fee } = answer;
  if (!left.one.ntd && !left.ten.ntd) return null;
  const most = left.at_most ? "at most " : "";
  const one = left.one_is_for === "request";
  const cols = [["one", one ? "One, for the one who asks" : "One", [cost.point, cost.point], h.first, one ? "" : most], ["ten", "Each of ten", cost.each_of_ten, h.each_of_ten, most]].filter(([k]) => left[k].ntd);
  const end = (range, only) => (range == null ? "–" : only ? `${only}${money(range[1])}` : money(range));
  return <section><h3>If you make it to sell</h3>
    <table className="wo-table"><thead><tr><td />{cols.map(([k, name]) => <th key={k} scope="col">{name}</th>)}</tr></thead>
      <tbody>
        <tr><th scope="row">Costs</th>{cols.map(([k, , c]) => <td key={k}><Money is={c} basis={cost.basis} /></td>)}</tr>
        <tr><th scope="row">Work</th>{cols.map(([k, , , t]) => <td key={k}>{hours(t)}</td>)}</tr>
        <tr className="is-sum"><th scope="row">Left</th>{cols.map(([k, , , , m]) => <td key={k}>{end(left[k].ntd, m)}</td>)}</tr>
        {cols.some(([k]) => left[k].an_hour) && <tr><th scope="row">For an hour</th>{cols.map(([k, , , , m]) => <td key={k}>{end(left[k].an_hour, m)}</td>)}</tr>}
      </tbody></table>
    <p className="bd-quiet">{[cost.at_least && `The cost can still grow: ${cost.delivery_open || `no price yet for ${cost.unpriced[0]}`}.`, cost.again_unknown.length > 0 && left.ten.ntd && `Not in it for ten: nine more of ${cost.again_unknown.join(", ")}.`,
      price.at_most && left.ten.ntd && "Nobody was seen paying these prices; they are asked.", left.ten.ntd && (fee.share == null ? "What the place where you sell keeps is not taken off." : `${Math.round(fee.share * 100)}% for ${fee.where || "the shop"} is taken off.`)].filter(Boolean).join(" ")}</p>
    {left.needs_ntd && price.ntd && left.needs_ntd > price.ntd[1] && <p>To earn {yardstick.link ? <a href={yardstick.link} target="_blank" rel="noreferrer noopener">{yardstick.says}</a> : yardstick.says}, NT${yardstick.ntd} an hour, each of ten has to fetch <strong>{money(left.needs_ntd)}</strong>.</p>}
    {answer.moves && <p>What changes this most is {answer.moves.figure}: {answer.moves.tried ? "a fifth more or less moves" : "its range moves"} what is left between {money(answer.moves.left[0])} and {money(answer.moves.left[1])}, with an hour at NT${yardstick.ntd}.</p>}
  </section>;
}

const Fold = ({ name, n, children }) => <details className="bd-fold"><summary>{name}{n != null && <> <span className="bd-n">{n}</span></>}</summary>{children}</details>;

function Costs({ answer, onParts }) {
  const { cost, hours: h } = answer;
  return <Fold name={answer.kind === "make" ? "What one costs" : "What mending costs"}><dl className="wo-sum">
    <dt><button type="button" className="bd-link" onClick={onParts}>Parts</button></dt><dd><Money is={cost.parts} basis={cost.basis} />{cost.estimated_ntd > 0 && <small>NT${full(cost.estimated_ntd)} of it guessed</small>}</dd>
    <dt>Delivery</dt><dd><Money is={cost.delivery} basis={cost.delivery_estimated ? "estimate" : "seen"} />{cost.listed && !cost.listed.delivery && <small>not in the sum under Parts and cost, NT${full(cost.listed.ntd)}</small>}</dd>
    {cost.tools[1] > 0 && <><dt>Tools, once</dt><dd><Money is={cost.tools} />{cost.once.length > 0 && <small>{cost.once.join(", ")}</small>}</dd></>}
    {cost.one && <><dt>In all</dt><dd><Money is={[cost.point, cost.point]} basis={cost.basis} />{Math.round(cost.one[0]) !== Math.round(cost.one[1]) && <small>HS reckons with {money(cost.one)}: {[cost.estimated_ntd > 0 && "a guess can be a quarter off", cost.from.some((q) => q.now != null) && "a page asks another price today", cost.delivery[1] > cost.delivery[0] && "more parcels may come"].filter(Boolean).join(", ")}</small>}</dd></>}
    {cost.from.filter((q) => q.now != null).map((q) => <div key={q.name} className="wo-own"><dt>Price changed</dt><dd>{q.name}: {money(q.ntd)} on the list, {money(q.now)} on its page<small><From row={q} /></small></dd></div>)}
    <dt>Work</dt><dd>{h.first ? <>{hours(h.first)}, then {hours(h.again)} for a later one<small>says {h.by}</small></> : "Nobody has said how long it takes"}{h.first && h.untimed.length > 0 && <small>no time given for: {h.untimed.join(", ")}</small>}</dd>
    {cost.own.map((o) => <div key={o.thing} className="wo-own"><dt>Your {o.thing.replace(/^(an?|the|my|your) /i, "")}</dt><dd>costs you nothing{o.brings ? <>; others ask <Money is={o.brings} basis={o.basis} /> for one like it</> : "; what it would bring is not known"}
      {o.from.map((f) => <small key={f.link}><From row={f} /></small>)}{o.listed && <small>{o.listed.says}, {o.listed.where}, {day(o.listed.on)}</small>}</dd></div>)}
  </dl></Fold>;
}

const DOES = { all: "", part: "does part of it", none: "does not do it" };
function Finds({ price }) {
  const rows = price.rows.filter((r) => r.counts);
  if (!rows.length) return null;
  return <Fold name="What others cost" n={rows.length}><ul className="wo-list">{rows.map((r) => <li key={r.link ?? r.item}><strong>{r.item}</strong>
    <span><Money is={r.ntd} />{r.delivery_ntd ? <> and {r.delivery_said ? "" : "about "}{money(r.delivery_ntd)} delivery</> : ", delivery free"}. {[upper(r.condition ?? "") , r.price_is === "sold" ? `${r.sold} sold` : "asked", r.variant && `"${r.variant}"`, DOES[r.does], r.old && "an old price"].filter(Boolean).join(", ")}. <From row={r} /></span>
    {r.lacks && <small>It lacks: {r.lacks.replace(/\.$/, "")}.</small>}{r.more && <small>It does more: {r.more.replace(/\.$/, "")}.</small>}{r.note && <small>{upper(r.note)}.</small>}{r.with?.map((w) => <small key={w.link}>With it: {w.item}, {money(w.ntd)}. <From row={w} /></small>)}{r.doubt && <small>Its page calls it: {r.page_name}</small>}{r.quote && <small>The page says: {r.quote}</small>}</li>)}</ul></Fold>;
}

const KIND = { request: "asked", sold: "sold", waiting: "waiting" };
function Wanted({ demand }) {
  return <section><h3>Who wants it</h3><p>{demand.says}.</p>
    {demand.signs.length > 0 && <Fold name="The signs" n={demand.signs.length}><ul className="wo-list">{demand.signs.map((s) => <li key={s.link}><strong>{s.says}</strong>
      <span>{[KIND[s.is], s.pays_ntd && `${s.is === "request" ? "offers" : "at"} ${money(s.pays_ntd)}`, s.open === false && "closed now", s.rivals > 0 && `${s.rivals} others answered`, s.does === "part" && "something like it", s.where === "abroad" && "abroad"].filter(Boolean).join(", ")}. <From row={s} /></span>
      {s.quote && <small>The page says: {s.quote}</small>}</li>)}</ul></Fold>}
    {!demand.signs.length && demand.looked.length > 0 && <p className="bd-quiet">Looked at: {demand.looked.join("; ")}.</p>}</section>;
}

/** What an hour of the person's own counts for, in every project. Without a figure hours stay hours. */
function Hour({ rate, yardstick, onSet }) {
  const [text, setText] = useState(rate ? String(rate) : "");
  const save = (e) => { e.preventDefault(); const n = Number(text); if (text.trim() === "" ? rate != null : n > 0 && n !== rate) onSet(text.trim() === "" ? null : n); };
  return <form className="wo-hour" onSubmit={save}><label htmlFor="wo-hour">An hour of your work counts NT$</label><input id="wo-hour" inputMode="numeric" value={text} placeholder="nothing" onChange={(e) => setText(e.target.value.replace(/[^\d.]/g, ""))} onBlur={save} />
    {rate == null && <p className="bd-quiet">Until you set it, hours are shown as hours. Whether it pays to sell is held to {yardstick.says}, NT${yardstick.ntd}.</p>}</form>;
}

/** What a project is worth: one answer, the two figures it rests on, and everything behind them one press away. */
export function Worth({ id, turn, onParts, onAsk }) {
  const [answer, setAnswer] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const load = useCallback((signal) => getWorth(id, signal).then((a) => { setAnswer(a); setError(""); }).catch((err) => { if (!signal?.aborted) setError(err.status === 404 ? "This engine is from before HS could say what a thing is worth." : err.message); }), [id]);
  useEffect(() => { const stop = new AbortController(); load(stop.signal); return () => stop.abort(); }, [load, turn]);
  const run = (name, call) => { setBusy(name); setError(""); return call().catch((err) => setError(err.message)).finally(() => setBusy("")); };
  if (!answer) return error ? <p className="bd-error" role="alert">{error}</p> : <p className="bd-quiet">Adding it up…</p>;
  const { verdict: v, demand, hours: h, price, left_out: out, way } = answer;
  const missing = !price.rows.some((r) => r.counts) || !h.first || answer.kind === "make" && demand.level === "not_looked";
  return <div className="wo" data-testid="worth" data-verdict={v.is}>
    <section className="wo-head"><h3>{v.title}</h3><p>{v.says}</p>
      {v.because.length > 0 && <dl className="wo-two">{v.because.map((b) => <Rests key={b.what} row={b} onParts={onParts} />)}</dl>}
      {v.next && <p><strong>Find out next.</strong> {v.next}</p>}
      {(answer.not_opened > 0 || missing && onAsk) && <p className="wo-do">
        {answer.not_opened > 0 && <button type="button" className="wb-btn" disabled={Boolean(busy)} onClick={() => run("look", () => lookWorth(id).then(setAnswer))}>{busy === "look" ? "Opening the pages…" : `Open the ${answer.not_opened === 1 ? "page" : `${answer.not_opened} pages`} named`}</button>}
        {missing && onAsk && <button type="button" className="wb-btn" disabled={Boolean(busy)} onClick={() => run("ask", () => onAsk(ASK))} title="Whoever works on this project looks it up. It takes some minutes of their allowance.">Have it looked up</button>}</p>}
      {error && <p className="bd-error" role="alert">{error}</p>}{answer.broken && <p className="bd-error">{upper(answer.broken)}</p>}</section>
    {answer.kind === "make" && answer.for !== "own" && <Left answer={answer} />}
    {(answer.kind === "make" || demand.signs.length > 0) && <Wanted demand={demand} />}
    <Costs answer={answer} onParts={onParts} />
    <Finds price={price} />
    {answer.for !== "own" && <Fold name="Before you sell one, ask" n={way.ask.length}><ul className="wo-list">{way.ask.map((a) => <li key={a.ask}><strong>{a.ask}</strong><span>{a.whom}{a.link && <> <a href={a.link} target="_blank" rel="noreferrer noopener">The law</a></>}</span></li>)}</ul>
      {way.unsaid.length > 0 && <p className="bd-quiet">Nobody has said whether it has {way.unsaid.map((u) => ({ radio: "a radio", mains: "a mains plug", battery: "a battery" })[u]).join(", ")}.</p>}</Fold>}
    {out.length > 0 && <Fold name="Not counted, and why" n={out.length}><ul className="wo-list">{out.map((o, i) => <li key={i}><strong>{o.link ? <a href={o.link} target="_blank" rel="noreferrer noopener">{o.item}</a> : o.item}</strong><span>{upper(o.why)}.</span></li>)}</ul></Fold>}
    <Hour key={answer.rate_ntd_h ?? "none"} rate={answer.rate_ntd_h} yardstick={answer.yardstick} onSet={(n) => run("hour", () => setHour(n).then(() => load()))} />
    <p className="bd-quiet">{answer.from_version ? `The finds were written for version ${answer.from_version}. ` : ""}{answer.claim_boundary}</p>
  </div>;
}

/** The line on the page of a new project: what can be said of a wish before anybody has looked. */
export function WorthLine({ goal, have, live }) {
  const [says, setSays] = useState("");
  const words = goal.trim().length > 11 ? "yes" : "";
  const things = JSON.stringify(have.map(({ name, kind }) => ({ name, ...(kind ? { kind } : {}) })));
  useEffect(() => {
    if (!live || (!words && things === "[]")) { setSays(""); return undefined; }
    const stop = new AbortController();
    const wait = setTimeout(() => wishWorth(words, JSON.parse(things), stop.signal).then((a) => setSays(a.says)).catch(() => { /* an engine from before this has none */ }), 400);
    return () => { clearTimeout(wait); stop.abort(); };
  }, [words, things, live]);
  return says ? <p className="bd-quiet" data-testid="worth-line">{says}</p> : null;
}
