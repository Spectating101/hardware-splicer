# Skid Integration & Commissioning Test Procedure

## 1. Pre-Power & Hazardous-Area Inspection
1. Confirm panel installation in the safe area (`>= 4.0 m` from skid and `>= 5.0 m` from all H2/O2 vent outlets) and verify `Ex db IIC T6 Gb` marking on the stack over-temperature switch (`TSW_NC_85C`) and client skid instrumentation.
2. Verify all `TB-PWR` (`4C x 14 mm² XLPE`), `TB-RECT` (`4C x 6 mm² XLPE`), `TB-PUMP`, `TB-SAFE`, `TB-DI`, `TB-DO`, `TB-AI`, and `TB-AO` terminations against `wiring.md`; verify `250 Ω` `0.1%` `0.5 W` axial shunts (`UPF50B250RV`) in `TB-AI`, `BREAKER_3P_32A` (`A9F74332`) on `CB_MAIN` and `CB_RECT`, `GV2ME07+GVAE11` set to `1.8 A` on `MPCB_PUMP`, dual `3 A` fuses (`F_24` control/safety/CPU/DI & `F_24_DO` on PLC relay common `C0`), `7x 1N4007` flyback diodes (`4` panel coils + `3` `TB-DO` inductive loads), `S/S` tied to `v0`, and shield drains grounded at panel end only.
3. With `CB_RECT` and `MPCB_PUMP` **OFF**, megger-check `R1–R3` and `P1–P3` phase-to-phase and phase-to-`PE` insulation (`> 10 MΩ`).

## 2. Control Power & Hardwired Safety Chain Test (Power Off to Rectifier)
1. Switch ON `CB_MAIN` and `CB_CTL`; verify `24.0 ± 0.5 VDC` across `p24–v0` (`F_24` and `F_24_DO` intact).
2. Confirm `K_SAFE` and `K_RECT` remain **de-energised** at initial power-up and PLC input `safety_ok` (`%IX0.4`) reads `FALSE`.
3. Press door **RESET** (`XB4BA61`): verify `K_SAFE` pulls in and latches after releasing **RESET**, and `safety_ok` (`%IX0.4`) reads `TRUE`.
4. Test all three hardwired trips individually with `rectifier_enable` forced/simulated ON:
   - Press **E-STOP**: verify `K_SAFE` and `K_RECT` drop out immediately (`< 0.1 s`), `safety_ok` (`%IX0.4`) drops to `FALSE` (PLC enters `FAULT`), stay OFF after twisting E-STOP back out, and re-engage only when **RESET** is pressed. Confirm HMI `START` is refused until panel **RESET** (`%MW0 := 3`) is also sent.
   - Open H2 detector alarm contact (`h2ok_a–b`): verify immediate drop-out, latch after reclosing, and reset only via door **RESET** + panel **RESET**.
   - Simulate/heat `TSW_NC_85C` above `85 °C` (confirming it does **not** trip at `82 °C`): verify drop-out at `> 85 °C`, latch after cooling below `75 °C`, and reset only via door **RESET** + panel **RESET**.

## 3. PLC I/O, Transmitter Loop & Valve Calibration
1. Download `plc/main.st` via ISPSoft (`AS218RX-A`, fixed `20 ms` cyclic task) and confirm `%MW1` (`load_set`), `%MW2` (`load_in_use`), and `%MW3`–`%MW27` (setpoints/limits, `D20002`–`D20026`) reside in `D20000`–`D23999` (default latched range) while `%MW0` (`command`) maps to `D0` (unlatched).
2. Check transmitter boot grace: hold loops at `0 V` for `3 s` after PLC power-on then bring to `4–20 mA` (`1.0–5.0 V`); confirm no fault is latched. Then disconnect one loop wire at `TB-AI` or inject `3.2 mA` (`0.8 V`) fail-low and `22.0 mA` (`5.5 V`) fail-high per channel (and test persisting fault past `5 s` at power-on) and verify immediate `FAULT` (`do_alarm` ON, `do_rect_en` OFF) that refuses **RESET** (`%MW0 := 3`) / **START** (`%MW0 := 1`) until the loop returns `0.9–5.25 V` (`3.6–21.0 mA`).
3. Command `0%`, `50%`, `100%` on `%QW0`–`%QW3` and verify `0.0 V`, `5.0 V`, `10.0 V` at rectifier setpoint and smooth positioner stroke on `h2_outlet`, `h2_vent`, and `o2_vent`.
4. Bump electrolyte circulation pump briefly via `MPCB_PUMP` + `%QX0.3` to verify correct rotation and `flow_ok` (`%IX0.1`) closing.

## 4. Cold Functional Run (N2 Purge, Warm-Up, Pressure & Load Test)
1. Verify separator level `45–55%`, KOH `~30 wt%`, N2 supply regulated, cooling water open, and H2 line valve ready.
2. Set `load_set = 10%` on HMI (`DOP-107BV`): confirm `load_in_use` displays `30%` (minimum load clamp). Change `load_set = 100%`; confirm `load_in_use = 100%`.
3. Press **door START** (`XB4BA31`, `%IX0.2`): verify N2 purge runs for `cfg_purge_s` (`D20012`: `30 s` default for the 40x-scaled bench/simulation profile; set to `>= 5 * tau`, typically `~1200 s`, on the physical skid) with vents open and verify residual O2/air at the H2 vent is `< 1%` by portable analyser before rectifier enable (`<= 100 A` while `< 50 °C`).
4. Confirm pressure rises with `h2_outlet` closed until `~8 bar`, O2 tracks within `±0.3 bar`, then `h2_outlet` regulates `8.0 ± 0.5 bar`.
5. Above `50 °C`, verify smooth ramp (`<= 2%/s`) to `200 A` and cooling solenoid cycling between `64 °C` and `72 °C` (`<= 6 ops/min`).
6. Press **door STOP** (`XB4BA41`, `%IX0.3`): verify current ramps down at `<= 2%/s` to `0 A` first, then both separators depressurise together at `<= 0.5 bar/s` (`|dp| <= 0.3 bar`) down to `< 0.05 bar`. Repeat a short start/stop via HMI `START`/`STOP` (`%MW0 = 1/2`) and confirm `%MW0` clears to `0`.

## 5. Water Make-Up, Process Interlocks & Power-Failure Sign-Off
1. **Make-Up Water & Water-Failure Shutdown**: During operation, verify `%QX0.2` starts at `<= 46%`, stops at `>= 60%`, never runs `>= 60 s` continuously (`cfg_pump_max_s = 50 s`), and waits `>= 10.5 s` before restarting. Isolate DI water supply while pumping (`level` fails to rise `> 0.15%` in `12 s`): verify pump stops, `do_alarm` lights, and PLC executes orderly `RAMPDOWN` + `DEPRESS` -> latched `FAULT` above `25%`. Verify `RESET` clears fault once water is restored.
2. **Low-Low Level & Flow Loss Interlocks**: Open `flow_ok` (`%IX0.1`) for `> 0.2 s` while running and verify immediate `FAULT` (`do_rect_en` OFF, `do_cool_valve` OFF, `do_circ_pump` OFF, depressurise). Next simulate low-low float/level (`%IX0.0 = FALSE` or `%IW3 <= 25%`) and verify immediate `FAULT` with immediate `do_circ_pump` and `do_makeup_pump` stop.
3. **Software Process Trips & Concentration Alarm**: Verify immediate `FAULT` (`do_rect_en` OFF `< 1 s`, `h2_outlet = 0`, depressurise `<= 0.5 bar/s`) when simulating `h2_detector >= 25% LEL` (`%IW5`), `hto >= 1.95%` (`%IW6`), or `temperature >= 81.0 °C` (`%IW0`); verify `do_alarm` lights when `concentration` (`%IW4`) is `< 28 wt%` or `> 33 wt%`.
4. **Power-Failure Recovery**: While pressurised at `8 bar` with `load_set = 100%` and custom limits adjusted in `D20003`–`D20026`, open `CB_MAIN` for `2 s` and restore: verify `load_set` (`D20000`) and all setpoints/limits (`D20002`–`D20026`) remain retained after power returns, the stack does **not** auto-restart, and both separators automatically depressurise at `<= 0.5 bar/s` to `< 0.05 bar` before returning to `IDLE`.
5. Record final test results, parameter settings, and client sign-off prior to handover.
