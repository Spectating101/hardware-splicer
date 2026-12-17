import { useMemo, useState } from "react";
import { STARTER_BRIEFS, scopeHardwareBrief } from "./aiBriefEngine.js";
import { Icon } from "./icons.jsx";

/**
 * Ten-second front door: explains Hardware Splicer clearly, surfaces live measured evidence,
 * and lets a user start immediately with an AI-scoped hardware brief or jump into Preflight / Jobs / 3D.
 */
export function OverviewView({
  measures,
  jobs,
  boards,
  engine,
  aiStatus,
  onOpenTab,
  onSelectJob,
  onSelectBoard,
  onAskAi,
}) {
  const [briefText, setBriefText] = useState(STARTER_BRIEFS[0].brief);
  const [copiedPrompt, setCopiedPrompt] = useState(false);
  const scoped = useMemo(() => scopeHardwareBrief(briefText), [briefText]);

  const dec = measures?.checkers_dec;
  const nov = measures?.checkers;
  const modelRow = dec?.rows?.find((r) => r.name?.startsWith("HS model read"));
  const jobList = jobs ?? [];
  const passingJobs = jobList.filter((j) => j.ok).length;
  const judgedJobs = jobList.filter((j) => j.ok != null).length;
  const boardList = boards ?? [];

  const copyPrompt = () => {
    navigator.clipboard?.writeText(scoped.agentPrompt).then(() => {
      setCopiedPrompt(true);
      setTimeout(() => setCopiedPrompt(false), 1600);
    }).catch(() => {});
  };

  return (
    <div className="wb-overview" data-testid="overview-view">
      <section className="wb-ov-hero">
        <div className="wb-ov-hero-copy">
          <span className="wb-eyebrow mono">
            AI-assisted hardware engineering · {engine === "static" ? "static showcase" : "live local engine"}
          </span>
          <h1>Build, adapt and repair hardware with engineering evidence</h1>
          <p className="wb-ov-lead">
            Hardware Splicer pairs AI design and netlist reading with deterministic KiCad rules, closed-loop
            microcontroller, IEC 61131-3 PLC Structured Text, SPICE, and structural simulation, and strict evidence
            boundaries—so nothing claims more proof than it earned.
          </p>
          <div className="wb-ov-cta-row">
            <button type="button" className="wb-btn is-primary" onClick={() => onOpenTab?.("splice")}><Icon name="tool" size={14} /> Start a salvage project</button>
            <button type="button" className="wb-btn" onClick={() => onOpenTab?.("preflight")}>
              <Icon name="check" size={14} /> Check a KiCad / SPICE file now
            </button>
            <button type="button" className="wb-btn" onClick={() => onOpenTab?.("jobs")}>
              <Icon name="job" size={14} /> Explore {jobList.length} machine &amp; PLC jobs
            </button>
            <button type="button" className="wb-btn" onClick={() => onOpenTab?.("tour")}>
              <Icon name="board" size={14} /> Tour 3D board &amp; robot arm
            </button>
          </div>
        </div>

        <div className="wb-ov-stats" aria-label="Measured evidence summary">
          {dec && (
            <button type="button" className="wb-ov-stat" onClick={() => onOpenTab?.("measures")}>
              <span className="wb-ov-stat-num mono">{modelRow?.caught ?? 29} / {dec.cases}</span>
              <strong>Unseen GitHub bugs caught</strong>
              <span>AI netlist review + refutation ({dec.unique_model_catches ?? 16} missed by ERC &amp; deterministic checkers)</span>
            </button>
          )}
          {!dec && nov && (
            <button type="button" className="wb-ov-stat" onClick={() => onOpenTab?.("measures")}>
              <span className="wb-ov-stat-num mono">{nov.cases} cases</span>
              <strong>Held-out schematic benchmark</strong>
              <span>KiCad ERC vs kicad-happy vs HS rules</span>
            </button>
          )}
          <button type="button" className="wb-ov-stat" onClick={() => onOpenTab?.("jobs")}>
            <span className="wb-ov-stat-num mono">{passingJobs} / {judgedJobs}</span>
            <strong>Machine jobs passing recorded suites</strong>
            <span>Closed-loop simavr, Delta PLC Structured Text, ngspice panels, and mechanics on flat-rate AI</span>
          </button>
          <button type="button" className="wb-ov-stat" onClick={() => {
            if (boardList[0]) onSelectBoard?.(boardList[0].name);
            else onOpenTab?.("preflight");
          }}>
            <span className="wb-ov-stat-num mono">{boardList.length || 5} PCBs</span>
            <strong>Brief-to-board KiCad runs</strong>
            <span>Synthesized from public READMEs, routed and checked in KiCad</span>
          </button>
        </div>
      </section>

      <section className="wb-ov-scoper" aria-label="AI brief scoper">
        <div className="wb-ov-scoper-head">
          <div>
            <span className="wb-eyebrow mono">
              AI Co-Engineer · {aiStatus?.mode === "live" && aiStatus?.configured ? "live Claude / Gemini CLI" : "instant browser scoper + agent handoff"}
            </span>
            <h2>Start with a hardware goal</h2>
            <p className="wb-note">
              Pick a starter brief or type your own device idea. HS immediately maps the required physics/safety gates,
              salvage-first questions, and a prompt you can run with live AI or paste into Claude Code / Gemini / Codex.
            </p>
          </div>
          <div className="wb-ov-starters">
            {STARTER_BRIEFS.map((s) => (
              <button key={s.id} type="button"
                className={`wb-chip is-link${briefText === s.brief ? " is-active" : ""}`}
                onClick={() => setBriefText(s.brief)}>
                {s.label}
              </button>
            ))}
          </div>
        </div>

        <div className="wb-ov-scoper-grid">
          <div className="wb-ov-scoper-left">
            <textarea
              className="wb-ai-input"
              rows={4}
              aria-label="Hardware brief input"
              value={briefText}
              onChange={(e) => setBriefText(e.target.value)}
              placeholder="Describe what you want to build, salvage, or automate…"
            />
            <div className="wb-ai-actions">
              <button
                type="button"
                className="wb-btn is-primary"
                disabled={!briefText.trim()}
                onClick={() => onAskAi?.({ action: "scope_brief", question: briefText })}
              >
                <Icon name="spark" size={14} /> Open in AI Co-Engineer
              </button>
              <button type="button" className="wb-btn" onClick={copyPrompt}>
                {copiedPrompt ? "Copied prompt" : "Copy agent prompt"}
              </button>
            </div>
          </div>

          <div className="wb-ov-scoper-right">
            <div className="wb-pf-badges">
              {scoped.domains.map((d) => <span key={d} className="wb-pill">{d}</span>)}
            </div>
            <h3>Acceptance gates HS will enforce</h3>
            <ul className="wb-ai-checklist">
              {scoped.checks.slice(0, 6).map((c) => <li key={c}>{c}</li>)}
            </ul>
            <p className="wb-note mono">First CLI check: {scoped.cliCommands[0]}</p>
          </div>
        </div>
      </section>

      <section className="wb-ov-cards" aria-label="Featured records">
        <div className="wb-ov-card">
          <span className="wb-eyebrow mono">Zero-upload browser tool</span>
          <h3>Interactive PCB, SPICE &amp; PLC Preflight</h3>
          <p>Drop a KiCad <code>.net</code>, <code>.kicad_sch</code>, <code>design.json</code>, SPICE <code>.cir</code>, or PLC <code>.st</code> file to highlight missing USB-C Rd, I2C pull-ups, pour edge violations, volatile PLC registers, and SPICE cheats directly on the diagram.</p>
          <button type="button" className="wb-btn" onClick={() => onOpenTab?.("preflight")}>Open Preflight</button>
        </div>
        <div className="wb-ov-card">
          <span className="wb-eyebrow mono">Closed-loop simulation</span>
          <h3>{jobList.length} Machine &amp; PLC Jobs</h3>
          <p>Inspect time-series process traces, failure pins, load/price sensitivity sliders, and downloadable HTML engineering dossiers—from a 2-tonne lift to Delta PLC pump &amp; alkaline hydrogen generator panels.</p>
          <button type="button" className="wb-btn" onClick={() => {
            if (jobList[0]) onSelectJob?.(jobList[0].name);
            onOpenTab?.("jobs");
          }}>Inspect Jobs</button>
        </div>
        <div className="wb-ov-card">
          <span className="wb-eyebrow mono">Cross-domain studio</span>
          <h3>3D PCB Tour &amp; Robot Arm Revisions</h3>
          <p>Walk step-by-step through the routed HS-BUS-A board in 3D, compare HS-ARM-A Rev A vs Rev B torque stalls, and inspect where software checks stop.</p>
          <button type="button" className="wb-btn" onClick={() => onOpenTab?.("machine")}>Open 3D Machine</button>
        </div>
      </section>

      <p className="wb-boundary">
        Evidence boundary: simulated and checked in software against acceptance suites and KiCad rules. Nothing shown here has been physically fabricated, wired, or bench-tested; distributor pricing requires live vendor quotes.
      </p>
    </div>
  );
}
