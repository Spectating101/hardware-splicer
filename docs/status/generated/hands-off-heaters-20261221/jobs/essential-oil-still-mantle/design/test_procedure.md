# First-Unit Test Procedure & Pass Thresholds

## 1. Pre-Power Electrical Safety & Rail Checks
- **T1.1 Protective Earth Continuity:** Measure resistance from IEC C14 PE prong to aluminum enclosure chassis and inner mantle cup ground lug. **Pass:** <= 0.10 Ω.
- **T1.2 Mains Insulation:** With heater switch ON and unit unplugged, measure L-to-PE and N-to-PE resistance at 500 V DC. **Pass:** >= 10 MΩ.
- **T1.3 Power Supply Rails (Heater Unplugged):** Power unit on 220 V AC mains. Measure `RS-25-12` output and `OKI-78SR-5/1.5-W36-C` output. **Pass:** 11.7–12.3 V DC and 4.90–5.10 V DC.

## 2. Sensor Calibration, Dial Display & Stirrer Checks
- **T2.1 Temperature Probe Curve:** Measure voltage at Arduino `A0` at 27.0 C ambient and in a 98.0 C stirred water bath. **Pass:** 4.03 V +/- 0.10 V at 27 C; 1.26 V +/- 0.06 V at 98 C.
- **T2.2 Dial Display Tracking:** Verify `85C1-DC5V` dial voltage/reading tracks `T / 150 * 5.0 V`. **Pass:** 0.90 V +/- 0.10 V at 27 C; 3.27 V +/- 0.10 V at 98 C.
- **T2.3 Magnetic Stirrer:** With 500 mL water + `F37110-0025` stir bar in flask, sweep `PTV09A-4020F-B103` knob min-to-max. **Pass:** Stir bar rotates smoothly without decoupling across entire sweep.

## 3. Closed-Loop Heating & Fault Protection Tests
- **T3.1 Steady 98 C Hold:** Heat 500 mL water from 27 C ambient. **Pass:** Reaches 98.0 C without exceeding 103.0 C overshoot, then holds 98.0 C +/- 1.5 C steady for >= 15 min; total wall draw <= 450 W (well below 2200 W / 10 A limit).
- **T3.2 Overtemperature Alarm Only (Do Not Drop Unit):** Warm probe past 108.0 C (e.g. hot oil/air test). **Pass:** `CPE-353` buzzer sounds (`D8` HIGH), heater `D5` turns LOW, magnetic stirrer `D6` and dial `D9` stay active (unit does NOT drop power or latch off); buzzer clears automatically when probe cools below 104.0 C.
- **T3.3 Loose / Open Sensor Wire Fault:** Disconnect NTC probe lead while heating. **Pass:** Heater `D5` goes LOW and stirrer `D6` stops immediately (< 50 ms), `alarm` `D8` and `fault_led` `D4` assert HIGH, and fault remains latched until probe is reconnected and `reset_btn` `D2` is pressed.
- **T3.4 Shorted Sensor Wire Fault:** Short `A0` to `GND`. **Pass:** Heater `D5` and stirrer `D6` stop immediately (< 50 ms) and latch fault until cleared and reset.
- **T3.5 Fallen-Off Probe Test:** Remove probe from cup into 27 C air while heating from cool state. **Pass:** Within 30 s of high-power heating (>= 85% duty) without >= 0.5 C rise, firmware latches sensor fault, cuts heater `D5` and stirrer `D6`, and sounds `alarm` `D8`.
- **T3.6 Electronics Thermal Margin:** After 30 min steady hold at 98 C in 27 C ambient, measure hottest component inside electronics bay (`RS-25-12` case / `G3NA` heatsink). **Pass:** < 85.0 C (design target ~61 C).
