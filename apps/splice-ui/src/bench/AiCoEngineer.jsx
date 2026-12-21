import { useEffect, useMemo, useState } from "react";
import { agentRunBundleUrl, askBenchAi, auditBenchJob, forkAgentJob, listAgentRuns, judgeAgentDesign, launchAgentRun, pollAgentRun, scaffoldAgentJob } from "./benchApi.js";
import { buildContextPrompt, scopeHardwareBrief } from "./aiBriefEngine.js";
import { behaviourTestNote } from "./behaviourTestNote.js";
import { Icon } from "./icons.jsx";
import { Markdown } from "./markdown.jsx";

/**
 * AI Co-Engineer drawer:
 * - When connected to local hs-serve with a flat-rate CLI provider (Claude Code / agy), runs live /v1/bench/ai-assist.
 * - In static showcase mode (or when no CLI provider is reachable), runs the local brief scoper and produces
 *   grounded, copyable handoff prompts for Claude Code, Gemini, Codex, or MCP.
 */
export function AiCoEngineer({
  open,
  onClose,
  engine,
  aiStatus,
  tab,
  activeJob,
  activePreflight,
  selectedBoardName,
  seed,
}) {
  const [question, setQuestion] = useState("");
  const [action, setAction] = useState("ask");
  const [busy, setBusy] = useState(false);
  const [reply, setReply] = useState(null);
  const [copied, setCopied] = useState(false);
  const [gateAudit, setGateAudit] = useState(null);
  const [scaffold, setScaffold] = useState(null);
  const [secondReader, setSecondReader] = useState(true);
  const [agentRun, setAgentRun] = useState(null);
  const [agentErr, setAgentErr] = useState(null);
  const [recentRuns, setRecentRuns] = useState([]);
  const [historyError, setHistoryError] = useState(null);
  useEffect(() => {
    if (!open || engine !== "connected") return;
    const ctl = new AbortController();
    listAgentRuns(ctl.signal).then(b => {if(!ctl.signal.aborted){setRecentRuns(b.runs || []);setHistoryError(null);}}).catch(err=>{if(!ctl.signal.aborted)setHistoryError(err.message);});
    return () => ctl.abort();
  }, [open, engine, agentRun?.id, agentRun?.state]);
  const recoverRun = async (id) => {
    setAgentErr(null);
    try { setAgentRun(await pollAgentRun(id)); } catch(err) { setAgentErr(err.message); }
  };
  const forkCurrent = async () => {
    if (!activeJob?.name) return;
    setBusy(true); setAgentErr(null); setScaffold(null);
    try { setScaffold(await forkAgentJob(activeJob.name)); } catch(err) { setAgentErr(err.message); }
    finally { setBusy(false); }
  };

  useEffect(() => {
    if (!seed) return;
    if (seed.action) setAction(seed.action);
    if (seed.question) setQuestion(seed.question);
    setReply(null);
  }, [seed]);

  useEffect(() => {
    if (!agentRun || agentRun.state !== "running") return undefined;
    const runId=agentRun.id, ctl=new AbortController();
    let active=false;
    const id = setInterval(async () => {
      if(active)return;
      active=true;
      try {
        const next = await pollAgentRun(runId,ctl.signal);
        if(!ctl.signal.aborted){setAgentRun(old=>old?.id===runId?next:old);setAgentErr(null);}
      } catch (err) {
        if(!ctl.signal.aborted)setAgentErr(err.message);
      } finally {active=false;}
    }, 3000);
    return () => {ctl.abort();clearInterval(id);};
  }, [agentRun?.id,agentRun?.state]);

  const liveAvailable = engine === "connected" && Boolean(aiStatus?.configured);
  const engineConnected = engine === "connected";

  const contextObj = useMemo(() => {
    if (tab === "preflight" && activePreflight?.report) {
      return {
        tab,
        file: activePreflight.sourceName,
        summary: activePreflight.report.summary,
        findings: activePreflight.report.findings.slice(0, 10).map((f) => ({
          rule: f.rule, severity: f.severity, subject: f.subject, title: f.title, fix: f.fix,
        })),
      };
    }
    if (tab === "jobs" && activeJob) {
      return {
        tab,
        job: activeJob.name,
        title: activeJob.title,
        ok: activeJob.ok,
        rounds: activeJob.rounds,
        quote_ntd: activeJob.quote_ntd,
        parts_ntd: activeJob.parts_ntd,
        controller: activeJob.controller?.part ?? null,
        tally: activeJob.tally,
      };
    }
    return { tab, selectedBoardName };
  }, [tab, activePreflight, activeJob, selectedBoardName]);

  const localBrief = useMemo(() => scopeHardwareBrief(question), [question]);
  const handoffPrompt = useMemo(() => (
    action === "scope_brief" && question.trim()
      ? localBrief.agentPrompt
      : buildContextPrompt({
        tab,
        job: activeJob,
        preflight: activePreflight,
        boardName: selectedBoardName,
        question: question.trim() || "Review the active artifact for missing checks, unverified prices, and physical risks.",
      })
  ), [action, question, localBrief.agentPrompt, tab, activeJob, activePreflight, selectedBoardName]);

  if (!open) return null;

  const runLive = async (overrideQuestion, overrideAction) => {
    const q = (overrideQuestion ?? question).trim();
    const act = overrideAction ?? action;
    if (!q) return;
    setBusy(true);
    setReply(null);
    try {
      const res = await askBenchAi({ question: q, action: act, context: contextObj });
      setReply(res);
    } catch (err) {
      setReply({ ok: false, message: err.message });
    } finally {
      setBusy(false);
    }
  };

  const applyPreset = (act, qText) => {
    setAction(act);
    setQuestion(qText);
    if (liveAvailable) runLive(qText, act);
  };

  const runGateAudit = async () => {
    if (!activeJob?.name) return;
    setBusy(true);
    setAgentErr(null);
    try {
      const res = await auditBenchJob(activeJob.name);
      setGateAudit(res);
    } catch (err) {
      setAgentErr(err.message);
    } finally {
      setBusy(false);
    }
  };

  const runScaffold = async () => {
    const q = question.trim();
    if (!q) return;
    setBusy(true);
    setAgentErr(null);
    setAgentRun(null);
    try {
      const res = await scaffoldAgentJob({ prompt: q, second_reader: secondReader });
      setScaffold(res);
    } catch (err) {
      setAgentErr(err.message);
    } finally {
      setBusy(false);
    }
  };

  const startLiveAgent = async () => {
    if (!scaffold?.job_dir) return;
    setBusy(true);
    setAgentErr(null);
    try {
      const started = await launchAgentRun({ job_dir: scaffold.job_dir });
      setAgentRun(started);
    } catch (err) {
      setAgentErr(err.message);
    } finally {
      setBusy(false);
    }
  };

  const runAdversarialJudge = async (opts) => {
    setBusy(true);
    setAgentErr(null);
    setReply(null);
    try {
      const res = await judgeAgentDesign(opts);
      setReply(res);
    } catch (err) {
      setAgentErr(err.message);
    } finally {
      setBusy(false);
    }
  };

  const copyPrompt = () => {
    navigator.clipboard?.writeText(handoffPrompt).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    }).catch(() => {});
  };

  return (
    <aside className="wb-inspector wb-ai-drawer" aria-label="AI Co-Engineer" data-testid="ai-coengineer">
      <div className="wb-region-head">
        <span className="wb-ai-head-title"><Icon name="spark" size={14} /> AI Co-Engineer</span>
        <button type="button" className="wb-insp-close" aria-label="Close AI Co-Engineer" onClick={onClose}>×</button>
      </div>
      <div className="wb-insp-body">
        <div className="wb-ai-status">
          <span className={`wb-status is-${liveAvailable ? "ok" : "unknown"}`}>
            {liveAvailable ? "Live CLI + HS Tools" : engine === "static" ? "Browser scoper + handoff" : "Local engine offline"}
          </span>
          <span className="mono wb-ai-cost">
            {aiStatus?.cost_model || "flat-rate CLI / zero-upload scoper"}
          </span>
        </div>

        <div className="wb-ai-chips" role="group" aria-label="Quick AI actions">
          <button type="button" className="wb-chip is-link" onClick={() => applyPreset(
            "scope_brief",
            question.trim() || "Design a compact 5 V 1 A battery-backed RP2040 sensor node with USB-C charging, 4 hours runtime, 35 C thermal margin, and 3D-printed case under US$35.",
          )}>
            Scope a brief
          </button>
          <button type="button" className="wb-chip is-link" onClick={() => applyPreset(
            "diagnose_findings",
            activePreflight?.report?.findings?.length
              ? `Explain the ${activePreflight.report.findings.length} preflight findings in ${activePreflight.sourceName} and give exact fixes.`
              : "List the top schematic and PCB pitfalls deterministic rules do not catch yet.",
          )}>
            Diagnose findings
          </button>
          <button type="button" className="wb-chip is-link" onClick={() => applyPreset(
            "review_job",
            activeJob
              ? `Audit ${activeJob.title}: which real-world hardware risks, distributor price risks, or salvage opportunities remain open?`
              : "Audit the active design for salvage-first savings and unverified assumptions.",
          )}>
            Audit safety &amp; BOM
          </button>
          {engineConnected && activeJob?.name && (
            <>
              <button type="button" className="wb-chip is-link" disabled={busy} onClick={runGateAudit}>
                Run HS Gate
              </button>
              <button
                type="button"
                className="wb-chip is-link"
                disabled={busy}
                onClick={() => runAdversarialJudge({ job: activeJob.name })}
              >
                Claude Judge Audit
              </button>
            </>
          )}
        </div>

        <label className="wb-ai-label">
          <span>Ask or paste a hardware goal</span>
          <textarea
            className="wb-ai-input"
            rows={4}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Describe a device to scaffold & verify, or ask about the active job / preflight findings…"
          />
        </label>

        {engineConnected && (
          <label className="wb-note" style={{ display: "flex", alignItems: "center", gap: 6, marginTop: 6 }}>
            <input
              type="checkbox"
              checked={secondReader}
              onChange={(e) => setSecondReader(e.target.checked)}
            />
            <span>Have a model read the request too, so HS can test what the machine must do</span>
          </label>
        )}

        <div className="wb-ai-actions">
          {engineConnected && (
            <button type="button" className="wb-btn is-primary" disabled={busy || agentRun?.state === "running" || !question.trim()} onClick={runScaffold}>
              {busy ? "Working…" : "Build Job & Suite"}
            </button>
          )}
          {liveAvailable && (
            <button type="button" className="wb-btn" disabled={busy || !question.trim()} onClick={() => runLive()}>
              {busy ? "Asking…" : "Ask live AI"}
            </button>
          )}
          <button type="button" className={`wb-btn${engineConnected ? "" : " is-primary"}`} onClick={copyPrompt}>
            {copied ? "Copied prompt" : "Copy agent prompt"}
          </button>
        </div>

        {engineConnected && activeJob?.name && <div className="wb-ai-actions">
          <button type="button" className="wb-btn" disabled={busy || agentRun?.state === "running"} onClick={forkCurrent}>Prepare independent trial from brief</button>
          <p className="wb-note">Copies the brief and suite only. Recorded design stays unchanged.</p>
        </div>}
        {historyError && <p role="status" className="wb-note">Run history unavailable: {historyError}</p>}
        {recentRuns.length > 0 && <label className="wb-ai-label"><span>Recover server run</span><select value={agentRun?.id || ""} onChange={e=>{if(e.target.value) recoverRun(e.target.value);}}><option value="">Choose run</option>{recentRuns.map(r=><option key={r.id} value={r.id}>{r.id} · {r.state} · {r.job_dir.split("/").at(-1)}</option>)}</select><small>Saved on this engine. Interrupted runs retain progress but cannot resume automatically.</small></label>}
        {agentErr && (
          <div className="wb-ai-reply is-error"><p>{agentErr}</p></div>
        )}

        {gateAudit && (
          <div className={`wb-ai-reply${gateAudit.ok ? "" : " is-error"}`}>
            <div className="wb-ai-reply-meta mono">
              HS buildability_gate · {gateAudit.ok ? "PASS" : `FAIL (${gateAudit.problems?.length || 0})`}
            </div>
            <p className="wb-note">
              PCBs: {gateAudit.pcbs?.length || 0} · BOM coverage: {gateAudit.bom_coverage?.ok ? "pass" : "FAIL"} ·
              CAD assemblies: {gateAudit.cad?.assemblies?.length || 0} ({gateAudit.cad?.ok ? "0 overlap / 0 loose" : "issues"}) ·
              SPICE: {(gateAudit.spice?.decks || []).map((d) => d.fidelity).join(", ") || "none"}
            </p>
            {(gateAudit.problems || []).length > 0 && (
              <ul className="wb-ai-checklist">
                {gateAudit.problems.slice(0, 6).map((p) => <li key={p}>{p}</li>)}
              </ul>
            )}
          </div>
        )}

        {scaffold && (
          <div className={`wb-ai-reply${scaffold.ok ? "" : " is-error"}`}>
            <div className="wb-ai-reply-meta mono">
              {scaffold.source_job ? `Independent trial · ${scaffold.source_job}` : `Prompt-to-Job · ${scaffold.slug} · mutants ${scaffold.mutation_check?.caught}/${scaffold.mutation_check?.total} caught`}
            </div>
            <p className="wb-note">
              Domains: <strong>{(scaffold.domains || []).join(", ")}</strong><br />
              Folder: <code className="mono">{scaffold.job_dir}</code>
            </p>
            {!scaffold.source_job && <p className="wb-note">{behaviourTestNote(scaffold)}</p>}
            {scaffold.source_job && <p className="wb-note">{scaffold.claim_boundary} The agent loop is not the original independent salvage-judge run; its result is a candidate, not a release verdict.</p>}
            {liveAvailable && scaffold.ok && (
              <div className="wb-ai-actions" style={{ marginTop: 8 }}>
                <button
                  type="button"
                  className="wb-btn is-primary"
                  disabled={busy || agentRun?.state === "running" || agentRun?.job_dir === scaffold.job_dir}
                  onClick={startLiveAgent}
                >
                  {agentRun?.state === "running"
                    ? `Running agent (${agentRun.seconds ?? 0}s, ${agentRun.turns?.length ?? 0} turns)…`
                    : agentRun?.job_dir === scaffold.job_dir ? "Prepare a fresh trial to run again" : "Launch Live Agent Build"}
                </button>
              </div>
            )}
          </div>
        )}

        {agentRun && (
          <div className={`wb-ai-reply${["error","interrupted"].includes(agentRun.state) || (agentRun.state === "done" && !agentRun.result?.ok) ? " is-error" : ""}`}>
            <div className="wb-ai-reply-meta mono">
              Agent Run {agentRun.id} · {agentRun.state} · {agentRun.seconds ?? 0}s · {agentRun.model}
            </div>
            {agentRun.error && <p>{agentRun.error}</p>}
            {agentRun.state === "interrupted" && <p className="wb-note">No final engineering verdict. Prepare a fresh isolated trial to run again.</p>}
            {agentRun.result?.summary && <p><strong>{agentRun.result.summary}</strong></p>}
            {agentRun.state === "done" && (
              <>
                <p className="wb-note">Acceptance: {agentRun.result?.ok ? "pass" : "not passing"} · Buildability gate: {agentRun.buildability_gate ? agentRun.buildability_gate.ok ? "pass" : "FAIL" : "not recorded"}. Candidate only; physical and independent salvage review not established.</p>
                {engineConnected && (
                  <div className="wb-ai-actions" style={{ marginTop: 6 }}>
                    <a className="wb-btn" href={agentRunBundleUrl(agentRun.id)} download={`hs-run-${agentRun.id}.zip`}>
                      Download build bundle (.zip)
                    </a>
                  </div>
                )}
              </>
            )}
            {agentRun.buildability_gate?.problems?.length > 0 && <ul className="wb-ai-checklist">{agentRun.buildability_gate.problems.map((p,i)=><li key={i}>{p}</li>)}</ul>}
            {(agentRun.turns || []).length > 0 && (
              <ul className="wb-ai-checklist">
                {agentRun.turns.map((t, idx) => (
                  <li key={idx}>
                    Turn {t.turn} ({t.kind}): {t.requests ? JSON.stringify(t.requests) : (t.ok ? "PASS" : `${t.failures ?? "?"} failures`)}
                    {t.grouped?.length > 0 && <ul>{t.grouped.map((g,i)=><li key={i}>{g}</li>)}</ul>}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {reply && (
          <div className={`wb-ai-reply${reply.ok ? "" : " is-error"}`}>
            {reply.ok ? (
              <>
                <div className="wb-ai-reply-meta mono">
                  {reply.provider}{reply.model ? ` · ${reply.model}` : ""}{reply.cached ? " · cached" : ""}
                </div>
                <Markdown text={reply.answer} />
              </>
            ) : (
              <p>{reply.message || "AI provider did not return an answer."}</p>
            )}
          </div>
        )}

        {question.trim() && (
          <div className="wb-ai-scoped">
            <h3>Deterministic HS gate preview</h3>
            <p className="wb-note">Detected domains: <strong>{localBrief.domains.join(", ")}</strong></p>
            <ul className="wb-ai-checklist">
              {localBrief.checks.slice(0, 5).map((c) => <li key={c}>{c}</li>)}
            </ul>
          </div>
        )}

        <details className="wb-job-section is-fold" open={!liveAvailable}>
          <summary><h3>Agent handoff prompt (Claude / Gemini / Codex)</h3></summary>
          <pre className="wb-ai-prompt mono">{handoffPrompt}</pre>
        </details>

        <p className="wb-boundary">
          {aiStatus?.claim_boundary || "AI replies are candidate engineering guidance only — never a substitute for simulation, rules, or physical bench proof."}
        </p>
      </div>
    </aside>
  );
}
