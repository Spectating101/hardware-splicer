# Assembly, Wiring, and First Power-Up Guide — Benchtop Agar Media Warmer

## 1. Design Basis & Ambient Reading
- **Ambient temperature reading followed**: This design explicitly follows the pattern reader's `ambient_c = 34.0 °C` reading from the client's request (*"yesterday's weather hit 34C outside, which is why the bench felt warm"*), rather than the second reader's omitted value. All thermal envelope calculations and enclosure ventilation margins are verified at `34.0 °C` ambient.
- **Working & safety temperatures**: Target plate-hold temperature is `43.0 °C` (keeps prepoured agar media liquid without gelling, with a `9.0 °C` safety margin below the `52.0 °C` hard ceiling and `2.0 °C` margin below the `50 °C ± 5 °C` bimetallic switch minimum trip). Three independent layers enforce `<= 52.0 °C`:
  1. Software PD+I control (`D9` -> `G3MB-202P-DC5` SSR, 2.0 s time-proportioning window) clamps duty to 0% above `44.2 °C`.
  2. Firmware safety supervisor (`D8` -> `G5LE-1-DC5` series cutoff relay) inhibits above `47.5 °C` (`46.5 °C` hysteresis) and latches OFF at `>= 51.8 °C` or on runaway, SSR stuck closed, probe out-of-range, or detached probe.
  3. Hardware bimetallic thermal switch (`CS705025Y`, 50 °C NC) wired directly in series with the 230 V AC heater phase.
- **Salvage rationale**: All three catalogued donors (`hair-dryer-used`, `server-rack-fans`, `server-psu-12v`) were rejected because their voltage, power, trip temperature, or airflow ratings conflict with safe 230 V / <= 52 °C agar warming (see `salvage_rejected_because` in `machine.json`).

## 2. Mechanical Assembly
1. **Enclosure preparation (`1554YAGY`, `300x240x120 mm`)**:
   - Cut rear panel opening for the fused IEC C14 mains inlet (`DD11.0111.1111`, fitted with `4301.1405` fuse drawer and `0218002.MXP` 2 A slow-blow fuse).
   - Cut front panel openings for the Seeed Grove TM1637 4-digit display (`104030003`), three panel-mount pushbuttons (`RP3502ABLK`: Reset/Start, Timer+, Timer-), 5 mm red fault LED (`WP7113ID`), and active piezo buzzer (`AI-2429-TWT-5V-R`) aperture.
   - Drill side ventilation slots for the electronics bay (`effective_r_th_ja_k_per_w = 14.0 K/W` at `1.5 W` dissipation -> `55.0 °C` internal max at `34.0 °C` ambient).
2. **Heated platen & thermal stack**:
   - Bond the `SRH-200-230V-100W` silicone rubber heater pad cleanly to the underside of the `AL6061-200X200X6` aluminum platen (`200x200x6 mm`).
   - Mount the `CS705025Y` 50 °C thermal switch tightly against the platen edge/underside with thermal paste and M3 screws so it senses platen temperature directly.
   - Bond the `NTCLE100E3103JB0` 10k NTC probe into a shallow blind hole/groove on the platen edge using thermally conductive epoxy (ensuring `lag_s <= 2.0 s` and mechanical strain relief so the lead cannot pull loose).
   - Mount the platen on silicone/phenolic standoffs inside the upper warming bay, keeping the electronics compartment thermally isolated underneath.
   - Mount the tiny 5 V `MF40100V1-1000U-A99` (40x40x10 mm) fan on the side wall of the upper warming hood with a gentle diffuser baffle to circulate warm air uniformly across prepoured agar plates.
3. **Protective earth (PE)**:
   - Bolt a dedicated green/yellow `1.0 mm²` PE conductor with star washers directly from the IEC C14 PE pin to the aluminum warming platen (`AL6061-200X200X6`).

## 3. Complete Electrical Wiring (Every BOM Part Connected)

### A. 230 V AC Mains & Heater Power Chain (`1.0 mm²` silicone-insulated wire)
- **Line (Brown)**: IEC C14 `L` (fused 2 A, switched) -> split to:
  1. `HLK-5M05` AC-DC module `AC_L` input pin.
  2. `CS705025Y` 50 °C NC bimetallic thermal switch terminal 1 -> `CS705025Y` terminal 2 -> `G5LE-1-DC5` cutoff relay `COM` -> `G5LE-1-DC5` `NO` contact -> `G3MB-202P-DC5` SSR load pin 1 -> SSR load pin 2 -> `SRH-200-230V-100W` heater lead 1.
- **Neutral (Blue)**: IEC C14 `N` -> split to `HLK-5M05` `AC_N` input pin and `SRH-200-230V-100W` heater lead 2.
- **Protective Earth (Green/Yellow)**: IEC C14 `PE` -> aluminum platen ground lug (`M4` bolt + lock washer).

### B. 5 V Low-Voltage Logic, Sensors, & Drivers (`0.25 mm²` hookup wire)
- **5 V Bus (`+5V` / `GND`)**: `HLK-5M05` `+Vout` -> `Arduino Uno` `5V` pin, `TM1637` `VCC`, `NTC` pull-up resistor, `G5LE-1-DC5` coil `+`, and `MF40100V1-1000U-A99` fan `+` (`Red`). `HLK-5M05` `-Vout` -> `Arduino Uno` `GND` (common ground bus).
- **Heater SSR (`G3MB-202P-DC5`)**: Input `+` (pin 3) -> `Arduino D9` (the `-DC5` model includes an internal input series resistor drawing ~10 mA at 5 V); Input `-` (pin 4) -> `GND`.
- **Independent Cutoff Relay Driver (`G5LE-1-DC5`)**:
  - `Arduino D8` -> `1k Ω` (`CFR-25JB-52-1K` #1) -> Base of `PN2222ABU` #1; Emitter -> `GND`.
  - Collector -> `G5LE-1-DC5` coil `-` and `1N4148` #1 anode; `G5LE-1-DC5` coil `+` and `1N4148` #1 cathode -> `+5V`.
  - Note: Relay is wired Normally Open (`NO`), so `D8` MUST be `HIGH` for the heater to receive power.
- **Tiny Circulation Fan Driver (`MF40100V1-1000U-A99`)**:
  - `Arduino D6` -> `1k Ω` (`CFR-25JB-52-1K` #2) -> Base of `PN2222ABU` #2; Emitter -> `GND`.
  - Collector -> Fan `-` (`Black`) and `1N4148` #2 anode; Fan `+` (`Red`) and `1N4148` #2 cathode -> `+5V`.
- **Temperature Probe (`NTCLE100E3103JB0`)**:
  - `+5V` -> `10k Ω 1%` (`MFR-25FBF52-10K`) -> node `A0` (`Arduino A0`).
  - Node `A0` -> `NTCLE100E3103JB0` -> `GND`.
  - `100 nF` ceramic capacitor (`FG28X7R1H104KNT06`) connected across `A0` to `GND` at the Arduino header.
- **Timer Display (`104030003` Grove TM1637 4-digit module)**: `VCC` -> `+5V`, `GND` -> `GND`, `CLK` -> `Arduino D10`, `DIO` -> `Arduino D11`.
- **User Controls (`RP3502ABLK` x3)**:
  - Reset / Fault-Clear button: `Arduino D2` to `GND` (internal pull-up).
  - Timer +15 min button: `Arduino D3` to `GND` (internal pull-up).
  - Timer -15 min button: `Arduino D4` to `GND` (internal pull-up).
- **Fault Indicator LED & Buzzer**:
  - `Arduino D13` -> `1k Ω` (`CFR-25JB-52-1K` #3) -> `WP7113ID` anode; cathode -> `GND`.
  - `Arduino D7` -> `1k Ω` (`CFR-25JB-52-1K` #4) -> Base of `PN2222ABU` #3; Emitter -> `GND`; Collector -> `AI-2429-TWT-5V-R` `-`; `+5V` -> `AI-2429-TWT-5V-R` `+`.
- **EEPROM Persistence**: Timer duration (`15-480` min, default `240` min) is stored in ATmega328P internal EEPROM (`0x0000` magic `0xA5`, `0x0002` uint16 minutes, `0x0004` CRC8).

## 4. First Power-Up Procedure
1. **Verify before plugging in**: Confirm 2 A fuse (`0218002.MXP`) is fitted in `4301.1405` drawer inside IEC inlet, continuity from IEC `PE` pin to aluminum platen is `< 0.5 Ω`, and `230 V` mains wiring has `>= 4 mm` creepage/clearance from all 5 V logic traces.
2. **Low-voltage check first**: Power the Arduino Uno via USB (with IEC mains unplugged). Verify `A0` reads ~`2.018 V` at `34 °C` / `2.500 V` at `25 °C`, TM1637 alternates temperature and `04:00` timer, Timer+/Timer- adjust duration by 15 min, and tiny fan spins gently.
3. **Mains power-up**: Unplug USB, close enclosure lid, plug into 230 V 10 A mains outlet, and flip IEC rocker switch ON. Confirm platen heats smoothly to `43.0 °C` and holds without exceeding `44.2 °C`.
