import { useEffect, useMemo, useRef, useState } from "react";
import { pictureUrl } from "./buildsApi.js";
import { Enlarged } from "./Gallery.jsx";
import { Icon } from "./icons.jsx";
import { Markdown, named } from "./markdown.jsx";

const KEY = "hs.guide.v1.";

/** Which steps a person has done, kept on this device under the project's own name, so a new version of it goes on from there. */
export function readDone(name) {
  try { const v = JSON.parse(window.localStorage.getItem(KEY + name) || "[]"); return Array.isArray(v) ? v.filter((t) => typeof t === "string") : []; } catch { return []; }
}

/** The one step to be at: the first that is not done. */
export const nextStep = (steps, done) => { const n = steps.findIndex((s) => !done.includes(s.title)); return n < 0 ? steps.length : n; };

/**
 * Building instructions a person follows at the bench: one step open at a time, with its picture and how to know it is right.
 * It remembers what is done. ``ask`` ({step}) opens one from outside, ``links`` makes a text's own references work. ``onShow`` puts the open step's picture in the large view, where there is one.
 */
export function Guide({ name, id, steps, links: linksWith, ask, onShow, onAt, end }) {
  const [done, setDone] = useState(() => readDone(name));
  const [at, setAt] = useState(() => nextStep(steps, readDone(name)));
  const [large, setLarge] = useState(null);
  const list = useRef(null);
  const moved = useRef(false);
  const left = steps.filter((s) => !done.includes(s.title)).length;
  useEffect(() => { try { window.localStorage.setItem(KEY + name, JSON.stringify(done)); } catch { /* it then only lasts as long as the page */ } }, [name, done]);
  useEffect(() => {
    onAt?.(at);
    if (steps[at]?.picture) onShow?.(steps[at].picture);
    if (moved.current) list.current?.children[Math.min(at, steps.length - 1)]?.scrollIntoView?.({ block: "start", behavior: "smooth" });
  }, [at]); // eslint-disable-line react-hooks/exhaustive-deps
  const open = (n) => { moved.current = true; setAt(n); };
  useEffect(() => { if (ask) open(ask.step); }, [ask]);
  const links = useMemo(() => linksWith?.({ onStep: open, onPicture: (src, caption) => setLarge({ src, caption }) }), [linksWith]);
  const finish = (s) => { const now = [...new Set([...done, s.title])]; setDone(now); open(nextStep(steps, now)); };
  return (
    <div className="bd-guide">
      <div className="bd-guide-head"><p role="status">{left === 0 ? `All ${steps.length} steps done` : left === steps.length ? `${steps.length} steps` : `${steps.length - left} of ${steps.length} steps done`}</p>
        {left < steps.length && <button type="button" className="bd-link" onClick={() => { setDone([]); open(0); }}>Start again</button>}
        <span className="bd-guide-bar" aria-hidden="true">{steps.map((s, i) => <i key={i} data-is={done.includes(s.title) ? "done" : i === at ? "now" : undefined} />)}</span></div>
      <ol ref={list}>{steps.map((s, i) => {
        const did = done.includes(s.title);
        const here = i === at;
        return <li key={i} data-is={did ? "done" : here ? "now" : undefined} data-open={here || undefined}>
          <button type="button" className="bd-guide-step" aria-expanded={here} onClick={() => open(here ? -1 : i)}>
            <span className="bd-guide-n">{did ? <Icon name="tick" size={14} /> : s.label === undefined ? i + 1 : s.label ?? "·"}</span><strong>{s.title}</strong>{did && <span className="sr-only">Done</span>}</button>
          {here && <div className="bd-guide-body">
            {s.picture && <button type="button" className="bd-guide-look" aria-label="Enlarge the picture of this step" onClick={() => setLarge({ src: pictureUrl(id, s.picture), caption: s.title })}><img src={pictureUrl(id, s.picture)} alt="" /></button>}
            {s.text && <Markdown text={s.text} links={links} />}
            {s.check && <div className="bd-guide-check"><strong>It is right when</strong><p>{named(s.check, links)}</p></div>}
            <div className="bd-guide-go">{did ? <button type="button" className="wb-btn" onClick={() => setDone(done.filter((t) => t !== s.title))}>Not done after all</button>
              : <button type="button" className="wb-btn is-primary" onClick={() => finish(s)}>{left === 1 ? "Done" : "Done, next step"}</button>}</div>
          </div>}
        </li>; })}</ol>
      {left === 0 && end}
      {large && <Enlarged {...large} onClose={() => setLarge(null)} />}
    </div>
  );
}
