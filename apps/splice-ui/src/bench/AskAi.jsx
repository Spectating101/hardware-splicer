import { useEffect, useMemo, useState } from "react";
import { agentRunBundleUrl, askBenchAi, auditBenchJob, forkAgentJob, listAgentRuns, judgeAgentDesign, launchAgentRun, pollAgentRun } from "./benchApi.js";
import { buildContextPrompt } from "./askPrompt.js";
import { Icon } from "./icons.jsx";
import { Markdown } from "./markdown.jsx";

/**
 * Ask an AI about the open project or example. With a flat-rate CLI account on this machine it answers here; without one it
 * writes a prompt to paste into another assistant. It never starts a new project: that has one place, the start page.
 */
export function AskAi({ engine, aiStatus, tab, activeJob, activePreflight, project, selectedBoardName, seed }) {
  const [question, setQuestion] = useState("");
  const [action, setAction] = useState("ask");
  const [busy, setBusy] = useState(false);
  const [reply, setReply] = useState(null);
  const [copied, setCopied] = useState(false);
  const [gateAudit, setGateAudit] = useState(null);
  const [scaffold, setScaffold] = useState(null);
  const [agentRun, setAgentRun] = useState(null);
  const [agentErr, setAgentErr] = useState(null);
  const [recentRuns, setRecentRuns] = useState([]);
  const [historyError, setHistoryError] = useState(null);
  useEffect(() => {
    if (engine !== "connected") return undefined;
    const ctl = new AbortController();
    listAgentRuns(ctl.signal).then(b => {if(!ctl.signal.aborted){setRecentRuns(b.runs || []);setHistoryError(null);}}).catch(err=>{if(!ctl.signal.aborted)setHistoryError(err.message);});
    return () => ctl.abort();
  }, [engine, agentRun?.id, agentRun?.state]);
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
    if (project) return { tab, ...project };
    return { tab, selectedBoardName };
  }, [tab, activePreflight, activeJob, project, selectedBoardName]);

  const handoffPrompt = useMemo(() => buildContextPrompt({ tab, job: activeJob, preflight: activePreflight, project, boardName: selectedBoardName,
    question: question.trim() || "What is still missing, unproven or risky here?" }), [question, tab, activeJob, activePreflight, project, selectedBoardName]);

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
    <section className="wb-ask" aria-label="Ask an AI" data-testid="ask-ai">
        <div className="wb-ai-chips" role="group" aria-label="Questions to start from">
          <button type="button" className="wb-chip is-link" onClick={() => applyPreset("ask", "What is still missing or unproven in this design, and what should I check first?")}>What is still missing?</button>
          <button type="button" className="wb-chip is-link" onClick={() => applyPreset("review_job", "What could hurt someone or break when this is built and powered for the first time?")}>What could go wrong?</button>
          <button type="button" className="wb-chip is-link" onClick={() => applyPreset("review_job", "Which bought parts could come out of something people throw away, and what would I have to test?")}>What else could be reused?</button>
          {activePreflight?.report?.findings?.length > 0 && <button type="button" className="wb-chip is-link" onClick={() => applyPreset("diagnose_findings",
            `Explain the ${activePreflight.report.findings.length} findings in ${activePreflight.sourceName} and give exact fixes.`)}>Explain what the circuit check found</button>}
        </div>

        <label className="wb-ai-label">
          <span>Your question</span>
          <textarea className="wb-ai-input" rows={4} value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Why does it need a second power supply?" />
        </label>

        <div className="wb-ai-actions">
          {liveAvailable && <button type="button" className="wb-btn is-primary" disabled={busy || !question.trim()} onClick={() => runLive()}>{busy ? "Asking…" : "Ask"}</button>}
          <button type="button" className={`wb-btn${liveAvailable ? "" : " is-primary"}`} onClick={copyPrompt}>{copied ? "Copied" : "Copy as a prompt for another assistant"}</button>
        </div>
        {!liveAvailable && <p className="wb-note">No AI account is set up on this machine, so HS writes the prompt and you paste it where you like.</p>}
        {engineConnected && activeJob?.name && <div className="wb-ai-actions">
          <button type="button" className="wb-btn" disabled={busy} onClick={runGateAudit}>Check its files again</button>
          <button type="button" className="wb-btn" disabled={busy} title="Uses Claude API credit, at most US$0.35" onClick={() => runAdversarialJudge({ job: activeJob.name })}>Have Claude judge it (up to US$0.35)</button>
        </div>}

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
              Independent trial · {scaffold.source_job}
            </div>
            <p className="wb-note">
              Folder: <code className="mono">{scaffold.job_dir}</code>
            </p>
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

        <details className="wb-job-section is-fold" open={!liveAvailable}>
          <summary><h3>The prompt, as written</h3></summary>
          <pre className="wb-ai-prompt mono">{handoffPrompt}</pre>
        </details>

        <p className="wb-boundary">
          {aiStatus?.claim_boundary || "AI replies are candidate engineering guidance only — never a substitute for simulation, rules, or physical bench proof."}
        </p>
    </section>
  );
}
