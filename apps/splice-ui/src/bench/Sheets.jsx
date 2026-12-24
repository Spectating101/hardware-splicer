import { useEffect, useState } from "react";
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

const Chip = ({ device, from }) => <i className={`dk-chip${device ? "" : ` is-${from}`}`} style={device ? { background: device.colour } : undefined} aria-hidden="true">{device?.letter}</i>;

function OpenOn({ rows }) {
  return rows.length > 0 && <section><h3>Open on it</h3><ul className="dk-faults">{rows.map((f) => <li key={f.key} data-stops={f.stops || undefined}><span>{f.says}</span>{f.instead && <p>Instead: {f.instead}</p>}<small>{f.by}</small></li>)}</ul></section>;
}

/** What a chosen part is, where it comes from, what it asks and gives, what it costs, where it goes in, and what is open on it. */
export function PartSheet({ part, model, faults, step, steps, joins, onStep, onPick, onClose, onPanel }) {
  const device = model.devices.find((d) => d.key === part.device);
  const map = useMap(device?.map);
  const module = moduleOf(map, part);
  const own = faults.filter((f) => f.on.includes(part.key) || part.device && f.on.includes(part.device));
  const mine = joins.filter((j) => [j.a, j.b].some((n) => n === part.name));
  const source = part.device ? device : null;
  const from = device ? `Out of ${device.name}` : FROM[part.from] ?? "To buy";
  const of = (part.of ?? []).map((k) => model.parts.find((p) => p.key === k)).filter(Boolean);
  return (
    <div className="dk-sheet" data-testid="part-sheet">
      <Head chip={<Chip device={source} from={part.from} />} title={part.name} from={`${from}${part.qty > 1 && part.from !== "none" ? `, ${part.qty} of them` : ""}`} onClose={onClose} />
      <div className="dk-sheet-body">
        {(module || part.says) && <p>{module?.function ?? part.says}</p>}
        <dl className="dk-facts">
          {device && <Fact name="Comes from"><button type="button" className="bd-link" onClick={() => onPick(device.key)}>{device.name}</button></Fact>}
          {of.length > 0 && <Fact name="Made of">{of.map((p, i) => <span key={p.key}>{i > 0 && ", "}<button type="button" className="bd-link" onClick={() => onPick(p.key)}>{p.name.split(",")[0]}</button></span>)}</Fact>}
          <Fact name="Needs">{module?.needs?.length ? <Asks rows={module.needs} /> : part.from === "made" || part.from === "none" ? "nothing noted" : "HS does not know"}</Fact>
          <Fact name="Gives">{module?.offers?.length ? <Asks rows={module.offers} /> : module?.gives?.length ? module.gives.join(", ") : part.from === "made" || part.from === "none" ? "nothing noted" : "HS does not know"}</Fact>
          <Fact name="Joined to">{mine.length ? <ul className="dk-asks">{mine.map((j, i) => <li key={i} data-state={j.state}>{j.a === part.name ? j.b : j.a}: {j.says}</li>)}</ul> : <>nobody has written it down. <button type="button" className="bd-link" onClick={() => onPanel("joins")}>See the joins</button></>}</Fact>
          <Fact name="Price">{part.inside || part.taken || device && part.ntd == null ? "comes with the device" : part.from === "made" ? "in the parts it is made of" : part.from === "own" ? "yours" : part.ntd == null ? "no price yet" : <>NT${part.ntd.toLocaleString("en-US")}{part.qty > 1 && " each"}, {KIND[part.kind] ?? "not checked"}{part.seen && `, seen ${/^\d{4}-\d\d-\d\d$/.test(part.seen) ? day(part.seen) : part.seen}`}{part.link && <>. <a href={part.link} target="_blank" rel="noreferrer noopener">{part.shop ? `Open it at ${part.shop}` : "Open the shop page"}</a></>}</>}</Fact>
          <Fact name="Mounted in">{step != null ? <button type="button" className="bd-link" onClick={() => onStep(step)}>{steps[step].title}</button> : steps.length ? "no step names it" : "there are no steps yet"}</Fact>
        </dl>
        <OpenOn rows={own} />
        {part.note && <section><h3>Note</h3><p>{part.note}</p></section>}
        <p className="bd-quiet">{!part.bodies.length ? "It is not drawn in the 3D model." : part.how === "name" ? "HS found it in the 3D model by its name; look whether that is right." : part.from === "none" ? "It stands in the 3D model and in no parts list." : ""}</p>
      </div>
    </div>
  );
}

/** An old device of this project: what is taken out of it, and what its map says is worth taking. */
export function DeviceSheet({ device, model, faults, onPick, onClose }) {
  const map = useMap(device.map);
  const parts = model.parts.filter((p) => p.device === device.key);
  const row = model.parts.find((p) => p.key === device.row);
  return (
    <div className="dk-sheet" data-testid="device-sheet">
      <Head chip={<Chip device={device} />} title={device.name} from={map ? map.name : device.map ? "Opening its map…" : "HS has no map of it: measure before you use it"} onClose={onClose} />
      <div className="dk-sheet-body">
        {device.says && <p>{cap(device.says)}</p>}
        {row && <dl className="dk-facts"><Fact name="Price">{row.ntd == null ? "no price yet" : <>NT${row.ntd.toLocaleString("en-US")}, {KIND[row.kind] ?? "not checked"}{row.seen && `, seen ${day(row.seen)}`}</>}{row.link && <>. <a href={row.link} target="_blank" rel="noreferrer noopener">Open the page</a></>}</Fact></dl>}
        <section><h3>In this design</h3>{parts.length ? <ul className="dk-plain">{parts.map((p) => <li key={p.key}><button type="button" className="bd-link" onClick={() => onPick(p.key)}>{p.name}</button></li>)}</ul> : <p>No part is taken out of it yet.</p>}</section>
        <OpenOn rows={faults.filter((f) => f.on.includes(device.key))} />
        {map && <section><h3>What is inside</h3><ul className="dk-plain">{map.modules.map((m) => <li key={m.id}><strong>{m.name.split(":")[0]}</strong><span>{m.function}</span></li>)}</ul><a href={mapAddress(map.id)}>Read the whole map</a></section>}
      </div>
    </div>
  );
}
