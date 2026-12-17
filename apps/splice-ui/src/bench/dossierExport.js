/**
 * Build a self-contained, print-styled HTML engineering dossier for a client job.
 * Runs 100% client-side with zero backend dependencies; preserves every claim boundary honestly.
 */

const esc = (v) => String(v ?? "")
  .replace(/&/g, "&amp;")
  .replace(/</g, "&lt;")
  .replace(/>/g, "&gt;")
  .replace(/"/g, "&quot;");

const ntd = (v) => (v == null || Number.isNaN(Number(v)) ? "—" : `NT$${Math.round(Number(v)).toLocaleString("en-US")}`);

export function buildJobDossierHtml(job, { partsDriftPct = 0, contingencyPct = 0, pricing = null } = {}) {
  const bom = Array.isArray(job?.bom) ? job.bom : [];
  const baseParts = bom.reduce((s, l) => s + (Number(l.qty) || 0) * (Number(l.unit_price_ntd) || 0), 0);
  const driftMult = 1 + partsDriftPct / 100;
  const adjParts = baseParts * driftMult;
  const baseQuote = Number(job?.quote_ntd ?? job?.quote?.total_ntd ?? 0);
  const labourAndOverhead = Math.max(0, baseQuote - baseParts);
  const adjQuote = (adjParts + labourAndOverhead) * (1 + contingencyPct / 100);

  const tallyRows = Object.entries(job?.tally || {}).map(([k, t]) =>
    `<tr><td>${esc(k.replace(/_/g, " "))}</td><td class="num">${t.passed} / ${t.total}</td></tr>`
  ).join("");

  const scenarioRows = Object.entries(job?.report || {})
    .filter(([, v]) => v && typeof v === "object")
    .flatMap(([section, entries]) =>
      Object.entries(entries).map(([name, val]) => {
        const s = typeof val === "object" && val !== null ? JSON.stringify(val) : String(val ?? "");
        const bad = s.startsWith("FAIL");
        return `<tr class="${bad ? "bad" : ""}"><td>${esc(section)}</td><td>${esc(name)}</td><td class="mono">${esc(s)}</td></tr>`;
      })
    ).join("");

  const pricingLines = Array.isArray(pricing?.lines) ? pricing.lines : [];
  const bomRows = bom.map((l, idx) => {
    const unit = (Number(l.unit_price_ntd) || 0) * driftMult;
    const line = (Number(l.qty) || 0) * unit;
    const where = `${esc(l.location ?? "—")}${l.ex_marking ? `<br><span class="mono">${esc(l.ex_marking)}</span>` : ""}`;
    const modelStr = Array.isArray(l.model) ? l.model.join(", ") : (l.model ?? "—");
    const pRow = pricingLines[idx];
    let marketCell = "designer est.";
    if (pRow?.matched_part) {
      const tags = [pRow.lifecycle && pRow.lifecycle !== "active" ? pRow.lifecycle.replace(/_/g, " ") : "active"];
      if (pRow.price_status === "price_drift" && pRow.observed_unit_ntd != null) {
        tags.push(`obs ${ntd(pRow.observed_unit_ntd)} (${pRow.delta_pct > 0 ? "+" : ""}${pRow.delta_pct}%)`);
      } else if (pRow.price_status === "within_band" && pRow.observed_price_native) {
        tags.push(pRow.observed_price_native);
      }
      marketCell = tags.join(" · ");
    }
    return `<tr>
      <td>${esc(l.part)}${l.origin ? `<br>${esc(l.origin)}${l.donor ? ` · ${esc(l.donor)}` : ""}${l.provides ? ` / ${esc(l.provides)}` : ""}` : ""}${l.why_not_salvaged ? `<br>Purchase reason: ${esc(l.why_not_salvaged)}` : ""}</td>
      <td>${esc(l.maker)}</td>
      <td class="mono">${esc(l.part_number)}</td>
      <td>${where}</td>
      <td class="num">${esc(l.qty)}</td>
      <td class="num">${ntd(unit)}</td>
      <td class="num">${ntd(line)}</td>
      <td class="mono">${esc(modelStr)}</td>
      <td>${esc(marketCell)}</td>
      <td>${esc(l.source)}</td>
    </tr>`;
  }).join("");

  const pricingAlerts = [
    ...(pricing?.lifecycle_warnings || []).map((w) => `<li><strong>${esc(w.part_number)} (${esc(w.lifecycle.replace(/_/g, " "))}):</strong> ${esc(w.note)}</li>`),
    ...(pricing?.price_drifts || []).map((d) => `<li><strong>${esc(d.part_number)} price drift:</strong> designer ${ntd(d.designer_unit_ntd)} vs observed ${ntd(d.observed_unit_ntd)} (${d.delta_pct > 0 ? "+" : ""}${d.delta_pct}%).</li>`),
    ...(pricing?.cross_job_spreads || []).map((sp) => `<li><strong>${esc(sp.part_number)} spread:</strong> ${ntd(sp.this_unit_ntd)} here vs ${ntd(sp.peer_unit_ntd)} in ${esc(sp.peer_job)}.</li>`),
  ].join("");
  const pricingSection = pricing?.summary
    ? `<h2>Distributor spot-checks &amp; lifecycle (${esc(pricing.summary.matched_lines)}/${esc(pricing.summary.total_lines)} matched · adjusted parts ${ntd(pricing.summary.adjusted_parts_ntd)})</h2>
       ${pricingAlerts ? `<ul>${pricingAlerts}</ul>` : `<p class="note">No obsolete/EOL or major price-drift flags triggered on matched lines as of ${esc(pricing.as_of)}.</p>`}
       <p class="note">${esc(pricing.claim_boundary)}</p>`
    : "";

  const statusText = job?.ok
    ? (job?.rechecked ? `Passed in simulation (round ${job.rounds}, re-checked)` : `Passed in simulation (round ${job.rounds})`)
    : `Failing (${job?.failures ?? 0} open)`;
  const reviewNote = job?.salvage_review ? `<p class="note">Independent salvage review: ${esc(job.salvage_review.items ?? "unknown")} items; ${Array.isArray(job.salvage_review.objections) ? job.salvage_review.objections.length : "unknown"} recorded objections. Model review, not physical inspection.</p>` : "";
  const suiteAgeNote = job?.verdict_suite === "older"
    ? `<p class="note">Acceptance note: this verdict predates the current acceptance suite; the design has not been re-run against newer checks.</p>`
    : "";
  const whatIfNote = (partsDriftPct !== 0 || contingencyPct !== 0)
    ? `<p class="note">Sensitivity applied: parts ${partsDriftPct >= 0 ? "+" : ""}${partsDriftPct}%, contingency +${contingencyPct}%.</p>`
    : "";
  const reportHeading = job?.rechecked
    ? `Acceptance report (round ${esc(job?.rounds)}, re-checked)`
    : `Acceptance report (round ${esc(job?.rounds)})`;

  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>${esc(job?.title || job?.name || "Hardware Splicer Dossier")}</title>
<style>
  body { font-family: "IBM Plex Sans", system-ui, -apple-system, sans-serif; color: #121418; background: #fff; margin: 0; padding: 32px; line-height: 1.5; font-size: 13px; }
  .wrap { max-width: 960px; margin: 0 auto; }
  .eyebrow { font-family: ui-monospace, monospace; font-size: 11px; color: #5f6670; }
  h1 { margin: 4px 0 8px; font-size: 22px; }
  h2 { margin: 24px 0 8px; font-size: 15px; border-bottom: 1px solid #cdd2d9; padding-bottom: 4px; }
  .boundary { background: #f1f2f5; border-left: 3px solid #9a6200; padding: 10px 14px; margin: 14px 0 20px; font-size: 12px; color: #474e58; }
  .kpi { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 16px 0; }
  .kpi div { border: 1px solid #e0e3e8; border-radius: 6px; padding: 10px 12px; }
  .kpi dt { font-size: 11px; color: #5f6670; }
  .kpi dd { margin: 4px 0 0; font-family: ui-monospace, monospace; font-size: 15px; font-weight: 600; }
  table { width: 100%; border-collapse: collapse; margin: 10px 0; font-size: 12px; }
  th, td { border-bottom: 1px solid #e0e3e8; padding: 6px 8px; text-align: left; vertical-align: top; }
  th { color: #5f6670; font-weight: 600; border-bottom-color: #cdd2d9; }
  .num { text-align: right; font-family: ui-monospace, monospace; white-space: nowrap; }
  .mono { font-family: ui-monospace, monospace; word-break: break-word; }
  tr.bad td { color: #cf2f35; }
  .note { font-size: 12px; color: #5f6670; margin-top: 8px; }
  @media print { body { padding: 12px; } }
</style>
</head>
<body>
<div class="wrap">
  <div class="eyebrow">Hardware Splicer · Engineering Dossier · ${esc(job?.source)}</div>
  <h1>${esc(job?.title)}</h1>
  <p>${esc(job?.intro)}</p>
  <div class="boundary">
    <strong>Boundary:</strong> Simulated and checked in software against this job's acceptance suite. Not physically built, wired, or bench-tested; component prices are designer estimates and require live vendor quotes before binding commercial commitment.
  </div>
  <dl class="kpi">
    <div><dt>Acceptance suite</dt><dd>${esc(statusText)}</dd></div>
    <div><dt>Adjusted quote</dt><dd>${ntd(adjQuote || baseQuote)}</dd></div>
    <div><dt>Parts total</dt><dd>${ntd(adjParts || baseParts)}</dd></div>
    <div><dt>Kit files</dt><dd>${(job?.kit || []).length} files</dd></div>
  </dl>
  ${suiteAgeNote}${reviewNote}
  ${whatIfNote}
  ${tallyRows ? `<h2>Scenario tallies</h2><table><thead><tr><th>Suite section</th><th class="num">Passed</th></tr></thead><tbody>${tallyRows}</tbody></table>` : ""}
  <h2>${reportHeading}</h2>
  <table><thead><tr><th>Section</th><th>Check / Quantity</th><th>Result</th></tr></thead><tbody>${scenarioRows}</tbody></table>
  <h2>Bill of materials (${bom.length} lines)</h2>
  ${pricingSection}
  <table><thead><tr><th>Part</th><th>Maker</th><th>Part number</th><th>Where</th><th class="num">Qty</th><th class="num">Unit</th><th class="num">Line</th><th>Simulated as</th><th>Market / Lifecycle</th><th>Source</th></tr></thead><tbody>${bomRows}</tbody></table>
  <p class="note">Generated locally in the browser from Hardware Splicer record <code>${esc(job?.source)}</code>.</p>
</div>
</body>
</html>`;
}

export function downloadJobDossier(job, opts) {
  const html = buildJobDossierHtml(job, opts);
  const blob = new Blob([html], { type: "text/html;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${job?.name || "hardware-splicer"}-dossier.html`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
