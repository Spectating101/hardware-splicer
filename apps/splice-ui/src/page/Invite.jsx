import { useState } from "react";
import { MOST } from "./bring.js";

const touch = () => window.matchMedia?.("(hover: none) and (pointer: coarse)")?.matches ?? false;

/** Where somebody brings their own board: a file, or a link to one. ``busy``: what is being done with it, or "". */
export function Invite({ onFile, onLink, onNear, onStop, busy, failed, over }) {
  const [link, setLink] = useState("");
  return <section className="iv" aria-label="Open your own board" onPointerEnter={onNear} onFocus={onNear}>
    <div className="iv-drop" data-over={over || undefined} data-busy={busy ? "" : undefined}>
      {busy ? <div className="iv-busy"><p role="status">{busy}</p><progress aria-label="Working" /><button type="button" className="wb-btn" onClick={onStop}>Stop</button></div>
        : <><h2><span className="iv-mouse">Drop your KiCad board here</span><span className="iv-touch">Open your KiCad board</span></h2>
          <label className="wb-btn is-primary iv-pick">Choose a file<input type="file" accept={touch() ? undefined : ".kicad_pcb"} onChange={(e) => { onFile(e.target.files[0]); e.target.value = ""; }} /></label>
          {failed ? <p role="alert" className="iv-failed">{failed}</p> : <p>A .kicad_pcb of up to {MOST / 1e6} MB. It stays on this {touch() ? "device" : "computer"}: this page has no server to send it to.</p>}</>}
    </div>
    <form className="iv-link" onSubmit={(e) => { e.preventDefault(); if (link.trim()) onLink(link); }}>
      <label htmlFor="iv-link">Or open one by its link</label>
      <div><input id="iv-link" type="text" inputMode="url" autoComplete="off" spellCheck="false" placeholder="https://github.com/…/board.kicad_pcb" value={link} onChange={(e) => setLink(e.target.value)} disabled={Boolean(busy)} /><button type="submit" className="wb-btn" disabled={Boolean(busy)}>Open</button></div>
      <p>Your browser then fetches the file from that site.</p>
    </form>
  </section>;
}
