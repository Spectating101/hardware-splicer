# Job: Salvaged Multi-Tool Fabricator (Station 2)

Build Station 2 of the salvage-first micro-factory stack: a dual-mode desktop 3D printer and light CNC/PCB isolation mill that docks onto the Seed Home Lab (Station 1) 24 V Bay 3 dock and hardwired safety loop, salvaging first from broken 3D printers, retired office laser copiers, cracked phones, server rack fans, and surplus linear hardware for ~NT$11,600 street cost.

## Hardware & Dock Architecture
- **Upstream Power & Interlock Dock:** Draws switched 24 VDC (<= 2.6 A steady / 3.0 A fused limit) from Station 1 Bay 3 alongside an isolated 12 VDC `host_safe_ok` interlock loop and a 115200-baud USB-serial control link to Bay 1's Linux host.
- **Layered Hardware Safety Chain:** Station 2 feeds `host_safe_ok` (`XHOST_RLY`), the enclosure door limit switch (`XDOOR_RLY`), a local emergency stop (`ESTOP_NC_10A`), and an 85 °C hardwired hotend/enclosure thermal switch (`TSW_NC_85C`) in series through a latching 12 V safety relay (`XSAFE_RLY`) and main 24 V contactor (`XMAIN_CONT`) before branch relays and PTC/fuse protection feed motion, toolhead, and cooling rails.
- **Salvage-First Mechanics & Vision:** Uses a salvaged Creality Ender-3 2020/2040 extrusion frame, PSU/stepper axes (`printer-3d-broken`), copier guide rods and optical endstops (`office-copier-laser`), a cracked Android phone nozzle/bed camera (`phone-android-cracked`), pulled Delta server blowers (`server-rack-fans`), and surplus linear/spindle hardware (`industrial-surplus-plc-vfd`).

## Firmware Control & Protocol
Program the ATmega2560 controller (`arduino:avr:mega`, 115200 baud) with deterministic safety locks:
- **Commands:** `PING` -> `PONG`, `STATUS`, `MODE PRINT|CNC`, `HOME`, `TEMP <c>`, `SPINDLE <0|1>`, `JOB START`, `JOB STOP`, `LIMIT SPINDLE <a>`, `RESET`.
- **Mutual Exclusion:** `MODE PRINT` forces CNC spindle outputs OFF (`SPINDLE 1` returns `ERR MODE`); `MODE CNC` forces hotend heater outputs OFF (`TEMP > 0` returns `ERR MODE`).
- **Thermal Runaway & Sensor Fault:** Detects broken thermistor (`< 0.25 V` for 3 scans), over-temperature (`>= 260 C`), or missing heat-up progress during active heating; immediately cuts heater, motion, and spindle while forcing fume/cooling fans ON and latching alarm.
- **Spindle Stall & Host Watchdog:** Cuts spindle and motion on 2 consecutive scans above the persisted EEPROM spindle limit (`LIMIT SPINDLE <a>`, default `2.5 A`), and sheds heater/spindle/motion if `PING` stops for more than `12 s` while keeping cooling ON.
- **Latching & Safe Reboot:** Upstream `safe_ok` loss drops every active output within `0.6 s` and refuses auto-restart until explicit `RESET` and re-command; power cuts restore the EEPROM spindle limit while keeping all motion, heater, and spindle outputs OFF on boot.


### Salvage first
Salvaged lines carry `"origin": "salvaged"` and a valid donor ID from `src/hardware_splicer/data/junk_devices.json` (`"donor": "<id>"`). A bought line of a kind some catalogued donor provides (supply, fan, stepper, pump, camera, battery, extrusion...) must say in `"why_not_salvaged"` why no donor was used. Salvage only parts the brief needs: an independent review blocks salvaged parts added to count donors, and bought-part reasons that do not hold.

### Salvaged mechanical fit
Mechanical salvaged BOM lines must declare `salvage_interfaces` keyed by BOM part_number in `design/machine.json`, with donor ID, catalogue part key and explicit native-mm axial gauge. See `docs/SALVAGE_FIT.md` for fields. Missing geometry/interface or kernel disagreement is HOLD and blocks acceptance; digital clearance does not certify the physical donor.
