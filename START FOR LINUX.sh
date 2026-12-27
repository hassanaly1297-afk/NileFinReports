#!/bin/sh
# The bundled runtime is required; this script installs nothing.
set -eu
cd -- "$(dirname -- "$0")"
exec ./runtime/NileFinReports --launcher
