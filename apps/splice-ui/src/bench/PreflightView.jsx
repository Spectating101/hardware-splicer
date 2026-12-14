import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { designBoardPreviewUrl, fetchDesignBoardFile, fetchDesignBoards } from "./benchApi.js";
import { PreflightDiagram } from "./PreflightDiagram.jsx";
import { PREFLIGHT_SAMPLES, runBrowserPreflight } from "./preflightEngine.js";
import { Markdown } from "./markdown.jsx";

const CLI_SNIPPETS = {
  learn: "hs-preflight my_board.kicad_sch",
  build: "uvx hs-preflight board.kicad_sch --model-read",
  audit: "hs-preflight board.kicad_sch --pcb board.kicad_pcb --model-read --settle",
};

/**
 * In-browser deterministic preflight checker (zero upload).
 * Accepts KiCad .net / .kicad_sch, HS design.json, SPICE .cir control netlists, and PLC .st Structured Text,
 * plus one-click built-in fault samples and the 5 generated Design-Loop boards.
 */
export function PreflightView({ mode = "audit", selectedBoardName = null, onSelectBoard, onAskAi, onReportChange }) {
  const [sourceName, setSourceName] = useState(PREFLIGHT_SAMPLES[0].filename);
  const [text, setText] = useState(PREFLIGHT_SAMPLES[0].content);
  const [dragging, setDragging] = useState(false);
  const [boards, setBoards] = useState([]);
  const [activeBoard, setActiveBoard] = useState(null);
  const [boardResultMd, setBoardResultMd] = useState("");
  const [copied, setCopied] = useState(false);
  const [selectedFindingIdx, setSelectedFindingIdx] = useState(null);
  const fileRef = useRef(null);

  useEffect(() => {
    const ctl = new AbortController();
    fetchDesignBoards(ctl.signal)
      .then((d) => setBoards(d?.boards ?? []))
      .catch(() => setBoards([]));
    return () => ctl.abort();
  }, []);

  const report = useMemo(() => runBrowserPreflight(text, sourceName), [text, sourceName]);

  useEffect(() => {
    setSelectedFindingIdx(null);
    onReportChange?.({ sourceName, report, boardName: activeBoard?.name ?? null });
  }, [sourceName, report, activeBoard?.name, onReportChange]);

  const loadFile = (file) => {
    if (!file) return;
    setActiveBoard(null);
    onSelectBoard?.(null);
    setBoardResultMd("");
    const reader = new FileReader();
    reader.onload = () => {
      setSourceName(file.name);
      setText(String(reader.result || ""));
    };
    reader.readAsText(file);
  };

  const loadSample = (sample) => {
    setActiveBoard(null);
    onSelectBoard?.(null);
    setBoardResultMd("");
    setSourceName(sample.filename);
    setText(sample.content);
  };

  const loadDesignBoard = useCallback(async (board) => {
    setActiveBoard(board);
    onSelectBoard?.(board.name);
    setBoardResultMd("");
    try {
      const [designText, resultMd] = await Promise.all([
        fetchDesignBoardFile(board.name, "design.json"),
        board.has_result ? fetchDesignBoardFile(board.name, "RESULT.md").catch(() => "") : Promise.resolve(""),
      ]);
      setSourceName(`${board.name}/design.json`);
      setText(designText);
      setBoardResultMd(resultMd);
    } catch (err) {
      setSourceName(`${board.name}/design.json`);
      setText("");
      setBoardResultMd(`Could not load ${board.name}: ${err.message}`);
    }
  }, [onSelectBoard]);

  useEffect(() => {
    if (!selectedBoardName || !boards.length) return;
    if (activeBoard?.name === selectedBoardName) return;
    const match = boards.find((b) => b.name === selectedBoardName);
    if (match) loadDesignBoard(match);
  }, [selectedBoardName, boards, activeBoard?.name, loadDesignBoard]);

  const onDrop = (e) => {
    e.preventDefault();
    setDragging(false);
    const f = e.dataTransfer?.files?.[0];
    if (f) loadFile(f);
  };

  const cliCmd = CLI_SNIPPETS[mode] ?? CLI_SNIPPETS.audit;
  const copyCli = () => {
    navigator.clipboard?.writeText(cliCmd).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    }).catch(() => {});
  };

  return (
    <div className="wb-preflight" data-testid="preflight-view">
      <header className="wb-pf-head">
        <div>
          <span className="wb-eyebrow mono">Local in-browser checker · zero upload</span>
          <h2>Preflight check</h2>
          <p className="wb-job-intro">
            {mode === "learn"
              ? "Load a broken circuit or drop your own KiCad / SPICE file to see which electrical or sandbox rule catches it and why."
              : mode === "build"
                ? "Drop a KiCad .net / .kicad_sch, HS design.json, or SPICE .cir file for instant deterministic checks before ordering parts."
                : "Deterministic browser check mirroring HS's net-topology, USB-C Rd, I2C pull-up, pour-bounds, SPICE sandbox, and PLC Structured Text rules. Files stay inside this tab."}
          </p>
        </div>
        <div className="wb-pf-cli">
          <span className="wb-eyebrow">Full local CLI (datasheet + PCB cross-check)</span>
          <div className="wb-pf-cli-row">
            <code className="mono">{cliCmd}</code>
            <button type="button" className="wb-btn" onClick={copyCli}>{copied ? "Copied" : "Copy"}</button>
          </div>
        </div>
      </header>

      <div className="wb-pf-grid">
        <section className="wb-pf-left" aria-label="Input and samples">
          <div
            className={`wb-dropzone${dragging ? " is-dragging" : ""}`}
            onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
          >
            <input
              ref={fileRef}
              type="file"
              accept=".net,.kicad_sch,.json,.cir,.sp,.st,.txt"
              className="sr-only"
              aria-label="Choose KiCad, design.json, SPICE, or PLC Structured Text file"
              onChange={(e) => loadFile(e.target.files?.[0])}
            />
            <p className="wb-drop-title">Drop a <code>.net</code>, <code>.kicad_sch</code>, <code>design.json</code>, <code>.cir</code>, or <code>.st</code> file here</p>
            <p className="wb-note">Parsed locally in JavaScript. Nothing is uploaded to any server.</p>
            <button type="button" className="wb-btn is-primary" onClick={() => fileRef.current?.click()}>Choose local file</button>
          </div>

          <div className="wb-pf-group">
            <h3>Built-in fault samples</h3>
            <ul className="wb-pf-samples">
              {PREFLIGHT_SAMPLES.map((s) => (
                <li key={s.id}>
                  <button
                    type="button"
                    className={`wb-pf-sample${!activeBoard && sourceName === s.filename ? " is-selected" : ""}`}
                    onClick={() => loadSample(s)}
                  >
                    <span className="wb-pf-sample-top">
                      <strong>{s.title}</strong>
                      <span className="mono">{s.kind}</span>
                    </span>
                    <span className="wb-pf-sample-blurb">{s.blurb}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>

          {boards.length > 0 && (
            <div className="wb-pf-group">
              <h3>Design-loop boards <span className="wb-count mono">{boards.length}</span></h3>
              <p className="wb-note">Boards synthesized by HS from public READMEs and checked in KiCad. Click any board to inspect its design JSON here.</p>
              <ul className="wb-pf-samples">
                {boards.map((b) => (
                  <li key={b.name}>
                    <button
                      type="button"
                      className={`wb-pf-sample${activeBoard?.name === b.name ? " is-selected" : ""}`}
                      onClick={() => loadDesignBoard(b)}
                    >
                      <span className="wb-pf-sample-top">
                        <strong>{b.name}</strong>
                        <span className="mono">{b.parts_count} parts · {b.nets_count} nets</span>
                      </span>
                      <span className="wb-pf-sample-blurb">{b.title}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <details className="wb-job-section is-fold">
            <summary><h3>Edit input text <span className="wb-count mono">{sourceName}</span></h3></summary>
            <textarea
              className="wb-pf-editor mono"
              value={text}
              onChange={(e) => { setActiveBoard(null); onSelectBoard?.(null); setText(e.target.value); }}
              rows={12}
              spellCheck={false}
              aria-label="Preflight input source"
            />
          </details>
        </section>

        <section className="wb-pf-right" aria-label="Preflight findings">
          <div className="wb-pf-summary">
            <div>
              <span className="wb-eyebrow mono">{report.summary.format_label}</span>
              <h3>{report.summary.board_name}</h3>
            </div>
            <div className="wb-pf-badges">
              <span className={`wb-status is-${report.ok ? "ok" : "problems"}`}>
                {report.ok ? "0 rule issues" : `${report.counts.error} error${report.counts.error === 1 ? "" : "s"} · ${report.counts.warning} warning${report.counts.warning === 1 ? "" : "s"}`}
              </span>
              <span className="wb-pill mono">
                {report.artifact?.kind === "plc"
                  ? `${report.summary.components} I/O · ${report.summary.nets} regs`
                  : `${report.summary.components} parts · ${report.summary.nets} nets`}
              </span>
              {onAskAi && (
                <button
                  type="button"
                  className="wb-btn is-primary"
                  onClick={() => onAskAi({
                    action: "diagnose_findings",
                    question: report.findings.length
                      ? `Explain and propose concrete fixes for the ${report.findings.length} preflight findings in ${sourceName}.`
                      : `Review ${sourceName} for what deterministic preflight checks do not cover yet (datasheets, strapping, thermal, BOM).`,
                  })}
                >
                  {report.findings.length ? "Ask AI to fix" : "Ask AI to review"}
                </button>
              )}
            </div>
          </div>

          <PreflightDiagram
            artifact={report.artifact}
            findings={report.findings}
            selectedIndex={selectedFindingIdx}
            onSelectFinding={(idx) => setSelectedFindingIdx((cur) => (cur === idx ? null : idx))}
          />

          {activeBoard?.has_preview && (
            <div className="wb-pf-preview">
              <img src={designBoardPreviewUrl(activeBoard.name)} alt={`${activeBoard.name} routed PCB preview`} />
            </div>
          )}

          {report.findings.length === 0 ? (
            <p className="wb-note">No deterministic rule issues found in this file. Run <code>hs-preflight --model-read</code> locally for datasheet and schematic-vs-PCB checks.</p>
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
                  <h4>{f.title}</h4>
                  <p>{f.detail}</p>
                  <p className="wb-pf-fix"><strong>Action:</strong> {f.fix}</p>
                  {(mode === "learn" || mode === "build") && f.learn && (
                    <p className="wb-pf-learn"><strong>Why this fails in hardware:</strong> {f.learn}</p>
                  )}
                </li>
              ))}
            </ol>
          )}

          {boardResultMd && (
            <details className="wb-job-section is-fold">
              <summary><h3>Recorded design-loop comparison ({activeBoard?.name}/RESULT.md)</h3></summary>
              <Markdown text={boardResultMd} />
            </details>
          )}

          <p className="wb-boundary">{report.claim_boundary}</p>
        </section>
      </div>
    </div>
  );
}
