# Assembly Guide — Laminating Roller-Bed Warm Platen

## 1. Mechanical Assembly
1. Mount the 200 x 150 x 10 mm 6061-T6 aluminum platen (`A6061P-200-150-10`) above the enclosure top deck with a 10 mm thermal air gap using the hardware supplied with `1456PH1WHBU`.
2. Bond the Keenovo 230 V AC 400 W silicone heater pad (`KNH-200x150-230V-400W`) cleanly to the underside of the aluminum platen.
3. Bolt the 100k NTC thermistor (`104NT-4-R025H42G`) in a ring lug and the 130 °C manual-reset thermal cutoff switch (`KSD301-130C-MR`) directly to the underside/edge of the aluminum platen with thermal paste.
4. Mount the salvaged 12 V 120 mm PWM server fan (`PFC1212DE-SALVAGED`) with the two 120 mm wire finger guards (`08149`) on intake and exhaust sides using M4 fasteners, exhausting across the SSR heatsink wall and toward the platen cooling duct.
5. Mount the Omron SSR (`G3NA-210B-UTU-DC5-24`) with thermal paste directly onto the internal aluminum/steel enclosure wall in the fan airstream, along with the Mean Well `LRS-75-12` PSU, Arduino Uno (`A000066`), Pololu 5 V buck (`2850`), 16x2 I2C LCD (`DFR0063`), and Start/Reset pushbutton (`MB2011SS1W01-RO`).

## 2. Wiring & EEPROM Allocation
- **230 V AC Mains (18 AWG / 0.82 mm^2 300V UL1015)**: IEC C14 fused inlet (`DD11.0111.1111`, fitted with `0218005.MXP` 5 A 250 VAC 5x20 mm time-lag fuse) -> DPST switch -> Line splits to:
  1. `LRS-75-12` AC L/N + PE chassis earth.
  2. Heater loop: Line -> `KSD301-130C-MR` (130 °C manual-reset NC cutout) -> `G3NA-210B-UTU-DC5-24` SSR AC terminals -> `KNH-200x150-230V-400W` -> Neutral.
- **Earth Grounding (18 AWG green/yellow)**: Bond PE from IEC C14 inlet directly to the metal enclosure chassis and the aluminum platen (`A6061P-200-150-10`) with star washers.
- **Low-Voltage DC (18 AWG for 12 V fan; 22 AWG / 0.33 mm^2 for 5 V logic/signals)**:
  - `LRS-75-12` +12 V (`+V`) -> Server fan Pin 2 (`+12 V`) and Pololu `2850` `VIN` (protected by `LRS-75-12` built-in hiccup OCP).
  - `LRS-75-12` DC Common (`-V`) -> Server fan Pin 1 (`GND`), Pololu `2850` `GND`, and Arduino `GND` bus.
  - Pololu `2850` `+5 V` out -> Arduino `5V` pin, LCD `VCC` (`DFR0063`, verify address jumpers set to `0x27`), and 10k NTC pull-up (`MFR-25FRF52-10K`).
  - Signal & power `GND` bus -> LCD `GND`, NTC (`104NT-4-R025H42G`) low side, Reset button (`MB2011SS1W01-RO`) low side, and SSR `-` input.
  - Arduino `D3` -> SSR `+` input.
  - Arduino `A0` -> NTC divider midpoint (10k to 5 V, 100k NTC `104NT-4-R025H42G` to GND).
  - Arduino `D9` -> Fan Pin 4 (`PWM`), `D2` -> Fan Pin 3 (`TACH`), `D4` -> Reset button (`MB2011SS1W01-RO`) to GND.
  - Arduino `A4/A5` -> LCD `SDA/SCL`; onboard Uno LED (`D13`) mirrors fault latch state.
- **Non-Volatile EEPROM (ATmega328P)**: Addresses `0x0000–0x0001` store magic `0xA55A` and `0x0002–0x0005` store the `float` setpoint (`110.0 °C`) so the setpoint survives power cuts.
