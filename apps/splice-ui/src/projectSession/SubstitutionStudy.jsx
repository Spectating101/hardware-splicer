import {lazy,Suspense,useEffect,useRef,useState} from "react";
import {assessPartSubstitution,substitutionBundleUrl} from "./digitalStudyApi";

const SubstitutionMeshPreview = lazy(()=>import("./SubstitutionMeshPreview.jsx"));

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
export default function SubstitutionStudy({projectId,revision,assembly,selectedId}) {
  const retained=Array.isArray(assembly?.parts)&&assembly.parts.length>0;
  const [open,setOpen]=useState(false);
  const [target,setTarget]=useState("");
  const [source,setSource]=useState("");
  const [geometry,setGeometry]=useState(false);
  const [result,setResult]=useState(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const request=useRef(null);
  useEffect(()=>()=>request.current?.abort(),[]);
  function begin(){
    setTarget(retained?(assembly.parts.some(p=>p.part_id===selectedId)?selectedId:assembly.parts[0].part_id):"");
    setSource("");setResult(null);setError("");setOpen(true);
  }
  async function assess(){
    setError("");setResult(null);
    let spec;
    try {
      const supplied=JSON.parse(source);
      if (!supplied || typeof supplied!=="object" || Array.isArray(supplied)) throw new Error("Enter a JSON object.");
      spec=retained?{parts:assembly.parts,connections:assembly.connections,enclosure:assembly.enclosure,scenarios:assembly.scenarios,replace_part_id:target,candidate:supplied}:supplied;
    } catch(e) {setError(e.message);return;}
    const ctl=new AbortController();request.current=ctl;setBusy(true);
    try { const response=await assessPartSubstitution(projectId,revision,spec,geometry,ctl.signal);
      if(!ctl.signal.aborted){if(!response.assessment) throw new Error("No assessment returned.");setResult(response.assessment);}
    }catch(e){if(!ctl.signal.aborted)setError(e.message);}
    finally{if(!ctl.signal.aborted)setBusy(false);}
  }
  const report=result?.report;
  return <section className="sub-study" aria-label="Substitution study">
    <div className="sub-study-head"><h3>Component substitution</h3>{!open&&<button type="button" className="secondary" onClick={begin}>Prepare substitution</button>}</div>
    <p className="muted">Assess a declared replacement on saved revision {revision}. A study never changes the assembly or authorizes construction.</p>
    {open&&<>
      {retained?<label>Replace assembly part<select disabled={busy} value={target} onChange={e=>{setTarget(e.target.value);setResult(null);}}>{assembly.parts.map(p=><option key={p.part_id} value={p.part_id}>{p.name} · {p.part_id}</option>)}</select></label>:<p className="muted">No retained part assembly. Import a complete explicit substitution specification; it is a provided declaration, not an inferred match to the project geometry.</p>}
      <label>{retained?"Candidate profile JSON":"Substitution specification JSON"}<textarea rows={6} spellCheck={false} value={source} disabled={busy} onChange={e=>{setSource(e.target.value);setResult(null);}} placeholder={retained?'{"part_id":"donor-1","name":"Unidentified donor"}':'{"parts":[...],"connections":[...],"replace_part_id":"...","candidate":{...}}'}/></label>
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
        {result.assessment_id&&<a href={substitutionBundleUrl(projectId,result.assessment_id)} download>Download assessment and geometry bundle</a>}
      </div>}
    </>}
  </section>;
}
