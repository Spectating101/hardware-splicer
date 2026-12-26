import { useCallback, useEffect, useRef, useState } from "react";
import { getSession, sayTo, sessionDo, stopBuild, whoWorks } from "./buildsApi.js";
import { useSilence } from "./answering.js";
import { Icon } from "./icons.jsx";
import { Markdown } from "./markdown.jsx";
import { shortName } from "./splice.js";

/** The work going on in a project, followed: who works on it, what it does now, and what was said. Null where the engine has none. */
export function useSession(id, onChanged) {
  const [session, setSession] = useState(null);
  const changed = useRef(null);
  const tell = useRef(onChanged);
  tell.current = onChanged;
  const look = useCallback((signal) => getSession(id, signal).then((s) => {
    if (signal?.aborted) return s;
    setSession(s);
    if (changed.current !== null && s.changed !== changed.current) tell.current?.();
    changed.current = s.changed ?? null;
    return s;
  }), [id]);
  useEffect(() => {
    const stop = new AbortController();
    let timer;
    changed.current = null;
    const go = () => look(stop.signal).then((s) => { if (!stop.signal.aborted) timer = setTimeout(go, s.state === "working" ? 2000 : 10000); })
      .catch((err) => { if (!stop.signal.aborted && err.status !== 404) timer = setTimeout(go, 10000); }); // an engine without sessions is asked once
    go();
    return () => { stop.abort(); clearTimeout(timer); };
  }, [look]);
  return [session, look];
}

const SMALL = ["change", "file", "told"];
/** What was said stands as it is; the many small changes between two sentences are one line that opens. */
export function gathered(says) {
  const out = [];
  for (const s of says) {
    if (!SMALL.includes(s.kind)) { out.push(s); continue; }
    const last = out.at(-1);
    if (last?.many) last.many.push(s); else out.push({ n: `m${s.n}`, many: [s] });
  }
  return out;
}

const time = (at) => (at ? new Date(at * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false }) : "");
const BY = { person: "You", hs: "HS" };

/** The last thing whoever works on it has said, in full: an answer that asks something must not have to be looked for. What was said before the design changed
 * stands under what is so now (``old``), and says that it is from before. */
export function LastSaid({ session, now = null, old = false }) {
  const last = (session?.says ?? []).filter((s) => s.by === "agent" && s.kind === "say").at(-1);
  if (!last || session.state === "working") return null;
  const since = session.says.some((s) => ["file", "change"].includes(s.kind) && s.at > last.at); // what was said then can name a sum that is no longer so
  if (since !== old) return null;
  return <section className="dk-last"><h3>{session.who?.say ?? "Who works on it"} says <time>{time(last.at)}</time></h3>{since && <p className="bd-quiet">The design has changed since this was said{now != null && `. It now comes to NT$${now.toLocaleString("en-US")} with delivery`}.</p>}<Markdown text={last.text} /></section>;
}

/** The strip at the foot: what is being done now, and a sentence to whoever works on it, about the thing that is chosen. */
export function Talk({ id, session, look, answer, about, onAbout, onKept, onStopped, testing = false, designing = false }) {
  const silence = useSilence();
  const [text, setText] = useState("");
  const [chosen, setChosen] = useState(null); // open while somebody is at work or has asked something, until the person closes it
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [held, setHeld] = useState(null); // said while HS tests, and sent when it has
  const [without, setWithout] = useState(null); // the chosen thing somebody does not mean
  const list = useRef(null);
  const whole = useRef(null);
  const says = session?.says ?? [];
  const asked = session?.first === "asked" && session.state === "waiting"; // salvage, buy or build: answered, and nothing is drawn before the person has said go on
  const open = chosen ?? (session?.state === "working" || asked);
  useEffect(() => { if (open && list.current) list.current.scrollTop = list.current.scrollHeight; }, [open, says.length]); // the list only: the page stays where the person reads
  useEffect(() => { if (asked) whole.current?.scrollIntoView?.({ block: "end" }); }, [asked]); // a question with two buttons has to be seen, on a phone too
  const go = useRef(null);
  useEffect(() => { if (!testing && held) go.current?.(held); }, [testing, held]);
  const tested = useRef(testing);
  useEffect(() => { if (tested.current && !testing) look()?.catch?.(() => {}); tested.current = testing; }, [testing]); // eslint-disable-line react-hooks/exhaustive-deps -- how the tests ended is said in the conversation
  if (!session) return null;
  const meant = about && without !== about.name ? about : null;
  const act = async (call) => { setBusy(true); setError(""); try { await call(); await look(); return true; } catch (err) { setError(err.message); return false; } finally { setBusy(false); } };
  // nobody has to choose before they can speak: the first that is ready stands there, and is told to begin with the first word
  const offered = session.who?.id ?? session.choices?.find((c) => c.ready !== false)?.id ?? "";
  const send = (words, of) => act(async () => { if (!session.who && offered) await whoWorks(id, offered); await sayTo(id, words, of); });
  const say = async (e) => {
    e.preventDefault();
    const words = text.trim();
    if (!words) return;
    if (testing) { setHeld({ words: [held?.words, words].filter(Boolean).join("\n"), of: meant }); setText(""); } // nobody can begin while HS tests what was kept; the words wait here
    else if (await send(words, meant)) setText("");
  };
  go.current = async (h) => { setHeld(null); if (!await send(h.words, h.of)) setText((t) => [h.words, t].filter(Boolean).join("\n")); };
  const working = session.state === "working"; const gone = silence !== null;
  const kept = says.at(-1)?.by === "hs" && [...says].reverse().find((x) => x.kind === "state")?.text; // the last word on what was kept, until somebody says something again
  const none = session.choices?.length > 0 && !session.choices.some((c) => c.ready);
  const nobody = designing ? "HS is designing it alone. How far it is stands beside the work." : `Nobody is at work on it.${none ? ` ${session.choices[0].why ?? ""}` : ""}`;
  return (
    <section ref={whole} className="dk-talk" data-open={open || undefined} data-rest={working ? undefined : ""} aria-label="The work on it">
      {open && <ol ref={list} className="dk-said">{gathered(says).map((s) => (s.many ? <li key={s.n} data-by="changes"><time>{time(s.many.at(-1).at)}</time><details><summary>{s.many.length === 1 ? s.many[0].text : `${s.many.length} changes`}</summary><ul>{s.many.map((x) => <li key={x.n}>{x.text}</li>)}</ul></details></li>
        : <li key={s.n} data-by={s.by}><time>{time(s.at)}</time><div><strong>{BY[s.by] ?? session.who?.say ?? "Who works on it"}</strong>{s.by === "agent" ? <Markdown text={s.text} /> : <p>{s.text}</p>}{s.about?.name && <button type="button" className="bd-link" onClick={() => onAbout?.(s.about.name)}>{s.about.name}</button>}</div></li>))}</ol>}
      <div className="dk-now"><div className="dk-now-line"><i data-is={gone ? "gone" : testing ? "working" : session.state} aria-hidden="true" /><p role={gone ? "alert" : "status"}>{gone ? `HS stopped answering at ${silence}.` : working ? session.now || "At work." : testing ? "HS is testing what you kept. That takes one to three minutes; the design stays here." : asked ? "Salvage, buy or build? Read the answer, then say whether it goes on." : session.state === "waiting" ? session.waiting?.says ?? session.now ?? (!session.unkept && /^Kept/.test(kept || "") ? kept : "It is your turn.") : session.unkept ? "Changed, and not kept yet." : nobody}</p></div><div className="dk-now-do">
        {session.choices?.length > 0 && <label><span>Who works on it</span><select value={offered} disabled={busy} onChange={(e) => act(() => whoWorks(id, e.target.value))}>{!offered && <option value="">Nobody is ready</option>}{session.choices.map((c) => <option key={c.id} value={c.id} disabled={c.ready === false} title={c.why ?? undefined}>{c.say}</option>)}</select></label>}
        {says.length > 0 && <button type="button" className="wb-btn" aria-expanded={open} onClick={() => setChosen(!open)}>{open ? "Hide what was said" : "What was said"}</button>}
        {asked && <><button type="button" className={`wb-btn${answer === "buy" ? "" : " is-primary"}`} disabled={busy} onClick={() => act(() => sayTo(id, answer === "buy" ? "Build it anyway: go on and design it." : "Go on with what you propose."))}>{answer === "buy" ? "Build it anyway" : "Go on with it"}</button><button type="button" className={`wb-btn${answer === "buy" ? " is-primary" : ""}`} disabled={busy} onClick={() => act(async () => { await stopBuild(id); onStopped?.(); })}>Stop here</button></>}
        {session.unkept && !working && !asked && <><button type="button" className="wb-btn" disabled={busy} onClick={() => act(() => sessionDo(id, "check"))}>Have HS look at it</button><button type="button" className="wb-btn" disabled={busy} onClick={() => act(() => sessionDo(id, "drop"))}>Back to the kept version</button>
          <button type="button" className="wb-btn is-primary" disabled={busy} onClick={() => act(async () => { const { build } = await sessionDo(id, "keep"); if (build) onKept?.(build); })}>Keep as a new version</button></>}
        {working && <button type="button" className="wb-btn" disabled={busy} onClick={() => act(() => sessionDo(id, "stop"))}>Stop</button>}</div></div>
      <form className="dk-say" onSubmit={say}>
        {meant && <span className="dk-this"><span>{shortName(meant.name, 30)}</span><button type="button" aria-label={`Not about ${meant.name}`} onClick={() => setWithout(meant.name)}><Icon name="close" size={10} /></button></span>}
        <input aria-label="Say something about the work" value={text} disabled={busy} maxLength={4000} placeholder={meant ? "What about this one?" : "Say what should be different, or ask"} onChange={(e) => setText(e.target.value)} />
        <button type="submit" className="wb-btn is-primary" disabled={busy || !text.trim()}>Send</button></form>
      {held && <p className="bd-quiet" role="status">Goes out when HS has tested it: “{held.words}” <button type="button" className="bd-link" onClick={() => { setText(held.words); setHeld(null); }}>Take it back</button></p>}
      {gone && (working || testing) && <p className="bd-error" role="status">What was being done may have stopped with it. This page looks again every few seconds.</p>}
      {error && <p className="bd-error" role="alert">{error}</p>}
    </section>
  );
}
