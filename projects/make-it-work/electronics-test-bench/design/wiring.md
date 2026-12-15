# Station 3: Electronics Reflow & Automated Test Bench Wiring Guide

## Dock Connection to Seed Home Lab (Station 1)
1. **12 V Bench & Test Trunk:** Connect Station 1 Bay 2 (`b2p`, `b2n`) via polarized XT30/XT60 umbilical to Station 3 `p12_in` / `v0`. Steady test + cooling draw stays at `<= 2.0 A` (`1.6 A` loaded DUT + `0.4 A` blower) inside Bay 2's `3 A` fuse.
2. **Hardwired Interlock Loop:** Run Station 1 `safe_ok` (12 VDC) and `p12c` / `v0` to `XHOST_RLY` coil on Station 3. Both 220 VAC reflow poles and the 12 V DUT rail stay dead unless Station 1's safety chain is closed.
3. **220 VAC Mains Feed:** Route only the twin quartz toaster-oven elements through the dedicated 2P `16 A` breaker (`XBRK`), `XMAIN_CONT` poles 1 & 2, and `XHEAT_RLY`, keeping ground (`pe`) tied to the steel oven hull.
4. **USB Serial Control:** Connect Station 3 ATmega2560 into Station 1 Bay 1's OptiPlex USB host (`/dev/ttyACM2`, `115200 8N1`).

## Controller I/O Map (ATmega2560)
- `D22`: Mains reflow heater relay enable (`q_heat`, REFLOW mode only).
- `D23`: DUT 12 V test power enable (`q_dut`, TEST mode only).
- `D24`: Programmable electronic load step (`load_on`, TEST mode only).
- `D25`: Cooling & exhaust blower relay (`q_cool`).
- `D26`: Fault alarm beacon (`alarm`).
- `D27`: Hardware safety sense input (`safe_ok`, active HIGH).
- `A0`: Chamber thermocouple conditioner (`0.5 V` = 0 °C, `4.025 V` = 235 °C, `< 0.25 V` = open wire).
- `A1`: ACS712 DUT current sensor (`1.0 V/A`, `0..5 A`).
- `A2`: Scaled DUT rail voltmeter (`0.25 V/V`, `3.0 V` = 12.0 VDC).
