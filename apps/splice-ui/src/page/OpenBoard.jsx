import { useCallback, useEffect, useRef, useState } from "react";
import { BoardBody, BoardPage, Frame } from "./BoardPage.jsx";
import { addressOf, fetched, Plain, refused } from "./bring.js";
import { NotDrawn } from "./edge.js";
import { Invite } from "./Invite.jsx";
import { saveAsPage } from "./save.js";

const DRAWN = "Drawn from the board file. A plain block stands for a part whose shape is not at hand.";
const beside = (file) => new URL(file, window.location.href.replace(/[?#].*$/, "")).href;
const asked = () => new URLSearchParams(window.location.search).get("board");
const ownReader = () => new Worker(new URL("./reader.worker.js", import.meta.url), { type: "module" });

let tools = null;
/** What draws a board: three.js, the shapes that lie beside the page, and the 3D view that will want the same. Fetched while something else is waited for. */
const drawing = () => (tools ??= Promise.all([import("./plate.js"), import("./shapes.js"), import("../bench/ModelViewer3D.jsx").catch(() => null)]).then(([plate, { shapesAt }]) => ({ ...plate, shapes: shapesAt(beside("shapes/")) })));
/** The model of a board, drawn out of its geometry; null where its edge does not make one board. */
async function modelOf(geometry) {
  const { partsOf, plateOf, shapes } = await drawing();
  return plateOf(geometry, await partsOf(geometry, shapes)).catch((err) => { if (err instanceof NotDrawn) return null; throw err; });
}

/** The Python that reads boards. It is made when it is first wanted, and once more after it was stopped. */
function useReader(make) {
  const at = useRef(null); const jobs = useRef(new Map()); const ids = useRef(0); const [ready, setReady] = useState(false);
  const worker = useCallback(() => {
    if (at.current) return at.current;
    const w = make(); at.current = w;
    const end = (id, said) => { jobs.current.get(id)?.(said); jobs.current.delete(id); };
    w.onmessage = ({ data }) => (data.ready ? setReady(true) : end(data.id, data));
    w.onerror = () => { at.current = null; for (const id of [...jobs.current.keys()]) end(id, { failed: "The part of this page that reads boards did not load. Check the connection and try again." }); };
    return w;
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const warm = useCallback(() => { if (!at.current) worker().postMessage(null); }, [worker]);
  const read = useCallback((name, bytes) => new Promise((done) => { const id = ids.current += 1; jobs.current.set(id, done); worker().postMessage({ id, name, bytes }, [bytes]); }), [worker]);
  const stop = useCallback(() => { at.current?.terminate(); at.current = null; jobs.current.clear(); setReady(false); }, []);
  useEffect(() => stop, [stop]);
  return { ready, warm, read, stop };
}

function Save({ board, model }) {
  const [at, setAt] = useState("");
  const save = async () => { setAt("Saving…"); try { await saveAsPage({ ...board, says: DRAWN }, model, beside("board-page.html")); setAt(""); } catch (err) { console.warn(err); setAt("It could not be saved. Try again"); } };
  return <button type="button" className="wb-btn" disabled={at === "Saving…"} title="The board in 3D and all that is said of it, in one file that opens anywhere, also without a network" onClick={save}>{at || "Save as a page"}</button>;
}

/** Drop a board, see it explained. All of it happens in this browser: there is no server to send a board to. Until then a board of HS's own shows what one gets. */
export function OpenBoard({ reader = ownReader }) {
  const { ready, warm, read, stop } = useReader(reader);
  const [example, setExample] = useState(null); // {board, model}
  const [shown, setShown] = useState(null); // the same, of somebody's own board
  const [busy, setBusy] = useState(null); // {name, step, host}; step: fetch, read or draw
  const [failed, setFailed] = useState("");
  const [over, setOver] = useState(false);
  const [linked, setLinked] = useState(() => Boolean(asked())); // came by a link to a board: the example would only be in the way
  const job = useRef(null);

  useEffect(() => {
    if (linked || example) return undefined;
    let here = true; let later = 0; drawing().catch(() => { tools = null; });
    (async () => {
      const board = await (await fetch(beside("example.json"))).json(); const model = await modelOf(board.geometry);
      if (!here) return;
      setExample({ board, model });
      const saves = navigator.connection?.saveData || window.matchMedia?.("(pointer: coarse)")?.matches;
      if (!saves) later = setTimeout(warm, 2500); // the reader is 13 MB: it comes once the example stands, and to a phone only when it is wanted
    })().catch((err) => console.warn("No example:", err));
    return () => { here = false; clearTimeout(later); };
  }, [linked]); // eslint-disable-line react-hooks/exhaustive-deps

  /** One board at a time: ``get`` gives its bytes, and what comes of an earlier one is dropped. */
  const open = async (name, host, get, url = "") => {
    job.current?.abort(); const mine = new AbortController(); job.current = mine;
    const now = (step) => setBusy({ name, step, host });
    setFailed(""); now(host ? "fetch" : "read"); warm(); drawing().catch(() => { tools = null; });
    try {
      const bytes = await get(mine.signal); if (mine.signal.aborted) return;
      now("read");
      const said = await read(name, bytes); if (mine.signal.aborted) return;
      if (said.failed) throw new Plain(said.failed);
      now("draw");
      const model = await modelOf(said.board.geometry); if (mine.signal.aborted) { if (model) URL.revokeObjectURL(model); return; }
      const was = asked() ? addressOf(asked()).url ?? "" : "";
      if (url ? url !== was : was || !window.history.state?.own) window.history.pushState({ own: !url }, "", url ? `?board=${encodeURIComponent(url).replace(/%2F/g, "/").replace(/%3A/g, ":")}` : window.location.pathname);
      setShown({ board: { ...said.board, host }, model, at: Date.now() }); setBusy(null);
    } catch (err) { if (!mine.signal.aborted) { if (!(err instanceof Plain)) console.warn(err); setFailed(err instanceof Plain ? err.message : "This board could not be drawn."); setBusy(null); setLinked(false); } }
  };
  const file = (f) => {
    setOver(false); if (!f) return;
    const no = refused(f); if (no) { job.current?.abort(); setBusy(null); setLinked(false); setFailed(no); return; }
    open(f.name, null, () => f.arrayBuffer());
  };
  const link = (text) => {
    const at = addressOf(text); if (at.failed) { setFailed(at.failed); setLinked(false); return; }
    open(at.name, at.host, (signal) => fetched(at, signal), at.url);
  };
  const back = () => { job.current?.abort(); setBusy(null); setShown(null); setLinked(false); setFailed(""); };
  const halt = () => { if (busy?.step === "read") stop(); back(); }; // Python in the middle of a board hears nothing: it is made anew

  const acts = useRef({}); acts.current = { file, link, back };
  useEffect(() => {
    if (asked()) acts.current.link(asked());
    const moved = () => { acts.current.back(); if (asked()) { setLinked(true); acts.current.link(asked()); } };
    const holds = (e) => [...(e.dataTransfer?.types ?? [])].includes("Files");
    const on = { popstate: moved, dragover: (e) => { if (holds(e)) { e.preventDefault(); setOver(true); } }, dragleave: (e) => { if (!e.relatedTarget) setOver(false); },
      drop: (e) => { if (!holds(e)) return; e.preventDefault(); const all = [...e.dataTransfer.files]; acts.current.file(all.find((f) => /\.kicad_pcb$/i.test(f.name)) ?? all[0]); } };
    for (const [k, f] of Object.entries(on)) window.addEventListener(k, f);
    return () => { for (const [k, f] of Object.entries(on)) window.removeEventListener(k, f); };
  }, []);
  useEffect(() => { document.title = shown ? `${shown.board.title}: what does this board do?` : "What does this board do?"; }, [shown]);
  useEffect(() => () => { if (shown?.model) URL.revokeObjectURL(shown.model); }, [shown]);

  const says = !busy ? "" : busy.step === "fetch" ? `Fetching ${busy.name} from ${busy.host}…` : busy.step === "draw" ? `Drawing ${busy.name}…` : ready ? `Reading ${busy.name}…` : `Getting ready to read ${busy.name}: 13 MB, only the first time…`;
  if (shown) return <><BoardPage key={shown.at} board={shown.board} model={shown.model} says={DRAWN} credits={beside("CREDITS.txt")}
    acts={<>{busy ? <span role="status" className="pg-busy">{says}</span> : failed && <span role="alert" className="pg-busy">{failed}</span>}{shown.model && <Save board={shown.board} model={shown.model} />}<button type="button" className="wb-btn is-primary" onClick={() => { window.history.pushState(null, "", window.location.pathname); halt(); }}>Open another</button></>} />
    {over && <p className="op-over">Drop it to open it</p>}</>;
  if (linked) return <div className="hs-bench op-wait"><p role="status">{says || "Opening the board…"}</p><progress aria-label="Working" /><button type="button" className="wb-btn" onClick={() => { window.history.replaceState(null, "", window.location.pathname); halt(); }}>Stop</button></div>;
  return <Frame plain><header className="op-head"><h1>What does this board do?</h1><p>See a KiCad board in 3D, follow its power, and read what every part is there for.</p></header>
    <Invite onFile={file} onLink={link} onNear={warm} onStop={halt} busy={says} failed={failed} over={over} />
    {example ? <BoardBody board={example.board} model={example.model} says={DRAWN} named credits={beside("CREDITS.txt")} /> : <><main className="pg-look" /><aside className="pg-side" /></>}</Frame>;
}
