# PLC I/O & HMI Address List

- **PLC CPU**: Delta `DVP20EX200R` (catalog ID `delta_dvp20ex200r`; 100–240 VAC supply, 8 DI 24 VDC, 6 DO relay, 4 AI 12-bit, 2 AO 12-bit)
- **Expansion Module #1**: Delta `DVP06XA-E2` (catalog ID `delta_dvp06xa_e2`; 24 VDC supply, 4 AI 14-bit, 2 AO 14-bit)
- **Program**: `plc/main.st` (IEC 61131-3 Structured Text, 20 ms cyclic task)

## 1. Digital Inputs (`24 VDC`, Sink/Source)

| IEC Address | PLC Terminal | Signal Name | Device / Field Sensor | Logic State |
| :--- | :--- | :--- | :--- | :--- |
| `%IX0.0` | `X0` (DVP20EX200R) | `low_low_level` | H2 Separator Low-Low Float Switch | `TRUE` while level > 25% |
| `%IX0.1` | `X1` (DVP20EX200R) | `flow_ok` | Electrolyte Loop Flow Switch | `TRUE` while electrolyte flows |
| `%IX0.2` | `X2` (DVP20EX200R) | `start_button` | Door Green Start Pushbutton (NO) | `TRUE` while pressed |
| `%IX0.3` | `X3` (DVP20EX200R) | `stop_button` | Door Red Stop Pushbutton (NO) | `TRUE` while pressed |
| `%IX0.4` | `X4` (DVP20EX200R) | `safety_ok` | Hardwired Safety Latch `K_SAFE` (Pole 2 NO / `safe_latched`) | `TRUE` while `K_SAFE` is closed & healthy |
| `%IX0.5`–`%IX0.7` | `X5`–`X7` | Spare | Reserved for customer options | — |

## 2. Digital Outputs (`Relay`, `24 VDC` Switched Common)

| IEC Address | PLC Terminal | Signal Name | Controlled Load | Logic State |
| :--- | :--- | :--- | :--- | :--- |
| `%QX0.0` | `Y0` (DVP20EX200R) | `rectifier_enable` | Interposing Relay `K_EN_RECT` -> `K_RECT` coil (via safety latch `K_SAFE`) | `TRUE` = enable rectifier |
| `%QX0.1` | `Y1` (DVP20EX200R) | `cooling_valve` | Cooling-Water Solenoid Valve (24 VDC) | `TRUE` = open cooling water |
| `%QX0.2` | `Y2` (DVP20EX200R) | `makeup_pump` | DI Water Make-up Dosing Pump (24 VDC / relay) | `TRUE` = pump running |
| `%QX0.3` | `Y3` (DVP20EX200R) | `circulation_pump` | Electrolyte Pump Contactor `K_PUMP` (via `MPCB_3P_4A` aux contact) | `TRUE` = pump running |
| `%QX0.4` | `Y4` (DVP20EX200R) | `n2_purge` | Nitrogen Purge Solenoid Valve (24 VDC) | `TRUE` = N2 purge open |
| `%QX0.5` | `Y5` (DVP20EX200R) | `alarm` | Door Alarm Beacon & Buzzer (24 VDC) | `TRUE` = fault/alarm active |

## 3. Analog Inputs (`Voltage Mode -10..+10 V`, `4–20 mA` across `250 Ω` `0.1%` Shunt)

Every 4–20 mA two-wire/four-wire transmitter is terminated across a `250 Ω` `0.1%` precision shunt resistor at the PLC voltage input terminals so that `4 mA = 1.000 V` (live zero) and `20 mA = 5.000 V` (full scale). After initial transmitter power-on warm-up (`<= 5 s`, cleared as soon as all 7 loops read `>= 0.900 V`), any reading `< 0.900 V` (`< 3.6 mA`, NAMUR NE43 downscale fault / open-loop / broken wire) triggers an immediate emergency shutdown and alarm within 1 scan (`20 ms`).

With `M1183` OFF (the DVP-ES2/EX2 default), the first right-side special module (`DVP06XA-E2`, module #0) auto-maps its channels into PLC data registers `D9900`–`D9905`, corresponding to module control registers `CR#12`–`CR#17` (and `CR#20`–`CR#23` for unaveraged CH1–CH4 present values).

| IEC Address | Module / Terminal | Register | Signal Name | Mode & Scale | Engineering Range | Live-Zero Threshold |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `%IW0` | CPU `AD0` (`V0+/COM`) | `D1110` | `temperature` | `-10..+10 V` = `-2000..+2000` (`200 counts/V`) | `0–100 °C` (`1–5 V` = `200–1000`) | `< 180` counts (`< 0.9 V`) |
| `%IW1` | CPU `AD1` (`V1+/COM`) | `D1111` | `h2_pressure` | `-10..+10 V` = `-2000..+2000` (`200 counts/V`) | `0–16 bar` (`1–5 V` = `200–1000`) | `< 180` counts (`< 0.9 V`) |
| `%IW2` | CPU `AD2` (`V2+/COM`) | `D1112` | `o2_pressure` | `-10..+10 V` = `-2000..+2000` (`200 counts/V`) | `0–16 bar` (`1–5 V` = `200–1000`) | `< 180` counts (`< 0.9 V`) |
| `%IW3` | CPU `AD3` (`V3+/COM`) | `D1113` | `level` | `-10..+10 V` = `-2000..+2000` (`200 counts/V`) | `0–100 %` (`1–5 V` = `200–1000`) | `< 180` counts (`< 0.9 V`) |
| `%IW4` | `DVP06XA-E2` `CH1` (`V1+/COM`) | `D9900` (`CR#12` avg / `CR#20` present) | `concentration` | `-10..+10 V` = `-32000..+32000` (`3200 counts/V`) | `20–40 wt%` (`1–5 V` = `3200–16000`) | `< 2880` counts (`< 0.9 V`) |
| `%IW5` | `DVP06XA-E2` `CH2` (`V2+/COM`) | `D9901` (`CR#13` avg / `CR#21` present) | `h2_detector` | `-10..+10 V` = `-32000..+32000` (`3200 counts/V`) | `0–100 % LEL` (`1–5 V` = `3200–16000`) | `< 2880` counts (`< 0.9 V`) |
| `%IW6` | `DVP06XA-E2` `CH3` (`V3+/COM`) | `D9902` (`CR#14` avg / `CR#22` present) | `hto` | `-10..+10 V` = `-32000..+32000` (`3200 counts/V`) | `0–4 % H2 in O2` (`1–5 V` = `3200–16000`) | `< 2880` counts (`< 0.9 V`) |
| `%IW7` | `DVP06XA-E2` `CH4` (`V4+/COM`) | `D9903` (`CR#15` avg / `CR#23` present) | Spare | `-10..+10 V` = `-32000..+32000` | Reserved | — |

## 4. Analog Outputs (`Voltage Mode 0–10 VDC`)

| IEC Address | Module / Terminal | Register | Signal Name | Mode & Scale | Engineering Output |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `%QW0` | CPU `DA0` (`VO0/COM`) | `D1116` | `current_setpoint` | `-10..+10 V` = `-2000..+2000` (`200 counts/V`) | `0–10 V` = `0–200 A` (`0–2000` counts) |
| `%QW1` | CPU `DA1` (`VO1/COM`) | `D1117` | `h2_outlet` | `-10..+10 V` = `-2000..+2000` (`200 counts/V`) | `0–10 V` = `0–100%` positioner (`0–2000` counts) |
| `%QW2` | `DVP06XA-E2` `CH5` (`VO1/AG`) | `D9904` (`CR#16` of module) | `h2_vent` | `-10..+10 V` = `-32000..+32000` (`3200 counts/V`) | `0–10 V` = `0–100%` positioner (`0–32000` counts) |
| `%QW3` | `DVP06XA-E2` `CH6` (`VO2/AG`) | `D9905` (`CR#17` of module) | `o2_vent` | `-10..+10 V` = `-32000..+32000` (`3200 counts/V`) | `0–10 V` = `0–100%` positioner (`0–32000` counts) |

## 5. Operator Panel (HMI) Memory Words & Register Mapping

On the Delta `DVP20EX200R`, the latched data-register areas (`D408`–`D599` and `D2000`–`D3919`) are fixed and cannot be modified; `D0`–`D407`, `D600`–`D999`, and `D3920`–`D9999` are general (unlatched). Map `%MW1` (`load_set`) to `D408` and `%MW2` (`load_in_use`) to `D409` in ISPSoft / `DOP-107BV` Modbus addressing so the load setpoint survives power cuts, and map `%MW0` (`command`) to unlatched `D0`.

| IEC Address | PLC Register | Name | Access | Values & Behaviour |
| :--- | :--- | :--- | :--- | :--- |
| `%MW0` | `D0` (general) | `command` | HMI Write / PLC Clear | `1` = START request, `2` = STOP request, `3` = RESET fault request; PLC executes and resets `%MW0 := 0` to acknowledge |
| `%MW1` | `D408` (fixed latched) | `load_set` | HMI Write (Retained) | Operator requested load in percent (`0`–`100`); kept in `D408` across power cuts |
| `%MW2` | `D409` (fixed latched) | `load_in_use` | PLC Write / HMI Read | Actual load setpoint PLC will run (`30`–`100%`; loads `< 30%` clamp to `30%` to keep H2-in-O2 < 2%) |
