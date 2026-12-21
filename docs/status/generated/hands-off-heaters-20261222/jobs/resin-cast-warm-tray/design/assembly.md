# Assembly & Wiring Guide — Resin-Cast Warm Tray

## 1. Mechanical Assembly
1. Degrease the underside of the aluminum tray (`AL-TRAY-220x160`) with isopropyl alcohol.
2. Bond the 220V 80W silicone heater pad (`KEENOVO-150x150-220V-80W`) centrally to the underside using its factory PSA backing, rolling out air bubbles.
3. Clamp/bond the 73 C thermal cutoff fuse (`SF70E`) directly against the aluminum underside adjacent to the heater pad using thermally conductive silicone adhesive.
4. Bond the NTC thermistor probe (`NTC-10K-B3950-WP`) firmly into a thermally coupled pocket/bracket on the underside edge of the tray (away from direct heater edge hot-spots, inside the tray footprint).
5. Place the silicone/cork thermal base pad (`SIL-CORK-220x160`) beneath the heater assembly on a non-conductive stand-off frame so bottom heat loss is minimized.
6. Mount the electronics inside the vented ABS enclosure (`1591XXDSBK`): Arduino Uno R3 (`A000066`), Mean Well `IRM-05-5`, Omron `G3MB-202P-DC5` SSR, GY-521 `MPU-6050` bolted rigidly flat to the base floor (component side / +Z-axis facing UP), 0.96" `SSD1306` OLED, and the three panel pushbuttons (`B3F-1000`).

## 2. Wiring (Exact Connections)
### Mains 220 V AC Side (1.0 mm² H05V-K wire, sleeved terminals)
- **IEC C14 Inlet (`4304.6061`, 2A 250V fuse, fed by `17239-10-B1` Type O mains cord):**
  - `L` (Live, brown) -> Panel switch -> 2 A Fuse -> `IRM-05-5` AC/L AND `SF70E` thermal fuse -> `G3MB-202P-DC5` Load pin 1 -> Heater pad lead 1.
  - `N` (Neutral, blue) -> `IRM-05-5` AC/N AND Heater pad lead 2.
  - `PE` (Earth, green/yellow) -> Bolted star-washer ground lug directly to the aluminum tray (`AL-TRAY-220x160`).

### Low-Voltage 5 V & Signal Side (24 AWG wire)
- `IRM-05-5` `+V` (5 V) -> Arduino `5V` pin, OLED `VCC`, GY-521 `VCC`, 10k pull-up resistor (`MFR-25FBF52-10K`) top leg.
- `IRM-05-5` `-V` (GND) -> Arduino `GND`, SSR input `-` (pin 4), OLED `GND`, GY-521 `GND`, NTC probe lead 2, button commons.
- `D3` -> SSR input `+` (pin 3).
- `A0` -> Junction of 10k pull-up resistor (`5V`) and NTC probe lead 1 (`GND`).
- `A4` (`SDA`) -> OLED `SDA` & GY-521 `SDA`.
- `A5` (`SCL`) -> OLED `SCL` & GY-521 `SCL`.
- `D2` -> Start/Pause button (`B3F-1000`).
- `D5` -> Timer Mode button (`B3F-1000`).
- `D4` -> Fault Reset button (`B3F-1000`).

## 3. Persistent EEPROM Layout (ATmega328P Internal EEPROM)
- `0x00..0x03`: Magic (`0x52545731`)
- `0x04..0x05`: Cumulative `tipCount` (`uint16_t`)
- `0x06..0x07`: Ring-buffer write index `logWriteIdx` (`uint16_t`)
- `0x08..0x09`: Selected `timerPresetMin` (`uint16_t`, 0/30/60/90/120 min)
- `0x10..0x8F`: 16-entry `TipLogEntry` ring buffer (8 bytes each: `uptimeSec`, `tempTenthsC`, `tiltTenthsDeg`)

## 4. First Power-Up
1. Verify protective earth continuity (< 0.1 ohm) from IEC C14 PE pin to the aluminum tray before applying mains.
2. Flash `design/firmware/tray_ctrl/tray_ctrl.ino` over USB before connecting 220V mains.
3. Verify serial output and OLED bar respond, NTC reads room temperature (~25–32 C), and tilting the tray > 35 deg latches `FAULT_TIPPED_OVER` and logs to EEPROM.
4. Connect 220V AC and confirm tray stabilizes at 38.0 C +/- 0.5 C.
