# Controller Parameters & Serial Interface Reference

## 1. USB Serial Interface

- **Port**: Controllino MINI USB-B port (CH340/FTDI virtual COM port)
- **Settings**: `115200` baud, `8` data bits, no parity, `1` stop bit (`8N1`)
- **Line Termination**: One command per line, terminated by `\n` (LF) or `\r\n` (CRLF). Leading/trailing spaces are ignored; commands are case-insensitive.

### Commands

| Command | Argument / Range | Response | Behavior |
| :--- | :--- | :--- | :--- |
| `SET P <bar>` | `2.00` to `4.50` bar | `P <bar>` (two decimals, e.g. `SET P 3.0` → `P 3.00`) | Updates header pressure setpoint, saves to EEPROM (persists across power cuts), and returns confirmed setpoint. Returns `ERR` if out of range or malformed. |
| `GET P` | None | `P <bar>` (two decimals, e.g. `P 4.00`) | Returns active pressure setpoint without modifying EEPROM. |
| `STATUS` | None | `P <meas> SET <set> RUN <mask> TRIP <mask> LVL <0/1> SENS <0/1> ALM <0/1>` | Prints live measured pressure (bar), setpoint (bar), 3-bit pump run bitmask (`1=P1, 2=P2, 4=P3`), 3-bit breaker trip bitmask, level OK flag (`1=OK, 0=Low`), sensor OK flag (`1=OK, 0=Fault`), and alarm state (`1=Active`). |

---

## 2. Configurable & Stored Parameters

| Parameter | Symbol / Location | Default | Allowed Range | Storage | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Set Pressure | `setpointBar` | `4.00 bar` | `2.00 – 4.50 bar` | EEPROM (addr `0`, magic `0xA55A` + checksum) | Target header pressure (`P_set`). Retained across power loss. |
| Tank Precharge | `tank_precharge_bar` (commissioning) | `2.4 bar` | `1.0 – 4.0 bar` | Air bladder (manual gauge) | Nitrogen/air precharge of the 100 L diaphragm tank set with water drained to 0 bar. |

---

## 3. Fixed Control & Protection Parameters (`pump_ctrl.ino`)

### Pressure Staging Thresholds

All thresholds scale automatically relative to `P_set` and are hard-capped below the `5.0 bar` absolute pressure limit:

| Stage Transition | Condition | Value at `P_set = 4.00 bar` | Value at `P_set = 3.00 bar` |
| :--- | :--- | :--- | :--- |
| `0 → 1` pump start | `P <= P_set - 0.35` | `3.65 bar` | `2.65 bar` |
| `1 → 2` pumps start | `P <= P_set - 0.45` and `ΔP_1.5s < 0.030 bar` | `3.55 bar` | `2.55 bar` |
| `2 → 3` pumps start | `P <= P_set - 0.50` and `ΔP_1.5s < 0.030 bar` | `3.50 bar` | `2.50 bar` |
| `3 → 2` pumps stop | `P >= min(P_set + 0.35, 4.75)` | `4.35 bar` | `3.35 bar` |
| `2 → 1` pump stop | `P >= min(P_set + 0.42, 4.80)` | `4.42 bar` | `3.42 bar` |
| `1 → 0` pump stop | `P >= min(P_set + 0.50, 4.85)` | `4.50 bar` | `3.50 bar` |
| Emergency all-off | `P >= min(P_set + 0.65, 4.90)` | `4.65 bar` | `3.65 bar` |

### Timing, Alternation & Fault Parameters

| Parameter | Value | Purpose |
| :--- | :--- | :--- |
| `CONTROL_TICK_MS` | `10 ms` | Sensor sampling & state machine evaluation interval (4-sample ADC average). |
| `MIN_START_GAP_MS` | `2300 ms` | Minimum delay between any two pump starts (prevents overlapping 51 A inrush). |
| `MIN_RESTART_MS` | `62000 ms` | Minimum time from a pump's last start before that same pump may start again (<= 60 starts/hr). |
| `MIN_STOP_GAP_MS` | `200 ms` | Minimum stagger between successive stage-down pump stops. |
| `STAGE_UP_MIN_DP_BAR` | `0.030 bar` / `1.5 s` (`DP_SAMPLE_MS = 100 ms`, `DP_BUF_LEN = 16`) | Stage-up (`1→2`, `2→3`) only adds a pump when pressure is falling or rising slower than `0.020 bar/s`, preventing unnecessary multi-pump starts during cold-start tank fill. |
| Lead Pump Selection | Lowest `startCount[i]` (tie-break round-robin `nextLeadIdx`) | Ensures equal wear across all healthy pumps; rotates lead pump every cycle. |
| Lag Pump Stop Selection | Earliest `lastStartMs[i]` | Stops the pump that has been running longest so it is ready for restart first. |
| `FAULT_DEBOUNCE_MS` | `100 ms` | Debounce window to latch MPCB trip, low water, or sensor wire break (well within 2 s limit). |
| `CLEAR_DEBOUNCE_MS` | `500 ms` | Stable recovery window before auto-restarting after water returns or sensor reconnects. |
| `TRIP_CLEAR_MS` | `1000 ms` | Continuous `HIGH` on `healthy[i]` required after manual MPCB reset before pump re-enters rotation. |
| `ADC_VREF` | `26.40 V` | Controllino MINI 24 V supply analog terminal full-scale voltage (`1023` ADC counts). |
| `SENSOR_VOLTS_0BAR` | `0.96 V` | Analog pin `A0` voltage at `0.00 bar` (`4 mA` across `240 Ω` shunt). |
| `SENSOR_VOLTS_PER_BAR` | `0.64 V/bar` | Analog pin `A0` slope (`0.96 – 4.80 V` for `0 – 6 bar` across `240 Ω` shunt). |
| `SENSOR_WIRE_BREAK_V` | `< 0.48 V` | Voltage threshold (`< 2.0 mA`) indicating open pressure-sensor loop; stops all pumps and lights alarm (restores `>= 0.65 V`). |
| `SENSOR_HIGH_FAULT_V` | `> 5.00 V` | Voltage threshold (`> 20.83 mA`) indicating high/over-range transmitter failure (e.g. `22 mA` = `5.28 V`); stops all pumps and lights alarm (restores `<= 4.88 V`). |
