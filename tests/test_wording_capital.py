import json

import pandas as pd

from hx_health.capital import recommendations, validate
from hx_health.common import finding, findings_frame
from hx_health.wording import describe

X = {"id": "E-9", "tags": {}}
TAGS = {"hot_in_temp": "TI-1", "hot_out_temp": "TI-2", "cold_in_temp": "TI-3", "cold_out_temp": "TI-4",
        "shell_dp": "PDT-5", "tube_dp": "PDT-6", "bypass_valve": "HV-7", "cw_valve": "TV-8", "hot_flow": "FT-9"}
WIN = dict(start=pd.Timestamp("2025-06-01", tz="UTC"), end=pd.Timestamp("2025-06-09", tz="UTC"))


def _row(code, readings):
    return finding(asset="E-9", code=code, title=code, status="quantified", readings=readings, **WIN)


def test_fouling_names_tag_and_numbers():
    root, action = describe(_row("fouling_shell", {"rf": {"actual": 0.0021}, "rf_design": {"actual": 0.002},
                                                   "u": {"actual": 70, "normal": 80}, "shell_dp_change_pct": {"actual": 31},
                                                   "best_cleaning_date": "2025-09-01", "wait_30_days_cost": 4200.0}),
                            X, TAGS, False, "USD")
    assert "0.0021" in root and "105%" in root and "PDT-5" in root and "up 31%" in root
    assert "Sep 1, 2025" in action and "USD 4,200" in action and "already past" in action


def test_bypass_points_at_the_valve():
    root, action = describe(_row("bypass_leak", {"u": {"actual": 60, "normal": 75}, "shell_dp_change_pct": {"actual": -22},
                                                 "bypass_side": "shell", "bypass_position": {"actual": 0.0}}), X, TAGS, False)
    assert "75 to 60" in root and "22%" in root
    assert "HV-7" in action and "passing" in action


def test_instrument_names_the_reading_only_when_clear():
    r = {"closure_pct": {"actual": -5.0, "normal": 0.0}, "suspect": {"tag": "TI-4", "shift": -6.0, "unit": "degF", "clear": True}}
    root, action = describe(_row("instrument", r), X, TAGS, True)
    assert "TI-4 is reading about 6.0 °F high" in root and "Verify TI-4" in action
    r["suspect"]["clear"] = False
    root, action = describe(_row("instrument", r), X, TAGS, True)
    assert "TI-1, TI-2, TI-3, TI-4" in action


def test_cw_limited_quotes_valve_outlet_and_supply():
    root, action = describe(_row("cw_limited", {"outlet": {"actual": 113.4, "normal": 112}, "limited_hours": 90,
                                                "supply": {"actual": 91.0, "normal": 78.0}, "rf": {"actual": 0.002}}), X, TAGS, False)
    assert "TV-8" in root and "113.4" in root and "91.0" in root
    assert "13 °F warm" in action


def test_capital_ranks_measured_loss_first_and_flags_shared_loss():
    findings = findings_frame([
        finding(asset="E-1", code="fouling_shell", title="f", status="quantified", annual_cost=50000.0, cost=5000.0, **WIN,
                readings={"rf": {"actual": 0.003}}),
        finding(asset="E-1", code="bypass_leak", title="b", status="quantified", annual_cost=2000.0, cost=200.0, **WIN),
    ])
    review = validate({"items": {"dp_transmitters": {"status": "not_shown"}, "tight_shutoff_bypass": {"status": "not_shown"},
                                 "spare_exchanger": {"status": "not_shown"}, "cw_treatment": {"status": "unclear"},
                                 "missing_temperature": {"status": "present"}}})
    cap = recommendations(review, findings)
    keys = [r["key"] for r in cap["recommend"]]
    # fouling (largest annual cost) first, then the bypass, then items with no measured loss
    assert keys == ["spare_exchanger", "tight_shutoff_bypass", "dp_transmitters"]
    assert [u["key"] for u in cap["unclear"]] == ["cw_treatment"]


def test_unknown_checklist_item_is_refused():
    import pytest
    with pytest.raises(ValueError, match="Unknown"):
        validate({"items": {"magic_upgrade": {"status": "not_shown"}}})
