import { useEffect, useRef, useState } from "react";
import { begin, isPicture, openFile } from "./repairApi.js";

const BOARD = /\.(kicad_pcb|kicad_sch|net)$/i;
export const canDrop = (file) => isPicture(file) || BOARD.test(file.name);
const nameOf = (files) => { const f = files.find((x) => BOARD.test(x.name)); return f ? f.name.replace(BOARD, "").replace(/[_-]+/g, " ").trim() : ""; };

/** What somebody lets fall anywhere on HS, or picks with ``choose``, is opened at once: no form, no question. A board is explained, a photograph waits for what one wants of it.
 * Nothing leaves this machine by it. A place that takes files itself keeps them. ``onOpened(id, told, thing)`` goes there. ``live``: whether HS answers yet; until it does, what was let go waits.
 * ``off``: why nothing can be opened here at all. */
export function useDropped(live, onOpened, off = "") {
  const [over, setOver] = useState(false); const [doing, setDoing] = useState(""); const [failed, setFailed] = useState("");
  const opened = useRef(onOpened); opened.current = onOpened; const held = useRef(null);
  const take = async (all) => {
    const files = [...all].filter(canDrop);
    if (!files.length) { setFailed("HS opens KiCad boards and circuits, and photographs."); return; }
    if (off) { setFailed(off); return; }
    setFailed("");
    if (!live) { held.current = files; setDoing("HS is starting, then it opens"); return; }
    setDoing("Opens it");
    try {
      if (files.length === 1) { const got = await openFile(files[0], nameOf(files)); opened.current(got.id, [], got); }
      else { const got = await begin({ want: "understand", words: "", name: nameOf(files), kind: "", files }, setDoing); opened.current(got.id, got.failed); }
    } catch (err) { setFailed(err.message); } finally { setDoing(""); }
  };
  const taker = useRef(take); taker.current = take;
  useEffect(() => { const files = held.current; if (live && files) { held.current = null; taker.current(files); } else if (off && files) { held.current = null; setDoing(""); setFailed(off); } }, [live, off]);
  useEffect(() => {
    let depth = 0; const files = (e) => [...(e.dataTransfer?.types ?? [])].includes("Files");
    const on = {
      dragenter: (e) => { if (files(e)) { depth += 1; setOver(true); } },
      dragleave: (e) => { if (files(e) && --depth <= 0) { depth = 0; setOver(false); } },
      dragover: (e) => { if (files(e)) e.preventDefault(); },
      drop: (e) => { depth = 0; setOver(false); if (!files(e) || e.defaultPrevented) return; e.preventDefault(); taker.current(e.dataTransfer.files); },
    };
    for (const [k, f] of Object.entries(on)) window.addEventListener(k, f);
    return () => { for (const [k, f] of Object.entries(on)) window.removeEventListener(k, f); };
  }, []);
  const shown = over || doing || failed;
  return { take, veil: shown && <div className="dr-veil" data-over={over || undefined} role={failed ? "alert" : "status"}><p>{over ? "Let go to open it" : doing ? `${doing}…` : failed}</p>{failed && !over && <button type="button" className="wb-btn" onClick={() => setFailed("")}>Close</button>}</div> };
}

/** The same by hand. */
export const PickFile = ({ onTake, children, className = "wb-btn" }) => <label className={`${className} rp-file`}>{children}<input type="file" multiple accept="image/jpeg,image/png,image/webp,.kicad_pcb,.kicad_sch,.net" onChange={(e) => { onTake([...e.target.files]); e.target.value = ""; }} /></label>;
