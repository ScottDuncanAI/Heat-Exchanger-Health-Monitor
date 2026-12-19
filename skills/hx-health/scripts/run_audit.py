#!/usr/bin/env python3
"""Audit heat exchangers from a historian export (CSV or Parquet) and write the report and evidence files.

Example:
    python run_audit.py <historian.csv> --config <config.json> --out <report folder>
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hx_health.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(["audit", *sys.argv[1:]]))
