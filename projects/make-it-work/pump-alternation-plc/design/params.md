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
| `tank_precharge_bar` | `2.2 bar` (`220 kPa`) | 100 L diaphragm tank air valve | With header drained to `0 bar`, check/adjust air-side nitrogen/air charge via Schrader valve using calibrated gauge (`1.0–4.0 bar` valid; `2.2 bar` optimal for `3.0–4.5 bar` operation and 60 s motor-start limit). |
| `MPCB1–MPCB3` trip dial | `8.5 A` | Front dial on each `MR-32S-10A` | Set rotary FLA dial to `8.5 A` matching motor nameplate (`2.2 kW, 220 V 3Φ`). |

## 3. PLC Program Constants (`plc/main.st`)

To adjust any control constant below, edit the corresponding value in `plc/main.st` in ISPSoft and download to the PLC.

| Constant / Timer | Default | Units | Function |
| :--- | :--- | :--- | :--- |
| Cyclic scan `main_task` | `T#20ms` | ms | Fixed execution period (`50 Hz` scan). |
| Sensor zero offset | `200` counts (`1.00 V`) | counts | `4 mA` (`0 bar`) reading across `250 Ω` resistor. |
| Sensor span slope | `80.0` counts/bar (`0.40 V/bar`) | counts/bar | `0–10 bar` (`4–20 mA` -> `1.00–5.00 V` = `200–1000` counts). |
| Sensor fault low / high | `< 150` / `> 1050` counts | counts | Detects broken wire (`0 V` / `< 3 mA`) or transmitter high failure (`> 21 mA`, `22 mA = 5.5 V = 1100` counts). |
| Sensor fault debounce / clear | `T#300ms` / `T#1000ms` | ms | Stops all pumps within `0.3 s` of sensor failure (`< 2 s` spec). |
| Low-water trip / recovery | `T#100ms` / `T#3500ms` | ms | Stops pumps within `0.1 s` on low level; ignores `0.3 s` wave bounces for `3.0 s` by requiring `3.5 s` continuous water-OK before auto-restart. |
| MPCB trip / reset debounce | `T#100ms` / `T#500ms` | ms | Marks pump tripped on `MPCB` aux contact open; clears after manual reset. |
| Pump start stagger (`t_stagger`) | `T#2200ms` | ms | Enforces `> 2.0 s` gap between any two pump starts (limits inrush current). |
| Pump restart cooldown (`t_lock_1..3`) | `T#61s` | s | Soft `> 60 s` minimum interval between starts of the same pump (`<= 60 starts/hour` in steady cycling); overridden using longest-cooled pump (`since_start_1..3`) only if all healthy stopped pumps are in cooldown and pressure falls below `p_set - 0.45 bar`; cleared on PLC cold restart. |
| Pump stop stagger (`t_stop_gap`) | `T#400ms` | ms | Prevents simultaneous drop-out during normal step-down (longest-running pump stops first, FIFO). |
| Stage 1 / 2 / 3 Cut-In (`p_on_1..3`) | `p_set - 0.35`, `-0.50`, `-0.62` | bar | Brings in lead, lag-1, and lag-2 pumps as pressure falls (lag additions inhibited while pressure is already rising cleanly). |
| Stage 3 / 2 / 1 Cut-Out (`p_off_3..1`) | `min(p_set + 0.25, 4.65)`, `min(+0.35, 4.70)`, `min(+0.45, 4.75)` | bar | Steps pumps off in FIFO order so all three share starts and run-hours evenly. |
| Emergency overpressure (`p_emerg_hi`) | `min(p_set + 0.65, 4.85)` | bar | Stops all pumps immediately to guarantee header never exceeds `p_set + 0.8 bar` or `5.0 bar`. |
