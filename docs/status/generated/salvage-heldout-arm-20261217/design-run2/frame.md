# Mechanical Structure & Frame Design

## 1. Kinematic Layout & Envelope

- **Type**: 3-axis planar SCARA (`J1` shoulder, `J2` elbow, `J3` wrist), all axes vertical (`+Z` upward, CCW positive viewed from above).
- **Link Lengths**:
  - `L1 = 280.0 mm` (J1 base axis `(0, 0)` to J2 elbow axis)
  - `L2 = 240.0 mm` (J2 elbow axis to J3 wrist axis)
  - `L3 = 50.0 mm` (J3 wrist axis to grip center)
- **Link & Tool Envelope Widths**:
  - Link 1: `45.0 mm` (salvaged 2040 extrusion laid flat at `40 mm` wide + `2.5 mm/side` flange/cable clearance)
  - Link 2: `30.0 mm` (salvaged 2020 extrusion `20 mm` wide + `5 mm/side` mounting bracket & air-tube clearance)
  - Tool / Gripper: `34.0 mm` (`SMC-MHZ2-20D` body width `34 mm` with `GRIPPER-FINGER-PAIR`)
- **Workspace & Obstacle**:
  - Input nests: `y = -230 mm`, `x = 200..450 mm` (step `50 mm`), heading `0 deg`.
  - Output nests: `y = +230 mm`, `x = 200..450 mm` (step `50 mm`), heading `+90 deg`.
  - Column obstacle at `(430, 0)`, `R = 40 mm`: cleared at all poses (`>= 28.4 mm` edge clearance across both start scenarios and all transit moves) using elbow-up (`theta2 < 0`) IK and folded inner-corridor transit (`theta2 <= -132 deg`).

## 2. Base & Joint 1 (Shoulder) Assembly

- **Base Plate (`ARM-BASE-PLATE`)**: CNC-machined 6061-T6 aluminum plate (`180 x 180 x 12 mm`), bolted to the client's optical/machine table via 4 x M6 perimeter holes, centered at `(0, 0)` with elevated standoffs/pedestal bore to house the J1 motor below the harmonic unit.
- **J1 Reducer & Integrated Bearing (`CSF-17-50-2UH`)**:
  - The `CSF-17-50-2UH` unit is bolted with its stationary circular spline housing to `ARM-BASE-PLATE` using `8 x M4x12` socket cap screws (`FASTENER-M4X12-SHCS`).
  - Its **integrated cross-roller output bearing** (`Mc = 64.0 Nm`, stiffness `7.75e4 Nm/rad`) directly supports the overhanging arm (`15.69 Nm` worst-case static moment at full reach with `0.8 kg` payload, `24.5%` of rated moment, well below the `50%` / `32.0 Nm` limit).
- **J1 Motor & Input Coupling**:
  - Salvaged NEMA 17 stepper (`ENDER3-NEMA17-MOTORS`) bolts from below to `NEMA17-ADAPTER-PLATE` via `4 x M3x10` socket cap screws (`FASTENER-M3X10-SHCS`, `31 mm` square pattern, `nema17.face_mount_m3`).
  - `NEMA17-PILOT-SPACER` (`5.5 mm` front clearance pilot bore / `5 mm` clamped wave-generator sleeve) couples the NEMA 17 shaft (`nema17.shaft_5mm`) to the `CSF-17-50-2UH` wave generator input shaft.
- **J1 Homing Switch (`OMRON-SS5GL`)**:
  - Mounted to `ARM-BASE-PLATE` beneath `J1-LINK1-ENDPLATE`; a Delrin/aluminum sector cam on the J1 output flange depresses the roller lever for `theta1 <= -105.0 deg` (`min_deg + 5.0 deg`, hard mechanical stop at `-112 deg`).

## 3. Link 1 & Joint 2 (Elbow) Assembly

- **Link 1 (`ENDER3-FRAME-2040` + `J1-LINK1-ENDPLATE` + `J2-ELBOW-HOUSING`)**:
  - Uses the salvaged Creality Ender-3 `2040` V-slot extrusion (`330 mm` native length; laid flat `40 mm` wide x `20 mm` tall for high bending rigidity in the vertical plane).
  - The factory M5-tapped end bores at `x = 325 mm` (`extrusion2040.center_bore_1` and `extrusion2040.center_bore_2`) bolt directly onto `J1-LINK1-ENDPLATE` using `2 x M5x20` socket cap screws (`FASTENER-M5X20-SHCS`), and `J1-LINK1-ENDPLATE` bolts to the `CSF-17-50-2UH` output flange via `M4x12` screws (`FASTENER-M4X12-SHCS`), centering the J1 axis cleanly.
  - At `280.0 mm` from the J1 axis, `J2-ELBOW-HOUSING` (6061-T6 machined bracket) clamps onto the 2040 V-slot profile with `4 x M5x20` socket cap screws + T-nuts/through-bores, placing the J2 vertical axis at `L1 = 280.0 mm`.
- **J2 Reducer & Bearing (`CSF-17-50-2UH`)**:
  - Mounted vertically inside `J2-ELBOW-HOUSING` with its salvaged NEMA 17 motor (`ENDER3-NEMA17-MOTORS`), `NEMA17-ADAPTER-PLATE`, and `NEMA17-PILOT-SPACER` stacked coaxially on top (keeping elbow mass `1.00 kg` centered on the J2 axis).
  - Its integrated cross-roller bearing (`Mc = 64.0 Nm`) supports Link 2, wrist, gripper, and `0.8 kg` payload (`5.67 Nm` worst-case overhanging moment, `8.9%` of rating).
  - J2 `OMRON-SS5GL` homing switch mounted on `J2-ELBOW-HOUSING` trips for `theta2 <= -140.0 deg` (`min_deg + 5.0 deg`).

## 4. Link 2, Joint 3 (Wrist) & Parallel Gripper

- **Link 2 (`ENDER3-FRAME-2020` + `J2-LINK2-ENDPLATE` + `J3-WRIST-HOUSING`)**:
  - Uses the salvaged `2020` V-slot extrusion (`345 mm` native length, trimmed at the distal end so center-to-center length is `240.0 mm`).
  - Its factory M5-tapped end bore (`x = 0 mm`, `extrusion2020.center_bore`) bolts directly to `J2-LINK2-ENDPLATE` with an `M5x20` socket cap screw (`FASTENER-M5X20-SHCS`), supplemented by side gusset screws into the V-slot. `J2-LINK2-ENDPLATE` bolts to J2's `CSF-17-50-2UH` output flange.
  - At `L2 = 240.0 mm`, `J3-WRIST-HOUSING` mounts J3's `CSF-17-50-2UH` harmonic drive and salvaged NEMA 17 motor vertically (`wrist` mass `1.10 kg` centered at `P2`).
  - J3 `OMRON-SS5GL` homing switch mounted on `J3-WRIST-HOUSING` trips for `theta3 <= -15.0 deg` (`min_deg + 5.0 deg`).
- **End Effector (`SMC-MHZ2-20D` + `GRIPPER-FINGER-PAIR`)**:
  - The `SMC-MHZ2-20D` parallel gripper mounts horizontally to J3's output flange via an L-bracket so its jaws open/close horizontally at part grip height (`10 mm` above nest floor) with fingers pointing radially forward along the tool axis (`heading = theta1 + theta2 + theta3`).
  - `GRIPPER-FINGER-PAIR` (6061-T6 aluminum fingers with shallow vertical V-grooves and `50.0 mm` radial reach from the J3 axis to jaw pad center) grips the `50 x 30 x 20 mm` (`0.8 kg`) block across its `30 mm` width (`32 mm` open -> `22 mm` closed travel, clamping solidly at `30 mm` with `42 N` per finger at `0.5 MPa`).

## 5. Mass & Structural Verification Summary

| Component | Mass (kg) | CG Distance from J1 (mm) | CG Distance from J2 (mm) | Static Moment on J1 (Nm) | Static Moment on J2 (Nm) |
| --- | --- | --- | --- | --- | --- |
| `link1` | `0.50` | `140` | — | `0.69` | — |
| `elbow` | `1.00` | `280` | `0` | `2.75` | `0.00` |
| `link2` | `0.35` | `400` | `120` | `1.37` | `0.41` |
| `wrist` | `1.10` | `520` | `240` | `5.61` | `2.59` |
| `gripper` | `0.15` | `545` | `265` | `0.80` | `0.39` |
| `part` (payload) | `0.80` | `570` | `290` | `4.47` | `2.28` |
| **Total** | **`3.90`** | — | — | **`15.69 Nm`** (limit `32.0 Nm`) | **`5.67 Nm`** (limit `32.0 Nm`) |
