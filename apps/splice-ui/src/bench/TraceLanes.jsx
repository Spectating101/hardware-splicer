import { useEffect, useMemo, useRef, useState } from "react";

const ANALOG_H = 88;
const DIGITAL_H = 18;
const PAD = 6;

function useWidth(ref) {
  const [w, setW] = useState(600);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver(([e]) => setW(Math.max(200, Math.floor(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, [ref]);
  return w;
}

function domain(lane) {
  const vals = [...lane.values, ...(lane.band ?? []), ...(lane.band_lo ?? []), ...(lane.band_hi ?? [])];
  if (lane.limit != null) vals.push(lane.limit);
  let lo = Math.min(...vals);
  let hi = Math.max(...vals);
  if (hi - lo < 1e-9) { lo -= 1; hi += 1; }
  const m = (hi - lo) * 0.08;
  return [lo - m, hi + m];
}

/** Round gridlines inside a lane's scale, kept clear of its top and bottom edges so neighbouring lanes never collide. */
export function gridTicks(lo, hi, h, pad = PAD) {
  const raw = (hi - lo) / 3;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((x) => x >= raw) ?? 10 * mag;
  const y = (v) => pad + (1 - (v - lo) / (hi - lo)) * (h - 2 * pad);
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) {
    const yy = y(v);
    let digits = 0;   // as many decimals as the step needs (0.25 needs two)
    while (digits < 6 && Math.abs(Math.round(step * 10 ** digits) - step * 10 ** digits) > 1e-6) digits += 1;
    if (yy > 12 && yy < h - 4) out.push({ v: Math.abs(v) < step / 1e6 ? 0 : v, y: yy, label: (Math.abs(v) < step / 1e6 ? 0 : v).toFixed(digits) });
  }
  return out;
}

/** Event labels in up to two rows; a label with no room is dropped and kept in its hairline's tooltip. */
export function placeEvents(events, x, width) {
  const ends = [-Infinity, -Infinity];
  return events.map((ev) => {
    const px = x(ev.t);
    const w = ev.label.length * 6.4 + 10;
    const left = px > width - w ? px - w : px;
    const row = ends.findIndex((end) => left > end);
    if (row < 0) return { ...ev, px, row: null };
    ends[row] = left + w;
    return { ...ev, px, row, anchor: px > width - w ? "end" : "start" };
  });
}

const fmt = (v) => (Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 10 ? v.toFixed(1) : v.toFixed(2));

/**
 * One scenario's closed-loop run as stacked lanes on a shared time axis: each analog quantity on its own scale with the
 * band the acceptance suite holds it to (grey) and its hard limit (dashed), each on/off signal as a bar, and the
 * scenario's events as hairlines. A crosshair reads every lane at one time.
 */
/** The second a suite failure line starts with ("t=262.0s: ..."), or null when it names no single moment. */
export function failureTime(line) {
  const m = /^t=(\d+(?:\.\d+)?)\s*s\b/.exec(line);
  return m ? Number(m[1]) : null;
}

export function TraceLanes({ scenario, pin = null }) {
  const box = useRef(null);
  const width = useWidth(box);
  const [hoverAt, setHover] = useState(null);
  const t = scenario.t;
  const t0 = t[0] ?? 0;
  const t1 = t[t.length - 1] ?? 1;
  const x = (v) => ((v - t0) / Math.max(1e-9, t1 - t0)) * width;
  const idxAt = (px) => {
    const tv = t0 + (px / width) * (t1 - t0);
    let best = 0;
    for (let k = 1; k < t.length; k += 1) if (Math.abs(t[k] - tv) < Math.abs(t[best] - tv)) best = k;
    return best;
  };
  const ticks = useMemo(() => {
    const span = t1 - t0;
    const step = [10, 20, 30, 60, 120, 300].find((s) => span / s <= 8) ?? 600;
    const out = [];
    for (let v = Math.ceil(t0 / step) * step; v <= t1; v += step) out.push(v);
    return out;
  }, [t0, t1]);

  const onMove = (e) => {
    const r = box.current?.getBoundingClientRect();   // the plot column, not the row with its label
    if (!r) return;
    const px = e.clientX - r.left;
    setHover(px >= 0 && px <= r.width ? idxAt(px) : null);
  };
  const onKey = (e) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    setHover((h) => Math.max(0, Math.min(t.length - 1, (h ?? pinned ?? 0) + (e.key === "ArrowRight" ? 1 : -1))));
  };
  const pinned = pin != null && t.length ? idxAt(((pin - t0) / Math.max(1e-9, t1 - t0)) * width) : null;
  const hover = hoverAt ?? pinned;   // the pointer wins; otherwise the moment a failure line pinned
  const hx = hover != null ? x(t[hover]) : null;

  return (
    <div className="wb-lanes">
      <div className="wb-lane wb-lane-events">
        <div className="wb-lane-label">
          <span className="wb-lane-name">{hover != null ? <>t = <span className="mono">{t[hover].toFixed(0)} s</span></> : "Events"}</span>
        </div>
        <div className="wb-lane-plot" ref={box}>
          <svg width={width} height={34} aria-hidden="true">
            {placeEvents(scenario.events, x, width).map((ev, k) => (
              <g key={k} transform={`translate(${ev.px},0)`}>
                <title>{`${ev.t.toFixed(0)} s: ${ev.label}`}</title>
                <line y1={ev.row === 0 ? 14 : ev.row === 1 ? 27 : 28} y2={34} className="wb-lane-event" />
                {ev.row !== null && (
                  <text y={ev.row === 0 ? 10 : 23} className="wb-lane-event-label" textAnchor={ev.anchor}>{ev.label}</text>
                )}
              </g>
            ))}
          </svg>
        </div>
      </div>
      <div className="wb-lane-stack" onPointerMove={onMove} onPointerLeave={() => setHover(null)} onKeyDown={onKey}
        tabIndex={0} role="group" aria-label="Process lanes; use the arrow keys to read values over time">
        {[...scenario.lanes].sort((a, b) => (a.kind === "digital" ? 0 : 1) - (b.kind === "digital" ? 0 : 1)).map((lane) => {
          const h = lane.kind === "digital" ? DIGITAL_H : ANALOG_H;
          const now = hover != null ? lane.values[hover] : null;
          let body;
          if (lane.kind === "digital") {
            const runs = [];
            let start = null;
            lane.values.forEach((v, k) => {
              if (v && start === null) start = k;
              if ((!v || k === lane.values.length - 1) && start !== null) { runs.push([start, v ? k : k - 1]); start = null; }
            });
            body = (
              <>
                <line x1={0} x2={width} y1={h - 3} y2={h - 3} className="wb-lane-base" />
                {runs.map(([a, b], k) => (
                  <rect key={k} x={x(t[a])} width={Math.max(1.5, x(t[b]) - x(t[a]))} y={4} height={h - 8} rx={2} className="wb-lane-on" />
                ))}
              </>
            );
          } else {
            const [lo, hi] = domain(lane);
            const y = (v) => PAD + (1 - (v - lo) / (hi - lo)) * (h - 2 * PAD);
            const path = lane.values.map((v, k) => `${k ? "L" : "M"}${x(t[k]).toFixed(1)},${y(v).toFixed(1)}`).join("");
            let band = null;
            if (lane.band) band = <rect x={0} width={width} y={y(lane.band[1])} height={Math.max(0, y(lane.band[0]) - y(lane.band[1]))} className="wb-lane-band" />;
            if (lane.band_hi) {
              const up = lane.band_hi.map((v, k) => `${k ? "L" : "M"}${x(t[k]).toFixed(1)},${y(v).toFixed(1)}`).join("");
              const down = lane.band_lo.map((v, k) => [x(t[k]), y(v)]).reverse().map(([a, b]) => `L${a.toFixed(1)},${b.toFixed(1)}`).join("");
              band = <path d={`${up}${down}Z`} className="wb-lane-band" />;
            }
            body = (
              <>
                {band}
                {lane.limit != null && <line x1={0} x2={width} y1={y(lane.limit)} y2={y(lane.limit)} className="wb-lane-limit" />}
                {lane.limit != null && (
                  <text x={width - 4} y={Math.max(10, y(lane.limit) - 3)} textAnchor="end" className="wb-lane-tick is-limit">limit {fmt(lane.limit)}</text>
                )}
                {gridTicks(lo, hi, h).filter((g) => lane.limit == null || Math.abs(g.y - y(lane.limit)) > 12).map((g) => (
                  <g key={g.v}>
                    <line x1={0} x2={width} y1={g.y} y2={g.y} className="wb-lane-grid" />
                    <text x={width - 4} y={g.y - 3} textAnchor="end" className="wb-lane-tick">{g.label}</text>
                  </g>
                ))}
                <path d={path} className="wb-lane-line" />
              </>
            );
          }
          return (
            <div key={lane.key} className={`wb-lane is-${lane.kind}`}>
              <div className="wb-lane-label">
                <span className="wb-lane-name">{lane.label}</span>
                {lane.kind === "analog" && (
                  <span className="wb-lane-now mono">{now != null ? `${fmt(now)} ${lane.unit}` : lane.unit}</span>
                )}
                {lane.kind === "digital" && now != null && <span className="wb-lane-now mono">{now ? "on" : "off"}</span>}
              </div>
              <div className="wb-lane-plot">
                <svg width={width} height={h} role="img" aria-label={`${lane.label} over ${t0.toFixed(0)} to ${t1.toFixed(0)} s`}>
                  {scenario.events.map((ev, k) => <line key={k} x1={x(ev.t)} x2={x(ev.t)} y1={0} y2={h} className="wb-lane-event" />)}
                  {body}
                  {hx != null && <line x1={hx} x2={hx} y1={0} y2={h} className="wb-lane-cross" />}
                </svg>
              </div>
            </div>
          );
        })}
      </div>
      <div className="wb-lane wb-lane-axis">
        <div className="wb-lane-label"><span className="wb-lane-unit">seconds</span></div>
        <div className="wb-lane-plot">
          <svg width={width} height={18} aria-hidden="true">
            {ticks.map((v) => (
              <text key={v} x={x(v)} y={13} textAnchor={x(v) < 12 ? "start" : x(v) > width - 12 ? "end" : "middle"} className="wb-lane-tick">{v}</text>
            ))}
          </svg>
        </div>
      </div>
    </div>
  );
}
