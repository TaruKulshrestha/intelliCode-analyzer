#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PYTHONPATH="${ROOT}/backend"
cd "${ROOT}/backend"
if [ "$#" -eq 0 ]; then
  exit 0
fi
exec python -m app.cli scan --files "$@" --format summary --fail-on-issues
