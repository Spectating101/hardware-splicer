import { useEffect, useState } from "react";
import { checkCircuit, isStaticSnapshot } from "./benchApi.js";

const READS = /\.(kicad_sch|net)$/i;
const TIERS = [["stop", "Stop and look", "error"], ["look", "Worth a look", "warning"], ["note", "Small things", "info"]];

export const canCheck = (name) => READS.test(name) && !isStaticSnapshot();

/**
 * The full circuit check: HS's netlist reader and the open checkers on this computer read the same file, and what HS
 * finds confirmed in the netlist is listed once, with the names of every tool that saw it. A tool that did not run is said.
 */
export function CircuitCheck({ name, text, others }) {
  const [state, setState] = useState({ busy: true });
  useEffect(() => {
    const stop = new AbortController();
    setState({ busy: true });
    const wait = setTimeout(() => checkCircuit(name, text, others, stop.signal).then((report) => setState({ report }))
      .catch((err) => { if (!stop.signal.aborted) setState({ error: err.message }); }), 400);
    return () => { clearTimeout(wait); stop.abort(); };
  }, [name, text, others]);

  if (state.busy) return <section className="wb-cc" aria-label="Full check"><p role="status">Reading {name} with KiCad and the other checkers. This takes up to a minute.</p></section>;
  if (state.error) return <section className="wb-cc" aria-label="Full check"><p className="bd-error" role="alert">The full check did not run: {state.error}</p></section>;
  const { report } = state;
  const shown = TIERS.map(([tier, title, look]) => [tier, title, look, report.lines.filter((f) => f.tier === tier)]).filter(([, , , rows]) => rows.length);
  const grave = report.counts.stop + report.counts.look;
  return (
    <section className="wb-cc" aria-label="Full check" data-testid="circuit-check">
      <h2>{grave ? `${grave} thing${grave === 1 ? "" : "s"} to look at` : "Nothing found, which is not a pass"}</h2>
      {shown.map(([tier, title, look, rows]) => {
        const list = <ol className="wb-pf-list">{rows.map((f, i) => (
          <li key={i} className={`wb-pf-finding is-${look}`}>
            <p>{f.says}</p>
            {f.fix && <p className="wb-pf-fix"><strong>What to do:</strong> {f.fix}</p>}
            {f.doubted && <p className="wb-note">The reader doubts it: {f.doubted}</p>}
            <p className="wb-cc-by">Found by {f.found_by.join(", ")}</p>
          </li>))}</ol>;
        return tier === "note" ? <details key={tier} className="wb-pf-group"><summary>{title} ({rows.length})</summary>{list}</details>
          : <div key={tier}><h3 className={`wb-pf-sev is-${look}`}>{title} ({rows.length})</h3>{list}</div>;
      })}
      <h3>What was checked</h3>
      <ul className="wb-cc-ran">
        {report.ran.map((r) => <li key={r.check}><strong>{r.check}</strong>{"said" in r ? `: ${r.said} remarks, ${r.in_the_list} of them in the list above` : ""}</li>)}
        {report.not_run.map((r) => <li key={r.check} className="is-missing"><strong>{r.check}</strong> did not run: {r.why}</li>)}
      </ul>
      <p className="wb-boundary">{report.claim_boundary}</p>
    </section>
  );
}
