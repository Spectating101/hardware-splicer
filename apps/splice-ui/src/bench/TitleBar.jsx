import { useEffect, useRef, useState } from "react";
import "./shell.css";
import { PickFile } from "./Dropped.jsx";
import { Icon } from "./icons.jsx";

/** Two ways to begin, for two kinds of question. */
function NewMenu({ live, onNew, onMend }) {
  const [open, setOpen] = useState(false);
  const all = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    all.current?.querySelector('[role="menuitem"]')?.focus();
    const out = (e) => { if (!all.current?.contains(e.target)) setOpen(false); }; const key = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("pointerdown", out); document.addEventListener("keydown", key);
    return () => { document.removeEventListener("pointerdown", out); document.removeEventListener("keydown", key); };
  }, [open]);
  const pick = (go) => () => { setOpen(false); go(); };
  return <div className="ide-new" ref={all}><button type="button" className="ide-new-open" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}><Icon name="plus" size={14} />New<Icon name="down" size={12} /></button>
    {open && <div role="menu" aria-label="New" onKeyDown={(e) => { if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); const items = [...e.currentTarget.children]; items[(items.indexOf(document.activeElement) + 1) % items.length].focus(); } }}>
      <button type="button" role="menuitem" onClick={pick(onNew)}><Icon name="cube" /><span><strong>Build something</strong>from what you have, broken or not</span></button>
      <button type="button" role="menuitem" disabled={!live} onClick={pick(onMend)}><Icon name="mend" /><span><strong>Mend or understand something</strong>with photographs and a few words</span></button></div>}</div>;
}

/** The top of the workbench: which project, which stage of it, and the way to anything else. */
export function TitleBar({ slot, note, live, onHome, onNew, onMend, onTake, onJump }) {
  const mac = /Mac|iPhone|iPad/.test(navigator.platform ?? "");
  return <header className="ide-title">
    <button type="button" className="hs-bar-mark" aria-label="Hardware Splicer, back to the last project" onClick={onHome}><span aria-hidden="true">HS</span></button>
    <div className="ide-title-slot" ref={slot} />
    {note && <span className="hs-bar-note" role="status">{note}</span>}
    <button type="button" className="ide-find" onClick={onJump}><Icon name="search" size={14} /><span>Go to</span><kbd>{mac ? "⌘" : "Ctrl"} K</kbd></button>
    {onTake && <PickFile onTake={onTake} className="ide-find ide-open"><Icon name="file" size={14} /><span>Open a file</span></PickFile>}
    <NewMenu live={live} onNew={onNew} onMend={onMend} />
  </header>;
}
