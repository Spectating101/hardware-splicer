/** The builds a person starts from this screen (/v1/builds). Live engine only: a build runs tools on this machine. */
import { answered, SILENT, silent } from "./answering.js";

const API_BASE = import.meta.env.VITE_API_BASE !== undefined
  ? import.meta.env.VITE_API_BASE
  : import.meta.env.DEV ? "/api" : "";

async function ask(path, init) {
  let res;
  try { res = await fetch(`${API_BASE}/v1/builds${path}`, init); } catch (err) {
    if (err?.name === "AbortError") throw err;
    silent();
    throw new Error(SILENT);
  }
  answered();
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const err = new Error(typeof body?.detail === "string" ? body.detail : `HS answered ${res.status}.`);
    err.status = res.status;
    throw err;
  }
  return body;
}

const post = (path, body, signal) => ask(path, {
  method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body), signal,
});

export const getWords = (id, signal) => ask(`/${encodeURIComponent(id)}/words`, { signal });
export const listBuilds = (signal) => ask("", { signal });
/** {agents}: who can work on a new project here, in HS's order: [{id, say, ready, why}]. */
export const getAgents = (signal) => ask("/agents", { signal });
export const startBuild = (request) => post("", request);
export const getBuild = (id, signal) => ask(`/${encodeURIComponent(id)}`, { signal });
export const getMade = (id, signal) => ask(`/${encodeURIComponent(id)}/made`, { signal });
export const getProgress = (id, signal) => ask(`/${encodeURIComponent(id)}/progress`, { signal });
export const sendMeasured = (id, values) => post(`/${encodeURIComponent(id)}/measured`, { values });
/** An older version of a kept project as its newest one; the one it replaces stays in the list. */
export const restoreVersion = (id) => post(`/${encodeURIComponent(id)}/restore`, {});
/** The check before buying: {going, failed, check, changed, older, claude: why Claude cannot read now}. */
export const getBuyCheck = (id, signal) => ask(`/${encodeURIComponent(id)}/before-buying`, { signal });
export const checkBeforeBuying = (id) => post(`/${encodeURIComponent(id)}/before-buying`, {});
/** A bought part's shop photograph with our model of it. ``at``: when the check was made, so that a new one is not shown with an old picture. */
export const besideUrl = (id, name, at) => `${API_BASE}/v1/builds/${encodeURIComponent(id)}/before-buying/beside/${encodeURIComponent(name)}?at=${encodeURIComponent(at ?? "")}`;
export const stopBuild = (id) => post(`/${encodeURIComponent(id)}/stop`, {});
export const answerBuild = (id, answers, lines) => post(`/${encodeURIComponent(id)}/answer`, { answers, lines });
export const changeBuild = (id, lines) => post(`/${encodeURIComponent(id)}/change`, { lines });
export const goOnNow = (id) => post(`/${encodeURIComponent(id)}/now`, {});
export const toOwnAgent = (id) => post(`/${encodeURIComponent(id)}/own-agent`, {});
export const handBack = (id) => post(`/${encodeURIComponent(id)}/hand-back`, {});
/** Claude Code on the owner's own plan as a designer: {on, can, why, explain}. */
export const claudeDesigner = (signal) => ask("/designers/claude", { signal });
export const letClaudeDesign = (on) => post("/designers/claude", { on });
export const claudeFloor = (floor) => post("/designers/claude", { floor });
export const lookUpSalvage = (names, signal) => post("/salvage", { names }, signal);
export const getCad = (id, path, signal) => ask(`/${encodeURIComponent(id)}/cad?path=${encodeURIComponent(path)}`, { signal });
export const saveCad = (id, path, document) => post(`/${encodeURIComponent(id)}/cad`, { path, document });
export const getBoard = (id, path, signal) => ask(`/${encodeURIComponent(id)}/board?path=${encodeURIComponent(path)}`, { signal });
export async function readText(id, path, signal) {
  const res = await fetch(fileUrl(id, path), { signal });
  if (!res.ok) throw new Error(`${path.split("/").pop()} could not be opened (${res.status}).`);
  return res.text();
}
/** What the project says about its own splice: {devices, made, taken, joins, links, about, steps}. */
export const getSplice = (id, signal) => ask(`/${encodeURIComponent(id)}/splice`, { signal });
export const saveSplice = (id, record) => ask(`/${encodeURIComponent(id)}/splice`, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify(record) });
/** What the parts out of old devices still need here, who could give it and whether it fits: {needs, without, joins, unsaid}. */
export const getJoins = (id, signal) => ask(`/${encodeURIComponent(id)}/joins`, { signal });
/** Each written connection held to the makers' figures: {connections, rows, facts, wrong, ask}. */
export const getWiring = (id, signal) => ask(`/${encodeURIComponent(id)}/wiring`, { signal });

const maker = async (path, init) => {
  const res = await fetch(`${API_BASE}/v1/splice-maps/making${path}`, init);
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new Error(typeof body?.detail === "string" ? body.detail : `HS answered ${res.status}.`);
  return body;
};
/** A device HS has no map of, looked up by Claude on the owner's plan: {going: {since, does}, made: {id, made_by, ...}, failed, claude: why Claude cannot now}. */
export const lookUpDevice = (name, kind) => maker("", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ name, ...(kind ? { kind } : {}) }) });
export const howFarIsMap = (name, signal) => maker(`?name=${encodeURIComponent(name)}`, { signal });
/** The devices HS has a map of: [{id, name, start, gives, splices, open}]. */
export async function listDeviceMaps(signal) {
  const res = await fetch(`${API_BASE}/v1/splice-maps`, { signal });
  return res.ok ? (await res.json()).maps ?? [] : [];
}
/** The work going on in a project, whoever does it: {who, choices, state, now, says, changed}. */
export const getSession = (id, signal) => ask(`/${encodeURIComponent(id)}/session`, { signal });
export const sayTo = (id, text, about) => post(`/${encodeURIComponent(id)}/session/say`, { text, ...(about ? { about: { kind: about.kind, name: about.name } } : {}) });
/** "stop", "check" (HS looks at it now), "drop" (back to the last kept version) or "keep" (a new version: {build}). */
export const sessionDo = (id, what) => post(`/${encodeURIComponent(id)}/session/${what}`, {});
export const whoWorks = (id, who) => post(`/${encodeURIComponent(id)}/session/who`, { id: who });
/** The figures a design is made from: {sizes, pieces, stays, wrong, guesses}. 404 where it has no file of them. */
export const getSizes = (id, signal) => ask(`/${encodeURIComponent(id)}/sizes`, { signal });
/** What a project is worth, reckoned from what is written down; "look" opens the named pages first; an hour's worth holds for every project; a wish gets one line. */
export const getWorth = (id, signal) => ask(`/${encodeURIComponent(id)}/worth`, { signal });
export const lookWorth = (id) => post(`/${encodeURIComponent(id)}/worth/look`, {});
export const setHour = (ntd) => ask("/worth/hour", { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ rate_ntd_h: ntd }) });
export const wishWorth = (goal, have, signal) => post("/worth", { goal, have }, signal);
export const setSizes = (id, set) => post(`/${encodeURIComponent(id)}/sizes`, { set });
/** What HS reads out of the words while they are typed: {splice: the parts of each device, joins}. By rule, nothing kept. */
export const readWords = (goal, have, signal) => post("/reading", { goal, have }, signal);
/** A device drawn whole, to be looked into (``glb``), or a still picture of it (``webp``); ``mark`` is what its map says under ``drawn``. */
export const drawnUrl = (id, kind, mark) => `${API_BASE}/v1/splice-maps/${encodeURIComponent(id)}/drawn.${kind}?${mark}`;
/** A finished design drawn for the stage (``stage.glb`` in its own folder); 404 where nobody has. */
export const stageUrl = (id, mark = "") => {
  const at = mark ? `?${encodeURIComponent(mark)}` : "";
  return `${API_BASE}/v1/builds/${encodeURIComponent(id)}/stage.glb${at}`;
};
/** What HS's own simulation of a design's program did (playback.py): {ran, signals, rules, runs}, or {ran: false, why}. */
export const getPlayback = (id, signal) => ask(`/${encodeURIComponent(id)}/playback`, { signal });
/** A bought piece that belongs between two devices, drawn; 404 where nobody has. */
export const pieceUrl = (kind) => `${API_BASE}/v1/splice-maps/piece/${encodeURIComponent(kind)}.glb`;
/** The splice map of a kind of device (/v1/splice-maps). */
export async function getDeviceMap(id, signal) {
  const res = await fetch(`${API_BASE}/v1/splice-maps/${encodeURIComponent(id)}`, { signal });
  if (!res.ok) throw new Error(res.status === 404 ? "HS has no map of that device." : `HS answered ${res.status}.`);
  return res.json();
}
/** What a meter should show at the contacts of one part of a mapped device, and who says so: {contacts, rule}. */
export async function getMeter(id, module) {
  const res = await fetch(`${API_BASE}/v1/splice-maps/${encodeURIComponent(id)}/meter/${encodeURIComponent(module)}`);
  if (!res.ok) throw new Error(`HS answered ${res.status}.`);
  return res.json();
}
/** Whether the rest of a mapped device runs with these parts gone: {then, why, parts, must_stay}. */
export async function askWithout(id, modules) {
  const res = await fetch(`${API_BASE}/v1/splice-maps/ask`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ device: id, without: modules }) });
  if (!res.ok) throw new Error(`HS answered ${res.status}.`);
  return res.json();
}
/** Projects kept by the older project workspace. */
export async function listSaved(signal) {
  const res = await fetch(`${API_BASE}/v1/projects`, { signal });
  return res.ok ? (await res.json()).projects ?? [] : [];
}
export const fileUrl = (id, path) => `${API_BASE}/v1/builds/${encodeURIComponent(id)}/file?path=${encodeURIComponent(path)}`;
/** ``at``: when the file was written. While somebody works on a design its pictures and models change under the same name, and a browser would go on showing the old ones. */
const written = (at) => (at ? `&at=${at}` : "");
export const modelUrl = (id, path, at) => `${API_BASE}/v1/builds/${encodeURIComponent(id)}/model?path=${encodeURIComponent(path)}${written(at)}`;
export const pictureUrl = (id, path, at) => `${API_BASE}/v1/builds/${encodeURIComponent(id)}/picture?path=${encodeURIComponent(path)}${written(at)}`;
export const cardUrl = (id, path, at) => `${pictureUrl(id, path, at)}&small=true`;
/** A model as an outlined drawing, for a card. */
export const outlinedUrl = (id, path) => `${API_BASE}/v1/builds/${encodeURIComponent(id)}/outlined?path=${encodeURIComponent(path)}`;
export const bundleUrl = (id) => `${API_BASE}/v1/builds/${encodeURIComponent(id)}/bundle`;
/** The same joins before there is a project: ``record`` is what was taken so far, ``have`` the things named. */
export async function tryJoins(record, have, signal) {
  const res = await fetch(`${API_BASE}/v1/splice-maps/joins`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ record, have }), signal });
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new Error(typeof body?.detail === "string" ? body.detail : `HS answered ${res.status}.`);
  return body;
}
/** The design's circuits: {circuits: [{name, board, parts, nets, blocks, way}]}, worked out by HS from the connections. */
export const getCircuits = (id, signal) => ask(`/${encodeURIComponent(id)}/circuits`, { signal });
