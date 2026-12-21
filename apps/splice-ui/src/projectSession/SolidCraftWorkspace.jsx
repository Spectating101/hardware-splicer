import { useEffect, useRef, useState } from "react";
import "./solidcraftWorkspace.css";

export function exactPart(selection, parts) {
  if (!Array.isArray(selection?.items) || selection.items.length !== 1 || selection.items[0]?.type !== "body") return null;
  const name = selection.items[0].name;
  if (typeof name !== "string" || !name) return null;
  const matches = parts.filter(p=>p?.node_name === name && typeof p.part_id === "string" && p.part_id);
  return matches.length === 1 && parts.filter(p=>p?.part_id === matches[0].part_id).length === 1 ? matches[0] : null;
}

export default function SolidCraftWorkspace({sceneId, revision, onSceneSelection, onExit}) {
  const frame = useRef(null);
  const live = useRef(null);
  const [state,setState] = useState({status:"loading"});
  const [busy,setBusy] = useState(false);
  const [message,setMessage] = useState("");
  const callback = useRef(onSceneSelection);
  callback.current = onSceneSelection;
  useEffect(()=>{
    const ctrl = new AbortController();
    live.current = null;
    setState({status:"loading"});
    fetch(`/v1/scenes/${encodeURIComponent(sceneId)}/${encodeURIComponent(revision)}/solidcraft`,{signal:ctrl.signal})
      .then(async res=>{
        if(!res.ok) {
          const notProvisioned = res.status === 404;
          const err = new Error("Optional CAD editor or prepared reference is unavailable.");
          err.notProvisioned = notProvisioned;
          throw err;
        }
        const data=await res.json();
        if(data.scene_id!==sceneId || data.revision!==revision || data.version!=="0.67.1"
          || typeof data.document!=="string" || !Array.isArray(data.parts)) throw new Error("Invalid reference document.");
        if(!ctrl.signal.aborted) setState({status:"document",data});
      }).catch(e=>{if(!ctrl.signal.aborted)setState({status:"error",error:e.message,notProvisioned:Boolean(e.notProvisioned)});});
    return ()=>{ctrl.abort();live.current=null;callback.current?.(null);};
  },[sceneId,revision]);
  useEffect(()=>{
    if(state.status!=="document") return;
    let cancelled=false;
    let timer;
    const wait=()=>new Promise(r=>{timer=setTimeout(r,150);});
    (async()=>{
      try {
        let app;
        for(let n=0;n<400 && !cancelled;n++){
          app=frame.current?.contentWindow?.solidcraft;
          if(app?.request) break;
          await wait();
        }
        if(cancelled)return;
        if(!app?.request) throw new Error("CAD editor did not start.");
        await app.request("document.import",{text:state.data.document,name:sceneId});
        const original=await app.request("document.export");
        if(cancelled)return;
        if(typeof original.text!=="string")throw new Error("Editor did not return a reference document.");
        live.current={app,original:original.text,parts:state.data.parts};
        setState({...state,status:"ready"});
      }catch(e){if(!cancelled)setState({status:"error",error:e.message});}
    })();
    return ()=>{cancelled=true;clearTimeout(timer);};
  },[state,sceneId]);
  async function selected(){
    const ctx=live.current;
    if(!ctx||busy)return;
    setBusy(true);setMessage("");callback.current?.(null);
    try{
      const selection=await ctx.app.execute("selection.get",{});
      const doc=await ctx.app.request("document.export");
      if(live.current!==ctx)return;
      if(doc.text!==ctx.original){setMessage("Scratch document changed. Reset to the original reference before linking a selection.");return;}
      const part=exactPart(selection,ctx.parts);
      if(!part){setMessage("Select one body with an exact, unique HS reference name.");return;}
      callback.current?.({sceneId,revision,key:`${revision}:part:${part.part_id}`,part});
      setMessage("Selected original reference: "+part.part_id+". HS review remains separate.");
    }catch(e){if(live.current===ctx)setMessage(e.message);}
    finally{if(live.current===ctx)setBusy(false);}
  }
  async function reset(){
    const ctx=live.current;
    if(!ctx||busy)return;
    setBusy(true);callback.current?.(null);setMessage("");
    try{
      await ctx.app.request("document.import",{text:state.data.document,name:sceneId});
      const doc=await ctx.app.request("document.export");
      if(live.current===ctx){ctx.original=doc.text;setMessage("Original reference restored.");}
    }catch(e){if(live.current===ctx)setMessage(e.message);}
    finally{if(live.current===ctx)setBusy(false);}
  }
  async function download(){
    const ctx=live.current;
    if(!ctx||busy)return;
    setBusy(true);
    try{
      const doc=await ctx.app.request("document.export");
      if(live.current!==ctx)return;
      const url=URL.createObjectURL(new Blob([doc.text],{type:"application/json"}));
      const a=document.createElement("a");a.href=url;a.download=`${sceneId}-${revision}-scratch.json`;a.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
      setMessage("Scratch CAD downloaded; HS revision unchanged.");
    }catch(e){if(live.current===ctx)setMessage(e.message);}
    finally{if(live.current===ctx)setBusy(false);}
  }
  return <div className="solidcraft-workspace" data-testid="solidcraft-workspace">
    <div className="solidcraft-toolbar">
      <strong>SolidCraft · reference CAD</strong>
      <button type="button" className="secondary" onClick={onExit}>Return to HS viewer</button>
      {state.status==="ready"&&<>
        <button type="button" className="secondary" onClick={selected} disabled={busy}>Use selected reference part</button>
        <button type="button" className="ghost" onClick={reset} disabled={busy}>Reset scratch CAD</button>
        <button type="button" className="ghost" onClick={download} disabled={busy}>Download scratch CAD</button>
      </>}
    </div>
    <p className="muted">Reference scene {sceneId} · {revision}. Edits are temporary, never saved to the HS project or treated as verified geometry. Download before leaving to retain them.</p>
    {message&&<p role="status">{message}</p>}
    {state.status==="error"?<div role="alert">
      <p>{state.error} The HS viewer remains available.</p>
      {state.notProvisioned && <p className="muted">Local operator setup: run <code>hs-tools install SolidCraft</code> and set <code>HARDWARE_SPLICER_SOLIDCRAFT_ROOT</code>, then prepare the scene reference.</p>}
    </div>:
      state.status==="loading"?<p role="status">Loading prepared CAD reference…</p>:
      <><iframe ref={frame} src="/solidcraft/?embed=editor" title="SolidCraft reference editor" className="solidcraft-frame"/>
        {state.status!=="ready"&&<p role="status">Opening local CAD document…</p>}</>}
  </div>;
}
