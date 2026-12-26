const near = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]) < 0.02;
const area = (l) => Math.abs(l.reduce((s, [x, y], i) => { const [u, v] = l[(i + 1) % l.length]; return s + x * v - u * y; }, 0)) / 2;
const inside = ([x, y], loop) => loop.reduce((is, [a, b], i) => { const [c, d] = loop[(i + 1) % loop.length]; return (b > y) !== (d > y) && x < ((c - a) * (y - b)) / (d - b) + a ? !is : is; }, false);

/** The name that is written on the board: the second of two parts called R1 is listed as "R1 (2)". */
export const written = (ref) => ref.replace(/ \(\d+\)$/, "");

/** An edge that this browser cannot draw; its words are for the person in front of it. */
export class NotDrawn extends Error {}

/** The lines of a board's edge put end to end: {edge, holes}, or {why} where they do not make one board. A wrong board is worse than none. */
export function outlineOf(edges) {
  const left = edges.map((e) => [...e]); const loops = [];
  while (left.length) {
    const line = left.shift();
    while (!near(line[0], line.at(-1))) {
      const i = left.findIndex((e) => near(e[0], line.at(-1)) || near(e.at(-1), line.at(-1)));
      if (i < 0) return { why: "This board cannot be drawn here: its edge is not closed." };
      const [next] = left.splice(i, 1);
      line.push(...(near(next[0], line.at(-1)) ? next : next.reverse()).slice(1));
    }
    if (line.length > 3 && area(line) > 0.05) loops.push(line.slice(0, -1));
  }
  if (!loops.length) return { why: "This board cannot be drawn here: its edge is not closed." };
  const [edge, ...holes] = loops.sort((a, b) => area(b) - area(a));
  if (holes.some((h, i) => !h.every((p) => inside(p, edge)) || holes.some((o, k) => k !== i && inside(h[0], o)))) return { why: "This board cannot be drawn here: the file holds several pieces." };
  return { edge, holes };
}
