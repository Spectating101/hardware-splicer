#!/bin/sh
# Build simavr and the step harness into $HARDWARE_SPLICER_TOOLS_DIR/simavr (GPL-3.0 programs, run by HS as subprocesses).
# Needs: git, make, gcc, libelf-dev, and an avr-gcc toolchain (arduino-cli's arduino:avr core provides one).
# Optional: SIMAVR_OPT_FLAGS (default: "-O3 -flto=auto -DNDEBUG"), SIMAVR_MARCH (e.g. "native"),
#           SIMAVR_PGO_ELF (path to an ATmega328P .elf for a two-pass PGO build, ~1.5-1.8x faster).
set -eu
TOOLS="${HARDWARE_SPLICER_TOOLS_DIR:?set HARDWARE_SPLICER_TOOLS_DIR}"
AVR="${AVR_ROOT:-$(ls -d "$TOOLS"/arduino-cli/data/packages/arduino/tools/avr-gcc/*/ | head -1)}"
HERE="$(cd "$(dirname "$0")" && pwd)"
[ -d "$TOOLS/simavr-src" ] || git clone --depth 1 https://github.com/buserror/simavr.git "$TOOLS/simavr-src"

OPT="${SIMAVR_OPT_FLAGS:--O3 -flto=auto -DNDEBUG}"
if [ -n "${SIMAVR_MARCH:-}" ]; then
  OPT="$OPT -march=$SIMAVR_MARCH"
fi

build_once() {
  extra="$1"
  out="$2"
  tmp_src="$(mktemp -d "${TMPDIR:-/tmp}/simavr-build.XXXXXX")"
  cp -a "$TOOLS/simavr-src" "$tmp_src/src"
  sed -i "s|CFLAGS\t\t+= -O2|CFLAGS\t\t+= $OPT $extra|" "$tmp_src/src/Makefile.common"
  S="$tmp_src/src/simavr"
  make -C "$S" clean >/dev/null 2>&1 || true
  PATH="$AVR/bin:$PATH" make -C "$S" -j"$(nproc 2>/dev/null || echo 2)" RELEASE=1 AVR_ROOT="$AVR" >/dev/null 2>&1 || true
  OBJ="$(ls -d "$S"/obj-*/ | head -1)"
  test -f "$OBJ/libsimavr.a"
  gcc $OPT $extra -o "$out" "$HERE/step_harness.c" -I"$S/sim" -I"$S/sim/avr" -I"$S/cores" \
      "$OBJ/libsimavr.a" -lelf -lm -lpthread
  rm -rf "$tmp_src"
}

mkdir -p "$TOOLS/simavr"
OUT_TMP="$TOOLS/simavr/.step_harness.tmp.$$"
trap 'rm -f "$OUT_TMP"' EXIT

if [ -n "${SIMAVR_PGO_ELF:-}" ] && [ -f "$SIMAVR_PGO_ELF" ]; then
  PGO_DIR="$(mktemp -d "${TMPDIR:-/tmp}/simavr-pgo.XXXXXX")"
  GEN_BIN="$PGO_DIR/step_harness_gen"
  EMPTY="$PGO_DIR/empty.txt"
  : > "$EMPTY"
  build_once "-fprofile-generate=$PGO_DIR" "$GEN_BIN"
  "$GEN_BIN" "$SIMAVR_PGO_ELF" atmega328p 16000000 5.0 "$EMPTY" "h=D5,a=D6" >/dev/null
  build_once "-fprofile-use=$PGO_DIR -fprofile-correction -Wno-missing-profile" "$OUT_TMP"
  rm -rf "$PGO_DIR"
else
  build_once "" "$OUT_TMP"
fi

mv -f "$OUT_TMP" "$TOOLS/simavr/step_harness"
echo "built $TOOLS/simavr/step_harness; export HARDWARE_SPLICER_SIMAVR_HARNESS=$TOOLS/simavr/step_harness"
