# First-unit bench tests

Record every reading. Stop at the first failure.

## Salvaged parts: at pickup and before assembly

| ID | Test | How | Pass |
|---|---|---|---|
| PICKUP-DONOR-PSU-24V-1A5-V_OUT | Supply voltage rating | Read the label | 24 V DC, enclosed supply |
| PICKUP-DONOR-PSU-24V-1A5-I_OUT_A | Supply current rating | Read the label | 1.5 A |
| P1 | Supply under load | 16 Ω, 50 W resistor on the output for 10 min, meter across it | 22.8-25.2 V, no shutdown, case under 60 °C |
| PICKUP-DONOR-BLOWER-24V-V_NOM | Blower voltage rating | Read the label | 24 V DC |
| PICKUP-DONOR-BLOWER-24V-I_DRAW_A | Blower current | Label, then meter on a 24 V current-limited supply | 0.2-0.35 A running |
| FT-COPIER-BLOWER | Blower spin test | Run at 24 V, current-limited. Check data sheet for the label part number | Starts, no rattle or grinding; data sheet at least 25 m³/h and 120 Pa; at most 80 x 80 x 30 mm |
| FT-COPIER-STEPPER | Copier stepper (not used here) | Nothing to test; the stepper is left in the donor | Recorded as not used |
| FT-INKJET-MOTOR | Inkjet motor (not used here) | Nothing to test; only the supply is taken | Recorded as not used |
| FT-INKJET-ENC | Inkjet encoder (not used here) | Nothing to test; only the supply is taken | Recorded as not used |

## Assembled unit

| ID | Test | How | Pass |
|---|---|---|---|
| T0 | Part sizes, before cutting | Caliper the pan, shaft, hub, standoffs, gearmotor and blower (including lugs and outlet) against `cooler_assembly.step` | Pan outside 205-207 mm; shaft, hub and standoffs put the basket floor at 135 ± 1 mm. If not, change the layout before cutting |
| T1 | Rail voltage | Meter on the +24 V rail, idle and running | 22.8-25.2 V |
| T2 | Buck output | Meter at Uno VIN, set before connecting | 8.5-9.5 V |
| T3 | Idle safety | Power on, do not press start, 1 min | Fan and tray stay off |
| T4 | Current draw | Meter in series with the supply: start, run, and hold the tray by hand (use a cloth, finger clear of the rim) | Run under 0.7 A. Held tray at most 1.45 A. Supply never drops out |
| T5 | Motor figures | A0 voltage (1 V = 1 A), free and briefly stalled (under 2 s) | Free 0.03-0.2 A, stalled 0.7-1.2 A. If stalled is under 0.7 A, lower `JAM_COUNTS` to about half of it |
| T6 | Fan inlet temperature | Thermocouple under the pan floor at the fan inlet. 200 g hot roast, shutter fully open | At most 90 °C, and above 70 °C for less than 60 s. **If not, stop: open the bypass further or fit a fan rated for the measured temperature** |
| T7 | Bean cooling | Room as warm as practical. 200 g at about 200 °C. Probe the beans at 240 s | 60 °C or below. If above, close the shutter a little, then repeat T6 |
| T8 | Blower in place | Meter in series with the blower, pan and tray fitted | Current at most 0.35 A; air felt leaving the base slot |
| T9 | Tray speed | Count turns for 1 minute with 200 g beans | At least 6 rpm (expected about 40) |
| T10 | Jam that frees | Block the tray for 1 s, then release | Pauses, reverses, then turns again within 5 s |
| T11 | Jam that stays | Hold the tray for 60 s | Short retries about every 20 s. Fan keeps running |
| T12 | Cycle end | Time one cycle | All off at 600 s ± 5 s. A second press runs again |
| T13 | Temperatures | After two back-to-back roasts, touch probe on motor, L298N, buck, PETG near the pan | Each at most 70 °C |
| T14 | Size and mass | Ruler and scale | Within 220 x 220 x 180 mm, under 1800 g |
| T15 | Scatter and chaff | One full roast | No beans thrown out, no chaff build-up at the fan |
