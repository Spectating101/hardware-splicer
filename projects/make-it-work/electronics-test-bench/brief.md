# Job: Electronics Reflow & Automated Test Bench (Station 3)

Build Station 3 of the salvage-first micro-factory stack: a dual-mode surface-mount PCB reflow oven and automated 12 V DUT/salvaged-part test and grading bench docking onto the Seed Home Lab (Station 1) 12 V Bay 2 dock and hardwired safety loop, salvaging first from a used toaster oven, retired PC power supplies, server rack fans, cracked phone inspection camera, dead-battery UPS enclosure, and scanner/printer mechanics for ~NT$8,145 street cost.

## Hardware & Dock Architecture
- **Upstream Power & Interlock Dock:** Draws switched 12 VDC (<= 2.0 A steady / 3.0 A fused limit) from Station 1 Bay 2 alongside the isolated 12 VDC `host_safe_ok` interlock loop and a 115200-baud USB-serial connection to Bay 1's Linux host, plus a breaker-protected 220 VAC mains feed exclusively for the reflow chamber.
- **Layered Hardware Safety Chain:** Station 3 feeds `host_safe_ok` (`XHOST_RLY`), oven/fixture door interlock (`XDOOR_RLY`), local front-panel E-stop (`ESTOP_NC_10A`), and an 85 °C chassis thermal cutoff (`TSW_NC_85C`) in series through a latching 12 V safety relay (`XSAFE_RLY`) and 3-pole contactor (`XMAIN_CONT`) cutting both 220 VAC heater poles and the 12 V test bus together, with 3 A fuses isolating the DUT and cooling branches.

## Firmware Control & Protocol
Program the ATmega2560 bench controller (`arduino:avr:mega`, 115200 baud) with deterministic interlocks:
- **Commands:** `PING` -> `PONG`, `STATUS`, `MODE REFLOW|TEST`, `REFLOW START`, `REFLOW STOP`, `DUT <0|1>`, `LOAD <0|1>`, `GRADE`, `LIMIT DUT <a>`, `RESET`.
- **Mutual Exclusion:** `MODE REFLOW` forces DUT power and electronic load OFF (`DUT 1` and `LOAD 1` reply `ERR MODE`); `MODE TEST` forces the mains reflow heater OFF (`REFLOW START` replies `ERR MODE`).
- **Lead-Free Profile & Thermal Safety:** Ramps the chamber toward a 235 °C peak, transitions into forced fan cooling below 60 °C, and trips on open thermocouple (`< 0.25 V` for 3 scans), over-temperature (`>= 265 C`), or a stalled heat-up window (`< 4 C` rise over `8 s`).
- **Automated Grading, Watchdog & EEPROM:** `GRADE` checks loaded DUT rail voltage (`10.5–13.5 V`) and current inside the persisted EEPROM DUT limit (`LIMIT DUT <a>`, default `2.2 A`), cutting shorted DUTs within `1.5 s` on 2 overcurrent scans, shedding heater/DUT/load after `12 s` without host `PING`, latching on `safe_ok` loss with no auto-restart, and booting all active rails OFF across power cuts.


### Salvage first
Salvaged lines carry `"origin": "salvaged"` and a valid donor ID from `src/hardware_splicer/data/junk_devices.json` (`"donor": "<id>"`). A bought line of a kind some catalogued donor provides (supply, fan, stepper, pump, camera, battery, extrusion...) must say in `"why_not_salvaged"` why no donor was used. Salvage only parts the brief needs: an independent review blocks salvaged parts added to count donors, and bought-part reasons that do not hold.

### Salvaged mechanical fit
Mechanical salvaged BOM lines must declare `salvage_interfaces` keyed by BOM part_number in `design/machine.json`, with donor ID, catalogue part key and explicit native-mm axial gauge. See `docs/SALVAGE_FIT.md` for fields. Missing geometry/interface or kernel disagreement is HOLD and blocks acceptance; digital clearance does not certify the physical donor.
