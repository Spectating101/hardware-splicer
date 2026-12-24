/**
 * Interactive SVG diagram pinning Preflight findings directly onto PCB pours/parts,
 * KiCad netlists, or SPICE control-panel subcircuits.
 */

function findingMatchesTarget(finding, matcher) {
  const t = finding?.target;
  if (!t) return false;
  return matcher(t);
}

function findIndexFor(findings, matcher) {
  return findings.findIndex((f) => findingMatchesTarget(f, matcher));
}

function PcbDiagram({ artifact, findings, selectedIndex, onSelectFinding }) {
  const outline = artifact.outline_mm || [0, 0, 60, 40];
  const [ox0, oy0, ox1, oy1] = outline;
  const bw = Math.max(10, ox1 - ox0);
  const bh = Math.max(10, oy1 - oy0);
  const unplaced = (artifact.parts || []).filter((p) => !p.xy);
  const placed = (artifact.parts || []).filter((p) => p.xy);
  const trayW = unplaced.length ? Math.max(18, bw * 0.34) : 0;
  const pad = 4;
  const vbW = bw + trayW + pad * 2 + (trayW ? 4 : 0);
  const vbH = bh + pad * 2;

  const active = selectedIndex != null ? findings[selectedIndex] : null;

  return (
    <div className="wb-pf-diagram" data-testid="preflight-diagram">
      <div className="wb-pf-diagram-head">
        <span className="wb-eyebrow mono">Board geometry · {bw.toFixed(1)} × {bh.toFixed(1)} mm</span>
        <span className="wb-note">Click any highlighted part or copper pour to jump to its finding.</span>
      </div>
      <svg viewBox={`${ox0 - pad} ${oy0 - pad} ${vbW} ${vbH}`} role="img" aria-label="PCB layout and preflight overlay">
        <rect x={ox0} y={oy0} width={bw} height={bh} rx={0.8} className="wb-diag-board" />
        {(artifact.pours || []).map((pour) => {
          if (!pour.rect) return null;
          const [x0, y0, x1, y1] = pour.rect;
          const idx = findIndexFor(findings, (t) => t.kind === "pour" && t.index === pour.index);
          const isSel = selectedIndex != null && idx === selectedIndex;
          const isBad = idx >= 0;
          return (
            <g key={`pour-${pour.index}`} className={`wb-diag-pour${isBad ? " is-bad" : ""}${isSel ? " is-selected" : ""}`}
              onClick={() => idx >= 0 && onSelectFinding?.(idx)} style={{ cursor: idx >= 0 ? "pointer" : "default" }}>
              <rect x={x0} y={y0} width={Math.max(0.5, x1 - x0)} height={Math.max(0.5, y1 - y0)} />
              <title>{`Pour #${pour.index + 1}: ${pour.net} (${pour.layer})`}</title>
            </g>
          );
        })}
        {placed.map((part) => {
          const [px, py] = part.xy;
          const idx = findIndexFor(findings, (t) => t.kind === "part" && t.ref === part.ref);
          const isSel = active?.target?.kind === "part" && active.target.ref === part.ref;
          const isBad = idx >= 0 || !part.hasFootprint;
          const rW = Math.max(2.6, bw * 0.065);
          const rH = Math.max(2.0, bh * 0.06);
          return (
            <g key={part.ref} className={`wb-diag-part${isBad ? " is-bad" : ""}${isSel ? " is-selected" : ""}`}
              onClick={() => idx >= 0 && onSelectFinding?.(idx)} style={{ cursor: idx >= 0 ? "pointer" : "default" }}>
              <rect x={px - rW / 2} y={py - rH / 2} width={rW} height={rH} rx={0.4} />
              <text x={px} y={py - rH / 2 - 0.8} textAnchor="middle">{part.ref}</text>
              <title>{`${part.ref} (${part.value || "part"})`}</title>
            </g>
          );
        })}
        {unplaced.length > 0 && (
          <g className="wb-diag-tray">
            <text x={ox1 + 4} y={oy0 + 2.5} className="wb-diag-tray-title">Unplaced ({unplaced.length})</text>
            {unplaced.slice(0, 12).map((part, k) => {
              const y = oy0 + 4.5 + k * 4.4;
              const idx = findIndexFor(findings, (t) => t.kind === "part" && t.ref === part.ref);
              const isSel = active?.target?.kind === "part" && active.target.ref === part.ref;
              const isBad = idx >= 0;
              return (
                <g key={part.ref} className={`wb-diag-chip${isBad ? " is-bad" : ""}${isSel ? " is-selected" : ""}`}
                  onClick={() => idx >= 0 && onSelectFinding?.(idx)} style={{ cursor: idx >= 0 ? "pointer" : "default" }}>
                  <rect x={ox1 + 4} y={y} width={Math.max(12, trayW - 3)} height={3.6} rx={0.5} />
                  <text x={ox1 + 5.2} y={y + 2.5}>{part.ref}{part.edge ? " (edge)" : ""}</text>
                </g>
              );
            })}
          </g>
        )}
      </svg>
    </div>
  );
}

function NetTopologyDiagram({ artifact, findings, selectedIndex, onSelectFinding }) {
  const comps = (artifact.components || []).slice(0, 10);
  const nets = (artifact.nets || []).filter((n) => !/^GND$/i.test(n.name)).slice(0, 10);
  const rows = Math.max(comps.length, nets.length, 2);
  const h = 24 + rows * 28;
  const w = 520;
  const active = selectedIndex != null ? findings[selectedIndex] : null;

  const compPos = new Map();
  comps.forEach((c, i) => compPos.set(c.ref, { x: 24, y: 24 + i * 28 }));
  const netPos = new Map();
  nets.forEach((n, i) => netPos.set(n.name, { x: 320, y: 24 + i * 28 }));

  return (
    <div className="wb-pf-diagram" data-testid="preflight-diagram">
      <div className="wb-pf-diagram-head">
        <span className="wb-eyebrow mono">Net &amp; part topology</span>
        <span className="wb-note">Flagged parts and nets light up; click a node or net to focus its finding.</span>
      </div>
      <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label="Schematic net topology and preflight findings">
        {nets.flatMap((n) => {
          const np = netPos.get(n.name);
          const idx = findIndexFor(findings, (t) => t.kind === "net" && t.net === n.name);
          const isSel = active?.target?.kind === "net" && active.target.net === n.name;
          const isBad = idx >= 0;
          return (n.refs || []).map((ref) => {
            const cp = compPos.get(ref);
            if (!cp || !np) return null;
            return (
              <line key={`${n.name}-${ref}`} x1={cp.x + 140} y1={cp.y + 10} x2={np.x} y2={np.y + 10}
                className={`wb-diag-wire${isBad ? " is-bad" : ""}${isSel ? " is-selected" : ""}`} />
            );
          });
        })}
        {comps.map((c) => {
          const p = compPos.get(c.ref);
          const idx = findIndexFor(findings, (t) => (t.kind === "part" && t.ref === c.ref) || (t.kind === "net" && (t.refs || []).includes(c.ref)));
          const isSel = active?.target?.kind === "part"
            ? active.target.ref === c.ref
            : (active?.target?.refs || []).includes(c.ref);
          const isBad = idx >= 0;
          return (
            <g key={c.ref} className={`wb-diag-node${isBad ? " is-bad" : ""}${isSel ? " is-selected" : ""}`}
              onClick={() => idx >= 0 && onSelectFinding?.(idx)} style={{ cursor: idx >= 0 ? "pointer" : "default" }}>
              <rect x={p.x} y={p.y} width={140} height={20} rx={4} />
              <text x={p.x + 8} y={p.y + 13}>{c.ref} · {String(c.value || "").slice(0, 14)}</text>
            </g>
          );
        })}
        {nets.map((n) => {
          const p = netPos.get(n.name);
          const idx = findIndexFor(findings, (t) => t.kind === "net" && t.net === n.name);
          const isSel = active?.target?.kind === "net" && active.target.net === n.name;
          const isBad = idx >= 0;
          return (
            <g key={n.name} className={`wb-diag-node${isBad ? " is-bad" : ""}${isSel ? " is-selected" : ""}`}
              onClick={() => idx >= 0 && onSelectFinding?.(idx)} style={{ cursor: idx >= 0 ? "pointer" : "default" }}>
              <rect x={p.x} y={p.y} width={176} height={20} rx={4} />
              <text x={p.x + 8} y={p.y + 13}>{n.name.slice(0, 22)}</text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function SpiceDiagram({ artifact, findings, selectedIndex, onSelectFinding }) {
  const insts = (artifact.instances || []).slice(0, 12);
  const h = 24 + Math.max(insts.length, 2) * 28;
  const active = selectedIndex != null ? findings[selectedIndex] : null;

  return (
    <div className="wb-pf-diagram" data-testid="preflight-diagram">
      <div className="wb-pf-diagram-head">
        <span className="wb-eyebrow mono">{artifact.deck ? "The parts of the simulation" : "SPICE world-model block map"}</span>
        <span className="wb-note">{artifact.deck ? "Each part with the points it is joined to." : "Blocked ideal sources, unknown subcircuits, and shadowed world parts are marked."}</span>
      </div>
      <svg viewBox={`0 0 520 ${h}`} role="img" aria-label="SPICE instances and sandbox check diagram">
        {insts.map((inst, i) => {
          const y = 16 + i * 28;
          const idx = findIndexFor(findings, (t) =>
            (t.kind === "part" && t.ref === inst.ref) || (t.kind === "subckt" && t.name === inst.model));
          const isSel = active?.target?.kind === "part" && active.target.ref === inst.ref;
          const isBad = idx >= 0;
          return (
            <g key={`${inst.ref}-${i}`} className={`wb-diag-node${isBad ? " is-bad" : ""}${isSel ? " is-selected" : ""}`}
              onClick={() => idx >= 0 && onSelectFinding?.(idx)} style={{ cursor: idx >= 0 ? "pointer" : "default" }}>
              <rect x={20} y={y} width={480} height={22} rx={4} />
              <text x={30} y={y + 14}>{inst.ref} → {inst.model} ({(inst.nodes || []).slice(0, 4).join(", ")})</text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function PlcDiagram({ artifact, findings, selectedIndex, onSelectFinding }) {
  const inputs = (artifact.inputs || []).slice(0, 7);
  const outputs = (artifact.outputs || []).slice(0, 7);
  const regs = (artifact.registers || []).slice(0, 5);
  const rows = Math.max(inputs.length, outputs.length, regs.length + 1, 3);
  const h = Math.max(110, 28 + rows * 26);
  const loopIdx = findIndexFor(findings, (t) => t.kind === "loop");
  const loopSel = selectedIndex != null && loopIdx === selectedIndex;

  return (
    <div className="wb-pf-diagram" data-testid="preflight-diagram">
      <div className="wb-pf-diagram-head">
        <span className="wb-eyebrow mono">PLC scan &amp; I/O block · {artifact.program_name || "main"}</span>
        <span className="wb-note">Volatile registers, unbounded scan loops, and unguarded analog/output blocks light up.</span>
      </div>
      <svg viewBox={`0 0 520 ${h}`} role="img" aria-label="PLC I/O, latched registers, and scan loop diagram">
        {inputs.map((inp, i) => {
          const y = 20 + i * 26;
          const idx = findIndexFor(findings, (t) => t.kind === "io" && t.group === "inputs");
          const isBad = idx >= 0 && /^%IW/i.test(inp.addr);
          const isSel = isBad && selectedIndex != null && idx === selectedIndex;
          return (
            <g key={`in-${inp.addr}-${i}`} className={`wb-diag-node${isBad ? " is-bad" : ""}${isSel ? " is-selected" : ""}`}
              onClick={() => isBad && onSelectFinding?.(idx)} style={{ cursor: isBad ? "pointer" : "default" }}>
              <line x1={152} y1={y + 10} x2={182} y2={y + 10} className={`wb-diag-wire${isBad ? " is-bad" : ""}${isSel ? " is-selected" : ""}`} />
              <rect x={14} y={y} width={138} height={20} rx={4} />
              <text x={20} y={y + 13}>{inp.addr} · {inp.name.slice(0, 11)}</text>
            </g>
          );
        })}

        <g className={`wb-diag-node${loopIdx >= 0 ? " is-bad" : ""}${loopSel ? " is-selected" : ""}`}
          onClick={() => loopIdx >= 0 && onSelectFinding?.(loopIdx)} style={{ cursor: loopIdx >= 0 ? "pointer" : "default" }}>
          <rect x={182} y={20} width={156} height={38} rx={5} />
          <text x={192} y={36}>PROGRAM {String(artifact.program_name || "main").slice(0, 12)}</text>
          <text x={192} y={50}>{loopIdx >= 0 ? "⚠ Unbounded scan loop" : "Cyclic 20 ms scan"}</text>
        </g>

        {regs.map((reg, i) => {
          const y = 68 + i * 26;
          const idx = findIndexFor(findings, (t) => t.kind === "register" && t.name === reg.addr);
          const isBad = idx >= 0;
          const isSel = isBad && selectedIndex != null && idx === selectedIndex;
          const tag = reg.dRegs?.[0] || reg.addr;
          return (
            <g key={`reg-${reg.addr}-${i}`} className={`wb-diag-node${isBad ? " is-bad" : ""}${isSel ? " is-selected" : ""}`}
              onClick={() => isBad && onSelectFinding?.(idx)} style={{ cursor: isBad ? "pointer" : "default" }}>
              <rect x={182} y={y} width={156} height={20} rx={4} />
              <text x={190} y={y + 13}>{tag} · {reg.name.slice(0, 14)}</text>
            </g>
          );
        })}

        {outputs.map((out, i) => {
          const y = 20 + i * 26;
          const idx = findIndexFor(findings, (t) => t.kind === "io" && t.group === "outputs");
          const isBad = idx >= 0;
          const isSel = isBad && selectedIndex != null && idx === selectedIndex;
          return (
            <g key={`out-${out.addr}-${i}`} className={`wb-diag-node${isBad ? " is-bad" : ""}${isSel ? " is-selected" : ""}`}
              onClick={() => isBad && onSelectFinding?.(idx)} style={{ cursor: isBad ? "pointer" : "default" }}>
              <line x1={338} y1={y + 10} x2={368} y2={y + 10} className={`wb-diag-wire${isBad ? " is-bad" : ""}${isSel ? " is-selected" : ""}`} />
              <rect x={368} y={y} width={138} height={20} rx={4} />
              <text x={374} y={y + 13}>{out.addr} · {out.name.slice(0, 11)}</text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export function PreflightDiagram({ artifact, findings = [], selectedIndex = null, onSelectFinding }) {
  if (!artifact) return null;
  if (artifact.kind === "pcb") {
    return <PcbDiagram artifact={artifact} findings={findings} selectedIndex={selectedIndex} onSelectFinding={onSelectFinding} />;
  }
  if (artifact.kind === "netlist") {
    return <NetTopologyDiagram artifact={artifact} findings={findings} selectedIndex={selectedIndex} onSelectFinding={onSelectFinding} />;
  }
  if (artifact.kind === "spice") {
    return <SpiceDiagram artifact={artifact} findings={findings} selectedIndex={selectedIndex} onSelectFinding={onSelectFinding} />;
  }
  if (artifact.kind === "plc") {
    return <PlcDiagram artifact={artifact} findings={findings} selectedIndex={selectedIndex} onSelectFinding={onSelectFinding} />;
  }
  return null;
}
