# Station 2 Parameters & Safety Limits

| Parameter | Value | Reason |
|---|---|---|
| Dock input voltage | `24.0 VDC` | Fed from Station 1 Bay 3 (`FUSE_3A`) |
| Steady dock draw | `2.5 A` (`<= 3.0 A` fuse) | Motion `1.0 A` + Tool `1.2 A` + Fan `0.3 A` |
| Control logic rail | `12.0 VDC` (from `p12c`) | Survives downstream 24 V branch shorts |
| Mode mutual exclusion | `PRINT` xor `CNC` | Prevents energizing spindle & hotend simultaneously |
| Hotend max target | `245.0 °C` | Hard trip at `>= 260.0 °C` or `< 4 °C` rise in `8 s` |
| Hardwired thermal switch | `85 °C` (`TSW_NC_85C`) | Independent hardware contactor trip |
| Open-thermistor trip | `< 0.25 V` for `3` scans | Latches fault, drops tool/motion, forces fan ON |
| Spindle overcurrent | `2.5 A` default (`0.5–4.5 A`) | 2-scan trip, persisted in ATmega2560 EEPROM |
| Host watchdog timeout | `12,000 ms` (`12 s`) | Drops heater/spindle/motion if Bay 1 host freezes |
| Cold-boot safety state | All tool/motion outputs OFF | Never auto-restarts after power cut or E-stop |
