import { fileUrl, pictureUrl } from "./buildsApi.js";

const PICTURE = /\.(png|jpe?g|webp|svg)$/i;
export const READS = /\.(md|markdown|txt)$/i;

/** A path as it is written in a document, from the project's top. Null for one that leaves it. */
export function besideDoc(doc, href) {
  const out = doc.split("/").slice(0, -1);
  for (const part of decodeURI(href.split("#")[0]).split("/")) { if (part === "..") { if (!out.length) return null; out.pop(); } else if (part && part !== ".") out.push(part); }
  return out.join("/");
}

/**
 * What a text of a project points at, opened here where the project has it: ``links(href)`` for a link or a file name in it,
 * ``links.words(text)`` for a step or a document named in plain words ("step 6", "part A", GUIDE.md).
 * ``from`` is the file the text stands in; a step's text stands at the project's top.
 */
export function projectLinks({ id, files, from, steps = [], onRead, onPicture, onStep }) {
  const known = new Set(files.map((f) => f.path));
  const names = new Map(files.filter((f) => READS.test(f.path)).map((f) => [f.path.split("/").pop(), f.path]));
  const labels = new Map(steps.map((s, i) => [s.label, i]).filter(([label]) => label));
  const toDoc = (at) => ({ href: `?build=${id}&doc=${encodeURIComponent(at)}`, onClick: (e) => { if (e.metaKey || e.ctrlKey) return; e.preventDefault(); onRead(at); } });
  const links = (href) => {
    if (/^https?:/i.test(href)) return { href, target: "_blank", rel: "noreferrer noopener" };
    if (/^[a-z]+:/i.test(href)) return null;
    let at = null;
    try { at = besideDoc(from, href); } catch { return null; }
    if (!known.has(at)) at = names.get(href.split("#")[0]) ?? null; // a bare file name, wherever it is kept
    if (!at) return null;
    if (READS.test(at)) return toDoc(at);
    if (PICTURE.test(at)) return { picture: pictureUrl(id, at), href: pictureUrl(id, at), onClick: (e) => { e.preventDefault(); onPicture(pictureUrl(id, at), at.split("/").pop()); } };
    return { href: fileUrl(id, at), download: true };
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
