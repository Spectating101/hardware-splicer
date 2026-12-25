/**
 * From the scene to the screen: light that spills, tones, and frames gathered over time so that no edge has steps, moving or still. The same for every scene.
 * `behind`: {uBack, uPx} for a scene with thick glass, which is drawn on layer 1 over the picture of what lies behind it. `film`: the harder tones of film, `corner`: how much the corners darken, `glow`: [strength, width, from which light on], `air`: {scene, deep, size}, what hangs in the air.
 */
import * as T from 'three';
import { FullScreenQuad } from 'three/examples/jsm/postprocessing/Pass.js';
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';

const VS = 'varying vec2 v; void main(){ v=uv; gl_Position=vec4(position.xy,0.,1.); }';
const halton = (i, b) => { let f = 1, r = 0; while (i > 0) { f /= b; r += f * (i % b); i = Math.floor(i / b); } return r; };
const [J, M, P] = [new T.Matrix4(), new T.Matrix4(), new T.Matrix4()];
export class Picture {
  constructor(gl, scene, cam, behind = null, { film = 0, corner = 0, glow = [.5, .55, .8], air = null, samples = 0 } = {}) {
    Object.assign(this, { gl, scene, cam, behind, n: 0, k: 0 });
    const rt = (depth = false) => new T.WebGLRenderTarget(4, 4, { type: T.HalfFloatType, depthBuffer: depth, minFilter: T.LinearFilter, magFilter: T.LinearFilter });
    this.raw = rt(true); this.raw.samples = samples; this.flat = samples ? rt() : this.raw; /* with several samples a point the drawing is resolved into a picture of its own before light spills over it */ this.raw.depthTexture = new T.DepthTexture(4, 4, T.UnsignedIntType); this.was = null; // how deep each point lies, so that it is found again in the picture before, and known to be another when something else stood there
    this.back = rt(); if (behind) behind.uBack.value = this.back.texture; this.his = [rt(), rt()];
    this.bloom = new UnrealBloomPass(new T.Vector2(4, 4), ...glow);
    const f = this.bloom.materialHighPassFilter; // a mirrored lamp stays a glint, it never becomes a fireball
    f.fragmentShader = f.fragmentShader.replace(/vec4 texel = [^;]+;/, `vec2 e = 1. / vec2(textureSize(tDiffuse, 0)); vec4 texel = vec4(0.); for (int i = 0; i < 4; i++) { vec4 p = texture2D(tDiffuse, vUv + e * vec2(i % 2 == 0 ? -1. : 1., i < 2 ? -1. : 1.)); float m = max(p.r, max(p.g, p.b)); if (m > .9) p.rgb *= (.9 + (m - .9) / (1. + (m - .9) * 1.4)) / m; texel += p * .25; }`); // every point counts, or a thin bright line glows like a string of pearls
    this.mix = new T.ShaderMaterial({ depthTest: false, depthWrite: false, uniforms: { a: { value: null }, h: { value: null }, deep: { value: this.raw.depthTexture }, ago: { value: new T.Matrix4() }, w: { value: 0 }, hold: { value: 0 }, film: { value: film }, corner: { value: corner }, bright: { value: 1 }, fine: { value: samples ? 1 : 0 }, span: { value: new T.Vector2(cam.near, cam.far) }, px: { value: new T.Vector2() } }, vertexShader: VS, fragmentShader: `varying vec2 v; uniform sampler2D a,h,deep; uniform mat4 ago; uniform float w,hold,film,corner,bright,fine; uniform vec2 px,span;
      vec3 fit(vec3 x){ return (x*(x+.0245786)-.000090537)/(x*(.983729*x+.4329510)+.238081); }
      vec3 acesOf(vec3 c){ c*=1./.6; c=mat3(.59719,.07600,.02840,.35458,.90834,.13383,.04823,.01566,.83777)*c; return clamp(mat3(1.60475,-.10208,-.00327,-.53108,1.10813,-.07276,-.07367,-.00605,1.07602)*fit(c),0.,1.); }
      vec3 tone(vec3 c){ c*=bright*mix(1.,smoothstep(.8,.2*.799,length((v-.5)*(corner+.2))),step(.001,corner)); if(film>.5){ c=acesOf(c); return mix(c*12.92,1.055*pow(max(c,1e-5),vec3(.41667))-.055,step(.0031308,c)); } float x=min(c.r,min(c.g,c.b)), o=x<.08?x-6.25*x*x:.04; c-=o; float p=max(c.r,max(c.g,c.b)); if(p>=.76){ float d=.24, n=1.-d*d/(p+d-.76); c*=n/p; float g=1.-1./(.15*(p-n)+1.); c=mix(c,vec3(n),g); } c=max(c,0.); return mix(c*12.92,1.055*pow(max(c,1e-5),vec3(.41667))-.055,step(.0031308,c)); }
      float away(float z){ return span.x*span.y/(span.y-z*(span.y-span.x)); }
      vec3 at(vec2 o){ return tone(texture2D(a,v+o*px).rgb); }
      void main(){ vec3 c=at(vec2(0.)); float far0=away(texture2D(deep,v).r); if(w<=0.){ gl_FragColor=vec4(c,far0); return; } vec2 o=v; float k=w, was=far0, most=far0;
        if(hold<.5){ float z=1., zz=0.; for(int i=0;i<5;i++){ vec2 e=i==0?vec2(0.):i==1?vec2(1.,1.):i==2?vec2(-1.,1.):i==3?vec2(1.,-1.):vec2(-1.,-1.); float y=texture2D(deep,v+e*px).r; z=min(z,y); zz=max(zz,y); } vec4 b=ago*vec4(vec3(v,z)*2.-1.,1.); far0=away(z); was=b.w*far0; most=was*away(zz)/far0; o=b.xy/b.w*.5+.5; if(o.x<0.||o.y<0.||o.x>1.||o.y>1.) k=0.; }
        vec4 old=texture2D(h,o); vec3 q=old.rgb; if(hold<.5) k*=1.-smoothstep(.006,.02,max(was-old.a,old.a-most)/was);
        if(hold<.5){ vec3 n=at(vec2(0.,1.)),s=at(vec2(0.,-1.)),e=at(vec2(1.,0.)),b=at(vec2(-1.,0.)); vec3 lo=min(c,min(min(n,s),min(e,b))), hi=max(c,max(max(n,s),max(e,b))); vec3 q1=clamp(q,lo,hi); float odd=clamp(dot(abs(q-q1),vec3(2.4))-.03,0.,1.); c=mix(c,c*.34+(n+s+e+b)*.165,odd*(fine>.5?.25:1.)); k*=1.-.92*odd; q=q1; }
        gl_FragColor=vec4(mix(c,q,k),far0); }` });
    this.out = new T.ShaderMaterial({ depthTest: false, depthWrite: false, uniforms: { a: { value: null }, s: { value: 0 }, far: { value: 0 }, much: { value: 0 }, px: this.mix.uniforms.px }, vertexShader: VS, fragmentShader: `varying vec2 v; uniform sampler2D a; uniform float s,far,much; uniform vec2 px; float r(vec2 p){ return fract(52.9829189*fract(dot(p,vec2(.06711056,.00583715)))); }
      void main(){ vec2 p=gl_FragCoord.xy+s*5.588238; float d=r(p)+r(p+vec2(47.,17.))-1.; vec4 m=texture2D(a,v); vec3 c=m.rgb;
        if(much>0.){ float o=smoothstep(far,far*1.3,m.a)*much; if(o>.01){ float w=1.; for(int i=0;i<14;i++){ float t=float(i)*2.4; float g=sqrt((float(i)+.5)/14.)*5.5*o; vec4 q=texture2D(a,v+vec2(cos(t),sin(t))*g*px); float k=step(far,q.a); c+=q.rgb*k; w+=k; } c/=w; } }
        gl_FragColor=vec4(c+d/255.,1.); }` });
    this.copy = new T.ShaderMaterial({ depthTest: false, depthWrite: false, uniforms: { a: { value: this.raw.texture } }, vertexShader: VS, fragmentShader: 'varying vec2 v; uniform sampler2D a; void main(){ gl_FragColor=texture2D(a,v); }' });
    this.q = new FullScreenQuad(this.mix);
    /* air: {scene, deep, size}: what hangs in the air, drawn at half size against the depth of the room and laid over it */
    this.air = air; if (air) { this.thin = rt(); air.deep.value = this.raw.depthTexture; this.over = new T.ShaderMaterial({ depthTest: false, depthWrite: false, transparent: true, blending: T.CustomBlending, blendSrc: T.OneFactor, blendDst: T.OneFactor, uniforms: { a: { value: this.thin.texture }, px: { value: new T.Vector2() } }, vertexShader: VS, fragmentShader: 'varying vec2 v; uniform sampler2D a; uniform vec2 px; void main(){ vec3 c=texture2D(a,v).rgb*.4; for(int i=0;i<4;i++){ vec2 o=vec2(float(i&1)*2.-1.,float(i>>1)*2.-1.); c+=texture2D(a,v+o*px*.75).rgb*.15; } gl_FragColor=vec4(c,1.); }' }); }
  }
  /** What light spills is reckoned at this part of the size: it is soft anyway, and costs a third of the whole. */
  spill(part) { this.thrift = part; }
  /** So many samples a point, where the window is small enough for the card: moving things keep clean edges, of which the picture before knows nothing. */
  fine(samples) { if (this.raw.samples !== samples) { this.raw.samples = samples; this.raw.dispose(); this.n = 0; this.mix.uniforms.fine.value = samples ? 1 : 0; } }
  size(w, h, ratio, oy) { const W = Math.round(w * ratio), H = Math.round(h * ratio); Object.assign(this, { w, h, ratio, oy }); this.raw.setSize(W, H); if (this.flat !== this.raw) this.flat.setSize(W, H); this.back.setSize(this.behind ? W : 4, this.behind ? H : 4); if (this.air) { const s = this.fine ? 1 : 2; this.thin.setSize(W / s, H / s); this.over.uniforms.px.value.set(s / W, s / H); this.air.size.value.set(s / W, s / H); } this.behind?.uPx.value.set(1 / W, 1 / H); this.his.forEach((r) => r.setSize(W, H)); this.bloom.setSize(Math.ceil(W * (this.thrift ?? 0.5)), Math.ceil(H * (this.thrift ?? 0.5))); this.mix.uniforms.px.value.set(1 / W, 1 / H); this.n = 0; this.was = null; }
  /** quick: how many dots something in it flies; moved: how many dots the picture shifted since the last frame; still: nothing at all moves, so frames can be gathered. */
  paint(moved, still, quick = 0) {
    const { gl, q, mix, out, cam } = this; if (still && !this.held) this.n = 1; this.held = still; if (still && this.n >= 48) return; this.k = (this.k + 1) % 32;
    cam.setViewOffset(this.w, this.h, (halton(this.k + 1, 2) - .5) / this.ratio, this.oy + (halton(this.k + 1, 3) - .5) / this.ratio, this.w, this.h);
    cam.updateMatrixWorld(); const jittered = J.multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse.copy(cam.matrixWorld).invert()); const straight = () => { cam.setViewOffset(this.w, this.h, 0, this.oy, this.w, this.h); return P.multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse); };
    const tm = gl.toneMapping; gl.toneMapping = T.NoToneMapping; gl.setRenderTarget(this.raw); gl.render(this.scene, cam);
    if (this.behind) { q.material = this.copy; gl.setRenderTarget(this.back); q.render(gl); // what lies behind the thick glass
    gl.setRenderTarget(this.raw); if (this.flat !== this.raw) { this.copy.uniforms.a.value = this.back.texture; const c = gl.autoClear; gl.autoClear = false; q.render(gl); gl.autoClear = c; this.copy.uniforms.a.value = this.raw.texture; } /* the card has let go of what it had resolved: it gets it back */ const ac = gl.autoClear; const bg = this.scene.background; this.scene.background = null; gl.autoClear = false; cam.layers.set(1); gl.render(this.scene, cam); cam.layers.set(0); this.scene.background = bg; gl.autoClear = ac; }
    if (this.air) { const ac = gl.autoClear; gl.setRenderTarget(this.thin); gl.setClearColor(0, 0); gl.clear(); gl.autoClear = false; gl.render(this.air.scene, cam); q.material = this.over; gl.setRenderTarget(this.raw); q.render(gl); gl.autoClear = ac; }
    if (this.flat !== this.raw) { q.material = this.copy; gl.setRenderTarget(this.flat); q.render(gl); }
    this.bloom.render(gl, null, this.flat); gl.toneMapping = tm;
    const u = mix.uniforms; u.a.value = this.flat.texture; u.h.value = this.his[0].texture; u.hold.value = +still; u.bright.value = gl.toneMappingExposure; u.w.value = this.n === 0 ? 0 : still ? this.n / (this.n + 1) : T.MathUtils.lerp(.9, .84, T.MathUtils.clamp((moved - .6) / 12, 0, 1)); if (!still && quick > 1 && this.raw.samples) u.w.value = Math.min(u.w.value, Math.max(.3, .9 - quick * .06)); this.n++;
    u.ago.value.copy(this.was ?? jittered).multiply(M.copy(jittered).invert()); (this.was ??= new T.Matrix4()).copy(straight());
    q.material = mix; gl.setRenderTarget(this.his[1]); q.render(gl); this.his.reverse();
    q.material = out; out.uniforms.a.value = this.his[0].texture; out.uniforms.s.value = still ? 0 : this.k; gl.setRenderTarget(null); q.render(gl);
    cam.setViewOffset(this.w, this.h, 0, this.oy, this.w, this.h);
  }
  focus(far, much) { this.out.uniforms.far.value = far; this.out.uniforms.much.value = much; }
  dispose() { if (this.flat !== this.raw) this.flat.dispose(); this.thin?.dispose(); this.over?.dispose(); this.raw.depthTexture.dispose(); for (const t of [this.raw, this.back, ...this.his]) t.dispose(); for (const m of [this.mix, this.out, this.copy]) m.dispose(); this.bloom.dispose(); this.q.dispose(); }
}
