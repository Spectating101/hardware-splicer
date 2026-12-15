# FieldDeck Fold — Hardware Blueprint (`rev2`)

> **Status:** Complete software-verified blueprint (`acceptance.py` + `buildability_gate` passing, **0 DRC / 0 ERC / 0 unconnected / 0 CAD overlaps / 0 loose parts**, component-level SPICE passing). **Not yet fabricated or bench-tested.**
> **Benchmark:** Read-only architectural reference to `borpendy/Dspi3` / `Modu-PI` (unlicensed; zero files copied — all CAD, PCBs, footprints, firmware configs, and scripts authored fresh).

---

## 1. System Overview & Target Envelope

A pocketable 3DS-XL-class dual-screen Linux clamshell handheld powered by a **Raspberry Pi Compute Module 5 (CM5)** with an onboard **RP2040 (GP2040-CE)** USB gamepad controller, **5000 mAh 1S LiPo** with USB-C PD simultaneous play+charge, stereo speakers + 3.5 mm headphone DAC, and a 3D-printed enclosure using salvaged New 3DS XL friction/detent hinge barrels.

| Metric | Brief Limit | Blueprint (`rev2`) | Verification Source |
|---|---|---|---|
| Closed Dimensions (`W × D × H`) | `≤ 165 × 95 × 25 mm` | **`164.0 × 94.4 × 24.8 mm`** | `step_fit.py` on `fielddeck_fold_assembly.step` |
| Total Mass (with battery) | `≤ 450.0 g` | **`447.3 g`** (shell `119.2 g` PETG) | `machine.json` + CadQuery volume |
| Min Shell Wall Thickness | `≥ 1.5 mm` | **`1.8 mm`** | `mechanical/generate_cad.py` |
| Dual Displays | Two 4.5–5.5" MIPI-DSI, lower touch | **2× Waveshare `5-DSI-TOUCH-A`** (5.0", 720×1280 IPS, capacitive touch) | `cm5_config.txt` (`dsi0` + `dsi1`) |
| Battery Runtime (`6.5 W` emulation) | `≥ 2.0 h` | **`2.38 h`** (`16.65 Wh` usable @ `93%` boost) | `machine.json` + `power_path.cir` |
| 5 V Rail Regulation (1S `4.20 → 3.05 V`) | `4.75–5.25 V` | **`4.974–4.997 V`** (`9.5 W` burst pulses) | `ngspice` (`component_level`) |
| USB-C PD Play + Charge (`5 V / 3 A`) | Regulated, `≤ 3.0 A` | **`4.918 V`**, **`2.43 A`** (`6.5 W` load + `1.4 A` charge) | `ngspice` (`component_level`) |
| Low-Battery Clean Shutdown | Before `2.50 V` PCM cutoff | **`3.30 V`** assert at `≤ 3.08 V` → CM5 `GPIO4` | `ngspice` + `cm5_config.txt` |
| Thermal Ceiling (`35 °C` ambient) | `< 85.0 °C` CM5 throttle | **`69.6 °C`** (`4.8 W` × `7.2 K/W` spreader + 2503 PWM blower) | Lumped thermal model |
| Hinge Swing & FPC Cable | `≥ 150°`, no pinch/tight pull | **`0–155°`**, `0.0 mm²` overlap, `64 mm` FFC, `R = 3.2 mm` loop | `clamshell_hinge.py` |
| Estimated Parts Cost (Taiwan-first) | No cap | **NT$13,326** (~US$416, 18 lines, 1 salvaged donor) | `machine.json` (Ruten + JLCPCB) |

---

## 2. Electrical Architecture

### 2.1 `main_carrier` PCB (`126.0 × 66.0 mm`, 53 parts, 58 nets)
* **CM5 Mezzanine Interface (`J9` = J1 pins 1–100, `J10` = J2 pins 101–200):**
  * Custom exact **Hirose `DF40C-100DS-0.4V(51)` / Amphenol `10164227-1001A1RLF`** footprint (`HS_FieldDeck.pretty/Hirose_DF40C-100DS-0.4V_2x50_P0.40mm.kicad_mod`), `0.40 mm` pitch, `±1.54 mm` row span, spaced at **`34.00 mm`** centerline separation (`J9` at `Y = 114.0`, `J10` at `Y = 148.0`) per Raspberry Pi CM5 datasheet `RP-008180-DS-7` Figure 4.
  * **Power & Reference:** All 6× `5V` inputs (`J9.77, 79, 81, 83, 85, 87`) tied to `V5_SYS`; `GPIO_VREF` (`J9.78`) tied to `CM5_3.3V` (`J9.84, 86`); all 38 CM5 J1/J2 `GND` pins stitched to ground pours.
  * **Split USB 2.0 Buses:**
    * External USB-C OTG (`J1` + `CH224K` + `BQ25895`) → CM5 `J2` `USB_P`/`USB_N` (`J10.5` / `J10.3`).
    * Internal RP2040 Gamepad (`J6`) → CM5 `J2` `USB3-0-DP`/`USB3-0-DM` (`J10.34` / `J10.36`).
  * **Dual MIPI-DSI Displays:**
    * Bottom screen `DSI0` (`J3`, 22-pin `0.5 mm` Hirose FH12) → CM5 `J2` `MIPI0` (`J10.15/17` D0, `J10.21/23` D1, `J10.27/29` CK).
    * Top lid screen `DSI1` (`J4`, 22-pin `0.5 mm` Hirose FH12) → CM5 `J2` `MIPI1` (`J10.75/77` D0, `J10.81/83` D1, `J10.87/89` CK).
  * **I2C1 & Clean Shutdown:** `I2C_SDA`/`I2C_SCL` on `GPIO2`/`GPIO3` (`J9.58`/`J9.56`) shared with `BQ25895` (`0x6A`) and display touch; `SYS_SHDN_INT` on `GPIO4` (`J9.54`, avoiding `I2C1_SCL` collision).
  * **Stereo Audio (`I2S0`):** `BCLK` = `GPIO18` (`J9.49`), `LRCLK` = `GPIO19` (`J9.26`), `DIN` = `GPIO21` (`J9.25`).
    * Left speaker amp `U4` (`MAX98357A`): `~SD_MODE` pulled to `3.3 V` via `R15` (`10k`) → **Left channel**.
    * Right speaker amp `U6` (`MAX98357A`): `~SD_MODE` biased to **`~1.03 V`** via `R16`/`R17` (`220k`/`100k`) inside the `0.77–1.40 V` Right-channel window → **Right channel**.
    * Headphone DAC `U5` (`PCM5102APWR`) → `470 Ω` series resistors (`R13`/`R14`) → `3.5 mm` TRS jack `J2` (`SJ-3523-SMT`).
* **Power Path:** `USB-C` (`J1`) → `CH224K` (`U1`, 5 V/3 A PD sink) → `BQ25895RTWR` (`U2`, 5 A NVDC charger/power-path + `1.0 µH` `L1`) → `TPS61089RNRT` (`U3`, 10 A synchronous 5 V boost + `1.0 µH` `L2`) → `V5_SYS`.
* **Routing & Fab Status:** Routed via Copper / FreeRouting `2.2.3` (`982` segments, `235` vias, `2798.4 mm` trace length, `145` GND stitch vias, elegance `64.0`), **0 DRC errors / 0 unconnected / 0 ERC errors**, 17-file JLCPCB fab bundle exported (`design/electrical/main_carrier/fab/`).

### 2.2 `control_deck` PCB (`76.0 × 14.5 mm`, 34 parts, 36 nets)
* Bootable **RP2040** (`U1`) with `W25Q16JVSSIQ` QSPI NOR flash (`U2`), `12 MHz` crystal (`Y1` + `27 pF` load caps), `AP2112K-3.3` LDO (`U3`), `BOOTSEL` + shoulder/home tactile switches, JST-SH connectors for left/right 3DS Circle Pad analog potentiometers (`ADC0–ADC3`), left/right conductive button membranes, and USB link to `main_carrier` `J6`.
* **Routing & Fab Status:** Routed via Copper (`451` segments, `68` vias, elegance `69.9`), **0 DRC errors / 0 unconnected / 0 ERC errors**, `rp2040_bootable: true`, 17-file JLCPCB fab bundle exported (`design/electrical/control_deck/fab/`).

---

## 3. Mechanical & Ergonomics Blueprint

* **Closed Envelope:** `164.0 mm (W) × 94.4 mm (D) × 24.8 mm (H)` (`X = 0..89.0 mm` shell + `89.0..94.4 mm` rear hinge knuckle).
* **Internal Seating (`step_fit.py` verified: 12 parts, 0 overlaps, 0 loose parts):**
  * **Lower Base (`Z = 0.0..15.8 mm`):** `4× M2.5` standoffs for `main_carrier_pcb` (`Z = 2.0..3.6 mm`), left underside bay for `5000 mAh` 1S LiPo (`Z = 3.6..8.7 mm`), right underside bay for CM5 + `0.8 mm` 6061-T6 spreader + `25×25×3.0 mm` PWM blower (`Z = 3.6..8.7 mm`), left/right control deck standoffs (`Z = 8.0..9.2 mm`), and lower `5-DSI-TOUCH-A` seated against bezel rails (`Z = 8.9..14.16 mm`).
  * **Upper Lid (`Z = 16.0..24.8 mm`):** Upper `5-DSI-TOUCH-A` seated on inner bezel (`Z = 17.5..22.86 mm`) with 4× retention bosses; dual `1510` 8 Ω 1 W cavity speakers on left/right acoustic pads (`Z = 18.0..21.6 mm`).
* **Hinge & FPC Routing (`clamshell_hinge.py` verified):** Dual salvaged New 3DS XL cam barrels (`0°` closed, `120°` play, `155°` open); `64 mm` 22-pin `0.5 mm` FFC wrapped on `R = 3.5 mm` hinge barrel into an `18.0 mm × 6.4 mm` rolling loop slot (`R_loop = 3.2 mm ≥ 3.0 mm` IPC-2223C dynamic floor).
* **3DS XL Hand-Reach Ergonomics:** Thumb centers inset `9.5 mm` from left/right edges (`≤ 32 mm` reach); L/R shoulders `7.0 mm` from rear edge (`≤ 12 mm` index reach).

---

## 4. Taiwan-First Bill of Materials (`NT$13,326` Parts)

| Qty | Part | Maker / MPN | Origin | Unit (NTD) | Source |
|---:|---|---|---|---:|---|
| 1 | Raspberry Pi CM5 (4GB RAM, 32GB eMMC, Wi-Fi/BT) | Raspberry Pi `CM5104032` | New | 7,353 | Ruten (`21539742119419`) |
| 2 | 5" 720×1280 IPS Capacitive Touch MIPI-DSI Display | Waveshare `5-DSI-TOUCH-A` | New | 1,578 | Ruten (`21211016864305`) |
| 1 | 1S 3.7 V 5000 mAh LiPo Pouch Cell w/ PCM | DNK/Ufine `DNK6064103` | New | 294 | Ruten (`22634451606908`) |
| 1 | New 3DS XL Hinge Barrel & Collar Kit | Nintendo OEM Donor | **Salvaged** | 112 | Ruten (`22523741130358`) |
| 2 | 3DS / New 3DS XL Analog Slide-Pad Modules | Nintendo/Alps-pattern | New | 250 | Ruten (`22207946389428`) |
| 1 | New 3DS XL Conductive Silicone Membrane Set | Nintendo OEM Repl. | New | 299 | Ruten (`22130093226639`) |
| 10 | Tactile Micro-Switches `6×6×3.1 mm` | Generic `TS-6X6X3.1-SMD` | New | 1 | Ruten (`21840723343759`) |
| 1 | RP2040 MCU (`LQFN-56`) | Raspberry Pi `RP2040` | New | 35 | JLCPCB (`C2040`) |
| 1 | 5 A 1S USB Charger & NVDC Power-Path IC | TI `BQ25895RTWR` | New | 55 | JLCPCB (`C80200`) |
| 1 | 10 A Synchronous 5 V Boost Converter IC | TI `TPS61089RNRT` | New | 46 | JLCPCB (`C143579`) |
| 1 | USB-C PD Sink Controller IC | WCH `CH224K` | New | 14 | JLCPCB (`C970725`) |
| 2 | 100-Pin `0.4 mm` CM5 Mezzanine Receptacles | Amphenol `10164227-1001A1RLF` | New | 57 | JLCPCB (`C6782225`) |
| 2 | I2S 3 W Class-D Speaker Amplifiers | ADI `MAX98357AETE+T` | New | 40 | JLCPCB (`C910544`) |
| 1 | I2S Stereo Headphone DAC | TI `PCM5102APWR` | New | 54 | JLCPCB (`C107671`) |
| 2 | `1510` 8 Ω 1 W Oval Cavity Speakers | Taiwan Acoustic `SPK-1510` | New | 10 | Ruten (`22317557524418`) |
| 1 | `25×25×3.0 mm` 5 V PWM Blower + `0.8 mm` Al Spreader | Taiwan Thermal | New | 208 | Ruten (`21310254302733`) |
| 1 | Custom PCBs (`main_carrier` + `control_deck`) + Passives | JLCPCB | New | 592 | JLCPCB |
| 1 | 3D-Printed Enclosure (`upper_lid`, `lower_base`, `hinge_carrier`) | PETG / PA12 | New | 384 | Taiwan Print / FDM |

---

## 5. Artifact Index (`projects/make-it-work/fielddeck-fold/`)

* **Verification & Build Scripts:** `brief.md`, `acceptance.py`, `build_main_carrier.py`, `build_fielddeck.py`, `loop_log.jsonl`
* **System Spec & Guides:** `design/machine.json`, `design/assembly.md`, `design/test_procedure.md`
* **ECAD (`main_carrier`):** `design/electrical/main_carrier/{main_carrier.kicad_sch,main_carrier.kicad_pcb,HS_FieldDeck.kicad_sym,HS_FieldDeck.pretty/,copper/copper_project/board.kicad_pcb,fab/}`
* **ECAD (`control_deck`):** `design/electrical/control_deck/{control_deck.kicad_sch,control_deck.kicad_pcb,copper/copper_project/board.kicad_pcb,fab/}`
* **Power Simulation:** `design/electrical/power_path.cir`
* **3D MCAD:** `design/mechanical/{generate_cad.py,lower_base.step,lower_base.stl,upper_lid.step,upper_lid.stl,hinge_carrier.step,hinge_carrier.stl,fielddeck_fold_assembly.step}`
* **Firmware & OS Config:** `design/firmware/{gp2040_board_config.h,cm5_config.txt}`

---

## 6. Rev1 → Rev2 Audit Trail & Pre-Fabrication Checklist

**Defects caught by datasheet audit of rev1 and fixed in rev2:**
1. Corrected CM5 J1/J2 pinout (`USB_DM` was shorted to `PMIC_Enable` pin 99, `GPIO_VREF` pin 78 was floating, 3 of 6 `5V` pins were unwired, `I2S0` and `DSI0`/`DSI1` used placeholder pins, `gpio-shutdown` collided with `I2C1_SCL` on `GPIO3`).
2. Replaced stand-in Samtec footprint with exact Hirose `DF40C-100DS-0.4V(51)` (`34.00 mm` J1/J2 centerline spacing) via new `footprint_libs` support in HS.
3. Split USB-C OTG (`J2.105/103`) and RP2040 gamepad (`J2.134/136`) onto separate CM5 USB 2.0 buses.
4. Added Right-channel `~SD_MODE` resistive divider (`220k`/`100k` → `1.03 V`) on `U6` so `MAX98357A` outputs true stereo instead of mono-Left.
5. Aligned connectors to board edges, moved decoupling capacitors beside their ICs (Copper elegance `53.4 → 64.0`), synced `machine.json` BOM to `CH224K` + `TPS61089RNRT`, and upgraded `power_path.cir` to explicit switch/diode/LC device models (`component_level`).

**Before sending Gerbers to JLCPCB when ready to build:**
1. Promote `main_carrier` from the current 2-layer Copper route to a **4-layer controlled-impedance stackup** (`JLC04161H-3313`: `F.Cu / GND / PWR / B.Cu`) with `100 Ω` MIPI-DSI differential pairs (`≤ 0.15 mm` intra-pair skew), CM5 M2.5 mounting holes, and the `8 × 15 mm` Wi-Fi antenna ground cutout (`RP-008180-DS-7` §4.1.2).
2. Run `hs_review_kicad_schematic` with `["kicad_happy", "model_read", "settle"]` on both schematics as a final sign-off.
3. Cross-check `J1` (USB-C), `J2` (3.5 mm jack), and `J3`/`J4` (DSI FPC) coordinates on `main_carrier` against `lower_base.step` shell port cutouts, then verify the first physical unit against `design/test_procedure.md`.
