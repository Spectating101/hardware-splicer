# FieldDeck Fold — First-Unit Bench Verification & Pass Criteria

| Check | Measurement Point / Method | Pass Criterion |
|---|---|---|
| 1. Closed Dimensions & Mass | Digital calipers across closed shell; bench scale with battery installed | `<= 165.0 x 95.0 x 25.0 mm` (target `164.0 x 94.4 x 24.8 mm`); mass `<= 450 g` (target `446.1 g` solid PETG) |
| 2. Dual DSI Screens & Touch | Boot CM5 with `cm5_config.txt`; run `kmsprint` and `evtest` on lower touch panel | Both `720x1280` panels active simultaneously at 60 Hz; 5-point touch coordinates registered on lower panel |
| 3. Gamepad Controls | Run `jstest /dev/input/js0` over RP2040 USB HID link | All digital buttons (D-pad, ABXY, L/R, Start/Select/Home) and both analog slide-pad axes report clean full-scale deflection |
| 4. 5V Rail Regulation & Cutoff | Electronic load `6.5 W` (with `9.5 W` pulses) sweeping battery `4.20 V -> 3.05 V` | `V5_SYS` stays within `4.75 V .. 5.25 V`; `SYS_SHDN_INT` triggers clean OS shutdown at `3.10 V +/- 0.05 V` |
| 5. USB-C Simultaneous Charge + Play | 5V/3A USB-C PD source connected while running `6.5 W` emulation load | `V5_SYS` within `4.75 V .. 5.25 V`, battery charge current `> 1.0 A`, total USB-C draw `<= 3.0 A` |
| 6. Battery Runtime | Full `4.20 V` charge -> sustained RetroArch/Dolphin emulation load (`6.5 W`) | Runtime `>= 2.0 hours` (`120 min`) before low-battery shutdown |
| 7. Thermal Margin (35 C Ambient) | 45-minute sustained emulation load in `35 C` chamber; read `vcgencmd measure_temp` | SoC temperature `< 85.0 C` (target `<= 72 C`) with zero `0x2` / `0x8` thermal throttling flags |
| 8. Hinge Swing & Audio | Cycle lid `0 deg <-> 155 deg` 50 times; play 1 kHz stereo sweep to speakers and 3.5 mm jack | Holds at `90 deg`, `120 deg`, `155 deg` without droop; zero FPC pinch; clean L/R audio on speakers and headphones |
