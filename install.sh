#!/usr/bin/env bash
# ===== COS installer (macOS / Linux) =====
set -e

echo
echo "  Installing COS - Custom Outreach Scraper"
echo "  ----------------------------------------"
echo

if ! command -v python3 >/dev/null 2>&1; then
  echo "  [X] Python 3 was not found. Install Python 3.10+ and run this again."
  exit 1
fi

echo "  [1/4] Creating a private environment (.venv)..."
python3 -m venv .venv

echo "  [2/4] Installing components..."
./.venv/bin/python -m pip install --upgrade pip >/dev/null
./.venv/bin/python -m pip install -r requirements.txt

echo "  [3/4] Installing the browser COS uses (Chromium)..."
./.venv/bin/python -m playwright install chromium

echo "  [4/4] Preparing folders..."
mkdir -p credentials exports

echo
echo "  Done. Start COS with:  ./start.sh"
echo
