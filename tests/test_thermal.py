import numpy as np
import pytest

from hx_health import thermal as th


def test_f_factor_matches_chart_value():
    # 1-2 exchanger, R = 1, P = 0.5: the Bowman chart reads about 0.80
    assert th.f_factor(200, 150, 100, 150, 1) == pytest.approx(0.8023, abs=1e-3)


def test_counterflow_effectiveness_matches_table():
    # Incropera table: NTU 1, Cr 0.5 counterflow, ε = 0.565
    assert th.effectiveness(1.0, 0.5, arrangement="counterflow") == pytest.approx(0.5647, abs=1e-3)


@pytest.mark.parametrize("shells", [1, 2])
@pytest.mark.parametrize("flows", [(50000, 0.6, 40000, 1.0), (80000, 0.62, 200000, 1.0), (45000, 0.6, 45000, 0.62)])
def test_rating_and_f_lmtd_agree(shells, flows):
    mh, cph, mc, cpc = flows
    ua = 40000.0
    tho, tco, q = th.outlet_temps(ua, mh, cph, 320, mc, cpc, 90, shells)
    f = th.f_factor(320, tho, 90, tco, shells)
    if np.isnan(f):
        pytest.skip("F undefined for this arrangement")
    assert float(q) == pytest.approx(float(ua * f * th.lmtd(320, tho, 90, tco)), rel=1e-6)
    assert float(q) == pytest.approx(mh * cph * (320 - float(tho)), rel=1e-9)


def test_f_is_undefined_for_an_impossible_cross():
    assert np.isnan(th.f_factor(200, 100, 90, 195, 1))


def test_datasheet_model_recovers_wall_term():
    rng = np.random.default_rng(1)
    mt, ms = rng.uniform(1e5, 2e5, 200), rng.uniform(6e4, 9e4, 200)
    inv = 1 / (400 * (mt / 2.5e5) ** 0.8) + 1 / (250 * (ms / 7.5e4) ** 0.6) + 0.0012
    m = th.datasheet_fit(inv, mt, ms, 400, 2.5e5, 250, 7.5e4)
    assert m["a"] == pytest.approx(0.0012, rel=1e-6)
    assert th.predict_inv_u(m, 3e5, 7e4) == pytest.approx(1 / (400 * 1.2 ** 0.8) + 1 / (250 * (7 / 7.5) ** 0.6) + 0.0012, rel=1e-9)


def test_trend_finds_induction_period_and_rate():
    days = np.arange(0, 60, 1.0) + 0.5
    rf = np.where(days > 20, (days - 20) * 4e-5, 0) + np.random.default_rng(2).normal(0, 2e-5, days.size)
    trend = th.choose_trend(days, rf)
    assert trend["form"] == "linear"
    assert trend["t0"] == pytest.approx(20, abs=3)
    assert trend["rate_per_day"] == pytest.approx(4e-5, rel=0.1)
    assert th.days_to_reach(trend, 0.003, 60) == pytest.approx(95, abs=4)


def test_trend_prefers_kern_seaton_for_levelling_off():
    days = np.arange(0, 90, 1.0)
    rf = 0.003 * (1 - np.exp(-days / 20)) + np.random.default_rng(3).normal(0, 2e-5, days.size)
    trend = th.choose_trend(days, rf)
    assert trend["form"] == "asymptotic"
    assert trend["r0"] + trend["rinf"] == pytest.approx(0.003, rel=0.08)


def test_optimal_cleaning_matches_closed_form_for_linear_fouling():
    trend = {"form": "linear", "rate_per_day": 1e-5, "intercept": 0.0, "t0": 0.0}
    # cost rate per hour = k·Rf; per day = 24·k·r·t; optimum T* = sqrt(2C/(24 k r))
    k, c = 2000.0, 10000.0
    opt = th.optimal_cleaning(trend, k, c, 0.0, 10.0)
    assert opt["interval_days"] == pytest.approx(np.sqrt(2 * c / (24 * k * 1e-5)), rel=0.02)
