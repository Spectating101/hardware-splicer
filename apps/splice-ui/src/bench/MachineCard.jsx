import { formatValue, statusClass } from "./machineFormat.js";

export const KEY_FACTS = {
  requirements: ["Reach requirement", "Reach (tool from yaw axis)"],
  // A key matches its label exactly or with the load case in brackets after it: "Gripper base factor of safety (gripper stall)".
  stress: [
    "Gripper base factor of safety",
    "Gripper jaw factor of safety",
    "Upper arm factor of safety",
    "Forearm factor of safety",
  ],
  power: ["Holding current (stretched)", "All joints stalled current", "Servo bus protocol"],
  copper: [
    "Per-port track width",
    "Per-port track rise at fuse hold",
    "Holding current within the fuse hold the track rise was computed at",
  ],
  revision: ["Servos", "Moving mass", "BOM total"],
};

const CHIP_STATUSES = new Set(["fails", "not run", "stale"]);
const STATUS_PRIORITY = ["fails", "not run", "stale", "checked", "given"];

export function stageWorstStatus(stage, rev) {
  const statuses = new Set();
  for (const f of stage?.facts ?? []) {
    const st = rev === "B" ? f?.status_b : f?.status_a;
    if (st) statuses.add(String(st).toLowerCase());
  }
  if (rev === "B" && stage?.stale?.length > 0) {
    statuses.add("stale");
  }
  for (const level of STATUS_PRIORITY) {
    if (statuses.has(level)) return level;
  }
  return [...statuses][0] ?? "given";
}

function splitFactValue(v, unit) {
  if (v === null || v === undefined) return { text: "—", unit: null };
  return { text: formatValue(v), unit: unit || null };
}

function showsStatusChip(status) {
  return Boolean(status && CHIP_STATUSES.has(String(status).toLowerCase()));
}

function factCellTitle(status, source) {
  const parts = [status ? String(status).toLowerCase() : null, source || null].filter(Boolean);
  return parts.length ? parts.join(" · ") : undefined;
}

function splitFacts(stage) {
  const facts = stage?.facts ?? [];
  const keyLabels = KEY_FACTS[stage?.key];
  if (!keyLabels) return { primary: facts, more: [] };
  const primary = [];
  const shown = new Set();
  for (const label of keyLabels) {
    const match = facts.find((f) => f.label === label || String(f.label ?? "").startsWith(`${label} (`));
    if (match) {
      primary.push(match);
      shown.add(match);
    }
  }
  if (!primary.length) return { primary: facts, more: [] };
  const more = facts.filter((f) => !shown.has(f));
  return { primary, more };
}

export function StatusChip({ status }) {
  if (!status) return null;
  return <span className={`wb-machine-chip ${statusClass(status)}`}>{String(status).toLowerCase()}</span>;
}

function FactCell({ value, unit, status, source, active }) {
  const cls = statusClass(status);
  const parts = splitFactValue(value, unit);
  return (
    <td className={active ? "is-active-rev" : ""} title={factCellTitle(status, source)}>
      <span className="wb-machine-cell">
        <span className={`wb-machine-val mono${cls ? ` ${cls}` : ""}`}>
          {parts.text}
          {parts.unit && (
            <>
              {"\u00a0"}
              <span className="wb-machine-unit">{parts.unit}</span>
            </>
          )}
        </span>
        {showsStatusChip(status) && <StatusChip status={status} />}
      </span>
    </td>
  );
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
            <th scope="row">
              {f.label}
              {f.note && <span className="wb-machine-fact-note">{f.note}</span>}
            </th>
            <FactCell
              value={f.a}
              unit={f.unit}
              status={f.status_a}
              source={f.source_a}
              active={!bothActive && activeRev === "A"}
            />
            <FactCell
              value={f.b}
              unit={f.unit}
              status={f.status_b}
              source={f.source_b}
              active={!bothActive && activeRev === "B"}
            />
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function IterationBlock({ item, expanded = false }) {
  if (!item) return null;
  const hasChange = Boolean(item.before || item.after);
  return (
    <div className="wb-machine-iter" title={item.source ? String(item.source) : undefined}>
      {hasChange && (
        <div className="wb-machine-iter-change">
          {item.before && <span className="wb-machine-before">{String(item.before)}</span>}
          {item.before && item.after && (
            <span className="wb-machine-arrow" aria-hidden="true"> → </span>
          )}
          {item.after && <span className="wb-machine-after">{String(item.after)}</span>}
        </div>
      )}
      {item.why && <p className="wb-machine-why">{String(item.why)}</p>}
      {expanded && item.source && <p className="mono wb-machine-src">{String(item.source)}</p>}
    </div>
  );
}

export function StageDetails({ stage, rev, bothActive, selectedIter = null, onSelectIter }) {
  if (!stage) return null;
  const clickableIters = stage.key === "fit" && typeof onSelectIter === "function";
  const { primary, more } = splitFacts(stage);

  return (
    <>
      {stage.shows && <p className="wb-machine-shows">{stage.shows}</p>}
      {stage.note && <p className="wb-machine-note">{stage.note}</p>}

      <FactsTable facts={primary} activeRev={rev} bothActive={bothActive} />

      {more.length > 0 && (
        <details className="wb-machine-more">
          <summary>All figures ({more.length})</summary>
          <FactsTable facts={more} activeRev={rev} bothActive={bothActive} />
        </details>
      )}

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
                      <IterationBlock item={it} expanded={active} />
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
              <li key={idx} title={p.source || undefined}>
                <strong>{p.name}</strong>
                {p.what_was_taken ? `, ${p.what_was_taken}` : ""}
              </li>
            ))}
          </ul>
        </div>
      )}

      {Array.isArray(stage.limits) && stage.limits.length > 0 && (
        <div className="wb-machine-section">
          <h4 className="wb-machine-subhead">Not covered</h4>
          <ul className="wb-machine-limits">
            {stage.limits.map((item, idx) => (
              <li key={idx}>{String(item)}</li>
            ))}
          </ul>
        </div>
      )}

      {stage.stale?.length > 0 && (
        <div className="wb-machine-section">
          <h4 className="wb-machine-subhead">Not checked for rev B</h4>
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
