# Heat Exchanger Health Monitor

By Scott Duncan. Reach me on [LinkedIn](https://www.linkedin.com/in/scottduncanai/) or at [scottduncanai.com](https://scottduncanai.com/).

**Find out how fast each heat exchanger is fouling, which side, what it costs per year, and when it is cheapest to clean it.**

`hx-health` is a [Claude skill](https://code.claude.com/docs/en/skills) that reads a historian export of your exchangers' temperatures, flows and pressure drops, compares their performance with how they ran when clean, and explains every loss with the readings behind it. It:

- **Tracks fouling at today's flows:** calculates U from the heat balance and compares it with the clean U the exchanger would have at the same flows, so a rate cut is not mistaken for fouling.
- **Tells which side is fouling:** from the pressure drop on each side, corrected for flow.
- **Separates bad readings from real problems:** a heat balance that stops closing points to an instrument, and the report names the reading most likely at fault. Nothing is valued while the balance is off.
- **Finds bypass leakage, sudden losses and cooling-water limits:** each with the dates, the readings and the equipment to check.
- **Forecasts and schedules cleaning:** the date the design fouling allowance is reached, and the cleaning date that balances the cleaning cost against lost heat recovery.
- **Prices the loss and lists upgrades:** lost heat recovery in MMBtu, cost and CO₂ per year, and the missing equipment on your P&IDs (ΔP transmitters, a second flow meter, a spare shell, online cleaning), ranked by the loss each would address.

It answers questions like: "Is E-301 fouling, or did the feed rate drop?", "Which side do we clean?", and "Can it wait until the turnaround, and what does waiting cost?"

## Quick start

No programming is needed. You need [Claude Code](https://code.claude.com/docs/en/overview) (the desktop app or the terminal version) and [Python](https://www.python.org/downloads/) 3.11 or newer (3.12 is the best choice).

**1. Download the skill.** On this page, click the green **Code** button, then **Download ZIP**. Unzip the file.

**2. Install it.** In the unzipped folder, open `skills` and copy the `hx-health` folder into your personal Claude skills folder:

| System | Skills folder |
|---|---|
| Windows | `C:\Users\<your user name>\.claude\skills\` |
| macOS | `/Users/<your user name>/.claude/skills/` |

If the `skills` folder doesn't exist yet, create it. The `.claude` folder is hidden by default: in Windows File Explorer use **View → Show → Hidden items**, and in macOS Finder press **Cmd + Shift + .** to show it.

**3. Add your files.** Make a new folder for the project and put in it:

- **A historian export** (CSV or Parquet) with, for each exchanger, the four nozzle temperatures, at least one flow, and any ΔP, bypass valve and cooling-water valve tags. 1 to 15 minute data over 60 days or more works best.
- **The P&IDs** (PDF or image) covering the exchangers, if you want the capital review.
- **The TEMA datasheets**, for the area, passes, design fouling resistance and design film coefficients.

Open that folder in Claude Code: in the desktop app, start a new Code session and choose the folder.

No data at hand? Ask Claude to run the simulated demo: a feed/effluent exchanger and a cooling-water product cooler over 120 days, with fouling, a cleaning, a passing bypass, a warm spell and a drifting thermocouple planted in it. Its P&ID is in [examples/demo/pid.svg](examples/demo/pid.svg).

**4. Ask Claude to check your exchangers.** For example:

> Check the health of E-301 and E-310 from historian.csv. E-301 was cleaned on March 2; the datasheets and P&ID are in this folder. Lost preheat on E-301 is made up with steam at $12 per MMBtu, and a cleaning costs about $40,000.

The skill loads by itself; there is no need to name it. The first time, Claude installs the Python packages it needs, and it asks your permission before running commands. Claude shows you the tag mapping and asks you to confirm the healthy period, the prices and anything it can't tell from the data, such as which fluid is in the tubes. The audit itself takes about a minute.

**5. Open the results.** Open `hx_health_report.html` in the output folder. It leads with the yearly cost of lost heat transfer, then the issues to act on, the capital improvements, and a health table for each exchanger. Check the detected cleaning dates against your maintenance records: they are the quickest test that the audit sees what happened. Then ask follow-up questions:

> Why do you think TI-304 is wrong and not the exchanger?

> What does it cost if we wait until the October turnaround to clean E-301?

## How it works

![How the skill works: your data and drawings; 1, Claude maps the tags; 2, you confirm the healthy period and prices; 3, Claude reviews the P&IDs; 4, tested scripts model clean performance; 5, tested scripts find and value problems; your report](docs/how-it-works.svg)

**Claude understands your plant; tested Python scripts do every calculation.** Working out which temperature sits on which nozzle, and reading a P&ID, needs judgement, so those are Claude's. The heat balance, the clean-U model, the trend fits and the cost figures must come out the same every time, so scripts do them and Claude never estimates a number itself.

### 1. Claude maps the tags

- Reads the export's columns, the tag dictionary, the P&ID and the datasheets.
- Matches each tag to its role: hot and cold inlet and outlet temperatures, flows, ΔP on each side, bypass and cooling-water valves.
- Sets up unit conversions, for example gpm to lb/h with the fluid's density, and notes whether a temperature sits before or after a bypass tie-in.

### 2. You confirm

Claude asks only for what it can't tell from the data:

- a period when each exchanger was clean, ideally right after a cleaning and covering a range of flows;
- which fluid is in the tubes, the specific heats, and the design fouling resistance if the datasheet doesn't show it;
- what lost heat costs: the utility that makes it up, its price and CO₂ factor, the cleaning cost, and the operating hours per year. Anything you leave out is left out of the report, not guessed.

### 3. Claude reviews the P&IDs

Claude checks the drawings against an eight-item checklist: temperatures on every nozzle, a flow on both sides, ΔP on both sides, a spare shell, online tube cleaning, cooling-water treatment, a tight-shutoff bypass, and added area. Each item is marked present, not shown or unclear. Only items the drawing clearly lacks become recommendations; items the drawing doesn't cover are listed as things to check on site.

### 4. Model clean performance

- **Heat balance:** duty on each side, and whether the two agree as well as they did when clean. If they stop agreeing, a reading is wrong and those hours are set aside.
- **U:** from the duty, the area, the LMTD and the TEMA F correction for the shell passes.
- **Clean U at today's flows:** film coefficients change with flow, so clean U is modelled from the healthy period and the datasheet film coefficients. The gap between actual and clean is the fouling resistance.

### 5. Find and value problems

| Problem | How it is recognised |
|---|---|
| Fouling | Fouling resistance above its healthy level for 3 days or more; the side is the one whose ΔP rose at the same flow |
| Cleaning | Fouling resistance falls by more than half and stays down |
| Bypass passing | U falls in a step while the bundle ΔP falls at the same flow |
| Bad reading | The heat balance stops closing; the reading whose correction keeps fouling on its trend is named |
| Cooling water limited | Cooling-water valve wide open while the outlet runs above its limit |
| Rate or cooling-water change | Flagged as normal when the exchanger stays on its fouling trend |

For each fouling cycle the scripts fit a trend (linear or levelling-off), forecast when it reaches the design allowance, and find the cleaning interval with the lowest total cost per day. Lost duty is valued at the price of the utility that makes it up. Every finding is written up with the one or two readings that define it, against normal, using your tag names.

## Outputs

```
output/<unit>/
  hx_health_report.html       open this: yearly cost, issues, upgrades, health table, evidence
  findings.csv                one row per finding, with dates, readings, cost and wording
  interval_results.parquet    every interval with its calculations and why it was used or not
  run_record.json             configuration, input file hash, models and headline figures
```

The report is one self-contained HTML file: it opens in any browser and can be emailed. Its engineering appendix holds the evidence for each finding, the fouling and U charts, and the method.

## Tested on a simulated two-exchanger unit

The simulated unit has a two-shell feed/effluent exchanger and a cooling-water product cooler, run for 120 days with 5-minute compressed historian data. It is a hard test because:

- **The flows change every day**, so raw U rises and falls with rate even when nothing fouls.
- **Both E-301 duties use one flow meter**, so a bad flow cannot be found from the balance, only a bad temperature.
- **A thermocouple drifts 7 °F**, which looks like a sudden change in performance.
- **A rate cut and a warm cooling-water spell** change the exchangers' behaviour without any fouling.
- **The cooler's outlet is controlled**, so its fouling shows up as more cooling water, not a warmer outlet.

The method was developed on seed 7. Seed 29 was then generated once, with the code frozen, and audited without its answer key:

| Check | Development (seed 7) | Holdout (seed 29) |
|---|---|---|
| Planted faults found | 5 of 5 | 5 of 5 |
| Fouling energy error, E-301 | −1.8% | −2.2% |
| Bypass energy error, E-301 | +0.5% | +0.2% |
| Fouling resistance error (median) | −1.6% and +3.6% | −1.1% and +3.6% |
| Design-allowance date, forecast on day 40 | 5.0 and 3.5 days early | 1.0 and 2.1 days early |
| Drifting thermocouple | Named (TI-304), not valued | Named (TI-304), not valued |
| Rate cut | Not called fouling | Not called fouling |
| Cooling-water-limited hours found | 112 of 155 | 10 of 28 |

The cooling-water limit was under-counted when it lasted only a few hours at a time; see [Limitations](#limitations). Full results are in [skills/hx-health/references/validation.md](skills/hx-health/references/validation.md).

## Limitations

- **The results are only as good as the healthy period.** If the exchanger was already fouled then, the audit measures fouling from that level, not from clean. Choose a period right after a cleaning.
- **It needs the four temperatures and at least one flow.** With one flow, the other is inferred from the balance, and a bad reading can't be caught.
- **Single-phase, sensible-heat service only.** Condensers, reboilers and exchangers with a phase change on either side are not modelled.
- **Brief cooling-water limits are under-counted.** Hourly averaging smooths short afternoon peaks; use shorter intervals or read the outlet trend for those.
- **Without datasheet film coefficients, the healthy period must cover a range of flows.** Otherwise the clean-U model can't separate flow effects from fouling.
- **It was tested on simulated data.** The simulator uses the same heat transfer physics as the audit. Real exchangers add maldistribution, property changes and instrument placement problems, so expect larger errors on plant data.

## Disclaimer

The report is a screening estimate. It must be reviewed by a qualified engineer before it is used to schedule a cleaning, change a bypass or utility arrangement, justify capital, or in management of change or safety studies such as HAZOP or LOPA.

## Repository layout

```
skills/hx-health/
  SKILL.md                    workflow Claude follows
  references/                 configuration, methods, P&ID checklist, interpreting results, validation
  scripts/                    audit, simulator, demo scoring, and the hx_health package
examples/demo/                P&ID of the simulated unit and the script that draws it
docs/                         README diagram and the script that draws it
tests/                        thermal checks, data import, wording, capital ranking, end-to-end demo
```

## Development

```bash
pip install -e ".[dev]"
pytest
```

`python docs/build_diagram.py` redraws the README diagram, and `python examples/demo/build_pid.py` (run from that folder) redraws the demo P&ID.

## License

MIT. See [LICENSE](LICENSE). The simulator uses instrument and compression models from [HistorianSim](https://github.com/ScottDuncanAI/HistorianSim), with its licence in `skills/hx-health/scripts/hx_health/_historiansim/LICENSE`.
