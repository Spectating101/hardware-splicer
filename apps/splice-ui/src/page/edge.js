const near = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]) < 0.02;

/** The lines of a board's edge put end to end: every closed line, the longest way round first. */
export function loopsOf(edges) {
  const left = edges.map((e) => [...e]); const loops = [];
  while (left.length) {
    const line = left.shift();
    while (!near(line[0], line.at(-1))) {
      const i = left.findIndex((e) => near(e[0], line.at(-1)) || near(e.at(-1), line.at(-1)));
      if (i < 0) break; // it stays open: drawn closed by a straight line
      const [next] = left.splice(i, 1);
      line.push(...(near(next[0], line.at(-1)) ? next : next.reverse()).slice(1));
    }
    if (line.length > 2) loops.push(near(line[0], line.at(-1)) ? line.slice(0, -1) : line);
  }
  const area = (l) => Math.abs(l.reduce((s, [x, y], i) => { const [u, v] = l[(i + 1) % l.length]; return s + x * v - u * y; }, 0)) / 2;
  return loops.map((l) => [area(l), l]).filter(([a]) => a > 0.05).sort((a, b) => b[0] - a[0]).map(([, l]) => l);
}
