#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/nilefin ]; then printf '%s\n' 'Run sh INSTALL_LINUX.sh first.' >&2; exit 1; fi
exec .venv/bin/nilefin workspace "${1:-${XDG_DATA_HOME:-$HOME/.local/share}/NileFinReports/workspace}"
