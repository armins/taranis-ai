#!/bin/sh

set -eu

ROOT_DIR="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"

mkdir -p "$ROOT_DIR/browservm/state"

exec python3 "$ROOT_DIR/browservm/supervisor.py" --repo-root "$ROOT_DIR"
