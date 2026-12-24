import { lazy, Suspense, useEffect, useState } from "react";
import { Icon, Outcome } from "./icons.jsx";
import { OUTCOME_LABEL, toolTitle } from "./catalog.js";
import { fetchMachine, fetchTour, loadBoard, modelUrl, renderUrl } from "./benchApi.js";
import { BoardTourText } from "./BoardTourText.jsx";
import { MachineStoryText } from "./MachineCard.jsx";
import { canUseWebGL } from "./webgl.js";

const BoardViewer3D = lazy(() => import("./BoardViewer3D.jsx"));
const BoardTour3D = lazy(() => import("./BoardTour3D.jsx"));
const MachineStory3D = lazy(() => import("./MachineStory3D.jsx"));

const WEBGL = canUseWebGL();

/** The 3D view on desktop widths; phones (status checks only) keep the plain station list. */
function useWide(query = "(min-width: 861px)") {
  const get = () => typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia(query).matches;
  const [wide, setWide] = useState(get);
  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return undefined;
    const mql = window.matchMedia(query);
    const on = () => setWide(mql.matches);
    mql.addEventListener("change", on);
    return () => mql.removeEventListener("change", on);
  }, [query]);
  return wide;
}

function pluginLink(name, names, onSelect, label) {
  if (!names?.has(name)) return label ?? name;
  return <button type="button" className="wb-inline-link" onClick={() => onSelect(name)}>{label ?? name}</button>;
}

/** The board itself: a guided 3D tour of how it works and how its design changed (text on phones). */
export function TourView({ spine }) {
  const wide = useWide();
  const live3d = WEBGL && wide && Boolean(spine?.run?.board);
  const [tour, setTour] = useState(null);
  const [tourError, setTourError] = useState(null);
  const [board, setBoard] = useState(null);
  useEffect(() => {
    const ctl = new AbortController();
    fetchTour(ctl.signal).then(setTour).catch((err) => { if (!ctl.signal.aborted) setTourError(err.message); });
    return () => ctl.abort();
  }, []);
  useEffect(() => {
    if (!live3d) return undefined;
    let live = true;
    loadBoard().then((b) => { if (live) setBoard(b); }).catch(() => { if (live) setBoard(null); });
    return () => { live = false; };
  }, [live3d]);
  if (!spine) return <ViewEmpty text="Loading…" />;
  if (tourError) return <ViewEmpty text={`No tour for this board: ${tourError}`} />;
  if (!tour) return <ViewEmpty text="Loading the board…" />;
  if (!live3d) return <BoardTourText tour={tour} />;
  return board ? (
    <Suspense fallback={<ViewEmpty text="Loading the 3D board…" />}>
      <BoardTour3D board={board} tour={tour} modelUrl={spine.run?.model ? modelUrl() : null} />
    </Suspense>
  ) : <ViewEmpty text="Loading the board…" />;
}

/** The arm and its bus board: how the machine formed and changed from rev A to rev B, stage by stage (text on phones). */
export function MachineView({ spine }) {
  const wide = useWide();
  const [story, setStory] = useState(null);
  const [storyError, setStoryError] = useState(null);
  const [board, setBoard] = useState(null);
  const live3d = WEBGL && wide && Boolean(spine?.run?.board) && story?.models_included !== false;
  useEffect(() => {
    const ctl = new AbortController();
    fetchMachine(ctl.signal).then(setStory).catch((err) => { if (!ctl.signal.aborted) setStoryError(err.message); });
    return () => ctl.abort();
  }, []);
  useEffect(() => {
    if (!live3d) return undefined;
    let live = true;
    loadBoard().then((b) => { if (live) setBoard(b); }).catch(() => { if (live) setBoard(null); });
    return () => { live = false; };
  }, [live3d]);
  if (!spine) return <ViewEmpty text="Loading…" />;
  if (storyError) return <ViewEmpty text={`No machine story: ${storyError}`} />;
  if (!story) return <ViewEmpty text="Loading the machine…" />;
  if (!live3d) return <MachineStoryText story={story} />;
  return board ? (
    <Suspense fallback={<ViewEmpty text="Loading the 3D machine…" />}>
      <MachineStory3D story={story} board={board} modelUrl={spine.run?.model ? modelUrl() : null} />
    </Suspense>
  ) : <ViewEmpty text="Loading the machine…" />;
}

export function BoardView({ spine }) {
  const renders = spine?.run?.renders ?? [];
  const [which, setWhich] = useState(null);
  const current = which ?? renders[0];
  const wide = useWide();
  const live3d = WEBGL && wide && Boolean(spine?.run?.board);
  const [board, setBoard] = useState(null);
  useEffect(() => {
    if (!live3d) return undefined;
    let live = true;
    loadBoard().then((b) => { if (live) setBoard(b); }).catch(() => { if (live) setBoard(null); });
    return () => { live = false; };
  }, [live3d]);
  if (!spine) return <ViewEmpty text="Loading…" />;
  if (live3d) {
    return board
      ? (
        <Suspense fallback={<ViewEmpty text="Loading the 3D board…" />}>
          <BoardViewer3D board={board} modelUrl={spine.run.model ? modelUrl() : null} title={spine.run.name} />
        </Suspense>
      )
      : <ViewEmpty text="Loading the board…" />;
  }
  if (!current) return <ViewEmpty text="No render recorded for this run." />;
  return (
    <div className="wb-board">
      <div className="wb-subtabs" role="tablist" aria-label="Render">
        {renders.map((r) => (
          <button key={r} type="button" role="tab" aria-selected={r === current} className={r === current ? "is-active" : ""} onClick={() => setWhich(r)}>
            {r === "top" ? "Top" : r === "iso" ? "Isometric" : r}
          </button>
        ))}
        <span className="wb-subtabs-note">KiCad render of the routed board · {spine.run.name}</span>
      </div>
      <div className="wb-board-stage">
        <img src={renderUrl(current)} alt={`${spine.run.name}, ${current === "top" ? "top" : "isometric"} render`} />
      </div>
    </div>
  );
}

function isHsRow(value) {
  if (value === undefined || value === null) return false;
  const text = String(value);
  return text.startsWith("HS") || text.startsWith("Hardware Splicer");
}

function checkersHeadline(checkers) {
  // Headline HS's own score only (the first HS row: rules fixed before the set), never a competitor's.
  const row = (checkers?.rows ?? []).find((r) => typeof r?.caught === "number" && isHsRow(r.name));
  if (!row) return null;
  const figure = checkers.cases !== undefined && checkers.cases !== null
    ? `${row.caught} / ${checkers.cases}`
    : String(row.caught);
  return { figure, label: `${row.name} · caught` };
}

function routersHeadline() {
  // The routers section compares outside routers with each other; there is no HS figure to lead with.
  return null;
}

function MeasureHeadline({ headline }) {
  if (!headline) return null;
  return (
    <div className="wb-measure-headline">
      <span className="wb-measure-figure mono">{headline.figure}</span>
      <span className="wb-measure-figure-label">{headline.label}</span>
    </div>
  );
}

/** How a figure came about, for whoever wants it: the method in the record's own words, and the record. */
function Behind({ record, children }) {
  return <details className="wb-behind"><summary>How it was measured</summary>{children}<p className="mono wb-record">{record}</p></details>;
}

/** The newest test, on boards sealed before the checker was finished. A row is one checker reading the same boards. */
function SealedCheckers({ sealed }) {
  const [best] = sealed.rows;
  return (
    <section className="wb-measure" id="measure-checkers-sealed">
      <header><h2>Faults in circuits, 24 December</h2></header>
      <p className="wb-question">{sealed.boards} published circuits with {sealed.cases} real faults that their makers later corrected. Each row is one checker reading the same circuits. A fault counts when it stands in the first ten lines the checker writes, because nobody reads a hundred.</p>
      <MeasureHeadline headline={{ figure: `${best.caught} / ${sealed.cases}`, label: best.name }} />
      <table className="wb-table wb-bars">
        <thead><tr><th scope="col">Checker</th><th scope="col" className="num">Faults found</th><th scope="col"><span className="sr-only">Share</span></th><th scope="col" className="num">Wrong lines on a good board</th></tr></thead>
        <tbody>{sealed.rows.map((r) => <tr key={r.name} className={isHsRow(r.name) ? "is-hs" : ""}>
          <th scope="row">{r.name}</th><td className="num mono">{r.caught} / {sealed.cases}</td><td className="bar"><span style={{ width: `${(100 * r.caught) / sealed.cases}%` }} /></td>
          <td className="num mono">{r.wrong == null ? "not judged" : r.wrong.toFixed(1)}</td></tr>)}</tbody>
      </table>
      <p className="wb-says">What weakens this: the boards were used a second time, the first judge knew the faults, only the close calls were judged twice, and the first row needs Claude switched on. {sealed.found_by_nobody} faults were found by nobody.</p>
      <Behind record={sealed.record}><p>{sealed.says}</p><ul>{sealed.limits.map((l) => <li key={l}>{l}</li>)}</ul></Behind>
    </section>
  );
}

const MEASURE_SECTION_IDS = [
  ["checkers_sealed", "measure-checkers-sealed"],
  ["checkers_dec", "measure-checkers-dec"],
  ["checkers", "measure-checkers"],
  ["routers", "measure-routers"],
  ["predictions", "measure-predictions"],
];

// The index follows reading: the current section is the last one whose top has passed a line 40% down the scrolling
// pane, or the last section once the pane is scrolled to the bottom (a short last section never reaches the line).
const READING_LINE = 0.4;

function scrollParent(el) {
  for (let node = el?.parentElement; node; node = node.parentElement) {
    const overflow = getComputedStyle(node).overflowY;
    if ((overflow === "auto" || overflow === "scroll") && node.scrollHeight > node.clientHeight) return node;
  }
  return null;
}

function useSectionSpy(ids, onActive) {
  const key = ids.join(",");
  useEffect(() => {
    if (!key || typeof document === "undefined") return undefined;
    const els = key.split(",").map((id) => document.getElementById(id)).filter(Boolean);
    if (!els.length) return undefined;
    const pane = scrollParent(els[0]);
    const target = pane ?? window;
    const raf = typeof requestAnimationFrame === "function" ? requestAnimationFrame : (cb) => { cb(); return 0; };
    const caf = typeof cancelAnimationFrame === "function" ? cancelAnimationFrame : () => {};
    let frame = 0;
    const update = () => {
      frame = 0;
      const top = pane ? pane.getBoundingClientRect().top : 0;
      const height = pane ? pane.clientHeight : window.innerHeight;
      const atBottom = pane
        ? pane.scrollTop + pane.clientHeight >= pane.scrollHeight - 2
        : window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 2;
      const line = top + height * READING_LINE;
      let current = els[0].id;
      for (const el of els) {
        if (el.getBoundingClientRect().top <= line) current = el.id;
      }
      onActive(atBottom && (pane ? pane.scrollTop > 0 : window.scrollY > 0) ? els[els.length - 1].id : current);
    };
    const onScroll = () => {
      if (!frame) frame = raf(update);
    };
    target.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      target.removeEventListener("scroll", onScroll);
      if (frame) caf(frame);
    };
  }, [key, onActive]);
}

export function MeasuresView({ measures, onSelectPlugin, pluginNames }) {
  const [activeId, setActiveId] = useState(null);
  const presentIds = measures ? MEASURE_SECTION_IDS.filter(([k]) => measures[k]).map(([, id]) => id) : [];
  useSectionSpy(presentIds, setActiveId);
  if (!measures) return <ViewEmpty text="Loading the measured records…" />;
  const { checkers_sealed: sealed, checkers_dec: checkersDec, checkers, routers, predictions } = measures;
  const sections = [
    sealed && { id: "measure-checkers-sealed", title: "Faults in circuits, 24 Dec" },
    checkersDec && { id: "measure-checkers-dec", title: "Faults in circuits, 6 Dec" },
    checkers && { id: "measure-checkers", title: "Faults in circuits, 27 Nov" },
    routers && { id: "measure-routers", title: "Drawing the wires of a board" },
    predictions && { id: "measure-predictions", title: "Predictions" },
  ].filter(Boolean);
  const currentId = activeId && sections.some((s) => s.id === activeId) ? activeId : sections[0]?.id ?? null;

  const jumpTo = (e, id) => {
    e.preventDefault();
    setActiveId(id);
    const el = typeof document !== "undefined" ? document.getElementById(id) : null;
    if (!el) return;
    const reduced = typeof window !== "undefined" && typeof window.matchMedia === "function"
      && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    el.scrollIntoView?.({ behavior: reduced ? "auto" : "smooth", block: "start" });
  };

  return (
    <div className="wb-measures">
      {sections.length > 0 && (
        <nav className="wb-measures-rail" aria-label="Measured sections">
          <ol className="wb-measures-rail-steps">
            {sections.map((s) => (
              <li key={s.id}>
                <a
                  href={`#${s.id}`}
                  className={`wb-measures-rail-step${s.id === currentId ? " is-current" : ""}`}
                  aria-current={s.id === currentId ? "location" : undefined}
                  onClick={(e) => jumpTo(e, s.id)}
                >
                  {s.title}
                </a>
              </li>
            ))}
          </ol>
        </nav>
      )}
      <div className="wb-measures-body">
        <header className="wb-measures-head">
          <h2>HS beside other tools, on the same faults</h2>
          <p className="wb-measures-desc">Each part is one recorded run, with its figures as they were recorded.</p>
        </header>
        {sealed && <SealedCheckers sealed={sealed} />}
        {checkersDec && (
          <section className="wb-measure" id="measure-checkers-dec">
            <header>
              <h2>Faults in circuits, 6 December</h2>
            </header>
            <p className="wb-question">
              {checkersDec.question}. {checkersDec.cases} faults from {checkersDec.repositories} projects; a fault counts wherever in its list a checker names it.
            </p>
            <MeasureHeadline headline={checkersHeadline(checkersDec)} />
            <table className="wb-table wb-bars">
              <thead><tr><th scope="col">Checker</th><th scope="col" className="num">Caught</th><th scope="col"><span className="sr-only">Share</span></th></tr></thead>
              <tbody>
                {checkersDec.rows.map((r) => (
                  <tr key={r.name} className={isHsRow(r.name) ? "is-hs" : r.name.startsWith("All") ? "is-all" : ""}>
                    <th scope="row">{r.name}</th>
                    <td className="num mono">{r.caught} / {checkersDec.cases}</td>
                    <td className="bar"><span style={{ width: `${(100 * (r.caught ?? 0)) / (checkersDec.cases || 1)}%` }} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Behind record={checkersDec.record}><p>
              {checkersDec.says} Unique AI catches missed by KiCad ERC, kicad-happy, and deterministic rules: <strong>{checkersDec.unique_model_catches}</strong>.
              {checkersDec.shipped_boards && (
                <> Across {checkersDec.shipped_boards.total} shipped open-source boards, {checkersDec.shipped_boards.clean} had zero upheld findings ({checkersDec.shipped_boards.upheld} upheld findings total).</>
              )}
            </p>
            {checkersDec.limits && <p>{checkersDec.limits}</p>}</Behind>
          </section>
        )}
        {checkers && (
          <section className="wb-measure" id="measure-checkers">
            <header>
              <h2>Faults in circuits, 27 November</h2>
            </header>
            <p className="wb-question">Real faults in circuits HS's rules were not written from: {checkers.cases} of them.</p>
            <MeasureHeadline headline={checkersHeadline(checkers)} />
            <table className="wb-table wb-bars">
              <thead><tr><th scope="col">Checker</th><th scope="col" className="num">Caught</th><th scope="col"><span className="sr-only">Share</span></th></tr></thead>
              <tbody>
                {checkers.rows.map((r) => (
                  <tr key={r.name} className={isHsRow(r.name) ? "is-hs" : r.name.startsWith("All") ? "is-all" : ""}>
                    <th scope="row">{pluginNames?.has(r.name) || r.name === "KiCad ERC" ? pluginLink(r.name === "KiCad ERC" ? "KiCad ERC and DRC (kicad-cli)" : r.name, pluginNames, onSelectPlugin, r.name) : r.name}</th>
                    <td className="num mono">{r.caught} / {checkers.cases}</td>
                    <td className="bar"><span style={{ width: `${(100 * (r.caught ?? 0)) / (checkers.cases || 1)}%` }} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Behind record={checkers.record}><p>{checkers.says}</p></Behind>
          </section>
        )}
        {routers && (
          <section className="wb-measure" id="measure-routers">
            <header>
              <h2>Drawing the wires of a board</h2>
              <span className="mono wb-record">{routers.record}</span>
            </header>
            <p className="wb-question">{routers.question}</p>
            <MeasureHeadline headline={routersHeadline(routers)} />
            <div className="wb-table-scroll">
              <table className="wb-table">
                <thead>
                  <tr><th scope="col" rowSpan={2}>Board</th><th scope="colgroup" colSpan={3}>KiCadRoutingTools</th><th scope="colgroup" colSpan={3}>Copper</th><th scope="colgroup" colSpan={2}>Designer</th></tr>
                  <tr>{["DRC err", "open", "vias", "DRC err", "open", "vias", "vias", "track mm"].map((h, i) => <th scope="col" className="num" key={i}>{h}</th>)}</tr>
                </thead>
                <tbody>
                  {routers.rows.map((r) => (
                    <tr key={r.board} className={isHsRow(r.board) ? "is-hs" : ""}>
                      <th scope="row" className="mono">{r.board}</th>
                      <Cells v={r.krt} keys={["drc_errors", "unconnected", "vias"]} />
                      <Cells v={r.copper} keys={["drc_errors", ["unconnected", "unrouted"], "vias"]} />
                      <Cells v={r.designer} keys={["vias", "track_length_mm"]} />
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="wb-says">{routers.says}</p>
            {routers.limits && <p className="wb-boundary">{routers.limits}</p>}
          </section>
        )}
        {predictions && (
          <section className="wb-measure" id="measure-predictions">
            <header>
              <h2>Prediction ledger</h2>
              <span className="mono wb-record">{predictions.record}</span>
            </header>
            <p className="wb-question">{predictions.rule}</p>
            <table className="wb-table">
              <thead><tr><th scope="col">Id</th><th scope="col">Design</th><th scope="col">Quantity</th><th scope="col">Status</th></tr></thead>
              <tbody>
                {predictions.rows.map((p) => (
                  <tr key={p.id} className={isHsRow(p.id) ? "is-hs" : ""}><td className="mono">{p.id}</td><td>{p.design}</td><td>{p.quantity}</td><td className="mono">{p.status}</td></tr>
                ))}
              </tbody>
            </table>
          </section>
        )}
      </div>
    </div>
  );
}

function Cells({ v, keys }) {
  return keys.map((k) => {
    const names = Array.isArray(k) ? k : [k];
    const val = v ? names.map((n) => v[n]).find((x) => x !== undefined) : undefined;
    const shown = val === undefined || val === null ? "—" : String(val);
    const bad = names[0] === "drc_errors" || names[0] === "unconnected" ? Number(val) > 0 : false;
    return <td key={names[0]} className={`num mono${bad ? " is-bad" : ""}`}>{shown}</td>;
  });
}

export function ResultView({ run, tools }) {
  if (!run) {
    return (
      <ViewEmpty text="Nothing run yet. Pick a tool in the explorer, fill its inputs in the Inspector and press Run (Ctrl Enter)." />
    );
  }
  const env = run.env;
  const hasStringSummary = typeof env?.summary === "string" && env.summary.length > 0;
  const hasStructuredSummary = env?.summary && typeof env.summary !== "string";
  const tables = env ? tablesOf(env.result) : [];
  return (
    <div className="wb-result">
      <header className="wb-result-head wb-runbar">
        <span className="wb-result-eyebrow mono">Result · {run.tool}</span>
        <h2>{hasStringSummary ? env.summary : toolTitle(run.tool)}</h2>
        <div className="wb-result-meta wb-runbar-main">
          <span className={`wb-status is-${run.status}`}>{STATUS[run.status]}</span>
          {run.ms !== null && run.ms !== undefined && <span className="wb-runbar-meta mono">{fmtMs(run.ms)}</span>}
        </div>
        {hasStructuredSummary && (
          <div className="wb-result-summary-tree"><JsonTree value={env.summary} open /></div>
        )}
      </header>
      <div className="wb-result-body">
        {run.status === "running" && !run.events?.length && <p className="wb-muted">Running on the HS engine…</p>}
        {run.events?.length > 0 && <RunProgress events={run.events} running={run.status === "running"} />}
        {run.status === "error" && <p className="wb-error-text">{run.error}</p>}
        {env && (
          <>
            {env.problems?.length > 0 && (
              <section className="wb-block">
                <h3>Problems <span className="wb-count">{env.problems.length}</span></h3>
                <ul className="wb-problems">{env.problems.map((p, i) => <li key={i}>{typeof p === "string" ? p : JSON.stringify(p)}</li>)}</ul>
              </section>
            )}
            {tables.length > 0 && (
              <section className="wb-block">
                <h3>Result</h3>
                <div className="wb-result-tables">
                  {tables.map(([key, rows, cols]) => (
                    <div className="wb-result-table" key={key}>
                      <h4 className="wb-result-table-name">{key} <span className="wb-count">{rows.length}</span></h4>
                      <div className="wb-table-scroll">
                        <table className="wb-table">
                          <thead><tr>{cols.map((c) => <th scope="col" key={c} className={rows.every((r) => typeof r[c] !== "string") && rows.some((r) => typeof r[c] === "number") ? "num" : ""}>{c}</th>)}</tr></thead>
                          <tbody>
                            {rows.slice(0, 60).map((r, i) => (
                              <tr key={i} className={isHsRow(r[cols[0]]) ? "is-hs" : ""}>
                                {cols.map((c) => <td key={c} className={rows.every((x) => typeof x[c] !== "string") && rows.some((x) => typeof x[c] === "number") ? "num mono" : ""}>{cell(r[c])}</td>)}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                      {rows.length > 60 && <p className="wb-muted">First 60 of {rows.length}; all of them are in the raw result below.</p>}
                    </div>
                  ))}
                </div>
              </section>
            )}
            {env.sources?.length > 0 && (
              <section className="wb-block">
                <h3>Sources <span className="wb-count">{env.sources.length}</span></h3>
                <ul className="wb-sources">{env.sources.map((s, i) => <li key={i}><SourceLine s={s} /></li>)}</ul>
              </section>
            )}
            {env.claim_boundary && (
              <section className="wb-block">
                <h3>Claim boundary</h3>
                <p className="wb-boundary">{typeof env.claim_boundary === "string" ? env.claim_boundary : JSON.stringify(env.claim_boundary)}</p>
              </section>
            )}
            <details className="wb-raw">
              <summary>Raw result (JSON)</summary>
              <div className="wb-tree mono"><JsonTree value={env.result} open depth={0} /></div>
              <pre className="wb-args mono">{JSON.stringify(run.args, null, 2)}</pre>
            </details>
          </>
        )}
      </div>
    </div>
  );
}

const fmtNum = (n) => (typeof n === "number" ? n.toLocaleString("en-US") : n);

/** One line per progress event a long tool sent: each case, each mesh as it finishes, and the step still running. */
export function progressLines(events) {
  const lines = [];
  for (const e of events) {
    const where = e.cases > 1 ? `${e.case_index}/${e.cases} ` : "";
    if (e.event === "case_start") lines.push({ key: `c${e.index}`, kind: "case", text: `Case ${e.index} of ${e.of}: ${e.case}`, open: true });
    else if (e.event === "case_done") {
      const c = lines.find((l) => l.key === `c${e.index}`);
      if (c) { c.open = false; c.result = e.factor_of_safety != null ? `factor of safety ${e.factor_of_safety}` : (e.note ?? "did not run"); }
    } else if (e.event === "mesh_start") {
      lines.push({ key: `m${where}${e.index}`, kind: "mesh", text: `${e.mesh_size_mm} mm mesh (${e.index} of ${e.of})`, open: true, t: e.t });
    } else if (e.event === "mesh_done" || e.event === "mesh_stopped") {
      const m = lines.find((l) => l.key === `m${where}${e.index}` && l.open);
      if (!m) continue;
      m.open = false;
      m.result = e.event === "mesh_done"
        ? `peak ${e.peak_mpa} MPa · ${fmtNum(e.nodes)} nodes · ${Math.round(e.t - (m.t ?? e.t))} s`
        : `did not run: ${e.error}`;
      m.failed = e.event === "mesh_stopped";
    }
  }
  return lines;
}

function RunProgress({ events, running }) {
  const lines = progressLines(events);
  const last = events[events.length - 1];
  return (
    <section className="wb-block" aria-live="polite">
      <h3>Progress {running && last?.t != null && <span className="wb-count mono">{Math.round(last.t)} s</span>}</h3>
      <ol className="wb-progress">
        {lines.map((l) => (
          <li key={l.key} className={`is-${l.kind}${l.open && running ? " is-open" : ""}${l.failed ? " is-failed" : ""}`}>
            <span className="wb-progress-step">{l.text}</span>
            <span className="wb-progress-result mono">{l.open ? (running ? "running…" : "stopped") : l.result}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** Top-level lists of flat records in a result, shown as tables: [key, rows, columns]. */
export function tablesOf(result) {
  if (!result || typeof result !== "object" || Array.isArray(result)) return [];
  const flat = (v) => v === null || ["string", "number", "boolean"].includes(typeof v);
  return Object.entries(result).flatMap(([key, v]) => {
    if (!Array.isArray(v) || !v.length || !v.every((r) => r && typeof r === "object" && !Array.isArray(r))) return [];
    const cols = [...new Set(v.flatMap((r) => Object.keys(r).filter((k) => flat(r[k]))))].slice(0, 8);
    return cols.length >= 2 ? [[key, v, cols]] : [];
  });
}

function cell(v) {
  if (v === undefined || v === null) return "—";
  return String(v);
}

const STATUS = { running: "running", ok: "ok", problems: "problems reported", error: "request failed" };

export function fmtMs(ms) {
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
}

function SourceLine({ s }) {
  const text = typeof s === "string" ? s : s?.url ?? s?.title ?? JSON.stringify(s);
  const url = typeof s === "string" ? (s.match(/https?:\/\/\S+/)?.[0] ?? null) : s?.url ?? null;
  if (!url) return text;
  return <a href={url} target="_blank" rel="noreferrer">{text} <Icon name="external" size={12} /></a>;
}

/** Collapsible JSON: objects and arrays fold; long arrays show their length before opening. */
export function JsonTree({ value, open = false, depth = 0, name }) {
  const [isOpen, setOpen] = useState(open || depth < 1);
  const label = name !== undefined ? <span className="jt-key">{name}</span> : null;
  if (value === null || typeof value !== "object") {
    const cls = value === null ? "jt-null" : typeof value === "number" ? "jt-num" : typeof value === "boolean" ? "jt-bool" : "jt-str";
    return <div className="jt-row">{label}{label && <span className="jt-colon">: </span>}<span className={cls}>{value === null ? "null" : typeof value === "string" ? value : String(value)}</span></div>;
  }
  const entries = Array.isArray(value) ? value.map((v, i) => [i, v]) : Object.entries(value);
  const brief = Array.isArray(value) ? `[${entries.length}]` : `{${entries.length}}`;
  return (
    <div className="jt-node">
      <button type="button" className="jt-toggle" aria-expanded={isOpen} onClick={() => setOpen((v) => !v)}>
        <Icon name="chevron" size={12} className={isOpen ? "is-open" : ""} />
        {label}{label && <span className="jt-colon">: </span>}<span className="jt-brief">{brief}</span>
      </button>
      {isOpen && <div className="jt-children">{entries.map(([k, v]) => <JsonTree key={k} name={k} value={v} depth={depth + 1} />)}</div>}
    </div>
  );
}

function ViewEmpty({ text }) {
  return <div className="wb-viewempty"><p>{text}</p></div>;
}
