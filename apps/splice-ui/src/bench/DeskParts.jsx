import { useMemo, useState } from "react";
import { Icon } from "./icons.jsx";
import { brief, FATES, chipStyle } from "./splice.js";

const STATE = { done: "done", open: "open", fault: "fault known", none: "not begun" };

/** A device's colour, and its letter for whoever cannot tell the colours apart. */
export function Chip({ device, from }) {
  return <i className={`dk-chip${device ? "" : ` is-${from}`}`} style={device ? chipStyle(device.colour) : undefined} aria-hidden="true">{device?.letter}</i>;
}

export function Path({ path, at, onStep, onTools, off = [] }) {
  return <nav className="dk-path" aria-label="The five steps"><ol>{path.map((s, i) => <li key={s.key}>
    <button type="button" aria-current={s.key === at ? "step" : undefined} data-state={s.state} disabled={off.includes(s.key)} onClick={() => onStep(s.key)}>
      <span className="dk-mark" aria-hidden="true">{s.state === "done" ? <Icon name="tick" size={12} /> : s.state === "fault" ? "!" : ""}</span>
      <span className="dk-step"><strong>{i + 1} {s.name}</strong><small>{s.says}</small></span><span className="sr-only">, {STATE[s.state]}</span></button></li>)}</ol>
    {onTools && <button type="button" className="dk-tools" onClick={onTools}><Icon name="tool" size={14} /> Expert tools</button>}</nav>;
}

export function PartList({ model, faults, chosen, onPick }) {
  const [find, setFind] = useState("");
  const said = find.trim().toLowerCase();
  const bad = useMemo(() => new Map([...faults].sort((a, b) => a.stops - b.stops).flatMap((f) => f.on.map((k) => [k, f.stops]))), [faults]);
  const rows = (g) => g.parts.filter((p) => !said || p.name.toLowerCase().includes(said));
  return (
    <section className="dk-list" aria-label="Parts">
      <label className="dk-find"><Icon name="search" size={14} /><input value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find a part" aria-label="Find a part" /></label>
      <div className="dk-list-body">{model.groups.map((g) => { const list = rows(g); if (said && !list.length) return null;
        const line = (p) => <li key={p.key}><button type="button" aria-pressed={chosen === p.key} data-drawn={p.bodies.length || p.fate ? "" : undefined} data-fate={p.fate} onClick={() => onPick(p.key)}>
          <span>{p.name}</span>{p.fate && <small>{FATES[p.fate] ?? FATES.unsaid}</small>}{p.qty > 1 && <small>{p.qty}</small>}{bad.has(p.key) && <b data-stops={bad.get(p.key) || undefined} title="Something is open on this part">!</b>}</button></li>;
        if (g.device) {
          const main = list.filter((p) => !p.inside);
          const outside = list.filter((p) => p.inside);
          return <div key={g.key} className="dk-group">
            <button type="button" className="dk-group-head" aria-pressed={chosen === g.key} onClick={() => onPick(g.key)}><Chip device={g.device} /><strong>{g.title}</strong>{bad.has(g.key) && <b data-stops={bad.get(g.key) || undefined}>!</b>}</button>
            {main.length > 0 ? <ul>{main.map(line)}</ul> : <p className="dk-none">{g.device.says && g.device.row ? brief(g.device.says, 90) : g.device.row ? "Used whole, as it is" : g.device.map ? "No part taken out of it yet" : "No map of it: what is inside is not known"}</p>}
            {outside.length > 0 && <details open={Boolean(said) || outside.some((p) => p.key === chosen) || undefined}><summary className="dk-more">In the 3D model <small>{outside.length}</small></summary><ul>{outside.map(line)}</ul></details>}</div>;
        }
        const head = <><Chip from={g.key} /><strong>{g.title}</strong><small>{g.parts.length}</small></>;
        const fold = (g.key === "own" || g.key === "none") && !said;
        return <div key={g.key} className="dk-group">{fold ? <details><summary className="dk-group-head">{head}</summary><ul>{list.map(line)}</ul></details> : <><h3 className="dk-group-head">{head}</h3><ul>{list.map(line)}</ul></>}</div>; })}
        {model.guessed > 0 && !said && <p className="dk-none">HS found {model.guessed === 1 ? "one body" : `${model.guessed} bodies`} of the 3D model by name only. This version was kept before its parts had numbers.</p>}</div>
    </section>
  );
}
