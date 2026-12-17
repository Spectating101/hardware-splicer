# HS Rust and Compass expansion — 2026-12-18

Scope: discovery and benchmark planning, not integration or engineering approval. Keep the existing interface and Python orchestration; port only measured hot paths behind existing contracts. Claude CLI auth status returned loggedIn=false; no fresh independent Claude review was obtained.

## Existing evidence
- HS already ships a Rust/WASM chain/edge kernel and Rust DC/operating-point circuit solver. Historical measured geometry figures and exact parity: docs/status/generated/rust-typescript-20261121.md. Chain CPU 8929 -> 131 ms; full browser render ~4.6 -> 2.4–3.1 s.
- Existing Compass intake and feedback contracts: src/hardware_splicer/atlas_handoff_intake.py; docs/ATLAS_LEADS_20261201.md; docs/LIMB_TRIALS_20261202.md. FieldCraft and mesh2cad are already integrated; do not reinvent these.
- Installed Compass portfolio scan completed four briefs. Local raw report (ignored): outputs/rust-compass-assessment/scan.json; input briefs.json alongside. Integrated Compass checkout observed at 55ac9fc; CLI may use a separate installation, so do not attribute scan to that commit without runtime fingerprinting.

## Triage
1. KiCAD-Prism Rust parser/revision diff: already identified 1 Dec. Benchmark exact net connectivity, units, unknown constructs, hierarchy and revision diffs against KiCad CLI on held-out HS boards; review licence and pinned revision first. Do not replace ERC/DRC.
2. SolidCraft: new scan returned CAD chain containing this Rust CAD candidate. Evaluate as a separate process, using HS's own STEP fixtures and known donor fit cases. Require valid solids, units, topology, dimensional parity, failure handling. Keep independent existing CAD and mesh kernels; HOLD when disagreement/missing evidence.
3. Existing Rust circuit engine: profile batch parameter sweeps first, compare DC/OP results and failures to existing backend plus ngspice where applicable. Do not port unprofiled orchestration or claim transient equivalence.
4. Waymark and adk-rust: retrieved workflow candidates, not established fit. First compare typed artifact schemas, restart/replay, cancellation, no duplicate side effects and dependency handling to current receipts and Compass workflow executor. Avoid a second orchestrator.
5. Zword: candidate for firmware inspection, not proof of recovered source or functional equivalence. Require source/licence review and a known-firmware benchmark; keep isolated.
6. Compass scan also returned irrelevant matches (trading bot in circuit solver query; character asset chains in CAD query). Reject these. Catalogue relevance is not runtime verification.

## Claude/Gemini review request
Read the existing engineering branch and this brief; critique actual gaps and overlap before proposing implementation. Rank top two native-kernel trials by measured total wall-time savings and risk; identify reusable Compass tools at pinned versions; design independent positive/negative held-out parity cases. Do not modify the original checkout or perform paid runs automatically. Return concise evidence, licence concerns, and a keep/reject decision for each. No physical or release authority.

## Acceptance
Measure baseline/end-to-end time and peak memory, cold/warm runs, exact discrete verdict and identifier parity, tolerance-bounded numerical parity fixed before trial, planted faults, unknown inputs, licence and packaging. Keep native kernel only when meaningful benefit and no evidence regression. Return a measured feedback record to Compass using its existing contract after independent review. No new dependency or Rust port was installed in this assessment.
