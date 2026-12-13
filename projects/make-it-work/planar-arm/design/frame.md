# Mechanical Structure, Frame & Joint Assembly (`frame.md`)

## 1. Overall Architecture & Dimensions
The robot is a 3-axis planar SCARA arm operating in a single horizontal plane with no vertical (Z) axis. Link lengths and widths are selected so that Link 1 never reaches the `(430, 0)` column (`R = 40 mm`) at any angle, while total reach comfortably covers the farthest nest at `(450, ±230)` (`505.4 mm` from origin).

| Parameter | Value | Notes |
| :--- | :---: | :--- |
| **L1 (Base to Elbow)** | `280.0 mm` | Clears column inner edge (`390 mm`) by `110 mm` at all angles |
| **L2 (Elbow to Wrist)** | `230.0 mm` | `L1 + L2 = 510 mm` vs farthest wrist `479.3 mm` (`30.7 mm` singularity margin) |
| **L3 (Wrist to Grip Point)** | `65.0 mm` | Total reach `575.0 mm` vs farthest nest `505.4 mm` (`69.6 mm` margin) |
| **Link 1 Width / Height** | `48.0 mm` / `28.0 mm` | Pocketed CNC 6061-T6 aluminum box-channel (`0.58 kg`) |
| **Link 2 Width / Height** | `42.0 mm` / `24.0 mm` | Pocketed CNC 6061-T6 aluminum box-channel (`0.39 kg`) |
| **Tool Width** | `36.0 mm` | Parallel jaw adapter + `HFZ16` finger span (`0.15 kg` beyond wrist) |

---

## 2. Base & Pedestal (Joint 1 Support)
- **Baseplate:** `250 x 250 x 15 mm` ground S45C carbon steel plate (`~7.3 kg`), black-oxide coated, bolted to the machine bed via 4x M10 socket head cap screws (`210 x 210 mm` pattern) and two `Ø8 H7` dowel pins for datum alignment relative to the nest array and `(430, 0)` column.
- **J1 Pedestal Column:** Turned & milled 6061-T6 aluminum cylindrical housing (`OD 115 mm`, `ID 74 mm`, height `110 mm`, wall thickness `10 mm`) bolted to the steel baseplate with 6x M6-12.9 screws (`BCD 100 mm`). Provides clearance underneath for the `17HS16-2004S1` motor (`40 mm` body) and optical homing sensor.

---

## 3. Joint Construction & Reducer / Bearing Mounting

All tilting (overturning) moments from the overhanging links, actuators, and 0.8 kg payload are carried by dedicated **THK RU-series integrated crossed-roller bearings** at J1 and J2. This isolates the harmonic drives' flexsplines from radial and bending loads, preserving positioning repeatability and service life.

### Joint 1 (Shoulder — Base to Link 1)
- **Bearing:** `THK RU66UUCC0` (ID `35 mm`, OD `95 mm`, width `15 mm`, `dp = 66 mm`, `C0 = 22.3 kN`, `M0 = 735.9 Nm`).
  - *Mounting:* Outer ring bolted directly onto the top face of the J1 Pedestal (`8x M4` on `PCD 86 mm`) with a precision spigot pilot (`Ø95 H7` recess, `3 mm` deep). Inner ring bolted to the Link 1 root hub (`8x M4` on `PCD 45 mm`).
- **Reducer:** `Leaderdrive LHSG-17-50-C-I` (hat-type strain wave gear, `50:1`, rated `19.8 Nm`, repeatability `<= 10 arcsec`).
  - *Mounting:* Circular spline flange bolted inside the J1 Pedestal step (`12x M3` on `PCD 68 mm`). Hat-type flexspline flange bolted coaxially to the underside of the Link 1 root hub (`8x M3` on `PCD 30 mm`), nested inside the `RU66` 35 mm bore via a `Ø35 g6` centering boss.
- **Motor & Coupling:** `StepperOnline 17HS16-2004S1` mounted to the bottom adapter plate of the J1 Pedestal (`4x M3`, NEMA 17). Its `Ø5 mm` D-shaft drives the `LHSG-17` wave generator through a zero-backlash aluminum jaw/beam coupler (`Ø20 x 25 mm`).
- **Homing Switch:** `Omron EE-SX670` bolted to the pedestal interior rim; a `1.5 mm` anodized aluminum arc flag on the rotating Link 1 hub interrupts the slot for `theta1 <= -120.0°` (through `min_deg = -125.0°`).

### Joint 2 (Elbow — Link 1 to Link 2)
- **Bearing:** `THK RU42UUCC0` (ID `20 mm`, OD `70 mm`, width `12 mm`, `dp = 41.5 mm`, `C0 = 8.35 kN`, `M0 = 173.3 Nm`).
  - *Mounting:* Outer ring bolted into the distal end housing of Link 1 (`6x M4` on `PCD 60 mm`, `Ø70 H7` pilot bore). Inner ring bolted to the root hub of Link 2 (`6x M4` on `PCD 28 mm`).
- **Reducer:** `Leaderdrive LHSG-14-50-C-I` (hat-type strain wave gear, `50:1`, rated `6.6 Nm`, repeatability `<= 10 arcsec`).
  - *Mounting:* Circular spline bolted to the Link 1 elbow housing (`8x M3` on `PCD 52 mm`). Flexspline hat output bolted to the Link 2 hub (`6x M3` on `PCD 22 mm`).
- **Motor & Coupling:** `StepperOnline 14HS11-1004S` (NEMA 14, `0.14 kg`) mounted beneath the Link 1 elbow housing (`4x M3`). Drives the `LHSG-14` wave generator via a compact zero-backlash Oldham coupler.
- **Homing Switch:** `Omron EE-SX670` mounted on the Link 1 elbow collar; arc flag on the Link 2 hub triggers at `theta2 <= -145.0°` (through `-150.0°`).

### Joint 3 (Wrist — Link 2 to Tool Flange)
- **Reducer (with integrated output bearing):** `Leaderdrive LCS-11-50-C-I` (cup-type strain wave gear, `50:1`, rated `3.5 Nm`, repeatability `<= 20 arcsec`, mass `0.11 kg`).
  - *Mounting:* Cup circular spline mounted into the distal end housing of Link 2 (`8x M2.5` on `PCD 36 mm`); output flange carries an aluminum tool mounting plate (`Ø40 mm`) that holds the `AirTAC HFZ16` parallel gripper centered at `L3 / 2 = 32.5 mm` beyond the wrist axis, with machined finger jaws placing the center of the `50 x 30 x 20 mm` block at `L3 = 65.0 mm`.
- **Motor:** `StepperOnline 11HS12-0674S` (NEMA 11, `0.11 kg`) mounted atop the Link 2 wrist housing (`4x M2.5`), driving the `LCS-11` wave generator directly via a miniature `Ø5 -> Ø4 mm` clamping shaft coupler.
- **Homing Switch:** `Omron EE-SX670` on the Link 2 wrist collar; arc flag on the tool flange triggers at `theta3 <= -25.0°` (through `-30.0°`).

---

## 4. Link Structural Design, Mass Budget & Engineering Checks

- **Links 1 & 2:** CNC-milled from solid `6061-T6` aluminum plate (`E = 69 GPa`, `Sy = 276 MPa`) with open underside weight-reduction pockets (`4 mm` top skin, `5 mm` side walls, `4 mm` diagonal stiffening ribs) and rounded ends (`R24` on Link 1, `R21` on Link 2).
- **Mass Breakdown (Matches `machine.json`):**
  - `link1`: `0.58 kg` (`280 x 48 x 28 mm` pocketed 6061-T6)
  - `elbow`: `0.92 kg` (`14HS11` 0.14 + `LHSG-14` 0.38 + `RU42` 0.15 + elbow housing/fasteners 0.25)
  - `link2`: `0.39 kg` (`230 x 42 x 24 mm` pocketed 6061-T6)
  - `wrist`: `0.54 kg` (`11HS12` 0.11 + `LCS-11` 0.11 + `HFZ16` body 0.13 + wrist housing/coupler/fittings 0.19)
  - `gripper`: `0.15 kg` (parallel fingers & jaw adapter beyond wrist, centered at `L3 / 2 = 32.5 mm`)
  - `part`: `0.80 kg` (`50 x 30 x 20 mm` block at `L3 = 65 mm`)
- **Bearing Overhanging Moment Check (Full Horizontal Extension, `g = 9.81 m/s^2`):**
  - **J1 (`THK RU66UUCC0`, `M0 = 735.9 Nm`):**
    `M_j1 = (0.58*0.140 + 0.92*0.280 + 0.39*0.395 + 0.54*0.510 + 0.15*0.5425 + 0.80*0.575) * 9.81 = 12.85 Nm`
    Ratio to moment rating: `12.85 / 735.9 = 1.75%` (well under `50%` limit; `57.3x` static safety factor).
  - **J2 (`THK RU42UUCC0`, `M0 = 173.3 Nm`):**
    `M_j2 = (0.39*0.115 + 0.54*0.230 + 0.15*0.2625 + 0.80*0.295) * 9.81 = 4.36 Nm`
    Ratio to moment rating: `4.36 / 173.3 = 2.52%` (well under `50%` limit; `39.8x` static safety factor).
- **Repeatability Check (Sum of `lever_arm * (reducer_repeatability + half_step)`):**
  - Half-microstep (`200 * 8 * 50 = 80,000 steps/rev`): `0.00225 deg = 8.1 arcsec`
  - J1 (`575 mm`): `575 * (10 + 8.1) * 4.8481e-6 = 0.05046 mm`
  - J2 (`295 mm`): `295 * (10 + 8.1) * 4.8481e-6 = 0.02589 mm`
  - J3 (`65 mm`): `65 * (20 + 8.1) * 4.8481e-6 = 0.00885 mm`
  - **Total Grip-Point Repeatability:** **`0.0852 mm`** (`<= 0.100 mm`).
