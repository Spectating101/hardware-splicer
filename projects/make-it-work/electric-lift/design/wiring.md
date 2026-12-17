# Electrical & Control Panel Wiring Specification

Reference schematic/netlist: [lift.cir](file:///home/phyrexian/.cache/tmp/hs_loop_ws_6nc2zg_y/design/electrical/lift.cir)

## 1. Supply, Grounding & Ratings Summary

- **Mains Input:** 3-phase 220 VAC, 60 Hz (`L1`, `L2`, `L3`) + Protective Earth (`PE`), Taiwan industrial delta/wye-derived 220 V 3-phase feeder.
- **Control Voltage:** 24 VDC PELV (`0 V` / `-V` bonded to `PE` per IEC 60204-1 / CNS 14772).
- **Motor Load (`mu, mv, mw`):** SEW `DRN90L4/BE2` 1.5 kW, 4-pole, 220 V 3-phase 60 Hz (`I_FL ≈ 5.7 A`, locked-rotor inrush `~35 A` for `< 0.1 s`).
- **Brake Coil (`br_a, br_b`):** 24 VDC spring-applied fail-safe disc brake (`~1.0 A`, released above `18 V`).

| Ref | Function | HS World Model / Commercial Part | Rating | Max Operating Load |
| --- | --- | --- | --- | --- |
| `XCB_M` | 3-Phase Motor-Protective Breaker | `MPCB_3P_6A3` (Panel: Shihlin `MR-32S-6.3` + `MR-AE-11` aux) | 6.3 A (aux 10 A) | 5.7 A FL (trips < 6 s at 6x) |
| `XCB_CTL` | Control Supply Breaker | `BREAKER_2P_10A` (Shihlin BHA 2P 10A C-curve) | 10 A | < 0.3 A AC |
| `XPSU` | 24 VDC Control PSU | `PSU_24V_5A` (Mean Well NDR-120-24) | 24 V, 5.0 A | 1.475 A peak |
| `XF_CTL` | 24 VDC Output Fuse | `FUSE_3A` (3 A DIN glass fuse) | 3.0 A | 1.475 A peak |
| `XK_PWR` | Mains Supervision Relay | `RLY_220VAC_10A` (Omron MY2N 220VAC) | 10 A | 0.015 A |
| `XESTOP` | Emergency Stop Mushroom | `ESTOP_NC_10A` (Tend NC) | 10 A | 1.475 A |
| `XPB_RST` | Safety Reset Pushbutton | `PB_NO_10A` (Tend NO) | 10 A | 0.015 A |
| `XK_SAFE` | Safety Latch Relay | `RLY_24VDC_10A` (Omron MY2N 24VDC) | 10 A | 1.460 A |
| `XKM_MAIN` | Main Safety Contactor | `CONTACTOR_24VDC_50A` (Shihlin S-P50T 24VDC) | 50 A | 5.7 A |
| `XKM_UP`, `XKM_DN` | Reversing Contactors | `CONTACTOR_24VDC_50A` (Shihlin S-P50T 24VDC) | 50 A | 5.7 A |
| `XK_CMD_*`, `XK_INH_*` | Command & Inhibit Relays | `RLY_24VDC_10A` (Omron MY2N 24VDC) | 10 A | 0.23 A |
| `XK_IL_UP`, `XK_IL_DN` | Contactor Mirror Interlocks | `RLY_24VDC_10A` (Omron MY2N 24VDC) | 10 A | 0.23 A |
| `XK_BRK` | Brake Release Relay | `RLY_24VDC_10A` (Omron MY2N 24VDC) | 10 A | 1.00 A |

---

## 2. Panel Layout & Terminal Blocks

Mount all breakers, PSU, relays, contactors, and DIN terminal blocks inside the `600 × 500 × 250 mm` IP54 enclosure bolted to the rear/side of the mast (or floor pedestal).

### Terminal Block `TB1` (Power & Motor — 600 V, 35 A DIN Terminals, Wire Size 3.5 mm² XLPE/PVC)
- `TB1-1`: Mains `L1` (Black/Brown) -> `XCB_M(l1)` & `XCB_CTL(li)`
- `TB1-2`: Mains `L2` (Red/Black) -> `XCB_M(l2)` & `XCB_CTL(ni)`
- `TB1-3`: Mains `L3` (Blue/Grey) -> `XCB_M(l3)`
- `TB1-4`: Mains `PE` (Green/Yellow, bonded directly to enclosure ground bar, `XPSU vn`, and mast frame)
- `TB1-5`: Motor `U (mu)` <- `XKM_UP(t1)` (`L1_s`) & `XKM_DN(t1)` (`L3_s`)
- `TB1-6`: Motor `V (mv)` <- `XKM_UP(t2)` & `XKM_DN(t2)` (`L2_s`)
- `TB1-7`: Motor `W (mw)` <- `XKM_UP(t3)` (`L3_s`) & `XKM_DN(t3)` (`L1_s`)
- `TB1-8`: Motor `PE` <- Ground bar (`PE`)

### Terminal Block `TB2` (24 VDC Brake & Field I/O — 300 V, 10 A DIN Terminals, Wire Size 0.75–1.5 mm²)
- `TB2-1` (`br_a`): `BR+` (`1.5 mm²` shielded twisted pair to motor brake) <- `XK_BRK(NO)` + snubber `R_BRK_SNUB (47 Ω)`
- `TB2-2` (`br_b`): `BR-` (`1.5 mm²` to motor brake) <- `PE / 0V` bus + `XD_BRK_FLY (1N4007)` anode
- `TB2-3` (`up_a`): UP Pendant Common (`+24 V` from `safe_24v`)
- `TB2-4` (`up_b`): UP Pendant Return -> `XK_CMD_UP` & `XK_INH_UP` coils
- `TB2-5` (`dn_a`): DOWN Pendant Common (`+24 V` from `safe_24v`)
- `TB2-6` (`dn_b`): DOWN Pendant Return -> `XK_CMD_DN` & `XK_INH_DN` coils
- `TB2-7` (`top_a`): Top Limit Switch (`NC`) Supply <- `up_perm`
- `TB2-8` (`top_b`): Top Limit Switch (`NC`) Return -> `XKM_UP` coil, `XD_BRK_UP`, `XD_IL_UP`
- `TB2-9` (`bot_a`): Bottom Limit Switch (`NC`) Supply <- `dn_perm`
- `TB2-10` (`bot_b`): Bottom Limit Switch (`NC`) Return -> `XKM_DN` coil, `XD_BRK_DN`, `XD_IL_DN`
- `TB2-11` (`otr_a`): Over-Travel Limit Switch (`NC`) Supply <- `XESTOP` output
- `TB2-12` (`otr_b`): Over-Travel Limit Switch (`NC`) Return -> `XPB_RST` & `XK_SAFE(COM)`
- `TB2-13` / `TB2-14`: Pendant E-Stop (`NC`) and Reset (`NO`) (wired internally inside pendant/panel front per `XESTOP` & `XPB_RST`)

---

## 3. Point-to-Point Wiring Instructions

### 3.1 Main 3-Phase Power Wiring (`3.5 mm²` Copper, Ferruled)
1. Wire `L1, L2, L3` from `TB1-1..3` through the 6.3 A motor-protective circuit breaker `XCB_M` (`MPCB_3P_6A3`, Shihlin `MR-32S-6.3` set to motor FLA) to outputs `l1_m, l2_m, l3_m`.
2. Wire `l1_m, l2_m, l3_m` to the input poles (`l1, l2, l3`) of Main Safety Contactor `XKM_MAIN`.
3. Wire `XKM_MAIN` output poles (`l1_s, l2_s, l3_s`) in parallel to the line poles of BOTH `XKM_UP` and `XKM_DN`.
4. Wire `XKM_UP` load poles directly to `TB1-5..7` (`mu=L1_s, mv=L2_s, mw=L3_s`).
5. Wire `XKM_DN` load poles with **U and W swapped** to `TB1-5..7` (`mu=L3_s, mv=L2_s, mw=L1_s`).
   - **Panel Builder Note:** Verify mechanical/electrical interlock before powering mains: `XKM_UP` and `XKM_DN` must also share a physical mechanical interlock bar (`Shihlin AR-P50`) in addition to the electrical mirror relays `XK_IL_UP` / `XK_IL_DN`.

### 3.2 Control Power & Safety Latch Chain (`0.75 mm²` Blue for +24 VDC, White/Blue for 0 V)
1. Tap `L1` and `L2` upstream of `XKM_MAIN` through `XCB_CTL` (`10 A 2P MCB`) to `l1_c, l2_c`.
2. Connect `l1_c, l2_c` to `XPSU` (`Mean Well NDR-120-24` L/N) and `XK_PWR` (`220 VAC` relay coil).
3. Bond `XPSU (-V)` (`vn`) to `PE` ground bus.
4. Wire `XPSU (+V)` through `XF_CTL` (`3 A` fuse) to `v24` bus -> `XK_PWR(COM)`.
5. Wire `XK_PWR(NO)` (`k_pwr_no`) -> `XCB_M` auxiliary NO contact (`x1-x2`, `MR-AE-11`, closed when MPCB is ON) -> `mpcb_ok` -> `XESTOP` NC contact -> `TB2-11` (`otr_a`).
6. Wire `TB2-12` (`otr_b`) to BOTH `XPB_RST` (`NO` contact) AND `XK_SAFE(COM)`.
7. Wire `XPB_RST` output and `XK_SAFE(NO)` together to `safe_24v`, and connect `safe_24v` to `XK_SAFE` coil (`+`) and `XKM_MAIN` coil (`+`). Tie all `-` coil terminals (`cn`) to `0V/PE`.
   - **Result:** Any loss of mains power, MPCB thermal/magnetic overload trip (`XCB_M`), opening of E-Stop, or tripping of Over-Travel unlatches `XK_SAFE`, drops `XKM_MAIN`, all motion contactors, and `XK_BRK` (applying the spring brake immediately), and prevents auto-restart until the fault is cleared and `XPB_RST` is pressed.

### 3.3 Hold-to-Run, Simultaneous-Button Lockout & Reversing Interlock
1. Feed `TB2-3` (`up_a`) and `TB2-5` (`dn_a`) from `safe_24v`.
2. Return `TB2-4` (`up_b`) to coils of `XK_CMD_UP` and `XK_INH_UP` in parallel.
3. Return `TB2-6` (`dn_b`) to coils of `XK_CMD_DN` and `XK_INH_DN` in parallel.
4. Wire UP command permission: `safe_24v` -> `XK_CMD_UP(COM -> NO)` (`up_cmd_v`) -> `XK_INH_DN(COM -> NC)` (`up_il_1`) -> `XK_IL_DN(COM -> NC)` (`up_perm`) -> `TB2-7` (`top_a`).
5. Wire DOWN command permission: `safe_24v` -> `XK_CMD_DN(COM -> NO)` (`dn_cmd_v`) -> `XK_INH_UP(COM -> NC)` (`dn_il_1`) -> `XK_IL_UP(COM -> NC)` (`dn_perm`) -> `TB2-9` (`bot_a`).
6. Return `TB2-8` (`top_b`) to `XKM_UP` coil (`+`). Return `TB2-10` (`bot_b`) to `XKM_DN` coil (`+`).
7. **Mirror Interlock RC Guard:**
   - From `top_b`, wire `XD_IL_UP` (`1N4007` anode-to-cathode) -> `R_CHG_ILU` (`22 Ω, 1 W`) -> `il_up_coil` (`XK_IL_UP` coil `+` in parallel with `C_IL_UP` `4.7 µF, 50 V` electrolytic capacitor to `0V`).
   - From `bot_b`, wire `XD_IL_DN` (`1N4007`) -> `R_CHG_ILD` (`22 Ω, 1 W`) -> `il_dn_coil` (`XK_IL_DN` coil `+` in parallel with `C_IL_DN` `4.7 µF, 50 V` to `0V`).
   - This provides an `~8.8 ms` break-before-make dead-time between reversing contactors.

### 3.4 Fail-Safe 24 VDC Brake Wiring
1. Wire steering diodes `XD_BRK_UP` (`1N4007`, anode at `top_b`) and `XD_BRK_DN` (`1N4007`, anode at `bot_b`) with cathodes joined at `brk_coil` -> `XK_BRK` coil (`+`).
2. Wire `safe_24v` -> `XK_BRK(COM -> NO)` -> `TB2-1` (`br_a`). Tie `TB2-2` (`br_b`) to `0V/PE`.
3. Install the fast-drop inductive clamp directly across `TB2-1` (`br_a`) and `TB2-2` (`br_b`): `R_BRK_SNUB` (`47 Ω, 5 W`) in series with `XD_BRK_FLY` (`1N4007`, cathode toward `R_BRK_SNUB` / `br_a`, anode at `br_b`).
4. Install `100 kΩ` (`0.25 W`) bleed resistors from switched 24 VDC nodes (`otr_a, otr_b, safe_24v, up_cmd_v, dn_cmd_v, up_il_1, dn_il_1, up_perm, dn_perm, br_a`) to `0V/PE` as shown in [lift.cir](file:///home/phyrexian/.cache/tmp/hs_loop_ws_6nc2zg_y/design/electrical/lift.cir) to bleed leakage/capacitance cleanly.

### 3.5 Limit Switch Routing (Moving Mast Harness)
- Route the 24 VDC motor brake cable and limit switch cable (`TOP`, `BOT`, `OTR`) in shielded oil-resistant flexible cable inside a cable carrier / conduit along the mast side flange.
- **Limit Switch Actuation Cam Positions** (mounted on carriage side bracket):
  - `BOT` (`NC`): opens at `z_carriage = 0 mm` (lowest working stop).
  - `TOP` (`NC`): opens at `z_carriage = +2,000 mm` (highest working stop).
  - `OTR` (`NC`): dual-direction plunger switch actuated by over-travel cams at `-40 mm` (below `BOT`) and `+2,040 mm` (above `TOP`), well clear of the polyurethane mechanical dead-stops at `-60 mm` and `+2,060 mm`.
