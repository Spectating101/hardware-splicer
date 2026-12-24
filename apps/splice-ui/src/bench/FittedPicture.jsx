import { useEffect, useRef, useState } from "react";
import { fitSubject, plainEdges, subjectBox } from "./fit.js";

const WHOLE = { x: 0, y: 0, w: 1, h: 1 };
const LOOK_AT = 160;

/** The two opposite edges of the picture as an image of their own; stretched over the space, it carries the ground on past the picture. */
function edges(from, w, h, way) {
  const out = document.createElement("canvas");
  [out.width, out.height] = way === "x" ? [2, h] : [w, 2];
  const ctx = out.getContext("2d");
  if (way === "x") { ctx.drawImage(from, 0, 0, 3, h, 0, 0, 1, h); ctx.drawImage(from, w - 3, 0, 3, h, 1, 0, 1, h); }
  else { ctx.drawImage(from, 0, 0, w, 3, 0, 0, w, 1); ctx.drawImage(from, 0, h - 3, w, 3, 0, 1, w, 1); }
  return `url(${out.toDataURL()}) center / 100% 100%`;
}

/** What stands in the picture, and its ground. */
function read(img) {
  const picture = { w: img.naturalWidth, h: img.naturalHeight };
  try {
    const w = LOOK_AT;
    const h = Math.max(2, Math.round((LOOK_AT * picture.h) / picture.w));
    const canvas = document.createElement("canvas");
    canvas.width = w; canvas.height = h;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(img, 0, 0, w, h);
    const { data } = ctx.getImageData(0, 0, w, h);
    return { picture, box: subjectBox(data, w, h) ?? WHOLE, ground: { x: plainEdges(data, w, h, "x") && edges(canvas, w, h, "x"), y: plainEdges(data, w, h, "y") && edges(canvas, w, h, "y") } };
  } catch { return { picture, box: WHOLE, ground: null }; }
}

/** A computer picture with the thing itself filling the space, whatever empty floor was drawn around it. ``whole`` keeps all of it: a picture with words or sizes in it. */
export function FittedPicture({ src, alt, air, whole = false, crop = false, onError }) {
  const host = useRef(null);
  const [seen, setSeen] = useState(null);
  const [space, setSpace] = useState(null);
  useEffect(() => {
    const el = host.current;
    if (!el || typeof ResizeObserver === "undefined") return undefined;
    const watch = new ResizeObserver(() => setSpace({ w: el.clientWidth, h: el.clientHeight }));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  const ready = seen?.src === src && space?.w > 0 && space?.h > 0;
  let at = ready ? fitSubject({ box: whole ? WHOLE : seen.box, picture: seen.picture, space, air: whole ? 0 : air }) : null;
  // where the ground cannot be carried on, a card rather loses a sliver of the picture than shows a strip beside it
  const bare = at && crop && !seen.ground?.[at.height < space.h - 1 ? "y" : "x"];
  const larger = bare ? Math.max(space.w / at.width, space.h / at.height) : 1;
  if (larger > 1 && larger < 1.15) {
    const [width, height] = [at.width * larger, at.height * larger];
    at = { width, height, left: (space.w - width) / 2, top: (space.h - height) / 2 };
  }
  const shape = seen?.src === src ? Math.min(2.2, Math.max(1.25, ((whole ? 1 : seen.box.w) * seen.picture.w) / ((whole ? 1 : seen.box.h) * seen.picture.h))) : 1.5;
  // where the thing is wider or taller than the space, the picture ends inside it: its edge fades into its own ground
  const short = !at ? null : at.height < space.h - 1 ? "y" : at.width < space.w - 1 ? "x" : null;
  const gap = short && seen.ground?.[short] ? short : undefined;
  return (
    <span className={`bd-fitted${whole ? " is-whole" : ""}`} ref={host} style={{ "--shape": shape, ...(gap ? { background: seen.ground[gap] } : {}) }}>
      <img src={src} alt={alt} data-fitted={at ? "" : undefined} data-gap={gap} style={at ?? undefined} onError={onError} onLoad={(e) => setSeen({ src, ...read(e.currentTarget) })} />
    </span>
  );
}
