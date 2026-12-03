#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m venv .venv-review
.venv-review/bin/python -m pip install --disable-pip-version-check -r requirements-dev.txt -c requirements.lock.txt
exec .venv-review/bin/python scripts/manage.py validate
