import { useEffect, useMemo, useState } from "react";
import { askBenchAi, auditBenchJob, readDesign } from "./benchApi.js";
import { InTheWay } from "./ProjectPanels.jsx";
import { getWords } from "./buildsApi.js";
import { buildContextPrompt } from "./askPrompt.js";
import { Icon } from "./icons.jsx";
import { Markdown } from "./markdown.jsx";

/**
 * Ask an AI about the open project or example. It is answered by the owner's signed-in Gemini page, which costs nothing per
 * question; nothing on this page can reach an account that bills. Without one it writes a prompt for another assistant.
 * It never starts a design: that has one place, the start page.
 */
export function AskAi({ engine, aiStatus, tab, activeJob, activePreflight, project, build = null, selectedBoardName, seed }) {
  const [question, setQuestion] = useState("");
  const [action, setAction] = useState("ask");
  const [busy, setBusy] = useState(null); // "ask", "read" or "check"
  const [reply, setReply] = useState(null);
  const [copied, setCopied] = useState(false);
  const [checked, setChecked] = useState(null);
  const [words, setWords] = useState(null); // what the project's files say; the question goes with it
  useEffect(() => {
    setWords(null);
    if (!build || engine !== "connected") return undefined;
    const ctrl = new AbortController();
    getWords(build, ctrl.signal).then((w) => { if (!ctrl.signal.aborted) setWords(w); }).catch(() => { /* then the prompt has the names only, and says so */ });
    return () => ctrl.abort();
  }, [build, engine]);

  useEffect(() => {
    if (!seed) return;
    if (seed.action) setAction(seed.action);
    if (seed.question) setQuestion(seed.question);
    setReply(null);
  }, [seed]);

  const connected = engine === "connected";
  const answers = connected && aiStatus?.configured && aiStatus.ready !== false;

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

  const handoffPrompt = useMemo(() => buildContextPrompt({ tab, job: activeJob, preflight: activePreflight, project, boardName: selectedBoardName, words: words?.text,
    question: question.trim() || "What is still missing, unproven or risky here?" }), [question, tab, activeJob, activePreflight, project, selectedBoardName, words]);

  const run = async (what, call, put) => {
    setBusy(what);
    if (put === setReply) setReply(null);
    try { put(await call()); } catch (err) { setReply({ ok: false, message: err.message }); } finally { setBusy(null); }
  };
  const ask = (q = question, act = action) => q.trim() && run("ask", () => askBenchAi({ question: q.trim(), action: act, context: contextObj, build }), setReply);

  const applyPreset = (act, qText) => { setAction(act); setQuestion(qText); };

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
          {answers && <button type="button" className="wb-btn is-primary" disabled={Boolean(busy) || !question.trim()} onClick={() => ask()}>{busy === "ask" ? "Asking…" : "Ask"}</button>}
          <button type="button" className={`wb-btn${answers ? "" : " is-primary"}`} onClick={copyPrompt}>{copied ? "Copied" : "Copy as a prompt for another assistant"}</button>
        </div>
        <p className="bd-quiet">{!connected || !aiStatus?.configured ? "No AI page is signed in on this machine, so HS writes the prompt and you paste it where you like."
          : answers ? `${aiStatus.answers ?? "Gemini"} answers, ${aiStatus.cost_model}. It can take a few minutes.` : "Every Gemini account is used up for now. Copy the prompt and ask another assistant."}</p>

        {build && <p className="bd-quiet">{words ? `With your question goes what ${words.given.length} of its files say${words.cut.length ? `, ${words.cut.length} of them shortened` : ""}: ${words.given.slice(0, 6).map((p) => p.split("/").pop()).join(", ")}${words.given.length > 6 ? " and more" : ""}. ${words.left_out.length ? "Models, pictures and long lists stay here. " : ""}Where things lie on this computer is taken out.` : "Only the names of its files are known here so far, not what they say."}</p>}

        {reply && (
          <div className={`wb-ai-reply${reply.ok ? "" : " is-error"}`} role={reply.ok ? "status" : "alert"}>
            {reply.ok ? <><p className="bd-quiet">{reply.provider}</p><Markdown text={reply.answer} /></> : <p>{reply.message || reply.answer || "No answer came."}</p>}
          </div>
        )}

        {connected && activeJob?.name && <section className="wb-ask-more"><h2>Look at the design itself</h2>
          <div className="wb-ai-actions">
            <button type="button" className="wb-btn" disabled={Boolean(busy)} onClick={() => run("read", () => readDesign(activeJob.name), setReply)}>{busy === "read" ? "Reading…" : "Have a second reader read it"}</button>
            <button type="button" className="wb-btn" disabled={Boolean(busy)} onClick={() => run("check", () => auditBenchJob(activeJob.name), setChecked)}>{busy === "check" ? "Checking…" : "Check its files again"}</button>
          </div>
          <p className="bd-quiet">The reader is one on a plan you already pay for. It reads every file and can take 20 minutes; keep this page open.</p>
          {checked && (checked.ok ? <p role="status">Its board, model and circuit files are all there and check out.</p>
            : <div role="status"><p>{checked.problems?.length === 1 ? "1 thing is" : `${checked.problems?.length ?? 0} things are`} not as they should be.</p><InTheWay failures={checked.problems ?? []} open /></div>)}
        </section>}

        <details className="bd-fold" open={!answers || undefined}>
          <summary>The prompt, as written</summary>
          <pre className="wb-ai-prompt mono">{handoffPrompt}</pre>
        </details>

        <p className="bd-boundary">{aiStatus?.claim_boundary || "An AI's answer is a suggestion. It was not simulated, checked or built."}</p>
    </section>
  );
}
