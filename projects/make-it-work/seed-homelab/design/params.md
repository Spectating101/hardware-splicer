# Seed Home Lab Firmware & Agent Protocol Parameters

## Serial Interface (115200 baud, newline terminated)
| Command | Action | Reply |
|---|---|---|
| `PING` | Resets the 15 s host heartbeat watchdog | `PONG` |
| `BAY <1\|2\|3> <ON\|OFF>` | Enables or cuts Bay 1-3 if no fault latches block it | `OK BAY <n> <ON\|OFF>` or `ERR FAULT` |
| `LIMIT <1\|2\|3> <amps>` | Sets current trip (`0.5` to `3.0` A, inside 3 A hardware fuse/PTC) and writes EEPROM | `OK LIMIT <n> <amps>` |
| `STATUS` | Reports enclosure temperature, currents (A), bay state, safety bit | `T=<C> I=<i1>,<i2>,<i3> B=<b1><b2><b3> SAFE=<0\|1>` |
| `RESET` | Clears latched software faults when `SAFE=1` and `T < 55 C` | `OK RESET` or `ERR CANNOT_RESET` |

## Default Thresholds & Scaling
- **EEPROM defaults:** Bay 1 `2.8 A`, Bay 2 `3.0 A`, Bay 3 `3.0 A` (`MAGIC = 0x48534C31`, bounded by 3 A branch PTC/fuses).
- **Fan staging:** `fan_low` (pin `25`) turns ON at `>= 36 C` (OFF `< 33 C`); `fan_high` (pin `26`) turns ON at `>= 46 C` (OFF `< 42 C`).
- **Over-temp shed:** at `>= 62 C`, sheds Bay 2 & Bay 3, forces `fan_high`, lights `alarm` (pin `27`).
- **Sensor scaling:** `A0` temp `0.5 V + 0.04 V/degC`; `< 0.25 V` for 3 scans = broken sensor wire -> fail-safe full cooling + work-bay shed. Current sensors `A1-A3`: `0.5 V/A` (0-10 A).
- **Watchdog:** if Bay 2 or Bay 3 is ON without a `PING` for `> 15 s`, both work bays shed automatically while Bay 1 compute remains powered for SSH inspection.
