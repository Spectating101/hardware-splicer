# Control Parameters, Memory Words, and Operator Settings

## 1. HMI & Memory Words (Retained Across Power Cuts)

On the **Delta DVP20EX200R**, the hardware-latched register ranges are fixed (`D408–D599` and `D2000–D3919`), so `%MW408` (`D408`) and `%MW409` (`D409`) are used directly so user settings survive power cuts.

| Symbol | Address | Default | Range | Description & How to Change |
| :--- | :--- | :--- | :--- | :--- |
| `hmi_set_p` | `%MW408` (`D408`) | `0` (not set -> uses `400`) | `200–450` (or `0`) | **Target Header Pressure** in centibar (`200 = 2.0 bar`, `400 = 4.0 bar`, `450 = 4.5 bar`). Changed on the door touch panel (`DOP-103BQ`) numeric entry box. Value `0` on initial power-up selects the `4.0 bar` (`400`) factory default. Out-of-range non-zero values are clamped to `[200, 450]`. |
| `hmi_use_p` | `%MW409` (`D409`) | `400` (`4.0 bar`) | `200–450` | **Active Set Pressure in Use** in centibar. Updated every scan by the PLC and displayed read-only on the HMI so the operator can verify the clamped setpoint actually running. |

## 2. Commissioning & Mechanical Parameters

| Parameter | Value | Where Set | How to Adjust |
| :--- | :--- | :--- | :--- |
| `tank_precharge_bar` | `1.5 bar` (`150 kPa`) | 100 L diaphragm tank air valve | With header drained to `0 bar`, check/adjust air-side nitrogen/air charge via Schrader valve using calibrated gauge (`1.0–4.0 bar` valid; `1.5 bar` ensures the tank remains active even at the lowest `2.0 bar` setpoint where Stage-1 cut-in is `1.65 bar`, while maintaining full cycling buffer up to `4.5 bar`). |
| `MPCB1–MPCB3` trip dial | `8.5 A` | Front dial on each `MR-32S 10A` | Set rotary FLA dial to `8.5 A` matching motor nameplate (`2.2 kW, 220 V 3Φ`). |

## 3. PLC Program Constants (`plc/main.st`)

To adjust any control constant below, edit the corresponding value in `plc/main.st` in ISPSoft and download to the PLC.

| Constant / Timer | Default | Units | Function |
| :--- | :--- | :--- | :--- |
| Cyclic scan `main_task` | `T#20ms` | ms | Fixed execution period (`50 Hz` scan). |
| Power-up grace (`t_powerup`) | `T#500ms` | ms | Suppresses false sensor-fault alarm latching while transmitter stabilizes at power-up (starts remain inhibited while reading is out of range). |
| Sensor zero offset | `200` counts (`1.00 V`) | counts | `4 mA` (`0 bar`) reading across `250 Ω` resistor. |
| Sensor span slope | `80.0` counts/bar (`0.40 V/bar`) | counts/bar | `0–10 bar` (`4–20 mA` -> `1.00–5.00 V` = `200–1000` counts). |
| Sensor fault low / high | `< 180` / `> 1025` counts | counts | NAMUR NE43 limits: detects broken wire (`0 V` / `< 3.6 mA`) or transmitter high failure (`> 20.5 mA`; `22 mA = 5.5 V = 1100` counts). Actions gate immediately on valid reading; alarm latches after debounce. |
| Sensor fault debounce / clear | `T#300ms` / `T#1000ms` | ms | Stops all pumps within `0.3 s` of sustained sensor failure (`< 2 s` spec) and lights alarm. |
| Low-water trip / recovery | `T#100ms` / `T#3500ms` | ms | Stops pumps within `0.1 s` on low level; ignores `0.3 s` wave bounces for `3.0 s` by requiring `3.5 s` continuous water-OK before auto-restart. |
| MPCB trip / reset debounce | `T#100ms` / `T#500ms` | ms | Marks pump tripped on `MPCB` aux contact open; clears after manual reset. |
| Pump start stagger (`t_stagger`) | `T#2060ms` | ms | Enforces `> 2.0 s` gap between any two pump starts (limits inrush current). |
| Pump restart cooldown (`t_lock_1..3`) | `T#60100ms` | ms | Strict `> 60 s` minimum interval between starts of the same pump (`<= 60 starts/hour`), with no override; cleared only on PLC cold restart after a power cut. |
| Pump stop stagger (`t_stop_gap`) | `T#160ms` | ms | Avoids simultaneous contactor drop-out during normal step-down (longest-running pump stops first, FIFO) while shedding quickly on sudden demand drop. |
| Lead alternation (`lead_idx`) | `0 -> 1 -> 2 -> 0` | index | Advances once per start from idle (`run_cnt = 0`), not on lag starts, ensuring even first-start rotation across multi-pump spells. |
| Stage 1 Cut-In (`p_on_1`) | `max(1.65, p_set - 0.50)` | bar | Brings in lead pump (`1.65 bar` at `2.0 bar` set, keeping above `1.5 bar` precharge; `3.50 bar` at `4.0 bar`; `4.00 bar` at `4.5 bar`); pre-empts at `p_set` if `dp_1s <= -0.25 bar/s` or `p_set - 0.15` if `dp_1s <= -0.18 bar/s`. |
| Stage 2 / 3 Cut-In (`p_on_2`, `p_on_3`) | `max(1.50, p_on_1 - 0.08)`, `max(1.40, p_on_2 - 0.08)` | bar | Brings in lag-1 and lag-2 pumps if pressure is not rising cleanly (`dp_1s < dp_req`, where `dp_req` is `max(0.030, 0.0018*(p_bar+1)^2)` normally, `clamp(0.0028*(p_bar+1)^2, 0.038, 0.060)` during the `25 s` initial fill `t_boot`, and `clamp((p_set - 0.80 - p_bar)/2.5, 0.070, 0.300)` capped at `0.075` when `run_cnt >= 2` under `p_set - 0.80` after `25 s`, or `t_assist = 12 s` backup when `dp_1s < 0.075`). |
| Stage 3 / 2 / 1 Cut-Out (`p_off_3..1`) | `min(p_set + 0.22, 4.60)`, `min(+0.42, 4.70)`, `min(+0.56, 4.90)` | bar | Steps pumps off in FIFO order; if no idle healthy pump has cleared its 60.1 s cooldown, last pump holds up to `p_emerg_hi`. |
| Emergency overpressure (`p_emerg_hi`) | `min(p_set + 0.75, 4.94)` | bar | Stops all pumps immediately to guarantee header never exceeds `p_set + 0.8 bar` or `5.0 bar` even on sudden demand stop. |
