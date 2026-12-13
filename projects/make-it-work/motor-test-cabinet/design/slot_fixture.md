# Motor Slot Fixture & Wiring Interface (`design/slot_fixture.md`)

**Target Motor:** 12 VDC, 2 A nominal DC motor, cylindrical body ~50 mm diameter × 60 mm length (typical 555/775-class or custom 50×60 mm DC motor).
**Slot Pitch:** 125 mm horizontal × 135 mm vertical (2 rows × 10 columns per tier, 20 slots/tier, 100 slots total).

---

## 1. Mechanical Holding Cradle

Each slot uses a CNC-machined **POM (Delrin / Acetal) V-Block Cradle** bolted to the perforated steel tier shelf via two M4 stainless steel standoffs (12 mm spacer height for underside airflow):

```
        Front View (Cross-Section)                   Side View (Axially Seated)
             _.-""""-._                                 [Rear Stop]
           .'  Motor   '.                               +---+-------------+
          /   Ø50 mm     \    <-- EPDM Friction Pad     |   |   Motor     |---> Shaft
         |                |       (2 mm, both faces)    |   |  50 x 60 mm |
          \              /                              |   +-------------+
           '._        _.'     <-- Spring Steel          |   |   [Roller]  |
        ======\      /======      Retaining Clip        +---+---(O)-------+  <-- POM V-Block
               \____/         <-- SS-5GL Microswitch        |  SS-5GL  |
                 ||               Roller Lever              +----------+
            [12mm Standoff]                            =====[M4 Standoff]=====
        ====================  Perforated Tier Shelf    =======================
```

### Key Mechanical Features
1. **Insulated V-Groove Geometry:**
   - 120° V-cradle machined from black POM (dielectric strength > 18 kV/mm), accepting cylindrical housings from **47 mm to 53 mm diameter** while keeping the motor casing isolated from grounded sheet metal.
   - Cradle length is **58 mm** with a **5 mm thick rear end-stop** (featuring a Ø14 mm center relief hole for motors with rear shaft extensions or cooling vents).
2. **Vibration & Torque Retention:**
   - Two **2 mm EPDM rubber anti-slip pads** bonded to the V-faces prevent axial creep and absorb startup reaction torque (up to 6 A stall/inrush torque).
   - A pair of **stainless spring-steel snap ears** (or quick-release silicone retaining strap) hold the motor firmly down into the V-groove during continuous running while allowing **one-handed insertion/removal in < 3 seconds**.
3. **Thermal Clearance:**
   - 12 mm M4 standoffs lift the cradle above the perforated tier shelf so vertical exhaust airflow sweeps all 360° around the motor body.

---

## 2. Presence Microswitch Actuation (`sKa`, `sKb`)

1. **Switch Model:** **Omron SS-5GL** subminiature basic switch with hinge roller lever (mounted with two M2.3 screws into a recessed pocket under the V-block vertex, 20 mm forward of the rear stop).
2. **Actuation Travel:**
   - In the empty state, the stainless roller protrudes **4.0 mm** above the V-groove contact plane (`COM–NO` open -> slot relay de-energized -> **Red LED ON**).
   - Seating a Ø50 mm motor against the rear stop depresses the roller **3.5 mm** (well past the ~1.2 mm operating point and safely before the mechanical overtravel limit), closing `COM–NO` (`sKa`–`sKb`) -> slot relay energizes -> **Green LED ON, Red LED OFF**.
   - Positioning the roller 20 mm from the rear stop ensures a partially inserted or crooked motor will not falsely trigger the green lamp.
3. **Electrical Isolation:**
   - The microswitch carries only **12 VDC, 30 mA** (relay coil current), never motor power current (2 A nominal / 6 A startup), ensuring > 1,000,000-cycle contact life.

---

## 3. Motor Electrical Connection Interface (`mKa`, `mKk`)

1. **Quick-Connect Lever Terminal (`WAGO 221-412`):**
   - Each cradle has a snap-in holder on its front-left flange holding **two 1-pole / one 2-position color-coded WAGO 221-412 lever-clamp blocks** (Red `+` for `mKa`, Black `-` for `mKk`), fed by **16 AWG silicone-insulated flexible leads** (120 mm pigtail with grommet strain relief).
   - **Why Lever Clamps:**
     - Tool-free connection in < 5 seconds for bare stranded leads, tinned leads, ferrules, or spade/pin adapters.
     - Rated **32 A / 450 V** (16× margin over 2 A running current; < 1 mΩ contact resistance).
     - Clear polycarbonate housing allows instant visual verification of conductor seating.
   - For motors equipped with mating 2-pin JST/Molex plugs or 4.8 mm faston tabs, short 100 mm adapter pigtails stay permanently clamped in the lever blocks for plug-and-play testing.
2. **Fault Containment:**
   - Every slot's `+` feed (`mKa`) passes through a dedicated **Bourns MF-R250** resettable PPTC fuse (`2.5 A` hold, `5.0 A` trip).
   - If a defective motor has a dead-shorted commutator or leads are accidentally bridged, the PPTC trips in **< 10 ms** (holding fault current `<= 0.06 A`), isolating only that slot while the other 19 motors on the tier continue running undisturbed.
   - Turning the tier selector switch OFF for 5 seconds allows the PPTC to cool and automatically reset once the shorted motor is removed.
