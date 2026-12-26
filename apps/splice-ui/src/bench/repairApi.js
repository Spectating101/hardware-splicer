/** Things that do not work, or that somebody wants to understand (/v1/repairs). Every answer is the whole repair as the page shows it. */
import { answered, SILENT, silent } from "./answering.js";

const API_BASE = import.meta.env.VITE_API_BASE !== undefined
  ? import.meta.env.VITE_API_BASE
  : import.meta.env.DEV ? "/api" : "";

async function ask(path, init) {
  let res;
  try { res = await fetch(`${API_BASE}/v1/repairs${path}`, init); } catch (err) {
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
export const shapeUrl = (id, shape) => `${API_BASE}/v1/repairs/${encodeURIComponent(id)}/shape?of=${Math.round(shape.at)}-${shape.longest_mm ?? 0}`;

/** Where the published shapes of common parts lie, for a board that is drawn in the browser. */
export const SHAPES = `${API_BASE}/v1/bench/shapes/`;

/** What is wrong on one of its boards, found by KiCad on this computer: {found: [{says, refs}], more, close, ran, failed}. It can take a minute. */
export const checkBoard = (id, name, signal) => ask(`${of(id)}/boards/check?name=${encodeURIComponent(name)}`, { signal });

/** The boards among its files, each with its circuit: what ``useBoards`` shows. ``names``: the board files. */
export const boardsOf = (id, names = []) => {
  const named = (name) => `?name=${encodeURIComponent(name)}`;
  return { boards: names, beside: true, shapes: SHAPES, circuits: (signal) => ask(`${of(id)}/boards`, { signal }), geometry: (name) => ask(`${of(id)}/boards/geometry${named(name)}`), model: (name) => `${API_BASE}/v1/repairs/${encodeURIComponent(id)}/boards/model${named(name)}`, page: (name) => `${API_BASE}/v1/repairs/${encodeURIComponent(id)}/boards/page${named(name)}` };
};

/** What a meter shows at the contacts of a part, by HS's map of its kind, and who says so. */
export async function contactsOf(map, module, signal) {
  const res = await fetch(`${API_BASE}/v1/splice-maps/${encodeURIComponent(map)}/meter/${encodeURIComponent(module)}`, { signal });
  return res.ok ? (await res.json()).contacts ?? [] : [];
}

export const isPicture = (file) => /^image\//.test(file.type) || /\.(jpe?g|png|webp|heic|heif)$/i.test(file.name);

/** One file that is let go on HS, to be understood: the thing that holds just this already, else a new one. The answer is the thing. */
export const openFile = (file, title = "") => ask("/open", { method: "POST", headers: { "content-type": file.type || "application/octet-stream", "x-file-name": encodeURIComponent(file.name), "x-title": encodeURIComponent(title) }, body: file });

/** The start of a repair: the record, then every picture and file. What could not be taken is told and does not stop the rest. Nobody is given anything by it: that is asked on its page. */
export async function begin({ want, words, name, kind, said, files }, onStep = () => {}) {
  const made = await newRepair({ want, words, name, kind, ...(said ? { said } : {}) });
  const failed = [];
  for (const [i, f] of files.entries()) {
    onStep(`Takes in ${i + 1} of ${files.length}`);
    try { await (isPicture(f) ? addPicture : addFile)(made.id, f); } catch (err) { failed.push(`${f.name}: ${err.message}`); }
  }
  return { id: made.id, failed };
}
