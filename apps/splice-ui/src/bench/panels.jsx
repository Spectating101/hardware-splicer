import { useMemo, useState } from "react";
import { Icon } from "./icons.jsx";
import { ROLE_LABELS, TOOL_GROUPS, groupOf, toolTitle } from "./catalog.js";
import { SchemaForm } from "./SchemaForm.jsx";
import { fmtMs } from "./views.jsx";

/**
 * How well a tool matches: the name before its hint; a whole substring first, then the name's initials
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

/* ---------------------------------------------------------------- The list */

/** Every HS tool and every outside tool, found by name, by initials ("krt") or by what it does. */
export function Catalogue({ tools, plugins, selection, onSelect }) {
  const [q, setQ] = useState("");
  const [toggled, setToggled] = useState(() => new Set());
  const query = q.trim().toLowerCase();
  const toggle = (key) => setToggled((s) => { const n = new Set(s); if (n.has(key)) n.delete(key); else n.add(key); return n; });
  // A close match by name hides the ones that only mention the word; with no such match every mention counts.
  const found = useMemo(() => {
    const rows = [...(tools ?? []).map((t) => ({ kind: "tool", id: t.name, label: toolTitle(t.name), group: groupOf(t.name), title: t.name, s: score(query, toolTitle(t.name), t.name), says: t.description })),
      ...(plugins ?? []).map((p) => ({ kind: "plugin", id: p.name, label: p.name, group: ROLE_LABELS[p.role] ?? p.role, title: `${p.name}, ${p.licence}`, s: score(query, p.name, `${p.role} ${p.licence}`), says: p.how, dim: p.status !== "integrated" }))];
    if (!query) return rows;
    const near = rows.filter((r) => r.s >= 40);
    return (near.length ? near : rows.filter((r) => r.s > 0 || r.says?.toLowerCase().includes(query))).sort((a, b) => b.s - a.s);
  }, [tools, plugins, query]);
  const grouped = (kind) => {
    const by = new Map(kind === "tool" ? TOOL_GROUPS.map(([g]) => [g, []]) : []);
    for (const r of found) if (r.kind === kind) by.set(r.group, [...(by.get(r.group) ?? []), r]);
    return [...by].filter(([, list]) => list.length);
  };
  const row = (r) => <TreeRow key={`${r.kind} ${r.id}`} selected={selection?.kind === r.kind && selection?.id === r.id} dim={r.dim} label={r.label} title={r.title} onClick={() => onSelect({ kind: r.kind, id: r.id })} />;
  const open = (key, group, kind) => toggled.has(key) !== (selection?.kind === kind && found.some((r) => r.kind === kind && r.id === selection.id && r.group === group));
  return (
    <nav className="wb-explorer" aria-label="Every tool">
      <div className="wb-search"><Icon name="search" size={14} />
        <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a tool" aria-label="Find a tool" spellCheck={false}
          onKeyDown={(e) => { if (e.key === "Enter" && query && found[0]) { e.preventDefault(); onSelect({ kind: found[0].kind, id: found[0].id }); } }} /></div>
      <div className="wb-tree-scroll">
        {tools == null ? <p className="wb-explorer-note" role="status">Opening the list…</p>
          : query ? <div role="list">{found.map(row)}{!found.length && <p className="wb-explorer-note">Nothing matches “{q}”.</p>}</div>
          : [["tool", "HS tools", tools], ["plugin", "Outside tools HS uses", plugins ?? []]].map(([kind, name, all]) => all.length > 0 && <section key={kind} aria-label={name}>
            <h2 className="wb-tree-head">{name} <span className="wb-section-meta">{all.length}</span></h2>
            {grouped(kind).map(([group, list]) => <TreeSection key={group} id={`${kind}-${group}`} label={group} meta={String(list.length)} open={open(`${kind}-${group}`, group, kind)} onToggle={toggle}>{list.map(row)}</TreeSection>)}
          </section>)}
      </div>
    </nav>
  );
}

function TreeSection({ id, label, meta, open, onToggle, children }) {
  return (
    <div className="wb-section">
      <button type="button" className="wb-section-head" aria-expanded={open} onClick={() => onToggle(id)}>
        <Icon name="chevron" size={12} className={open ? "is-open" : ""} />
        <span className="wb-section-label">{label}</span>
        {meta && <span className="wb-section-meta">{meta}</span>}
      </button>
      {open && <div className="wb-section-body" role="list">{children}</div>}
    </div>
  );
}

function TreeRow({ selected, onClick, label, title, dim }) {
  return (
    <button type="button" role="listitem" className={`wb-row${selected ? " is-selected" : ""}${dim ? " is-dim" : ""}`} onClick={onClick} title={title}
      aria-current={selected ? "true" : undefined}>
      <span className="wb-row-label">{label}</span>
    </button>
  );
}

/* ---------------------------------------------------------------- One tool */

function Shell({ kind, title, sub, children, footer }) {
  return (
    <section className="wb-inspector" aria-label={title}>
      <header className="wb-insp-head">
        <h2>{title}</h2>
        {(sub || kind) && <p className="wb-insp-sub">{sub && <span className="mono">{sub}</span>}{sub && kind && <span aria-hidden="true"> · </span>}{kind && <span>{kind}</span>}</p>}
      </header>
      <div className="wb-insp-body">{children}</div>
      {footer && <footer className="wb-insp-foot">{footer}</footer>}
    </section>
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

export function PluginSheet({ plugin: p, spine }) {
  const usedAt = (spine?.steps ?? []).filter((s) => s.runs.includes(p.name));
  return (
    <Shell kind={`outside tool · ${(ROLE_LABELS[p.role] ?? p.role).toLowerCase()}`} title={p.name}>
      <dl className="wb-props">
        <Prop label="Status"><span className={`wb-row-tag st-${p.status}`}>{p.status}</span></Prop>
        <Prop label="Licence" mono>{p.licence}</Prop>
        <Prop label="How HS uses it">{p.how}</Prop>
        <Prop label="Measured">{p.measured ?? "not measured"}</Prop>
        {p.record && <Prop label="Record" mono>{p.record}</Prop>}
        {usedAt.length > 0 && <Prop label="Used when HS draws a board, to">{usedAt.map((s) => s.title).join(", ")}</Prop>}
      </dl>
      {p.source && /^https?:\/\//.test(p.source) && <a className="wb-btn" href={p.source} target="_blank" rel="noreferrer"><Icon name="external" size={14} /> Source</a>}
    </Shell>
  );
}

/** A tool's inputs. ``suggest`` holds the open project's files that fit each input, so a person picks instead of typing. */
export function ToolSheet({ tool, suggest, values, errors, onChange, onLoadExample, onRun, runs, engine }) {
  const running = runs.some((r) => r.tool === tool.name && r.status === "running");
  const off = engine !== "connected";
  const onKey = (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && !off) { e.preventDefault(); onRun(); } };
  return (
    <Shell title={toolTitle(tool.name)} sub={tool.name}
      footer={<>
        {onLoadExample && <button type="button" className="wb-btn" onClick={onLoadExample} disabled={running}>Fill in an example</button>}
        <button type="button" className="wb-btn is-primary" onClick={onRun} disabled={running || off} title={off ? "Start hs-serve to run tools" : undefined} aria-keyshortcuts="Control+Enter">
          <Icon name="play" size={12} /> {running ? "Running…" : "Run"}</button>
      </>}>
      <p className="wb-desc">{tool.description}</p>
      <div onKeyDown={onKey}><SchemaForm tool={tool} values={values} errors={errors} suggest={suggest} disabled={running} onChange={onChange} /></div>
    </Shell>
  );
}

/* ---------------------------------------------------------------- Runs so far */

/** What was run in this sitting, newest first; pressing one shows its result again. */
export function RunList({ runs, activeRunId, onOpenRun }) {
  if (!runs.length) return null;
  return (
    <section className="wb-runs" aria-label="Runs so far">
      <h3>Runs so far</h3>
      <ol>{runs.map((r) => (
        <li key={r.id}><button type="button" className={r.id === activeRunId ? "is-active" : ""} aria-current={r.id === activeRunId ? "true" : undefined} onClick={() => onOpenRun(r.id)}>
          <span className={`wb-log-dot is-${r.status}`} aria-hidden="true" /><strong>{toolTitle(r.tool)}</strong><span className="wb-log-text">{lineOf(r)}</span>
          <span className="mono">{r.time}{r.ms != null && `, ${fmtMs(r.ms)}`}</span></button></li>))}</ol>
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
