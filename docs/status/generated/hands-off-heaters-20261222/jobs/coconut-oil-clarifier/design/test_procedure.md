# Coconut Oil Clarifier — First-Unit Test Procedure

## 1. Salvaged Donor First Tests (`phone-android-cracked`)
Before using the salvaged 5 V USB charger from `phone-android-cracked` (`SALV-PHONE-CHG5V`), complete and record all donor verification checks:
- **[FT-PHONE-BOOT]**: Confirm donor phone/charger charges and boots stably with no overheating or charger whine.
- **[FT-PHONE-CAM]**: Inspect donor phone camera/status during initial donor triage (confirm donor is functional, non-swollen unit per salvage protocol).
- **[FT-PHONE-WIFI]**: Confirm donor Wi-Fi joins during baseline donor check (verifies board/charger power stability under load).
- **[FT-PHONE-SDK]**: Verify Android version (>= 7.0 / SDK 24) per salvage record; inspect salvaged 5 V USB charger output under 0.5 A dummy load: must hold `4.75 V – 5.25 V` for 30 min with ripple < 100 mVpp and case temp < 55 °C.

## 2. Electrical Safety & Continuity Bench Checks (Unpowered)
- **Earth Bond**: Measure IEC C14 PE pin to 304SS pot and control enclosure: `< 0.10 Ohm`.
- **Mains Isolation**: Measure resistance between `L`/`N` (with fuse installed) and `PE` / 5 V GND / 12 V GND: `> 10 MOhm` at 500 VDC.
- **Backup Thermal Cutoff**: Confirm `KSD301-M-90C` is closed (`< 0.2 Ohm`) at ambient `25–35 °C`.

## 3. Sensor, Lid Switch & Actuator Checks (Heater Disconnected)
- **NTC Probe Calibration**: Verify `A0` voltage matches divider curve within `±0.05 V` (`2.50 V` at 25 °C, `1.15 V` at 55 °C).
- **Open/Short Probe Fault**: Unplug NTC probe (`A0 -> 5.0 V`) and short probe (`A0 -> 0.0 V`) in turn; verify `D3` (SSR) drops to `0 V` within `< 200 ms`, red LED flashes, and LCD reads `FAULT: PROBE / HEATER OFF`. Reconnect probe and press Fault Reset (`D7`) to verify clean recovery.
- **Lid Open Red Light**: Lift clamshell lid through full `0° -> 155°` travel; verify microswitch opens, `AD16-22DS-12V-RED` flashes at `2 Hz`, stirrer pauses, and LCD reads `LID OPEN! RED!`. Close lid and verify stirrer resumes and red LED turns off.

## 4. Full Thermal & Loose-Probe Integration Test (With 4.2 kg Coconut Oil)
- **Heat-up & Hold (`55.0 – 60.0 °C`)**: Fill vessel with 4.2 kg coconut oil, close lid, power on. Verify oil heats smoothly to `57.5 ± 0.5 °C`, never exceeds `59.0 °C` (`< 60.0 °C` limit), and stays `>= 55.0 °C` for 2 hours.
- **Loose Probe Test**: Lift NTC probe out of thermowell onto `30 °C` bench while heating; verify firmware trips `FAULT: PROBE` and cuts heater SSR within `38 s` (or `< 1 s` when already warm) before oil rises past `59.5 °C`.
- **Electronics Thermal Envelope**: At `35 °C` ambient, verify control enclosure internal air temp stays `< 60 °C` (`< 85 °C` limit) after 2 hours continuous run.
