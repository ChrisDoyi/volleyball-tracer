#!/bin/bash
# Starts the Volleyball Tracer helper app. First run sets everything up.
# A newer volleyball-tracer-prototype zip in Downloads is installed first.
cd "$(dirname "$0")"
ROOT="$(cd .. && pwd)"

# (All in one block: bash reads it whole before this file gets replaced.)
ZIP="$(ls -t "$HOME"/Downloads/volleyball-tracer-prototype*.zip 2>/dev/null | head -1)"
if [ -n "$ZIP" ] && [ "$ZIP" -nt "$ROOT/.updated" ]; then
  echo "Installing update from $(basename "$ZIP")..."
  TMP="$(mktemp -d)"
  if unzip -q "$ZIP" -d "$TMP" && [ -d "$TMP/volleyball-tracer/companion" ]; then
    cp -R "$TMP/volleyball-tracer/." "$ROOT/"
    touch "$ROOT/.updated"
    rm -rf "$TMP"
    echo "Updated. The tracer in Chrome reloads itself (if it says it's out of date, click reload on it in chrome://extensions)."
    exec bash "$ROOT/companion/start_helper_mac.sh" "$@"
  else
    echo "That zip didn't look right; starting the version you have."
    touch "$ROOT/.updated"
  fi
  rm -rf "$TMP"
fi

# The volleyball AI model by default (like on Windows); the basic motion
# detector misses the ball in most real games. Any options replace this.
if [ $# -eq 0 ]; then
  set -- --model volleyball
fi

# Python inside the folder's own setup is called by its path, not through
# "activate": that keeps working after the folder is renamed or moved.
PY=".venv/bin/python"
if [ ! -f .venv/.installed ] || ! "$PY" -c "import sys" 2>/dev/null; then
  echo "Setting up for the first time, this takes a few minutes..."
  rm -rf .venv
  python3 -m venv .venv || { echo "Could not set up Python. Install it from python.org and try again."; exit 1; }
  "$PY" -m pip install --upgrade pip
  "$PY" -m pip install -r requirements.txt || { echo "Install failed. Send a screenshot of this window."; exit 1; }
  cp requirements.txt .venv/.requirements
  touch .venv/.installed
fi
if ! cmp -s requirements.txt .venv/.requirements; then
  echo "Installing new requirements..."
  "$PY" -m pip install -r requirements.txt || { echo "Install failed. Send a screenshot of this window."; exit 1; }
  cp requirements.txt .venv/.requirements
fi
if [[ " $* " == *" --model "* ]] && ! "$PY" -c "import ultralytics" 2>/dev/null; then
  echo "Installing the AI add-on (one time, a few minutes, about 500 MB)..."
  "$PY" -m pip install ultralytics || { echo "Install failed. Send a screenshot of this window."; exit 1; }
fi
echo "Starting helper app. Keep this window open while watching."
"$PY" -m vbtracer.server "$@"
