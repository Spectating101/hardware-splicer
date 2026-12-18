# First-unit bench tests

## Donor tests (robot-vacuum wheel motor), before building around it

| ID | Test | Pass |
|---|---|---|
| FT-VAC-WHEEL | Turn each wheel by hand, then power its motor from a current-limited 12 V supply in both directions | turns smoothly both ways, no grinding or slipping teeth |
| FT-VAC-SERIAL | Roomba only, optional for this build (the main board is not reused): check the Open Interface answers on the serial port | record the result; no answer does not reject the motor if FT-VAC-WHEEL passes |
| FT-VAC-PACK | Measure the pack voltage under load (the pack is not reused) | record it: about 14 V confirms the motor's voltage class; a leaking or swollen pack goes to recycling |

## Build tests

Run all of these on the bench before installing.

| # | Test | Pass |
|---|---|---|
| 1 | Buck output, unloaded and with a 5 Ω 10 W resistor | 4.90 to 5.10 V; ripple under 100 mVpp |
| 2 | Battery resting 2 h: meter at the terminals, compare with A0 x 147/47 | within 0.05 V; else correct `BATT_DIVIDER` or `ADC_REF_V` |
| 3 | Motor current turning the full auger with pellets | 0.8 A or less (design 0.4 A) |
| 4 | Motor current with the auger held, a few seconds only | 1.5 to 3.0 A, or held at the driver's current limit if that is lower; must be at least 1.5 A, well above `JAM_AMPS` (1.1 A); else change the motor or `JAM_AMPS` |
| 5 | A1 voltage at a metered motor current | 1.1 V/A ± 15 %; else correct `SENSE_V_PER_A` |
| 6 | Set the clock to 05:59:50 | feed starts within 3 s of 06:00 and runs 24 to 26 s forward; repeat for 10:00, 14:00, 17:00 |
| 7 | Scope or two meters on D5 and D6 through a jam | never both high |
| 8 | Hold the auger 8 s into a feed | stops after about 3 s, reverses once for about 1 s, no further feeds until reset |
| 9 | Hold the auger 1.5 s, then release | no reverse; feed finishes at about 25 s |
| 10 | Feed A0 (through the divider input) from a bench supply at 12.28, 12.20, 12.16, 12.08 V, battery sense lead disconnected | 35 %: all feeds; 25 % and 20 %: dawn only; 10 %: none |
| 11 | LED during idle, feeding, skipped feed and lock-out | blinks about once a second |
| 12 | Total current from the battery between feeds | 0.7 W or less; if higher, recompute runtime before installing |
| 13 | Clock after 24 h with main power off | within 5 s |
| 14 | Weigh pellets from one 25 s run, three times | record the dose; agree it with the pond owner |
| 15 | Panel in clear midday sun | EPEVER shows charging; panel open-circuit voltage about 20 to 23 V |
| 16 | Charged battery, panel covered, feeder running normally for 96 h | all dawn feeds occur; resting voltage stays above 12.0 V |
| 17 | Hose spray on the closed box for 5 min, outlet fitted | dry inside, pellets dry |
| 18 | After 1 h in full sun | air inside the dry bay under 60 °C |
| 19 | Weigh the finished unit (box, panel, leads) without pellets | 6.0 kg or less |
