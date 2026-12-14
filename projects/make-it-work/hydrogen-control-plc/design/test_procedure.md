# Skid Integration & Commissioning Test Procedure

## 1. Pre-Power & Hazardous-Area Inspection
1. Confirm panel installation in the safe area (`>= 4.0 m` from skid and `>= 5.0 m` from all H2/O2 vent outlets) and verify `Ex db IIC T6 Gb` marking on the stack over-temperature switch (`TSW_NC_85C`) and client skid instrumentation.
2. Verify all `TB-PWR`, `TB-RECT`, `TB-PUMP`, `TB-SAFE`, `TB-DI`, `TB-DO`, `TB-AI`, and `TB-AO` terminations against `wiring.md`; verify `250 Ω` `0.1%` shunts across `%IW0`–`%IW6` and shield drains grounded at panel end only.
3. With `CB_RECT` and `MPCB_PUMP` **OFF**, megger-check `R1–R3` and `P1–P3` phase-to-phase and phase-to-`PE` insulation (`> 10 MΩ`).

## 2. Control Power & Hardwired Safety Chain Test (Power Off to Rectifier)
1. Switch ON `CB_MAIN` and `CB_CTL`; verify `24.0 ± 0.5 VDC` across `p24–v0` (`F_24` intact).
2. Confirm `K_SAFE` and `K_RECT` remain **de-energised** at initial power-up and PLC input `safety_ok` (`%IX0.4`) reads `FALSE`.
3. Press door **RESET** (`XB4BA61`): verify `K_SAFE` pulls in and latches after releasing **RESET**, and `safety_ok` (`%IX0.4`) reads `TRUE`.
4. Test all three hardwired trips individually with `rectifier_enable` forced/simulated ON:
   - Press **E-STOP**: verify `K_SAFE` and `K_RECT` drop out immediately (`< 0.1 s`), `safety_ok` (`%IX0.4`) drops to `FALSE` (PLC enters `FAULT`), stay OFF after twisting E-STOP back out, and re-engage only when **RESET** is pressed.
   - Open H2 detector alarm contact (`h2ok_a–b`): verify immediate drop-out, latch after reclosing, and reset only via **RESET**.
   - Simulate/heat `TSW_NC_85C` above `85 °C` (confirming it does **not** trip at `82 °C`): verify drop-out at `> 85 °C`, latch after cooling below `75 °C`, and reset only via **RESET**.

## 3. PLC I/O, Transmitter Loop & Valve Calibration
1. Download `plc/main.st` via ISPSoft and confirm `%MW1` (`load_set`) is mapped to `D408` and `%MW2` (`load_in_use`) to `D409` (inside the fixed `D408`–`D599` latched range) while `%MW0` (`command`) is mapped to `D0` (unlatched).
2. Check all 7 analog loops read `4–20 mA` (`1.0–5.0 V`) matching local gauges; disconnect one loop wire at `TB-AI` or inject `3.2 mA` (`0.8 V`) fail-low per channel and verify immediate `FAULT` (`do_alarm` ON, `do_rect_en` OFF) that refuses **RESET** (`%MW0 := 3`) / **START** (`%MW0 := 1`) until the loop returns `>= 3.6 mA` (`>= 0.9 V`).
3. Command `0%`, `50%`, `100%` on `%QW0`–`%QW3` and verify `0.0 V`, `5.0 V`, `10.0 V` at rectifier setpoint and smooth positioner stroke on `h2_outlet`, `h2_vent`, and `o2_vent`.
4. Bump electrolyte circulation pump briefly via `MPCB_PUMP` + `%QX0.3` to verify correct rotation and `flow_ok` (`%IX0.1`) closing.

## 4. Cold Functional Run (N2 Purge, Warm-Up, Pressure & Load Test)
1. Verify separator level `45–55%`, KOH `~30 wt%`, N2 supply regulated, cooling water open, and H2 line valve ready.
2. Set `load_set = 10%` on HMI (`DOP-107BV`): confirm `load_in_use` displays `30%` (minimum load clamp). Change `load_set = 100%`; confirm `load_in_use = 100%`.
3. Press **START**: verify N2 purge runs `30 s` with vents open (`< 1%` O2 by portable analyser at vent), then rectifier enables at `<= 100 A` while `< 50 °C`.
4. Confirm pressure rises with `h2_outlet` closed until `~8 bar`, O2 tracks within `±0.3 bar`, then `h2_outlet` regulates `8.0 ± 0.5 bar`.
5. Above `50 °C`, verify smooth ramp (`<= 2%/s`) to `200 A` and cooling solenoid cycling between `64 °C` and `72 °C` (`<= 6 ops/min`).
6. Press **STOP**: verify current ramps down at `<= 2%/s` to `0 A` first, then both separators depressurise together at `<= 0.5 bar/s` (`|dp| <= 0.3 bar`) down to `< 0.05 bar`.

## 5. Power-Failure Recovery & Fault Sign-Off
1. While pressurised at `8 bar` with `load_set = 100%`, open `CB_MAIN` for `2 s` and restore: verify `load_set` (`D408`) remains `100%` after power returns, the stack does **not** auto-restart, and both separators automatically depressurise to `< 0.05 bar` before returning to `IDLE`.
2. Record final test results, parameter settings, and client sign-off prior to handover.
