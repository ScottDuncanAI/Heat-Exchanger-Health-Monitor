---
name: hx-health
description: Monitors the health of shell-and-tube heat exchangers from an exported historian dataset (CSV or Parquet), and reviews their P&IDs for missing monitoring and cleaning equipment. Calculates duty, heat-balance closure, LMTD with the F correction, and the overall coefficient U; models clean U at today's flows from a healthy period and the TEMA datasheet; tracks the fouling resistance and which side is fouling (from ΔP); detects cleanings, bypass leakage and sudden losses; separates instrument errors from fouling with the heat balance; flags cooling-water-limited operation; forecasts when the design fouling allowance is reached and the lowest-cost cleaning date; and values lost heat recovery in energy, cost and CO₂ with a labelled annual scenario. If P&IDs are provided, lists missing equipment (ΔP transmitters, second-side flow, spare shell, online cleaning, tight bypass) as capital improvements to consider. Output is a self-contained HTML report plus a findings CSV, interval data and a run record. Also runs a simulated 120-day two-exchanger demo. Use when the user wants to know whether a heat exchanger is fouling, how fast, what it costs, when to clean it, or why its outlet temperature is off. Read-only analysis; never for live controls.
---

# Heat exchanger health monitor

Work is split between deterministic scripts and you:

- **Scripts** import and align the historian data, close the heat balance, calculate U and the fouling resistance, fit the clean-U model, find cleanings, faults and instrument errors, forecast fouling, value the lost duty and write the report. Never estimate these numbers yourself.
- **You** understand the plant: map the site's tags to each exchanger's nozzles, confirm the fluids, passes and area from the datasheet, choose the healthy period with the user, review the P&IDs, then weigh the evidence and explain the result in plain terms.

All scripts are in `scripts/` next to this file. Call them by their full path (the commands below abbreviate it as `scripts/`), and keep outputs in the user's current folder, e.g. `output/<unit>`.

**Setup.** Many users are engineers, not programmers, so handle setup yourself. The scripts need Python 3.11+. Before the first run, install the dependencies with `pip install -r <skill dir>/scripts/requirements.txt` (use a virtual environment if the user's Python is shared with other work). If Python is missing, tell the user to install it from python.org and stop there.

## Ground rules

- **Read-only.** Work from exported files. Do not send plant data to outside services. Never change, or tell the user to change, setpoints, bypass positions or cooling-water arrangements. Every recommendation is a check or a plan for qualified site staff to confirm.
- **Map only what you can confirm.** A heat balance built on the wrong nozzle is worse than none. If you are unsure which temperature is which, or where a flow meter sits relative to a bypass, ask.
- **Leave unknown inputs unset.** If the price of the lost duty, the CO₂ factor, the cleaning cost or the annual hours are unknown, leave them out. The scripts then withhold the claims that depend on them. Never fill in a typical value to make the report look complete.
- **Fouling is not the default answer.** A falling U can be an instrument, a bypass, a flow outside the healthy range or a warm utility. The scripts test those first; report what they found.
- **Blind demo.** In the simulated demo, never open `truth/` until the audit is finished and its outputs are frozen.

## Workflow

Copy this checklist into your notes and tick it off:

```
- [ ] 1. Inspect:  read the export header, tag dictionary, P&ID and TEMA datasheets
- [ ] 2. Confirm:  fluids, sides, passes, area, healthy period, prices (only what is missing)
- [ ] 3. P&IDs:    check the drawings against the capital checklist (references/pid_review.md)
- [ ] 4. Config:   write <out>/config.json (references/configuration.md)
- [ ] 5. Audit:    python scripts/run_audit.py <export> --config <out>/config.json --out <out>
- [ ] 6. Review:   read the report and findings; weigh each finding against its alternatives
- [ ] 7. Report:   summarize the result for the user
```

**Simulated demo.** If the user asks for the demo or has no data, skip steps 1–4. The demo configuration already holds a P&ID review of the simulated drawing:

```bash
python scripts/simulate.py --out output/demo --seed 7
python scripts/run_audit.py output/demo/historian.csv --config <skill dir>/references/demo-config.json --out output/audit
```

Then go to step 6. The demo is described in [references/simulation.md](references/simulation.md).

### 1. Inspect
Look at the export's columns and a few rows, plus any tag dictionary, P&ID and TEMA datasheet. For each exchanger, find the four nozzle temperatures, the flows, any ΔP transmitters, a bypass valve and, for coolers, the cooling-water valve. The audit needs four temperatures and at least one flow; a flow on both sides, ΔP and the datasheet film coefficients each add evidence. The full list is in [references/configuration.md](references/configuration.md).

### 2. Confirm
Ask the user only for facts that change the result, such as:

- which fluid is in the tubes and which in the shell, the number of shell passes, and the area (from the datasheet)
- the specific heat of each stream, and the density used to turn a volume flow into mass
- whether a temperature sits before or after a bypass tie-in
- the design fouling resistance and the design film coefficients, if the datasheet gives them
- the timezone of offset-free timestamps
- a period just after a cleaning, or another period when the exchanger was known to be clean (the healthy baseline). It should cover a range of flows.
- what lost duty costs: the utility that makes it up (steam, fuel, refrigeration) and its price and CO₂ factor per MMBtu, the cleaning cost, and the comparable operating hours per year. For a cooler whose outlet is held by more cooling water, there is usually no direct energy price; leave the route as `none`.

### 3. Review the P&IDs
Ask the user for the P&IDs if they haven't given them. Check them against the checklist in [references/pid_review.md](references/pid_review.md): temperatures on every nozzle, a flow on the second side, ΔP transmitters, a spare shell, online cleaning, cooling-water treatment, a tight bypass, and added area. Record each as `present`, `not_shown` or `unclear`, with a short note of what you saw and the exchangers it applies to.

- Mark an item `not_shown` only when the drawing covers that area in enough detail to show it. Otherwise it is `unclear`.
- If the user has no P&IDs, skip this step. The report then says no drawings were reviewed.

### 4. Write the configuration
Write a JSON file following [references/configuration.md](references/configuration.md); [references/site-config.example.json](references/site-config.example.json) is a starting point. Map every non-standard-unit column with a `scale` (and `offset` if needed). Add the P&ID review under `pid_review`. Show the user the mapping and the review before running.

### 5. Audit
`run_audit.py` writes four files to the output folder:

- `hx_health_report.html`, the report
- `findings.csv`, one row per finding
- `interval_results.parquet`, every interval with its calculations and why it was included or excluded
- `run_record.json`, the configuration, input file hash, models and headline figures

It stops with a clear message if a required tag is missing, a unit conversion is incomplete, or timestamps are ambiguous. Fix the configuration and re-run.

### 6. Review
Each finding has a `status`: `quantified` (a corroborated problem, valued where a price was given), `lead` (worth checking, not valued), `normal` (an operating change with the exchanger on its trend) or `excluded`. Read [references/interpreting_results.md](references/interpreting_results.md) for what each finding means and what rules it out. In short:

- **Fouling:** the fouling resistance rose above the healthy level at today's flows, and the side's ΔP usually rose with it. Rule out a bad temperature (the heat balance) and flows outside the healthy range.
- **Bypass leakage or sudden loss:** U fell in a step, with the bundle ΔP falling at the same flow for a bypass. Fouling never arrives in a step.
- **Heat balance does not close:** an instrument, not the exchanger. Nothing is valued while it is off. Name the suspect tag only when the report does.
- **Cooling water limited:** the CW valve was wide open and the outlet ran above its limit. Say whether fouling, warm supply or both caused it, from the readings.
- **Cleaning detected:** check the date against maintenance records; it closes the earlier fouling cycle.

**Ground every statement in the data.** Each finding's `root_cause` and `action` quote the readings that define it, against their normal value, using the site's tag names. When you explain a finding or recommend anything, cite those readings. Quote only the one or two that matter.

How each number is calculated is in [references/methods.md](references/methods.md).

### 7. Report
Tell the user, in this order:

- the cost of lost heat transfer per year (the annual scenario, labelled as a scenario, with the hours it assumes), then the period figures
- for each exchanger, its health now: U against clean at today's flows, the fouling resistance against the design allowance, which side is fouling, and the forecast date and lowest-cost cleaning date where given
- the strongest finding: what happened, when, its annual cost, the readings behind it, and the next action on the named equipment
- instrument problems and anything that limited production
- the capital improvements to consider, in the report's priority order, and which items could not be determined from the drawings
- which figures were withheld, and what the user would need to supply to get them

Link `hx_health_report.html` and the other output files. Do not add overlapping findings together. State plainly that the results are screening estimates for qualified site staff to review before any cleaning, bypass or utility change. Never present the simulated demo as proof of plant performance; its accuracy is in [references/validation.md](references/validation.md).

## Scoring the demo

After the demo audit is finished, its accuracy can be checked against the answer key:

```bash
python scripts/score_demo.py output/demo output/audit
```

For an honest test, generate a fresh seed in a separate folder, run the audit without the `truth/` folder, then score it. The steps are in [references/validation.md](references/validation.md).
