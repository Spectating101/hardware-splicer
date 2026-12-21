# First-Unit Bench Test Procedure — Agar Media Warmer

Run all checks sequentially on the first assembled unit before releasing to the lab.

## 1. Passive Safety & Continuity Tests (Mains Unplugged)
1. **Protective Earth Bond**: Measure resistance from IEC C14 `PE` pin to `AL6061-200X200X6` aluminum platen.
   - **Pass threshold**: `<= 0.5 Ω`.
2. **Insulation Resistance**: Measure resistance between IEC `L`/`N` (tied together) and `PE` / `5V` / `GND` using a 500 V DC insulation tester.
   - **Pass threshold**: `>= 10 MΩ`.
3. **Cutoff Chain Continuity**: With `G5LE-1-DC5` unpowered (`D8 = LOW`), verify `L` to heater lead 1 is open (`> 1 MΩ`). Temporarily energize `G5LE-1-DC5` with bench 5 V and verify `CS705025Y` + relay path conducts (`< 2 Ω`) with SSR bypassed.
4. **Thermistor Cold Calibration**: At `25.0 °C` ambient, measure `A0` pin voltage with 5 V rail powered via USB.
   - **Pass threshold**: `2.45 V <= V_A0 <= 2.55 V` (`R_NTC = 10.0 kΩ ± 2%`).

## 2. Firmware & Logic Functional Tests (USB 5V, Mains Off)
5. **Startup Grace & Fan Check**: Power on and confirm `D8` (`PIN_CUTOFF`) and `D9` (`PIN_HEATER`) stay `LOW` for the first `300 ms`, then `D8` goes `HIGH` and `MF40100V1-1000U-A99` tiny fan spins quietly (`~0.14 A` @ `5 V`).
6. **Timer Persistence Across Power Cut**: Press `Timer+` (`D3`) once to set `04:15` (`255 min`), power-cycle the controller, and confirm `104030003` TM1637 displays `04:15` from ATmega328P EEPROM (`0x0000-0x0004`).
7. **Probe Stuck Low / High Faults**:
   - Short `A0` to `GND` (`0 V`, `< 0.29 V`): confirm `D9` and `D8` drop `LOW` within `200 ms`, fault LED (`D13`) and active buzzer (`AI-2429-TWT-5V-R` via `D7`) latch ON, display shows `E-01`.
   - Disconnect `NTC` (`A0` pulled to `5 V`, `> 4.39 V`): confirm immediate `D9`/`D8` drop `LOW` and latched `E-01`.
   - Verify Reset button (`D2`) does NOT clear the latch while the fault remains, and DOES clear once `NTC` is reconnected and reading `< 46.5 °C`.

## 3. Live 230 V Thermal & Runaway Tests
8. **Mains Load & Power Limit**: Plug into 230 V AC through a wattmeter. Measure peak/sustained wall draw during warm-up.
   - **Pass threshold**: `90 W <= P_wall <= 115 W` (`<= 2300 W` 10 A breaker ceiling).
9. **Normal Warm-Up & Hold**: Place 2x prepoured agar plates on platen from `25–34 °C` ambient. Monitor platen surface with an independent calibrated thermocouple.
   - **Pass threshold**: Settles at `43.0 °C ± 1.0 °C`; maximum overshoot `<= 44.6 °C` (well below `50 °C ± 5 °C` switch and `52.0 °C` ceiling).
10. **Hot-Start Test**: Pre-warm platen to `49.0 °C` with external heat gun, power-cycle warmer.
    - **Pass threshold**: `D9` remains `LOW`, `D8` inhibits until `T < 46.5 °C`, then resumes normal `43.0 °C` hold without latching a false permanent fault.
11. **Detached Probe Test**: Detach NTC probe from platen into `34 °C` room air during heating.
    - **Pass threshold**: Firmware detects either rapid drop (`> 1.5 °C / 2.5 s`) or missing temperature rise (`< 0.25 °C` over `35 s` at `>= 90%` duty), drops `D8` (`E-02`), and platen stays `< 50.0 °C`.
12. **Heater Switch Failed-Closed Simulation**: Bypass `G3MB-202P-DC5` SSR load pins with a test jumper while running at `43 °C`.
    - **Pass threshold**: Firmware detects temperature rising `>= 0.30 °C` while `D9 = LOW` after `4 s` settle, drops `G5LE-1-DC5` (`D8 = LOW`, `E-03`), and platen peaks `< 50.0 °C`.
13. **Hardware Bimetallic Thermal Switch Verification**: Temporarily jumper `G5LE-1-DC5` contacts in a supervised test and verify `CS705025Y` opens the heater circuit at `50.0 °C ± 3 °C` (never reaching `52.0 °C`).
14. **Electronics Thermal Envelope**: After 2 hours holding at `34.0 °C` ambient, measure internal enclosure temperature near `Arduino Uno` and `HLK-5M05`.
    - **Pass threshold**: Internal electronics ambient `< 65.0 °C` (design prediction `55.0 °C < 85.0 °C`).
