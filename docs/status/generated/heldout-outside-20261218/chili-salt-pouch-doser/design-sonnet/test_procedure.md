# First-unit bench tests

Record every value. Do not run production until all pass.

## Salvaged wiper motor
| ID | Measurement | Pass |
|---|---|---|
| T1 / FT-WIPER-SPIN | Current-limited 12 V bench supply, run both directions; check park switch terminals are separate from the brush leads; insulation of brush leads to case | Smooth both ways; leads isolated from case |
| T2 / FT-WIPER-GEAR | Worm-gear backlash; push the output by hand, unpowered | Holds; backlash under 5 degrees; no stripped teeth |
| T3a / PICKUP-SALV-WIPER-MOTOR-RPM | No-load and belt-loaded rpm at 12 V | 40-60 rpm; otherwise choose another motor |
| T3b / PICKUP-SALV-WIPER-MOTOR-I_DRAW_A | Running current with carriage; stall current, held under 1 s | Stall 1.5-10 A; running 2.5 A or less |

Also measure the output shaft diameter and length before ordering the clamp hub.

## Salvaged ATX power supply
Do these with nothing but the test load connected, before wiring it into the doser. Never open the case.

| ID | Measurement | Pass |
|---|---|---|
| P0 | Label and condition: 12 V rating, input voltage range or selector, smell, fan | Label shows 12 V at 13 A or more in total (use one output rail rated that high if the label splits them); accepts 110-115 V (selector set to 115 V if fitted); no burn smell, bulged vents or rattling fan |
| FT-ATX-PSON | Join PS_ON (green) to COM (black) and switch on | Starts and stays on; fan turns; 5VSB (purple) reads about 5 V |
| P1 | 12 V (yellow to black) with no load, then with a 5-10 A load for 10 min (resistor or car lamps) | 11.4-12.6 V both times. If it will not hold this without a load on the 5 V rail, use another unit |

## Electronics
| ID | Measurement | Pass |
|---|---|---|
| T4 | A0 volts with empty cup, then with 100, 200, 300, 400 g reference weights | 0.50 V +/-0.03 at empty; 10.0 mV/g +/-0.1; 400 g reads about 4.5 V. Put the measured values in `VOLTS_AT_0_G`, `VOLTS_PER_G` |
| T5 | A1 volts against a multimeter in series with the motor, running and briefly stalled. Adjust the A1 resistor to GND (start at 1 k) | About 0.118 V/A +/-20%; stall reading under 4.5 V. Set `SENSE_V_PER_A`; set `STALL_AMPS` midway between running and stall, at most 4 A if running allows |
| T6 | D8/D9 level at each end; unplug each switch | HIGH only at its own end, within 1 mm; unplugged reads HIGH |

## Function (scope or serial log, kitchen scale accurate to 0.5 g or better)
| ID | Test | Pass |
|---|---|---|
| T7 | Gate open and close time (slow-motion video) | 0.1 s or less each; no leak when closed; solenoid under 70 C after 30 min of cycling |
| T8 | 20 pouches in a row, weigh each | Each 247-253 g (the first one too); cycle under 18 s; nothing spilled beyond 1 g per pouch |
| T9 | Repeat 5 pouches with the hopper nearly full and nearly empty, or with the outlet partly restricted (about 18-45 g/s) | Each 247-253 g; cycle under 25 s at the slowest |
| T10a | Block the carriage at mid travel with a wooden block (hands clear) | Backs off, at most 3 pushes of under 1.5 s each, then alarm, all off |
| T10b | Freeze the signal: replace A0 with a fixed voltage equal to the empty-cup reading at the start of a cycle | Gate closes within 4 s, alarm, all off |
| T10c | Unplug the load cell | Alarm, no motion, gate closed |
| T10d | Close off the hopper | Alarm within 4 s of gate opening |
| T10e | Press E-stop while filling and while moving | Motor and gate lose power at once; fault follows |
| T11 | One hour continuous run, including the jam test T10a repeated 5 times | Supply never shuts down or restarts; 12 V stays 11.4-12.6 V; zero drift under 2 g; motor, box and supply case under 60 C; wall power 60 W or less on average and current under 4 A |

## Food safety
Clean and dry all SUS304 parts before first fill. Check no lubricant or metal chips can fall into the cup.
