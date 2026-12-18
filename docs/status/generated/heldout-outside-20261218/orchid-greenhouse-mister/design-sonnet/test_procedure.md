# First-unit bench tests

Record every reading. Stop at the first failure.

## Salvaged fans (do these first, one fan at a time)
| ID | Test | Pass |
|---|---|---|
| FT-SRVFAN-SPIN | Spin on a 12 V current-limited supply, drive the PWM wire, read the tach | Speed follows PWM, tach pulses, no grinding or melted hub |
| PICKUP-SRV-FAN-80-12V-PWM-I_DRAW_A | Read the label, then measure full-speed current at 12 V | 1.0 to 1.5 A running |
| PICKUP-SRV-FAN-80-12V-PWM-AIRFLOW_CFM | Read the datasheet for the label part number | 60 to 90 CFM |

A fan outside these limits is rejected. Do not use it.

## Electrical (no water)
| Test | Pass |
|---|---|
| Rail polarity and voltage at the input connector | 11.4 to 12.6 V, correct polarity (a charging battery above 12.6 V is outside the design; see assembly.md) |
| 3 A fuse fitted, resistance from 12 V to GND with power off | No short |
| Pull-down test: hold the Uno in reset with power on | Both fans at minimum speed. PWM wire below 0.8 V |
| PWM response at 490 Hz (Arduino default) | Each fan settles at a middle speed. If a fan ignores it, set Timer1 to 25 kHz and retest |
| Fan current at duty 145 | 0.45 A each or less |
| Total current with pump running wet and both fans, 1 s average | 2.5 A or less, 30 W or less |

## Water
| Test | Pass |
|---|---|
| Pump pressure at the nozzle tee, gauge, pump running | 1.5 bar or more |
| Both nozzles | Fine mist, no jet or dribble; no drip 5 s after stop |
| Flow: collect both nozzles for 60 s | 25 to 80 mL |
| Leaks, 10 pulses | None, dry bay stays dry |
| Wetness rise from one 0.5 s pulse, starting near 65 % | Sensor stays below 82 %; mist reaches the sensor (if not, move it or lengthen `PULSE_MS`) |
| Level sensor: drain the tank below the sensor while pumping | Pump stops within 3 s and stays off; restarts within 20 s of refill |
| Unplug the level sensor | Pump stays off |

## Sensor calibration
| Test | Pass |
|---|---|
| A0 voltage with the sensor dry | 0 to 0.2 V |
| A0 voltage with the sensor evenly soaked | Record it; put it in `V_AT_100` and in machine.json (at least 0.5 V above dry) |
| Wet the sensor past 74 % | Pump does not run |

## Run
| Test | Pass |
|---|---|
| Bench air speed at cutting height, 5 points | Mean 0.20 to 2.0 m/s |
| 6 h run on the real battery rail | Completes; rail stays 11.4 V or more; record Wh used and water used |
| Bench after 6 h | Cuttings damp, no standing water |
| Inside-box air temperature at 38 C (or add the measured rise to 38) | Below 60 C |
| Weight, empty and full | Record both |
