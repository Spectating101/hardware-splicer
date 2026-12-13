Neon tiebreak, 2026-12-07, on four disputes after the settle-all rerun (dev data):
1. open-book-c1 J3: neither. Judge wrong that STEMMA QT is not claimed (BOM and Hackaday log say it); but the netlist pin order proves a physical reversal only after checking pad 1 against the BM04B-SRSS-TB keying in the footprint (imported JST-SH footprints often number pins in reverse).
2. healthypi-move RTC CLKOE: HS right. Manual forbids floating CLKOE; R18 and R20 both DNP; real, low impact.
3. healthypi-move Q2/D8: judge right. Body-diode quote does not establish D8 orientation, PPG_POWER's off-board source or what Q2 is meant to block; "confirmed defect" overreaches.
4. glider Q7 gate during reset: judge right. Firmware driving PA3 at init does not cover reset, bootloader or SWD halt; "harmless by design" rationalised a real low-impact defect.
Overall: HS's "confirmed defect" is a strong triage signal, not a finished verdict: a quote being on the page does not show it entails the board-level failure.
