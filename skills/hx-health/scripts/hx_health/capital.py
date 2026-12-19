"""Capital improvements from a P&ID review, ranked by the problems this audit measured.

Claude reviews the drawings and records each checklist item as present, not_shown or
unclear in the configuration's ``pid_review``. Only not_shown items become
recommendations. The module never invents a savings percentage: the only money shown
is a loss this audit measured in the historian data.
"""
from __future__ import annotations

import json
from typing import Any

import pandas as pd

from .catalog import CATALOG, reason_for

STATUSES = ("present", "not_shown", "unclear")


def validate(review: Any) -> dict | None:
    if review is None:
        return None
    if not isinstance(review, dict) or not isinstance(review.get("items", {}), dict):
        raise ValueError("pid_review must be an object with an items object keyed by checklist item.")
    for key, entry in review.get("items", {}).items():
        if key not in CATALOG:
            raise ValueError(f"Unknown pid_review item {key!r}. Valid items: {', '.join(CATALOG)}.")
        if not isinstance(entry, dict) or entry.get("status") not in STATUSES:
            raise ValueError(f"pid_review item {key!r} needs a status of {', '.join(STATUSES)}.")
        assets = entry.get("assets")
        if assets is not None and not (isinstance(assets, list) and all(isinstance(a, str) for a in assets)):
            raise ValueError(f"pid_review item {key!r}: assets must be a list of equipment tags.")
    extra = review.get("additional", [])
    if not isinstance(extra, list) or not all(isinstance(e, dict) and str(e.get("title", "")).strip() for e in extra):
        raise ValueError("pid_review.additional must be a list of objects with a title.")
    return review


def _support(codes: tuple[str, ...], assets: list[str] | None, findings: pd.DataFrame) -> dict | None:
    if findings is None or findings.empty or not codes:
        return None
    rows = findings[findings["code"].isin(codes) & findings["status"].isin(["quantified", "lead"])]
    if assets:
        rows = rows[rows["asset"].isin(assets)]
    if rows.empty:
        return None

    def total(column):
        values = pd.to_numeric(rows.loc[rows["status"] == "quantified", column], errors="coerce")
        s = values.sum(min_count=1)
        return None if pd.isna(s) else float(s)

    lead = rows.assign(_c=pd.to_numeric(rows["annual_cost"], errors="coerce")).sort_values("_c", ascending=False, na_position="last").iloc[0]
    try:
        readings = json.loads(lead["readings"]) if isinstance(lead.get("readings"), str) else {}
    except ValueError:
        readings = {}
    return {"ids": sorted(f"{a}|{c}|{s}" for a, c, s in zip(rows["asset"], rows["code"], rows["start"])),
            "codes": sorted(set(rows["code"])), "asset": lead.get("asset"), "code": lead.get("code"),
            "start": lead.get("start"), "end": lead.get("end"), "readings": readings,
            "annual_cost": total("annual_cost"), "cost": total("cost"),
            "annual_energy": total("annual_energy"), "energy": total("energy")}


def recommendations(review: dict | None, findings: pd.DataFrame) -> dict:
    if not review:
        return {"reviewed": False, "source": None, "recommend": [], "unclear": [], "present": []}
    recommend, unclear, present = [], [], []
    for key, (title, why, codes) in CATALOG.items():
        entry = review.get("items", {}).get(key)
        if entry is None:
            continue
        assets = entry.get("assets")
        label = title + (f" ({', '.join(assets)})" if assets else "")
        note = entry.get("evidence") or entry.get("note")
        if entry["status"] == "present":
            present.append({"key": key, "title": label, "evidence": note})
        elif entry["status"] == "unclear":
            unclear.append({"key": key, "title": label, "evidence": note})
        else:
            recommend.append({"key": key, "title": label, "why": why, "evidence": note,
                              "audit_support": _support(codes, assets, findings)})
    for e in review.get("additional", []):
        recommend.append({"key": "additional", "title": e["title"].strip(), "why": e.get("why"),
                          "evidence": e.get("evidence"), "audit_support": None})
    order = {id(r): i for i, r in enumerate(recommend)}

    def rank(r):
        s = r["audit_support"]
        if s is None:
            return (2, 0, order[id(r)])
        size = next((s[k] for k in ("annual_cost", "cost", "annual_energy", "energy") if s.get(k) is not None), None)
        return (0, -size, order[id(r)]) if size is not None else (1, 0, order[id(r)])

    recommend.sort(key=rank)
    for i, r in enumerate(recommend, 1):
        r["priority"] = i
    return {"reviewed": True, "source": review.get("source"), "recommend": recommend,
            "unclear": unclear, "present": present}


def grounded_reason(key: str, support: dict | None) -> str | None:
    """One sentence tying an upgrade to the readings of the problem it addresses."""
    if not support:
        return None
    return reason_for(key, support)
