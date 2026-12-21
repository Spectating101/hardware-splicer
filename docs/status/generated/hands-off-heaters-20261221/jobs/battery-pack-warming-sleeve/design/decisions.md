# Design & Sourcing Decisions

No `inventory.json` was present in the workspace, so salvage-vs-buy decisions were evaluated against HS's catalogued junk donors (`hs_junk_lookup`) and LCSC/JLCPCB component pricing (`hs_price_parts`), with conversion `1 USD = 32 NTD`.

## 1. Salvage vs. Buy Decisions

| Subsystem | Decision | Chosen Part / Donor | Cost Comparison | Rationale |
|---|---|---|---|---|
| **Battery Pack (`battery_cells`)** | **Salvage** | `laptop-battery-pack` x 3 (`donor:laptop-battery-pack`) | Salvaged: 3 x NT$128 = **NT$384 (~US$12.00)** for >=12 screened 18650 cells (64.8 Wh raw). New 12x 18650 cells + holder would cost >US$30-45. | Passes all ratings (`>=4` cells/pack, `>=3.6 V`, `>=1.5 Ah/cell`). Three packs guarantee >=12 cells for 4S3P (58.32 Wh usable at 90% DoD -> 2.19 h runtime at 24 W >= 2.0 h). |
| **Cooling / Circulation Fan (`cooling_blower`)** | **Buy New** | `SF6025SM24` (`C729762`, 24V 0.1A 2.4W 21.5 CFM) | New: **US$0.83 (NT$27)**. Salvaged `server-rack-fans`: NT$80-250 + 12V buck stage. | `server-rack-fans` are 12V 1.0-4.0A (12-48W) blowers that exceed the entire 24W warmer budget, ruin the >=2h battery runtime, and pose finger hazards. `SF6025SM24` runs natively off 24V at 2.4W. |
| **LED Readout (`display`)** | **Buy New** | `FJ3461AH` (`C10708`) + `TM1637-DIP20` (`C22767313`) | New: US$0.6688 + US$0.459 = **US$1.13 (NT$36)**. Salvaged `phone-android-cracked`: NT$100-340. | Catalogued display donors provide phone/laptop eDP/MIPI screens that cannot be driven simply by an MCU and are fragile. 4-digit 7-segment LED directly satisfies *"LED readout"*. |
| **24V Supply / Frame (`psu_24v`, `aluminum_frame`)** | **Not Needed** | Shop 24V DC input via `KF25C-7.62-2P` (`C707361`, US$0.12) | Salvaged `printer-3d-broken`: NT$1,200-2,800. | Brief specifies *"portable 24V DC ... no wall breaker since it runs off a shop DC supply"*, so no AC mains PSU is needed; a rigid 3D printer aluminum frame does not suit a portable warming sleeve. |

## 2. Architecture & Safety Decisions

- **Controller (`A000066`, Arduino Uno Rev3, US$27.60):** 5.0V ATmega328P MCU with 10-bit 0-5V ADC (`A0`) matching HS's compiled firmware runner (`arduino:avr:uno`), running `warmer_firmware.ino` with 5V native logic for `UCC27324DR`, `TM1637-DIP20`, and `LM393DR`.
- **Heater Array (`KNP03SJ0100A10`, 24 pcs, US$1.43 total):** 3P8S array of 10 ohm 3W wirewound resistors yields `26.67 ohm` (`21.6 W` at `24.0 V`) and `72 W` total power rating (0.90 W/resistor = 30% derating) for even heat distribution across the sleeve spreader.
- **24V Power Path (`UC3843BD1R2G` + `SMDRI127-330MT` + `AOD2610E` + `AOD4185` + `SS54`):** Seamless ORing between external 24.0 V DC shop supply (`KF25C-7.62-2P` via `AOD4185` ideal-diode P-MOSFET) and 14.4 V -> 24.15 V closed-loop boost converter (`22.80 V - 25.20 V` regulation verified in `power_path.cir`).
- **Dual-Layer Thermal Safety (`MF52A103F3950 (A1)` x 2 + `LM393DR`):**
  - Firmware cuts heater strictly `>= 25.3 C`, monitors probe short/open (`<0.25 V` or `>4.75 V`) on every scan before acting, checks detached probe energy plausibility (`100 s` window), and logs + cuts at `38.0 C` (persisting spike count & peak temperature in ATmega328P EEPROM `0x00..0x09`).
  - Independent `LM393DR` dual comparator (`U5A`/`U5B`) latches heater OFF at `38.0 C` (2.0 C below the `40.0 C` hard ceiling) and signals `PIN_HW_TRIP_N` (`D5`) until cooled `< 34.0 C` and manually reset (`SW_RST` on `D6` / `U5B IN-`).
