/**
 * Data for the workbench: live engine API when hs-serve is reachable, with transparent fallback
 * to a bundled static snapshot (./snapshot/) for zero-install web hosting.
 */
const API_BASE = import.meta.env.VITE_API_BASE !== undefined
  ? import.meta.env.VITE_API_BASE
  : import.meta.env.DEV ? "/api" : "";

const SNAPSHOT_BASE = `${(import.meta.env.BASE_URL || "/").replace(/\/$/, "")}/snapshot`;

let staticActive = false;

export function staticRequested() {
  if (import.meta.env.VITE_STATIC_MODE === "1") return true;
  if (typeof window === "undefined") return false;
  try {
    const params = new URLSearchParams(window.location.search);
    if (params.get("snapshot") === "1" || params.get("static") === "1") return true;
  } catch { /* ignore */ }
  return false;
}

export function isStaticSnapshot() {
  return staticActive || staticRequested();
}

export function setStaticSnapshot(flag) {
  staticActive = Boolean(flag);
}

async function getJsonRaw(url, init) {
  const res = await fetch(url, init);
  let body = null;
  try { body = await res.json(); } catch { body = null; }
  if (!res.ok) {
    const detail = body && typeof body.detail === "string" ? body.detail : `${res.status} ${res.statusText}`;
    throw new Error(detail);
  }
  if (body == null) throw new Error("non-JSON response");
  return body;
}

async function getJson(apiPath, snapshotRel, init) {
  if (isStaticSnapshot() && snapshotRel) {
    staticActive = true;
    return getJsonRaw(`${SNAPSHOT_BASE}/${snapshotRel}`, init);
  }
  try {
    return await getJsonRaw(`${API_BASE}${apiPath}`, init);
  } catch (err) {
    if (!snapshotRel || init?.signal?.aborted) throw err;
    try {
      const snap = await getJsonRaw(`${SNAPSHOT_BASE}/${snapshotRel}`, init);
      staticActive = true;
      return snap;
    } catch {
      throw err;
    }
  }
}

export const fetchTools = (signal) => getJson("/v1/toolbelt/tools", "tools.json", { signal });
export const fetchSpine = (signal) => getJson("/v1/bench/spine", "spine.json", { signal });
export const fetchMeasures = (signal) => getJson("/v1/bench/measures", "measures.json", { signal });
export const fetchBoard = (signal) => getJson("/v1/bench/board", "board.json", { signal });
/** The run's board geometry, fetched once and shared by the spine and board views. */
let boardOnce = null;
export function loadBoard() {
  boardOnce ??= getJson("/v1/bench/board", "board.json").catch((err) => { boardOnce = null; throw err; });
  return boardOnce;
}
export const fetchTour = (signal) => getJson("/v1/bench/tour", "tour.json", { signal });
export const fetchMachine = (signal) => getJson("/v1/bench/machine", "machine.json", { signal });
export const fetchKinematics = (rev, signal) =>
  getJson(`/v1/bench/machine/kinematics/${encodeURIComponent(rev)}`, `kinematics/${encodeURIComponent(rev)}.json`, { signal });
export const armModelUrl = (rev) =>
  isStaticSnapshot() ? `${SNAPSHOT_BASE}/models/arm-${encodeURIComponent(rev)}.glb` : `${API_BASE}/v1/bench/machine/model/${encodeURIComponent(rev)}`;
export const modelUrl = () =>
  isStaticSnapshot() ? `${SNAPSHOT_BASE}/models/board.glb` : `${API_BASE}/v1/bench/model`;
export const renderUrl = (name) =>
  isStaticSnapshot() ? `${SNAPSHOT_BASE}/renders/${encodeURIComponent(name)}.png` : `${API_BASE}/v1/bench/renders/${encodeURIComponent(name)}`;
export const fetchJobs = (signal) => getJson("/v1/bench/jobs", "jobs.json", { signal });
export const fetchHeldoutDelivery = (slug, signal) =>
  getJson(`/v1/bench/heldout-jobs/${encodeURIComponent(slug)}/delivery`, `heldout-jobs/${encodeURIComponent(slug)}/delivery.json`, { signal });
export const fetchJob = (name, signal) =>
  getJson(`/v1/bench/jobs/${encodeURIComponent(name)}`, `jobs/${encodeURIComponent(name)}.json`, { signal });
export const fetchJobPricing = (name, signal) =>
  getJson(`/v1/bench/jobs/${encodeURIComponent(name)}/pricing`, `jobs/${encodeURIComponent(name)}/pricing.json`, { signal });
export const fetchJobTraces = (name, signal) =>
  getJson(`/v1/bench/jobs/${encodeURIComponent(name)}/traces`, `jobs/${encodeURIComponent(name)}/traces.json`, { signal });
export const jobKitUrl = (name, path) => {
  const safePath = String(path).split("/").map(encodeURIComponent).join("/");
  return isStaticSnapshot()
    ? `${SNAPSHOT_BASE}/jobs/${encodeURIComponent(name)}/kit/${safePath}`
    : `${API_BASE}/v1/bench/jobs/${encodeURIComponent(name)}/kit/${safePath}`;
};
export async function fetchJobKitText(name, path, signal) {
  const res = await fetch(jobKitUrl(name, path), { signal });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.text();
}

export const fetchDesignBoards = (signal) =>
  getJson("/v1/bench/design-boards", "design_boards.json", { signal });
export const fetchDesignBoardPricing = (name, signal) =>
  getJson(`/v1/bench/design-boards/${encodeURIComponent(name)}/pricing`, `design_boards/${encodeURIComponent(name)}/pricing.json`, { signal });

export const designBoardPreviewUrl = (name) =>
  isStaticSnapshot()
    ? `${SNAPSHOT_BASE}/design_boards/${encodeURIComponent(name)}/preview.png`
    : `${API_BASE}/v1/bench/design-boards/${encodeURIComponent(name)}/file/preview.png`;

export async function fetchDesignBoardFile(name, rel, signal) {
  const safeRel = String(rel).split("/").map(encodeURIComponent).join("/");
  const url = isStaticSnapshot()
    ? `${SNAPSHOT_BASE}/design_boards/${encodeURIComponent(name)}/${safeRel}`
    : `${API_BASE}/v1/bench/design-boards/${encodeURIComponent(name)}/file/${safeRel}`;
  const res = await fetch(url, { signal });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.text();
}

/** The registry is itself a toolbelt tool, so the screen reads it the same way an agent does. */
export async function fetchOutsideTools(signal) {
  if (isStaticSnapshot()) {
    staticActive = true;
    return getJsonRaw(`${SNAPSHOT_BASE}/external_tools.json`, { signal });
  }
  try {
    const env = await runTool("hs_external_tools", {}, signal);
    return env?.result?.tools ?? [];
  } catch (err) {
    if (signal?.aborted) throw err;
    try {
      const snap = await getJsonRaw(`${SNAPSHOT_BASE}/external_tools.json`, { signal });
      staticActive = true;
      return snap;
    } catch {
      throw err;
    }
  }
}

const sleep = (ms, signal) => new Promise((resolve, reject) => {
  const t = setTimeout(resolve, ms);
  signal?.addEventListener("abort", () => { clearTimeout(t); reject(new DOMException("aborted", "AbortError")); }, { once: true });
});

/**
 * Run a tool as a background job and report its progress events as they arrive, then resolve with its envelope.
 * An engine without the job routes answers 404 or 405 to the start call: the tool then runs the plain way.
 */
export async function runToolJob(name, args, { onProgress, signal, pollMs = 1000 } = {}) {
  if (isStaticSnapshot()) {
    throw new Error("Static showcase mode: start hs-serve locally to execute Python/KiCad/SPICE tools, or use the in-browser Preflight tab.");
  }
  let job;
  try {
    job = await getJsonRaw(`${API_BASE}/v1/toolbelt/jobs/${encodeURIComponent(name)}`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(args ?? {}),
      signal,
    });
  } catch (err) {
    if (/^40[45]\b/.test(err.message) || /Not Found|Method Not Allowed/.test(err.message)) return runTool(name, args, signal);
    throw err;
  }
  for (;;) {
    onProgress?.(job.events ?? [], job.seconds);
    if (job.state === "done") return job.envelope;
    if (job.state === "error") throw new Error(job.error || "the tool failed");
    await sleep(pollMs, signal);
    job = await getJsonRaw(`${API_BASE}/v1/toolbelt/jobs/${encodeURIComponent(job.id)}`, { signal });
  }
}

export function runTool(name, args, signal) {
  if (isStaticSnapshot()) {
    return Promise.reject(new Error("Static showcase mode: start hs-serve locally to run engine tools."));
  }
  return getJsonRaw(`${API_BASE}/v1/toolbelt/${encodeURIComponent(name)}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(args ?? {}),
    signal,
  });
}

export const fetchAiStatus = (signal) => getJson("/v1/bench/ai-status", "ai_status.json", { signal });

export async function askBenchAi({ question, action = "ask", context = null }, signal) {
  if (isStaticSnapshot()) {
    throw new Error("Static showcase mode: live Claude/Gemini CLI inference requires hs-serve locally. Use the generated scoper & agent prompt below.");
  }
  return getJsonRaw(`${API_BASE}/v1/bench/ai-assist`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ question, action, context }),
    signal,
  });
}

export async function auditBenchJob(job, signal) {
  if (isStaticSnapshot()) {
    throw new Error("Static showcase mode: live buildability_gate audit requires hs-serve locally.");
  }
  return getJsonRaw(`${API_BASE}/v1/bench/agent/audit-job`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ job }),
    signal,
  });
}

export async function scaffoldAgentJob({
  prompt,
  name = null,
  budget_ntd = null,
  budget_usd = null,
  second_reader = false,
  reader_model = "neon",
  tiebreak_model = "",
}, signal) {
  if (isStaticSnapshot()) {
    throw new Error("Static showcase mode: live job/suite scaffolding requires hs-serve locally.");
  }
  return getJsonRaw(`${API_BASE}/v1/bench/agent/scaffold`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      prompt,
      name,
      budget_ntd,
      budget_usd,
      verify_mutants: true,
      second_reader,
      reader_model,
      tiebreak_model,
    }),
    signal,
  });
}

export async function launchAgentRun({ job_dir, model = "gemini-4-hydrogen-high", account = "a", turns = 6, submissions = 2 }, signal) {
  if (isStaticSnapshot()) {
    throw new Error("Static showcase mode: live agent runs require hs-serve locally.");
  }
  return getJsonRaw(`${API_BASE}/v1/bench/agent/run`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ job_dir, model, account, turns, submissions }),
    signal,
  });
}

export async function pollAgentRun(runId, signal) {
  return getJsonRaw(`${API_BASE}/v1/bench/agent/runs/${encodeURIComponent(runId)}`, { signal });
}

export function agentRunBundleUrl(runId) {
  return `${API_BASE}/v1/bench/agent/runs/${encodeURIComponent(runId)}/bundle`;
}

export async function judgeAgentDesign({ job = null, job_dir = null, model = "sonnet", max_budget_usd = 0.35 }, signal) {
  if (isStaticSnapshot()) {
    throw new Error("Static showcase mode: live Claude API adversarial audit requires hs-serve locally.");
  }
  return getJsonRaw(`${API_BASE}/v1/bench/agent/judge`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ job, job_dir, model, max_budget_usd }),
    signal,
  });
}

export async function forkAgentJob(job, signal) {
  if (isStaticSnapshot()) throw new Error("A local engine is required");
  return getJsonRaw(`${API_BASE}/v1/bench/agent/fork-job`, {method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({job}),signal});
}
export async function listAgentRuns(signal) {
  return getJsonRaw(`${API_BASE}/v1/bench/agent/runs`, {signal});
}
