import { useEffect, useState } from "react";
import { fetchHeldoutDelivery } from "./benchApi.js";
import { flat } from "./JobsView.jsx";

// Measurement formatting only. Thresholds and verdicts stay in the recorded suite.
const LABELS = {
  air_c: ["Whole-run air range", "°C"], peak_w: ["Peak power", "W"],
  heater_duty: ["Heater duty", "%"], fan_duty: ["Fan duty", "%"],
  final_ml: ["Final bottle volumes", "mL"], dry_at_s: ["Ditch dry at", "s"],
  flow_lpm: ["Delivered flow", "L/min"], fill_s: ["Predicted fill time", "s"],
  pump_w: ["Pump power", "W"], pumping_w: ["Pumping power", "W"],
  shelf_air_ms: ["Shelf airflow", "m/s"], shelf_spread_c: ["Temperature spread", "°C"],
  settles_full_on_c: ["Full-heat equilibrium", "°C"], warm_up_min: ["Warm-up (reported only)", "min"],
  full_on_w: ["Full-heat power", "W"], wall_u_w_m2k: ["Wall U-value", "W/m²K"],
  loss_w_per_k: ["Heat loss coefficient", "W/K"], heat_capacity_j_per_k: ["Heat capacity", "J/K"],
};
const metricLabel = (key) => LABELS[key]?.[0] ?? key.replaceAll("_", " ");
function metricValue(key, value) {
  if (value == null) return "Not recorded";
  const unit = LABELS[key]?.[1] ?? "";
  const formatted = unit === "%" && typeof value === "number"
    ? Number((value * 100).toFixed(2)) : flat(value);
  return String(formatted) + (unit ? " " + unit : "");
}
function Status({ verdict, missing = "Not recorded" }) {
  const cls = verdict === "pass" ? "is-ok" : verdict === "FAIL" ? "is-error" : "";
  return <span className={"wb-status " + cls}>{verdict ?? missing}</span>;
}
function RoundStatus({ row }) {
  return <Status verdict={row.ok === true ? "pass" : row.ok === false ? "FAIL" : null}/>;
}
const roundName = (row) => row.recheck ? "Re-check" : "Round " + row.round;
const failureCount = (row) => row.failure_count == null ? "Failure count not recorded"
  : row.failure_count + (row.failure_count === 1 ? " failure" : " failures");

function Metrics({ values }) {
  if (!values || typeof values !== "object" || !Object.keys(values).length) return null;
  return <dl className="wb-delivery-metrics">{Object.entries(values).map(([key, value]) =>
    <div key={key}><dt>{metricLabel(key)}</dt><dd className="mono">{metricValue(key, value)}</dd></div>)}</dl>;
}
function ScenarioList({ scenarios, programUnreadable }) {
  if (!scenarios.length) return <p className="wb-note">{programUnreadable ? "Firmware program report is unreadable." : "No firmware scenarios recorded for this round."}</p>;
  return <>
    {programUnreadable && <p className="wb-note">Firmware program report is unreadable.</p>}
    {scenarios.every(sc=>sc.not_run && sc.recorded == null) && <p className="wb-note">Controller validation stopped simulation. No firmware scenario verdict was recorded in this round.</p>}
    <ul className="wb-delivery-scenarios" aria-label="Recorded firmware scenarios">
    {scenarios.map((sc) => <li key={sc.name}>
      <div className="wb-delivery-scenario-title"><h4>{sc.name}</h4><Status verdict={sc.verdict} missing={sc.not_run ? (sc.recorded == null ? "Not run this round" : "Did not run") : sc.unreadable || sc.recorded != null ? "Unreadable" : "Not recorded"}/></div>
      <div>{sc.metrics && Object.keys(sc.metrics).length ? <Metrics values={sc.metrics}/>
        : sc.recorded != null ? <p className="wb-note">{flat(sc.recorded)}</p> : sc.not_run || sc.unreadable ? null : <p className="wb-note">No entry in this round's record.</p>}</div>
    </li>)}
  </ul></>;
}

const isPlainRecord = value => value != null && typeof value === "object"
  && (Object.getPrototypeOf(value) === Object.prototype || Object.getPrototypeOf(value) === null);
const isCount = value => Number.isSafeInteger(value) && value >= 0;

function recordedObjections(judge) {
  const value = judge?.objections;
  return Array.isArray(value) && value.every(o=>isPlainRecord(o) && typeof o.message === "string"
    && (o.judge == null || typeof o.judge === "string")) ? value : null;
}

function readableJudgeEntries(judge) {
  const value = judge.judges;
  const entries = [];
  const names = new Set();
  if (Array.isArray(value)) {
    for (const entry of value) {
      if (!isPlainRecord(entry) || typeof entry.judge !== "string" || !entry.judge.trim()
          || !isCount(entry.items) || !isCount(entry.objections)
          || !Number.isFinite(entry.usd) || entry.usd < 0) continue;
      const name = entry.judge.trim();
      if (names.has(name)) continue;
      names.add(name);
      entries.push({...entry, judge:name});
    }
  }
  const skippedHere = Array.isArray(value) ? value.length - entries.length : Object.hasOwn(judge,"judges") ? 1 : 0;
  const skippedEarlier = isCount(judge.judges_unreadable) ? judge.judges_unreadable : 0;
  return {entries, unreadable:skippedEarlier + skippedHere};
}

function JudgeResults({ judge }) {
  // Static snapshots may predate the backend validator or contain corrupt rows.
  const {entries, unreadable} = readableJudgeEntries(judge);
  const merged = recordedObjections(judge);
  const counts = new Map();
  for (const objection of merged ?? []) {
    const tagged = typeof objection?.message === "string" ? objection.message.match(/^\[([^\]]+)\] /)?.[1] : null;
    if (tagged) counts.set(tagged, (counts.get(tagged) ?? 0) + 1);
  }
  const mismatches = entries.filter(entry=>merged && entry.objections !== (counts.get(entry.judge) ?? 0));
  return <>
    {unreadable > 0 && <p role="status" className="wb-note">{unreadable} per-judge {unreadable===1?"entry":"entries"} unreadable.</p>}
    {!entries.length ? <p className="wb-note">Per-judge results not recorded. Only explicitly attributed objections identify their judge.</p> : <>
      <ul className="wb-delivery-judges" aria-label="Recorded per-judge results">
        {entries.map((entry,i)=><li key={i}>
          <h4>{entry.judge}</h4>
          <dl className="wb-delivery-metrics">
            <div><dt>Items reviewed</dt><dd className="mono">{entry.items}</dd></div>
            <div><dt>Objections</dt><dd className="mono">{entry.objections}</dd></div>
            <div><dt>Cost (USD)</dt><dd className="mono">${entry.usd}</dd></div>
          </dl>
        </li>)}
      </ul>
      {!merged && <p role="status" className="wb-note">Per-judge summaries cannot be reconciled: merged objections are not recorded.</p>}
      {mismatches.map(entry=><p key={entry.judge} role="status" className="wb-note">Per-judge summary disagrees with merged objections: {entry.judge} reports {entry.objections}, merged record tags {counts.get(entry.judge) ?? 0}.</p>)}
      <p className="wb-note">Per-judge summaries are informational. The merged objections above are the blocking record.</p>
    </>}
  </>;
}

function RoundOutcome({ row }) {
  const objections = recordedObjections(row.judge);
  // machine_loop._judged only calls the independent judge after the acceptance
  // suite passed. A judge-only grouped failure is explicit evidence of that
  // second gate blocking the round, not a verdict inferred from scenario data.
  const consistent = !row.program_unreadable && Array.isArray(row.scenarios) && row.scenarios.length > 0
    && row.scenarios.every(s=>s?.verdict === "pass" && !s.not_run && !s.unreadable)
    && Array.isArray(row.failures) && row.failure_count === row.failures.length;
  const blocked = consistent && row.ok === false && Array.isArray(objections) && objections.length > 0
    && row.failure_count === objections.length
    && row.failures.every(f=>typeof f?.message === "string" && f.message.startsWith("independent salvage review:"));
  const cleared = consistent && row.ok === true && Array.isArray(objections) && objections.length === 0
    && row.failure_count === 0;
  return <div className="wb-delivery-outcome">
    <div className="wb-delivery-round-summary"><span>Recorded overall round result</span><RoundStatus row={row}/><span>{failureCount(row)}</span></div>
    {blocked && <p className="wb-note">Delivery suite passed. Independent salvage review blocked the round with {objections.length} merged objection{objections.length===1?"":"s"}.</p>}
    {cleared && <p className="wb-note">Delivery suite passed. Independent salvage review recorded no merged objections.</p>}
  </div>;
}

function clampIndex(index, length) {
  return length ? Math.min(length - 1, Math.max(0, Number.isInteger(index) ? index : length - 1)) : -1;
}

function DeliveryRound({ run }) {
  const rounds = Array.isArray(run.rounds) ? run.rounds : [];
  const [picked, setPicked] = useState(null);
  const index = clampIndex(picked, rounds.length);
  const row = rounds[index];
  if (!row) return <>
    <p className="wb-note">No readable round records in this archive.</p>
    {run.malformed_lines > 0 && <p role="status" className="wb-note">{run.malformed_lines} malformed log line(s) skipped. History may be incomplete.</p>}
  </>;
  const mergedObjections = recordedObjections(row.judge);
  return <>
    <section className="wb-job-section" aria-label="Design history">
      <h3>Design history</h3>
      <div className="wb-delivery-rounds" role="group" aria-label="Choose recorded round">
        {rounds.map((r,i)=><button key={r.line} type="button" aria-pressed={i===index}
          className={"wb-delivery-round" + (i===index ? " is-selected" : "")} onClick={()=>setPicked(i)}>
          <span>{roundName(r)}</span><RoundStatus row={r}/><small>{failureCount(r)}</small>
        </button>)}
      </div>
      <RoundOutcome row={row}/>
      <p className="wb-note">Viewing {roundName(row).toLowerCase()} · {row.at ?? "Time not recorded"} · Suite fingerprint {row.suite ?? "not recorded"} (not a verification against today's complete suite).</p>
      {run.malformed_lines > 0 && <p role="status" className="wb-note">{run.malformed_lines} malformed log line(s) skipped. History may be incomplete.</p>}
    </section>
    <section className="wb-job-section" aria-label="Delivery scenarios">
      <h3>Delivery scenarios</h3>
      <ScenarioList scenarios={row.scenarios} programUnreadable={row.program_unreadable}/>
    </section>
    <section className="wb-job-section" aria-label="Declared hardware and physics">
      <h3>Declared hardware / physics</h3>
      {Object.keys(row.measurements).length ? Object.entries(row.measurements).map(([key, value]) =>
        <div className="wb-delivery-measure-section" key={key}><h4>{key.replaceAll("_"," ")}</h4>
          {value && typeof value==="object" && !Array.isArray(value) ? <Metrics values={value}/> : <p>{flat(value)}</p>}</div>)
        : <p className="wb-note">No hardware or physics report recorded.</p>}
    </section>
    <section className="wb-job-section" aria-label="Recorded failures">
      <h3>Recorded failures</h3>
      {row.failures == null ? <p className="wb-note">Failure details not recorded.</p>
        : row.failures.length ? <>
          <p className="wb-note">Grouped messages as logged; the original log may combine or omit individual failures.</p>
          <ul className="wb-delivery-failures">{row.failures.map((f,i)=><li key={i}>
            <p>{f.message}</p>
            <small>Named machine.json field / section: {f.named_fields.length
              ? f.named_fields.map(field=><code key={field}>{field} </code>) : "not named"}</small>
            {f.current_brief_fields.length > 0 && <small>Current brief reference (not historical): {f.current_brief_fields.map(field=><code key={field}>{field} </code>)}</small>}
          </li>)}</ul>
        </> : <p className="wb-note">No grouped failure messages recorded.</p>}
    </section>
    <details className="wb-job-section is-fold">
      <summary><h3>Designer statement</h3></summary>
      <p className="wb-note">The designer's own statement, not a verified account of the changes.</p>
      {row.designer_statement ? <blockquote className="wb-delivery-quote">{row.designer_statement}</blockquote> : <p className="wb-note">No statement recorded.</p>}
    </details>
    <section className="wb-job-section" aria-label="Independent salvage review">
      <h3>Independent salvage review</h3>
      {row.judge == null ? <p className="wb-note">No judge result recorded in this round.</p> : <>
        <p>{isCount(row.judge.items) ? row.judge.items : "Unknown"} items reviewed · {mergedObjections == null ? "Objections not recorded" : mergedObjections.length + " recorded objections"}</p>
        {mergedObjections?.length > 0 && <ul className="wb-delivery-failures">{mergedObjections.map((o,i)=>
          <li key={i}><small>{o.judge ?? "Judge not attributed"}</small><p>{o.message}</p></li>)}</ul>}
        <JudgeResults judge={row.judge}/>
      </>}
    </section>
    <details className="wb-job-section is-fold"><summary><h3>Source record</h3></summary>
      <p className="mono wb-delivery-path">{run.source} · line {row.line}</p>
      <p className="wb-note">Archived record only. This is not the live design or a physical inspection.</p>
    </details>
  </>;
}

export function HeldoutDeliveryView({ name, jobs, onSelectJob, onBack }) {
  const [state,setState] = useState({data:null,error:null});
  const [runIndex,setRunIndex] = useState(null);
  useEffect(()=>{
    const ctrl = new AbortController();
    setState({data:null,error:null});
    setRunIndex(null);
    fetchHeldoutDelivery(name,ctrl.signal).then(data=>{if(!ctrl.signal.aborted)setState({data,error:null});})
      .catch(error=>{if(!ctrl.signal.aborted)setState({data:null,error:error.message});});
    return ()=>ctrl.abort();
  },[name]);
  const {data,error} = state;
  const runs = Array.isArray(data?.runs) ? data.runs : [];
  const index = clampIndex(runIndex, runs.length);
  const run = runs[index];
  return <div className="wb-job wb-delivery" data-testid="heldout-delivery-view">
    <header className="wb-job-head wb-delivery-head">
      <div className="wb-job-title"><p className="wb-eyebrow">Held-out delivery evidence</p>
        <h2 className="wb-cap-first">{data?.title ?? jobs.find(j=>j.name===name)?.title ?? name}</h2>
        <p className="wb-job-intro">Archived simulations and declared hardware. Physical validation not recorded.</p>
      </div>
      <div className="wb-delivery-picker">
        <label>Held-out job<select value={name} onChange={e=>onSelectJob(e.target.value)}>{jobs.map(j=><option key={j.name} value={j.name}>{j.title}</option>)}</select></label>
        {onBack && <button className="wb-btn" type="button" onClick={onBack}>Back to client jobs</button>}
      </div>
    </header>
    <nav className="wb-job-rail" aria-label="Job sections"><span className="wb-job-step is-current" aria-current="page">Delivery checks</span></nav>
    <div className="wb-job-body"><div className="wb-job-doc wb-delivery-doc">
      {error || data?.error ? <p role="alert" className="wb-note">Could not read delivery archive: {error ?? data.error}</p>
        : !data ? <p className="wb-note">Loading delivery evidence…</p> : <>
          {data.unreadable_archives > 0 && <p role="status" className="wb-note">{data.unreadable_archives} archive folder(s) could not be read.</p>}
          {data.oversized_logs > 0 && <p role="status" className="wb-note">{data.oversized_logs} archived log(s) skipped because they are too large (over 20 MB).</p>}
          {data.unreadable_logs > 0 && <p role="status" className="wb-note">{data.unreadable_logs} archived log(s) could not be read.</p>}
          {runs.length > 1 && <label className="wb-delivery-picker">Archive run<select value={index} onChange={e=>setRunIndex(Number(e.target.value))}>{runs.map((r,i)=><option key={r.source} value={i}>{r.archive} · {r.log}</option>)}</select></label>}
          {run ? <>
            <p className="wb-note wb-delivery-path">{run.archive} · {run.log}</p>
            <DeliveryRound key={run.source} run={run}/>
          </> : <p className="wb-note">No round log recorded in the available archive.</p>}
          <p className="wb-note wb-delivery-path">Job brief: {data.brief_source}</p>
        </>}
    </div></div>
  </div>;
}
