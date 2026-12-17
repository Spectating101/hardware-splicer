import {useEffect,useRef,useState} from "react";
import * as THREE from "three";
import {OrbitControls} from "three/examples/jsm/controls/OrbitControls.js";
import {STLLoader} from "three/examples/jsm/loaders/STLLoader.js";
import {substitutionMeshUrl} from "./digitalStudyApi";

const OPTIONS=[["nominal_assembly.stl","Nominal assembly"],["replacement_envelope.stl","Replacement envelope"],["adapter_plate.stl","Adapter plate"]];
export function availableMeshes(files) {
  return OPTIONS.filter(([name])=>Object.hasOwn(files||{},name));
}

export default function SubstitutionMeshPreview({projectId,assessmentId,files}) {
  const options=availableMeshes(files);
  const [name,setName]=useState(options[0]?.[0]||"");
  const [status,setStatus]=useState("idle");
  const [message,setMessage]=useState("");
  const host=useRef(null), reset=useRef(null);
  useEffect(()=>{
    if(!name||!host.current)return;
    const node=host.current, abort=new AbortController();
    let renderer, controls, geometry, material, frame, observer;
    const scene=new THREE.Scene();
    scene.background=new THREE.Color(0x111820);
    const camera=new THREE.PerspectiveCamera(38,1,0.01,10000);
    camera.up.set(0,0,1);
    function draw(){if(renderer&&!abort.signal.aborted)renderer.render(scene,camera);}
    function resize(){
      if(!renderer)return;
      const w=Math.max(1,node.clientWidth),h=Math.max(1,node.clientHeight);
      renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix();draw();
    }
    async function load(){
      setStatus("loading");setMessage("");
      try{
        renderer=new THREE.WebGLRenderer({antialias:true});
        renderer.setPixelRatio(Math.min(window.devicePixelRatio||1,2));
        renderer.domElement.setAttribute("aria-label","Interactive nominal CAD mesh");
        node.appendChild(renderer.domElement);
        controls=new OrbitControls(camera,renderer.domElement);
        controls.enableDamping=false;controls.addEventListener("change",draw);
        scene.add(new THREE.HemisphereLight(0xe8efff,0x303740,2));
        const light=new THREE.DirectionalLight(0xffffff,2.1);light.position.set(2,-3,5);scene.add(light);
        observer=new ResizeObserver(resize);observer.observe(node);
        const response=await fetch(substitutionMeshUrl(projectId,assessmentId,name),{signal:abort.signal});
        if(!response.ok)throw new Error("Retained geometry unavailable ("+response.status+").");
        const data=await response.arrayBuffer();
        if(abort.signal.aborted)return;
        geometry=new STLLoader().parse(data);
        geometry.computeBoundingBox();
        const box=geometry.boundingBox;
        const size=box.getSize(new THREE.Vector3()),center=box.getCenter(new THREE.Vector3());
        const span=Math.max(size.x,size.y,size.z);
        if(!Number.isFinite(span)||span<=0)throw new Error("Invalid mesh bounds.");
        material=new THREE.MeshStandardMaterial({color:0x9bc4bc,roughness:.8,metalness:.08,side:THREE.DoubleSide});
        scene.add(new THREE.Mesh(geometry,material));
        reset.current=()=>{
          const radius=Math.max(size.length()/2,.01);
          const half=THREE.MathUtils.degToRad(camera.fov/2);
          const limiting=Math.atan(Math.tan(half)*Math.min(1,camera.aspect));
          const distance=radius/Math.sin(limiting)*1.12;
          controls.target.copy(center);
          camera.position.copy(center).add(new THREE.Vector3(1,-1,.85).normalize().multiplyScalar(distance));
          camera.near=Math.max(radius/10000,.001);camera.far=distance+radius*50;camera.updateProjectionMatrix();
          controls.update();draw();
        };
        resize();reset.current();setStatus("ready");
        setMessage(size.toArray().map(n=>n.toFixed(2)).join(" × ")+" mm mesh bounds");
      }catch(e){if(!abort.signal.aborted){setStatus("error");setMessage(e.message||"CAD preview unavailable.");}}
    }
    load();
    return ()=>{
      abort.abort();observer?.disconnect();controls?.dispose();geometry?.dispose();material?.dispose();
      if(frame)cancelAnimationFrame(frame);
      renderer?.dispose();renderer?.domElement.remove();reset.current=null;
    };
  },[name,projectId,assessmentId]);
  if(!options.length)return null;
  return <section className="sub-mesh-preview" aria-label="Nominal CAD preview">
    <div className="sub-study-head"><h4>Inspect generated CAD</h4><button type="button" className="ghost" disabled={status!=="ready"} onClick={()=>reset.current?.()}>Fit view</button></div>
    <label>Geometry artifact<select value={name} onChange={e=>setName(e.target.value)}>{options.map(([id,label])=><option value={id} key={id}>{label}</option>)}</select></label>
    <div className="sub-mesh-stage" ref={host} data-status={status}/>
    <p role="status" className="muted">{status==="loading"?"Loading verified mesh…":message}</p>
    <p className="muted">Rotate and zoom. Generated nominal geometry only; no physical fit or manufacturing approval.</p>
  </section>;
}
