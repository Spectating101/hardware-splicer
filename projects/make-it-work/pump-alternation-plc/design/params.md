# Control Parameters, Memory Words, and Operator Settings

## 1. HMI & Memory Words (Retained Across Power Cuts)

On the **Delta AS218RX-A**, the default latched register range in HWCONFIG is **`D20000–D23999`**, so `%MW20000` (`D20000`) and `%MW20001` (`D20001`) are used so user settings survive power cuts.

| Symbol | Address | Default | Range | Description & How to Change |
| :--- | :--- | :--- | :--- | :--- |
| `hmi_set_p` | `%MW20000` (`D20000`) | `0` (not set -> uses `400`) | `200–450` (or `0`) | **Target Header Pressure** in centibar (`200 = 2.0 bar`, `400 = 4.0 bar`, `450 = 4.5 bar`). Changed on the door touch panel (`DOP-103BQ`) numeric entry box. Value `0` on initial power-up selects the `4.0 bar` (`400`) factory default. Out-of-range non-zero values are clamped to `[200, 450]`. |
| `hmi_use_p` | `%MW20001` (`D20001`) | `400` (`4.0 bar`) | `200–450` | **Active Set Pressure in Use** in centibar. Updated every scan by the PLC and displayed read-only on the HMI so the operator can verify the clamped setpoint actually running. |

## 2. Commissioning & Mechanical Parameters

| Parameter | Value | Where Set | How to Adjust |
| :--- | :--- | :--- | :--- |
| `tank_precharge_bar` | `1.5 bar` (`150 kPa`) | 100 L diaphragm tank air valve | With header drained to `0 bar`, check/adjust air-side nitrogen/air charge via Schrader valve using calibrated gauge (`1.0–4.0 bar` valid; `1.5 bar` supports the full `2.0–4.5 bar` setpoint range and 60 s motor-start limit). |
| `MPCB1–MPCB3` trip dial | `8.5 A` | Front dial on each `MR-32S-10A` | Set rotary FLA dial to `8.5 A` matching motor nameplate (`2.2 kW, 220 V 3Φ`). |

## 3. PLC Program Constants (`plc/main.st`)

To adjust any control constant below, edit the corresponding value in `plc/main.st` in ISPSoft and download to the PLC.

| Constant / Timer | Default | Units | Function |
| :--- | :--- | :--- | :--- |
| Cyclic scan `main_task` | `T#20ms` | ms | Fixed execution period (`50 Hz` scan). |
| Sensor zero offset | `200` counts (`1.00 V`) | counts | `4 mA` (`0 bar`) reading across `250 Ω` resistor. |
| Sensor span slope | `80.0` counts/bar (`0.40 V/bar`) | counts/bar | `0–10 bar` (`4–20 mA` -> `1.00–5.00 V` = `200–1000` counts). |
| Sensor fault low / high | `< 180` / `> 1040` counts | counts | Detects broken wire (`0 V` / `< 3.6 mA`) or transmitter high failure (`> 20.8 mA`, `22 mA = 5.5 V = 1100` counts). |
| Sensor fault debounce / clear | `T#200ms` (after `T#500ms` boot grace) / `T#1000ms` | ms | Stops all pumps within `0.2 s` of confirmed sensor failure (`< 2 s` spec); new pump starts are blocked immediately on any out-of-range or `> 0.25 bar/scan` step-jump reading, plus `T#100ms` valid low-pressure confirmation (`t_start_ok`). |
| Low-water trip / recovery | `T#100ms` / `T#1200ms` | ms | Stops pumps within `0.1 s` on low level; ignores `0.3 s` wave bounces for `3.0 s` by requiring `1.2 s` continuous water-OK before auto-restart (`< 5 s` total alarm recovery). |
| MPCB trip / reset debounce | `T#100ms` / `T#500ms` | ms | Marks pump tripped on `MPCB` aux contact open; clears after manual reset. |
| Pump start stagger (`t_stagger`) | `T#2200ms` | ms | Enforces `> 2.0 s` gap between any two pump starts (limits inrush current). |
| Pump restart cooldown (`t_lock_1..3`) | `T#60200ms` | ms | Strict `> 60 s` minimum interval between starts of the same pump (`<= 60 starts/hour`, never overridden); cleared on PLC cold restart. |
| Pump stop stagger (`t_stop_gap`) | `T#400ms` | ms | Prevents simultaneous drop-out during normal step-down (longest-running pump stops first, FIFO). |
| Stage 1 / 2 / 3 Cut-In (`p_on_1..3`) | `min(p_set - 0.43, p_off_1 - 1.04)`, `max(p_on_1 - 0.14, p_set - 0.72)`, `max(p_on_1 - 0.24, p_set - 0.75)` | bar | Brings in lead, lag-1, and lag-2 pumps as pressure falls (`lead_idx` advances only when starting the first pump from all-off; lag additions inhibited while pressure is rising cleanly). |
| Stage 3 / 2 / 1 Cut-Out (`p_off_3..1`) | `min(p_set + 0.30, 4.70)`, `min(+0.48, 4.80)`, `min(+0.64, 4.85)` | bar | Steps pumps off in FIFO order so all three share starts and run-hours evenly. |
| Emergency overpressure (`p_emerg_hi`) | `min(p_set + 0.68, 4.88)` | bar | Stops all pumps immediately to guarantee header never exceeds `p_set + 0.8 bar` or `5.0 bar`. |
