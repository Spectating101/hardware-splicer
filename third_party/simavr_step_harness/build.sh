#!/bin/sh
# Build simavr and the step harness into $HARDWARE_SPLICER_TOOLS_DIR/simavr (GPL-3.0 programs, run by HS as subprocesses).
# Needs: git, make, gcc, libelf-dev, and an avr-gcc toolchain (arduino-cli's arduino:avr core provides one).
set -eu
TOOLS="${HARDWARE_SPLICER_TOOLS_DIR:?set HARDWARE_SPLICER_TOOLS_DIR}"
AVR="${AVR_ROOT:-$(ls -d "$TOOLS"/arduino-cli/data/packages/arduino/tools/avr-gcc/*/ | head -1)}"
HERE="$(cd "$(dirname "$0")" && pwd)"
[ -d "$TOOLS/simavr-src" ] || git clone --depth 1 https://github.com/buserror/simavr.git "$TOOLS/simavr-src"
PATH="$AVR/bin:$PATH" make -C "$TOOLS/simavr-src/simavr" RELEASE=1 AVR_ROOT="$AVR"
S="$TOOLS/simavr-src/simavr"
OBJ="$(ls -d "$S"/obj-*/ | head -1)"
mkdir -p "$TOOLS/simavr"
gcc -O2 -o "$TOOLS/simavr/step_harness" "$HERE/step_harness.c" -I"$S/sim" -I"$S/sim/avr" -I"$S/cores" \
    "$OBJ/libsimavr.a" -lelf -lm -lpthread
echo "built $TOOLS/simavr/step_harness; export HARDWARE_SPLICER_SIMAVR_HARNESS=$TOOLS/simavr/step_harness"
