import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { atVolts } from "./law.js";
import { first, partKey, partName, powerOf } from "./offers.js";
import { countsAt } from "./run.js";
import "./stage.css";

const DOUBT = { fits: "It fits by its figures.", reckoned: "It holds by the figures.", not_known: "Not certain.", missing: "Something is missing." };
const VIEWS = [["whole", "Whole"], ["front", "Front"], ["side", "Side"], ["back", "Back"], ["top", "Top"]];
const small = (t = "") => `${t[0]?.toLowerCase() ?? ""}${t.slice(1)}`;
const software = () => {
  try {
    const gl = document.createElement("canvas").getContext("webgl2"); if (!gl) return true;
    const x = gl.getExtension("WEBGL_debug_renderer_info"); const name = String(gl.getParameter(x ? x.UNMASKED_RENDERER_WEBGL : gl.RENDERER)); gl.getExtension("WEBGL_lose_context")?.loseContext();
    return /swiftshader|llvmpipe|softpipe|software|basic render/i.test(name);
  } catch { return true; }
};
/** Where a word may stand: beside the part, never on it. ``at``: what it speaks of, ``box``: the part in the window, then the size of the window and of the word. */
export function beside(kind, at, box, [w, h], [mine, high]) {
  const fit = (x, y) => [Math.min(Math.max(x, 10), w - mine - 10), Math.min(Math.max(y, 10), h - high - 10)];
  if (kind === "name") return fit(box[2] - mine, box[1] - high - 14);
  if (kind === "need") return fit(Math.min(at[0] - 20, box[2] - mine - 260), box[1] - high - 14);
  // a piece in the lead: under it and under the part
  return fit(at[0] - mine * 0.6, Math.max(at[1] + 26, box[3] + 12));
}

/**
 * Old devices whole, of clear glass, running. ``devices``: [{key, name, letter, colour, modules, model, still}], those that have been drawn. ``parts``, ``rows``: the parts and joins of the splice.
 * A click takes a part out (``onTake``) and opens it at the side (``onPick``); what could feed it draws its lead by itself, and is joined only when the person says so (``onJoin(row, source)``).
 * What the part does then is HS's answer (``runs`` for what is joined, ``onTry(row, source)`` for what is only tried): it is played, its words and figures are shown, and without it nothing moves.
 * ``onNext(next, tried)``: the one step HS names next, a piece put in between or a part taken along; ``tried`` is the offer it was worked out for, if that is not joined yet.
 */
export default function GlassStage({ devices, parts, rows, runs = [], onPick, onTake, onJoin, onTry, onNext, wide, onWide }) {
  const host = useRef(null); const api = useRef(null); const words = useRef({}); const lines = useRef({}); const does = useRef(null); const now = useRef(null);
  const [ready, setReady] = useState(false); const [error, setError] = useState("");
  const [held, setHeld] = useState(null); const [near, setNear] = useState(false); const [over, setOver] = useState(null); // {key, part}; near: it hangs in front
  const [tried, setTried] = useState(null); const [trials, setTrials] = useState({}); const [added, setAdded] = useState([]); // the offer whose lead is drawn, HS's answers for such, the pieces put in
  const [act, setAct] = useState(null); const [hand, setHand] = useState({ volts: null, swapped: false, slow: false }); // what it does at this moment, and what the person does with it
  const [on, setOn] = useState({ casing: true, running: true });
  const slow = useMemo(software, []); const [asked, setAsked] = useState(false); // without a graphics card a picture stands there until somebody wants to go in
  const picture = slow && !asked ? devices.find((d) => d.still)?.still ?? null : null;
  const things = JSON.stringify(devices.map((d) => [d.key, d.model])); now.current = { devices, parts, onPick, onTake, held };

  useEffect(() => {
    if (picture) return undefined;
    let gone = false; let was = ""; let acts = ""; setReady(false); setError("");
    const put = (name, kind, at, box) => {
      const e = words.current[name]; const room = host.current; if (!e || !room) return; e.style.visibility = at ? "" : "hidden"; if (!at) return;
      const size = [room.clientWidth, room.clientHeight - Math.max(0, (words.current.panel?.offsetHeight ?? 0) - 22)]; const mine = [e.offsetWidth, e.offsetHeight]; const across = Math.min(Math.max(at[0] - mine[0] / 2, 8), size[0] - mine[0] - 8);
      const [x, y] = kind === "over" ? [across, Math.max(at[1] - mine[1] - 12, 8)] : kind === "give" ? [across, Math.min(at[1] + 12, size[1] - mine[1] - 6)] : beside(kind, at, box, size, mine);
      e.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
      const l = lines.current[name]; if (l) { l.setAttribute("x1", Math.min(Math.max(at[0], x + 10), x + mine[0] - 10)); l.setAttribute("y1", y > at[1] ? y : y + mine[1]); l.setAttribute("x2", at[0]); l.setAttribute("y2", at[1]); }
    };
    const tell = (s) => {
      const { over: o, held: h, does: d } = s;
      if (o) put("over", "over", o.at);
      if (h) { const box = h.box ?? [...h.at, ...h.at]; put("name", "name", h.at, box); for (const n of h.needs) put(`need ${n.by}`, "need", n.at, box); if (s.piece) put("piece", "piece", s.piece, box); }
      // what lies close together is named one below the other
      const taken = []; for (const m of [...(s.marks ?? [])].sort((p, q) => (q.at?.[1] ?? 0) - (p.at?.[1] ?? 0))) { const at = m.at && [...m.at]; if (at) { while (taken.some((t) => Math.abs(t[0] - at[0]) < 140 && Math.abs(t[1] - at[1]) < 32)) at[1] -= 8; taken.push(at); } put(`give ${m.id}`, "give", at); }
      const live = words.current.live; if (live) { const text = d?.current != null ? `${d.current.toFixed(2)} A` : ""; if (live.textContent !== text) live.textContent = text; }
      const count = words.current.count; if (count) { const text = countsAt(does.current, d?.position).map((c) => `${c.count.toLocaleString("en")} at ${c.per_inch} to the inch`).join("\n"); if (count.textContent !== text) count.textContent = text; }
      const said = d?.state ? `${d.state}|${d.says}` : ""; if (said !== acts) { acts = said; setAct(d?.state ? { state: d.state, says: d.says } : null); }
      const word = `${o?.key}/${o?.part} ${h?.key}/${h?.part}`; if (word !== was) { was = word; setOver(o ? { key: o.key, part: o.part } : null); setNear(Boolean(h)); }
    };
    const pick = (key, part) => {
      const { parts: all, onPick: open, onTake: take, held: has } = now.current; const p = all.find((x) => x.device === key && x.module === part);
      if (!p) { api.current?.back(); setHeld(null); setTried(null); open(null); return; }
      if (has && (has.key !== key || has.part !== part)) setTried(null);
      api.current?.take(key, part); setHeld({ key, part }); open(p.key); if (p.fate !== "used") take(p, true);
    };
    import("./show.js").then(({ show }) => (gone ? null : show(host.current, { things: JSON.parse(things).map(([key, url]) => ({ key, url })), tell, onPick: pick })))
      .then((x) => { if (!x) return; if (gone) { x.dispose(); return; } api.current = x; if (import.meta.env?.DEV || window.__film) window.__stage = x; setReady(true); }).catch((e) => { if (!gone) setError(e?.message || "This browser cannot draw it."); });
    return () => { gone = true; api.current?.dispose(); api.current = null; setHeld(null); };
  }, [things, picture]);

  const device = devices.find((d) => d.key === held?.key); const module = device?.modules.find((m) => m.id === held?.part);
  const wants = useMemo(() => (device && module ? powerOf(rows, device, module.id, devices) : []), [rows, device, module, devices]);
  const id = (o) => `${o.need.row.key}/${partKey(o.key, o.part)}`;
  const offers = useMemo(() => wants.flatMap((w) => w.offers.map((o) => ({ ...o, need: w }))), [wants]);
  const shown = offers.find((o) => id(o) === tried) ?? null; const shownId = shown && id(shown); const refused = shown?.state === "refused";
  const own = offers.find((o) => o.state !== "refused" && !o.own); const ownId = own && id(own); // another device could do it: its lead draws itself, to be seen; joined it is not
  useEffect(() => { if (!near || tried || !ownId) return undefined; const t = setTimeout(() => setTried(ownId), 700); return () => clearTimeout(t); }, [near, tried, ownId]);

  // what HS works out: for what is joined it stands in the splice, for what is only tried it is asked
  const answer = JSON.stringify(rows.map((r) => [r.key, r.state, r.join?.a])) + added.join(); useEffect(() => { setTrials({}); }, [answer]);
  const trial = shown && !shown.need.joined && !refused ? shownId : null;
  useEffect(() => {
    if (!trial || !onTry || trials[trial]) return undefined; let gone = false; const keep = (got) => { if (!gone) setTrials((t) => ({ ...t, [trial]: got ?? [] })); };
    Promise.resolve(onTry(shown.need.row, shown.source)).then(keep).catch(() => keep([])); return () => { gone = true; };
  }, [trial, trials]); // eslint-disable-line react-hooks/exhaustive-deps
  const run = shown && !refused && device && module ? (shown.need.joined ? runs : trials[trial] ?? []).find((r) => r.device === device.name && r.module === module.id) ?? null : null;
  const waiting = Boolean(trial && onTry && !trials[trial]); does.current = run;
  const next = run?.next ?? null; const piece = next?.piece?.name ?? ""; const along = next?.module ? device?.modules.find((m) => m.id === next.module) ?? null : null;
  useEffect(() => { api.current?.join(shown ? { key: shown.key, part: shown.part, by: shown.by, need: shown.need.by, state: shown.state, piece: piece ? { there: false } : added.length ? { there: true } : null } : null, run); }, [shownId, shown?.state, run, added.length]); // eslint-disable-line react-hooks/exhaustive-deps
  const law = run?.law ?? null; const gives = Array.isArray(run?.figures?.v) ? (run.figures.v[0] + run.figures.v.at(-1)) / 2 : null; const volts = hand.volts ?? gives;
  useEffect(() => { api.current?.handle?.({ volts: law && volts != null ? (hand.swapped ? -volts : volts) : null, slow: hand.slow ? 0.1 : 1 }); }, [law, volts, hand]);
  useEffect(() => { setHand({ volts: null, swapped: false, slow: false }); }, [held?.key, held?.part, tried]);
  const lying = JSON.stringify(near ? offers.map((o) => ({ id: id(o), key: o.key, part: o.part, by: o.by })) : []); useEffect(() => { api.current?.mark?.(JSON.parse(lying)); }, [lying, ready]);

  const step = () => { setHand((h) => ({ ...h, volts: null, swapped: false })); if (piece) setAdded((l) => [...l, piece]); if (along) api.current?.along(along.id); onNext(next, trial ? { row: shown.need.row, source: shown.source } : null); };
  const back = useCallback((put) => { const { parts: all, held: has, onTake: take, onPick: open } = now.current; const p = all.find((x) => x.device === has?.key && x.module === has?.part); if (put && p) take(p, false); api.current?.back(); setHeld(null); setTried(null); setAdded([]); open(null); }, []);
  useEffect(() => {
    if (!held && !wide) return undefined;
    const key = (e) => { if (e.key !== "Escape" || /^(INPUT|TEXTAREA)$/.test(e.target.tagName)) return; e.preventDefault(); if (held) back(false); else onWide?.(false); };
    window.addEventListener("keydown", key); return () => window.removeEventListener("keydown", key);
  }, [held, wide, back, onWide]);
  const flip = (k) => setOn((o) => { const v = !o[k]; if (k === "casing") api.current?.casing(v); else api.current?.run(v); return { ...o, [k]: v }; });

  if (picture) return <div className="gs" data-testid="glass-stage"><img className="gs-still" src={picture} alt={`Inside ${devices.map((d) => d.name).join(" and ")}`} /><div className="gs-bar"><span>This computer draws without a graphics card, so this is a picture.</span><button type="button" onClick={() => setAsked(true)}>Go in anyway, slowly</button></div></div>;

  const is = (n) => (e) => { if (e) words.current[n] = e; else delete words.current[n]; }; const line = (n) => (e) => { if (e) lines.current[n] = e; else delete lines.current[n]; };
  const pointed = over && !(near && over.key === held?.key && over.part === held?.part) ? devices.find((d) => d.key === over.key)?.modules.find((m) => m.id === over.part) : null;
  const assumed = ready ? api.current?.things.flatMap((t) => t.assumed) ?? [] : [];
  const stalled = act?.state === "end" || act?.state === "held"; const alarm = refused || act?.state === "refused"; const named = wants.filter((w) => w.asks); const hands = near && law && !refused; const firm = hands ? atVolts(law, volts, true) : null; const fast = firm && firm.state !== "refused" && volts > 0 ? firm.amps : null;
  // one sentence: what happens now
  const says = !shown ? (wants.length ? "Nothing here feeds it yet." : "It asks for no power of its own.") : refused ? `Refused. ${first(shown.why)}.` : act?.state === "refused" ? `Refused. ${act.says}` : act?.state === "held" ? `You hold it. ${act.says}` : act?.state === "still" && law ? act.says
    : act?.state === "end" && run?.state === "one_way" ? "It has met the end and is stalled there." : run ? `${first(run.says).split(/[:,]/)[0]}.` : waiting ? "" : "HS has not worked out what it would do, so it stands still.";
  return (
    <div className="gs" data-testid="glass-stage" data-ready={ready ? "" : undefined} data-wide={wide || undefined} data-held={near || undefined}>
      <div className="gs-room" ref={host} />
      {!ready && error && <p className="gs-wait" role="alert">It cannot be drawn here: {error}</p>}
      <p className="gs-tag" ref={is("over")} hidden={!pointed}>{pointed && <><strong>{partName(pointed)}</strong><span>{pointed.function}</span></>}</p>
      {near && module && <>
        <svg className="gs-lines" aria-hidden="true">{named.map((w) => <line key={w.row.key} ref={line(`need ${w.by}`)} />)}{(piece || added.length > 0) && <line ref={line("piece")} />}</svg>
        <h3 className="gs-name" ref={is("name")}>{partName(module)}</h3>
        {named.map((w) => <p key={w.row.key} className="gs-need" ref={is(`need ${w.by}`)}>{w.asks}</p>)}
        {shown && (piece || added.length > 0) && <p className="gs-need" data-there={piece ? undefined : ""} ref={is("piece")}>{piece ? `Missing: ${small(piece)}` : added.at(-1)}</p>}
        {offers.map((o) => <button key={id(o)} type="button" className="gs-give" ref={is(`give ${id(o)}`)} data-state={o.state} aria-pressed={o === shown} title={o.why} onClick={() => setTried(id(o))}><b>{o.volts != null ? `${o.volts} V` : o.name}</b> {o.state === "refused" ? "refused" : small(o.name)}</button>)}
        <section className="gs-says" aria-label="What it does" ref={is("panel")} data-alarm={alarm || undefined}>
          {run && !refused && <div className="gs-live" aria-hidden="true" data-stalled={stalled || undefined}><b ref={is("live")} />{fast && <small>stalled at {volts.toFixed(1).replace(/\.0$/, "")} V: {fast[0].toFixed(2)} to {fast[1].toFixed(2)} A</small>}{run.state === "counted" && <small ref={is("count")} />}</div>}
          <div role="status"><p>{says}</p>{stalled && (run?.state === "one_way" || act.state === "held") && run?.care?.[0] && <p className="gs-care">{run.care[0]}</p>}
            {shown && <details><summary>{shown.volts != null ? `${shown.volts} V from ` : "From "}{shown.own ? "its own " : "the "}{small(shown.name)}{shown.own ? "" : ` of ${shown.device}`}. {!refused && DOUBT[shown.state]}{run ? ` Reckoned, not measured; ${run.assumed?.length ?? 0} assumed.` : ""}</summary>
              <ul>{!refused && shown.why && <li>{first(shown.why)}.</li>}{run && <li>{run.says}</li>}{next?.says && <li>{next.says}</li>}{(run?.care ?? []).map((c) => <li key={c} className="gs-care">{c}</li>)}{(run?.assumed ?? []).map((a) => <li key={a}>Assumed: {a}.</li>)}{stalled && <li>The red glow is a sign for the heat, not a temperature.</li>}</ul></details>}</div>
          {hands && <div className="gs-hands"><label>Volts <input type="range" min="0" max={Math.ceil(law.most_v * 1.25)} step="0.1" value={volts} data-over={volts > law.most_v || undefined} onChange={(e) => setHand((h) => ({ ...h, volts: Number(e.target.value) }))} /><b>{volts.toFixed(1)} V</b></label>
            <button type="button" aria-pressed={hand.swapped} onClick={() => setHand((h) => ({ ...h, swapped: !h.swapped }))}>Swap the two wires</button><button type="button" aria-pressed={hand.slow} onClick={() => setHand((h) => ({ ...h, slow: !h.slow }))}>Ten times slower</button>
            <span>{hand.volts != null && Math.abs(volts - gives) > 0.05 ? `The supply gives ${gives} V: this takes a bench supply.` : "Press on it to hold it."}</span></div>}
          <div className="gs-do">{next && onNext && (piece || along) && <button type="button" className="is-first" onClick={step}>{piece ? `Add the ${small(piece)}` : `Take along: ${small(partName(along))}`}</button>}
            {shown && !refused && !shown.need.joined && <button type="button" className={next ? undefined : "is-first"} onClick={() => onJoin(shown.need.row, shown.source)}>Join them</button>}
            <button type="button" onClick={() => back(true)}>Put it back</button></div>
        </section></>}
      {ready && <div className="gs-bar"><button type="button" onClick={() => flip("running")}>{on.running ? "Stop" : "Run"}</button><button type="button" aria-pressed={on.casing} onClick={() => flip("casing")}>Shell</button>
        <span className="gs-views">{VIEWS.map(([k, n]) => <button key={k} type="button" onClick={() => api.current?.view(k)}>{n}</button>)}</span>
        {onWide && <button type="button" onClick={() => onWide(!wide)}>{wide ? "Back to the lists" : "Whole window"}</button>}</div>}
      {ready && assumed.length > 0 && <details className="gs-true"><summary>How such a device works, not worked out for yours. {assumed.length} things assumed</summary><ul>{assumed.map((a) => <li key={a}>{a}</li>)}</ul></details>}
    </div>
  );
}
