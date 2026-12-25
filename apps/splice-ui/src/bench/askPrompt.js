/** What another assistant needs to know about the thing that is open, in plain lines. */
export function buildContextPrompt({ tab, job, preflight, project, boardName, question, words }) {
  const parts = [`Hardware Splicer context (${tab || "workbench"}):`];
  if (tab === "preflight" && preflight?.report) {
    const r = preflight.report;
    parts.push(`File: ${preflight.sourceName} (${r.summary?.format_label})`);
    parts.push(`Findings: ${r.counts?.error ?? 0} errors, ${r.counts?.warning ?? 0} warnings`);
    if (r.findings?.length) {
      parts.push("Top findings:");
      r.findings.slice(0, 6).forEach((f) => parts.push(`- [${f.severity}] ${f.rule} on ${f.subject}: ${f.title}`));
    }
  } else if (tab === "jobs" && job) {
    parts.push(`Job: ${job.title} (${job.name})`);
    parts.push(`Suite: ${job.ok ? "worked in simulation" : `${job.failures} failures`} at round ${job.rounds}; quote NT$${job.quote_ntd ?? "?"}; parts NT$${job.parts_ntd ?? "?"}`);
    if (job.controller?.part) parts.push(`Controller: ${job.controller.part}`);
    const stFile = (job.kit || []).find((k) => k.path?.endsWith(".st"));
    if (stFile) parts.push(`PLC program: ${stFile.path}`);
  } else if (project) {
    parts.push(`Project: ${project.project}`, `Asked for: ${project.asked_for}`, `Where it stands: ${project.stands}`);
    if (project.wrong?.length) parts.push("What is wrong:", ...project.wrong.slice(0, 8).map((w) => `- ${w}`));
    if (project.not_tested?.length) parts.push("Not tested:", ...project.not_tested.slice(0, 8).map((w) => `- ${w}`));
    if (project.files?.length) parts.push(`Files: ${project.files.slice(0, 30).join(", ")}`);
    if (words) parts.push("\nWhat the files say:\n", words);
  } else if (boardName) {
    parts.push(`Design-loop board: ${boardName}`);
  }
  if (question) parts.push(`\nQuestion: ${question}`);
  parts.push("\nConstraint: Keep deterministic facts separate from AI hypotheses and flag unverified prices or missing physical bench tests.");
  return parts.join("\n");
}
