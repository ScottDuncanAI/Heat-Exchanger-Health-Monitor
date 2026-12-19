"""Root cause and corrective action for each finding, quoting the readings that define it.

Every sentence names the site's own tag and the one or two numbers that matter, against
their normal value. No generic advice.
"""
from __future__ import annotations

import json

import pandas as pd

from .common import date_window, num

ROLE_WORDS = {"hot_flow": "hot-side flow", "cold_flow": "cold-side flow", "cold_in_temp": "cold inlet temperature",
              "hot_in_temp": "hot inlet temperature"}


def _r(row):
    try:
        return json.loads(row["readings"]) if isinstance(row.get("readings"), str) else (row.get("readings") or {})
    except ValueError:
        return {}


def _v(r, key, field="actual"):
    v = r.get(key)
    return num(v.get(field)) if isinstance(v, dict) else None


def _day(text):
    d = pd.Timestamp(text)
    return f"{d:%b} {d.day}, {d.year}"


def _rf(v):
    return f"{v:.4f}" if v is not None else "n/a"


def describe(row: dict, x: dict, tags: dict, same_meter: bool, currency: str | None = None) -> tuple[str, str]:
    r = _r(row)
    a = x["id"]
    when = date_window(row.get("start"), row.get("end"))
    code = row["code"]
    if code.startswith("fouling"):
        rf, design = _v(r, "rf"), _v(r, "rf_design")
        u, uc = _v(r, "u"), _v(r, "u", "normal")
        parts = [f"Fouling resistance reached {_rf(rf)} h·ft²·°F/Btu"]
        if design:
            parts[0] += f", {100 * rf / design:.0f}% of the {design:.4f} design allowance"
        if u and uc:
            parts.append(f"U is {u:.0f} against a clean {uc:.0f} Btu/h·ft²·°F at today's flows")
        side = code.split("_")[1] if "_" in code else None
        dp = _v(r, f"{side}_dp_change_pct") if side else None
        if side and dp is not None:
            dp_tag = tags.get(f"{side}_dp")
            parts.append(f"{side}-side ΔP{f' ({dp_tag})' if dp_tag else ''} is up {dp:.0f}% at the same flow")
        root = ". ".join(s[0].upper() + s[1:] for s in parts) + "."
        where = f"the {side} side of {a}" if side else a
        if r.get("cleaned_on"):
            rate = num(r.get("rate_per_day"))
            pace = f" Fouling built at about {rate:.6f} per day; use that pace to plan the next cleaning." if rate else ""
            return root, f"Cleaned on {_day(r['cleaned_on'])}. No action for this cycle.{pace}"
        past = rf is not None and design and rf >= design
        action = f"Plan a cleaning of {where}" + (". It is already past the design allowance" if past else "")
        best = r.get("best_cleaning_date")
        wait = num(r.get("wait_30_days_cost"))
        if best:
            action += f". Lowest-cost cleaning date: {_day(best)}"
            if wait:
                action += f"; each further 30 days costs about {currency + ' ' if currency else ''}{wait:,.0f} in lost recovery"
        elif r.get("forecast_limit_date") and not past:
            action += f" before {_day(r['forecast_limit_date'])}, when the trend reaches the design allowance"
        if not side:
            action += ". No ΔP reading identifies the fouled side: inspect both sides, or add a ΔP transmitter"
        return root, action + "."
    if code in ("bypass_leak", "step_change"):
        u, un = _v(r, "u"), _v(r, "u", "normal")
        drop = f"U fell from {un:.0f} to {u:.0f} Btu/h·ft²·°F" if u and un else "U fell"
        side = r.get("bypass_side")
        dp = _v(r, f"{side}_dp_change_pct") if side else None
        root = f"{drop} {when}"
        if dp is not None:
            root += f" while {side}-side ΔP fell {abs(dp):.0f}% at the same metered flow"
        root += ". Part of the flow went around the bundle." if code == "bypass_leak" else ". ΔP did not rise, so this is not fouling."
        pos = _v(r, "bypass_position")
        valve = tags.get("bypass_valve")
        if valve:
            action = f"Check bypass {valve} for passing; it read {pos:.0f}% open, so leakage through the seat is likely." if pos is not None and pos < 5 \
                else f"Check why bypass {valve} was open ({pos:.0f}%)." if pos is not None else f"Check bypass {valve} for passing."
        else:
            action = f"Check any bypass around {a} for passing, and the pass partition and baffles for leakage at the next opening."
        if code == "step_change" and dp is None:
            action = f"Check {a} for a bypass, a flow maldistribution or a shifted temperature reading on {', '.join(t for t in (tags.get('hot_out_temp'), tags.get('cold_out_temp')) if t)}."
        return root, action
    if code == "cw_limited":
        valve = tags.get("cw_valve") or "the cooling water valve"
        out_tag = tags.get("hot_out_temp") or "the outlet"
        outlet, lim = _v(r, "outlet"), _v(r, "outlet", "normal")
        supply, supply_n = _v(r, "supply"), _v(r, "supply", "normal")
        hours = num(r.get("limited_hours")) or 0
        root = f"{valve} was fully open for {hours:.0f} h {when} while {out_tag} ran at {outlet:.1f} °F against a {lim:g} °F limit."
        extra = []
        if supply is not None and supply_n is not None and supply - supply_n > 2:
            extra.append(f"CW supply ({tags.get('cold_in_temp')}) averaged {supply:.1f} °F against {supply_n:.1f} °F in the healthy period")
        rf = _v(r, "rf")
        if rf is not None and rf > 0:
            extra.append(f"fouling resistance was {_rf(rf)}")
        if extra:
            sentence = " and ".join(extra)
            root += " " + sentence[0].upper() + sentence[1:] + "."
        action = f"Clean {a} before the next warm spell"
        if supply is not None and supply_n is not None and supply - supply_n > 2:
            action += f", and ask utilities why CW supply ran {supply - supply_n:.0f} °F warm (tower fans, header pressure)"
        return root, action + f". Confirm {valve} strokes fully open."
    if code == "instrument":
        c, cn = _v(r, "closure_pct"), _v(r, "closure_pct", "normal")
        sus = r.get("suspect") or {}
        root = f"Heat balance closure moved from {cn:+.1f}% to {c:+.1f}% {when}" if c is not None and cn is not None else f"The heat balance stopped closing {when}"
        root += ": the hot side now shows " + ("more" if c and c > (cn or 0) else "less") + " duty than the cold side."
        if same_meter:
            root += f" Both sides use {tags.get('hot_flow')}, so a temperature reading is the cause."
        tag = sus.get("tag")
        if tag and sus.get("shift") is not None and sus.get("clear"):
            unit = "°F" if sus.get("unit") == "degF" else "lb/h"
            err = -float(sus["shift"])
            root += (f" Correcting {tag} by {-err:+.1f} {unit} is the only single fix that closes the balance and keeps fouling on its trend,"
                     f" so {tag} is reading about {abs(err):.1f} {unit} {'high' if err > 0 else 'low'}.")
            action = f"Verify {tag} against a test thermometer before trusting U or duty for {a}. No fouling or cost is counted while closure is off."
        else:
            names = ", ".join(t for t in (tags.get(k) for k in ("hot_in_temp", "hot_out_temp", "cold_in_temp", "cold_out_temp")) if t)
            action = f"Check {names} against test instruments. No fouling or cost is counted while closure is off."
        return root, action
    if code == "cleaning":
        before, after = _v(r, "rf_before"), _v(r, "rf_after")
        return (f"Fouling resistance fell from {_rf(before)} to {_rf(after)} {when}. {a} was cleaned or its flow changed.",
                "None. The fouling trend restarts from this date.")
    if code == "normal":
        role = r.get("role")
        v = r.get(role) or {}
        act, ref = num(v.get("actual")), num(v.get("normal"))
        name = tags.get(role) or ROLE_WORDS.get(role, role)
        off = num((r.get("rf_vs_trend") or {}).get("actual"))
        if v.get("unit") == "lb/h" and act and ref:
            change = f"{name} ran {100 * (act / ref - 1):+.0f}% from normal"
        else:
            change = f"{name} averaged {act:.1f} °F against {ref:.1f} °F in the healthy period" if act is not None and ref is not None else f"{name} changed"
        return (f"{change} {when}. Fouling resistance stayed on its trend.",
                "None. Listed so the change is not mistaken for a performance problem.")
    if code == "unsupported":
        hours = num(r.get("hours")) or 0
        return (f"{hours:.0f} h had flows more than 30% outside the healthy range, so clean U could not be predicted.",
                f"Add a healthy period that covers these flows to judge {a} at these rates.")
    return "Not established from the available readings.", "Review the period with operations."
