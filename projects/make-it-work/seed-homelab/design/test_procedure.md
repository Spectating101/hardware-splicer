# Seed Home Lab Donor Teardown & BenchBring-Up Procedure

## 1. Donor Intake Before Wiring Mains
1. **Dead-battery UPS enclosure:** Wearing gloves, pull out and recycle old lead-acid batteries; clean any acid residue and measure earth continuity from IEC ground pin to chassis (`< 0.1 ohm`).
2. **Server PSU (12 V):** Identify `PS_ON` pin, bridge through a 1 kOhm test jumper, measure `12.0-12.3 V` unloaded and under a `5 A` car bulb / resistive dummy load; discard if fan rattles or voltage sags `> 0.4 V`.
3. **Broken 3D printer (24 V PSU + extrusion frame):** Unplug heater cartridge & bed completely, switch selector to `220 V`, test `24.0 V` output with a multimeter; square the 2020 extrusions to mount the Machine #2 work bay cleanly.
4. **Android overhead phone:** Charge strictly while supervised on a fire-safe tile; recycle immediately if battery shows swelling; confirm RTSP/MJPEG video over USB tethering or local Wi-Fi.

## 2. Dry Bench Bring-Up
1. Power only `PSU_12V_5A` with Bay switches OFF. Confirm ATmega2560 responds `PONG` to `PING` and `STATUS` shows plausible ambient temperature (`15-35 C`).
2. Leave Reset unpressed; confirm `safe_ok = 0` and Bays 1-3 remain unpowered even if relays click.
3. Press Reset pushbutton (`PB_NO_10A`); confirm `SAFE=1`, then press E-stop mushroom and check `CONTACTOR_12VDC_50A` drops and stays latched off after release.
4. Exercise `LIMIT 2 2.0` -> power-cycle `PSU_12V_5A` -> verify Bays 1-3 boot OFF and Bay 2 still trips on a `2.5 A` dummy load.
