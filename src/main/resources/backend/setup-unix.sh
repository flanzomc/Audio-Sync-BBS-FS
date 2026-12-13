#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
if command -v python3.11 >/dev/null 2>&1; then
  python3.11 setup_backend.py
elif command -v python3.12 >/dev/null 2>&1; then
  python3.12 setup_backend.py
elif command -v python3.10 >/dev/null 2>&1; then
  python3.10 setup_backend.py
else
  python3 setup_backend.py
fi
