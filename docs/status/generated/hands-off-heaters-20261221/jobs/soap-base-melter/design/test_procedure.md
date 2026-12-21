# Test Procedure: Soap-Base Melter

1. **Earth Continuity & Insulation Check (Unpowered):** Verify < 0.5 Ohm from the `IEC-C14-SW-10A` PE ground pin to `SS304-POT-1500` and `AL6061-SPREADER-150`. Verify `> 10 MOhm` isolation between mains `L`/`N` and the 5 V `HLK-5M05` secondary GND.
2. **5 V Rail & Actuator Check (Heater Disconnected):** Power `HLK-5M05` from 110 V AC via `IEC-C14-SW-10A` (`5x20-FUSE-5A` and `5x20-FUSE-0.5A-HOLDER` installed). Measure the 5 V rail across `ERS1EM471F16OT` under full actuator load (both `SRA-05VDC-CL` coils energized + `N20-6V-60RPM` stirring glycerin); pass if `4.75 V <= V5 <= 5.25 V`.
3. **Thermistor, OLED & Fault-Latch Check:**
   - At 28 C room temperature, verify `A0` measures `2.34 V +/- 0.05 V` (`MF52A103F3950 (A1)` + `0805W8F1002T5E` divider) and `X096-2864KSWPG01-H30` displays `28.0 C +/- 1.0 C`.
   - Unplug probe (open circuit, `A0 > 4.20 V`) and short probe (`A0 < 0.25 V`): verify `D4` (`PIN_CUTOFF`), `D3` (`PIN_HEATER`), and `D5` (`PIN_STIRRER`) all drop to `0 V` within 100 ms and remain latched LOW until the probe is restored and `B3F-4055` (`D6`) is held for `>= 200 ms`.
4. **65 C Hold & Overheat Cutoff Test (Wet Load):**
   - Fill `SS304-POT-1500` with 0.8 kg glycerin soap base, power on 110 V AC, and log pot temperature with an independent reference thermocouple.
   - Verify steady hold at `65.0 C +/- 1.5 C`, smooth stirring by `SS304-PADDLE-D3`, and peak temperature never exceeding `70 C` (well below the `78.0 C` limit).
   - Inject simulated probe temperature >= `75.0 C` (via decade box on `A0`): verify `D4` (`PIN_CUTOFF`) cuts heater power immediately, latches off, and ignores `B3F-4055` reset until simulated temperature drops below `68.0 C`.
5. **Hardware Thermal Fuse Check:** Confirm `< 0.5 Ohm` continuity across `SF76E-77C` at room temperature and verify tight thermal clamping to the lower wall of `SS304-POT-1500`.
