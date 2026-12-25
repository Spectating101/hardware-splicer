import * as T from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
import { Picture } from '../../kit/picture.js';
import { section, around, pane, bar } from './forms.js';
import { pack, keyboard, keyAt, KEYS, Terminal, PW, PD } from './screens.js';
import { Sound } from './sound.js';
import { CSS, html } from './face.js';

/**
 * The slim deck on a stage of its own: this scene acts by itself, with its own light, words and keys, and shares with the others the picture (../../kit/picture.js) and the way HS is asked (../../kit/ask.js).
 * Puts it into `root` and fills it. `model`: the GLB, read (gltf). `figures`: HS's figures, and `figures.ask(volts)`, HS's answer for any other voltage.
 * `light`: the mode without a graphics card. `keys`: 'page' listens on the whole page, 'box' only while the deck has the focus.
 * Gives back the calls; `dispose()` takes everything away again.
 */
export async function mount(root, { model, zUp = true, figures: F, light = false, keys: listen = 'page' }) {
const off = new AbortController(), on_ = { signal: off.signal };
if (!document.getElementById('deck-css')) { const e = document.createElement('style'); e.id = 'deck-css'; e.textContent = CSS; document.head.append(e); }
root.classList.add('deck'); root.innerHTML = html(F); const box = { w: root.clientWidth || 800, h: root.clientHeight || 450 };

// One unit is 10 mm. The deck's own axis: the hinge lies on x, the lower half reaches towards +z.
const $ = (id) => root.querySelector('#' + id), V = (x, y, z) => new T.Vector3(x, y, z), clamp = T.MathUtils.clamp, lerp = T.MathUtils.lerp;
const smooth = (x) => { x = clamp(x, 0, 1); return x * x * (3 - 2 * x); };
const COL = { bat: new T.Color(1, .34, .035), chg: new T.Color(.04, .85, .3), data: new T.Color(.07, .4, 1), bad: new T.Color(1, .12, .07), calm: new T.Color(.62, .74, .95) };
const FLOOR = -4.3;

// ---------------------------------------------------------------- stage
const canvas = $('c');
const gl = new T.WebGLRenderer({ canvas, antialias: false, powerPreference: 'high-performance' });
gl.toneMapping = T.NeutralToneMapping; gl.toneMappingExposure = 1.0;
const info = gl.getContext().getExtension('WEBGL_debug_renderer_info');
const card = info ? gl.getContext().getParameter(info.UNMASKED_RENDERER_WEBGL) : '';
const soft = /swiftshader|llvmpipe|software/i.test(card) || light;
const scene = new T.Scene(); scene.background = new T.Color(0x040507); scene.fog = new T.Fog(0x040507, 42, 95);
const cam = new T.PerspectiveCamera(30, 1, .5, 200);
{ // a studio of strips of light, only to be mirrored in glass and metal
  const s = new T.Scene(), strip = (w, h, c, i, p) => { const m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ color: new T.Color(c).multiplyScalar(i), side: T.DoubleSide })); m.position.set(...p); m.lookAt(0, 0, 0); s.add(m); };
  s.background = new T.Color(0x06070a);
  strip(9, 2.2, 0xffffff, 9, [-3, 7, 3]); strip(2, 9, 0xbfd8ff, 7, [-9, 2, -4]); strip(1.2, 8, 0xffe2c4, 6, [9, 2, 2]); strip(12, 1, 0xaecbff, 6, [0, 3, -9]); strip(7, .6, 0xffffff, 5, [2, 1.2, 9]);
  scene.environment = new T.PMREMGenerator(gl).fromScene(s, .02).texture; scene.environmentIntensity = 1;
}
const keyL = new T.SpotLight(0xfff3e6, 3600, 70, .5, .8, 2); keyL.position.set(-13, 24, 13); keyL.target.position.set(0, 0, 0);
const rimL = new T.SpotLight(0x8fbaff, 1300, 70, .6, .9, 2); rimL.position.set(15, 13, -20); rimL.target.position.set(0, 1, 0); scene.add(keyL, keyL.target, rimL, rimL.target);
const backL = new T.PointLight(0xdfe9ff, 420, 30, 2); backL.position.set(-5, 7, -14); scene.add(backL);
// the floor: every pool of light and every shadow is worked out per dot, so nothing on it has a step
const fu = { uG0: { value: new T.Color(0, 0, 0) }, uG1: { value: new T.Color(0, 0, 0) }, uRed: { value: 0 }, uKey: { value: 1 }, uAda: { value: new T.Vector4(0, 0, 0, 0) }, uCon: { value: new T.Vector4(0, 0, 0, 0) }, uSh: { value: 1 } };
const floor = new T.Mesh(new T.PlaneGeometry(190, 190), new T.ShaderMaterial({ uniforms: fu, vertexShader: 'varying vec2 w; void main(){ vec4 p=modelMatrix*vec4(position,1.); w=p.xz; gl_Position=projectionMatrix*viewMatrix*p; }', fragmentShader: `varying vec2 w; uniform vec3 uG0,uG1; uniform float uRed,uKey,uSh; uniform vec4 uAda,uCon;
  float sh(vec2 c, vec2 h, float s){ vec2 q=abs(w-c)-h; float d=length(max(q,0.))+min(max(q.x,q.y),0.); return smoothstep(s,-s,d); }
  float pool(vec2 c, float h){ float d=dot(w-c,w-c)/(h*h); return 1./((1.+d)*sqrt(1.+d)); }
  void main(){ float key=pool(vec2(0.,1.),13.)*(1.-.8*uSh*sh(vec2(2.2,.8),vec2(6.6,5.2),3.4)); float ao=(1.-.72*sh(vec2(0.,3.6),vec2(6.1,3.3),1.1))*(1.-.75*uAda.w*sh(uAda.xy,vec2(2.,1.3),.7))*(1.-.5*uCon.w*sh(uCon.xy,vec2(2.3,1.),1.5));
    vec3 c=vec3(.0014,.0018,.0026)+(vec3(.036,.037,.041)*key*uKey+uG0*pool(vec2(0.,4.5),6.5)+uG1*pool(vec2(0.,-4.),6.)+vec3(1.,.075,.02)*uRed*pool(vec2(3.9,5.9),5.2))*ao; gl_FragColor=vec4(c,1.);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }` })); floor.rotation.x = -Math.PI / 2; floor.position.y = FLOOR; scene.add(floor);
scene.background = new T.Color().setRGB(.0014, .0018, .0026); scene.fog.color.copy(scene.background);
const dim = { value: 1 };
const LIGHTS = [keyL, rimL, backL].map((l) => [l, l.intensity]);

// ---------------------------------------------------------------- materials
const glowTex = (() => { const n = 128, h = T.DataUtils.toHalfFloat, a = new Uint16Array(n * n * 4); for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) { const d = Math.min(1, Math.hypot(x - 63.5, y - 63.5) / 63), q = (1 - d * d) ** 2, v = q * (.16 * Math.exp(-d * d * 5) + .84 * Math.exp(-d * d * 34)), o = (y * n + x) * 4; a[o] = a[o + 1] = a[o + 2] = h(1); a[o + 3] = h(v); } const t = new T.DataTexture(a, n, n, T.RGBAFormat, T.HalfFloatType); t.minFilter = t.magFilter = T.LinearFilter; t.needsUpdate = true; return t; })();
/** Clear plastic: nearly nothing face on, bright where the surface turns away and where a strip of light is mirrored. */
const LAMPS = `float lamp(vec3 r, vec3 d, vec3 u, vec2 s){ float f=dot(r,d); if(f<=0.) return 0.; vec3 p=r/f-d; vec3 v=cross(d,u); vec2 q=abs(vec2(dot(p,v),dot(p,u))); vec2 e=smoothstep(s+.05,s-.05,q); return e.x*e.y; }
  vec3 lamps(vec3 r){ return vec3(1.)*lamp(r,normalize(vec3(-.36,.86,.36)),normalize(vec3(.3,.1,-.9)),vec2(.62,.12))*1.5 + vec3(.72,.85,1.)*lamp(r,normalize(vec3(-.9,.2,-.4)),vec3(0.,1.,0.),vec2(.1,.55))*1.3 + vec3(1.,.86,.7)*lamp(r,normalize(vec3(.95,.22,.2)),vec3(0.,1.,0.),vec2(.07,.5))*1.2 + vec3(.7,.82,1.)*lamp(r,normalize(vec3(0.,.32,-.95)),vec3(0.,1.,0.),vec2(.8,.05))*1.4; }`;
const lampsOf = soft ? 'vec3 lamps(vec3 r){ return vec3(smoothstep(.9,.97,dot(r,vec3(-.36,.86,.36)))*1.1); }' : LAMPS;
function glass({ tint = 0x9fc4ff, base = .03, rim = .55, power = 2.6, shine = 1 } = {}) {
  return new T.ShaderMaterial({ transparent: true, depthWrite: false, side: T.DoubleSide, uniforms: { uBase: { value: base }, uRim: { value: rim }, uTint: { value: new T.Color(tint) }, uDim: dim },
    vertexShader: 'varying vec3 vN,vW; void main(){ vec4 w=modelMatrix*vec4(position,1.); vW=w.xyz; vN=mat3(modelMatrix)*normal; gl_Position=projectionMatrix*viewMatrix*w; }',
    fragmentShader: `varying vec3 vN,vW; uniform float uBase,uRim,uDim; uniform vec3 uTint; ${lampsOf}
      void main(){ vec3 V=normalize(vW-cameraPosition), n=normalize(vN); if(dot(n,V)>0.) n=-n; vec3 r=reflect(V,n); float c=1.+dot(n,V), fr=pow(c,${power.toFixed(1)}), f=.05+.95*pow(c,4.);
        vec3 L=lamps(r)*${shine.toFixed(2)};
        float a=clamp(uBase+fr*uRim+max(L.r,L.b)*(f*.9+.05),0.,.9); vec3 col=uTint*(.10+fr*.6)*(.25+.75*uDim)+L*(.35+f)*uDim; gl_FragColor=vec4(col,a*(.35+.65*uDim)); }` });
}
/** Thick clear plastic that bends what lies behind it: the picture behind is taken once a frame and looked up a little to the side, blue further than red. */
const behind = { uBack: { value: null }, uPx: { value: new T.Vector2(1, 1) } };
function thick({ tint = 0x9fc4ff, rim = .5, bend = .5, own = 0 } = {}) {
  if (soft) return glass({ tint, base: .05, rim: .75, power: 1.7 });
  const m = new T.ShaderMaterial({ uniforms: { ...behind, uRim: { value: rim }, uBend: { value: bend }, uOwn: { value: own }, uTint: { value: new T.Color(tint) }, uDim: dim },
    vertexShader: 'varying vec3 vN,vW,vE; varying float vZ; void main(){ vec4 w=modelMatrix*vec4(position,1.); vW=w.xyz; vN=mat3(modelMatrix)*normal; vec4 e=viewMatrix*w; vZ=-e.z; vE=mat3(viewMatrix)*vN; gl_Position=projectionMatrix*e; }',
    fragmentShader: `varying vec3 vN,vW,vE; varying float vZ; uniform sampler2D uBack; uniform vec2 uPx; uniform float uRim,uBend,uOwn,uDim; uniform vec3 uTint; ${LAMPS}
      void main(){ vec3 V=normalize(vW-cameraPosition), n=normalize(vN); float c=clamp(1.+dot(n,V),0.,1.); vec3 r=reflect(V,n); float f=.05+.95*pow(c,4.); vec3 L=lamps(r);
        vec2 uv=gl_FragCoord.xy*uPx, o=normalize(vE).xy*vec2(uPx.x/uPx.y,1.)*(-uBend*(.35+c)*3.7/vZ)*.12;
        vec3 b=vec3(texture2D(uBack,uv+o*.9).r,texture2D(uBack,uv+o).g,texture2D(uBack,uv+o*1.1).b), b2=texture2D(uBack,uv-o*2.2).rgb; b=mix(b,b2,pow(c,3.)*.6);
        vec3 t=mix(vec3(1.),uTint,.22+.4*c); gl_FragColor=vec4(b*t*(1.-.35*pow(c,3.))+uTint*(uOwn+pow(c,2.2)*uRim)*(.2+.8*uDim)+L*(.25+f)*uDim,1.); }` });
  m.userData.thick = true; return m;
}
const G = { frame: glass({ base: .05, rim: .75, power: 2 }), front: glass({ base: .012, rim: .35, power: 3 }), back: glass({ base: .02, rim: .4, power: 3 }), inner: glass({ base: .03, rim: .4, tint: 0xc4cede }), lid: glass({ base: .05, rim: .5, tint: 0xffe9c0, rough: .25 }) };
const metal = (c, r = .3, m = 1) => new T.MeshStandardMaterial({ color: c, roughness: r, metalness: m });

const time = { value: 0 }, one = { value: 1 };
/** A way along which something runs: a faint tube with bright beads moving the way the current goes. */
function flowMat(color, { n = 5, speed = .5, base = .3, tail = 5 } = {}) {
  return new T.ShaderMaterial({ transparent: true, depthWrite: false, blending: T.AdditiveBlending, uniforms: { uC: { value: color.clone() }, uT: time, uN: { value: n }, uS: { value: speed }, uB: { value: base }, uTail: { value: tail }, uOn: { value: 1 }, uGain: { value: 1 }, uDim: dim },
    vertexShader: 'varying vec2 vU; varying float vF; void main(){ vU=uv; vec4 p=modelViewMatrix*vec4(position,1.); vF=abs(dot(normalize(normalMatrix*normal),normalize(-p.xyz))); gl_Position=projectionMatrix*p; }',
    fragmentShader: 'varying vec2 vU; varying float vF; uniform vec3 uC; uniform float uT,uN,uS,uB,uTail,uOn,uGain,uDim; void main(){ float x=fract(vU.x*uN-uT*uS); float b=pow(x,uTail)*smoothstep(1.,.93,x); float e=smoothstep(0.,.04,vU.x)*smoothstep(1.,.96,vU.x); vec3 c=uC*(uB+b*2.6)+vec3(b*b*.8); gl_FragColor=vec4(c*(.45+.55*vF)*uOn*uGain*uDim*mix(.5,1.,e),1.); }' });
}
const curve = (pts) => new T.CatmullRomCurve3(pts, false, 'centripetal');
const tube = (pts, r, mat, seg = 80) => { const m = new T.Mesh(new T.TubeGeometry(curve(pts), seg * 2, r, 18), mat); m.renderOrder = 6; return m; };
const sprite = (color, size, k = 1) => { const s = new T.Sprite(new T.SpriteMaterial({ map: glowTex, color: color.clone().multiplyScalar(k), blending: T.AdditiveBlending, depthWrite: false, transparent: true })); s.scale.setScalar(size); s.renderOrder = 7; s.userData.c = color.clone(); return s; };

// ---------------------------------------------------------------- what the show is doing now
const S = { wake0: 0, wake1: 0, plug: 1, fold: 1, spread: 0, probe: 0, conv: 0, pack: 1, flare: 0, cam: 0, camOn: 0, solid: 0, calm: 0, hush: 0 };
const tweens = [];
const to = (k, v, d = 1, delay = 0) => { for (let i = tweens.length; i--;) if (tweens[i].k === k && !delay) tweens.splice(i, 1); tweens.push({ k, v, d, t: -delay }); };
const deck = new T.Group(); scene.add(deck);
const low = new T.Group(), top = new T.Group(); deck.add(low, top);
const half = [low, top], at = (i, x, y, z) => i ? V(-x, y, -z) : V(x, y, z);
const pulls = []; /* {g, y, off} */ // parts that move apart: {g, y}
const layer = (i, y, ...ms) => { const g = new T.Group(); g.add(...ms); half[i].add(g); pulls.push({ g, y }); return g; };

// ---------------------------------------------------------------- the two phones, out of HS's model
const parts = {}; // name without its half -> [lower, upper]
const OWN = /^(Phone frame|Front glass|Back glass|Brass tube|Plastic ends|Friction shaft|Brass pin)/, HIDE = /Film on|Back-glass glue|Steel plate of the cover|Graphite sheet|Screen,|Heat-spreading|Main board cover|Middle plate|Brass foil/;
const LIFT = .8; // how far the pack floats up when the deck is pulled apart
const Y = [[/Front glass|Front camera/, 2.4], [/Back glass|Plug in the camera/, -1.9], [/NFC|Screws of the cover|Flash board|Lower loudspeaker|SIM board|Long flat|Screws of the lower/, -1.0], [/Metal lid/, -.55], [/^Battery|Pull strips/, LIFT], [/frame|Volume|Power key|Aerial contacts/, 0]];
const facing = [{ value: 0 }, { value: 0 }]; // 1 when we look at a half through its screen
const boardMats = [[], []];
const WHITE = new T.DataTexture(new Uint8Array([255, 255, 255, 255]), 1, 1); WHITE.colorSpace = T.SRGBColorSpace; WHITE.needsUpdate = true;
async function phones() {
  const all = model.scene; if (zUp) all.rotation.x = -Math.PI / 2; all.updateMatrixWorld(true); const root = all.children.length === 1 && !all.children[0].isMesh ? all.children[0] : all; // the app hands models out standing on their z, in one node round them
  const S100 = new T.Matrix4().makeScale(100, 100, 100), flat = new T.Matrix4().makeRotationX(-55 * Math.PI / 180);
  const made = {}, sets = new Map();
  for (const node of [...root.children]) {
    const name = node.name.replace(/_/g, ' '), i = /upper|spine, outer|Plastic ends/.test(name) ? 1 : 0, base = name.replace(/, (upper|lower)$/, '');
    node.matrix.copy(node.matrixWorld).premultiply(i ? S100.clone().multiply(flat) : S100); node.matrixAutoUpdate = false;
    if (/Aerial cable/.test(name)) { const q = [[4.85, -.45, 1.42], [4.3, -.5, .85], [3.2, -.4, .62], [0, -.38, .62], [-4.6, -.38, .62], [-5.4, -.42, .85], [-5.85, -.45, 1.4]].map((a) => at(i, ...a)), m = new T.Mesh(new T.TubeGeometry(curve(q), 70, .045, 8), new T.MeshStandardMaterial({ color: 0xe8e6de, roughness: .5 })); layer(i, 0, m); continue; }
    const y = (Y.find(([r]) => r.test(name)) ?? [0, 0])[1]; layer(i, y, node); (parts[base] ??= [])[i] = node; if (/^Vibration motor|^Plug in the camera/.test(name)) pulls.at(-1).what = [base, i];
    node.traverse((m) => { if (!m.isMesh) return; m.castShadow = !HIDE.test(name); m.receiveShadow = false;
      m.userData.solid = m.material; m.userData.of = name; const mn = m.material.name;
      if (/^Screen,/.test(name)) m.userData.solid = new T.MeshStandardMaterial({ color: 0x050608, roughness: .1 });
      if (/^(Brass tube|Plastic ends|Friction|Brass pin)/.test(name)) m.userData.never = true;
      if (HIDE.test(name) || OWN.test(name)) m.userData.hide = true;
      else if (/Volume|Power key/.test(name)) m.userData.clear = anod;
      else if (/Front glass/.test(name)) m.userData.clear = G.front;
      else if (/Back glass|Plug in/.test(name)) m.userData.clear = G.back;
            else { const o = m.material, id = [o.uuid, i, /Main board|Lower board/.test(name), /^Battery,/.test(name), /SIM board/.test(name)].join(); if (made[id]) { m.userData.clear = made[id]; return; } const c = m.userData.clear = made[id] = new T.MeshStandardMaterial({ color: o.color, map: o.map ?? WHITE, roughness: o.roughness, metalness: o.metalness, side: T.DoubleSide, envMapIntensity: 1.3 }); /* one kind of surface for all parts: the card has to learn it once */
        if (/Main board|Lower board/.test(name)) { c.transparent = true; c.side = T.DoubleSide; c.emissive = new T.Color(.02, .07, .16); boardMats[i].push(c); }
        if (/^Battery,/.test(name)) { c.transparent = true; c.emissive = COL.bat.clone(); c.emissiveIntensity = .05; c.depthWrite = false; c.roughness = .85; c.metalness = 0; c.envMapIntensity = .4; c.color.multiplyScalar(1.6); (boardMats[i].bats ??= []).push(c); }
        if (/chip/.test(mn)) { c.color.multiplyScalar(2.2); c.emissive = new T.Color(.05, .1, .2); }
        if (/tin|steel|nickel|gold|brass/.test(mn)) { c.metalness = 1; c.roughness = .24; c.envMapIntensity = 1.5; if (!i && /SIM board/.test(name)) { c.color.multiplyScalar(.3); c.roughness = .5; } } }
    });
  }
  // for the clear view: parts of one layer with one surface are drawn as one body (262 pieces become a few dozen)
  for (const i of [0, 1]) half[i].updateMatrixWorld(true);
  for (const p of pulls) p.g.traverse((m) => { const c = m.userData.clear; if (!c?.isMeshStandardMaterial || c === anod || m.userData.hide || m.userData.never) return; if (/^Vibration motor/.test(m.userData.of)) return; const key = p.y + c.uuid + (half[0] === p.g.parent); if (!sets.has(key)) sets.set(key, { i: half[0] === p.g.parent ? 0 : 1, y: p.y, c, list: [] }); sets.get(key).list.push(m); });
  for (const { i, y, c, list } of sets.values()) { const gs = list.map((m) => { const g = new T.BufferGeometry(), q = m.geometry, M = new T.Matrix4(); for (let o = m; o !== half[i]; o = o.parent) { o.updateMatrix && o.matrixAutoUpdate && o.updateMatrix(); M.premultiply(o.matrix); }
      const n = q.attributes.position.count, P = new Float32Array(n * 3), N = new Float32Array(n * 3), U = new Float32Array(n * 2), v = V(0, 0, 0), nm = new T.Matrix3().getNormalMatrix(M); for (let k = 0; k < n; k++) { v.fromBufferAttribute(q.attributes.position, k).applyMatrix4(M).toArray(P, k * 3); v.fromBufferAttribute(q.attributes.normal, k).applyMatrix3(nm).normalize().toArray(N, k * 3); if (q.attributes.uv) { U[k * 2] = q.attributes.uv.getX(k); U[k * 2 + 1] = q.attributes.uv.getY(k); } }
      g.setAttribute('position', new T.BufferAttribute(P, 3)); g.setAttribute('normal', new T.BufferAttribute(N, 3)); g.setAttribute('uv', new T.BufferAttribute(U, 2)); g.setIndex(q.index ? Array.from(q.index.array) : [...Array(n).keys()]); m.userData.joined = true; return g; });
    const one = new T.Mesh(mergeGeometries(gs), c); gs.forEach((g) => g.dispose()); layer(i, y, one); joined.push(one); }
}
const joined = [];
function casing(solid) { for (const h of half) h.traverse((m) => { if (m.userData.solid) { m.material = solid || !m.userData.clear ? m.userData.solid : m.userData.clear; m.visible = !m.userData.never && (solid || (!m.userData.hide && !m.userData.joined)); } }); edges.forEach((e) => { e.visible = !solid; }); joined.forEach((e) => { e.visible = !solid; }); insides.forEach((e) => { e.visible = !solid; }); }
const edges = [], insides = [];
const anod = new T.MeshStandardMaterial({ color: 0x8f96a3, metalness: 1, roughness: .22, envMapIntensity: 1.0 });
/** One half's clear body: a thick rounded wall, a polished anodised rail above and below, and two panes. */
function body(i, a, b) {
  const front = (g, m, o) => { const q = G2(g, m, o); fronts.push(q); return q; }, G2 = (g, m, o) => { const q = new T.Mesh(g, m); q.renderOrder = o; edges.push(q); return q; }, wall = thick({ rim: .34, bend: .8 }), face = glass({ base: .012, rim: .3, power: 3, shine: .28 }), lip = glass({ base: .1, rim: .9, power: 1.3 });
  layer(i, 0, G2(around(8.02, a + .01, b - .01, .96, -.3625, section(.24, .42, .1, 9)), wall, 5), G2(around(8.045, a - .015, b + .015, .985, -.085, section(.15, .15, .05, 8)), anod, 0), G2(around(8.045, a - .015, b + .015, .985, -.64, section(.15, .15, .05, 8)), anod, 0));
  layer(i, 2.4, front(pane(7.9, a + .12, b - .12, .86, -.02), face, 5), G2(around(7.92, a + .1, b - .1, .88, -.04, section(.07, .07, .033, 6)), lip, 5));
  layer(i, -1.9, G2(pane(7.9, a + .12, b - .12, .86, -.705), face, 4), G2(around(7.92, a + .1, b - .1, .88, -.69, section(.07, .07, .033, 6)), lip, 4));
}
/** The spine: two brass tubes and plastic ends in black, with the shafts showing in the gaps. */
function spine() {
  const blk = new T.MeshStandardMaterial({ color: 0x8b919c, metalness: 1, roughness: .27, envMapIntensity: 1.25 }), br = metal(0xe0a848, .2), st = metal(0xcfd5de, .18);
  low.add(new T.Mesh(bar(-2.085, 2.085, .25), blk), new T.Mesh(bar(-2.85, 2.85, .19), st)); for (const s of [-1, 1]) { const o = [s * 2.115, s * 3.2].sort((p, q) => p - q), e = [s * 3.22, s * 7.1].sort((p, q) => p - q); top.add(new T.Mesh(bar(...o, .25), blk), new T.Mesh(bar(...e, .25), blk)); for (const [h, x] of [[low, s * 1.7], [top, s * 2.6]]) { const p = new T.Mesh(bar(-.258, .258, .095, .03, 32), br); p.rotation.z = Math.PI / 2; p.position.x = x; h.add(p); } }
}

// ---------------------------------------------------------------- battery: light inside, streaming to its plug
const cellMats = [];
function cell(i) {
  const m = new T.ShaderMaterial({ transparent: true, depthWrite: false, blending: T.AdditiveBlending, uniforms: { uT: time, uLevel: { value: .7 }, uOn: { value: 1 }, uDim: dim, uK: { value: i ? .8 : .72 } },
    vertexShader: 'varying vec2 vP; void main(){ vP=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }',
    fragmentShader: `varying vec2 vP; uniform float uT,uLevel,uOn,uDim,uK;
      float h(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5);} float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
      void main(){ vec2 p=vP; vec2 q=vec2(p.x*8.67,p.y*6.36), tab=vec2(8.67,1.25); vec2 d=tab-q; float r=length(d), a=atan(d.y,d.x);
        float bead=0.; for(int k=0;k<2;k++){ float na=k==0?15.:23.; float lane=floor(a*na), s=h(vec2(lane,3.+float(k)*9.)); float per=2.6; float rr=r+uT*(.7+.6*s)+s*17.; float dr=(fract(rr/per)-.5)*per; float da=(fract(a*na)-.5)/na*r; float sz=.045+.05*h(vec2(lane,floor(rr/per))); bead+=exp(-(dr*dr*.22+da*da)/(sz*sz)); }
        float cloud=n(q*.8+vec2(uT*.35,0.))*.6+n(q*2.1+vec2(uT*.6,uT*.1))*.4;
        float edge=smoothstep(0.,.03,p.x)*smoothstep(1.,.97,p.x)*smoothstep(0.,.04,p.y)*smoothstep(1.,.96,p.y); float rimb=1.-smoothstep(0.,.05,min(min(p.x,1.-p.x)*1.36,min(p.y,1.-p.y)));
        float lv=smoothstep(uLevel+.02,uLevel-.02,1.-p.x+.012*sin(p.y*18.+uT*1.7)); float line=exp(-pow((1.-p.x-uLevel)*70.,2.));
        vec3 c=vec3(1.,.25,.015)*(.12+.85*cloud*cloud*cloud+.25*cloud)*lv + vec3(1.,.55,.16)*bead*1.4*lv + vec3(1.,.45,.1)*line*.5 + vec3(1.,.35,.04)*rimb*.55 + vec3(1.,.4,.05)*.9*exp(-r*.9);
        gl_FragColor=vec4(c*edge*uOn*uDim*uK,1.); }` });
  // the uv is laid so that x runs towards the plug in either half
  const g = new T.PlaneGeometry(8.67, 6.36), a = new T.Mesh(g, m), b = new T.Mesh(g, m); a.rotation.x = -Math.PI / 2; a.position.copy(at(i, -1.09, -.185, 4.07)); if (i) a.rotation.z = Math.PI;
  b.rotation.x = Math.PI / 2; b.position.copy(at(i, -1.09, -.625, 4.07)); b.scale.y = -1; if (i) { b.rotation.z = Math.PI; } b.material = m; a.renderOrder = b.renderOrder = 3; m.side = T.DoubleSide; b.visible = false;
  const light = new T.PointLight(0xff8a30, 6, 14, 1.6); light.position.copy(at(i, -1, -2.6, 4.1)); cellMats[i] = { m, light, b }; { const pk = new T.Mesh(g, new T.MeshBasicMaterial({ map: pack(i, F), transparent: true, depthWrite: false })); pk.rotation.copy(a.rotation); pk.position.copy(a.position); pk.position.y += .004; pk.renderOrder = 4; insides.push(layer(i, LIFT, a, pk)); cellMats[i].pack = pk; } layer(i, 0, light);
}

// ---------------------------------------------------------------- the ways inside a phone (which way they lie on the board is assumed)
const ways = [{}, {}];
function inner(i) {
  const p = (x, y, z) => at(i, x, y, z), w = ways[i], add = (k, pts, r, mat) => { const m = tube(pts, r, mat); (w[k] ??= []).push(m); insides.push(layer(i, 0, m)); return m; };
  const y = -.27, power = () => flowMat(COL.bat, { n: 1.6, speed: 1.1, base: .42, tail: 4 });
  add('main', [p(2.75, -.46, 5.95), p(3.2, -.5, 5.95), p(3.86, -.44, 5.9), p(4.6, y, 5.6), p(5.29, y, 5.19)], .085, flowMat(COL.bat, { n: 1.2, speed: 1.4, base: .55, tail: 3 }));
  for (const [a, b] of [[[5.32, y, 4.6], [5.27, y, 3.8]], [[6.2, y, 4.2], [5.12, y, 2.32]], [[4.8, y, 4.7], [4.38, y, 3.8]], [[4.9, y, 5.5], [4.53, y, 5.6]]]) add('power', [p(5.29, y, 5.19), p(...a), p(...b)], .045, power());
  add('charge', [p(-7.5, -.33, 4.1), p(-6.4, -.3, 4.4), p(-5.6, -.15, 4.9), p(-2, -.14, 5.05), p(1.6, -.14, 5.05), p(3.3, -.16, 5.2), p(4.1, -.24, 6.0), p(4.52, -.27, 6.34)], .075, flowMat(COL.chg, { n: 5, speed: .9, base: .34, tail: 5 }));
  add('charge', [p(4.52, -.27, 6.34), p(3.9, -.5, 6.35), p(3.2, -.52, 6.25), p(2.3, -.46, 6.2)], .06, flowMat(COL.chg, { n: 1.4, speed: .9, base: .4, tail: 4 }));
  w.span = [[w.main[0], [p(2.75, -.46, 5.95), p(3.2, -.5, 5.95), p(3.86, -.44, 5.9), p(4.6, y, 5.6), p(5.29, y, 5.19)], [1, 1, 0, 0, 0], .085], [w.charge[1], [p(4.52, -.27, 6.34), p(3.9, -.5, 6.35), p(3.2, -.52, 6.25), p(2.3, -.46, 6.2)], [0, 0, 1, 1], .06]];
  w.dataPts = [p(-5.4, -.2, 2.1), p(-4.6, -.13, 2.4), p(-2, -.12, 2.95), p(1, -.12, 2.95), p(3.4, -.14, 3.1), p(4.4, -.24, 3.6), p(5.27, -.26, 3.8), p(5.0, -.26, 3.5), p(4.4, -.27, 3.79)];
  add('data', w.dataPts, .05, flowMat(COL.data, { n: 1, speed: 0, base: .22, tail: 60 }));
  w.hot = {}; for (const [k, x, z, c, s] of [['cpu', 5.27, 3.8, COL.data, 2.6], ['wifi', 4.38, 3.79, COL.data, 1.7], ['pmic', 5.29, 5.19, COL.bat, 1.5], ['chg', 4.52, 6.34, COL.chg, 1.3], ['plug', 3.86, 5.9, COL.bat, 1.3], ['usb', -7.5, 4.1, COL.chg, 1.3], ['motor', 5.66, 1.1, COL.calm, 1.6]]) { const q = sprite(c, s); q.position.copy(p(x, -.3, z)); w.hot[k] = q; insides.push(layer(i, 0, q)); }
}

// ---------------------------------------------------------------- screens
const term = new Terminal(); let keys, lit = [];
function screens() {
  const g = new T.PlaneGeometry(PW, PD), mk = (map, i, z) => { const m = new T.Mesh(g, new T.MeshBasicMaterial({ map, transparent: true, depthWrite: false, toneMapped: false })); m.material.color.setScalar(i ? .84 : .9); m.rotation.x = -Math.PI / 2; m.position.set(0, -.012, z); m.renderOrder = 10; layer(i, 1.7, m); return m; };
  keys = mk(keyboard(box.w < 700 || soft), 0, 4.1); keys.pane = new T.Mesh(g, new T.ShaderMaterial({ transparent: true, depthWrite: false, uniforms: { uA: { value: 0 }, uAt: { value: new T.Vector2(.5, .2) }, uHead: { value: 0 } }, vertexShader: 'varying vec2 v; void main(){ v=vec2(uv.x,1.-uv.y); gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }', fragmentShader: 'varying vec2 v; uniform float uA; uniform vec2 uAt; uniform float uHead; void main(){ float k=smoothstep(uAt.y+.16,uAt.y,v.y)*smoothstep(uHead-.18,uHead-.02,v.y)*smoothstep(uAt.x+.22,uAt.x,v.x); gl_FragColor=vec4(.0008,.0017,.0034,uA*mix(.16,1.,k)); }' })); /* dark only where words stand */ keys.pane.rotation.x = -Math.PI / 2; keys.pane.position.set(0, -.016, -4.1); keys.pane.renderOrder = 9; layer(1, 1.7, keys.pane); keys.tt = new T.Mesh(g, term.material); keys.tt.rotation.x = -Math.PI / 2; keys.tt.position.set(0, -.012, -4.1); keys.tt.renderOrder = 10; layer(1, 1.7, keys.tt);
  const kg = new T.PlaneGeometry(1, 1);
  for (let k = 0; k < 8; k++) { const m = new T.Mesh(kg, new T.MeshBasicMaterial({ color: 0, map: keyTex(), blending: T.AdditiveBlending, transparent: true, depthWrite: false })); m.rotation.x = -Math.PI / 2; m.renderOrder = 11; m.t = 0; layer(0, 1.7, m); lit.push(m); }
}
let _kt; function keyTex() { if (_kt) return _kt; const c = document.createElement('canvas'); c.width = 128; c.height = 172; const g = c.getContext('2d'); g.filter = 'blur(5px)'; g.fillStyle = 'rgba(255,255,255,.55)'; g.beginPath(); g.roundRect(14, 14, 100, 144, 16); g.fill(); g.filter = 'none'; g.lineWidth = 6; g.strokeStyle = '#fff'; g.beginPath(); g.roundRect(14, 14, 100, 144, 16); g.stroke(); return _kt = new T.CanvasTexture(c); }

// ---------------------------------------------------------------- a letter on its way: glass, board, air, board, terminal
const N = 14, TR = 22, packets = []; let dots;
function trail() {
  const g = new T.BufferGeometry(); g.setAttribute('position', new T.BufferAttribute(new Float32Array(N * TR * 3), 3)); g.setAttribute('a', new T.BufferAttribute(new Float32Array(N * TR), 1)); g.boundingSphere = new T.Sphere(V(0, 0, 0), 99);
  dots = new T.Points(g, new T.ShaderMaterial({ transparent: true, depthWrite: false, depthTest: false, blending: T.AdditiveBlending, uniforms: { uPx: { value: 1 }, uC: { value: COL.data } }, vertexShader: 'attribute float a; varying float vA; uniform float uPx; void main(){ vA=a; vec4 p=modelViewMatrix*vec4(position,1.); gl_Position=projectionMatrix*p; gl_PointSize=(a>0.?uPx*(.1+.62*a*a):0.)/-p.z; }', fragmentShader: 'varying float vA; uniform vec3 uC; void main(){ float d=length(gl_PointCoord-.5)*2.; float s=exp(-d*d*4.)*smoothstep(1.,.7,d); gl_FragColor=vec4((uC*1.1+vec3(.75,.9,1.)*pow(vA,10.)*.8)*s*vA,1.); }' })); dots.renderOrder = 12; dots.frustumCulled = false; deck.add(dots);
}
const shells = [];
function waves() { for (let k = 0; k < 7; k++) { const m = new T.Mesh(new T.SphereGeometry(1, 40, 20, 0, Math.PI * 2, 0, .62), new T.ShaderMaterial({ transparent: true, depthWrite: false, side: T.DoubleSide, blending: T.AdditiveBlending, uniforms: { uA: { value: 0 } }, vertexShader: 'varying vec3 vN,vP; varying float vR; void main(){ vN=normalMatrix*normal; vR=acos(clamp(position.y,-1.,1.))/.62; vec4 p=modelViewMatrix*vec4(position,1.); vP=-p.xyz; gl_Position=projectionMatrix*p; }', fragmentShader: 'varying vec3 vN,vP; varying float vR; uniform float uA; void main(){ float f=pow(1.-abs(dot(normalize(vN),normalize(vP))),1.6); float e=smoothstep(1.,.75,vR); float r=smoothstep(.93,.985,vR)*.0; gl_FragColor=vec4(vec3(.25,.62,1.)*(f*.85+.05+r)*e*uA,1.); }' })); m.visible = false; m.renderOrder = 8; m.t = 1; deck.add(m); shells.push(m); } }
const up = V(0, 1, 0), tmp = V(0, 0, 0), dir = V(0, 0, 0);
function wave(back) { const m = shells.find((s) => s.t >= 1); if (!m) return; const a = aerial(0), b = aerial(1); m.t = 0; m.from = back ? b : a; m.to = back ? a : b; m.visible = true; }
/** A place of a half in the deck's own frame, as it is folded and pulled apart now. */
const place = (i, v, pull = 0) => { tmp.copy(v); tmp.y += pull * S.spread; return i ? tmp.clone().applyMatrix4(top.matrix) : tmp.clone(); };
const aerial = (i) => place(i, at(i, 4.38, -.3, 3.79));
const seg = (pts, u) => pts.length < 2 ? pts[0] : (pts.c ??= curve(pts)).getPoint(clamp(u, 0, 1));
function where(p, u) { // u: 0 glass, 1 screen plug, 2 radio, 3 across, 4 screen plug above, 5 letter
  if (u < 1) return place(0, tmp.copy(p.key).lerp(ways[0].dataPts[0], smooth(u)).clone(), lerp(1.7, 0, u));
  if (u < 2) return place(0, seg(ways[0].dataPts, u - 1));
  if (u < 3) { const a = aerial(0), b = aerial(1), k = u - 2, m = a.clone().lerp(b, .5); m.y += 2.6; m.z += 1.6; return a.multiplyScalar((1 - k) ** 2).addScaledVector(m, 2 * k * (1 - k)).addScaledVector(b, k * k); }
  if (u < 4) return place(1, seg(ways[1].dataPts, 4 - u));
  return place(1, ways[1].dataPts[0].clone().lerp(p.end, smooth(u - 4)), lerp(0, 1.7, u - 4));
}
const DUR = [.22, .5, .3, .36, .24], SUM = DUR.reduce((a, b) => a + b);
const phase = (t) => { for (let k = 0; k < 5; k++) { if (t < DUR[k]) return k + t / DUR[k]; t -= DUR[k]; } return 5; };
function press(ch, own) {
  const [x, z, w, h] = keyAt(ch), l = lit.reduce((a, b) => a.t < b.t ? a : b); l.t = 1; l.position.set(x, .004, z + 4.1); l.scale.set(w * 1.28, h * 1.2, 1);
  hum = 1; sound.key(ch); if (packets.length >= N || S.fold > .3) return; const c = term.cursor(), ahead = packets.filter((p) => p.ch !== '\n').length;
  packets.push({ ch, t: 0, key: V(x, 0, z + 4.1), end: V(c[0] + ahead * .245, 0, c[1] - 4.1), own });
}
function land(p) { if (p.ch === '\n') { const l = term.enter(); run(l, p.own); } else term.type(p.ch); }

// ---------------------------------------------------------------- 12 V: adapter, HS's converter, two leads
const rig = new T.Group(); scene.add(rig); const R = {};
const CONTACT = V(3.86, -.47, 5.9), CONV = V(6.4, -2.5, 10.4), ADA = V(12.4, FLOOR + 1.05, 7.6);
function words(lines, w, h, px, color = '#e9edf4', align = 'center') { const c = document.createElement('canvas'); c.width = w; c.height = h; const g = c.getContext('2d'); g.textAlign = align; g.textBaseline = 'middle'; g.fillStyle = color; lines.forEach((l, k) => { g.font = `600 ${l[1] ?? px}px "Inter","DejaVu Sans",sans-serif`; g.lineJoin = 'round'; g.lineWidth = px * .16; g.strokeStyle = 'rgba(40,8,4,.75)'; g.strokeText(l[0], align === 'center' ? w / 2 : 12, h * (k + .5) / lines.length); g.fillText(l[0], align === 'center' ? w / 2 : 12, h * (k + .5) / lines.length); }); const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; t.anisotropy = 8; return t; }
function leads() {
  const a = R.ada = new T.Group(); R.v = 12; a.position.copy(ADA); a.rotation.y = -.25;
  const box = new T.Mesh(new RoundedBoxGeometry(4.4, 2.1, 3, 12, .38), thick({ tint: 0xffb3a6, rim: .4, bend: .7, own: .015 })); box.renderOrder = 5; a.add(box); R.adaGlass = box.material;
  const core = new T.Mesh(new RoundedBoxGeometry(1.5, 1.3, 1.5, 5, .1), metal(0x55595f, .5)), coil = new T.Mesh(new T.CylinderGeometry(.62, .62, 1.0, 64), metal(0xc06a2c, .35)); core.position.x = coil.position.x = .7; coil.rotation.z = Math.PI / 2; coil.scale.set(1, 1.2, 1); core.castShadow = coil.castShadow = true;
  const pcb = new T.Mesh(new RoundedBoxGeometry(3.8, .1, 2.5, 4, .045), metal(0x14402c, .6, .1)); pcb.position.y = -.8; const c1 = new T.Mesh(new T.CylinderGeometry(.36, .36, 1.1, 64), metal(0x22304a, .4, .3)); c1.position.set(-1.1, -.2, .5); const c2 = c1.clone(); c2.position.z = -.5; a.add(core, coil, pcb, c1, c2);
  const tag = new T.Mesh(new T.PlaneGeometry(2.6, 1.3), new T.MeshBasicMaterial({ map: words([['12 V']], 512, 256, 184, '#ffd9d3'), transparent: true, depthWrite: false })); tag.rotation.x = -Math.PI / 2; tag.position.set(-.2, 1.07, .2); tag.renderOrder = 9; a.add(tag); if (!soft) tag.layers.set(1); R.tag = (v) => { tag.material.map.dispose(); tag.material.map = words([[`${v} V`]], 512, 256, String(v).length > 3 ? 150 : 184, '#ffd9d3'); };
  const b = R.con = new T.Group(); const bd = new T.Mesh(new RoundedBoxGeometry(5.1, .16, 2.4, 6, .07), metal(0x123a8c, .45, .15)); bd.castShadow = true; b.add(bd);
  const tor = new T.Mesh(new T.TorusGeometry(.62, .3, 28, 80), metal(0x2c2f35, .6, .2)); tor.rotation.x = Math.PI / 2; tor.position.set(-.35, .42, 0); b.add(tor); for (let k = 0; k < 22; k++) { const w = new T.Mesh(new T.TorusGeometry(.335, .05, 12, 36), metal(0xd9762e, .28)); const an = k / 22 * Math.PI * 2; w.position.set(-.35 + Math.cos(an) * .62, .42, Math.sin(an) * .62); w.rotation.y = -an; b.add(w); }
  for (const x of [1.6, -1.85]) { const e = new T.Mesh(new T.CylinderGeometry(.4, .4, .95, 64), metal(0xc9ced6, .25)); e.position.set(x, .55, -.35); const s = new T.Mesh(new T.CylinderGeometry(.41, .41, .72, 64), metal(0x1b2233, .5, .2)); s.position.set(x, .5, -.35); b.add(e, s); }
  const ic = new T.Mesh(new RoundedBoxGeometry(.9, .3, .75, 4, .05), metal(0x17181b, .4, .1)); ic.position.set(.85, .22, .6); const pot = new T.Mesh(new RoundedBoxGeometry(.75, .75, .35, 4, .05), metal(0x2f6bff, .4, .05)); pot.position.set(2.02, .45, .8); const scr = new T.Mesh(new T.CylinderGeometry(.09, .09, .1, 14), metal(0xe6b04a, .25)); scr.position.set(1.85, .86, .8); b.add(ic, pot, scr);
  const t2 = new T.Mesh(new T.PlaneGeometry(1.5, .6), new T.MeshBasicMaterial({ map: words([[`${F.converter_v.toFixed(1)} V`]], 512, 200, 160, '#ffb36b'), transparent: true, depthWrite: false })); t2.rotation.x = -Math.PI / 2; t2.position.set(-1.5, .1, .75); b.add(t2);
  R.m12 = flowMat(COL.bad, { n: 6, speed: 1.6, base: .5, tail: 4 }); R.m4 = flowMat(COL.bad, { n: 5, speed: 1.4, base: .5, tail: 4 }); R.neg = metal(0x23262d, .5, .2); 
  for (const m of [R.m12, R.m4]) m.uniforms.uDim = one;
  R.t12 = new T.Mesh(new T.BufferGeometry(), R.m12); R.t4 = new T.Mesh(new T.BufferGeometry(), R.m4); R.n12 = new T.Mesh(new T.BufferGeometry(), R.neg); R.n4 = new T.Mesh(new T.BufferGeometry(), R.neg);
  R.tip = new T.Group(); { const h = new T.Mesh(new RoundedBoxGeometry(.86, .36, .5, 6, .1), metal(0x202329, .4, .4)); h.position.y = -.26; R.tip.add(h); for (const x of [-.28, -.09, .09, .28]) { const q = new T.Mesh(new T.BoxGeometry(.09, .2, .3), metal(0xffc861, .2)); q.position.set(x, 0, 0); R.tip.add(q); } R.tip.traverse((m) => { m.castShadow = true; }); } R.hot = sprite(COL.bad, 5); R.hot2 = sprite(new T.Color(1, .75, .5), 1.4); R.hot.material.depthTest = R.hot2.material.depthTest = false; R.hot.renderOrder = R.hot2.renderOrder = 13; R.light = new T.PointLight(0xff3020, 0, 14, 1.6);
  rig.add(a, b, R.t12, R.t4, R.n12, R.n4, R.tip, R.hot, R.hot2); scene.add(R.light); /* the lamp stays: a lamp that comes and goes makes every surface be worked out anew */
  const g = new T.BufferGeometry(); g.setAttribute('position', new T.BufferAttribute(new Float32Array(90 * 3), 3)); R.sp = new T.Points(g, new T.PointsMaterial({ color: new T.Color(2, 1.1, .5), size: .09, map: glowTex, transparent: true, depthWrite: false, blending: T.AdditiveBlending })); R.sp.frustumCulled = false; R.bits = Array.from({ length: 90 }, () => ({ l: 0, p: V(0, -99, 0), v: V(0, 0, 0) })); rig.add(R.sp);
}
const setTube = (m, pts, r, seg = 56) => { m.geometry.dispose(); let c = curve(pts); if (seg > 60) c = curve(c.getSpacedPoints(48).map((p) => { p.y = Math.max(p.y, FLOOR + .15); return p; })); m.geometry = new T.TubeGeometry(c, seg > 60 ? 260 : 130, r, 20); };
function rigUpdate(dt) {
  const on = S.probe > .002; rig.visible = on; if (!on) { R.light.intensity = 0; return; }
  const k = S.probe, c = S.conv, away = 1 - k, sc = smooth(c), hand = V(Math.sin(time.value * 2.1) * .05, Math.sin(time.value * 2.9) * .04, Math.sin(time.value * 1.7) * .05).multiplyScalar(1 - S.calm);
  R.ada.position.set(ADA.x + smooth(away * 1.4) * 13, ADA.y, ADA.z + away * 2);
  const cp = CONV.clone().add(V(0, 8.5 * (1 - sc), 1.5 * (1 - sc))); R.con.position.copy(cp); R.con.visible = c > .002; R.con.rotation.set((1 - sc) * -.5, 0, (1 - sc) * .35);
  const end = place(0, CONTACT), gap = lerp(.5, .2, S.calm); const tip = end.clone().add(V(away * 9, -gap - away * 2.2, away * 7)).add(hand); R.tip.position.copy(tip); R.tip.rotation.set(away * .5, 0, away * -.4); const w0 = tip.clone().add(V(0, -.42, .04));
  const a0 = R.ada.position.clone().add(V(-1.75, .1, .25)), sag = 1 - smooth(c * 1.4 - .4), inL = CONV.clone().add(V(2.45, .12 - sag * .9, .3)), outL = CONV.clone().add(V(-2.35, .24 - sag, .3)), off = V(.02, .0, .3);
  const mid = w0.clone().lerp(outL, .5).add(V(-.4, -.5, 0)), j = away > .02 ? w0.clone().lerp(a0, .5).add(V(0, -.8, .6)) : null; const mix = (p) => j ? p.clone().lerp(j, smooth(away * 1.6)) : p;
  const p12 = [a0, a0.clone().add(V(-.9, .3, .1)), mix(inL.clone().add(V(.9, -.2, .1))), sag > .01 ? mix(inL.clone().lerp(outL, .45)) : inL]; if (sag <= .01) p12.splice(1, 2, a0.clone().lerp(inL, .5).add(V(.1, -.55, .35))); const p4 = [sag > .01 ? p12.at(-1) : outL, sag > .01 ? mix(outL) : outL.clone().add(V(-.5, -.1, 0)), mix(mid), w0.clone().add(V(.02, -.55, .25)), w0];
  setTube(R.t12, p12, .1); setTube(R.t4, p4, .1); setTube(R.n12, p12.map((q) => q.clone().add(off)), .095); setTube(R.n4, p4.map((q, n) => q.clone().add(n > 2 ? V(.24, 0, .02) : off)), .095);
  const calm = S.calm; R.m4.uniforms.uC.value.copy(R.fits || R.low ? COL.bat : COL.bad).lerp(COL.bat, calm); R.m12.uniforms.uC.value.copy(R.fits || R.low ? COL.bat : COL.bad).lerp(R.fits ? COL.bat : COL.calm, calm); R.m12.uniforms.uGain.value = lerp(1.25, .7, calm); R.m4.uniforms.uGain.value = lerp(1.25, .95, calm);
  const fl = S.flare * (.72 + .28 * Math.sin(time.value * 23) * Math.sin(time.value * 7.3)); R.hot.position.copy(end); R.hot2.position.copy(end); R.hot.scale.setScalar(3 + 6.5 * fl); R.hot.material.color.copy(COL.bad).multiplyScalar(fl * 2.6 + .0001); R.hot2.material.color.setRGB(1, .72, .5).multiplyScalar(fl * 4 + calm * .5); R.light.position.copy(end).y -= .5; R.light.intensity = fl * 150;
  const a = R.sp.geometry.attributes.position; R.bits.forEach((b, n) => { if (b.l <= 0 && fl > .5 && Math.random() < dt * 5) { b.l = .3 + Math.random() * .5; b.p.copy(end).add(V(0, -.1, 0)); b.v.set((Math.random() - .5) * 9, Math.random() * 5 - 2.5, (Math.random() - .4) * 9); } if (b.l > 0) { b.l -= dt; b.v.y -= 16 * dt; b.p.addScaledVector(b.v, dt); if (b.p.y < FLOOR + .05) { b.p.y = FLOOR + .05; b.v.y *= -.4; } } else b.p.y = -99; a.setXYZ(n, b.p.x, b.p.y, b.p.z); }); a.needsUpdate = true;
}

// ---------------------------------------------------------------- the rear cameras that come out
const lenses = [];
function cameras() {
  const lensG = new T.MeshPhysicalMaterial({ color: 0x0a1030, roughness: .04, metalness: .3, clearcoat: 1, iridescence: 1, iridescenceIOR: 1.8, envMapIntensity: 2.5 });
  for (const i of [0, 1]) for (const [x, z, r, n] of [[5.25, 6.25, .56, 0], [5.25, 4.85, .5, 1], [6.75, 5.6, .32, 2]]) {
    const g = new T.Group(), b = new T.Mesh(new RoundedBoxGeometry(r * 2.1, .34, r * 2.1, 6, .08), metal(0x22252b, .45, .6)), c = new T.Mesh(new T.CylinderGeometry(r * .92, r * .98, .28, 72), metal(0x7d8591, .25)), l = new T.Mesh(new T.CylinderGeometry(r * .62, r * .7, .06, 72), lensG), o = new T.Mesh(new T.TorusGeometry(r * .8, .025, 14, 96), metal(0xe9eef7, .15));
    c.position.y = -.3; l.position.y = -.45; o.position.y = -.44; o.rotation.x = Math.PI / 2; const fx = new T.Mesh(new T.BoxGeometry(.35, .02, 1.1), metal(0xb0602a, .5, .3)); fx.position.set(-r * .6, .1, -.7); g.add(b, c, l, o, fx); const home = at(i, x, -.36, z); g.position.copy(home); const seat = new T.Mesh(new T.TorusGeometry(r * 1.12, .045, 12, 72, Math.PI * 1.82), metal(0xe2b04e, .25)); seat.rotation.x = Math.PI / 2; const sg = new T.Group(); sg.add(seat); sg.position.copy(home).add(V(0, -.2, 0)); half[i].add(sg); g.userData.seat = sg; g.traverse((m) => { m.castShadow = true; }); half[i].add(g); lenses.push({ g, home, n, i });
  }
}

// ---------------------------------------------------------------- cables
const cab = [{}, {}];
function cables() {
  for (const i of [0, 1]) { const c = cab[i]; c.flow = new T.Mesh(new T.BufferGeometry(), flowMat(COL.chg, { n: 7, speed: 1.5, base: .22, tail: 7 })); c.skin = new T.Mesh(new T.BufferGeometry(), thick({ rim: .4, bend: .35, own: .008 })); c.skin.renderOrder = 7; deck.add(c.flow, c.skin);
    const p = c.plug = new T.Group(), s = new T.Mesh(new RoundedBoxGeometry(.75, .26, .84, 9, .125), metal(0x9aa1ad, .42)), o = new T.Mesh(new RoundedBoxGeometry(1.7, .5, 1.1, 10, .24), thick({ rim: .4, bend: .6, own: .015 })); s.position.x = -.05; o.position.x = -1.15; o.renderOrder = 7; p.add(s, o); if (i) p.rotation.y = Math.PI; p.position.copy(at(i, -8.0, -.36, 4.1)); half[i].add(p); }
}
let cabFold = -9;
function cableUpdate() {
  if (Math.abs(cabFold - S.fold - 9 * S.spread) < 1e-4) return; cabFold = S.fold + 9 * S.spread; const f = FLOOR - deck.position.y + .13;
  for (const i of [0, 1]) { const a = place(i, at(i, -9.9, -.36, 4.1)), b = place(i, at(i, -11.6, -.36, 4.1)), s = i ? 1 : -1; const far = i ? [V(14.2, f + 1.6 + .8 * S.spread, b.z + 1.2), V(17.4, f, b.z + 2.6), V(23, f, b.z + 2.6), V(44, f, b.z - 6)] : [V(-14.6, f + .6 + 1.3 * S.spread, 4.6), V(-18, f, 5.4), V(-25, f, 5), V(-42, f, -4)]; const pts = [a, b, ...far];  setTube(cab[i].flow, pts, .085, 150); setTube(cab[i].skin, pts, .17, 150); }
}

// ---------------------------------------------------------------- what the terminal answers, and what it sets going
const w = (s) => [['w', s]], d = (s) => [['d', s]];
const REST = F.pack_v; // V, printed on the pack; how full a real pack is nobody knows yet
let auto = true, held = false, script = null;
const Co = F.contact;
const CMD = {
  help: () => term.say(w('ls  ping  power  shut  open'), w('cameras  apart  12v, any volts')),
  ls: () => term.say(w('DESIGN.md  GUIDE.md  pictures'), w('spec  src')),
  ping: () => { wave(true); after(.5, () => { wave(); term.say([['b', 'upper half answers by Wi-Fi']], d('no wire. time: not measured')); }); },
  power: () => term.say([['o', 'battery  '], ['w', `${REST} V  `], ['g', 'fits']], d(`boards take ${Co.from_v} to ${Co.limit_v} V`), [['g', `${F.charge_v} V`], ['w', ' into each half to charge']]),
  shut: () => { term.say(w(`${F.shut_mm} mm shut`)); scenes.shut(auto); },
  open: () => { term.say(w('open, 125 degrees')); scenes.open(); }, apart: () => { term.say(w('glass, screen, battery, board,'), w('back')); scenes.apart(auto); }, cameras: () => scenes.cams(),
};
/** Any voltage: HS is asked about just this one, now. */
function volts(k) { const m = k.match(/^(\d+(?:\.\d+)?)\s*v(olts?)?$/); if (!m) return null; const v = +m[1]; return () => F.offers[v] ? scenes.volts(v) : F.ask(v).then((x) => { if (gone) return; F.offers[v] = x; const was = fly.force; release(); fly.force = true; scenes.volts(v); fly.force = was; }, () => gone || term.say(d(`HS gave no answer for ${v} V`))); }
function run(l, own) { const k = l.toLowerCase(); if (!k) return; const f = CMD[k] ?? volts(k); if (f) { if (own) { release(); fly.force = true; } f(); fly.force = false; } else term.say(d(`${k.slice(0, 14)}: not here. Try help`)); }

// ---------------------------------------------------------------- scenes
const later = []; const after = (t, f) => later.push({ t, f });
const scenes = {
  now: null,
  clear() { later.length = 0; scenes.now = null; for (const [k, v, dd] of [['probe', 0, .9], ['conv', 0, .5], ['flare', 0, .3], ['calm', 0, .4], ['pack', 1, .9], ['cam', 0, .5], ['camOn', 0, .3], ['plug', 1, .6], ['hush', 0, .5], ['fold', 0, 1.6], ['spread', 0, 1]]) { for (let i = tweens.length; i--;) if (tweens[i].k === k) tweens.splice(i, 1); if (Math.abs(S[k] - v) > .001) to(k, v, dd); } sound.buzz(false); },
  v12() { scenes.volts(12); },
  /** A supply of v volts is brought to the battery contacts; what happens there is what HS answered for just these volts. */
  volts(v) {
    const says = F.offers[v], fits = says.state === 'fits', low_ = !fits && v < Co.from_v, W = auto ? 8.3 : 14;
    scenes.clear(); scenes.now = 'v12'; R.v = v; R.fits = fits; R.low = low_; R.tag(v); term.sweep(); to('fold', .13, 1.3); to('spread', 0, .8); fly('rig', 1.6); to('pack', 0, .9, .2); to('hush', .45, .8, .3);
    to('probe', .74, 1.0, .7); to('probe', .8, .35, 1.75); to('probe', 1, .32, 2.1); // a hand: quick, a moment's doubt, then in
    after(.5, () => term.say(w(`${v} V adapter > battery contacts`)));
    if (fits) after(2.35, () => { to('calm', 1, .5); to('hush', 0, .9); sound.click(); term.say([['g', 'FITS'], ['w', ' by voltage, not tried yet']], d(`takes ${Co.from_v} to ${Co.to_v} V`)); });
    else if (low_) after(2.35, () => { to('hush', .8, .3); sound.click(); term.say([['o', 'TOO LOW']], w(`it starts from about ${Co.boot_v} V`), d('no converter helps, says HS')); });
    else {
      after(2.35, () => { to('flare', 1, .08); to('hush', 1, .07); sound.buzz(true); term.say([['r', 'REFUSED']], w(`made for ${Co.limit_v} V at most`)); });
      after(2.95, () => { to('hush', .62, .5); });
      after(4.5, () => { to('conv', 1, .75); }); after(5.2, () => { to('flare', 0, .35); to('calm', 1, .5); to('hush', 0, 1.1); sound.buzz(false); sound.click(); term.say([['w', 'converter between: '], ['o', `${F.converter_v.toFixed(1)} V`]], [['g', 'FITS'], ['w', ' by voltage, not tried yet']]); });
    }
    after(W, () => { scenes.clear(); fly('whole', 2.2); }); },
  cams() { scenes.clear(); scenes.now = 'cams'; fly('back', 1.9); S.cam = 0; to('plug', 0, .7, .1); to('camOn', 1, .5, .6); to('cam', 1, 1.8, 1.7); to('plug', 1, .9, 3.3); after(4.1, () => sound.click()); after(1.8, () => sound.click()); after(.5, () => term.say(w('three rear cameras come out'), d('does it start without them?'), d('not known yet: step 1')));
    after(auto ? 5.2 : 10, () => { scenes.clear(); fly('whole', 2.2); }); },
  /** Glass, screen, pack, board and back float apart; their ways stay alight. */
  apart(back) { scenes.clear(); scenes.now = 'apart'; fly('apart', 1.8); to('spread', 1.15, 1.9); sound.click(); if (back) after(5.2, () => { to('spread', 0, 1.5); after(1.5, () => sound.click()); fly('whole', 1.8); scenes.now = null; }); },
  shut(reopen) { scenes.clear(); scenes.now = 'shut'; fly('shut', 1.8); to('fold', 1, 2.0); sound.hinge(2.0); if (reopen) after(4.0, () => { scenes.open(); }); },
  open() { scenes.clear(); to('fold', 0, 1.9); sound.hinge(1.9); fly('whole', 2.2); },
};
/** The show by itself: every scene is started by a word typed on the lower half. */
function* show(first) { yield* say('ls', first ? 2.5 : .25); yield .7; yield* say('ping', .2); yield 1.5; for (;;) { yield* say('12v', .2); yield 9.6; yield* say('apart', .1); yield 7.6; yield* say('cameras', .1); yield 6.4; yield* say('shut', .1); yield 6.6; yield* say('power', .3); yield 2.4; yield* say('ping', .2); yield 1.8; } }
function* say(word, pre) { yield pre; for (const ch of word) { press(ch); yield .11 + .07 * ((ch.charCodeAt(0) * 7) % 5) / 5; } yield .18; press('\n'); yield SUM; }
let director = show(true), wait = 0;

// ---------------------------------------------------------------- camera
const VIEW = { // target, distance, azimuth (0 = from the typist), height angle
  whole: [[0, .75, .7], 33, -.42, .47], front: [[0, .9, .8], 33, 0, .62], back: [[0, 1.1, -1.6], 30, Math.PI + .42, .2], side: [[0, 1.0, 2], 30, 1.3, .13], shut: [[1.2, -.9, 4], 25, .36, .16], top: [[0, 0, 1.4], 36, 0, 1.45], apart: [[0, 2.7, .4], 33, -.5, .3], rig: [[3.4, -.55, 4.4], 27, .15, .25], near: [[4, 1, 2], 17, .3, .55] };
const ctl = new OrbitControls(cam, canvas); ctl.enableDamping = true; ctl.dampingFactor = .08; ctl.enablePan = false; ctl.enableZoom = matchMedia('(pointer: coarse)').matches;
canvas.addEventListener('wheel', (e) => { e.preventDefault(); const u = e.deltaY * (e.deltaMode ? 24 : 1); if (e.ctrlKey || e.metaKey) { const k = Math.exp(u * .004); if (grabbed) cam.position.sub(ctl.target).multiplyScalar(clamp(cam.position.distanceTo(ctl.target) * k, 9, 120) / cam.position.distanceTo(ctl.target)).add(ctl.target); else { flight = null; pose.r = clamp(pose.r * k, 9, 80); } return; } if (S.fold > .3 || (scenes.now && scenes.now !== 'apart')) return; hands(); scenes.now = 'apart'; to('spread', clamp((pulling ?? S.spread) - u * .0016, 0, 1.25), .28); pulling = clamp((pulling ?? S.spread) - u * .0016, 0, 1.25); if (pulling === 0) scenes.now = null; }, { passive: false }); let pulling = null; ctl.minDistance = 8; ctl.maxDistance = 130; ctl.maxPolarAngle = 1.62;
let flight = null, view = 'whole', grabbed = false; const pose = { t: V(1.2, -.6, 4), r: 25, a: .5, e: .2 };
function fly(v, dur = 1.6) { const q = VIEW[v]; if (grabbed && auto === false && v !== 'user' && !fly.force) return; view = v; let a = q[2]; while (a - pose.a > Math.PI) a -= Math.PI * 2; while (a - pose.a < -Math.PI) a += Math.PI * 2; flight = { t: 0, d: dur, from: { t: pose.t.clone(), r: pose.r, a: pose.a, e: pose.e }, to: { t: V(...q[0]), r: q[1], a, e: q[3] } }; }
const FIT = () => cam.aspect > 1.25 ? Math.max(1, 1.62 / cam.aspect) : 1.42 / cam.aspect;
function camera(dt, real) {
  wide += ((namesOn ? 1.24 : 1) + (view === 'apart' ? .06 : .3) * S.spread - wide) * Math.min(1, real * 4); const fit = FIT() * wide;
  if (flight) { flight.t += real; const k = smooth(flight.t / flight.d), f = flight.from, g = flight.to; pose.t.copy(f.t).lerp(g.t, k); pose.r = lerp(f.r, g.r, k); pose.a = lerp(f.a, g.a, k); pose.e = lerp(f.e, g.e, k); if (k >= 1) flight = null; }
  if (!grabbed && !held) { drift += dt; const a = pose.a + .13 * Math.sin(drift * .23), e = pose.e + .025 * Math.sin(drift * .31); ctl.target.copy(pose.t); cam.position.set(Math.sin(a) * Math.cos(e), Math.sin(e), Math.cos(a) * Math.cos(e)).multiplyScalar(pose.r * fit).add(pose.t); cam.lookAt(pose.t); }
  if (grabbed || held) ctl.update();
  const far = cam.position.length(); scene.fog.near = far + 9; scene.fog.far = far + 62;
}
let drift = 0, wide = 1;
ctl.addEventListener('change', () => { if (held && !grabbed) { grabbed = true; flight = null; } }); ctl.addEventListener('start', () => { held = true; }); ctl.addEventListener('end', () => { held = false; });
function release() { if (grabbed) { const o = cam.position.clone().sub(ctl.target), fit = FIT() * wide; pose.t.copy(ctl.target); pose.r = o.length() / fit; pose.e = Math.asin(o.y / o.length()); pose.a = Math.atan2(o.x, o.z) - .13 * Math.sin(drift * .23); grabbed = false; } }

// ---------------------------------------------------------------- words in the picture
const NAMES = [[1, [0, 0, 4.1], 'Terminal', 'the upper phone\'s own screen', 1.7], [0, [-5.6, 0, 6.6], 'Keyboard', 'the lower phone\'s own screen', 1.7], [0, [-2, -.2, 4.6], 'Battery', `stays in its tray, ${F.contact.from_v} to ${F.contact.limit_v} V`], [1, [-2.6, -.2, 5.4], 'Battery', `stays in its tray, ${F.contact.from_v} to ${F.contact.limit_v} V`], [0, [5.27, -.3, 3.8], 'Processor', 'Snapdragon 780G'], [0, [4.38, -.3, 3.79], 'Wi-Fi', 'carries every letter across'], [1, [4.38, -.3, 3.79], 'Wi-Fi', 'no wire in the hinge'], [0, [4.52, -.3, 6.34], 'Charger', `stops at ${F.contact.limit_v} V`], [0, [-7.6, -.33, 4.1], 'USB-C', `${F.charge_v} V, one for each half`], [0, [2.1, 0, 0], 'Friction shafts', `two, ${F.shaft_nm} N m each`], [1, [-6.7, -.4, 5.2], 'Loudspeaker', 'an aerial is printed on it'], [1, [5.27, -.3, 3.8], 'Processor', 'Snapdragon 780G']];
let namesOn = false; const nameEls = NAMES.map((n) => { const e = document.createElement('div'); e.className = 'lab'; e.innerHTML = `${n[2]}<small>${n[3]}</small>`; e.hidden = true; $('over').append(e); return e; });
const calls = {}; const call = (id) => calls[id] ??= (() => { const e = document.createElement('div'); e.className = 'call'; e.hidden = true; $('over').append(e); return e; })();
const pv = V(0, 0, 0); const px = (v) => { pv.copy(v).project(cam); return [(pv.x + 1) / 2 * box.w, (1 - pv.y) / 2 * box.h, pv.z < 1]; };
const world = (i, a, pull = 0) => { const v = place(i, at(i, ...a), pull); v.y += deck.position.y; return v; };
function shout(id, html, pos, a, color, dx = 26, dy = -34) { const e = call(id); e.hidden = a < .02; if (e.hidden) return ''; if (e.html !== html) { e.innerHTML = html; e.html = html; e.wd = 0; } e.wd ||= e.offsetWidth; const [x, y] = px(pos), X = clamp(dx < 0 ? x + dx - e.wd : x + dx, 8, box.w - e.wd - 8), Yy = clamp(y + dy, 28, barTop - 40); e.style.opacity = a; e.style.color = color; e.style.transform = `translate(${X}px,${Yy - 20}px)`; const ex = X > x ? X : X + e.wd < x ? X + e.wd : x; return `<path d="M${x} ${y}L${ex} ${Yy}" stroke="${color}" stroke-width="1.5" opacity="${a}" fill="none"/><circle cx="${x}" cy="${y}" r="3" fill="${color}" opacity="${a}"/>`; }
function overlay() {
  let s = '';
  const red = '#ff6a5c', or = '#ffb066', con = CONV.clone().add(V(0, .9, 0)), ct = world(0, [3.86, -.47, 5.9]);
  s += shout('ada', `${R.v} V adapter`, R.ada.position.clone().add(V(0, 1.1, 0)), rig.visible ? smooth(S.probe * 3 - 2) : 0, '#ffd2cc', 20, -40);
  s += shout('dead', `Would destroy it<small>these contacts end at ${Co.limit_v} V</small>`, ct, S.flare * smooth(S.probe * 5 - 4), red, -60, 96);
  s += shout('conv', `Converter, ${F.converter_v.toFixed(1)} V<small>up to ${Co.amps} A</small>`, con, smooth(S.conv * 4 - 3) * smooth(S.probe * 3 - 2), or, 14, -78);
  s += shout('low', `Too low<small>it starts from about ${Co.boot_v} V</small>`, ct, R.low ? smooth(S.probe * 20 - 19) : 0, or, -60, 96);
  s += shout('fits', 'Fits by voltage', ct, S.calm * smooth(S.probe * 5 - 4), '#7df0ab', -50, 80);
  { const a = smooth(S.fold * 8 - 7), p = px(world(0, [7.1, .715, 8.06])), q = px(world(0, [7.1, -.715, 8.06])); s += shout('mm', `${F.shut_mm} mm shut`, world(0, [7.1, -.715, 8.06]), a, '#ffffff', 40, 66); if (a > .02) s += `<path d="M${p[0] - 7} ${p[1]}h14M${q[0] - 7} ${q[1]}h14M${p[0]} ${p[1]}L${q[0]} ${q[1]}" stroke="#fff" stroke-width="1.8" opacity="${a}" fill="none"/>`; }
  const cm = lenses[3]; s += shout('cam', 'Rear cameras<small>they come out, so the back lies flat</small>', cm.g.getWorldPosition(V(0, 0, 0)), smooth(S.cam * 3 - 1) * S.camOn, '#e9edf4', 90, -130);
  if (namesOn) { const list = NAMES.map((n, k) => { const [x, y] = px(world(n[0], n[1], n[4] ?? 0)); return { x, y, k, e: nameEls[k], left: x < box.w / 2 }; });
    const mid = list.map((l) => l.x).sort((a, b) => a - b)[6]; for (const l of list) l.left = l.x < mid; const xs = [0, 1].flatMap((h) => [[-8, 0, 7.8], [8, 0, 7.8], [-8, 0, .4], [8, 0, .4]].map((q) => px(world(h, q))[0])), lo = Math.min(...xs), hi = Math.max(...xs);
    for (const side of [true, false]) { const q = list.filter((l) => l.left === side).sort((a, b) => a.y - b.y); let y = Math.max(50, Math.min(q[0].y - 60, 120)); const gap = box.w < 620 ? 24 : 44; q.forEach((l) => { l.e.hidden = false; l.e.w ||= l.e.offsetWidth || 120; const Yy = Math.max(y, Math.min(l.y - 20, box.h - 190 - gap * (q.length - q.indexOf(l)))); y = Yy + gap; const X = side ? clamp(lo - 36 - l.e.w, 10, box.w) : clamp(hi + 36, 0, box.w - l.e.w - 10); l.e.hidden = false; l.e.style.transform = `translate(${X}px,${Yy}px)`; const ax = side ? X + l.e.w + 6 : X - 6; s += `<path d="M${ax} ${Yy + 9}L${side ? ax + 16 : ax - 16} ${Yy + 9}L${l.x} ${l.y}" stroke="#cfd9e8" stroke-width="1" opacity=".55" fill="none"/><circle cx="${l.x}" cy="${l.y}" r="2.6" fill="#fff"/>`; }); } }
  $('lines').innerHTML = s;
}

// ---------------------------------------------------------------- one step of everything
const fronts = []; let over = false, sound, dust, spanAt = 0, hum = 0;
function step(dt, real = dt) {
  dim.value = 1 - .93 * S.hush;
  time.value += dt;
  for (let k = later.length; k--;) if ((later[k].t -= dt) <= 0) { const [l] = later.splice(k, 1); l.f(); }
  for (let k = 0; k < tweens.length; k++) { const q = tweens[k]; if ((q.t += dt) < 0) continue; q.f ??= S[q.k]; S[q.k] = lerp(q.f, q.v, smooth(q.t / q.d)); if (q.t >= q.d) { S[q.k] = q.v; tweens.splice(k--, 1); if (q.k === 'spread') tweensDone?.(); } }
  if (!auto && !grabbed && !paused && (idle += real) > 40 && !scenes.now && S.fold < .01) { auto = true; director = show(); wait = 0; }
  if (auto && director && (wait -= dt) <= 0) { const n = director.next(); wait += n.value ?? 1e9; }
  top.rotation.x = (55 + 125 * S.fold) * Math.PI / 180; top.updateMatrix();
  deck.position.y = 1.9 * S.spread; deck.updateMatrixWorld(); if (!soft && over !== S.spread > .02) { over = S.spread > .02; for (const m of [keys, keys.pane, keys.tt, ...lit, ...fronts]) m.layers.set(over ? 1 : 0); } // floating screens stand before the frame
  if (Math.abs(S.spread - spanAt) > 1e-4) { spanAt = S.spread; for (const w_ of ways) for (const [m, pts, k, rad] of w_.span) { m.geometry.dispose(); m.geometry = new T.TubeGeometry(curve(pts.map((q, n) => q.clone().add(V(0, k[n] * LIFT * S.spread, 0)))), 60, rad, 18); } }
  for (const p of pulls) p.g.position.y = p.y * S.spread + (p.off ?? 0);
  // which side of each half do we see
  for (const i of [0, 1]) { const n = V(0, 1, 0).applyQuaternion(half[i].getWorldQuaternion(new T.Quaternion())), c = half[i].localToWorld(V(0, 0, i ? -4 : 4)); const f = smooth(n.dot(cam.position.clone().sub(c).normalize()) * 5 + .5); facing[i].value = f; for (const m of boardMats[i]) m.opacity = lerp(.96, .34, f); for (const m of boardMats[i].bats ?? []) { m.depthWrite = f < .5; m.opacity = lerp(1, .24, f) * (i ? 1 : lerp(.06, 1, S.pack)); } }
  // batteries, chargers and what the boards get
  for (const i of [0, 1]) {
    const on = i ? 1 : S.pack, c = cellMats[i], chg = 1; c.m.uniforms.uLevel.value = 1.1; c.m.uniforms.uOn.value = on; c.light.intensity = 16 * on * dim.value; c.pack.material.color.setScalar((.25 + .75 * on) * (.25 + .75 * dim.value)); c.pack.material.opacity = .25 + .75 * on;
    const dead = i ? 0 : 1 - S.pack, alive = 1 - dead * (1 - S.calm); ways[i].main[0].material.uniforms.uOn.value = i ? 1 : Math.max(S.pack, S.calm); ways[i].power.forEach((m) => { m.material.uniforms.uOn.value = alive; m.material.uniforms.uC.value.copy(COL.bat); });
    ways[i].charge.forEach((m) => { m.material.uniforms.uOn.value = chg * on; }); cab[i].flow.material.uniforms.uOn.value = Math.max(.12, chg * on); const h = ways[i].hot; h.k ??= { cpu: 0, wifi: 0 }; for (const k of ['cpu', 'wifi']) h.k[k] *= Math.exp(-dt * 5);
    const set = (s, v) => s.material.color.copy(s.userData.c).multiplyScalar(v); set(h.cpu, .25 * alive + h.k.cpu); set(h.wifi, .2 * alive + h.k.wifi); set(h.pmic, .55 * alive); set(h.plug, .6 * Math.max(on, S.calm)); set(h.chg, .7 * chg * on); set(h.usb, .7 * chg * on); const wk = (x) => smooth(x * 1.5 - .5) * (.75 + .25 * Math.sin(x * 40) * (1 - x)); if (i === 0) keys.material.opacity = wk(S.wake0) * lerp(.25, 1, alive) * (1 - smooth(S.fold * 3 - 2)) * lerp(.25, 1, dim.value); else { const o = (1 - smooth(S.fold * 3 - 2)) * wk(S.wake1); term.material.uniforms.uO.value = o; { const u = keys.pane.material.uniforms; u.uA.value = o * term.pane; u.uHead.value += (term.head - u.uHead.value) * Math.min(1, dt * 5); u.uAt.value.x += (term.wide - u.uAt.value.x) * Math.min(1, dt * 5); u.uAt.value.y += (term.tall - u.uAt.value.y) * Math.min(1, dt * 5); } } }
  // letters on their way
  const pa = dots.geometry.attributes.position, aa = dots.geometry.attributes.a; aa.array.fill(0);
  for (let k = 0; k < packets.length; k++) { const p = packets[k], u0 = phase(p.t); p.t += dt; const u = phase(p.t); if (u0 < 1.85 && u >= 1.85) ways[0].hot.k.cpu = .8; if (u0 < 2 && u >= 2) { ways[0].hot.k.wifi = .9; wave(); } if (u0 < 3 && u >= 3) { ways[1].hot.k.wifi = .9; ways[1].hot.k.cpu = .8; } if (p.t >= SUM) { packets.splice(k--, 1); land(p); } }
  packets.forEach((p, k) => { for (let j = 0; j < TR; j++) { const t = p.t - j * .0085; if (t < 0) break; const q = where(p, phase(t)); pa.setXYZ(k * TR + j, q.x, q.y, q.z); aa.array[k * TR + j] = 1 - j / TR; } }); pa.needsUpdate = aa.needsUpdate = true;
  for (const m of shells) if (m.t < 1) { m.t += dt / .85; const v = dir.copy(m.to).sub(m.from), L = v.length(); m.position.copy(m.from); m.quaternion.setFromUnitVectors(up, v.normalize()); m.scale.setScalar(.4 + L * 1.02 * m.t); m.material.uniforms.uA.value = Math.min(1, m.t * 8) * (1 - m.t) ** 1.2 * 1.1; if (m.t >= 1) m.visible = false; }
  for (const l of lit) { l.t = Math.max(0, l.t - dt * 2.6); l.material.color.setRGB(.35, .75, 1.5).multiplyScalar(l.t * l.t * 1.5); l.visible = l.t > 0; }
  for (const l of lenses) { const sg = l.g.userData.seat, u = clamp(S.cam * 3.2 - l.n * .25, 0, 1); sg.visible = S.camOn > .01 && S.cam < .995; sg.scale.setScalar(Math.max(.001, smooth(S.camOn) * (1 + .12 * smooth(u)))); sg.rotation.y = -smooth(u) * 2.6; sg.position.copy(l.home).add(V(0, -.2 - smooth(u) * .35 - smooth(S.cam * 1.6 - .5) * 1.2, 0)); const k = clamp(S.cam * 1.35 - l.n * .13, 0, 1), e = smooth(k); l.g.visible = S.camOn > .01; l.g.scale.setScalar(Math.max(.001, smooth(S.camOn))); l.g.position.copy(l.home).add(V(0, -e * (3.4 - l.n * .5), 0)); l.g.rotation.y = e * .5; }
  hum *= Math.exp(-dt * 9); for (const p of pulls) if (p.what) { if (/^Vib/.test(p.what[0])) { if (!p.what[1]) { p.g.position.x = hum * .075 * Math.sin(time.value * 95); p.g.position.z = hum * .03 * Math.cos(time.value * 95); } } else { p.off = -2.6 * (1 - smooth(S.plug)); p.g.visible = S.plug > .02; } }
  if (hum > .02) { const h = ways[0].hot.motor; h.material.color.copy(COL.calm).multiplyScalar(hum * .55); h.scale.setScalar(1.6 + (1 - hum) * 2.2); }
  fu.uG0.value.copy(COL.bat).multiplyScalar(.1 * Math.max(S.pack, S.calm * 1.7) * dim.value); fu.uG1.value.copy(COL.bat).multiplyScalar(.06 * dim.value); fu.uRed.value = R.light.intensity * .004; fu.uKey.value = dim.value * (1 - .3 * S.calm); fu.uAda.value.set(R.ada.position.x, R.ada.position.z, 0, +rig.visible); fu.uCon.value.set(R.con.position.x, R.con.position.z, 0, rig.visible ? smooth(S.conv * 2 - 1) : 0);
  for (const [l, v] of LIGHTS) l.intensity = v * dim.value * (l === keyL ? (1 + .25 * S.calm) * (1 - .55 * S.fold) : 1 - .6 * S.calm) * (l === backL ? 1 - .92 * S.fold : 1); keyL.color.setRGB(1, .9 - .12 * S.calm, .79 - .3 * S.calm); scene.environmentIntensity = lerp(.12, 1, dim.value); dust.rotation.y += dt * .012; term.update(dt); rigUpdate(dt); cableUpdate(); camera(dt, real);
  cam.updateMatrixWorld(); overlay();
  const bad = S.flare > .4, v0 = bad ? `${R.v} V` : S.calm > .5 ? `${R.fits ? R.v : F.converter_v.toFixed(1)} V` : S.pack < .5 ? 'off' : REST + ' V', e0 = $('v0'); if (e0.textContent !== v0) { e0.textContent = v0; e0.parentNode.className = bad ? 'cell bad' : S.pack < .5 && S.calm < .5 ? 'cell off' : 'cell'; }
  $('hint').style.opacity = scenes.now === 'v12' ? 0 : 1; if ($('shut').textContent !== (S.fold > .5 ? 'Open' : 'Shut')) $('shut').textContent = S.fold > .5 ? 'Open' : 'Shut';
}

// ---------------------------------------------------------------- picture
/** Without a graphics card: light and shade are worked out once per corner and kept, nothing is mirrored, half the dots. The same things move. */
function lighter() {
  const done = new Map(), A = V(-.42, .8, .42), B = V(.5, .3, -.8), n = V(0, 0, 0), e = V(0, 0, 0);
  const swap = (m) => { if (!m?.isMeshStandardMaterial) return m; if (!done.has(m)) done.set(m, new T.MeshBasicMaterial({ color: m.color, map: m.map === WHITE ? null : m.map, transparent: m.transparent, opacity: m.opacity, side: m.side, vertexColors: true })); return done.get(m); };
  scene.updateMatrixWorld(true);
  scene.traverse((m) => { if (!m.isMesh) return; const std = m.material.isMeshStandardMaterial || m.userData.clear?.isMeshStandardMaterial, g = m.geometry, q = g.attributes.normal;
    if (std && q && !g.attributes.color) { const c = new Float32Array(q.count * 3), k = m.material.metalness > .6 ? 1.5 : 1.15; for (let i = 0; i < q.count; i++) { n.fromBufferAttribute(q, i).transformDirection(m.matrixWorld); if (n.lengthSq() < .1) n.copy(e.set(0, 1, 0)); const l = k * (.22 + .6 * Math.max(0, Math.abs(n.dot(A))) + .25 * Math.max(0, n.dot(B))); c[i * 3] = l; c[i * 3 + 1] = l; c[i * 3 + 2] = l * 1.05; } g.setAttribute('color', new T.BufferAttribute(c, 3)); }
    m.material = swap(m.material); if (m.userData.clear) { m.userData.clear = swap(m.userData.clear); m.userData.solid = swap(m.userData.solid); } });
  for (const b of boardMats) { b.forEach((m, k) => { b[k] = swap(m); }); if (b.bats) b.bats = b.bats.map(swap); }
  for (const l of [rimL, backL, keyL]) l.removeFromParent(); for (const c of cellMats) c.light.removeFromParent(); R.light.removeFromParent(); scene.environment = null; dust.visible = false;
}
let tweensDone = null, shown = 0, seen, frame = 0, gone = false, paused = false, speed = 1, pic, ratio = 1, barTop = 700, stillFor = 0; const was = Array.from({ length: 4 }, () => [0, 0]);
/** By how many dots the picture has shifted since the last frame: four corners of the deck tell. */
function shifted() { let m = 0; [[0, [-8, 0, 7.8]], [0, [8, 0, .4]], [1, [-8, 0, 7.8]], [1, [8, 0, 7.8]]].forEach(([i, a], k) => { const [x, y] = px(world(i, a, 2.4)); m = Math.max(m, Math.hypot(x - was[k][0], y - was[k][1])); was[k] = [x, y]; }); return m * ratio; }
function size() { const W = box.w, H = box.h; cam.aspect = W / H; barTop = $('bar').offsetTop; const oy = (H - barTop) * (cam.aspect < 1 ? .46 : .2); cam.setViewOffset(W, H, 0, oy, W, H); cam.updateProjectionMatrix(); gl.setPixelRatio(ratio); gl.setSize(W, H, false); pic?.size(W, H, ratio, oy); dots.material.uniforms.uPx.value = H * ratio / (2 * Math.tan(cam.fov * Math.PI / 360)) * 1; nameEls.forEach((e) => { e.w = 0; }); }
const paint = () => { if (soft) { if (!paused || grabbed || held || ratio !== shown) gl.render(scene, cam); shown = paused ? ratio : 0; return; } const m = shifted(); stillFor = paused && m < .01 ? stillFor + 1 : 0; pic.paint(m, stillFor > 1); };

const T0 = []; const tick = (n) => T0.push(n + ' ' + Math.round(performance.now()));
async function main() {
  tick('start'); await phones(); casing(false); tick('phones');
  for (const i of [0, 1]) { const [a, b] = i ? [-7.89, -.32] : [.32, 7.89]; body(i, a, b); cell(i); inner(i); }
  spine(); screens(); trail(); waves(); leads(); cameras(); cables(); sound = new Sound();
  // the stand: two rails and posts, so that light gets under it
  const st = new T.Group(), dark = metal(0x15171c, .6, .5), leg = thick({ rim: .3, bend: .9, own: .012 }); const foot = new T.Mesh(new RoundedBoxGeometry(12.6, .34, 7, 10, .16), dark); foot.position.set(0, FLOOR + .17, 3.6); st.add(foot);
  for (const x of [-2.7, 2.7]) { const g = new T.Mesh(new RoundedBoxGeometry(.3, 3.2, 4.6, 10, .13), leg); g.position.set(x, -2.4, 3.6); g.renderOrder = 4; st.add(g); } scene.add(st); st.name = 'stand';
  { const n = 260, a = new Float32Array(n * 3); let s = 7; const r = () => (s = (s * 16807) % 2147483647) / 2147483647; for (let k = 0; k < n; k++) a.set([(r() - .5) * 46, FLOOR + r() * 17, (r() - .5) * 36], k * 3); const g = new T.BufferGeometry(); g.setAttribute('position', new T.BufferAttribute(a, 3)); dust = new T.Points(g, new T.PointsMaterial({ color: 0x8fa6c8, size: .07, map: glowTex, transparent: true, opacity: .3, depthWrite: false, blending: T.AdditiveBlending })); scene.add(dust); }
  if (!soft) pic = new Picture(gl, scene, cam, behind);
  scene.traverse((o) => { if (o.material?.userData?.thick) o.layers.set(1); }); tick('drawn'); if (soft) lighter();
  ratio = soft ? .5 : Math.min(2, devicePixelRatio * (/nvidia|geforce|radeon rx|apple m/i.test(card) ? 1.5 : 1)); seen = new ResizeObserver(() => { box.w = root.clientWidth || box.w; box.h = root.clientHeight || box.h; size(); if (paused || api.manual) { step(0); paint(); } }); seen.observe(root); size();
  to('fold', 0, 1.9, .35); to('wake0', 1, .7, 1.45); to('wake1', 1, .7, 1.95); fly('whole', 2.7); step(0); { const hid = []; scene.traverse((o) => { if (!o.visible) { hid.push(o); o.visible = true; } }); if (pic) gl.setRenderTarget(pic.raw); await gl.compileAsync(scene, cam); gl.setRenderTarget(null); tick('compiled'); paint(); hid.forEach((o) => { o.visible = false; }); paint(); }
  buttons(); let last = performance.now();
  const loop = (t) => { if (gone) return; frame = requestAnimationFrame(loop); const raw = Math.max(0, t - last), real = Math.min(soft ? .12 : .05, raw / 1000); last = t; if (api.manual) return; step(paused ? 0 : real * speed, real); paint();
  };
  frame = requestAnimationFrame(loop); tick('ready');
}
let idle = 0; function hands() { auto = false; if (director) { term.line = ''; term.dirty = true; packets.length = 0; } director = null; idle = 0; }
function buttons() {
  const on = (id, f) => $(id).addEventListener('click', f), force = (f) => { release(); fly.force = true; f(); fly.force = false; };
  on('pause', () => { paused = !paused; $('pause').textContent = paused ? 'Play' : 'Pause'; if (soft) { ratio = paused ? 1.5 : .5; size(); paint(); } }); $('speed').oninput = (e) => { speed = +e.target.value; $('sp').textContent = speed.toFixed(1) + 'x'; };
  on('shut', () => { hands(); force(() => S.fold > .5 ? scenes.open() : scenes.shut(false)); }); on('v12', () => { hands(); force(() => scenes.now === 'v12' ? (scenes.clear(), fly('whole')) : scenes.v12()); }); on('apart', () => { hands(); force(() => S.spread > .3 ? (scenes.clear(), fly('whole')) : scenes.apart(false)); }); on('cams', () => { hands(); force(() => scenes.now === 'cams' ? (scenes.clear(), fly('whole')) : scenes.cams()); });
  $('views').addEventListener('click', (e) => { const v = e.target.dataset.v; if (v) { force(() => fly(v, 1.3)); } });
  on('names', () => { namesOn = !namesOn; $('names').setAttribute('aria-pressed', namesOn); if (!namesOn) nameEls.forEach((e) => { e.hidden = true; }); }); on('casing', () => { S.solid = 1 - S.solid; $('casing').setAttribute('aria-pressed', !S.solid); casing(!!S.solid); }); on('sound', () => $('sound').setAttribute('aria-pressed', sound.toggle()));
  const ray = new T.Raycaster(), hit = (e) => { ray.setFromCamera(new T.Vector2((e.clientX - canvas.getBoundingClientRect().left) / box.w * 2 - 1, 1 - (e.clientY - canvas.getBoundingClientRect().top) / box.h * 2), cam); const h = S.fold < .1 && ray.intersectObject(keys, false)[0]; if (!h) return null; const x = h.uv.x * 2000, y = (1 - h.uv.y) * 900; return Object.keys(KEYS).find((k) => { const q = KEYS[k]; return x > q.x && x < q.x + q.w && y > q.y && y < q.y + q.h; }) ?? null; };
  let dn = null; canvas.addEventListener('pointerdown', (e) => { dn = [e.clientX, e.clientY]; }); canvas.addEventListener('pointermove', (e) => { if (!e.buttons) canvas.style.cursor = hit(e) ? 'pointer' : 'grab'; });
  canvas.addEventListener('pointerup', (e) => { if (!dn || Math.hypot(e.clientX - dn[0], e.clientY - dn[1]) > 6) return; const k = hit(e); if (!k) return; hands(); if (k === 'Enter') press('\n', true); else if (k === 'Del') term.type('\b'); else if (k.length === 1 && k.charCodeAt(0) < 127) press(k, true); });
  (listen === 'page' ? window : canvas).addEventListener('keydown', (e) => { if (/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable || e.ctrlKey || e.metaKey || e.altKey || e.target.id === 'speed' || (e.target.tagName === 'BUTTON' && (e.key === ' ' || e.key === 'Enter'))) return; const k = e.key.toLowerCase(); if (k === 'enter') { hands(); press('\n', true); e.preventDefault(); } else if (k === 'backspace') { hands(); term.type('\b'); } else if (k.length === 1) { if (auto) hands(); press(k, true); e.preventDefault(); } }, on_);
}
tweensDone = () => { pulling = null; };
const api = { S, get pic() { return pic; }, pause(v) { paused = v; }, step, paint, scenes, fly, to, term, press, cam, gl, pose, hands, time, casing, get slow() { return ratio; }, play(f) { director = f(say); wait = 0; }, names(v) { namesOn = v; if (!v) nameEls.forEach((e) => { e.hidden = true; }); }, T0, scene, dispose() {
  if (gone) return; gone = true; cancelAnimationFrame(frame); off.abort(); seen?.disconnect(); ctl.dispose(); sound?.close();
  scene.traverse((o) => { o.geometry?.dispose(); for (const m of [o.material, o.userData.solid, o.userData.clear].flat()) if (m) { for (const v of Object.values(m)) if (v?.isTexture) v.dispose(); for (const u of Object.values(m.uniforms ?? {})) if (u.value?.isTexture) u.value.dispose(); m.dispose(); } });
  scene.environment?.dispose(); pic?.dispose(); gl.dispose(); gl.forceContextLoss(); root.replaceChildren(); root.classList.remove('deck');
}, go(t, dt = 1 / 60) { api.manual = true; for (let k = 0; k < t / dt; k++) step(dt); paint(); } };
await main(); return api;
}
