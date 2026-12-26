/** Things that do not work, or that somebody wants to understand (/v1/repairs). Every answer is the whole repair as the page shows it. */
const API_BASE = import.meta.env.VITE_API_BASE !== undefined
  ? import.meta.env.VITE_API_BASE
  : import.meta.env.DEV ? "/api" : "";

async function ask(path, init) {
  let res;
  try { res = await fetch(`${API_BASE}/v1/repairs${path}`, init); } catch (err) {
    if (err?.name === "AbortError") throw err;
    throw new Error("HS is not answering. Check that hs-serve is running, then try again.");
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const err = new Error(typeof body?.detail === "string" ? body.detail : `HS answered ${res.status}.`);
    err.status = res.status;
    throw err;
  }
  return body;
}

const post = (path, body) => ask(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
const of = (id) => `/${encodeURIComponent(id)}`;

/** {repairs, lookers: who can look at pictures here, kinds}. */
export const listRepairs = (signal) => ask("", { signal });
export const getRepair = (id, signal) => ask(of(id), { signal });
export const newRepair = (asked) => post("", asked);
export const dropRepair = (id) => ask(of(id), { method: "DELETE" });
export const changeWords = (id, asked) => post(`${of(id)}/words`, asked);
export const addPicture = (id, file) => ask(`${of(id)}/pictures`, { method: "POST", headers: { "content-type": file.type || "application/octet-stream" }, body: file });
export const dropPicture = (id, n) => ask(`${of(id)}/pictures/${n}`, { method: "DELETE" });
export const addFile = (id, file) => ask(`${of(id)}/files`, { method: "POST", headers: { "content-type": "application/octet-stream", "x-file-name": encodeURIComponent(file.name) }, body: file });
/** Hand the words and pictures to one agent. ``how``: {again} works out anew what can be wrong, {more} looks for further steps, {may} the person said just now that this one may see it. */
export const lookAt = (id, agent, how = {}) => post(`${of(id)}/look`, { agent, ...how });
export const stopLooking = (id) => post(`${of(id)}/stop`, {});
export const sayOf = (id, module, is) => post(`${of(id)}/said`, { module, is });
export const sayStrange = (id, strange, on) => post(`${of(id)}/said`, { strange, on });
export const sayWhen = (id, when) => post(`${of(id)}/said`, { when });
export const answerStep = (id, answer) => post(`${of(id)}/answer`, answer);
export const takeBack = (id, n) => post(`${of(id)}/back`, { n });
export const costOf = (id, fault) => post(`${of(id)}/cost`, { fault });
/** A picture, or one place of it: ``at`` is [left, top, width, height] in shares. */
export const pictureUrl = (id, n, { at, side } = {}) => {
  const q = new URLSearchParams({ ...(at ? { at: at.join(",") } : {}), ...(side ? { side: String(side) } : {}) }).toString();
  const part = q ? `?${q}` : "";
  return `${API_BASE}/v1/repairs/${encodeURIComponent(id)}/pictures/${n}${part}`;
};

/** Have a 3D shape made of one photograph: it leaves this machine for that, which the person has just been told and agreed to. */
export const makeShape = (id, picture) => post(`${of(id)}/shape`, { picture, may: true });
export const sizeShape = (id, longest_mm) => post(`${of(id)}/shape/size`, { longest_mm });
export const shapeUrl = (id, shape) => `${API_BASE}/v1/repairs${of(id)}/shape?of=${Math.round(shape.at)}-${shape.longest_mm ?? 0}`;

/** Where the published shapes of common parts lie, for a board that is drawn in the browser. */
export const SHAPES = `${API_BASE}/v1/bench/shapes/`;

/** The boards among its files, each with its circuit: what ``useBoards`` shows. */
export const boardsOf = (id) => {
  const to = (what, name) => `/boards${what}?name=${encodeURIComponent(name)}`;
  return { shapes: SHAPES, circuits: (signal) => ask(`${of(id)}/boards`, { signal }), geometry: (name) => ask(`${of(id)}${to("/geometry", name)}`), model: (name) => `${API_BASE}/v1/repairs${of(id)}${to("/model", name)}`, page: (name) => `${API_BASE}/v1/repairs${of(id)}${to("/page", name)}` };
};

/** What a meter shows at the contacts of a part, by HS's map of its kind, and who says so. */
export async function contactsOf(map, module, signal) {
  const res = await fetch(`${API_BASE}/v1/splice-maps/${encodeURIComponent(map)}/meter/${encodeURIComponent(module)}`, { signal });
  return res.ok ? (await res.json()).contacts ?? [] : [];
}

export const isPicture = (file) => /^image\//.test(file.type) || /\.(jpe?g|png|webp|heic|heif)$/i.test(file.name);

/** The start of a repair: the record, then every picture and file, then the look. What could not be taken is told and does not stop the rest. */
export async function begin({ want, words, name, kind, files, agent }, onStep = () => {}) {
  const made = await newRepair({ want, words, name, kind, ...(agent == null ? {} : { agent }) }); // "" is an answer too: nobody may see it; without one the person was not asked
  const failed = [];
  for (const [i, f] of files.entries()) {
    onStep(`Takes in ${i + 1} of ${files.length}`);
    try { await (isPicture(f) ? addPicture : addFile)(made.id, f); } catch (err) { failed.push(`${f.name}: ${err.message}`); }
  }
  if (agent && (!files.length || failed.length < files.length)) {
    try { await lookAt(made.id, agent); } catch (err) { failed.push(err.message); }
  }
  return { id: made.id, failed };
}
