/**
 * Where each part of an old device stands when it is drawn from the inside: the board most of it hangs on in the middle, the rest at both sides, what hangs on a part
 * under it, and a trace for every link that the device's map names. It knows no device: everything comes out of the map. No React here, so it can be tested.
 */
export const ROW = 48;
const NEED = 19;
const GAP = 12;
const HEAD = 34;

/** Which board the others hang on, and who hangs on whom. */
export function linksOf(modules) {
  const ids = new Set(modules.map((m) => m.id));
  const near = new Map(modules.map((m) => [m.id, new Set()]));
  for (const m of modules) for (const t of m.joined?.to ?? []) if (ids.has(t) && t !== m.id) { near.get(m.id).add(t); near.get(t).add(m.id); }
  const weight = (m) => near.get(m.id).size + ((m.gives ?? []).includes("computer") ? 0.5 : 0);
  const hub = [...modules].sort((a, b) => weight(b) - weight(a))[0]?.id ?? null;
  return { near, hub };
}

/** Each device as a board of its own, one below the other. ``needs(device, module)``: how many lines stand under a part. */
export function boardsOf(devices, { width = 700, needs = () => 0 } = {}) {
  const side = Math.min(236, Math.floor((width - 24) * 0.295));
  const hubWide = Math.min(180, Math.floor((width - 24) * 0.225));
  let top = 0;
  return devices.map(({ key, modules }) => {
    const { near, hub } = linksOf(modules);
    const high = (id) => ROW + needs(key, id) * NEED;
    const seen = new Set([hub]);
    const under = (id) => { // a part with what hangs on it alone, one below the other
      seen.add(id);
      return [id, ...[...near.get(id)].filter((x) => !seen.has(x) && !near.get(hub).has(x)).flatMap((x) => (seen.has(x) ? [] : under(x)))];
    };
    const stacks = [...(near.get(hub) ?? [])].map(under);
    for (const m of modules) if (!seen.has(m.id)) stacks.push(under(m.id)); // stands beside it, on no link
    const tall = (s) => s.reduce((n, id) => n + high(id) + GAP, 0);
    const [left, right] = [[], []];
    for (const s of [...stacks].sort((a, b) => tall(b) - tall(a))) (left.reduce((n, x) => n + tall(x), 0) <= right.reduce((n, x) => n + tall(x), 0) ? left : right).push(s);
    const column = Math.max(tall(left.flat()), tall(right.flat()), ROW * 2);
    const at = {};
    for (const [list, x] of [[left, 12], [right, width - 12 - side]]) {
      let y = top + HEAD + (column - tall(list.flat())) / 2;
      for (const id of list.flat()) { at[id] = { x, y, w: side, h: high(id) }; y += high(id) + GAP; }
    }
    const hubHigh = Math.max(high(hub), Math.min(column - GAP, 40 + Math.max(left.length, right.length) * 28));
    at[hub] = { x: (width - hubWide) / 2, y: top + HEAD + (column - GAP - hubHigh) / 2, w: hubWide, h: hubHigh };
    const traces = [];
    for (const [list, right_] of [[left, false], [right, true]]) {
      const own = list.map((s) => s[0]).filter((id) => near.get(hub)?.has(id));
      const h = at[hub];
      own.forEach((id, i) => {
        const n = at[id];
        const from = [right_ ? h.x + h.w : h.x, h.y + (h.h * (i + 1)) / (own.length + 1)];
        const to = [right_ ? n.x : n.x + n.w, n.y + ROW / 2];
        const lanes = Math.abs(to[0] - from[0]);
        const inner = to[1] < from[1] ? i : own.length - 1 - i; // the outermost turns first, so that no two cross
        traces.push({ a: hub, b: id, points: [from, [from[0] + (right_ ? 1 : -1) * (12 + ((lanes - 24) * (inner + 0.5)) / Math.max(2, own.length * 0.75)), null], to] });
      });
      for (const s of list) for (const id of s.slice(1)) { const up = s.slice(0, s.indexOf(id)).reverse().find((x) => near.get(id).has(x)) ?? s[0]; const x = (right_ ? at[id].x + 18 : at[id].x + at[id].w - 18); traces.push({ a: up, b: id, straight: [[x, at[up].y + at[up].h], [x, at[id].y]] }); }
    }
    const board = { key, hub, top, height: HEAD + column + 4, at, traces, drawn: new Set(traces.flatMap((t) => [`${t.a}/${t.b}`, `${t.b}/${t.a}`])) };
    top += board.height + 18;
    return board;
  });
}

/** A trace as it lies on a board: along, over, along, with its corners cut. */
export function pathOf(t) {
  if (t.straight) return `M${t.straight.map((p) => p.map((n) => n.toFixed(1)).join(" ")).join(" L")}`;
  const [[x0, y0], [x1], [x2, y2]] = t.points;
  const dy = y2 - y0;
  const cut = Math.min(9, Math.abs(dy) / 2);
  if (cut < 1) return `M${x0.toFixed(1)} ${y0.toFixed(1)} L${x2.toFixed(1)} ${y2.toFixed(1)}`;
  const [sx, sy] = [Math.sign(x2 - x0), Math.sign(dy)];
  return `M${x0.toFixed(1)} ${y0.toFixed(1)} H${(x1 - sx * cut).toFixed(1)} L${x1.toFixed(1)} ${(y0 + sy * cut).toFixed(1)} V${(y2 - sy * cut).toFixed(1)} L${(x1 + sx * cut).toFixed(1)} ${y2.toFixed(1)} H${x2.toFixed(1)}`;
}

/** From a need to what feeds it, across the boards: out at the side, along the edge, and in again. */
export function acrossOf(from, to, width) {
  const right = from.x + from.w / 2 > width / 2;
  const edge = (r) => (right ? r.x + r.w : r.x);
  const out = right ? width - 5 : 5;
  const [y0, y1] = [from.y + from.h - 12, to.y + ROW / 2];
  const sy = Math.sign(y1 - y0) || 1;
  const s = right ? 1 : -1;
  const far = (to.x + to.w / 2 > width / 2) === right;
  return far ? `M${edge(from)} ${y0} L${out} ${y0 + sy * 5} V${y1 - sy * 5} L${edge(to)} ${y1}` : `M${edge(from)} ${y0} L${out} ${y0 + sy * 5} V${to.y - sy * 8 - 5} L${out - s * 5} ${to.y - 8} H${to.x + to.w / 2} V${to.y}`;
}

const KINDS = [["computer", "chip"], ["motor", "motor"], ["straight-line motion", "motor"], ["screen", "screen"], ["battery", "battery"], ["power supply", "supply"], ["battery charger", "supply"], ["camera", "camera"], ["wifi", "air"], ["antenna", "air"],
  ["mobile network", "air"], ["bluetooth", "air"], ["speaker", "sound"], ["microphone", "sound"], ["vibration", "sound"], ["light", "light"], ["light sensor", "sense"], ["position sensor", "sense"], ["motion sensor", "sense"], ["touch", "sense"], ["buttons", "keys"], ["keyboard", "keys"], ["pointer", "keys"],
  ["storage", "store"], ["usb ports", "port"], ["wired network", "port"], ["wires and connectors", "port"], ["fan", "fan"], ["heat sink", "fan"], ["pump", "pump"], ["gearbox", "gear"], ["chuck", "gear"], ["paper feed", "gear"], ["hinge", "gear"], ["motor driver", "chip"], ["case", "case"]];
/** The sign for what a part gives; the first thing its map names decides. */
export const signOf = (gives = []) => { for (const g of gives) { const k = KINDS.find(([name]) => name === g); if (k) return k[1]; } return "case"; };
