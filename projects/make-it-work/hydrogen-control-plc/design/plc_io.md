# PLC I/O & HMI Address List

- **PLC CPU**: Delta `AS218RX-A` (catalog ID `delta_as218rx_a`; 24 VDC supply, 8 DI 24 VDC, 6 DO relay, 2 AI 12-bit, 2 AO 12-bit, IEC 61131-3 ST supported in ISPSoft)
- **Expansion Module #1**: Delta `AS06XA-A` (catalog ID `delta_as06xa_a`; 24 VDC supply, 4 AI 16-bit, 2 AO 12-bit)
- **Expansion Module #2**: Delta `AS06XA-A` (catalog ID `delta_as06xa_a`; 24 VDC supply, 4 AI 16-bit, 2 AO 12-bit)
- **Program & Fixed Scan Task**: `plc/main.st` (IEC 61131-3 Structured Text). In ISPSoft **Task Configuration**, assign `main` to a **fixed cyclic scan time of `20 ms`** (`TASK main_task(INTERVAL := T#20ms, PRIORITY := 0)`).

## 1. Digital Inputs (`24 VDC`, Sink Mode: `S/S` Common Wired to `0 VDC` `v0`, Wet Feed from `F_24` `p24`)

| IEC Address | PLC Terminal | Signal Name | Device / Field Sensor | Logic State |
| :--- | :--- | :--- | :--- | :--- |
| `%IX0.0` | `X0.0` (AS218RX-A) | `low_low_level` | H2 Separator Low-Low Float Switch | `TRUE` while level > 25% |
| `%IX0.1` | `X0.1` (AS218RX-A) | `flow_ok` | Electrolyte Loop Flow Switch | `TRUE` while electrolyte flows |
| `%IX0.2` | `X0.2` (AS218RX-A) | `start_button` | Door Green Start Pushbutton (NO) | `TRUE` while pressed |
| `%IX0.3` | `X0.3` (AS218RX-A) | `stop_button` | Door Red Stop Pushbutton (NO) | `TRUE` while pressed |
| `%IX0.4` | `X0.4` (AS218RX-A) | `safety_ok` | Hardwired Safety Latch `K_SAFE` (Pole 2 NO / `safe_latched`) | `TRUE` while `K_SAFE` is closed & healthy |
| `%IX0.5`–`%IX0.7` | `X0.5`–`X0.7` (AS218RX-A) | Spare | Reserved for customer options | — |

## 2. Digital Outputs (`Relay`, Shared `C0` Common Fed from `F_24_DO` `p24_do`)

| IEC Address | PLC Terminal | Signal Name | Controlled Load | Logic State |
| :--- | :--- | :--- | :--- | :--- |
| `%QX0.0` | `Y0.0` (AS218RX-A) | `rectifier_enable` | Interposing Relay `K_EN_RECT` -> `K_RECT` coil (via safety latch `K_SAFE`) | `TRUE` = enable rectifier |
| `%QX0.1` | `Y0.1` (AS218RX-A) | `cooling_valve` | Cooling-Water Solenoid Valve (24 VDC) | `TRUE` = open cooling water |
| `%QX0.2` | `Y0.2` (AS218RX-A) | `makeup_pump` | DI Water Make-up Dosing Pump (24 VDC, <= 0.5 A) | `TRUE` = pump running |
| `%QX0.3` | `Y0.3` (AS218RX-A) | `circulation_pump` | Electrolyte Pump Contactor `K_PUMP` (via `GV2ME07+GVAE11` aux contact; sim `MPCB_3P_4A`) | `TRUE` = pump running |
| `%QX0.4` | `Y0.4` (AS218RX-A) | `n2_purge` | Nitrogen Purge Solenoid Valve (24 VDC) | `TRUE` = N2 purge open |
| `%QX0.5` | `Y0.5` (AS218RX-A) | `alarm` | Door Alarm Beacon & Buzzer (24 VDC) | `TRUE` = fault/alarm active |

## 3. Analog Inputs (`Voltage Mode -10..+10 V`, `4–20 mA` across `250 Ω` `0.1%` Shunt)

Every 4–20 mA transmitter is terminated across a `250 Ω` `0.1%` `0.5 W` precision shunt resistor (`UPF50B250RV`) at the `TB-AI` shunt-carrier terminal blocks so that `4 mA = 1.000 V` (live zero) and `20 mA = 5.000 V` (full scale). After initial transmitter power-on warm-up (`<= 5 s`, cleared immediately once all 7 loops read `>= 0.900 V`), any reading `< 0.900 V` (`< 3.6 mA`) or `> 5.250 V` (`> 21.0 mA`) per NAMUR NE43 triggers an immediate emergency shutdown and alarm within 1 scan (`20 ms`).

### Hardware Setup in ISPSoft HWCONFIG (Mode & Averaging Registers)
- **`AS218RX-A` Built-in AD/DA**: Configure AD channels 1–2 (`SR168`–`SR169`) and DA channels 1–2 (`SR172`–`SR173`) in HWCONFIG for `-10 to +10 V` voltage mode (`SR164`/`SR165` mode registers, `SR166`/`SR167` AD averaging count set to `2` samples for low latency, `SR170`/`SR171` DA mode registers; `SM27`/`SR27` report out-of-range faults). Mirror CPU AD/DA diagnostics to `D1000`–`D1003` for HMI status display.
- **`AS06XA-A` Expansion Modules #1 & #2**: In ISPSoft HWCONFIG, set all 4 AI channels and 2 AO channels of both `AS06XA-A` modules to `-10 to +10 V` voltage mode, set AI moving-average filter depth to `2` samples in the module setup parameters (equivalent to module `CR#2`–`CR#5` / HWCONFIG averaging registers), and map Module #1 to `D1010`–`D1015` and Module #2 to `D1020`–`D1025`.

| IEC Address | Module / Terminal | Register | Signal Name | Mode & Scale | Engineering Range | Fault Thresholds (NE43) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `%IW0` | CPU `AD1` (`V1+/COM`) | `SR168` (HMI mirror `D1000`) | `temperature` | `-10..+10 V` = `-2000..+2000` (`200 counts/V`) | `0–100 °C` (`1–5 V` = `200–1000`) | `< 180` or `> 1050` counts (`< 0.9 V` / `> 5.25 V`) |
| `%IW1` | CPU `AD2` (`V2+/COM`) | `SR169` (HMI mirror `D1001`) | `h2_pressure` | `-10..+10 V` = `-2000..+2000` (`200 counts/V`) | `0–16 bar` (`1–5 V` = `200–1000`) | `< 180` or `> 1050` counts (`< 0.9 V` / `> 5.25 V`) |
| `%IW2` | `AS06XA-A #1` `CH1` (`V1+/COM`) | `D1010` (HWCONFIG Ch1 AI) | `o2_pressure` | `-10..+10 V` = `-32000..+32000` (`3200 counts/V`) | `0–16 bar` (`1–5 V` = `3200–16000`) | `< 2880` or `> 16800` counts (`< 0.9 V` / `> 5.25 V`) |
| `%IW3` | `AS06XA-A #1` `CH2` (`V2+/COM`) | `D1011` (HWCONFIG Ch2 AI) | `level` | `-10..+10 V` = `-32000..+32000` (`3200 counts/V`) | `0–100 %` (`1–5 V` = `3200–16000`) | `< 2880` or `> 16800` counts (`< 0.9 V` / `> 5.25 V`) |
| `%IW4` | `AS06XA-A #1` `CH3` (`V3+/COM`) | `D1012` (HWCONFIG Ch3 AI) | `concentration` | `-10..+10 V` = `-32000..+32000` (`3200 counts/V`) | `20–40 wt%` (`1–5 V` = `3200–16000`) | `< 2880` or `> 16800` counts (`< 0.9 V` / `> 5.25 V`) |
| `%IW5` | `AS06XA-A #1` `CH4` (`V4+/COM`) | `D1013` (HWCONFIG Ch4 AI) | `h2_detector` | `-10..+10 V` = `-32000..+32000` (`3200 counts/V`) | `0–100 % LEL` (`1–5 V` = `3200–16000`) | `< 2880` or `> 16800` counts (`< 0.9 V` / `> 5.25 V`) |
| `%IW6` | `AS06XA-A #2` `CH1` (`V1+/COM`) | `D1020` (HWCONFIG Ch1 AI) | `hto` | `-10..+10 V` = `-32000..+32000` (`3200 counts/V`) | `0–4 % H2 in O2` (`1–5 V` = `3200–16000`) | `< 2880` or `> 16800` counts (`< 0.9 V` / `> 5.25 V`) |
| `%IW7`–`%IW9` | `AS06XA-A #2` `CH2`–`CH4` | `D1021`–`D1023` | Spare | `-10..+10 V` = `-32000..+32000` | Reserved | — |

## 4. Analog Outputs (`Voltage Mode 0–10 VDC`)

| IEC Address | Module / Terminal | Register | Signal Name | Mode & Scale | Engineering Output |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `%QW0` | CPU `DA1` (`VO1/COM`) | `SR172` (HMI mirror `D1002`) | `current_setpoint` | `-10..+10 V` = `-2000..+2000` (`200 counts/V`) | `0–10 V` = `0–200 A` (`0–2000` counts) |
| `%QW1` | CPU `DA2` (`VO2/COM`) | `SR173` (HMI mirror `D1003`) | `h2_outlet` | `-10..+10 V` = `-2000..+2000` (`200 counts/V`) | `0–10 V` = `0–100%` positioner (`0–2000` counts) |
| `%QW2` | `AS06XA-A #1` `AO CH1` (`VO1/AG1`) | `D1014` (HWCONFIG Ch1 AO) | `h2_vent` | `-10..+10 V` = `-32000..+32000` (`3200 counts/V`) | `0–10 V` = `0–100%` positioner (`0–32000` counts) |
| `%QW3` | `AS06XA-A #1` `AO CH2` (`VO2/AG2`) | `D1015` (HWCONFIG Ch2 AO) | `o2_vent` | `-10..+10 V` = `-32000..+32000` (`3200 counts/V`) | `0–10 V` = `0–100%` positioner (`0–32000` counts) |
| `%QW4`–`%QW5` | `AS06XA-A #2` `AO CH1`–`CH2` | `D1024`–`D1025` | Spare | `-10..+10 V` = `-32000..+32000` | Reserved (`>= 1 kΩ` load) |

## 5. Operator Panel (HMI) Memory Words & Latched Register Mapping

On the Delta `AS218RX-A` (`AS200` series), the default latched data-register range is `D20000`–`D23999` (retained across power cuts; configurable in HWCONFIG), while `D0`–`D19999` are unlatched. Map `%MW1` (`load_set`) to `D20000`, `%MW2` (`load_in_use`) to `D20001`, and `%MW3`–`%MW27` (`cfg_magic` and all retained setpoints/limits; see `params.md`) to `D20002`–`D20026` in ISPSoft / `DOP-107BV` Modbus addressing so all settings survive power cuts, and map `%MW0` (`command`) to unlatched `D0`.

| IEC Address | PLC Register | Name | Access | Values & Behaviour |
| :--- | :--- | :--- | :--- | :--- |
| `%MW0` | `D0` (unlatched) | `command` | HMI Write / PLC Clear | `1` = START request, `2` = STOP request, `3` = RESET fault request; PLC executes and resets `%MW0 := 0` to acknowledge |
| `%MW1` | `D20000` (latched) | `load_set` | HMI Write (Retained) | Operator requested load in percent (`0`–`100`); kept in `D20000` across power cuts |
| `%MW2` | `D20001` (latched) | `load_in_use` | PLC Write / HMI Read | Actual load setpoint PLC will run (`30`–`100%`; loads `< 30%` clamp to `30%` to keep H2-in-O2 < 2%) |
| `%MW3`–`%MW27` | `D20002`–`D20026` (latched) | `cfg_*` | HMI / PLC Retained | Factory-initialised (`cfg_magic = 23041`) and retained setpoints & limits across power cuts (full table in `params.md`) |
