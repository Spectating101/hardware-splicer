import { useEffect, useRef, useState } from "react";
import { BoardPage } from "./BoardPage.jsx";
import { partsOf, plateOf } from "./plate.js";
import { shapesAt } from "./shapes.js";

/** Drop a board, see it explained. All of it happens in this browser: there is no server to send a board to. */
export function OpenBoard({ reader = () => new Worker(new URL("./reader.worker.js", import.meta.url), { type: "module" }) }) {
  const [shown, setShown] = useState(null);
  const [busy, setBusy] = useState("");
  const [failed, setFailed] = useState("");
  const [over, setOver] = useState(false);
  const works = useRef(null); const shapeOf = useRef(null);
  useEffect(() => {
    const w = reader(); works.current = w; shapeOf.current = shapesAt(new URL("shapes/", window.location.href).href);
    w.onmessage = async ({ data }) => {
      if (data.ready) return;
      setBusy("");
      if (data.failed) { setFailed(data.failed); return; }
      try { const parts = await partsOf(data.board.geometry, shapeOf.current); setShown({ board: data.board, model: await plateOf(data.board.geometry, parts) }); } catch (err) { setFailed(err.message); }
    };
    w.postMessage(null); // the reader gets ready while somebody looks for their file
    return () => w.terminate();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const take = async (file) => {
    setOver(false); if (!file) return;
    if (!/\.kicad_pcb$/i.test(file.name)) { setFailed("That is not a KiCad board. Its name ends in .kicad_pcb."); return; }
    setFailed(""); setBusy(file.name);
    works.current.postMessage({ name: file.name, text: await file.text() });
  };
  if (shown) return <BoardPage board={shown.board} model={shown.model} says="Drawn from the board file. A plain block stands for a part whose shape is not at hand." onBack={() => { URL.revokeObjectURL(shown.model); setShown(null); }} />;
  return <main className="hs-bench op" data-over={over || undefined} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); take(e.dataTransfer.files[0]); }}>
    <h1>What does this board do?</h1>
    <p className="op-says">Drop a KiCad board here. You get it in 3D, how its power runs, and what every part is there for.</p>
    <label className="wb-btn is-primary op-pick">Choose a .kicad_pcb file<input type="file" accept=".kicad_pcb" onChange={(e) => { take(e.target.files[0]); e.target.value = ""; }} /></label>
    <p className="op-stays">The file stays on your computer. Nothing is sent anywhere.</p>
    {busy && <p role="status" className="op-busy">Reading {busy}…</p>}
    {failed && <p role="alert" className="op-failed">{failed}</p>}
  </main>;
}
