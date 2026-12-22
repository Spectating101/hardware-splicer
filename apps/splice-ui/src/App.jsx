import { lazy, Suspense, useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
import {
  benchStatus,
  benchSubmit,
  benchSubmitCapture,
  fetchDonorFixtures,
  fetchExamples,
  fetchHealth,
  fetchSceneManifest,
  fetchScenes,
  fetchVisionCapabilities,
  renderProjectPackage,
} from "./api";
import BuildOverlay from "./components/BuildOverlay.jsx";
import { useSpliceJob } from "./hooks/useSpliceJob.js";
import { ADVANCED_VIEWS, VIEWS } from "./nav.js";
import { canGoBackInApp, useRoute } from "./router";
import { TopBar } from "./bench/TopBar.jsx";
import { formatProjectName } from "./projectSession/SavedProjects.jsx";
import { createDigitalProject } from "./projectSession/digitalStudyApi";
import { useProjectPersistence } from "./projectSession/projectPersistence";
import { isStaticSnapshot } from "./bench/benchApi.js";
import {
  ACTIONS,
  STAGES,
  createEmptySession,
  projectSessionReducer,
  sessionHasBuild,
} from "./projectSession/projectSession.js";

const Bench = lazy(() => import("./bench/Bench.jsx"));
const DesignPreviewPanel = lazy(() => import("./components/DesignPreviewPanel.jsx"));
const DetailedAssemblyReference = lazy(() => import("./components/DetailedAssemblyReference.jsx"));
const DeviceWorkspace = lazy(() => import("./device/DeviceWorkspace.jsx"));
const FieldDeckScene = lazy(() => import("./components/FieldDeckScene.jsx"));
const InterfaceLabPanel = lazy(() => import("./components/InterfaceLabPanel.jsx"));
const ReferenceDesigns = lazy(() => import("./projectSession/ReferenceDesigns.jsx"));
const ProductShowcase = lazy(() => import("./components/ProductShowcase.jsx"));
const ProjectWorkspace = lazy(() => import("./projectSession/ProjectWorkspace.jsx"));
const SortingWorkcell = lazy(() => import("./components/SortingWorkcell.jsx"));

/** What a person needs to know about saving, and nothing when it went well. */
function persistenceNote(session) {
  if (session.persistenceStatus === "conflict") return "Not saved: this project was changed somewhere else";
  if (session.persistenceStatus === "failed") return `Not saved: ${session.persistenceError || "HS did not take it"}`;
  return session.persistenceStatus === "saving" ? "Saving…" : null;
}

function Toast({ message, onDismiss }) {
  useEffect(() => {
    if (!message) return undefined;
    const t = setTimeout(onDismiss, 4000);
    return () => clearTimeout(t);
  }, [message, onDismiss]);
  if (!message) return null;
  return (
    <div className="toast" role="status">
      {message}
    </div>
  );
}

// Every scene manifest the backend lists, opened full screen. Not part of the project journey.
function SceneManifests({ onOpenScene }) {
  const [scenes, setScenes] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    fetchScenes(controller.signal).then((rows) => { if (!controller.signal.aborted) setScenes(rows); })
      .catch((cause) => { if (!controller.signal.aborted) setError(cause.message); });
    return () => controller.abort();
  }, []);
  async function open(projectId) {
    try { onOpenScene({ projectId, manifest: await fetchSceneManifest(projectId) }); }
    catch (cause) { setError(cause.message); }
  }
  return <section className="advanced-scenes" data-testid="advanced-scenes"><h2>Scene manifests</h2>
    {error && <p role="status">Scenes: unknown. {error}</p>}
    {scenes && !scenes.length && <p className="muted">No scene manifests found.</p>}
    {scenes?.length > 0 && <ul className="scene-manifest-list">{scenes.map((row) => <li key={row.project_id}>
      {row.geometry_status === "available"
        ? <button type="button" className="secondary" onClick={() => open(row.project_id)}>{row.title}</button>
        : <span>{row.title}</span>}
      <small className="muted"> · {row.project_id} · geometry {row.geometry_status} · {row.revisions.length} revision{row.revisions.length === 1 ? "" : "s"}</small>
    </li>)}</ul>}
  </section>;
}

function AdvancedHub({ onExamples, onLab, onOpenScene }) {
  return (
    <section className="card advanced-hub" data-testid="advanced-hub">
      <h1>Developer screens</h1>
      <p className="muted">
        Adapters and demos for working on HS itself.
      </p>
      <div className="advanced-grid">
        <button type="button" className="fixture-card" onClick={onExamples} data-testid="advanced-examples">
          <strong>Examples</strong>
          <span>Recorded manifest intakes · built through the same engine path as production; each build is checked again.</span>
        </button>
        <button type="button" className="fixture-card" onClick={onLab} data-testid="advanced-lab">
          <strong>Interface Lab</strong>
          <span>Integration adapters, netlist fixtures, and design-preview probes.</span>
        </button>
      </div>
      {onOpenScene && <SceneManifests onOpenScene={onOpenScene} />}
    </section>
  );
}

function RouteMessage({ title, children, onHome }) {
  return <section className="card route-message" data-testid="route-message">
    <h1>{title}</h1>
    {children}
    <div className="hero-actions"><button type="button" className="secondary" onClick={onHome}>Back to projects</button></div>
  </section>;
}

function ProjectRouteState({ route, load, online, connecting, onHome, onRetry }) {
  const rev = Number.isInteger(route.revision) ? ` at revision ${route.revision}` : "";
  if (load.state === "missing") {
    return <RouteMessage title="Project not found" onHome={onHome}>
      {Number.isNaN(route.revision)
        ? <p>The link asks for a revision that is not a number. Open the project without <code>?rev=</code> to see its latest saved revision.</p>
        : <p>No saved project has the id <code>{route.projectId}</code>{rev}. It may have been deleted, or it was never saved.</p>}
    </RouteMessage>;
  }
  if (load.state === "error") {
    return <RouteMessage title="Project could not be opened" onHome={onHome}>
      <p role="alert">{load.message || "The engineering backend did not return this project."}</p>
      <button type="button" className="secondary" onClick={onRetry}>Try again</button>
    </RouteMessage>;
  }
  if (!online && !connecting) {
    return <RouteMessage title="Engineering backend not reachable" onHome={onHome}>
      <p role="status">Project <code>{route.projectId}</code> opens once the backend is reachable. Its state is unknown until then.</p>
    </RouteMessage>;
  }
  return <section className="card" aria-busy="true"><p role="status">Opening project <code>{route.projectId}</code>{rev}…</p></section>;
}

export default function App() {
  const [health, setHealth] = useState(null);
  const [examples, setExamples] = useState([]);
  const [donorFixtures, setDonorFixtures] = useState([]);
  const [visionCapabilities, setVisionCapabilities] = useState(null);
  const [route, navigate] = useRoute();
  const view = route.view;
  // In-app moves to the workspace carry no id: the URL follows the session's project id once it exists.
  const setView = useCallback((next) => navigate(next === VIEWS.workspace ? { view: next, projectId: null } : { view: next }),
    [navigate]);
  const [selectedExampleId, setSelectedExampleId] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [toast, setToast] = useState("");
  const [previewContext, setPreviewContext] = useState(null);
  const [session, dispatch] = useReducer(projectSessionReducer, undefined, () => createEmptySession());
  const [creatingDigital, setCreatingDigital] = useState(false);
  const [projectAiSeed, setProjectAiSeed] = useState(null);
  const [fullScene, setFullScene] = useState(null);
  const [sceneError, setSceneError] = useState(null);
  const [routeLoad, setRouteLoad] = useState({ key: null, state: "idle" });
  const [routeAttempt, setRouteAttempt] = useState(0);
  const loadedRouteKey = useRef(null);
  const sessionRef = useRef(session);
  sessionRef.current = session;
  const openScene = (scene) => {
    setFullScene(scene);
    setSceneError(null);
    navigate({ view: VIEWS.fielddeck, sceneId: scene.projectId });
  };
  const exitScene = () => {
    if (canGoBackInApp()) window.history.back();
    else goHome();
  };

  const spliceJob = useSpliceJob();
  const projectPersistence = useProjectPersistence({
    session,
    dispatch,
    enabled: Boolean(health?.ok),
  });

  const selectedExample = useMemo(
    () => examples.find((row) => row.id === selectedExampleId) || examples[0] || null,
    [examples, selectedExampleId],
  );

  const buildingName =
    session.projectPackage?.info?.project_name ||
    session.projectName ||
    spliceJob.job?.project_name ||
    selectedExample?.label ||
    "project";

  const loadBootstrap = useCallback(async () => {
    setLoadError(null);
    try {
      const healthRes = await fetchHealth();
      setHealth(healthRes);
    } catch (err) {
      setHealth(null);
      setLoadError(err.message);
      return;
    }
    try {
      const [examplesRes, fixturesRes, visionRes] = await Promise.all([
        fetchExamples(),
        fetchDonorFixtures(),
        fetchVisionCapabilities().catch(() => null),
      ]);
      setExamples(examplesRes.examples || []);
      setDonorFixtures(fixturesRes.fixtures || []);
      setVisionCapabilities(visionRes);
      if ((examplesRes.examples || []).length && !selectedExampleId) {
        setSelectedExampleId(examplesRes.examples[0].id);
      }
    } catch (err) {
      setLoadError(err.message);
    }
  }, [selectedExampleId]);

  useEffect(() => {
    if (view === VIEWS.bench && isStaticSnapshot()) return;
    loadBootstrap();
  }, [view, loadBootstrap]);

  useEffect(() => {
    if (!spliceJob.result) return;
    dispatch({
      type: ACTIONS.HYDRATE_CURRENT_RESULT,
      jobId: spliceJob.job?.job_id || null,
      result: spliceJob.result,
      benchSession: spliceJob.result.bench_session || null,
      stage: STAGES.verify,
    });
    setPreviewContext(null);
    setView(VIEWS.workspace);
    loadBootstrap();
    setToast(
      spliceJob.jobKind === "compose"
        ? "Compose job finished · results not yet checked: review Verify, then Bench and Package"
        : "Build job finished · results not yet checked: review Verify, then close bench gates",
    );
  }, [spliceJob.result, spliceJob.jobKind, spliceJob.job?.job_id, loadBootstrap]);

  useEffect(() => {
    if (!session.buildDir) return;
    benchStatus(session.buildDir)
      .then((bench) => dispatch({ type: ACTIONS.SET_BENCH_SESSION, benchSession: bench }))
      .catch(() => {});
  }, [session.buildDir]);

  const refreshBench = useCallback(async () => {
    if (!session.buildDir) return;
    const bench = await benchStatus(session.buildDir);
    dispatch({ type: ACTIONS.SET_BENCH_SESSION, benchSession: bench });
    return bench;
  }, [session.buildDir]);

  const openSavedProject = useCallback((projectId) => {
    setPreviewContext(null);
    navigate({ view: VIEWS.workspace, projectId });
  }, [navigate]);

  // Re-read the saved project in place (after a run saves a revision); the URL stays put.
  const reloadProject = useCallback(async (projectId) => {
    try {
      await projectPersistence.openProject(projectId);
    } catch (error) {
      setToast(error.message);
    }
  }, [projectPersistence]);

  const openProjectRoute = projectPersistence.openProject;
  const routeKey = view === VIEWS.workspace && route.projectId
    ? `${route.projectId}@${route.revision ?? ""}#${routeAttempt}` : null;

  // A /projects/<id> URL opens that saved project (and revision) unless the session already holds it.
  useEffect(() => {
    if (!routeKey || loadedRouteKey.current === routeKey || !health?.ok) return undefined;
    const { projectId, revision } = route;
    loadedRouteKey.current = routeKey;
    if (Number.isNaN(revision)) {
      setRouteLoad({ key: routeKey, state: "missing" });
      return undefined;
    }
    const current = sessionRef.current;
    if (current.projectId === projectId
      && (revision == null || current.mode === "digital" || current.snapshotRevision === revision)) {
      setRouteLoad({ key: routeKey, state: "ready" });
      return undefined;
    }
    let cancelled = false;
    setRouteLoad({ key: routeKey, state: "loading" });
    (async () => {
      try {
        // Load the asked revision directly: loading the latest first would let it autosave in between.
        let envelope;
        try {
          envelope = await openProjectRoute(projectId, { revision });
        } catch (error) {
          if (revision == null || error.status !== 404) throw error;
          // Digital studies number their revisions on the bench, which reports an unknown one itself.
          envelope = await openProjectRoute(projectId);
          if (envelope?.snapshot?.mode !== "digital") throw error;
        }
        if (cancelled) return;
        setRouteLoad({ key: routeKey, state: "ready" });
        if (envelope?.recovery?.used) setToast(`Recovered project revision ${envelope.revision}`);
      } catch (error) {
        if (cancelled) return;
        setRouteLoad({ key: routeKey, state: error.status === 404 ? "missing" : "error", message: error.message });
      }
    })();
    return () => {
      cancelled = true;
      if (loadedRouteKey.current === routeKey) loadedRouteKey.current = null;
    };
  }, [routeKey, route, health?.ok, openProjectRoute]);

  // After an in-app move to the workspace, give the page its project URL.
  useEffect(() => {
    if (view !== VIEWS.workspace || route.projectId || !session.projectId) return;
    loadedRouteKey.current = `${session.projectId}@#${routeAttempt}`;
    setRouteLoad({ key: loadedRouteKey.current, state: "ready" });
    navigate({ view: VIEWS.workspace, projectId: session.projectId });
  }, [view, route.projectId, session.projectId, routeAttempt, navigate]);

  // A /scenes/<id> URL fetches its manifest when the scene was not opened from inside the app.
  useEffect(() => {
    if (view !== VIEWS.fielddeck || !route.sceneId || fullScene?.projectId === route.sceneId) return undefined;
    const controller = new AbortController();
    setSceneError(null);
    fetchSceneManifest(route.sceneId, controller.signal)
      .then((manifest) => { if (!controller.signal.aborted) setFullScene({ projectId: route.sceneId, manifest }); })
      .catch((cause) => { if (!controller.signal.aborted) setSceneError(cause); });
    return () => controller.abort();
  }, [view, route.sceneId, fullScene?.projectId]);

  const revisionRoute = useCallback((revision, { replace = false } = {}) => {
    if (!route.projectId) return;
    navigate({ view: VIEWS.workspace, projectId: route.projectId, revision: revision ?? null }, { replace });
  }, [navigate, route.projectId]);

  // A registered study, by id.
  const startDigitalProject = async (caseId) => {
    if (creatingDigital) return undefined;
    setCreatingDigital(true);
    try {
      const result = await createDigitalProject(caseId);
      const envelope = result.project;
      if (!envelope) return result;
      dispatch({ type: ACTIONS.RESTORE_PROJECT_SNAPSHOT, snapshot: envelope.snapshot,
        projectId: envelope.project_id, revision: envelope.revision, savedAt: envelope.saved_at });
      setPreviewContext(null);
      setView(VIEWS.workspace);
      projectPersistence.refreshProjects();
      return result;
    } finally { setCreatingDigital(false); }
  };

  const goHome = () => navigate({ view: VIEWS.bench });

  const completeIntake = (payload) => {
    if (view === VIEWS.library) dispatch({ type: ACTIONS.RESET });
    dispatch({ type: ACTIONS.COMMIT_INTAKE, intake: payload.intake, goal: payload.goal,
      projectName: payload.projectName, composeMode: payload.composeMode, constraints: payload.constraints });
    setView(VIEWS.workspace);
  };

  const startBuild = async (payload, { exampleId, route = "splice" } = {}) => {
    spliceJob.clearError();
    setPreviewContext(null);
    if (view === VIEWS.library) dispatch({ type: ACTIONS.RESET });
    dispatch({ type: ACTIONS.START_FROM_INTAKE, intake: payload });
    setView(VIEWS.workspace);
    const jobId =
      route === "compose"
        ? await spliceJob.startCompose(payload, { exportGerber: false })
        : await spliceJob.startBuild(payload, { exportGerber: false });
    dispatch({ type: ACTIONS.SET_ACTIVE_JOB, jobId });
    if (exampleId) setSelectedExampleId(exampleId);
  };

  const handleQuickDemo = () => {
    const ex =
      examples.find((r) => r.id.includes("physical_pan_tilt")) ||
      examples.find((r) => r.id.includes("money_pan_tilt")) ||
      examples.find((r) => r.id.includes("vibe_enabot_lite")) ||
      examples.find((r) => r.id.includes("robot_drive_brief")) ||
      examples[0];
    if (ex?.intake) startBuild(ex.intake, { exampleId: ex.id, route: "splice" });
  };

  const openStudioProject = async ({ composeResult, drc }) => {
    const buildDir = drc?.outDir || composeResult?.out_dir;
    if (!buildDir) return;
    try {
      const [pkgRes, bench] = await Promise.all([
        renderProjectPackage(buildDir, { source: "compose" }),
        benchStatus(buildDir),
      ]);
      spliceJob.reset();
      dispatch({
        type: ACTIONS.APPLY_STUDIO_COMPILE,
        composeResult,
        drc,
        projectPackage: pkgRes.package,
        benchSession: bench,
        buildDir,
      });
      setView(VIEWS.workspace);
      setToast("Moved to Verify — same project; Design graph kept");
    } catch (err) {
      setToast(err.message);
    }
  };

  const handleGraphSync = useCallback((patch) => {
    dispatch({ type: ACTIONS.SYNC_GRAPH, ...patch });
  }, []);

  const openDesignPreview = ({ buildDir, title, qualityHint }) => {
    if (!buildDir) return;
    setPreviewContext({ buildDir, title, qualityHint });
    setView(VIEWS.preview);
    setToast("KiCad preview opened");
  };

  const handleRunRepairCafeDemo = () => {
    const ex =
      examples.find((r) => r.id.includes("repair_cafe")) ||
      examples.find((r) => r.id.includes("robot_drive_brief")) ||
      examples[0];
    if (ex?.intake) startBuild(ex.intake, { exampleId: ex.id, route: "splice" });
  };

  const handleBenchSubmit = async (measurements) => {
    if (!session.buildDir) return;
    const bench = await benchSubmit(session.buildDir, measurements);
    dispatch({ type: ACTIONS.PATCH_PACKAGE_GATES, benchSession: bench });
    return bench;
  };

  const handleBenchCaptureSubmit = async (capture) => {
    if (!session.buildDir) return null;
    const result = await benchSubmitCapture(session.buildDir, capture);
    if (result?.bench_session) {
      dispatch({ type: ACTIONS.PATCH_PACKAGE_GATES, benchSession: result.bench_session });
    }
    return result;
  };

  const inWorkspace = view === VIEWS.workspace;
  // The bench waits for the URL's project; switching revision of the open project keeps it mounted.
  const routeBlocked = inWorkspace && Boolean(route.projectId) && (session.projectId !== route.projectId
    || (routeLoad.key === routeKey && routeLoad.state !== "ready"));

  if (view === VIEWS.bench) {
    return (
      <Suspense fallback={null}>
        <Bench key={route.search ?? ""} onNavigate={setView} onOpenSaved={openSavedProject} initialAiSeed={projectAiSeed} onConsumeAiSeed={()=>setProjectAiSeed(null)} />
      </Suspense>
    );
  }

  return (
    <div className={`app-shell${view === VIEWS.fielddeck || view === VIEWS.device ? " fielddeck-shell" : ""}`} data-testid="app-shell">
      <BuildOverlay
        active={spliceJob.active}
        status={spliceJob.job?.status}
        stageLabel={spliceJob.stageLabel}
        elapsedSec={spliceJob.elapsedSec}
        error={!spliceJob.active ? spliceJob.error : null}
        projectName={buildingName}
      />
      <Toast message={toast} onDismiss={() => setToast("")} />

      <TopBar onProjects={goHome} onExamples={() => navigate({ view: VIEWS.bench, search: "?view=examples" })} onNew={goHome}
        note={!health && loadError ? "HS is not running" : session.projectId && persistenceNote(session)} />

      <main className="main">
        <div className={`content ${inWorkspace || view === VIEWS.preview || view === VIEWS.showcase || view === VIEWS.reference ? "content-results" : ""}`}>
          {view === VIEWS.library && <div className="library-page">
            <Suspense fallback={null}>
              <ReferenceDesigns online={health?.ok} busy={creatingDigital} onStart={startDigitalProject} />
            </Suspense>
            <section className="card"><h2>More to look at</h2><div className="hero-actions">
              <button className="secondary" data-testid="nav-sortcell" onClick={() => setView(VIEWS.sortcell)}>Sorting workcell</button>
              <button className="secondary" data-testid="nav-complete-assembly" onClick={() => setView(VIEWS.reference)}>Full CAD assembly reference</button>
              <button className="secondary" data-testid="nav-product-explorer" onClick={() => setView(VIEWS.showcase)}>Product explorer</button>
              <button className="secondary" onClick={handleQuickDemo} disabled={!health?.ok}>Quick demo</button>
            </div></section>
          </div>}

          {view === VIEWS.showcase && <Suspense fallback={null}><ProductShowcase /></Suspense>}
          {view === VIEWS.reference && <Suspense fallback={null}><DetailedAssemblyReference /></Suspense>}
          {view === VIEWS.sortcell && <Suspense fallback={null}><SortingWorkcell /></Suspense>}
          {view === VIEWS.fielddeck && fullScene?.projectId === route.sceneId && (
            <Suspense fallback={null}><FieldDeckScene projectId={fullScene.projectId} manifest={fullScene.manifest}
              onExit={exitScene} exitLabel={canGoBackInApp() ? "Back to the previous page" : "Back to projects"} /></Suspense>
          )}
          {view === VIEWS.fielddeck && fullScene?.projectId !== route.sceneId && (sceneError
            ? <RouteMessage title={sceneError.status === 404 ? "Scene not found" : "Scene could not be opened"}
              onHome={() => goHome()}>
              <p>{sceneError.status === 404 ? <>No scene manifest has the id <code>{route.sceneId}</code>.</> : sceneError.message}</p>
            </RouteMessage>
            : <section className="card" aria-busy="true"><p role="status">Opening scene <code>{route.sceneId}</code>…</p></section>)}

          {view === VIEWS.device && route.sceneId && (
            <Suspense fallback={null}><DeviceWorkspace sceneId={route.sceneId} onExit={exitScene} /></Suspense>
          )}

          {view === VIEWS.notFound && <RouteMessage title="Page not found" onHome={() => goHome()}>
            <p>Nothing in Hardware Splicer lives at <code>{route.path}</code>.</p>
          </RouteMessage>}

          {routeBlocked && (
            <ProjectRouteState route={route} load={routeLoad.key === routeKey ? routeLoad : { state: "loading" }}
              online={health?.ok} connecting={!health && !loadError} onHome={() => goHome()}
              onRetry={() => setRouteAttempt((value) => value + 1)} />
          )}

          {view === VIEWS.workspace && !routeBlocked && (
            <Suspense fallback={null}>
              <ProjectWorkspace
                session={session}
                onSetStage={(stage) => dispatch({ type: ACTIONS.SET_STAGE, stage })}
                apiOk={health?.ok}
                llmReady={Boolean(health?.llm_policy?.qwen_llm_first)}
                donorFixtures={donorFixtures}
                visionCapabilities={visionCapabilities}
                llmPolicy={health?.llm_policy}
                onIntakeBuild={(payload, options) => startBuild(payload, options)}
                onIntakeComplete={completeIntake}
                onReference={(target) => setView(VIEWS[target])}
                onIntakeCancel={goHome}
                intakeBuilding={spliceJob.active}
                intakeBuildError={spliceJob.error}
                intakeStageLabel={spliceJob.stageLabel}
                onStudioOpenProject={openStudioProject}
                onGraphSync={handleGraphSync}
                onRefreshBench={() => refreshBench()}
                onBenchSubmit={handleBenchSubmit}
                onBenchCaptureSubmit={handleBenchCaptureSubmit}
                onToast={setToast}
                activeJobId={session.activeJobId}
                onProjectReload={reloadProject}
                routeRevision={route.revision}
                readOnlyRevision={Boolean(session.projectId) && projectPersistence.historicalProjectId === session.projectId}
                onRevisionRoute={route.projectId ? revisionRoute : undefined}
                onOpenScene={openScene}
                onAskProjectAi={(seed)=>{setProjectAiSeed(seed);setView(VIEWS.bench);}}
              />
            </Suspense>
          )}

          {view === VIEWS.advanced && (
            <AdvancedHub
              onExamples={() => setView(VIEWS.example)}
              onLab={() => setView(VIEWS.lab)}
              onOpenScene={openScene}
            />
          )}

          {view === VIEWS.example && (
            <div className="example-shell">
              <section className="card">
                <div className="preview-toolbar" style={{ marginBottom: "0.75rem" }}>
                  <button type="button" className="ghost" onClick={() => setView(VIEWS.advanced)}>
                    Advanced
                  </button>
                </div>
                <h2>Example projects</h2>
                <p className="muted">Recorded manifest intakes · built through the same engine path as production; each build is checked again.</p>
                <div className="example-grid">
                  {examples.map((row) => (
                    <button
                      key={row.id}
                      type="button"
                      className={`fixture-card ${selectedExample?.id === row.id ? "active" : ""}`}
                      onClick={() => setSelectedExampleId(row.id)}
                    >
                      <strong>{row.label}</strong>
                      <span>{row.goal}</span>
                    </button>
                  ))}
                </div>
                <div className="example-actions">
                  <button
                    type="button"
                    className="primary"
                    disabled={!selectedExample || spliceJob.active || !health?.ok}
                    onClick={() =>
                      selectedExample?.intake &&
                      startBuild(selectedExample.intake, {
                        exampleId: selectedExample.id,
                        route: "splice",
                      })
                    }
                  >
                    Build selected example
                  </button>
                </div>
              </section>
            </div>
          )}

          {view === VIEWS.preview && (
            <div className="preview-shell">
              <div className="preview-toolbar card">
                <button type="button" className="ghost" onClick={() => setView(VIEWS.lab)}>
                  Back to Interface Lab
                </button>
                <button
                  type="button"
                  className="ghost"
                  onClick={() => {
                    setPreviewContext(null);
                    if (sessionHasBuild(session)) setView(VIEWS.workspace); else goHome();
                  }}
                >
                  {sessionHasBuild(session) ? "Open project workspace" : "Home"}
                </button>
              </div>
              <Suspense fallback={null}>
                <DesignPreviewPanel
                  buildDir={previewContext?.buildDir || session.buildDir}
                  qualityHint={previewContext?.qualityHint}
                  title={previewContext?.title}
                  onGoGates={
                    sessionHasBuild(session)
                      ? () => {
                          setPreviewContext(null);
                          dispatch({ type: ACTIONS.SET_STAGE, stage: STAGES.bench });
                          setView(VIEWS.workspace);
                        }
                      : null
                  }
                />
              </Suspense>
            </div>
          )}

          {view === VIEWS.lab && (
            <div className="lab-shell" data-testid="interface-lab">
              <div className="preview-toolbar" style={{ marginBottom: "0.75rem" }}>
                <button type="button" className="ghost" onClick={() => setView(VIEWS.advanced)}>
                  Advanced
                </button>
              </div>
              <Suspense fallback={null}>
                <InterfaceLabPanel
                  llmPolicy={health?.llm_policy}
                  onOpenDesignPreview={openDesignPreview}
                  onRunFullDemo={handleRunRepairCafeDemo}
                />
              </Suspense>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}

// Re-export for tests
export { ADVANCED_VIEWS, VIEWS };
