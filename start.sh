#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"
if [ ! -e reports.sqlite ] && [ -f data/EGX100.sqlite ]; then cp data/EGX100.sqlite reports.sqlite; fi
if [ -f data/SEC_CompanyFacts_2021_2025.sqlite ]; then
  exec python3 -m nilefinreports.cli --db reports.sqlite dashboard --global-db data/SEC_CompanyFacts_2021_2025.sqlite
fi
if [ -f data/Global.sqlite ]; then
  exec python3 -m nilefinreports.cli --db reports.sqlite dashboard --global-db data/Global.sqlite
fi
exec python3 -m nilefinreports.cli --db reports.sqlite dashboard
