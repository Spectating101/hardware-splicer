import { useEffect, useMemo, useRef, useState } from "react";
import { CircuitCheck, canCheck } from "./CircuitCheck.jsx";
import { PreflightDiagram } from "./PreflightDiagram.jsx";
import { notACircuit, PREFLIGHT_SAMPLES, runBrowserPreflight } from "./preflightEngine.js";

const CLI = "hs-preflight board.kicad_sch --pcb board.kicad_pcb --model-read --settle";

/**
 * Wiring mistakes a person can find before ordering parts, checked in the browser: nothing is sent anywhere.
 * Reads KiCad .net and .kicad_sch, HS design.json, SPICE .cir and PLC .st. ``files`` are the open project's own circuits
 * ([{ name, path, read }]), and the first of them opens at once.
 */
export function PreflightView({ files = [], onReportChange }) {
  const [open, setOpen] = useState(null); // { name, text, path? }
  const [error, setError] = useState("");
  const [dragging, setDragging] = useState(false);
  const [copied, setCopied] = useState(false);
  const [selectedFindingIdx, setSelectedFindingIdx] = useState(null);
  const fileRef = useRef(null);
  const found = useRef(null);
  const asked = useRef(0);
  const { name: sourceName = "", text = "" } = open ?? {};

  const openOwn = (file, quiet = false) => {
    const turn = (asked.current += 1);
    setError("");
    file.read().then((body) => { if (turn === asked.current) setOpen({ name: file.name, path: file.path, text: body, quiet }); })
      .catch((err) => { if (turn === asked.current) { setOpen(null); setError(`${file.name} could not be opened: ${err.message}`); } });
  };
  useEffect(() => { if (files[0]) openOwn(files[0], true); return () => { asked.current += 1; }; }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const report = useMemo(() => (open ? runBrowserPreflight(text, sourceName) : null), [open, text, sourceName]);

  useEffect(() => {
    setSelectedFindingIdx(null);
    onReportChange?.({ sourceName, report });
  }, [sourceName, report, onReportChange]);

  // a drawing may be split over several sheets: the one no other sheet names is the top one
  const loadFiles = (list) => {
    const given = [...(list ?? [])];
    if (!given.length) return;
    const turn = (asked.current += 1);
    Promise.all(given.map((f) => f.text().then((body) => ({ name: f.name, text: body })))).then((read) => {
      if (turn !== asked.current) return;
      const why = read.map((f) => notACircuit(f.name, f.text)).find(Boolean);
      if (why) { setOpen(null); setError(why); return; }
      const top = read.find((f) => !read.some((o) => o !== f && o.text.includes(`"${f.name}"`))) ?? read[0];
      setError("");
      setOpen({ ...top, others: read.length > 1 ? Object.fromEntries(read.filter((f) => f !== top).map((f) => [f.name, f.text])) : undefined });
    }).catch((err) => { if (turn === asked.current) setError(`The file could not be opened: ${err.message}`); });
  };
  // in one column the result stands below the whole list of files, where nobody would look for it
  useEffect(() => {
    const el = found.current;
    if (open && !open.quiet && el && el.previousElementSibling.getBoundingClientRect().bottom <= el.getBoundingClientRect().top + 1) el.scrollIntoView?.({ block: "start", behavior: "smooth" });
  }, [open]);
  const loadSample = (sample) => { asked.current += 1; setError(""); setOpen({ name: sample.filename, text: sample.content }); };

  // a .kicad_sch names its parts but not what each wire joins, so finding nothing in one is not a pass
  const unread = report?.findings.some((f) => f.rule === "sch_netlist_hint");
  const full = canCheck(sourceName);
  const onDrop = (e) => {
    e.preventDefault();
    setDragging(false);
    loadFiles(e.dataTransfer?.files);
  };

  const copyCli = () => {
    navigator.clipboard?.writeText(CLI).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1600); }).catch(() => {});
  };
  const sample = (s) => <li key={s.id}><button type="button" className={`wb-pf-sample${sourceName === s.filename ? " is-selected" : ""}`} onClick={() => loadSample(s)}>
    <span className="wb-pf-sample-top"><strong>{s.title}</strong><span className="mono">{s.kind}</span></span><span className="wb-pf-sample-blurb">{s.blurb}</span></button></li>;

  return (
    <div className="wb-preflight" data-testid="preflight-view">
      <div className="wb-pf-grid">
        <section className="wb-pf-left" aria-label="Files to check">
          {files.length > 0 && <div className="wb-pf-group"><h2>This project's circuits</h2>
            <ul className="wb-pf-samples">{files.map((f) => <li key={f.path}><button type="button" className={`wb-pf-sample${open?.path === f.path ? " is-selected" : ""}`} aria-pressed={open?.path === f.path} onClick={() => openOwn(f)}>
              <strong>{f.name}</strong></button></li>)}</ul></div>}
          <div className={`wb-dropzone${dragging ? " is-dragging" : ""}`} onDragOver={(e) => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={onDrop}>
            <input ref={fileRef} type="file" multiple accept=".net,.kicad_sch,.json,.cir,.sp,.st,.txt" className="sr-only" aria-label="Choose a circuit file" onChange={(e) => loadFiles(e.target.files)} />
            <p className="wb-drop-title">{files.length ? "Or drop another file here" : "Drop a circuit file here"}</p>
            <p className="wb-note">KiCad <code>.kicad_sch</code> or <code>.net</code>, SPICE <code>.cir</code>, PLC <code>.st</code> or HS <code>design.json</code>. Give all sheets of a drawing at once. It stays on this computer.</p>
            <button type="button" className={`wb-btn${files.length ? "" : " is-primary"}`} onClick={() => fileRef.current?.click()}>Choose a file</button>
          </div>
          {files.length ? <details className="wb-pf-group"><summary>See it catch mistakes</summary><ul className="wb-pf-samples">{PREFLIGHT_SAMPLES.map(sample)}</ul></details>
            : <div className="wb-pf-group"><h2>Or see it catch mistakes</h2><ul className="wb-pf-samples">{PREFLIGHT_SAMPLES.map(sample)}</ul></div>}
          {open && <details className="wb-pf-group"><summary>Edit {sourceName}</summary>
            <textarea className="wb-pf-editor mono" value={text} onChange={(e) => setOpen({ name: sourceName, text: e.target.value, quiet: true })} rows={12} spellCheck={false} aria-label="Circuit file text" /></details>}
          <details className="wb-pf-group"><summary>The longer check, from a terminal</summary>
            <p className="wb-note">It also reads datasheets and compares the schematic with the board.</p>
            <div className="wb-pf-cli-row"><code className="mono">{CLI}</code><button type="button" className="wb-btn" onClick={copyCli}>{copied ? "Copied" : "Copy"}</button></div></details>
        </section>

        {!report ? <section className="wb-pf-right wb-pf-empty" aria-label="What it found">{error ? <p className="bd-error" role="alert">{error}</p>
          : files.length ? <p role="status">Opening {files[0].name}…</p> : <p>What it finds shows up here, drawn on the circuit.</p>}</section>
        : <section className="wb-pf-right" aria-label="What it found" ref={found}>
          <div className="wb-pf-summary">
            <div>
              <span className="wb-eyebrow mono">{report.summary.format_label}</span>
              <h2>{report.summary.board_name}</h2>
            </div>
            {!full && <div className="wb-pf-badges">
              <span className={`wb-status is-${!report.ok ? "problems" : unread ? "unknown" : "ok"}`}>
                {report.ok ? (unread ? "Wires not checked" : "Nothing found") : `${report.counts.error} error${report.counts.error === 1 ? "" : "s"} · ${report.counts.warning} warning${report.counts.warning === 1 ? "" : "s"}`}
              </span>
              <span className="wb-pill mono">
                {report.artifact?.kind === "plc"
                  ? `${report.summary.components} I/O · ${report.summary.nets} regs`
                  : `${report.summary.components} parts · ${report.summary.nets} nets`}
              </span>
            </div>}
          </div>

          {full && <CircuitCheck name={sourceName} text={text} others={open.others} quick={unread ? 0 : report.counts.error + report.counts.warning} />}
          {full && !unread && <h2>Quick check in the browser</h2>}
          {!(full && unread) && <><PreflightDiagram
            artifact={report.artifact}
            findings={report.findings}
            selectedIndex={selectedFindingIdx}
            onSelectFinding={(idx) => setSelectedFindingIdx((cur) => (cur === idx ? null : idx))}
          />

          {report.findings.length === 0 ? (
            <p className="wb-note">These rules found nothing wrong. They do not read datasheets or compare the schematic with the board; the longer check does.</p>
          ) : (
            <ol className="wb-pf-list">
              {report.findings.map((f, idx) => (
                <li
                  key={`${f.rule}-${idx}`}
                  className={`wb-pf-finding is-${f.severity}${selectedFindingIdx === idx ? " is-focused" : ""}`}
                >
                  <div className="wb-pf-finding-head">
                    <button
                      type="button"
                      className="wb-pf-pin"
                      aria-pressed={selectedFindingIdx === idx}
                      onClick={() => setSelectedFindingIdx((cur) => (cur === idx ? null : idx))}
                      title="Highlight this finding on the diagram above"
                    >
                      <span className={`wb-pf-sev is-${f.severity} mono`}>{f.severity}</span>
                      <span className="wb-pf-rule mono">{f.rule}</span>
                      <span className="wb-pf-subj mono">{f.subject}</span>
                    </button>
                  </div>
                  <h3>{f.title}</h3>
                  <p>{f.detail}</p>
                  <p className="wb-pf-fix"><strong>What to do:</strong> {f.fix}</p>
                  {f.learn && (
                    <p className="wb-pf-learn"><strong>Why this fails in hardware:</strong> {f.learn}</p>
                  )}
                </li>
              ))}
            </ol>
          )}

          <p className="wb-boundary">{report.claim_boundary}</p></>}
        </section>}
      </div>
    </div>
  );
}
