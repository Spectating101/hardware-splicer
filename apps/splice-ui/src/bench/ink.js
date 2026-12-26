/**
 * The model as a drawing: ink lines, heavy round each body and thin along its edges, over pale fills in the body's own colour. The engine draws its still
 * pictures by the same rules (``line_drawing.py``); a figure changed here is changed there.
 *
 * Three steps, all on the card: every body is drawn once as figures (its colour, its number, which way it faces, 1 / its distance); from those the places
 * are found where a line belongs; then the lines get their widths and the fills their three tones. No line is stored in a file, so it works on any model,
 * pulled apart or cut, and a round thing has its outline from every side.
 */
import * as THREE from "three";
import { FullScreenQuad } from "three/examples/jsm/postprocessing/Pass.js";

export const INK = { round: 2.6, between: 1.7, over: 1.5, crease: 0.85 }; // widths in points of a picture 1200 wide
export const weight = (wide) => Math.min(1.15, Math.max(0.6, wide / 1200)); // a small picture gets finer lines
const BODIES = 6; const COVERS = 7; const LEADS = 8; // layers: what is drawn as a body, as a clear cover, and as itself on top
const FLAG = { chosen: 1, bad: 2, near: 4, asIs: 8 }; // what stands on a screen or a label is shown in its own colours, or nobody could read it

const figures = {
  vertexShader: `
    varying vec3 vAt; varying vec2 vUv2;
    #ifdef INK_OWN
      varying vec3 vOwn;
    #endif
    #include <clipping_planes_pars_vertex>
    void main() {
      #include <begin_vertex>
      #include <project_vertex>
      vAt = mvPosition.xyz; vUv2 = uv;
      #ifdef INK_OWN
        vOwn = color.rgb;
      #endif
      #include <clipping_planes_vertex>
    }`,
  fragmentShader: `
    layout(location = 1) out highp vec4 gWhat;
    uniform vec3 paint; uniform float body; uniform float flag; uniform sampler2D print; uniform float printed;
    varying vec3 vAt; varying vec2 vUv2;
    #ifdef INK_OWN
      varying vec3 vOwn;
    #endif
    #include <clipping_planes_pars_fragment>
    void main() {
      #include <clipping_planes_fragment>
      vec3 c = paint;
      #ifdef INK_OWN
        c *= vOwn;
      #endif
      if (printed > 0.5) { vec4 p = texture2D(print, vUv2); if (p.a < 0.3) discard; c = printed > 1.5 ? p.rgb : c * p.rgb; }
      vec3 n = normalize(cross(dFdx(vAt), dFdy(vAt))); // the face itself: what a CAD file says of its corners is often the mean of three sides
      if (dot(n, vAt) > 0.0) n = -n;
      gl_FragColor = vec4(c, body * 16.0 + flag);
      gWhat = vec4(n, -1.0 / vAt.z);
    }`,
};

const quad = "varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }";
const find = `
  uniform sampler2D what; uniform sampler2D colour; uniform vec2 dot_;
  varying vec2 vUv;
  float id(vec2 at) { return floor(texture2D(colour, at).a / 16.0); }
  void main() {
    vec4 out_ = vec4(0.0);
    vec4 w = texture2D(what, vUv); float me = id(vUv);
    for (int k = 0; k < 2; k++) {
      vec2 d = k == 0 ? vec2(dot_.x, 0.0) : vec2(0.0, dot_.y);
      vec4 p = texture2D(what, vUv + d); vec4 q = texture2D(what, vUv - d);
      float a = id(vUv + d); float b = id(vUv - d);
      if (a != me) { if (a < 0.5 || me < 0.5) out_.r = 1.0; else out_.g = 1.0; }
      else if (me > 0.5) {
        if (dot(p.xyz, w.xyz) < 0.85) out_.a = 1.0;
        if (b == me && abs(p.w + q.w - 2.0 * w.w) > 0.0008 * w.w) out_.b = 1.0;
      }
    }
    gl_FragColor = out_;
  }`;
const lay = `
  uniform sampler2D what; uniform sampler2D colour; uniform sampler2D edge; uniform vec2 dot_; uniform float scale; uniform vec3 paper; uniform vec3 accent; uniform vec3 failed; uniform float clear_; uniform float near_; uniform float far_; uniform float deep;
  varying vec2 vUv;
  const vec3 INK = vec3(0.106, 0.122, 0.149);
  vec3 seen(vec3 c) { return pow(clamp(c, 0.0, 1.0), vec3(1.0 / 2.2)); }
  vec3 tint(vec3 lin) {
    vec3 c = seen(lin); float grey = dot(c, vec3(0.3, 0.59, 0.11)); float vivid = max(c.r, max(c.g, c.b)) - min(c.r, min(c.g, c.b));
    return 1.0 - (1.0 - (grey + (c - grey) * 1.05)) * min(1.0, deep + 0.32 * clamp(vivid, 0.0, 1.0));
  }
  void main() {
    vec4 c = texture2D(colour, vUv); vec4 w = texture2D(what, vUv);
    float body = floor(c.a / 16.0); float flag = mod(floor(c.a + 0.5), 16.0); bool as_is = flag > 7.5; flag = mod(flag, 8.0);
    vec3 fill = paper; float cover = 0.0;
    if (body > 0.5) {
      float lit = dot(w.xyz, normalize(vec3(-0.45, 0.62, 0.64)));
      fill = as_is ? seen(c.rgb) : tint(c.rgb) * (lit > 0.55 ? 1.0 : lit > 0.12 ? 0.93 : 0.84);
      if (flag > 3.5) fill = mix(fill, accent, 0.16);
      if (mod(flag, 4.0) > 1.5) fill = mix(fill, failed, 0.30); else if (mod(flag, 4.0) > 0.5) fill = mix(fill, accent, 0.30);
      cover = clear_ > 0.5 ? 0.10 : 1.0;
    }
    vec4 half_ = vec4(${INK.round}, ${INK.between}, ${INK.over}, ${INK.crease}) * scale * 0.5;
    vec4 full = vec4(0.0); vec4 thin = vec4(0.0); float many = 0.0; float all_ = 0.0; float mark = 0.0;
    for (int y = -REACH; y <= REACH; y++) for (int x = -REACH; x <= REACH; x++) {
      vec2 at = vec2(float(x), float(y)); float d = length(at); vec2 there = vUv + at * dot_;
      vec4 e = texture2D(edge, there); float any_ = max(max(e.r, e.g), max(e.b, e.a));
      many += any_; all_ += 1.0;
      if (any_ < 0.5) continue;
      full = max(full, e * (1.0 - smoothstep(half_ - 0.5, half_ + 0.5, vec4(d))));
      thin = max(thin, e * (1.0 - smoothstep(half_ * 0.45 - 0.5, half_ * 0.45 + 0.5, vec4(d))));
      if (e.r + e.g > 0.5 && d < half_.r * 1.5 + 0.7) { float f = mod(floor(texture2D(colour, there).a + 0.5), 4.0); float g = mod(floor(texture2D(colour, there + vec2(dot_.x, 0.0)).a + 0.5), 4.0); float h = mod(floor(texture2D(colour, there + vec2(0.0, dot_.y)).a + 0.5), 4.0); mark = max(mark, max(f, max(g, h))); }
    }
    float crowd = smoothstep(0.30, 0.62, many / all_); // where lines stand close they become thinner and paler, or they would run into one black patch
    vec4 lines = mix(full, thin * 0.8, crowd) * vec4(1.0, 0.92, 0.85, 0.62);
    float dark = max(max(lines.r, lines.g), max(lines.b, lines.a));
    vec3 ink = mark > 1.5 ? failed : mark > 0.5 ? accent : INK;
    if (clear_ > 0.5) { dark *= mark > 0.5 ? 0.9 : 0.30; float a = max(cover, dark); if (a < 0.004) discard; gl_FragColor = vec4(mix(fill, ink, dark / a), a); }
    else gl_FragColor = vec4(mix(fill, ink, dark), 1.0);
    #ifdef DEEP
      gl_FragDepth = w.w > 0.0 ? clamp((far_ - near_ * far_ * w.w) / (far_ - near_), 0.0, 1.0) : 1.0;
    #endif
  }`;

/** Whether the card can keep the figures: they need numbers finer than colours have. */
export const canInk = (renderer) => Boolean(renderer.getContext().getExtension?.("EXT_color_buffer_float"));

/** {bodies(pieces), leads(group), draw(camera), cutBy(plane), dispose}: draws into whatever the renderer is set to. ``pieces``: [{mesh, unit, look, glass, clear}] as the 3D view has them. */
export function inker(renderer, scene, theme) {
  const size = new THREE.Vector2(); let target = null; let found = null; const own = new Map(); const numbers = new Map();
  const srgb = (c) => new THREE.Vector3(...c.clone().convertLinearToSRGB().toArray());
  const shared = { what: { value: null }, colour: { value: null }, dot_: { value: new THREE.Vector2() } };
  const white = new THREE.DataTexture(new Uint8Array([255, 255, 255, 255]), 1, 1); white.needsUpdate = true;
  const seek = new FullScreenQuad(new THREE.ShaderMaterial({ uniforms: { ...shared }, vertexShader: quad, fragmentShader: find, depthTest: false, depthWrite: false, toneMapped: false }));
  const put = (clear) => new FullScreenQuad(new THREE.ShaderMaterial({ defines: clear ? { REACH: 2 } : { REACH: 2, DEEP: "" }, vertexShader: quad, fragmentShader: lay, toneMapped: false, transparent: clear, depthTest: false, depthWrite: !clear, depthFunc: THREE.AlwaysDepth,
    uniforms: { ...shared, edge: { value: null }, scale: { value: 1 }, deep: { value: 0.5 }, paper: { value: srgb(theme.paper) }, accent: { value: srgb(theme.accent) }, failed: { value: srgb(theme.failed) }, clear_: { value: clear ? 1 : 0 }, near_: { value: 0.05 }, far_: { value: 200 } } }));
  const solid = put(false); const glass = put(true); solid.material.depthTest = true; // a depth is written only where it is also tested
  let fine = 1; let pieces = []; let wires = null; let plane = null; let hover = null;
  const lamps = [];
  const room = () => {
    renderer.getDrawingBufferSize(size);
    if (target && target.width === size.x && target.height === size.y) return;
    target?.depthTexture?.dispose(); target?.dispose(); found?.dispose();
    const near = { minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter };
    target = new THREE.WebGLRenderTarget(size.x, size.y, { count: 2, type: THREE.FloatType, depthTexture: new THREE.DepthTexture(size.x, size.y, THREE.FloatType), ...near });
    found = new THREE.WebGLRenderTarget(size.x, size.y, { depthBuffer: false, ...near });
    shared.colour.value = target.textures[0]; shared.what.value = target.textures[1]; shared.dot_.value.set(1 / size.x, 1 / size.y);
  };
  const inkOf = (p) => {
    let m = own.get(p);
    if (!m) {
      const g = p.mesh.geometry; const colours = Boolean(g.attributes.color) && p.look.vertexColors;
      if (!numbers.has(p.unit)) numbers.set(p.unit, numbers.size + 1);
      m = new THREE.ShaderMaterial({ ...figures, glslVersion: THREE.GLSL3, side: p.look.side, toneMapped: false, clipping: true, vertexColors: colours, defines: { ...(colours ? { INK_OWN: "" } : {}) },
        uniforms: { paint: { value: new THREE.Color() }, body: { value: numbers.get(p.unit) }, flag: { value: 0 }, print: { value: white }, printed: { value: 0 } } });
      m.fragmentShader = `layout(location = 0) out highp vec4 gOwn;\n#define gl_FragColor gOwn\n${m.fragmentShader}`;
      own.set(p, m);
    }
    const u = m.uniforms; const screen = p.look.emissiveMap; const map = screen || p.look.map;
    u.paint.value.copy(p.look.color); u.print.value = map || white; u.printed.value = screen ? 2 : map ? 1 : 0;
    u.flag.value = (p.ink?.bad ? FLAG.bad : p.ink?.chosen ? FLAG.chosen : 0) + (hover && p.unit === hover ? FLAG.near : 0) + (map ? FLAG.asIs : 0);
    m.clippingPlanes = plane ? [plane] : null;
    if (m.side !== p.look.side) { m.side = p.look.side; m.needsUpdate = true; } // the far sides of two bodies that touch lie in one place and would flicker; only a cut body shows them
    return m;
  };
  const step = (camera, layer, mats) => {
    const was = [scene.background, renderer.getRenderTarget(), renderer.getClearAlpha(), renderer.shadowMap.enabled, camera.layers.mask, scene.environment];
    const clear = renderer.getClearColor(new THREE.Color());
    for (const [p, m] of mats) { p.mesh.layers.enable(layer); p.mesh.material = m; }
    scene.background = null; renderer.shadowMap.enabled = false; camera.layers.set(layer); renderer.setClearColor(0x000000, 0);
    renderer.setRenderTarget(target); renderer.clear(); renderer.render(scene, camera);
    renderer.setRenderTarget(found); seek.render(renderer);
    for (const [p] of mats) { p.mesh.layers.disable(layer); p.mesh.material = p.wears ?? p.look; }
    [scene.background, , , renderer.shadowMap.enabled, camera.layers.mask] = was; renderer.setRenderTarget(was[1]); renderer.setClearColor(clear, was[2]);
  };
  const laid = (q, camera) => {
    const r = renderer.getPixelRatio() * weight(size.x / renderer.getPixelRatio()) * fine; const reach = Math.min(5, Math.ceil((INK.round * r) / 2 + 0.5)); const auto = renderer.autoClear;
    if (q.material.defines.REACH !== reach) { q.material.defines.REACH = reach; q.material.needsUpdate = true; }
    q.material.uniforms.edge.value = found.texture; q.material.uniforms.scale.value = r; q.material.uniforms.near_.value = camera.near; q.material.uniforms.far_.value = camera.far;
    renderer.autoClear = false; q.render(renderer); renderer.autoClear = auto;
  };
  return {
    /** A circuit board: many small things close together. The lines get finer and the fills keep their depth, or its chips are pale and flat. */
    small(on) { fine = on ? 0.68 : 1; for (const q of [solid, glass]) q.material.uniforms.deep.value = on ? 0.76 : 0.5; },
    bodies(all) { pieces = all; for (const m of own.values()) m.dispose(); own.clear(); numbers.clear(); },
    leads(groups) { wires = [groups].flat(); },
    hover(unit) { hover = unit; },
    cutBy(p) { plane = p; },
    draw(camera) {
      room();
      const there = (p) => { for (let o = p.mesh; o; o = o.parent) if (!o.visible) return false; return true; };
      const shown = pieces.filter(there); /* the green coat of a circuit board lets a little through and is still what one sees */ const see = (p) => p.clear || (p.look.transparent && p.look.opacity < 0.7 && !p.look.map);
      renderer.setRenderTarget(null); renderer.clear();
      step(camera, BODIES, shown.filter((p) => !see(p)).map((p) => [p, inkOf(p)]));
      laid(solid, camera);
      if (wires?.some((g) => g.children.length)) { // the leads lie in the drawing as themselves: their colour and the current in them is what one looks for
        for (const g of wires) g.traverse((o) => o.layers.enable(LEADS));
        scene.traverse((o) => { if (o.isLight && !lamps.includes(o)) { lamps.push(o); o.layers.enable(LEADS); } });
        const was = [scene.background, camera.layers.mask, renderer.autoClear]; scene.background = null; camera.layers.set(LEADS); renderer.autoClear = false;
        renderer.render(scene, camera);
        [scene.background, camera.layers.mask, renderer.autoClear] = was;
      }
      const clear = shown.filter(see);
      if (clear.length) { step(camera, COVERS, clear.map((p) => [p, inkOf(p)])); laid(glass, camera); }
    },
    dispose() { target?.dispose(); found?.dispose(); white.dispose(); for (const m of own.values()) m.dispose(); for (const q of [seek, solid, glass]) { q.material.dispose(); q.dispose(); } },
  };
}
