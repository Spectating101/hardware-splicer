import {lazy,Suspense,useEffect,useRef,useState} from "react";
import {assessPartSubstitution,fetchPartSubstitution,listPartSubstitutions,proposePartSubstitution,searchSubstitutionModules,substitutionBundleUrl} from "./digitalStudyApi";

const SubstitutionMeshPreview = lazy(()=>import("./SubstitutionMeshPreview.jsx"));

// Import only explicit candidate/specification data, never the agent's verdict.
export function readSubstitutionHandoff(raw) {
  const input=JSON.parse(raw);
  const extract=row=>row?.result?.result?.handoff ?? row?.result?.handoff ?? row?.handoff ?? row;
  const candidates=(Array.isArray(input)?input:[input]).map(extract).filter(row=>row?.schema==="hardware_splicer.substitution_handoff.v1");
  if(candidates.length>1)throw new Error("More than one substitution handoff. Save the individual handoff to import it.");
  const handoff=candidates[0];
  if(handoff?.schema !== "hardware_splicer.substitution_handoff.v1") throw new Error("Expected a Hardware Splicer substitution handoff.");
  const spec=handoff.specification;
  if(!spec || !Array.isArray(spec.parts) || !Array.isArray(spec.connections) || typeof spec.replace_part_id!=="string" || !spec.candidate || typeof spec.candidate.part_id!=="string") throw new Error("Incomplete handoff specification.");
  return spec;
}

const dimensions = p => Array.isArray(p?.dimensions_mm) && p.dimensions_mm.length === 3 && p.dimensions_mm.every(n=>Number.isFinite(n)&&n>0) ? p.dimensions_mm : null;
function Footprints({replacement}) {
  const before=replacement?.original_profile, after=replacement?.candidate_profile;
  const a=dimensions(before), b=dimensions(after);
  const scale=140/Math.max(...(a||[1]),...(b||[1]));
  return <div className="sub-footprints">
    {[[before,a,"Original"],[after,b,"Candidate"]].map(([part,d,label])=><figure key={label}>
      <figcaption><strong>{label}</strong><span>{part?.name || "Unknown"}</span></figcaption>
      {d ? <svg role="img" aria-label={label+" nominal XY footprint"} viewBox="0 0 164 164"><rect x={(164-d[0]*scale)/2} y={(164-d[1]*scale)/2} width={d[0]*scale} height={d[1]*scale} fill={label==="Original"?"#8a9eb1":"#458e7e"} fillOpacity=".22" stroke={label==="Original"?"#718398":"#347565"} strokeWidth="1.5"/><path d="M82 8V156M8 82H156" stroke="currentColor" opacity=".18" strokeDasharray="3 4"/></svg> : <p className="muted">Dimensions unknown</p>}
      <small>{d?d.join(" × ")+" mm":"No footprint drawn"}</small>
    </figure>)}
    <p className="muted">Nominal XY envelopes at the same scale. Not detailed CAD, mounting clearance or physical fit.</p>
  </div>;
}
export default function SubstitutionStudy({projectId,revision,assembly,selectedId,prepareRequest,onPrepareHandled,ownedUnits=[],assessmentOnly=false,onReviewCreated}) {
  const retained=Array.isArray(assembly?.parts)&&assembly.parts.length>0;
  const [open,setOpen]=useState(false);
  const [target,setTarget]=useState("");
  const [source,setSource]=useState("");
  const [geometry,setGeometry]=useState(false);
  const [result,setResult]=useState(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [history,setHistory]=useState(null);
  const [binding,setBinding]=useState(null);
  const [review,setReview]=useState(null);
  const [query,setQuery]=useState("");
  const [modules,setModules]=useState([]);
  const [candidateName,setCandidateName]=useState("");
  const [candidateId,setCandidateId]=useState("");
  const [imported,setImported]=useState(null);
  const request=useRef(null);
  const importGeneration=useRef(0);
  const seenPrepare=useRef(null);
  const [pendingTarget,setPendingTarget]=useState(null);
  useEffect(()=>()=>request.current?.abort(),[]);
  const exactTarget=id=>Boolean(id && retained && assembly.parts.filter(p=>p.part_id===id).length===1);
  const uniqueParts=retained?assembly.parts.filter(p=>exactTarget(p.part_id)):[];
  const defaultTarget=id=>exactTarget(id)?id:uniqueParts[0]?.part_id||"";
  function begin(partId=selectedId){
    importGeneration.current++;
    setPendingTarget(null);
    setTarget(defaultTarget(partId));
    setSource("");setResult(null);setBinding(null);setReview(null);setError("");setCandidateName("");setCandidateId("");setImported(null);setOpen(true);
  }
  useEffect(()=>{
    if (!prepareRequest || seenPrepare.current===prepareRequest) return;
    seenPrepare.current=prepareRequest;
    if (exactTarget(prepareRequest.partId)) {
      if (open || busy) setPendingTarget(prepareRequest.partId);
      else begin(prepareRequest.partId);
    }
    onPrepareHandled?.(prepareRequest);
  },[prepareRequest,onPrepareHandled,open,busy,retained,assembly]);
  function useIdentity(id,name) {
    importGeneration.current++;

    setImported(null);
    setCandidateId(id);setCandidateName(name);
    setSource(JSON.stringify({part_id:id,name},null,2));setResult(null);setBinding(null);setReview(null);
  }
  async function operate(fn) {
    setBusy(true);setError("");
    const ctl=new AbortController();request.current=ctl;
    try {await fn(ctl.signal);}catch(e){if(!ctl.signal.aborted)setError(e.message);}
    finally{if(!ctl.signal.aborted)setBusy(false);}
  }
  function browse(){
    if(retained && !target)setTarget(defaultTarget(selectedId));
    setOpen(true);
    return operate(async signal=>{const body=await listPartSubstitutions(projectId,signal);if(!signal.aborted)setHistory(body.assessments||[]);});
  }
  function reopen(id){
    importGeneration.current++;
    return operate(async signal=>{
      const body=await fetchPartSubstitution(projectId,id,signal);
      if(signal.aborted)return;
      if(!body.assessment)throw new Error("Study not returned.");
      setResult(body.assessment);setBinding(body);setReview(null);
      setSource("");setImported(null);setOpen(true);
    });
  }
  function search(){
    return operate(async signal=>{const body=await searchSubstitutionModules(query,signal);if(!signal.aborted)setModules(body.modules||[]);});
  }
  function propose(){
    return operate(async signal=>{
      const body=await proposePartSubstitution(projectId,result.assessment_id,revision,signal);
      if(signal.aborted)return;
      if(!body.review?.review_id)throw new Error("Review not returned.");
      setReview(body.review);
      window.dispatchEvent(new Event("hardware-splicer:review-created"));
    });
  }
  async function importHandoff(file){
    if(!file)return;
    setError("");
    const generation=++importGeneration.current;
    try {
      if(file.size>2_000_000)throw new Error("Handoff exceeds 2 MB.");
      const raw=await file.text();
      if(generation!==importGeneration.current)return;
      const spec=readSubstitutionHandoff(raw);
      setImported(spec);setTarget(spec.replace_part_id);setSource(JSON.stringify(spec,null,2));
      setResult(null);setBinding(null);setReview(null);
    }catch(e){if(generation===importGeneration.current)setError(e.message);}
  }
  async function assess(){
    importGeneration.current++;
    setError("");setResult(null);setBinding(null);setReview(null);
    let spec;
    try {
      const supplied=JSON.parse(source);
      if (!supplied || typeof supplied!=="object" || Array.isArray(supplied)) throw new Error("Enter a JSON object.");
      spec=retained&&!imported?{parts:assembly.parts,connections:assembly.connections,enclosure:assembly.enclosure,scenarios:assembly.scenarios,replace_part_id:target,candidate:supplied}:supplied;
    } catch(e) {setError(e.message);return;}
    const ctl=new AbortController();request.current=ctl;setBusy(true);
    try { const response=await assessPartSubstitution(projectId,revision,spec,geometry,ctl.signal);
      if(!ctl.signal.aborted){if(!response.assessment) throw new Error("No assessment returned.");setResult(response.assessment);setBinding(response);}
    }catch(e){if(!ctl.signal.aborted)setError(e.message);}
    finally{if(!ctl.signal.aborted)setBusy(false);}
  }
  const report=result?.report;
  const canPropose=Boolean(!assessmentOnly && result?.assessment_id && result.source_revision===revision && binding?.current_for_project===true && binding?.evaluator_matches_current===true && ["passes_declared_checks","requires_adaptation"].includes(report?.status));
  return <section className="sub-study" aria-label="Substitution study">
    <div className="sub-study-head"><h3>Component substitution</h3>{!open&&<button type="button" className="secondary" disabled={busy} onClick={()=>begin()}>Prepare substitution</button>}<button type="button" className="ghost" disabled={busy} onClick={browse}>Saved studies</button></div>
    <p className="muted">Assess a declared replacement on saved revision {revision}. A study never changes the assembly or authorizes construction.</p>
    {pendingTarget && <p role="status">Selected assembly part: {pendingTarget}. Existing study is unchanged. <button type="button" className="secondary" disabled={busy||!exactTarget(pendingTarget)} onClick={()=>begin(pendingTarget)}>Start new study for selected part</button> <button type="button" className="ghost" onClick={()=>setPendingTarget(null)}>Keep current study</button></p>}
    {open&&<>
      {history!==null&&<div className="sub-history"><h4>Retained assessments</h4>{history.length?history.map(row=><button type="button" className="secondary" key={row.assessment_id} disabled={busy} onClick={()=>reopen(row.assessment_id)}>{row.candidate_name} · r{row.source_revision} · {row.current_for_project?"current":"historical"} · {row.status}</button>):<p>No saved assessments.</p>}</div>}
      <label>Import agent substitution handoff<input type="file" accept=".json,application/json" disabled={busy} onChange={e=>{const f=e.target.files?.[0];e.target.value="";importHandoff(f);}}/></label>
      {imported&&<p className="muted">Agent handoff imported as a complete declaration. Existing project baseline must match. Agent verdicts are not imported. <button type="button" className="ghost" disabled={busy} onClick={()=>{setImported(null);setSource("");setTarget(defaultTarget());setResult(null);setBinding(null);setReview(null);}}>Discard handoff</button></p>}
      {retained&&!imported?<label>Replace assembly part<select disabled={busy} value={target} onChange={e=>{setTarget(e.target.value);setResult(null);}}><option value="" disabled>Choose a unique assembly part</option>{uniqueParts.map(p=><option key={p.part_id} value={p.part_id}>{p.name} · {p.part_id}</option>)}</select></label>:!retained?<p className="muted">No retained part assembly. Import a complete explicit substitution specification; it is a provided declaration, not an inferred match to the project geometry.</p>:null}
      {retained&&!imported&&<details><summary>Choose a candidate identity</summary>
        <p className="muted">Identity only. No dimensions, electrical ratings, port mappings or condition are inferred. Enter a complete profile below for a compatibility assessment.</p>
        {ownedUnits.length>0&&<label>Owned donor<select value="" disabled={busy} onChange={e=>{const unit=ownedUnits.find(u=>u.unit_id===e.target.value);if(unit?.name)useIdentity(("owned:"+unit.unit_id).slice(0,128),unit.name);}}><option value="">Choose owned unit</option>{ownedUnits.filter(u=>u.unit_id&&u.name).map(u=><option key={u.unit_id} value={u.unit_id}>{u.name}</option>)}</select></label>}
        <label>Search module catalogue<input value={query} onChange={e=>setQuery(e.target.value)} disabled={busy}/></label>
        <button className="secondary" type="button" disabled={busy||!query.trim()} onClick={search}>Search modules</button>
        {modules.length>0&&<label>Module identity<select value="" disabled={busy} onChange={e=>{const m=modules.find(m=>m.id===e.target.value);if(m?.label)useIdentity(("catalogue:"+m.id).slice(0,128),m.label);}}><option value="">Choose module</option>{modules.map(m=><option key={m.id} value={m.id}>{m.label} · {m.id}</option>)}</select></label>}
        <label>Candidate identifier<input value={candidateId} onChange={e=>setCandidateId(e.target.value)} disabled={busy}/></label>
        <label>Candidate name<input value={candidateName} onChange={e=>setCandidateName(e.target.value)} disabled={busy}/></label>
        <button type="button" className="secondary" disabled={busy||!candidateId.trim()||!candidateName.trim()} onClick={()=>useIdentity(candidateId.trim(),candidateName.trim())}>Use identity only</button>
      </details>}
      <label>{retained&&!imported?"Candidate profile JSON":"Substitution specification JSON"}<textarea rows={6} spellCheck={false} value={source} disabled={busy} onChange={e=>{setSource(e.target.value);setResult(null);}} placeholder={retained?'{"part_id":"donor-1","name":"Unidentified donor"}':'{"parts":[...],"connections":[...],"replace_part_id":"...","candidate":{...}}'}/></label>
      <label className="sub-geometry"><input type="checkbox" checked={geometry} disabled={busy} onChange={e=>{setGeometry(e.target.checked);setResult(null);}}/> Generate nominal CAD artifacts if supported</label>
      <div className="sub-study-actions"><button className="primary" type="button" disabled={busy||!source.trim()||retained&&!target} onClick={assess}>{busy?"Assessing…":"Assess substitution"}</button><button type="button" className="ghost" disabled={busy} onClick={()=>setOpen(false)}>Close study</button></div>
      {error&&<p role="alert">{error}</p>}
      {report&&<div className="sub-result" aria-live="polite">
        <h4>Declared checks · {String(report.status||"unknown").replaceAll("_"," ")}</h4>
        <p className="muted">Source revision {result.source_revision} · {String(result.baseline_binding||"unknown").replaceAll("_"," ")} · Geometry: {result.geometry?.status||"unknown"}</p>
        <Footprints replacement={report.replacement}/>
        {result.assessment_id && result.geometry?.status === "generated" && <Suspense fallback={<p>Loading CAD inspector…</p>}><SubstitutionMeshPreview key={result.assessment_id} projectId={projectId} assessmentId={result.assessment_id} files={result.geometry.files}/></Suspense>}
        {report.checks?.length>0&&<details open><summary>Engineering checks ({report.checks.length})</summary><ul className="sub-checks">{report.checks.map((c,i)=><li key={c.check_id||i}><strong>{c.domain} · {c.status}</strong><span>{c.message}</span></li>)}</ul></details>}
        {report.required_adaptations?.length>0&&<div><h4>Required adaptations</h4><ul>{report.required_adaptations.map((a,i)=><li key={a.adaptation_id||i}>{a.message}</li>)}</ul></div>}
        <p className="muted">Physical validation and manufacturing approval remain unestablished. Native artifacts, when generated, represent nominal declarations only.</p>
        {binding?.current_for_project===false&&<p className="muted">Historical assessment. Reassess the current revision before proposing changes.</p>}
        {canPropose&&!review&&<button type="button" className="secondary" disabled={busy} onClick={propose}>Submit for engineering review</button>}
        {assessmentOnly&&<p className="muted">Registered digital case: assessment/export only; native design remains unchanged.</p>}
        {review&&<p role="status">Review {review.review_id} · {review.status}. No revision applied. <button type="button" className="ghost" onClick={onReviewCreated}>Open project evidence</button></p>}
        {result.assessment_id&&<a href={substitutionBundleUrl(projectId,result.assessment_id)} download>Download assessment and geometry bundle</a>}
      </div>}
    </>}
  </section>;
}
