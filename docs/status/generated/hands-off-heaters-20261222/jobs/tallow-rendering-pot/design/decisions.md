# Design & Salvage Decisions

No `inventory.json` was provided by the client; all components were evaluated against `hs_junk_lookup` donors and off-the-shelf pricing.

| Subsystem | Decision | Rationale |
|---|---|---|
| Water-jacketed pot & stirrer shaft | Buy new (`YM-WJ-10L-304`, `SS304-STIR-8MM`) | Food-contact 304 stainless required for rendering tallow; no catalogued donor provides a jacketed rendering vessel. |
| 110 V 1000 W heater & thermal cutoff | Buy new (`KJH-110V-1000W-SS`, `KSD301-M-125C-15A`) | `hot-water-dispenser-kettle` donor elements have unknown wattage (600-1500 W), brazed non-serviceable mounts, scale fouling, and thermal cutoffs spanning 95-185 C (95 C trips below our 100 C hold). Manual-reset 125 C 15 A KSD301 latches open on dry-boil. |
| Water-jacket low-level switch | Buy new (`FS-SS304-M10-50`, NT$220) | `dehumidifier-used` float switches are room-temperature plastic tank switches unsuited for 100 C immersion or threaded sealing and carry refrigerant/mains-capacitor hazards plus ~2.5 h salvage/test labour; `washing-machine-top-load` uses an air-trap pressure switch unsuitable for a sealed 100 C double-boiler jacket and requires hauling/stripping a full washer. |
| 12 V 60 W power supply & 5 V buck | Buy new (`LRS-60-12`, `D24V10F5`) | `server-psu-12v` (NT$300-650 + breakout/fusing + 2.5 h salvage/test labour) is oversized (750 W), needs edge-card breakout and high-current branch fuses, and has an open fan vulnerable to farm grease; `LRS-60-12` (NT$380) is enclosed and cheaper overall. |
| Stirrer motor | Buy new (`GW4632-370-12V-30RPM`) | `rc-toy-car` motors (4.8-7.4 V, high speed, plastic gears) cannot sustain the torque needed for tallow stirring. |
| MOSFETs, diodes, 1.5k/10k resistors | Buy new via LCSC (`IRLZ44NPBF` C38774 $0.8966, `1N5819` C2474 $0.0377, `0805W8F1501T5E` C4310 $0.0031, `0805W8F1002T5E` C17414 $0.0034) | Verified LCSC pricing via `hs_price_parts` (and verified `RC0805FR-07220RL` C114519 $0.0063 for 220 Ohm gate resistors); remaining passives, perfboard, fuses (`FUSE-2A-5A-KIT`), and hardware use Taiwan local shop search URLs (exact listing IDs to be confirmed at purchase time). |
| Cooling fan | Omit (passive external heatsink) | Extruded heatsink on `SSR-25DA-HS` mounted externally through a silicone-gasketed rear panel cutout rejects heat directly to 27 C ambient air (62.0 C predicted < 85 C limit) without a fan that would clog with farm grease/dust. |
