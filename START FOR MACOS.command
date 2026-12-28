#!/bin/sh
# Runtime is included; OCR uses the system Tesseract installation.
set -eu
cd -- "$(dirname -- "$0")"
exec ./runtime/NileFinReports --launcher
