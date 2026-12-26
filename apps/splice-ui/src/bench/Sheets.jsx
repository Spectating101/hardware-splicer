import { useContext, useEffect, useState } from "react";
import { Do } from "./AtAGlance.jsx";
import { Pins } from "./Circuit.jsx";
import { DeskContext } from "./deskContext.jsx";
import { useIde } from "./ide.jsx";
import { brief, FATES, chipStyle } from "./splice.js";
import { getDeviceMap } from "./buildsApi.js";
import { day } from "./buildWords.js";
import { mapAddress } from "./DeviceMap.jsx";
import { Icon } from "./icons.jsx";

const KIND = { shop: "shop price", used: "used price", estimate: "an estimate, no page", found: "found at a shop" };
const FROM = { buy: "To buy", own: "At hand", made: "Made by hand", none: "Drawn, and in no list" };
const cap = (t) => `${t[0].toUpperCase()}${t.slice(1)}`;
const known = new Map();

/** The map of a device, fetched once. */
export function useMap(id) {
  const [map, setMap] = useState(known.get(id) ?? null);
  useEffect(() => {
    if (!id) { setMap(null); return undefined; }
    if (known.has(id)) { setMap(known.get(id)); return undefined; }
    const stop = new AbortController();
    getDeviceMap(id, stop.signal).then((m) => { known.set(id, m); setMap(m); }).catch(() => {});
    return () => stop.abort();
  }, [id]);
  return map;
}

/** Several maps by their id, each as soon as it is there. */
export function useMaps(ids) {
  const [maps, setMaps] = useState({});
  const key = [...new Set(ids.filter(Boolean))].sort().join(" ");
  useEffect(() => {
    const stop = new AbortController();
    for (const id of key ? key.split(" ") : []) (known.has(id) ? Promise.resolve(known.get(id)) : getDeviceMap(id, stop.signal)).then((m) => { if (!m?.modules) return; known.set(id, m); if (!stop.signal.aborted) setMaps((now) => ({ ...now, [id]: m })); }).catch(() => {});
    return () => stop.abort();
  }, [key]);
  return maps;
}

/** The module of a device that a part is, by the words both use. */
export function moduleOf(map, part) {
  if (!map) return null;
  if (part.module) return map.modules.find((m) => m.id === part.module) ?? null;
  const said = part.name.toLowerCase();
  const by = [[/screen|glass|display/, /display|screen/], [/front camera/, /front_camera/], [/camera/, /camera/], [/back|frame/, /^$/], [/speaker/, /speaker/], [/battery/, /battery/], [/usb|charg/, /charging/], [/main ?board|computer/, /main_board/], [/power supply|supply|adapter/, /supply|adapter|psu/], [/motor/, /motor/]];
  const found = by.find(([re]) => re.test(said));
  return found ? map.modules.find((m) => found[1].test(m.id)) ?? null : null;
}

function Head({ chip, title, from, onClose }) {
  return <header className="dk-sheet-head">{chip}<div><h2>{title}</h2><p>{from}</p></div><button type="button" className="wb-btn" aria-label="Close" onClick={onClose}><Icon name="close" size={14} /></button></header>;
}

const Fact = ({ name, children }) => <div><dt>{name}</dt><dd>{children}</dd></div>;
const first = (t = "") => (/^.{20,}?[.!?](?=\s|$)/.exec(t)?.[0] ?? t);

export function Asks({ rows }) {
  return <ul className="dk-asks">{rows.map((n, i) => <li key={i}><details><summary>{n.by ? cap(n.by) : cap(n.what)}: {first(n.say)}</summary><p>{n.say}</p></details></li>)}</ul>;
}

const Chip = ({ device, from }) => <i className={`dk-chip${device ? "" : ` is-${from}`}`} style={device ? chipStyle(device.colour) : undefined} aria-hidden="true">{device?.letter}</i>;

/** What a part hangs on inside its own device, as the map has it. That is how it was built, and no join of this design. */
function InsideIt({ module, parts }) {
  const joined = module.joined;
  const to = (joined.to ?? []).map((id) => parts.find((p) => p.module === id)?.name ?? id.replaceAll("_", " ")); // as the list beside it calls them
  return <>by its map: {[joined.how].flat().filter(Boolean).join(" and ") || "joined"}{to.length > 0 && ` to ${to.map((t) => t.toLowerCase()).join(", ")}`}.{joined.say && ` ${joined.say}`}</>;
}

/** The open points of a part in a few words; the whole text stands where it was found. */
function OpenOn({ rows, onPanel }) {
  return rows.length > 0 && <section><h3>Open on it</h3><ul className="dk-faults">{rows.map((f) => <li key={f.key} data-stops={f.stops || undefined}><button type="button" className="bd-link" onClick={() => onPanel(f.step === "open" ? "overview" : f.step ?? "tests")}>{brief(f.says, 90)}</button></li>)}</ul></section>;
}

/** Whose reading the splice is. HS's own stays marked until a person has looked at it. */
function Reading({ record, onConfirm }) {
  if (!record?.by) return null;
  return <p className="bd-quiet dk-reading">{record.confirmed ? `Read by ${record.by}, confirmed on ${day(record.confirmed)}.` : <>Read by {record.by}. Nobody has confirmed it. <button type="button" className="bd-link" onClick={onConfirm}>It is right</button></>}</p>;
}

/** What a chosen part is, where it comes from, what it asks and gives, what it costs, where it goes in, and what is open on it. */
export function PartSheet({ wired = null, onWire, part, model, faults, step, steps, joins, onJoin, onTake, busy, onStep, onPick, onClose, onPanel, planned = true }) {
  const device = model.devices.find((d) => d.key === part.device);
  const map = useMap(device?.map);
  const module = moduleOf(map, part);
  const own = faults.filter((f) => f.on.includes(part.key) || part.device && f.on.includes(part.device));
  const mine = joins.filter((r) => device ? r.on[0] === device.name && r.on.some((n) => n && n !== device.name && part.module && n.toLowerCase().startsWith(part.name.toLowerCase())) : r.on.includes(part.name) || part.number && r.lines?.includes(part.number));
  const source = part.device ? device : null;
  const from = device ? `Out of ${device.name}` : FROM[part.from] ?? "To buy";
  const { wide } = useIde();
  const desk = useContext(DeskContext);
  const unknown = wide && wired ? [] : wide ? [!module?.needs?.length && "what it needs", !(module?.offers?.length || module?.gives?.length) && "what it gives", !mine.length && "what it is joined to"].filter(Boolean) : []; // said once, in one line
  const of = (part.of ?? []).map((k) => model.parts.find((p) => p.key === k)).filter(Boolean);
  return (
    <div className="dk-sheet" data-testid="part-sheet">
      <Head chip={<Chip device={source} from={part.from} />} title={part.name} from={`${from}${part.qty > 1 && part.from !== "none" ? `, ${part.qty} of them` : ""}`} onClose={onClose} />
      <div className="dk-sheet-body">
        {wide && <Do label="What you can do with it" items={[part.link && ["cart", "Shop page", part.link], part.from === "buy" && ["search", "Find another", desk?.ask && (() => desk.ask(`Find another "${part.name}" that fits the same place: cheaper, or easier to get here. Tell me what would change before you change it.`, { kind: "part", key: part.key, name: part.name })), "Nobody is ready to look for one"],
          step != null && ["play", "The step it goes in", () => onStep(step)], mine.length > 0 && ["plug", "Its joins", () => onJoin(mine[0].key)]]} />}
        {(module || part.says) && <p>{module?.function ?? part.says}</p>}
        {module?.stays && <p className="dk-shut" role="note">Not to be taken off or apart. {module.stays.say ?? module.stays}</p>}
        {part.fate === "unsaid" && onTake && !module?.stays && <button type="button" className="wb-btn is-primary dk-take" disabled={busy} onClick={() => onTake(part, true)}>Take this</button>}
        {part.fate && <section><h3>In this design: {FATES[part.fate] ?? FATES.unsaid}</h3><p>{part.says || (part.fate === "unsaid" ? "The design's papers do not say what happens to it." : "")}</p>{part.quote ? <p className="bd-quiet">From your words: <q>{part.quote}</q></p> : part.said && part.said !== "you" && <p className="bd-quiet">From: {part.said}</p>}</section>}
        <dl className="dk-facts">
          {device && <Fact name="Comes from"><button type="button" className="bd-link" onClick={() => onPick(device.key)}>{device.name}</button></Fact>}
          {of.length > 0 && <Fact name="Made of">{of.map((p, i) => <span key={p.key}>{i > 0 && ", "}<button type="button" className="bd-link" onClick={() => onPick(p.key)}>{p.name.split(",")[0]}</button></span>)}</Fact>}
          {!(wide && wired) && !unknown.includes("what it needs") && <Fact name="Needs">{module?.needs?.length ? <Asks rows={module.needs} /> : part.from === "made" || part.from === "none" ? "nothing noted" : "HS does not know"}</Fact>}
          {!(wide && wired) && !unknown.includes("what it gives") && <Fact name="Gives">{module?.offers?.length ? <Asks rows={module.offers} /> : module?.gives?.length ? module.gives.join(", ") : part.from === "made" || part.from === "none" ? "nothing noted" : "HS does not know"}</Fact>}
          {device && module?.joined && <Fact name="Inside the device"><InsideIt module={module} parts={model.parts.filter((p) => p.device === part.device)} /></Fact>}
          {!(wide && wired) && !unknown.includes("what it is joined to") && <Fact name={device && module?.joined ? "Joined to, in this design" : "Joined to"}>{mine.length ? <ul className="dk-asks">{mine.map((r) => <li key={r.key}><button type="button" className="bd-link" onClick={() => onJoin(r.key)}>{r.title}</button>: {{ reckoned: "holds by the figures, not measured", fits: "fits", refused: "refused", open: "still open", not_known: "not known", missing: "something is missing", drawn: "in the design, not measured" }[r.state]}</li>)}</ul> : <>nobody has written it down. <button type="button" className="bd-link" onClick={() => onPanel("joins")}>See the joins</button></>}</Fact>}
          <Fact name="Price">{part.inside || part.taken || device && part.ntd == null ? "comes with the device" : part.from === "made" ? "in the parts it is made of" : part.from === "own" ? "yours" : part.ntd == null ? "no price yet" : <>NT${part.ntd.toLocaleString("en-US")}{part.qty > 1 && " each"}, {KIND[part.kind] ?? "not checked"}{part.seen && `, seen ${/^\d{4}-\d\d-\d\d$/.test(part.seen) ? day(part.seen) : part.seen}`}{part.link && !wide && <>. <a href={part.link} target="_blank" rel="noreferrer noopener">{part.shop ? `Open it at ${part.shop}` : "Open the shop page"}</a></>}</>}</Fact>
          <Fact name="Mounted in">{step != null ? <button type="button" className="bd-link" onClick={() => onStep(step)}>{steps[step].title}</button> : steps.length ? "no step names it" : "there are no steps yet"}</Fact>
        </dl>
        {wired && <>{wired.part.does && <p className="ct-does">{wired.part.does}.</p>}<Pins c={wired.c} n={wired.n} part={wired.part} onPick={onWire} /></>}
        {unknown.length > 0 && <p className="bd-quiet">Not known: {unknown.join(", ")}.</p>}
        <OpenOn rows={own} onPanel={onPanel} />
        {part.note && <section><h3>Note</h3><p>{part.note}</p></section>}
        <p className="bd-quiet">{!planned ? "" : !part.bodies.length ? "It is not drawn in the 3D model." : part.how === "name" ? "HS found it in the 3D model by its name; look whether that is right." : part.from === "none" ? "It stands in the 3D model and in no parts list." : ""}</p>
      </div>
    </div>
  );
}

/** An old device of this project: what is taken out of it, and what its map says is worth taking. */
export function DeviceSheet({ device, model, faults, record, onConfirm, onTake, busy, error, onPick, onClose, onPanel }) {
  const map = useMap(device.map);
  const parts = model.parts.filter((p) => p.device === device.key);
  const row = model.parts.find((p) => p.key === device.row);
  return (
    <div className="dk-sheet" data-testid="device-sheet">
      <Head chip={<Chip device={device} />} title={device.name} from={map ? map.name : device.map ? "Opening its map…" : "HS has no map of it: measure before you use it"} onClose={onClose} />
      <div className="dk-sheet-body">
        {device.says && <p>{cap(device.says)}</p>}
        {row && <dl className="dk-facts"><Fact name="Price">{row.ntd == null ? "no price yet" : <>NT${row.ntd.toLocaleString("en-US")}, {KIND[row.kind] ?? "not checked"}{row.seen && `, seen ${day(row.seen)}`}</>}{row.link && <>. <a href={row.link} target="_blank" rel="noreferrer noopener">Open the page</a></>}</Fact></dl>}
        {parts.some((p) => !p.inside) && <section><h3>What is inside, and what this design does with it</h3><ul className="dk-fates">{parts.filter((p) => !p.inside).map((p) => <li key={p.key} data-fate={p.fate}><button type="button" className="bd-link" onClick={() => onPick(p.key)}>{p.name}</button>
          {map?.modules.find((m) => m.id === p.module)?.stays ? <span>not to be taken off</span> : p.fate === "unsaid" ? <button type="button" className="wb-btn" disabled={busy} aria-label={`Take the ${p.name}`} onClick={() => onTake(p, true)}>Take this</button> : p.taken ? <button type="button" className="wb-btn" disabled={busy} onClick={() => onTake(p, false)}>Put it back</button> : <span>{FATES[p.fate] ?? "used"}</span>}</li>)}</ul>
          {error && <p className="bd-error" role="alert">{error}</p>}</section>}
        {map?.splices?.length > 0 && <details className="bd-fold"><summary>What it can become <span className="bd-n">{map.splices.length}</span></summary><ul className="dk-plain">{map.splices.map((x) => <li key={x.function}><strong>{cap(x.function)}</strong><span>{x.effort}{x.done_before ? ". Done before" : ". Nobody found who did it"}</span></li>)}</ul></details>}
        {map?.hazards?.length > 0 && <details className="bd-fold"><summary>What is never done</summary><ul className="dk-plain">{map.hazards.map((h, i) => <li key={i}><strong>{h.rule}</strong><span>{h.say}</span></li>)}</ul></details>}
        <OpenOn rows={faults.filter((f) => f.on.includes(device.key))} onPanel={onPanel} />
        {map && <a href={mapAddress(map.id)}>Read the whole map of this device</a>}
        <Reading record={record} onConfirm={onConfirm} />
      </div>
    </div>
  );
}
