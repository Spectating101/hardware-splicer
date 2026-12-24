import { lazy, Suspense, useEffect, useState } from "react";
import { modelUrl } from "./buildsApi.js";
import { byQuote, didWhat, lasted, priceSays, thingNames } from "./buildWords.js";
import { Standing } from "./Frame.jsx";
import { Faults } from "./Reading.jsx";
import { ChangeIdea, HandOver } from "./Idea.jsx";
import { Wiring } from "./Wiring.jsx";

const ModelViewer3D = lazy(() => import("./ModelViewer3D.jsx"));

const STAGES = [["reading", "Reading your request and writing its tests"], ["researching", "Looking at the best designs of this kind"], ["designing", "Designing, testing and correcting"]];
const UNDERSTANDING = ["understanding", "Working out what you mean"];
const CHECKING = [["checking", "Testing the design your agent made"]];
const REVIEWING = ["reviewing", "Having a second model read it"];
const sentence = (t = "") => `${t[0]?.toUpperCase() ?? ""}${t.slice(1).replace(/\.$/, "")}.`;
const count = (n, one) => `${n} ${n === 1 ? one : `${one}s`}`;
const SAYS = { passed: "Works", failed: "Not yet", "not tested": "Not tested" };

/** The rules HS will hold the design to, each under the words it comes from, with what the last test run said of it. */
function MustDo({ build, draft }) {
  const last = new Map((draft?.rules || []).map((r) => [`${r.quote}|${r.says}`, r.result]));
  const rules = (build.tests?.rules || []).map((r) => ({ ...r, result: last.get(`${r.quote}|${r.says}`) ?? null }));
  const cannot = build.tests?.not_checked || [];
  return (
    <div className="bd-must">
      <ul className="bd-rules">{byQuote(rules).map((g) => <li key={g.quote}><q>{g.quote}</q>
        <ul>{g.rules.map((r, i) => <li key={i} data-result={r.result ?? undefined}><span>{sentence(r.says)}{r.assumed && <small className="bd-n"> HS assumed this.</small>}</span>{r.result && <span className="bd-ruling">{SAYS[r.result]}</span>}</li>)}</ul></li>)}</ul>
      {cannot.length > 0 && <section><h3>HS cannot test this, so you will have to</h3><ul className="bd-untested">{cannot.map((n, i) => <li key={i}><q>{n.quote}</q><span>{n.why}</span></li>)}</ul></section>}
    </div>
  );
}

function Stop({ stopping, onStop }) {
  const [ask, setAsk] = useState(false);
  const [sent, setSent] = useState(false);
  if (stopping || sent) return <p className="bd-stopping" role="status">Stopping. This can take a few minutes, because the step it is on has to end first.</p>;
  if (!ask) return <button type="button" className="wb-btn" onClick={() => setAsk(true)}>Stop designing</button>;
  return (
    <div className="bd-stop" role="group" aria-label="Stop designing">
      <p>Stop this design? It keeps the draft it has. It can take a few minutes to stop, because the step it is on has to end first.</p>
      <div><button type="button" className="wb-btn" onClick={() => { setSent(true); onStop().catch(() => setSent(false)); }}>Stop it</button>
        <button type="button" className="wb-btn" onClick={() => setAsk(false)}>Keep going</button></div>
    </div>
  );
}

/** What it looked at, from its own record: products on their makers' pages, and whether it looked for parts and prices. */
function LookedUp({ build, research }) {
  const used = new Set((build.turns || []).flatMap((t) => t.tools || []));
  const also = [["hs_junk_lookup", "what your things usually give"], ["hs_prior_art_search", "designs others have published"], ["hs_price_parts", "part prices"], ["hs_model_search", "3D models of real parts"]].filter(([t]) => used.has(t)).map(([, says]) => says);
  const products = research?.ran ? research.products || [] : [];
  if (!products.length && !also.length) return null;
  return (
    <section><h3>What it looked up</h3>
      {products.length > 0 && <ul className="bd-looked">{products.map((p) => <li key={p.name}><a href={p.size_from || p.seen_at} target="_blank" rel="noreferrer">{p.name}</a></li>)}</ul>}
      {also.length > 0 && <p>{products.length ? "Also " : ""}{also.join(", ").replace(/^./, (c) => (products.length ? c : c.toUpperCase()))}.</p>}
    </section>
  );
}

/** A design while it is being made. Everything here has happened: the time is the time so far, beside what past designs took, so there is no percentage and no end time. */
export function Making({ build, progress, versions, onStop, onMoved, onOpen, error }) {
  const [now, setNow] = useState(Date.now() / 1000);
  useEffect(() => { const t = setInterval(() => setNow(Date.now() / 1000), 1000); return () => clearInterval(t); }, []);
  const { draft, look, research, round = 0, tested_in_round: testedIn, stopping } = progress || {};
  const base = build.idea || build.stage === "understanding" ? [UNDERSTANDING, ...STAGES] : STAGES;
  const stages = build.stage === "checking" ? CHECKING : build.stage === "reviewing" || (build.turns || []).some((t) => t.kind === "review") ? [...base, REVIEWING] : base;
  const at = stages.findIndex(([k]) => k === build.stage);
  const turns = build.turns || [];
  const rules = (draft?.rules || []).filter((r) => r.result !== "not tested");
  const ran = rules.length ? rules.map((r) => r.result === "passed") : (draft?.tested || []).map((t) => t.passed === t.runs);
  const works = ran.filter(Boolean).length;
  const parts = draft?.parts?.rows || [];
  const buy = parts.filter((r) => !r.reused);
  const checked = buy.filter((r) => priceSays(r).startsWith("found")).length;
  const drawn = look || draft?.wiring?.controllers?.length;
  const must = build.tests?.rules?.length > 0 || build.tests?.not_checked?.length > 0;
  return (
    <div className="bd-page bd-one" data-testid="project">
      <header className="bd-head"><h1>{build.title}</h1>{versions}<Standing of={build} /></header>
      <div className="bd-made">
        <section className="bd-look" aria-label={drawn ? "The draft so far" : "What it must do"}>
          {look ? <><div className="bd-view"><Suspense fallback={<p className="bd-stage-note">Opening the draft…</p>}>
            <ModelViewer3D key={`${look.path} ${look.version}`} url={`${modelUrl(build.id, look.path)}&draft=true`} zUp={!look.path.endsWith(".kicad_pcb")} title="the draft" /></Suspense></div>
            <div className="bd-view-bar"><p>The draft after round {round}. It can still change, and it has not worked in every test yet.</p></div></>
            : drawn ? <div className="bd-drawn"><Wiring wiring={draft.wiring} hasBoard={false} /></div>
            : <div className="bd-drawn"><div className="bd-understood">{build.idea?.lines?.length ? <ChangeIdea build={build} onOpen={onOpen} /> : must ? <><h2>What HS understood it must do</h2><MustDo build={build} draft={draft} /></>
              : <><h2>You asked for</h2><p className="bd-goal">{build.request.goal}</p></>}</div></div>}
        </section>
        <section className="bd-side" aria-label="Progress"><div className="bd-side-body"><h2 className="sr-only">How far it is</h2>
          {error && <p className="bd-error" role="alert">{error}</p>}
          <ol className="bd-stages">{stages.map(([key, label], i) => <li key={key} className={i < at ? "is-done" : i === at ? "is-now" : ""} aria-current={i === at ? "step" : undefined}>{label}</li>)}</ol>
          {build.status?.line && <p role="status"><strong>{build.status.line}</strong></p>}
          {build.stage === "understanding" && build.idea?.plain && <p>What you see is a plain draft: your own words and HS&apos;s usual defaults. It is replaced when the reader answers. You can change a line now.</p>}
          {build.move_says && <p role="status">{build.move_says}</p>}
          <p>{round > 0 && <><strong>Round {round}.</strong> </>}{build.took ?? `Running for ${lasted(build.started_at, now)}.`} It is safe to leave: it goes on without you and shows up under My projects.</p>
          {build.claude_says && <p className="bd-quiet">{build.claude_says}</p>}
          <HandOver build={build} onMoved={onMoved} />
          <Stop stopping={stopping} onStop={onStop} />
          {build.reading && !build.reading.ran && at > 0 && <p className="bd-error">No model could read your request ({build.reading.why}), so HS has no tests for what it must do.</p>}
          {ran.length > 0 && <section><h3>HS&apos;s own tests so far</h3><p>{works} of {ran.length} {ran.length === 1 ? "thing" : "things"} HS could try {ran.length === 1 ? "works" : "work"}{testedIn ? `, when it was last tested in round ${testedIn}` : ""}.
            {draft?.not_tested?.length > 0 && ` ${count(draft.not_tested.length, "thing")} you asked for could not be tried${draft.not_tested.some((n) => n.kind === "main_job") ? ", its main job among them" : ""}.`}</p></section>}
          {build.reading?.readings > 0 && <section className={build.reading.known ? "bd-wrong" : undefined}><h3>Second reader</h3><p>{build.reading.says}</p><Faults reading={build.reading} /></section>}
          {(drawn || build.idea?.lines?.length > 0) && must && <details className="bd-fold" open={drawn || undefined}><summary>What it must do <span className="bd-n">{build.tests.rules?.length || 0}</span></summary><MustDo build={build} draft={draft} /></details>}
          {parts.length > 0 && <section><h3>Parts so far</h3><p>{count(parts.length, "part")}, {parts.length - buy.length > 0 ? `${parts.length - buy.length} reused, ` : ""}NT${draft.parts.total_ntd.toLocaleString()} to buy.
            {" "}{checked ? `${checked} of ${buy.length} prices found at a shop.` : buy.length ? "No price checked at a shop yet." : ""}</p></section>}
          <LookedUp build={build} research={research} />
          {drawn && build.idea?.lines?.length > 0 && <details className="bd-fold"><summary>What HS understood</summary><div className="bd-inside"><ChangeIdea build={build} onOpen={onOpen} /></div></details>}
          {(must || drawn || build.idea) && <details className="bd-fold"><summary>What you asked for</summary><p>{build.request.goal}</p>{build.request.have.length > 0 && <p className="bd-quiet">Starting from {thingNames(build.request.have).join("; ")}.</p>}</details>}
          {turns.length > 0 && <section><h3>Last thing it did</h3><p aria-live="polite">{didWhat(turns[turns.length - 1])}</p>
            {turns.length > 1 && <details className="bd-fold"><summary>Everything so far</summary><ol className="bd-turns">{turns.map((t, i) => <li key={i}>{didWhat(t)}</li>)}</ol></details>}</section>}
        </div></section>
      </div>
    </div>
  );
}
