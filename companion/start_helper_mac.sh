#!/bin/bash
# Starts the Volleyball Tracer helper app. First run sets everything up.
cd "$(dirname "$0")"
if [ ! -f .venv/.installed ]; then
  echo "Setting up for the first time, this takes a few minutes..."
  rm -rf .venv
  python3 -m venv .venv || { echo "Could not set up Python. Install it from python.org and try again."; exit 1; }
  source .venv/bin/activate
  python -m pip install --upgrade pip
  pip install -r requirements.txt || { echo "Install failed. Send a screenshot of this window."; exit 1; }
  touch .venv/.installed
else
  source .venv/bin/activate
fi
if [[ " $* " == *" --model "* ]] && ! python -c "import ultralytics" 2>/dev/null; then
  echo "Installing the AI add-on (one time, a few minutes)..."
  pip install ultralytics || { echo "Install failed. Send a screenshot of this window."; exit 1; }
fi
echo "Starting helper app. Keep this window open while watching."
python -m vbtracer.server "$@"
