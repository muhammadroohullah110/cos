#!/usr/bin/env bash
set -e
if [ ! -x ".venv/bin/python" ]; then
  echo "  COS is not installed yet. Run ./install.sh first."
  exit 1
fi
./.venv/bin/python run_cos.py
