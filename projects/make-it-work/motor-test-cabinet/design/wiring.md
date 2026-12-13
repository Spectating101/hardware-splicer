# Panel Wiring Guide (`design/wiring.md`)

**Project:** Five-Tier 100-Slot DC Motor Test Cabinet (Taoyuan)
**Supply Input:** 220 VAC, 60 Hz, Single-Phase (L, N, PE) — dedicated 20 A branch circuit
**Safety Standard Reference:** IEC 60204-1 / Taiwan CNS indoor industrial control panel practice (PELV 12 VDC control & motor circuits)

---

## 1. Wire Gauge & Colour Schedule

| Circuit Function | Wire Gauge (AWG / mm²) | Insulation Colour | Wire Tag Prefix |
| :--- | :--- | :--- | :--- |
| AC Main Feeder (L) | 10 AWG (5.5 mm²) UL1015 | Black | `AC-L` |
| AC Main Feeder (N) | 10 AWG (5.5 mm²) UL1015 | White | `AC-N` |
| Protective Earth (PE) | 10 AWG (5.5 mm²) main / 14 AWG branch | Green / Yellow | `PE` |
| AC Branch Feeders (Tier & Vent L/N) | 14 AWG (2.0 mm²) UL1015 | Black (L), White (N) | `L-T{1..5}`, `N-T{1..5}`, `L-VENT` |
| 12 VDC Main PSU -> Contactor Bus | 8 AWG (8.0 mm²) UL1015 | Red (+12V), Blue/Black (0V) | `T{1..5}-12V-M`, `T{1..5}-0V-M` |
| 12 VDC Contactor Pole -> Slot Group Bus | 12 AWG (3.5 mm²) UL1015 | Red | `T{1..5}-BUS-{A,B,C}` |
| Per-Slot Motor Feed (+ / -) | 16 AWG (1.25 mm²) UL1015 / Silicone | Red (+), Black/Blue (-) | `T{1..5}-S{01..20}-M+`, `M-` |
| 12 VDC Aux Supply (+12V_AUX) | 18 AWG (0.75 mm²) UL1015 | Orange | `T{1..5}-AUX+` |
| 12 VDC Control / Switched Signal | 18 AWG (0.75 mm²) UL1015 | Yellow | `T{1..5}-CTL`, `T{1..5}-S{01..20}-SW` |
| 12 VDC LED Anode Feeds (Green / Red) | 18 AWG (0.75 mm²) UL1015 | Green (`G+`), Pink/Brown (`R+`) | `T{1..5}-S{01..20}-G+`, `R+` |
| 0 VDC Aux / Signal Return | 18 AWG (0.75 mm²) UL1015 | Blue | `T{1..5}-0V` |

> **Note:** Ferrule all stranded conductors before inserting into screw/spring DIN terminal blocks, contactors, and power supplies.

---

## 2. Main AC Distribution Panel (`TB-MAIN` & Breakers)

Located in the lower electrical bay (below Tier 5, behind the lockable service access panel).

| From | Terminal | Wire Spec | To | Terminal | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Site 220V Feeder | `L` | 10 AWG Black | `TB-MAIN` | `1 (L_IN)` | Dinkle DK10N |
| Site 220V Feeder | `N` | 10 AWG White | `TB-MAIN` | `2 (N_IN)` | Dinkle DK10N |
| Site Earth | `PE` | 10 AWG Grn/Yel | `PE-BAR` | `Stud 1` | Brass main earth bar bonded to cabinet frame & doors |
| `TB-MAIN` | `1 (L_IN)` | 10 AWG Black | `NFB-MAIN` (BH2P-20A) | `1 (Line L)` | Main 2P 20A disconnect |
| `TB-MAIN` | `2 (N_IN)` | 10 AWG White | `NFB-MAIN` (BH2P-20A) | `3 (Line N)` | |
| `NFB-MAIN` | `2 (Load L)` | 10 AWG Black | `K-MAINS` (LC1D25M7) | `1/L1, 3/L2, 5/L3` | 3-pole jumper/comb feeds main safety contactor |
| `NFB-MAIN` | `2 (Load L)` | 18 AWG Black | `F-CTL` (DK4N-TF, 3A) | `In` -> `Out` | 3 A fuse for E-stop / reset / latch coil loop |
| `F-CTL` | `Out` | 18 AWG Black | `ES1` (XW1E-BV402M-R) | `1 (NC)` -> `2 (NC)` | Emergency stop mushroom button (front control panel, <=0.1 A coil current) |
| `ES1` | `2 (NC)` | 18 AWG Yellow | `PB-RESET` (YW1B-M1E10G) | `3 (NO)` | Also jumper `ES1:2` to `RY-LATCH:9 (COM)` |
| `PB-RESET` | `4 (NO)` | 18 AWG Yellow | `RY-LATCH` (MY2N-GS-R AC220) | `13 (Coil)` | Momentary reset energizes latch & contactor coils |
| `RY-LATCH` | `5 (NO)` | 18 AWG Yellow | `RY-LATCH` | `13 (Coil)` | Seal-in latch contact (stays off after E-stop release until reset) |
| `RY-LATCH` | `13 (Coil)` | 18 AWG Yellow | `K-MAINS` (LC1D25M7) | `A1` | 220 VAC contactor coil hot |
| `RY-LATCH` & `K-MAINS` | `14 (Coil)` & `A2` | 18 AWG White | `TB-AC-DIST-N` | `Com Bus` | 220 VAC coil neutral return |
| `K-MAINS` | `2/T1` | 14 AWG Black | `NFB-B1`, `NFB-B2` (BH2P-10A) | `1 (Line L)` | Pole 1 feeds Tiers 1 & 2 |
| `K-MAINS` | `4/T2` | 14 AWG Black | `NFB-B3`, `NFB-B4` (BH2P-10A) | `1 (Line L)` | Pole 2 feeds Tiers 3 & 4 |
| `K-MAINS` | `6/T3` | 14 AWG Black | `NFB-B5`, `NFB-VENT` (BH2P-10A) | `1 (Line L)` | Pole 3 feeds Tier 5 & Vent |
| `NFB-MAIN` | `4 (Load N)` | 10 AWG White | `TB-AC-DIST-N` | `Com Bus` | 6-way insulated neutral comb busbar |
| `TB-AC-DIST-N` | `Out 1..5` | 14 AWG White | `NFB-B1..B5` (BH2P-10A) | `3 (Line N)` | Dedicated 2P 10A breaker neutral per tier (`T1..T5`) |
| `TB-AC-DIST-N` | `Out 6` | 14 AWG White | `NFB-VENT` (BH2P-10A) | `3 (Line N)` | Dedicated 2P 10A breaker neutral for exhaust fans |

---

## 3. Tier Power & Control Wiring (Repeat for Tiers `T = 1..5`)

Each tier (`T1` top through `T5` bottom) is wired identically. Replace `{T}` with `1..5`.

### 3.1 AC Input & Power Supplies (`PSU-T{T}-M` & `PSU-T{T}-A`)

| From | Terminal | Wire Spec | To | Terminal | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `NFB-B{T}` | `2 (Load L)` | 14 AWG Black | `TB-T{T}-AC` | `1 (L)` | Dinkle DK4N |
| `NFB-B{T}` | `4 (Load N)` | 14 AWG White | `TB-T{T}-AC` | `2 (N)` | Dinkle DK4N |
| `PE-BAR` | `T{T}` | 14 AWG Grn/Yel | `TB-T{T}-AC` | `3 (PE)` | |
| `TB-T{T}-AC` | `1 (L), 2 (N), 3 (PE)` | 14 AWG Blk/Wht/GY | `PSU-T{T}-M` (`RSP-750-12`) | `L, N, FG` | Main 12V 62.5A supply |
| `TB-T{T}-AC` | `1 (L), 2 (N), 3 (PE)` | 18 AWG Blk/Wht/GY | `PSU-T{T}-A` (`LRS-75-12`) | `L, N, FG` | Always-on 12V 6A supply |
| `PSU-T{T}-M` | `-V` (2 terminals parallel) | 2x 10 AWG Blue/Blk | `TB-T{T}-0V-BAR` | `Main -` | Shared tier 0 VDC return bar |
| `PSU-T{T}-A` | `-V` | 18 AWG Blue | `TB-T{T}-0V-BAR` | `Aux -` | Ties main and aux 0 VDC references |
| `TB-T{T}-0V-BAR` | `PELV` | 14 AWG Blue | `TB-T{T}-AC` | `3 (PE)` | PELV 0V-to-PE reference bond |

### 3.2 Start/Stop Switch, Over-Temp Cutoff & Contactor Coil (`K-T{T}`)

| From | Terminal | Wire Spec | To | Terminal | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `PSU-T{T}-A` | `+V` | 16 AWG Orange | `TB-T{T}-AUX+` | `Bus` | Always-on +12 VDC distribution |
| `TB-T{T}-AUX+` | `CTL-IN` | 18 AWG Orange | `SW-T{T}` (`YW1S-2E20`) | `13 (NO)` | Front panel tier Start/Stop selector |
| `SW-T{T}` | `14 (NO)` | 18 AWG Yellow | `TB-T{T}-CTL` | `1` | |
| `TB-T{T}-CTL` | `1` | 18 AWG Yellow | `TSW-T{T}` (`KSD301-70C-NC`) | `Pin 1` | Mounted at top-center air outlet of Tier `T` |
| `TSW-T{T}` | `Pin 2` | 18 AWG Yellow | `TB-T{T}-CTL` | `2` | |
| `TB-T{T}-CTL` | `2` | 18 AWG Yellow | `K-T{T}` (`LC1D50AJD`) | `A1 (+)` | Contactor 12 VDC coil positive |
| `K-T{T}` | `A2 (-)` | 18 AWG Blue | `TB-T{T}-0V-BAR` | `Coil -` | Contactor 12 VDC coil return |
| `K-T{T}` | `A2` -> `A1` | Component leads | `D-T{T}-K` (`1N4007`) | `Anode -> Cathode` | Flyback diode directly across `A1/A2` |

### 3.3 Contactor Main DC Bus Distribution (`K-T{T}` Poles 1–3)

| From | Terminal | Wire Spec | To | Terminal | Steady Load |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `PSU-T{T}-M` | `+V` (3 parallel terminals) | 3x 12 AWG Red | `K-T{T}` | `1/L1, 3/L2, 5/L3` | Total 40 A nominal |
| `K-T{T}` | `2/T1` | 12 AWG Red | `TB-T{T}-BUS-A` | `Feed` | Slots 1–7 (`14 A` steady) |
| `K-T{T}` | `4/T2` | 12 AWG Red | `TB-T{T}-BUS-B` | `Feed` | Slots 8–14 (`14 A` steady) |
| `K-T{T}` | `6/T3` | 12 AWG Red | `TB-T{T}-BUS-C` | `Feed` | Slots 15–20 (`12 A` steady) |

---

## 4. Per-Slot Motor, PTC, Microswitch & LED Wiring (Repeat for Slots `k = 1..20` per Tier)

Replace `{T}` with tier `1..5` and `{k}` with slot `01..20`.
- Slots `01..07` draw `+12V_SW` from `TB-T{T}-BUS-A`.
- Slots `08..14` draw `+12V_SW` from `TB-T{T}-BUS-B`.
- Slots `15..20` draw `+12V_SW` from `TB-T{T}-BUS-C`.

Each slot uses an 8-pin DIN terminal group `TB-T{T}-S{k}` (pins `1..8`) and one 12 VDC relay `RY-T{T}-S{k}` (`Omron MY2N-GS-R DC12` in `PYF08A` socket):

| Terminal / Component | Pin | Wire Spec | Connected To | Pin | Function |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `TB-T{T}-BUS-{A/B/C}` | `Out {k}` | 16 AWG Red | `TB-T{T}-S{k}` | `1` | Switched +12V bus input |
| `TB-T{T}-S{k}` | `1` | Component / PCB carrier | `PTC-T{T}-S{k}` (`MF-R250`) | `Lead A` | 2.5A hold PPTC overcurrent protection |
| `PTC-T{T}-S{k}` | `Lead B` | 16 AWG Red (Silicone) | `TB-T{T}-S{k}` -> `Motor Slot {k}` | `2` -> `WAGO +` | Motor positive lead (`m{k}a`) |
| `Motor Slot {k}` | `WAGO -` | 16 AWG Black (Silicone) | `TB-T{T}-S{k}` -> `TB-T{T}-0V-BAR` | `3` -> `0V` | Motor negative return (`m{k}k`) |
| `TB-T{T}-AUX+` | `Out {k}` | 18 AWG Orange | `TB-T{T}-S{k}` | `4` | Always-on +12V aux to slot microswitch |
| `TB-T{T}-S{k}` | `4` | 18 AWG Orange | `MS-T{T}-S{k}` (`Omron SS-5GL`) | `C (COM)` | Slot presence microswitch |
| `MS-T{T}-S{k}` | `NO` | 18 AWG Yellow | `TB-T{T}-S{k}` | `5` | Closed when 50x60 mm motor is seated |
| `TB-T{T}-S{k}` | `5` | 18 AWG Yellow | `RY-T{T}-S{k}` (`PYF08A`) | `13 (Coil +)` | Energizes relay when motor seated |
| `RY-T{T}-S{k}` | `14 (Coil -)` | 18 AWG Blue | `TB-T{T}-0V-BAR` | `0V` | Relay coil negative return |
| `RY-T{T}-S{k}` | `14 -> 13` | Component leads | `D-T{T}-S{k}` (`1N4007`) | `A -> K` | Flyback diode across socket pins `14` & `13` |
| `TB-T{T}-AUX+` | `Out {k}` | 18 AWG Orange | `RY-T{T}-S{k}` (`PYF08A`) | `9 (COM)` | Common feed for Green/Red LED |
| `RY-T{T}-S{k}` | `5 (NO)` | 18 AWG Green | `TB-T{T}-S{k}` | `6` -> `LED-G (+)` | Green 12V LED anode (`g{k}a`) — ON when seated |
| `RY-T{T}-S{k}` | `1 (NC)` | 18 AWG Pink | `TB-T{T}-S{k}` | `8` -> `LED-R (+)` | Red 12V LED anode (`r{k}a`) — ON when empty |
| `LED-G (-)` & `LED-R (-)` | `-` | 18 AWG Blue | `TB-T{T}-S{k}` | `7` -> `0V` | Common cathode return (`g{k}k`, `r{k}k`) |

> **MY2N-GS-R / PYF08A Pinout Note:** On Omron PYF08A 8-pin socket, `13/14` are coil (`14` `-`, `13` `+` if polarized LED variant), Pole 1 is `9` (COM), `5` (NO), `1` (NC). Pole 2 (`12, 8, 4`) is spare.

---

## 5. Exhaust Ventilation & Door Interlock Wiring (`VENT`)

Located in the lower electrical bay (`PSU-VENT`, `RY-VENT`) and top exhaust plenum (`FAN1..FAN4`), with `DSW-1` mounted on the upper front door mullion.

| From | Terminal | Wire Spec | To | Terminal | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `NFB-VENT` | `2 (Load L)` | 14 AWG Black | `TB-VENT` | `1 (L)` | |
| `NFB-VENT` | `4 (Load N)` | 14 AWG White | `TB-VENT` | `2 (N)` | |
| `PE-BAR` | `VENT` | 14 AWG Grn/Yel | `TB-VENT` | `3 (PE)` | |
| `TB-VENT` | `1 (L), 2 (N), 3 (PE)` | 18 AWG Blk/Wht/GY | `PSU-VENT` (`LRS-75-12`) | `L, N, FG` | Safe 12 VDC door interlock supply |
| `PSU-VENT` | `-V` | 18 AWG Blue | `TB-VENT` | `6 (0V_VENT)` | Bonded to `TB-VENT:3 (PE)` |
| `PSU-VENT` | `+V` | 18 AWG Orange | `TB-VENT` | `4 (+12V_VENT)` | |
| `TB-VENT` | `4 (+12V_VENT)` | 18 AWG Orange | `DSW-1` (`TZ-8108`) | `3 (NO)` | Door limit switch (closed when doors shut) |
| `DSW-1` | `4 (NO)` | 18 AWG Yellow | `TB-VENT` | `5 (DOOR_SW)` | |
| `TB-VENT` | `5 (DOOR_SW)` | 18 AWG Yellow | `RY-VENT` (`PYF08A`) | `13 (Coil +)` | Energizes only when cabinet doors closed |
| `RY-VENT` | `14 (Coil -)` | 18 AWG Blue | `TB-VENT` | `6 (0V_VENT)` | |
| `RY-VENT` | `14 -> 13` | Component leads | `D-VENT` (`1N4007`) | `A -> K` | Flyback diode across coil |
| `TB-VENT` | `1 (L)` | 14 AWG Black | `RY-VENT` (`PYF08A`) | `9 (COM)` | 220 VAC switched hot feed |
| `RY-VENT` | `5 (NO)` | 14 AWG Black | `TB-VENT` | `7 (L_FAN_SW)` | 4-way distribution bridge |
| `TB-VENT` | `7 (L_FAN_SW)` | 4x 18 AWG Black | `FAN1..FAN4` (`A2175-HBT`) | `Terminal L` | 1.2 A max total (<< 10 A contact rating) |
| `FAN1..FAN4` | `Terminal N` | 4x 18 AWG White | `TB-VENT` | `2 (N)` | 4-way neutral bridge |
| `FAN1..FAN4` | `Frame Earth` | 4x 18 AWG Grn/Yel | `TB-VENT` | `3 (PE)` | Ground each aluminum fan housing |
