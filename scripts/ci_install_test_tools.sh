#!/usr/bin/env bash
# The tools the full Python suite uses beyond KiCad and the base venv, for a CI runner (Ubuntu, sudo).
#
#   ngspice          circuit acceptance scenarios
#   python3-numpy    KiCad's own interpreter (pcbnew) places free footprints with numpy
#   mcp, jsonschema  the MCP server contract test and the donor schema test, in the project venv
#   a CAD venv       CadQuery, trimesh, scipy and manifold3d, in their own interpreter as on a workstation;
#                    HARDWARE_SPLICER_CAD_PYTHON points the suite at it
#
# Usage: bash scripts/ci_install_test_tools.sh [project-venv] [cad-venv]
set -euo pipefail

VENV="${1:-.venv}"
CAD_VENV="${2:-${RUNNER_TEMP:-/tmp}/hs-cad-venv}"

sudo apt-get install -y ngspice python3-numpy

"$VENV/bin/python" -m pip install 'mcp>=1.2,<2' 'jsonschema>=4'

python3 -m venv "$CAD_VENV"
"$CAD_VENV/bin/python" -m pip install --upgrade pip
"$CAD_VENV/bin/python" -m pip install 'cadquery>=2.5' 'trimesh>=4' 'numpy>=2,<3' 'scipy>=1.14' 'manifold3d>=3.5'
"$CAD_VENV/bin/python" -c "import cadquery, trimesh, scipy, manifold3d; print('CAD interpreter ready: cadquery', cadquery.__version__)"

ngspice --version | head -2
/usr/bin/python3 -c "import numpy, pcbnew; print('KiCad interpreter: numpy', numpy.__version__)"

if [ -n "${GITHUB_ENV:-}" ]; then
  echo "HARDWARE_SPLICER_CAD_PYTHON=$CAD_VENV/bin/python" >> "$GITHUB_ENV"
fi
echo "HARDWARE_SPLICER_CAD_PYTHON=$CAD_VENV/bin/python"
