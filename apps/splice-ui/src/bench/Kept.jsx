import { useMemo, useState } from "react";
import { day, thingNames } from "./buildWords.js";
import { Frame, Standing } from "./Frame.jsx";
import { Gallery } from "./Gallery.jsx";
import { Guide, nextStep, readDone } from "./Guide.jsx";
import { Icon } from "./icons.jsx";
import { Files } from "./ProjectPanels.jsx";
import { READS } from "./Reader.jsx";

const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const ntd = (v) => `NT$${Math.round(v).toLocaleString("en-US")}`;
const PRICE = { shop: "shop price", used: "used price", estimate: "an estimate" };
const HOW = { simulated: "Simulated", calculated: "Calculated", read: "Read in a document", "by hand": "By hand" };
const sentence = (t = "") => (/[.!?]$/.test(t.trim()) ? t.trim() : `${t.trim()}.`);

/** What the parts cost and what the figures rest on, in one line. */
export function costSays(cost) {
  if (!cost) return "";
  const said = [[cost.shop, "shop prices"], [cost.used, "used prices"], [cost.estimate, "estimated"]].filter(([v]) => v > 0).map(([v, what]) => `${ntd(v)} ${what}`);
  return `${said.join(", ")}${cost.unpriced ? `${said.length ? ". " : ""}${count(cost.unpriced, "part")} without a price` : ""}`;
}

/** The counts of a kept project's own tests. */
export const tally = (tests = []) => ({ worked: tests.filter((t) => t.result === "passed").length, failed: tests.filter((t) => t.result === "failed").length, open: tests.filter((t) => t.result === "not_tested").length });

function PartTable({ rows, free }) {
  return (
    <table className="wb-table bd-parts">
      <colgroup><col /><col className="is-qty" /><col className="is-cost" /></colgroup>
      <thead><tr><th scope="col">Part</th><th scope="col" className="num">Qty</th><th scope="col" className="num">NT$ each</th></tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i}>
        <th scope="row">{r.name}{r.donor && <small>Out of {r.donor}</small>}{r.note && <small>{r.note}</small>}{r.link && <small><a href={r.link} target="_blank" rel="noreferrer noopener">Where it was seen</a></small>}</th>
        <td className="num">{r.qty}</td>
        <td className="num">{r.unit_ntd == null ? <small className="bd-price">{free ? "yours" : "no price yet"}</small> : <>{r.unit_ntd.toLocaleString("en-US")}<small className="bd-price">{[PRICE[r.price], r.seen_on && day(r.seen_on)].filter(Boolean).join(", ")}</small></>}</td>
      </tr>)}</tbody></table>
  );
}

function KeptParts({ project }) {
  const groups = [["own", "What you have"], ["salvage", "Out of old devices"], ["buy", "To buy"]].map(([from, title]) => [from, title, project.parts.filter((p) => p.from === from)]).filter(([, , rows]) => rows.length);
  if (!groups.length) return <p className="bd-quiet">There is no parts list yet.</p>;
  return (
    <>
      <p className="bd-says"><strong>{ntd(project.cost.total_ntd)} in all.</strong> {costSays(project.cost)}{costSays(project.cost) && "."}</p>
      {groups.map(([from, title, rows]) => <section key={from}><h3>{title} <span className="bd-n">{rows.length}</span></h3><PartTable rows={rows} free={from === "own"} /></section>)}
    </>
  );
}

function TestList({ rows }) {
  return <ul className="bd-tested">{rows.map((t, i) => <li key={i} data-is={t.result}><strong>{t.says}</strong>
    <span>{t.result === "not_tested" ? t.how === "by hand" ? "To be tried by hand. " : "" : `${HOW[t.how] ?? t.how}. `}{t.note && sentence(t.note)}</span></li>)}</ul>;
}

function KeptTests({ project, onRead }) {
  const by = (result) => project.tests.filter((t) => t.result === result);
  const { worked, failed, open } = tally(project.tests);
  return (
    <>
      {project.tests.length === 0 ? <p>Nothing has been tested or worked out for this one.</p> : <dl className="bd-counts">
        <div><dt>{worked === 1 ? "checks out" : "check out"}</dt><dd>{worked}</dd></div>
        {failed > 0 && <div data-is="failed"><dt>{failed === 1 ? "does not" : "do not"}</dt><dd>{failed}</dd></div>}
        <div data-is={open ? "open" : undefined}><dt>not tested</dt><dd>{open}</dd></div></dl>}
      {failed > 0 && <section><h3>Does not check out</h3><TestList rows={by("failed")} /></section>}
      {open > 0 && <section><h3>Not tested</h3><TestList rows={by("not_tested")} /></section>}
      {worked > 0 && <section><h3>Checks out</h3><TestList rows={by("passed")} /></section>}
      <section><h3>Who read it a second time</h3>{project.reviews.length === 0 ? <p>Nobody yet.</p> : <ul className="bd-reviews">{project.reviews.map((r, i) => <li key={i}>
        <div><strong>{r.by}</strong><span>{day(r.on)}</span></div><p>{r.verdict}</p>
        {r.found != null && <p className="bd-quiet">{r.found === 0 ? "Found nothing wrong." : `Found ${count(r.found, "problem")}${r.fixed != null ? `, ${r.fixed === r.found ? r.found === 1 ? "now mended" : "all mended" : `${r.fixed} mended, ${r.found - r.fixed} still open`}` : ""}.`}</p>}
        {r.path && READS.test(r.path) && <button type="button" className="bd-link" onClick={() => onRead(r.path)}>Read the review</button>}</li>)}</ul>}</section>
    </>
  );
}

function Open({ open }) {
  if (!open.length) return null;
  const rows = [...open].sort((a, b) => Number(Boolean(b.blocks)) - Number(Boolean(a.blocks)));
  return <section><h3>Still open</h3><ul className="bd-open">{rows.map((o, i) => <li key={i} data-blocks={o.blocks || undefined}><span>{sentence(o.says)}</span>{o.blocks && <em>Settle this before you build</em>}</li>)}</ul></section>;
}

function KeptOverview({ build, project, files, onPanel, onAgain }) {
  const { worked, failed, open } = tally(project.tests);
  const at = nextStep(project.steps, readDone(project.slug ?? build.id));
  const goes = [
    project.parts.length > 0 && ["parts", "Parts and cost", `${count(project.parts.length, "part")}, ${ntd(project.cost.total_ntd)}`],
    project.steps.length > 0 && ["steps", "Build steps", at === 0 ? count(project.steps.length, "step") : at >= project.steps.length ? `All ${project.steps.length} done` : `You are at step ${at + 1} of ${project.steps.length}`],
    ["tests", "Tests", project.tests.length ? [worked && `${worked} ${worked === 1 ? "checks" : "check"} out`, failed && `${failed} ${failed === 1 ? "does" : "do"} not`, open && `${open} not tested`].filter(Boolean).join(", ") : "Nothing tested"],
    ["files", "Files", `${count(files.length, "file")}${project.docs.length ? `, ${project.docs.length === 1 ? "1 document" : `${project.docs.length} documents`} to read` : ""}`],
  ].filter(Boolean);
  const have = build.request?.have ?? [];
  return (
    <>
      <p className="bd-says">{project.summary}</p>
      {project.standing.why && <p className="bd-quiet">{sentence(project.standing.why)}</p>}
      <Open open={project.open} />
      <ul className="bd-goes">{goes.map(([key, name, line]) => <li key={key}><button type="button" onClick={() => onPanel(key)}><strong>{name}</strong><span>{line}</span><Icon name="chevron" size={14} /></button></li>)}</ul>
      {project.goal && <section><h3>What you asked for</h3><p>{project.goal}</p>{have.length > 0 && <p className="bd-quiet">Starting from {thingNames(have).join("; ")}.</p>}</section>}
      <button type="button" className="bd-link" onClick={onAgain}>Have HS change it</button>
    </>
  );
}

/** A finished design made outside HS's own designers: what it is, what is still open, and how to build it. */
export function KeptPage({ build, made, action, panel, onPanel, onTools, onRead, onAgain }) {
  const { project } = made;
  const [show, setShow] = useState(null);
  const pictures = useMemo(() => {
    const listed = new Set(project.pictures.map((p) => p.path));
    return [...project.pictures, ...project.steps.filter((s) => s.picture && !listed.has(s.picture) && listed.add(s.picture)).map((s) => ({ path: s.picture, caption: s.title, kind: "drawing" }))];
  }, [project]);
  const names = useMemo(() => new Map([...project.docs, ...project.models].map((d) => [d.path, d.name])), [project]);
  const hands = project.tests.filter((t) => t.result === "not_tested");
  const panels = [
    ["overview", "Overview", <KeptOverview build={build} project={project} files={made.files} onPanel={onPanel} onAgain={onAgain} />],
    ["parts", "Parts and cost", <KeptParts project={project} />],
    ["steps", "Build steps", project.steps.length ? <Guide name={project.slug ?? build.id} id={build.id} steps={project.steps} onShow={(path) => setShow({ path })}
      end={hands.length > 0 && <section><h3>Now try what nobody has tested</h3><TestList rows={hands} /></section>} /> : <p className="bd-quiet">Nobody has written the steps down yet.</p>],
    ["tests", "Tests", <KeptTests project={project} onRead={onRead} />],
    ["files", "Files", <Files id={build.id} files={made.files} names={names} onRead={onRead} />],
  ];
  return <Frame key={build.id} title={build.title} action={action} standing={<Standing of={build} made={made} />} panels={panels} panel={panel} onPanel={onPanel} onTools={onTools} foot={made.claim_boundary}
    look={<Gallery id={build.id} title={build.title} pictures={pictures} models={project.models} show={show} />} />;
}
