// The two pictures on the glass: the keyboard of the design (its own layout) and a terminal that scrolls and answers.
import * as T from 'three';
const MONO = '"JetBrains Mono","DejaVu Sans Mono",Menlo,Consolas,monospace', SANS = '"Inter","DejaVu Sans","Segoe UI",sans-serif';
export const PW = 15.16, PD = 6.82; // the lit part of the screen, cm

// ---------------------------------------------------------------- keyboard, 2000 x 900
const COLS = [28, 156, 284, 412, 540, 668], RIGHT = [1212, 1340, 1468, 1595, 1723, 1851], ROWS = [28, 198, 368, 538, 708], KW = 121, KH = 163;
const L = [['Esc', ...'12345'], ['Tab', ...'qwert'], ['Ctrl', ...'asdfg'], ['Shift', ...'zxcvb']], R = [[...'67890', 'Del'], [...'yuiop', '|'], [...'hjkl;', 'Enter'], [...'nm,.', '▲', 'Shift']];
export const KEYS = {};
const key = (id, x, y, w = KW, h = KH) => { KEYS[id] ??= { x, y, w, h }; return [id, x, y, w, h]; };
const all = [];
L.forEach((r, j) => r.forEach((k, i) => all.push(key(k, COLS[i], ROWS[j])))); R.forEach((r, j) => r.forEach((k, i) => all.push(key(k, RIGHT[i], ROWS[j]))));
all.push(key('Fn', 28, 708), key('Alt', 156, 708), key('/', 284, 708), key(' ', 412, 708, 249), key('-', 668, 708), key('Copy', 800, 708, 193), key('Paste', 1000, 708, 193), ['', 1212, 708, 249, KH], key('~', 1468, 708), key('◀', 1595, 708), key('▼', 1723, 708), key('▶', 1851, 708));
const rr = (g, x, y, w, h, r) => { g.beginPath(); g.roundRect(x, y, w, h, r); };
export function keyboard(narrow = false) {
  const c = document.createElement('canvas'); const K = narrow ? 1.2 : 2; c.width = 2000 * K; c.height = 900 * K; const g = c.getContext('2d'); g.scale(K, K);
  g.fillStyle = 'rgba(3,6,11,.52)'; g.fillRect(0, 0, 2000, 900); g.textAlign = 'center'; g.textBaseline = 'middle';
  for (const [id, x, y, w, h] of all) {
    const hot = id === 'Ctrl' || id === 'Enter';
    rr(g, x + 3, y + 3, w - 6, h - 6, 18); g.fillStyle = hot ? 'rgba(255,120,60,.26)' : 'rgba(120,170,230,.085)'; g.fill();
    g.lineWidth = 3.5; g.strokeStyle = hot ? 'rgba(255,150,90,.95)' : 'rgba(170,210,255,.62)'; g.stroke();
    g.fillStyle = hot ? '#ffd9c2' : '#f2f8ff'; g.font = id.length > 1 ? `500 36px ${SANS}` : `500 62px ${SANS}`; if (id.trim()) g.fillText(id, x + w / 2, y + h / 2 + 3);
  }
  rr(g, 802, 31, 396, 668, 24); g.lineWidth = 3; g.strokeStyle = 'rgba(170,210,255,.38)'; g.stroke();
  const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; t.anisotropy = 16; return t;
}
/** Middle of a key on the lit glass, in cm from its middle: x to the right, z towards the typist. */
export const keyAt = (ch) => { const k = KEYS[ch === '\n' ? 'Enter' : ch] ?? KEYS[' ']; return [((k.x + k.w / 2) / 2000 - .5) * PW, ((k.y + k.h / 2) / 900 - .5) * PD, k.w / 2000 * PW, k.h / 900 * PD]; };

// ---------------------------------------------------------------- terminal, 38 x 9 letters: bigger than the design's 80 x 20, so that it reads from across a room
const C = { w: '#f6f9ff', d: '#b4c0d2', g: '#6df0a0', r: '#ff6457', o: '#ffb35e', b: '#7cc6ff' };
const TW = 49.5, TH = 94, X0 = 58, Y0 = 72, ROWN = 8;
/** Every letter as distances to its edge: sharp from near, from far and from the side. */
function atlas() {
  const F = 72, W = 56, H = 96, R = 10, N = 95, c = document.createElement('canvas'); c.width = W; c.height = H; const g = c.getContext('2d', { willReadFrequently: true }); g.font = `600 ${F}px ${MONO}`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillStyle = '#fff';
  const out = new Uint8Array(16 * W * 6 * H), INF = 1e9, L = Math.max(W, H), f = new Float64Array(L), v = new Int32Array(L), z = new Float64Array(L + 1);
  const line = (a, o, st, n) => { for (let q = 0; q < n; q++) f[q] = a[o + q * st]; let k = 0; v[0] = 0; z[0] = -INF; z[1] = INF; for (let q = 1; q < n; q++) { let s; do { const r = v[k]; s = (f[q] - f[r] + q * q - r * r) / (q - r) / 2; } while (s <= z[k] && --k > -1); k++; v[k] = q; z[k] = s; z[k + 1] = INF; } for (let q = 0, m = 0; q < n; q++) { while (z[m + 1] < q) m++; const r = v[m]; a[o + q * st] = f[r] + (q - r) ** 2; } };
  const edt = (a) => { for (let x = 0; x < W; x++) line(a, x, W, H); for (let y = 0; y < H; y++) line(a, y * W, 1, W); };
  for (let n = 0; n < N; n++) { g.clearRect(0, 0, W, H); g.fillText(String.fromCharCode(32 + n), W / 2, H / 2); const d = g.getImageData(0, 0, W, H).data, o = new Float64Array(W * H), i = new Float64Array(W * H);
    for (let p = 0; p < W * H; p++) { const a = d[p * 4 + 3] / 255; o[p] = a >= 1 ? 0 : a <= 0 ? INF : Math.max(0, .5 - a) ** 2; i[p] = a <= 0 ? 0 : a >= 1 ? INF : Math.max(0, a - .5) ** 2; } edt(o); edt(i);
    const X = (n % 16) * W, Y = Math.floor(n / 16) * H; for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) { const p = y * W + x; out[(Y + y) * 16 * W + X + x] = Math.round(255 * Math.min(1, Math.max(0, .5 - (Math.sqrt(o[p]) - Math.sqrt(i[p])) / (2 * R)))); } }
  const t = new T.DataTexture(out, 16 * W, 6 * H, T.RedFormat); t.minFilter = t.magFilter = T.LinearFilter; t.unpackAlignment = 1; t.needsUpdate = true; return t;
}
const NC = 40, NR = 10, KIND = 'wdgrob';
/** The pack seen from the screen's side: folded foil, its two tabs, its small protection board at the plug, its print. */
export function pack(i, f) {
  const W = 1734, H = 1272, c = document.createElement('canvas'); c.width = W; c.height = H; const g = c.getContext('2d'); if (i) { g.translate(W, H); g.rotate(Math.PI); } // read from the front in either half
  const X = (x, w) => i ? W - x - w : x, box = (x, y, w, h, r, fill, line, lw = 3) => { g.beginPath(); g.roundRect(X(x, w), i ? H - y - h : y, w, h, r); if (fill) { g.fillStyle = fill; g.fill(); } if (line) { g.lineWidth = lw; g.strokeStyle = line; g.stroke(); } };
  box(4, 4, W - 8, H - 8, 34, 'rgba(16,15,17,.34)', 'rgba(210,205,200,.75)', 6); // foil
  box(26, 26, W - 210, H - 52, 26, null, 'rgba(230,220,205,.30)', 4); box(4, 4, W - 8, 46, 20, 'rgba(120,118,120,.34)'); box(4, H - 50, W - 8, 46, 20, 'rgba(120,118,120,.34)'); // folded sides
  for (const y of [27, H - 27]) { g.strokeStyle = 'rgba(255,250,240,.35)'; g.lineWidth = 2; g.beginPath(); g.moveTo(20, y); g.lineTo(W - 20, y); g.stroke(); }
  box(W - 168, 16, 152, H - 32, 14, 'rgba(18,42,34,.93)', 'rgba(150,190,170,.5)', 3); // protection board
  for (const [y, s] of [[300, '+'], [760, '\u2212']]) { box(W - 330, y, 226, 120, 8, 'rgba(205,208,214,.95)', 'rgba(255,255,255,.8)', 3); for (const k of [0, 1, 2]) for (const l of [0, 1]) box(W - 150 + k * 16 - 0, y + 34 + l * 42, 8, 8, 4, 'rgba(90,92,98,.9)'); g.fillStyle = '#f3ead9'; g.font = `600 84px ${SANS}`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(s, X(W - 400, 0), i ? H - y - 60 : y + 60); }
  for (const [y, h, col] of [[90, 90, '#0e0f12'], [205, 60, '#0e0f12'], [470, 110, '#15161a'], [610, 44, '#8a6b4a'], [680, 44, '#8a6b4a'], [930, 90, '#0e0f12'], [1050, 44, '#8a6b4a'], [1120, 70, '#c9a24c']]) box(W - 130, y, 80, h, 6, col, 'rgba(255,255,255,.18)', 2);
  g.textAlign = 'left'; g.fillStyle = 'rgba(255,240,222,.82)'; const x0 = i ? 420 : 110, y0 = i ? 830 : 820; g.font = `700 150px ${SANS}`; g.fillText('BP42', x0, y0); g.font = `500 62px ${SANS}`; g.fillText(`Li-ion  ${f.pack_v} V  4250 mAh`, x0, y0 + 130); g.font = `500 50px ${SANS}`; g.fillText(`Charge to ${f.contact.limit_v} V at most`, x0, y0 + 215);
  const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; t.anisotropy = 16; return t;
}
export class Terminal {
  constructor() {
    this.data = new Uint8Array(NC * NR * 4); this.t = new T.DataTexture(this.data, NC, NR); this.t.minFilter = this.t.magFilter = T.NearestFilter;
    const col = [...KIND].map((k) => new T.Color(C[k]));
    this.material = new T.ShaderMaterial({ transparent: true, depthWrite: false, uniforms: { map: { value: atlas() }, cells: { value: this.t }, col: { value: col }, uO: { value: 1 }, uScroll: { value: 0 }, uCur: { value: new T.Vector4(0, 0, 1, 0) } },
      vertexShader: 'varying vec2 vP; void main(){ vP=vec2(uv.x*2000.,(1.-uv.y)*900.); gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }',
      fragmentShader: `varying vec2 vP; uniform sampler2D map,cells; uniform vec3 col[6]; uniform float uO,uScroll; uniform vec4 uCur;
        float box(vec2 p, vec2 b, float r){ vec2 q=abs(p)-b+r; return length(max(q,0.))+min(max(q.x,q.y),0.)-r; }
        void main(){ vec2 jx=dFdx(vP), jy=dFdy(vP); vec2 g=vec2((vP.x-${X0.toFixed(1)})/${TW.toFixed(1)}, (vP.y-uScroll-${(Y0 - TH / 2).toFixed(1)})/${TH.toFixed(1)}); vec2 id=floor(g); vec4 c=vec4(0.);
          vec2 cur=(g-vec2(uCur.x+.5,uCur.y+.5))*vec2(${TW.toFixed(1)},${TH.toFixed(1)}); float fwc=.5*(length(jx)+length(jy)); float cb=clamp(.5-box(cur,vec2(21.,41.),5.)/fwc,0.,1.)*uCur.z; vec2 pre=cur+vec2(${TW.toFixed(1)},0.); float hb=clamp(.5-box(pre,vec2(25.,45.),7.)/fwc,0.,1.)*uCur.w*.8;
          c=vec4(.18,.5,1.,hb); if(id.x>=0.&&id.y>=0.&&id.x<${NC}.&&id.y<${NR}.){ vec4 k=texelFetch(cells,ivec2(id),0); float ch=floor(k.r*255.+.5); if(ch>0.){ vec2 l=(fract(g)-.5)*vec2(${TW.toFixed(1)},${TH.toFixed(1)})*${(72 / 82).toFixed(4)}; vec2 at=vec2(mod(ch,16.),floor(ch/16.))*vec2(56.,96.)+vec2(28.,48.)+l; float d=(texture2D(map,at/vec2(896.,576.)).r-.5)*20.*${(82 / 72).toFixed(4)};
            vec2 e=vec2(texture2D(map,(at+vec2(1.,0.))/vec2(896.,576.)).r-texture2D(map,(at-vec2(1.,0.))/vec2(896.,576.)).r,texture2D(map,(at+vec2(0.,1.))/vec2(896.,576.)).r-texture2D(map,(at-vec2(0.,1.))/vec2(896.,576.)).r); float L=length(e); vec2 n=L>1e-4?e/L:vec2(.7071); float fw=max(.6,length(vec2(dot(n,jx),dot(n,jy))));
            float a=clamp(d/fw+.62,0.,1.); vec3 q=col[int(k.g*255.+.5)]*.78; c=vec4(mix(c.rgb,q,a),max(c.a,a)); } }
          c=vec4(mix(c.rgb,vec3(.78,.88,1.)*.76,cb),max(c.a,cb)); if(c.a*uO<.003) discard; gl_FragColor=vec4(c.rgb,c.a*uO); }` });
    this.lines = []; this.line = ''; this.queue = []; this.wait = 0; this.fresh = 0; this.blink = 0; this.scroll = 0; this.busy = 0; this.wide = .3; this.tall = .2; this.head = 0; this.pane = .5; this.dirty = true;
  }
  /** Wipes the glass and starts at its foot, close to the hinge. */
  sweep() { const last = this.lines.at(-1); this.lines = [...Array(ROWN - 1).fill([]), last && last[0]?.[1] === 'deck' ? last : [['d', '']]]; this.queue.length = 0; this.dirty = true; }
  say(...ls) { this.queue.push(...ls); }
  put(l) { this.lines.push(l); if (this.lines.length > 60) this.lines.shift(); this.scroll = 1; this.busy = 2.6; this.dirty = true; }
  type(ch) { if (ch === '\b') this.line = this.line.slice(0, -1); else if (this.line.length < 28) this.line += ch; this.fresh = 1; this.busy = 2.6; this.dirty = true; }
  enter() { const l = this.line.trim(); this.put([['g', 'deck'], ['d', ' $ '], ['w', this.line]]); this.line = ''; return l; }
  /** Where the next letter lands, cm from the middle of the lit glass. */
  cursor() { const n = Math.min(this.lines.length, ROWN); return [((X0 + TW / 2 + (7 + this.line.length) * TW) / 2000 - .5) * PW, ((Y0 + n * TH) / 900 - .5) * PD]; }
  update(dt) {
    if (this.queue.length && (this.wait -= dt) <= 0) { this.put(this.queue.shift()); this.wait = .15; }
    this.blink += dt; this.fresh = Math.max(0, this.fresh - dt * 3); this.scroll = Math.max(0, this.scroll - dt * 7); this.busy = Math.max(0, this.busy - dt); this.pane += ((this.busy > 0 ? .975 : .93) - this.pane) * Math.min(1, dt * 3.5);
    const seen = this.lines.slice(-ROWN), u = this.material.uniforms, s = this.scroll;
    u.uScroll.value = seen.length === ROWN ? s * s * (3 - 2 * s) * TH : 0; const b = this.blink % 1.1; u.uCur.value.set(7 + this.line.length, seen.length, Math.min(1, Math.max(0, b < .6 ? b * 12 : 1 - (b - .6) * 12)), this.line ? this.fresh : 0);
    if (this.dirty) { this.head = Math.max(0, seen.findIndex((l) => l.length)) * TH / 900; this.tall = (Y0 + (seen.length + .6) * TH) / 900; this.data.fill(0); this.wide = (X0 + TW * Math.max(9 + this.line.length, ...seen.map((l) => l.reduce((n, q) => n + q[1].length, 0)))) / 2000; [...seen, [['g', 'deck'], ['d', ' $ '], ['w', this.line]]].forEach((l, r) => { let x = 0; for (const [k, str] of l) for (const ch of str) { if (x < NC) { const o = (r * NC + x) * 4, n = ch.charCodeAt(0) - 32; this.data[o] = n > 0 && n < 95 ? n : 0; this.data[o + 1] = KIND.indexOf(k); this.data[o + 3] = 255; } x++; } }); this.t.needsUpdate = true; this.dirty = false; }
  }
}
