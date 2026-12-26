import { useState } from "react";
import { InTitle, useIde } from "./ide.jsx";
import { FittedPicture } from "./FittedPicture.jsx";
import { jobKitUrl, designBoardPreviewUrl, renderUrl } from "./benchApi.js";

const cap = (t = "") => `${t[0]?.toUpperCase() ?? ""}${t.slice(1)}`;

/** A project or an example as a picture. The picture leads; what stands under it is one name and one line. */
export function Card({ outlined, picture: lit, look, title, line, foot, onOpen, drawing, fitted, whole }) {
  const [gone, setGone] = useState(false);
  const [plain, setPlain] = useState(Boolean(outlined)); // the outlined drawing first; where there is none, the picture
  const picture = plain ? null : lit;
  return (
    <button type="button" className="bd-card" onClick={onOpen}>
      <span className={`bd-card-look${drawing ? " is-drawing" : ""}${plain ? " is-outlined" : ""}`}>{plain ? <img src={outlined} alt="" loading="lazy" onError={() => setPlain(false)} /> : !picture || gone ? look ?? <span className="bd-card-none">No picture</span>
        : fitted || whole ? <FittedPicture crop whole={whole} src={picture} alt="" air={0.08} onError={() => setGone(true)} /> : <img src={picture} alt="" loading="lazy" onError={() => setGone(true)} />}</span>
      <strong>{title}</strong>
      {line && <span className="bd-card-line">{line}</span>}
      {foot && <span className="bd-card-foot">{foot}</span>}
    </button>
  );
}

/** The small picture in a row; an empty frame where there is none or it cannot be shown. */
function Small({ src }) {
  const [gone, setGone] = useState(false);
  return src && !gone ? <img src={src} alt="" loading="lazy" onError={() => setGone(true)} /> : <span />;
}

/** Two designs with a guided 3D view of their own. */
export const SHOWN = [
  { kind: "example", id: "robot-arm", title: "Desktop robot arm", line: "Two versions, and what changed between them", picture: () => renderUrl("arm") },
  { kind: "example", id: "servo-board", title: "Servo controller board", line: "How it works, part by part", picture: () => renderUrl("board") },
];

/** What the front page shows first: whole things a person recognises. */
export const FEATURED = ["robot-arm", "servo-board", "motor-test-cabinet", "electric-lift"];

const jobLine = (j) => (j.quote_ntd ? `Quoted at NT$${j.quote_ntd.toLocaleString("en-US")}` : null);

/** Every recorded design as one list of examples, those with a picture first. */
export function exampleCards({ jobs, boards }) {
  const made = (jobs ?? []).filter((j) => j.ok != null);
  const all = [
    ...SHOWN.map((x) => ({ ...x, picture: x.picture() })),
    ...made.map((j) => ({ kind: "job", id: j.name, title: cap(j.title), line: jobLine(j), picture: j.picture ? jobKitUrl(j.name, j.picture) : null, drawing: j.picture?.endsWith(".svg") })),
    ...(boards ?? []).map((b) => ({ kind: "board", id: b.name, title: b.title.replace(/\s*\(.*\)$/, ""), line: `Circuit board, ${b.parts_count} parts`, picture: b.has_preview ? designBoardPreviewUrl(b.name) : null })),
  ];
  const rank = (x) => (FEATURED.includes(x.id) ? FEATURED.indexOf(x.id) : x.picture ? 50 : 99);
  return all.sort((a, b) => rank(a) - rank(b));
}

export function ExampleGrid({ cards, onOpen }) {
  return <ul className="bd-cards">{cards.map((x) => <li key={`${x.kind} ${x.id}`}>
    <Card picture={x.picture} drawing={x.drawing} title={x.title} line={x.line} onOpen={() => onOpen(x)} /></li>)}</ul>;
}

export function ExamplesPage({ jobs, boards, archive, onOpen, onReferences }) {
  const rest = (jobs ?? []).filter((j) => j.ok == null);
  const { wide } = useIde();
  if (wide) return <div className="bd-page ide-examples" data-testid="examples-page"><InTitle><h1>Examples</h1></InTitle>
    <p className="ide-pad">Designs HS made earlier, many for real requests. All were designed and tested on the computer; none has been built.</p>
    <table className="ide-table"><thead><tr><th scope="col">Design</th><th scope="col">What it is</th><th scope="col">Kind</th></tr></thead><tbody>
      {exampleCards({ jobs, boards }).map((x) => <tr key={`${x.kind} ${x.id}`} onClick={() => onOpen(x)}><td><Small src={x.picture} /><button type="button" onClick={(e) => { e.stopPropagation(); onOpen(x); }}>{x.title}</button></td><td>{x.line ?? "Not quoted"}</td><td>{{ board: "Circuit board", example: "Explained step by step" }[x.kind] ?? "Machine, for a request"}</td></tr>)}
      {(archive ?? []).map((j) => <tr key={j.name} onClick={() => onOpen({ kind: "heldout", id: j.name })}><td><span /><button type="button" onClick={(e) => { e.stopPropagation(); onOpen({ kind: "heldout", id: j.name }); }}>{j.title}</button></td><td>No picture: only what worked and what did not</td><td>HS testing itself</td></tr>)}
      {rest.map((j) => <tr key={j.name} onClick={() => onOpen({ kind: "job", id: j.name })}><td><span /><button type="button" onClick={(e) => { e.stopPropagation(); onOpen({ kind: "job", id: j.name }); }}>{cap(j.title)}</button></td><td>A request with no design yet</td><td>Request</td></tr>)}</tbody></table></div>;
  return (
    <div className="bd-page bd-home" data-testid="examples-page">
      <header className="bd-plain-head"><h1>Examples</h1>
        <p className="bd-lead">Designs HS made earlier, many for real requests. All were designed and tested on the computer; none has been built.</p></header>
      {jobs == null ? <p className="bd-quiet" role="status">Opening the examples…</p> : <ExampleGrid cards={exampleCards({ jobs, boards })} onOpen={onOpen} />}
      {(archive?.length > 0 || rest.length > 0) && <section className="bd-list" aria-labelledby="ex-archive"><h2 id="ex-archive">Kept test runs</h2>
        <p className="bd-quiet">Small machines HS designed to test itself. There is no picture of these, only what worked and what did not.</p>
        <ul className="bd-rows">{(archive ?? []).map((j) => <li key={j.name}><button type="button" onClick={() => onOpen({ kind: "heldout", id: j.name })}><strong>{j.title}</strong></button></li>)}
          {rest.map((j) => <li key={j.name}><button type="button" onClick={() => onOpen({ kind: "job", id: j.name })}><strong>{cap(j.title)}</strong><span className="bd-row-goal">A request with no design yet</span></button></li>)}</ul></section>}
      {onReferences && <p className="bd-quiet">There are also <button type="button" className="bd-link" onClick={onReferences}>reference designs you can change and run again</button>, such as a drone and a pen plotter.</p>}
    </div>
  );
}
