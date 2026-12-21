# Acrylic Strip Bender — Assembly & Wiring Guide

## 1. Mechanical Assembly
1. **Heating Bar Subassembly:**
   - Use the `ALFB-25-12-600` (600 x 25 x 12 mm 6063-T5 aluminum bar). Bore two 6.35 mm axial blind holes (one from each end, ~150 mm deep) for the two `CIR-2061/120V` cartridge heaters coated with `MG Chemicals 860-60G` thermal compound.
   - Drill and tap M4 holes in the center underside of the aluminum bar (using `McMaster-Carr 91292A113` M4 stainless screws and lock washers) for:
     - `WT4-K-48-TT` M4 washer Type-K thermocouple probe (clamped firmly with M4 stainless screw + spring lock washer so it cannot vibrate loose).
     - One `AUPO BF192` 192 C thermal cutoff fuse coated with `860-60G` thermal compound and clamped under an insulated aluminum saddle bracket in direct thermal contact with the bar (the second `BF192` in the BOM is used to destructively verify the lot trip temperature in `design/test_procedure.md`).
     - Protective earth (PE) bonding lug (M4 screw + star washer).
   - Mount the aluminum bar into the `CA-SIL-600-30` calcium-silicate insulating channel using G10 standoffs so the top 25 mm face is exposed for heating the acrylic bend line while the bottom and sides are thermally isolated from the workbench.

2. **Control Box (`Hammond 1458VD1B`):**
   - Mount `Mean Well LRS-75-12` PSU, `Arduino Uno Rev3` (`A000066`), and `Adafruit 1778` AD8495 breakout using `McMaster-Carr 92005A118` M3 screws and standoffs inside the enclosure.
   - Mount the `Omron G3NA-210B-UTU-DC5-24` SSR onto the `Omron Y92B-N50` heatsink (with `860-60G` thermal compound) using `92005A118` M3 fasteners inside the enclosure airflow path of the cooling fan (cooling the electronics, not blowing across the heating bar).
   - Cut a 120 mm exhaust/intake opening on the enclosure side panel; mount the salvaged `PFC1212DE` 12 V PWM server fan with `Qualtek 08125` wire finger guards fitted on **both** faces.
   - Cut panel openings for the `Schurter DD11.0111.1111` IEC C14 fused switched inlet, `E-Switch PV6F240SS` fault-reset pushbutton, and `VCC 1091QM1-5V` panel fault LED indicator.

## 2. Electrical Wiring
### High-Voltage Mains (110 V AC, `Alpha Wire 5856/7-WH005` 16 AWG PTFE Wire & 6x `WAGO 221-413` Splices)
- **Mains Cord:** Connect `Tripp Lite P006-006` (NEMA 5-15P to IEC C13) to the `Schurter DD11.0111.1111` inlet. Fit two `Littelfuse 0215010.MXP` (10 A, 250 V) fuses in the dual fuse drawer.
- **Protective Earth (16 AWG, Blocks 1-2 bridged `WAGO 221-413`):** Bond IEC PE pin via two bridged `WAGO 221-413` blocks (4 external ports) directly to the Hammond enclosure chassis stud, the aluminum heating bar PE lug, and the `LRS-75-12` FG terminal.
- **Switched Line (Hot, 110 V AC, Blocks 3-4 `WAGO 221-413`):**
  - Block 3: Switched IEC Line -> `LRS-75-12` `L` terminal (12 V PSU input) and `G3NA-210B-UTU` load terminal `1 (L1)`.
  - Block 4: `G3NA-210B-UTU` load terminal `2 (T1)` -> parallel feed to one lead of each `CIR-2061/120V` cartridge heater.
- **Switched Neutral (110 V AC, Blocks 5-6 `WAGO 221-413`):**
  - Block 5: Switched IEC Neutral -> `LRS-75-12` `N` terminal and the inlet lead of the installed `AUPO BF192` 192 C thermal cutoff fuse (insulate TCO leads with fiberglass sleeving; keep TCO body clamped to the aluminum bar).
  - Block 6: Outlet lead of `AUPO BF192` -> parallel return to the second lead of each `CIR-2061/120V` cartridge heater.

### Low-Voltage Control & Fan (5 V / 12 V DC)
- **12 V Rail (`LRS-75-12` `+V` / `-V`):**
  - Connect `+12 V` and `GND` to Arduino Uno `VIN` and `GND`.
  - Connect `+12 V` (Pin 2) and `GND` (Pin 1) to salvaged `PFC1212DE` fan. Connect fan PWM (Pin 4) to Arduino **Pin 9** (`PIN_FAN`). Heat-shrink and stow fan tachometer wire (Pin 3) after `[FT-SRVFAN-SPIN]` bench verification. Tie Arduino `GND` to `LRS-75-12` `-V` common.
- **SSR Control:**
  - Arduino **Pin 3** (`PIN_HEATER`) -> `G3NA-210B-UTU` input `+` (Pin 3).
  - Arduino `GND` -> `G3NA-210B-UTU` input `-` (Pin 4).
- **Temperature Probe (`Adafruit 1778` AD8495 + `WT4-K-48-TT`):**
  - Connect `WT4-K-48-TT` Yellow (`+`) and Red (`-`) leads to AD8495 `+` and `-` screw terminals.
  - Connect AD8495 `VCC` -> Arduino `5V`, `GND` -> Arduino `GND`, `OUT` -> Arduino **Pin A0** (`PIN_TEMP`).
- **Operator Interface:**
  - `E-Switch PV6F240SS` Reset Button between Arduino **Pin 2** (`PIN_RESET_BTN`) and `GND` (uses internal pull-up).
  - `VCC 1091QM1-5V` Panel Fault LED (5 V rated, built-in resistor) anode to Arduino **Pin 13** (`PIN_FAULT_LED`) and cathode to `GND`.

## 3. First Power-Up Procedure
1. Verify continuity from mains PE pin to enclosure and heating bar (< 0.1 ohm), and verify > 10 Mohm isolation between mains Live/Neutral and PE/heating bar.
2. Flash `firmware/bender/bender.ino` to the Arduino Uno over USB before applying 110 V AC.
3. Disconnect one heater AC lead first; power on 110 V mains, confirm fan spins smoothly, `LRS-75-12` outputs 12.0 V, and AD8495 reads ambient (~1.375 V at 25 C).
4. Test probe-unplugged safety (disconnect thermocouple wire -> fault LED lights and SSR control pin 3 drops to 0 V immediately).
5. Power off, reconnect heater lead, and execute `design/test_procedure.md`.
