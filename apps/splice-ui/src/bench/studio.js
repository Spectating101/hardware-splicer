/**
 * The stage a model stands on, the same for every project: a photographer's room of soft light panels that metal and glass can mirror, one key light with a soft
 * shadow, a contact shadow where the thing touches the table, and shade in the corners. Drawn only when something moves.
 */
import * as THREE from "three";
import { EffectComposer, EffectPass, RenderPass, SMAAEffect, SMAAPreset, BloomEffect, ToneMappingEffect, ToneMappingMode } from "postprocessing";
import { gatherer, shiftOf } from "./gather.js";
import { N8AOPostPass } from "n8ao";
import { HorizontalBlurShader } from "three/examples/jsm/shaders/HorizontalBlurShader.js";
import { VerticalBlurShader } from "three/examples/jsm/shaders/VerticalBlurShader.js";

/** Light panels in a grey room, as a mirror ball would see them. */
function room(renderer) {
  const scene = new THREE.Scene();
  const wall = new THREE.Mesh(new THREE.BoxGeometry(20, 12, 20), new THREE.MeshBasicMaterial({ color: new THREE.Color(0.62, 0.64, 0.67), side: THREE.BackSide }));
  scene.add(wall);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(20, 20), new THREE.MeshBasicMaterial({ color: new THREE.Color(0.5, 0.5, 0.5) }));
  floor.rotation.x = -Math.PI / 2; floor.position.y = -5.9;
  scene.add(floor);
  const panel = (w, h, power, x, y, z, warm = 0) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(power * (1 + warm), power, power * (1 - warm)), side: THREE.DoubleSide }));
    m.position.set(x, y, z); m.lookAt(0, 0, 0); scene.add(m);
  };
  panel(7, 3.6, 8.5, -6, 5.2, 1.5, 0.03);
  panel(3, 8, 5, 8.5, 2, 1.5, -0.05);
  panel(8, 0.9, 6.5, 2, 5.6, -5.5, 0);
  panel(2, 5, 3, -8.5, 1, -4, 0.04);
  panel(5, 1.6, 2.4, 3, 4.6, 7.5, 0);
  const pmrem = new THREE.PMREMGenerator(renderer);
  const map = pmrem.fromScene(scene, 0.012, 0.1, 60).texture;
  scene.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); });
  pmrem.dispose();
  return map;
}

/** What touches the table darkens it: the model seen from below, blurred. */
function contact(renderer, size, N) {
  const make = () => { const t = new THREE.WebGLRenderTarget(N, N, { type: THREE.HalfFloatType }); t.texture.generateMipmaps = false; return t; };
  const a = make(), b = make();
  const group = new THREE.Group();
  const plate = new THREE.PlaneGeometry(size, size).rotateX(Math.PI / 2);
  const shade = new THREE.Mesh(plate, new THREE.MeshBasicMaterial({ map: a.texture, transparent: true, opacity: 0.62, depthWrite: false, toneMapped: false }));
  shade.renderOrder = -1; shade.scale.y = -1;
  const blurred = new THREE.Mesh(plate, null); blurred.visible = false;
  const eye = new THREE.OrthographicCamera(-size / 2, size / 2, size / 2, -size / 2, 0, 1.6);
  eye.rotation.x = Math.PI / 2;
  group.add(shade, blurred, eye);
  const deep = new THREE.MeshDepthMaterial({ side: THREE.DoubleSide, depthTest: false, depthWrite: false, blending: THREE.MaxEquation ? THREE.CustomBlending : THREE.NormalBlending, blendEquation: THREE.MaxEquation, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor });
  deep.onBeforeCompile = (s) => { s.fragmentShader = s.fragmentShader.replace("gl_FragColor = vec4( vec3( 1.0 - fragCoordZ ), opacity );", "float near = pow(1.0 - fragCoordZ, 2.2); gl_FragColor = vec4( vec3( 0.0 ), near );"); };
  const h = new THREE.ShaderMaterial(HorizontalBlurShader), v = new THREE.ShaderMaterial(VerticalBlurShader);
  h.depthTest = v.depthTest = false;
  const blur = (by) => {
    blurred.visible = true;
    blurred.material = h; h.uniforms.tDiffuse.value = a.texture; h.uniforms.h.value = by / 256; renderer.setRenderTarget(b); renderer.render(blurred, eye);
    blurred.material = v; v.uniforms.tDiffuse.value = b.texture; v.uniforms.v.value = by / 256; renderer.setRenderTarget(a); renderer.render(blurred, eye);
    blurred.visible = false;
  };
  return {
    group,
    /** ``only``: draws it from the model alone; everything else steps out of the way for a moment. */
    update(scene, hide) {
      const seen = hide.map((o) => [o, o.visible]); hide.forEach((o) => { o.visible = false; });
      shade.visible = false;
      const was = [scene.background, scene.overrideMaterial, renderer.getClearAlpha(), renderer.shadowMap.enabled];
      scene.background = null; scene.overrideMaterial = deep; renderer.setClearAlpha(0); renderer.shadowMap.enabled = false;
      renderer.setRenderTarget(a); renderer.clear(); renderer.render(scene, eye);
      [scene.background, scene.overrideMaterial] = was;
      blur(2.4); blur(1.0);
      renderer.setRenderTarget(null); renderer.setClearAlpha(was[2]); renderer.shadowMap.enabled = was[3];
      shade.visible = true; seen.forEach(([o, on]) => { o.visible = on; });
    },
    cutBy(plane) { deep.clippingPlanes = [plane]; },
    dispose() { a.dispose(); b.dispose(); plate.dispose(); shade.material.dispose(); deep.dispose(); h.dispose(); v.dispose(); },
  };
}

/** No graphics card: the processor draws every point itself, and must be spared all that is only finish. */
export function drawnBySoftware(name) {
  if (name === undefined) {
    const gl = document.createElement("canvas").getContext("webgl2");
    const told = gl?.getExtension("WEBGL_debug_renderer_info");
    name = gl ? String(gl.getParameter(told ? told.UNMASKED_RENDERER_WEBGL : gl.RENDERER)) : "";
    gl?.getExtension("WEBGL_lose_context")?.loseContext();
  }
  return /swiftshader|llvmpipe|softpipe|software|basic render/i.test(name);
}

/** {renderer, scene, camera, render, resize, shadows, floorAt, dispose}. ``plain``: a small or slow screen gets the light without the finer shade. */
export function studio(el, theme, { plain = false } = {}) {
  const slow = drawnBySoftware();
  plain ||= slow;
  const renderer = new THREE.WebGLRenderer({ antialias: plain && !slow, stencil: true, powerPreference: "high-performance" });
  const own = window.devicePixelRatio || 1;
  const moving = Math.max(1, Math.min(own, 2)); // never coarser than the screen itself
  const fineFor = (w, h) => slow ? moving : Math.min(Math.max(own, 2), Math.max(own, Math.sqrt(9e6 / Math.max(1, w * h)))); // at rest twice as fine, as far as the card has room for it; without a card the shifted pictures alone make it smooth
  renderer.setPixelRatio(moving);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.localClippingEnabled = true;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = slow ? THREE.PCFShadowMap : THREE.VSMShadowMap;
  renderer.shadowMap.autoUpdate = false;
  renderer.setClearColor(theme.bg, 1);
  const scene = new THREE.Scene();
  scene.background = theme.bg.clone();
  const env = room(renderer);
  scene.environment = env;
  scene.environmentIntensity = 0.72;
  const key = new THREE.DirectionalLight(0xfff3e2, 3.0); // low from the left: whatever stands up throws a shadow and catches light on its edge
  key.position.set(-9, 6.2, 3.6);
  key.castShadow = true;
  key.shadow.mapSize.setScalar(slow ? 1024 : plain ? 2048 : 4096);
  key.shadow.radius = 5;
  key.shadow.blurSamples = 16;
  key.shadow.normalBias = 0.006;
  key.shadow.bias = -0.0002;
  Object.assign(key.shadow.camera, { left: -5.4, right: 5.4, top: 5.4, bottom: -5.4, near: 1, far: 26 });
  const rim = new THREE.DirectionalLight(0xdfe9ff, 0.7);
  rim.position.set(7, 5, -7);
  scene.add(key, rim);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(80, 80), new THREE.ShadowMaterial({ opacity: 0.16 }));
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  floor.renderOrder = -2;
  scene.add(floor);
  const touch = contact(renderer, 16, slow ? 256 : 1024);
  scene.add(touch.group);
  const camera = new THREE.PerspectiveCamera(30, 1, 0.05, 200);

  let composer = null, ao = null, shine = null;
  if (!plain) {
    composer = new EffectComposer(renderer, { frameBufferType: THREE.HalfFloatType, multisampling: Math.min(4, renderer.capabilities.maxSamples), stencilBuffer: true });
    composer.addPass(new RenderPass(scene, camera));
    ao = new N8AOPostPass(scene, camera, 1, 1);
    Object.assign(ao.configuration, { aoRadius: 0.17, distanceFalloff: 0.5, intensity: 3.4, gammaCorrection: false, accumulate: false });
    ao.setQualityMode("Medium");
    composer.addPass(ao);
    shine = new EffectPass(camera, new BloomEffect({ luminanceThreshold: 1.05, luminanceSmoothing: 0.2, intensity: 0.9, radius: 0.62, mipmapBlur: true })); // only while something glows
    shine.enabled = false;
    composer.addPass(shine);
    const last = new EffectPass(camera, new SMAAEffect({ preset: SMAAPreset.HIGH }), new ToneMappingEffect({ mode: ToneMappingMode.NEUTRAL })); last.dithering = true;
    composer.addPass(last);
    renderer.toneMapping = THREE.NoToneMapping;
  } else renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.toneMappingExposure = 1;

  const average = gatherer(renderer); const MOST = slow ? 8 : 16; const lamp = key.position.clone(); const nudge = new THREE.Vector3();
  let [wide, high, gathered, eased] = [1, 1, 0, false]; let shifted = null;
  const paint = () => { if (composer) composer.render(0); else renderer.render(scene, camera); };
  const size = (ratio) => { if (renderer.getPixelRatio() !== ratio) renderer.setPixelRatio(ratio); renderer.setSize(wide, high); composer?.setSize(wide, high); };
  /** Shifts the picture by a part of a point, over whatever shift it has already; ``null`` takes it back. */
  const aim = (by) => {
    if (shifted) { if (shifted.was) camera.setViewOffset(...shifted.was); else camera.clearViewOffset(); shifted = null; }
    if (!by) return;
    const v = camera.view?.enabled ? camera.view : null; shifted = { was: v && [v.fullWidth, v.fullHeight, v.offsetX, v.offsetY, v.width, v.height] };
    const r = renderer.getPixelRatio(); camera.setViewOffset(wide, high, (v?.offsetX ?? 0) + by[0] / r, (v?.offsetY ?? 0) + by[1] / r, wide, high);
  };
  let whole = true; const shade = (on) => { if (ao && on !== whole) { whole = on; ao.setQualityMode(on ? "Medium" : "Performance"); } };
  const settle = () => { aim(null); key.position.copy(lamp); key.shadow.radius = 5; key.shadow.blurSamples = 16; if (!slow) renderer.shadowMap.needsUpdate = true; };
  renderer.domElement.dataset.way = slow ? "light" : plain ? "plain" : "full";
  return {
    renderer, scene, camera, floor, key, slow, plain,
    /** The card is slow: while something moves the shade in the corners is reckoned with fewer samples. Sharpness is never taken away; at rest everything is there again. */
    lighten() { if (ao) { eased = true; shade(false); } renderer.domElement.dataset.way = "light"; },
    /** What the owner of the picture calls while something moves. */
    render() { if (gathered) { gathered = 0; size(moving); settle(); shade(!eased); } paint(); renderer.domElement.dataset.gathered = ""; },
    /** At rest: one more picture into the average, true when it is complete. The lamp moves a little each time, and so the edges of its shadows become soft. */
    gather() {
      if (gathered >= MOST) return true;
      if (!gathered) { size(fineFor(wide, high)); shade(true); if (!slow) { key.shadow.radius = 1.5; key.shadow.blurSamples = 5; } } // the many lamps make them soft, not the blur
      aim(shiftOf(gathered));
      if (!slow) { const [x, y] = shiftOf(gathered * 7 + 3, 1); key.position.copy(lamp).add(nudge.set(x * 0.9, y * 0.5, -x * 0.6)); renderer.shadowMap.needsUpdate = true; }
      paint(); average.add(gathered); average.show(); gathered += 1;
      if (gathered === MOST) settle();
      renderer.domElement.dataset.gathered = `${gathered}/${MOST}`; return gathered >= MOST;
    },
    resize(w, h) { wide = w; high = h; gathered = 0; size(moving); camera.aspect = w / h; camera.updateProjectionMatrix(); },
    /** While leads are shown the room is darker, so that they are what is seen. */
    dim(on) { scene.environmentIntensity = on ? 0.56 : 0.72; key.intensity = on ? 2.4 : 3.0; rim.intensity = on ? 0.5 : 0.7; },
    /** Something glows: the room steps further back, and bright things get a little bloom. */
    glow(on) { if (shine) shine.enabled = on; },
    /** A tall thing is lit from higher up, or its shadow would leave the picture. ``tall``: its height against its width. */
    lamp(tall) { lamp.y = 6.2 + 10 * Math.min(1, Math.max(0, tall - 0.6)); key.position.copy(lamp); },
    cutBy(plane) { touch.cutBy(plane); },
    /** After anything has moved: where the lamp's shadow falls, and where the thing touches the table. */
    shadows(hide = []) { renderer.shadowMap.needsUpdate = true; touch.update(scene, [floor, ...hide]); },
    floorAt(y) { floor.position.y = y; touch.group.position.y = y + 0.002; },
    dispose() { average.dispose(); composer?.dispose(); touch.dispose(); env.dispose(); floor.geometry.dispose(); floor.material.dispose(); renderer.dispose(); renderer.domElement.remove(); },
  };
}

/** The look of clear glass on a cover, without a second drawing of everything behind it: seen edge-on it mirrors, seen straight it is hardly there. ``much``: how much of it is left, ``rim``: how strongly its edges show. */
export function glassOf(much = 0.02, rim = 0.42, colour = 0x0c0f12) { // a dark body: what is left of it is its mirror, and no haze lies over what is behind
  const m = new THREE.MeshPhysicalMaterial({ color: colour, roughness: 0.04, metalness: 0, transparent: true, opacity: 1, depthWrite: false, side: THREE.FrontSide });
  const body = m.userData.body = { value: much }; const lifted = m.userData.lifted = { value: 0 }; // a cover lifted off is seen as the pane it is
  m.defines = { ...m.defines, HS_EDGE: rim.toFixed(4) };
  m.onBeforeCompile = (s) => { s.uniforms.hsBody = body; s.uniforms.hsLifted = lifted; s.fragmentShader = "uniform float hsBody, hsLifted;\n" + s.fragmentShader.replace("#include <opaque_fragment>", "float edge = pow(1.0 - abs(dot(normalize(vViewPosition), normal)), 5.0); diffuseColor.a = hsBody + HS_EDGE * edge; outgoingLight = mix(outgoingLight, vec3(0.86, 0.9, 0.93), hsLifted);\n#include <opaque_fragment>"); };
  m.customProgramCacheKey = () => `hs-glass-${rim}`;
  return m;
}
