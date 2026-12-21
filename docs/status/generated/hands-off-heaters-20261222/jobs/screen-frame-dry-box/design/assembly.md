# Screen Frame Dry Box — Assembly & Wiring Guide

## Design Basis & Environmental Reading
- **Ambient temperature reading followed:** This design follows the **55.0 °C** worst-case ambient specification (`ambient_c = 55.0 °C`) for electronics thermal margin (`55.0 °C + 1.2 W * 15.0 K/W = 73.0 °C < 85.0 °C` ceiling), while targeting a controlled drying chamber temperature of **44.0 °C** (software hard cutoff at **50.0 °C**, strictly below the client's **55.0 °C** maximum).
- **Mains supply:** 230 VAC, 50 Hz (Surabaya, Indonesia), 10 A shop breaker; total peak draw is **365 W** (~1.6 A).
- **Timer EEPROM persistence:** Selected drying duration (`timer_mins`, default 60 min, adjustable in 5 min steps from 5 to 180 min) is stored in ATmega328P internal EEPROM at addresses `0x00` (magic byte `0xA5`) and `0x01` (`uint8_t` minutes) so settings survive power cuts.

## 1. Donor Disassembly & Inspection
1. **Broken 3D Printer (`printer-3d-broken`):**
   - Check the 24 V PSU (`LRS-350-24-SALVAGED`) AC voltage selector switch on the side of the casing and set it firmly to **230 V** before any mains test. Inspect terminal shroud; discard any frayed silicone heated-bed leads or cracked thermistors.
   - Disassemble the 2020/2040 aluminum extrusions (`ENDER3-FRAME-2020`) and corner brackets. Retain straight 2020 extrusions and existing T-nuts.
2. **Server Rackmount Fan (`server-rack-fans`):**
   - Inspect `PFC1212DE-SALVAGED` (12 V, 4-pin PWM) for smooth bearing spin. Fit the 120 mm wire finger guard (`FG-120MM`) before bench testing.

## 2. Mechanical Assembly
1. **Drying Frame & Cabinet:** Assemble the salvaged 2020 aluminum extrusions (`ENDER3-FRAME-2020`) into a `500 x 500 x 600 mm` open-rack drying frame using M5x12 socket head cap screws (`M5X12-SHCS-304`) threaded into the tapped `extrusion2020.center_bore` ends and corner brackets with M5 T-nuts (`M5-TNUT-2020`). Line the exterior sides, top, and hinged front door with 5 mm twin-wall polycarbonate insulating panels (`PC-5MM-PANEL`) leaving a filtered intake port at the lower fan duct and exhaust louver at the top.
2. **Air Circulation & Heater Subassembly:** Mount the salvaged 120 mm 12 V PWM blower (`PFC1212DE-SALVAGED`) with finger guard (`FG-120MM`) at the bottom intake plenum blowing across the 230 VAC 300 W finned PTC heater (`PTC-230V-300W`) mounted on ceramic standoffs. Bond the 10k NTC probe (`NCU18XH103J60RB`) directly onto the heated frame/air baffle downstream of the heater. Crimp (never solder) the backup 72 °C 10 A thermal fuse (`P0-72C-10A`) in the heated outlet plenum / upper baffle just downstream of the heater (so normal PTC fin temperatures do not nuisance-trip it, while chamber runaway above 72 °C permanently opens mains L).
3. **Electronics Enclosure (`160 x 110 x 53 mm`, 3.0 mm wall):** 3D-print the PETG control box (`ENCL-PETG-PRINT`) and bolt it onto the exterior front 2020 extrusion rail using `M5X12-SHCS-304` screws and `M5-TNUT-2020` T-nuts. Mount the Arduino Uno (`A000066`), 5 V buck (`LM2596-5V-BUCK`), safety cutoff relay (`SLA-05VDC-SL-A`), fan MOSFET (`IRLZ44N`), and panel UI (`PANEL-UI-KIT`: Start/Reset/T+/T- pushbuttons, fault LED, 2N2222A relay driver, 1N4148 flyback diode, and passive resistors/cap) inside the control box. Keep the salvaged 24 V PSU (`LRS-350-24-SALVAGED`), 24V->12V buck (`XL4015-12V-BUCK`), and heater SSR (`SSR-25DA`) mounted externally on the aluminum rail (cooled by intake air) so internal box electronics dissipation remains <= 1.2 W.

## 3. Wiring Table (No Placeholders)

| Signal / Circuit | From | To | Wire Gauge | Notes |
|---|---|---|---|---|
| Mains Line (L) | IEC C14 Inlet (`IEC-C14-10A`) + 10 A Fuse & Switch | 24 V PSU (`LRS-350-24-SALVAGED`) L & Safety Cutoff Relay (`SLA-05VDC-SL-A`) COM | 1.5 mm² | 230 VAC |
| Mains Switched L | Cutoff Relay NO -> 72 °C TCO (`P0-72C-10A`) | SSR (`SSR-25DA`) Term 1; Term 2 -> Heater (`PTC-230V-300W`) L | 1.5 mm² | Series dual-cut (relay opens in `STATE_DONE` & `STATE_FAULT`) |
| Mains Neutral (N) | IEC C14 Inlet N | Heater (`PTC-230V-300W`) N & 24 V PSU (`LRS-350-24-SALVAGED`) N | 1.5 mm² | 230 VAC |
| Protective Earth (PE) | IEC C14 Inlet PE | Aluminum Frame (`ENDER3-FRAME-2020`), PSU Earth, SSR Baseplate, & PTC Bracket | 1.5 mm² | Chassis ground |
| 24 V DC Bus | `LRS-350-24-SALVAGED` V+/V- | 24V->12V Buck (`XL4015-12V-BUCK`) & 24V->5V Buck (`LM2596-5V-BUCK`) | 0.75 mm² | 18 AWG |
| 12 V Fan Power | `XL4015-12V-BUCK` OUT+ | Fan (`PFC1212DE-SALVAGED`) Pin 2 (+12 V); Fan Pin 1 (GND) -> `IRLZ44N` Drain (Source to 12 V GND) | 0.75 mm² | Pin 4 PWM open (internal pull-up = 100%) |
| 5 V Logic Rail | `LM2596-5V-BUCK` OUT+/GND | Arduino Uno (`A000066`) 5V/GND, Relay Coil, SSR+, NTC Pull-up | 0.35 mm² | 22 AWG |
| Heater Control | Arduino `D3` | SSR (`SSR-25DA`) IN+ (IN- to GND) | 0.35 mm² | Active HIGH |
| Safety Cutoff | Arduino `D4` -> 1k Ω -> Q1 (`2N2222A`, `PANEL-UI-KIT`) | Cutoff Relay (`SLA-05VDC-SL-A`) Coil (+ `1N4148` flyback) | 0.35 mm² | HIGH = enabled |
| Fan Enable | Arduino `D5` -> 220 Ω (`PANEL-UI-KIT`) -> `IRLZ44N` Gate | `IRLZ44N` Gate (+ 10k Ω pull-down to GND) | 0.35 mm² | Digital ON/OFF (no low-side PWM chopping; cooldown hysteresis 36/33 °C) |
| Temp Probe | 5.0 V -> 10k Ω 1% (`PANEL-UI-KIT`) -> `A0` | `NCU18XH103J60RB` 10k NTC -> GND (+ 100 nF across `A0`-GND) | 0.35 mm² | 1% divider |
| Panel Buttons & LED | Arduino `D6` (Start), `D7` (Reset), `D8` (T+), `D9` (T-), `D13` (Fault LED) | `PANEL-UI-KIT` momentary switches to GND / Fault LED + 330 Ω to GND | 0.35 mm² | Internal pull-ups |

## 4. First Power-Up Notes
1. Verify continuity from IEC PE pin to the aluminum frame (< 0.5 Ω) and ensure zero short between L/N and PE.
2. Confirm 24 V PSU voltage selector is at **230 V** before connecting mains.
3. Disconnect heater mains lead first; power up controller, verify 5.00 V (+/-5%) and 12.0 V rails, verify `D4` (`cutoff`) pulls safety relay closed, and confirm `D5` spins the fan.
4. Reconnect heater mains, start a short cycle, and confirm temperature stabilizes near **44.0 °C**.
