#!/bin/bash
DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$DIR"
if [ -d "venv" ]; then source venv/bin/activate; fi
pip install -q flask openpyxl pyyaml 2>/dev/null
lsof -ti:5001 | xargs kill -9 2>/dev/null; true
python3 simple_filler/app.py
