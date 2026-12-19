# Validation

The method was developed on the simulated demo, seed 7. Seed 29 was then generated once with the code frozen, audited without its `truth/` folder, and scored. Both are simulated data: this shows how the method behaves, not how it performs on a real plant.

## How to reproduce

```bash
python scripts/simulate.py --out holdout/gen --seed 29
mkdir holdout/blind && cp holdout/gen/historian.csv holdout/blind/
python scripts/run_audit.py holdout/blind/historian.csv --config <skill dir>/references/demo-config.json --out holdout/audit
python scripts/score_demo.py holdout/gen holdout/audit
python scripts/score_demo.py holdout/gen holdout/audit --forecast-day 40
```

`--forecast-day 40` re-runs the audit on the first 40 days only and compares the forecast date for reaching the design allowance with the true date.

## Results

| Check | Development (seed 7) | Holdout (seed 29) |
|---|---|---|
| Planted faults found | 5 of 5 | 5 of 5 |
| E-301 fouling energy error | −1.8% | −2.2% |
| E-301 bypass energy error | +0.5% | +0.2% |
| Fouling resistance error (median, when Rf > 0.0008) | E-301 −1.6%, E-310 +3.6% | E-301 −1.1%, E-310 +3.6% |
| Fouling detection lag (from the true start of each cycle) | +0.2, −0.4, −0.7 days | 0.0, −1.0, −0.4 days |
| Forecast of the design-allowance date, made on day 40 | E-301 5.0 days early, E-310 3.5 days early | E-301 1.0 day early, E-310 2.1 days early |
| Cleaning detected | Yes, within a day | Yes, within a day |
| Drifting thermocouple (decoy) | Flagged, TI-304 named, not valued | Flagged, TI-304 named, not valued |
| Rate cut (decoy) | Not valued, not called fouling | Not valued, not called fouling |
| Cooling-water-limited hours | 112 h flagged against 155 h true | 10 h flagged against 28 h true |

A negative detection lag means the fouling finding starts before the planted onset: the onset is found from the fitted trend, which reaches back to where the resistance began to rise.

## What it shows, and what it does not

- Fouling resistance, the bypass and the energy they cost were recovered within a few percent on both seeds, and the decoys were not valued.
- **Cooling-water limits are under-counted when they are brief.** On the holdout, the limit was reached for a few hours on several afternoons, with the outlet barely over 112 °F. Hourly averaging smooths those peaks below the limit, so the audit flagged 10 of 28 hours and missed the late-May episode entirely. The finding is reliable when the limit holds for many hours; for short peaks, use a shorter `interval_minutes` or read the outlet trend directly.
- The simulated exchangers follow the same ε-NTU and film-coefficient physics the audit assumes. Real exchangers add maldistribution, two-phase sections, fluid property changes and instrument placement problems the simulation does not have. Expect larger errors on plant data.
- The proposed acceptance targets for this skill are: every fouling cycle found, fouling energy within ±15%, the forecast within ±14 days at day 40, and no decoy valued. Both seeds met them.
