# Assembly, Wiring, and First Power-Up Guide

## 1. Design Basis & Requirements Resolution

### Supply Voltage Reading
- **Selected Reading:** `mains_v = none` (no AC mains wall breaker); portable **24.0 V DC** shop supply input, backed up seamlessly by an internal salvaged 4S3P 14.4 V Li-ion battery pack boosted to 24.0 V.
- The brief explicitly states *"portable 24V DC battery pack warmer for cold-storage drones, no wall breaker since it runs off a shop DC supply"*. Therefore, no AC-DC mains PSU (such as `printer-3d-broken` LRS-350) is required or fitted.

### Safety Conflict Resolution ("never exceed 40C" vs. "if it runs away past limit, only log the spike")
- Logging a runaway without cutting power would violate the hard requirement *"never exceed 40C"* and create a lithium battery thermal-runaway / fire hazard.
- This design enforces **both**:
  1. **Firmware spike logging & cutoff:** At `>= 38.0 C`, `warmer_firmware.ino` records the timestamp and peak temperature in its RAM spike ring buffer and ATmega328P EEPROM (`0x00`: `0xA55A` magic, `0x02`: 32-bit spike count, `0x06`: float peak C), logs `OVERTEMP_SPIKE_LOG` over Serial (`HI` on LED readout), and cuts heater duty to `0%`.
  2. **Independent hardware cutoff latch:** A dedicated `LM393DR` dual comparator (`U5A`/`U5B`) + second `MF52A103F3950 (A1)` thermistor (`TH2`) latches at `38.0 C` (2.0 C margin below the 40.0 C hard limit), directly pulling the `UCC27324DR` heater gate driver input LOW and signaling `PIN_HW_TRIP_N` (`D5`) to the Arduino Uno. Once tripped, `U5B` holds `U5A` latched until the pack cools below `34.0 C` and the operator presses `SW_RST` (`D6`).

---

## 2. Mechanical & Thermal Construction (Warming Sleeve)

1. **Sleeve Wrap:** Build a wrap-around insulated sleeve using closed-cell neoprene foam (5 mm) lined on the inside with high-temperature silicone sheet and a thin aluminum foil/plate heat spreader (~50 g) to distribute heat evenly around the ~1 kg drone battery pack (`C_th ~ 1000 J/K`, `loss ~ 0.35 W/K`).
2. **Heater Array (`KNP03SJ0100A10` x 24):** Solder the 24 wirewound 10 ohm 3W resistors into **3 parallel strings of 8 series resistors** (`80 ohm / 3 = 26.67 ohm` total, 72 W rated, dissipating 21.6 W at 24.0 V = 0.90 W/resistor). Bond the array onto the aluminum heat spreader under Kapton tape so all resistors have uniform thermal contact.
3. **Thermistor Placement (`MF52A103F3950 (A1)` x 2):**
   - `TH1` (control probe -> Arduino Uno `A0`): Bond directly to the drone battery pack contact zone in the center of the sleeve with thermally conductive silicone/Kapton tape.
   - `TH2` (independent safety probe -> `LM393DR` IN-): Bond adjacent to the heater spreader / pack interface to catch localized heater runaway even if `TH1` is displaced.
4. **Circulation Fan (`SF6025SM24`):** Mount on the control/electronics manifold with a wire finger guard, directing 21.5 CFM airflow across the power electronics (`AOD2610E`, `LM2596SX-5.0`, `UC3843`) and into the sleeve air channel.
5. **Salvaged 4S3P Battery Pack (`LAPTOP-18650-PACK` x 3):**
   - Open 3 dead laptop packs carefully (no metal blades contacting cells; discard any cell < 2.0 V, dented, rusted, or hot).
   - Screen 12 matched 18650 cells using `FT-LAPTOP-CELL-V`, `FT-LAPTOP-CELL-CAP`, and `FT-LAPTOP-CELL-SD` in `test_procedure.md`.
   - Spot-weld or bus-bar into a **4S3P** configuration (`14.4 V` nominal, `12.0 V - 16.8 V` operating range, `>= 4.5 Ah` = `>= 64.8 Wh` raw, `58.32 Wh` usable at 90% DoD). Mount inside an insulated battery compartment away from the heater spreader.

---

## 3. Complete Wiring & Bill of Materials Mapping

Every BOM line is wired as follows (wire sizes: **18 AWG** silicone wire for 24V rail, battery bus, and heater leads; **24 AWG** for logic, NTCs, and LED signals):

| BOM Part Number | Qty | RefDes | Wiring Connections |
|---|---|---|---|
| `KF25C-7.62-2P` | 1 | `J1` | Pin 1 (`+24V_SHOP`) -> `Q_ORING` (`AOD4185` Drain) -> `V_RAIL (+24V)`; Pin 2 (`GND`) -> `GND` star bus (18 AWG). |
| `AOD4185` | 1 | `Q_ORING` | Drain <- `J1` `+24V_SHOP`; Source -> `V_RAIL (+24V)`; Gate driven to `V_RAIL - 12V` when shop supply present and clamped to `V_RAIL` when disconnected (18 AWG). |
| `LAPTOP-18650-PACK` | 3 | `BT1` | 12 screened cells wired 4S3P (`B+` 14.4V nom, `B-` `GND`) -> `L1` (`SMDRI127-330MT`) input via 18 AWG. |
| `ERS1VM471G16OT` | 4 | `C_BATT, C_BOOST, C_RAIL1..2` | `C_BATT`: across `BT1` (`B+`/`GND`); `C_BOOST`: across `V_BOOST_RAW`/`GND`; `C_RAIL1..2` (parallel `940 uF`): across `V_RAIL`/`GND`. |
| `UC3843BD1R2G` | 1 | `U2` | `VCC` powered from `BT1`/`V_BOOST` via bootstrap; `OUT` (pin 6) -> `RG2` -> `Q2` gate; `VFB` (pin 2) senses `V_BOOST_RAW` divider (`24.15 V` target); `ISENSE` (pin 3) senses `Q2` source current. |
| `SMDRI127-330MT` | 1 | `L1` | Connected between `BT1 (+14.4V)` and `Q2` drain / `D1` anode (18 AWG). |
| `AOD2610E` (`Q2`) | 1 | `Q2` | Drain -> `L1`/`D1`; Gate -> `RG2` (`100 ohm` `0805W8F1000T5E`) -> `U2` pin 6; Source -> `GND` (current sense). |
| `SS54` (`D1`, `D2`) | 2 | `D1, D2` | `D1`: anode to `Q2` drain/`L1`, cathode to `V_BOOST_RAW` (`24.15 V`). `D2`: anode to `V_BOOST_RAW`, cathode to `V_RAIL (+24V)` for seamless ORing when `J1` shop supply disconnects. |
| `LM2596SX-5.0/NOPB` | 1 | `U3` | `VIN` (pin 1) <- `V_RAIL (+24V)`; `GND` (pin 3,5) -> `GND`; `VOUT` (pin 2,4) -> `+5V_RAIL` (feeds `U1` `5V` pin, `U4`, `U5`, `U6`). |
| `A000066` (Arduino Uno) | 1 | `U1` | `5V` <- `+5V_RAIL`; `GND` -> `GND`; `A0` <- `TH1` divider; `D3` -> `U4` IN_A; `D4` -> `Q3` gate; `D5` <- `U5` latch (`HW_TRIP_N`); `D6` <- `SW_RST` to `GND`; `D7` -> `U6` CLK; `D8` -> `U6` DIO. |
| `K2-1102DP-C4SW-04` | 1 | `SW_RST` | Panel fault reset pushbutton wired between (`U1 D6` + `U5B IN-`) and `GND` (24 AWG); clears both software fault and `U5` hardware latch when cause is gone (`T < 34.0 C`). |
| `KNP03SJ0100A10` | 24 | `HR1..24` | 3P8S array (`26.67 ohm`): `+` end -> `V_RAIL (+24V)` (18 AWG); `-` end -> `Q1` Drain (18 AWG). |
| `AOD2610E` (`Q1`) | 1 | `Q1` | Drain <- `HR1..24` low side; Gate <- `RG1` (`100 ohm` `0805W8F1000T5E`) <- `U4` `OUTA` (pin 7); Source -> `GND` (18 AWG). |
| `UCC27324DR` | 1 | `U4` | `VDD` <- `+5V_RAIL`; `GND` -> `GND`; `INA` (pin 2) <- `U1 D3` (via 10k series resistor, clamped LOW by `U5A OUTA` on hardware trip); `OUTA` (pin 7) -> `RG1` -> `Q1` gate. |
| `LM393DR` | 1 | `U5` | `VCC` <- `+5V_RAIL`; `GND` -> `GND`; `U5A` compares `TH2` divider (`IN+`, drops below `1.84 V` at `>= 38.0 C`) against `1.84 V` ref (`IN-`). On trip, `U5A OUTA` pulls `U4 INA`, `U1 D5 (HW_TRIP_N)`, and `U5B IN+` LOW; `U5B OUTB` pulls `U5A IN+` LOW to latch until `T < 34.0 C` and `SW_RST` pulls `U5B IN-` to `GND`. |
| `MF52A103F3950 (A1)` | 2 | `TH1, TH2` | `TH1`: wired between `U1 A0` and `GND` (with `10k` `0805W8F1002T5E` pull-up to `+5V_RAIL`). `TH2`: wired between `U5A IN+` and `GND` (with `10k` pull-up to `+5V_RAIL`). |
| `SF6025SM24` | 1 | `FAN1` | `+24V` red lead -> `V_RAIL (+24V)`; `-` black lead -> `Q3` Drain (24 AWG). |
| `CJ2310` | 1 | `Q3` | Drain <- `FAN1 -`; Gate <- `U1 D4`; Source -> `GND`. |
| `TM1637-DIP20` | 1 | `U6` | `VCC` <- `+5V_RAIL`; `GND` -> `GND`; `CLK` <- `U1 D7`; `DIO` <- `U1 D8`; `SEG1..8` & `GRID1..4` -> `DS1`. |
| `FJ3461AH` | 1 | `DS1` | 4-digit common-cathode pins (`DIG1..4`) -> `U6 GRID1..4`; segment pins (`A..G, DP`) -> `U6 SEG1..8`. |
| `0805W8F1002T5E` | 10 | `R1..R10` | `R1`: `TH1` 10k pull-up to 5V; `R2`: `TH2` 10k pull-up to 5V; `R3-R6`: LM393 `38.0 C` ref & hysteresis latch resistors; `R7`: `D3` series isolation (allows `U5` to clamp `U4 INA` LOW); `R8`: `HW_TRIP_N` 10k pull-up to 5V; `R9-R10`: `TM1637` CLK/DIO 10k pull-ups to 5V. |
| `0805W8F1000T5E` | 2 | `RG1, RG2` | `RG1` (`100 ohm`): `U4 OUTA` to `Q1` gate; `RG2` (`100 ohm`): `U2 OUT` to `Q2` gate. |

---

## 4. First Power-Up Sequence

1. **Before connecting battery `BT1` or heater `HR1..24`:**
   - Verify no solder bridges across `V_RAIL` and `GND` (resistance > 1 kOhm).
   - Connect a current-limited **24.0 V DC (0.5 A limit)** bench supply to `J1` (`KF25C-7.62-2P`).
   - Confirm `+5V_RAIL` measures `4.90 V - 5.10 V` and Arduino Uno `5V` rail is within `4.90 V - 5.10 V`.
   - Confirm `DS1` (`FJ3461AH`) illuminates and displays room temperature (`~26.0C`) or `E-Pr` if `TH1` is intentionally unplugged.
2. **Verify Safety Cutoffs Dry:**
   - Unplug `TH1`: `DS1` must show `E-Pr` within 250 ms and `U4 OUTA` (`Q1` gate) must measure `0.0 V`.
   - Warm `TH2` with a heat gun/finger-controlled probe simulator above `38.0 C`: `U5` must latch `HW_TRIP_N` (`D5`) LOW (`< 0.4 V`), `DS1` must show `H-ot`, and `Q1` gate must remain `0.0 V` even if `D3` is commanded HIGH.
3. **Connect Heater & Screened 4S3P Battery Pack:**
   - Connect `HR1..24` and `BT1` (with `24.0 V` shop supply current limit raised to `2.5 A`).
   - Verify `V_RAIL` stays within `22.80 V - 25.20 V` when switching off the shop supply at `J1` (battery boost takeover).
