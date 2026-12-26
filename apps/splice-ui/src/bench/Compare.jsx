import { useEffect, useState } from "react";
import { getMade } from "./buildsApi.js";
import { differs } from "./lists.js";

const HOW = { new: ["+", "new"], gone: ["−", "gone"], changed: ["~", "changed"] };
const IS = { passed: "holds", failed: "fails", not_tested: "not tested" };
const ntd = (v) => (v == null ? "?" : `NT$${Math.round(v).toLocaleString("en-US")}`);
const each = (r) => (r ? `${r.qty > 1 ? `${r.qty} × ` : ""}${ntd(r.ntd)}` : "");
/** What of a changed row is another than before. */
const changes = ({ was, now }) => [was.qty !== now.qty || was.ntd !== now.ntd ? null : was.link !== now.link ? "another shop page" : was.name !== now.name ? `was called: ${was.name}` : null].filter(Boolean).join("");

/** This version held against another of the same request. ``versions``: the oldest first; ``onPick``: lights a part up in the model. */
export function Compare({ versions, id, made, onPick }) {
  const at = versions.findIndex((v) => v.id === id);
  const [other, setOther] = useState(versions[at > 0 ? at - 1 : versions.length - 1]?.id === id ? versions[0].id : versions[at > 0 ? at - 1 : versions.length - 1].id);
  const [was, setWas] = useState(null); const [error, setError] = useState("");
  useEffect(() => { const stop = new AbortController(); setWas(null); setError(""); getMade(other, stop.signal).then((m) => { if (!stop.signal.aborted) setWas(m); }).catch((e) => { if (!stop.signal.aborted) setError(e.message); }); return () => stop.abort(); }, [other]);
  const d = was && differs(was, made);
  const more = d && d.cost[0] != null && d.cost[1] != null ? Math.round(d.cost[1] - d.cost[0]) : null;
  return <div className="ide-compare"><header><strong>Version {at + 1}</strong> against <select aria-label="Against which version" value={other} onChange={(e) => setOther(e.target.value)}>{versions.map((v, i) => (v.id === id ? null : <option key={v.id} value={v.id}>Version {i + 1}</option>))}</select>
    {d && <><span>{ntd(d.cost[1])}{more ? <b data-more={more > 0 || undefined}>{more > 0 ? "+" : "−"}{Math.abs(more).toLocaleString("en-US")}</b> : null}</span><span>{d.count[1]} parts{d.count[1] !== d.count[0] && `, were ${d.count[0]}`}</span></>}</header>
    {error && <p className="bd-error" role="alert">{error}</p>}{!d && !error && <p className="ide-none" role="status">Opening it…</p>}
    {d && !d.parts.length && !d.tests.length && <p className="ide-none">The parts and the tests are the same. What changed is in the model, the program or the papers.</p>}
    {d?.parts.length > 0 && <table className="ide-table is-plain"><thead><tr><th scope="col">Part</th><th scope="col">Before</th><th scope="col">Now</th></tr></thead><tbody>{d.parts.map((p, i) => <tr key={i} data-how={p.how} onClick={() => p.now && onPick(p.name)}>
      <td><i className="ide-how" aria-label={HOW[p.how][1]}>{HOW[p.how][0]}</i>{p.now ? <button type="button" onClick={(e) => { e.stopPropagation(); onPick(p.name); }}>{p.name}</button> : p.name}{p.how === "changed" && changes(p) && <small> {changes(p)}</small>}</td><td>{each(p.was)}</td><td>{each(p.now)}</td></tr>)}</tbody></table>}
    {d?.tests.length > 0 && <table className="ide-table is-plain"><thead><tr><th scope="col">Test</th><th scope="col">Before</th><th scope="col">Now</th></tr></thead><tbody>{d.tests.map((t) => <tr key={t.says}><td>{t.says}</td><td>{t.was ? IS[t.was] ?? t.was : "was not there"}</td><td data-is={t.now}>{IS[t.now] ?? t.now}</td></tr>)}</tbody></table>}</div>;
}
