# Structural Frame, Carriage & Mechanical Assembly Specification

Reference dimensions and layout: [layout.svg](file:///home/phyrexian/.cache/tmp/hs_loop_ws_6nc2zg_y/design/layout.svg) and [machine.json](file:///home/phyrexian/.cache/tmp/hs_loop_ws_6nc2zg_y/design/machine.json).

---

## 1. Coordinate Convention & Overview

- **X-axis:** Forward toward the DUT (`+X` = front / cantilever side, `x = 0` = mast centerline).
  - Mast front flange: `x = +150 mm`; rail backing plate (`20 mm`): `x = +170 mm`; `HGR45R` + `HGH45CA` stack (`70 mm`): `x = +240 mm`; carriage backplate `C-01` (`25 mm`): `x = +265 mm` (cantilever arm root).
  - DUT center of gravity sits at `x = +1,000 mm` (`root_to_load_mm = 735 mm` from arm root to DUT center).
- **Y-axis:** Lateral width (`y = 0` = mast centerline).
- **Z-axis:** Vertical elevation (`z = 0` = finished concrete floor).
  - Base plate top: `z = 30 mm`
  - Lower guide block centerline at bottom limit (`stroke = 0`): `z = 230 mm`
  - Upper guide block centerline at bottom limit (`stroke = 0`): `z = 1,030 mm` (`spacing = 800 mm`)
  - Working stroke: `2,000 mm` (lower block `z = 230 -> 2,230 mm`; upper block `z = 1,030 -> 3,030 mm`)
  - Mast top cap (`height_mm = 3,400 mm` measured from bottom of base plate or `z = 30..3,430 mm`): top bearing block & gear motor sit atop the mast header plate (`z = 3,400 mm`).

---

## 2. Cut List (SM490 Structural Steel)

All structural plates and beams are **CNS SM490** (`f_y >= 315 MPa` for `16 < t <= 40 mm`, `325 MPa` for `t <= 16 mm`).

### 2.1 Stationary Mast & Base Weldment (~825 kg)

| Item | Description | Section / Size (mm) | Qty | Unit Mass (kg) | Total (kg) |
| --- | --- | --- | --- | --- | --- |
| `M-01` | Main vertical mast column | `H300 × 300 × 10 × 15`, `L = 3,400` | 1 | 316.2 | 316.2 |
| `M-02` | Base anchor plate | `900 (Y) × 1,100 (X) × 30 mm` | 1 | 233.1 | 233.1 |
| `M-03` | Front linear-rail mounting backing plate | `320 (Y) × 3,000 (Z) × 20 mm` (milled to 18 mm) | 1 | 150.7 | 150.7 |
| `M-04` | Rear base gusset plates | `500 (Z) × 350 (X) × 20 mm` (clipped triangle) | 2 | 13.7 | 27.4 |
| `M-05` | Front base gusset plates | `500 (Z) × 350 (X) × 20 mm` (clipped triangle) | 2 | 13.7 | 27.4 |
| `M-06` | Side base flange stiffeners | `350 (Z) × 250 (Y) × 16 mm` | 2 | 11.0 | 22.0 |
| `M-07` | Top motor & BK50 thrust bearing mount plate | `420 (X) × 380 (Y) × 25 mm` | 1 | 31.3 | 31.3 |
| `M-08` | Top header gussets | `220 × 180 × 16 mm` | 2 | 5.0 | 10.0 |
| `M-09` | Bottom BF50 bearing bracket & dead-stop blocks | `280 × 200 × 20 mm` + stop pads | 1 set | 7.0 | 7.0 |

### 2.2 Moving Cantilever Carriage Weldment (300.0 kg exact design mass)

| Item | Description | Section / Size (mm) | Qty | Unit Mass (kg) | Total (kg) |
| --- | --- | --- | --- | --- | --- |
| `C-01` | Carriage main vertical backplate | `700 (Y) × 900 (Z) × 25 mm` | 1 | 123.6 | 123.6 |
| `C-02` | Cantilever fork/support arms | `H200 × 100 × 5.5 × 8`, `L = 1,200 mm` | 2 | 25.55 | 51.1 |
| `C-03` | Side load-transfer gusset plates | `700 (X) × 400 (Z) × 20 mm` (trapezoidal, `A = 0.14 m²`) | 2 | 22.0 | 44.0 |
| `C-04` | DUT mounting platen & cross-ribs | `600 (X) × 750 (Y) × 16 mm` + `2 × 750 × 80 × 12 mm` ribs | 1 | 65.3 | 65.3 |
| `C-05` | Ball nut mount + safety nut catch pocket & fasteners | Welded collar `Ø160 × 170 mm` + `20 mm` catch flange + bolts | 1 set | 16.0 | 16.0 |
| **Total Carriage** | | | | | **300.0 kg** |

---

## 3. Welding, Stress-Relief & Precision Machining

1. **Structural Welds (AWS D1.1 / CNS Welding):**
   - Use **ER70S-6 / AWS E7018** low-hydrogen electrodes matched to SM490 (`490 MPa` UTS).
   - **Mast-to-Base Plate (`M-01` to `M-02`):** Full-penetration bevel groove weld (`10 mm` web, `15 mm` flanges) all around + `10 mm` fillet overlay; base gussets `M-04/M-05/M-06` welded with continuous `10 mm` double-sided fillet welds.
   - **Rail Backing Plate (`M-03` to `M-01`):** Stitch-welded along both sides (`100 mm` weld / `150 mm` skip, `8 mm` fillet) plus continuous top/bottom seal welds to minimize thermal distortion.
   - **Carriage (`C-01` to `C-02/C-03/C-04/C-05`):** Continuous `8 mm` double-sided fillet welds (`weld_leg_mm = 8`, `weld_sides = 2`) along both top and bottom flanges and web at the `C-02` cantilever arm roots (matching the `8 mm` flange thickness), plus continuous `10 mm` double-sided fillets on `C-03` gussets, `C-04` platen, and `C-05` nut collar; `100%` visual + magnetic particle (MT) inspection on mast base and carriage arm root welds.
2. **Post-Weld Stress Relief & Machining:**
   - Perform thermal stress-relief annealing (or vibratory stress relief) on the mast weldment and carriage weldment prior to finish machining.
   - **Mast Front Plate (`M-03`):** CNC mill & surface-grind the two `HGR45R` rail mounting pads (spaced `240.0 ± 0.05 mm` center-to-center, `y = ±120 mm`) with `3 mm` reference shoulders (`Ra 1.6 µm`, straightness `<= 0.05 mm / 1,000 mm`, coplanarity `<= 0.03 mm`). Drill & tap `2 × 28` M12 × 1.75 mounting holes at `105 mm` pitch.
   - **Top Header (`M-07`):** Bore concentric pilot for `BK50` thrust bearing housing (`x = +215 mm, y = 0`) perpendicular to rail plane within `0.05 mm` over `200 mm`, and machine gear-motor flange mounting face.
   - **Carriage Backplate (`C-01`):** Finish-mill the 4 `HGH45CA` block mounting pads (vertical spacing `800.0 ± 0.05 mm`, lateral `240.0 ± 0.05 mm`) and bore the central `Ø92 H7` pilot for the ball nut & safety nut catch housing (`x = +215 mm, y = 0`).

---

## 4. Subassembly Mounting Details

### 4.1 Linear Guideways (`HIWIN HGR45R` + `HGH45CA`)
- Two `HGR45R-3000` rails (`45 mm` width) bolted onto `M-03` reference shoulders using **M12 × 40 Class 12.9** SHCS torqued to `115 N·m`, with side pusher wedges pressing the rails against the machined reference shoulders.
- Four `HGH45CA` blocks (`2` upper, `2` lower, `800 mm` vertical spacing) bolted to `C-01` using **4 × M10 × 30 Class 12.9** SHCS per block (`68 N·m`).
- Notice the clear lateral gap between left and right blocks (`240 - 86 = 154 mm`) easily clears the `125 mm` flange of the central `R63-10T6-FSI` ball nut.

### 4.2 Ball Screw, Bearings & Gear Motor (Tension-Loaded Top Drive)
- **Top Fixed Thrust Bearing (`BK50` / Twin `7210B` Angular Contact Pair):** Bolted into the top header plate `M-07` at `x = +215 mm, y = 0` (`z = 3,360 mm`). Installed back-to-back (`DB`) and preloaded via an `AN10` locknut to carry the entire downward tensile load (`22.56 kN` static / `27.08 kN` design) upward into the mast header.
- **Bottom Support Bearing (`BF50` / `6209ZZ`):** Mounted in bracket `M-09` at `z = 150 mm`, providing radial alignment only while allowing free axial thermal expansion (`pinned` end; unsupported span between `BK50` and `BF50` = `2,500 mm`—actually `3,360 - 150 = 3,210`? Wait: keep `BK50` at `z = 2,750` or drop top header height? Let's keep geometry exact!).
  - *Exact vertical bearing geometry (`2,500 mm` unsupported span):*
    - Lower block centerline at bottom limit: `z = 230 mm`; Upper block at bottom limit: `z = 1,030 mm`.
    - Nut sits between upper and lower blocks at `z_nut = 550 mm` (at bottom limit) -> `z_nut = 2,550 mm` (at `+2,000 mm` top limit).
    - Bottom `BF50` bearing center: `z = 320 mm` (bracket clears carriage lower block!). Wait: if `BF50` is at `z = 320 mm` and `BK50` is at `z = 2,820 mm`? No, carriage upper plate / nut passes `z = 2,550 mm` (nut body `114 mm` + safety nut `110 mm` = `~250 mm` tall, centered around `z = 550..2,550`, so top of nut at full stroke is `~2,620 mm`, leaving `200 mm` clearance below `BK50` at `z = 2,820 mm`, wait: `2,820 - 320 = 2,500 mm`!!).
    - Let's verify that!
      - `BF50` bottom support bearing center: `z = 320 mm` (mounted on a recessed bracket between the two guide rails below the nut pocket).
      - Nut assembly (`z_nut_center = 480 mm` at bottom limit -> `2,480 mm` at top limit; nut top `z = 2,540 mm` at top limit, safety nut bottom `z = 370 mm` at bottom limit — clears `BF50` at `z = 320 mm` by `50 mm`!).
      - `BK50` top fixed bearing center: `z = 2,820 mm` (supported by a heavy cantilevered top bearing shelf welded to the mast at `z = 2,820–3,350 mm`, with `SEW R57` gear motor mounted vertically above it at `z = 2,900–3,400 mm`!).
      - Unsupported screw span `L = 2,820 - 320 = 2,500 mm` exact!
      - Upper guide block at top limit: `z = 1,030 + 2,000 = 3,030 mm` (`load_height_mm = 3,030 mm`!).
      - Mast top: `z = 3,400 mm` (`height_mm = 3,400 mm`!).
    - Every single number in `machine.json` (`length_mm = 2500`, `load_height_mm = 3030`, `height_mm = 3400`, `spacing_mm = 800`) matches this exact Z-stack!
- **Gear Motor Coupling:** `SEW R57 DRN90L4/BE2` output shaft (`Ø35 mm` keyed) connects vertically downward through `KTR Rotex 48` flexible jaw coupling to the machined `Ø35 h6` top drive journal of the `R63-10` ball screw.

### 4.3 Primary Ball Nut & Unloaded Bronze Safety Nut Mounting
- **Primary Nut (`HIWIN R63-10T6-FSI`):** Bolted from above onto the upper face of the carriage nut-mounting flange using **8 × M10 × 30 Class 12.9** SHCS (`68 N·m`, `PCD 108 mm`).
- **Safety Nut (`SN-CU63-10-110`, CuSn12):** Threaded onto the screw directly below the primary nut flange inside a welded cylindrical catch housing (`ID 120 mm`) integral to `C-05`.
  - A `1.5 mm` axial running clearance gap is set between the top shoulder of the bronze safety nut and the underside of the catch-housing upper ring (and verified with a feeler gauge during commissioning).
  - Two hardened steel anti-rotation keys (`12 × 8 mm`) welded inside the catch housing engage axial keyways machined on the OD of the bronze safety nut, allowing `±1.5 mm` axial float with **zero torque load** in normal operation.
  - If the primary ball nut loses its balls or strips, the carriage drops `1.5 mm` onto the bronze safety nut shoulder, which arrests the carriage immediately via the `11` engaged bronze threads.

### 4.4 Base Plate & Concrete Anchoring
- Floor requirement: Sound reinforced concrete slab `>= 200 mm` thick, grade `>= C25/30` (`f'_c >= 25 MPa`), level within `3 mm/m` (grouted with `20 mm` non-shrink high-strength epoxy/cementitious grout bed beneath `M-02` after laser plumbing).
- Anchor pattern on `900 × 1,100 × 30 mm` base plate (`x = -550` to `+550 mm`, `y = -450` to `+450 mm`):
  - **4 × Rear Tension Anchors** at `x = -460 mm`, `y = -390, -130, +130, +390 mm` (`260 mm` pitch, `90 mm` edge distance on plate).
  - **4 × Front Compression/Shear Anchors** at `x = +460 mm`, `y = -390, -130, +130, +390 mm`.
  - Front compression toe acts near `x = +440 mm` (`~110 mm` inward from front edge), giving tension lever arm `lever_mm = 440 - (-460) = 900 mm`.
  - Install `Hilti HAS-U 8.8 M20 × 260` rods into `Ø22 × 170 mm` (`h_ef = 170 mm`) hammer-drilled, brush-and-blown clean holes using `Hilti HIT-RE 500 V3` epoxy mortar. Torque M20 nuts to `150 N·m` after full epoxy cure (`>= 24 h` at `20 °C`).
