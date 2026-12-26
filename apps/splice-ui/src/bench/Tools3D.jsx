import { useEffect } from "react";
import { Icon } from "./icons.jsx";
import { AXES, said } from "./tools3d.js";

const VIEWS = [["front", "Front", "1"], ["side", "Side", "2"], ["top", "Top", "3"], ["corner", "Corner", "0"]];

/** The tools over the 3D work, each with its key. ``on``: what is switched on; ``chosen``: whether a part is chosen, which the tools for one part need. Without ``act`` the work is still being opened: they stand in their place and wait. */
export function Toolbar({ on = {}, chosen = false, hidden = 0, act = null }) {
  const tools = [["measure", "Measure", "M", "ruler"], ["cut", "Cut", "C", "cut"], ["sizes", "Sizes", "S", "sizes"], ...(act?.apart ? [["apart", "Pull apart", "X", "layers"]] : [])];
  const part = [["hide", "Hide", "H", "hide"], ["only", "Only this", "I", "target"], ["zoom", "Zoom to it", "Z", "search"]];
  useEffect(() => {
    if (!act) return undefined;
    const keys = Object.fromEntries([...tools, ...part].map(([k, , key]) => [key.toLowerCase(), k]).concat(VIEWS.map(([k, , key]) => [key, k]), [["a", "all"]]));
    const press = (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable || e.target.closest?.("dialog")) return;
      const k = keys[e.key.toLowerCase()];
      if (!k || !chosen && part.some(([x]) => x === k)) return;
      e.preventDefault(); VIEWS.some(([x]) => x === k) ? act.view(k) : act[k]();
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  });
  const button = ([k, name, key, icon], off) => <button key={k} type="button" title={`${name} (${key})`} aria-pressed={k in on ? on[k] : undefined} disabled={off || !act} onClick={() => act[k]()}><Icon name={icon} size={15} /><span>{name}</span></button>;
  return (
    <div className="ide-tools" role="toolbar" aria-label="Tools for the model" aria-busy={!act || undefined}>
      <div role="group" aria-label="Look at it">{tools.map((t) => button(t, false))}</div>
      <div role="group" aria-label="The chosen part" title={chosen || !act ? undefined : "Choose a part first"}>{part.map((t) => button(t, !chosen))}{hidden > 0 && <button type="button" className="is-back" title="Show all (A)" onClick={() => act.all()}><Icon name="back" size={15} /><span>Show all</span></button>}</div>
      <div role="group" aria-label="From which side">{VIEWS.map(([k, name, key]) => <button key={k} type="button" className="is-word" title={`${name} (${key})`} disabled={!act} onClick={() => act.view(k)}>{name}</button>)}</div>
      <button type="button" title="Save this picture, with what was measured" aria-label="Save this picture" disabled={!act} onClick={() => act.shot()}><Icon name="camera" size={15} /></button>
    </div>
  );
}

/** What the tool in hand shows or asks. */
export function Readout({ tool, found, cut, onCut, onClear, onClose }) {
  if (tool === "measure") return <div className="ide-readout" role="status">
    {!found ? <span>Press two points on it</span> : found.whole == null ? <span>Now the second point</span> : <><strong>{said(found.whole)}</strong>{AXES.map(([k, name]) => <span key={k}>{name.toLowerCase()} {said(found[k])}</span>)}<button type="button" onClick={onClear}>Clear</button></>}
    <button type="button" className="ide-icon" aria-label="Put the ruler away" onClick={onClose}>×</button></div>;
  if (tool === "cut") return <div className="ide-readout" role="group" aria-label="Cut">
    <span role="group" aria-label="Which way">{AXES.map(([k, name]) => <button key={k} type="button" aria-pressed={cut.axis === k} onClick={() => onCut({ ...cut, axis: k })}>{name}</button>)}</span>
    <input type="range" min="0" max="0.98" step="0.01" value={cut.k} aria-label="How deep" onChange={(e) => onCut({ ...cut, k: Number(e.target.value) })} />
    <button type="button" aria-pressed={cut.flip} onClick={() => onCut({ ...cut, flip: !cut.flip })}>Other side</button>
    <button type="button" className="ide-icon" aria-label="Close the cut" onClick={onClose}>×</button></div>;
  return null;
}
