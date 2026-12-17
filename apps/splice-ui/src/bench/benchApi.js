/** Data for the workbench: HS's toolbelt, the outside-tool registry, the spine and the measured records. */
const API_BASE = import.meta.env.VITE_API_BASE !== undefined
  ? import.meta.env.VITE_API_BASE
  : import.meta.env.DEV ? "/api" : "";

async function getJson(path, init) {
  const res = await fetch(`${API_BASE}${path}`, init);
  let body = null;
  try { body = await res.json(); } catch { body = null; }
  if (!res.ok) {
    const detail = body && typeof body.detail === "string" ? body.detail : `${res.status} ${res.statusText}`;
    throw new Error(detail);
  }
  return body;
}

export const fetchTools = (signal) => getJson("/v1/toolbelt/tools", { signal });
export const fetchSpine = (signal) => getJson("/v1/bench/spine", { signal });
export const fetchMeasures = (signal) => getJson("/v1/bench/measures", { signal });
export const fetchBoard = (signal) => getJson("/v1/bench/board", { signal });
/** The run's board geometry, fetched once and shared by the spine and board views. */
let boardOnce = null;
export function loadBoard() {
  boardOnce ??= getJson("/v1/bench/board").catch((err) => { boardOnce = null; throw err; });
  return boardOnce;
}
export const fetchTour = (signal) => getJson("/v1/bench/tour", { signal });
export const fetchMachine = (signal) => getJson("/v1/bench/machine", { signal });
export const fetchKinematics = (rev, signal) => getJson(`/v1/bench/machine/kinematics/${encodeURIComponent(rev)}`, { signal });
export const armModelUrl = (rev) => `${API_BASE}/v1/bench/machine/model/${encodeURIComponent(rev)}`;
export const modelUrl = () => `${API_BASE}/v1/bench/model`;
export const renderUrl = (name) => `${API_BASE}/v1/bench/renders/${encodeURIComponent(name)}`;
export const fetchJobs = (signal) => getJson("/v1/bench/jobs", { signal });
export const fetchJob = (name, signal) => getJson(`/v1/bench/jobs/${encodeURIComponent(name)}`, { signal });
export const fetchJobTraces = (name, signal) => getJson(`/v1/bench/jobs/${encodeURIComponent(name)}/traces`, { signal });
export const jobKitUrl = (name, path) =>
  `${API_BASE}/v1/bench/jobs/${encodeURIComponent(name)}/kit/${String(path).split("/").map(encodeURIComponent).join("/")}`;
export async function fetchJobKitText(name, path, signal) {
  const res = await fetch(jobKitUrl(name, path), { signal });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.text();
}

/** The registry is itself a toolbelt tool, so the screen reads it the same way an agent does. */
export async function fetchOutsideTools(signal) {
  const env = await runTool("hs_external_tools", {}, signal);
  return env?.result?.tools ?? [];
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
  let job;
  try {
    job = await getJson(`/v1/toolbelt/jobs/${encodeURIComponent(name)}`, {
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
    job = await getJson(`/v1/toolbelt/jobs/${encodeURIComponent(job.id)}`, { signal });
  }
}

export function runTool(name, args, signal) {
  return getJson(`/v1/toolbelt/${encodeURIComponent(name)}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(args ?? {}),
    signal,
  });
}
