/** The parts list as something to work with: to shop from, and to hold against another version's. */

/** One row for every part, whoever wrote the list: {name, qty, ntd, link, shop, buy}. ``made``: what the engine says of a design. */
export function rowsOf(made) {
  if (made?.parts?.rows?.length) return made.parts.rows.map((r) => ({ name: r.name, qty: r.qty ?? 1, ntd: r.unit_ntd ?? null, link: r.link ?? "", shop: r.shop ?? r.maker ?? "", buy: !r.reused }));
  return (made?.project?.parts ?? []).map((p) => ({ name: p.name, qty: p.qty ?? 1, ntd: p.unit_ntd ?? null, link: p.link ?? "", shop: p.shop ?? "", buy: p.from === "buy" }));
}

const cell = (v) => { const t = String(v ?? ""); const safe = /^[=+\-@\t]/.test(t) ? `'${t}` : t; return /[",\n]/.test(safe) ? `"${safe.replaceAll('"', '""')}"` : safe; }; // a name must not become a formula in the sheet

/** What has to be bought, as a table that a spreadsheet opens. */
export function shoppingList(made) {
  const rows = rowsOf(made).filter((r) => r.buy);
  return `﻿${[["Part", "Quantity", "NT$ each", "NT$ in all", "Shop page"], ...rows.map((r) => [r.name, r.qty, r.ntd, r.ntd == null ? "" : r.ntd * r.qty, r.link])].map((r) => r.map(cell).join(",")).join("\r\n")}\r\n`;
}

const bare = (t) => t.toLowerCase().replace(/\s+/g, " ").trim();
const head = (t) => bare(t).split(/[,(:]/)[0].trim();
/** Which row of the one list is which of the other: by the same name, else by the same beginning where only one on each side begins so. */
function pairs(was, now) {
  const left = new Set(was); const out = new Map();
  for (const n of now) { const w = [...left].find((x) => bare(x.name) === bare(n.name)); if (w) { out.set(n, w); left.delete(w); } }
  for (const n of now) {
    if (out.has(n)) continue;
    const w = [...left].filter((x) => head(x.name) === head(n.name));
    if (w.length === 1 && now.filter((x) => !out.has(x) && head(x.name) === head(n.name)).length === 1) { out.set(n, w[0]); left.delete(w[0]); }
  }
  return { out, left: [...left] };
}

const costOf = (made) => made?.project?.cost?.total_ntd ?? made?.parts?.bill?.total_ntd ?? made?.parts?.total_ntd ?? null;
const testsOf = (made) => made?.project?.tests ?? (made?.tested ?? []).map((t) => ({ says: t.name, result: t.passed === t.runs ? "passed" : "failed" }));

/** What is different in ``now`` against ``was``: parts that came, went or changed, tests that came out otherwise, and the price. */
export function differs(was, now) {
  const [a, b] = [rowsOf(was), rowsOf(now)]; const { out, left } = pairs(a, b);
  const parts = [...b.filter((n) => !out.has(n)).map((n) => ({ how: "new", name: n.name, now: n })), ...left.map((w) => ({ how: "gone", name: w.name, was: w })),
    ...b.filter((n) => out.has(n)).map((n) => [n, out.get(n)]).filter(([n, w]) => n.qty !== w.qty || n.ntd !== w.ntd || n.link !== w.link || bare(n.name) !== bare(w.name)).map(([n, w]) => ({ how: "changed", name: n.name, was: w, now: n }))];
  const before = new Map(testsOf(was).map((t) => [bare(t.says), t.result]));
  const tests = testsOf(now).filter((t) => before.has(bare(t.says)) ? before.get(bare(t.says)) !== t.result : true).map((t) => ({ says: t.says, was: before.get(bare(t.says)) ?? null, now: t.result }));
  return { parts, tests, cost: [costOf(was), costOf(now)], count: [a.length, b.length] };
}
