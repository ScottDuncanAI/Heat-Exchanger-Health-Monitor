"""Command line for the Heat Exchanger Health Monitor."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

from . import __version__
from .analysis import ROLES, analyze_exchanger, validate_exchanger
from .capital import recommendations, validate
from .common import economics, findings_frame, fmt, money, short_window
from .dataio import read_export, tag_spec
from .report import chart, esc, write_outputs

META = {
    "title": "Heat Exchanger Health", "eyebrow": "Equipment performance", "file": "hx_health_report.html",
    "hero_label": "Cost of lost heat transfer per year", "energy_label": "Lost duty, MMBtu", "energy_unit": "MMBtu",
    "equipment": "exchangers", "summary_title": "Health by exchanger", "verify_codes": ["instrument"],
    "method_html": (
        "<p>Duty from each side (m·cp·ΔT) and the heat balance between them. U from duty, area and LMTD with the F "
        "correction for the shell and tube pass arrangement. Clean U predicted at each interval's flows from a "
        "Wilson-plot model fitted on the healthy period (1/U = a + b/m<sub>tube</sub><sup>n</sup> + c/m<sub>shell</sub><sup>n</sup>). "
        "Fouling resistance Rf = 1/U − 1/U<sub>clean</sub>. Lost duty from ε-NTU at the same inlet temperatures and flows, "
        "clean against actual U. Intervals are excluded when data are missing, inlets are unsteady, F is below 0.75, the "
        "heat balance does not close, or flows are more than 30% outside the healthy range.</p>"),
}


def load_config(path: Path) -> dict:
    config = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(config, dict) or not isinstance(config.get("exchangers"), list) or not config["exchangers"]:
        raise ValueError("The config needs an exchangers list. See references/configuration.md.")
    ids = [x.get("id") for x in config["exchangers"]]
    if len(set(ids)) != len(ids) or not all(isinstance(i, str) and i for i in ids):
        raise ValueError("Each exchanger needs a unique id, such as E-301.")
    for x in config["exchangers"]:
        validate_exchanger(x)
    validate(config.get("pid_review"))
    economics(config)
    return config


def columns(config: dict) -> dict:
    cols = {}
    for x in config["exchangers"]:
        for role, entry in x["tags"].items():
            cols[f"{x['id']}.{role}"] = tag_spec(entry, role, ROLES[role][0])
    return cols


def _summary_table(statuses: list[dict], frames: dict, findings: pd.DataFrame, currency) -> str:
    rows = []
    for s in statuses:
        df = frames[s["id"]]
        recent = df[df["usable"] & (df["day"] >= df.loc[df["usable"], "day"].max() - 7)] if df["usable"].any() else df.iloc[0:0]
        u, uc, rf = recent["u"].median(), recent["u_clean"].median(), recent["rf"].median()
        dps = [f"{side} {100 * (recent[f'{side}_dp_ratio'].median() - 1):+.0f}%" for side in ("tube", "shell") if f"{side}_dp_ratio" in recent and recent[f"{side}_dp_ratio"].notna().any()]
        mine = findings[(findings["asset"] == s["id"]) & findings["status"].isin(["quantified", "lead"])] if not findings.empty else findings
        verdict = ", ".join(sorted(set(mine["title"]))) if len(mine) else "No problem found"
        f = s.get("forecast") or {}
        outlook = []
        if f.get("limit_day") is not None and f["limit_day"] <= f.get("now_day", 0) + 0.5:
            outlook.append("past design allowance")
        elif f.get("limit_date") is not None:
            outlook.append(f"reaches design allowance {f['limit_date']:%b} {f['limit_date'].day}, {f['limit_date'].year}")
        elif f.get("levels_off_at") is not None:
            outlook.append(f"levelling off near {f['levels_off_at']:.4f}")
        if f.get("cleaning"):
            c = f["cleaning"]["date"]
            outlook.append(f"lowest-cost cleaning {c:%b} {c.day}, {c.year}")
        rows.append(f"<tr><th scope='row'>{esc(s['id'])}</th><td>{esc(s.get('service') or '')}</td>"
                    f"<td>{fmt(u, 0)} / {fmt(uc, 0)}</td><td>{fmt(rf, 4)}</td><td>{esc(', '.join(dps) or 'No ΔP')}</td>"
                    f"<td>{esc(verdict)}</td><td>{esc('; '.join(outlook) or 'No forecast')}</td>"
                    f"<td>{fmt(100 * s['usable_hours'] / s['hours'], 0)}%</td></tr>")
    return ("<table><thead><tr><th>Exchanger</th><th>Service</th><th>U now / clean, Btu/h·ft²·°F</th><th>Rf now</th>"
            "<th>ΔP change at same flow</th><th>Findings</th><th>Outlook</th><th>Usable data</th></tr></thead><tbody>"
            + "".join(rows) + "</tbody></table><p class='quiet'>Last 7 days of usable data. Rf in h·ft²·°F/Btu, relative to the healthy period.</p>")


def _charts(frames: dict, findings: pd.DataFrame) -> list[str]:
    out, n = [], 0
    for a, df in frames.items():
        d = df.copy()
        d["rf_usable"] = d["rf"].where(d["usable"])
        cleans = [] if findings.empty else [
            ((pd.Timestamp(r["start"]) - d["timestamp"].iloc[0]).total_seconds() / 86400, "cleaning")
            for _, r in findings[(findings["asset"] == a) & (findings["code"] == "cleaning")].iterrows()]
        out.append(chart(d, "timestamp", [("rf_usable", "Rf, usable intervals"), ("rf_trend", "Fouling trend")],
                         f"{a}: fouling resistance", "h·ft²·°F/Btu", n, marks=cleans)); n += 1
        d["u_usable"] = d["u"].where(d["usable"])
        out.append(chart(d, "timestamp", [("u_usable", "U actual"), ("u_clean", "U clean at today's flows")],
                         f"{a}: overall heat transfer coefficient", "Btu/h·ft²·°F", n)); n += 1
        d["closure_pct"] = 100 * d["closure"]
        out.append(chart(d, "timestamp", [("closure_pct", "Hot minus cold duty")], f"{a}: heat balance closure", "%", n)); n += 1
        if "cw_valve" in d:
            out.append(chart(d, "timestamp", [("cw_valve", "Cooling water valve"), ("hot_out_temp", "Hot outlet")],
                             f"{a}: cooling water valve and outlet temperature", "% or °F", n)); n += 1
    return out


def audit(source: Path, config_path: Path, out: Path) -> tuple[Path, dict]:
    config = load_config(config_path)
    data = read_export(source, config, columns(config))
    frames, rows, statuses = {}, [], []
    for x in config["exchangers"]:
        frame, f, status = analyze_exchanger(data, x, config)
        frames[x["id"]], statuses = frame, statuses + [status]
        rows += f
    findings = findings_frame(rows)
    eco = economics(config)
    valued = findings[(findings["status"] == "quantified") & findings["cost"].notna()] if not findings.empty else findings
    total = lambda c: float(pd.to_numeric(valued[c], errors="coerce").sum()) if len(valued) and pd.to_numeric(valued[c], errors="coerce").notna().any() else None
    summary = {"start": data["timestamp"].iloc[0], "end": data["timestamp"].iloc[-1], "currency": eco["currency"],
               "annual_hours": eco["annual_hours"], "energy": total("energy"), "cost": total("cost"), "co2_t": total("co2_t"),
               "annual_energy": total("annual_energy"), "annual_cost": total("annual_cost"), "annual_co2_t": total("annual_co2_t"),
               "exchangers": [{k: v for k, v in s.items() if k != "forecast"} | {"forecast": _forecast_json(s.get("forecast"))} for s in statuses]}
    capital = recommendations(config.get("pid_review"), findings)
    digest = hashlib.sha256(Path(source).read_bytes()).hexdigest()
    record = {"schema_version": 1, "software_version": __version__, "input_name": Path(source).name,
              "input_sha256": digest, "input_rows": len(data), "configuration": config}
    intervals = pd.concat(frames.values(), ignore_index=True)
    path = write_outputs(out, META, intervals, findings, summary, capital,
                         _summary_table(statuses, frames, findings, eco["currency"]), _charts(frames, findings), record)
    return path, summary


def _forecast_json(f):
    if not f:
        return None
    out = {k: (str(v) if isinstance(v, pd.Timestamp) else v) for k, v in f.items() if k != "cleaning"}
    if f.get("cleaning"):
        out["cleaning"] = {k: (str(v) if isinstance(v, pd.Timestamp) else v) for k, v in f["cleaning"].items()}
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hx-health", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sim = sub.add_parser("simulate", help="Generate the simulated two-exchanger historian export and its answer key.")
    sim.add_argument("--out", required=True, type=Path)
    sim.add_argument("--seed", type=int, default=7)
    sim.add_argument("--days", type=int)
    run = sub.add_parser("audit", help="Audit a historian export.")
    run.add_argument("input", type=Path)
    run.add_argument("--config", required=True, type=Path)
    run.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "simulate":
            from .simulation import generate
            print(f"Simulated historian export: {generate(args.out, seed=args.seed, days=args.days)}")
        else:
            path, s = audit(args.input, args.config, args.out)
            print(f"Report: {path}")
            cur = s.get("currency")
            print("Valued lost duty: " + " | ".join([
                f"{fmt(s.get('energy'))} MMBtu in period", f"{money(cur, s.get('cost')) or 'cost not valued'} in period",
                f"{money(cur, s.get('annual_cost')) or 'no annual scenario'} per year"]))
    except (ValueError, OSError, KeyError) as exc:
        parser.exit(2, f"hx-health: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
