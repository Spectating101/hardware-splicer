import { Icon } from "./icons.jsx";

/** The steps with what is done, and beside them everything that changes a design or takes it away. */
export function StepList({ steps, done, at, onStep, onPanel, onAgain, edits, sizes, files, panel }) {
  return <section className="dk-list" aria-label="Steps"><h2 className="dk-list-head">How it is built</h2><div className="dk-list-body">
    {steps.length ? <ol className="dk-steps">{steps.map((s, i) => { const did = done.includes(s.title); return <li key={i}><button type="button" className="dk-join" data-state={did ? "fits" : "none"} aria-current={panel === "steps" && at === i ? "step" : undefined} onClick={() => onStep(i)}>
      <i className="dk-mark" aria-hidden="true">{did ? <Icon name="tick" size={12} /> : s.label === undefined ? i + 1 : s.label ?? "·"}</i><span>{s.title}</span>{did && <small>done</small>}</button></li>; })}</ol> : <p className="dk-none">Nobody has written the steps down yet.</p>}
    <div className="dk-group"><h3 className="dk-group-head"><strong>Change it</strong></h3><ul>
      {onAgain && <li><button type="button" data-drawn="" onClick={onAgain}><span>Have HS change it</span></button></li>}
      {sizes && <li><button type="button" data-drawn="" aria-pressed={panel === "sizes"} onClick={() => onPanel("sizes")}><span>Change one size</span></button></li>}
      {edits > 0 && <li><button type="button" data-drawn="" onClick={() => onPanel("shape")}><span>Edit the shape in SolidCraft</span></button></li>}</ul></div>
    <div className="dk-group"><h3 className="dk-group-head"><strong>Take it away</strong></h3><ul><li><button type="button" data-drawn="" aria-pressed={panel === "files"} onClick={() => onPanel("files")}><span>Files</span><small>{files}</small></button></li></ul></div>
  </div></section>;
}
