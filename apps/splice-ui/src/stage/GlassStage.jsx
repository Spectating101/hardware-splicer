import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { bandAt, marksOf, reach } from "./bands.js";
import { atVolts, heatAt } from "./law.js";
import { first, partKey, partName, powerOf, short } from "./offers.js";
import { acting, didAt, runsOf, signalsAt, turning, turnsAt } from "./program.js";
import { countsAt, moves } from "./run.js";
import { linesOf } from "./made.js";
import { roundOf } from "./tour.js";
import "./stage.css";

const DOUBT = { fits: "It fits by its figures.", reckoned: "It holds by the figures.", not_known: "Not certain.", missing: "Something is missing." };
const [QUIET, EACH] = [9000, 3600]; // milliseconds: how long nobody has touched anything before one is shown round, and how long each part is shown
const VIEWS = [["whole", "Whole"], ["front", "Front"], ["side", "Side"], ["back", "Back"], ["top", "Top"]];
// HS's word on a device with parts gone; whatever is not here it does not know
const REST = { works: "works", "works less well": "works less well. It stands still here, for HS cannot say what exactly still goes", stops: "stops", "depends on the model": "runs or stops by its model, so it stands still here" };
export const small = (t = "") => (/^[A-Z][A-Z0-9]/.test(t) ? t : `${t[0]?.toLowerCase() ?? ""}${t.slice(1)}`); // inside a sentence; what is written in capitals stays so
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
  return fit(at[0] - mine * 0.85, Math.max(at[1] + 26, box[3] + 12));
}

/** Where words go that would cover each other: ``boxes`` is [[x, y, w, h]] in the order in which they count; whoever comes later goes below. Gives the height of each. */
export function below(boxes) {
  const taken = []; return boxes.map(([x, y, w, h]) => { for (const [a, b, c, d] of [...taken].sort((p, q) => p[1] - q[1])) if (x < a + c + 6 && a < x + w + 6 && y < b + d + 6 && b < y + h + 6) y = b + d + 6; taken.push([x, y, w, h]); return y; });
}

/** Where words may stand that would lie on others: the height nearest to where they want to be, ``[x, y, w, h]``, clear of all of ``among`` and between ``low`` and ``high``; null where there is no room. */
export function clearOf([x, y, w, h], among, low, high) {
  const free = (v) => v >= low && v + h <= high && !among.some(([a, b, c, d]) => x < a + c + 4 && a < x + w + 4 && v < b + d + 4 && b < v + h + 4);
  return [y, ...among.flatMap(([, b, , d]) => [b - h - 6, b + d + 6])].sort((p, q) => Math.abs(p - y) - Math.abs(q - y)).find(free) ?? null;
}

/** Why a part must never be opened or taken out, in HS's words, or "" where nothing speaks against it: ``stays`` in the map of the device, else what its drawing says. */
export function staysShut(devices, things, key, part) {
  const m = devices.find((d) => d.key === key)?.modules.find((x) => x.id === part); if (m?.stays) return typeof m.stays === "string" ? m.stays : m.stays.say ?? ""; const danger = things?.find((t) => t.key === key)?.danger;
  return danger?.modules?.includes(part) ? danger.says ?? "It must never be opened." : "";
}

/** All that hangs on one supply, at the supply: each load a piece in its device's colour, full for the least it takes and pale up to the most; the lines are where the supply ends. */
function Load({ s, colours }) {
  const ends = [s.gives_a ?? []].flat(); const long = Math.max(ends.at(-1) ?? 0, s.most_a ?? 0) * 1.08 || 1; const at = (a) => `${(100 * a) / long}%`; const span = (a) => { const [from, to] = [a[0], a.at(-1)].map((x) => (x == null ? x : short(x))); return from === to ? `${from}` : `${from} to ${to}`; };
  return <span className="gs-load" data-state={s.state}><span>{s.loads.map((l) => l.a && <i key={`${l.device}/${l.module}`} style={{ width: at(l.a[1]), background: `linear-gradient(90deg, ${colours[l.device] ?? "#8896a4"} ${(100 * l.a[0]) / (l.a[1] || 1)}%, transparent 0), color-mix(in srgb, ${colours[l.device] ?? "#8896a4"} 45%, transparent)` }} title={`${l.part} ${span(l.a)} A`} />)}{ends.map((a, i) => <u key={i} style={{ left: at(a) }} />)}</span>
    <small>takes {span([s.least_a, s.most_a])} A{ends.length ? `, it gives ${span(ends)} A` : ""}</small></span>;
}

/**
 * Old devices whole, of clear glass, running. ``devices``: [{key, name, letter, colour, modules, model, still}], those that have been drawn. ``parts``, ``rows``: the parts and joins of the splice.
 * A click chooses a part, says what it is and opens it at the side (``onPick``); it leaves the device only when the person says so (``onTake``); what could feed it draws its lead by itself, and is joined only when the person says so (``onJoin(row, source)``).
 * What the part does then is HS's answer (``runs`` for what is joined, ``onTry(row, source)`` for what is only tried): it is played, its words and figures are shown, and without it nothing moves.
 * ``onTry`` answers as the joins do: {runs, joins, supplies}. ``supplies``: what hangs on each supply together; over its end nothing on it runs.
 * ``before``: what to do or know before anybody does this for real, dangers first: [{say, why, from}].
 * ``fed``: what a part does at any voltage, for the knob of those that do not move.
 * ``onNext(next, tried)``: the one step HS names next, a piece put in between or a part taken along; ``tried`` is the offer it was worked out for, if that is not joined yet.
 * ``pieceUrl(kind)``: where such a piece is drawn, if it is.
 * ``made``: a whole out of these and other parts, if there is one: {name, url, bodies: as in together.js, things: {key: name} of old things nobody has drawn, cost, away: [{name, why}], playback}; ``playback`` is HS's own simulation of its program (playback.py): once all is together, the whole does what stands in it and nothing else. ``cost`` and ``away`` (what is not in the model) are said in the design's own words.
 * ``begin``: the whole comes together by itself as soon as the stage stands.
 * ``onMeter(map, module)``: what a meter should show at its contacts; ``onWithout(map, modules)``: whether the rest runs with their plugs out.
 */
export default function GlassStage({ devices, parts, rows, runs = [], supplies = [], fed: feeds = [], before = [], made = null, begin = false, onPick, onTake, onJoin, onTry, onNext, pieceUrl, onMeter, onWithout, wide, onWide }) {
  const host = useRef(null); const api = useRef(null); const words = useRef({}); const lines = useRef({}); const does = useRef(null); const now = useRef(null); const pickOf = useRef(null); const outOf = useRef(null);
  const [ready, setReady] = useState(false); const [error, setError] = useState("");
  const [held, setHeld] = useState(null); const [near, setNear] = useState(false); const [over, setOver] = useState(null); // {key, part}; near: it hangs in front
  const [picked, setPicked] = useState(null); // {key, part}: chosen and still in its place
  const [kept, setKept] = useState([]); // [{key, part}]: joined, and still out while another one is fetched
  const [shut, setShut] = useState(null); // {key, part, why}: what must never be opened, and HS's reason
  const [tried, setTried] = useState(null); const [trials, setTrials] = useState({}); const [added, setAdded] = useState([]); // the offer whose lead is drawn, HS's answers for such, the pieces put in
  const [met, setMet] = useState(false); // it has been seen to meet its end: only then does the next step make sense
  const [act, setAct] = useState(null); const [hand, setHand] = useState({ volts: null, swapped: false, slow: false }); // what it does at this moment, and what the person does with it
  const [on, setOn] = useState({ casing: true, running: true, sound: false });
  const [meter, setMeter] = useState(null); const [places, setPlaces] = useState({}); // null: put away, else the contact it is at; what HS says of the contacts, by part
  const [plugs, setPlugs] = useState(null); const [rest, setRest] = useState(null); // null: no plugs are pulled, else {key, parts}; HS's word on what is left
  const slow = useMemo(software, []); const [asked, setAsked] = useState(false); // without a graphics card a picture stands there until somebody wants to go in
  const picture = slow && !asked ? devices.find((d) => d.still)?.still ?? null : null;
  const things = JSON.stringify(devices.map((d) => [d.key, d.model])); now.current = { devices, parts, onPick, onTake, held, picked, plugs, kept, joined: now.current?.joined, whole: now.current?.whole };

  useEffect(() => {
    if (picture) return undefined;
    let gone = false; let was = ""; let acts = ""; let whether = false; setReady(false); setError("");
    const put = (name, kind, at, box, among = null) => {
      const e = words.current[name]; const room = host.current; if (!e || !room) return null; e.style.visibility = at ? "visible" : "hidden"; if (!at) return null;
      const size = [room.clientWidth, room.clientHeight - Math.max(0, (words.current.panel?.offsetHeight ?? 0) - 22)]; const mine = [e.offsetWidth, e.offsetHeight]; const across = Math.min(Math.max(at[0] - mine[0] / 2, 8), size[0] - mine[0] - 8);
      const [x, wants] = kind === "over" ? [across, Math.max(at[1] - mine[1] - 12, 8)] : kind === "give" ? [across, Math.min(at[1] + 12, size[1] - mine[1] - 6)] : kind === "left" || kind === "right" ? [Math.min(Math.max(at[0] + (kind === "left" ? -mine[0] - 6 : 6), 8), size[0] - mine[0] - 8), Math.min(Math.max(at[1] - mine[1] / 2, 8), size[1] - mine[1] - 6)] : beside(kind, at, box, size, mine); const l = lines.current[name];
      const y = among ? clearOf([x, wants, ...mine], among, 8, size[1] - 6) : wants; if (y == null) { e.style.visibility = "hidden"; l?.removeAttribute("x1"); return null; }
      e.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
      if (l) { l.setAttribute("x1", Math.min(Math.max(at[0], x + 10), x + mine[0] - 10)); l.setAttribute("y1", y > at[1] ? y : y + mine[1]); l.setAttribute("x2", at[0]); l.setAttribute("y2", at[1]); }
      return [x, y, ...mine];
    };
    const tell = (s) => {
      const { over: o, held: h, does: d } = s; const stands = []; const say = (...a) => { const r = put(...a); if (r) stands.push(r); }; // where words stand already
      if (now.current.stop) { const [p] = api.current?.places?.(now.current.stop.key, [now.current.stop.part]) ?? []; put("tour", "over", p?.at); }
      if (now.current.picked) { const { key, part } = now.current.picked; const [p] = api.current?.places?.(key, [part]) ?? []; say("chosen", "over", p?.at ?? [(host.current?.clientWidth ?? 0) / 2, 120]); }
      const box = h && (h.box ?? [...h.at, ...h.at]); if (h) { say("name", "name", h.at, box); for (const n of h.needs) say(`need ${n.by}`, "need", n.at, box); }
      // what lies close together is named one below the other
      const taken = []; for (const m of [...(s.marks ?? [])].sort((p, q) => (q.at?.[1] ?? 0) - (p.at?.[1] ?? 0))) { const at = m.at && [m.at[0], Math.min(m.at[1], (words.current.panel?.offsetTop ?? 1e6) - 22)]; if (at) { const high = words.current[`give ${m.id}`]?.offsetHeight ?? 26; at[1] -= high - 26; while (taken.some((t) => Math.abs(t[0] - at[0]) < 170 && at[1] < t[1] + t[2] + 6 && t[1] < at[1] + high + 6)) at[1] -= 8; taken.push([...at, high]); } say(`give ${m.id}`, "give", at); }
      { const close = (s.made?.k ?? 0) > 0.93; if (close !== whether) { whether = close; setThere(close); } const shown = (s.made?.places ?? []).map((p) => [`from ${p.id}`, p.at]).filter(([name, at]) => (at && words.current[name] ? true : put(name, "over", null))); const wide = host.current?.clientWidth ?? 0;
        const high = below(shown.map(([name, at]) => { const e = words.current[name]; const [w, h] = [e.offsetWidth, e.offsetHeight]; return [Math.min(Math.max(at[0] - w / 2, 8), wide - w - 8), Math.max(at[1] - h - 12, 8), w, h]; })); shown.forEach(([name, at], i) => put(name, "over", [at[0], high[i] + words.current[name].offsetHeight + 12])); }
      { const knob = words.current.knob; if (knob && s.made && document.activeElement !== knob) knob.value = s.made.k; const g = words.current.going; const text = s.made ? s.made.k === 1 ? "All in its place." : [...new Set(s.made.going)].slice(-2).join(", ") : ""; if (g && g.textContent !== text) g.textContent = text; }
      { const { run: r, acts: list } = clock.current ?? {}; const at = s.made?.t; if (r && at != null) { const sig = signalsAt(r, at); for (const a of list) { const e = words.current[`act ${a.name}`]; const x = sig[a.name]; if (e && x) { e.parentElement.dataset.on = x.on ? "" : "off"; const text = x.of > 1 ? `${x.count} of ${x.of}` : x.on ? "on" : "off"; if (e.textContent !== text) e.textContent = text; } }
        const c = words.current.clock; const text = `${at.toFixed(1)} s of ${r.seconds.toFixed(0)}`; if (c && c.textContent !== text) c.textContent = text; const did = words.current.did; const what = didAt(r, at).join(", "); if (did && did.textContent !== what) did.textContent = what; const bar = words.current.time; if (bar && document.activeElement !== bar) bar.value = at; } }
      const live = words.current.live; if (live) { const text = d?.current != null ? `${d.current.toFixed(2)} A` : ""; if (live.textContent !== text) live.textContent = text; }
      const volt = words.current.volt; if (volt) { const text = s.live && d?.volts != null && d.state !== "refused" ? `${d.volts.toFixed(1)} V now` : ""; if (volt.textContent !== text) volt.textContent = text; }
      for (const [i, p] of (s.probes ?? []).entries()) { const e = words.current[`pin ${i}`]; if (e && e.textContent !== p.name) e.textContent = p.name; say(`pin ${i}`, i ? "left" : "right", p.at); }
      for (const k of s.kept ?? []) { say(`kept ${k.part}`, "over", k.at); const e = words.current[`amps ${k.part}`]; const text = k.refused ? "stands" : k.amps != null ? `${k.amps.toFixed(2)} A` : ""; if (e && e.textContent !== text) e.textContent = text; }
      if (h && s.piece) say("piece", "piece", s.piece, box, stands); // these two come last and go where there is room
      if (o) put("over", "over", o.at, null, stands);
      for (const p of s.pulled ?? []) put(`pulled ${p.part}`, "over", p.at);
      const count = words.current.count; if (count) { const text = countsAt(does.current, d?.position).map((c) => `${c.count.toLocaleString("en")} counts, if its strip has ${c.per_inch} to the inch`).join("\n"); if (count.textContent !== text) count.textContent = text; }
      const said = d?.state ? `${d.state}|${d.says}` : ""; if (said !== acts) { acts = said; setAct(d?.state ? { state: d.state, says: d.says } : null); }
      const word = `${o?.key}/${o?.part} ${h?.key}/${h?.part}`; if (word !== was) { was = word; setOver(o ? { key: o.key, part: o.part } : null); setNear(Boolean(h)); }
    };
    const pick = pickOf.current = (key, part) => {
      const { parts: all, onPick: open, held: has, picked: chose } = now.current; const p = all.find((x) => x.device === key && x.module === part);
      if (now.current.whole) return;
      if (now.current.plugs) { if (p) setPlugs(({ key: k, parts: off }) => (k !== key ? { key, parts: [part] } : { key, parts: off.includes(part) ? off.filter((x) => x !== part) : [...off, part] })); return; }
      const why = p && staysShut(now.current.devices, api.current?.things, key, part); setShut(why ? { key, part, why } : null);
      if (why) { api.current?.back(); setPicked(null); setKept([]); setHeld(null); setTried(null); open(p.key); return; } // it is told, and nothing comes out
      const front = has && all.find((x) => x.device === has.key && x.module === has.part); if (!p && chose) { setPicked(null); open(front?.key ?? null); return; }
      if (!p) { api.current?.back(); setKept([]); setHeld(null); setTried(null); open(null); return; }
      setPicked(has?.key === key && has.part === part ? null : { key, part }); open(p.key); // chosen, and told what it is: nothing leaves its device unasked
    };
    outOf.current = (key, part) => {
      const { parts: all, onPick: open, onTake: take, held: has } = now.current; const p = all.find((x) => x.device === key && x.module === part); if (!p) return; setPicked(null);
      if (has && (has.key !== key || has.part !== part)) setTried(null);
      const stays = Boolean(has && now.current.joined && (has.key !== key || has.part !== part)); setKept((l) => [...l, ...(stays ? [has] : [])].filter((x) => x.key !== key || x.part !== part));
      api.current?.take(key, part, stays); setHeld({ key, part }); open(p.key); if (p.fate !== "used") take(p, true);
    };
    import("./show.js").then(({ show }) => (gone ? null : show(host.current, { things: JSON.parse(things).map(([key, url]) => ({ key, url })), tell, onPick: pick, onFeed: () => now.current.feed?.(), shy: (key, part) => Boolean(staysShut(now.current.devices, api.current?.things, key, part)) })))
      .then((x) => { if (!x) return; if (gone) { x.dispose(); return; } api.current = x; if (import.meta.env?.DEV || window.__film) window.__stage = x; setReady(true); }).catch((e) => { if (!gone) setError(e?.message || "This browser cannot draw it."); });
    return () => { gone = true; api.current?.dispose(); api.current = null; setPicked(null); setHeld(null); setKept([]); };
  }, [things, picture]);

  // what is chosen is marked; "Take this" at the side does the same as the button on the stage
  useEffect(() => { if (!picked) return undefined; const { key, part } = picked; api.current?.paint?.(key, { [part]: 0xbcd6ff }); return () => api.current?.paint?.(key, {}); }, [picked]);
  useEffect(() => { if (plugs) setPicked(null); }, [plugs]);
  const usedNow = parts.filter((p) => p.fate === "used").length; const chosenFate = picked && parts.find((p) => p.device === picked.key && p.module === picked.part)?.fate; const was = useRef({}); useEffect(() => {
    const b = was.current; was.current = { picked, fate: chosenFate, used: usedNow }; if (picked && b.picked === picked && b.fate !== "used" && chosenFate === "used" && usedNow === b.used + 1) outOf.current?.(picked.key, picked.part);
  }, [picked, chosenFate, usedNow]);

  const device = devices.find((d) => d.key === held?.key); const module = device?.modules.find((m) => m.id === held?.part);
  const wants = useMemo(() => (device && module ? powerOf(rows, device, module.id, devices) : []), [rows, device, module, devices]);
  const id = (o) => `${o.need.row.key}/${partKey(o.key, o.part)}`;
  const offers = useMemo(() => wants.flatMap((w) => w.offers.map((o) => ({ ...o, need: w }))), [wants]);
  const shown = offers.find((o) => id(o) === tried) ?? null; const shownId = shown && id(shown); const refused = shown?.state === "refused";
  const own = offers.find((o) => o.need.joined && o.source.name === o.need.joined.a) ?? offers.find((o) => o.state !== "refused" && !o.own) ?? offers.find((o) => o.state !== "refused"); const ownId = own && id(own); // something else first, then what fed it at home
  // what is joined has its lead at once; what only could feed it waits until the person says so
  now.current.feed = () => ownId && setTried(ownId); const calls = near && own && !shown ? own.need.by : null; useEffect(() => { api.current?.call?.(calls); }, [calls, ready]);
  useEffect(() => { if (!near || tried || !ownId) return undefined; if (own.need.joined) setTried(ownId); return undefined; }, [near, tried, ownId]); // eslint-disable-line react-hooks/exhaustive-deps

  // what HS works out: for what is joined it stands in the splice, for what is only tried it is asked
  const answer = JSON.stringify(rows.map((r) => [r.key, r.state, r.join?.a])) + added.map((p) => p.name).join(); useEffect(() => { setTrials({}); }, [answer]);
  const trial = shown && !shown.need.joined && !refused ? shownId : null;
  useEffect(() => {
    if (!trial || !onTry || trials[trial]) return undefined; let gone = false; const keep = (got) => { if (!gone) setTrials((t) => ({ ...t, [trial]: got ?? {} })); };
    Promise.resolve(onTry(shown.need.row, shown.source)).then(keep).catch(() => keep({})); return () => { gone = true; };
  }, [trial, trials]); // eslint-disable-line react-hooks/exhaustive-deps
  const answers = (trial && trials[trial]) || { runs, supplies, fed: feeds, before, joins: rows.flatMap((r) => (r.join ? [{ need: r.need?.key, ...r.join }] : [])) }; // the answer that holds now, for everything that is out
  const load = (o) => answers.supplies?.find((s) => s.supply === o.source.name) ?? null; const said = shown && !refused ? answers.joins?.find((j) => j.need === shown.need.row.need.key) : null; const beyond = said?.state === "refused" ? load(shown)?.says ?? said.says ?? "" : null; // alone it might do, with all that hangs there it does not
  const run = shown && !refused && beyond == null && device && module ? (answers.runs ?? []).find((r) => r.device === device.name && r.module === module.id && r.state !== "refused") ?? null : null;
  now.current.joined = Boolean(shown?.need.joined);
  const side = JSON.stringify(kept.map((k) => { const name = devices.find((d) => d.key === k.key)?.name; const mine = rows.filter((r) => r.need?.device === name && r.need.module === k.part).map((r) => r.need.key); return { ...k, refused: Boolean(answers.joins?.some((j) => j.state === "refused" && mine.includes(j.need))), run: answers.runs?.find((r) => r.device === name && r.module === k.part) ?? null }; }));
  const sides = useMemo(() => JSON.parse(side), [side]); useEffect(() => { api.current?.others?.(sides); }, [sides]);
  const waiting = Boolean(trial && onTry && !trials[trial]); does.current = run;
  const drawnAs = (kind) => (kind && pieceUrl ? { model: pieceUrl(kind) } : {});
  const next = run?.next ?? null; const piece = next?.piece?.name ?? ""; const along = next?.module ? device?.modules.find((m) => m.id === next.module) ?? null : null;
  // what the supply feeds in its own device: HS counts it only when it stays in use, and it is dark otherwise
  const home = shown && !refused ? (ready && api.current?.things?.find((t) => t.key === shown.key)?.feeds?.find(([from]) => from === shown.part)?.[1]) || null : null; const board = home && parts.find((x) => x.device === shown.key && x.module === home); const boardName = board && small(partName(devices.find((d) => d.key === shown.key).modules.find((m) => m.id === home)));
  useEffect(() => { api.current?.join(shown ? { key: shown.key, part: shown.part, by: shown.by, need: shown.need.by, home: board?.fate === "used", state: beyond != null ? "refused" : shown.state, piece: piece ? { there: false, ...drawnAs(next.piece.kind) } : added.length ? { there: true, ...drawnAs(added.at(-1).kind) } : null } : null, run); }, [shownId, shown?.state, beyond != null, run, added.length, board?.fate]); // eslint-disable-line react-hooks/exhaustive-deps
  const law = run?.law ?? null; const gives = Array.isArray(run?.figures?.v) ? (run.figures.v[0] + run.figures.v.at(-1)) / 2 : null; const volts = hand.volts ?? gives;
  useEffect(() => { api.current?.handle?.({ volts: law && volts != null ? (hand.swapped ? -volts : volts) : null, slow: hand.slow ? 0.1 : 1 }); }, [law, volts, hand]);
  useEffect(() => { setHand({ volts: null, swapped: false, slow: false }); }, [held?.key, held?.part, tried]);
  // a part that takes a voltage and does not move: HS's bands say what it does at every one of them. What has died stays dark until somebody puts it back.
  const takes = near && !law && !refused && beyond == null && device && module && !module.offers?.some((o) => o.what === "motion") ? (answers.fed ?? []).find((f) => f.device === device.name && f.module === module.id && (!shown || f.need === shown.need.row.need.key)) ?? null : null;
  const [dead, setDead] = useState(null); const atVolt = takes ? hand.volts ?? (takes.given ? (takes.given[0] + takes.given.at(-1)) / 2 : 0) : null; const band = takes ? bandAt(takes.bands, atVolt) : null; const doesNow = dead ? "may die" : band?.does ?? null;
  useEffect(() => { setDead(null); }, [held?.key, held?.part]); useEffect(() => { if (band?.does === "may die" && !dead) setDead({ volts: atVolt, says: band.says }); }, [band?.does]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { api.current?.handle?.({ does: doesNow }); if (!picked) api.current?.paint?.(held?.key, doesNow && doesNow !== "off" && doesNow !== "may die" ? { [held.part]: { runs: 0xa8783a, holds: 0x3d2f1a, beyond: 0xe0301e }[doesNow] } : {}); }, [doesNow, held?.key, held?.part, picked]); // eslint-disable-line react-hooks/exhaustive-deps
  const lying = JSON.stringify(near ? offers.map((o) => ({ id: id(o), key: o.key, part: o.part, by: o.by })) : []); useEffect(() => { api.current?.mark?.(JSON.parse(lying)); }, [lying, ready]);

  // the meter: at the contacts of the part in front, and of what is to feed it
  const at = near && device && module ? [{ d: device, m: module }, ...(shown ? [{ d: devices.find((d) => d.key === shown.key), m: { id: shown.part, name: shown.name } }] : [])] : [];
  const wanted = meter ? at.filter(({ d, m }) => !places[partKey(d.key, m.id)]).map(({ d, m }) => [d.key, d.map, m.id]) : []; const asking = JSON.stringify(wanted);
  useEffect(() => { for (const [key, map, m] of JSON.parse(asking)) { const keep = (got) => setPlaces((p) => ({ ...p, [partKey(key, m)]: got })); Promise.resolve(onMeter?.(map, m)).then((got) => keep(got?.contacts ?? [])).catch(() => keep([])); } }, [asking]); // eslint-disable-line react-hooks/exhaustive-deps
  const spots = meter ? at.flatMap(({ d, m }, n) => (places[partKey(d.key, m.id)] ?? []).map((c) => ({ ...c, id: `${partKey(d.key, m.id)}/${c.by}/${c.is}`, key: d.key, part: m.id, whose: n ? partName(m) : "" }))) : []; const spot = spots.find((c) => c.id === meter) ?? spots[0] ?? null;
  const [drawn, setDrawn] = useState(false); const fed = spot && shown && !refused && spot.key === held?.key && spot.part === held?.part && spot.by === shown.need.by; // the contact at which something is given just now
  useEffect(() => { setDrawn(Boolean(api.current?.probe?.(spot && !spot.mains ? { key: spot.key, part: spot.part, by: spot.by, needs: spot.is === "takes" } : null))); }, [spot?.id, spot?.mains, ready]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setMeter(null); }, [held?.key, held?.part]);
  // plugs pulled inside a device: HS says whether the rest runs
  const pulled = plugs?.parts.length ? plugs : null; const gone = JSON.stringify(pulled);
  useEffect(() => {
    const p = JSON.parse(gone); setRest(null); api.current?.pull?.(p && { ...p, rest: "" }); if (!p) return undefined; let late = false;
    const keep = (got) => { if (late) return; setRest(got); api.current?.pull?.({ ...p, rest: got.then }); }; Promise.resolve(onWithout?.(now.current.devices.find((d) => d.key === p.key)?.map, p.parts)).then((got) => keep(got ?? { then: "not known", why: "" })).catch(() => keep({ then: "not known", why: "" })); return () => { late = true; };
  }, [gone, ready]); // eslint-disable-line react-hooks/exhaustive-deps

  // a whole that comes together out of its parts, and apart again
  const [whole, setWhole] = useState(null); const [far, setFar] = useState(null); // {groups, missing} while it is shown; how far it is together where a hand has set it, else it goes by itself
  const program = useMemo(() => { const seen_runs = runsOf(made?.playback); return { runs: seen_runs, acts: acting(made?.playback), gear: turning(made?.playback), rules: made?.playback?.rules ?? [] }; }, [made?.playback]);
  const [ran, setRan] = useState(0); const [pace, setPace] = useState(1); const [going, setGoing] = useState(true); const shownRun = program.runs[ran] ?? null; const clock = useRef({ now: null, acts: [] }); clock.current = { run: shownRun?.run ?? null, acts: program.acts };
  useEffect(() => { if (!whole || !shownRun) return; const { run: r } = shownRun; api.current?.program?.({ seconds: r.seconds, pace, going, at: (t) => { const s = signalsAt(r, t); return { turns: turnsAt(made.playback, r, t), on: new Set(program.acts.filter((a) => s[a.name]?.on).flatMap((a) => a.bodies)) }; } }); }, [whole, shownRun]); // eslint-disable-line react-hooks/exhaustive-deps
  const tick = (how) => { api.current?.clock?.(how); if (how.pace != null) setPace(how.pace); if (how.going != null) setGoing(how.going); };
  const build = () => { setRan(0); setPace(1); setGoing(true); back(false); setPicked(null); setPlugs(null); setFar(null); Promise.resolve(api.current?.become?.({ url: made.url, bodies: made.bodies })).then((got) => setWhole(got ?? null)).catch((e) => setError(e?.message || "The whole cannot be drawn.")); };
  const begun = useRef(""); useEffect(() => { if (begin && ready && made && begun.current !== made.url) { begun.current = made.url; build(); } }, [begin, ready, made?.url]); // eslint-disable-line react-hooks/exhaustive-deps
  const [there, setThere] = useState(false); // it is all but together: only then does what its program does make sense
  useEffect(() => { if (!whole) return undefined; const t = setTimeout(() => api.current?.clear?.(words.current.panel?.offsetHeight ?? 0), 60); return () => clearTimeout(t); }, [whole, there, far == null, wide]); // eslint-disable-line react-hooks/exhaustive-deps
  const leave = () => { api.current?.apart?.(); setWhole(null); setFar(null); };
  useEffect(() => { setWhole(null); }, [things, made?.url]);
  now.current.whole = Boolean(whole);
  const drawnNames = new Set((whole?.groups ?? []).flatMap((g) => g.bodies.map((b) => b.name))); const unseen = (whole?.missing ?? []).filter((b) => !drawnNames.has(b.name)); // what belongs to a drawn thing by its name is seen with it
  const nameOf = (g) => (g.kind === "device" ? `Out of ${devices.find((d) => d.key === g.key)?.name ?? made?.things?.[g.key] ?? "what you have"}` : { own: "Yours", make: "Made by hand", buy: "Bought", none: "Not in its parts list", unsaid: "No paper says where it comes from" }[g.kind]);

  // once round, for whoever only looks: it begins by itself when nobody touches anything, and the first touch ends it; nothing is taken out
  const [tour, setTour] = useState(null); const stops = useMemo(() => (ready ? roundOf(devices, api.current?.things) : []), [ready, devices]); const stop = tour == null ? null : stops[tour] ?? null; const free = ready && !held && !picked && !plugs && !whole && !shut && !begin; now.current.stop = stop;
  useEffect(() => {
    if (!free || !stops.length) { setTour(null); return undefined; } if (tour != null) return undefined; const calm = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches; if (calm) return undefined;
    let t = null; let touched = false; const again = () => { if (touched) return; touched = true; clearTimeout(t); }; t = setTimeout(() => { if (!document.hidden) setTour(0); }, QUIET); window.addEventListener("pointerdown", again); window.addEventListener("keydown", again); window.addEventListener("wheel", again); return () => { clearTimeout(t); for (const k of ["pointerdown", "keydown", "wheel"]) window.removeEventListener(k, again); };
  }, [free, stops]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!stop) return undefined; api.current?.paint?.(stop.key, { [stop.part]: 0xbcd6ff }); const t = setTimeout(() => setTour((n) => (n == null || n + 1 >= stops.length ? null : n + 1)), EACH); const end = () => setTour(null); window.addEventListener("pointerdown", end); window.addEventListener("keydown", end); window.addEventListener("wheel", end);
    return () => { clearTimeout(t); for (const k of ["pointerdown", "keydown", "wheel"]) window.removeEventListener(k, end); api.current?.paint?.(stop.key, {}); };
  }, [stop]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { setMet(false); }, [held?.key, held?.part, tried]); useEffect(() => { if (act?.state === "end") setMet(true); }, [act?.state]);
  const step = () => { setHand((h) => ({ ...h, volts: null, swapped: false })); if (piece) setAdded((l) => [...l, next.piece]); if (along) api.current?.along(along.id); onNext(next, trial ? { row: shown.need.row, source: shown.source } : null); };
  const back = useCallback((put) => { setPicked(null); const { parts: all, held: has, onTake: take, onPick: open } = now.current; const p = all.find((x) => x.device === has?.key && x.module === has?.part); if (put && p) take(p, false); const last = put ? now.current.kept.at(-1) ?? null : null; api.current?.back(Boolean(last)); setKept((l) => (last ? l.slice(0, -1) : [])); setHeld(last); setTried(null); if (!last) setAdded([]); open(last ? all.find((x) => x.device === last.key && x.module === last.part)?.key ?? null : null); }, []);
  useEffect(() => {
    if (!held && !wide && !picked) return undefined;
    const key = (e) => { if (e.key !== "Escape" || /^(INPUT|TEXTAREA)$/.test(e.target.tagName)) return; e.preventDefault(); if (picked) pickOf.current?.(null, null); else if (held) back(false); else onWide?.(false); };
    window.addEventListener("keydown", key); return () => window.removeEventListener("keydown", key);
  }, [held, picked, wide, back, onWide]);
  const choose = useRef(null); choose.current = (v) => { const cut = v.indexOf("\u0000"); if (cut > 0) pickOf.current?.(v.slice(0, cut), v.slice(cut + 1)); };
  const flip = (k) => setOn((o) => { const v = !o[k]; if (k === "casing") api.current?.casing(v); else if (k === "sound") api.current?.hear?.(v); else api.current?.run(v); return { ...o, [k]: v }; });

  if (picture) return <div className="gs" data-testid="glass-stage"><img className="gs-still" src={picture} alt={`Inside ${devices.map((d) => d.name).join(" and ")}`} /><div className="gs-bar"><span>This computer draws without a graphics card, so this is a picture.</span><button type="button" onClick={() => setAsked(true)}>Go in anyway, slowly</button></div></div>;

  const is = (n) => (e) => { if (e) words.current[n] = e; else delete words.current[n]; }; const line = (n) => (e) => { if (e) lines.current[n] = e; else delete lines.current[n]; };
  const chosen = picked && devices.find((d) => d.key === picked.key)?.modules.find((m) => m.id === picked.part);
  const pointed = over && !(near && over.key === held?.key && over.part === held?.part) && !(over.key === picked?.key && over.part === picked?.part) ? devices.find((d) => d.key === over.key)?.modules.find((m) => m.id === over.part) : null;
  const assumed = ready ? api.current?.things.flatMap((t) => t.assumed) ?? [] : [];
  const stalled = act?.state === "end" || act?.state === "held"; const alarm = refused || beyond != null || act?.state === "refused" || Boolean(dead) || band?.does === "beyond"; const named = wants.filter((w) => w.asks); const hands = near && law && !refused && beyond == null; const firm = hands ? atVolts(law, volts, true) : null; const fast = firm && firm.state !== "refused" && volts > 0 ? firm.amps : null;
  const turned = hand.volts != null && gives != null && Math.abs(volts - gives) > 0.05; const warm = law && turned ? heatAt(law, volts) : [0, 0]; // HS's warning holds for the supply's volts only
  const colours = Object.fromEntries(devices.map((d) => [d.name, d.colour]));
  const gap = (pulled?.parts ?? []).map((m) => `the ${small(partName(devices.find((d) => d.key === pulled.key)?.modules.find((x) => x.id === m) ?? { name: m }))}`);
  const plain = (t) => (devices.find((d) => d.key === pulled?.key)?.modules ?? []).reduce((s, m) => s.replaceAll(m.id, `the ${small(partName(m))}`), t); // HS names parts by their ids there
  const seen = rest?.parts?.find((r) => r.say && rest.why?.endsWith(r.say)); // whose sentence it is: only its own models stand behind it
  const hurts = refused && shown.volts != null ? bandAt((answers.fed ?? []).find((f) => f.need === shown.need.row.need.key)?.bands, shown.volts)?.says ?? "" : ""; // what would happen, by HS's bands
  // one sentence: what happens now
  const says = dead ? `At ${dead.volts.toFixed(2)} V: ${dead.says} On the screen it stays dark from here; a real one might not come back. Put it back to try again.` : takes && band && (hand.volts != null || takes.given) ? band.says : !shown ? (own ? `Nothing feeds it yet. ${own.own ? `Its own ${small(own.name)}` : `The ${small(own.name)} of ${own.device}`} could${own.volts != null ? `, with ${own.volts} V` : ""}.` : offers.length ? "Nothing here may feed it." : wants.length ? "Nothing here feeds it yet." : module?.offers?.some((o) => o.what === "power") ? "It gives power. Nothing feeds it here." : module?.needs?.length && module.needs.every((n) => n.what === "mechanical") ? "By its map nothing on it is electrical." : "HS has no figure for what feeds it.") : refused ? `Refused. ${first(shown.why)}.${hurts ? ` ${hurts}` : ""}` : beyond != null ? `Too much. ${first(beyond)}.` : act?.state === "refused" ? `Refused. ${act.says}` : act?.state === "held" ? `You hold it. ${act.says}` : act?.state === "still" && law ? act.says
    : act?.state === "end" && run?.state === "one_way" ? "It has met the end and is stalled there." : run ? moves(run) ? `${first(run.says).split(":")[0]}.` : run.says : waiting ? "" : "HS has not worked out what it would do, so it stands still.";
  const chooser = <select aria-label="Choose a part" value="" onChange={(e) => choose.current(e.target.value)}><option value="">Parts</option>{devices.map((d) => <optgroup key={d.key} label={d.name}>{d.modules.map((m) => <option key={m.id} value={`${d.key}\u0000${m.id}`}>{partName(m)}</option>)}</optgroup>)}</select>; // for what lies covered, and for whoever has no mouse
  return (
    <div className="gs" data-testid="glass-stage" data-ready={ready ? "" : undefined} data-wide={wide || undefined} data-held={near || undefined} data-meter={meter ? "" : undefined}>
      <div className="gs-room" ref={host} />
      {!ready && error && <p className="gs-wait" role="alert">It cannot be drawn here: {error}</p>}
      <p className="gs-tag" ref={is("over")} hidden={!pointed}>{pointed && <><strong>{partName(pointed)}</strong><span>{pointed.function}</span>{staysShut(devices, api.current?.things, over.key, over.part) && <em>{staysShut(devices, api.current?.things, over.key, over.part)}</em>}</>}</p>
      {chosen && <div className="gs-tag is-chosen" role="group" aria-label={partName(chosen)} ref={is("chosen")}><strong>{partName(chosen)}</strong><span>{chosen.function}</span><button type="button" className="is-first" onClick={() => outOf.current?.(picked.key, picked.part)}>Take this out</button></div>}
      {stop && <p className="gs-tag" ref={is("tour")} role="status"><strong>{stop.name}</strong><span>{stop.does}</span>{stop.gives && <span>Gives {stop.gives}</span>}{stop.needs && <span>Needs {stop.needs}</span>}{stop.stays && <em>{stop.stays}</em>}</p>}
      {shut && !held && !whole && <section className="gs-says" aria-label="Not to be taken off" data-alarm="" ref={is("panel")}><div role="status"><p>{partName(devices.find((d) => d.key === shut.key)?.modules.find((m) => m.id === shut.part) ?? { name: "This" })}: not to be taken off or apart. {shut.why}</p></div><div className="gs-do"><button type="button" onClick={() => { setShut(null); onPick(null); }}>Understood</button></div></section>}
      {near && module && <>
        <svg className="gs-lines" aria-hidden="true">{named.map((w) => <line key={w.row.key} ref={line(`need ${w.by}`)} />)}{(piece || added.length > 0) && <line ref={line("piece")} />}</svg>
        <h3 className="gs-name" ref={is("name")}>{partName(module)}</h3>
        {named.map((w) => <p key={w.row.key} className="gs-need" ref={is(`need ${w.by}`)}>{w.asks}</p>)}
        {shown && (piece || added.length > 0) && <p className="gs-need" data-there={piece ? undefined : ""} ref={is("piece")}>{piece ? `Missing: ${small(piece)}` : added.at(-1).name}</p>}
        {offers.map((o) => <button key={id(o)} type="button" className="gs-give" ref={is(`give ${id(o)}`)} data-state={o.state} aria-pressed={o === shown} title={o.why} onClick={() => setTried(id(o))}><b>{o.volts != null ? `${o.volts} V` : o.name}</b> {small(o.name)}{o.state === "refused" ? ", refused" : ""}{load(o) && <Load s={load(o)} colours={colours} />}</button>)}
        {kept.map((k) => <button type="button" key={k.part} className="gs-need is-kept" ref={is(`kept ${k.part}`)} onClick={() => outOf.current?.(k.key, k.part)}>{partName(devices.find((d) => d.key === k.key)?.modules.find((m) => m.id === k.part) ?? { name: k.part })} <span ref={is(`amps ${k.part}`)} /></button>)}
        <section className="gs-says" aria-label="What it does" ref={is("panel")} data-alarm={alarm || undefined}>
          {run && !refused && <div className="gs-live" aria-hidden="true" data-stalled={stalled || undefined}><b ref={is("live")} />{fast && <small>stalled at {volts.toFixed(1).replace(/\.0$/, "")} V: {fast[0].toFixed(2)} to {fast[1].toFixed(2)} A</small>}{run.state === "counted" && <small ref={is("count")} />}</div>}
          <div role="status"><p>{says}</p>{stalled && (run?.state === "one_way" || act.state === "held") && (turned ? warm[1] >= 0.5 && <p className="gs-care">Held fast at {volts.toFixed(1)} V it makes {warm[0].toFixed(1)} to {warm[1].toFixed(1)} W of heat.</p> : run?.care?.[0] && <p className="gs-care">{run.care[0]}</p>)}
            {shown && <details><summary>{shown.volts != null ? `${shown.volts} V from ` : "From "}{shown.own ? "its own " : "the "}{small(shown.name)}{shown.own ? "" : ` of ${shown.device}`}. {!refused && DOUBT[shown.state]}{run ? ` Reckoned, not measured; ${run.assumed?.length ?? 0} assumed.` : ""}</summary>
              <ul>{shown.why && <li>{refused ? shown.why : `${first(shown.why)}.`}</li>}{run && <li>{run.says}</li>}{next?.says && <li>{next.says}</li>}{(run?.care ?? []).map((c) => <li key={c} className="gs-care">{c}</li>)}{(run?.assumed ?? []).map((a) => <li key={a}>Assumed: {a}.</li>)}{stalled && <li>The red glow is a sign for the heat, not a temperature.</li>}</ul></details>}</div>
          {meter && <div className="gs-meter" role="group" aria-label="Meter">
            <div className="gs-spots">{spots.map((c) => <button key={c.id} type="button" aria-pressed={c === spot} onClick={() => setMeter(c.id)}>{c.whose ? `${c.whose}: ` : ""}{c.by}</button>)}{!spots.length && <span>{wanted.length ? "" : "HS knows no contacts of this part."}</span>}</div>
            {spot && <p data-mains={spot.mains || undefined}>{spot.mains ? "Mains voltage. No probe goes here." : <>{fed && <b ref={is("volt")} />} {spot.known && spot.shows.length ? <><span>{spot.is === "gives" ? "Should show" : "Takes"}</span> <strong>{spot.shows.join(", ")}</strong></> : "HS does not know what stands here."}{spot.never_above_v != null && <em> Never above {spot.never_above_v} V.</em>}</>}</p>}
            {spot && <details><summary>{spot.from.length ? `From ${spot.from.length} ${spot.from.length === 1 ? "source" : "sources"}. ` : ""}{first(spot.says)}.{!drawn && !spot.mains ? " The places for the probes are not drawn." : ""}</summary><ul><li>{spot.says}</li>{spot.from.map((f, i) => <li key={i}>{f.url ? <a href={f.url} target="_blank" rel="noreferrer">{f.model ?? f.who}</a> : f.model ?? ""} {f.who}</li>)}</ul></details>}</div>}
          {shown && !refused && answers.before?.length > 0 && <details className="gs-before"><summary><b>Before you do it for real:</b> {answers.before[0].why ? `${answers.before[0].why} ` : ""}{answers.before[0].say}{answers.before.length > 1 ? ` And ${answers.before.length - 1} more.` : ""}</summary><ol>{answers.before.map((b, i) => <li key={i}>{b.say}{b.why && <span> {b.why}</span>}{(b.from ?? []).filter((f) => f.url).map((f) => <a key={f.url} href={f.url} target="_blank" rel="noreferrer">{f.model ?? f.who}</a>)}</li>)}</ol></details>}
          {hands && !meter && <div className="gs-hands"><label>Volts <input type="range" min="0" max={Math.ceil(law.most_v * 1.25)} step="0.1" value={volts} data-over={volts > law.most_v || undefined} onChange={(e) => setHand((h) => ({ ...h, volts: Number(e.target.value) }))} /><b>{volts.toFixed(1)} V</b></label>
            <button type="button" aria-pressed={hand.swapped} onClick={() => setHand((h) => ({ ...h, swapped: !h.swapped }))}>Swap the motor's wires</button><button type="button" aria-pressed={hand.slow} onClick={() => setHand((h) => ({ ...h, slow: !h.slow }))}>Ten times slower</button>
            <span>{turned ? `The supply gives ${gives} V: this takes a bench supply.` : "Press on it to hold it."}</span></div>}
          {takes && !meter && <div className="gs-hands"><label>Volts <span className="gs-bands"><span aria-hidden="true">{marksOf(takes.bands).map((m, i) => <i key={i} data-does={m.does} style={{ left: `${100 * m.from}%`, width: `${100 * (m.to - m.from)}%` }} />)}</span><input type="range" min="0" max={reach(takes.bands)} step={reach(takes.bands) > 8 ? 0.1 : 0.01} value={dead ? dead.volts : atVolt} disabled={Boolean(dead)} onChange={(e) => setHand((h) => ({ ...h, volts: Number(e.target.value) }))} /></span><b>{(dead ? dead.volts : atVolt).toFixed(reach(takes.bands) > 8 ? 1 : 2)} V</b></label>
            <span>{hand.volts != null || !takes.given ? "This takes a bench supply." : ""}</span></div>}
          <div className="gs-do">{own && !shown && <button type="button" className="is-first" onClick={() => setTried(ownId)}>Feed it{own.volts != null ? ` ${own.volts} V` : ""} from {own.own ? "its own" : "the"} {small(own.name)}</button>}
            {next && onNext && (piece || along) && (run.state !== "one_way" || met) && <button type="button" className="is-first" onClick={step}>{piece ? `Add the ${small(piece)}` : `Take along: ${small(partName(along))}`}</button>}
            {shown && !refused && beyond == null && !shown.need.joined && <button type="button" className={next && (run.state !== "one_way" || met) ? undefined : "is-first"} onClick={() => onJoin(shown.need.row, shown.source)}>Join them</button>}
            {board && <button type="button" aria-pressed={board.fate === "used"} onClick={() => onTake(board, board.fate !== "used")}>Its own {boardName.split(" with ")[0]} runs too</button>}
            {onMeter && <button type="button" aria-pressed={Boolean(meter)} onClick={() => setMeter(meter ? null : "first")}>Meter</button>}
            <button type="button" onClick={() => back(true)}>Put it back</button>{onWithout && <button type="button" onClick={() => { back(false); setPlugs({ key: null, parts: [] }); }}>Pull a plug</button>}</div>
        </section>
        {[0, 1].map((i) => <p key={i} className="gs-pin" ref={is(`pin ${i}`)} hidden={!(meter && drawn)} />)}</>}
      {whole && <>{whole.groups.map((g) => <p key={g.id} className="gs-from" data-kind={g.kind} ref={is(`from ${g.id}`)}>{nameOf(g)}</p>)}
        <section className="gs-says is-whole" aria-label="How it comes together" ref={is("panel")}><div role="status"><p>{made.name}<span className="gs-going" aria-hidden="true" ref={is("going")} />{shownRun && far == null && <em hidden={!there} ref={is("did")} />}</p>{made.cost && <p className="gs-care">{made.cost}</p>}
          <details><summary>The lowest part comes first here. That is not the order of building.{unseen.length || made.away?.length ? ` ${(made.away?.length ?? 0) + unseen.length} things are not drawn.` : ""}</summary><ul>{whole.groups.map((g) => <li key={g.id}><b>{nameOf(g)}</b>: {linesOf(g.bodies).map((b) => `${b.name}${b.ntd ? ` (NT$${b.ntd})` : ""}`).join(", ")}</li>)}{(made.away ?? []).map((a) => <li key={a.name}>{a.name}: {a.why}</li>)}{unseen.map((b) => <li key={b.label}>{b.name}: not drawn</li>)}</ul></details>
          {shownRun ? <details><summary>By its own program, in HS's simulation: {program.rules.filter((r) => r.result === "passed").length} of {program.rules.length} rules kept. Nothing was built.</summary><ul>{program.rules.map((r) => <li key={r.id} className={r.result === "passed" ? undefined : "gs-care"}>{r.says}: {r.result}{r.why ? `, ${r.why}` : ""}</li>)}{program.gear && <li>{program.gear.basis}</li>}<li>{made.playback.boundary}</li></ul></details> : made.playback && <p className="gs-care">HS has not run its program{made.playback.why ? `: ${made.playback.why}` : ""}. So it stands still.</p>}</div>
          {shownRun && far == null && <div className="gs-run" hidden={!there} role="group" aria-label="What its program does"><ul>{program.acts.map((a) => <li key={a.name}><i aria-hidden="true" />{a.says} <b ref={is(`act ${a.name}`)} /></li>)}</ul>
            <div className="gs-hands"><button type="button" onClick={() => tick({ going: !going })}>{going ? "Hold" : "Go on"}</button><input type="range" min="0" max={shownRun.run.seconds} step="0.05" defaultValue="0" aria-label="Moment of the run" ref={is("time")} onChange={(e) => tick({ t: Number(e.target.value) })} /><span ref={is("clock")} /><button type="button" aria-pressed={pace > 1} onClick={() => tick({ pace: pace > 1 ? 1 : 10 })}>Ten times faster</button>
              {program.runs.length > 1 && program.runs.map((r, i) => <button key={i} type="button" aria-pressed={i === ran} onClick={() => { setRan(i); setGoing(true); }}>{(r.run.hs_did ?? []).filter((d) => !/let go/.test(d.what)).map((d) => d.what).join(", ") || r.run.says}</button>)}</div></div>}
          <div className="gs-hands"><label>Apart <input type="range" min="0" max="1" step="0.005" defaultValue="0" aria-label="How far it is together" ref={is("knob")} onChange={(e) => { const k = Number(e.target.value); setFar(k === 1 ? null : k); api.current?.together?.(k); }} /> Together</label>{far != null && <span>Held by hand.</span>}
            <button type="button" aria-pressed={on.casing} onClick={() => flip("casing")}>Shell</button>{devices.length > 0 && <button type="button" onClick={leave}>Back to the parts</button>}{onWide && <button type="button" onClick={() => onWide(!wide)}>{wide ? "Back to the lists" : "Whole window"}</button>}</div></section></>}
      {plugs && !held && <section className="gs-says" aria-label="Plugs" ref={is("panel")} data-alarm={rest?.then === "stops" || undefined}><div role="status"><p>{!pulled ? "Click on a part to pull its plug." : !rest ? "" : `Without ${gap.length > 1 ? `${gap.slice(0, -1).join(", ")} and ${gap.at(-1)}` : gap[0]} it ${REST[rest.then] ?? "stands still here: HS does not know whether it runs"}.`}</p>
        {rest?.why && <details><summary>{first(plain(rest.why))}.{seen?.models?.length ? ` ${seen.models.join(", ")}.` : ""}</summary><ul>{(rest.parts ?? []).map((r, i) => <li key={i}>{r.say} {(r.models ?? []).join(", ")}, {r.rests_on}.</li>)}</ul></details>}</div>
        <div className="gs-do"><button type="button" className="is-first" onClick={() => setPlugs(null)}>Put all plugs back</button>{chooser}</div></section>}
      {!held && pulled?.parts.map((m, i) => <p key={m} className="gs-need is-out" ref={is(`pulled ${m}`)}>{gap[i][4]?.toUpperCase()}{gap[i].slice(5)}: plug out</p>)}
      {ready && <div className="gs-bar" hidden={(Boolean(plugs) || Boolean(whole) || Boolean(shut)) && !held}>{made && !held && <button type="button" className="is-first" onClick={build}>Put it together</button>}<button type="button" onClick={() => flip("running")}>{on.running ? "Stop" : "Run"}</button><button type="button" aria-pressed={on.casing} onClick={() => flip("casing")}>Shell</button>{held ? law && <button type="button" aria-pressed={on.sound} onClick={() => flip("sound")}>Sound</button> : <>{onWithout && <button type="button" onClick={() => setPlugs({ key: null, parts: [] })}>Pull a plug</button>}{stops.length > 0 && <button type="button" onClick={() => setTour(0)}>Show me round</button>}</>}
        {chooser}
        <span className="gs-views">{VIEWS.map(([k, n]) => <button key={k} type="button" onClick={() => api.current?.view(k)}>{n}</button>)}</span>
        {onWide && <button type="button" onClick={() => onWide(!wide)}>{wide ? "Back to the lists" : "Whole window"}</button>}</div>}
      {ready && !whole && assumed.length > 0 && <details className="gs-true"><summary>How such a device works, not worked out for yours. {assumed.length} things assumed</summary><ul>{assumed.map((a) => <li key={a}>{a}</li>)}</ul></details>}
    </div>
  );
}
