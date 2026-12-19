#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "$0")"

uv sync --locked --python 3.12
npm --prefix web ci
npm --prefix web run build

exec uv run --no-sync uvicorn miracle.app:app --host 127.0.0.1 --port "${MIRACLE_PORT:-8000}"
