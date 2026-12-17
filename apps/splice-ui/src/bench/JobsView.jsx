import { useEffect, useMemo, useState } from "react";
import { fetchJob, fetchJobKitText, fetchJobPricing, fetchJobTraces, jobKitUrl } from "./benchApi.js";
import { downloadJobDossier } from "./dossierExport.js";
import { Icon } from "./icons.jsx";
import { Markdown } from "./markdown.jsx";
import { TraceLanes, failureTime } from "./TraceLanes.jsx";

const STEPS = [
  ["request", "Request"],
  ["rounds", "Design rounds"],
  ["process", "Process"],
  ["checks", "Checks"],
  ["kit", "Kit"],
];

const ntd = (v) => (v == null || Number.isNaN(Number(v)) ? "—" : `NT$${Math.round(Number(v)).toLocaleString("en-US")}`);
const failures = (n) => `${n} failure${n === 1 ? "" : "s"}`;
const words = (key) => key.replace(/_ntd$/, "").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

/** Parse a client budget figure like "NT$395,000" or "NT$120,000-150,000" from the job intro text. */
export function parseBudgetNtd(intro) {
  const nums = [];
  for (const m of String(intro || "").matchAll(/NT\$\s*([\d,]+)(?:\s*[-–~]\s*(?:NT\$\s*)?([\d,]+))?/g)) {
    nums.push(Number(m[1].replace(/,/g, "")));
    if (m[2]) nums.push(Number(m[2].replace(/,/g, "")));
  }
  return nums.length ? Math.max(...nums) : null;
}

/** Extract numeric demand-vs-limit pairs from a job report so the load sensitivity slider can stress-test margins. */
export function extractMarginPairs(report) {
  const pairs = [];
  if (!report || typeof report !== "object") return pairs;
  const mast = report.mast;
  if (mast && typeof mast.stress_mpa === "number" && typeof mast.allowed_mpa === "number") {
    pairs.push({ key: "mast_stress", label: "Mast base stress", base: mast.stress_mpa, limit: mast.allowed_mpa, unit: "MPa" });
  }
  const arms = report.carriage_arms;
  if (arms && typeof arms.stress_mpa === "number" && typeof arms.allowed_mpa === "number") {
    pairs.push({ key: "arm_stress", label: "Cantilever arm root stress", base: arms.stress_mpa, limit: arms.allowed_mpa, unit: "MPa" });
  }
  if (arms && typeof arms.root_weld_mpa === "number" && typeof arms.weld_allowed_mpa === "number") {
    pairs.push({ key: "arm_weld", label: "Arm root fillet weld", base: arms.root_weld_mpa, limit: arms.weld_allowed_mpa, unit: "MPa" });
  }
  const motor = report.drive?.motor;
  if (motor && typeof motor.motor_torque_nm === "number" && typeof motor.rated_torque_nm === "number") {
    pairs.push({ key: "motor_torque", label: "Motor shaft torque", base: motor.motor_torque_nm, limit: motor.rated_torque_nm, unit: "N·m" });
  }
  if (motor && typeof motor.power_needed_w === "number" && typeof motor.power_w === "number") {
    pairs.push({ key: "motor_power", label: "Drive power", base: motor.power_needed_w, limit: motor.power_w, unit: "W" });
  }
  return pairs;
}

/** A measured value as one line: numbers as written, objects as "key value · key value". */
export function flat(v) {
  if (v == null) return "—";
  if (Array.isArray(v)) return v.map(flat).join(", ");
  if (typeof v === "object") return Object.entries(v).map(([k, x]) => `${k.replace(/_/g, " ")} ${flat(x)}`).join(" · ");
  return String(v);
}

/** What a suite measured, as it wrote it (a Python dict), read into words; empty values are left out. */
export function readMeasured(text) {
  if (!text) return "";
  try {
    const v = JSON.parse(text.replace(/'/g, '"').replace(/\bTrue\b/g, "true").replace(/\bFalse\b/g, "false")
      .replace(/\bNone\b/g, "null"));
    if (v && typeof v === "object" && !Array.isArray(v)) {
      return Object.entries(v).filter(([, x]) => !(Array.isArray(x) && x.length === 0) && x != null)
        .map(([k, x]) => `${k.replace(/_/g, " ")} ${flat(x)}`).join(" · ");
    }
    return flat(v);
  } catch {
    return text;
  }
}

/** A report entry is "pass {...}", "FAIL {...}" or a bare verdict: the verdict, then whatever the suite measured. */
export function splitVerdict(value) {
  const s = String(value ?? "");
  const at = s.indexOf(" ");
  return at < 0 ? [s, ""] : [s.slice(0, at), s.slice(at + 1)];
}

export function useJob(name) {
  const [state, setState] = useState({ job: null, traces: null, pricing: null, error: null });
  useEffect(() => {
    if (!name) return undefined;
    const ctl = new AbortController();
    setState({ job: null, traces: null, pricing: null, error: null });
    fetchJob(name, ctl.signal).then((job) => {
      setState((s) => ({ ...s, job }));
      if (job.traces) fetchJobTraces(name, ctl.signal).then((traces) => setState((s) => ({ ...s, traces }))).catch(() => {});
      fetchJobPricing(name, ctl.signal).then((pricing) => setState((s) => ({ ...s, pricing }))).catch(() => {});
    }).catch((err) => { if (!ctl.signal.aborted) setState({ job: null, traces: null, pricing: null, error: err.message }); });
    return () => ctl.abort();
  }, [name]);
  return state;
}

/**
 * A client job, from request to kit: what the client asked, how HS's design loop went round by round, the closed-loop
 * process the acceptance suite ran, every check's verdict, and the parts, quote and documents the design ships.
 * Everything comes from the job's records; a scenario the records do not trace says so.
 */
export function JobsView({ name, jobs, onSelectJob, mode = "audit", onAskAi, onJobChange }) {
  const { job, traces, pricing, error } = useJob(name);
  const [picked, setPicked] = useState(null);
  const [partsDriftPct, setPartsDriftPct] = useState(0);
  const [contingencyPct, setContingencyPct] = useState(0);
  useEffect(() => {
    setPicked(null);
    setPartsDriftPct(0);
    setContingencyPct(0);
  }, [name]);
  useEffect(() => {
    onJobChange?.(job);
  }, [job, onJobChange]);
  const step = picked ?? (job?.traces ? "process" : job?.ok == null ? "request" : "checks");
  const setStep = setPicked;

  if (!jobs) return <div className="wb-empty">Loading jobs…</div>;
  if (!jobs.length) return <div className="wb-empty">No client jobs are recorded under projects/make-it-work.</div>;
  if (error) return <div className="wb-empty is-error">Could not read job {name}: {error}</div>;
  if (!job) return <div className="wb-empty">Loading {name}…</div>;

  const last = job.rounds_detail[job.rounds_detail.length - 1];
  const tallyTotals = Object.values(job.tally || {}).reduce(
    (acc, t) => ({ passed: acc.passed + t.passed, total: acc.total + t.total }),
    { passed: 0, total: 0 },
  );

  return (
    <div className="wb-job" data-testid="job-view">
      <header className="wb-job-head">
        <div className="wb-job-title">
          <div className="wb-job-eyebrow-row">
            <span className="wb-eyebrow mono">{job.source}</span>
            <span className="wb-boundary-pill" title="Software simulation and handbook checks only; no hardware has been assembled or bench-tested.">
              {job.ok == null ? "Brief only" : "Simulated"}{tallyTotals.total > 0 ? ` · ${tallyTotals.passed}/${tallyTotals.total} scenarios` : ""} · not physically built
            </span>
          </div>
          <h2 className="wb-cap-first">{job.title}</h2>
          <p className="wb-job-intro">{job.intro}</p>
        </div>
        <dl className="wb-job-facts">
          <div><dt>Acceptance suite</dt><dd>
            <span className={`wb-status is-${job.ok ? "ok" : "problems"}`}>{job.ok == null ? "Not run" : job.ok ? "passed" : failures(last?.failures ?? 0)}</span>
            <span className="mono"> round {job.rounds}</span>
            {job.ok != null && <SuiteAge state={job.verdict_suite} />}
          </dd></div>
          <div><dt>Quote</dt><dd className="mono">{ntd(job.quote_ntd)}</dd></div>
          <div><dt>Parts</dt><dd className="mono">{ntd(job.parts_ntd)}</dd></div>
          {job.controller?.part && <div><dt>Controller</dt><dd>{job.controller.part}</dd></div>}
        </dl>
        <div className="wb-job-actions">
          <label className="wb-job-pick">
            <span className="wb-sr">Job</span>
            <select value={name} onChange={(e) => onSelectJob?.(e.target.value)}>
              {jobs.map((j) => <option key={j.name} value={j.name}>{j.title}</option>)}
            </select>
          </label>
          <button
            type="button"
            className="wb-btn"
            disabled={job.ok == null}
            onClick={() => downloadJobDossier(job, { partsDriftPct, contingencyPct, pricing })}
            title="Download a self-contained HTML engineering packet for review"
          >
            <Icon name="download" size={14} /> Export dossier
          </button>
          {onAskAi && (
            <button
              type="button"
              className="wb-btn is-primary"
              onClick={() => onAskAi({
                action: "review_job",
                question: `Review ${job.title}: summarize what simulation covers, what hardware/pricing/PLC gaps remain open, and what to check next.`,
              })}
              title="Open this job in the AI Co-Engineer"
            >
              <Icon name="spark" size={14} /> Ask AI
            </button>
          )}
        </div>
      </header>
      <nav className="wb-job-rail" aria-label="Job sections">
        {STEPS.map(([key, label], k) => (
          <button key={key} type="button" className={`wb-job-step${step === key ? " is-current" : ""}`}
            aria-current={step === key ? "step" : undefined} onClick={() => setStep(key)}>
            <span className="mono">{k + 1}</span>{label}
            {key === "rounds" && <span className="wb-job-count mono">{job.rounds}</span>}
          </button>
        ))}
      </nav>
      <div className="wb-job-body">
        {step === "request" && <RequestPane job={job} />}
        {step === "rounds" && <RoundsPane job={job} mode={mode} />}
        {step === "process" && <ProcessPane job={job} traces={traces} mode={mode} />}
        {step === "checks" && <ChecksPane job={job} mode={mode} />}
        {step === "kit" && (
          <KitPane
            job={job}
            pricing={pricing}
            mode={mode}
            partsDriftPct={partsDriftPct}
            setPartsDriftPct={setPartsDriftPct}
            contingencyPct={contingencyPct}
            setContingencyPct={setContingencyPct}
          />
        )}
      </div>
    </div>
  );
}

/** Which version of the acceptance suite gave a verdict: the suite changes as HS learns what a design can get wrong. */
function SuiteAge({ state }) {
  if (state === "older") {
    return <span className="wb-suite-age is-older" title="The suite has changed since this verdict; the design has not been re-run against it.">
      from an older suite</span>;
  }
  if (state === "unrecorded") {
    return <span className="wb-suite-age" title="This round was logged before HS recorded which suite version judged it.">
      suite version not recorded</span>;
  }
  return null;
}

function RequestPane({ job }) {
  return (
    <div className="wb-job-doc">
      <p className="wb-note">The brief HS's designer worked from: the client's words, HS's reading of the equipment, the rules
        the acceptance suite applies, and what to deliver. <span className="mono">{job.source}/brief.md</span></p>
      {job.sections.map((s, k) => (
        <details key={s.heading} className="wb-job-section is-fold" open={k < 2}>
          <summary><h3>{s.heading}</h3></summary>
          <Markdown text={s.text} />
        </details>
      ))}
    </div>
  );
}

/** Design rounds are numbered; a re-check (the suite run again on an unchanged design) is not a round. */
function roundLabels(rows) {
  let n = 0;
  return rows.map((r) => (r.recheck ? "Re-check" : `Round ${(n += 1)}`));
}

function RoundsPane({ job, mode }) {
  const [open, setOpen] = useState(() => new Set([job.rounds_detail.length - 1]));
  const toggle = (k) => setOpen((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  const labels = roundLabels(job.rounds_detail);
  return (
    <div className="wb-job-doc">
      <p className="wb-note">
        {mode === "learn"
          ? "Watch how the closed-loop engineering cycle works: each round runs the design in simulation, catches concrete faults, and feeds only the measured failures back into the next revision."
          : "Each round, the designer edits the design and the acceptance suite runs it. A round's failures are the next round's brief. A round judged by an earlier version of the suite is marked: its pass says nothing about the checks added since."}
      </p>
      <ol className="wb-rounds">
        {job.rounds_detail.map((r, k) => (
          <li key={k} className={`wb-round${open.has(k) ? " is-open" : ""}${k > 0 && r.round === 1 ? " is-resumed" : ""}`}>
            {k > 0 && r.round === 1 && <p className="wb-round-resumed">The loop was restarted here, after a change to the suite or the brief.</p>}
            <button type="button" className="wb-round-head" aria-expanded={open.has(k)} onClick={() => toggle(k)}>
              <span className="wb-round-n mono">{labels[k]}</span>
              <span className={`wb-status is-${r.ok ? "ok" : "problems"}`}>{r.ok ? "passed" : failures(r.failures)}</span>
              {r.suite !== "current" && (
                <span className="wb-round-suite">{r.suite === "older" ? "earlier suite" : "suite not recorded"}</span>
              )}
              <span className="wb-round-time mono">{r.at ?? ""}</span>
              <span className="wb-round-time mono">
                {r.recheck ? `suite only, design unchanged · ${r.acceptance_seconds ?? "?"} s`
                  : `designer ${r.designer_seconds ?? "?"} s · suite ${r.acceptance_seconds ?? "?"} s`}</span>
            </button>
            {open.has(k) && (
              <div className="wb-round-body">
                {r.grouped.length > 0 && (
                  <>
                    <h4>What failed</h4>
                    <ul className="wb-problems">{r.grouped.map((g, n) => <li key={n}>{g}</li>)}</ul>
                  </>
                )}
                {r.said && (
                  <>
                    <h4>What the designer said</h4>
                    <Markdown text={r.said} className="is-quoted" />
                  </>
                )}
              </div>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}

function ProcessPane({ job, traces, mode }) {
  const [pick, setPick] = useState(0);
  const [pin, setPin] = useState(null);
  if (!job.traces) {
    return (
      <div className="wb-job-doc">
        <p className="wb-note">No process traces are recorded for this job. Its suite checks a circuit or a machine's mechanics
          rather than a program running a plant, or it was run before traces were kept. The verdicts are under Checks.</p>
      </div>
    );
  }
  if (!traces) return <div className="wb-empty">Loading traces…</div>;
  const sc = traces.scenarios[Math.min(pick, traces.scenarios.length - 1)];
  return (
    <div className="wb-process">
      <ul className="wb-scenarios" aria-label="Scenarios">
        {traces.scenarios.map((s, k) => (
          <li key={s.name}>
            <button type="button" className={`wb-scenario${k === pick ? " is-selected" : ""}`} aria-current={k === pick ? "true" : undefined}
              onClick={() => { setPick(k); setPin(null); }}>
              <span className={`wb-mark-dot is-${s.ok ? "ok" : "failed"}`} aria-hidden="true" />
              <span>{s.name}</span>
              <span className="wb-sr">{s.ok ? "passed" : "failed"}</span>
            </button>
          </li>
        ))}
      </ul>
      <div className="wb-process-main">
        {mode === "learn" && (
          <p className="wb-learn-cue">
            <strong>How to read this trace:</strong> The grey band is the safe operating target and dashed lines are hard limits. Move your pointer or arrow keys across the lanes to read every sensor and relay at the same second; click any timestamped failure line below to pin the cursor there.
          </p>
        )}
        {job.traces_suite === "older" && (
          <p className="wb-note is-stale">These traces were recorded with an older version of the acceptance suite.</p>
        )}
        <TraceLanes key={sc.name} scenario={sc} pin={pin} />
        {sc.failures.length > 0 && (
          <ul className="wb-problems">{sc.failures.map((f, n) => {
            const at = failureTime(f);
            return (
              <li key={n}>
                {at == null ? f : (
                  <button type="button" className={`wb-failure-at${pin === at ? " is-pinned" : ""}`} onClick={() => setPin(at)}
                    aria-pressed={pin === at} title="Show this moment on the lanes">
                    {f}
                  </button>
                )}
              </li>
            );
          })}</ul>
        )}
        <p className="wb-note">{traces.note} Simulated, not measured: <span className="mono">{job.source}/traces.json</span>.</p>
      </div>
    </div>
  );
}

function ChecksPane({ job, mode }) {
  const [loadScale, setLoadScale] = useState(1.0);
  const marginPairs = useMemo(() => extractMarginPairs(job.report), [job.report]);
  const sections = Object.entries(job.report).filter(([, v]) => v && typeof v === "object");
  const facts = Object.entries(job.report).filter(([, v]) => v == null || typeof v !== "object");
  const last = job.rounds_detail[job.rounds_detail.length - 1];
  if (!last) return <p className="wb-note">No recorded acceptance run. Review the brief and generate a design first.</p>;

  return (
    <div className="wb-job-doc">
      <p className="wb-note">{job.rechecked
        ? `The last report: round ${job.rounds}'s design, re-checked under the current suite, as the suite wrote it.`
        : `The last round's report (round ${job.rounds}), as the acceptance suite wrote it.`}</p>
      {job.salvage_review && <section className="wb-job-section" aria-label="Recorded independent salvage review">
        <h3>Independent salvage review</h3>
        <p>{job.salvage_review.items ?? "Unknown"} items reviewed · {Array.isArray(job.salvage_review.objections) ? `${job.salvage_review.objections.length} recorded objections` : "Objections unknown"}</p>
        {job.salvage_review.objections?.length > 0 && <ul className="wb-problems">{job.salvage_review.objections.map((row,i)=><li key={i}>{flat(row)}</li>)}</ul>}
        <p className="wb-note">Recorded model review, not a physical inspection. Suite version: {job.verdict_suite || "unrecorded"}.</p>
      </section>}
      {marginPairs.length > 0 && (
        <section className="wb-whatif" aria-label="Load margin sensitivity">
          <div className="wb-whatif-head">
            <div>
              <h3>Load sensitivity (what-if)</h3>
              <p className="wb-note">
                {mode === "learn"
                  ? "Slide the load multiplier up to see which mechanical component reaches its allowable limit first."
                  : "Linear first-order scaling of recorded stress, weld, and drive loads against handbook limits."}
              </p>
            </div>
            <label className="wb-slider-label">
              <span>Load multiplier</span>
              <input
                type="range"
                min="1"
                max="2.5"
                step="0.05"
                value={loadScale}
                onChange={(e) => setLoadScale(Number(e.target.value))}
                aria-label="Load multiplier"
              />
              <span className="mono">{loadScale.toFixed(2)}×</span>
            </label>
          </div>
          <table className="wb-table">
            <thead><tr><th>Check</th><th className="num">Scaled demand</th><th className="num">Limit</th><th className="num">Share</th></tr></thead>
            <tbody>
              {marginPairs.map((p) => {
                const scaled = p.base * loadScale;
                const share = (scaled / p.limit) * 100;
                const over = scaled > p.limit;
                return (
                  <tr key={p.key} className={over ? "is-bad" : ""}>
                    <td>{p.label}</td>
                    <td className="num mono">{scaled.toFixed(1)} {p.unit}</td>
                    <td className="num mono">{p.limit.toFixed(1)} {p.unit}</td>
                    <td className="num mono">{share.toFixed(0)}%{over ? " · over" : ""}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </section>
      )}
      {sections.map(([name, entries]) => (job.tally[name] ? (
        <section key={name} className="wb-job-section">
          <h3>{words(name)} <span className="wb-count mono">{job.tally[name].passed}/{job.tally[name].total} pass</span></h3>
          <table className="wb-table wb-checks">
            <thead><tr><th>Scenario</th><th>Verdict</th><th>Measured</th></tr></thead>
            <tbody>
              {Object.entries(entries).map(([sc, v]) => {
                const [verdict, rest] = splitVerdict(v);
                return (
                  <tr key={sc} className={verdict === "pass" ? "" : "is-bad"}>
                    <td>{sc}</td><td className="mono">{verdict}</td><td className="mono wb-checks-detail">{readMeasured(rest)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </section>
      ) : (
        <section key={name} className="wb-job-section">
          <h3>{words(name)} <span className="wb-count mono">measured</span></h3>
          <table className="wb-table wb-checks">
            <tbody>{Object.entries(entries).map(([k, v]) => (
              <tr key={k}><td>{words(k)}</td><td className="mono wb-checks-detail">{flat(v)}</td></tr>
            ))}</tbody>
          </table>
        </section>
      )))}
      {facts.length > 0 && (
        <dl className="wb-kv">{facts.map(([k, v]) => <div key={k}><dt>{words(k)}</dt><dd className="mono">{/_ntd$/.test(k) ? ntd(v) : String(v)}</dd></div>)}</dl>
      )}
      {!last?.ok && last?.grouped?.length > 0 && (
        <section className="wb-job-section"><h3>Failures</h3><ul className="wb-problems">{last.grouped.map((g, n) => <li key={n}>{g}</li>)}</ul></section>
      )}
    </div>
  );
}

function QuoteValue({ value }) {
  if (Array.isArray(value)) {
    if (value.every((v) => typeof v !== "object")) return <ul>{value.map((v, n) => <li key={n}>{String(v)}</li>)}</ul>;
    const cols = [...new Set(value.flatMap((v) => Object.keys(v ?? {})))];
    return (
      <table className="wb-table">
        <thead><tr>{cols.map((c) => <th key={c}>{words(c)}</th>)}</tr></thead>
        <tbody>{value.map((row, n) => <tr key={n}>{cols.map((c) => <td key={c} className={typeof row?.[c] === "number" ? "mono" : ""}>
          {/_ntd$/.test(c) ? ntd(row?.[c]) : String(row?.[c] ?? "")}</td>)}</tr>)}</tbody>
      </table>
    );
  }
  if (value && typeof value === "object") return <span className="mono">{JSON.stringify(value)}</span>;
  return <span>{String(value)}</span>;
}

function formatMarketCell(row) {
  if (!row || !row.matched_part) return <span className="wb-badge-est mono">designer est.</span>;
  const lc = row.lifecycle || "active";
  const lcLabel = lc === "obsolete" ? "obsolete"
    : lc === "mixed_distributor_status" ? "EOL (mixed)"
      : lc === "nrnd" ? "NRND"
        : "active";
  const lcClass = (lc === "obsolete" || lc === "mixed_distributor_status" || lc === "nrnd") ? "wb-badge-eol" : "wb-badge-active";
  return (
    <div className="wb-market-cell">
      <span className={`${lcClass} mono`}>{lcLabel}</span>
      {row.price_status === "price_drift" && row.delta_pct != null && (
        <span className="wb-badge-drift mono" title={row.observed_price_native || ""}>
          {row.delta_pct > 0 ? `+${row.delta_pct}%` : `${row.delta_pct}%`} vs obs
        </span>
      )}
      {row.price_status === "within_band" && row.observed_price_native && (
        <span className="wb-note" title={row.observed_price_native}>in band</span>
      )}
    </div>
  );
}

function KitPane({ job, pricing, mode, partsDriftPct, setPartsDriftPct, contingencyPct, setContingencyPct }) {
  const [open, setOpen] = useState("@parts");
  const [text, setText] = useState({ path: null, body: null, error: null });
  const file = job.kit.find((f) => f.path === open);
  useEffect(() => {
    if (!file || file.type === "image/svg+xml") return undefined;
    const ctl = new AbortController();
    setText({ path: file.path, body: null, error: null });
    fetchJobKitText(job.name, file.path, ctl.signal).then((body) => setText({ path: file.path, body, error: null }))
      .catch((err) => { if (!ctl.signal.aborted) setText({ path: file.path, body: null, error: err.message }); });
    return () => ctl.abort();
  }, [job.name, file]);

  const baseTotal = useMemo(() => job.bom.reduce((s, l) => s + (Number(l.qty) || 0) * (Number(l.unit_price_ntd) || 0), 0), [job.bom]);
  const driftMult = 1 + partsDriftPct / 100;
  const adjParts = baseTotal * driftMult;
  const baseQuote = Number(job.quote_ntd ?? job.quote?.total_ntd ?? 0);
  const nonParts = Math.max(0, baseQuote - baseTotal);
  const adjQuote = (adjParts + nonParts) * (1 + contingencyPct / 100);
  const budget = useMemo(() => parseBudgetNtd(job.intro), [job.intro]);
  const overBudget = budget != null && adjQuote > budget;

  return (
    <div className="wb-kit">
      <ul className="wb-kit-files" aria-label="Kit">
        <li><button type="button" className={`wb-kit-file${open === "@parts" ? " is-selected" : ""}`} onClick={() => setOpen("@parts")}>
          Parts list and quote<span className="mono">{job.bom.length} lines</span></button></li>
        {job.kit.map((f) => (
          <li key={f.path}><button type="button" className={`wb-kit-file${open === f.path ? " is-selected" : ""}`} onClick={() => setOpen(f.path)}>
            <span className="mono wb-kit-name">{f.path}</span><span className="mono">{(f.bytes / 1024).toFixed(1)} KB</span></button></li>
        ))}
      </ul>
      <div className="wb-kit-main">
        {open === "@parts" && (
          <div className="wb-job-doc">
            {job.bom.length > 0 && (
              <section className="wb-whatif" aria-label="Quote sensitivity">
                <div className="wb-whatif-head">
                  <div>
                    <h3>Quote sensitivity (unquoted parts risk)</h3>
                    <p className="wb-note">
                      {mode === "learn"
                        ? "AI-estimated part prices can drift when you call real distributors. Test how much price drift this quote can absorb."
                        : "Stress-test estimated BOM prices and contingency margin against the client's stated budget."}
                    </p>
                  </div>
                  <div className="wb-whatif-controls">
                    <label className="wb-slider-label">
                      <span>Parts drift</span>
                      <input type="range" min="-10" max="40" step="5" value={partsDriftPct}
                        onChange={(e) => setPartsDriftPct(Number(e.target.value))} aria-label="Parts price drift percent" />
                      <span className="mono">{partsDriftPct >= 0 ? `+${partsDriftPct}%` : `${partsDriftPct}%`}</span>
                    </label>
                    <label className="wb-slider-label">
                      <span>Contingency</span>
                      <input type="range" min="0" max="25" step="5" value={contingencyPct}
                        onChange={(e) => setContingencyPct(Number(e.target.value))} aria-label="Contingency percent" />
                      <span className="mono">+{contingencyPct}%</span>
                    </label>
                  </div>
                </div>
                <dl className="wb-kv">
                  <div><dt>Adjusted parts</dt><dd className="mono">{ntd(adjParts)}</dd></div>
                  <div><dt>Adjusted quote</dt><dd className={`mono${overBudget ? " is-over" : ""}`}>{ntd(adjQuote)}</dd></div>
                  {budget != null && (
                    <div>
                      <dt>vs. client budget ({ntd(budget)})</dt>
                      <dd className={`mono${overBudget ? " is-over" : ""}`}>
                        {overBudget ? `+${ntd(adjQuote - budget)} over` : `${ntd(budget - adjQuote)} under`}
                      </dd>
                    </div>
                  )}
                </dl>
              </section>
            )}
            {pricing?.summary && (
              <section className="wb-pricing-audit" data-testid="job-pricing-audit" aria-label="Distributor pricing and lifecycle check">
                <div className="wb-pricing-head">
                  <div>
                    <h3>Distributor &amp; lifecycle check</h3>
                    <p className="wb-note">
                      Spot-checked {pricing.summary.matched_lines}/{pricing.summary.total_lines} BOM lines against sourced distributor listings ({pricing.as_of}) and sibling jobs.
                    </p>
                  </div>
                  <div className="wb-pf-badges">
                    <span className="wb-pill mono">{pricing.summary.priced_value_share_pct}% BOM value spot-checked</span>
                    {pricing.summary.lifecycle_alerts > 0 && (
                      <span className="wb-badge-eol mono">{pricing.summary.lifecycle_alerts} lifecycle alert{pricing.summary.lifecycle_alerts === 1 ? "" : "s"}</span>
                    )}
                    {pricing.summary.price_drift_count > 0 && (
                      <span className="wb-badge-drift mono">{pricing.summary.price_drift_count} price drift</span>
                    )}
                    {pricing.summary.cross_job_spread_count > 0 && (
                      <span className="wb-badge-drift mono">{pricing.summary.cross_job_spread_count} cross-job spread</span>
                    )}
                  </div>
                </div>
                {((pricing.lifecycle_warnings?.length || 0) > 0 || (pricing.price_drifts?.length || 0) > 0 || (pricing.cross_job_spreads?.length || 0) > 0) && (
                  <ul className="wb-pricing-alerts">
                    {(pricing.lifecycle_warnings || []).map((w, i) => (
                      <li key={`lc-${i}`} className="is-eol">
                        <strong className="mono">{w.part_number}</strong> ({w.lifecycle.replace(/_/g, " ")}): {w.note}
                      </li>
                    ))}
                    {(pricing.price_drifts || []).map((d, i) => (
                      <li key={`dr-${i}`} className="is-drift">
                        <strong className="mono">{d.part_number}</strong> price drift: designer estimated {ntd(d.designer_unit_ntd)} vs observed {ntd(d.observed_unit_ntd)} ({d.delta_pct > 0 ? `+${d.delta_pct}%` : `${d.delta_pct}%`}; {d.observed_price_native}).
                      </li>
                    ))}
                    {(pricing.cross_job_spreads || []).slice(0, 4).map((sp, i) => (
                      <li key={`sp-${i}`} className="is-spread">
                        <strong className="mono">{sp.part_number}</strong> cross-job spread: {ntd(sp.this_unit_ntd)} here vs {ntd(sp.peer_unit_ntd)} in {sp.peer_job} ({sp.spread_pct}%).
                      </li>
                    ))}
                  </ul>
                )}
                {pricing.summary.adjusted_parts_ntd !== pricing.summary.designer_parts_ntd && (
                  <p className="wb-note mono">
                    Designer parts {ntd(pricing.summary.designer_parts_ntd)} → spot-checked adjusted estimate {ntd(pricing.summary.adjusted_parts_ntd)}
                  </p>
                )}
                <p className="wb-note">{pricing.claim_boundary}</p>
              </section>
            )}
            <section className="wb-job-section">
              <h3>Parts list <span className="wb-count mono">{ntd(adjParts)}</span></h3>
              {job.bom.some(l=>l.origin) && <p className="wb-note">{job.bom.filter(l=>l.origin === "salvaged").length}/{job.bom.length} lines declared salvaged. Donor identity, condition and physical fit still require inspection.</p>}
              <div className="wb-md-table">
                <table className="wb-table">
                  <thead><tr><th>Part</th><th>Maker</th><th>Part number</th><th>Where</th><th className="num">Qty</th><th className="num">Unit</th><th className="num">Line</th><th>Simulated as</th><th>Market / Lifecycle</th><th>Source</th></tr></thead>
                  <tbody>{job.bom.map((l, n) => {
                    const unit = (Number(l.unit_price_ntd) || 0) * driftMult;
                    const line = (Number(l.qty) || 0) * unit;
                    const marketRow = pricing?.lines?.[n];
                    return (
                      <tr key={n}><td>{l.part}{l.origin && <div className="wb-note">{l.origin}{l.donor ? ` · ${l.donor}` : ""}{l.provides ? ` / ${l.provides}` : ""}</div>}{l.why_not_salvaged && <details><summary>Purchase reason</summary>{l.why_not_salvaged}</details>}</td><td>{l.maker}</td><td className="mono">{l.part_number}</td>
                        <td>{l.location ?? "—"}{l.ex_marking ? <span className="mono wb-kit-ex">{l.ex_marking}</span> : null}</td>
                        <td className="num mono">{l.qty}</td>
                        <td className="num mono">{ntd(unit)}</td><td className="num mono">{ntd(line)}</td>
                        <td className="mono">{Array.isArray(l.model) ? l.model.join(", ") : (l.model ?? "—")}</td>
                        <td>{formatMarketCell(marketRow)}</td>
                        <td className="wb-kit-src">{l.source}</td></tr>
                    );
                  })}</tbody>
                </table>
              </div>
              <p className="wb-note">Unmatched parts carry designer estimates from Taiwanese sources and require live distributor quotes.</p>
            </section>
            <section className="wb-job-section">
              <h3>Quote</h3>
              <dl className="wb-kv is-wide">
                {Object.entries(job.quote).map(([k, v]) => (
                  <div key={k}><dt>{words(k)}</dt><dd>{/_ntd$/.test(k) && typeof v === "number" ? <span className="mono">{ntd(v)}</span> : <QuoteValue value={v} />}</dd></div>
                ))}
              </dl>
            </section>
          </div>
        )}
        {file && file.type === "image/svg+xml" && (
          <div className="wb-kit-drawing"><img src={jobKitUrl(job.name, file.path)} alt={`${file.path} from the design`} /></div>
        )}
        {file && file.type !== "image/svg+xml" && (
          text.error ? <div className="wb-empty is-error">{text.error}</div>
            : text.body == null || text.path !== file.path ? <div className="wb-empty">Loading {file.path}…</div>
              : file.type === "text/markdown" ? <div className="wb-job-doc"><Markdown text={text.body} /></div>
                : <pre className="wb-kit-code"><code>{text.body}</code></pre>
        )}
      </div>
    </div>
  );
}
