# Design Notes: Solar MPPT Single-Cell Li-Ion Charger (CN3791)

## 1. Chosen Charge Current & Sense Resistor (`R1` / `R_CS`)

- **Chosen constant-current charge rate:** $I_{\text{CH}} = 2.0\text{ A}$ (for a single 4.2 V Li-ion cell; well suited to 2–4 Ah 18650/LiPo cells at 0.5C–1C, keeps IPC-2221 10 °C-rise power traces at 0.80 mm so they clear 1.00 mm-pitch SSOP-10 pads, and operates within the CN3791's 4 A maximum capability).
- **Sense resistor formula (CN3791 datasheet):**
  $$I_{\text{CH}} = \frac{120\text{ mV}}{R_{\text{CS}}} \implies R_{\text{CS}} = \frac{0.120\text{ V}}{2.0\text{ A}} = 0.060\ \Omega\ (60\text{ m}\Omega)$$
- **Selected part:** `R1` = **0.06 Ω, 1%, 1 W, 1206** (`WSLP1206R0600FEA`).
- **Power dissipation:**
  $$P_{R1} = I_{\text{CH}}^2 \cdot R_{\text{CS}} = (2.0\text{ A})^2 \times 0.060\ \Omega = 0.24\text{ W}$$
  This is 24% of the 1 W package rating (4.2× margin). Kelvin sense traces connect `CSP` (`U1.8`) and `BAT` (`U1.7`) directly across `R1`.

## 2. MPPT Voltage Divider & Panel Selection (6 V, 9 V, 12 V, 18 V)

CN3791 regulates `MPPT` (`U1.6`) to $V_{\text{REF}} = 1.205\text{ V}$ using:
$$V_{\text{MPPT}} = 1.205\text{ V} \times \left(1 + \frac{R_{\text{top}}}{R_{\text{bottom}}}\right)$$

To allow selecting 6 V, 9 V, 12 V, or 18 V panels without SMD resistor rework, the divider uses a fixed top resistor **`R3` = 120 kΩ (1%)**, a permanently connected base bottom resistor **`R4` = 30 kΩ (1%)** (which sets **6 V** when all jumpers are open), and three normally-open solder jumpers (**`JP1`**, **`JP2`**, **`JP3`**) that switch parallel bottom resistors **`R5`**, **`R6`**, **`R7`** to ground:

- **Fail-safe pin voltage check:** Because `R4` (30 kΩ) is always connected to `GND`, leaving all jumpers open never floats `MPPT` to `VIN`. Even at $V_{\text{IN,max}} = 28\text{ V}$ in the 6 V setting,
  $$V_{\text{MPPT,max}} = 28\text{ V} \times \frac{30\text{ k}\Omega}{120\text{ k}\Omega + 30\text{ k}\Omega} = 5.60\text{ V} < 6.5\text{ V (Abs Max)}$$
  Any bridged jumper lowers $R_{\text{bottom}}$ further and lowers $V_{\text{MPPT,max}}$.
- **MPPT bias current error:** $I_{\text{MPPT}} = \pm 100\text{ nA max}$ across $R_{\text{top}} \parallel R_{\text{bottom}} \le 24\text{ k}\Omega$ introduces $\le 2.4\text{ mV}$ ($\le 0.2\%$).

| Panel Nominal | Jumper State | $R_{\text{bottom,eff}}$ Arithmetic | Calculated $V_{\text{MPPT}}$ |
|---|---|---|---|
| **6 V** (default) | All open | $R_4 = 30.0\text{ k}\Omega$ | $1.205 \times \left(1 + \frac{120}{30.0}\right) = \mathbf{6.025\text{ V}}$ (+0.42%) |
| **9 V** | Bridge `JP1` | $R_4 \parallel R_5 = \frac{30 \times 48.7}{30 + 48.7} = 18.564\text{ k}\Omega$ | $1.205 \times \left(1 + \frac{120}{18.564}\right) = \mathbf{8.994\text{ V}}$ (-0.07%) |
| **12 V** | Bridge `JP2` | $R_4 \parallel R_6 = \frac{30 \times 24.3}{30 + 24.3} = 13.425\text{ k}\Omega$ | $1.205 \times \left(1 + \frac{120}{13.425}\right) = \mathbf{11.976\text{ V}}$ (-0.20%) |
| **18 V** | Bridge `JP3` | $R_4 \parallel R_7 = \frac{30 \times 12.1}{30 + 12.1} = 8.622\text{ k}\Omega$ | $1.205 \times \left(1 + \frac{120}{8.622}\right) = \mathbf{17.975\text{ V}}$ (-0.14%) |

## 3. Inductor (`L1`) Sizing & Arithmetic

Using the CN3791 buck ripple equation ($f_{\text{SW}} = 300\text{ kHz}$, worst-case maximum ripple at $V_{\text{IN,max}} = 28\text{ V}$ and $V_{\text{BAT}} = 4.2\text{ V}$):
$$\Delta I_L = \frac{V_{\text{BAT}} \cdot \left(1 - \frac{V_{\text{BAT}}}{V_{\text{IN}}}\right)}{f_{\text{SW}} \cdot L}$$

Targeting the datasheet's $\Delta I_L = 0.3 \times I_{\text{CH}} = 0.3 \times 2.0\text{ A} = 0.60\text{ A}$:
$$L = \frac{4.2\text{ V} \times \left(1 - \frac{4.2}{28}\right)}{300\text{ kHz} \times 0.60\text{ A}} = \frac{3.57\text{ V}}{1.80 \times 10^5\text{ A/s}} = 19.83\ \mu\text{H} \implies \mathbf{22\ \mu\text{H}}\text{ (standard value)}$$

With $L = 22\ \mu\text{H}$ at 28 V input:
- Actual ripple current: $\Delta I_L = \frac{3.57}{300\text{ kHz} \times 22\ \mu\text{H}} = 0.541\text{ A}$ ($27.0\%$ of $I_{\text{CH}}$).
- Peak inductor current: $I_{L,\text{pk}} = 2.0 + \frac{0.541}{2} = 2.27\text{ A}$.
- RMS inductor current: $I_{L,\text{rms}} = \sqrt{2.0^2 + \frac{0.541^2}{12}} = 2.01\text{ A}$.
- **Selected part:** `L1` = **22 µH**, `SRP6060FA-220M` ($I_{\text{sat}} = 4.0\text{ A}$, $I_{\text{rms}} = 3.2\text{ A}$, $\text{DCR}_{\max} = 92.4\text{ m}\Omega$), giving $1.76\times$ peak saturation margin and $1.59\times$ RMS current margin at 2.0 A.

## 4. Power Path Component Ratings (28 V Input, 2.0 A Output)

| Ref | Function | Selected Part | Required Minimum Rating | Actual Part Rating |
|---|---|---|---|---|
| `Q1` | High-side P-MOSFET buck switch | `DMP4015SSS-13` (SO-8) | $V_{\text{DS}} \ge 35\text{ V}$ (28 V + transient), logic-level $V_{\text{GS}}$ (CN3791 $V_{\text{DRV}}$ clamp is $6.3\text{ V}$ typ / $8\text{ V}$ max), $I_D \ge 3\text{ A}$ | $V_{\text{DS}} = -40\text{ V}$, $V_{\text{GS}} = \pm 20\text{ V}$, $R_{\text{DS(on)}} = 15\text{ m}\Omega$ @ $-4.5\text{ V}$, $I_D = -10\text{ A}$ |
| `D1` | Reverse-current blocking Schottky | `SS36` (SMA) | $V_{\text{RRM}} \ge 35\text{ V}$ (blocks night-time battery discharge back through `Q1` body diode to `VCC`/panel), $I_F \ge 2.0\text{ A}$ | $V_{\text{RRM}} = 60\text{ V}$, $I_{F(\text{AV})} = 3.0\text{ A}$ |
| `D2` | Buck catch / freewheeling Schottky | `SS36` (SMA) | $V_{\text{RRM}} \ge 35\text{ V}$ (sees $V_{\text{IN,max}} = 28\text{ V}$), $I_F \ge 2.0\text{ A}$ | $V_{\text{RRM}} = 60\text{ V}$, $I_{F(\text{AV})} = 3.0\text{ A}$ |
| `L1` | Buck inductor | `SRP6060FA-220M` | $22\ \mu\text{H}$, $I_{\text{sat}} > 2.27\text{ A}$, $I_{\text{rms}} > 2.01\text{ A}$ | $22\ \mu\text{H}$, $I_{\text{sat}} = 4.0\text{ A}$, $I_{\text{rms}} = 3.2\text{ A}$ |
| `R1` | Current sense resistor | `WSLP1206R0600FEA` | $0.060\ \Omega$, $P \ge 0.24\text{ W}$ | $0.060\ \Omega$, 1%, $1.0\text{ W}$ |
| `C1` | Input bulk electrolytic | `EEU-FR1H470` (47 µF) | $\ge 35\text{ V}$ (for 28 V max input) | **50 V**, 47 µF (Ø6.3 mm) |
| `C2` | Input ceramic capacitor | `CL31A106KBHNNNE` (10 µF) | $\ge 35\text{ V}$ (1–10 µF datasheet spec, DC-bias derating) | **50 V**, 10 µF (1206) |
| `C3` | Input HF bypass ceramic | `CL10B104KB8NNNC` (100 nF) | $\ge 35\text{ V}$ (47 nF–1 µF datasheet spec) | **50 V**, 100 nF (0603) |
| `C4` | Output bulk polymer capacitor | `T520B226M016ATE070` (22 µF) | $\ge 10\text{ V}$ (for 4.2 V cell + OVP), $\ge 10\ \mu\text{F}$ | **16 V**, 22 µF (EIA 3528-21) |
| `C5` | Output ceramic | `CL21A106KAYNNNE` (10 µF) | $\ge 10\text{ V}$ (1–10 µF datasheet spec) | **25 V**, 10 µF (0805) |
| `C6` | Output HF bypass at `BAT` | `CL10B104KB8NNNC` (100 nF) | $\ge 10\text{ V}$ | **50 V**, 100 nF (0603) |

## 5. Gate Drive, Compensation, Reverse Current, Overvoltage & Status

- **Gate drive regulator (`VG`, `U1.1`):** `C7` = **100 nF, 50 V** ceramic connected between `VG` (`U1.1`) and `VCC`/`VIN` (`U1.9`), as required by the datasheet.
- **Loop compensation (`COM`, `U1.5`):** `R2` = **120 Ω** in series with `C8` = **220 nF, 25 V** to `GND`, matching Figure 1 of the datasheet.
- **Reverse current at night:** Per the CN3791 datasheet (Page 9, *Diode Selection* and *Battery Current In Sleep Mode*), omitting `D1` allows ~21 µA from the battery to leak back through the inductor and `Q1`'s body diode to `VCC` (plus ~9 µA into `BAT`/`CSP`), and into a dark solar panel if connected. Fitting `D1` (`SS36`) in series between `Q1` drain and the `SW` node blocks reverse current from the battery into `VCC` and the solar panel at night, leaving only sub-milliamp/microamp diode reverse leakage and the IC's ~9 µA `BAT`/`CSP` sleep draw.
- **Overvoltage protection:**
  1. **Battery OVP (internal to CN3791):** Trips at $1.07 \times V_{\text{REG}} \approx 4.49\text{ V}$ (turns off `Q1` until $V_{\text{BAT}}$ drops below $1.02 \times V_{\text{REG}} \approx 4.28\text{ V}$).
  2. **Input & battery transient OVP (TVS):** `D3` (`SMAJ28CA`, 28 V standoff bidirectional TVS) clamps ESD and inductive transients on `VIN` without leaking up to 28 V DC; `D4` (`SMAJ5.0CA`, 5.0 V standoff bidirectional TVS) clamps load-dump/ESD transients on `VBAT` without conducting during normal 4.2 V operation or brief reverse connection.
- **Status indicators (`CHRG`, `DONE`):**
  - `D5` (red LED) + `R8` (**4.7 kΩ, 1206, 0.25 W**) on open-drain `~{CHRG}` (`U1.3`) indicates active charging (pulses if no battery is attached).
  - `D6` (green LED) + `R9` (**4.7 kΩ, 1206, 0.25 W**) on open-drain `~{DONE}` (`U1.4`) indicates charge termination.
  - At 28 V input, LED sink current is $(28 - 2.3)/4.7\text{ k}\Omega = 5.47\text{ mA}$ (within CN3791's 7 mA minimum sink rating) and resistor power is $0.141\text{ W} < 0.25\text{ W}$ (1206 rating). Both `CHRG` and `DONE` are also brought out to the 2.54 mm breadboard header `J4` (note: because the LEDs pull up to `VIN`, external logic monitoring `J4.3`/`J4.4` should account for `VIN`-level open-drain pull-up).
- **Connectors & Mechanical:**
  - `J1` (2-way push-in spring-clamp terminal with push-button, WAGO `804-102`, MPN `804-102`, 5.00 mm pitch, rated 24 A / 320 V) for solar panel `+/-`.
  - `J2` (2-way push-in spring-clamp terminal with push-button, WAGO `804-102`, MPN `804-102`, 5.00 mm pitch, rated 24 A / 320 V) in parallel with `J3` (2-pin JST-PH `B2B-PH-K-S`, rated 2.0 A) for the 1S Li-ion battery.
  - `J4` (1x5, 2.54 mm vertical header pads, supplied unsoldered) exposing `VIN`, `GND`, `CHRG`, `DONE`, and `VBAT` along one row for breadboard use.
  - Board outline: **54 mm × 38 mm**, 2 layers with top/bottom `GND` pours and via stitching.
