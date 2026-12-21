# First-Unit Bench Test Procedure — `herb-reservoir-topper`

Run every test in order before deploying the controller on the balcony. Record measured values and PASS/FAIL.

## 1. Salvaged Donor First Tests (`dehumidifier-used`)
Unplug the donor dehumidifier and wait >= 10 minutes before handling internal parts. Do **not** cut, vent, or braze any sealed refrigerant lines.

- **`[FT-DEHUM-FAN]`** (donor screening check — fan is NOT installed in this design): Confirm donor fan blade spins freely by hand and inspect control board for scorch marks or water damage. Do not reuse the fan.
- **`[FT-DEHUM-FLOAT]`** (used as `dry_switch` in the supply bucket): Remove float switch assembly, clean with mild soap and clean water, dry thoroughly. Using a multimeter in continuity/Ω mode across the NC pair:
  - Bucket full (float lifted): **< 2 Ω** (closed).
  - Bucket dry (float resting down): **> 1 MΩ** (open).
  - Confirm switch transitions cleanly across 10 full up/down cycles with no sticking.
- **`[FT-DEHUM-RH]`** (donor screening check — humidity element is NOT installed in this design): Inspect connector for corrosion and verify resistance shifts when breathed on; set aside safely.

## 2. Power-On & Rail Verification (No Pump Connected)
1. Measure cold resistance between `J1.1` (`+12V_IN`) and `J1.2` (`GND`): **> 1 kΩ** (no shorts). Confirm `DC-JACK-5521-F` pigtail polarity before wiring to `J1` (center pin = +12 V to `J1.1`, barrel sleeve = GND to `J1.2`).
2. Reverse-polarity check: briefly apply +12 V reversed via a 200 mA current-limited bench supply. Pass: **current < 1 mA**, protected `+12V` stays **<= 0.1 V**.
3. Normal 12 V supply (`GST25A12-P1J` or bench 12.0 V / 2 A limit):
   - Idle `+12V` protected rail: **11.40–12.60 V** (target ~12.0 V).
   - `+5V` regulated rail: **4.85–5.15 V**.
   - Idle current: **15–45 mA**.
4. Loaded rail check: attach a 12 Ω 20 W dummy load (1.0 A = 12 W) across `J2`. Pass: protected `+12V` remains **11.40–12.60 V** (expected ~11.77 V) for 60 s; PTC fuse `F1` does not trip; `Q1` and `AP63205WU-7` remain **< 55 °C**.

## 3. Normal Level Control Cycle (12 L Reservoir + Bucket)
1. **Start full (>= 85%):** Fill reservoir to 88% (above 85% high switch, safely below 90% overflow switch). Power on. Pass: after 0.5 s boot grace, pump stays **OFF**, buzzer **OFF**, LED blinks ~1 Hz.
2. **Low trigger (<= 40%):** Drain reservoir below 4.8 L (`low_switch` closes). Pass: after 150 ms debounce, pump turns **ON** and fills reservoir smoothly.
3. **High shutoff (>= 85%):** Let pump fill to 10.2 L (`high_switch` closes). Pass: pump stops **immediately**, water remains well below 95% (11.4 L), buzzer stays **OFF**.
4. **Anti-short-cycle dwell:** Rapidly bounce `low_switch` open/closed right after stop. Pass: pump does **not** restart for at least **2.0 s**.
5. **Refill cycle:** Drain reservoir below 40% again after >= 2 s. Pass: pump restarts and stops cleanly at 85%.

## 4. Fault Trip, Fail-Safe Broken Wire & Latch Checks
1. **Bucket dry (`dry_switch`):** While pump is running, lift water away from / drop `dry_switch` so contact opens. Pass:
   - Pump stops **immediately** (raw inhibit).
   - After 150 ms debounce, buzzer sounds continuously and status LED blinks at ~5 Hz.
   - Refilling bucket (reclosing `dry_switch`) **must NOT** auto-restart the pump or silence the buzzer (latched!).
   - Press `SW1` (reset) while bucket is still dry → fault **must NOT** clear.
   - Refill bucket and hold `SW1` >= 150 ms → fault clears, buzzer stops, normal operation resumes.
2. **Stuck level switch / near-overflow (`overflow_switch`):** Disconnect `high_switch` (simulating stuck-open) while tank is low so pump runs past 85%. When water reaches 90% (`overflow_switch` opens): Pass:
   - Pump stops **immediately** before reaching 95% (11.4 L).
   - After 150 ms debounce, buzzer sounds continuously and fault latches.
   - Dropping water below 90% alone does **not** clear the latch; reset works only once below 90% and `SW1` held >= 150 ms.
3. **Contradictory switch fault:** Hold both `low_switch` and `high_switch` closed to GND simultaneously for >= 200 ms. Pass: pump stops immediately, buzzer sounds, `FAULT: SWITCH_CONFLICT` latches.
4. **Broken-wire fail-safe check:**
   - Unplug `J6` (`dry_switch`). Pass: immediate pump stop + buzzer latch (fail-safe!).
   - Unplug `J7` (`overflow_switch`). Pass: immediate pump stop + buzzer latch (fail-safe!).
   - Brief wave-splash check: open `J6` or `J7` for **< 100 ms** while pump runs. Pass: pump stops immediately during the glitch, buzzer does **not** false-latch (debounce = 150 ms).
5. **Power-cut restart check:** While tank is at 88% (high active, low inactive, safely below 90% overflow switch), remove 12 V for 5 s and restore. Pass: pump remains **OFF** on restart (does not dump water or trigger false fault).
6. **Wet balcony inspection:** Splash mist around the PETG drip hood (not directly inside bottom opening) for 10 s. Pass: PCB stays dry, zero false resets or false pump starts.
