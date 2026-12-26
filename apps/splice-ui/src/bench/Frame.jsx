import { Icon } from "./icons.jsx";
import { PlaceHead } from "./ide.jsx";
import { outcome } from "./buildWords.js";

/** Where a design stands, how many serious faults are known in it, and how much of what was asked for nothing was run on. Only one with nothing left out is green. */
export function Standing({ of, made, as }) {
  const { tone, label, open, faults, settle } = as ?? outcome(of, made);
  return <span className={`bd-standing is-${tone}`}>{label}{faults ? <em>, {faults} serious {faults === 1 ? "fault" : "faults"} known</em> : null}{settle ? <em>, {settle} to settle first</em> : null}{open ? <em>, {open} not tested</em> : null}</span>;
}

/**
 * The one page of a project, and of an example: its name and standing, the picture large on the left, and beside it
 * what a person can ask of it. ``panels`` is [[key, name, content]]; the way in to the expert tools stands under them.
 */
export function Frame({ title, standing, action, look, panels, panel, onPanel, onTools, foot, wide = false, under = null, sheet = null }) {
  const at = panels.find(([k]) => k === panel) ?? panels[0];
  const keys = (e) => {
    const i = panels.indexOf(at);
    const next = e.key === "ArrowRight" ? (i + 1) % panels.length : e.key === "ArrowLeft" ? (i + panels.length - 1) % panels.length : -1;
    if (next < 0) return;
    e.preventDefault();
    onPanel(panels[next][0]);
    e.currentTarget.children[next].focus();
  };
  return (
    <div className="bd-page bd-one" data-testid="project">
      <PlaceHead><h1>{title}</h1>{action}{standing}</PlaceHead>
      <div className={`bd-made${wide ? " is-wide" : ""}`} data-panel={at[0]}>
        <section className="bd-look" aria-label="What it looks like">{look}{under}</section>
        <section className="bd-side" aria-label="About this project">{sheet ?? <>
          {panels.length > 1 && <div className="bd-side-tabs" role="tablist" aria-label="About this project" onKeyDown={keys}>{panels.map(([k, name]) => (
            <button key={k} id={`bd-tab-${k}`} type="button" role="tab" aria-selected={at[0] === k} aria-controls="bd-side-panel" tabIndex={at[0] === k ? 0 : -1} onClick={() => onPanel(k)}>{name}</button>))}</div>}
          <div className="bd-side-body" id="bd-side-panel" key={at[0]} role={panels.length > 1 ? "tabpanel" : undefined} aria-labelledby={panels.length > 1 ? `bd-tab-${at[0]}` : undefined} tabIndex={0}>
            <h2 className="sr-only">{at[1]}</h2>
            {at[2]}
            {foot && <p className="bd-boundary">{foot}</p>}
          </div>
          {onTools && <button type="button" className="bd-to-tools" onClick={onTools}><Icon name="tool" size={14} /> Expert tools<Icon name="chevron" size={14} /></button>}</>}
        </section>
      </div>
    </div>
  );
}

/** A row of ways to look at the same thing. */
export function Ways({ ways, at, onPick }) {
  return <div className="bd-ways" role="group" aria-label="Show it as">{ways.map(([key, name, off]) => (
    <button key={key} type="button" aria-pressed={at === key} disabled={Boolean(off)} onClick={() => onPick(key)}>{name}</button>))}</div>;
}
