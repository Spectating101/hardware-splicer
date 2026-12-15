# Control Parameters, HMI Commands & Customer Tuning Guide

## 1. HMI Commands & Retained Parameter Memory Words (`%MW` / Latched `D20000`–`D23999`)

On the Delta **AS218RX-A** (`AS200` series), the default latched data-register range is `D20000`–`D23999` (configurable in HWCONFIG), while `D0`–`D19999` are general (unlatched) registers.
- Map `%MW0` (`command`) to unlatched `D0` (and cleared on cold start) so stale start/stop commands never persist across a power cut.
- Map `%MW1` (`load_set`) to `D20000`, `%MW2` (`load_in_use`) to `D20001`, and `%MW3`–`%MW27` to `D20002`–`D20026` inside `D20000`–`D23999` so **every** load setting, setpoint, and safety/process limit survives a power cut. On first factory boot (`%MW3 <> 23041`), `main.st` populates `%MW4`–`%MW27` with factory defaults and sets `%MW3 := 23041`.

| Word | PLC Register | Name | Range / Values | Default | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `%MW0` | `D0` (unlatched) | `command` | `0`, `1`, `2`, `3` | `0` | HMI writes `1` for **START**, `2` for **STOP**, or `3` for **RESET** (clear latched fault once conditions are healthy); the PLC acknowledges by immediately resetting `%MW0 := 0`. |
| `%MW1` | `D20000` (latched) | `load_set` | `0`–`100` (%) | Retained (`0` at factory) | Operator load setpoint in percent of `I_MAX` (`200 A`). Retained across power cuts in latched register `D20000`. |
| `%MW2` | `D20001` (latched) | `load_in_use` | `30`–`100` (%) | `30` | Actual load percentage the stack will run. Any `load_set < cfg_min_load_pct` (`30%`) is clamped so H2 crossover in O2 stays safely below `2%`. |
| `%MW3` | `D20002` (latched) | `cfg_magic` | `23041` | `23041` | Retained-parameter initialisation marker; prevents overwriting customer-tuned setpoints on subsequent power cuts. |

## 2. Retained Process & Safety Parameters (`%MW4`–`%MW27` / `D20003`–`D20026`)

| Word / Register | Variable (`main.st`) | Default (Raw) | Engineering Value | Purpose & Customer Adjustment Rule |
| :--- | :--- | :--- | :--- | :--- |
| `%MW4` / `D20003` | `cfg_min_load_pct` | `30` | `30 %` (`60 A`) | Minimum steady operating load to keep H2-in-O2 `< 2%` (`~1.35%` at `8 bar`). Clamped `10–30%`; adjust only after verifying diaphragm crossover. |
| `%MW5` / `D20004` | `cfg_i_max_a` | `200` | `200 A` | Full stack current rating (`100%` load and `10 V` on `%QW0`). Update when building for a different rectifier rating. |
| `%MW6` / `D20005` | `cfg_ramp_x100` | `197` | `1.97 %/s` (`3.94 A/s`) | Maximum current ramp rate up and down (`< 2.00 %/s` limit); PLC derives `max_step_a` per `20 ms` scan. |
| `%MW7` / `D20006` | `cfg_cold_t_x10` | `500` | `50.0 °C` | Cold-stack temperature threshold below which current is capped. |
| `%MW8` / `D20007` | `cfg_cold_cap_pct` | `50` | `50 %` (`100 A`) | Maximum current percentage allowed while `temp_c < cfg_cold_t_x10` (`<= 50%`). |
| `%MW9` / `D20008` | `cfg_cool_on_x10` | `720` | `72.0 °C` | Cooling solenoid ON threshold inside `55–80 °C` band. |
| `%MW10` / `D20009` | `cfg_cool_off_x10` | `640` | `64.0 °C` | Cooling solenoid OFF threshold inside `55–80 °C` band. |
| `%MW11` / `D20010` | `cfg_cool_dwl_x10` | `110` | `11.0 s` | Minimum dwell between cooling solenoid transitions (`>= 10.5 s`, keeping `<= 6 ops/min`). |
| `%MW12` / `D20011` | `cfg_overtemp_x10` | `810` | `81.0 °C` | Software over-temp emergency trip (`< 85.0 °C` hardwired `TSW_NC_85C`). |
| `%MW13` / `D20012` | `cfg_purge_s` | `30` | `30 s` (scaled) | N2 purge duration with vents open before enabling rectifier (`air < 1%`). Default `30 s` matches the `40x`-scaled validation model; for a physical skid, set `cfg_purge_s` to `>= 5 * tau` (typically `~1200 s`) verified to `< 1%` O2 by portable analyser. |
| `%MW14` / `D20013` | `cfg_p_h2_sp_x100` | `800` | `8.00 bar` | H2 delivery pressure setpoint (`8.0 ± 0.5 bar`) via PI (`Kp = 1.0`, `Ki = 0.15`) + current feed-forward `0.5 * (I / I_MAX)`. |
| `%MW15` / `D20014` | `cfg_p_press_x100` | `785` | `7.85 bar` | Pressure threshold at which `pressurised` latches and `h2_outlet` opens to customer line. |
| `%MW16` / `D20015` | `cfg_p_rel_x100` | `870` | `8.70 bar` | H2 vent overpressure-relief threshold during `RUN` and `RAMPDOWN`. |
| `%MW17` / `D20016` | `cfg_dep_rate_x100` | `35` | `0.35 bar/s` | Target depressurisation rate for closed-loop `dP/dt` vent PI control (`<= 0.5 bar/s` foaming limit). |
| `%MW18` / `D20017` | `cfg_dep_max_x100` | `43` | `0.43 bar/s` | Hard depressurisation rate cap (`< 0.50 bar/s`) clamping both feed-forward and `dP/dt` feedback. |
| `%MW19` / `D20018` | `cfg_lvl_on_x10` | `460` | `46.0 %` | Make-up water pump ON threshold (inside `40–80%`). |
| `%MW20` / `D20019` | `cfg_lvl_off_x10` | `600` | `60.0 %` | Make-up water pump OFF target level. |
| `%MW21` / `D20020` | `cfg_lvl_ll_x10` | `250` | `25.0 %` | Analog low-low level emergency trip threshold (redundant with `%IX0.0` float switch). |
| `%MW22` / `D20021` | `cfg_pump_max_s` | `50` | `50 s` | Hard cap on continuous make-up pump run (`< 60 s`; requires `>= 10.5 s` pause before restart). Water-failure alarm triggers if level fails to rise `> 0.15%` in `12 s` or drops `0.8%` mid-fill. |
| `%MW23` / `D20022` | `cfg_conc_min_x10` | `280` | `28.0 wt%` | Minimum KOH concentration alarm threshold. |
| `%MW24` / `D20023` | `cfg_conc_max_x10` | `330` | `33.0 wt%` | Maximum KOH concentration alarm threshold. |
| `%MW25` / `D20024` | `cfg_h2_trip_x10` | `250` | `25.0 % LEL` | Enclosure H2 detector emergency trip threshold (gated by transmitter boot grace). |
| `%MW26` / `D20025` | `cfg_hto_trip_x100` | `195` | `1.95 %` | H2-in-O2 analyser emergency trip threshold (`< 2.0%` limit, gated by transmitter boot grace). |
| `%MW27` / `D20026` | `cfg_blind_dep_s` | `55` | `55 s` (scaled) | Dual-PT fault blind blowdown duration (`u_h2v = 0.75`, `u_o2v = 0.566`, `<= 0.43 bar/s`) ensuring `< 0.5 bar` from `8.5+ bar`. Single/dual-healthy-PT watchdog scales as `MAX(2 * cfg_blind_dep_s, 10 / dep_rate_sp + 60 s)`. Scale `cfg_blind_dep_s` with separator blowdown time on physical skids. |

## 3. Scaling Constants for Future Customer Orders
When tailoring this standardised package for a larger or smaller skid (`I_MAX`, `V_H2`, `V_O2`, valve `Cv`):
1. Adjust `cfg_i_max_a` (`D20004`) to the customer's rectifier rating, `cfg_purge_s` (`D20012`) to the physical separator sweep volume (`~5 * tau` verified `< 1%` O2), and `cfg_blind_dep_s` (`D20026`) to the physical skid's full-to-zero blowdown duration at `0.75` H2-vent opening.
2. The closed-loop `dP/dt` depressurisation controller (`dep_rate_int`) trims around the nominal vent `Cv` constants (`0.1900`, `0.2516`) automatically; for large vessel changes, also update the feed-forward constants (`0.1900`, `0.2516`, `0.0075`, `0.50`) in `main.st` to match the customer's valve `Cv` and separator volumes.
3. Live-zero `< 0.92 V` (`< 3.68 mA`) and over-range `> 5.20 V` (`> 20.8 mA`) — safely inside the `3.60–3.80 mA` and `20.50–21.00 mA` NAMUR NE43 transition bands — activate after the `<= 5 s` transmitter power-on warm-up window (cleared immediately once all 7 loops read valid).
