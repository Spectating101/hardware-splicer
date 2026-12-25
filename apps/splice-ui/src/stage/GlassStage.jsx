import { useEffect, useMemo, useRef, useState } from "react";
import { first, partKey, partName, powerOf } from "./offers.js";
import { countAt } from "./run.js";
import "./stage.css";

const SAYS = { fits: "It fits by its figures.", reckoned: "It holds by the figures.", not_known: "Not certain.", refused: "Refused.", missing: "Something is missing." };
const VIEWS = [["whole", "Whole"], ["front", "Front"], ["side", "Side"], ["back", "Back"], ["top", "Top"]];
const software = () => { try { const gl = document.createElement("canvas").getContext("webgl2"); if (!gl) return true; const x = gl.getExtension("WEBGL_debug_renderer_info"); const name = String(gl.getParameter(x ? x.UNMASKED_RENDERER_WEBGL : gl.RENDERER)); gl.getExtension("WEBGL_lose_context")?.loseContext(); return /swiftshader|llvmpipe|softpipe|software|basic render/i.test(name); } catch { return true; } };

/**
 * Old devices whole, of clear glass, running. ``devices``: [{key, name, letter, colour, modules, model, still}], those that have been drawn. ``parts``, ``rows``: the parts and joins of the splice.
 * A click takes a part out (``onTake``) and opens it at the side (``onPick``); what could feed it draws its lead by itself, and is joined only when the person says so (``onJoin(row, source)``).
 * What the part does then is HS's answer (``runs`` for what is joined, ``onTry(row, source)`` for what is only tried): it is played, its words and figures are shown, and without it nothing moves. ``onNext(next, tried)``: the one step HS names next, a piece put in between or a part taken along; ``tried`` is the offer it was worked out for, if that is not joined yet.
 */
export default function GlassStage({ devices, parts, rows, runs = [], onPick, onTake, onJoin, onTry, onNext, wide, onWide }) {
  const host = useRef(null); const api = useRef(null); const names = useRef({}); const [ready, setReady] = useState(false); const [error, setError] = useState("");
  const [held, setHeld] = useState(null); // {key, part}
  const [over, setOver] = useState(null); const [tried, setTried] = useState(null); // the offer whose lead is drawn
  const [on, setOn] = useState({ casing: true, running: true }); const [near, setNear] = useState(false); // it hangs in front
  const [trials, setTrials] = useState({}); const [added, setAdded] = useState([]); // what HS worked out for an offer that is only tried; the pieces that were put in
  const does = useRef(null); const [act, setAct] = useState(null); // {state, says}: what it does at this moment, where a law moves it
  const [hand, setHand] = useState({ volts: null, swapped: false, slow: false });
  const slow = useMemo(software, []); const [asked, setAsked] = useState(false); // without a graphics card a picture stands there until somebody wants to go in
  const things = JSON.stringify(devices.map((d) => [d.key, d.model])); const now = useRef(null);
  now.current = { devices, parts, onPick, onTake, held };
  const picture = slow && !asked ? devices.find((d) => d.still)?.still ?? null : null;
  useEffect(() => {
    if (picture) return undefined;
    let gone = false; let was = ""; let acts = ""; setReady(false); setError("");
    const put = (n, at, side) => { const e = names.current[n]; const box = host.current; if (!e || !box) return; // never out of the picture
      const [w, h] = [e.offsetWidth / 2 + 8, e.offsetHeight + 24]; const x = side.startsWith("translate(-50%") ? Math.min(Math.max(at[0], w), box.clientWidth - w) : Math.min(at[0], box.clientWidth - 2 * w - 16); const y = side.startsWith("translate(-50%") ? Math.max(at[1], h) : Math.max(at[1], 24);
      e.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px) ${side}`; };
    const tell = (s) => {
      const o = s.over; const h = s.held; const word = `${o?.key}/${o?.part} ${h?.key}/${h?.part}`;
      if (o) put("over", o.at, "translate(-50%, calc(-100% - 10px))"); if (h) { put("held", h.at, "translate(-50%, calc(-100% - 14px))"); h.needs.forEach((n) => put(`need ${n.by}`, n.at, "translate(16px, 14px)")); if (s.piece) put("piece", s.piece, "translate(-50%, calc(-100% - 8px))"); }
      const live = names.current.live; if (live) { const d = s.does; const text = d ? [d.current != null ? `${d.current.toFixed(2)} A` : "", countAt(does.current, d.position) != null ? `count ${countAt(does.current, d.position).toLocaleString("en")}` : ""].filter(Boolean).join("\n") : ""; if (live.textContent !== text) live.textContent = text; }
      const now_ = s.does?.state ? `${s.does.state}|${s.does.says}` : ""; if (now_ !== acts) { acts = now_; setAct(s.does?.state ? { state: s.does.state, says: s.does.says } : null); }
      if (word !== was) { was = word; setOver(o ? { key: o.key, part: o.part } : null); setNear(Boolean(h)); }
    };
    const pick = (key, part) => {
      const { devices: list, parts: all, onPick: open, onTake: take, held: has } = now.current; const p = all.find((x) => x.device === key && x.module === part);
      if (!part || !p) { api.current?.back(); setHeld(null); setTried(null); open(null); return; }
      if (has && (has.key !== key || has.part !== part) && api.current) setTried(null);
      api.current?.take(key, part); setHeld({ key, part }); open(p.key); if (p.fate !== "used" && list.some((d) => d.key === key)) take(p, true);
    };
    import("./show.js").then(({ show }) => (gone ? null : show(host.current, { things: JSON.parse(things).map(([key, url]) => ({ key, url })), tell, onPick: pick })))
      .then((x) => { if (!x) return; if (gone) { x.dispose(); return; } api.current = x; if (import.meta.env?.DEV || window.__film) window.__stage = x; setReady(true); }).catch((e) => { if (!gone) setError(e?.message || "This browser cannot draw it."); });
    return () => { gone = true; api.current?.dispose(); api.current = null; setHeld(null); };
  }, [things, picture]);

  const device = devices.find((d) => d.key === held?.key); const module = device?.modules.find((m) => m.id === held?.part);
  const wants = useMemo(() => (device && module ? powerOf(rows, device, module.id, devices) : []), [rows, device, module, devices]);
  const offers = wants.flatMap((w) => w.offers.map((o) => ({ ...o, need: w }))); const id = (o) => `${o.need.row.key}/${partKey(o.key, o.part)}`;
  const shown = offers.find((o) => id(o) === tried) ?? null;
  const own = offers.find((o) => o.state !== "refused" && !o.own); // another device could do it: its lead draws itself, to be seen; joined it is not
  useEffect(() => { if (!near || tried || !own) return undefined; const t = setTimeout(() => setTried(id(own)), 700); return () => clearTimeout(t); }, [near, tried, own && id(own)]); // eslint-disable-line react-hooks/exhaustive-deps
  const answer = JSON.stringify(rows.map((r) => [r.key, r.state, r.join?.a])) + added.join(); // a changed splice asks anew
  useEffect(() => { setTrials({}); }, [answer]);
  const trial = shown && !shown.need.joined && shown.state !== "refused" ? id(shown) : null;
  useEffect(() => { if (!trial || !onTry || trials[trial]) return undefined; let gone = false; Promise.resolve(onTry(shown.need.row, shown.source)).then((got) => { if (!gone) setTrials((t) => ({ ...t, [trial]: got ?? [] })); }).catch(() => { if (!gone) setTrials((t) => ({ ...t, [trial]: [] })); }); return () => { gone = true; }; }, [trial, trials]); // eslint-disable-line react-hooks/exhaustive-deps
  const run = shown && device && module ? (shown.need.joined ? runs : trials[trial] ?? []).find((r) => r.device === device.name && r.module === module.id) ?? null : null; const asking = Boolean(trial && onTry && !trials[trial]);
  const missing = run?.next ?? null; const pieceName = missing?.piece?.name ?? ""; const along = missing?.module ? device?.modules.find((m) => m.id === missing.module) ?? null : null; does.current = run;
  const law = run?.law ?? null; const gives = Array.isArray(run?.figures?.v) ? (run.figures.v[0] + run.figures.v.at(-1)) / 2 : null; const volts = hand.volts ?? gives;
  useEffect(() => { api.current?.handle?.({ volts: law && volts != null ? (hand.swapped ? -volts : volts) : null, slow: hand.slow ? 0.1 : 1 }); }, [law, volts, hand]);
  useEffect(() => { setHand({ volts: null, swapped: false, slow: false }); }, [held?.key, held?.part, tried]);
  const step = () => { if (pieceName) setAdded((l) => [...l, pieceName]); if (along) api.current?.along(along.id); onNext(missing, trial ? { row: shown.need.row, source: shown.source } : null); };
  useEffect(() => { api.current?.join(shown ? { key: shown.key, part: shown.part, by: shown.by, need: shown.need.by, state: shown.state, piece: pieceName ? { there: false } : added.length ? { there: true } : null } : null, run); }, [shown && id(shown), shown?.state, run, added.length]); // eslint-disable-line react-hooks/exhaustive-deps
  const back = (put) => { const p = parts.find((x) => x.device === held?.key && x.module === held?.part); if (put && p) onTake(p, false); api.current?.back(); setHeld(null); setTried(null); setAdded([]); onPick(null); };
  useEffect(() => { if (!held && !wide) return undefined; const key = (e) => { if (e.key !== "Escape" || /^(INPUT|TEXTAREA)$/.test(e.target.tagName)) return; e.preventDefault(); if (held) back(false); else onWide?.(false); }; window.addEventListener("keydown", key); return () => window.removeEventListener("keydown", key); }); // eslint-disable-line react-hooks/exhaustive-deps
  const is = (n) => (e) => { if (e) names.current[n] = e; else delete names.current[n]; };
  const pointed = over && !(near && over.key === held?.key && over.part === held?.part) ? devices.find((d) => d.key === over.key)?.modules.find((m) => m.id === over.part) : null;
  const assumed = api.current && ready ? api.current.things.flatMap((t) => t.assumed) : [];
  const flip = (k) => setOn((o) => { const v = !o[k]; if (k === "casing") api.current?.casing(v); else api.current?.run(v); return { ...o, [k]: v }; });

  if (picture) return <div className="gs" data-testid="glass-stage"><img className="gs-still" src={picture} alt={`Inside ${devices.map((d) => d.name).join(" and ")}`} /><div className="gs-bar"><span>This computer draws without a graphics card, so this is a picture.</span><button type="button" onClick={() => setAsked(true)}>Go in anyway, slowly</button></div></div>;
  return (
    <div className="gs" data-testid="glass-stage" data-ready={ready ? "" : undefined} data-wide={wide || undefined} data-held={near || undefined}>
      <div className="gs-room" ref={host} />
      {!ready && <p className="gs-wait" role="status">{error ? `It cannot be drawn here: ${error}` : ""}</p>}
      <p className="gs-tag" ref={is("over")} hidden={!pointed}>{pointed && <><strong>{partName(pointed)}</strong><span>{pointed.function}</span></>}</p>
      <div className="gs-tag is-held" ref={is("held")} hidden={!near || !module}>{module && <><strong>{partName(module)}</strong></>}</div>
      {near && wants.map((w) => w.asks && <p key={w.row.key} className="gs-need" data-state={shown?.need === w || shown?.need.by === w.by ? shown.state : w.joined ? "fits" : undefined} ref={is(`need ${w.by}`)}>{w.asks}</p>)}
      {near && shown && (pieceName || added.length > 0) && <p className="gs-need is-piece" data-there={pieceName ? undefined : ""} ref={is("piece")}>{pieceName ? `Missing: ${pieceName}` : added.at(-1)}</p>}
      {near && module && <section className="gs-says" data-state={shown?.state} aria-label="What it does">
        {shown && shown.state !== "refused" && run && <b className="gs-live" aria-hidden="true" ref={is("live")} />}
        <div role="status"><p>{act && law && (act.state === "refused" || act.state === "held" || act.state === "still") ? <><strong data-state={act.state}>{act.state === "refused" ? "Refused." : act.state === "held" ? "Held." : "It stands."}</strong> {act.says}</> : !shown ? wants.length ? "Nothing here feeds it yet." : "It asks for no power of its own." : shown.state === "refused" ? <><strong>Refused.</strong> {first(shown.why)}.</> : run ? run.says : asking ? "" : "HS has not worked out what it would do, so it stands still."}</p>
          {shown && <details><summary>{shown.volts != null ? `${shown.volts} V from ` : "From "}{shown.own ? "its own " : "the "}{shown.name[0].toLowerCase()}{shown.name.slice(1)}{shown.own ? "" : ` of ${shown.device}`}. {shown.state !== "refused" && SAYS[shown.state]}{run?.assumed?.length > 0 && ` Reckoned from the maps, not measured, ${run.assumed.length} assumed.`}</summary>
            <ul>{shown.state !== "refused" && shown.why && <li>{first(shown.why)}.</li>}{run?.assumed?.map((a) => <li key={a}>Assumed: {a}.</li>)}{missing?.says && <li>{first(missing.says)}.</li>}</ul></details>}</div>
        {law && shown.state !== "refused" && <div className="gs-hands"><label>Volts <input type="range" min="0" max={Math.ceil(law.most_v * 1.25)} step="0.1" value={volts} data-over={volts > law.most_v || undefined} onChange={(e) => setHand((h) => ({ ...h, volts: Number(e.target.value) }))} /><output>{volts.toFixed(1)} V</output></label>
          <button type="button" aria-pressed={hand.swapped} onClick={() => setHand((h) => ({ ...h, swapped: !h.swapped }))}>Swap the two wires</button><button type="button" aria-pressed={hand.slow} onClick={() => setHand((h) => ({ ...h, slow: !h.slow }))}>Ten times slower</button>
          <span>{hand.volts != null && gives != null && Math.abs(volts - gives) > 0.05 ? `The adapter gives ${gives} V: this takes a bench supply.` : "Press on it to hold it."}</span></div>}
        <div className="gs-do">{missing && onNext && (pieceName || along) && <button type="button" className="is-first" onClick={step}>{pieceName ? `Add: ${pieceName[0].toLowerCase()}${pieceName.slice(1)}` : `Take it along: ${partName(along).toLowerCase()}`}</button>}
          {shown && shown.state !== "refused" && !shown.need.joined && <button type="button" className={missing ? undefined : "is-first"} onClick={() => onJoin(shown.need.row, shown.source)}>Join them</button>}
          {offers.filter((o) => o !== shown).map((o) => <button key={id(o)} type="button" data-state={o.state} onClick={() => setTried(id(o))}>{o.own ? `Its own ${o.name[0].toLowerCase()}${o.name.slice(1)}` : o.name}{o.volts != null ? `, ${o.volts} V` : ""}{o.state === "refused" && <i> refused</i>}</button>)}
          <button type="button" onClick={() => back(true)}>Put it back</button></div></section>}
      {ready && <div className="gs-bar"><button type="button" onClick={() => flip("running")}>{on.running ? "Stop" : "Run"}</button><button type="button" aria-pressed={on.casing} onClick={() => flip("casing")}>Shell</button>
        <span className="gs-views">{VIEWS.map(([k, n]) => <button key={k} type="button" onClick={() => api.current?.view(k)}>{n}</button>)}</span>
        {onWide && <button type="button" onClick={() => onWide(!wide)}>{wide ? "Back to the lists" : "Whole window"}</button>}</div>}
      {ready && assumed.length > 0 && <details className="gs-true"><summary>How such a device works, not worked out for yours. {assumed.length} things assumed</summary><ul>{assumed.map((a) => <li key={a}>{a}</li>)}</ul></details>}
    </div>
  );
}
