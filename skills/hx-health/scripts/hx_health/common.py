"""Small shared helpers: formatting, robust statistics, event windows and annual scenarios."""
from __future__ import annotations

import json
import math
from typing import Any, Iterable

import numpy as np
import pandas as pd

STATUSES = ("quantified", "lead", "normal", "excluded")
FINDING_COLUMNS = (
    "asset", "code", "title", "status", "confidence", "start", "end", "hours",
    "energy", "energy_unit", "cost", "co2_t", "annual_energy", "annual_cost", "annual_co2_t",
    "uncertainty", "root_cause", "action", "readings", "alternative", "evidence", "linked_to",
)


def fmt(value: Any, places: int = 1) -> str:
    try:
        num = float(value)
        if math.isfinite(num):
            return f"{num:,.{places}f}"
    except (TypeError, ValueError):
        pass
    return "Not estimated"


def num(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def money(currency: str | None, value: Any) -> str | None:
    text = fmt(value, 0)
    return f"{currency} {text}" if currency and text != "Not estimated" else None


def robust_sigma(values: Iterable[float], floor: float = 0.0) -> float:
    a = np.asarray(list(values) if not isinstance(values, (np.ndarray, pd.Series)) else values, dtype=float)
    a = a[np.isfinite(a)]
    if a.size < 3:
        return floor
    return max(float(1.4826 * np.median(np.abs(a - np.median(a)))), floor)


def median(values) -> float | None:
    a = np.asarray(values, dtype=float)
    a = a[np.isfinite(a)]
    return float(np.median(a)) if a.size else None


def segments(flag: pd.Series, times: pd.Series, *, min_hours: float = 0.0,
             merge_hours: float = 0.0) -> list[tuple[int, int]]:
    """Index ranges [i, j] (inclusive) where ``flag`` is True, merged across short gaps."""
    f = flag.fillna(False).to_numpy(bool)
    t = pd.to_datetime(times).reset_index(drop=True)
    runs, start = [], None
    for i, v in enumerate(f):
        if v and start is None:
            start = i
        if not v and start is not None:
            runs.append([start, i - 1])
            start = None
    if start is not None:
        runs.append([start, len(f) - 1])
    merged: list[list[int]] = []
    for r in runs:
        if merged and (t[r[0]] - t[merged[-1][1]]).total_seconds() / 3600 <= merge_hours:
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    return [(a, b) for a, b in merged if (t[b] - t[a]).total_seconds() / 3600 >= min_hours]


def date_window(start: Any, end: Any) -> str:
    a = pd.to_datetime(start, utc=True, errors="coerce")
    b = pd.to_datetime(end, utc=True, errors="coerce")
    if pd.isna(a) or pd.isna(b):
        return "the period"
    if a.date() == b.date():
        return f"on {a:%b} {a.day}"
    return f"from {a:%b} {a.day} to {b:%b} {b.day}"


def short_window(start: Any, end: Any) -> str:
    a = pd.to_datetime(start, utc=True, errors="coerce")
    b = pd.to_datetime(end, utc=True, errors="coerce")
    if pd.isna(a) or pd.isna(b):
        return "Window not available"
    if a.date() == b.date():
        return f"{a:%b} {a.day}, {a.year}, {a:%H:%M} to {b:%H:%M} UTC"
    year = f", {a.year}" if a.year != b.year else ""
    return f"{a:%b} {a.day}{year} to {b:%b} {b.day}, {b.year}"


def finding(**kw) -> dict:
    row = {k: None for k in FINDING_COLUMNS}
    row.update(kw)
    if row["status"] not in STATUSES:
        raise ValueError(f"Unknown finding status {row['status']!r}.")
    if isinstance(row.get("readings"), dict):
        row["readings"] = json.dumps(row["readings"], default=float)
    return row


def findings_frame(rows: list[dict]) -> pd.DataFrame:
    frame = pd.DataFrame(rows, columns=list(FINDING_COLUMNS))
    if frame.empty:
        return frame
    order = {s: i for i, s in enumerate(STATUSES)}
    frame["_o"] = frame["status"].map(order)
    frame["_c"] = -pd.to_numeric(frame["annual_cost"], errors="coerce").fillna(
        pd.to_numeric(frame["cost"], errors="coerce")).fillna(0)
    return frame.sort_values(["_o", "_c", "start"]).drop(columns=["_o", "_c"]).reset_index(drop=True)


def economics(config: dict, key: str = "economics") -> dict:
    """Validated economic inputs. Missing values stay None and the claims that need them are withheld."""
    eco = dict(config.get(key) or {})
    out = {"currency": eco.get("currency") or config.get("currency")}
    for name in ("price", "co2_kg_per_unit", "annual_hours"):
        value = eco.get(name, config.get(name))
        if value is None:
            out[name] = None
            continue
        value = num(value)
        if value is None or value < 0 or (name == "annual_hours" and not 0 < value <= 8784):
            raise ValueError(f"Invalid {key}.{name}; check units and range.")
        out[name] = value
    return out


def value(energy: float | None, eco: dict) -> tuple[float | None, float | None]:
    """Cost and metric tons of CO₂ for an energy quantity, or None where inputs are missing."""
    if energy is None:
        return None, None
    cost = energy * eco["price"] if eco.get("price") is not None else None
    co2 = energy * eco["co2_kg_per_unit"] / 1000 if eco.get("co2_kg_per_unit") is not None else None
    return cost, co2


def annualize(rate_per_hour: float | None, eco: dict) -> dict:
    """Annual scenario from an hourly rate and the user's comparable operating hours."""
    hours = eco.get("annual_hours")
    if rate_per_hour is None or hours is None:
        return {"annual_energy": None, "annual_cost": None, "annual_co2_t": None}
    energy = rate_per_hour * hours
    cost, co2 = value(energy, eco)
    return {"annual_energy": energy, "annual_cost": cost, "annual_co2_t": co2}
