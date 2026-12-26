/**
 * The workbench round every place of HS: a rail of what one can open, the list that belongs to it, the work, and one line that says how things stand.
 * A place puts its own title, list and state into the frame (``InTitle``, ``InSide``, ``InStatus``); on a narrow screen there is no frame and they stand
 * where they are written.
 */
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

export const Ide = createContext({ wide: false, title: null, side: null, status: null, jump: null });
export const useIde = () => useContext(Ide);

const WIDE = "(min-width: 1180px)";
/** Whether there is room for the workbench. Where nobody can say, there is not. */
export function useWide() {
  const [wide, setWide] = useState(() => window.matchMedia?.(WIDE)?.matches ?? false);
  useEffect(() => {
    const seen = window.matchMedia?.(WIDE);
    if (!seen?.addEventListener) return undefined;
    const look = () => setWide(seen.matches);
    seen.addEventListener("change", look);
    return () => seen.removeEventListener("change", look);
  }, []);
  return wide;
}

const into = (slot) => function Into({ children }) {
  const ide = useIde();
  if (!ide.wide) return children;
  return ide[slot] ? createPortal(children, ide[slot]) : null;
};
export const InTitle = into("title");
export const InSide = into("side");
export const InStatus = into("status");

const kept = (key) => { try { return JSON.parse(window.localStorage.getItem(key)); } catch { return null; } };
export function useKept(key, first) {
  const [value, setValue] = useState(() => kept(key) ?? first);
  const put = useCallback((next) => setValue((was) => { const now = typeof next === "function" ? next(was) : next; try { window.localStorage.setItem(key, JSON.stringify(now)); } catch { /* a private window forgets it */ } return now; }), [key]);
  return [value, put];
}

/** The edge between two parts of the workbench: drawn with the mouse or moved with the arrow keys. ``grow``: which way makes ``size`` larger (1 or -1). */
export function Edge({ label, size, onSize, min, max, grow = 1, across = false }) {
  const from = useRef(null);
  const to = (v) => onSize(Math.round(Math.min(max, Math.max(min, v))));
  const at = (e) => (across ? e.clientY : e.clientX);
  return <div className="ide-edge" data-across={across || undefined} role="separator" tabIndex={0} aria-label={label} aria-orientation={across ? "horizontal" : "vertical"} aria-valuenow={size} aria-valuemin={min} aria-valuemax={max}
    onPointerDown={(e) => { e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); from.current = [at(e), size]; }}
    onPointerMove={(e) => { if (from.current) to(from.current[1] + (at(e) - from.current[0]) * grow); }}
    onPointerUp={() => { from.current = null; }} onPointerCancel={() => { from.current = null; }}
    onKeyDown={(e) => { const way = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[e.key]; if (way) { e.preventDefault(); to(size + way * grow * 16); } }} />;
}

/** A row of tabs that arrow keys move through. ``tabs``: [[key, name, count, tone]] */
export function Tabs({ label, tabs, at, onPick, onClose, children }) {
  const keys = (e) => {
    const i = tabs.findIndex(([k]) => k === at); const next = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : -1;
    if (next < 0 || !tabs[next]) return;
    e.preventDefault(); onPick(tabs[next][0]); e.currentTarget.querySelectorAll('[role="tab"]')[next]?.focus();
  };
  return <div className="ide-tabs"><div role="tablist" aria-label={label} onKeyDown={keys}>{tabs.map(([key, name, count, tone]) => <span key={key} className="ide-tab" data-on={key === at || undefined}>
    <button type="button" role="tab" aria-selected={key === at} tabIndex={key === at || at == null ? 0 : -1} onClick={() => onPick(key)}>{name}{count != null && <small data-tone={tone}>{count}</small>}</button>
    {onClose?.[key] && <button type="button" className="ide-tab-close" aria-label={`Close ${name}`} onClick={onClose[key]}>×</button>}</span>)}</div>{children}</div>;
}

/** The heading of a place: in the title bar of the workbench, or over the place where there is none. */
export function PlaceHead({ children, className = "bd-head" }) {
  const { wide } = useIde();
  return wide ? <InTitle>{children}</InTitle> : <header className={className}>{children}</header>;
}
