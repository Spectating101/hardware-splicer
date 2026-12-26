import { useCallback, useEffect, useState } from "react";
import { besideUrl, checkBeforeBuying, getBuyCheck } from "./buildsApi.js";
import { READS } from "./projectLinks.js";

import { About } from "./deskContext.jsx";

const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const HARMS = [["danger", "Can hurt somebody or start a fire"], ["stops", "Will not work or not go together"], ["money", "Money spent for nothing"], ["delay", "Costs time"], [null, "Seen by HS's rules"]];
const when = (at) => { const [day, time] = at.split(" "); return `${new Date(`${day}T00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" })}, ${time}`; };
const minutes = (since) => { const m = Math.floor((Date.now() / 1000 - since) / 60); return m < 1 ? "just now" : `${count(m, "minute")} ago`; };

function Where({ f, files, onRead }) {
  const { says, link, file } = f.where;
  const paper = file && files.find((x) => (x.path === file || x.path.endsWith(`/${file}`)) && READS.test(x.path));
  return <>{link ? <a href={link} target="_blank" rel="noreferrer noopener">{says}</a> : paper ? <button type="button" className="bd-link" onClick={() => onRead(paper.path)}>{says}</button> : says}
    {f.words && <q>{f.words}</q>}{!f.found_again && <em>HS did not find these words again, so look yourself.</em>}</>;
}

function Wrong({ f, files, onRead }) {
  return (
    <details open={f.harm === "danger" || undefined}>
      <summary><strong>{f.title}</strong></summary>
      <div className="bd-buy-more">
        {f.name && <span className="bd-quiet">{f.name}</span>}<About says={f.title} />
        {f.what && <p>{f.what}</p>}
        <dl>
          <div><dt>Seen</dt><dd><Where f={f} files={files} onRead={onRead} /></dd></div>
          {f.instead && <div><dt>Instead</dt><dd>{f.instead}</dd></div>}
          {f.costs && <div><dt>Costs</dt><dd>{f.costs}</dd></div>}
        </dl>
        {f.sure !== "certain" && f.by && !/^HS/.test(f.by) && <p className="bd-quiet">Likely, not certain.</p>}
        {f.claude_thinks && <p className="bd-quiet">The reader looked at this part too and thinks it is right: {f.claude_thinks}</p>}
        {f.also?.map((a) => <p key={a} className="bd-quiet">HS's rules say of this part too: {a}</p>)}
      </div>
    </details>
  );
}

const says = (n, one, many) => (n ? `${n} ${n === 1 ? one : many}` : null);

/** Each bought part's shop photograph with our own model of it from the same angle. What differs in looks alone is told as that; what the design counts on comes first. */
function Beside({ id, at, looks = [], none }) {
  const drawn = looks.filter((l) => l.picture), not = looks.filter((l) => !l.picture);
  if (!looks.length) return none ? <p className="bd-quiet">No part was held beside its shop's photo: {none}</p> : null; // an answer from before this has neither
  const rank = (l) => (l.differs.some((d) => d.matters === "yes") ? 0 : l.same === "no" ? 1 : l.same === null ? 2 : 3);
  const told = [says(drawn.filter((l) => l.same === "no").length, "differs", "differ"), says(drawn.filter((l) => l.same === "yes").length, "looks the same", "look the same"), says(drawn.filter((l) => l.same === null).length, "could not be told", "could not be told")].filter(Boolean).join(", ");
  return (
    <section aria-label="Our model beside the shop's photos"><h4>Our 3D model beside the shop's photos</h4>
      {drawn.length > 0 && <p>{count(drawn.length, "part")}: {told}.{not.length > 0 && <strong> {count(not.length, "part")} could not be held beside a photo.</strong>}</p>}
      <div className="bd-beside">{[...drawn].sort((a, b) => rank(a) - rank(b)).map((l) => (
        <figure key={l.part}>
          <a href={besideUrl(id, l.picture, at)} target="_blank" rel="noreferrer"><img src={besideUrl(id, l.picture, at)} alt={`${l.name}: the shop's photo, and our model from the same angle`} loading="lazy" width="852" height="466" /></a>
          <figcaption><strong>{l.name}</strong>
            {l.differs.length > 0 ? <ul>{l.differs.map((d) => <li key={d.what} className={d.matters === "yes" ? "is-real" : undefined}>{d.what}{d.matters === "yes" ? <em>The design counts on this{d.why ? `: ${d.why}` : "."}</em> : d.matters === "no" ? null : <em>Whether it matters is open{d.why ? `: ${d.why}` : "."}</em>}</li>)}</ul>
              : <span className="bd-quiet">{l.same === "yes" ? "The reader sees no difference in form." : l.why}</span>}</figcaption>
        </figure>))}</div>
      {not.length > 0 && <details><summary>Which could not, and why</summary><ul className="bd-buy-list">{not.map((l) => <li key={l.part}><strong>{l.name}</strong><span className="bd-quiet">{l.why}</span></li>)}</ul></details>}
    </section>
  );
}

function Answer({ id, check, files, onRead }) {
  const { wrong, not_checked: open, may_fail: risks, look } = check;
  return (
    <>
      <h3>{wrong.length ? `${count(wrong.length, "thing")} to put right before you buy` : check.read_by ? "The reader found nothing wrong, which is not a promise" : "The rules found nothing, and nobody has read it"}</h3>
      {HARMS.map(([harm, title]) => [title, wrong.filter((f) => f.harm === harm)]).filter(([, rows]) => rows.length).map(([title, rows]) => (
        <section key={title}><h4>{title}</h4><div className="bd-way">{rows.map((f, i) => <Wrong key={i} f={f} files={files} onRead={onRead} />)}</div></section>))}
      <Beside id={id} at={check.at} looks={check.looks} none={check.no_photos} />
      {open.length > 0 && <details open={open.length < 6 || undefined}><summary>{count(open.length, "thing")} could not be checked</summary>
        <ul className="bd-buy-list">{open.map((u, i) => <li key={i}><strong>{u.what}</strong><span className="bd-quiet">{u.why}</span></li>)}</ul></details>}
      {risks.length > 0 && <section><h4>Most likely to make it fail{check.read_by && check.may_fail_by && !/guide/i.test(check.may_fail_by) ? "" : ", by its own guide"}</h4>
        <div className="bd-way">{risks.map((r, i) => <details key={i}><summary><strong>{r.what}</strong></summary><div className="bd-buy-more">{r.why && <p>{r.why}</p>}
          {r.test && <dl><div><dt>Try first</dt><dd>{r.test}</dd></div>{r.costs && <div><dt>Costs</dt><dd>{r.costs}</dd></div>}</dl>}</div></details>)}</div></section>}
      {look.length > 0 && <details><summary>{count(look.length, "thing")} HS's rules cannot judge</summary><ul className="bd-buy-list">{look.map((s) => <li key={s}>{s}</li>)}</ul></details>}
    </>
  );
}

/**
 * The last look before money is spent: the rules, the shop pages, and a fresh reader that takes both beside the design.
 * It spends the owner's plan, so it never starts by itself. An answer belongs to the version it read and says when that has changed.
 */
export function BuyCheck({ id, files, onRead }) {
  const [seen, setSeen] = useState(null);
  const [error, setError] = useState("");
  const look = useCallback((call, signal) => call(id, signal).then((s) => { if (!signal?.aborted) { setSeen(s); setError(""); } }).catch((err) => { if (!signal?.aborted) setError(err.message); }), [id]);
  useEffect(() => {
    const stop = new AbortController();
    setSeen(null);
    look(getBuyCheck, stop.signal);
    return () => stop.abort();
  }, [look]);
  const going = seen?.going;
  useEffect(() => {
    if (!going) return undefined;
    const stop = new AbortController();
    const timer = setInterval(() => look(getBuyCheck, stop.signal), 5000);
    return () => { clearInterval(timer); stop.abort(); };
  }, [Boolean(going), look]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!seen) return error ? <p className="bd-error" role="alert">{error}</p> : <p className="bd-quiet">Looking for an earlier check…</p>;
  const { check, changed, claude, failed, older } = seen;
  return (
    <section className="bd-buy" aria-label="Check before I buy">
      {check ? <p className="bd-quiet">Checked {when(check.at)}. {check.read_by ? `HS held the parts against their shop pages, and a fresh reader read the design (${check.read_by}).` : "Only HS's rules looked at it."}</p>
        : !going && <p>Before you spend money: HS holds every part against its shop page and draws our 3D model beside the shop's photo, and a fresh reader reads the whole design for mistakes.</p>}
      {check && changed && <p className="bd-wrong"><strong>The project has changed since then.</strong> What stands here is about the older design. Check it again before you buy.</p>}
      {check && !check.read_by && <p className="bd-wrong"><strong>Nobody read it.</strong> {check.why_not_read} Most mistakes are found by reading, so this is not enough to buy on.</p>}
      {!check && older && <p className="bd-quiet">An older version was checked on {when(older.at)}{older.wrong ? `, with ${count(older.wrong, "thing")} to put right` : ""}. This one was not.</p>}
      {going ? <p role="status">Checking, begun {minutes(going.since)}: HS {going.does}. The whole check takes about fifteen to twenty minutes. You can leave this page.</p>
        : <div className="bd-buy-go"><button type="button" className={`wb-btn${check && !changed && check.read_by ? "" : " is-primary"}`} onClick={() => look(checkBeforeBuying)}>{check ? "Check it again" : "Check before I buy"}</button>
          <span className="bd-quiet">{claude ? `No reader can read just now: ${claude} Only the rules would look, and they see few of the mistakes.` : "About fifteen to twenty minutes, on your own plan. Nothing is bought."}</span></div>}
      {failed && !going && <p className="bd-error" role="alert">The last check did not end: {failed}</p>}
      {error && <p className="bd-error" role="alert">{error}</p>}
      {check && <Answer id={id} check={check} files={files} onRead={onRead} />}
    </section>
  );
}
