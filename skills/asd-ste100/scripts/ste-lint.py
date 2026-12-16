#!/usr/bin/env python3
"""Compatibility launcher. Install this project before invoking this script."""

import sys

try:
    from ste100.cli import main
except ModuleNotFoundError as exc:
    if exc.name != "ste100":
        raise
    sys.exit("Install first: uv sync --python 3.12 --extra model; then use uv run scripts/ste-lint.py.")

if __name__ == "__main__":
    if any(arg == "--selftest" or arg.startswith(("--baseline", "--disable")) for arg in sys.argv[1:]):
        sys.exit("Legacy bypass/selftest options are removed. Run pytest; strict checks require --text-type.")
    raise SystemExit(main(["check", *sys.argv[1:]]))
