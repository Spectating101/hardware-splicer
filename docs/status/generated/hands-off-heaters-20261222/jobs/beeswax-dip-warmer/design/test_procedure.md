# Beeswax Dip Warmer — Bench Test Procedure

## 1. Pre-Power Electrical & Safety Checks
1. **Earth Continuity**: Measure resistance between mains plug PE pin and inner `ZEBRA-12CM-SS304-POT`, outer `ZEBRA-18CM-SS304-POT`, and `Hammond 1590DD` chassis. Pass: `< 0.1 Ω`.
2. **Insulation Resistance**: With `RS601A-1010011BB` mains rocker switch ON and `G2R-1-E-DC5` safety relay open, measure resistance between Hot/Neutral tied together and PE. Pass: `> 10 MΩ`.
3. **5 V Rail Bench Check**: Power `RS-15-5` with heater disconnected. Measure 5 V bus (after `H30-160` polyfuse and LC filter) at idle (`0.15 A`) and with stirrer motor loaded (`1.0 A` / `5 W`). Pass: `4.75 V <= V_5V <= 5.25 V` (nominal `5.05 V` idle, `>= 4.80 V` at 1 A load).
4. **Thermistor Calibration & Faults**:
   - At 24 °C ambient, verify `A0` measures `0.627 V ± 0.03 V` and OLED displays `24.0 C ± 1.5 C`.
   - Unplug probe (`0 V` at `A0`): verify `D5` (SSR) drops to `0 V` immediately and `D6` (cutoff relay) drops to `0 V` within `1 s` with `FLT1` latched.
   - Short probe (`5 V` at `A0`): verify `D5` drops to `0 V` immediately and `D6` drops to `0 V` within `1 s` with `FLT1` latched.
5. **SSR Input Drive (`D5`)**: Verify `D5` to SSR `+` measures `>= 4.5 V` when commanded ON and `<= 0.2 V` when OFF or held in MCU reset (`10 kΩ` pull-down).
6. **Hardwired Thermal Chain Feedback (`D7`)**: With `D6` enabled, open the `KSD9700` series loop (or disconnect the `D7` sense lead). Verify `D5` drops to `0 V` immediately, `D7` drops below `0.3 V` (`1.0 kΩ` pull-down), firmware latches `FLT5` (`FAULT_SAFETY_CHAIN`) within `0.5 s`, `D6` drops to `0 V`, and reclosing the loop does NOT re-energize the heater until `XKB5858-W` `RESET` is pressed for `>= 200 ms`.

## 2. Thermal Control & Safety Tests (1.0 kg Beeswax)
1. **Heat-Up & Hold**: Start at `24 °C` ambient with 1.0 kg beeswax. Record time to reach `78 °C` (~15–20 min) and steady-state temperature over 30 min. Pass: settles at `78.0 °C ± 1.0 °C`, peak never exceeds `81.0 °C` (well below `92.0 °C`).
2. **Stirrer Activation**: Verify `JGA25-370` stirrer remains OFF while wax is solid (`< 63 °C`), ramps smoothly on once `T >= 63.0 °C`, and stays ON without chatter until cooled `<= 60.5 °C`.
3. **Detached Probe Test**: Clamp probe in `24 °C` room air while vat is heating. Pass: within `40 s` of full-power command below `75.5 °C`, firmware detects no temperature rise, latches `FLT4` (`FAULT_PROBE_DETACHED`), and cuts `D6` (`0 V`).
4. **Simulated Overheat & Hardware Cutoff**: Warm probe in test bath past `88.5 °C`. Pass: firmware latches `FLT2` (`FAULT_OVERHEAT`), drops `D6` (`0 V`), and cuts mains completely; pressing `RESET` while `T >= 82 °C` does NOT clear fault; pressing `RESET` after cooling below `82 °C` clears fault. Verify physical `KSD9700` opens near `90 °C ± 3 °C`.
5. **Stuck-Closed Switch Fault**: Bypass/short SSR AC terminals while running at `78 °C`. Pass: as temperature rises `>= 1.2 °C` above `79.0 °C` with `D5 = LOW`, firmware latches `FLT3` (`FAULT_SWITCH_STUCK`) and drops `D6` (`0 V`) well below `92.0 °C`.
6. **Control Box Thermal Envelope**: After 1 h continuous operation at `24 °C` ambient, measure internal `Hammond 1590DD` air and `Y92B-A100` SSR heatsink temperature. Pass: `< 85.0 °C` (expected `<= 65 °C`).
