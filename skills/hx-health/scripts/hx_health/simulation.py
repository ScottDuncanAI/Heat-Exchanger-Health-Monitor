"""Seeded two-exchanger test case, measured through pinned HistorianSim primitives.

E-301 is a feed/effluent exchanger (two shells in series): reactor effluent in the tubes
heats feed on the shell side, and steam heater E-302 makes up whatever E-301 does not
recover. E-310 then cools the effluent with plant cooling water in the tubes, with
TIC-311 throttling CW valve TV-310 to hold the outlet at 110 °F.

Planted events (development seed 7): asymptotic CW-side fouling of E-310 and a cleaning,
linear feed-side fouling of E-301, a passing bypass valve on E-301, a cooling-water
limited spell on E-310, plus three decoys: a drifting thermocouple, a rate cut and a
warm-weather spell. The answer key goes to a separate truth/ folder.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import zlib
from pathlib import Path

import numpy as np
import pandas as pd

from ._historiansim.instrument import INSTRUMENT_CLASSES, apply_instrument
from ._historiansim.noise import diurnal, ou_noise
from ._historiansim.swinging_door import compress, reconstruct
from .thermal import outlet_temps

UPSTREAM_REV = "14e616c382a9db8026cbb4ab86bdd803d56ca72e"
DT = 60.0
EXPORT_MIN = 5
START = pd.Timestamp("2025-05-01T00:00:00Z")
SG_FEED = 0.85
GPM_TO_LBH_FEED = 500.4 * SG_FEED
GPM_TO_LBH_WATER = 500.4

# Exchanger design (true physics; the audit never reads these)
E301 = dict(area=650.0, shells=2, h_tube=200.0, h_shell=160.0, rw=0.00125, m_ref=75000.0,
            exp_tube=0.8, exp_shell=0.55, cp_hot=0.62, cp_cold=0.60)
E310 = dict(area=900.0, shells=1, h_tube=400.0, h_shell=250.0, rw=0.00119, m_tube_ref=250000.0,
            m_shell_ref=75000.0, exp_tube=0.8, exp_shell=0.55, cp_hot=0.62, cp_cold=1.0,
            cw_max=420000.0, target=110.0)
DP_FOULING_GAIN = 0.5  # fractional dP rise per 0.002 of fouling on that side

TAGS = {  # tag: (unit, description, HistorianSim class, span)
    "FT-305": ("gpm", "Feed flow to E-301 shell, upstream of bypass HV-302", "flow", (0, 260)),
    "TI-301": ("degF", "Reactor effluent to E-301 tubes", "temperature", (200, 400)),
    "TI-302": ("degF", "Effluent leaving E-301 tubes, to E-310 shell", "temperature", (100, 300)),
    "TI-303": ("degF", "Feed to E-301 shell", "temperature", (40, 140)),
    "TI-304": ("degF", "Feed after E-301, downstream of bypass tie-in", "temperature", (100, 300)),
    "PDT-301": ("psi", "E-301 shell-side differential pressure", "pressure", (0, 25)),
    "HV-302": ("%", "E-301 feed bypass valve position", "valve", (0, 100)),
    "TI-311": ("degF", "Effluent leaving E-310 shell", "temperature", (60, 200)),
    "TI-312": ("degF", "Cooling water supply to E-310 tubes", "temperature", (50, 110)),
    "TI-313": ("degF", "Cooling water return from E-310", "temperature", (60, 140)),
    "FT-310": ("gpm", "Cooling water flow to E-310", "flow", (0, 900)),
    "PDT-310": ("psi", "E-310 tube-side differential pressure", "pressure", (0, 20)),
    "TV-310": ("%", "E-310 cooling water valve output", "valve", (0, 100)),
}


@dataclass
class Case:
    days: int = 120
    e310_foul: tuple = (10.0, 0.0030, 35.0)          # start day, Rf∞, τ days (CW side)
    e310_clean_day: float | None = 75.0
    e301_foul: tuple = (30.0, 0.00004)                 # start day, Rf per day (feed side)
    bypass: tuple | None = (50.0, 56.0, 0.15)          # start, end, fraction of feed bypassing
    cw_warm: tuple | None = (60.0, 74.0, 7.0)          # start, end, °F added to CW supply
    tc_drift: tuple | None = (100.0, 112.0, 7.0)       # TI-304 drift start, end (recalibrated), °F
    rate_cut: tuple | None = (85.0, 90.0, 0.25)        # start, end, fraction cut
    notes: dict = field(default_factory=dict)


CASES = {
    7: Case(),
    29: Case(e310_foul=(14.0, 0.0026, 28.0), e310_clean_day=82.0, e301_foul=(24.0, 0.00005),
             bypass=(63.0, 67.0, 0.20), cw_warm=(20.0, 32.0, 8.0), tc_drift=(92.0, 104.0, -6.0),
             rate_cut=(45.0, 51.0, 0.30)),
}


def _case(seed: int) -> Case:
    if seed in CASES:
        return CASES[seed]
    r = np.random.default_rng(seed)
    return Case(e310_foul=(float(r.uniform(5, 20)), float(r.uniform(0.002, 0.0035)), float(r.uniform(20, 45))),
                e310_clean_day=float(r.uniform(65, 90)), e301_foul=(float(r.uniform(15, 40)), float(r.uniform(0.00003, 0.00006))),
                bypass=(s := float(r.uniform(45, 70)), s + float(r.uniform(3, 8)), float(r.uniform(0.1, 0.25))),
                cw_warm=(w := float(r.uniform(15, 80)), w + float(r.uniform(6, 14)), float(r.uniform(5, 9))),
                tc_drift=(d := float(r.uniform(90, 100)), d + 12, float(r.choice([-1, 1]) * r.uniform(5, 8))),
                rate_cut=(c := float(r.uniform(35, 105)), c + 5, float(r.uniform(0.2, 0.3))))


def _ramp(day, start, end):
    return np.clip((day - start) / max(end - start, 1e-9), 0, 1)


def _inv_u(h_tube, h_shell, rw, m_tube, m_tube_ref, exp_t, m_shell, m_shell_ref, exp_s, rf):
    return 1 / (h_tube * (m_tube / m_tube_ref) ** exp_t) + 1 / (h_shell * (m_shell / m_shell_ref) ** exp_s) + rw + rf


def physics(seed: int = 7, days: int | None = None) -> tuple[pd.DataFrame, Case]:
    """True process values every minute, plus the per-mechanism truth columns."""
    case = _case(seed)
    days = days or case.days
    rng = np.random.default_rng(seed)
    n = int(days * 86400 / DT)
    t = np.arange(n) * DT
    day = t / 86400
    hour = (t / 3600) % 24

    # Feed rate: daily swing, slow wander, rate cut
    feed = 75000 * (1 + 0.07 * np.sin(2 * np.pi * (hour - 9) / 24) + ou_noise(n, 0.03, 6 * 3600, DT, rng))
    if case.rate_cut:
        a, b, f = case.rate_cut
        feed *= 1 - f * ((day >= a) & (day < b))
    th301 = 320 + ou_noise(n, 2.0, 2 * 3600, DT, rng)
    tc303 = 88 + diurnal(hour, 4.0) + ou_noise(n, 1.5, 12 * 3600, DT, rng)

    # Fouling and events
    s, rate = case.e301_foul
    rf301 = np.maximum(0, day - s) * rate
    s, rinf, tau = case.e310_foul
    rf310 = rinf * (1 - np.exp(-np.maximum(0, day - s) / tau))
    if case.e310_clean_day is not None:
        c = case.e310_clean_day
        after = day >= c
        rf310[after] = 0.0002 + rinf * (1 - np.exp(-(day[after] - c) / tau))
    bypass = np.zeros(n)
    if case.bypass:
        a, b, f = case.bypass
        bypass[(day >= a) & (day < b)] = f

    # E-301: effluent in tubes (hot), feed on shell (cold, part may bypass)
    m_shell = feed * (1 - bypass)
    inv_clean = _inv_u(E301["h_tube"], E301["h_shell"], E301["rw"], feed, E301["m_ref"], E301["exp_tube"],
                       m_shell, E301["m_ref"], E301["exp_shell"], 0.0)
    ua_clean = E301["area"] / inv_clean
    ua_foul = E301["area"] / (inv_clean + rf301)
    inv_nobyp = _inv_u(E301["h_tube"], E301["h_shell"], E301["rw"], feed, E301["m_ref"], E301["exp_tube"],
                       feed, E301["m_ref"], E301["exp_shell"], rf301)
    args = dict(cp_hot=E301["cp_hot"], cp_cold=E301["cp_cold"], shell_passes=E301["shells"])
    th302, tc_ex, q301 = outlet_temps(ua_foul, feed, args["cp_hot"], th301, m_shell, args["cp_cold"], tc303, E301["shells"])
    _, _, q301_clean = outlet_temps(E301["area"] / (inv_nobyp - rf301), feed, args["cp_hot"], th301, feed, args["cp_cold"], tc303, E301["shells"])
    _, _, q301_fouled = outlet_temps(E301["area"] / inv_nobyp, feed, args["cp_hot"], th301, feed, args["cp_cold"], tc303, E301["shells"])
    tc304 = (m_shell * tc_ex + feed * bypass * tc303) / feed  # mix after bypass tie-in
    dp301 = 9.0 * (m_shell / E301["m_ref"]) ** 1.8 * (1 + DP_FOULING_GAIN * rf301 / 0.002)

    # E-310: effluent on shell (hot), CW in tubes; TV-310 holds the outlet at target
    tcw = 78 + 8 * np.sin(2 * np.pi * (day - 5) / 170) + diurnal(hour, 2.0) + ou_noise(n, 0.8, 8 * 3600, DT, rng)
    if case.cw_warm:
        a, b, f = case.cw_warm
        tcw += f * np.clip(np.minimum(day - a, b - day), 0, 1)

    def e310(m_cw, rf):
        inv = _inv_u(E310["h_tube"], E310["h_shell"], E310["rw"], m_cw, E310["m_tube_ref"], E310["exp_tube"],
                     feed, E310["m_shell_ref"], E310["exp_shell"], rf)
        return outlet_temps(E310["area"] / inv, feed, E310["cp_hot"], th302, m_cw, E310["cp_cold"], tcw, E310["shells"])

    lo, hi = np.full(n, 20000.0), np.full(n, E310["cw_max"])
    for _ in range(40):  # bisection on CW flow for the outlet target, vectorized
        mid = (lo + hi) / 2
        too_hot = e310(mid, rf310)[0] > E310["target"]
        lo = np.where(too_hot, mid, lo)
        hi = np.where(too_hot, hi, mid)
    m_cw = hi
    th311, tc313, q310 = e310(m_cw, rf310)
    m_cw_clean = E310["cw_max"]
    th311_clean, _, q310_clean_max = e310(np.full(n, m_cw_clean), np.zeros(n))
    valve = 100 * m_cw / E310["cw_max"]
    dp310 = 6.0 * (m_cw / E310["m_tube_ref"]) ** 1.8 * (1 + DP_FOULING_GAIN * rf310 / 0.002)
    shortfall = np.maximum(0, th311 - E310["target"]) * feed * E310["cp_hot"]

    values = pd.DataFrame({
        "FT-305": feed / GPM_TO_LBH_FEED, "TI-301": th301, "TI-302": th302, "TI-303": tc303, "TI-304": tc304,
        "PDT-301": dp301, "HV-302": np.zeros(n), "TI-311": th311, "TI-312": tcw, "TI-313": tc313,
        "FT-310": m_cw / GPM_TO_LBH_WATER, "PDT-310": dp310, "TV-310": valve,
    })
    truth = pd.DataFrame({
        "timestamp": START + pd.to_timedelta(t, unit="s"), "day": day,
        "rf_E-301": rf301, "rf_E-310": rf310, "bypass_fraction": bypass,
        "fouling_loss_E-301_mmbtu_h": (q301_clean - q301_fouled) / 1e6,
        "bypass_loss_E-301_mmbtu_h": (q301_fouled - q301) / 1e6,
        "q_E-301_mmbtu_h": q301 / 1e6, "q_E-310_mmbtu_h": q310 / 1e6,
        "cw_limited_E-310": (valve >= 99.9) & (th311 > E310["target"] + 0.5),
        "shortfall_E-310_mmbtu_h": shortfall / 1e6, "cw_supply_f": tcw, "feed_lbh": feed,
    })
    return values.assign(_day=day), truth


def _measure(values: pd.DataFrame, case: Case, seed: int) -> pd.DataFrame:
    n = len(values)
    t = np.arange(n) * DT
    day = values.pop("_day").to_numpy()
    out = {}
    for tag, (unit, _, cls_name, span) in TAGS.items():
        rng = np.random.default_rng([seed, zlib.crc32(tag.encode())])
        cls = INSTRUMENT_CLASSES[cls_name]
        measured = apply_instrument(values[tag].to_numpy(), cls, span, DT, rng, direction=1.0)
        if tag == "TI-304" and case.tc_drift:
            a, b, size = case.tc_drift
            measured = measured + size * _ramp(day, a, a + 0.8 * (b - a)) * (day < b)
        keep = compress(t, measured, np.zeros(n, dtype=np.int8), cls.deadband, span)
        grid = t[:: int(EXPORT_MIN * 60 / DT)]
        out[tag] = np.round(reconstruct(t[keep], measured[keep], grid), 3)
    stamps = START + pd.to_timedelta(t[:: int(EXPORT_MIN * 60 / DT)], unit="s")
    frame = pd.DataFrame(out)
    frame.insert(0, "timestamp", stamps.strftime("%Y-%m-%dT%H:%M:%SZ"))
    return frame


def generate(out: Path, seed: int = 7, days: int | None = None) -> Path:
    """Write historian.csv and tag_dictionary.csv to ``out`` and the answer key to ``out/truth``."""
    out = Path(out)
    values, truth = physics(seed, days)
    case = _case(seed)
    export = _measure(values, case, seed)
    (out / "truth").mkdir(parents=True, exist_ok=True)
    export.to_csv(out / "historian.csv", index=False)
    pd.DataFrame([{"tag": k, "unit": v[0], "description": v[1]} for k, v in TAGS.items()]).to_csv(out / "tag_dictionary.csv", index=False)
    hourly = truth.set_index("timestamp").resample("1h").mean(numeric_only=True).reset_index()
    hourly.to_parquet(out / "truth" / "hourly_truth.parquet", index=False)
    events = _events(case, truth)
    events.to_csv(out / "truth" / "events.csv", index=False)
    (out / "truth" / "case.json").write_text(json.dumps({
        "seed": seed, "days": days or case.days, "case": case.__dict__, "upstream_historiansim_commit": UPSTREAM_REV,
        "sources": ["simulated; no plant data"]}, indent=2, default=str) + "\n", encoding="utf-8")
    return out / "historian.csv"


def _events(case: Case, truth: pd.DataFrame) -> pd.DataFrame:
    def ts(d):
        return (START + pd.Timedelta(days=d)).isoformat()

    rows = [{"asset": "E-310", "code": "fouling_tube", "start": ts(case.e310_foul[0]),
             "end": ts(case.e310_clean_day or truth["day"].iloc[-1]), "kind": "fault"},
            {"asset": "E-301", "code": "fouling_shell", "start": ts(case.e301_foul[0]), "end": ts(truth["day"].iloc[-1]), "kind": "fault"}]
    if case.e310_clean_day is not None:
        rows.append({"asset": "E-310", "code": "cleaning", "start": ts(case.e310_clean_day), "end": ts(case.e310_clean_day + 0.05), "kind": "event"})
        rows.append({"asset": "E-310", "code": "fouling_tube", "start": ts(case.e310_clean_day), "end": ts(truth["day"].iloc[-1]), "kind": "fault"})
    if case.bypass:
        rows.append({"asset": "E-301", "code": "bypass_leak", "start": ts(case.bypass[0]), "end": ts(case.bypass[1]), "kind": "fault"})
    limited = truth.loc[truth["cw_limited_E-310"], "day"]
    if len(limited):
        rows.append({"asset": "E-310", "code": "cw_limited", "start": ts(limited.min()), "end": ts(limited.max()), "kind": "fault"})
    if case.cw_warm:
        rows.append({"asset": "E-310", "code": "cw_warm", "start": ts(case.cw_warm[0]), "end": ts(case.cw_warm[1]), "kind": "decoy" if not len(limited) else "cause"})
    if case.tc_drift:
        rows.append({"asset": "E-301", "code": "instrument", "start": ts(case.tc_drift[0]), "end": ts(case.tc_drift[1]), "kind": "decoy", "tag": "TI-304"})
    if case.rate_cut:
        rows.append({"asset": "both", "code": "rate_cut", "start": ts(case.rate_cut[0]), "end": ts(case.rate_cut[1]), "kind": "decoy"})
    return pd.DataFrame(rows)
