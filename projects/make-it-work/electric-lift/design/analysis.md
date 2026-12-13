# Engineering Analysis & Calculations

This document presents the complete mechanical, structural, electrical, and cost verification for the 2,000 kg electric lifting mechanism defined in [machine.json](file:///home/phyrexian/.cache/tmp/hs_loop_ws_6nc2zg_y/design/machine.json) and [lift.cir](file:///home/phyrexian/.cache/tmp/hs_loop_ws_6nc2zg_y/design/electrical/lift.cir).

---

## 1. Design Loads & Overturning Moment

- **DUT Payload:** $m_{\text{DUT}} = 2{,}000\text{ kg}$ at horizontal offset $e = 1{,}000\text{ mm} = 1.00\text{ m}$ from mast centerline.
- **Carriage Weldment Mass:** $m_{\text{car}} = 300.0\text{ kg}$ (itemized in [frame.md](file:///home/phyrexian/.cache/tmp/hs_loop_ws_6nc2zg_y/design/frame.md)).
- **Total Lifted Mass:** $m_{\text{total}} = 2{,}000 + 300 = 2{,}300\text{ kg}$.
- **Static Vertical Load:**
  $$W_{\text{static}} = 2{,}300 \times 9.81 = 22{,}563\text{ N} \quad (22.56\text{ kN})$$
- **Design Vertical Load (1.2 dynamic/impact factor):**
  $$F_{\text{design}} = 1.2 \times 22{,}563 = 27{,}075.6\text{ N} \quad (27.08\text{ kN})$$
- **Design Overturning Moment (conservative: full lifted load at 1.00 m offset):**
  $$M_{\text{design}} = 27{,}075.6 \times 1.00 = 27{,}075.6\text{ N}\cdot\text{m} \quad (27.08\text{ kN}\cdot\text{m})$$

---

## 2. Ball Screw Drive Sizing (`HIWIN R63-10T6-FSI`)

- **Source:** HIWIN Ballscrew Technical Catalog (`R63-10T6-FSI`, rolled shaft, 6-circuit single flanged nut).
- **Parameters:** $d_0 = 63\text{ mm}$, $d_r = 57.91\text{ mm}$, $p = 10\text{ mm}$, $C_a = 68{,}870\text{ N}$, $C_{0a} = 237{,}860\text{ N}$, $\eta_{\text{screw}} = 0.90$, unsupported length $L = 2{,}500\text{ mm}$, mounting `fixed-pinned` (top `BK50` angular-contact thrust pair, bottom `BF50` radial support), `load_case = "tension"`.

### 2.1 Axial Tension & Buckling
- The screw hangs from the top `BK50` thrust bearing, so the loaded upper span operates strictly in **tension** (`load_case = "tension"`), eliminating compressive buckling.
- Root cross-sectional area: $A_r = \frac{\pi (57.91)^2}{4} = 2{,}634.1\text{ mm}^2$.
- Peak tensile stress:
  $$\sigma_t = \frac{27{,}075.6}{2{,}634.1} = 10.28\text{ MPa} \ll 600\text{ MPa} \quad (\text{SF} = 58.4)$$
- *Conservative compressive buckling reference* ($K = 0.7$ for fixed-pinned, $E = 206{,}000\text{ MPa}$, $I = \frac{\pi d_r^4}{64} = 552{,}053\text{ mm}^4$):
  $$P_{\text{cr}} = \frac{\pi^2 E I}{(K L)^2} = \frac{9.8696 \times 206{,}000 \times 552{,}053}{(0.7 \times 2{,}500)^2} = 366{,}466\text{ N} = 366.5\text{ kN} \quad (\text{SF} = 13.5)$$

### 2.2 Critical Whirling Speed
- Operating screw speed at $v = 20\text{ mm/s}$:
  $$n_{\text{op}} = \frac{20 \times 60}{10} = 120\text{ rpm}$$
- HIWIN permissible critical speed (`fixed-pinned`, $\lambda = 15.1$, includes $0.8$ safety factor):
  $$n_{\text{allow}} = 15.1 \times 10^7 \frac{d_r}{L^2} = 15.1 \times 10^7 \times \frac{57.91}{2{,}500^2} = 1{,}399\text{ rpm}$$
  *(Theoretical Euler first critical speed: $n_{\text{cr}} = 1{,}747\text{ rpm}$.)*
- Ratio: $n_{\text{op}} / n_{\text{allow}} = 120 / 1{,}399 = 8.6\%$ (**11.7× margin** against whirling).

### 2.3 Ball Nut Static Safety & Fatigue Life ($L_{10}$)
- **Static Safety Factor ($f_s$):**
  $$f_{s,\text{static}} = \frac{C_{0a}}{W_{\text{static}}} = \frac{237{,}860}{22{,}563} = 10.54 \ge 2.5 \quad (\text{at } 1.2\times \text{ design load: } 8.79 \ge 2.5)$$
- **Fatigue Life ($L_{10}$)** with load factor $f_w = 1.2$ ($F_{\text{eq}} = 27{,}075.6\text{ N}$):
  $$L_{10} = \left(\frac{C_a}{f_w W_{\text{static}}}\right)^3 \times 10^6 = \left(\frac{68{,}870}{27{,}075.6}\right)^3 \times 10^6 = 16.46 \times 10^6\text{ rev} \quad (164.6\text{ km})$$
- **Service Duty:** $8\text{ cycles/day}$ (each cycle = $2{,}000\text{ mm}$ UP + $2{,}000\text{ mm}$ DOWN = $400\text{ rev}$), $365\text{ days/yr}$:
  $$N_{\text{annual}} = 8 \times 400 \times 365 = 1{,}168{,}000\text{ rev/yr} \implies \text{Life} = \frac{16.46 \times 10^6}{1{,}168{,}000} = 14.09\text{ years} > 10\text{ years}$$

---

## 3. Gear Motor & Fail-Safe Brake (`SEW R57 DRN90L4/BE2`)

- **Source:** SEW-Eurodrive DRN / R-series & BE-brake Technical Catalogs.
- **Ratings:** $P = 1{,}500\text{ W}$, $n_{\text{motor}} = 1{,}750\text{ rpm}$ (4-pole 60 Hz, 220 V 3-phase), $T_{\text{motor}} = 8.185\text{ N}\cdot\text{m}$, gearbox ratio $i = 14.5$, gearbox efficiency $\eta_g = 0.95$, spring-applied 24 VDC brake `BE2` $T_{\text{brake}} = 20.0\text{ N}\cdot\text{m}$, stopping time $t_b = 0.05\text{ s}$.

### 3.1 Torque, Speed & Power Verification
- **Available Screw Speed:** $n_{\text{avail}} = 1{,}750 / 14.5 = 120.69\text{ rpm} \implies v_{\max} = 20.11\text{ mm/s} \ge 20\text{ mm/s}$.
- **Guide Seal/Rolling Drag:** Linear guide friction ($\mu = 0.005$ on upper + lower normal force $2 \times 33{,}845\text{ N} = 67{,}690\text{ N}$): $F_{\text{drag}} = 338\text{ N}$. Total lifting force $F_{\text{lift}} = 27{,}076 + 338 = 27{,}414\text{ N}$.
- **Required Screw Torque:**
  $$T_{\text{screw,req}} = \frac{F_{\text{lift}} \cdot p}{2\pi \eta_{\text{screw}}} = \frac{27{,}414 \times 0.010}{2\pi \times 0.90} = 48.48\text{ N}\cdot\text{m}$$
- **Required Motor Torque & Power:**
  $$T_{\text{motor,req}} = \frac{48.48}{14.5 \times 0.95} = 3.52\text{ N}\cdot\text{m} \le 8.185\text{ N}\cdot\text{m} \quad (\text{SF} = 2.33)$$
  $$P_{\text{motor,req}} = \frac{48.48 \times (120 \times 2\pi / 60)}{0.95} = 641.3\text{ W} \le 1{,}500\text{ W} \quad (\text{SF} = 2.34)$$

### 3.2 Back-Driving & Brake Safety Check
- **Back-Driving Torque at Screw:**
  - Conservatively neglecting reverse screw losses ($\eta_{\text{rev}} = 1.0$): $T_{\text{back,screw}} = \frac{22{,}563 \times 0.010}{2\pi} = 35.91\text{ N}\cdot\text{m}$ (with $\eta_{\text{rev}} = 0.90$: $32.32\text{ N}\cdot\text{m}$).
- **Back-Driving Torque at Motor Shaft** (conservatively neglecting gearbox reverse loss):
  $$T_{\text{back,motor}} = \frac{35.91}{14.5} = 2.48\text{ N}\cdot\text{m}$$
- **Static Brake Safety Factor:**
  $$\text{SF}_{\text{brake}} = \frac{T_{\text{brake}}}{T_{\text{back,motor}}} = \frac{20.0}{2.48} = 8.07 \ge 2.0$$
- **Dynamic Stopping Torque ($t_b = 0.05\text{ s}$):** Reflected load inertia is $2.7 \times 10^{-5}\text{ kg}\cdot\text{m}^2$; rotor + coupling inertia $J_{\text{eq}} \approx 0.0030\text{ kg}\cdot\text{m}^2$; $\alpha = \frac{183.3\text{ rad/s}}{0.05\text{ s}} = 3{,}665\text{ rad/s}^2 \implies T_{\text{dyn}} = 11.0\text{ N}\cdot\text{m}$. Total lowering arrest torque $11.0 + 2.48 = 13.48\text{ N}\cdot\text{m} < 20.0\text{ N}\cdot\text{m}$ (stopping distance $= \frac{1}{2}(20)(0.05) = 0.5\text{ mm}$).

---

## 4. Unloaded Safety Nut (`SN-CU63-10-110`)

- **Material:** CuSn12 (JIS CAC403 / SAE 660) cast phosphor bronze ($\sigma_y \approx 140\text{ MPa}$, $\tau_y \approx 130\text{ MPa}$).
- **Geometry:** $110\text{ mm}$ length ($11$ engaged turns at $10\text{ mm}$ pitch), pitch diameter $d_p \approx 60.5\text{ mm}$, radial engagement $h_e = 2.2\text{ mm}$, mounted with $1.5\text{ mm}$ axial unloaded gap beneath the primary ball nut.
- **Projected Thread Bearing Area:** $A_b = 11 \times \pi \times 60.5 \times 2.2 = 4{,}600\text{ mm}^2$.
- **Emergency Catch Bearing Pressure:**
  $$p_{\text{static}} = \frac{22{,}563}{4{,}600} = 4.91\text{ MPa}, \qquad p_{\text{1.2x}} = \frac{27{,}076}{4{,}600} = 5.89\text{ MPa} < 7.0\text{ MPa}$$

---

## 5. Mast Column Analysis (`SM490 H300×300×10×15`)

- **Section:** $h = 300\text{ mm}$, $b = 300\text{ mm}$, $t_w = 10\text{ mm}$, $t_f = 15\text{ mm}$ (CNS G 3106 / Tung Ho Steel).
- **Yield Strength:** $\sigma_y = 315\text{ MPa}$ ($16\text{ mm}$ nominal/standard SM490); allowable stress $\sigma_{\text{allow}} = 0.6 \times 315 = 189.0\text{ MPa}$.
- **Computed Section Properties (exact rectangle subtraction, neglecting fillets):**
  $$A = 2(300)(15) + (270)(10) = 11{,}700\text{ mm}^2$$
  $$I_x = \frac{300(300)^3 - 290(270)^3}{12} = 199{,}327{,}500\text{ mm}^4 \quad (19{,}933\text{ cm}^4)$$
  $$W_x = \frac{I_x}{150} = 1{,}328{,}850\text{ mm}^3 \quad (1{,}328.9\text{ cm}^3)$$
- **Combined Bending + Axial Stress** (including $\sim 3{,}100\text{ N}$ mast self-weight):
  $$\sigma_{\max} = \frac{M_{\text{design}}}{W_x} + \frac{F_{\text{design}} + W_{\text{mast}}}{A} = \frac{27{,}075{,}600}{1{,}328{,}850} + \frac{30{,}176}{11{,}700} = 20.38 + 2.58 = 22.96\text{ MPa}$$
  Utilization: $22.96 / 189.0 = 12.1\%$ ($\text{SF} = 13.7$ on yield).
- **Load-Center Tip-Down Deflection at Full Height** ($h_{\text{load}} = 3{,}030\text{ mm}$, $E = 205{,}000\text{ MPa}$):
  $$\theta = \frac{M_{\text{design}} \cdot h_{\text{load}}}{E \cdot I_x} = \frac{27{,}075{,}600 \times 3{,}030}{205{,}000 \times 199{,}327{,}500} = 0.002008\text{ rad} \quad (0.115^\circ)$$
  $$\delta_{\text{tip}} = \theta \cdot e = 0.002008 \times 1{,}000 = 2.01\text{ mm} \le 10.0\text{ mm} \quad (5.0\times \text{ margin})$$

---

## 6. Linear Carriage Guides (`HIWIN HGH45CA`)

- **Source:** HIWIN HG Series Linear Guideway Catalog (`HGH45CA`: $C = 103{,}800\text{ N}$, $C_0 = 146{,}710\text{ N}$).
- **Configuration:** 2 parallel `HGR45R` rails, 2 blocks per level (`per_level = 2`), vertical level spacing $s = 800\text{ mm}$.
- **Moment Couple Force per Level:**
  $$F_{\text{level}} = \frac{M_{\text{design}}}{s} = \frac{27{,}075{,}600}{800} = 33{,}845\text{ N}$$
- **Force per Block:**
  $$F_{\text{block}} = \frac{33{,}845}{2} = 16{,}922\text{ N} \quad (16.92\text{ kN})$$
- **Rating Check:** $16{,}922 / 103{,}800 = 16.3\%$ of basic dynamic rating $C$ (requirement: $\le 50\%$; against $C_0$: $11.5\%$).

---

## 6A. Carriage Cantilever Arms & Root Welds (`2 × SM490 H200×100×5.5×8`)

- **Section:** $2$ parallel arms, $h = 200\text{ mm}$, $b = 100\text{ mm}$, $t_w = 5.5\text{ mm}$, $t_f = 8\text{ mm}$ (`SM490`, $\sigma_y = 325\text{ MPa}$ for $t \le 16\text{ mm}$, $\sigma_{\text{allow}} = 0.6 \times 325 = 195.0\text{ MPa}$).
- **Computed Section Properties per Arm (rectangle subtraction):**
  $$A = 2(100)(8) + (184)(5.5) = 2{,}612\text{ mm}^2$$
  $$I_x = \frac{100(200)^3 - 94.5(184)^3}{12} = 17{,}609{,}323\text{ mm}^4, \qquad W_x = \frac{I_x}{100} = 176{,}093\text{ mm}^3$$
- **Cantilever Span & Root Moment** (arm root at front face of `C-01`, $x_{\text{root}} = 150 + 20 + 70 + 25 = 265\text{ mm}$; DUT center at $x = 1{,}000\text{ mm} \implies L_{\text{arm}} = 735\text{ mm}$; conservatively carrying $100\%$ of $F_{\text{design}} = 27{,}075.6\text{ N}$ across 2 arms without crediting `C-03` gussets):
  $$F_{\text{arm}} = \frac{27{,}075.6}{2} = 13{,}537.8\text{ N}, \qquad M_{\text{arm}} = 13{,}537.8 \times 735 = 9{,}950{,}283\text{ N}\cdot\text{mm} \quad (9.95\text{ kN}\cdot\text{m})$$
- **Root Bending Stress:**
  $$\sigma_{\text{arm}} = \frac{M_{\text{arm}}}{W_x} = \frac{9{,}950{,}283}{176{,}093} = 56.51\text{ MPa} \le 195.0\text{ MPa} \quad (29.0\%\text{ of allowable})$$
- **Load-Center Deflection** ($E = 205{,}000\text{ MPa}$):
  $$\delta_{\text{arm}} = \frac{F_{\text{arm}} \cdot L_{\text{arm}}^3}{3 E I_x} = \frac{13{,}537.8 \times 735^3}{3 \times 205{,}000 \times 17{,}609{,}323} = 0.50\text{ mm} \le 5.0\text{ mm} \quad (10\times\text{ margin})$$
- **Root Fillet Welds** (`weld_leg_mm = 8`, `weld_sides = 2`, continuous double-sided fillet welds along each flange, ER70S-6 / E7018, allowable throat stress $147\text{ MPa}$):
  - Throat thickness $a = 0.7071 \times 8 = 5.657\text{ mm}$; flange couple force $F_f = \frac{9{,}950{,}283}{200 - 8} = 51{,}824\text{ N}$.
  - Effective weld length per flange (outer $100\text{ mm}$ + inner $100 - 5.5 = 94.5\text{ mm}$): $L_w = 194.5\text{ mm}$, throat area $A_w = 194.5 \times 5.657 = 1{,}100\text{ mm}^2$.
  - Combined throat stress (bending couple + direct vertical shear $\tau_v = 13{,}538 / (2 \times 1{,}100) = 6.2\text{ MPa}$, conservatively neglecting web welds):
    $$\tau_{\text{weld}} = \sqrt{\left(\frac{51{,}824}{1{,}100}\right)^2 + 6.2^2} = \sqrt{47.1^2 + 6.2^2} = 47.5\text{ MPa} \le 147\text{ MPa} \quad (32.3\%\text{ of allowable})$$

---

## 7. Base Plate & Concrete Anchors (`Hilti HIT-RE 500 V3 + HAS-U 8.8 M20`)

- **Source:** Hilti ETA-16/0143 (`HIT-RE 500 V3` + `HAS-U 8.8 M20`, $h_{\text{ef}} = 170\text{ mm}$ in cracked C20/25 concrete: $N_{Rk} = 79.8\text{ kN}$, $N_{Rd} = 53.2\text{ kN}$; uncracked $N_{Rd} = 72.7\text{ kN}$).
- **Geometry:** $4$ rear tension anchors (`bolts_in_tension = 4`) at lever arm $L_{\text{arm}} = 900\text{ mm}$ from front compression toe.
- **Tension per Bolt** (conservatively neglecting stabilizing dead weight):
  $$T_{\text{bolt}} = \frac{M_{\text{design}}}{n_{\text{t}} \cdot L_{\text{arm}}} = \frac{27{,}075{,}600}{4 \times 900} = 7{,}521\text{ N} \quad (7.52\text{ kN})$$
- **Bolt Steel Strength Check (M20 Grade 8.8, $A_s = 245\text{ mm}^2$, $f_{yb} = 640\text{ MPa}$):**
  $$F_{y,\text{bolt}} = 245 \times 640 = 156{,}800\text{ N} \implies 0.5 F_{y,\text{bolt}} = 78{,}400\text{ N} \gg 7{,}521\text{ N} \quad (9.6\%\text{ of } 0.5 F_y)$$
- **Concrete Anchor Capacity Check:**
  - Single-anchor ETA design resistance: $N_{Rd} = 53{,}200\text{ N} = 7.07 \times T_{\text{bolt}} \ge 2.0 \times T_{\text{bolt}}$.
  - Even accounting for concrete-cone group spacing reduction at $260\text{ mm}$ pitch ($\psi_{\text{group}} \approx 0.63 \implies N_{Rd,\text{eff}} = 33{,}516\text{ N}$), capacity remains $4.46 \times T_{\text{bolt}} \ge 2.0 \times T_{\text{bolt}}$.

---

## 8. Electrical Control Verification

- **Supply & Protection:** 3-phase 220 VAC 60 Hz (`L1, L2, L3`), motor branch protected by a 3-pole Class 10 motor-protective circuit breaker (`MPCB_3P_6A3`, Shihlin `MR-32S-6.3` set to `6.3 A`, with `MR-AE-11` auxiliary NO contact in the safety latch chain); 24 VDC control PSU (`PSU_24V_5A`) protected by 10 A primary breaker and 3 A secondary fuse (`FUSE_3A`).
- **Peak Current Audit:**
  - Motor steady current ($1.5\text{ kW}$, $220\text{ V}$ 3-ph, $\eta = 0.865, \text{pf} = 0.80$): $I_{\text{FL}} = 5.69\text{ A} < 6.3\text{ A}$ MPCB setting $\ll 50\text{ A}$ contactors (`CONTACTOR_24VDC_50A`).
  - Locked-rotor overload protection ($6 \times I_{\text{FL}} \approx 34.6\text{ A}$): `MPCB_3P_6A3` thermal integrator trips in $t = -120 \ln(1 - 57.15 / 34.6^2) \approx 5.9\text{ s} < 8.0\text{ s}$, cutting all 3 motor phases and opening auxiliary contact `x1–x2` (`10 A` rated, carrying $1.475\text{ A}$) so `XK_SAFE` and `XK_BRK` drop out and the spring-applied brake clamps immediately.
  - Peak 24 VDC current (`K_SAFE` $15\text{ mA}$ + `KM_MAIN` $200\text{ mA}$ + `K_CMD/INH` $30\text{ mA}$ + `KM_UP/DN` $200\text{ mA}$ + `K_IL` $15\text{ mA}$ + `K_BRK` $15\text{ mA}$ + brake coil $1{,}000\text{ mA}$): $1.475\text{ A} < 3.0\text{ A}$ fuse $< 5.0\text{ A}$ PSU.
  - All relay/switch contacts (`10 A` rated) carry $\le 1.475\text{ A}$ (`< 15%` of rating).
- **Safety Logic:**
  - `XK_SAFE` self-latch drops on power loss (`XK_PWR` + `PSU`), MPCB overload trip (`XCB_M` aux `x1–x2`), `ESTOP`, or `OTR`, locking out motion on fault/power return until `reset` is pressed.
  - Cross-wired `XK_CMD_*` + `XK_INH_*` relays inhibit both reversing contactors if both UP and DOWN buttons are held simultaneously; `XK_IL_UP`/`XK_IL_DN` (`~8.8 ms` RC hold) guarantee break-before-make phase isolation.
  - `XK_BRK` releases the 24 VDC brake **only** when `XKM_UP` or `XKM_DN` coil is energized; `47 Ω` + `1N4007` snubber ensures sub-millisecond clamping on stop.
