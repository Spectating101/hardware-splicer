/**
 * Where the subject is in a picture drawn on a plain ground: the box around everything with an edge in it, as shares of
 * the picture. ``pixels`` is RGBA. Null where nothing stands out, or where everything does.
 */
export function subjectBox(pixels, w, h, edge = 14) {
  const at = (x, y) => (y * w + x) * 4;
  const steps = (i, j) => Math.abs(pixels[i] - pixels[j]) + Math.abs(pixels[i + 1] - pixels[j + 1]) + Math.abs(pixels[i + 2] - pixels[j + 2]);
  let [l, t, r, b] = [w, h, -1, -1];
  for (let y = 0; y < h - 1; y += 1) for (let x = 0; x < w - 1; x += 1) {
    if (Math.max(steps(at(x, y), at(x + 1, y)), steps(at(x, y), at(x, y + 1))) < edge) continue;
    if (x < l) l = x; if (x > r) r = x; if (y < t) t = y; if (y > b) b = y;
  }
  if (r < 0) return null;
  return { x: l / w, y: t / h, w: (r - l + 2) / w, h: (b - t + 2) / h };
}

/** Whether two opposite edges of a picture are plain ground, so that it can be carried on past them. A thing cut off by the edge cannot. */
export function plainEdges(pixels, w, h, way, most = 40) {
  const line = (n) => Array.from({ length: way === "x" ? h : w }, (_, i) => (way === "x" ? i * w + n : n * w + i) * 4);
  return [0, (way === "x" ? w : h) - 1].every((n) => {
    const light = line(n).map((i) => (pixels[i + 3] < 250 ? -1000 : pixels[i] + pixels[i + 1] + pixels[i + 2]) / 3);
    return Math.min(...light) >= 0 && light.every((v, i) => i === 0 || Math.abs(v - light[i - 1]) < most / 4) && Math.max(...light) - Math.min(...light) < most * 2;
  });
}

/**
 * How large to draw a picture and where, so that its subject fills the space. ``air`` is the free edge around the subject
 * as a share of the space. The picture covers the space wherever the subject allows it.
 */
export function fitSubject({ box, picture, space, air = 0.07, most = 1.7 }) {
  const cover = Math.max(space.w / picture.w, space.h / picture.h);
  const own = Math.min((space.w * (1 - 2 * air)) / (box.w * picture.w), (space.h * (1 - 2 * air)) / (box.h * picture.h));
  const scale = Math.min(own, Math.max(cover, most));
  const [w, h] = [picture.w * scale, picture.h * scale];
  const place = (size, room, start, share) => {
    const wish = room / 2 - (start + share / 2) * size;
    return size >= room ? Math.min(0, Math.max(room - size, wish)) : wish;
  };
  return { width: w, height: h, left: place(w, space.w, box.x, box.w), top: place(h, space.h, box.y, box.h) };
}
