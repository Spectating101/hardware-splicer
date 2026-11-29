import { formatFactValue, statusClass } from "./machineScene.js";

export function StatusChip({ status }) {
  if (!status) return null;
  return <span className={`wb-machine-chip ${statusClass(status)}`}>{String(status).toLowerCase()}</span>;
}

export function FactsTable({ facts, activeRev, bothActive }) {
  if (!facts?.length) return null;
  return (
    <table className="wb-machine-facts">
      <thead>
        <tr>
          <th scope="col" aria-label="Check" />
          <th scope="col" className={!bothActive && activeRev === "A" ? "is-active-rev" : ""}>Rev A</th>
          <th scope="col" className={!bothActive && activeRev === "B" ? "is-active-rev" : ""}>Rev B</th>
        </tr>
      </thead>
      <tbody>
        {facts.map((f, i) => (
          <tr key={`${f.label}-${i}`}>
            <th scope="row">{f.label}</th>
            <td className={!bothActive && activeRev === "A" ? "is-active-rev" : ""} title={f.source_a ?? undefined}>
              <span className="wb-machine-val mono">{formatFactValue(f.a, f.unit)}</span>
              <StatusChip status={f.status_a} />
            </td>
            <td className={!bothActive && activeRev === "B" ? "is-active-rev" : ""} title={f.source_b ?? undefined}>
              <span className="wb-machine-val mono">{formatFactValue(f.b, f.unit)}</span>
              <StatusChip status={f.status_b} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function IterationBlock({ item }) {
  if (!item) return null;
  return (
    <dl className="wb-tour-turn wb-machine-iter">
      {item.before && <div><dt>Before</dt><dd>{String(item.before)}</dd></div>}
      {item.after && <div><dt>After</dt><dd>{String(item.after)}</dd></div>}
      {item.why && <div><dt>Why</dt><dd>{String(item.why)}</dd></div>}
      {item.source && <div><dt>Source</dt><dd className="mono wb-tour-src">{String(item.source)}</dd></div>}
    </dl>
  );
}

export function StageDetails({ stage, rev, bothActive, selectedIter = null, onSelectIter }) {
  if (!stage) return null;
  const clickableIters = stage.key === "fit" && typeof onSelectIter === "function";

  return (
    <>
      {stage.shows && <p className="wb-machine-shows">{stage.shows}</p>}

      <FactsTable facts={stage.facts} activeRev={rev} bothActive={bothActive} />

      {stage.iteration && <IterationBlock item={stage.iteration} />}

      {stage.iterations?.length > 0 && (
        <div className="wb-machine-section">
          <h4 className="wb-machine-subhead">Iterations</h4>
          <ul className="wb-machine-iters">
            {stage.iterations.map((it, idx) => {
              const active = selectedIter === idx;
              if (clickableIters) {
                return (
                  <li key={idx}>
                    <button
                      type="button"
                      className={`wb-machine-iter-btn${active ? " is-selected" : ""}`}
                      aria-pressed={active}
                      onClick={() => onSelectIter(idx, it)}
                    >
                      <IterationBlock item={it} />
                    </button>
                  </li>
                );
              }
              return (
                <li key={idx} className="wb-machine-iter-item">
                  <IterationBlock item={it} />
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {stage.prior_designs?.length > 0 && (
        <div className="wb-machine-section">
          <h4 className="wb-machine-subhead">Prior designs</h4>
          <ul className="wb-machine-list">
            {stage.prior_designs.map((p, idx) => (
              <li key={idx}>
                <span className="wb-machine-list-title">{p.name}</span>
                <span>{p.what_was_taken}</span>
                {p.source && <span className="mono wb-tour-src">{p.source}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}

      {stage.stale?.length > 0 && (
        <div className="wb-machine-section">
          <h4 className="wb-machine-subhead">Stale</h4>
          <ul className="wb-machine-stale">
            {stage.stale.map((item, idx) => (
              <li key={idx}>
                <StatusChip status="stale" />
                <span>{String(item)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}

export function MachineStoryText({ story }) {
  if (!story) return null;
  const stages = story.stages ?? [];
  return (
    <div className="wb-tour-text wb-machine-text">
      <header className="wb-machine-text-head">
        <h2>{story.machine}</h2>
        {story.board && <span className="mono wb-machine-text-board">{story.board}</span>}
      </header>
      {stages.map((s) => (
        <section key={s.key ?? s.title} className="wb-machine-text-stage">
          <h3>{s.title}</h3>
          <StageDetails stage={s} rev={null} bothActive />
        </section>
      ))}
    </div>
  );
}
