import { useEffect, useRef, useState } from "react";
import { getCad, saveCad } from "./buildsApi.js";

const pause = (ms) => new Promise((done) => { setTimeout(done, ms); });

/** SolidCraft on one of the build's own STEP models. Saving writes a new file beside the design, never over it. */
export default function CadEditor({ buildId, path, onSaved, onClose }) {
  const frame = useRef(null);
  const app = useRef(null);
  const [state, setState] = useState("loading");
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);
  const [small] = useState(() => window.matchMedia?.("(max-width: 700px)").matches ?? false);

  useEffect(() => {
    if (small) return undefined;
    const ctrl = new AbortController();
    app.current = null;
    setState("loading"); setMessage("");
    (async () => {
      const { document: text } = await getCad(buildId, path, ctrl.signal);
      let editor = null;
      for (let n = 0; n < 400 && !ctrl.signal.aborted; n += 1) {
        editor = frame.current?.contentWindow?.solidcraft;
        if (editor?.request) break;
        await pause(150);
      }
      if (ctrl.signal.aborted) return;
      if (!editor?.request) throw new Error("SolidCraft did not start. Run hs-tools install SolidCraft, then restart hs-serve.");
      await editor.request("document.import", { text, name: path.split("/").pop().replace(/\.[^.]+$/, "") });
      if (ctrl.signal.aborted) return;
      app.current = editor;
      setState("open");
    })().catch((err) => { if (!ctrl.signal.aborted) { setMessage(err.message); setState("error"); } });
    return () => { ctrl.abort(); app.current = null; };
  }, [buildId, path, small]);

  async function save() {
    if (!app.current || saving) return;
    setSaving(true); setMessage("");
    try {
      const { text } = await app.current.request("document.export");
      const saved = await saveCad(buildId, path, text);
      const f = saved.fit || {};
      setMessage(`Saved as ${saved.path.split("/").pop()}. ${f.ran
        ? `${f.parts} ${f.parts === 1 ? "part" : "parts"}, ${f.overlaps ? `${f.overlaps} overlapping` : "none overlapping"}.`
        : `Its fit was not checked: ${f.why || "unknown reason"}.`} HS's tests ran on the original, not on this edit.`);
      onSaved?.(saved.path);
    } catch (err) { setMessage(err.message); } finally { setSaving(false); }
  }

  if (small) return <div className="bd-tool-page"><p>SolidCraft needs a wide screen and a mouse. Open this project on a computer to change its shape.</p><button type="button" className="wb-btn" onClick={onClose}>Back to the 3D view</button></div>;
  return (
    <div className="bd-cad" data-testid="cad-editor">
      <div className="bd-cad-bar">
        <strong>SolidCraft</strong><span className="mono">{path.split("/").pop()}</span>
        {state === "loading" && <span className="bd-quiet" role="status">Opening. The first time takes about a minute.</span>}
        <span className="bd-grow" />
        <button type="button" className="wb-btn is-primary" onClick={save} disabled={state !== "open" || saving}>{saving ? "Saving…" : "Save as a new file"}</button>
        <button type="button" className="wb-btn" onClick={onClose}>Back to the 3D view</button>
      </div>
      {message && <p className="bd-cad-note" role={state === "error" ? "alert" : "status"}>{message}</p>}
      {state !== "error" && <iframe ref={frame} src="/solidcraft/?embed=editor" title="SolidCraft editor" />}
    </div>
  );
}
