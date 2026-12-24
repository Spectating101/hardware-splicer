import { fileUrl, pictureUrl, readText } from "./buildsApi.js";
import { fetchJobKitText, jobKitUrl } from "./benchApi.js";

const PICTURE = /\.(png|jpe?g|webp|svg)$/i;
export const READS = /\.(md|markdown|txt)$/i;

/** A path as it is written in a document, from the project's top. Null for one that leaves it. */
export function besideDoc(doc, href) {
  const out = doc.split("/").slice(0, -1);
  for (const part of decodeURI(href.split("#")[0]).split("/")) { if (part === "..") { if (!out.length) return null; out.pop(); } else if (part && part !== ".") out.push(part); }
  return out.join("/");
}

/** Where a project's files are: how to read one, take it away, see it, and the address it is read at. */
export const ofBuild = (id) => ({ key: id, read: (path, signal) => readText(id, path, signal), url: (path) => fileUrl(id, path), picture: (path) => pictureUrl(id, path), page: (path) => `?build=${id}&doc=${encodeURIComponent(path)}` });
export const ofJob = (name) => ({ key: name, read: (path, signal) => fetchJobKitText(name, path, signal), url: (path) => jobKitUrl(name, path), picture: (path) => jobKitUrl(name, path), page: (path) => `?job=${encodeURIComponent(name)}&doc=${encodeURIComponent(path)}` });

/**
 * What a text of a project points at, opened here where the project has it: ``links(href)`` for a link or a file name in it,
 * ``links.words(text)`` for a step or a document named in plain words ("step 6", "part A", GUIDE.md).
 * ``from`` is the file the text stands in; a step's text stands at the project's top.
 */
export function projectLinks({ at: store, files, from, steps = [], onRead, onPicture, onStep }) {
  const known = new Set(files.map((f) => f.path));
  const names = new Map(files.filter((f) => READS.test(f.path)).map((f) => [f.path.split("/").pop(), f.path]));
  const labels = new Map(steps.map((s, i) => [s.label, i]).filter(([label]) => label));
  const toDoc = (at) => ({ href: store.page(at), onClick: (e) => { if (e.metaKey || e.ctrlKey) return; e.preventDefault(); onRead(at); } });
  const links = (href) => {
    if (/^https?:/i.test(href)) return { href, target: "_blank", rel: "noreferrer noopener" };
    if (/^[a-z]+:/i.test(href)) return null;
    let at = null;
    try { at = besideDoc(from, href); } catch { return null; }
    if (!known.has(at)) at = names.get(href.split("#")[0]) ?? null; // a bare file name, wherever it is kept
    if (!at) return null;
    if (READS.test(at)) return toDoc(at);
    if (PICTURE.test(at)) return { picture: store.picture(at), href: store.picture(at), onClick: (e) => { e.preventDefault(); onPicture(store.picture(at), at.split("/").pop()); } };
    return { href: store.url(at), download: true };
  };
  const docs = [...names.keys()].map((n) => n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const named = new RegExp(`\\b[Ss]tep (\\d{1,2})(?:\\.\\d+)?\\b|\\b[Pp]art ([A-Z])\\b${docs.length ? `|(?<![\\w/.])(${docs.join("|")})\\b` : ""}`, "g");
  links.words = (text) => {
    const out = [];
    let last = 0;
    for (const m of text.matchAll(named)) {
      const step = labels.get(m[1] ?? m[2]);
      const to = m[3] ? toDoc(names.get(m[3])) : step != null && onStep ? { onClick: () => onStep(step), title: steps[step].title } : null;
      if (!to) continue;
      out.push(text.slice(last, m.index), { says: m[0], to });
      last = m.index + m[0].length;
    }
    return last ? [...out, text.slice(last)] : [text];
  };
  return links;
}
