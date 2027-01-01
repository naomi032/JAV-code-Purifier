#!/bin/sh
# Native desktop launcher for Code Purifier x MDCx (requires PyQt5).
# Usage: ./run_gui.sh   (set PYTHON=/path/to/python to pick an interpreter)
set -eu
cd "$(dirname "$0")"
exec "${PYTHON:-python3}" run.py gui "$@"
