# First-unit bench tests

Record every reading. Any fail means stop.

## Donor kettle (before cutting it up; unplugged)
| ID | Test | Pass |
|---|---|---|
| FT-KETTLE-HEAT | Element resistance; insulation from each terminal to metal body (500 V insulation tester) | no open or short; insulation 2 Mohm or more |
| PICKUP-KETTLE-HEATPLATE-POWER_W | Cold resistance with leads zeroed, P = 110^2 / R | **11.5 to 13.4 ohm (900 to 1050 W)** and nameplate, if readable, agrees |
| FT-KETTLE-STAT | Thermostat and thermal fuse continuity; read the printed temperature ratings | both closed cold; rating 95 C or higher |
| FT-KETTLE-PUMP | Kettle pump: not used in this design | not applicable |

## New 5 V adapter and buzzer
| Item | Test | Pass |
|---|---|---|
| Adapter label | Read it | 5 V, 1 A or more, BSMI mark, case intact |
| Adapter output | Voltage at no load and with 5 ohm 10 W resistor (1 A) | 4.9 to 5.2 V no load, 4.75 V or more loaded; case not too hot to hold after 30 min |
| Buzzer | Wired and mounted in the closed box with its film, set D7 high (pull the low float wire) and listen at the farthest working spot with the shop's usual noise | clearly heard. If not, fit a louder buzzer |
| Buzzer current | Meter in series at 5 V | 50 mA or less |

## Donor washer valve (before fitting)
| ID | Test | Pass |
|---|---|---|
| FT-WASH-VALVE | Coil label and resistance; plunger moves and seals; screen clean; insulation from coil terminals to water (500 V tester, valve filled) | label AC 110 V; coil not open or shorted; 2 Mohm or more; no scale or cracks |
| (valve) | On tap pressure with needle valve after it: switch 20 times, then leave off 30 min; measure current when on | opens every time; no drip when off; 0.2 A or less |
| FT-WASH-LEVEL | Pressure switch: not used in this design | not applicable |
| FT-WASH-MOTOR | Motor: not used in this design | not applicable |

## Electrical, before water (electrician)
| Test | Pass |
|---|---|
| Earth continuity: pan, shield, heatsink to plug earth pin | under 0.1 ohm |
| Insulation L+N to earth, heater connected, charger disconnected | 2 Mohm or more |
| Ground-fault plug test button | trips |
| 5 V rail with relay and alarm on | 4.75 to 5.25 V |

## Logic, heater disconnected from mains (watch serial at 115200 and the SSR LED)
| Test | Pass |
|---|---|
| Probe in ice water, then in 48 C water, against a reference thermometer | A0 = 40 mV/C; error at 48 C within 0.5 C (otherwise adjust the gain) |
| Lift the low float / open its wire (water below 100 mm) | SSR LED off at once; alarm within 3 s; stays latched |
| Raise the high float | relay off and alarm within 3 s |
| Unplug the probe | relay and SSR off and alarm within 5 s; still on after reconnecting |
| Unplug the probe for 2 s only | no lockout |

## Wet tests, full mains
| Test | Pass |
|---|---|
| Leak check, pan full to the rim, 30 min | no drip near the plate or box |
| Wall power meter, heater and valve on | 1100 W or less, under 10 A |
| Heat from 25 C with fill closed | reaches 48 C; thermostat and fuse do not trip; underside shield stays dry |
| Fill rate at tap | 0.3 to 0.5 L/min |
| Hold 6 h with a real bean batch, reference thermometers at top, middle and bottom | all 46.5 to 49.5 C; no false lockout; level stays 40 to 90% |
| Block the standpipe | fill stops and alarm before 95% (190 mm) |
| Open the heater circuit (unplugged to disconnect, then run) | lockout and alarm. Time it: the full-size bath is about 10 times slower than the simulation, so allow up to 5 min |
| SSR heatsink and box temperature after 1 h, room at or near 38 C | heatsink under 80 C; inside box under 60 C |
