# First-Unit Test Procedure & Pass Thresholds

## 1. Salvaged Donor First Tests (Mandatory Before Pack Assembly)

All 3 salvaged `laptop-battery-pack` units (`donor:laptop-battery-pack`) must pass the following donor screening tests before wiring into the 4S3P pack:

- **`FT-LAPTOP-CELL-V` (Resting cell voltage):**
  - Disassemble pack housing carefully without metal tools touching cell wrappers.
  - Measure open-circuit voltage of every individual 18650 cell.
  - **Pass:** Every selected cell has resting voltage `>= 2.50 V` (strictly discard and recycle any cell `< 2.00 V` per donor hazard rule, and discard any cell with dents, leaks, rust, or odor).

- **`FT-LAPTOP-CELL-CAP` (Measured cell capacity):**
  - Charge candidate cells to `4.20 V` in a capacity-analyzing charger/tester at `0.5 A`, then discharge at `0.5 A` to `3.00 V` while logging mAh.
  - **Pass:** At least 12 matched cells measure `>= 1.50 Ah` (`1500 mAh`), within `+/- 100 mAh` of each other per parallel group.

- **`FT-LAPTOP-CELL-SD` (7-day self-discharge screening):**
  - Charge the 12 screened cells to `4.20 V` and store at room temperature (`26 C`) for 7 days.
  - Re-measure open-circuit voltage.
  - **Pass:** Every cell holds `>= 4.10 V` after 7 days (self-discharge drop `<= 0.10 V`).

---

## 2. Power-Path & Battery Runtime Bench Tests

1. **24 V Shop Supply & Battery Switchover Regulation:**
   - Apply `24.0 V DC` at `J1` (`KF25C-7.62-2P`) with full heater (`26.67 ohm`) + fan (`SF6025SM24`) load active (`~24.8 W` peak).
   - Measure `V_RAIL` on oscilloscope during active load and across instantaneous disconnect of `J1` (takeover by 4S3P pack via `UC3843BD1R2G` boost converter + `SS54` ORing).
   - **Pass:** `22.80 V <= V_RAIL <= 25.20 V` throughout steady-state and switchover transient (`24.0 V +/- 5%`), matching `power_path.cir` (`vout_min`, `vout_max`).

2. **5 V Logic Rail Check:**
   - Measure `LM2596SX-5.0/NOPB` output under full display + fan + gate-driver load.
   - **Pass:** `4.85 V <= V_5V <= 5.15 V`.

3. **Battery Runtime Verification:**
   - Run the unit solely from the fully charged 4S3P salvaged pack (`>= 58.32 Wh` usable energy) at `24.0 W` equivalent load down to `12.0 V` pack cutoff.
   - **Pass:** Continuous runtime `>= 2.00 hours` (expected `~2.19 hours` at worst-case 1.5 Ah/cell).

---

## 3. Thermal, Control & Safety Verification

1. **Room Temperature (`26.0 C`) Hold Check:**
   - Place sleeve with pack starting at `26.0 C` in `26.0 C` ambient room.
   - **Pass:** LED readout (`FJ3461AH`) displays `26.0C` (`+/- 0.5 C`), `SF6025SM24` fan runs continuously, and heater gate `Q1` remains strictly OFF (`0%` duty, `V_GS = 0.0 V`) since `26.0 C >= 25.3 C`.

2. **Cold-Start Heating & Hold (`25.0 C`):**
   - Chill dummy `1000 J/K` pack to `5.0 C` and insert into sleeve (`TH1` attached).
   - **Pass:** Heater turns ON, warms pack smoothly to `25.0 C`, holds `25.0 C +/- 0.5 C` without exceeding `26.0 C` overshoot (`< 40.0 C`).

3. **Probe Failure Cutoffs (Short, Open, Detached):**
   - *Short probe (`V_A0 < 0.25 V`):* Heater gate cuts to `0 V` on the very first control scan (`<= 25 ms`); after `200 ms` debounce, LED displays `E-Pr` and stays latched OFF.
   - *Open probe (`V_A0 > 4.75 V`):* Heater gate cuts to `0 V` on the very first scan (`<= 25 ms`); after `200 ms`, LED displays `E-Pr` and stays latched OFF.
   - *Detached probe (`TH1` left in `20 C` air while heater runs):* Within `100 s` of equivalent full heating without `>= 0.20 C` rise on `TH1`, firmware latches `E-dP` and cuts heater to `0 V` (pack rise `< 4.0 C`).

4. **Overtemperature Spike Log & Independent Hardware Cutoff (`< 40.0 C`):**
   - Apply external heat to `TH1` and `TH2` up to `38.5 C` while monitoring `U1` Serial (`115200 baud`), `DS1`, and `Q1` gate.
   - **Pass:**
     - At `>= 38.0 C`, firmware logs `OVERTEMP_SPIKE_LOG` over Serial and cuts heater duty to `0%`.
     - Independent `LM393DR` comparator trips at `38.0 C` (`+/- 0.5 C`), pulling `HW_TRIP_N` (`D5`) LOW, latching `Q1` gate to `0 V` in hardware, and displaying `H-ot` on `FJ3461AH`.
     - Peak pack temperature stays strictly `< 40.0 C`.
     - Pressing reset (`SW_RST` on `D6`) does NOT clear the latch while `TH2 > 34.0 C` or while a probe fault persists; once cooled `< 34.0 C` with valid `TH1`, pressing reset restores normal operation.

5. **Electronics Thermal Envelope (`26.0 C` Ambient):**
   - Run worst-case continuous `24.0 W` heating in `26.0 C` ambient for 30 minutes with `SF6025SM24` fan active; measure `AOD2610E`, `LM2596SX-5.0`, and `SMDRI127-330MT` case temperatures with thermocouple/IR camera.
   - **Pass:** All electronics temperatures remain `< 85.0 C` (predicted `< 69.2 C`).
