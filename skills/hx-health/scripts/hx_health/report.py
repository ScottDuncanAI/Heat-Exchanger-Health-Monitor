"""Self-contained HTML report in the house layout, plus the CSV, Parquet and JSON outputs.

Fixed order: the annual cost in large type, the headline table, issues to act on (with a
separate list of readings to verify before counting savings), capital improvements in
priority order, the equipment summary, then a collapsed engineering appendix.
"""
from __future__ import annotations

import html
import json
import math
from pathlib import Path
from typing import Any

import pandas as pd

from .capital import grounded_reason
from .common import fmt, money, short_window

COLORS = ("#226e9e", "#a55016", "#25774f", "#6e4594")


def esc(value: Any) -> str:
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return "Not reported"
    return html.escape(str(value), quote=True)


def chart(data: pd.DataFrame, xkey: str, series: list[tuple[str, str]], title: str,
          ylabel: str, number: int, *, xlabel: str = "Hours", marks: list[tuple[float, str]] | None = None) -> str:
    """Inline SVG line chart. Gaps stay gaps; long series are averaged into at most 1,200 points."""
    series = [(k, n) for k, n in series if k in data and pd.to_numeric(data[k], errors="coerce").notna().any()]
    if xkey not in data or not series:
        return ""
    work = data[[xkey] + [k for k, _ in series]].copy()
    if xkey == "timestamp":
        times = pd.to_datetime(work[xkey], utc=True)
        origin = times.min()
        work[xkey] = (times - origin).dt.total_seconds() / 86400
        xlabel = f"Days since {origin:%Y-%m-%d}"
    for k, _ in series:
        work[k] = pd.to_numeric(work[k], errors="coerce")
    if len(work) > 1200:
        block = math.ceil(len(work) / 1200)
        groups = work.groupby(pd.RangeIndex(len(work)) // block)
        work = groups.mean(numeric_only=True)
    width, height, l, t, w, h = 800, 258, 85, 18, 682, 180
    x = work[xkey].to_numpy(float)
    ys = [work[k].to_numpy(float) for k, _ in series]
    finite = pd.Series([v for y in ys for v in y]).replace([math.inf, -math.inf], math.nan).dropna()
    fx = x[pd.notna(x)]
    if finite.empty or not fx.size:
        return ""
    xmin, xmax = float(fx.min()), float(fx.max())
    ymin, ymax = float(finite.min()), float(finite.max())
    dx, dy = (xmax - xmin) or 1, (ymax - ymin) or 1
    out = [f'<section class="chart"><h3>{esc(title)}</h3><div class="legend">']
    for i, (_, label) in enumerate(series):
        out.append(f'<label><input type="checkbox" checked data-series="c{number}-{i}"><i style="background:{COLORS[i % 4]}"></i> {esc(label)}</label>')
    out.append(f'</div><svg viewBox="0 0 {width} {height}" role="img" aria-label="{esc(title)}">')
    for f in (0, .25, .5, .75, 1):
        yy, xx = t + h * (1 - f), l + w * f
        out += [f'<path d="M{l},{yy} h{w}" stroke="#d7dee6" fill="none"/>',
                f'<text x="{l - 8}" y="{yy + 4}" text-anchor="end">{fmt(ymin + dy * f, 3 if dy < 0.05 else 1)}</text>',
                f'<text x="{xx}" y="{t + h + 23}" text-anchor="middle">{fmt(xmin + dx * f, 1)}</text>']
    for pos, label in marks or []:
        if xmin <= pos <= xmax:
            px = l + w * (pos - xmin) / dx
            out.append(f'<path d="M{px:.1f},{t} v{h}" stroke="#9aa7b1" stroke-dasharray="4 3"/>'
                       f'<text x="{px + 4:.1f}" y="{t + 12}" class="mark">{esc(label)}</text>')
    out.append(f'<text x="{l + w / 2}" y="{height - 8}" text-anchor="middle">{esc(xlabel)}</text>')
    out.append(f'<text x="14" y="{t + h / 2}" text-anchor="middle" transform="rotate(-90 14 {t + h / 2})">{esc(ylabel)}</text>')
    for i, ((_, label), y) in enumerate(zip(series, ys)):
        color = COLORS[i % 4]
        cmds, new = [], True
        for a, b in zip(x, y):
            if not (math.isfinite(a) and math.isfinite(b)):
                new = True
                continue
            cmds.append(f'{"M" if new else "L"}{l + w * (a - xmin) / dx:.1f},{t + h * (1 - (b - ymin) / dy):.1f}')
            new = False
        out.append(f'<g id="c{number}-{i}"><path d="{" ".join(cmds)}" fill="none" stroke="{color}" stroke-width="1.6"/></g>')
    out.append("</svg></section>")
    return "".join(out)


def _readings(row) -> dict:
    try:
        return json.loads(row["readings"]) if isinstance(row.get("readings"), str) else {}
    except ValueError:
        return {}


def _impact(row: pd.Series, currency: str | None, unit: str) -> str:
    if row.get("status") != "quantified":
        return "Not valued"
    for key, suffix in (("annual_cost", " / yr"), ("cost", " in period")):
        m = money(currency, row.get(key))
        if m:
            return m + suffix
    for key, suffix in (("annual_energy", f" {unit} / yr"), ("energy", f" {unit} in period")):
        if fmt(row.get(key)) != "Not estimated":
            return fmt(row.get(key)) + suffix
    return _readings(row).get("value_note") or "Not valued"


def _issue(row: pd.Series, currency: str | None, unit: str, i: int) -> str:
    name = row.get("title") or row.get("code")
    if row.get("asset"):
        name = f"{row['asset']}: {name}"
    return f"""<li class="issue">
<div><h3>{esc(name)}</h3><a class="detail-link" href="#evidence-{i}">Evidence</a></div>
<div><span class="field">When</span>{esc(short_window(row.get('start'), row.get('end')))}</div>
<div><span class="field">Likely root cause</span>{esc(row.get('root_cause'))}</div>
<div><span class="field">Corrective action</span>{esc(row.get('action'))}</div>
<div><span class="field">Annual impact</span><span class="impact">{esc(_impact(row, currency, unit))}</span></div></li>"""


def capital_section(capital: dict | None, currency: str | None, equipment: str) -> str:
    head = '<section class="action-plan capital"><h2 id="capital">Capital improvements to consider</h2>'
    if not capital or not capital.get("reviewed"):
        return head + f"<p>No P&amp;IDs were reviewed. Provide the P&amp;IDs for the {esc(equipment)} to screen for missing instruments and upgrades.</p></section>"
    intro = "In priority order. " + (f"From a review of {esc(capital['source'])}. " if capital.get("source") else "")
    intro += ("Upgrades tied to a problem this audit measured come first. Something missing from a drawing may "
              "still exist on site, so confirm each item. Each needs its own feasibility study and cost estimate.")
    items, first = [], {}
    for item in capital.get("recommend", []):
        text = f"<strong>{esc(item['title'])}.</strong>"
        support = item.get("audit_support")
        key = tuple(support["ids"]) if support else None
        reason = grounded_reason(item.get("key", ""), support) if support else None
        if key in first:
            text += f" <em>Addresses the same problem as item {first[key]}; do not add the two.</em>"
        else:
            if reason or item.get("why"):
                text += f" {esc(reason or item['why'])}"
            if support:
                annual = money(currency, support.get("annual_cost"))
                if annual:
                    text += f" <span class='capital-value'>Related loss: {esc(annual)} a year.</span>"
                first[key] = item["priority"]
        if item.get("evidence"):
            text += f" <span class='quiet'>Drawings: {esc(item['evidence'])}</span>"
        items.append(f"<li>{text}</li>")
    body = (f"<ol class='capital-list'>{''.join(items)}</ol>" if items else
            "<p>The drawings already show every item on the checklist.</p>")
    tail = []
    if capital.get("present"):
        tail.append("Already on the drawings: " + ", ".join(esc(i["title"]) for i in capital["present"]) + ".")
    if capital.get("unclear"):
        tail.append("Could not tell from the drawings, check on site: " + ", ".join(esc(i["title"]) for i in capital["unclear"]) + ".")
    return head + f"<p class='quiet'>{intro}</p>{body}" + "".join(f"<p class='quiet'>{x}</p>" for x in tail) + "</section>"


def _card(row: pd.Series, i: int) -> str:
    try:
        readings = json.loads(row["readings"]) if isinstance(row.get("readings"), str) else {}
    except ValueError:
        readings = {}
    def num(x):
        return fmt(x, 4 if abs(x) < 0.05 else 2)

    def plain(x):
        if isinstance(x, bool):
            return "yes" if x else "no"
        if isinstance(x, (int, float)):
            return num(x)
        if isinstance(x, list):
            return ", ".join(plain(y) for y in x if y is not None and not isinstance(y, (dict, list)))
        return str(x)

    lines = []
    for name, v in readings.items():
        label = name.replace("_", " ")
        if v is None or v == [] or v == "":
            continue
        if isinstance(v, dict):
            if any(isinstance(v.get(k), (int, float)) for k in ("actual", "normal")):
                parts = [f"{k} {num(v[k])}" for k in ("actual", "normal") if isinstance(v.get(k), (int, float))]
                lines.append(f"<li>{esc(label)}: {esc(', '.join(parts))} {esc(v.get('unit', ''))}</li>")
            else:
                parts = [f"{k.replace('_', ' ')} {plain(x)}" for k, x in v.items() if x is not None and not isinstance(x, (dict, list))]
                if parts:
                    lines.append(f"<li>{esc(label)}: {esc(', '.join(parts))}</li>")
        else:
            lines.append(f"<li>{esc(label)}: {esc(plain(v))}</li>")
    asset = f"{row['asset']}: " if row.get("asset") else ""
    return f"""<article class="card" id="evidence-{i}"><h3>{esc(asset + str(row.get('title') or row.get('code')))}</h3>
<p><strong>Status:</strong> {esc(row.get('status'))} · <strong>Confidence:</strong> {esc(row.get('confidence'))} · {esc(short_window(row.get('start'), row.get('end')))}</p>
<p><strong>Evidence:</strong> {esc(row.get('evidence'))}</p><ul>{''.join(lines)}</ul>
<p><strong>Rule out:</strong> {esc(row.get('alternative'))}</p></article>"""


CSS = """
body{margin:0;background:#eef2f5;color:#18242b;font:15px/1.5 system-ui,-apple-system,Segoe UI,Arial,sans-serif;padding:2rem 1rem}
main{max-width:1080px;margin:auto}header,.action-plan,.appendix,.summary{background:#fff;border:1px solid #d5dde3;border-radius:10px;padding:1.4rem 1.6rem;margin-bottom:1.2rem}
h1{margin:.1rem 0 .2rem;font-size:1.8rem}h2{font-size:1.25rem;margin:.2rem 0 .8rem}h3{font-size:1rem;margin:0}
.eyebrow{text-transform:uppercase;letter-spacing:.08em;font-size:.75rem;color:#4b6470;margin:0}.period{color:#4b6470;margin:0 0 1rem}
.hero{background:#14324a;color:#fff;border-radius:10px;padding:1.1rem 1.4rem;margin:.6rem 0 1rem}.hero-label{margin:0;font-size:.85rem;opacity:.85}
.hero-value{margin:.1rem 0;font-size:2.6rem;font-weight:800;letter-spacing:-.01em}.hero-sub{margin:0;font-size:.9rem;opacity:.9}
table{border-collapse:collapse;width:100%;font-size:.88rem}th,td{border-bottom:1px solid #e1e7eb;padding:.45rem .5rem;text-align:left;vertical-align:top}
thead th{background:#f3f6f8}tr.money td,tr.money th{background:#fff6e5;font-weight:700}
.quiet{color:#56707c;font-size:.85rem}.issues{list-style:none;padding:0;margin:0}
.issue{display:grid;grid-template-columns:1.1fr .9fr 1.6fr 1.6fr .8fr;gap:.8rem;border-top:1px solid #e1e7eb;padding:.8rem 0}
.issue-head{display:grid;grid-template-columns:1.1fr .9fr 1.6fr 1.6fr .8fr;gap:.8rem;font-size:.75rem;font-weight:700;color:#4b6470;text-transform:uppercase}
.field{display:none}.impact{font-weight:800;color:#8a3b00}.detail-link{font-size:.8rem}
.capital-list li{margin:.45rem 0}.capital-value{font-weight:700;color:#8a3b00}
.card{border-top:1px solid #e1e7eb;padding:.7rem 0}.chart svg{width:100%;height:auto;font-size:11px;fill:#4b6470}.mark{font-size:10px}
.legend label{margin-right:1rem;font-size:.82rem}.legend i{display:inline-block;width:12px;height:3px;margin:0 .2rem 3px}
summary{cursor:pointer;font-weight:700}pre{white-space:pre-wrap;font-size:.75rem;background:#f3f6f8;padding:.6rem}
@media(max-width:760px){.issue,.issue-head{grid-template-columns:1fr}.issue-head{display:none}.field{display:block;font-size:.7rem;font-weight:700;color:#4b6470}}
@media print{body{background:#fff;padding:0}.appendix:not([open]),.detail-link{display:none}}
"""


def render(meta: dict, summary: dict, findings: pd.DataFrame, capital: dict | None,
           summary_html: str, charts: list[str], record: dict) -> str:
    cur = summary.get("currency")
    unit = meta["energy_unit"]
    hero_value = money(cur, summary.get("annual_cost"))
    if hero_value:
        hero_label = meta["hero_label"]
        sub = [f"{money(cur, summary.get('cost'))} in the observed period"] if money(cur, summary.get("cost")) else []
        co2 = summary.get("annual_co2_t")
    else:
        hero_value = money(cur, summary.get("cost"))
        hero_label = meta["hero_label"].replace("per year", "in the observed period")
        sub = ["No annual figure: comparable operating hours not supplied."] if hero_value else []
        co2 = summary.get("co2_t")
    if fmt(co2) != "Not estimated":
        sub.append(f"{fmt(co2, 1)} metric tons of CO₂" + (" per year" if summary.get("annual_cost") is not None else ""))
    if not hero_value and meta.get("fallback_hero"):
        hero_value, hero_label, sub = meta["fallback_hero"]
    hero = (f"<div class='hero'><p class='hero-label'>{esc(hero_label)}</p><p class='hero-value'>{esc(hero_value)}</p>"
            f"<p class='hero-sub'>{esc(' · '.join(sub))}</p></div>") if hero_value else ""
    rows = summary.get("headline_rows") or [
        (meta["energy_label"], "energy", "annual_energy", 1),
        ("Cost" + (f" ({cur})" if cur else ""), "cost", "annual_cost", 0),
        ("CO₂, metric tons", "co2_t", "annual_co2_t", 1),
    ]
    table = "<table><thead><tr><th>Valued problems</th><th>Observed period</th><th>Annual scenario</th></tr></thead><tbody>"
    for name, obs, ann, p in rows:
        css = " class='money'" if obs == "cost" else ""
        table += f"<tr{css}><th scope='row'>{esc(name)}</th><td>{fmt(summary.get(obs), p)}</td><td>{fmt(summary.get(ann), p)}</td></tr>"
    table += "</tbody></table>"
    caveat = (f"Annual scenario: {fmt(summary.get('annual_hours'), 0)} comparable operating hours a year, at the rates measured. Not a forecast."
              if summary.get("annual_hours") else "No annual scenario: comparable operating hours were not supplied.")
    verify = set(meta.get("verify_codes", ()))
    issues, meters, resolved, cards = [], [], [], []
    acts = findings[findings["status"].isin(["quantified", "lead"])] if not findings.empty else findings
    for i, (_, row) in enumerate(findings.iterrows()):
        cards.append(_card(row, i))
        if row["status"] not in ("quantified", "lead"):
            continue
        if _readings(row).get("resolved"):
            asset = f"{row['asset']}: " if row.get("asset") else ""
            resolved.append(f"<li><strong>{esc(asset + str(row['title']))}</strong> ({esc(short_window(row.get('start'), row.get('end')))}). "
                            f"{esc(row['root_cause'])} {esc(row['action'])} <a class='detail-link' href='#evidence-{i}'>Evidence</a></li>")
        elif row["code"] in verify:
            asset = f"{row['asset']}: " if row.get("asset") else ""
            meters.append(f"<li class='meter'><strong>{esc(asset + str(row['title']))}.</strong> {esc(row['root_cause'])} {esc(row['action'])} "
                          f"<a class='detail-link' href='#evidence-{i}'>Evidence</a></li>")
        else:
            issues.append(_issue(row, cur, unit, i))
    issue_html = ('<div class="issue-head"><span>Issue</span><span>When</span><span>Likely root cause</span>'
                  f'<span>Corrective action</span><span>Annual impact</span></div><ol class="issues">{"".join(issues)}</ol>'
                  if issues else f"<p>No problem was isolated in the data. That does not prove the {esc(meta['equipment'])} is healthy outside the conditions tested.</p>")
    if meters:
        issue_html += f"<h3 style='margin-top:1rem'>Verify before counting savings</h3><ul>{''.join(meters)}</ul>"
    if resolved:
        issue_html += f"<h3 style='margin-top:1rem'>Resolved during the period</h3><ul>{''.join(resolved)}</ul>"
    normal = findings[findings["status"].isin(["normal", "excluded"])] if not findings.empty else findings
    normal_html = "".join(f"<li><strong>{esc((r['asset'] + ': ') if r.get('asset') else '')}{esc(r['title'])}</strong> ({esc(r['status'])}). {esc(r['root_cause'])}</li>"
                          for _, r in normal.iterrows())
    period = short_window(summary.get("start"), summary.get("end"))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(meta['title'])}</title><style>{CSS}</style></head><body><main>
<header><p class="eyebrow">{esc(meta['eyebrow'])}</p><h1>{esc(meta['title'])}</h1><p class="period">{esc(period)}</p>
{hero}{table}<p class="quiet">{esc(caveat)} Only problems the audit could value are counted. Never add overlapping items.</p></header>
<section class="action-plan"><h2 id="issues">Issues to act on</h2>{issue_html}</section>
{capital_section(capital, cur, meta['equipment'])}
<section class="summary"><h2>{esc(meta['summary_title'])}</h2>{summary_html}</section>
<details class="appendix"><summary>Engineering appendix: evidence, charts and assumptions</summary>
<h2>Evidence by finding</h2>{''.join(cards) or '<p>No findings.</p>'}
{f'<h2>Normal operation and excluded periods</h2><ul>{normal_html}</ul>' if normal_html else ''}
<h2>Trends</h2>{''.join(charts) or '<p>No trends to show.</p>'}
<h2>Method and assumptions</h2>{meta.get('method_html', '')}
<p>Read-only screening. Verify every finding with qualified site staff before changing equipment, controls or operating limits.</p>
<details><summary>Run record</summary><pre>{esc(json.dumps(record, indent=2, default=str))}</pre></details></details></main>
<script>document.querySelectorAll('.detail-link').forEach(function(a){{a.addEventListener('click',function(){{var n=document.getElementById(a.hash.slice(1));for(;n;n=n.parentElement){{if(n.tagName==='DETAILS')n.open=true;}}}});}});
document.querySelectorAll('input[data-series]').forEach(function(i){{i.addEventListener('change',function(){{document.getElementById(i.dataset.series).style.display=i.checked?'':'none';}});}});</script>
</body></html>"""


def write_outputs(out: Path, meta: dict, intervals: pd.DataFrame, findings: pd.DataFrame, summary: dict,
                  capital: dict | None, summary_html: str, charts: list[str], record: dict) -> Path:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    findings.to_csv(out / "findings.csv", index=False)
    intervals.to_parquet(out / "interval_results.parquet", index=False)
    record = {**record, "summary": {k: v for k, v in summary.items() if k != "headline_rows"}, "capital_improvements": capital}
    (out / "run_record.json").write_text(json.dumps(record, indent=2, default=str) + "\n", encoding="utf-8")
    path = out / meta["file"]
    path.write_text(render(meta, summary, findings, capital, summary_html, charts, record), encoding="utf-8")
    return path
