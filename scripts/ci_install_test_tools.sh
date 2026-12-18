#!/usr/bin/env bash
# The tools the full Python suite uses beyond KiCad and the base venv, for a CI runner (Ubuntu, sudo).
#
#   ngspice          circuit acceptance scenarios
#   python3-numpy    KiCad's own interpreter (pcbnew) places free footprints with numpy
#   mcp, jsonschema  the MCP server contract test and the donor schema test, in the project venv
#   CAD interpreter  installed by HS's own installer (hs-tools: CadQuery, gmsh, PyBullet, trimesh, at the versions
#                    pinned in outside_tools_setup.py), which writes tools.env with HARDWARE_SPLICER_CAD_PYTHON and
#                    HARDWARE_SPLICER_DIGITAL_PYTHON. A runner therefore gets the interpreter a workstation gets.
#
# Usage: bash scripts/ci_install_test_tools.sh [project-venv] [tools-dir]
#        HS_SKIP_APT=1 leaves the system packages alone (a machine that already has them).
set -euo pipefail

VENV="$(cd "${1:-.venv}" && pwd)"
export HARDWARE_SPLICER_TOOLS_DIR="${2:-${RUNNER_TEMP:-/tmp}/hs-tools}"

if [ "${HS_SKIP_APT:-}" != "1" ]; then
  sudo apt-get install -y ngspice python3-numpy
  ngspice --version | head -2
  /usr/bin/python3 -c "import numpy, pcbnew; print('KiCad interpreter: numpy', numpy.__version__)"
fi

"$VENV/bin/python" -m pip install --quiet 'mcp>=1.2,<2' 'jsonschema>=4' uv
export PATH="$VENV/bin:$PATH"   # the installer calls uv

PYTHONPATH=src "$VENV/bin/python" -m hardware_splicer.outside_tools_setup install CadQuery
ENV_FILE="$HARDWARE_SPLICER_TOOLS_DIR/tools.env"
# shellcheck disable=SC1090
. "$ENV_FILE"
"$HARDWARE_SPLICER_CAD_PYTHON" -c "import cadquery, gmsh, pybullet, trimesh, numpy, scipy, manifold3d; print('CAD interpreter ready: cadquery', cadquery.__version__)"

if [ -n "${GITHUB_ENV:-}" ]; then
  sed -n 's/^export \(HARDWARE_SPLICER_[A-Z0-9_]*\)="\(.*\)"$/\1=\2/p' "$ENV_FILE" >> "$GITHUB_ENV"
fi
cat "$ENV_FILE"
