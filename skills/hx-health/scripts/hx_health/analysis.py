"""Per-exchanger audit: heat balance, U against clean U at today's flows, fouling, events, value."""
from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd

from . import thermal as th
from .common import (annualize, economics, finding, median, robust_sigma, segments, value)
from .dataio import window_mask
from .wording import describe

ROLES = {  # role: (unit, required)
    "hot_in_temp": ("degF", True), "hot_out_temp": ("degF", True),
    "cold_in_temp": ("degF", True), "cold_out_temp": ("degF", True),
    "hot_flow": ("lb/h", False), "cold_flow": ("lb/h", False),
    "tube_dp": ("psi", False), "shell_dp": ("psi", False),
    "bypass_valve": ("percent", False), "cw_valve": ("percent", False),
}
TEMPS = ("hot_in_temp", "hot_out_temp", "cold_in_temp", "cold_out_temp")
TITLES = {
    "fouling_tube": "Tube-side fouling", "fouling_shell": "Shell-side fouling", "fouling": "Fouling (side not identified)",
    "bypass_leak": "Bypass passing or flow bypassing the bundle", "step_change": "Sudden loss of heat transfer",
    "cw_limited": "Cooling water limited", "instrument": "Heat balance does not close",
    "cleaning": "Cleaning detected", "normal": "Operating change, performance normal",
    "unsupported": "Outside the healthy operating range",
}


def _get(frame, asset, role):
    col = f"{asset}.{role}"
    return frame[col] if col in frame else None


def validate_exchanger(x: dict) -> None:
    for key in ("id", "area_ft2", "hot", "cold", "tags"):
        if key not in x:
            raise ValueError(f"Exchanger {x.get('id', '?')}: missing {key}.")
    if x.get("arrangement", "shell_and_tube") not in ("shell_and_tube", "counterflow"):
        raise ValueError(f"{x['id']}: arrangement must be shell_and_tube or counterflow.")
    for side in ("hot", "cold"):
        if x[side].get("side") not in ("tube", "shell") or not isinstance(x[side].get("cp"), (int, float)):
            raise ValueError(f"{x['id']}: {side} needs side (tube or shell) and cp in Btu/lb·°F.")
    if x["hot"]["side"] == x["cold"]["side"]:
        raise ValueError(f"{x['id']}: hot and cold cannot be on the same side.")
    missing = [r for r, (_, req) in ROLES.items() if req and r not in x["tags"]]
    if missing:
        raise ValueError(f"{x['id']}: needs tags for {', '.join(missing)}.")
    if "hot_flow" not in x["tags"] and "cold_flow" not in x["tags"]:
        raise ValueError(f"{x['id']}: needs at least one flow (hot_flow or cold_flow).")
    for r in x["tags"]:
        if r not in ROLES:
            raise ValueError(f"{x['id']}: unknown tag role {r!r}. Valid roles: {', '.join(ROLES)}.")
    temps = [x["tags"][r] if isinstance(x["tags"][r], str) else x["tags"][r].get("source") for r in TEMPS]
    if len(set(temps)) != 4:
        raise ValueError(f"{x['id']}: the four temperatures must be four different tags.")


def _intervals(frame: pd.DataFrame, x: dict, minutes: int) -> pd.DataFrame:
    a = x["id"]
    cols = {r: _get(frame, a, r) for r in ROLES if _get(frame, a, r) is not None}
    raw = pd.DataFrame({"timestamp": frame["timestamp"], **cols})
    g = raw.set_index("timestamp").resample(f"{minutes}min")
    mean = g.mean()
    count = g.count()
    expected = count.max().max() or 1
    std = g.std()
    out = mean.reset_index()
    out["coverage"] = (count[list(TEMPS)].min(axis=1) / expected).to_numpy()
    out["unsteady"] = (std[["hot_in_temp", "cold_in_temp"]].max(axis=1) > x.get("steady_limit_f", 4.0)).to_numpy()
    return out


def _thermal(df: pd.DataFrame, x: dict) -> pd.DataFrame:
    hot, cold = x["hot"], x["cold"]
    mh = df.get("hot_flow")
    mc = df.get("cold_flow")
    qh = th.duty(mh, hot["cp"], df.hot_in_temp, df.hot_out_temp) if mh is not None else None
    qc = th.duty(mc, cold["cp"], df.cold_out_temp, df.cold_in_temp) if mc is not None else None
    if qh is None:
        mh = qc / (hot["cp"] * (df.hot_in_temp - df.hot_out_temp))
        df["hot_flow"] = mh
    if qc is None:
        mc = qh / (cold["cp"] * (df.cold_out_temp - df.cold_in_temp))
        df["cold_flow"] = mc
    df["q_hot"] = qh if qh is not None else np.nan
    df["q_cold"] = qc if qc is not None else np.nan
    basis = x.get("duty_basis", "mean")
    if qh is None or basis == "cold":
        df["q"] = df["q_cold"]
    elif qc is None or basis == "hot":
        df["q"] = df["q_hot"]
    else:
        df["q"] = (df["q_hot"] + df["q_cold"]) / 2
    with np.errstate(divide="ignore", invalid="ignore"):
        df["closure"] = (df["q_hot"] - df["q_cold"]) / ((df["q_hot"] + df["q_cold"]) / 2)
    arr = x.get("arrangement", "shell_and_tube")
    n = int(x.get("shell_passes", 1))
    df["lmtd"] = th.lmtd(df.hot_in_temp, df.hot_out_temp, df.cold_in_temp, df.cold_out_temp)
    df["f"] = th.f_factor(df.hot_in_temp, df.hot_out_temp, df.cold_in_temp, df.cold_out_temp, n, arr)
    with np.errstate(divide="ignore", invalid="ignore"):
        df["u"] = df["q"] / (x["area_ft2"] * df["f"] * df["lmtd"])
    df["m_tube"] = df["hot_flow"] if hot["side"] == "tube" else df["cold_flow"]
    df["m_shell"] = df["hot_flow"] if hot["side"] == "shell" else df["cold_flow"]
    df["valid"] = (
        (df["coverage"] >= 0.75) & ~df["unsteady"] & df["u"].gt(0) & np.isfinite(df["u"])
        & ((df.hot_in_temp - df.hot_out_temp) > 2) & ((df.cold_out_temp - df.cold_in_temp) > 2)
        & (df["f"] >= 0.75) & (df["hot_flow"] > 0) & (df["cold_flow"] > 0)
    )
    df["reason"] = np.select(
        [df["coverage"] < 0.75, df["unsteady"], ~(df["f"] >= 0.75), ~df["valid"]],
        ["missing data", "unsteady inlet temperatures", "F below 0.75 or temperature cross", "invalid temperatures or flows"], "")
    return df


def _lost_duty(df, x, inv_u_ref):
    """Duty the exchanger would deliver at reference U minus at actual U, same inlets and flows (MMBtu/h)."""
    hot, cold = x["hot"], x["cold"]
    arr, n = x.get("arrangement", "shell_and_tube"), int(x.get("shell_passes", 1))
    args = (df["hot_flow"], hot["cp"], df.hot_in_temp, df["cold_flow"], cold["cp"], df.cold_in_temp, n, arr)
    _, _, q_ref = th.outlet_temps(x["area_ft2"] / inv_u_ref, *args)
    _, _, q_act = th.outlet_temps(x["area_ft2"] * df["u"], *args)
    return pd.Series(np.asarray(q_ref - q_act, float) / 1e6, index=df.index)


def _suspect(df, window, x, c_med, same_meter):
    """Which single reading, if corrected to close the heat balance, keeps fouling on its own trend.

    Fouling changes slowly and moves both duties together. A drifting reading breaks the
    balance. For each candidate, the reading is corrected so the balance closes as it did when
    healthy, U is recomputed, and the candidate whose corrected U stays closest to the fouling
    trend from either side of the window is the suspect. Returns (deviation, role, correction).
    """
    w = df.loc[window].copy()
    if w.empty or w["rf_trend"].isna().all():
        return []
    hot, cold = x["hot"], x["cold"]
    k = (2 + c_med) / (2 - c_med)
    qh_target = w["q_cold"] * k
    qc_target = w["q_hot"] / k
    corrections = {
        "hot_in_temp": w.hot_out_temp + qh_target / (w.hot_flow * hot["cp"]),
        "hot_out_temp": w.hot_in_temp - qh_target / (w.hot_flow * hot["cp"]),
        "cold_in_temp": w.cold_out_temp - qc_target / (w.cold_flow * cold["cp"]),
        "cold_out_temp": w.cold_in_temp + qc_target / (w.cold_flow * cold["cp"]),
    }
    if not same_meter and "hot_flow" in x["tags"] and "cold_flow" in x["tags"]:
        corrections["hot_flow"] = qh_target / (hot["cp"] * (w.hot_in_temp - w.hot_out_temp))
        corrections["cold_flow"] = qc_target / (cold["cp"] * (w.cold_out_temp - w.cold_in_temp))
    out = []
    arr, n = x.get("arrangement", "shell_and_tube"), int(x.get("shell_passes", 1))
    for role, fixed in corrections.items():
        v = w.copy()
        v[role] = fixed
        q = v["q_cold"] if role.startswith("hot") else v["q_hot"]
        if role == "hot_flow":
            q = v["q_cold"] * k
        f = th.f_factor(v.hot_in_temp, v.hot_out_temp, v.cold_in_temp, v.cold_out_temp, n, arr)
        lm = th.lmtd(v.hot_in_temp, v.hot_out_temp, v.cold_in_temp, v.cold_out_temp)
        m_t = v["hot_flow"] if hot["side"] == "tube" else v["cold_flow"]
        m_s = v["hot_flow"] if hot["side"] == "shell" else v["cold_flow"]
        with np.errstate(divide="ignore", invalid="ignore"):
            rf = x["area_ft2"] * f * lm / q - th.predict_inv_u(df.attrs["model"], m_t, m_s)
        dev = median(np.abs(rf - w["rf_trend"]))
        if dev is None:
            continue
        out.append((dev, role, float(np.nanmedian(fixed - w[role]))))
    out.sort()
    return out


def _tag(x, role):
    entry = x["tags"].get(role)
    if entry is None:
        return None
    return entry if isinstance(entry, str) else entry.get("source")


def analyze_exchanger(frame: pd.DataFrame, x: dict, config: dict) -> tuple[pd.DataFrame, list[dict], dict]:
    a = x["id"]
    minutes = int(config.get("interval_minutes", 60))
    df = _thermal(_intervals(frame, x, minutes), x)
    hours = minutes / 60
    eco = economics({**config, "economics": {**(config.get("economics") or {}), **(x.get("economics") or {})}})
    route = (x.get("economics") or {}).get("route", "none" if not eco.get("price") else "heat_recovery")
    base_windows = x.get("baseline_utc", config.get("baseline_utc"))
    if base_windows is None:
        raise ValueError(f"{a}: set baseline_utc, the period just after a cleaning or when it ran well.")
    base = window_mask(df["timestamp"], base_windows) & df["valid"]
    if base.sum() < 24:
        raise ValueError(f"{a}: fewer than 24 valid intervals in the healthy period. Choose a longer period.")
    findings: list[dict] = []
    tags = {r: _tag(x, r) for r in ROLES}
    same_meter = tags.get("hot_flow") and tags.get("hot_flow") == tags.get("cold_flow")

    # 1. Heat balance closure
    has_closure = df["closure"].notna().any()
    c_med = median(df.loc[base, "closure"]) if has_closure else None
    c_sig = robust_sigma(df.loc[base, "closure"], 0.005) if has_closure else None
    df["closure_bad"] = False
    if has_closure:
        dev = (df["closure"] - c_med).where(df["valid"])
        roll = dev.rolling(int(24 / hours), min_periods=int(6 / hours), center=True).median()
        limit = max(0.03, 3 * c_sig)
        df["closure_bad"] = roll.abs() > limit
    usable = df["valid"] & ~df["closure_bad"]

    # 2. Clean-U model from the healthy period, then Rf at today's flows
    films = x.get("film_coefficients")
    if films:
        model = th.datasheet_fit(1 / df.loc[base, "u"], df.loc[base, "m_tube"], df.loc[base, "m_shell"],
                                 films["h_tube"], films["m_tube"], films["h_shell"], films["m_shell"],
                                 x.get("exp_tube", 0.8), x.get("exp_shell", 0.6))
    else:
        model = th.wilson_fit(1 / df.loc[base, "u"], df.loc[base, "m_tube"], df.loc[base, "m_shell"],
                              x.get("exp_tube", 0.8), x.get("exp_shell", 0.6))
    df["inv_u_clean"] = th.predict_inv_u(model, df["m_tube"], df["m_shell"])
    df["u_clean"] = 1 / df["inv_u_clean"]
    df["rf"] = 1 / df["u"] - df["inv_u_clean"]
    lo_t, hi_t = df.loc[base, "m_tube"].quantile([0.01, 0.99])
    lo_s, hi_s = df.loc[base, "m_shell"].quantile([0.01, 0.99])
    support = df["m_tube"].between(0.7 * lo_t, 3.0 * hi_t) & df["m_shell"].between(0.7 * lo_s, 3.0 * hi_s)
    df["supported"] = support
    usable &= support
    df["usable"] = usable
    df.loc[~df["valid"] & (df["reason"] == ""), "reason"] = "invalid"
    df.loc[df["valid"] & df["closure_bad"], "reason"] = "heat balance does not close"
    df.loc[df["valid"] & ~df["closure_bad"] & ~support, "reason"] = "flows outside the healthy range"
    rf_sig = robust_sigma(df.loc[base, "rf"], 1e-5)
    rf_design = x.get("rf_design")
    threshold = max(0.25 * rf_design if rf_design else 0.0, 4 * rf_sig, 1e-4)

    # Normalized dP per side, relative to healthy
    for side in ("tube", "shell"):
        dp = df.get(f"{side}_dp")
        if dp is not None:
            with np.errstate(divide="ignore", invalid="ignore"):
                norm = dp / df[f"m_{side}"] ** 1.8
            ref = median(norm[base])
            df[f"{side}_dp_ratio"] = norm / ref if ref else np.nan

    # 3. Daily Rf and cleanings
    day0 = df["timestamp"].iloc[0]
    df["day"] = (df["timestamp"] - day0).dt.total_seconds() / 86400
    daily = df[usable].groupby(df["day"].astype(int))["rf"].median()
    cleanings = []
    for c in x.get("cleanings", []) or []:
        cleanings.append(float((pd.Timestamp(c).tz_convert("UTC") - day0).total_seconds() / 86400))
    if len(daily) > 10:
        for d in daily.index:
            after = daily[(daily.index > d) & (daily.index <= d + 3)]
            before = daily[(daily.index >= d - 3) & (daily.index <= d)]
            earlier = daily[(daily.index >= d - 10) & (daily.index <= d - 7)]
            if len(after) < 2 or len(before) < 2 or len(earlier) < 2:
                continue
            a_m, b_m, e_m = after.median(), before.max(), earlier.median()
            # A cleaning removes fouling built up over weeks, not just a recent step.
            if b_m > 2 * threshold and b_m - a_m > 0.5 * b_m and a_m < 0.5 * e_m and not any(abs(d - c) < 5 for c in cleanings):
                # Pin the time: the first interval where 6 h of Rf sits below the midpoint of before and after.
                near = df[usable & df["day"].between(d - 2, d + 4)]
                mid = (b_m + a_m) / 2
                below = near["rf"].rolling(int(6 / hours) or 1, min_periods=1).median() < mid
                at = float(near.loc[below[below].index[0], "day"]) - 3 / 24 if below.any() else float(d) + 0.5
                cleanings.append(at)
    cleanings = sorted(set(round(c, 2) for c in cleanings))
    for c in cleanings:
        t = day0 + pd.Timedelta(days=c)
        before = daily[(daily.index < c) & (daily.index >= c - 3)]
        after = daily[(daily.index > c) & (daily.index <= c + 3)]
        findings.append(finding(asset=a, code="cleaning", title=TITLES["cleaning"], status="normal", confidence="high",
                                start=t, end=t, hours=0,
                                readings={"rf_before": {"actual": median(before), "unit": "h·ft²·°F/Btu"},
                                          "rf_after": {"actual": median(after), "unit": "h·ft²·°F/Btu"}},
                                evidence="Fouling resistance fell sharply within a day.", alternative="A flow or instrument change."))

    # 4. Fouling cycles: trend, events off the trend, side, value, forecast
    bounds = [0.0] + [c for c in cleanings] + [float(df["day"].iloc[-1]) + 1e-6]
    df["rf_trend"] = np.nan
    df["event"] = ""
    forecast = None
    cycle_rows = []
    for k in range(len(bounds) - 1):
        lo, hi = bounds[k], bounds[k + 1]
        in_cycle = (df["day"] >= lo) & (df["day"] < hi)
        d = daily[(daily.index >= math.ceil(lo)) & (daily.index < hi)]
        if len(d) < 3:
            continue
        # Robust trend: fit, drop days far from it (events), refit.
        trend = th.choose_trend(d.index + 0.5, d.values)
        for _ in range(2):
            resid = d.values - th.trend_value(trend, d.index + 0.5)
            keep = np.abs(resid) < max(3 * robust_sigma(resid, rf_sig), threshold)
            if keep.sum() >= 3:
                trend = th.choose_trend(d.index[keep] + 0.5, d.values[keep])
        df.loc[in_cycle, "rf_trend"] = th.trend_value(trend, df.loc[in_cycle, "day"])
        cycle_rows.append((lo, hi, trend, in_cycle))

        # Events: sustained drop of U well below the trend
        off = (df["rf"] - df["rf_trend"]).where(usable & in_cycle)
        smooth = off.rolling(int(6 / hours) or 1, min_periods=2, center=True).median()
        event_flag = smooth > max(threshold, 6 * rf_sig)
        for i, j in segments(event_flag, df["timestamp"], min_hours=8, merge_hours=6):
            win = pd.Series(False, index=df.index)
            win.iloc[i:j + 1] = True
            df.loc[win, "event"] = "event"
            around = in_cycle & usable & ~win & (df["day"].between(df["day"].iloc[i] - 3, df["day"].iloc[j] + 3))
            readings = {"u": {"actual": median(df.loc[win & usable, "u"]), "normal": median(df.loc[around, "u"]), "unit": "Btu/h·ft²·°F"}}
            code = "step_change"
            for side in ("shell", "tube"):
                col = f"{side}_dp_ratio"
                if col in df:
                    ratio = median(df.loc[win & usable, col])
                    ref = median(df.loc[around, col])
                    if ratio is not None and ref is not None:
                        readings[f"{side}_dp_change_pct"] = {"actual": 100 * (ratio / ref - 1), "unit": "%"}
                        if ratio / ref - 1 < -0.06:
                            code = "bypass_leak"
                            readings["bypass_side"] = side
            if "bypass_valve" in df:
                readings["bypass_position"] = {"actual": median(df.loc[win, "bypass_valve"]), "unit": "%"}
            inv_ref = df.loc[win, "inv_u_clean"] + df.loc[win, "rf_trend"]
            loss = _lost_duty(df.loc[win & usable], x, inv_ref[win & usable])
            energy = float(loss.sum() * hours * (win.sum() / max((win & usable).sum(), 1)))
            row = _valued(a, code, df, i, j, hours, energy, energy / (len(df) * hours), eco, route, readings,
                          evidence="Fouling resistance jumped above its trend within hours and returned later." if code == "step_change"
                          else "Heat transfer fell in a step while the bundle pressure drop fell at the same flow.",
                          alternative="Fouling rises gradually with ΔP; this was a step. A flow maldistribution or temperature error can also look like this.")
            findings.append(row)

        if k == len(bounds) - 2:
            now = float(df.loc[usable, "day"].max())
            rising = trend is not None and float(th.trend_value(trend, [now])[0]) > float(th.trend_value(trend, [max(lo, now - 14)])[0])
            if rising:
                to_limit = th.days_to_reach(trend, rf_design, now) if rf_design else None
                forecast = {"trend": trend, "cycle_start_day": lo, "now_day": now, "limit_day": to_limit,
                            "limit_date": day0 + pd.Timedelta(days=to_limit) if to_limit is not None else None}
                if trend["form"] == "asymptotic":
                    forecast["levels_off_at"] = trend["r0"] + trend["rinf"]
                cyc = usable & in_cycle & df["rf"].gt(0) & (df["event"] == "")
                if route != "none" and eco.get("price") and x.get("cleaning_cost") and cyc.sum() > 10:
                    cost_rate = _lost_duty(df.loc[cyc], x, df.loc[cyc, "inv_u_clean"]) * eco["price"]
                    k_fit = float(np.sum(cost_rate * df.loc[cyc, "rf"]) / np.sum(df.loc[cyc, "rf"] ** 2))
                    opt = th.optimal_cleaning(trend, k_fit, float(x["cleaning_cost"]), lo, now)
                    if opt:
                        opt["date"] = day0 + pd.Timedelta(days=opt["day"])
                        forecast["cleaning"] = opt

        # Fouling finding for the cycle
        exceed = d > threshold
        run = 0
        first = None
        for day_i, flag in exceed.items():
            run = run + 1 if flag else 0
            if run >= 3:
                first = day_i - 2
                break
        if first is None:
            continue
        win = in_cycle & (df["day"] >= first)
        good = win & usable & (df["event"] == "")
        i, j = int(np.flatnonzero(win)[0]), int(np.flatnonzero(win)[-1])
        side, readings = None, {}
        recent = good & (df["day"] >= df.loc[good, "day"].max() - 7)
        rf_now = median(df.loc[recent, "rf"])
        readings["rf"] = {"actual": rf_now, "normal": 0.0, "unit": "h·ft²·°F/Btu"}
        if rf_design:
            readings["rf_design"] = {"actual": rf_design, "unit": "h·ft²·°F/Btu"}
        readings["u"] = {"actual": median(df.loc[recent, "u"]), "normal": median(df.loc[recent, "u_clean"]), "unit": "Btu/h·ft²·°F"}
        rises = {}
        for s in ("tube", "shell"):
            col = f"{s}_dp_ratio"
            if col in df:
                r = median(df.loc[recent, col])
                if r is not None:
                    rises[s] = r - 1
                    readings[f"{s}_dp_change_pct"] = {"actual": 100 * (r - 1), "unit": "%"}
        if rises:
            s, r = max(rises.items(), key=lambda kv: kv[1])
            if r > 0.08:
                side = s
        code = f"fouling_{side}" if side else "fouling"
        loss = _lost_duty(df.loc[good], x, df.loc[good, "inv_u_clean"])
        energy = float(loss.sum() * hours * (win.sum() / max(good.sum(), 1)))
        rate = median(_lost_duty(df.loc[recent], x, df.loc[recent, "inv_u_clean"]))
        readings["lost_duty_now"] = {"actual": rate, "unit": "MMBtu/h"}
        row = _valued(a, code, df, i, j, hours, energy, rate, eco, route, readings,
                      evidence=f"Daily median Rf stayed above {threshold:.5f} for 3 days or more, with the heat balance closing.",
                      alternative="A thermocouple error (ruled out by closure), a flow outside the healthy range (excluded), or a step event (handled separately).")
        # Uncertainty from the healthy scatter of Rf
        if energy:
            up = _lost_duty(df.loc[good], x, df.loc[good, "inv_u_clean"] + rf_sig)
            row["uncertainty"] = abs(float((up - loss).sum() * hours))
        if k < len(bounds) - 2:
            # Cleaned since: history, not a running cost. Count it in the period, not the annual scenario.
            row.update(annual_energy=None, annual_cost=None, annual_co2_t=None)
            readings["cleaned_on"] = str((day0 + pd.Timedelta(days=hi)).date())
            readings["resolved"] = True
            readings["rate_per_day"] = (trend or {}).get("rate_per_day")
            row["readings"] = json.dumps(readings, default=float)
        if k == len(bounds) - 2 and forecast:
            if forecast.get("limit_date") is not None:
                readings["forecast_limit_date"] = str(forecast["limit_date"].date())
            if forecast.get("cleaning"):
                readings["best_cleaning_date"] = str(forecast["cleaning"]["date"].date())
                readings["wait_30_days_cost"] = forecast["cleaning"]["wait_30_days_cost"]
            row["readings"] = json.dumps(readings, default=float)
        findings.append(row)

    # Heat balance events: name the reading whose correction keeps fouling on its trend
    if has_closure:
        df.attrs["model"] = model
        for i, j in segments(df["closure_bad"], df["timestamp"], min_hours=12, merge_hours=12):
            win = pd.Series(False, index=df.index)
            win.iloc[i:j + 1] = True
            sus = _suspect(df, win & df["valid"], x, c_med, same_meter)
            readings = {"closure_pct": {"actual": 100 * float(df.loc[win, "closure"].median()), "normal": 100 * c_med, "unit": "%"}}
            if sus:
                dev, role, shift = sus[0]
                readings["suspect"] = {"tag": tags.get(role) or role, "role": role, "shift": shift,
                                       "unit": "degF" if "temp" in role else "lb/h", "deviation": dev,
                                       "clear": len(sus) == 1 or dev < 0.5 * sus[1][0]}
                if len(sus) > 1:
                    readings["runner_up"] = {"tag": tags.get(sus[1][1]) or sus[1][1], "deviation": sus[1][0]}
            findings.append(finding(asset=a, code="instrument", title=TITLES["instrument"], status="lead", confidence="medium",
                                    start=df["timestamp"].iloc[i], end=df["timestamp"].iloc[j], hours=(j - i + 1) * hours,
                                    readings=readings, linked_to="",
                                    evidence="The 24 h median difference between hot-side and cold-side duty left its healthy band. "
                                             "Each reading was corrected in turn to close the balance; the named one is the only correction that keeps fouling on its trend.",
                                    alternative="A real change in heat loss to ambient, or a stream mix-up, is far less likely than a reading error."))

    # 5. Cooling-water (or utility) limited
    limit = x.get("outlet_limit")
    if limit and "cw_valve" in df:
        role, lim = limit.get("role", "hot_out_temp"), float(limit["max"])
        flag = (df["cw_valve"] >= limit.get("valve_open_pct", 97)) & (df[role] > lim) & (df["coverage"] >= 0.75)
        segs = segments(flag, df["timestamp"], min_hours=2 * hours, merge_hours=36)
        if segs:
            i, j = segs[0][0], segs[-1][1]
            win = pd.Series(False, index=df.index)
            for p, q in segs:
                win.iloc[p:q + 1] = True
            hot_cp = x["hot"]["cp"] if role.startswith("hot") else x["cold"]["cp"]
            m = df["hot_flow"] if role.startswith("hot") else df["cold_flow"]
            short = ((df[role] - lim).clip(lower=0) * m * hot_cp / 1e6).where(flag & win)
            energy = float(short.sum() * hours)
            supply_role = "cold_in_temp" if x["cold"].get("utility", True) else "hot_in_temp"
            readings = {"valve": {"actual": median(df.loc[flag, "cw_valve"]), "unit": "%"},
                        "outlet": {"actual": median(df.loc[flag, role]), "normal": lim, "unit": "degF"},
                        "limited_hours": float(flag.sum() * hours),
                        "supply": {"actual": median(df.loc[flag, supply_role]), "normal": median(df.loc[base, supply_role]), "unit": "degF"},
                        "rf": {"actual": median(df.loc[flag & usable, "rf"]), "unit": "h·ft²·°F/Btu"}}
            lim_eco = economics({**config, "economics": {**(config.get("economics") or {}), **(limit.get("economics") or {})}})
            row = _valued(a, "cw_limited", df, i, j, hours, energy, energy / (len(df) * hours), lim_eco,
                          "limit" if lim_eco.get("price") else "none", readings,
                          evidence=f"Valve at or above {limit.get('valve_open_pct', 97)}% while {role.replace('_', ' ')} exceeded {lim:g} °F.",
                          alternative="A controller or valve problem (check the valve strokes fully), or an upstream rise in heat load.")
            row["hours"] = float(flag.sum() * hours)
            findings.append(row)

    # 6. Operating changes with performance still normal
    # A flow the control valve moves is a response, not an operating change, so it is not listed.
    candidates = [("hot_flow", "%", 0.15)]
    if not same_meter and "cw_valve" not in df:
        candidates.append(("cold_flow", "%", 0.15))
    if "cw_valve" in df:
        candidates.append(("cold_in_temp", "degF", 5.0))
    for role, unit, size in candidates:
        if role in df:
            ref = median(df.loc[base, role])
            if ref is None:
                continue
            daily_v = df.groupby(df["day"].astype(int))[role].median()
            dev = (daily_v / ref - 1) if unit == "%" else (daily_v - ref)
            flag_d = dev.abs() > size
            hit = pd.Series(flag_d.index[flag_d])
            run_days = [list(g) for _, g in hit.groupby((hit.diff() > 3).cumsum())] if flag_d.any() else []
            for days in run_days:
                if len(days) < 2:
                    continue
                win = df["day"].astype(int).isin(days)
                rf_off = median((df["rf"] - df["rf_trend"]).where(usable & win))
                if rf_off is not None and abs(rf_off) > threshold:
                    continue
                i, j = int(np.flatnonzero(win)[0]), int(np.flatnonzero(win)[-1])
                actual = median(df.loc[win, role])
                findings.append(finding(asset=a, code="normal", title=TITLES["normal"], status="normal", confidence="high",
                                        start=df["timestamp"].iloc[i], end=df["timestamp"].iloc[j], hours=len(days) * 24,
                                        readings={role: {"actual": actual, "normal": ref, "unit": "lb/h" if unit == "%" else "degF"},
                                                  "rf_vs_trend": {"actual": rf_off, "unit": "h·ft²·°F/Btu"}, "role": role},
                                        evidence="An operating condition moved outside its healthy range while fouling resistance stayed on its trend.",
                                        alternative="None needed. Listed so the change is not mistaken for a performance problem."))
    unsupported = (~support & df["valid"]).sum()
    if unsupported >= 12:
        idx = np.flatnonzero(~support & df["valid"])
        findings.append(finding(asset=a, code="unsupported", title=TITLES["unsupported"], status="excluded", confidence="high",
                                start=df["timestamp"].iloc[idx[0]], end=df["timestamp"].iloc[idx[-1]], hours=float(unsupported * hours),
                                readings={"hours": float(unsupported * hours)},
                                evidence="Flows below 70% of, or above three times, the range seen in the healthy period.",
                                alternative="Collect healthy data at these flows before judging performance."))

    for row in findings:
        row["root_cause"], row["action"] = describe(row, x, tags, same_meter, eco.get("currency"))
    status = {"id": a, "service": x.get("service"), "model": model, "threshold": threshold, "rf_sigma": rf_sig,
              "closure_normal": c_med, "forecast": forecast, "route": route, "usable_hours": float(usable.sum() * hours),
              "hours": float(len(df) * hours), "same_meter": bool(same_meter)}
    df.insert(0, "asset", a)
    return df, findings, status


def _valued(a, code, df, i, j, hours, energy, rate, eco, route, readings, *, evidence, alternative):
    if route == "none":
        # Not priced: the lost duty is held by more utility flow, or no price was given. Show why instead.
        readings["value_note"] = ("Not valued: outlet held by more cooling water" if code.startswith("fouling")
                                  else f"{readings.get('limited_hours', 0):.0f} h limited, not valued" if code == "cw_limited"
                                  else "Not valued: no price for this exchanger")
        readings["lost_duty_period_mmbtu"] = energy
        return finding(asset=a, code=code, title=TITLES[code], status="quantified" if energy else "lead",
                       confidence="high" if code.startswith("fouling_") or code == "cw_limited" else "medium",
                       start=df["timestamp"].iloc[i], end=df["timestamp"].iloc[j], hours=(j - i + 1) * hours,
                       readings=readings, evidence=evidence, alternative=alternative)
    cost, co2 = value(energy, eco)
    ann = annualize(rate, eco)
    return finding(asset=a, code=code, title=TITLES[code], status="quantified" if energy else "lead",
                   confidence="high" if code.startswith("fouling_") or code == "cw_limited" else "medium",
                   start=df["timestamp"].iloc[i], end=df["timestamp"].iloc[j], hours=(j - i + 1) * hours,
                   energy=energy, energy_unit="MMBtu", cost=cost, co2_t=co2, readings=readings,
                   evidence=evidence, alternative=alternative, **ann)
