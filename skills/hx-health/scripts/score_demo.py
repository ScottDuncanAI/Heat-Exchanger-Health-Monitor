#!/usr/bin/env python3
"""Score a frozen audit of the simulated exchangers against the answer key.

Run the audit first, without opening truth/. Then:
    python score_demo.py <demo folder> <audit folder> [--forecast-day 40]

The forecast test re-runs the audit on the first N days only and compares the date each
exchanger's fouling trend reaches its design allowance with the true date.
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hx_health.cli import audit  # noqa: E402

FAMILY = {"fouling_tube": "fouling", "fouling_shell": "fouling", "fouling": "fouling"}


def _overlap(a0, a1, b0, b1):
    return max(pd.Timestamp(a0), pd.Timestamp(b0)) <= min(pd.Timestamp(a1), pd.Timestamp(b1))


def score(demo: Path, out: Path, config: Path | None, forecast_day: int | None) -> dict:
    events = pd.read_csv(demo / "truth" / "events.csv")
    truth = pd.read_parquet(demo / "truth" / "hourly_truth.parquet")
    truth["timestamp"] = pd.to_datetime(truth["timestamp"], utc=True)
    findings = pd.read_csv(out / "findings.csv")
    intervals = pd.read_parquet(out / "interval_results.parquet")
    rows, result = [], {}
    act = findings[findings["status"].isin(["quantified", "lead"])]
    for _, e in events[events["kind"] == "fault"].iterrows():
        fam = FAMILY.get(e["code"], e["code"])
        hit = act[(act["asset"] == e["asset"]) & (act["code"].map(lambda c: FAMILY.get(c, c)) == fam)
                  & act.apply(lambda r: _overlap(r["start"], r["end"], e["start"], e["end"]), axis=1)]
        row = {"asset": e["asset"], "event": e["code"], "true_window": f"{e['start'][:10]} to {e['end'][:10]}",
               "found": bool(len(hit)), "found_code": ",".join(sorted(set(hit["code"]))) if len(hit) else ""}
        if len(hit) and e["code"] in ("fouling_tube", "fouling_shell", "bypass_leak"):
            col = f"{'bypass' if e['code'] == 'bypass_leak' else 'fouling'}_loss_{e['asset']}_mmbtu_h"
            if col in truth:
                f = hit.iloc[0]
                win = truth["timestamp"].between(pd.Timestamp(f["start"]), pd.Timestamp(f["end"]))
                true_e = float(truth.loc[win, col].sum())
                row.update(estimated_mmbtu=round(float(f["energy"]), 1), true_mmbtu=round(true_e, 1),
                           error_pct=round(100 * (f["energy"] / true_e - 1), 1) if true_e else None)
        rows.append(row)
    result["faults"] = rows
    decoys = []
    for _, e in events[events["kind"] == "decoy"].iterrows():
        valued = findings[(findings["status"] == "quantified") & findings["cost"].notna()
                          & findings.apply(lambda r: _overlap(r["start"], r["end"], e["start"], e["end"]), axis=1)
                          & findings["code"].isin(["instrument", "normal"])]
        item = {"decoy": e["code"], "window": f"{e['start'][:10]} to {e['end'][:10]}", "valued_as_saving": bool(len(valued))}
        if e["code"] == "instrument":
            inst = findings[(findings["code"] == "instrument") & (findings["asset"] == e["asset"])]
            named = [json.loads(r).get("suspect", {}).get("tag") for r in inst["readings"]]
            item["flagged"] = bool(len(inst))
            item["named_tag"] = ", ".join(t for t in named if t) or None
            item["correct_tag"] = e.get("tag") in named
        decoys.append(item)
    result["decoys"] = decoys
    # Rf accuracy on usable intervals, by exchanger
    rf = []
    for a in intervals["asset"].unique():
        d = intervals[(intervals["asset"] == a) & intervals["usable"]][["timestamp", "rf"]].copy()
        d["timestamp"] = pd.to_datetime(d["timestamp"], utc=True)
        m = d.merge(truth[["timestamp", f"rf_{a}"]], on="timestamp")
        big = m[m[f"rf_{a}"] > 0.0008]
        rf.append({"asset": a, "intervals": int(len(m)),
                   "median_abs_error": float(np.median(np.abs(m["rf"] - m[f"rf_{a}"]))),
                   "median_pct_error_when_rf_above_0.0008": round(float(100 * np.median((big["rf"] - big[f"rf_{a}"]) / big[f"rf_{a}"])), 1) if len(big) else None})
    result["rf_accuracy"] = rf
    # Detection lag: days from the true Rf passing 25% of the design allowance to the finding's start
    cfg = json.loads(config.read_text(encoding="utf-8")) if config else {"exchangers": []}
    lags = []
    for x in cfg["exchangers"]:
        a, design = x["id"], x.get("rf_design")
        if not design:
            continue
        foul = findings[(findings["asset"] == a) & findings["code"].str.startswith("fouling")]
        for _, e in events[(events["asset"] == a) & events["code"].str.startswith("fouling")].iterrows():
            seg = truth[truth["timestamp"].between(pd.Timestamp(e["start"]), pd.Timestamp(e["end"]))]
            crossed = seg.loc[seg[f"rf_{a}"] >= 0.25 * design, "timestamp"]
            if not len(crossed):
                continue
            match = foul[foul.apply(lambda r: _overlap(r["start"], r["end"], e["start"], e["end"]), axis=1)]
            lag = (pd.Timestamp(match["start"].min()) - crossed.iloc[0]).total_seconds() / 86400 if len(match) else None
            lags.append({"asset": a, "cycle_start": e["start"][:10], "lag_days": round(lag, 1) if lag is not None else None})
    result["detection_lag"] = lags
    if forecast_day and config:
        result["forecast"] = forecast(demo, config, forecast_day, truth)
    return result


def forecast(demo: Path, config: Path, day: int, truth: pd.DataFrame) -> list[dict]:
    data = pd.read_csv(demo / "historian.csv")
    cut = pd.to_datetime(data["timestamp"], utc=True)
    data = data[cut < cut.iloc[0] + pd.Timedelta(days=day)]
    cfg = json.loads(config.read_text(encoding="utf-8"))
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "first_days.csv"
        data.to_csv(src, index=False)
        _, summary = audit(src, config, Path(tmp) / "audit")
    for x, s in zip(cfg["exchangers"], summary["exchangers"]):
        f = s.get("forecast") or {}
        a, design = x["id"], x.get("rf_design")
        hit = truth.loc[truth[f"rf_{a}"] >= design, "timestamp"] if design else []
        true_date = hit.iloc[0] if len(hit) else None
        pred = pd.Timestamp(f["limit_date"]) if f.get("limit_date") else None
        out.append({"asset": a, "forecast_made_on_day": day, "predicted": str(pred.date()) if pred is not None else None,
                    "true": str(true_date.date()) if true_date is not None else None,
                    "error_days": round((pred - true_date).total_seconds() / 86400, 1) if pred is not None and true_date is not None else None})
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("demo", type=Path)
    p.add_argument("audit", type=Path)
    p.add_argument("--config", type=Path, default=Path(__file__).resolve().parent.parent / "references" / "demo-config.json")
    p.add_argument("--forecast-day", type=int)
    a = p.parse_args()
    print(json.dumps(score(a.demo, a.audit, a.config, a.forecast_day), indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
