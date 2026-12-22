import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import "./builds.css";
import { Icon } from "./icons.jsx";
import { Markdown } from "./markdown.jsx";
import { bundleUrl, cardUrl, fileUrl, getBuild, getMade, listBuilds, lookUpSalvage, modelUrl, pictureUrl, sendMeasured, startBuild, stopBuild } from "./buildsApi.js";
import { ago, byQuote, didWhat, lasted, meaning, modelGroups, outcome, ruling, size, thingNames } from "./buildWords.js";
import { EXAMPLES } from "./buildExamples.js";
import { PinGlance, Wiring } from "./Wiring.jsx";

const ModelViewer3D = lazy(() => import("./ModelViewer3D.jsx"));
const CadEditor = lazy(() => import("./CadEditor.jsx"));
const DRAFT = "hs.build.draft.v1";
const EMPTY = { goal: "", have: [{ name: "", condition: "" }], budget: "" };
const GIVES = { drive_motors: "drive motors", drive_motors_encoded: "motors with encoders", battery_cells: "battery cells", battery_pack: "battery pack", wifi_compute: "Wi-Fi computer",
  psu_24v: "24 V supply", psu_12v: "12 V supply", charger_5v: "5 V charger", speaker_mic: "speaker and mic", lidar_2d: "laser scanner", stepper_linear: "stepper motors" };
const word = (key) => GIVES[key] || key.replace(/_/g, " ");
const sentence = (t = "") => `${t[0]?.toUpperCase() ?? ""}${t.slice(1).replace(/\.$/, "")}.`;
const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

function loadDraft() {
  try {
    const d = JSON.parse(window.localStorage.getItem(DRAFT) || "null");
    if (!d || typeof d.goal !== "string" || !Array.isArray(d.have)) return EMPTY;
    const have = d.have.filter((h) => typeof h?.name === "string").map((h) => ({ name: h.name, condition: String(h.condition || ""), ...(h.measured && typeof h.measured === "object" ? { measured: h.measured } : {}) }));
    return { goal: d.goal, have: have.length ? have : EMPTY.have, budget: String(d.budget ?? "") };
  } catch { return EMPTY; }
}

function idFromUrl() {
  try { return new URLSearchParams(window.location.search).get("build"); } catch { return null; }
}

function remember(id) {
  try {
    const url = new URL(window.location.href);
    url.searchParams.set("tab", "build");
    if (id) url.searchParams.set("build", id); else url.searchParams.delete("build");
    window.history.replaceState(window.history.state, "", url);
  } catch { /* the address is a convenience */ }
}

function Salvaged({ found }) {
  if (!found) return null;
  if (!found.match) return <p className="bd-found">HS does not know this one. The designer is told its parts and ratings are unknown.</p>;
  const { name, gives, first_tests: tests, hazards } = found.match;
  const parts = Object.keys(gives);
  if (!parts.length) return <p className="bd-found is-danger"><strong>Do not take this apart.</strong> {sentence(hazards[0])}</p>;
  return (
    <div className="bd-found">
      <p>Usually gives {parts.map(word).join(", ")}.</p>
      <details><summary>What to test first{hazards.length ? ", and what can hurt you" : ""}</summary>
        <p className="bd-quiet">Matched to: {name}. Check it is really the same kind of thing.</p>
        <ul>{tests.map((t) => <li key={t}>{t.replace(/^\[FT-[A-Z0-9-]+\]\s*/, "")}</li>)}</ul>
        {hazards.map((h) => <p className="bd-hazard" key={h}>{sentence(h)}</p>)}
      </details>
    </div>
  );
}

function NewBuild({ designers, seed, onStarted, live }) {
  const [draft, setDraft] = useState(loadDraft);
  const [found, setFound] = useState({});
  const [who, setWho] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [mine, setMine] = useState(null); // what the person had written when they picked an example
  const goal = useRef(null);
  useEffect(() => { if (seed) setDraft({ goal: seed.goal || "", have: seed.have?.length ? seed.have : EMPTY.have, budget: seed.budget ? String(seed.budget) : "" }); }, [seed]);
  useEffect(() => { try { window.localStorage.setItem(DRAFT, JSON.stringify(draft)); } catch { /* the draft is a convenience */ } }, [draft]);
  const names = draft.have.map((h) => h.name.trim()).filter(Boolean).join("\n");
  useEffect(() => {
    if (!names || !live) return undefined;
    const ctrl = new AbortController();
    const wait = setTimeout(() => {
      lookUpSalvage(names.split("\n"), ctrl.signal)
        .then(({ items }) => setFound(Object.fromEntries(items.map((i) => [i.name, i]))))
        .catch(() => { /* the lookup only helps; a build does not need it */ });
    }, 400);
    return () => { clearTimeout(wait); ctrl.abort(); };
  }, [names, live]);
  const setItem = (i, key, value) => setDraft((d) => ({ ...d, have: d.have.map((h, n) => (n === i ? { ...h, [key]: value } : h)) }));
  const dropItem = (i) => setDraft((d) => ({ ...d, have: d.have.length > 1 ? d.have.filter((_, n) => n !== i) : EMPTY.have }));

  async function go(e) {
    e.preventDefault();
    if (busy) return;
    const budget = draft.budget.replace(/[,\s]/g, "");
    if (budget && !(Number(budget) > 0)) { setError("Give the budget as an amount in NT$, for example 2500."); return; }
    setBusy(true); setError("");
    try {
      const started = await startBuild({ goal: draft.goal.trim(), have: draft.have.filter((h) => h.name.trim()),
        budget_ntd: budget ? Number(budget) : null, ...(who ? { designer: who } : {}) });
      setDraft(EMPTY);
      onStarted(started.id);
    } catch (err) { setError(err.message); setBusy(false); }
  }

  const wrote = draft.goal.trim() || names;
  const example = (x) => {
    if (wrote && !EXAMPLES.some((o) => o.goal === draft.goal)) setMine(draft);
    setDraft({ goal: x.goal, have: x.have.map((h) => ({ ...h })), budget: draft.budget });
    setError("");
    goal.current?.focus({ preventScroll: true });
    goal.current?.closest("form").scrollIntoView?.({ block: "start" });
  };

  return (
    <>
      <form className="bd-form" onSubmit={go}>
        <h1>What do you want to build?</h1>
        <p className="bd-lead">Start from what you already have, broken or not. HS works out what can be reused, designs the rest and tests it in simulation.</p>
        <div className="bd-ask">
          <div className="bd-field">
            <textarea id="bd-goal" ref={goal} rows={4} value={draft.goal} disabled={busy} aria-label="What it should do" aria-describedby="bd-goal-help"
              onChange={(e) => setDraft((d) => ({ ...d, goal: e.target.value }))}
              placeholder="Keep my 12 L plant reservoir between 40% and 85% full. If the supply bucket runs dry, stop the pump and sound a buzzer." />
            <p id="bd-goal-help" className="bd-quiet">Figures help: sizes, times, temperatures, and what should happen when something goes wrong.</p>
            {mine && <p className="bd-quiet">This is an example. <button type="button" className="bd-link" onClick={() => { setDraft(mine); setMine(null); }}>Put back what I wrote</button></p>}
          </div>
          <fieldset className="bd-field" disabled={busy}>
            <legend>What do you have?</legend>
            <ul className="bd-have">
              {draft.have.map((h, i) => (
                <li key={i}>
                  <div className="bd-have-row">
                    <input aria-label={`Thing ${i + 1}`} value={h.name} onChange={(e) => setItem(i, "name", e.target.value)} placeholder={i ? "Another thing" : "Broken inkjet printer"} maxLength={160} />
                    <input aria-label={`Condition of thing ${i + 1}`} value={h.condition} onChange={(e) => setItem(i, "condition", e.target.value)} placeholder={i ? "What works, what does not" : "Powers on, paper feed jams"} maxLength={240} />
                    {(draft.have.length > 1 || h.name || h.condition) && <button type="button" className="wb-btn" aria-label={`Remove ${h.name || `thing ${i + 1}`}`} onClick={() => dropItem(i)}><Icon name="close" size={14} /></button>}
                  </div>
                  {h.measured && Object.keys(h.measured).length > 0 && <p className="bd-found">You measured: {Object.entries(h.measured).map(([k, v]) => `${k} ${v}`).join(", ")}.</p>}
                  <Salvaged found={h.name.trim() ? found[h.name.trim()] : null} />
                </li>
              ))}
            </ul>
            <button type="button" className="bd-link" onClick={() => setDraft((d) => ({ ...d, have: [...d.have, { name: "", condition: "" }] }))}>Add another thing</button>
          </fieldset>
          <div className="bd-ask-foot">
            <div className="bd-inline"><label htmlFor="bd-budget">Budget, NT$ (optional)</label>
              <input id="bd-budget" inputMode="numeric" value={draft.budget} disabled={busy} onChange={(e) => setDraft((d) => ({ ...d, budget: e.target.value }))} placeholder="2500" /></div>
            <button type="submit" className="wb-btn is-primary" disabled={busy || !live || draft.goal.trim().length < 12}>{busy ? "Starting…" : "Design it"}</button>
          </div>
        </div>
        {error && <p className="bd-error" role="alert">{error}</p>}
        <div className="bd-after">
          <p className="bd-quiet">{live ? "A design usually takes 20 to 60 minutes. You can leave this page." : "Start hs-serve to design something."}</p>
          {designers.length > 1 && <div className="bd-inline"><label htmlFor="bd-who">Designer</label>
            <select id="bd-who" value={who || designers[0].id} disabled={busy} onChange={(e) => setWho(e.target.value)}>
              {designers.map((d) => <option key={d.id} value={d.id}>{d.label}</option>)}</select></div>}
        </div>
      </form>
      <section className="bd-examples" aria-labelledby="bd-examples-title">
        <h2 id="bd-examples-title">Or try one of these</h2>
        <ul>{EXAMPLES.map((x) => <li key={x.from}><button type="button" disabled={busy} aria-pressed={draft.goal === x.goal} onClick={() => example(x)}>
          <strong>{x.from}</strong> <span>{x.makes}</span></button></li>)}</ul>
      </section>
    </>
  );
}

const counted = (names) => [...new Set(names)].map((n) => { const k = names.filter((m) => m === n).length; return k > 1 ? `${k} × ${n}` : n; }).join(", ");
const DRAWN = (b) => b.state === "done" && b.stage === "finished";

function BuildList({ builds, onOpen }) {
  if (!builds?.length) return null;
  const status = (b) => { const o = outcome(b); return <span className={`wb-status is-${o.tone}`}>{o.label}</span>; };
  const made = builds.filter(DRAWN);
  const rest = builds.filter((b) => !DRAWN(b));
  const rows = (list) => <ul className="bd-rows">{list.map((b) => <li key={b.id}><button type="button" onClick={() => onOpen(b.id)}>
    <strong>{b.title}</strong>{status(b)}<time>{ago(b.started_at)}</time></button></li>)}</ul>;
  const working = rest.filter((b) => b.state === "running");
  const ended = rest.filter((b) => b.state !== "running");
  return (
    <section className="bd-list" aria-labelledby="bd-list-title">
      <h2 id="bd-list-title">Your builds</h2>
      {working.length > 0 && rows(working)}
      {made.length > 0 && <ul className="bd-cards">{made.map((b) => (
        <li key={b.id}><button type="button" onClick={() => onOpen(b.id)}>
          <span className="bd-card-look">{b.picture ? <img src={cardUrl(b.id, b.picture)} alt="" loading="lazy" onError={(e) => { e.currentTarget.hidden = true; }} />
            : b.pins?.length ? <PinGlance pins={b.pins} /> : null}</span>
          <strong>{b.title}</strong>
          {b.have?.length > 0 && <span className="bd-card-from">From {counted(b.have)}</span>}
          <span className="bd-card-foot">{status(b)}<time>{ago(b.started_at)}</time></span></button></li>))}</ul>}
      {ended.length > 0 && <><h3>Did not finish</h3>{rows(ended)}</>}
    </section>
  );
}

const STAGES = [["reading", "Reading your request and writing its tests"], ["researching", "Looking at the best designs of this kind"], ["designing", "Designing, testing and correcting"]];

function Working({ build, onStop }) {
  const [now, setNow] = useState(Date.now() / 1000);
  const [stopping, setStopping] = useState(false);
  useEffect(() => { const t = setInterval(() => setNow(Date.now() / 1000), 1000); return () => clearInterval(t); }, []);
  const at = STAGES.findIndex(([k]) => k === build.stage);
  const turns = build.turns || [];
  return (
    <section className="bd-working" aria-label="Progress">
      <ol className="bd-stages">{STAGES.map(([key, label], i) => (
        <li key={key} className={i < at ? "is-done" : i === at ? "is-now" : ""} aria-current={i === at ? "step" : undefined}>{label}</li>))}</ol>
      <p className="bd-quiet">Running for <span className="mono">{lasted(build.started_at, now)}</span>. You can leave this page and come back.</p>
      {build.tests?.rules?.length > 0 && <details className="bd-willtest"><summary>{build.tests.rules.length} {build.tests.rules.length === 1 ? "thing" : "things"} HS will test, from your words</summary>
        <Rules rules={build.tests.rules} /></details>}
      {build.reading && !build.reading.ran && at > 0 && <p className="bd-error">No model could read your request ({build.reading.why}), so HS has no tests for what it must do.</p>}
      {turns.length > 0 && <><h2>So far</h2>
        <ol className="bd-turns" aria-live="polite">{turns.map((t, i) => <li key={i}>{didWhat(t)}</li>)}</ol></>}
      <button type="button" className="wb-btn" disabled={stopping} onClick={() => { setStopping(true); onStop(); }}>{stopping ? "Stopping after this step…" : "Stop this build"}</button>
    </section>
  );
}

function Parts({ parts }) {
  if (!parts.rows.length) return <p className="bd-quiet">The design has no parts list yet.</p>;
  return (
    <>
      <p>{count(parts.rows.length, "part")}, {parts.reused ? `${parts.reused} reused, ` : ""}NT${parts.total_ntd.toLocaleString()} in all{parts.unpriced ? `, not counting ${count(parts.unpriced, "part")} without a price` : ""}.{parts.to_find ? ` ${count(parts.to_find, "reused part")} ${parts.to_find === 1 ? "comes" : "come"} out of things you did not say you have.` : ""}</p>
      <div className="wb-table-scroll"><table className="wb-table bd-parts">
        <thead><tr><th scope="col">Part</th><th scope="col" className="num">Qty</th><th scope="col" className="num">NT$ each</th></tr></thead>
        <tbody>{parts.rows.map((r, i) => (
          <tr key={i}>
            <th scope="row">{r.name}
              <small>{r.reused ? r.thing ? `Out of your ${r.thing}` : `${r.yours ? "Reused from yours" : "You would need to find one"}: ${r.donor_name || r.donor || "a donor HS does not name"}` : [r.maker, r.part_number].filter(Boolean).join(" ")}
                {r.link && <> <a href={r.link} target="_blank" rel="noreferrer noopener">Shop page</a></>}</small></th>
            <td className="num">{r.qty}</td><td className="num">{r.unit_ntd == null ? "unknown" : r.unit_ntd.toLocaleString()}</td>
          </tr>))}</tbody></table></div>
    </>
  );
}

/** The figures the design assumed about the person's own parts: they measure, HS says whether the design still holds. */
function Measure({ build, rows, onMeasured, onRedo }) {
  const [typed, setTyped] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = (r) => `${r.owned} ${r.what}`;
  const values = rows.filter((r) => (typed[key(r)] ?? "").trim() !== "").map((r) => ({ owned: r.owned, what: r.what, value: Number(typed[key(r)].replace(",", ".")) }));
  const wrong = rows.filter((r) => r.fits === false);
  const names = thingNames(build.request.have);
  const things = [...new Set(rows.map((r) => r.owned))].map((owned) => ({ owned, rows: rows.filter((r) => r.owned === owned),
    name: names[Number(String(owned).split("-")[1]) - 1] || rows.find((r) => r.owned === owned).thing }));
  async function check(e) {
    e.preventDefault();
    if (values.some((v) => !Number.isFinite(v.value))) { setError("Give each measurement as a number, for example 2.3."); return; }
    setBusy(true); setError("");
    try { await sendMeasured(build.id, values); setTyped({}); await onMeasured(); } catch (err) { setError(err.message); } finally { setBusy(false); }
  }
  return (
    <form className="bd-measure" id="bd-measure" onSubmit={check}>
      <h3>Measure these first</h3>
      <p>The design uses parts of your own things. Nobody has measured them yet, so it assumed these figures.</p>
      {things.map((t, i) => <details key={t.owned} open={i === 0 || t.rows.some((r) => r.fits === false) || undefined}>
        <summary>{t.name}: {t.rows.every((r) => r.measured != null) ? "all measured" : `${t.rows.filter((r) => r.measured == null).length} to measure`}</summary>
      <ul>{t.rows.map((r) => (
        <li key={key(r)}>
          <label htmlFor={`m-${key(r)}`}>{sentence(r.what).slice(0, -1)}</label>
          <div className="bd-measure-row"><input id={`m-${key(r)}`} inputMode="decimal" value={typed[key(r)] ?? ""} placeholder={r.measured ?? ""} disabled={busy}
            aria-describedby={`h-${key(r)}`} onChange={(e) => setTyped((t) => ({ ...t, [key(r)]: e.target.value }))} /><span>{r.unit}</span>
            {r.measured != null && <strong className={r.fits ? "is-in" : "is-out"}>{r.fits ? `You measured ${r.measured}. It fits.` : `You measured ${r.measured}. The design cannot use that.`}</strong>}</div>
          <p id={`h-${key(r)}`} className="bd-quiet">Works from {r.works_from} to {r.works_to} {r.unit}; assumed {r.assumed}. {sentence(r.how)}</p>
        </li>))}</ul></details>)}
      {error && <p className="bd-error" role="alert">{error}</p>}
      <div className="bd-start"><button type="submit" className="wb-btn" disabled={busy || !values.length}>{busy ? "Checking…" : "Check my measurements"}</button>
        {wrong.length > 0 && <button type="button" className="wb-btn is-primary" onClick={onRedo}>Redesign with my measurements</button>}</div>
    </form>
  );
}

/** What the machine must do, under the words it comes from. Words that gave many rules (thirteen buttons) are said once. */
function Rules({ rules, ruled = false }) {
  return <ul className="bd-rules">{byQuote(rules).map((group) => (
    <li key={group.quote}><q>{group.quote}</q>
      <ul>{group.rules.map((r, i) => (
        <li key={i} data-result={r.result}><span>{sentence(r.says)}</span>{ruled && <span className="bd-ruling">{ruling(r)}</span>}
          {ruled && r.result !== "passed" && r.why && <span className="bd-quiet">{sentence(r.why)}</span>}</li>))}</ul></li>))}</ul>;
}

/** The design beside real products. Whatever stands out is shown with the designer's reason, first; what is in line folds away. */
function Beside({ beside }) {
  if (!beside) return null;
  const odd = beside.lines.filter((x) => x.verdict !== "in line" && x.verdict !== "matched" && x.verdict !== "unknown");
  const rest = beside.lines.filter((x) => !odd.includes(x));
  return (
    <>
      <h3>Beside real products</h3>
      {beside.follows && <p>It follows the {beside.follows}. {beside.why}</p>}
      {odd.length > 0 && <ul className="bd-untested">{odd.map((x) => <li key={x.says}><span>{sentence(x.says)}</span>
        <span className="bd-quiet">{x.reason ? `The designer's reason: ${x.reason}` : "No reason given."}</span></li>)}</ul>}
      {rest.length > 0 && <details><summary>{count(rest.length, "other comparison")}</summary><ul>{rest.map((x) => <li key={x.says}>{sentence(x.says)}{x.verdict === "unknown" && " (not known)"}</li>)}</ul></details>}
      <p className="bd-quiet">These are sizes and weights. Whether it looks good is yours to say.</p>
    </>
  );
}

function Tests({ build, made }) {
  return (
    <>
      {made.failures.length > 0 && <><h3>Still wrong</h3><ul className="wb-problems">{made.failures.slice(0, 40).map((f, i) => <li key={i}>{f}</li>)}</ul></>}
      {made.gate_problems.length > 0 && <><h3>Buildability checks that failed</h3><ul className="wb-problems">{made.gate_problems.map((f, i) => <li key={i}>{typeof f === "string" ? f : JSON.stringify(f)}</li>)}</ul></>}
      <h3>{made.rules?.length ? "What you asked it to do" : "Run in simulation"}</h3>
      {made.rules?.length ? <Rules rules={made.rules} ruled />
        : made.tested.length ? <div className="wb-table-scroll"><table className="wb-table"><thead><tr><th scope="col">Situation</th><th scope="col" className="num">Runs passed</th></tr></thead>
        <tbody>{made.tested.map((t) => <tr key={t.name}><th scope="row">{sentence(t.name).slice(0, -1)}</th><td className={`num${t.passed < t.runs ? " is-bad" : ""}`}>{t.passed} of {t.runs}</td></tr>)}</tbody></table></div>
        : <p>{build.tests?.class ? "The firmware has not been run." : "HS had no test for this kind of machine."}</p>}
      <h3>Not tested</h3>
      {made.not_tested.length ? <ul className="bd-untested">{made.not_tested.map((n, i) => <li key={i}><q>{n.quote}</q><span>{n.why}</span></li>)}</ul>
        : <p>{build.tests?.class ? "Nothing you asked for was left out." : "What the machine must do was not tested."}</p>}
      <Beside beside={made.beside} />
    </>
  );
}

function Files({ id, files }) {
  const kinds = [["model", "3D models"], ["board", "Circuit board"], ["firmware", "Firmware"], ["circuit", "Circuit"], ["drawing", "Drawings"], ["document", "Documents"], ["data", "Data"]];
  return kinds.map(([kind, label]) => {
    const rows = files.filter((f) => f.kind === kind);
    return rows.length > 0 && <section key={kind}><h3>{label}</h3><ul className="bd-files">{rows.map((f) => (
      <li key={f.path}><a href={fileUrl(id, f.path)} download>{f.path.replace(/^design\//, "")}</a><span className="mono">{size(f.bytes)}</span></li>))}</ul></section>;
  });
}

/** Whether a design's picture has come: it is asked for once, and the 3D view stands in until it is there. */
function usePicture(src) {
  const [state, setState] = useState({ src: null, is: "asking" });
  useEffect(() => {
    if (!src) return undefined;
    const img = new Image();
    const wait = setTimeout(() => setState((s) => (s.src === src && s.is !== "asking" ? s : { src, is: "waiting" })), 700);
    img.onload = () => setState({ src, is: "ready" });
    img.onerror = () => setState({ src, is: "none" });
    img.src = src;
    return () => { clearTimeout(wait); img.onload = img.onerror = null; };
  }, [src]);
  return !src ? "none" : state.src === src ? state.is : "asking";
}

function Picture({ src, title, board }) {
  return (
    <figure className="bd-picture">
      <img src={src} alt={`${title}, drawn from the design's own parts`} />
      <figcaption>A computer picture of the design's own parts. Nothing has been built{board ? ". A part with no published 3D shape shows as bare pads." : ", and what any screen shows is a placeholder."}</figcaption>
    </figure>
  );
}

const WHOLE = /_open\.(step|stp)$|assembl[^/]*\.(step|stp)$|\.kicad_pcb$/i; // what is worth a picture

/** Whom the design learned from: products HS found on their own pages, and what they do well. */
function LearnedFrom({ research, form }) {
  if (!research?.ran) return null;
  return (
    <details><summary>Designs it learned from</summary>
      <ul className="bd-learned">{research.products.map((p) => (
        <li key={p.name}><a href={p.size_from || p.seen_at} target="_blank" rel="noreferrer">{p.name}</a>
          {p.size_mm && <span className="mono"> {p.size_mm.join(" x ")} mm</span>}<p>{p.why}</p></li>))}</ul>
      {research.lessons.length > 0 && <><h3>What the good ones do</h3>
        <ul>{research.lessons.map((q) => <li key={q.says}>{q.says}{q.basis === "opinion" && <span className="bd-quiet"> (the researcher's opinion)</span>}</li>)}</ul></>}
      {form && <Markdown text={form} />}
    </details>
  );
}

function Finished({ build, made, reload, onRedo }) {
  const models = made.files.filter((f) => f.shows);
  const best = models.find((f) => f.path === made.best_model) || models.find((f) => /_open\.step$/i.test(f.path)) || models.find((f) => /assembl/i.test(f.path) && f.edits) || models.find((f) => f.edits) || models[0];
  const [model, setModel] = useState(best?.path ?? null);
  const [cad, setCad] = useState(false);
  const [tab, setTab] = useState(!build.result?.ok ? "tests" : made.measure_first?.length ? "make" : "parts");
  const shown = models.find((f) => f.path === model) || best;
  const [look, setLook] = useState(null); // null until the person chooses: the picture once it has come
  const src = shown && !shown.edited && WHOLE.test(shown.path) ? pictureUrl(build.id, shown.path) : null;
  const picture = usePicture(src);
  const showPicture = picture === "ready" && look !== "3d";
  const touched = useCallback(() => setLook("3d"), []); // somebody turning the model keeps it when the picture comes
  const tabs = [["parts", "Parts"], ["make", "Put it together"], ["tests", "Tests"], ["files", "Files"]];
  const keys = (e) => {
    const i = tabs.findIndex(([k]) => k === tab);
    const next = e.key === "ArrowRight" ? (i + 1) % tabs.length : e.key === "ArrowLeft" ? (i + tabs.length - 1) % tabs.length : -1;
    if (next < 0) return;
    e.preventDefault();
    setTab(tabs[next][0]);
    e.currentTarget.children[next].focus();
  };
  return (
    <div className={`bd-made${cad ? " is-cad" : ""}${shown ? "" : " is-plain"}`}>
      {shown && <section className="bd-model" aria-label="3D model">
        {cad ? <Suspense fallback={<p className="bd-stage-note">Opening it in SolidCraft…</p>}>
          <CadEditor buildId={build.id} path={shown.path} onClose={() => setCad(false)} onSaved={reload} /></Suspense>
          : <>
            <div className="bd-model-bar">
              {models.length > 1 ? <select aria-label="Model" value={shown.path} title={shown.path} onChange={(e) => { setModel(e.target.value); setLook(null); }}>
                {modelGroups(models).map((g) => <optgroup key={g.group} label={g.group}>{g.models.map((f) => <option key={f.path} value={f.path}>{f.name}</option>)}</optgroup>)}</select>
                : <span className="mono">{shown.path.replace(/^design\//, "")}</span>}
              <span className="bd-grow" />
              {(picture === "ready" || picture === "waiting") && <div className="bd-look" role="group" aria-label="Show it as">
                <button type="button" aria-pressed={showPicture} disabled={picture !== "ready"} onClick={() => setLook(null)}>Picture</button>
                <button type="button" aria-pressed={!showPicture} onClick={() => setLook("3d")}>3D</button></div>}
              {shown.edits && <button type="button" className="wb-btn" onClick={() => setCad(true)}>Edit in SolidCraft</button>}
            </div>
            {picture === "waiting" && <p className="bd-taking" role="status">Drawing its picture. The first time takes a minute or two; turn the model meanwhile.</p>}
            {showPicture ? <Picture key={src} src={src} title={build.title} board={shown.path.endsWith(".kicad_pcb")} />
              : picture === "asking" ? <div className="bd-stage"><p className="bd-stage-note">Opening the picture…</p></div>
              : <Suspense fallback={<div className="bd-stage"><p className="bd-stage-note">Opening the model…</p></div>}>
                <ModelViewer3D key={shown.path} url={modelUrl(build.id, shown.path)} zUp={!shown.path.endsWith(".kicad_pcb")} title={shown.path.split("/").pop()} onTouch={touched} /></Suspense>}
          </>}
      </section>}
      <section className="bd-side">
        <div className="bd-side-tabs" role="tablist" aria-label="What it made" onKeyDown={keys}>{tabs.map(([k, l]) => (
          <button key={k} id={`bd-tab-${k}`} type="button" role="tab" aria-selected={tab === k} aria-controls="bd-side-panel" tabIndex={tab === k ? 0 : -1} onClick={() => setTab(k)}>{l}</button>))}</div>
        <div className="bd-side-body" id="bd-side-panel" role="tabpanel" aria-labelledby={`bd-tab-${tab}`} tabIndex={0}>
          <h2 className="sr-only">{tabs.find(([id]) => id === tab)[1]}</h2>
          {tab === "parts" && <Parts parts={made.parts} />}
          {tab === "make" && <>
            {made.measure_first?.length > 0 && made.wiring && <nav className="bd-jump" aria-label="On this page">{[["bd-measure", "Measure first"], ["bd-wiring", "Wiring"], ["bd-steps", "Steps"]].map(([to, says]) => (
              <button key={to} type="button" className="bd-link" onClick={() => document.getElementById(to)?.scrollIntoView({ block: "start" })}>{says}</button>))}</nav>}
            {made.measure_first?.length > 0 && <Measure build={build} rows={made.measure_first} onMeasured={reload} onRedo={() => onRedo(made.measure_first)} />}
            {made.test_first && <details><summary>Test these before you power it</summary><Markdown text={made.test_first} /></details>}
            <Wiring wiring={made.wiring} hasBoard={made.files.some((f) => f.path.endsWith(".kicad_pcb"))} />
            {made.assembly ? <div id="bd-steps"><Markdown text={made.assembly} /></div> : <p className="bd-quiet">The design has no assembly steps yet.</p>}
            <LearnedFrom research={made.research} form={made.form} />
            {made.decisions && <details><summary>Why it reuses or buys each part</summary><Markdown text={made.decisions} /></details>}</>}
          {tab === "tests" && <Tests build={build} made={made} />}
          {tab === "files" && <><a className="wb-btn is-primary bd-all" href={bundleUrl(build.id)} download><Icon name="download" size={14} /> Download everything</a><Files id={build.id} files={made.files} /></>}
          <p className="bd-boundary">{made.claim_boundary}</p>
        </div>
      </section>
    </div>
  );
}

export default function BuildView({ engine, seed }) {
  const live = engine === "connected";
  const [id, setId] = useState(() => (seed ? null : idFromUrl()));
  const [list, setList] = useState({ builds: [], designers: [] });
  const [build, setBuild] = useState(null);
  const [made, setMade] = useState(null);
  const [error, setError] = useState("");
  const [again, setAgain] = useState(null);
  const lastState = useRef(null);

  const open = useCallback((next) => { setBuild(null); setMade(null); setError(""); lastState.current = null; setId(next); remember(next); }, []);
  useEffect(() => { if (seed) { setAgain(seed); open(null); } }, [seed, open]);
  useEffect(() => {
    if (!live || id) return undefined;
    const ctrl = new AbortController();
    listBuilds(ctrl.signal).then(setList).catch((err) => { if (!ctrl.signal.aborted) setError(err.message); });
    return () => ctrl.abort();
  }, [live, id]);
  const loadMade = useCallback((signal) => getMade(id, signal).then(setMade), [id]);
  useEffect(() => {
    if (!live || !id) return undefined;
    const ctrl = new AbortController();
    let timer;
    const look = async () => {
      try {
        const next = await getBuild(id, ctrl.signal);
        if (ctrl.signal.aborted) return;
        setBuild(next); setError("");
        if (next.state === "running") timer = setTimeout(look, 4000);
        else if (next.stage !== "question") await loadMade(ctrl.signal);
      } catch (err) {
        if (ctrl.signal.aborted) return;
        setError(err.status === 404 ? "There is no build at this address. It may have been removed." : err.message);
        if (err.status !== 404) timer = setTimeout(look, 8000);
      }
    };
    look();
    return () => { ctrl.abort(); clearTimeout(timer); };
  }, [live, id, loadMade]);

  if (!id) {
    return <div className="bd-page bd-home" data-testid="build-view">
      <NewBuild designers={list.designers} seed={again} live={live} onStarted={open} />
      <BuildList builds={list.builds} onOpen={open} />
      {error && <p className="bd-error" role="alert">{error}</p>}
    </div>;
  }
  const o = build && outcome(build);
  const retry = () => { setAgain({ goal: build.request.goal, have: build.request.have, budget: build.request.budget_ntd, nonce: Date.now() }); open(null); };
  const redo = (rows) => {
    const have = build.request.have.map((h, i) => ({ ...h, measured: { ...(h.measured || {}),
      ...Object.fromEntries(rows.filter((r) => r.owned === `own-${i + 1}` && r.measured != null).map((r) => [`${r.what} (${r.unit})`, r.measured])) } }));
    setAgain({ goal: build.request.goal, have, budget: build.request.budget_ntd, nonce: Date.now() }); open(null);
  };
  return (
    <div className="bd-page bd-one" data-testid="build-view">
      <header className="bd-head">
        <button type="button" className="wb-btn" onClick={() => open(null)}><Icon name="chevron" size={14} className="bd-back" /> All builds</button>
        {build && <div className="bd-head-words"><h1>{build.title}</h1>
          {build.state === "done" && build.stage === "finished" && <p>{meaning(build, made)}</p>}
          {build.error && <p>{build.error}</p>}</div>}
        {o && <span className={`wb-status is-${o.tone}`}>{o.label}</span>}
        {build && build.state !== "running" && !build.result?.ok && <button type="button" className="wb-btn" onClick={retry}>Change it and try again</button>}
      </header>
      {error && <p className="bd-error" role="alert">{error}</p>}
      {!build && !error && <p className="bd-quiet" role="status">Opening the build…</p>}
      {build?.state === "running" && <Working build={build} onStop={() => stopBuild(id).catch((err) => setError(err.message))} />}
      {build?.stage === "question" && <section className="bd-question"><h2>This cannot be built as written</h2>
        <ul>{(build.tests?.cannot || []).map((c, i) => <li key={i}>{c}</li>)}</ul></section>}
      {build && build.state !== "running" && made && <Finished key={build.id} build={build} made={made} reload={() => loadMade().catch((err) => setError(err.message))} onRedo={redo} />}
    </div>
  );
}
