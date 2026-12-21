import { useEffect, useMemo, useState } from "react";
import { STARTER_BRIEFS, scopeHardwareBrief } from "./aiBriefEngine.js";
import { Icon } from "./icons.jsx";
import { fetchJob, jobKitUrl } from "./benchApi.js";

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
  onOpenTool,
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
  const featured = jobList.find(j => j.name === "planar-arm-salvage");
  const featuredName = featured?.name;
  const [featuredDetail, setFeaturedDetail] = useState(null);
  const [drawingFailed, setDrawingFailed] = useState(false);
  useEffect(() => {
    setFeaturedDetail(null); setDrawingFailed(false);
    if (!featuredName) return;
    const ctl = new AbortController();
    fetchJob(featuredName, ctl.signal).then(d => { if (!ctl.signal.aborted) setFeaturedDetail(d); }).catch(() => { if (!ctl.signal.aborted) setDrawingFailed(true); });
    return () => ctl.abort();
  }, [featuredName, engine]);
  const drawing = featuredDetail?.kit?.find(f => f.path === "layout.svg" && f.type === "image/svg+xml");

  const engineConnected = engine === "connected";
  const openPromptToJob = () => {
    const prompt = briefText.trim();
    if (!engineConnected || !prompt) return;
    if (onOpenTool) onOpenTool("hs_prompt_to_job", { prompt });
    else onAskAi?.({ action: "scope_brief", question: prompt, tool: "hs_prompt_to_job" });
  };

  const copyPrompt = () => {
    navigator.clipboard?.writeText(scoped.agentPrompt).then(() => {
      setCopiedPrompt(true);
      setTimeout(() => setCopiedPrompt(false), 1600);
    }).catch(() => {});
  };

  return (
    <div className="wb-overview" data-testid="overview-view">
      <section className="wb-ov-hero wb-home-hero">
        <div className="wb-ov-hero-copy">
          <span className="wb-eyebrow mono">Engineering workspace · {engine === "static" ? "static showcase" : engine === "connected" ? "local engine connected" : "engine not connected"}</span>
          <h1>Make hardware work.</h1>
          <p className="wb-ov-lead">Start with what you have, design what you need, and inspect the evidence before committing to a build.</p>
          <div className="wb-home-paths" aria-label="Start an engineering workflow">
            <button type="button" className="wb-home-path is-primary" aria-label="Start a salvage project" onClick={() => onOpenTab?.("splice")}><span className="wb-path-icon"><Icon name="tool" size={20}/></span><span><strong>Start a salvage project</strong><small>Reuse parts · explore compatible builds</small></span><Icon name="chevron" size={16}/></button>
            <button type="button" className="wb-home-path" onClick={() => onAskAi?.({action:"scope_brief",question:"Describe the hardware objective, operating environment, budget and available parts."})}><span className="wb-path-icon"><Icon name="spark" size={20}/></span><span><strong>Design something new</strong><small>Scope requirements · prepare an engineering job</small></span><Icon name="chevron" size={16}/></button>
            <button type="button" className="wb-home-path" onClick={() => onOpenTab?.("preflight")}><span className="wb-path-icon"><Icon name="check" size={20}/></span><span><strong>Check a KiCad / SPICE file now</strong><small>Inspect an existing design · find open checks</small></span><Icon name="chevron" size={16}/></button>
          </div>
        </div>
        <section className="wb-featured-design" aria-label="Recorded engineering design">
          <div className="wb-featured-top"><span className="wb-eyebrow mono">Recorded engineering case</span><span className="wb-note">Software evidence only</span></div>
          {featured ? <><h2>{featured.title}</h2>
            {drawing && !drawingFailed ? <button type="button" className="wb-featured-drawing" aria-label="Inspect recorded arm design" onClick={()=>onSelectJob?.(featured.name)}><img src={jobKitUrl(featured.name,drawing.path)} alt="Recorded SCARA arm engineering layout with reach and joint dimensions" onError={()=>setDrawingFailed(true)}/></button> : <div className="wb-featured-empty"><Icon name="layers" size={30}/><span>{featuredDetail || drawingFailed ? "Drawing unavailable" : "Loading design record…"}</span></div>}
            <div className="wb-featured-facts"><div><small>Acceptance</small><strong>{featured.ok === true ? "Recorded pass" : featured.ok === false ? "Not passing" : "Not run"}</strong></div><div><small>Design rounds</small><strong>{featured.rounds ?? "Unknown"}</strong></div><div><small>Estimated quote</small><strong>{featured.quote_ntd != null ? `NT$${featured.quote_ntd.toLocaleString()}` : "Unknown"}</strong></div></div>
            <button type="button" className="wb-btn" onClick={()=>onSelectJob?.(featured.name)}>Inspect engineering record <Icon name="chevron" size={14}/></button></> : <><h2>Explore engineering records</h2><div className="wb-featured-empty"><Icon name="layers" size={30}/><span>{jobList.length ? `${jobList.length} recorded job briefs` : jobs === null ? "Loading records…" : "No job records available"}</span></div><button className="wb-btn" type="button" onClick={()=>onOpenTab?.("jobs")}>Browse jobs</button></>}
        </section>
      </section>
      <section className="wb-home-evidence" aria-label="Evidence at a glance">
        <div className="wb-home-section-head"><h2>Evidence at a glance</h2><button type="button" className="wb-btn" onClick={()=>onOpenTab?.("measures")}>View benchmarks</button></div>
        <div className="wb-ov-stats" aria-label="Measured evidence summary">
          {dec && (
            <button type="button" className="wb-ov-stat" onClick={() => onOpenTab?.("measures")}>
              <span className="wb-ov-stat-num mono">{modelRow?.caught ?? "—"} / {dec.cases}</span>
              <strong>Unseen GitHub bugs caught</strong>
              <span>AI netlist review + refutation ({dec.unique_model_catches ?? "Unreported"} missed by ERC &amp; deterministic checkers)</span>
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
            <span className="wb-ov-stat-num mono">{boards == null ? "—" : boardList.length} PCBs</span>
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
              <button
                type="button"
                className="wb-btn"
                disabled={!engineConnected || !briefText.trim()}
                title={engineConnected
                  ? "Open hs_prompt_to_job to scope and scaffold a job brief (never auto-runs simulation or implies physical approval)"
                  : "Requires local hs-serve engine; disabled in static showcase mode"}
                onClick={openPromptToJob}
              >
                Scope job brief (hs_prompt_to_job)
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
            <p className="wb-note mono">CLI front door: {scoped.hsRequestCommand}</p>
            <p className="wb-note mono">Tool check: {scoped.cliCommands[1]}{scoped.cliCommands[2] ? ` · ${scoped.cliCommands[2]}` : ""}</p>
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
