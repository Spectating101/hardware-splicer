# Station 3 Parameters & Safety Limits

| Parameter | Value | Reason |
|---|---|---|
| Dock input voltage | `12.0 VDC` | Fed from Station 1 Bay 2 (`FUSE_3A`) |
| Steady 12 V bench draw | `2.0 A` (`<= 3.0 A` fuse) | DUT `1.6 A` max + cooling fan `0.4 A` |
| Mains heater feed | `220 VAC` (`5.5 A` rms) | Protected by `16 A` 2P breaker & 3-pole contactor |
| Mode mutual exclusion | `REFLOW` xor `TEST` | Keeps 220 VAC oven off during 12 V probing |
| Reflow peak setpoint | `235.0 °C` | `3 s` soak above `230 °C`, then forced cooling `< 60 °C` |
| Thermal runaway watch | `< 4 °C` per `8 s` or `>= 265 °C` | Cuts heater, starts cooling, latches alarm |
| Open-thermocouple trip | `< 0.25 V` for `3` scans | Cuts heater & DUT, forces fan ON |
| DUT grading window | `10.5–13.5 V`, `<= 2.2 A` default | Persisted in EEPROM (`LIMIT DUT 0.5–3.0 A`) |
| Host watchdog timeout | `12,000 ms` (`12 s`) | Drops heater/DUT/load cleanly if host freezes |
| Cold-boot safety state | All active outputs OFF | Never auto-restarts after E-stop or power cut |
