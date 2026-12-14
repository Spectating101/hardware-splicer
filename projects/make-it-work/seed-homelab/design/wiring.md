# Seed Home Lab Wiring Notes

## 1. Mains & Always-On Control Rail
- 220 VAC enters through `BREAKER_2P_16A` (`l`, `n`) with protective earth (`pe`) bonded to the salvaged steel UPS hull (`< 0.1 ohm`).
- `PSU_12V_5A` powers the ATmega2560 control rail (`p12c` / `v0`) continuously while the main breaker is closed, isolated from downstream short circuits on Bays 1-3.

## 2. Hardwired Latching Safety Chain
- Series chain: `p12c` -> `ESTOP_NC_10A` (front mushroom) -> `TSW_NC_70C` (top exhaust plenum bimetal cutoff) -> parallel `[PB_NO_10A Reset | RLY_12VDC_10A seal-in]`.
- `safe_ok` feeds both the self-hold relay coil and the 3-pole `CONTACTOR_12VDC_50A` coil, plus digital input pin `28` (through resistor divider / optocoupler to 5 V logic).
- Releasing the E-stop or cooling down below 60 degC does **not** re-close the contactor until `PB_NO_10A` Reset is pressed.

## 3. Power Bays & Machine #2 Expansion Dock
- **Bay 1 (`b1p` / `b1n`, 12 V):** Salvaged server PSU through `CONTACTOR_12VDC_50A` pole 1 -> `RLY_12VDC_10A` (`q1`, pin `22`) -> `PTC_HOLD_3A` -> OptiPlex/Mini-PC host & cooling plenum.
- **Bay 2 (`b2p` / `b2n`, 12 V DUT):** Salvaged server PSU through pole 2 -> `RLY_12VDC_10A` (`q2`, pin `23`) -> fast `FUSE_3A` blade fuse -> workbench banana/XT60 test bay.
- **Bay 3 (`b3p` / `b3n`, 24 V Dock):** Salvaged 3D-printer 24 V PSU through pole 3 -> `RLY_12VDC_10A` (`q3`, pin `24`) -> `FUSE_3A` -> standardized Machine #2 connector (24 V + GND + hardware E-stop loop + USB/UART bus for a future arm or fabricator).
