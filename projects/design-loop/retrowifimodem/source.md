# Source of the brief

- Reference board: mecparts/RetroWiFiModem at 93ae395d.
- Brief facts come from its README only: Wemos D1 mini, MAX3237 level shifting, the eight RS-232 signals on a DE-9F,
  the 74HC32 gate on the ESP8266's Tx, the 74HCT245 LED driver, the DFPlayer Mini, the 5 V centre-positive barrel
  plug, the separate 3.3 V regulator, the Hammond 1593N case.
- First draft of the brief by Gemini Hydrogen from the README, each requirement with the README words behind it; 24 of
  its 25 quotes were found in the README by search, and the line resting on the other one was removed.
- The MAX3237 symbol in `../parts/HS_DesignLoop.kicad_sym` was written for this board (KiCad's library has none); its
  pin numbers were checked against the pin list in the reference project's netlist, the only use made of that project.
