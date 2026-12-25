import { lazy, Suspense, useCallback, useEffect, useReducer, useRef, useState } from "react";
import { fetchHealth, fetchSceneManifest, fetchScenes } from "./api";
import { VIEWS } from "./nav.js";
import { canGoBackInApp, useRoute } from "./router";
import { TopBar } from "./bench/TopBar.jsx";
import { createDigitalProject } from "./projectSession/digitalStudyApi";
import { useSavedProject } from "./projectSession/projectPersistence";
import { ACTIONS, createEmptySession, projectSessionReducer } from "./projectSession/projectSession.js";

const Bench = lazy(() => import("./bench/Bench.jsx"));
const DeviceWorkspace = lazy(() => import("./device/DeviceWorkspace.jsx"));
const DigitalStudyPanel = lazy(() => import("./projectSession/DigitalStudyPanel.jsx"));
const FieldDeckScene = lazy(() => import("./components/FieldDeckScene.jsx"));
const ProjectBench = lazy(() => import("./projectSession/ProjectBench.jsx"));
const ReferenceDesigns = lazy(() => import("./projectSession/ReferenceDesigns.jsx"));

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
  return <section className="card advanced-scenes" data-testid="advanced-scenes"><h1>Scene manifests</h1>
    <p className="muted">3D scenes recorded with their source revisions, for working on HS itself.</p>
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

/**
 * The product is the bench. Around it stand the pages it still leads to: the reference designs with their studies, a project
 * saved by the older workspace (to read, compare and review; new work starts on the bench), and a scene or a device on a screen of its own.
 */
export default function App() {
  const [health, setHealth] = useState(null);
  const [route, navigate] = useRoute();
  const view = route.view;
  const setView = useCallback((next) => navigate({ view: next }), [navigate]);
  const [loadError, setLoadError] = useState(null);
  const [toast, setToast] = useState("");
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
  const goHome = () => navigate({ view: VIEWS.bench });
  const openScene = (scene) => {
    setFullScene(scene);
    setSceneError(null);
    navigate({ view: VIEWS.fielddeck, sceneId: scene.projectId });
  };
  const exitScene = () => {
    if (canGoBackInApp()) window.history.back();
    else goHome();
  };

  const { openProject, historicalProjectId } = useSavedProject({ session, dispatch, enabled: Boolean(health?.ok) });

  useEffect(() => {
    if (view === VIEWS.bench) return; // the bench asks for itself
    setLoadError(null);
    fetchHealth().then(setHealth).catch((err) => { setHealth(null); setLoadError(err.message); });
  }, [view]);

  const openSavedProject = useCallback((projectId) => navigate({ view: VIEWS.workspace, projectId }), [navigate]);

  // Re-read the saved project in place (after a run saves a revision); the URL stays put.
  const reloadProject = useCallback(async (projectId) => {
    try {
      await openProject(projectId);
    } catch (error) {
      setToast(error.message);
    }
  }, [openProject]);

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
        let envelope;
        try {
          envelope = await openProject(projectId, { revision });
        } catch (error) {
          if (revision == null || error.status !== 404) throw error;
          // Digital studies number their revisions on the bench, which reports an unknown one itself.
          envelope = await openProject(projectId);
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
  }, [routeKey, route, health?.ok, openProject]);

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
      navigate({ view: VIEWS.workspace, projectId: envelope.project_id });
      return result;
    } finally { setCreatingDigital(false); }
  };

  const inWorkspace = view === VIEWS.workspace;
  // The page waits for the URL's project; switching revision of the open project keeps it mounted.
  const routeBlocked = inWorkspace && (session.projectId !== route.projectId || (routeLoad.key === routeKey && routeLoad.state !== "ready"));
  const askProjectAi = (seed) => { setProjectAiSeed(seed); goHome(); };

  if (view === VIEWS.bench) {
    return (
      <Suspense fallback={null}>
        <Bench key={route.search ?? ""} onNavigate={setView} onOpenSaved={openSavedProject} initialAiSeed={projectAiSeed} onConsumeAiSeed={()=>setProjectAiSeed(null)} />
      </Suspense>
    );
  }

  return (
    <div className={`app-shell${view === VIEWS.fielddeck || view === VIEWS.device ? " fielddeck-shell" : ""}`} data-testid="app-shell">
      <Toast message={toast} onDismiss={() => setToast("")} />

      <TopBar onProjects={goHome} onExamples={() => navigate({ view: VIEWS.bench, search: "?view=examples" })} onNew={() => navigate({ view: VIEWS.bench, search: "?view=new" })}
        note={!health && loadError ? "HS is not running" : null} />

      <main className="main">
        <div className={`content ${inWorkspace ? "content-results" : ""}`}>
          <Suspense fallback={null}>
            {view === VIEWS.library && <div className="library-page">
              <ReferenceDesigns online={health?.ok} busy={creatingDigital} onStart={startDigitalProject} />
            </div>}

            {view === VIEWS.fielddeck && fullScene?.projectId === route.sceneId && (
              <FieldDeckScene projectId={fullScene.projectId} manifest={fullScene.manifest}
                onExit={exitScene} exitLabel={canGoBackInApp() ? "Back to the previous page" : "Back to projects"} />
            )}
            {view === VIEWS.fielddeck && fullScene?.projectId !== route.sceneId && (sceneError
              ? <RouteMessage title={sceneError.status === 404 ? "Scene not found" : "Scene could not be opened"} onHome={goHome}>
                <p>{sceneError.status === 404 ? <>No scene manifest has the id <code>{route.sceneId}</code>.</> : sceneError.message}</p>
              </RouteMessage>
              : <section className="card" aria-busy="true"><p role="status">Opening scene <code>{route.sceneId}</code>…</p></section>)}

            {view === VIEWS.device && route.sceneId && <DeviceWorkspace sceneId={route.sceneId} onExit={exitScene} />}

            {view === VIEWS.notFound && <RouteMessage title="Page not found" onHome={goHome}>
              <p>Nothing in Hardware Splicer lives at <code>{route.path}</code>.</p>
            </RouteMessage>}

            {routeBlocked && (
              <ProjectRouteState route={route} load={routeLoad.key === routeKey ? routeLoad : { state: "loading" }}
                online={health?.ok} connecting={!health && !loadError} onHome={goHome}
                onRetry={() => setRouteAttempt((value) => value + 1)} />
            )}

            {inWorkspace && !routeBlocked && (session.mode === "digital"
              ? <DigitalStudyPanel key={session.projectId} session={session} onProjectReload={reloadProject} onToast={setToast} onOpenScene={openScene}
                routeRevision={route.revision} onRevisionRoute={revisionRoute} onAskProjectAi={askProjectAi} />
              : <ProjectBench key={session.projectId} session={session} onToast={setToast} onOpenScene={openScene}
                readOnlyRevision={historicalProjectId === session.projectId} onAskProjectAi={askProjectAi} />)}

            {view === VIEWS.advanced && <SceneManifests onOpenScene={openScene} />}
          </Suspense>
        </div>
      </main>
    </div>
  );
}
