import { useEffect, useMemo, useState } from "react";
import { fetchJob, fetchJobKitText, fetchJobTraces, jobKitUrl } from "./benchApi.js";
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
  const [state, setState] = useState({ job: null, traces: null, error: null });
  useEffect(() => {
    if (!name) return undefined;
    const ctl = new AbortController();
    setState({ job: null, traces: null, error: null });
    fetchJob(name, ctl.signal).then((job) => {
      setState((s) => ({ ...s, job }));
      if (job.traces) fetchJobTraces(name, ctl.signal).then((traces) => setState((s) => ({ ...s, traces }))).catch(() => {});
    }).catch((err) => { if (!ctl.signal.aborted) setState({ job: null, traces: null, error: err.message }); });
    return () => ctl.abort();
  }, [name]);
  return state;
}

/**
 * A client job, from request to kit: what the client asked, how HS's design loop went round by round, the closed-loop
 * process the acceptance suite ran, every check's verdict, and the parts, quote and documents the design ships.
 * Everything comes from the job's records; a scenario the records do not trace says so.
 */
export function JobsView({ name, jobs, onSelectJob }) {
  const { job, traces, error } = useJob(name);
  const [picked, setPicked] = useState(null);
  useEffect(() => setPicked(null), [name]);
  const step = picked ?? (job?.traces ? "process" : "checks");
  const setStep = setPicked;

  if (!jobs) return <div className="wb-empty">Loading jobs…</div>;
  if (!jobs.length) return <div className="wb-empty">No client jobs are recorded under projects/make-it-work.</div>;
  if (error) return <div className="wb-empty is-error">Could not read job {name}: {error}</div>;
  if (!job) return <div className="wb-empty">Loading {name}…</div>;

  const last = job.rounds_detail[job.rounds_detail.length - 1];
  return (
    <div className="wb-job" data-testid="job-view">
      <header className="wb-job-head">
        <div className="wb-job-title">
          <span className="wb-eyebrow mono">{job.source}</span>
          <h2>{job.title}</h2>
          <p className="wb-job-intro">{job.intro}</p>
        </div>
        <dl className="wb-job-facts">
          <div><dt>Acceptance suite</dt><dd>
            <span className={`wb-status is-${job.ok ? "ok" : "problems"}`}>{job.ok ? "passed" : failures(last?.failures ?? 0)}</span>
            <span className="mono"> round {job.rounds}</span>
            <SuiteAge state={job.verdict_suite} />
          </dd></div>
          <div><dt>Quote</dt><dd className="mono">{ntd(job.quote_ntd)}</dd></div>
          <div><dt>Parts</dt><dd className="mono">{ntd(job.parts_ntd)}</dd></div>
        </dl>
        <label className="wb-job-pick">
          <span className="wb-sr">Job</span>
          <select value={name} onChange={(e) => onSelectJob?.(e.target.value)}>
            {jobs.map((j) => <option key={j.name} value={j.name}>{j.title}</option>)}
          </select>
        </label>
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
        {step === "rounds" && <RoundsPane job={job} />}
        {step === "process" && <ProcessPane job={job} traces={traces} />}
        {step === "checks" && <ChecksPane job={job} />}
        {step === "kit" && <KitPane job={job} />}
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

function RoundsPane({ job }) {
  const [open, setOpen] = useState(() => new Set([job.rounds_detail.length - 1]));
  const toggle = (k) => setOpen((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  const labels = roundLabels(job.rounds_detail);
  return (
    <div className="wb-job-doc">
      <p className="wb-note">Each round, the designer edits the design and the acceptance suite runs it. A round's failures are
        the next round's brief. A round judged by an earlier version of the suite is marked: its pass says nothing about
        the checks added since.</p>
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

function ProcessPane({ job, traces }) {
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

function ChecksPane({ job }) {
  const sections = Object.entries(job.report).filter(([, v]) => v && typeof v === "object");
  const facts = Object.entries(job.report).filter(([, v]) => v == null || typeof v !== "object");
  const last = job.rounds_detail[job.rounds_detail.length - 1];
  return (
    <div className="wb-job-doc">
      <p className="wb-note">{job.rechecked
        ? `The last report: round ${job.rounds}'s design, re-checked under the current suite, as the suite wrote it.`
        : `The last round's report (round ${job.rounds}), as the acceptance suite wrote it.`}</p>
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

function KitPane({ job }) {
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
  const total = useMemo(() => job.bom.reduce((s, l) => s + (Number(l.qty) || 0) * (Number(l.unit_price_ntd) || 0), 0), [job.bom]);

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
            <section className="wb-job-section">
              <h3>Parts list <span className="wb-count mono">{ntd(total)}</span></h3>
              <div className="wb-md-table">
                <table className="wb-table">
                  <thead><tr><th>Part</th><th>Maker</th><th>Part number</th><th>Where</th><th className="num">Qty</th><th className="num">Unit</th><th className="num">Line</th><th>Simulated as</th><th>Source</th></tr></thead>
                  <tbody>{job.bom.map((l, n) => (
                    <tr key={n}><td>{l.part}</td><td>{l.maker}</td><td className="mono">{l.part_number}</td>
                      <td>{l.location ?? "—"}{l.ex_marking ? <span className="mono wb-kit-ex">{l.ex_marking}</span> : null}</td>
                      <td className="num mono">{l.qty}</td>
                      <td className="num mono">{ntd(l.unit_price_ntd)}</td><td className="num mono">{ntd((Number(l.qty) || 0) * (Number(l.unit_price_ntd) || 0))}</td>
                      <td className="mono">{Array.isArray(l.model) ? l.model.join(", ") : (l.model ?? "—")}</td>
                      <td className="wb-kit-src">{l.source}</td></tr>
                  ))}</tbody>
                </table>
              </div>
              <p className="wb-note">Prices are the designer's from Taiwanese sources and are spot-checked only.</p>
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
