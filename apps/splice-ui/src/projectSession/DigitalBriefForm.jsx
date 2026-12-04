import { useState } from "react";

export default function DigitalBriefForm({ onSubmit, disabled, revision = false }) {
  const [brief, setBrief] = useState("");
  const [running, setRunning] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [conversation, setConversation] = useState([]);
  const [approaches, setApproaches] = useState([]);
  const [proposal, setProposal] = useState(false);

  async function submit(event) {
    event.preventDefault();
    if (!brief.trim() || running || disabled) return;
    setRunning(true);
    setMessage("");
    setError("");
    try {
      const user = brief.trim();
      const result = await onSubmit(user, conversation);
      if (result?.ok === false) throw new Error(result.job?.error?.message || "The study could not finish.");
      const plan = result?.interpretation;
      setProposal(plan?.status === "proposal");
      setMessage(plan?.explanation || "");
      setApproaches(plan?.approaches || []);
      if (["needs_detail", "proposal"].includes(plan?.status)) {
        setConversation([...conversation, { user, reply: plan.explanation,
          ...(plan.approaches?.length ? { approaches: plan.approaches } : {}) }]);
        setBrief("");
      } else if (result?.study) {
        setBrief("");
        setConversation([]);
      }
    } catch (cause) {
      setError(cause.message);
    } finally {
      setRunning(false);
    }
  }
  return <form onSubmit={submit} className="digital-brief">
    {proposal && <p role="status"><strong>Design proposal</strong> · CAD and simulation are pending.</p>}
    {conversation.length > 0 && <div aria-live="polite">{conversation.map((turn, index) =>
      <div key={index}><p><strong>You</strong> · {turn.user}</p><p>{turn.reply}</p>
        {turn.approaches?.length > 0 && <ul>{turn.approaches.map((item, i) => <li key={i}>{item}</li>)}</ul>}</div>)}</div>}
    <label> {conversation.length ? "Reply to the workshop" : revision ? "Describe your next change" : "Describe what you want to build"}
      <textarea rows={3} maxLength={4000} value={brief} disabled={disabled || running}
        placeholder={conversation.length ? "Add what you know…" : revision ? "Which parts should change or stay the same?" : "What are you trying to do, and what do you have on hand?"}
        onChange={(event) => setBrief(event.target.value)} />
    </label>
    <button type="submit" className="primary" disabled={disabled || running || !brief.trim() || conversation.length > 12}>
      {running ? "Working on your brief…" : conversation.length ? "Send reply" : revision ? "Apply described change" : "Build from description"}
    </button>
    {message && message !== conversation.at(-1)?.reply && <p role="status">{message}</p>}
    {message && message !== conversation.at(-1)?.reply && approaches.length > 0 &&
      <ul>{approaches.map((item, i) => <li key={i}>{item}</li>)}</ul>}
    {conversation.length > 0 && <button type="button" disabled={running} onClick={() => {
      setConversation([]); setMessage(""); setApproaches([]); setProposal(false); setBrief(""); setError("");
    }}>Start another brief</button>}
    {conversation.length > 12 && <p>Start another brief with the decisions you want to carry forward.</p>}
    {error && <p role="alert" className="digital-error">{error}</p>}
  </form>;
}
