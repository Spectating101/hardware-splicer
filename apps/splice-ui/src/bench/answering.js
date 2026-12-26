/** Whether HS answers. Every question a page asks tells it here, so no page says that work goes on after the engine is gone. */
import { useEffect, useSyncExternalStore } from "react";

const API_BASE = import.meta.env.VITE_API_BASE !== undefined
  ? import.meta.env.VITE_API_BASE
  : import.meta.env.DEV ? "/api" : "";
const LOOK_MS = 4000;
const PATIENCE_MS = 15000; // a busy engine answers late; one that says nothing for this long is told as not answering
export const SILENT = "HS is not answering. Its program on this computer has stopped or is busy. Try again in a moment.";

let since = null; // when it fell silent, or null
const told = new Set();
const set = (next) => { if ((since === null) !== (next === null)) { since = next; told.forEach((f) => f()); } };

export const answered = () => set(null);
export const silent = () => set(Date.now());

/** When HS stopped answering, as the time of a clock; null while it answers. */
export function useSilence() {
  const at = useSyncExternalStore((f) => { told.add(f); return () => told.delete(f); }, () => since);
  return at === null ? null : new Date(at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
}

/** Asks every few seconds whether HS is there. ``on``: once it has answered for the first time. */
export function useHeartbeat(on) {
  useEffect(() => {
    if (!on) return undefined;
    let timer; let left = false;
    const look = async () => {
      const stop = new AbortController(); const late = setTimeout(() => stop.abort(), PATIENCE_MS);
      let there = false;
      try { await fetch(`${API_BASE}/health`, { signal: stop.signal }); there = true; } catch { /* nobody there, or nothing said for too long */ } finally { clearTimeout(late); }
      if (left) return;
      (there ? answered : silent)();
      timer = setTimeout(look, LOOK_MS);
    };
    timer = setTimeout(look, LOOK_MS);
    return () => { left = true; clearTimeout(timer); answered(); };
  }, [on]);
}
