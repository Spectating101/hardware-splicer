import { figures, partName } from "./offers.js";

const cap = (t = "") => (t ? `${t[0].toUpperCase()}${t.slice(1)}` : "");
/**
 * Once round what stands on the stage, out of the maps and nothing else: [{key, part, name, does, needs, gives}]. What feeds a device comes first, then what takes the most; a part of which the map has no figure is
 * named with what it does. Only what is drawn is shown. ``things``: [{key, parts: [ids]}] as the scene has them.
 */
export function roundOf(devices, things) {
  return devices.flatMap((d) => {
    const drawn = new Set(things?.find((t) => t.key === d.key)?.parts ?? []);
    return d.modules.filter((m) => drawn.has(m.id)).map((m) => {
      const said = (rows) => (rows ?? []).filter((r) => r.what === "power").map((r) => figures(r.figures)).filter(Boolean).join("; ");
      return { key: d.key, part: m.id, name: partName(m), does: cap(m.function), needs: said(m.needs), gives: said(m.offers), stays: m.stays ? m.stays.say ?? m.stays : "" };
    }).map((s, i) => [s, s.gives ? 0 : s.needs ? 1 : s.stays ? 3 : 2, i]).sort((a, b) => a[1] - b[1] || a[2] - b[2]).map(([s]) => s);
  });
}
