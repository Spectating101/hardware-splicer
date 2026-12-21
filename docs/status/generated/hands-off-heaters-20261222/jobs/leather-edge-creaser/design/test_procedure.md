# Bench Test Procedure: Leather Edge Creaser

## 1. Cold & Safety Checks (Unpowered)
1. **Protective Earth Continuity**: Measure resistance from IEC C14 `PE` pin to the aluminum enclosure AND to the aluminum heating block. Pass: `< 0.1 Ω`.
2. **Mains Insulation**: Measure resistance from `L` and `N` (switch ON) to `PE`. Pass: `> 10 MΩ` at 500 V DC (or open on multimeter).
3. **Series Cutoff Fail-Safe**: Verify `G5LE-1-DC5` `COM` to `NO` is open (`> 10 MΩ`) when 5 V is unpowered or `D4` is `LOW`.
4. **Thermal Fuse Continuity**: Measure across `SF188E` leads at room temp. Pass: `< 0.5 Ω`.

## 2. Low-Voltage & Sensor Checks (USB 5V Only, Mains Unplugged)
1. **ADC Calibration**: Apply `1.375 V` (`25 °C` equivalent) and `2.000 V` (`150 °C` equivalent) or check live thermocouple vs reference thermometer at ambient (`25–35 °C`). Pass: `±2 °C` agreement.
2. **Probe Fault — Open / Stuck High (`5.0 V`)**: Disconnect `AD8495` output or pull `A0` to `5 V`. Pass: within `500 ms`, `D3` (`heater`) = `0 V` and `D4` (`cutoff`) = `0 V`, latched until reset.
3. **Probe Fault — Short / Stuck Low (`0.0 V`)**: Pull `A0` to `GND`. Pass: within `500 ms`, `D3` = `0 V` and `D4` = `0 V`, latched until reset.
4. **OLED Readout**: Verify bar/status updates on `SSD1306` at `0x3C` without freezing the `100 ms` control loop.

## 3. Powered Heating & Runaway Checks (110 V AC Mains)
1. **Heat-Up & Hold**: From room temperature (`~25–35 °C`), power ON and log block surface temperature with an independent calibrated thermocouple for 15 minutes.
   - Pass: reaches `150 ± 3 °C` within 10 minutes, steady-state ripple `< ±2 °C`, peak temperature never exceeds `160 °C` (strict ceiling `185 °C`).
2. **Electronics Enclosure Thermal Check**: After 30 minutes at `150 °C` block temp in `~30–35 °C` ambient, measure internal enclosure air and `IRM-05-5` case temp.
   - Pass: internal electronics `< 65 °C` (scaled to 35 °C ambient `< 85 °C`).
3. **Mains Current Draw**: Measure AC current on clamp meter during full heat-up.
   - Pass: `0.9–1.05 A` (`~100–115 W` <= `1650 W` limit).
4. **Probe Detachment Fault**: Unbolt `TC-K-M6-1M` from cold block and turn ON while heating.
   - Pass: firmware detects `< 1.0 °C` rise within `25 s`, drops `D3` and `D4` to `0 V`, block never exceeds `185 °C`.
5. **SSR Switch-Failed-Closed Simulation**: Temporarily jumper across `G3MB-202P` AC load terminals while keeping `G5LE-1-DC5` in series; allow block to reach `150 °C`.
   - Pass: when firmware commands `D3 = LOW` and temperature continues rising past `160 °C` (or rises `> 1.5 °C` over `5 s`), `D4` (`cutoff`) drops to `0 V`, `G5LE-1-DC5` opens AC circuit, and peak block temp remains `< 175 °C` (well below `185 °C`).
6. **Fault Reset Check**: While faulted, press `D2` reset while block is still `> 155 °C` (must stay latched); cool below `155 °C` and press `D2` (must clear and resume normally).
