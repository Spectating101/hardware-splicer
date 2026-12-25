import { useState } from "react";
import { FittedPicture } from "./FittedPicture.jsx";
import { jobKitUrl, designBoardPreviewUrl, renderUrl } from "./benchApi.js";

const cap = (t = "") => `${t[0]?.toUpperCase() ?? ""}${t.slice(1)}`;

/** A project or an example as a picture. The picture leads; what stands under it is one name and one line. */
export function Card({ picture, moving, look, title, line, foot, onOpen, drawing, fitted, whole }) {
  const [gone, setGone] = useState(false);
  const [moves, setMoves] = useState(false); // while a mouse points at it, or the keyboard stands on it
  const still = !moving || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  return (
    <button type="button" className="bd-card" onClick={onOpen} onPointerEnter={(e) => { if (!still && e.pointerType === "mouse") setMoves(true); }} onPointerLeave={() => setMoves(false)} onFocus={(e) => { if (!still && e.currentTarget.matches(":focus-visible")) setMoves(true); }} onBlur={() => setMoves(false)}>
      <span className={`bd-card-look${drawing ? " is-drawing" : ""}`}>{!picture || gone ? look ?? <span className="bd-card-none">No picture</span>
        : fitted || whole ? <FittedPicture crop whole={whole} src={picture} alt="" air={0.08} onError={() => setGone(true)} /> : <img src={picture} alt="" loading="lazy" onError={() => setGone(true)} />}{moves && <img className="bd-card-moves" src={moving} alt="" onError={() => setMoves(false)} />}</span>
      <strong>{title}</strong>
      {line && <span className="bd-card-line">{line}</span>}
      {foot && <span className="bd-card-foot">{foot}</span>}
    </button>
  );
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
