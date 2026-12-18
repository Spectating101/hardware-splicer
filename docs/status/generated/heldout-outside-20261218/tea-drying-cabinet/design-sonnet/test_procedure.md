# First-unit bench tests

Record every reading. Stop on any fail.

## Salvaged fan, before fitting it
| ID | Measurement | Pass |
|---|---|---|
| FT-SRVFAN-SPIN | Spin on a current-limited 12 V bench supply; drive PWM and watch tach pulses | Speed follows PWM, tach pulses present, no grinding, hub intact |
| PICKUP-SRV-FAN-120-I_DRAW_A | Current at 100 percent PWM, 12.0 V (also check the label) | 1.00 to 1.17 A |
| PICKUP-SRV-FAN-120-AIRFLOW_CFM | Rated airflow from the data sheet for the label's model number | 90 to 130 CFM |

If the client's fan fails either PICKUP check, do not use it: find another surplus fan that passes (about NT$80-250).
Many server fans draw more than 1.17 A, so check this first.

## Cold checks, unpowered
| ID | Measurement | Pass |
|---|---|---|
| T1 | HS50 resistance | 3.1 to 3.5 ohm |
| T2 | +12 V to GND, and heater terminals to the metal liner | No short; liner over 1 Mohm |
| T3 | Continuity through both thermostats | Closed at room temperature |

## Powered
| ID | Measurement | Pass |
|---|---|---|
| T4 | Rail voltage with heater on and fan running | 11.40 to 12.60 V |
| T5 | Total input current, heater full on, fan at 55 percent and again at 100 percent | 5.0 A or less; power 60 W or less |
| T6 | MOSFET case temperature after 20 min | Below 60 C |
| T7 | Vent airflow (bag-fill timing at the outlet) | 1.5 to 2.5 m3/h |
| T8 | Air speed above each shelf at holding duty (vane or hot-wire meter, 5 points) | Average 0.2 m/s or more on each |
| T9 | Warm-up from room temperature, empty | Reaches 38 C (record the time) |
| T10 | Hold 30 min, reference thermometer at both shelves | 38 to 42 C; below-to-above-shelves drop 4 C or less |
| T11 | Heatsink and nearest XPS or wood surface at full heat | Sink below 95 C; XPS and wood below 70 C |
| T12 | Stop the fan (unplug its tach wire, then separately block the rotor with a plastic rod through the guard) | Heater off within 5 s and stays off; FAULT on serial |
| T13 | Disconnect the TMP36 output (pull A0 to GND) | Heater off within 2 s |
| T14 | Heat the 65 C thermostat alone with a hair dryer | Heater current drops to zero |
| T15 | Load 2 shelves with a known mass of wet cloth, run 1 h, weigh | About 10 g or more water lost; record it |
| T16 | Finished mass and outside size, door closed | Under 8000 g; within 400 x 350 x 500 mm |
