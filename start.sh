#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x ".venv/bin/python" ]; then
  echo "[InvestGenius] Creating Python virtual environment..."
  python3 -m venv .venv
  echo "[InvestGenius] Installing backend dependencies..."
  .venv/bin/python -m pip install -r backend/requirements.txt
fi

exec .venv/bin/python run.py "$@"
