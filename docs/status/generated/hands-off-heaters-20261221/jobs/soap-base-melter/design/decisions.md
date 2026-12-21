# Design Decisions: Soap-Base Melter

## 1. Inventory & Salvage vs. Buy-New Analysis
No `inventory.json` was provided by the client. The HS salvage donor catalogue (`hs_junk_lookup`) was evaluated for every functional subsystem against the brief's 110 V AC, 65 C hold, 78 C hard ceiling, 28 C Tainan ambient, and NT$4,500 budget constraints:

| Subsystem | Candidate Donor | Donor Range / Interface | Decision | Rationale & Cost Comparison |
| :--- | :--- | :--- | :--- | :--- |
| Mains Heater (`KN-S150-110V300W`, $14.00) | `hair-dryer-used` (`heater_element`) | 110 V, 800-1600 W bare nichrome air coil | **Buy new** | Bare open air coil is unsafe around liquid soap/condensation, lacks flat vessel contact, and 800-1600 W has excessive thermal slew rate for a 2350 J/K pot (risking >78 C overshoot during sensor lag). Donor strip + test labour (2.5 h) + adapter exceeds buying a $14.00 sealed silicone pad. |
| Hardware Thermal Cutoff (`SF76E-77C`, $0.65) | `hair-dryer-used` (`thermal_cutoff`) | 110 V, 110-220 C trip | **Buy new** | Donor thermal cutoff trips at 110-220 C, which violates the client's strict 78 C maximum glycerin ceiling. A new 77 C `SF76E-77C` costs $0.65. |
| OLED Readout (`X096-2864KSWPG01-H30`, $1.86) | `phone-android-cracked` (`display`) | 4.5-6.5 in MIPI-DSI panel | **Buy new** | Cracked MIPI-DSI phone screen cannot be driven by an ATmega328P without the phone host/bridge PCB and draws excessive power/space. A new 0.96" I2C OLED module costs $1.86 and wires directly to `A4/A5`. |
| 5 V Power Supply (`HLK-5M05`, $3.24) | `phone-android-cracked` (`charger_5v`) | Internal USB charging IC on phone PCB (0.5-2.0 A) | **Buy new** | Phone `charger_5v` is an internal battery charger circuit rather than an isolated 110 VAC-to-5 VDC mains converter. A certified isolated `HLK-5M05` costs $3.24. |
| Stirrer Motor (`N20-6V-60RPM`, $4.50) | `rc-toy-car` (`drive_motors`) | 4.8-7.4 V high-speed brushed toy motor + plastic gearbox (NT$100-200) | **Buy new** | Toy car motors spin at high RPM with 1-3 A stall/running draw (exceeding the 1 A `HLK-5M05` budget alongside 2 relays) and plastic gearboxes soften above hot glycerin. A new `N20-6V-60RPM` metal gearmotor costs $4.50 (~NT$144) with ~150 mA load and zero donor strip/adapt labour. |
| Control Enclosure (`ENCL-ABS-200X120X75`, $7.50) | `ups-dead-battery` (`enclosure`) | Salvaged dead UPS chassis | **Buy new** | Dead UPS enclosures have open battery-vent slots unsafe around liquid soap spills, potential lead-acid residue, and non-modular geometry requiring >2 h strip/cut labour vs. a $7.50 ABS box. |

## 2. Control, Safety & Budget Summary
- **Dual Independent Cutoff:** `D3` drives the 6 s time-proportioned heater relay (`SRA-05VDC-CL`, latched once per window with 600 ms minimum pulse to prevent relay chatter); `D4` drives an independent series safety cutoff relay (`SRA-05VDC-CL`) that opens immediately on overheat (`>= 75.0 C`), probe out-of-range (`< 0.25 V` or `> 4.20 V`), sudden probe drop (`> 3.5 C` drop), stuck-closed heater switch, or stalled thermal rise (`< 1.0 C` per `9.0 kJ` net input). `SF76E-77C` (77 C) provides a final non-software hardware break in series on the 110 V line.
- **Total BOM Cost:** ~$91.30 USD (~NT$2,922 at 32 NTD/USD), well within the NT$4,500 budget with 0.0 h salvage labour.
