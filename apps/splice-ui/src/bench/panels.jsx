import { useEffect, useMemo, useRef, useState } from "react";
import { Icon, Outcome } from "./icons.jsx";
import { EXAMPLES, OUTCOME_LABEL, ROLE_LABELS, TOOL_GROUPS, groupOf, toolTitle } from "./catalog.js";
import { SchemaForm } from "./SchemaForm.jsx";
import { fmtMs } from "./views.jsx";
import { useJob } from "./JobsView.jsx";

/**
 * Palette ranking: the name before its hint; a whole substring first, then the name's initials
 * ("krt" -> KiCadRoutingTools), then the letters merely in order.
 */
export function score(q, label, hint) {
  const one = (raw, weight) => {
    if (!raw) return 0;
    const t = String(raw).toLowerCase();
    const at = t.indexOf(q);
    if (at >= 0) return weight * (100 - Math.min(at, 50));
    const initials = String(raw).split(/[\s_\-/().·]+|(?=[A-Z][a-z])/).filter(Boolean).map((w) => w[0].toLowerCase()).join("");
    if (inOrder(q, initials)) return weight * 40;
    return inOrder(q, t) ? weight * 5 : 0;
  };
  return Math.max(one(label, 2), one(hint, 1));
}

function inOrder(q, t) {
  let i = 0;
  for (const ch of t) if (ch === q[i]) i += 1;
  return i === q.length;
}

const matches = (q, ...texts) => !q || texts.some((t) => t && String(t).toLowerCase().includes(q));

/* ---------------------------------------------------------------- Explorer */

const BUILD_TOOL_GROUPS = new Set(["Board", "Sizing", "Mechanical"]);

export function Explorer({ tools, plugins, jobs, heldoutJobs = [], boards, selection, onSelect, engine, mode = "audit" }) {
  const [q, setQ] = useState("");
  const [toggled, setToggled] = useState(() => new Set());
  const query = q.trim().toLowerCase();
  const toggle = (key) => setToggled((s) => { const n = new Set(s); if (n.has(key)) n.delete(key); else n.add(key); return n; });

  const toolGroups = useMemo(() => {
    const by = new Map(TOOL_GROUPS.map(([g]) => [g, []]));
    for (const t of tools ?? []) {
      if (!matches(query, t.name, toolTitle(t.name), t.description)) continue;
      const g = groupOf(t.name);
      if (mode === "build" && !query && !BUILD_TOOL_GROUPS.has(g)) continue;
      if (!by.has(g)) by.set(g, []);
      by.get(g).push(t);
    }
    return [...by.entries()].filter(([, list]) => list.length);
  }, [tools, query, mode]);
  const pluginGroups = useMemo(() => {
    const by = new Map();
    for (const p of plugins ?? []) {
      if (!matches(query, p.name, p.role, p.licence, p.measured)) continue;
      if (!by.has(p.role)) by.set(p.role, []);
      by.get(p.role).push(p);
    }
    return [...by.entries()];
  }, [plugins, query]);

  // Sections start open and groups start closed; a filter opens everything, and the selection's group opens itself.
  const selectedGroup = selection?.kind === "tool" ? `tg-${groupOf(selection.id)}`
    : selection?.kind === "plugin" ? `pg-${(plugins ?? []).find((p) => p.name === selection.id)?.role}` : null;
  const sectionOpen = (key) => query !== "" || !toggled.has(key);
  const groupOpen = (key) => query !== "" || toggled.has(key) !== (key === selectedGroup);

  const sel = (kind, id) => selection?.kind === kind && selection?.id === id;
  const jobList = useMemo(() => (jobs ?? []).filter((j) => matches(query, j.name, j.title)), [jobs, query]);
  const heldoutList = heldoutJobs.filter((j) => matches(query, j.name, j.title));
  const boardList = useMemo(() => (boards ?? []).filter((b) => matches(query, b.name, b.title)), [boards, query]);
  const showTools = mode !== "learn" || query !== "";
  const showPlugins = mode === "audit" || query !== "";
  const nothing = query && !toolGroups.length && !pluginGroups.length && !jobList.length && !heldoutList.length && !boardList.length;

  return (
    <nav className="wb-explorer" aria-label="Explorer">
      <div className="wb-region-head">Explorer</div>
      <div className="wb-search">
        <Icon name="search" size={14} />
        <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter tools"
          aria-label="Filter tools" spellCheck={false} />
      </div>
      <div className="wb-tree-scroll">
        {engine === "offline" && (
          <p className="wb-explorer-note">The HS engine is not answering. Start it with <code>hs-serve</code>, then reload.</p>
        )}
        {engine === "static" && (
          <p className="wb-explorer-note">Browsing recorded showcase runs. Use the <strong>Preflight</strong> tab to check your own files locally, or run <code>hs-serve</code> for full simulators.</p>
        )}
        <TreeSection id="jobs" label="Client jobs" meta={jobs ? String(jobs.length + heldoutJobs.length) : null} open={sectionOpen("jobs")} onToggle={toggle}>
          {heldoutList.length > 0 && <TreeSection id="heldout" label="Held-out delivery" nested meta={String(heldoutList.length)} open={sectionOpen("heldout")} onToggle={toggle}>
            {heldoutList.map((j) => <TreeRow key={j.name} selected={sel("heldout", j.name)}
              onClick={() => onSelect({kind:"heldout",id:j.name})}
              label={j.title} labelClass="wb-cap-first" title={j.title + " · archived delivery evidence"} />)}
          </TreeSection>}
          {jobList.map((j) => (
            <TreeRow key={j.name} selected={sel("job", j.name)} onClick={() => onSelect({ kind: "job", id: j.name })}
              lead={<span className={`wb-mark-dot is-${j.ok == null ? "unknown" : j.ok ? "ok" : "failed"}`} aria-hidden="true" />}
              label={j.title} labelClass="wb-cap-first"
              title={`${j.title} · ${j.ok == null ? "suite not run" : j.ok ? "suite passed" : "suite failing"} · round ${j.rounds}`} />
          ))}
        </TreeSection>
        {boardList.length > 0 && (
          <TreeSection id="boards" label="Design-loop boards" meta={String(boardList.length)} open={sectionOpen("boards")} onToggle={toggle}>
            {boardList.map((b) => (
              <TreeRow key={b.name} selected={sel("board", b.name)} onClick={() => onSelect({ kind: "board", id: b.name })}
                lead={<span className="wb-mark-dot is-ok" aria-hidden="true" />}
                label={b.name} title={`${b.title} · ${b.parts_count} parts · ${b.nets_count} nets`} />
            ))}
          </TreeSection>
        )}
        {mode === "learn" && !query && (
          <p className="wb-explorer-note">Learn mode keeps the full {tools?.length ?? 87}-tool catalogue tucked away. Switch to <strong>Build</strong> or <strong>Audit</strong>, or type above to search any tool.</p>
        )}
        {showTools && (
          <TreeSection id="tools" label="HS tools" meta={tools ? String(tools.length) : null} open={sectionOpen("tools")} onToggle={toggle}>
            {toolGroups.map(([group, list]) => (
              <TreeSection key={group} id={`tg-${group}`} label={group} meta={String(list.length)} nested open={groupOpen(`tg-${group}`)} onToggle={toggle}>
                {list.map((t) => (
                  <TreeRow key={t.name} selected={sel("tool", t.name)} onClick={() => onSelect({ kind: "tool", id: t.name })}
                    label={toolTitle(t.name)} title={t.name} />
                ))}
              </TreeSection>
            ))}
          </TreeSection>
        )}
        {showPlugins && (
          <TreeSection id="plugins" label="Outside tools" meta={plugins ? String(plugins.length) : null} open={sectionOpen("plugins")} onToggle={toggle}>
            {pluginGroups.map(([role, list]) => (
              <TreeSection key={role} id={`pg-${role}`} label={ROLE_LABELS[role] ?? role} meta={String(list.length)} nested open={groupOpen(`pg-${role}`)} onToggle={toggle}>
                {list.map((p) => (
                  <TreeRow key={p.name} selected={sel("plugin", p.name)} onClick={() => onSelect({ kind: "plugin", id: p.name })}
                    label={p.name} title={`${p.name} · ${p.status} · ${p.licence}`} dim={p.status !== "integrated"} />
                ))}
              </TreeSection>
            ))}
          </TreeSection>
        )}
        {nothing && <p className="wb-explorer-note">Nothing matches “{q}”.</p>}
      </div>
    </nav>
  );
}

function TreeSection({ id, icon, label, meta, open, onToggle, nested, children }) {
  return (
    <div className={`wb-section${nested ? " is-nested" : ""}`}>
      <button type="button" className="wb-section-head" aria-expanded={open} onClick={() => onToggle(id)}>
        <Icon name="chevron" size={12} className={open ? "is-open" : ""} />
        {icon && <Icon name={icon} size={14} />}
        <span className="wb-section-label">{label}</span>
        {meta && <span className="wb-section-meta">{meta}</span>}
      </button>
      {open && <div className="wb-section-body" role="list">{children}</div>}
    </div>
  );
}

function TreeRow({ selected, onClick, lead, label, labelClass, sub, trail, title, dim }) {
  return (
    <button type="button" role="listitem" className={`wb-row${selected ? " is-selected" : ""}${dim ? " is-dim" : ""}`} onClick={onClick} title={title}
      aria-current={selected ? "true" : undefined}>
      {lead}
      <span className={`wb-row-label${labelClass ? ` ${labelClass}` : ""}`}>{label}</span>
      {sub && <span className="wb-row-sub">{sub}</span>}
      {trail}
    </button>
  );
}

/* ---------------------------------------------------------------- Inspector */

export function Inspector(props) {
  const { selection } = props;
  if (!selection) return <RunInspector {...props} />;
  if (selection.kind === "step") return <StepInspector {...props} />;
  if (selection.kind === "job") return <JobInspector {...props} />;
  if (selection.kind === "heldout") return <InspectorShell title="Held-out delivery" onClose={props.onClose}>
    <p className="wb-empty">Archived delivery evidence. No live job selected.</p>
  </InspectorShell>;
  if (selection.kind === "board") return <BoardInspector {...props} />;
  if (selection.kind === "tool") return <ToolInspector {...props} />;
  return <PluginInspector {...props} />;
}

function InspectorShell({ kind, title, sub, children, footer, onClose }) {
  return (
    <aside className="wb-inspector" aria-label="Inspector">
      <div className="wb-region-head">
        <span>Inspector</span>
        {onClose && (
          <button type="button" className="wb-insp-close" aria-label="Close inspector" onClick={onClose}>×</button>
        )}
      </div>
      <header className="wb-insp-head">
        <h2>{title}</h2>
        {(sub || kind) && (
          <p className="wb-insp-sub">
            {sub && <span className="mono">{sub}</span>}
            {sub && kind && <span aria-hidden="true"> · </span>}
            {kind && <span>{kind}</span>}
          </p>
        )}
      </header>
      <div className="wb-insp-body">{children}</div>
      {footer && <footer className="wb-insp-foot">{footer}</footer>}
    </aside>
  );
}

function Prop({ label, children, mono }) {
  return (
    <div className="wb-prop">
      <dt>{label}</dt>
      <dd className={mono ? "mono" : ""}>{children}</dd>
    </div>
  );
}

function RunInspector({ spine, onClose }) {
  const run = spine?.run;
  if (!spine) return <InspectorShell title="Run" onClose={onClose}><p className="wb-muted">Loading…</p></InspectorShell>;
  if (!run) return <InspectorShell title="No recorded run" onClose={onClose}><p className="wb-muted">Pick a tool on the left to run it.</p></InspectorShell>;
  return (
    <InspectorShell title={run.name} sub={`rev ${run.revision} · KiCad ${run.kicad}`} onClose={onClose}>
      <dl className="wb-props">
        <Prop label="Limits">{run.claim_boundary}</Prop>
        {run.not_checked?.length > 0 && (
          <Prop label="Not checked on this run">
            <ul className="wb-notchecked">{run.not_checked.map((t) => <li key={t}>{t}</li>)}</ul>
          </Prop>
        )}
        <Prop label="Record" mono>{run.record}</Prop>
      </dl>
      <p className="wb-muted">Pick a tool on the left to run it.</p>
    </InspectorShell>
  );
}

function StepInspector({ selection, spine, plugins, onSelect, onClose }) {
  const step = spine?.steps.find((s) => s.key === selection.id);
  if (!step) return <InspectorShell title="Step" onClose={onClose}><p className="wb-muted">Loading…</p></InspectorShell>;
  const names = new Set((plugins ?? []).map((p) => p.name));
  return (
    <InspectorShell kind={step.gate ? `step ${step.n} · gate` : `step ${step.n}`} title={step.title} onClose={onClose}>
      <dl className="wb-props">
        <Prop label="Runs">
          <span className="wb-chiplist">
            {step.runs.map((r) => names.has(r)
              ? <button key={r} type="button" className="wb-chip is-link" onClick={() => onSelect({ kind: "plugin", id: r })}><Icon name="plug" size={12} />{r}</button>
              : <span key={r} className="wb-chip">{r}</span>)}
          </span>
        </Prop>
        <Prop label={step.gate ? "Stops the run on" : "Hands on when"}>{step.stops_on ?? "—"}</Prop>
        <Prop label="This run">
          <span className="wb-inline"><Outcome outcome={step.run.outcome} /> {OUTCOME_LABEL[step.run.outcome]}</span>
          <span className="wb-block-line">{step.run.line}</span>
        </Prop>
        <Prop label="Record" mono>{spine.run?.record ?? "—"}</Prop>
      </dl>
      <button type="button" className="wb-btn" onClick={() => onSelect({ kind: "tool", id: step.tool })}>
        <Icon name="tool" size={14} /> Open {toolTitle(step.tool)}
      </button>
    </InspectorShell>
  );
}

function PluginInspector({ selection, plugins, spine, onSelect, onClose }) {
  const p = (plugins ?? []).find((x) => x.name === selection.id);
  if (!p) return <InspectorShell title="Outside tool" onClose={onClose}><p className="wb-muted">Loading…</p></InspectorShell>;
  const usedAt = (spine?.steps ?? []).filter((s) => s.runs.includes(p.name));
  return (
    <InspectorShell kind={`outside tool · ${(ROLE_LABELS[p.role] ?? p.role).toLowerCase()}`} title={p.name} onClose={onClose}>
      <dl className="wb-props">
        <Prop label="Status"><span className={`wb-row-tag st-${p.status}`}>{p.status}</span></Prop>
        <Prop label="Licence" mono>{p.licence}</Prop>
        <Prop label="How HS uses it">{p.how}</Prop>
        <Prop label="Measured">{p.measured ?? "not measured"}</Prop>
        {p.record && <Prop label="Record" mono>{p.record}</Prop>}
        {usedAt.length > 0 && (
          <Prop label="Spine steps">
            <span className="wb-chiplist">
              {usedAt.map((s) => (
                <button key={s.key} type="button" className="wb-chip is-link" onClick={() => onSelect({ kind: "step", id: s.key })}>
                  <span className="mono">{String(s.n).padStart(2, "0")}</span> {s.title}
                </button>
              ))}
            </span>
          </Prop>
        )}
      </dl>
      {p.source && /^https?:\/\//.test(p.source) && (
        <a className="wb-btn" href={p.source} target="_blank" rel="noreferrer"><Icon name="external" size={14} /> Source</a>
      )}
    </InspectorShell>
  );
}

function ToolInspector({ selection, tools, formValues, formErrors, onFieldChange, onLoadExample, onRun, runs, engine, onClose }) {
  const tool = (tools ?? []).find((t) => t.name === selection.id);
  if (!tool) return <InspectorShell title="Tool" onClose={onClose}><p className="wb-muted">Loading…</p></InspectorShell>;
  const running = runs.some((r) => r.tool === tool.name && r.status === "running");
  const isStatic = engine === "static";
  const last = runs.find((r) => r.tool === tool.name && r.status !== "running");
  const onKey = (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && !isStatic) { e.preventDefault(); onRun(tool); } };
  return (
    <InspectorShell kind={`HS tool · ${groupOf(tool.name).toLowerCase()}`} title={toolTitle(tool.name)} sub={tool.name} onClose={onClose}
      footer={
        <>
          {EXAMPLES[tool.name] && <button type="button" className="wb-btn" onClick={() => onLoadExample(tool)} disabled={running}>Load example</button>}
          <button type="button" className="wb-btn is-primary" onClick={() => onRun(tool)} disabled={running || isStatic}
            title={isStatic ? "Start hs-serve locally to run engine tools" : undefined} aria-keyshortcuts="Control+Enter">
            <Icon name="play" size={12} /> {running ? "Running…" : isStatic ? "Local engine only" : "Run"}
          </button>
        </>
      }>
      <p className="wb-desc">{tool.description}</p>
      <div onKeyDown={onKey}>
        <SchemaForm tool={tool} values={formValues[tool.name] ?? {}} errors={formErrors[tool.name]} disabled={running}
          onChange={(field, value) => onFieldChange(tool.name, field, value)} />
      </div>
      {last && (
        <p className="wb-lastrun">
          Last run: <span className={`wb-status is-${last.status}`}>{last.status === "ok" ? "ok" : last.status === "problems" ? "problems reported" : "request failed"}</span>
          {last.ms !== null && <span className="mono"> · {fmtMs(last.ms)}</span>}
        </p>
      )}
    </InspectorShell>
  );
}

/* ---------------------------------------------------------------- Console */

export function ConsolePanel({ runs, system, activeRunId, onOpenRun, onClear, open, onToggle }) {
  const [only, setOnly] = useState("all");
  const listRef = useRef(null);
  const shown = runs.filter((r) => only === "all" || r.status === "problems" || r.status === "error");
  useEffect(() => { if (listRef.current) listRef.current.scrollTop = 0; }, [runs.length]);
  const latest = runs[0]
    ? { time: runs[0].time, level: runs[0].status, text: `${runs[0].tool} · ${lineOf(runs[0])}` }
    : system[0];
  return (
    <section className={`wb-console${open ? " is-open" : ""}`} aria-label="Console">
      <header className="wb-panel-head wb-region-head">
        <button type="button" className="wb-console-toggle" aria-expanded={open} onClick={onToggle}>
          <Icon name="chevron" size={12} className={open ? "is-open is-up" : ""} />
          <h2>Console</h2>
          {runs.length > 0 && <span className="wb-section-meta">{runs.length}</span>}
        </button>
        {!open && latest && (
          <span className="wb-console-latest">
            <span className={`wb-log-dot is-${latest.level}`} aria-hidden="true" />
            <span className="wb-log-text">{latest.text}</span>
          </span>
        )}
        {open && (
          <>
            <div className="wb-seg" role="group" aria-label="Show">
              <button type="button" aria-pressed={only === "all"} onClick={() => setOnly("all")}>All</button>
              <button type="button" aria-pressed={only === "problems"} onClick={() => setOnly("problems")}>Problems</button>
            </div>
            <button type="button" className="wb-ghost" onClick={onClear} disabled={!runs.length}>Clear</button>
          </>
        )}
      </header>
      {open && (
        <ol className="wb-log" ref={listRef}>
          {shown.map((r) => (
            <li key={r.id}>
              <button type="button" className={`wb-logrow is-${r.status}${r.id === activeRunId ? " is-active" : ""}`} onClick={() => onOpenRun(r.id)}>
                <span className="mono wb-log-time">{r.time}</span>
                <span className={`wb-log-dot is-${r.status}`} aria-hidden="true" />
                <span className="mono wb-log-tool">{r.tool}</span>
                <span className="wb-log-text">{lineOf(r)}</span>
                {r.ms !== null && <span className="mono wb-log-ms">{fmtMs(r.ms)}</span>}
              </button>
            </li>
          ))}
          {system.map((s, i) => (
            <li key={`s${i}`} className="wb-logrow is-system">
              <span className="mono wb-log-time">{s.time}</span>
              <span className={`wb-log-dot is-${s.level}`} aria-hidden="true" />
              <span className="wb-log-text">{s.text}</span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function lineOf(r) {
  return r.status === "running" ? "running…" : r.status === "error" ? r.error : summaryText(r.env);
}

function summaryText(env) {
  if (!env) return "";
  const s = typeof env.summary === "string" ? env.summary : env.summary ? JSON.stringify(env.summary) : "";
  const n = env.problems?.length ?? 0;
  return n ? `${s}${s ? " · " : ""}${n} problem${n === 1 ? "" : "s"}` : s;
}

/* ---------------------------------------------------------------- Command palette */

export function Palette({ open, onClose, spine, tools, plugins, onSelect }) {
  const [q, setQ] = useState("");
  const [i, setI] = useState(0);
  const inputRef = useRef(null);
  useEffect(() => { if (open) { setQ(""); setI(0); } }, [open]);
  const items = useMemo(() => {
    const all = [
      ...(spine?.steps ?? []).map((s) => ({ kind: "step", id: s.key, label: `${String(s.n).padStart(2, "0")} ${s.title}`, hint: s.runs.join(" · ") })),
      ...(tools ?? []).map((t) => ({ kind: "tool", id: t.name, label: toolTitle(t.name), hint: t.name })),
      ...(plugins ?? []).map((p) => ({ kind: "plugin", id: p.name, label: p.name, hint: `${ROLE_LABELS[p.role] ?? p.role} · ${p.licence}` })),
    ];
    const query = q.trim().toLowerCase();
    if (!query) return all.slice(0, 60);
    let scored = all.map((x) => ({ x, s: score(query, x.label, x.hint) })).filter((r) => r.s > 0);
    if (scored.some((r) => r.s >= 40)) scored = scored.filter((r) => r.s >= 40);
    scored.sort((a, b) => b.s - a.s);
    return scored.slice(0, 60).map((r) => r.x);
  }, [q, spine, tools, plugins]);
  if (!open) return null;
  const choose = (item) => { if (item) { onSelect({ kind: item.kind, id: item.id }); onClose(); } };
  const onKey = (e) => {
    if (e.key === "Escape") { e.preventDefault(); onClose(); }
    else if (e.key === "ArrowDown") { e.preventDefault(); setI((x) => Math.min(items.length - 1, x + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setI((x) => Math.max(0, x - 1)); }
    else if (e.key === "Enter") { e.preventDefault(); choose(items[i]); }
  };
  const KIND = { step: "Step", tool: "Tool", plugin: "Outside" };
  return (
    <div className="wb-palette-scrim" onMouseDown={onClose}>
      <div className="wb-palette" role="dialog" aria-modal="true" aria-label="Jump to" onMouseDown={(e) => e.stopPropagation()} onKeyDown={onKey}>
        <div className="wb-search is-large">
          <Icon name="search" size={16} />
          <input ref={inputRef} autoFocus value={q} onChange={(e) => { setQ(e.target.value); setI(0); }} placeholder="Jump to a step, tool or outside tool"
            aria-label="Jump to" aria-controls="wb-palette-list" aria-activedescendant={items[i] ? `bp-${i}` : undefined} spellCheck={false} />
          <kbd>Esc</kbd>
        </div>
        <ul id="wb-palette-list" role="listbox" className="wb-palette-list">
          {items.map((it, n) => (
            <li key={`${it.kind}:${it.id}`} id={`bp-${n}`} role="option" aria-selected={n === i}
              className={n === i ? "is-active" : ""} onMouseEnter={() => setI(n)} onMouseDown={(e) => { e.preventDefault(); choose(it); }}>
              <span className="wb-palette-kind">{KIND[it.kind]}</span>
              <span className="wb-palette-label">{it.label}</span>
              <span className="mono wb-palette-hint">{it.hint}</span>
            </li>
          ))}
          {!items.length && <li className="wb-palette-empty">Nothing matches.</li>}
        </ul>
      </div>
    </div>
  );
}

function BoardInspector({ selection, boards, onClose }) {
  const b = (boards ?? []).find((x) => x.name === selection.id);
  if (!b) return <InspectorShell title={selection.id} kind="design-loop board" onClose={onClose}><p className="wb-muted">Loading…</p></InspectorShell>;
  return (
    <InspectorShell title={b.title} sub={b.name} kind="design-loop board" onClose={onClose}>
      <dl className="wb-props">
        <Prop label="Parts" mono>{b.parts_count}</Prop>
        <Prop label="Nets" mono>{b.nets_count}</Prop>
        {b.size_mm && <Prop label="Outline" mono>{b.size_mm[0]} × {b.size_mm[1]} mm</Prop>}
        <Prop label="Record" mono>{b.source}</Prop>
      </dl>
      <p className="wb-muted">Synthesized by HS from a public README and checked in KiCad; not fabricated or bench-tested.</p>
    </InspectorShell>
  );
}

/* ---------------------------------------------------------------- Job inspector */

function JobInspector({ selection, onClose }) {
  const { job, error } = useJob(selection.id);
  const ntd = (v) => (v == null ? "—" : `NT$${Math.round(Number(v)).toLocaleString("en-US")}`);
  if (error) return <InspectorShell title={selection.id} kind="client job" onClose={onClose}><p className="wb-muted">{error}</p></InspectorShell>;
  if (!job) return <InspectorShell title={selection.id} kind="client job" onClose={onClose}><p className="wb-muted">Loading…</p></InspectorShell>;
  return (
    <InspectorShell
      title={job.title}
      sub={job.name}
      kind="client job"
      onClose={onClose}
    >
      <p className="wb-desc">{job.intro}</p>
      <dl className="wb-props">
        <Prop label="Acceptance suite">
          <span className={`wb-status is-${job.ok ? "ok" : "problems"}`}>{job.ok == null ? "Not run" : job.ok ? "passed" : "failing"}</span>
          <span className="mono"> after {job.rounds} design rounds</span>
        </Prop>
        {Object.entries(job.tally).map(([k, t]) => (
          <Prop key={k} label={k.toLowerCase() === "scenarios" ? "Scenarios" : `${k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())} scenarios`} mono>
            {t.passed} of {t.total} pass
          </Prop>
        ))}
        <Prop label="Quote, incl. tax" mono>{ntd(job.quote_ntd)}</Prop>
        <Prop label="Parts" mono>{ntd(job.parts_ntd)}</Prop>
        {job.controller?.part && <Prop label="Controller">{job.controller.part}</Prop>}
        <Prop label="Kit" mono>{job.kit.length} files</Prop>
        <Prop label="Record" mono>{job.source}</Prop>
      </dl>
      <p className="wb-muted">Simulated and drawn, not built: the kit has not been assembled or run on real equipment.</p>
    </InspectorShell>
  );
}
