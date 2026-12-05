#!/bin/sh
# Create the Python environment used by the skill (once per machine).
set -e
VENV="${TD_VENV:-$HOME/.venvs/technical-drawings}"
command -v uv >/dev/null 2>&1 || curl -LsSf https://astral.sh/uv/install.sh | sh
UV="$(command -v uv || echo "$HOME/.local/bin/uv")"
[ -x "$VENV/bin/python" ] || "$UV" venv -p 3.12 "$VENV"
"$UV" pip install -p "$VENV/bin/python" cadquery reportlab pymupdf pyvista numpy pillow shapely
echo "Ready: $VENV/bin/python"
