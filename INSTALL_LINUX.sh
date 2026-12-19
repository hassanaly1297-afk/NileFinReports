#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/nilefin --version
printf '%s\n' 'Installed core. Run sh RUN_LINUX.sh to open your workspace.'
