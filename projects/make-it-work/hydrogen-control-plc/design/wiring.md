# Control Panel Wiring, Power Distribution & Skid Integration

## 1. Site & Hazardous-Area Boundary
- **Hazardous classification**: The electrolyser skid and `3 m` around the skid and every H2/O2 vent outlet are treated as **Zone 2, Gas Group IIC, Temperature Class T1**.
- **Panel placement**: The `SC-605025-IP65` panel is installed in a safe electrical room `4.0 m` from the skid and `5.0 m` from all vent outlets, outside the Zone 2 boundary.
- **Skid-mounted safety hardware**: The stack over-temperature switch (`TSW_NC_85C`, Bartec `07-3323-1185`) is mounted directly on the stack and carries `Ex db IIC T6 Gb` certification. All client-supplied skid transmitters, solenoids, positioners, and switches must carry Zone 2 (or better) Group IIC T1 certification.

## 2. Three-Phase Power Distribution (`220 VAC 3-Phase 60 Hz`, Upstream `50 A` Feed)

```
L1, L2, L3 (220 VAC 3P, upstream 50 A)
  │
  ▼
[CB_MAIN] BREAKER_3P_32A (Main Isolator / MCB, A9F74332, 32 A Curve C; max steady load ~16 A <= 80% = 25.6 A)
  ├──► [CB_RECT] BREAKER_3P_32A (32 A Curve C branch MCB, A9F74332; protects 6 mm² XLPE branch) ──► [K_RECT] CONTACTOR_24VDC_50A ──► R1, R2, R3 (DC Rectifier, 5 kW, 13.8 A/phase)
  ├──► [MPCB_PUMP] GV2ME07+GVAE11 (1.6–2.5 A set 1.8 A; 1.75 A/phase; sim MPCB_3P_4A) ──► [K_PUMP] CONTACTOR_24VDC_12A ──► P1, P2, P3 (Pump, 0.4 kW)
  └──► [CB_CTL] BREAKER_2P_10A (L1–L2, 220 VAC)
          └──► [PSU] PSU_24V_5A (Mean Well NDR-120-24, 5 A)
                  ├──► [F_24] FUSE_3A (3 A) ──► +24 VDC Control/Safety Bus (p24) / 0 VDC (v0) (~1.75 A max)
                  │       ├──► Delta AS218RX-A PLC CPU + 2x AS06XA-A Modules + DOP-107BV HMI
                  │       ├──► Hardwired Safety Chain (K_SAFE coil, K_RECT coil via safe_latched & K_EN_RECT NO)
                  │       └──► 7x 4–20 mA Transmitters & Discrete Input Wet Feed (PLC DI common S/S tied to v0)
                  └──► [F_24_DO] FUSE_3A (3 A) ──► +24 VDC Relay DO Common (p24_do -> AS218RX-A C0) (~1.84 A max)
                          └──► Y0.0 (K_EN_RECT coil), Y0.1 (Cooling Solenoid), Y0.2 (Make-up Pump), Y0.3 (K_PUMP coil via MPCB aux), Y0.4 (N2 Purge), Y0.5 (Alarm)
```

- **Protective Earth (`PE`)**: Incoming `PE` terminates on the main copper earth bar (`TB-PE`), bonded to the enclosure body, door ground strap, DIN-rail ground, PSU `PE` terminal, rectifier frame, pump motor frame, and all shielded analog cable drains (grounded at panel end only).

## 3. Hardwired Latching Safety Circuit (`24 VDC`)
The hardwired safety loop cuts power to the rectifier contactor `K_RECT` independently of the PLC within `< 10 ms` (`< 0.1 s` requirement):

1. `+24 VDC` (`p24`) feeds the **series safety string**:
   - Door Emergency Stop Mushroom Pushbutton (`estop_a`–`estop_b`, NC)
   - Enclosure Hydrogen Detector Alarm Relay (`h2ok_a`–`h2ok_b`, closed while enclosure H2 is clean)
   - Stack Over-Temperature Switch (`TSW_NC_85C`, `h2ok_b`–`safe_ok`, opens above `85 °C`, recloses below `75 °C`)
2. Node `safe_ok` feeds the **Door Reset Pushbutton** (`rst_a`–`rst_b`, NO) in parallel with the seal-in contact `K_SAFE (COM–NO)` to node `safe_latched`.
3. `K_SAFE` (`RLY_24VDC_10A`, Omron `LY2N-DC24`) coil is connected between `safe_latched` and `v0` (with antiparallel `1N4007` flyback diode `XD_SAFE` and `100 kΩ` bleed resistor; `K_EN_RECT`, `K_RECT`, and `K_PUMP` coils similarly carry `1N4007` diodes `XD_EN_RECT`, `XD_RECT`, and `XD_PUMP`).
   - At power-up, `K_SAFE` is de-energised (safe). Pressing Reset momentarily energises and latches `K_SAFE`, provided all three safety contacts are closed.
   - If E-stop, H2 alarm, or `85 °C` over-temp opens, `safe_ok` drops to `0 V`, `K_SAFE` drops out and unlatches. Reclosing the fault contact does **not** re-energise `safe_latched` until the operator presses Reset on the door.
4. PLC relay output `%QX0.0` (`Y0.0`, supplied from `F_24_DO` via shared relay common `C0`) drives interposing relay `K_EN_RECT` (`RLY_24VDC_10A`, Omron `LY2N-DC24` with `XD_EN_RECT`). Its dry NO contact switches `safe_latched` (`F_24`) to `K_RECT` coil (`CONTACTOR_24VDC_50A`), maintaining galvanic separation between `F_24` and `F_24_DO`. Thus `K_RECT` closes **only** when BOTH the hardwired safety latch AND the PLC `rectifier_enable` output are active.
5. The second pole (NO) of DPDT safety relay `K_SAFE` (`LY2N-DC24`) feeds `+24 VDC` (`p24`) to PLC digital input `%IX0.4` (`safety_ok`), so the PLC immediately detects any hardwired trip (E-stop, H2 detector, or `85 °C` over-temp), cuts `rectifier_enable`, latches `FAULT`, lights the alarm, and executes controlled depressurisation.
6. PLC relay output `%QX0.3` (`Y0.3`, supplied from `F_24_DO` via `C0`) feeds through `MPCB_PUMP` NO auxiliary contact (`x1–x2`) to `K_PUMP` coil (`CONTACTOR_24VDC_12A`), preventing pump contactor energisation if the MPCB trips (and dropping both rectifier and pump fail-safe if `F_24_DO` opens while `F_24` keeps PLC/HMI/transmitters alive).

## 4. Terminal Block Schedule

| Terminal Group | Terminals | Function / Field Connection | Cable Spec |
| :--- | :--- | :--- | :--- |
| `TB-PWR` | `L1, L2, L3, PE` | Incoming 220 VAC 3-phase supply from upstream 50 A breaker | 4C x 14 mm² XLPE (CNS-rated > 50 A) |
| `TB-RECT` | `R1, R2, R3, PE` | Switched 220 VAC 3-phase feed to DC Rectifier | 4C x 6 mm² XLPE (CNS-rated > 32 A) |
| `TB-PUMP` | `P1, P2, P3, PE` | Switched 220 VAC 3-phase feed to Electrolyte Pump | 4C x 1.5 mm² |
| `TB-SAFE` | `1–8` | `estop_a/b` (door), `rst_a/b` (door), `h2ok_a/b` (H2 relay), `ot_a/b` (skid `TSW_NC_85C`) | 2C x 1.0 mm² shielded |
| `TB-DI` | `1–12` | `+24 V` (`F_24` `p24`) wet feed & inputs `%IX0.0`–`%IX0.4` (`AS218RX-A` DI common `S/S` wired to `0 VDC` `v0`) | 2C x 0.75 mm² |
| `TB-DO` | `1–12` | `+24 V` (`F_24_DO` `p24_do` via shared PLC relay common `C0`) / `0 V` switched to Cooling Solenoid (`%QX0.1`), Make-up Pump (`%QX0.2`, <= 0.5 A), N2 Solenoid (`%QX0.4`), Alarm (`%QX0.5`), with 3x `1N4007` flyback diodes across inductive loads (`%QX0.1`, `%QX0.2`, `%QX0.4` to `v0`) | 2C x 1.0 mm² |
| `TB-AI` | `1–14` | 7x `4–20 mA` loops (`%IW0`–`%IW6`) with `250 Ω 0.1% 0.5 W` axial precision shunts (`UPF50B250RV`, mounted in `TB-AI` shunt-carrier terminal blocks) across `AS218RX-A` / `AS06XA-A` `V+/COM` | 2C x 0.75 mm² twisted shielded |
| `TB-AO` | `1–8` | 4x `0–10 VDC` signals (`%QW0`–`%QW3`) to Rectifier setpoint & 3 valve positioners (`>= 1 kΩ` load) | 2C x 0.75 mm² twisted shielded |
| `COM` | `RS-485` | `AS218RX-A` `RS485 (SG+/SG-)` to `DOP-107BV` HMI on panel door (Modbus RTU, 9600/8/E/1) | Twisted pair shielded |

## 5. Skid Field Connections Checklist
- Connect all 7 transmitters (`TT-101` stack temp, `PT-101` H2 press, `PT-102` O2 press, `LT-101` level, `CT-101` KOH conc, `GD-101` H2 LEL, `AT-101` H2-in-O2) powered from the `24 VDC` loop bus (`F_24`) into `TB-AI` across the `250 Ω` shunt resistors.
- Connect the enclosure H2 detector's fail-safe alarm relay (NC/healthy-closed) to `TB-SAFE` (`h2ok_a`–`h2ok_b`), and the Ex-certified `85 °C` over-temp switch on the stack to `TB-SAFE` (`ot_a`–`ot_b`).
- Verify `0–10 V` polarity and shield grounding at the panel end only before powering the rectifier or opening manual isolation valves.
