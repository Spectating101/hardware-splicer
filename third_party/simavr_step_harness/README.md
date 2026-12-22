# simavr step harness

A separate program, GPL-3.0 (it links [simavr](https://github.com/buserror/simavr)), that runs AVR firmware in
simavr, types serial commands at set times and prints every change on the pins it is told to watch, as JSON. It also
holds what is wired between the pins: keys in a matrix, 74HC595 and 74HC165 rows, and serial wires to a second harness.
Hardware Splicer runs it as a subprocess from `hardware_splicer.firmware_sim`; no HS code links it.

Build: `HARDWARE_SPLICER_TOOLS_DIR=... ./build.sh` (needs libelf-dev and an avr-gcc toolchain; arduino-cli's
`arduino:avr` core has one). Then set `HARDWARE_SPLICER_SIMAVR_HARNESS` to the printed path.
