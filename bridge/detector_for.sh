#!/usr/bin/env bash
# Which controller detector a hand-started stack should use.
# A simulation already knows the saved spot, so it does not wait for the camera.
# A real arm still waits for a detection. No vision server means there is nothing to wait for.
detector_for() {
  local backend="${1:-}" sim="${2:-0}" vision_url="${3:-}"
  if [ "$sim" = "1" ] || [ "$backend" = "mock" ] || [ "$backend" = "robodk_sim" ] || [ -z "$vision_url" ]; then
    printf '%s\n' mock
  else
    printf '%s\n' vision_file
  fi
}
