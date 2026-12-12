# Design Notes: CatWAN USB-Stick LoRa Sniffer and Transceiver

## 1. Microcontroller & Radio Selection

- **MCU (`U1`):** Microchip `ATSAMD21E18A-AU` (`MCU_Microchip_SAMD:ATSAMD21E18A-A`, `TQFP-32_7x7mm_P0.8mm`), 48 MHz ARM Cortex-M0+, 256 KB Flash, 32 KB SRAM, native Full-Speed USB 2.0, compatible with Arduino SAMD and CircuitPython. The 32-pin E-variant provides all required pins from the brief's pin table (`PA04`, `PA14`, `PA15`, `PA17`, `PA18`, `PA19`, `PA22`, `PA23`, `PA27`), native USB (`PA24`/`PA25`), SWD (`PA30`/`PA31`), `XOSC32K` (`PA00`/`PA01`), and `PA06` for `RFM_RESET` in a compact 0.8 mm-pitch package suited to a 2-layer USB stick.
- **Radio (`U2`):** HopeRF `RFM95W-868S2` (868 MHz ISM band; footprint- and pin-compatible with `RFM95W-915S2` for 915 MHz builds), in `RF_Module:HOPERF_RFM9XW_SMD`, connected to a 50 Ω Hirose U.FL coaxial receptacle (`J2`, `U.FL-R-SMT-1(10)`) for an external antenna pigtail / whip antenna.
- **RFM95 Reset:** `U2.6` (`RESET`, active-low) is wired to `U1.7` (`PA06`) with a 10 kΩ pull-up resistor (`R2`) to `3V3` so the radio never floats into reset while the MCU GPIO is high-impedance during power-up or bootloader entry, while allowing firmware-driven resets.

## 2. 3.3 V Regulator (`U3`), Current Budget & Dropout

- **Selected LDO:** `AP2112K-3.3TRG1` (`SOT-23-5`), 3.3 V fixed output, **600 mA** continuous output rating, thermal shutdown and over-current protection. `EN` (`U3.3`) is tied to `VBUS` so the rail enables automatically on USB insertion.
- **Current budget (3.3 V rail):**
  - `RFM95W` TX (+20 dBm peak): ~120 mA typical (130 mA max)
  - `ATSAMD21E18A` active @ 48 MHz + USB: ~10–15 mA
  - Power LED (`D1`): 2.55 mA
  - RX LED (`D2`, when lit): 1.99 mA
  - **Total TX draw:** ~135–140 mA typical (~150 mA worst-case), matching the brief's 140 mA typical TX figure and well below the 600 mA regulator rating (4× margin).
  - **Idle / RX draw:** MCU (~10 mA) + RFM95 RX/idle (~1.5–10 mA) + Power LED (2.55 mA) ≈ 14–22 mA (~20 mA typical).
- **Dropout & thermal check from USB 5 V:**
  - `AP2112K-3.3` dropout is **250 mV typical** (400 mV max) at 600 mA, and **< 100 mV** at 150 mA.
  - Even at minimum USB bus voltage ($V_{\text{BUS,min}} = 4.40\text{ V}$ after cable/hub drop), headroom is $4.40\text{ V} - 3.30\text{ V} = 1.10\text{ V} \gg 0.10\text{ V}$ dropout.
  - Power dissipation at 140 mA TX from 5.0 V USB: $P_D = (5.0\text{ V} - 3.3\text{ V}) \times 0.140\text{ A} = \mathbf{0.238\text{ W}}$ (0.293 W at 5.25 V / 150 mA). On a 2-layer PCB with ground pour ($\theta_{JA} \approx 160\ ^\circ\text{C/W}$), $\Delta T \approx 38\ ^\circ\text{C}$.
  - `VBUS` and `3V3` nets carry `net_currents_a = 0.25 A` in the PCB rules.

## 3. LEDs & Series Resistor Arithmetic

- **Power LED (`D1`, green 0603, `KT-0603G`, $V_F \approx 2.1\text{ V}$):**
  - Connected `3V3 -> R3 (470 Ω) -> D1 (A->K) -> GND`.
  - $$I_{\text{PWR}} = \frac{3.3\text{ V} - 2.1\text{ V}}{470\ \Omega} = \frac{1.2\text{ V}}{470\ \Omega} = \mathbf{2.55\text{ mA}}, \quad P_{R3} = (2.55\text{ mA})^2 \times 470\ \Omega = 3.1\text{ mW}$$
- **Programmable RX LED (`D2`, red 0603, `KT-0603R`, $V_F \approx 1.95\text{ V}$):**
  - Connected `PA14 (U1.15) -> R4 (680 Ω) -> D2 (A->K) -> GND` (active-high).
  - $$I_{\text{RX}} = \frac{3.3\text{ V} - 1.95\text{ V}}{680\ \Omega} = \frac{1.35\text{ V}}{680\ \Omega} = \mathbf{1.99\text{ mA}}, \quad P_{R4} = (1.99\text{ mA})^2 \times 680\ \Omega = 2.7\text{ mW}$$
  - Keeping $I_{\text{RX}} \le 2.0\text{ mA}$ stays within the SAMD21's default `DRVSTR=0` pin source rating (2 mA min) without requiring `DRVSTR=1` (7 mA), while remaining clearly visible on a high-efficiency 0603 LED.

## 4. USB Data Lines & Clock Decision

- **USB Plug & ESD Protection:** `J1` (horizontal USB Type-A plug, CNC Tech `1001-011-01101`) connects directly to a PC, Raspberry Pi, or BeagleBone port, with shield (`J1.5`) tied to `GND`. `U4` (`USBLC6-2SC6`) provides IEC 61000-4-2 ESD clamping on `VBUS` (`U4.5`), `USB_DM` (`J1.2` -> `U4.1`/`U4.6` `I/O1` -> `PA24` / `U1.23`), and `USB_DP` (`J1.3` -> `U4.3`/`U4.4` `I/O2` -> `PA25` / `U1.24`). The SAMD21 Full-Speed USB PHY integrates internal series termination and the 1.5 kΩ `D+` pull-up, so no external pull-up or series resistors are required.
- **Clock Decision (32.768 kHz Crystal vs. Crystalless):**
  - The SAMD21 can run USB crystalless using DFLL48M USB Start-of-Frame (SOF) clock recovery (locking 48 MHz to the host's 1 kHz SOF frames within ±0.25%).
  - However, this board fits a **32.768 kHz watch crystal (`Y1`, `FC-135`, $C_L = 12.5\text{ pF}$) on `PA00`/`PA01` with two 18 pF load capacitors (`C1`, `C2`)** ($C_{\text{eff}} = \frac{18 \times 18}{18 + 18} + 3.5\text{ pF}_{\text{stray}} = 12.5\text{ pF}$). Fitting `Y1` ensures compatibility with standard `XOSC32K`-expecting Arduino SAMD / UF2 bootloaders without custom `-DCRYSTALLESS` builds, and provides accurate RTC timing for LoRaWAN Class B beacon windows even during USB suspend, while still allowing SOF recovery in firmware if desired.

## 5. Supply Decoupling, `VDDCORE`, Reset & Programming

| Rail / Pin | Capacitors | Purpose |
|---|---|---|
| `VBUS` (`U3.1` LDO IN) | `C3` (4.7 µF) + `C4` (100 nF) | Input bulk & HF bypass (total VBUS capacitance ~4.9 µF < 10 µF USB inrush limit) |
| `VBUS` (`U4.5` ESD) | `C13` (100 nF) | Local ESD clamp rail bypass |
| `3V3` (`U3.5` LDO OUT) | `C5` (4.7 µF) + `C6` (100 nF) | LDO output stability & HF bypass |
| `3V3` (`U1.30` `VDDIN`) | `C12` (100 nF) | Digital I/O & core regulator supply decoupling |
| `3V3` (`U1.9` `VDDANA`) | `C7` (100 nF) | Analog / PLL supply decoupling |
| `VDDCORE` (`U1.29`) | `C8` (1 µF) | Required stabilization cap for internal 1.2 V core LDO (to `GND` only) |
| `3V3` (`U2.13` `RFM95 3.3V`) | `C9` (100 nF) + `C10` (10 µF) | HF bypass + local TX burst reservoir |
| `MCU_RESET` (`U1.26`) | `R1` (10 kΩ to `3V3`) + `C11` (100 nF to `GND`) + `SW1` (`B3U-1000P`) | POR pull-up, noise filter, and tactile reset / double-tap UF2 bootloader button |
| Programming (`J3`) | 5-pin 1.27 mm SWD pads (`3V3`, `SWDIO`, `SWCLK`, `GND`, `RESET`) | Initial bootloader flashing; subsequent reprogramming over native USB |

## 6. Mechanical & Pin Mapping As Built

- **Board Outline:** **85 mm × 25 mm** (`board.outline_mm = [100, 100, 185, 125]`), 2 copper layers with stitched `GND` pours on `F.Cu` and `B.Cu`, USB plug `J1` at `x = 100` and U.FL antenna connector `J2` at `x = 192`.
- **Pin Table As Built (`U1` = `ATSAMD21E18A-A`, `U2` = `RFM95W-868S2`, `D2` = RX LED):**

| SAMD21 Signal | SAMD21 Pin | Net | Destination | Destination Pin |
|---|---|---|---|---|
| `PA04` | `U1.5` | `RFM_DIO0` | `U2` (`RFM95W` `DIO0`) | `U2.14` |
| `PA23` | `U1.22` | `RFM_DIO1` | `U2` (`RFM95W` `DIO1`) | `U2.15` |
| `PA27` | `U1.25` | `RFM_DIO2` | `U2` (`RFM95W` `DIO2`) | `U2.16` |
| `PA15` | `U1.16` | `RFM_DIO5` | `U2` (`RFM95W` `DIO5`) | `U2.7` |
| `PA22` | `U1.21` | `RFM_MISO` | `U2` (`RFM95W` `MISO`) | `U2.2` |
| `PA18` | `U1.19` | `RFM_MOSI` | `U2` (`RFM95W` `MOSI`) | `U2.3` |
| `PA19` | `U1.20` | `RFM_SCK` | `U2` (`RFM95W` `SCK`) | `U2.4` |
| `PA17` | `U1.18` | `RFM_SS` | `U2` (`RFM95W` `NSS`) | `U2.5` |
| `PA14` | `U1.15` | `RX_LED` | `R4` (680 Ω) -> `D2` (RX LED) | `R4.1` -> `D2.2` |
