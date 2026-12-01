# Atlas Handoff Triage for Hardware Splicer (1 Dec 2026)

Ingested via `hardware_splicer.atlas_handoff_intake` from `cite-refinery.atlas-lead-handoff.v1`
and verified against live GitHub repository licences on 1 Dec 2026. Every entry remains
evidence/candidate only until benchmarked on HS reference boards (`docs/INTEGRATION_STACK.md`).

| Project | Verified Licence (1 Dec 2026) | Status in HS | Triage Note |
|---|---|---|---|
| `krishna-swaroop/KiCAD-Prism` | Apache-2.0 | `candidate` (`checking`) | Self-hosted Git-backed KiCad design review, revision comparison, BOM/Release Studio, Rust KiCad parser, and CLI/MCP/webhooks. Highest-ROI permissive candidate to evaluate next. |
| `oaslananka/kicad-mcp-pro` | AGPL-3.0 (relicensed from MIT in Nov 2026) | `candidate` (`checking`) | Separate MCP server only (never copy code due to AGPL-3.0). 25 read-only review tools + DFM/SI/PI first-order estimates. |
| `Seeed-Studio/kicad-mcp-server` | MIT (README only; verify LICENSE before relying) | `candidate` (`checking`) | Separate MCP server for headless `kicad-cli` ERC/DRC, netlist pin tracing, and device-tree/test code generation. Schematic editing is labelled experimental. |
| `Kemerd/claude-hardware-in-the-loop` | HIL-ASA-1.0 (non-OSI source-available) | `reference` (`checking`) | Read and cite only (no code copied). Useful operational lessons: live MPN/package resolution before fab and zero-demotion DRC gates. |
| `mixelpixx/Konnect` | AGPL-3.0 (archiving; closed-source successor) | `reference` (`routing`) | Do not integrate; repository is being archived in favor of closed-source Konnect-EDA. |
| `i2cjak/backplane` | MIT | `integrated` (`interface`, alias of `BackplaneWorks/Backplane`) | Already connected to HS toolbelt over MCP-over-SSH; recorded as an alias in `external_tools.json` so handoff diffs recognize it as integrated. |
