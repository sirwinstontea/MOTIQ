#!/usr/bin/env bash
# The hand-started stack uses the same detector rule as the desktop app.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1091
source "$ROOT/detector_for.sh"
[ "$(detector_for mock 0 http://127.0.0.1:8000)" = mock ]
[ "$(detector_for robodk_sim 0 http://127.0.0.1:8000)" = mock ]
[ "$(detector_for physical 0 http://127.0.0.1:8000)" = vision_file ]
[ "$(detector_for ursim_sync 1 http://127.0.0.1:8000)" = mock ]
[ "$(detector_for physical 0 "")" = mock ]
[ "$(detector_for "" 0 http://127.0.0.1:8000)" = vision_file ]
echo "detector_for ok"
