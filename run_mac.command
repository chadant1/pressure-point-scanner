#!/usr/bin/env bash
# Launch Pressure Point Scanner (first run installs dependencies).
# macOS: right-click > Open the first time, or run:  chmod +x run_mac_linux.sh && ./run_mac_linux.sh
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  echo "Creating Python environment..."
  python3 -m venv .venv
fi
source .venv/bin/activate
if [ ! -f .venv/installed.flag ]; then
  echo "Installing dependencies - this takes a minute the first time..."
  python -m pip install --upgrade pip
  python -m pip install -r requirements.txt && touch .venv/installed.flag
fi
python app.py "$@"
