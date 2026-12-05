#!/bin/bash
cd "$(dirname "$0")"
[ -f serviceAccountKey.json ] || { echo "Put serviceAccountKey.json in this folder first, then run again."; exit 1; }
[ -d venv ] || python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python app.py
