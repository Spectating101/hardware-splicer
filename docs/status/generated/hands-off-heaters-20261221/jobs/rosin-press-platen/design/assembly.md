# Rosin Press Heated Puck Bed (`rosin-press-platen`) — Assembly & Wiring Guide

## 1. System Overview & Electrical Ratings
- **Mains Supply:** 110 V AC, 60 Hz (Kaohsiung, Taiwan NEMA 5-15P grounded outlet on a 15 A breaker, 1650 W max).
- **Load Budget:**
  - Cartridge heater (`CH-110V-300W-10X60`): `300 W` (`2.73 A` at 110 VAC).
  - Control/display supply (`HLK-10M05`, 5 V / 2.2 A max): `~8 W` sustained (`10 W` rated peak) powering Arduino Uno R3, HC-05 Bluetooth module, LEDs, buzzer, and charging/running the salvaged `phone-android-cracked` status display.
  - **Total machine draw:** `308.0 W` sustained / `318.0 W` peak (`2.89 A` peak << `15 A` breaker).
  - **Main fuse:** `0218005.MXP` `5 A` 250 VAC slow-blow 5×20 mm fuse inside the `764-00-003` IEC320-C14 fused inlet.
- **Process Target & Safety Margins:**
  - **Operating setpoint:** `92.0 °C` fixed in flash (`SETPOINT_C` — beeswax's `63 °C` melting point is explicitly not used).
  - **Software over-temperature trip:** `140.0 °C` (`OVERTEMP_TRIP_C`, resettable via `D6` once `< 135 °C`).
  - **Hardware backup thermal fuse (TCO):** `SDF DF152S` (`152 °C`, `10 A`, `250 VAC`) clamped directly to the aluminum platen in series with the 110 VAC heater Hot leg. If the TCO ever opens, firmware detects the stalled rise within `6.0 s` and latches `FAULT_THERMAL_RUNAWAY`.
- **Electronics Bay Thermal Envelope:**
  - `HLK-10M05` loss (~1.5 W) + `G3NA-210B` SSR dissipation (~1.15 W) + Uno/logic (~0.5 W) + conducted leak across the 6 mm G10 barrier (`< 2.85 W`) = `<= 6.0 W` sustained.
  - Inside the ventilated `AC-407` aluminum/steel enclosure (`203 × 152 × 76 mm`), `effective_r_th_ja = 5.0 K/W` gives `35.0 + 6.0 * 5.0 = 65.0 °C < 85.0 °C` at `35 °C` Kaohsiung ambient.

---

## 2. Mechanical Fabrication & Assembly

### 2.1 Heated Aluminum Platen (`8975K214-AL6061`)
1. Machine the `100 × 100 × 20 mm` 6061-T6 aluminum block:
   - Drill and ream a `10.0 mm` H7 through/blind bore (`60 mm` deep) centered on the side edge (`10 mm` from top/bottom faces) for the `CH-110V-300W-10X60` cartridge heater. Coat heater barrel lightly with high-temp anti-seize/thermal compound before insertion and retain with an M4 set screw.
   - Drill a `3.2 mm × 15 mm` blind sensor pocket parallel to and `15 mm` away from the heater bore for the `MF52A103F3950` 10k NTC bead; pot with high-temperature silicone/epoxy so thermal lag is `<= 2.0 s`.
   - Drill and tap four M4 corner mounting holes on the bottom face (`80 × 80 mm` pitch) plus one M4 earthing screw and one M4 TCO clamp hole adjacent to the heater exit.
2. Clamp the `SDF-DF152S` (`152 °C`) thermal fuse firmly against the platen underside using an M4 screw and insulated PTFE sleeving over both leads.

### 2.2 Thermal Isolation & Enclosure Stack (`8667K241-G10`, `AC-407`, `91292A120-M4KIT`)
1. Cut/drill matching `80 × 80 mm` M4 clearance holes through the `100 × 100 × 6 mm` `G10/FR4` thermal insulator plate and the top lid of the `Bud AC-407` enclosure (`203 × 152 × 76 mm`), plus a `14 mm` grommeted pass-through for PTFE heater/NTC/TCO/ground wires.
2. Mount the platen atop the `G10` plate and enclosure lid using M4 stainless screws and ceramic thermal standoffs so conductive heat into the enclosure remains `< 3 W`.
3. Bolt the `G3NA-210B-UTU-DC5-24` SSR directly to the inside aluminum wall of `AC-407` with thermal paste for heatsinking.
4. Cut rear panel rectangular cutout for the `Qualtek 764-00-003` IEC320-C14 fused/switched inlet and install the `Littelfuse 0218005.MXP` `5 A` fuse.
5. Mount the front user interface on the front panel of `AC-407`:
   - `phone-android-cracked` secured in a front bracket/cradle (`>= 4.5"` display visible, USB charging plug routed through a rubber grommet to `HLK-10M05` 5 V bus).
   - Two `B3F-4055` tactile switches (`Timer Start/Stop`, `Fault Reset`), two `XL-2012SURUGC` LEDs (`Status Green`, `Fault Red` behind bezel lenses), and `HMB1206-05` piezo buzzer vent hole.
6. Mount `SW-520D` (`ADA-173-SW520D`) vertically (leads pointing straight **down** to the PCB/chassis base) on the `ADA-571-PERF` carrier board bolted rigidly to the enclosure floor.

---

## 3. Complete Wiring Schedule (Every BOM Part Accounted For)

### 3.1 High-Voltage Mains & Heater Circuit (`18 AWG` PTFE/Silicone Wire, `600 V / 200 °C` Rated)
| From | To | Wire Gauge / Color | Notes |
|---|---|---|---|
| `P006-006` Cord -> `764-00-003` IEC Inlet PE lug | `AC-407` Chassis M4 Star-Washer Lug + `AL6061` Platen M4 Ground Lug | `18 AWG` Green/Yellow | **Protective Earth** `< 0.1 ohm` to chassis and platen |
| `764-00-003` Switched Hot (via `0218005.MXP` 5 A fuse) | `G3NA-210B` Terminal `1` (AC Load In) & `HLK-10M05` Pin `AC-L` | `18 AWG` Brown/Black | Fused & switched 110 VAC Hot |
| `G3NA-210B` Terminal `2` (AC Load Out) | `SDF-DF152S` (152 °C TCO) Lead 1 | `18 AWG` PTFE White | Hardware overtemp cutoff in series |
| `SDF-DF152S` Lead 2 | `CH-110V-300W-10X60` Lead 1 | `18 AWG` PTFE Lead | Heat-shrink / fiberglass sleeve over crimp |
| `CH-110V-300W-10X60` Lead 2 | `764-00-003` Switched Neutral + `HLK-10M05` Pin `AC-N` | `18 AWG` Blue/White | 110 VAC Neutral return |

### 3.2 Low-Voltage DC Power & Controller Wiring (`22 AWG` Stranded Wire)
All low-voltage signal conditioning sits on `ADA-571-PERF` perfboard:

| BOM Part(s) | Signal / Pin | Connections |
|---|---|---|
| `HLK-10M05` | `+5V` (`+Vo`), `GND` (`-Vo`) | `+5V` -> Uno `5V` pin, `ADA-1984-USB` VBUS, `HC-05` VCC, NTC pull-up, `SW-520D` pull-up, `HMB1206-05` `+`. `100 nF` (`CC0805KRX7R9BB104` C1) across `5V`–`GND`. |
| `G3NA-210B-UTU-DC5-24` | `D3` (Pin `3`), `GND` | Uno `D3` -> SSR `+3` (Input `+`), Uno `GND` -> SSR `-4` (Input `-`). Built-in optocoupler + input resistor inside `G3NA-210B`. |
| `MF52A103F3950` + `0805W8F1501T5E` (1.5k) + `CC0805KRX7R9BB104` (C2) | `A0` (`PIN_TEMP_PROBE`) | `+5V` -> `1.5 kΩ` (`C4310`) -> `A0` -> `10k NTC` -> `GND`. `100 nF` (`C49678`) from `A0` to `GND` for ADC noise filtering. |
| `ADA-173-SW520D` + `MMBT3904` (Q1) + `0805W8F2001T5E` (2k, R1) | `D4` (`PIN_TILT_SW`, `INPUT_PULLUP`) | **Fail-safe tilt inverter:** `+5V` -> `2.0 kΩ` (`C17604`) -> Node `B`; `SW-520D` wired from Node `B` to `GND`; Node `B` -> Q1 (`C7420353`) Base; Q1 Emitter -> `GND`; Q1 Collector -> Uno `D4`. Upright: `SW-520D` closed -> Q1 OFF -> `D4 = HIGH`. Tipped `>= 45°` **or broken tilt wire**: `SW-520D` opens -> `2.0 kΩ` drives Q1 ON -> `D4 = LOW` -> trips `FAULT_TIP_OVER`. |
| `B3F-4055` (SW1) | `D5` (`PIN_BTN_TIMER`, `INPUT_PULLUP`) | Timer Start/Stop pushbutton wired between Uno `D5` and `GND` (`LOW` = pressed, 50 ms debounce). |
| `B3F-4055` (SW2) | `D6` (`PIN_BTN_RESET`, `INPUT_PULLUP`) | Fault Reset pushbutton wired between Uno `D6` and `GND` (`LOW` = pressed, clears fault only when safe). |
| `XL-2012SURUGC` (LED1 Green die) + `0805W8F3300T5E` (330R) | `D7` (`PIN_LED_STATUS`) | Uno `D7` -> `330 Ω` (`C17630`) -> LED1 Common Anode; LED1 Green Cathode -> `GND` (Red cathode NC). Active-`HIGH` drive (`D7 = HIGH` illuminates Green: steady at `92 ± 2 °C`, 1 Hz blink while heating). |
| `XL-2012SURUGC` (LED2 Red die) + `0805W8F3300T5E` (330R) | `D8` (`PIN_LED_FAULT`) | Uno `D8` -> `330 Ω` (`C17630`) -> LED2 Common Anode; LED2 Red Cathode -> `GND` (Green cathode NC). Active-`HIGH` drive (`D8 = HIGH` illuminates Red on latched fault). |
| `HMB1206-05` + `MMBT3904` (Q2) + `0805W8F1001T5E` (1k, R2) + `1N4148-DO35` | `D9` (`PIN_BUZZER`) | Uno `D9` -> `1.0 kΩ` (`C17513`) -> Q2 (`C7420353`) Base; Q2 Emitter -> `GND`; Q2 Collector -> `HMB1206-05` `-` (`C96095`); `HMB1206-05` `+` -> `+5V`. `1N4148` (`C402212`) cathode to `+5V`, anode to Q2 Collector for inductive flyback protection. |
| `HC-05-BT` + `0805W8F1001T5E` (1k, R3) + `0805W8F2001T5E` (2k, R4) | `D10` (`RX`), `D11` (`TX`) | `HC-05 TX` (3.3 V) -> Uno `D10`. Uno `D11` (5 V) -> `1.0 kΩ` (`C17513`) -> `HC-05 RX` -> `2.0 kΩ` (`C17604`) -> `GND` (3.33 V level shifter). |
| `phone-android-cracked` + `ADA-1984-USB` | Display & Timer UI | Powered continuously from `HLK-10M05` `+5V`/`GND` via `ADA-1984-USB`. Pairs to `HC-05` (`9600 8N1`), displays 1 Hz JSON telemetry (`t`, `sp`, `d`, `tmr`, `flt`), sends `START`, `STOP`, `TMR:<sec>`, `LOG?`. |

---

## 4. Non-Volatile EEPROM Memory Map (ATmega328P Internal 1 KB EEPROM)
| Address | Size | Field | Purpose |
|---|---|---|---|
| `0x00` | 1 B | `EE_ADDR_MAGIC` | Format magic byte `0xA5` |
| `0x01` | 1 B | `EE_ADDR_VERSION` | Layout version `0x01` |
| `0x02..0x03` | 2 B | `EE_ADDR_TIMER_SEC_L/H` | Extraction timer preset in seconds (`10..1800`, default `120 s`), survives power cuts |
| `0x04` | 1 B | `EE_ADDR_LOG_HEAD` | Next ring-buffer slot index (`0..15`) |
| `0x05` | 1 B | `EE_ADDR_LOG_COUNT` | Valid stored fault log entries (`0..16`) |
| `0x10..0x8F` | 128 B | `EE_ADDR_LOG_BASE` | 16 × 8-byte `FaultLogEntry` structs (`code`, `uptime_s`, `temp_dx10`, `flags`) |

Fault codes: `1 = FAULT_TIP_OVER`, `2 = FAULT_PROBE_OPEN`, `3 = FAULT_PROBE_SHORT`, `4 = FAULT_OVERTEMP`, `5 = FAULT_THERMAL_RUNAWAY`.

---

## 5. First Power-Up Notes
1. Perform all cold resistance, earth-continuity, and donor `[FT-PHONE-*]` checks in `design/test_procedure.md` **before** inserting the 5 A fuse or plugging into 110 VAC.
2. Flash `design/firmware/platen_ctrl/platen_ctrl.ino` (`arduino:avr:uno`) over USB first while mains is disconnected.
3. Verify on USB Serial (`115200` baud) that `D4` reads upright (`flt:0`), ambient `t` matches room temperature (`±1 °C`), and tilting the chassis `>= 45°` immediately triggers `FAULT_LATCHED:1` and writes an EEPROM entry (`LOG?`).
4. Connect 110 VAC through a GFCI outlet, verify ramp to `92.0 °C` (`±1 °C` steady-state), and pair `phone-android-cracked` to `HC-05`.
