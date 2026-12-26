import { PlaceHead } from "./ide.jsx";
import { useState } from "react";
import { answerBuild, changeBuild, goOnNow, handBack, stopBuild, toOwnAgent } from "./buildsApi.js";
import { thingNames } from "./buildWords.js";
import { Standing } from "./Frame.jsx";

const count = (n, one) => `${n} ${n === 1 ? one : `${one}s`}`;

/** Why HS assumed a line, with the page it comes from where a device map gave it. */
const Why = ({ line }) => line.why ? <small>{line.why.replace(/^./, (c) => c.toUpperCase())}{line.pages?.[0] && <> <a href={line.pages[0]} target="_blank" rel="noreferrer noopener">Open the page</a></>}</small> : null;

/** One line HS assumed: its words, why it assumed them, and a place to write others. An emptied line is left out of the design. */
function Assumed({ line, value, onEdit, disabled }) {
  const [open, setOpen] = useState(false);
  const changed = value != null && value.trim() !== line.says;
  return (
    <li data-changed={changed || undefined}>
      {open ? <div className="bd-line-edit"><textarea aria-label={`Change: ${line.says}`} rows={2} value={value ?? line.says} disabled={disabled} autoFocus onChange={(e) => onEdit(e.target.value)} />
        <div><button type="button" className="bd-link" onClick={() => setOpen(false)}>Done</button><button type="button" className="bd-link" onClick={() => { onEdit(""); setOpen(false); }}>Leave it out</button>
          {changed && <button type="button" className="bd-link" onClick={() => { onEdit(null); setOpen(false); }}>Put it back</button>}</div></div>
        : <><span>{changed ? value.trim() || <s>{line.says}</s> : line.says}{changed ? <small>{value.trim() ? "Yours now" : "Left out"}</small> : <Why line={line} />}</span>
          <button type="button" className="bd-link" aria-label={`Change: ${line.says}`} disabled={disabled} onClick={() => setOpen(true)}>Change</button></>}
    </li>
  );
}

/** What HS takes a request to mean. The person's own lines stand apart from those HS assumed, and each assumed one can be changed.
    ``rest`` leaves out the sentence itself, where it stands above already. */
export function Understood({ idea, lines, onLines, disabled, rest = false }) {
  if (!idea?.understood && !idea?.lines?.length) return null;
  const said = (idea.lines || []).filter((l) => l.from === "said");
  const assumed = (idea.lines || []).filter((l) => l.from !== "said");
  const edit = (id) => (v) => { const next = { ...lines }; if (v == null) delete next[id]; else next[id] = v; onLines(next); };
  return (
    <div className="bd-understand">
      {!rest && <><h2>What HS understood</h2><p className="bd-goal">{idea.understood}</p></>}
      {idea.verdict !== "as_asked" && idea.verdict_why && <div className="bd-verdict"><p>{idea.verdict_why}</p>
        {idea.later?.length > 0 && <p className="bd-quiet">Later: {idea.later.join("; ")}.</p>}</div>}
      {said.length > 0 && <section><h3>You said</h3><ul className="bd-lines is-said">{said.map((l) => <li key={l.id}><span>{l.says}{l.asked && <small>{l.asked}</small>}</span></li>)}</ul></section>}
      {assumed.length > 0 && <section><h3>HS assumed the rest{onLines && ". Change any of it"}</h3>
        <ul className="bd-lines">{assumed.map((l) => (onLines ? <Assumed key={l.id} line={l} value={lines?.[l.id]} onEdit={edit(l.id)} disabled={disabled} />
          : <li key={l.id}><span>{l.says}<Why line={l} /></span></li>))}</ul></section>}
    </div>
  );
}

const realChanges = (idea, lines) => Object.fromEntries(Object.entries(lines).filter(([id, v]) => v.trim() !== (idea.lines || []).find((l) => l.id === id)?.says));

/** The same, on a request that is already on its way or done: a changed line starts a new version with everything else kept. */
export function ChangeIdea({ build, onOpen }) {
  const [lines, setLines] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const changed = realChanges(build.idea ?? {}, lines);
  const n = Object.keys(changed).length;
  async function send() {
    setBusy(true); setError("");
    try { onOpen((await changeBuild(build.id, changed)).id); } catch (err) { setError(err.message); setBusy(false); }
  }
  return (
    <>
      <Understood idea={build.idea} lines={lines} onLines={setLines} disabled={busy} />
      {n > 0 && <div className="bd-stop"><p>{build.state === "running" ? "This stops the design and starts it again with your change. Everything else stays." : "This designs a new version with your change. Everything else stays, and this one is kept."}</p>
        <div><button type="button" className="wb-btn is-primary" disabled={busy} onClick={send}>{busy ? "Starting…" : `Start again with ${count(n, "change")}`}</button>
          <button type="button" className="wb-btn" disabled={busy} onClick={() => setLines({})}>Forget {n === 1 ? "it" : "them"}</button></div></div>}
      {error && <p className="bd-error" role="alert">{error}</p>}
    </>
  );
}

/** What HS has to know before it starts: at most two questions, each with the answer HS would give. */
export function Questions({ build, onMoved }) {
  const { idea } = build;
  const [given, setGiven] = useState({});
  const [lines, setLines] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function send(answers) {
    setBusy(true); setError("");
    try { await answerBuild(build.id, answers, realChanges(idea, lines)); await onMoved(); } catch (err) { setError(err.message); setBusy(false); }
  }
  const own = Object.values(given).some((v) => v.trim());
  return (
    <>
      <form className="bd-questions" onSubmit={(e) => { e.preventDefault(); send(given); }}>
        {idea.questions.map((q) => {
          const choices = [q.suggest, ...(q.options || []).filter((o) => o !== q.suggest)];
          const at = given[q.id];
          return (
            <fieldset key={q.id} disabled={busy}><legend>{q.ask}</legend>
              {q.why && <p className="bd-quiet">{q.why}</p>}
              <div className="bd-choices">{choices.map((o, i) => <label key={o}><input type="radio" name={q.id} checked={at == null ? i === 0 : at === o} onChange={() => setGiven((g) => ({ ...g, [q.id]: o }))} />
                <span>{o}{i === 0 && <small>HS suggests this</small>}</span></label>)}
                <label className="is-own"><input type="radio" name={q.id} aria-label="Something else" checked={at != null && !choices.includes(at)} onChange={() => setGiven((g) => ({ ...g, [q.id]: "" }))} />
                  <input type="text" aria-label={`Your own answer: ${q.ask}`} placeholder="Something else" value={at != null && !choices.includes(at) ? at : ""} maxLength={300} onChange={(e) => setGiven((g) => ({ ...g, [q.id]: e.target.value }))} /></label></div>
            </fieldset>
          );
        })}
        <div className="bd-start"><button type="submit" className="wb-btn is-primary" disabled={busy}>{busy ? "Starting…" : own ? "Start with my answers" : "Start with these answers"}</button></div>
        {error && <p className="bd-error" role="alert">{error}</p>}
      </form>
      <Understood rest idea={idea} lines={lines} onLines={setLines} disabled={busy} />
    </>
  );
}

/** One click hands a design that is still being made to the person's own agent; HS stops first. */
export function HandOver({ build, onMoved }) {
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const [error, setError] = useState("");
  if (!build.status?.do?.includes("own_agent")) return null;
  const go = async () => {
    setBusy(true); setError("");
    try { const got = await toOwnAgent(build.id); if (got.pending) setSaid(got.says); await onMoved?.(); } catch (err) { setError(err.message); } finally { setBusy(false); }
  };
  return <div className="bd-hand-over">{said ? <p role="status">{said}</p> : <button type="button" className="wb-btn" disabled={busy} onClick={go}>{busy ? "Stopping HS and writing the job folder…" : "Stop HS and hand it to my own agent"}</button>}
    {error && <p className="bd-error" role="alert">{error}</p>}</div>;
}

function Handed({ given }) {
  const [copied, setCopied] = useState(false);
  const copy = () => navigator.clipboard?.writeText(given.paste).then(() => setCopied(true)).catch(() => {});
  return <div className="bd-handed"><p>Paste this into a terminal. It starts your own agent on this job.</p>
    <pre tabIndex={0}><code>{given.paste}</code></pre><button type="button" className="wb-btn" onClick={copy}>{copied ? "Copied" : "Copy the line"}</button>
    <p className="bd-quiet">The job is in <code>{given.folder}</code>. Bring the design back here when the agent is done.</p></div>;
}

/** What a person can do with a request where it stands now. The engine says which of these make sense (``status.do``). */
export function Actions({ build, onMoved, onAgain }) {
  const { do: can = [], kind } = build.status ?? {};
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState("");
  const [given, setGiven] = useState(null);
  const handed = build.state === "waiting" && build.stage === "own_agent";
  const act = (key, call) => async () => {
    setBusy(key); setError("");
    try { const got = await call(build.id); if (key === "own_agent" && !got.pending) setGiven(got); await onMoved(); } catch (err) { setError(err.message); } finally { setBusy(null); }
  };
  const all = [
    can.includes("hand_back") && ["hand_back", "Bring the design back", handBack, "Bringing it back…"],
    can.includes("now") && ["now", handed ? "Let HS design it instead" : kind === "waiting" ? "Try now" : "Go on with this one", goOnNow, "Starting…"],
    (can.includes("own_agent") || handed) && !given && !build.handed && ["own_agent", handed ? "Show the line to paste" : "Hand it to my own agent", toOwnAgent, "Writing the job folder…"],
    can.includes("stop") && kind === "waiting" && ["stop", "Cancel this request", stopBuild, "Cancelling…"],
  ].filter(Boolean);
  if (!all.length && !can.includes("again")) return null;
  const first = kind === "waiting" && !handed ? null : all[0]?.[0];
  return (
    <div className="bd-actions">
      <div>{all.map(([key, name, call, doing]) => <button key={key} type="button" className={`wb-btn${key === first ? " is-primary" : ""}`} disabled={Boolean(busy)} onClick={act(key, call)}>{busy === key ? doing : name}</button>)}
        {can.includes("again") && <button type="button" className={`wb-btn${all.length ? "" : " is-primary"}`} disabled={Boolean(busy)} onClick={onAgain}>{kind === "refused" ? "Ask for something else" : "Change it and start again"}</button>}</div>
      {(build.handed || given) && <Handed given={build.handed || given} />}
      {error && <p className="bd-error" role="alert">{error}</p>}
    </div>
  );
}

/** A request with no design to look at yet: what HS says of it, what it asks, and what can be done. */
export function Between({ build, versions, onMoved, onAgain, onOpen, children }) {
  const { status, idea } = build;
  const asking = status.kind === "asking" && idea?.questions?.length > 0;
  const { goal, have = [] } = build.request;
  return (
    <div className="bd-page bd-one" data-testid="project">
      <PlaceHead><h1>{build.title}</h1>{versions}<Standing of={build} /></PlaceHead>
      <div className="bd-between">
        <div className="bd-between-says"><p className="bd-goal">{asking && idea.understood ? idea.understood : status.says}</p>{asking ? idea.understood && <p>{status.says}</p> : status.next && <p className="bd-quiet">{status.next}</p>}</div>
        {!asking && <Actions build={build} onMoved={onMoved} onAgain={onAgain} />}
        {asking ? <Questions build={build} onMoved={onMoved} /> : status.kind === "waiting" || status.kind === "failed" || status.kind === "stopped" ? idea && <ChangeIdea build={build} onOpen={onOpen} /> : null}
        <section><h3>In your words</h3><p>{goal}</p>{have.length > 0 && <p className="bd-quiet">Starting from {thingNames(have).join("; ")}.</p>}</section>
        {children}
      </div>
    </div>
  );
}
