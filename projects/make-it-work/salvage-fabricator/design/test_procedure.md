# Station 2 Acceptance & Bring-Up Procedure

1. **Pre-Power Resistance Check:** Confirm zero continuity between `p24_in`, `p12c`, and `v0` with `XMAIN_CONT` open. Verify `XESTOP`, `XTSW`, and `XDOOR_RLY` sit electrically in series.
2. **Upstream Dock Interlock Test:** With Station 1 powered and Station 2 unplugged from `b3p`, drop Station 1 `safe_ok` and confirm `XHOST_RLY` prevents Station 2 `safe_ok` from latching on reset.
3. **Door & Thermal Cutoff Bench Check:** Latch Station 2 ON (`door_ok = HIGH`, `< 70 °C`), open enclosure door (`door_ok = LOW`), confirm immediate drop of all 24 V rails and latched OFF state upon closing the door until manual `RESET`.
4. **Mutual Exclusion Verification (`115200` Serial):**
   - Send `MODE PRINT`, then `SPINDLE 1` -> must answer `ERR MODE` and keep `D24` LOW.
   - Send `MODE CNC`, then `TEMP 200` -> must answer `ERR MODE` and keep `D23` LOW.
5. **Thermal Runaway & Open-Sensor Trip:** Heat to `200 °C` cleanly, then pull `A0` below `0.25 V` -> heater & motion must drop within `2 s`, cooling fan stay ON, and alarm stay latched until `RESET`.
6. **Spindle Stall & EEPROM Persistence:** Set `LIMIT SPINDLE 1.8`, cycle 12 V power, verify all work outputs boot OFF, re-enter `MODE CNC` + `HOME` + `SPINDLE 1`, and inject `2.2 A` on `A1` -> spindle must trip and latch OFF within `1.5 s`.
7. **24 V Toolhead Short Isolation:** Short `tool_p` to `tool_n` -> `XFUSE_TOOL` clears without sagging `p12c` below `10.5 V`.
