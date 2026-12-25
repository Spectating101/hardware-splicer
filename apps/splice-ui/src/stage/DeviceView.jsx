import { useEffect, useMemo, useRef, useState } from "react";
import { drawnUrl } from "../bench/buildsApi.js";
import { InsideMap } from "../bench/InsideMap.jsx";
import { drawnBySoftware } from "../bench/studio.js";
import { staysShut } from "./GlassStage.jsx";
import { partName } from "./offers.js";
import "./stage.css";

const COLOUR = { suspect: 0xffa030, fault: 0xff3a28 }; const SAYS = { suspect: "suspect", cleared: "cleared", fault: "at fault" };
const KEY = "thing"; const nothing = () => {};

/**
 * One device from the inside, to look at and point at: drawn in glass and running where somebody has drawn it, as the plain map where nobody has. Nothing is taken out or joined here.
 * ``map``: the whole answer of /v1/splice-maps/ID; ``marks``: {module: "suspect" | "cleared" | "fault"}; ``chosen``: a module, ``onPick(module | null)``.
 * It shows the kind of device HS knows, not the one that lies on somebody's table, and says so.
 */
export default function DeviceView({ map, marks = NO_MARKS, chosen = null, onPick = nothing }) {
  const plain = useMemo(() => !map.drawn?.glb || drawnBySoftware(), [map]); const device = useMemo(() => ({ key: KEY, name: map.start?.name ?? map.name, letter: "A", colour: "#4a90c2", modules: map.modules }), [map]);
  const parts = useMemo(() => map.modules.map((m) => ({ key: `${KEY}/${m.id}`, name: partName(m), device: KEY, module: m.id, fate: "unsaid" })), [map]);
  if (plain) return <div className="dv" data-testid="device-view"><InsideMap devices={[device]} parts={parts} rows={NO_ROWS} marks={marks} chosen={chosen && `${KEY}/${chosen}`} onPick={(k) => onPick(k ? k.slice(KEY.length + 1) : null)} /></div>;
  return <Drawn device={device} url={drawnUrl(map.id, "glb", map.drawn.glb)} marks={marks} chosen={chosen} onPick={onPick} />;
}
const NO_MARKS = {}; const NO_ROWS = [];

function Drawn({ device, url, marks, chosen, onPick }) {
  const host = useRef(null); const api = useRef(null); const words = useRef({}); const now = useRef({}); const [ready, setReady] = useState(false); const [error, setError] = useState(""); const [over, setOver] = useState(null); const [things, setThings] = useState(null);
  const named = [...new Set([...Object.keys(marks), ...(chosen ? [chosen] : [])])].filter((id) => device.modules.some((m) => m.id === id)); now.current = { onPick, named };
  useEffect(() => {
    let gone = false; let was = null; setReady(false); setError("");
    const put = (name, at) => { const e = words.current[name]; const room = host.current; if (!e || !room) return; e.style.visibility = "visible"; e.style.transform = `translate(${Math.round(Math.min(Math.max(at[0] - e.offsetWidth / 2, 8), room.clientWidth - e.offsetWidth - 8))}px, ${Math.round(Math.max(at[1] - e.offsetHeight - 10, 8))}px)`; };
    const tell = (s) => { for (const p of api.current?.places?.(KEY, now.current.named) ?? []) put(p.part, p.at); if (s.over) put("over", s.over.at); const part = s.over?.part ?? null; if (part !== was) { was = part; setOver(part); } };
    import("./show.js").then(({ show }) => (gone ? null : show(host.current, { things: [{ key: KEY, url }], tell, onPick: (_, part) => now.current.onPick(part) }))).then((x) => { if (!x) return; if (gone) { x.dispose(); return; } api.current = x; setThings(x.things); setReady(true); }).catch((e) => { if (!gone) setError(e?.message || "This browser cannot draw it."); });
    return () => { gone = true; api.current?.dispose(); api.current = null; };
  }, [url]);
  const colours = JSON.stringify(Object.fromEntries([...Object.entries(marks).filter(([, s]) => COLOUR[s]).map(([id, s]) => [id, COLOUR[s]]), ...(chosen && !COLOUR[marks[chosen]] ? [[chosen, 0x6fb0ff]] : [])]));
  useEffect(() => { if (ready) api.current?.paint?.(KEY, JSON.parse(colours)); }, [ready, colours]);
  const of = (id) => device.modules.find((m) => m.id === id); const pointed = over && !named.includes(over) ? of(over) : null; const is = (n) => (e) => { if (e) words.current[n] = e; else delete words.current[n]; }; const why = (id) => staysShut([device], things, KEY, id);
  return (
    <div className="gs dv" data-testid="device-view" data-ready={ready ? "" : undefined}><div className="gs-room" ref={host} />
      {error && <p className="gs-wait" role="alert">It cannot be drawn here: {error}</p>}
      <p className="gs-tag" ref={is("over")} hidden={!pointed}>{pointed && <><strong>{partName(pointed)}</strong><span>{pointed.function}</span>{why(over) && <em>{why(over)}</em>}</>}</p>
      {ready && named.map((id) => <button key={id} type="button" className="gs-mark" data-state={marks[id]} aria-pressed={id === chosen} ref={is(id)} onClick={() => onPick(id)}>{partName(of(id))}{marks[id] ? `: ${SAYS[marks[id]] ?? marks[id]}` : ""}</button>)}
      <p className="gs-kind">What HS knows of this kind of device, not of yours.</p></div>
  );
}
