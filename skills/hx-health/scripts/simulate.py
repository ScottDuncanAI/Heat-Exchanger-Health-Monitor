#!/usr/bin/env python3
"""Generate the simulated two-exchanger historian export, tag dictionary and separate answer key.

Example:
    python simulate.py --out output/demo --seed 7
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hx_health.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(["simulate", *sys.argv[1:]]))
