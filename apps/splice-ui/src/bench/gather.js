/**
 * A still picture is gathered: many pictures of the same moment, each shifted by a part of a point, averaged in 16-bit light. Edges, thin lines, print and soft shadows come out as in a
 * picture that was rendered, on a weak card too; it only takes a moment longer there. The first touch gives the moving picture back at once.
 */
import * as THREE from "three";
import { FullScreenQuad } from "three/examples/jsm/postprocessing/Pass.js";

/** Evenly spread places, the same ones every time: the n-th term of Halton's row to a base. */
export function halton(n, base) { let [f, r, i] = [1, 0, n]; while (i > 0) { f /= base; r += f * (i % base); i = Math.floor(i / base); } return r; }
/** The shift of the n-th picture in points of the screen, within ``wide`` points round the middle. */
export const shiftOf = (n, wide = 1.12) => [(halton(n + 1, 2) - 0.5) * wide, (halton(n + 1, 3) - 0.5) * wide];

const vertex = "varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }";
const light = "vec3 toLight(vec3 c) { return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c)); }";

/** {add(n), show(), dispose()}: ``add`` takes what the renderer has just drawn on the canvas into the average as its n-th picture (from 0). */
export function gatherer(renderer) {
  let seen = null; let sum = null; const size = new THREE.Vector2();
  const take = new FullScreenQuad(new THREE.ShaderMaterial({ uniforms: { seen: { value: null }, part: { value: 1 } }, transparent: true, depthTest: false, depthWrite: false, toneMapped: false, vertexShader: vertex, fragmentShader: `uniform sampler2D seen; uniform float part; varying vec2 vUv; ${light} void main() { gl_FragColor = vec4(toLight(texture2D(seen, vUv).rgb), part); }` }));
  // back to the screen's 8 bits, with a grain finer than one step of them, so that no even surface shows bands
  const give = new FullScreenQuad(new THREE.ShaderMaterial({ uniforms: { sum: { value: null } }, depthTest: false, depthWrite: false, toneMapped: false, vertexShader: vertex, fragmentShader: "uniform sampler2D sum; varying vec2 vUv; float grain(vec2 p) { return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715)))); } void main() { vec3 c = texture2D(sum, vUv).rgb; c = mix(c * 12.92, 1.055 * pow(max(c, vec3(0.0)), vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c)); gl_FragColor = vec4(c + (grain(gl_FragCoord.xy) - 0.5) / 255.0, 1.0); }" }));
  const clear = () => { seen?.dispose(); sum?.dispose(); seen = sum = null; };
  const onto = (target, quad) => { const auto = renderer.autoClear; const was = renderer.getRenderTarget(); renderer.autoClear = false; renderer.setRenderTarget(target); quad.render(renderer); renderer.setRenderTarget(was); renderer.autoClear = auto; };
  return {
    add(n) {
      renderer.getDrawingBufferSize(size);
      if (!sum || sum.width !== size.x || sum.height !== size.y) {
        clear(); seen = new THREE.FramebufferTexture(size.x, size.y); seen.minFilter = seen.magFilter = THREE.NearestFilter; seen.generateMipmaps = false;
        sum = new THREE.WebGLRenderTarget(size.x, size.y, { type: THREE.HalfFloatType, depthBuffer: false, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter });
      }
      renderer.setRenderTarget(null); renderer.copyFramebufferToTexture(seen); take.material.uniforms.seen.value = seen; take.material.uniforms.part.value = 1 / (n + 1); onto(sum, take);
    },
    show() { give.material.uniforms.sum.value = sum.texture; onto(null, give); },
    dispose() { clear(); take.material.dispose(); give.material.dispose(); take.dispose(); give.dispose(); },
  };
}
