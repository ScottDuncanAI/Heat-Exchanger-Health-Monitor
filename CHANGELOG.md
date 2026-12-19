# Changelog

## 0.1.0 (unreleased)

First release.

- Tracks the fouling resistance of each shell-and-tube exchanger against a clean-U model at today's flows, and tells which side is fouling from ΔP.
- Finds cleanings, bypass leakage, sudden losses, heat-balance (instrument) problems and cooling-water-limited operation, with wording that quotes the readings and tags behind each one.
- Forecasts the date the design fouling allowance is reached and the lowest-cost cleaning date, and values lost heat recovery in energy, cost, CO₂ and a labelled annual scenario.
- Reviews the P&IDs against an eight-item checklist and ranks missing equipment as capital improvements to consider.
- Reads wide or long historian exports in CSV or Parquet; writes an HTML report, a findings CSV, interval data and a run record.
- Tested on a simulated two-exchanger unit (development seed 7 and a blind holdout, seed 29), and by 31 unit and end-to-end tests.
