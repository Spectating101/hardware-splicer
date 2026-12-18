export function formatValue(v) {
  if (v === null || v === undefined) return "—";
  if (Array.isArray(v)) return v.map((x) => String(x)).join(" × ");
  if (typeof v === "object") {
    const counts = new Map();
    for (const val of Object.values(v)) {
      const k = String(val);
      counts.set(k, (counts.get(k) ?? 0) + 1);
    }
    return [...counts.entries()].map(([k, n]) => `${n}× ${k}`).join(", ");
  }
  return String(v);
}

export function formatFactValue(v, unit) {
  if (v === null || v === undefined) return "—";
  const text = formatValue(v);
  return unit ? `${text} ${unit}` : text;
}

export function statusClass(status) {
  if (!status) return "";
  return `is-${String(status).toLowerCase().replace(/\s+/g, "-")}`;
}
