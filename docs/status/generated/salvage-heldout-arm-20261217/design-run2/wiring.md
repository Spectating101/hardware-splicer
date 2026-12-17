# Electrical & Pneumatic Wiring Specification

## 1. Power Distribution

- **Primary Supply (`ENDER3-PSU-24V`)**: Salvaged 24 V DC, 14.6 A (350 W) enclosed switching PSU from `printer-3d-broken`.
  - **AC Mains Input**: 110 V AC (Taiwan mains) via fused IEC inlet switch; verify PSU voltage selector switch is set to `115 V` before energizing. Earth ground (`PE`) bonded to PSU chassis and `ARM-BASE-PLATE`.
  - **24 V DC Bus**: Protected by a `5 A` inline automotive/blade fuse (`WIRING-HARNESS-24V`) on `+24 V` feeding a DIN distribution block:
    - Branch 1–3: `DM542-DRIVER` (`J1`, `J2`, `J3`) `+Vdc` / `GND` (`16 AWG` wire, max `0.8 A` per motor, total `< 2.4 A` peak).
    - Branch 4: `MOSFET-VALVE-DRV` `24 V` power rail for `SMC-SY3120-5LZD` solenoid coil (~`0.4 W` / `17 mA` at `24 V DC`).
    - Branch 5: `LM2596-BUCK-9V` DC-DC step-down input (`24 V` -> `9.0 V` regulated) feeding Arduino Mega `VIN` and `GND`.
- **Logic Ground**: Common `GND` star-tied at the 24 V distribution block (`PSU COM`, `LM2596 GND`, `Mega GND`, `MOSFET-VALVE-DRV GND`, `DM542` logic return if common-cathode).

## 2. Arduino Mega 2560 Pin Map

| Signal | Mega Pin | ATmega2560 Port | Direction / Mode | Connected To |
| --- | --- | --- | --- | --- |
| `J1_STEP` | `22` | `PA0` | Output (rising edge, >= 2 us pulse) | J1 `DM542` `PUL+` |
| `J1_DIR` | `23` | `PA1` | Output (`HIGH` = CCW `+`, `LOW` = CW `-`) | J1 `DM542` `DIR+` |
| `J2_STEP` | `24` | `PA2` | Output (rising edge, >= 2 us pulse) | J2 `DM542` `PUL+` |
| `J2_DIR` | `25` | `PA3` | Output (`HIGH` = CCW `+`, `LOW` = CW `-`) | J2 `DM542` `DIR+` |
| `J3_STEP` | `26` | `PA4` | Output (rising edge, >= 2 us pulse) | J3 `DM542` `PUL+` |
| `J3_DIR` | `27` | `PA5` | Output (`HIGH` = CCW `+`, `LOW` = CW `-`) | J3 `DM542` `DIR+` |
| `GRIPPER` | `28` | `PA6` | Output (`HIGH` = close, `LOW` = open) | `MOSFET-VALVE-DRV` `IN` |
| `J1_HOME` | `30` | `PC7` | `INPUT_PULLUP` (active `LOW` = `0`) | J1 `OMRON-SS5GL` `NO` / `COM` |
| `J2_HOME` | `31` | `PC6` | `INPUT_PULLUP` (active `LOW` = `0`) | J2 `OMRON-SS5GL` `NO` / `COM` |
| `J3_HOME` | `32` | `PC5` | `INPUT_PULLUP` (active `LOW` = `0`) | J3 `OMRON-SS5GL` `NO` / `COM` |
| Serial0 | `0 / 1` (USB) | `PE0 / PE1` | `115200 baud 8N1` | Host `RUN` command & `READY`/`DONE` |

## 3. Stepper Drivers (`DM542-DRIVER`) & Motors (`ENDER3-NEMA17-MOTORS`)

- **Control Wiring (Common-Cathode)**:
  - Wire Mega `STEP` (`22, 24, 26`) -> `PUL+` and Mega `DIR` (`23, 25, 27`) -> `DIR+` (DM542 has internal 5 V optocoupler input resistors).
  - Tie `PUL-` and `DIR-` on all three drivers to `Mega GND`.
  - Leave `ENA+` / `ENA-` unconnected (default enabled when unpowered) so holding torque remains active between moves.
- **DM542 DIP Switch Configuration (identical for J1, J2, J3)**:
  - **Current Limit (`0.8 A` max conservative salvaged rating)**: Set `SW1 = ON`, `SW2 = ON`, `SW3 = ON` (`1.00 A` peak / `0.71 A` RMS, keeping phase RMS <= `0.8 A` and protecting unknown salvaged windings; set `SW4 = OFF` for half-current idle).
  - **Microstepping (`8` microsteps = `1,600` pulses/rev)**: Set `SW5 = OFF`, `SW6 = ON`, `SW7 = ON`, `SW8 = ON`.
  - Combined with `50:1` `CSF-17-50-2UH` reducer -> `80,000` pulses per joint revolution (`222.222` pulses/deg).
- **Motor Phase Wiring**:
  - Identify coil pairs `A+/A-` and `B+/B-` on each salvaged NEMA 17 (`[FT-PRINTER3D-STEPPER]`) via multimeter continuity (`~2-10 ohm` per pair).
  - Connect Pair 1 to `A+ / A-` and Pair 2 to `B+ / B-` using `22 AWG` shielded 4-conductor cable (shield drained at driver chassis only).
  - Verify positive rotation (`DIR = HIGH`) produces CCW joint rotation viewed from above; if reversed, swap `A+` and `A-` at the driver terminal.

## 4. Homing Limit Switches (`OMRON-SS5GL`)

- Wire each `OMRON-SS5GL` switch **Normally Open (NO)** between its Mega pin (`30, 31, 32`) and `Mega GND`:
  - `COM` -> `GND`
  - `NO` -> Mega pin (`30` for J1, `31` for J2, `32` for J3), with internal `INPUT_PULLUP` enabled.
- When the joint enters the lowest `5.0 deg` of its travel (`theta <= min_deg + 5.0 deg`), the cam depresses the roller lever, pulling the pin `LOW` (`endstop_active = 0`).
- Route J2 and J3 switch cables alongside the motor harnesses inside flexible loom with strain relief at the elbow and wrist housings.

## 5. Gripper Solenoid Valve (`SMC-SY3120-5LZD`) & Pneumatics

- **Electrical**:
  - Mega pin `28` -> `MOSFET-VALVE-DRV` `SIG` (`HIGH` = energize solenoid = close gripper).
  - `MOSFET-VALVE-DRV` switches the `+24 V` return to `SMC-SY3120-5LZD` (`24 V DC` non-polar or `+`/`-` per LED surge suppressor polarity; note `SY3120-5LZD` includes built-in flyback surge protection).
  - Firmware enforces a `260 ms` dwell before and after every state transition on pin `28` (`> 250 ms` requirement).
- **Pneumatic Circuit**:
  - Plant shop air -> `SMC-AW20-02BG` air filter regulator (set to `0.50 MPa`) -> `SMC-SY3120-5LZD` Port `P (1)`.
  - `SY3120` Port `A (4)` -> `4 mm` PU tube -> `SMC-MHZ2-20D` **Close** port (pressurized when pin `28 = HIGH`).
  - `SY3120` Port `B (2)` -> `4 mm` PU tube -> `SMC-MHZ2-20D` **Open** port (pressurized when pin `28 = LOW`).
  - Ports `R1/R2 (3/5)` fitted with M5 sintered exhaust mufflers.
