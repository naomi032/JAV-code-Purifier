#!/usr/bin/env bash
# Zero-install launcher for JAV Code Purifier on macOS / Linux.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec "${PYTHON:-python3}" "$SCRIPT_DIR/run.py" "$@"
