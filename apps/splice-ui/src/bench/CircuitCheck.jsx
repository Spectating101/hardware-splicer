import { useEffect, useRef, useState } from "react";
import { checkCircuit, isStaticSnapshot } from "./benchApi.js";

const READS = /\.(kicad_sch|net)$/i;
const TIERS = [["stop", "Stop and look", "error"], ["look", "Worth a look", "warning"], ["note", "Small things", "info"]];

export const canCheck = (name) => READS.test(name) && !isStaticSnapshot();

/**
 * The full circuit check: HS's netlist reader and the open checkers on this computer read the same file, and what HS
 * finds confirmed in the netlist is listed once, with the names of every tool that saw it. A tool that did not run is said.
 * ``quick`` is how much the check in the browser found, so that an empty list here never reads as the whole answer.
 * Where the owner lets Claude in, a button has it read the same circuit; it spends the owner's plan, so it never starts by itself.
 */
export function CircuitCheck({ name, text, others, quick = 0 }) {
  const [state, setState] = useState({ busy: true });
  const reader = useRef(null);
  useEffect(() => {
    const stop = new AbortController();
    setState({ busy: true });
    const wait = setTimeout(() => checkCircuit(name, text, others, stop.signal).then((report) => setState({ report }))
      .catch((err) => { if (!stop.signal.aborted) setState({ error: err.message }); }), 400);
    return () => { clearTimeout(wait); stop.abort(); reader.current?.abort(); };
  }, [name, text, others]);
  const read = () => {
    const stop = new AbortController();
    reader.current = stop;
    setState((s) => ({ report: s.report, reading: true }));
    checkCircuit(name, text, others, stop.signal, true).then((report) => setState({ report, asked: true }))
      .catch((err) => { if (!stop.signal.aborted) setState((s) => ({ report: s.report, unread: err.message })); });
  };

  if (state.busy) return <section className="wb-cc" aria-label="Full check"><p role="status">Reading {name} with KiCad and the other checkers. This takes up to a minute.</p></section>;
  if (state.error) return <section className="wb-cc" aria-label="Full check"><p className="bd-error" role="alert">The full check did not run: {state.error}</p></section>;
  const { report } = state;
  const wasRead = report.ran.some((r) => "wrong_citations_dropped" in r);
  const shown = TIERS.map(([tier, title, look]) => [tier, title, look, report.lines.filter((f) => f.tier === tier)]).filter(([, , , rows]) => rows.length);
  const grave = report.counts.stop + report.counts.look;
  return (
    <section className="wb-cc" aria-label="Full check" data-testid="circuit-check">
      <h2>{grave ? `${grave} thing${grave === 1 ? "" : "s"} to look at` : quick ? `Nothing here, but the quick check below found ${quick} thing${quick === 1 ? "" : "s"}` : "Nothing found, which is not a pass"}</h2>
      {report.voltage_limits?.says && <p className="wb-note">{report.voltage_limits.says[0].toUpperCase() + report.voltage_limits.says.slice(1)}.</p>}
      {shown.map(([tier, title, look, rows]) => {
        const list = <ol className="wb-pf-list">{rows.map((f, i) => (
          <li key={i} className={`wb-pf-finding is-${look}`}>
            <p>{f.says}</p>
            {f.also?.map((said) => <p key={said} className="wb-note">The rules say: {said}</p>)}
            {f.why && <p className="wb-note">Why: {f.why}</p>}
            {f.fix && <p className="wb-pf-fix"><strong>What to do:</strong> {f.fix}</p>}
            <p className="wb-cc-by">Found by {f.found_by.join(", ")}</p>
          </li>))}</ol>;
        return tier === "note" ? <details key={tier} className="wb-pf-group"><summary>{title} ({rows.length})</summary>{list}</details>
          : <div key={tier}><h3 className={`wb-pf-sev is-${look}`}>{title} ({rows.length})</h3>{list}</div>;
      })}
      {report.can_read && !wasRead && (
        <div className="wb-cc-read">
          <button type="button" className="wb-btn is-primary" disabled={state.reading} onClick={read}>{state.reading ? "Claude is reading" : "Have Claude read the circuit"}</button>
          <p className="wb-note" role={state.reading ? "status" : undefined}>{state.reading ? "It goes through every part. This takes a minute or more; the list above stays as it is until then."
            : "It looks for what rules cannot see: a wrong pinout, two signals swapped, a part the wrong way round. It uses your Claude plan, and costs nothing on top. HS looks up every connection it names."}</p>
          {state.unread && <p className="bd-error" role="alert">It was not read: {state.unread}</p>}
        </div>)}
      <h3>What was checked</h3>
      <ul className="wb-cc-ran">
        {report.ran.map((r) => <li key={r.check}><strong>{r.check}</strong>{"said" in r ? `: ${r.said} remarks, ${r.in_the_list} of them in the list above` : "wrong_citations_dropped" in r ? `: ${r.found} found, ${r.wrong_citations_dropped} thrown away because the circuit does not have the connection it named${r.pieces ? `; a large circuit, read in ${r.pieces} pieces${r.pieces_read < r.pieces ? `, ${r.pieces_read} of them answered` : ""}` : ""}` : ""}</li>)}
        {report.not_run.filter((r) => !(report.can_read && !state.asked && /^Claude/.test(r.check))).map((r) => <li key={r.check} className="is-missing"><strong>{r.check}</strong> did not run: {r.why}</li>)}
      </ul>
      <p className="wb-boundary">{report.claim_boundary}</p>
    </section>
  );
}
