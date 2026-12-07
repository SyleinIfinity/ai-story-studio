#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
uv venv --python 3.12 --allow-existing .venv
uv pip install --python .venv/bin/python -r requirements.txt
npm --prefix frontend ci --no-fund --no-audit
npm --prefix frontend run build
