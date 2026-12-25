import { useCallback, useEffect, useMemo, useState } from "react";
import { bundleUrl, restoreVersion } from "./buildsApi.js";
import { BuyCheck } from "./BuyCheck.jsx";
import { day, noDelivery } from "./buildWords.js";
import { StartingFrom } from "./DeviceMap.jsx";
import { Desk } from "./Desk.jsx";
import { About } from "./deskContext.jsx";
import { Standing } from "./Frame.jsx";
import { Guide, nextStep, readDone } from "./Guide.jsx";
import { Icon } from "./icons.jsx";
import { Files } from "./ProjectPanels.jsx";
import { named } from "./markdown.jsx";
import { ofBuild, projectLinks, READS } from "./projectLinks.js";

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
      {noDelivery(project) && <p className="bd-error">{noDelivery(project)}</p>}
      {groups.map(([from, title, rows]) => <section key={from}><h3>{title} <span className="bd-n">{rows.length}</span></h3><PartTable rows={rows} free={from === "own"} /></section>)}
    </>
  );
}

function TestList({ rows, links }) {
  return <ul className="bd-tested">{rows.map((t, i) => <li key={i} data-is={t.result}><strong>{t.says}</strong>
    <span>{t.result === "not_tested" ? t.how === "by hand" ? "To be tried by hand. " : "" : `${HOW[t.how] ?? t.how}. `}{t.note && named(sentence(t.note), links)}</span></li>)}</ul>;
}

function KeptTests({ project, links, onRead }) {
  const by = (result) => project.tests.filter((t) => t.result === result);
  const { worked, failed, open } = tally(project.tests);
  return (
    <>
      {project.tests.length === 0 ? <p>Nothing has been tested or worked out for this one.</p> : <dl className="bd-counts">
        <div><dt>{worked === 1 ? "checks out" : "check out"}</dt><dd>{worked}</dd></div>
        {failed > 0 && <div data-is="failed"><dt>{failed === 1 ? "does not" : "do not"}</dt><dd>{failed}</dd></div>}
        <div data-is={open ? "open" : undefined}><dt>not tested</dt><dd>{open}</dd></div></dl>}
      {failed > 0 && <section><h3>Does not check out</h3><TestList links={links} rows={by("failed")} /></section>}
      {open > 0 && <section><h3>Not tested</h3><TestList links={links} rows={by("not_tested")} /></section>}
      {worked > 0 && <section><h3>Checks out</h3><TestList links={links} rows={by("passed")} /></section>}
      <section><h3>Who read it a second time</h3>{project.reviews.length === 0 ? <p>Nobody has read this design a second time.</p> : <ul className="bd-reviews">{project.reviews.map((r, i) => <li key={i}>
        <div><strong>{r.by}</strong><span>{day(r.on)}</span></div><p>{r.verdict}</p>
        {r.found != null && <p className="bd-quiet">{r.found === 0 ? "Found nothing wrong." : `Found ${count(r.found, "problem")}${r.fixed != null ? `, ${r.fixed === r.found ? r.found === 1 ? "now mended" : "all mended" : `${r.fixed} mended, ${r.found - r.fixed} still open`}` : ""}.`}</p>}
        {r.path && READS.test(r.path) && <button type="button" className="bd-link" onClick={() => onRead(r.path)}>Read the review</button>}</li>)}</ul>}</section>
    </>
  );
}

/** A long point as its first sentence and the rest. A dot in a figure or after "about 1." does not end a sentence. */
export function firstSentence(text, long = 150) {
  const all = sentence(text);
  if (all.length <= long) return [all, ""];
  const at = [/[.!?](?=\s+[A-Z])/, /[;:](?=\s)/].map((re) => re.exec(all.slice(12))).find((m) => m && m.index < long * 1.5);
  return at ? [all.slice(0, at.index + 13), all.slice(at.index + 13).trim()] : [all, ""];
}

function OpenPoint({ says, blocks, links }) {
  const [first, rest] = firstSentence(says);
  return <li data-blocks={blocks || undefined}>{rest ? <details><summary><span>{first}</span></summary><p>{named(rest, links)}</p></details> : <span>{named(first, links)}</span>}<About says={says} /></li>;
}

/** What nobody knows yet: what has to be settled before anything is built, then what can wait. */
function Open({ open, links }) {
  return [["Settle before you build", open.filter((o) => o.blocks), true], ["Not known yet, and can wait", open.filter((o) => !o.blocks), false]].map(([title, rows, blocks]) => rows.length > 0
    && <section key={title}><h3>{title}</h3><ul className="bd-open">{rows.map((o, i) => <OpenPoint key={i} says={o.says} blocks={blocks} links={links} />)}</ul></section>);
}

function KeptOverview({ build, project, files, links, onPanel, onAgain }) {
  const { worked, failed, open } = tally(project.tests);
  const at = nextStep(project.steps, readDone(project.slug ?? build.id));
  const goes = [
    project.parts.length > 0 && ["parts", "Parts and cost", `${count(project.parts.length, "part")}, ${ntd(project.cost.total_ntd)}${noDelivery(project) ? " without delivery" : ""}`],
    project.steps.length > 0 && ["steps", "Build steps", at === 0 ? count(project.steps.length, "step") : at >= project.steps.length ? `All ${project.steps.length} done` : `${project.steps.length} steps, next: ${project.steps[at].title}`],
    ["tests", "Tests", project.tests.length ? [worked && `${worked} ${worked === 1 ? "checks" : "check"} out`, failed && `${failed} ${failed === 1 ? "does" : "do"} not`, open && `${open} not tested`].filter(Boolean).join(", ") : "Nothing tested"],
    ["files", "Files", `${count(files.length, "file")}${project.docs.length ? `, ${project.docs.length === 1 ? "1 document" : `${project.docs.length} documents`} to read` : ""}`],
  ].filter(Boolean);
  const have = build.request?.have ?? [];
  return (
    <>
      <p className="bd-says">{project.summary}</p>
      {project.standing.why && <p className="bd-quiet">{sentence(project.standing.why)}</p>}
      <p className="bd-quiet">{build.reading?.says ?? (project.reviews.length ? "" : "Nobody has read this design a second time.")}</p>
      <Open open={project.open} links={links} />
      <ul className="bd-goes">{goes.map(([key, name, line]) => <li key={key}><button type="button" onClick={() => onPanel(key)}><strong>{name}</strong><span>{line}</span><Icon name="chevron" size={14} /></button></li>)}</ul>
      {project.goal && <section><h3>What you asked for</h3><p>{project.goal}</p><StartingFrom have={have} maps={build.maps} /></section>}
      <button type="button" className="bd-link" onClick={onAgain}>Have HS change it</button>
    </>
  );
}

/** Said on a version that is not the newest: what it is, and the two ways on from it. */
function Older({ build, newest, onOpen }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const back = async () => { setBusy(true); setError(""); try { onOpen((await restoreVersion(build.id)).id); } catch (err) { setError(err.message); setBusy(false); } };
  return <section className="bd-older"><p><strong>This is version {build.version}, not the newest.</strong></p>
    <div><button type="button" className="wb-btn" onClick={() => onOpen(newest)}>Open the newest</button><button type="button" className="wb-btn" disabled={busy} onClick={back}>{busy ? "Going back…" : "Go back to this one"}</button></div>
    {error && <p className="bd-error" role="alert">{error}</p>}</section>;
}

/** A finished design made outside HS's own designers: what it is, what is still open, and how to build it. */
export function KeptPage({ build, made, action, newest, onOpen, panel, onPanel, onTools, onRead, onAgain, onSaved }) {
  const { project } = made;
  const [show, setShow] = useState(null); // without a model the large view follows the step
  const [step, setStep] = useState(null); // the step that stands open, so that the model shows what is mounted by then
  const pictures = useMemo(() => {
    const listed = new Set(project.pictures.map((p) => p.path));
    return [...project.pictures, ...project.steps.filter((s) => s.picture && !listed.has(s.picture) && listed.add(s.picture)).map((s) => ({ path: s.picture, caption: s.title, kind: "drawing" }))];
  }, [project]);
  const names = useMemo(() => new Map([...project.docs, ...project.models].map((d) => [d.path, d.name])), [project]);
  const [ask, setAsk] = useState(null); // a step asked for by name somewhere else on the page
  useEffect(() => { if (panel !== "steps") setAsk(null); }, [panel]);
  const links = useCallback((more) => projectLinks({ at: ofBuild(build.id), files: made.files, from: "design/project.json", steps: project.steps, onRead, ...more }), [build.id, made.files, project]); // eslint-disable-line react-hooks/exhaustive-deps
  const toStep = useMemo(() => links({ onStep: (step) => { setAsk({ step }); onPanel("steps"); }, onPicture: (_src, _caption) => {} }), [links]); // eslint-disable-line react-hooks/exhaustive-deps
  const hands = project.tests.filter((t) => t.result === "not_tested");
  const panels = [
    ["overview", "Overview", <KeptOverview build={build} project={project} files={made.files} links={toStep} onPanel={onPanel} onAgain={onAgain} />],
    ["parts", "Parts and cost", <KeptParts project={project} />],
    ["steps", "Build steps", project.steps.length ? <Guide name={project.slug ?? build.id} id={build.id} steps={project.steps} links={links} ask={ask} onAt={setStep} onShow={project.models.length ? undefined : (path) => setShow({ path })}
      end={hands.length > 0 && <section><h3>Now try what nobody has tested</h3><TestList rows={hands} /></section>} /> : <p className="bd-quiet">Nobody has written the steps down yet.</p>],
    ["tests", "Tests", <KeptTests project={project} links={toStep} onRead={onRead} />],
    ["buy", "Before I buy", project.parts.length > 0 ? <BuyCheck id={build.id} files={made.files} onRead={onRead} /> : <p className="bd-quiet">There is no parts list to check yet.</p>],
    ["files", "Files", <Files store={ofBuild(build.id)} bundle={bundleUrl(build.id)} files={made.files} names={names} onRead={onRead} />],
  ];
  const older = newest && newest !== build.id;
  if (older) panels[0][2] = <><Older build={build} newest={newest} onOpen={onOpen} />{panels[0][2]}</>;
  return <Desk key={build.id} build={build} made={made} title={build.title} action={action} standing={<Standing of={build} made={made} />} panels={panels} panel={panel} onPanel={onPanel} onTools={onTools} onSaved={onSaved} onOpen={onOpen} foot={made.claim_boundary}
    pictures={pictures} show={show} step={step} onAgain={onAgain} steps={project.steps} guide={project.slug ?? build.id} onStep={(step) => { setAsk({ step }); onPanel("steps"); }}
    howFar={<div className="bd-drawn"><div className="bd-far"><h2>There is no picture of this one</h2><p>What it does have is under Files.</p></div></div>} />;
}
