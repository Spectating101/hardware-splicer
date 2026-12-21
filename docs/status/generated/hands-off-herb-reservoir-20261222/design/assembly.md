# Assembly, Wiring, and First Power-Up Guide — `herb-reservoir-topper`

## 1. Resolution of Open Reading (`mains_v`)
- In `brief.md`, the two readers disagreed on `mains_v` (patterns: none; second reader: 12.0 V from "little 12 V pump").
- **Design decision:** This controller follows the **12.0 V DC external-adapter** reading. All mains AC (110 V AC 60 Hz) stays strictly inside the certified external wall adapter (`Mean Well GST25A12-P1J`). **Zero mains voltage enters the enclosure or touches the custom PCB.**

## 2. Mechanical Mounting (20 mm Aluminium Rail)
1. **Bracket:** Print `BRACKET-2020-PCB-PETG` (`design/cad/adapter_bracket/bracket.stl`) in PETG (4.0 mm thick, 100% infill or 4 perimeters, 0.2 mm layers) for outdoor UV and moisture resistance. Recommended orientation (`hs_print_check`): **`+y` up** (flat side down on bed; 4,404.6 mm² bed contact, 0.07 g support / 0.23% share, 30.0 mm tall, ~31.5 g PLA-profile baseline, ~71 min).
2. **Drip hood:** Print `HOOD-DRIP-PETG` in PETG (2.0 mm min wall, open bottom face for ventilation and drip-loop cable exit).
3. **Mount bracket to 2020 extrusion:** Slide two **M5 T-nuts** into the vertical slot of the stand's 20 mm aluminium rail (40 mm centre-to-centre). Fasten `side_a` of the L-bracket with two **M5 × 10 mm** socket-head cap screws. Verify zero rock or twist.
4. **Mount PCB to bracket:** Attach four **M3 × 6 mm** nylon standoffs to the `57 × 42 mm` hole pattern on `side_b` using **M3 × 8 mm** screws. Fasten the `HERB-TOPPER-REV1` PCB (65 × 50 mm, `ATMEGA328P-AU` + 16 MHz crystal `Y1`, Arduino Uno-compatible pinout/bootloader) **vertically** with power/load connectors (`J1–J3`) and reset button (`SW1`) on the bottom edge for drainage and access, and sensor connectors (`J4–J7`) tucked beneath the top overhang of the drip hood (route every cable in a downward drip loop before ascending into the hood).
5. **Splash protection:** Mount the PETG drip hood (`75 × 32 × 66 mm` mounted envelope; see `design/cad/assembly.step`) over the PCB leaving the bottom open (`z = 8.8 mm` clearance above the rail base) and leaving the **reset button** accessible from below. Apply a thin coat of silicone conformal coating to the soldered PCB back/front (mask connector pins, reset button, and buzzer sound hole).
6. **Authoritative PCB fabrication files:** Build from `design/boards/herb_topper_rev1/herb_topper_rev1.kicad_pcb` (KiCad 9.0.2, 0 DRC errors, 0 unconnected items, 0 schematic parity errors, 0 ERC errors/warnings) and its `fab/` outputs (`herb_topper_rev1_gerbers.zip`, `herb_topper_rev1_bom.csv`, `herb_topper_rev1_pos.csv`). Note: `design/boards/herb_topper_rev1/copper/` is a stale intermediate folder left behind from an earlier routing attempt and must **not** be sent to fabrication.

## 3. Sensor & Pump Placement
1. **Reservoir (12 L) floats — 3× `ZPC4-PP-M10`:**
   - `low_switch` (`D2`): mounted so the float drops and **closes to GND** at **40% full (4.8 L)** — *NO orientation*.
   - `high_switch` (`D3`): mounted so the float rises and **closes to GND** at **85% full (10.2 L)** — *NO orientation*.
   - `overflow_switch` (`D5`): mounted **independent** of `high_switch` at **90% full (10.8 L)** so the float **opens from GND** when water reaches 90% — *NC orientation (fail-safe: broken wire = HIGH = alarm + stop pump)*.
2. **Supply bucket float — 1× salvaged `DEHUM-FLOAT-NC` (`dehumidifier-used`):**
   - Test with `[FT-DEHUM-FLOAT]` before installing.
   - Wire the **NC contact** (closed to GND while bucket has water; opens when bucket runs dry). Fail-safe: dry bucket **or** broken wire pulls `D4` HIGH → immediate pump stop + buzzer latch.
3. **Pump (`JT-160A-12V`) & tubing (`TUBE-SIL-8X10-08`):**
   - Place the submersible pump near the bottom of the supply bucket.
   - Route 8 mm ID silicone tubing into the herb reservoir **above the 100% waterline** (air gap prevents back-siphonage from the nutrient reservoir back into the clean water bucket!).

## 4. Point-to-Point Wiring Harness
All external field wires use **22 AWG silicone-insulated stranded wire** with booted ferrules at screw terminals and a **drip loop** hanging below the board before curving up into the connectors.

| Connector / Net | PCB Pin / MCU | Wire Colour | Connected Field Part | Logic / Notes |
| --- | --- | --- | --- | --- |
| `J1.1` (`+12V_IN`) | F1 (1.5 A PTC) → Q1 (`AO3401A`) | Red | `DC-JACK-5521-F` center pin (mates `GST25A12-P1J`) | +12 V DC nominal, max 2 A; clamped by `D1` (10 V Zener) + `R1` (100 kΩ) + `D3` (`SMBJ15A` TVS) |
| `J1.2` (`GND`) | Ground plane | Black | `DC-JACK-5521-F` barrel sleeve | Common 0 V return |
| `J2.1` (`+12V`) | Protected `+12V` rail | Red | Pump (`JT-160A-12V`) `+` | Shunted by `SS14` flyback diode `D2` |
| `J2.2` (`PUMP_DRN`) | Q2 (`AO3400A`) drain | Brown | Pump (`JT-160A-12V`) `−` | Switched low-side by `D8` (`fill`) |
| `J3.1` (`+12V`) | Protected `+12V` | Red | Buzzer (`TMB12A12`, LCSC `C781861`, alt `C96079`) `+` | Shunted by `SS14` flyback diode `D4` |
| `J3.2` (`BUZZ_DRN`) | Q3 (`AO3400A`) drain | Yellow | Buzzer (`TMB12A12`) `−` | Switched low-side by `D9` (`alarm`) |
| `J4.1` (`LOW_SW`) | `D2` (10k PU + 100nF) | Blue | `low_switch` (40%) | NO to GND — **active-LOW** |
| `J4.2` (`GND`) | Ground plane | Black | `low_switch` return | Common GND |
| `J5.1` (`HIGH_SW`) | `D3` (10k PU + 100nF) | Green | `high_switch` (85%) | NO to GND — **active-LOW** |
| `J5.2` (`GND`) | Ground plane | Black | `high_switch` return | Common GND |
| `J6.1` (`DRY_SW`) | `D4` (10k PU + 100nF) | Orange | `dry_switch` (bucket) | NC to GND — **active-HIGH** (fail-safe) |
| `J6.2` (`GND`) | Ground plane | Black | `dry_switch` return | Common GND |
| `J7.1` (`OVF_SW`) | `D5` (10k PU + 100nF) | White | `overflow_switch` (90%) | NC to GND — **active-HIGH** (fail-safe) |
| `J7.2` (`GND`) | Ground plane | Black | `overflow_switch` return | Common GND |
| `SW1` (on-board) | `D6` (`INPUT_PULLUP`) | PCB | Fault-reset pushbutton | Active-LOW; clears latch only after fault clears |
| `LED1` (on-board) | `D13` (1 kΩ series) | PCB | Status / fault LED | 1 Hz = OK, 5 Hz = latched fault |
| `J8` (2×3 ICSP) | MISO/MOSI/SCK/RESET/5V/GND | — | ISP programmer header | Flash `herb_topper.ino` before sealing |

## 5. First Power-Up Sequence
1. Disconnect the pump (`J2`) for the initial logic test.
2. Fill the supply bucket so `dry_switch` is closed (water present). Ensure the reservoir is between 50% and 80% so `low_switch` and `high_switch` are open and `overflow_switch` is closed.
3. Plug in the `GST25A12-P1J` 12 V adapter into a balcony GFCI/RCD-protected outlet (drip loop on AC cord too).
4. Verify protected rail `+12V` measures **11.40–12.60 V** and `+5V` rail measures **4.85–5.15 V**.
5. Confirm heartbeat LED `LED1` blinks at ~1 Hz with pump output OFF and buzzer silent. (Rev 1 omits a dedicated UART header to stay compact; serial messages `HERB-TOPPER BOOT` / `READY` are available only on MCU pins `D0/D1` if probed on the bench.)
6. Unplug adapter, reconnect pump `J2`, and complete `design/test_procedure.md` before unattended use.
