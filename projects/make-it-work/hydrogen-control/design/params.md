# Parameters & Serial Command Reference (`params.md`)

## 1. Serial Port Configuration & Persistence

- **Port:** UART0 (USB / RS-485/TTL bridge on ATmega2560), **9600 baud, 8N1**, newline-terminated (`\n` or `\r\n`), case-insensitive.
- **Persistence (EEPROM):** All load setpoints, process targets, and safety limits are stored in a CRC-32-protected `Params` struct at EEPROM address `0` (`magic = 0x48324B31`, `"H2K1"`). Any change via `SET LOAD` or `SET <PARAM>` is written immediately via `EEPROM.put()` (wear-levelled per byte) and automatically restored across power cuts. On power-up, the controller always boots into `IDLE` (rectifier disabled) and waits for `START`.

---

## 2. Serial Commands

| Command | Response | Behaviour |
|---|---|---|
| `START` | `STARTING` (or `FAULT CANNOT START`) | Starts run if `state == IDLE` (or already running), `level` is in `40–80%`, `low_low_level` is `HIGH`, and no active fault exists. |
| `STOP` | `STOPPING` | Initiates ordered shutdown: ramps current to `0%` at `<= RAMP` (1.8%/s), disables rectifier, then depressurises both sides together at `<= DEPRESS_RATE` (0.30 bar/s). |
| `SET LOAD <0-100>` | `LOAD <n>` | Sets target load percentage (`0–100%` of 200 A = `0–200 A`), clamps to `[0, 100]`, saves to EEPROM. Accepted while `IDLE` or `RUNNING`. |
| `SET <KEY> <VAL>` | `OK <KEY> <VAL>` (or `ERR ...`) | Adjusts a configurable parameter (see table below), clamps to safe engineering bounds, and saves to EEPROM. |
| `GET` | `PARAMS LOAD=... RAMP=... ...` | Prints all stored parameters and setpoints. |
| `STATUS` | `STATUS state=... load=... cur=... ...` | Prints live state machine index, setpoint, actual current %, temperature, H2/O2 pressures, level, concentration, H2 LEL, and fault bitmask. |
| `RESET` | `RESET OK` (or `FAULT ACTIVE`) | Clears latched fault flags and turns off `alarm` if `state` is `IDLE` or `FAULT_LOCKOUT` and all sensors are currently safe. |

---

## 3. Stored Parameters & Client Adjustment Table

| Parameter Key (`SET`) | Firmware Field | Default | Allowed Range | Unit | Purpose & Per-Customer Adjustment Notes |
|---|---|---|---|---|---|
| `LOAD` (`SET LOAD <n>`) | `targetLoadPct` | `100.0` | `0–100` | % (200 A) | Target stack current percentage. Adjust per customer hydrogen flow demand (`100% ≈ 1.0 Nm³/h`). |
| `RAMP` | `rampRatePctPerS` | `1.8` | `0.2–1.9` | %/s | Current ramp rate up and down. Hard-capped below the `2.0%/s` diaphragm/rectifier limit. |
| `TEMP_TARGET` | `tempTarget` | `68.0` | `55.0–75.0` | °C | Cooling water PI setpoint (cooling remains `0%` below `64.0 °C`). Increase toward `72 °C` for higher efficiency or lower to `62 °C` in hot climates. |
| `TEMP_EMERG` | `tempEmergency` | `79.0` | `70.0–83.0` | °C | Software over-temperature emergency trip (hardware thermostat `TSW1` trips at `85 °C`; stack must never reach `85 °C`). |
| `PRESS_TARGET` | `pressTarget` | `8.0` | `5.0–8.5` | bar(g) | H2 separator delivery pressure held by `h2_outlet` (`8 ± 0.5 bar`). Lower if a customer requires reduced delivery pressure above the `4 bar` line. |
| `DEPRESS_RATE` | `depressRate` | `0.30` | `0.05–0.45` | bar/s | Controlled depressurisation ramp rate for `STOP` and emergency shutdowns. Kept below `0.50 bar/s` to prevent KOH foaming. |
| `LEVEL_LOW` | `levelLow` | `49.5` | `40.0–70.0` | % | H2 separator level at which the DI water make-up pump turns ON. Keep near `50%` so KOH stays in `28–33 wt%`. |
| `LEVEL_HIGH` | `levelHigh` | `53.5` | `45.0–80.0` | % | H2 separator level at which the DI water make-up pump turns OFF. |
| `H2_LEL_MAX` | `h2LelMax` | `25.0` | `5.0–25.0` | % LEL | Enclosure H2 leak emergency trip threshold (never raise above `25% LEL`). |

### Fixed Safety & Process Constants (Firmware Compile-Time)

| Constant | Value | Reason |
|---|---|---|
| `coldTempThresh` / `coldLoadCapPct` | `50.5 °C` / `49.5%` | Enforces `<= 50%` current while stack is below `50 °C`. |
| `pressMax` | `9.5 bar(g)` | Software overpressure emergency trip before `10 bar` mechanical relief valves. |
| `levelMinStart` / `levelMaxStart` | `40.0%` / `80.0%` | Allowed H2 separator level band for `START`. |
| `concMin` / `concMax` | `28.0 wt%` / `33.0 wt%` | KOH concentration alarm band (1 s debounce). |
| Max make-up pump run / cooldown | `55 s` / `10 s` | Guarantees pump never runs `> 60 s` continuously. |
| No-water fault detection | `-0.6%` drop (after `1.5 s`) or `< +0.3%` rise over `7 s` | Detects dry/blocked water make-up and shuts down before reaching `25%` low-low float switch. |
| Differential pressure guard | `|P_H2 - P_O2| <= 0.30 bar` | `o2_vent` tracks `P_H2`; `h2_vent` trims above `+0.08 bar` diff during pressurisation. |
