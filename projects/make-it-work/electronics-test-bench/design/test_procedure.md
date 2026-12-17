# Station 3 Acceptance & Bring-Up Procedure

1. **Cold Mains Isolation Check:** Unplug 220 VAC and confirm `> 10 MOhm` between oven heater terminals and earth (`pe`), plus open contacts across `XMAIN_CONT` before pressing Reset.
2. **Upstream Dock Interlock Test:** Pull Station 1 `safe_ok` LOW while plugged into Bay 2 (`p12_in`) -> `XMAIN_CONT` must open both 220 VAC poles and drop `dc12_bus` within `0.6 s` while `p12c` control stays alive.
3. **Door & Thermal Cutoff Check:** Open oven/fixture door switch (`door_ok = LOW`) or heat deck `TSW_NC_85C` past 85 °C -> `safe_ok` drops and stays latched OFF after recovery until manual `RESET`.
4. **Mutual Exclusion Check (`115200` Serial):**
   - In `MODE REFLOW`, send `DUT 1` or `LOAD 1` -> must answer `ERR MODE` and keep `D23`/`D24` LOW.
   - In `MODE TEST`, send `REFLOW START` -> must answer `ERR MODE` and keep `D22` LOW.
5. **Lead-Free Profile & Open-Thermocouple Fault:** Run `MODE REFLOW` + `REFLOW START`; verify peak reaches `230–245 °C` cleanly, then test broken thermocouple (`A0 < 0.25 V`) -> heater drops within `2 s`, cooling blower stays ON, alarm latches.
6. **DUT Overcurrent & EEPROM Persistence:** Send `LIMIT DUT 1.5`, cycle power (`Setup()` keeps outputs OFF), enter `MODE TEST` + `DUT 1` + `LOAD 1`, and inject `1.9 A` on `A1` -> DUT trips OFF within `1.5 s` and latches alarm.
7. **DUT Branch Short Isolation:** Short `dut_p` to `dut_n` -> `XFUSE_DUT` blows cleanly so the 12 V cooling bus (`cool_p, cool_n`) and control rail (`p12c`) both hold `> 10.5 V`.
