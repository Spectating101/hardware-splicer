# Parameters & Serial Command Reference (`params.md`)

## 1. Serial Port Configuration & Persistence

- **Port:** UART0 (USB / RS-485/TTL bridge on ATmega2560), **9600 baud, 8N1**, newline-terminated (`\n` or `\r\n`), case-insensitive.
- **Persistence (EEPROM):** All load setpoints, process targets, and safety limits are stored in a CRC-32-protected `Params` struct at EEPROM address `0` (`magic = 0x48324B31`, `"H2K1"`). Any change via `SET LOAD` or `SET <PARAM>` is written immediately via `EEPROM.put()` (wear-levelled per byte) and automatically restored across power cuts. On power-up, the controller always boots into `IDLE` (rectifier disabled) and waits for `START`.

---

## 2. Serial Commands

| Command | Response | Behaviour |
|---|---|---|
| `START` | `STARTING` (or `FAULT CANNOT START`) | Starts pre-start N2 purge and run if `state == IDLE` (or already running/purging), door `stop_button` (`D30`) is not active, all 4–20 mA transmitters (`A0–A6`) are valid (`0.60–5.50 V`), `level` is in `40–80%`, `low_low_level` is `HIGH`, and no active fault exists. Also triggered by pressing the door `START` pushbutton (`D29`). |
| `STOP` | `STOPPING` | Initiates ordered shutdown: ramps current to `0%` at `<= RAMP` (1.9%/s), disables rectifier, depressurises both sides together at `<= DEPRESS_RATE` (0.30 bar/s), and runs `3.0 s` post-stop N2 purge. Also triggered by pressing the door `STOP` pushbutton (`D30`). |
| `SET LOAD <0-100>` | `LOAD <n>` | Sets target load percentage (`0–100%` of 200 A = `0–200 A`), clamps to `[MIN_LOAD, 100]` (`[30, 100]` by default), replies with the clamped load `LOAD <n>`, and saves to EEPROM. Accepted while `IDLE` or `RUNNING`. |
| `SET <KEY> <VAL>` | `OK <KEY> <VAL>` (or `ERR ...`) | Adjusts a configurable parameter (see table below), clamps to safe engineering bounds, and saves to EEPROM. |
| `GET` | `PARAMS LOAD=... RAMP=... ...` | Prints all stored parameters and setpoints. |
| `STATUS` | `STATUS state=... load=... cur=... ...` | Prints live state machine index, setpoint, actual current %, temperature, H2/O2 pressures, level, concentration, H2 LEL, HTO, flow status, and fault bitmask. |
| `RESET` | `RESET OK` (or `FAULT ACTIVE`) | Clears latched fault flags and turns off `alarm` if `state` is `IDLE` or `FAULT_LOCKOUT` and all sensors (`h2_detector`, `hto`, `temperature`, `low_low_level`) are currently safe. |

---

## 3. Stored Parameters & Client Adjustment Table

| Parameter Key (`SET`) | Firmware Field | Default | Allowed Range | Unit | Purpose & Per-Customer Adjustment Notes |
|---|---|---|---|---|---|
| `LOAD` (`SET LOAD <n>`) | `targetLoadPct` | `100.0` | `0–100` | % (200 A) | Target stack current percentage (`100% ≈ 1.0 Nm³/h`). While running, held at `>= MIN_LOAD` (`30%`) so H2-in-O2 remains `< 2%`. |
| `MIN_LOAD` | `minLoadPct` | `30.0` | `25.0–50.0` | % (200 A) | Minimum steady running current floor (`30% = 60 A`) preventing excessive diaphragm H2 crossover at low load. |
| `RAMP` | `rampRatePctPerS` | `1.9` | `0.2–1.9` | %/s | Current ramp rate up and down. Hard-capped below the `2.0%/s` diaphragm/rectifier limit. |
| `TEMP_TARGET` | `tempTarget` | `68.0` | `55.0–75.0` | °C | Cooling water hysteresis midpoint (`ON >= +2.0 °C`, `OFF <= -2.0 °C`, `>= 12.5 s` min dwell, `<= 5` cycles/min). |
| `TEMP_EMERG` | `tempEmergency` | `79.0` | `70.0–83.0` | °C | Software over-temperature emergency trip (hardware thermostat `TSW1` trips at `85 °C`; stack must never reach `85 °C`). |
| `PRESS_TARGET` | `pressTarget` | `8.0` | `5.0–8.5` | bar(g) | H2 separator delivery pressure held by `h2_outlet` (`8 ± 0.5 bar`). Lower if a customer requires reduced delivery pressure above the `4 bar` line. |
| `DEPRESS_RATE` | `depressRate` | `0.30` | `0.05–0.45` | bar/s | Controlled depressurisation ramp rate for `STOP` and emergency shutdowns. Kept below `0.50 bar/s` to prevent KOH foaming. |
| `LEVEL_LOW` | `levelLow` | `49.5` | `40.0–70.0` | % | H2 separator level at which the DI water make-up pump turns ON. Keep near `50%` so KOH stays in `28–33 wt%`. |
| `LEVEL_HIGH` | `levelHigh` | `53.5` | `45.0–80.0` | % | H2 separator level at which the DI water make-up pump turns OFF. |
| `H2_LEL_MAX` | `h2LelMax` | `25.0` | `5.0–25.0` | % LEL | Enclosure H2 leak emergency trip threshold (never raise above `25% LEL`). |
| `HTO_MAX` | `htoMax` | `1.50` | `0.50–3.00` | vol% | Hydrogen-in-oxygen (`hto`) emergency trip threshold (H2 LEL in O2 is 4.0 vol%). |

### Fixed Safety & Process Constants (Firmware Compile-Time)

| Constant | Value | Reason |
|---|---|---|
| `coldTempThresh` / `coldLoadCapPct` | `50.5 °C` / `49.5%` | Enforces `<= 50%` current while stack is below `50 °C`. |
| `pressMax` | `9.5 bar(g)` | Software overpressure emergency trip before `10 bar` mechanical relief valves. |
| `levelMinStart` / `levelMaxStart` | `40.0%` / `80.0%` | Allowed H2 separator level band for `START`. |
| `concMin` / `concMax` | `28.0 wt%` / `33.0 wt%` | KOH concentration alarm band (1 s debounce). |
| Pre-start / post-stop N2 purge | `48.0 s` / `3.0 s` | Sweeps gas spaces to `< 1%` air before rectifier enable (`START`) and clears residual gas after depressurisation (`STOP` / fault). |
| 4–20 mA wire-break / short fault | `< 0.60 V` or `> 5.50 V` (`100 ms`) | Detects open loop (`0 mA`) or short on `A0–A6` transmitters; blocks `START`/`RESET` and triggers immediate emergency shutdown. |
| Cooling solenoid dwell | `12.5 s` min ON/OFF (`66–70 °C`) | Bang-bang ON/OFF control with `4 °C` hysteresis (`<= 5` operations/min, limit `<= 6`). |
| Flow switch supervision (`flow_ok`) | `6.0 s` start timeout / `1.0 s` run trip | Verifies KOH circulation flow before enabling rectifier and trips immediately on flow loss. |
| Max make-up pump run / cooldown | `55 s` / `10 s` | Guarantees pump never runs `> 60 s` continuously. |
| No-water fault detection | `-0.6%` drop (after `1.5 s`) or `< +0.3%` rise over `7 s` | Detects dry/blocked water make-up and shuts down before reaching `25%` low-low float switch. |
| Differential pressure guard | `|P_H2 - P_O2| <= 0.30 bar` | `o2_vent` tracks `P_H2`; `h2_vent` trims above `+0.08 bar` diff during pressurisation. |
