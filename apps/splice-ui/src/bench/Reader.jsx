import { useEffect, useMemo, useRef, useState } from "react";
import { Enlarged } from "./Gallery.jsx";
import { Icon } from "./icons.jsx";
import { Markdown, parseMarkdown, plainText } from "./markdown.jsx";
import { projectLinks } from "./projectLinks.js";
import { reviewInWords } from "./reviewWords.js";

/** One of a project's documents, read in the app: its text at reading width, its pictures and tables in place, and what is in it. */
export function Reader({ title, store, files, path, name, onRead, onBack, bare = false }) {
  const [state, setState] = useState({ path: null, text: "", error: "" });
  const [large, setLarge] = useState(null);
  const page = useRef(null);
  useEffect(() => {
    const ctrl = new AbortController();
    store.read(path, ctrl.signal).then((text) => setState({ path, text: /(^|\/)reviews\//.test(path) ? reviewInWords(text) : text, error: "" })).catch((err) => { if (!ctrl.signal.aborted) setState({ path, text: "", error: err.message }); });
    return () => ctrl.abort();
  }, [store.key, path]); // eslint-disable-line react-hooks/exhaustive-deps
  const ready = state.path === path;
  const heads = useMemo(() => parseMarkdown(state.text).map((b, n) => ({ ...b, n })).filter((b) => b.type === "heading" && b.level === 2), [state.text]);
  const links = useMemo(() => projectLinks({ at: store, files, from: path, onRead, onPicture: (src, caption) => setLarge({ src, caption }) }), [store.key, files, path]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="bd-page bd-one" data-testid="reader">
{!bare && <header className="bd-head bd-trail"><button type="button" className="bd-link" onClick={onBack}>{title}</button><Icon name="chevron" size={12} /><h1>{name}</h1>
        <a className="wb-btn bd-reader-get" href={store.url(path)} download><Icon name="download" size={14} /> <span>Download</span></a></header>}
      <div className="bd-reader" ref={page}>
        {heads.length > 2 && <nav className="bd-reader-list" aria-label="In this document">{bare && <a className="bd-link" href={store.url(path)} download>Download</a>}<strong>In this document</strong><ul>{heads.map((h) => <li key={h.n}>
          <button type="button" onClick={() => page.current?.querySelector(`[data-block="${h.n}"]`)?.scrollIntoView({ block: "start", behavior: "smooth" })}>{plainText(h.text)}</button></li>)}</ul></nav>}
        <article>{!ready ? <p className="bd-quiet" role="status">Opening…</p> : state.error ? <p className="bd-error" role="alert">{state.error}</p>
          : <Markdown text={state.text} links={links} top={1} />}</article>
      </div>
      {large && <Enlarged {...large} onClose={() => setLarge(null)} />}
    </div>
  );
}
