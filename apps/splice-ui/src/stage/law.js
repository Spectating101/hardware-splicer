/**
 * How an axis moves on a supply one can turn, hold and swap: HS's own law (``bench_run.at`` and ``law`` in every ``runs`` row with a way), and nothing besides it.
 * ``law``: {ohm: [least, most], start_v, most_v, mm_s, at_v, share_free, rise_s, travel_mm}. It is held against the engine by ``law.engine.json``, which the engine writes.
 */
const said = (pair, unit) => { const [a, b] = pair.map((x) => String(Number(x.toFixed(2)))); return a === b ? `${a} ${unit}` : `${a} to ${b} ${unit}`; };

/** What the axis does at these volts; below zero the two wires are swapped. ``held``: by a hand, or by the end of its way. Word for word what the engine says. */
export function atVolts(law, volts, held = false) {
  const size = Math.abs(volts); const g = (x) => String(Number(x.toPrecision(6)));
  if (size > law.most_v * 1.0001) return { state: "refused", mm_s: 0, amps: [0, 0], says: `${g(size)} V is more than the ${g(law.most_v)} V the map allows.` };
  const amps = [size / law.ohm[1], size / law.ohm[0]];
  if (size <= law.start_v || !size) return { state: "still", mm_s: 0, amps, says: size ? `Below about ${g(law.start_v)} V it does not begin to move.` : "No volts, no motion." };
  if (held) return { state: "held", mm_s: 0, amps, says: `Held fast it takes ${said(amps, "A")}.` };
  const speed = (law.mm_s * (size - law.start_v)) / (law.at_v - law.start_v);
  return { state: "runs", mm_s: volts > 0 ? speed : -speed, amps: amps.map((a) => a * law.share_free), says: "" };
}

/** How long the current takes to jump, and how long a driver waits at an end before it turns round: the engine's own, where its law names them. */
const JUMP = 0.02; const TURN = 0.15;
const middle = ([a, b]) => (a + b) / 2;

/**
 * An axis one can handle: {x, v, amps, state, says, way}. ``driver``: null on a bare supply; "blind" turns round by time, "counted" at the end it knows.
 * ``step(dt, {volts, held})`` goes on by ``dt`` seconds. ``x`` in millimetres from the stop at which it begins.
 */
export function axisOf(law, { driver = null, x = 0 } = {}) {
  const a = { x, v: 0, amps: 0, state: "still", says: "", way: 1, volts: 0 }; let since = 0; let pushed = 0; let waits = 0; let clock = 0;
  const jump = law.jump_s ?? JUMP; const turn = law.turn_s ?? TURN;
  const fine = (dt, volts, held) => {
    const push = volts * a.way; const free = atVolts(law, push); const wants = free.mm_s;
    const stopped = held || (wants > 0 && a.x >= law.travel_mm) || (wants < 0 && a.x <= 0); const now = stopped ? atVolts(law, push, true) : free;
    if (Math.sign(push) !== Math.sign(pushed) || (stopped && a.state === "runs") || (!stopped && a.state !== "runs" && now.state === "runs")) since = 0;
    pushed = push; since += dt; clock += dt;
    const rise = law.rise_s; const most = middle(atVolts(law, push, true).amps);
    if (now.state === "runs") {
      a.v = wants * Math.min(1, since / rise); a.x = Math.min(law.travel_mm, Math.max(0, a.x + a.v * dt)); waits = 0;
      a.amps = since < jump ? Math.max(a.amps, (most * since) / jump) : since < rise ? most + (middle(now.amps) - most) * ((since - jump) / (rise - jump)) : middle(now.amps);
    } else { a.v = 0; a.amps = now.state === "refused" || !push ? 0 : a.amps + (middle(now.amps) - a.amps) * Math.min(1, dt / Math.max(1e-6, jump - Math.min(since, jump) + dt)); }
    a.state = now.state === "held" && !held ? "end" : now.state; a.says = now.says; a.volts = push;
    if (!driver || now.state === "refused" || now.state === "still") return;
    if (driver === "counted") { // it knows where the end is: it lets go there, waits, and turns round
      if (a.state === "end") { a.amps = 0; waits += dt; if (waits >= turn) { a.way = -a.way; waits = 0; } }
    } else { // it only knows the time: it pushes as long as the whole way takes, wherever it stands
      const whole = law.travel_mm / Math.abs(atVolts(law, volts).mm_s || Infinity) + rise / 2 + turn; if (clock >= whole) { a.way = -a.way; clock = 0; }
    }
  };
  a.step = (dt, { volts = 0, held = false } = {}) => { for (let left = dt; left > 1e-9;) { const d = Math.min(left, 0.002); fine(d, volts, held); left -= d; } return a; };
  /** A hand moves it: the coil only feels that it is not let run. */
  a.put = (to) => { a.x = Math.min(law.travel_mm, Math.max(0, to)); };
  return a;
}
