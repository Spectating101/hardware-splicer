# Assembly Instructions: Soap-Base Melter

## 1. Pot, Heater, and Thermal Safety Mounting
1. Clean the flat underside of the `SS304-POT-1500` 1.5 L 304 stainless steel melting pot and the `AL6061-SPREADER-150` 150 mm x 3 mm aluminum heat spreader plate.
2. Bond the `KN-S150-110V300W` 110 V 300 W silicone heater pad flush against the underside of `AL6061-SPREADER-150` and bond the spreader to the pot base using `RTV-THERMAL-50G` high-temperature RTV silicone adhesive so there are no air gaps. Seat the pot onto the insulated stand of `ENCL-ABS-200X120X75` (keeping all control electronics in the separate ventilated lower/side compartment).
3. Bond the `MF52A103F3950 (A1)` 10 kOhm NTC thermistor probe and the `SF76E-77C` 77 C thermal fuse directly to the lower outer wall of `SS304-POT-1500` (5 mm above the bottom rim) using `RTV-THERMAL-50G` thermal epoxy and a mechanical strain-relief clamp (`lag_s <= 2.0 s`). Sleeve the `SF76E-77C` leads with fiberglass/silicone tubing.

## 2. 110 V AC Mains & Heater Power Wiring (`18 AWG` silicone wire from `WIRING-KIT-MELTER`)
1. Install the `IEC-C14-SW-10A` fused IEC C14 mains inlet (fitted with `5x20-FUSE-5A` 5 A slow-blow fuse) and rocker switch into the side cutout of `ENCL-ABS-200X120X75`.
2. Connect the chassis earth (PE) lug directly to the `SS304-POT-1500` metal pot body and `AL6061-SPREADER-150` via a ring terminal and lock washer.
3. Wire switched 110 V AC Line (`L`) in series through: `SF76E-77C` thermal fuse -> NO/COM contacts of `SRA-05VDC-CL` #1 (safety cutoff relay, driven by `D4`) -> NO/COM contacts of `SRA-05VDC-CL` #2 (heater PWM relay, driven by `D3`) -> `KN-S150-110V300W` heater lead 1. Connect heater lead 2 back to switched Neutral (`N`).
4. Branch switched `L` through `5x20-FUSE-0.5A-HOLDER` (0.5 A fuse) to `HLK-5M05` AC input pin 1, and switched `N` to `HLK-5M05` AC input pin 2, keeping >= 6 mm creepage/clearance from all low-voltage traces on the `WIRING-KIT-MELTER` perfboard.

## 3. 5 V Control, Sensing, and Stirrer Wiring (`22 AWG` silicone wire from `WIRING-KIT-MELTER`)
1. Connect `HLK-5M05` `+5V` and `0V` outputs across `ERS1EM471F16OT` (470 uF 25 V electrolytic, observing polarity) and `CC0603KRX7R9BB104` #1 (100 nF 50 V ceramic), then feed the Arduino Uno Rev3 (`A000066`) `5V` and `GND` pins.
2. Wire the `X096-2864KSWPG01-H30` 0.96" I2C OLED display module to `5V`, `GND`, `A4` (`SDA`), and `A5` (`SCL`), mounted in the front panel window of `ENCL-ABS-200X120X75`.
3. Wire the `MF52A103F3950 (A1)` NTC probe between `A0` and `GND`, with one `0805W8F1002T5E` (10 kOhm 1%) resistor from `5V` to `A0`, and `CC0603KRX7R9BB104` #2 (100 nF) from `A0` to `GND` for ADC noise filtering.
4. Wire the `B3F-4055` tactile reset pushbutton between `D6` and `GND` on the front panel (uses internal `INPUT_PULLUP`).
5. Assemble three identical `AO3400A` N-channel MOSFET low-side driver stages on the perfboard, each with one `0805W8F1002T5E` 10 kOhm gate pull-down to `GND` and one `SS14` flyback diode across the inductive load (`+5V` to MOSFET drain):
   - `D3` -> `AO3400A` #1 gate -> `SRA-05VDC-CL` #2 (heater PWM relay coil) + `SS14` #1.
   - `D4` -> `AO3400A` #2 gate -> `SRA-05VDC-CL` #1 (independent safety cutoff relay coil) + `SS14` #2.
   - `D5` -> `AO3400A` #3 gate -> `N20-6V-60RPM` stirrer motor + `SS14` #3.

## 4. Stirrer Mounting & Firmware Bring-Up
1. Mount `N20-6V-60RPM` to the insulated pot lid bracket of `SS304-POT-1500` and couple its 3 mm D-shaft to `SS304-PADDLE-D3` so the 304 SS paddle clears the pot floor by 5 mm.
2. With `KN-S150-110V300W` disconnected, connect `A000066` via USB and flash `design/firmware/soap_melter/soap_melter.ino` (`arduino:avr:uno`).
3. Verify ambient temperature (~28 C) on `X096-2864KSWPG01-H30`, stirrer rotation, and relay click behavior before sealing the enclosure and connecting the mains heater load.
