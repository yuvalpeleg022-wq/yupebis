#!/usr/bin/env bash
# AFTER HUMANITY — launcher (Linux / macOS)
#   ./run_game.sh                    title screen
#   ./run_game.sh --skip-menu        straight into the opening cinematic
#   ./run_game.sh --quality high --res 1920x1080
set -euo pipefail
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
if ! "$PY" -c "import panda3d, simplepbr, gltf" 2>/dev/null; then
  echo "Installing runtime dependencies (panda3d, simplepbr, panda3d-gltf)..."
  "$PY" -m pip install --user -r requirements.txt
fi
exec "$PY" -m game.main "$@"
