"""P&ID capital checklist for heat exchangers, in default priority order.

key: (title, why it helps, finding codes it addresses). Items tied to a problem this
audit measured are ranked above the rest by its annual cost.
"""
from __future__ import annotations

from .common import date_window

CATALOG: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "missing_temperature": (
        "Temperature transmitters on every nozzle",
        "Without all four temperatures, U and fouling cannot be calculated.",
        ("instrument",),
    ),
    "missing_flow": (
        "Flow measurement on the second side",
        "A flow on both sides lets the heat balance check the readings before fouling is blamed.",
        ("instrument",),
    ),
    "dp_transmitters": (
        "Differential pressure transmitters on both sides",
        "ΔP tells which side is fouling, so the right side is cleaned.",
        ("fouling",),
    ),
    "spare_exchanger": (
        "Spare or parallel shell with isolation valves",
        "Lets the exchanger be cleaned without a shutdown or a rate cut.",
        ("fouling", "fouling_tube", "fouling_shell"),
    ),
    "online_cleaning": (
        "Online tube cleaning (ball or brush-and-basket system)",
        "Keeps cooling-water tubes clean while running, holding U near clean.",
        ("fouling_tube", "cw_limited"),
    ),
    "cw_treatment": (
        "Cooling water side-stream filtration and treatment",
        "Slows scale and biofouling on the cooling-water side.",
        ("fouling_tube", "cw_limited"),
    ),
    "tight_shutoff_bypass": (
        "Tight-shutoff bypass valve, or a block valve in the bypass",
        "Stops flow leaking around the bundle when the bypass is meant to be closed.",
        ("bypass_leak", "step_change"),
    ),
    "added_area": (
        "Added area or enhanced tubes for a chronically limiting service",
        "Restores margin where the exchanger limits rate in warm weather even when clean.",
        ("cw_limited",),
    ),
}

LABELS = {"fouling_tube": "tube-side fouling", "fouling_shell": "shell-side fouling", "fouling": "fouling",
          "bypass_leak": "bypass leakage", "cw_limited": "cooling-water limit", "step_change": "sudden U loss"}


def _pair(readings, key):
    v = readings.get(key) or {}
    a, n = v.get("actual"), v.get("normal")
    return (a, n) if isinstance(a, (int, float)) else (None, None)


def reason_for(key: str, support: dict) -> str | None:
    r = support.get("readings") or {}
    asset = support.get("asset")
    window = date_window(support.get("start"), support.get("end"))
    rf, _ = _pair(r, "rf")
    if key in ("spare_exchanger", "dp_transmitters") and rf is not None and support.get("code", "").startswith("fouling"):
        return f"{asset} reached a fouling resistance of {rf:.4f} {window}, so it will need cleaning again."
    if key in ("online_cleaning", "cw_treatment") and support.get("code") in ("fouling_tube", "cw_limited"):
        hours = r.get("limited_hours")
        if hours:
            return f"{asset} was cooling-water limited for {hours:.0f} h {window}, with tube-side fouling contributing."
        if rf is not None:
            return f"{asset}'s cooling-water side fouled to {rf:.4f} {window}."
    if key == "tight_shutoff_bypass" and support.get("code") in ("bypass_leak", "step_change"):
        u, un = _pair(r, "u")
        if u and un:
            return f"{asset}'s U fell from {un:.0f} to {u:.0f} {window} with flow going around the bundle."
    if key == "added_area" and r.get("limited_hours"):
        return f"{asset} could not hold its outlet for {r['limited_hours']:.0f} h {window}."
    if key in ("missing_temperature", "missing_flow") and support.get("code") == "instrument":
        return f"The {asset} heat balance stopped closing {window}, and a second check would have pinned the bad reading."
    return None
