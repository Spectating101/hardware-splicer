import { ago, draftSays, outcome, stands } from "./buildWords.js";
import { exampleCards } from "./Examples.jsx";
import { Icon } from "./icons.jsx";
import { groupProjectsByName } from "../projectSession/SavedProjects.jsx";
import { faceOf, families } from "./versions.js";

const LIVE = { working: "running", asking: "problems", waiting: "unknown" };
const kindOf = (b) => (b.kept ? null : b.status?.kind ?? (b.state === "running" ? "working" : b.stage === "question" ? "asking" : null));
const bare = (name) => name.replace(/\s*\[made by HS.*\]$/, "").replace(/\s*\(.*\)\s*$/, "");

/** What a thing on the table is called: by its name, else by what it is. */
export const nameOf = (r) => r.name || (r.say ? `${r.say.replace(/^an? /i, "")[0].toUpperCase()}${r.say.replace(/^an? /i, "").slice(1)}` : r.want === "repair" ? "Something broken" : "Something to understand");

/** What one can open, in the order it is reached for. ``list``: it has a list of its own beside the work; the others are places. */
export const VIEWS = [
  { key: "projects", name: "Projects", icon: "projects", list: true },
  { key: "repairs", name: "Repairs", icon: "mend", list: true },
  { key: "devices", name: "Devices", icon: "device", list: true },
  { key: "examples", name: "Examples", icon: "layers", list: true },
  { key: "tools", name: "Tools", icon: "tool" },
  { key: "help", name: "Help", icon: "help" },
];
/** The list that belongs to a place. */
export const viewOf = (at) => ({ home: "projects", project: "projects", new: "projects", repair: "repairs", map: "devices", example: "examples", examples: "examples", tools: "tools", help: "help" }[at] ?? "projects");

export function Rail({ at, open, onPick, counts = {} }) {
  return <nav className="ide-rail" aria-label="Main">{VIEWS.map((v) => <button key={v.key} type="button" aria-current={v.key === at ? "page" : undefined} aria-expanded={v.list ? v.key === at && open : undefined} onClick={() => onPick(v)}>
    <Icon name={v.icon} size={20} /><span>{v.name}</span>{counts[v.key] > 0 && <i aria-label={`${counts[v.key]} waiting`}>{counts[v.key]}</i>}</button>)}</nav>;
}

function Row({ on, tone, mark, name, says, title, onOpen }) {
  return <li><button type="button" className="ide-row" aria-current={on ? "true" : undefined} title={title} onClick={onOpen}>{mark ?? <i className={`ide-dot is-${tone ?? "none"}`} aria-hidden="true" />}<span>{name}</span>{says && <small>{says}</small>}</button></li>;
}

/** One request is one row, whatever number of designs it took. What waits for the person stands first. */
export function projectRows(builds, now) {
  const order = new Map(builds.map((b, i) => [b.id, i]));
  return families(builds).map((versions) => {
    const face = faceOf(versions); const live = versions.map((b) => [kindOf(b), b]).find(([k, b]) => LIVE[k] && !(k === "asking" && builds.some((o) => o.after === b.id)));
    const b = live?.[1] ?? face; const said = outcome(b);
    return { id: b.id, title: b.title, versions, on: versions.some((v) => v.id === now), tone: live ? LIVE[live[0]] : said.tone, stands: Boolean(live) || stands(face), live: Boolean(live), old: !live && face.fold,
      says: live ? b.status?.says ?? said.label : stands(face) ? said.label : draftSays(face), first: Math.min(...versions.map((v) => order.get(v.id))), when: ago(versions.at(-1).started_at) };
  }).sort((a, b) => b.live - a.live || a.first - b.first);
}

function Projects({ builds, reads, now, onOpen, saved, onOpenSaved, boards, onOpenBoard }) {
  const rows = projectRows(builds, now);
  const line = (r) => <Row key={r.id} on={r.on} tone={r.tone} name={r.title} title={`${r.title}. ${r.says}, ${r.when}`} says={r.live ? "now" : r.versions.length > 1 ? `v${r.versions.length}` : null} onOpen={() => onOpen(r.id)} />;
  const drafts = rows.filter((r) => !r.stands);
  return <>
    <ul>{rows.filter((r) => r.stands).map(line)}</ul>
    {!rows.length && (reads ? <p className="ide-none" role="status">Reading your projects…</p> : !boards.length && <p className="ide-none">What you design stands here.</p>)}
    {boards.length > 0 && <details open><summary>Boards<small>{boards.length}</small></summary><ul>{boards.map((r) => <Row key={r.id} on={now === r.id} mark={<Icon name="board" size={14} />} name={nameOf(r)} onOpen={() => onOpenBoard(r.id)} />)}</ul></details>}
    {drafts.length > 0 && <details open={drafts.some((r) => r.on) || undefined}><summary>Drafts<small>{drafts.length}</small></summary><ul>{drafts.map(line)}</ul></details>}
    {saved?.length > 0 && <details><summary>Older workspace<small>{saved.length}</small></summary><ul>{groupProjectsByName(saved).map(({ key, name, latest }) => <Row key={key} name={name} onOpen={() => onOpenSaved?.(latest)} />)}</ul></details>}
  </>;
}

/** The list beside the work. ``slot`` takes what the open place puts there itself: the parts, joins or steps of a project. */
export function Side({ view, place, list, reads, saved, boards, repairs, maps, records, onOpen, onOpenSaved, onRepair, onOpenRepair, onMap, onExample, slot }) {
  const now = place.id;
  const examples = view === "examples" ? exampleCards({ jobs: records.jobs, boards: records.boards }) : [];
  return <aside className="ide-side" aria-label={VIEWS.find((v) => v.key === view)?.name} data-view={view} data-with={view === "projects" && place.at === "project" ? "" : undefined}>
    <section className="ide-list"><h2>{VIEWS.find((v) => v.key === view)?.name}</h2><div>
      {view === "projects" && <Projects builds={list.builds} reads={reads} now={["project", "repair"].includes(place.at) ? now : null} onOpen={onOpen} saved={saved} onOpenSaved={onOpenSaved} boards={boards} onOpenBoard={onOpenRepair} />}
      {view === "repairs" && <><ul>{repairs.map((r) => <Row key={r.id} on={place.at === "repair" && r.id === now} mark={<Icon name={r.want === "repair" ? "mend" : "search"} size={14} />} name={nameOf(r)} onOpen={() => onOpenRepair(r.id)} />)}</ul>
        {!repairs.length && <p className="ide-none">Nothing lies on the table.</p>}<button type="button" className="ide-more" onClick={() => onRepair()}><Icon name="plus" size={14} />Something is broken</button></>}
      {view === "devices" && <ul>{maps.map((m) => <Row key={m.id} on={place.at === "map" && m.id === now} mark={<Icon name="device" size={14} />} name={bare(m.name)} says={String(m.gives?.length ?? "")} title={`${m.gives?.length ?? 0} parts, ${m.splices} things it can become`} onOpen={() => onMap(m.id)} />)}</ul>}
      {view === "examples" && <ul>{examples.map((x) => <Row key={`${x.kind} ${x.id}`} on={place.at === "example" && x.id === now && x.kind === place.kind} mark={<Icon name={{ board: "board", example: "cube" }[x.kind] ?? "job"} size={14} />} name={x.title} title={x.line ?? undefined} onOpen={() => onExample(x)} />)}</ul>}
    </div></section>
    <div className="ide-slot" ref={slot} />
  </aside>;
}
