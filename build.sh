#!/usr/bin/env sh
# Build the Linux release folder dist/Anno117Planner (requires uv: https://docs.astral.sh/uv/)
set -e
cd "$(dirname "$0")"
uv sync --extra build
uv run pytest -q
uv run pyinstaller paxplanner.spec --noconfirm
echo "Built: $(pwd)/dist/Anno117Planner/Anno117Planner"
