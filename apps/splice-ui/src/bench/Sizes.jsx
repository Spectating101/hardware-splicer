import { useState } from "react";
import { setSizes } from "./buildsApi.js";

const FROM = { page: "from a page", measured: "measured", chosen: "chosen", guess: "a guess" };
const num = (v) => (typeof v === "number" ? Number(v.toFixed(3)).toString() : String(v ?? "?"));

/** The figures a design is made from. One is changed, everything that follows is made anew as the next version; the old one stays. */
export function Sizes({ id, found, only, onVersion, onPick }) {
  const [typed, setTyped] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [answer, setAnswer] = useState(null);
  const rows = only ? found.sizes.filter((s) => only.some((p) => s.used_by?.includes(p))) : found.sizes;
  const free = rows.filter((s) => !s.formula);
  const follows = rows.filter((s) => s.formula);
  const set = Object.fromEntries(Object.entries(typed).filter(([, v]) => v.trim() !== "").map(([k, v]) => [k, Number(v.replace(",", "."))]));
  const change = async (e) => {
    e.preventDefault();
    if (Object.values(set).some((v) => !Number.isFinite(v))) { setError("Give a figure as a number, for example 155."); return; }
    setBusy(true); setError("");
    try { setAnswer(await setSizes(id, set)); setTyped({}); } catch (err) { setError(err.message); } finally { setBusy(false); }
  };
  if (!rows.length) return only ? null : <p>No figure is written down for this design.</p>;
  if (answer) { const a = answer.answer; return <section><h3>{a.ok ? "Changed" : "Changed, and something is wrong with it"}</h3>
    <ul className="dk-plain">{[...(a.set ?? []), ...(a.follows ?? [])].map((x) => <li key={x.name}><strong>{x.what}</strong><span>{num(x.was)} to {num(x.now)} {x.unit}</span></li>)}</ul>
    {a.wrong?.length > 0 && <><h3>What is wrong now</h3><ul>{a.wrong.map((w, i) => <li key={i}>{typeof w === "string" ? w : w.says ?? JSON.stringify(w)}</li>)}</ul></>}
    <button type="button" className="wb-btn is-primary" onClick={() => onVersion(answer.id)}>Open version {answer.version}</button></section>; }
  return (
    <form className="dk-sizes" onSubmit={change}>
      {found.wrong?.length > 0 && <p className="bd-wrong">{found.wrong.join(" ")}</p>}
      <ul>{free.map((s) => <li key={s.name}><label htmlFor={`s-${s.name}`}>{s.what}<small data-is={s.from}>{FROM[s.from] ?? "where from is not said"}</small></label>
        <span><input id={`s-${s.name}`} inputMode="decimal" disabled={busy} value={typed[s.name] ?? ""} placeholder={num(s.is)} onChange={(e) => setTyped((t) => ({ ...t, [s.name]: e.target.value }))} />{s.unit}</span></li>)}</ul>
      {follows.length > 0 && <details className="bd-fold"><summary>What follows from them <span className="bd-n">{follows.length}</span></summary><ul className="dk-plain">{follows.map((s) => <li key={s.name}><strong>{s.what}</strong><span>{num(s.is)} {s.unit}</span></li>)}</ul></details>}
      {error && <p className="bd-error" role="alert">{error}</p>}
      <button type="submit" className="wb-btn is-primary" disabled={busy || !Object.keys(set).length}>{busy ? "Making it anew…" : "Make a new version with this"}</button>
      <p className="bd-quiet">{busy ? "Model, list, sum and guide are made again. That takes a minute or two." : "The version you see stays as it is."}</p>
    </form>
  );
}
