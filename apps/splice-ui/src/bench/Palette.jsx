import { useEffect, useMemo, useRef, useState } from "react";
import { Icon } from "./icons.jsx";

/** How well ``said`` stands in ``name``: at its start, at the start of a word, anywhere; every word of it has to be there. 0 where one is not. */
export function fits(name, said) {
  const text = name.toLowerCase(); let sum = 0;
  for (const w of said.toLowerCase().split(/\s+/).filter(Boolean)) {
    const at = text.indexOf(w); if (at < 0) return 0;
    sum += at === 0 ? 3 : /[^a-z0-9]/.test(text[at - 1]) ? 2 : 1;
  }
  return sum;
}

/** Everything one can go to, by typing a few letters of it. ``things``: [{key, name, kind, icon, says, go}] */
export function Palette({ things, onClose }) {
  const [said, setSaid] = useState("");
  const [at, setAt] = useState(0);
  const box = useRef(null); const list = useRef(null);
  useEffect(() => { const el = box.current; el?.showModal?.(); return () => el?.close?.(); }, []);
  const rows = useMemo(() => (said.trim() ? things.map((t) => [fits(`${t.name} ${t.kind}`, said), t]).filter(([n]) => n).sort((a, b) => b[0] - a[0]).map(([, t]) => t) : things).slice(0, 40), [things, said]);
  useEffect(() => { setAt(0); }, [said]);
  useEffect(() => { list.current?.children[at]?.scrollIntoView?.({ block: "nearest" }); }, [at]);
  const go = (t) => { onClose(); t?.go(); };
  const keys = (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); setAt((n) => Math.min(rows.length - 1, Math.max(0, n + (e.key === "ArrowDown" ? 1 : -1)))); }
    else if (e.key === "Enter") { e.preventDefault(); go(rows[at]); }
  };
  return <dialog ref={box} className="ide-jump" aria-label="Go to" onClose={onClose} onClick={(e) => { if (e.target === box.current) onClose(); }}>
    <label><Icon name="search" size={16} /><input autoFocus value={said} aria-label="Go to" placeholder="A project, a part, a page, a device or a tool" role="combobox" aria-expanded="true" aria-controls="ide-jump-list" aria-activedescendant={rows[at] ? `ide-jump-${at}` : undefined} onChange={(e) => setSaid(e.target.value)} onKeyDown={keys} /></label>
    <ul id="ide-jump-list" role="listbox" ref={list}>{rows.map((t, i) => <li key={t.key} id={`ide-jump-${i}`} role="option" aria-selected={i === at} onPointerMove={() => setAt(i)} onClick={() => go(t)}><Icon name={t.icon ?? "chevron"} size={14} /><span>{t.name}</span><small>{t.kind}</small></li>)}</ul>
    {!rows.length && <p>Nothing here is called that.</p>}
  </dialog>;
}
