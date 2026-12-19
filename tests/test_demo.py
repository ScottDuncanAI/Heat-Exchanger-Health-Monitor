"""End-to-end: the development case must be found, valued, and its decoys left alone."""
import json
import re
from pathlib import Path

import pandas as pd
import pytest

from conftest import SCRIPTS


def test_every_planted_fault_is_found(demo):
    f = pd.read_csv(demo["audit"] / "findings.csv")
    act = f[f["status"].isin(["quantified", "lead"])]
    found = set(zip(act["asset"], act["code"]))
    for item in [("E-301", "fouling_shell"), ("E-301", "bypass_leak"), ("E-310", "fouling_tube"), ("E-310", "cw_limited")]:
        assert item in found


def test_drifting_thermocouple_is_named_and_not_valued(demo):
    f = pd.read_csv(demo["audit"] / "findings.csv")
    inst = f[f["code"] == "instrument"]
    assert len(inst) == 1
    assert json.loads(inst.iloc[0]["readings"])["suspect"]["tag"] == "TI-304"
    assert pd.isna(inst.iloc[0]["cost"])
    assert "TI-304" in inst.iloc[0]["action"]


def test_cleaning_is_detected_without_being_told(demo):
    f = pd.read_csv(demo["audit"] / "findings.csv")
    clean = f[(f["code"] == "cleaning") & (f["asset"] == "E-310")]
    assert len(clean) == 1
    assert abs((pd.Timestamp(clean.iloc[0]["start"]) - pd.Timestamp("2025-07-15T00:00Z")).total_seconds()) < 2 * 86400
    assert not ((f["code"] == "cleaning") & (f["asset"] == "E-301")).any()


def test_quantities_against_the_answer_key(demo):
    import sys
    sys.path.insert(0, str(SCRIPTS))
    from score_demo import score
    r = score(demo["data"], demo["audit"], Path(SCRIPTS).parent / "references" / "demo-config.json", None)
    for item in r["faults"]:
        assert item["found"], item
        if item.get("error_pct") is not None:
            assert abs(item["error_pct"]) <= 15, item
    for item in r["rf_accuracy"]:
        assert abs(item["median_pct_error_when_rf_above_0.0008"]) <= 15, item
    assert not any(d["valued_as_saving"] for d in r["decoys"])


def test_every_issue_quotes_readings_and_a_tag(demo):
    f = pd.read_csv(demo["audit"] / "findings.csv")
    for _, row in f[f["status"].isin(["quantified", "lead"])].iterrows():
        text = f"{row['root_cause']} {row['action']}"
        assert re.search(r"\d", row["root_cause"]), row["code"]
        assert re.search(r"\b(TI|PDT|TV|HV|FT)-\d+|E-3\d\d", text), row["code"]


def test_report_layout_order(demo):
    html = demo["report"].read_text(encoding="utf-8")
    order = [html.index(s) for s in ("class='hero'", 'id="issues"', 'id="capital"', "Health by exchanger", "Engineering appendix")]
    assert order == sorted(order)
    assert "USD" in html


def test_audit_code_never_reads_the_answer_key():
    for path in (SCRIPTS / "hx_health").glob("*.py"):
        if path.name == "simulation.py":
            continue
        assert "truth" not in path.read_text(encoding="utf-8"), path.name
