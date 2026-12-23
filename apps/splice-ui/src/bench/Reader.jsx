import { useEffect, useMemo, useRef, useState } from "react";
import { fileUrl, pictureUrl, readText } from "./buildsApi.js";
import { Enlarged } from "./Gallery.jsx";
import { Icon } from "./icons.jsx";
import { Markdown, parseMarkdown, plainText } from "./markdown.jsx";

const PICTURE = /\.(png|jpe?g|webp|svg)$/i;
export const READS = /\.(md|markdown|txt)$/i;

/** A path as it is written in a document, from the project's top. Null for one that leaves it. */
export function besideDoc(doc, href) {
  const out = doc.split("/").slice(0, -1);
  for (const part of decodeURI(href.split("#")[0]).split("/")) { if (part === "..") { if (!out.length) return null; out.pop(); } else if (part && part !== ".") out.push(part); }
  return out.join("/");
}

/** One of a project's documents, read in the app: its text at reading width, its pictures and tables in place, and what is in it. */
export function Reader({ build, files, path, name, onRead, onBack }) {
  const [state, setState] = useState({ path: null, text: "", error: "" });
  const [large, setLarge] = useState(null);
  const page = useRef(null);
  useEffect(() => {
    const ctrl = new AbortController();
    readText(build.id, path, ctrl.signal).then((text) => setState({ path, text, error: "" })).catch((err) => { if (!ctrl.signal.aborted) setState({ path, text: "", error: err.message }); });
    return () => ctrl.abort();
  }, [build.id, path]);
  const ready = state.path === path;
  const known = useMemo(() => new Set(files.map((f) => f.path)), [files]);
  const heads = useMemo(() => parseMarkdown(state.text).map((b, n) => ({ ...b, n })).filter((b) => b.type === "heading" && b.level === 2), [state.text]);
  // what the document points at is opened here too, when the project has it
  const links = (href) => {
    if (/^https?:/i.test(href)) return { href, target: "_blank", rel: "noreferrer noopener" };
    if (/^[a-z]+:/i.test(href)) return null;
    let at = null;
    try { at = besideDoc(path, href); } catch { return null; }
    if (!known.has(at)) return null;
    if (READS.test(at)) return { href: `?build=${build.id}&doc=${encodeURIComponent(at)}`, onClick: (e) => { if (e.metaKey || e.ctrlKey) return; e.preventDefault(); onRead(at); } };
    if (PICTURE.test(at)) return { picture: pictureUrl(build.id, at), href: pictureUrl(build.id, at), onClick: (e) => { e.preventDefault(); setLarge({ src: pictureUrl(build.id, at), caption: at.split("/").pop() }); } };
    return { href: fileUrl(build.id, at), download: true };
  };
  return (
    <div className="bd-page bd-one" data-testid="reader">
      <header className="bd-head bd-trail"><button type="button" className="bd-link" onClick={onBack}>{build.title}</button><Icon name="chevron" size={12} /><h1>{name}</h1>
        <a className="wb-btn bd-reader-get" href={fileUrl(build.id, path)} download><Icon name="download" size={14} /> <span>Download</span></a></header>
      <div className="bd-reader" ref={page}>
        {heads.length > 2 && <nav className="bd-reader-list" aria-label="In this document"><strong>In this document</strong><ul>{heads.map((h) => <li key={h.n}>
          <button type="button" onClick={() => page.current?.querySelector(`[data-block="${h.n}"]`)?.scrollIntoView({ block: "start", behavior: "smooth" })}>{plainText(h.text)}</button></li>)}</ul></nav>}
        <article>{!ready ? <p className="bd-quiet" role="status">Opening…</p> : state.error ? <p className="bd-error" role="alert">{state.error}</p>
          : <Markdown text={state.text} links={links} top={1} />}</article>
      </div>
      {large && <Enlarged {...large} onClose={() => setLarge(null)} />}
    </div>
  );
}
