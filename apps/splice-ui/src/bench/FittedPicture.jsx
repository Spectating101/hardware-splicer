import { useEffect, useRef, useState } from "react";
import { fitSubject, subjectBox } from "./fit.js";

const WHOLE = { x: 0, y: 0, w: 1, h: 1 };
const LOOK_AT = 160;

/** What stands in the picture, and the colour of its ground at the top and the bottom. */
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
    const row = (y) => { const sum = [0, 0, 0]; for (let x = 0; x < w; x += 1) for (let c = 0; c < 3; c += 1) sum[c] += data[(y * w + x) * 4 + c]; return `rgb(${sum.map((v) => Math.round(v / w)).join(" ")})`; };
    return { picture, box: subjectBox(data, w, h) ?? WHOLE, ground: [row(0), row(h - 1)] };
  } catch { return { picture, box: WHOLE, ground: null }; }
}

/** A computer picture with the thing itself filling the space, whatever empty floor was drawn around it. */
export function FittedPicture({ src, alt, air, onError }) {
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
  const at = ready ? fitSubject({ box: seen.box, picture: seen.picture, space, air }) : null;
  const shape = seen?.src === src ? Math.min(2.2, Math.max(1.25, (seen.box.w * seen.picture.w) / (seen.box.h * seen.picture.h))) : 1.5;
  const [top, bottom] = seen?.ground ?? [];
  // where the thing is wider or taller than the space, the picture ends inside it: its edge fades into its own ground
  const gap = !at || !top ? undefined : at.height < space.h - 1 ? "y" : at.width < space.w - 1 ? "x" : undefined;
  return (
    <span className="bd-fitted" ref={host} style={{ "--shape": shape, ...(top ? { background: `linear-gradient(${top} 30%, ${bottom} 70%)` } : {}) }}>
      <img src={src} alt={alt} data-fitted={at ? "" : undefined} data-gap={gap} style={at ?? undefined} onError={onError} onLoad={(e) => setSeen({ src, ...read(e.currentTarget) })} />
    </span>
  );
}
