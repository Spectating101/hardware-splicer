# Documentation index — Hardware-Splicer repo

**Purpose:** Map **all documentation**, say what is **canonical**, what is **legacy**, what is **missing for v1.0**, and **which doc to read for which job**.

**Rule:** If two docs disagree, precedence is:

1. [`MACHINE_PROJECT_SPINE.md`](MACHINE_PROJECT_SPINE.md) · [`INTEGRATION_STACK.md`](INTEGRATION_STACK.md) — architecture and authority invariants  
2. [`PROGRESSION_STATUS.md`](PROGRESSION_STATUS.md) — what is shipped right now  
3. [`ENGINE_DONE.md`](ENGINE_DONE.md) — engine completion / terms  
4. [`SPLICE_PRODUCT.md`](SPLICE_PRODUCT.md) — splice product tiers  
5. [`AGENT_HANDOFF.md`](AGENT_HANDOFF.md) — how to run (agents)  
6. Everything else  

**Point-in-time docs.** [`HANDOFF_UPDATE.md`](archive/handoffs/HANDOFF_UPDATE.md),
[`AGENT_HANDOFF.md`](AGENT_HANDOFF.md), `FUNCTIONAL_ASSESSMENT_*`, and
`install_reports/` describe the repo on the date they were written. They are
kept as record, not as current truth — when they disagree with
`PROGRESSION_STATUS.md` or the architecture docs, they are stale.

---

## 1. Documentation health (honest assessment)

| Dimension | Grade | Notes |
|-----------|-------|-------|
| **Technical depth** | **A** | Engine, splice, synthesis, gates well documented |
| **Agent operability** | **A-** | `AGENT_HANDOFF`, `MCP.md`, SDK surfaces |
| **Single entry point** | **B-** | README long; this index fixes navigation |
| **v1.0 product clarity** | **A-** | Quickstart, support/liability, ops runbook — v1.0.1 |
| **Beginner onboarding** | **B+** | `QUICKSTART_SPLICE_v1` + `SETUP` |
| **Chinese B2B** | **C+** | Competition docs 中文; product docs mostly EN |
| **API reference** | **C** | Scattered in `api.py` / `sdk.py`; no OpenAPI single page |
| **Monorepo coherence** | **C** | `apps/circuit-ai/docs/` parallel universe |
| **Stale / duplicate risk** | **Medium** | `COMPETITION_PROPOSAL`, `LAUNCH_PLAN`, long README |

**Bottom line:** Documentation is **strong for builders and agents**, **weaker for customers and strangers**. Good enough to **ship v1.0** after a small **index + trim** pass — not good enough for mass self-serve SaaS without more work.

---

## 2. Start here (by audience)

### GitHub / ChatGPT / external reviewer

| Read | Why |
|------|-----|
| [`GITHUB_START_HERE.md`](GITHUB_START_HERE.md) | **Single landing page** — links to all canonical docs on GitHub |

### You (founder) — strategy & ship

| Read | Why |
|------|-----|
| [`RELEASE_V1.md`](RELEASE_V1.md) | Finish line, tag, deploy |
| [`MONETIZATION_AND_PRODUCT_ASSESSMENT.md`](archive/strategy/MONETIZATION_AND_PRODUCT_ASSESSMENT.md) | Buyers, pricing, risks, workbook |
| [`BLUEPRINT_POSITIONING_AND_FUNDING.md`](archive/strategy/BLUEPRINT_POSITIONING_AND_FUNDING.md) | vs Blueprint, Taiwan funding |
| [`competition/YZU_AI_Agent_2026_提案回顧與學習.md`](competition/YZU_AI_Agent_2026_提案回顧與學習.md) | Competition loss lessons |
| [`COMPETITIVE_PACKAGING_STRATEGY.md`](archive/strategy/COMPETITIVE_PACKAGING_STRATEGY.md) | **Internal** — vs Flux/Blueprint/Quilter (after Tier I–III) |
| [`COMPETITOR_SCORECARD_v1.0.2.md`](archive/strategy/COMPETITOR_SCORECARD_v1.0.2.md) | **Internal** — layer-5 scorecard + do-not-compete axes |
| [`COMPARISON_DEMO_CASE_robot_repair_cafe.md`](archive/demos/COMPARISON_DEMO_CASE_robot_repair_cafe.md) | **Internal** — artifact-to-artifact vs release sample zip |
| [`ROADMAP_FROM_COMPETITOR_GAPS.md`](archive/strategy/ROADMAP_FROM_COMPETITOR_GAPS.md) | **Internal** — do now / do if / do not after comparison |
| [`CLAIMS_BOUNDARY.md`](reference/CLAIMS_BOUNDARY.md) | **Internal + outbound** — allowed vs forbidden claims |
| [`ENGINE_VS_INTERFACE.md`](archive/strategy/ENGINE_VS_INTERFACE.md) | **Internal** — under-interfaced vs under-powered |
| [`OSS_INTERFACE_INTEGRATION_STRATEGY.md`](archive/strategy/OSS_INTERFACE_INTEGRATION_STRATEGY.md) | **Internal** — OSS embed map + P0 spike |
| [`INTERNAL_MATURITY_PLAN.md`](INTERNAL_MATURITY_PLAN.md) | **Internal product maturity** — `verify-product-internal` |
| [`HANDOFF_UPDATE.md`](archive/handoffs/HANDOFF_UPDATE.md) | Technical delta since May |

### Agent / MCP / CI

| Read | Why |
|------|-----|
| [`AGENT_HANDOFF.md`](AGENT_HANDOFF.md) | **Primary runbook** |
| [`AGENT_WORKSHOP.md`](AGENT_WORKSHOP.md) | **Start here as an agent**: from a sentence to a tested, reviewed design with `hs-job` |
| [`AGENT_QUICKSTART.md`](AGENT_QUICKSTART.md) | The board compiler over HTTP and MCP |
| [`PRODUCT_SCALE_PLAN.md`](archive/strategy/PRODUCT_SCALE_PLAN.md) | **What we're building** — phased scale plan |
| [`COLD_INTERNAL_EXIT.md`](COLD_INTERNAL_EXIT.md) | **Phase 0/1 cold exit** at alpha.16 (autoroute out of scope) |
| [`AGENT_DRY_RUN_CHECKLIST.md`](AGENT_DRY_RUN_CHECKLIST.md) | **Zero-help** external operator proof |
| [`EXTERNAL_DRY_RUN_ISSUE_GUIDE.md`](EXTERNAL_DRY_RUN_ISSUE_GUIDE.md) | How to file dry-run blockers on GitHub |
| [`BENCH_LOOP_AGENT.md`](reference/BENCH_LOOP_AGENT.md) | Compose → bench capture → gate closure (agent) |
| [`AGENT_BUILD_DIR_POLICY.md`](reference/AGENT_BUILD_DIR_POLICY.md) | MCP `hs_design_quality` path rules |
| [`DESIGN_STUDIO_DRC_AGENT.md`](reference/DESIGN_STUDIO_DRC_AGENT.md) | **Design Studio + DRC loop** — MCP/HTTP/SDK parity |
| [`DEMO_DESIGN_STUDIO_DRC_LOOP.md`](archive/demos/DEMO_DESIGN_STUDIO_DRC_LOOP.md) | 3–5 min demo (agent track + UI track) |
| [`MCP.md`](reference/MCP.md) | MCP install + tool list |
| [`DEMO_SPLICE.md`](archive/demos/DEMO_SPLICE.md) | Splice walkthrough + make targets |
| [`SPLICE_BEST_PRACTICES.md`](reference/SPLICE_BEST_PRACTICES.md) | Operator norms |

### Engineer — engine internals

| Read | Why |
|------|-----|
| [`ENGINE_DONE.md`](ENGINE_DONE.md) | Phases, PASS/OPEN, terms |
| [`ENGINE.md`](ENGINE.md) | Pipeline map |
| [`CIRCUIT_SYNTHESIS_LAYER_PLAN.md`](archive/plans/CIRCUIT_SYNTHESIS_LAYER_PLAN.md) | Synthesis planners |
| [`CIRCUIT_LOGIC_AUDIT.md`](archive/audits-and-results/CIRCUIT_LOGIC_AUDIT.md) | Logic / lowering audit |
| [`INTEGRATION.md`](reference/INTEGRATION.md) | Runtime flow, env vars |
| [`TESTING.md`](TESTING.md) | Test strategy |

### Judge / reviewer (5 min)

| Read | Why |
|------|-----|
| [`COMPETITION_HANDOFF.md`](archive/handoffs/COMPETITION_HANDOFF.md) | One sentence + commands |
| [`COMPETITION_PROPOSAL.md`](archive/strategy/COMPETITION_PROPOSAL.md) | Full narrative (longer) |

### Customer / pilot

| Read | Status |
|------|--------|
| [`QUICKSTART_SPLICE_v1.md`](QUICKSTART_SPLICE_v1.md) | **Core** — install + run |
| [`DEMO_5_MIN_UI.md`](DEMO_5_MIN_UI.md) | **Core** — demo script |
| [`EXTERNAL_PROOF_CHECKLIST.md`](EXTERNAL_PROOF_CHECKLIST.md) | **Post-maturity** — release, 5 conversations |
| [`SUPPORT_AND_LIABILITY_v1.md`](SUPPORT_AND_LIABILITY_v1.md) | Support & power-on boundary |
| [`INSTALL_REPORT_TEMPLATE.md`](INSTALL_REPORT_TEMPLATE.md) | External machine proof |
| [`INSTALL_REPORT_dev-linux_2026-07-06.md`](install_reports/INSTALL_REPORT_dev-linux_2026-07-06.md) | Dev machine validation log |
| [`INSTALL_REPORT_desktop-fgedhgv-wsl_2026-07-07.md`](install_reports/INSTALL_REPORT_desktop-fgedhgv-wsl_2026-07-07.md) | **Alien machine** — lab Windows + WSL2 (v1.0.2 `verify-product-internal`) |
| [`INSTALL_REPORT_desktop-fgedhgv-wsl_2026-07-09.md`](install_reports/INSTALL_REPORT_desktop-fgedhgv-wsl_2026-07-09.md) | **Alien machine** — alpha.5 **AGENT_QUICKSTART** Track B (36s) |
| [`OPERATIONS_RUNBOOK_v1.md`](OPERATIONS_RUNBOOK_v1.md) | Lab ops |
| [`PACKAGING_AND_DEPLOYMENT.md`](PACKAGING_AND_DEPLOYMENT.md) | Install + deploy plan |
| [`DEPLOY_PRODUCT_FUNDING_PLAYBOOK.md`](archive/strategy/DEPLOY_PRODUCT_FUNDING_PLAYBOOK.md) | Deploy → product → funding |
| [`deploy/DEPLOY.md`](../deploy/DEPLOY.md) | Short deploy quickstart |
| [`DEMO_SPLICE.md`](archive/demos/DEMO_SPLICE.md) | CLI splice walkthrough |

---

## 3. Full map — `docs/` (canonical spine)

### Product & ship

| Doc | Role | v1.0 |
|-----|------|------|
| [`SPLICE_PRODUCT.md`](SPLICE_PRODUCT.md) | Product thesis, S0–S5 tiers | **Core** |
| [`RELEASE_v1.1.md`](RELEASE_v1.1.md) | **Current release** — install, verify, deploy | **Core** |
| [`RELEASE_CHECKLIST_v1.1.md`](RELEASE_CHECKLIST_v1.1.md) | v1.1 release checklist | **Core** |
| [`PROGRESSION_STATUS.md`](PROGRESSION_STATUS.md) | **Living status** — tracks, scoreboards, log | **Core** |
| [`V1.1_INTERFACE_PREVIEW.md`](V1.1_INTERFACE_PREVIEW.md) | v1.1 scope boundary | Reference |
| [`LAUNCH_v1.1.md`](LAUNCH_v1.1.md) | v1.1 launch pointer | Reference |
| [`CONVERSION_DOCTRINE.md`](CONVERSION_DOCTRINE.md) | Conversion strategy | Reference |
| [`CONVERSION_PUSH.md`](CONVERSION_PUSH.md) | Funnel tactics | Reference |
| [`FUNCTIONAL_ASSESSMENT_2026-07-18.md`](archive/audits-and-results/FUNCTIONAL_ASSESSMENT_2026-07-18.md) | Value audit (2026-07-18) | Reference |
| [`CONSOLIDATION_AUDIT_2026-07-31.md`](CONSOLIDATION_AUDIT_2026-07-31.md) | Repo-state audit — verified state, resolved items, open items | **Core** |
| [`RELEASE_V1.md`](RELEASE_V1.md) | v1.0 finish line, checklist | Superseded by `RELEASE_v1.1.md` |
| [`PACKAGING_AND_DEPLOYMENT.md`](PACKAGING_AND_DEPLOYMENT.md) | Install, deploy, systemd, release artifacts | **Core** |
| [`DEPLOY_PRODUCT_FUNDING_PLAYBOOK.md`](archive/strategy/DEPLOY_PRODUCT_FUNDING_PLAYBOOK.md) | Deploy → product → funding, 90-day plan, pitch scripts | **Core** |
| [`MONETIZATION_AND_PRODUCT_ASSESSMENT.md`](archive/strategy/MONETIZATION_AND_PRODUCT_ASSESSMENT.md) | Buyers, pricing, risks, workbook | **Core** |
| [`COMPETITIVE_PACKAGING_STRATEGY.md`](archive/strategy/COMPETITIVE_PACKAGING_STRATEGY.md) | **Internal** — vs competitors (external phase) | Reference |
| [`INTERNAL_MATURITY_PLAN.md`](INTERNAL_MATURITY_PLAN.md) | **Internal gate** — Tier I–III before external | **Core** |
| [`BLUEPRINT_POSITIONING_AND_FUNDING.md`](archive/strategy/BLUEPRINT_POSITIONING_AND_FUNDING.md) | Strategy, funding | **Core** |
| [`LAUNCH_PLAN.md`](archive/strategy/LAUNCH_PLAN.md) | Phases A–C engine launch | Reference (mostly met) |
| [`FLUX_TARGET.md`](archive/strategy/FLUX_TARGET.md) | vs Flux positioning | Reference |
| [`COMPETITIVE_LANDSCAPE.md`](archive/strategy/COMPETITIVE_LANDSCAPE.md) | vs ECAD tools | Reference |

### Handoff & continuity

| Doc | Role |
|-----|------|
| [`AGENT_HANDOFF.md`](AGENT_HANDOFF.md) | Agent entry — **read first for automation** |
| [`HANDOFF_UPDATE.md`](archive/handoffs/HANDOFF_UPDATE.md) | Changelog narrative |
| [`COMPETITION_HANDOFF.md`](archive/handoffs/COMPETITION_HANDOFF.md) | Short judge entry |
| [`COMPETITION_PROPOSAL.md`](archive/strategy/COMPETITION_PROPOSAL.md) | Long competition doc |

### Run & demo

| Doc | Role |
|-----|------|
| [`SETUP.md`](SETUP.md) | Install, KiCad, venv |
| [`DEMO_SPLICE.md`](archive/demos/DEMO_SPLICE.md) | Splice product demo |
| [`DEMO_10_MIN.md`](DEMO_10_MIN.md) | Authority / fab demo |
| [`MCP.md`](reference/MCP.md) | MCP server |
| [`LLM_OPS.md`](reference/LLM_OPS.md) | Qwen, quota, cache |
| [`MATERIAL_MODES.md`](reference/MATERIAL_MODES.md) | Scratch vs salvage |

### Engine & integration

| Doc | Role |
|-----|------|
| [`ENGINE_DONE.md`](ENGINE_DONE.md) | **Canonical engine gates** |
| [`ENGINE.md`](ENGINE.md) | Pipeline diagram |
| [`MACHINE_PROJECT_SPINE.md`](MACHINE_PROJECT_SPINE.md) | **Canonical project model**, durable revisions, staged review |
| [`INTEGRATION_STACK.md`](INTEGRATION_STACK.md) | **Evidence-first external boundary**, donor virtual modules |
| [`OSS_INTEGRATION_STATUS.md`](OSS_INTEGRATION_STATUS.md) | Wired vs planned OSS surfaces |
| [`OSS_INTERFACE_INTEGRATION_STRATEGY.md`](archive/strategy/OSS_INTERFACE_INTEGRATION_STRATEGY.md) | Interface-layer strategy |
| [`ATOPILE_IMPORT.md`](ATOPILE_IMPORT.md) | atopile import path |
| [`KICAD_MCP_SIDECAR.md`](reference/KICAD_MCP_SIDECAR.md) | KiCad MCP sidecar |
| [`KICAD_MCP_DEV_PROFILE.md`](KICAD_MCP_DEV_PROFILE.md) | KiCad MCP dev profile |
| [`BUILD_FILES_API_SECURITY.md`](reference/BUILD_FILES_API_SECURITY.md) | build_dir / out_dir security |
| [`INTEGRATION.md`](reference/INTEGRATION.md) | Env + runtime |
| [`INTEGRATIONS_RESEARCH.md`](archive/strategy/INTEGRATIONS_RESEARCH.md) | OSS integration research |
| [`INCORPORATION_RESEARCH.md`](archive/strategy/INCORPORATION_RESEARCH.md) | OSS stack — don’t rebuild |
| [`CIRCUIT_SYNTHESIS_LAYER_PLAN.md`](archive/plans/CIRCUIT_SYNTHESIS_LAYER_PLAN.md) | Greenfield synthesis |
| [`CIRCUIT_LOGIC_AUDIT.md`](archive/audits-and-results/CIRCUIT_LOGIC_AUDIT.md) | Netlist / lowering |
| [`TESTING.md`](TESTING.md) | Tests |
| [`CLUSTER.md`](reference/CLUSTER.md) | Cluster / scale notes |
| [`GIT_MIGRATION.md`](archive/plans/GIT_MIGRATION.md) | Repo history |

### Operator & context

| Doc | Role |
|-----|------|
| [`SPLICE_BEST_PRACTICES.md`](reference/SPLICE_BEST_PRACTICES.md) | Bench / splice norms |
| [`REAL_BENCH_OPERATOR.md`](reference/REAL_BENCH_OPERATOR.md) | Real-bench operator procedure |
| [`REAL_WORLD_PARALLELS.md`](archive/strategy/REAL_WORLD_PARALLELS.md) | Repair café, lab parallels |

### Pilots & design partners

| Doc | Role |
|-----|------|
| [`DESIGN_PARTNER.md`](DESIGN_PARTNER.md) | How to join the 3-slot cohort |
| [`OFFER_SPLICE_BENCH_KIT_v1.md`](OFFER_SPLICE_BENCH_KIT_v1.md) | Bench kit offer |
| [`PROOF_PACK_CONTENTS.md`](PROOF_PACK_CONTENTS.md) | What ships in a proof pack |

### Competition archive (`docs/competition/`)

| Doc | Role |
|-----|------|
| [`YZU_AI_Agent_競賽提案書_2026.md`](competition/YZU_AI_Agent_競賽提案書_2026.md) | Submitted proposal draft |
| [`YZU_AI_Agent_2026_提案回顧與學習.md`](competition/YZU_AI_Agent_2026_提案回顧與學習.md) | Loss retrospective |
| [`YZU_AI_Agent_決賽簡報大綱.md`](competition/YZU_AI_Agent_決賽簡報大綱.md) | Unused finals outline |
| [`YZU_AI_Agent_授權同意書_填寫範本.md`](competition/YZU_AI_Agent_授權同意書_填寫範本.md) | Legal template |

---

## 4. Outside `docs/` — satellite documentation

### Monorepo apps (separate products / legacy depth)

| Path | What | Relationship to v1.0 |
|------|------|----------------------|
| [`apps/circuit-ai/docs/`](../apps/circuit-ai/docs/) | Circuit-AI workflows, repair, vision | **Imported modules**; not v1.0 install path |
| [`apps/circuit-ai/docs/README.md`](../apps/circuit-ai/docs/README.md) | Circuit-AI index | Use for vision/salvage depth |
| [`apps/circuit-ai/README.md`](../apps/circuit-ai/README.md) | Full Circuit-AI platform | **Broader** than splice v1.0 |
| [`apps/mecha-splicer/docs/`](../apps/mecha-splicer/docs/) | Mechanical splice | S4 / future |
| [`apps/README.md`](../apps/README.md) | Monorepo vs v1 product boundary | **Core** |
| [`apps/splice-ui/README.md`](../apps/splice-ui/README.md) | **v1.0 product UI** — live splice workbench | **Ship with v1.0** |
| [`docs/reference/UI_V1.md`](reference/UI_V1.md) | UI scope and architecture | **Core** |
| [`apps/hardware-splicer-demo/README.md`](../apps/hardware-splicer-demo/README.md) | React demo shell (static sample data) | Legacy / reference |
| [`tests/data/golden/README.md`](../tests/data/golden/README.md) | Golden S3 artifacts contract | **Important for CI narrative** |
| [`mcp/hardware-splicer.mcp.json`](../mcp/hardware-splicer.mcp.json) | MCP config sample | Ship with v1.0 |

### Root README

[`README.md`](../README.md) — **v1.0.1 product-first** (quick start, verify, doc map). Engine depth → [`README_MONOREPO_DEPTH.md`](README_MONOREPO_DEPTH.md).

---

## 5. Gaps (documentation debt)

| Gap | Priority | Status |
|-----|----------|--------|
| **`docs/releases/RELEASE_NOTES_v1.0.md`** | P0 | ✅ |
| **`docs/releases/RELEASE_NOTES_v1.0.1.md`** | P0 | ✅ |
| **`QUICKSTART_SPLICE_v1.md`** | P0 | ✅ |
| **`SUPPORT_AND_LIABILITY_v1.md`** | P1 | ✅ |
| **`OPERATIONS_RUNBOOK_v1.md`** | P1 | ✅ |
| **`OFFER_SPLICE_BENCH_KIT_v1.md`** | P1 | ✅ |
| **`INSTALL_REPORT_TEMPLATE.md`** | P1 | ✅ (fill on external test) |
| **`CHANGELOG.md`** | P1 | ✅ |
| **Fresh VM install report** | P1 | ❌ — use template when testing |
| **`ROADMAP_v2.md`** | P2 | Superseded by [`PRODUCT_SCALE_PLAN.md`](archive/strategy/PRODUCT_SCALE_PLAN.md) |
| **OpenAPI export in release** | P2 | Use `/docs` live |
| **`docs/zh-TW/` one-pager** | P2 | Optional |
| **Stale banner on `LAUNCH_PLAN`** | P3 | Add “Phases A–C met; see RELEASE_V1” |

---

## 6. Suggested README structure (v1.0)

```markdown
# Hardware-Splicer Splice Agent

One sentence + 3 commands (setup, verify-splice, mcp)

## Documentation
→ docs/DOCUMENTATION_INDEX.md

## v1.0 scope
→ docs/RELEASE_V1.md

## Quick demo
→ docs/archive/demos/DEMO_SPLICE.md

## License / limits
Cosmetic copper; KiCad truth; bench gates
```

Everything else → index.

---

## 7. Documentation vs monetization

| Buyer stage | Doc they need | Exists? |
|-------------|---------------|---------|
| Curious engineer | README + QUICKSTART + DEMO_5_MIN_UI | ✅ |
| Agent integrator | AGENT_HANDOFF + MCP | ✅ |
| Pilot customer | OFFER + QUICKSTART | ✅ |
| Legal/procurement | SUPPORT_AND_LIABILITY | ✅ |
| Grant reviewer | MONETIZATION §11 + HANDOFF_UPDATE | ✅ |
| You assessing business | MONETIZATION full | ✅ |

**Finishing the product** requires **finishing the doc set** for the **buyer you chase** — not documenting the whole monorepo.

---

## 8. Maintenance rules (after v1.0)

1. **One changelog narrative:** update `HANDOFF_UPDATE.md` for big arcs; don’t spawn new handoff files unless needed.  
2. **Product truth:** `SPLICE_PRODUCT.md` tiers — update when S3/S4 moves.  
3. **Engine truth:** `ENGINE_DONE.md` wins on conflicts.  
4. **Competition / grant:** archive under `docs/competition/`, don’t delete.  
5. **apps/circuit-ai/docs:** don’t merge into spine; link as “depth / legacy workflows.”  
6. **Version:** `sdk_info()` + `RELEASE_NOTES` must match git tag.

---

## 9. Quick command → doc map

| Command | Doc |
|---------|-----|
| `make setup` | SETUP.md |
| `make verify-splice` | DEMO_SPLICE.md, SPLICE_PRODUCT.md |
| `make verify-splice-v1` | DEMO_SPLICE.md, INTERNAL_MATURITY_PLAN.md §Tier I |
| `make verify-product-internal` | INTERNAL_MATURITY_PLAN.md (full internal bar) |
| `make verify-product-v1` | INTERNAL_MATURITY_PLAN.md §Tier II |
| `make splice-ui-serve` | QUICKSTART_SPLICE_v1.md, DEMO_5_MIN_UI.md |
| `python -m hardware_splicer.mcp_server` | MCP.md, AGENT_HANDOFF.md, AGENT_QUICKSTART.md |
| `scripts/hardware_splicer.py serve` | AGENT_HANDOFF.md, INTEGRATION.md |
| `make test-project-package` | HANDOFF_UPDATE.md §9 |

---

## 10. Changelog

| Date | Change |
|------|--------|
| 2026-07-31 | Index refreshed: 18 unlisted docs added, `MACHINE_PROJECT_SPINE.md` recorded, precedence reordered to architecture → status, point-in-time docs marked as record. Dated install reports moved into `install_reports/` |
| 2026-07-10 | `COLD_INTERNAL_EXIT.md` + Phase 0/1 cold exit links (alpha.16) |
| 2026-07-08 | `PRODUCT_SCALE_PLAN.md`, `AGENT_QUICKSTART.md`, `AGENT_BUILD_DIR_POLICY.md` — alpha.5 |
| 2026-07 | v1.0.1 doc set: quickstart, support, ops, demo, install template |
| 2026-07 | `COMPETITIVE_PACKAGING_STRATEGY.md` — internal monetisation/competitor completion map |
| 2026-06 | Initial documentation index |
