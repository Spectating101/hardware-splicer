// How the mirror moves: a line by line copy of the controller's own planner (firmware/flying_light/core.h: Axis, aim, halt, nod, landsLow) and of the
// simulator's belts (sim/simhost.cpp). Degrees and milliseconds. check_motion.py runs both side by side.
export const SEG = 10, AHEAD = 16, V_MAX = 80, A_MAX = 240, A_STOP = 600, PAN_MAX = 170, UP_MIN = -35, UP_MAX = 60;
const PAN_STEPS = 200 * 16 * 12 / 360, UP_STEPS = 200 * 64 * 3 / 720, N = 16;
class Axis {
  constructor(p) { this.V = V_MAX; this.A = A_MAX; this.rest(p); }
  rest(p) { this.x = this.q = p; this.v = 0; this.h = Array(N).fill(p); this.sum = p * N; this.i = 0; this.quiet = N; }
  from(p, speed) { const d = speed * SEG / 1000; this.v = speed; this.x = p + d * (N - 1) / 2; this.sum = 0; this.i = 0; for (let j = 0; j < N; j++) { this.h[j] = this.x - d * (N - 1 - j); this.sum += this.h[j]; } this.quiet = 0; }
  next() {
    const dt = SEG / 1000, e = this.q - this.x, a = this.A * dt, go = a * (Math.sqrt(.25 + 2 * Math.abs(e) / (a * dt)) - .5), w = Math.min(this.V, go) * (e < 0 ? -1 : 1);
    this.v += Math.max(-a, Math.min(a, w - this.v)); this.x += this.v * dt;
    if (Math.abs(this.q - this.x) < 5e-4 && Math.abs(this.v) <= a * 1.01) { this.x = this.q; this.v = 0; }
    this.quiet = this.v !== 0 || this.x !== this.q ? 0 : Math.min(N, this.quiet + 1);
    this.sum += this.x - this.h[this.i]; this.h[this.i] = this.x; this.i = (this.i + 1) % N; return this.quiet === N ? this.q : this.sum / N;
  }
}
class Belt { constructor(x) { this.x = x; this.v = 0; } step(m, dt) { const w = 2 * Math.PI * 28, z = .08; this.v += (w * w * (m - this.x) - 2 * z * w * this.v) * dt; this.x += this.v * dt; } }
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
export class Mover {
  /** room: {hm, line, pts: [[x, y], ...]} for the rule about low light. */
  constructor(turn, rise, room) { this.a = new Axis(turn); this.e = new Axis(rise); this.room = room; this.plan = new Map(); this.t = 0; this.k = 0; for (let i = 0; i <= AHEAD; i++) this.plan.set(i, [turn, rise]); this.planned = AHEAD; this.stillSince = 0; this.ba = new Belt(turn); this.be = new Belt(rise); this.target = [turn, rise]; this.nod = 0; this.nodNow = 0; this.pulse = { last: 0, period: 0 }; this.held = false; this.stopped = false; }
  aim(turn, rise, ms = 0) {
    if (this.stopped) return; const q = [clamp(turn, -PAN_MAX, PAN_MAX), clamp(rise, UP_MIN, UP_MAX)], d = [Math.abs(q[0] - this.a.x), Math.abs(q[1] - this.e.x)], m = Math.max(...d);
    const rolling = Math.abs(this.a.v) > 2 || Math.abs(this.e.v) > 2, T = Math.max(.2, ms / 1000, m * 1.5 / V_MAX, Math.sqrt(m * 4.5 / A_MAX));
    [this.a, this.e].forEach((x, i) => { const hard = ms < 400 || rolling; x.V = hard ? V_MAX : Math.max(.5, 1.5 * d[i] / T); x.A = hard ? A_MAX : Math.max(2, 4.5 * d[i] / T / T); x.q = q[i]; }); this.target = q;
  }
  landsLow(a, e) {
    if (e >= 0) return false; const { pts, hm, line } = this.room, dx = Math.cos(a * Math.PI / 180), dy = Math.sin(a * Math.PI / 180); let far = 1e9;
    pts.forEach(([x0, y0], i) => { const [x1, y1] = pts[(i + 1) % pts.length], ex = x1 - x0, ey = y1 - y0, d = dx * ey - dy * ex; if (Math.abs(d) < 1e-6) return; const r = (x0 * ey - y0 * ex) / d, u = (x0 * dy - y0 * dx) / d; if (r > 0 && u >= -.001 && u <= 1.001 && r < far) far = r; });
    return far > 1e8 || hm + far * Math.tan(e * Math.PI / 180) < line;
  }
  nodAt(t) { if (this.nod <= 0 || !this.pulse.period || this.landsLow(...this.target)) return 0; return this.nod * Math.cos(Math.PI * (t - this.pulse.last) / this.pulse.period); }
  planTo(k) { while (this.planned < k) { this.planned++; this.nodNow += .06 * (this.nodAt(this.planned * SEG) - this.nodNow); if (this.nod <= 0 && Math.abs(this.nodNow) < .004) this.nodNow = 0; const p = [clamp(this.a.next() + this.nodNow, -PAN_MAX, PAN_MAX), clamp(this.e.next(), UP_MIN, UP_MAX)]; this.plan.set(this.planned, p); this.plan.delete(this.planned - 60); if (this.a.quiet < N || this.e.quiet < N || this.nodNow !== 0) this.stillSince = this.planned; } }
  stop() {
    const k = this.k + 2, p = this.plan.get(k), b = this.plan.get(k - 1); this.planned = k; this.nod = 0; this.nodNow = 0; this.a.from(p[0], (p[0] - b[0]) * 100); this.e.from(p[1], (p[1] - b[1]) * 100);
    for (const x of [this.a, this.e]) { x.A = A_STOP; x.V = V_MAX; x.q = x.x + x.v * Math.abs(x.v) / (2 * A_STOP); } this.target = [clamp(this.a.q, -PAN_MAX, PAN_MAX), clamp(this.e.q, UP_MIN, UP_MAX)]; this.a.q = this.target[0]; this.e.q = this.target[1]; this.planTo(k + AHEAD - 2); this.stopped = true;
  }
  go() { this.stopped = false; }
  get still() { return this.k > this.stillSince; }
  /** One millisecond, as in the simulator: the motors follow the plan in whole steps, the glass hangs behind them on its belts. */
  ms() {
    this.t++; this.k = Math.floor(this.t / SEG); this.planTo(this.k + AHEAD); const p = this.plan.get(this.k), q = this.plan.get(this.k + 1), f = this.t / SEG - this.k;
    const m = [Math.round((p[0] + (q[0] - p[0]) * f) * PAN_STEPS) / PAN_STEPS, Math.round((p[1] + (q[1] - p[1]) * f) * UP_STEPS) / UP_STEPS];
    for (let i = 0; i < 4; i++) { this.ba.step(m[0], 2.5e-4); this.be.step(m[1], 2.5e-4); }
    this.turn = this.ba.x; this.rise = this.be.x; const low = this.landsLow(this.turn, this.rise), moving = !this.still; this.low = low; this.why = this.stopped ? 'stopped' : low && moving ? 'moving' : low && !this.held ? 'hold' : ''; this.lamp = !this.why;
  }
}
