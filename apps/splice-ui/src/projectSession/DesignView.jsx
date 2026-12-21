import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { fetchSceneManifest, fetchSceneRecords, fetchScenes } from "../api";
import { sceneRevisions } from "../components/sceneRevisions.js";
import { formatValue, keyLabel } from "./digitalStudyLabels.js";
import { statusText } from "./statusLanguage";

const FieldDeckScene = lazy(() => import("../components/FieldDeckScene.jsx"));
const SolidCraftWorkspace = lazy(() => import("./SolidCraftWorkspace.jsx"));
const SCENE_SCHEMA = "hardware_splicer.scene_manifest.v1";

// A bench project reaches a scene only through data: the manifest's own project_id, or a
// registered study case the manifest declares. Titles and names are never compared.
export function matchScene(scenes, { projectId, caseId }) {
  const rows = Array.isArray(scenes) ? scenes : [];
  const byId = projectId ? rows.find((row) => row.project_id === projectId) : undefined;
  if (byId) return { scene: byId, via: "project id" };
  const byCase = caseId ? rows.find((row) => row.registered_cases?.includes(caseId)) : undefined;
  return byCase ? { scene: byCase, via: `registered case ${caseId}` } : null;
}

// geometry_note carries the source status on its first line and the next required action after it.
export function splitGeometryNote(note) {
  const text = typeof note === "string" ? note : "";
  const index = text.indexOf("\n");
  return index < 0 ? { status: text.trim(), next: "" } : { status: text.slice(0, index).trim(), next: text.slice(index + 1).trim() };
}

const scalar = (value) => value === null || ["string", "number", "boolean"].includes(typeof value);
const shown = (value) => value === null ? "null" : String(value);

function GeometryRecords({ manifest }) {
  const [records, setRecords] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    fetchSceneRecords(manifest.project_id, controller.signal)
      .then((body) => { if (!controller.signal.aborted) setRecords(body.records || []); })
      .catch((cause) => { if (!controller.signal.aborted) setError(cause.message); });
    return () => controller.abort();
  }, [manifest.project_id]);
  const { status, next } = splitGeometryNote(manifest.geometry_note);
  const hashed = (manifest.sources || []).filter((row) => row.sha256);
  // A recorded false flag is work that has not been done; it is listed, never answered.
  const questions = (records || []).flatMap((record) => Object.entries(record.data || {})
    .filter(([, value]) => value === false).map(([field]) => ({ field, path: record.path })));
  return <div className="design-records">
    <h3>{manifest.geometry_label || "Design"} geometry unavailable · {statusText(status)}</h3>
    <p className="muted">No 3D stage is drawn: this project has no importable geometry yet.</p>
    <dl className="bench-facts">
      <div><dt>Next required action</dt><dd>{next || "unknown"}</dd></div>
    </dl>
    {/* The raw backend state, sources and hashes, verbatim. */}
    <details className="bench-raw design-source-details">
      <summary>Source details</summary>
      <dl className="bench-facts">
        <div><dt>Geometry state</dt><dd><code>{status || "unknown"}</code></dd></div>
        {hashed.map((row) => <div key={row.sha256}>
          <dt>Source</dt>
          <dd>{row.href ? <a href={row.href} target="_blank" rel="noreferrer">{row.label}</a> : row.label}</dd>
          <dt>sha256</dt><dd className="mono">{row.sha256}</dd>
        </div>)}
        {!hashed.length && <div><dt>Source</dt><dd>unknown</dd></div>}
      </dl>
      {(records || []).map((record) => <details key={record.path}><summary>{record.label || record.path} · {statusText(record.status)}</summary>
        {record.data && <dl className="bench-facts">{Object.entries(record.data).filter(([, value]) => scalar(value)).map(([key, value]) =>
          <div key={key}><dt title={key}>{keyLabel(key).label}</dt><dd>{typeof value === "boolean" || value === null ? formatValue(value) : shown(value)}
            {" "}<code className="bench-key">{key}</code></dd></div>)}</dl>}
      </details>)}
    </details>
    <h4>Parts</h4>
    <ul className="design-record-list">
      {(manifest.revisions || []).map((row) => <li key={row.id}>
        {manifest.title} · {manifest.subtitle || "role unknown"} · {row.label || row.id} · parts sidecar: {row.parts ? row.parts : "not linked"}
      </li>)}
    </ul>
    <h4>Open questions</h4>
    {error && <p role="status">Records: unknown. {error}</p>}
    {!error && !records && <p className="muted">Loading records…</p>}
    {records && !questions.length && <p>None recorded as false in the listed records.</p>}
    {questions.length > 0 && <ol className="design-record-list">
      {questions.map(({ field, path }) => <li key={`${path}:${field}`}><strong>{keyLabel(field).label}</strong> · recorded as no
        <details className="bench-raw"><summary>Key and source</summary><code>{field}</code> · false · {path}</details></li>)}
    </ol>}
  </div>;
}

export default function DesignView({ projectId, caseId, revision, onOpenScene, onManifest, onStatus, onSceneSelection, selectionRequest, onSelectionResult, holdStage = false }) {
  const [state, setState] = useState({ status: "loading" });
  const [cadScope, setCadScope] = useState(null);
  const sceneId = state.status === "linked" ? state.manifest.project_id : null;
  const reportSelection = useCallback((key, row) => onSceneSelection?.(key && row?.part && sceneId ? {sceneId, revision: row.revision, key, part: row.part} : null), [onSceneSelection, sceneId]);
  useEffect(() => { onManifest?.(state.status === "linked" ? state.manifest : null); }, [state, onManifest]);
  useEffect(() => {
    const drawable = state.status === "linked" && state.manifest.geometry_status === "available"
      && sceneRevisions(state.manifest).length > 0;
    onStatus?.(state.status === "linked" ? (drawable ? "scene" : "records") : state.status);
  }, [state, onStatus]);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setState({ status: "loading" });
    fetchScenes(signal).then(async (scenes) => {
      const match = matchScene(scenes, { projectId, caseId });
      if (!match) { if (!signal.aborted) setState({ status: "not-linked" }); return; }
      const manifest = await fetchSceneManifest(match.scene.project_id, signal);
      if (signal.aborted) return;
      if (manifest?.schema !== SCENE_SCHEMA) setState({ status: "error", error: "Scene manifest schema is not recognised." });
      else setState({ status: "linked", manifest, via: match.via });
    }).catch((cause) => { if (!signal.aborted) setState({ status: "error", error: cause.message }); });
    return () => controller.abort();
  }, [projectId, caseId]);

  useEffect(()=>{if(selectionRequest?.key && cadScope) setCadScope(null);},[selectionRequest]);
  if (state.status === "loading") return <div className="design-view" data-design-state="loading"><p className="muted">Loading design view…</p></div>;
  if (state.status === "error") return <div className="design-view" data-design-state="error">
    <p><strong>Design view · unknown</strong></p><p role="status">{state.error}</p></div>;
  if (state.status === "not-linked") return <div className="design-view" data-design-state="not-linked">
    <p><strong>Design view · not linked</strong></p>
    <p>No design geometry is linked to this project yet, so there is nothing to draw. None has been generated or assumed.</p>
    <details className="design-view-howto">
      <summary>How a design view gets linked</summary>
    <p className="muted">A scene manifest (<code>projects/&lt;folder&gt;/scene.json</code>, schema <code>{SCENE_SCHEMA}</code>) whose
      {" "}<code>project_id</code> is <code>{projectId || "this project's id"}</code>
      {caseId ? <> or whose <code>registered_cases</code> lists <code>{caseId}</code></> : null} would link this project to a design view.</p>
    </details>
  </div>;

  const { manifest, via } = state;
  const drawable = manifest.geometry_status === "available" && sceneRevisions(manifest).length > 0;
  const cadRevision = manifest.revisions?.find(row=>row.step && row.parts)?.id;
  const scope = JSON.stringify([projectId,revision,manifest.project_id,cadRevision]);
  const cadOpen = cadScope === scope && Boolean(cadRevision);
  function openCad() { onSceneSelection?.(null); setCadScope(scope); }
  function closeCad() { onSceneSelection?.(null); setCadScope(null); }
  return <div className="design-view" data-design-state={drawable ? "scene" : "records"}>
    <div className="design-view-source">
      {/* What the geometry is stays in view; where it came from is one disclosure away. */}
      <div className="design-view-provenance">
        <p className="muted">{drawable
          ? `Reference geometry from the repository${revision ? `, not generated by revision ${revision} of this project` : ""}.`
          : "Geometry source records from the repository."}</p>
        <details><summary>Scene source</summary>
          <p className="muted"><code>projects/{manifest.project_id}/scene.json</code> · linked by {via}</p>
        </details>
      </div>
      {drawable && <div className="design-view-open">
        {cadRevision && !cadOpen && <button type="button" className="secondary" title="Optional local SolidCraft v0.67.1 reference CAD (provision via hs-tools install SolidCraft and HARDWARE_SPLICER_SOLIDCRAFT_ROOT)" onClick={openCad}>Open SolidCraft (optional)</button>}
        <a className="button-link" href={`/devices/${encodeURIComponent(manifest.project_id)}`}>Open device view</a>
        {onOpenScene && <button type="button" className="ghost" onClick={() => onOpenScene({ projectId: manifest.project_id, manifest })}>
          Open full screen</button>}
      </div>}
    </div>
    {drawable ? <Suspense fallback={<p className="muted">Loading 3D scene…</p>}>
      {cadOpen ? <SolidCraftWorkspace key={scope} sceneId={manifest.project_id} revision={cadRevision}
        onSceneSelection={onSceneSelection} onExit={closeCad}/> : <FieldDeckScene projectId={manifest.project_id} manifest={manifest} embedded holdStage={holdStage} onSelectionChange={reportSelection} selectionRequest={selectionRequest?.sceneId === manifest.project_id ? selectionRequest : null} onSelectionResult={onSelectionResult} />}
    </Suspense> : <GeometryRecords manifest={manifest} />}
  </div>;
}
