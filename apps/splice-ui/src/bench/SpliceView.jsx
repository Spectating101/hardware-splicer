import { useEffect, useState } from "react";
import { Icon } from "./icons.jsx";

const KEY = "hs.splice.draft.v1";
const EMPTY = { inventory: "", goal: "", modules: "" };
function loadDraft() {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) || "null");
    return Object.fromEntries(Object.keys(EMPTY).map((key) => [key, typeof saved?.[key] === "string" ? saved[key] : ""]));
  } catch { return EMPTY; }
}
export function parseInventory(text) {
  return text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean).map((line) => {
    const [name, ...rest] = line.split("|").map((v) => v.trim());
    return { name, ...(rest.join("|").trim() ? { type: rest.join("|").trim() } : {}) };
  }).filter((row) => row.name);
}
function moduleIds(text) { return [...new Set(text.split(/[\n,]/).map((v) => v.trim()).filter(Boolean))]; }
const TOOL_STEPS = [
  ["hs_salvage_spec_check", "Check donor specifications", "Compare declared requirements against worst-case donor ranges and first tests."],
  ["hs_salvage_fit", "Check mechanical mating", "Test declared interfaces, insertion and clearance against pinned geometry."],
  ["hs_prompt_to_job", "Scope an engineering job", "Generate a job brief and acceptance suite; this is not a completed design."],
];

export function SpliceView({ engine, tools, onExecute, onOpenRun, onOpenTool, onAskAi, onCreateProject, onDesign }) {
  const [draft, setDraft] = useState(loadDraft);
  const [record, setRecord] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { try { localStorage.setItem(KEY, JSON.stringify(draft)); } catch { /* optional storage */ } }, [draft]);
  const set = (key, value) => { setDraft((d) => ({ ...d, [key]: value })); setRecord(null); };
  const parts = parseInventory(draft.inventory);
  const have = moduleIds(draft.modules);
  const live = engine === "connected";
  const available = (name) => live && Boolean(tools?.some((t) => t.name === name));
  const prompt = `Hardware objective: ${draft.goal.trim()}\nAvailable donor inventory (user-declared, not measured):\n${parts.map((p) => `- ${p.name}${p.type ? ` (${p.type})` : ""}`).join("\n") || "No donor inventory supplied"}\nExact module IDs (user-declared): ${have.join(", ") || "none"}\nPrefer justified salvage; verify actual donor identity, condition, interfaces and first tests. Keep unknown evidence HOLD; do not claim physical validation.`;
  async function execute(name, args) {
    setBusy(true); setRecord(null);
    try { setRecord(await onExecute(name, args)); }
    catch (err) { setRecord({ error: String(err?.message || err) }); }
    finally { setBusy(false); }
  }
  const env = record?.env;
  const result = env?.result;
  const [rawInventory, setRawInventory] = useState(false);
  const [partName,setPartName] = useState("");
  const [partType,setPartType] = useState("");
  function addPart() { if (!partName.trim()) return; set("inventory",[draft.inventory.trim(),`${partName.trim().replace(/[\r\n|]/g," ")}${partType.trim() ? ` | ${partType.trim().replace(/[\r\n|]/g," ")}` : ""}`].filter(Boolean).join("\n"));setPartName("");setPartType(""); }
  function removePart(index) {set("inventory",parts.filter((_,i)=>i!==index).map(p=>`${p.name}${p.type ? ` | ${p.type}` : ""}`).join("\n"));}
  const plan = env?.tool === "hs_plan_salvage";
  const candidates = !plan && result ? [...(Array.isArray(result.ready) ? result.ready.slice(0, 5) : []), ...(Array.isArray(result.one_part_away) ? result.one_part_away.slice(0, 5) : [])] : [];
  return <div className="wb-overview wb-splice" data-testid="splice-view">
    <header className="wb-ov-hero-copy"><span className="wb-eyebrow mono">Salvage-first engineering · local draft</span><h1>Start with the hardware you have</h1><p className="wb-ov-lead">Explore reuse opportunities, scope an objective, then check the parts and interfaces before engineering a build.</p></header>
    {!live && <p className="wb-note" role="status">{engine === "connecting" ? "Connecting to the engine…" : "Live engine required for checks. Your inventory and goal can still be edited locally."}</p>}
    <section className="wb-ov-scoper">
      <h2>01 · Inventory and objective</h2>
      <div className="wb-ov-scoper-grid">
        <div className="wb-ov-scoper-left"><div className="wb-home-section-head"><label>Available donor devices or parts</label><span className="mono wb-note">{parts.length} entries</span></div>
          <div className="wb-inventory-list" aria-label="Declared inventory">{parts.length ? parts.map((p,i)=><div className="wb-inventory-unit" key={i}><span className="wb-path-icon"><Icon name="tool" size={18}/></span><div><strong>{p.name}</strong><small>{p.type || "Type unknown"} · Declared</small></div><button type="button" className="wb-btn" disabled={busy} aria-label={`Remove ${p.name}`} onClick={()=>removePart(i)}>×</button></div>) : <div className="wb-inventory-empty"><Icon name="layers" size={24}/><p>No parts declared yet</p><small>Add an item or paste your inventory.</small></div>}</div>
          <div className="wb-inventory-add"><input aria-label="Donor name" value={partName} disabled={busy} onChange={e=>setPartName(e.target.value)} placeholder="e.g. Ender-3 printer"/><input aria-label="Donor type" value={partType} disabled={busy} onChange={e=>setPartType(e.target.value)} placeholder="Type (optional)"/><button type="button" className="wb-btn" disabled={busy || !partName.trim()} onClick={addPart}>Add part</button></div>
          <details open={rawInventory} onToggle={e=>setRawInventory(e.currentTarget.open)}><summary>Paste or edit inventory as text</summary><label htmlFor="splice-inventory" className="sr-only">Available donor devices or parts</label><textarea id="splice-inventory" className="wb-ai-input" rows={5} disabled={busy} value={draft.inventory} onChange={(e)=>set("inventory",e.target.value)} placeholder={"Old Android phone | phone\nRC toy car | rc_car"}/></details><p className="wb-note">Identity, specifications and condition are not verified.</p></div>
        <div className="wb-ov-scoper-left"><label htmlFor="splice-goal">What do you want to build?</label><textarea id="splice-goal" className="wb-ai-input" rows={5} disabled={busy} value={draft.goal} onChange={(e) => set("goal",e.target.value)} placeholder="A small remotely controlled inspection rover"/><p className="wb-note">Leave blank to explore possibilities from known module IDs below.</p></div>
      </div>
      <div className="wb-ai-actions">{onDesign && <button className="wb-btn is-primary" disabled={busy || !live || !draft.goal.trim()} onClick={() => onDesign({goal:draft.goal.trim(),have:parts.map(p=>({name:p.name,condition:p.type || ""}))})}>Design it from these</button>}<button className="wb-btn" disabled={busy || !parts.length || !draft.goal.trim() || !available("hs_plan_salvage")} onClick={() => execute("hs_plan_salvage", {goal:draft.goal.trim(),parts})}><Icon name="play" size={14}/> Plan salvage</button><button className="wb-btn" disabled={busy} onClick={() => {setDraft(EMPTY);setRecord(null);}}>Clear draft</button></div>
      <p className="wb-note">{available("hs_plan_salvage") ? "Planning uses the configured module-resolution engine. It is a feasibility proposal, not a build approval." : "Automated planning is not registered in this engine. You can continue with known module IDs or the AI brief below."}</p>
    </section>
    <section className="wb-ov-scoper"><h2>02 · Explore from known modules</h2><label htmlFor="splice-modules">Exact device-planner module IDs</label><textarea id="splice-modules" className="wb-ai-input mono" rows={3} disabled={busy} value={draft.modules} onChange={(e) => set("modules",e.target.value)} placeholder="esp32-devkitc-v4, adafruit-bh1750-stemma-qt"/><div className="wb-ai-actions"><button className="wb-btn is-primary" disabled={busy || !have.length || !available("hs_what_can_i_build")} onClick={() => execute("hs_what_can_i_build",{have})}>Find possible builds</button></div><p className="wb-note">Use known catalogue IDs only. Donor descriptions above are not automatically treated as identified modules.</p></section>
    {(busy || record) && <section className="wb-ov-scoper" aria-label="Latest splice result" aria-live="polite"><h2>Latest result</h2>{busy ? <p>Running on the local HS engine…</p> : record?.error ? <p className="wb-error-text">{record.error}</p> : env && <><p><strong>{env.ok === false || env.problems?.length ? "Issues / HOLD" : "Tool completed"}</strong> · {typeof env.summary === "string" ? env.summary : env.tool}</p>{plan && result && <p>Plan verdict: {typeof result.verdict === "string" ? result.verdict : JSON.stringify(result.verdict ?? "not reported")} · Candidate: {result.recommended_build_id ?? "not reported"}</p>}{!plan && result && <p>{Array.isArray(result.ready) ? result.ready.length : "—"} software candidates · {Array.isArray(result.one_part_away) ? result.one_part_away.length : "—"} one part away</p>}{candidates.length > 0 && <div className="wb-table-scroll"><table className="wb-table"><thead><tr><th>Controller</th><th>Parts</th><th>Missing</th></tr></thead><tbody>{candidates.map((row,i)=><tr key={i}><td>{row.controller}</td><td>{row.parts?.join(", ")}</td><td>{row.missing?.length ? row.missing.join(", ") : "None declared"}</td></tr>)}</tbody></table><p className="wb-note">Showing up to five candidates in each group; inspect the full result for all combinations.</p></div>}{env.problems?.length > 0 && <ul className="wb-problems">{env.problems.map((p,i)=><li key={i}>{typeof p === "string" ? p : JSON.stringify(p)}</li>)}</ul>}{env.claim_boundary && <p className="wb-note">{env.claim_boundary}</p>}</>}{record?.id && <div><button className="wb-btn" onClick={()=>onOpenRun(record.id)}>Inspect full result and evidence</button></div>}</section>}
    <section className="wb-ov-scoper"><h2>03 · Validate and scope</h2><p className="wb-note">These tools need explicit part specifications and mating dimensions. Opening a tool does not execute it or imply that a previous check passed.</p><div className="wb-splice-tools">{TOOL_STEPS.map(([name,title,desc])=><div className="wb-ov-card" key={name}><h3>{title}</h3><p>{desc}</p><button className="wb-btn" disabled={busy || !available(name) || (name === "hs_prompt_to_job" && !draft.goal.trim())} onClick={()=>onOpenTool(name,name === "hs_prompt_to_job" ? {prompt} : {})}>Open tool <Icon name="chevron" size={12}/></button></div>)}</div><div className="wb-ai-actions"><button className="wb-btn" disabled={busy || !draft.goal.trim()} onClick={()=>onAskAi({action:"scope_brief",question:prompt})}><Icon name="spark" size={14}/> Open brief in AI Co-Engineer</button></div></section>
    <section className="wb-ov-scoper"><h2>04 · Continue in a saved project</h2><p className="wb-note">Transfer the declared inventory and goal to the existing project intake. Review each unit's source and known facts before creating a project. Inspect tool results before leaving this view; no check is transferred as project evidence.</p><div className="wb-ai-actions"><button className="wb-btn is-primary" disabled={busy || !live || !parts.length || !onCreateProject} onClick={()=>onCreateProject({parts,goal:draft.goal.trim()})}>Review and create project <Icon name="chevron" size={14}/></button></div></section>
    <p className="wb-boundary">Digital screening only. Physical condition, safety, assembly and donor measurements require independent evidence. This draft is saved in this browser, not in a server project.</p>
  </div>;
}
