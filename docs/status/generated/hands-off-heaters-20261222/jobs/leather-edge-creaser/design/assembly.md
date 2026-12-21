# Assembly Guide: Leather Edge Creaser

## 1. Overview
A compact 110 V AC benchtop edge-creasing block for leathercraft (working temperature 150 °C, hard safety limit < 185 °C).
The 100 W 110 V cartridge heater (`CH-640-110V-100W`) inside a 6061-T6 aluminum block (`AL6061-CREASE-804035`) is controlled by an Arduino Uno (`UNO-R3-CH340`) through two series AC switches:
1. Primary proportional control: Omron `G3MB-202P-DC5` zero-cross SSR (`D3`).
2. Independent safety cutoff: Omron `G5LE-1-DC5` electromechanical relay (`D4`, driven by NPN transistor `2N2222A` with `1N4148` flyback diode and `1 kΩ` base resistor, defaulting OPEN on loss of power or MCU fault).
3. Passive hardware backup: `SF188E` 184 °C thermal fuse clamped directly to the aluminum block in series with the heater hot lead.

## 2. Mechanical Assembly
1. Machine the `80 × 40 × 35 mm` 6061-T6 aluminum block (`AL6061-CREASE-804035`) with:
   - Top edge-creasing grooves (`1.5 mm` and `2.5 mm` channels).
   - `Ø6.05 mm × 42 mm` reamed bore for `CH-640-110V-100W` cartridge heater.
   - `M6 × 1.0` tapped sensor hole `12 mm` from the heater bore for `TC-K-M6-1M`.
   - `M3` tapped clamp boss on the side face for `SF188E` 184 °C thermal fuse.
   - Two `M4` bottom mounting holes on `10 mm` tall PTFE thermal standoffs with insulating shoulder washers (no continuous metal screw bridge) bolted to the top lid of the `YM-150-ENC-KIT` aluminum enclosure so the electronics compartment stays isolated from block heat.
2. Coat `CH-640-110V-100W` lightly with high-temp anti-seize and insert fully; lock with an `M3` set screw.
3. Thread `TC-K-M6-1M` thermocouple into the `M6` bore until snug; route its braided lead into the enclosure and terminate to `ADA1778-AD8495` screw terminals (`+` yellow/chromel, `-` red/alumel).
4. Clamp the `SF188E` thermal fuse body firmly against the block with a metal saddle and `M3` screw (use uninsulated crimp ferrules and fiberglass sleeving; never solder `SF188E` leads).
5. Mount `OLED-096-I2C-SSD1306` display and the `D2` fault-reset momentary pushbutton (`YM-150-ENC-KIT`) on the front panel. Mount `IEC-C14-SW-3A` on the rear panel and connect mains using `IS-034-C13-18M`.

## 3. Mains & Low-Voltage Wiring
Use `18 AWG (0.75 mm², 300 V)` high-temperature insulated wire for all 110 V AC and protective-earth (`PE`) paths, and `22 AWG (0.33 mm²)` wire for all 5 V DC and sensor paths.
1. **Earth Ground (`PE`)**: Connect `IEC-C14-SW-3A` Earth (`PE`) lug directly to the `YM-150-ENC-KIT` aluminum chassis AND to `AL6061-CREASE-804035` via `M4` ring terminals and star lock washers (`< 0.1 Ω` continuity).
2. **110 V AC Hot (`L`) Path**:
   - `IEC-C14-SW-3A` `L` -> `3 A Slow-Blow Fuse` -> `Front Rocker Switch` -> splits to:
     - `IRM-05-5` AC-DC PSU `AC/L` input.
     - `G5LE-1-DC5` safety relay `COM` -> `NO` contact -> `G3MB-202P-DC5` AC load terminal 1 -> `SF188E` thermal fuse -> `CH-640-110V-100W` heater lead 1.
3. **110 V AC Neutral (`N`) Path**:
   - `IEC-C14-SW-3A` `N` -> `IRM-05-5` `AC/N` input AND `CH-640-110V-100W` heater lead 2.
4. **Low-Voltage (5 V DC) Wiring**:
   - `IRM-05-5` `+5V / GND` -> `UNO-R3-CH340` `5V` / `GND`, `ADA1778-AD8495` `VCC` / `GND`, `OLED-096-I2C-SSD1306` `VCC` / `GND`, and `G5LE-1-DC5` coil `+5V`.
   - `UNO-R3-CH340` `D3` -> `G3MB-202P-DC5` DC `+` input (`DC -` to `GND`).
   - `UNO-R3-CH340` `D4` -> `1 kΩ` resistor -> `2N2222A` base (emitter to `GND`, collector to `G5LE-1-DC5` coil `-`, coil `+` to `+5V`, `1N4148` flyback diode cathode to `+5V`).
   - `UNO-R3-CH340` `A0` <- `ADA1778-AD8495` `OUT` pin.
   - `UNO-R3-CH340` `A4` (`SDA`) / `A5` (`SCL`) -> `OLED-096-I2C-SSD1306` (via module onboard `4.7 kΩ` pull-ups to `+5V`).
   - `UNO-R3-CH340` `D2` -> Fault reset pushbutton to `GND` (internal `INPUT_PULLUP`).

## 4. First Power-Up Notes
1. Before connecting mains (`IS-034-C13-18M`), flash `design/firmware/creaser/creaser.ino` via USB and verify `D4` stays `LOW` if `A0` is unplugged.
2. Perform all cold insulation and earth-continuity checks in `design/test_procedure.md`.
3. Plug `IS-034-C13-18M` into a GFCI-protected 110 V outlet, verify initial temperature readout matches ambient, and observe smooth rise to `150 °C` without overshoot past `155 °C`.
