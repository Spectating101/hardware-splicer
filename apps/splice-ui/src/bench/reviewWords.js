/** A second reader's answer for a person. HS asks for it in fields; here it is put into sentences. A text that is one already stays as it is. */
const FENCE = /```(?:json)?\s*\n([\s\S]*?)\n```/;
const full = (t = "") => (/[.!?]$/.test(String(t).trim()) ? String(t).trim() : `${String(t).trim()}.`);
const stops = (n) => (n === 0 ? "The reader found nothing that stops it." : `The reader found ${n} ${n === 1 ? "point that stops" : "points that stop"} it.`);

function fields(text) {
  for (const t of [text, FENCE.exec(text)?.[1]]) { try { const v = JSON.parse(t); if (Array.isArray(v?.findings)) return v; } catch { /* then it is written in words */ } }
  return null;
}

export function reviewInWords(text = "") {
  const said = fields(text);
  if (!said) {
    if (/^\s*[{[]/.test(text)) return "This reading was written for HS and is not whole, so it cannot be put into words here. It can be downloaded.";
    return text.replace(/^\s*Blocking:\s*(\d+)\.?/i, (_, n) => stops(Number(n)));
  }
  const list = (title, rows) => (rows.length ? [`## ${title}`, "", ...rows.map((f) => `- **${full(f.claim)}**${f.would_mend ? ` What would mend it: ${full(f.would_mend)}` : ""}${f.where ? ` It stands in ${full(f.where)}` : ""}`), ""] : []);
  const before = (said.earlier ?? []).filter((e) => e?.why);
  const worst = said.findings.filter((f) => f.blocking);
  return [said.summary ? full(said.summary) : "", "", stops(worst.length), "", ...list("Has to be mended first", worst), ...list("Smaller points", said.findings.filter((f) => !f.blocking)),
    ...(before.length ? ["## What became of the points found before", "", ...before.map((e) => `- ${e.closed ? "Settled" : "Still open"}. ${full(e.why)}`)] : [])].join("\n").trim();
}
