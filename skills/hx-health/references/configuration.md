# Configuration

The audit reads one JSON file. It describes the export, each exchanger, the healthy period, the economics and, optionally, the P&ID review. [site-config.example.json](site-config.example.json) is a starting point; [demo-config.json](demo-config.json) is a complete working example.

## Top level

| Key | Required | Meaning |
|---|---|---|
| `exchangers` | yes | List of exchangers, below. Several exchangers can share a run and a tag (a series train). |
| `input_timezone` | if timestamps have no offset | IANA name, e.g. `America/Chicago`. The audit refuses ambiguous timestamps. |
| `interval_minutes` | no (60) | Averaging interval. 60 minutes suits most exchangers; use 15–30 for fast services. |
| `baseline_utc` | no | Healthy period for every exchanger, as `[start, end]` with offsets. An exchanger's own `baseline_utc` overrides it. |
| `economics` | no | `currency` (e.g. `USD`) and `annual_hours`, the comparable operating hours per year for the annual scenario. |
| `pid_review` | no | The P&ID review, below. |
| `input_format` | no (`wide`) | `wide` (one column per tag) or `long` (timestamp, tag, value). |
| `timestamp_column` | no (`timestamp`) | Name of the time column. |
| `grid_minutes` | long format | Grid for long-format data; the last value in each bucket is used and gaps are not filled. |
| `tag_column`, `value_column`, `quality_column`, `good_quality` | long format | Column names, and the quality values to keep. |

## Each exchanger

| Key | Required | Meaning |
|---|---|---|
| `id` | yes | Equipment tag, e.g. `E-301`. |
| `service` | no | Plain description shown in the report. |
| `arrangement` | no | `shell_and_tube` (default; uses the F correction) or `counterflow` (double pipe, plate). |
| `shell_passes` | no (1) | Shells in series (TEMA 1-2N). Two shells in series count as 2. |
| `area_ft2` | yes | Total effective area from the datasheet. |
| `hot`, `cold` | yes | `side` (`tube` or `shell`), `cp` in Btu/lb·°F, and `fluid` (text). For a cooler, set `"utility": true` on the cooling-water side (the default). |
| `tags` | yes | Tag roles, below. |
| `baseline_utc` | yes, here or at top level | Healthy period, just after a cleaning if possible, covering a range of flows. At least 24 valid intervals. |
| `rf_design` | no | Design fouling resistance (total, h·ft²·°F/Btu). Enables the design-allowance forecast and a fouling threshold of a quarter of it. |
| `film_coefficients` | no, recommended | Design film coefficients from the datasheet: `h_tube`, `m_tube`, `h_shell`, `m_shell` (Btu/h·ft²·°F at lb/h). Fixes how clean U changes with flow; without it, the change is fitted from the healthy period, which needs a wide flow range. |
| `exp_tube`, `exp_shell` | no (0.8, 0.6) | Flow exponents of the film coefficients. |
| `outlet_limit` | coolers | `role` (e.g. `hot_out_temp`), `max` or `min` in °F, and `valve_open_pct` (default 97). Enables the cooling-water-limited check. |
| `economics` | no | `route`: `heat_recovery` (lost duty is made up by a utility at `price` per MMBtu with `co2_kg_per_unit` kg CO₂ per MMBtu) or `none` (not valued, e.g. a cooler whose outlet is held by more cooling water). |
| `cleaning_cost` | no | Cost of one cleaning, in the report currency. With a price, enables the lowest-cost cleaning date. |
| `cleanings` | no | Known cleaning dates (ISO, with offset). Cleanings are also found from the data. |
| `duty_basis` | no (`mean`) | `mean`, `hot` or `cold`: which duty is used for U when both sides have a flow. |
| `steady_limit_f` | no (4) | Intervals where an inlet moved more than this (°F, standard deviation) are unsteady and left out. |

### Tag roles

| Role | Required | Notes |
|---|---|---|
| `hot_in_temp`, `hot_out_temp`, `cold_in_temp`, `cold_out_temp` | yes | Four different tags, °F. Place each by the nozzle it measures, and note whether it is before or after a bypass tie-in. |
| `hot_flow`, `cold_flow` | at least one | lb/h. If only one side is metered, the other flow is inferred from the heat balance, and closure cannot be checked. If both sides use the same meter (a feed/effluent exchanger), give it for both. |
| `tube_dp`, `shell_dp` | no | psi. Tell which side is fouling and reveal a bypass. |
| `bypass_valve` | no | % open. |
| `cw_valve` | coolers | % open, for the cooling-water-limited check. |

Any tag can be a plain name (`"TI-301"`, already in the right unit) or a mapping that converts it:

```json
"hot_flow": {"source": "FT-305", "source_unit": "gpm", "scale": 425.34, "note": "500.4 lb/h per gpm × SG 0.85"}
```

`value = raw × scale + offset`. A `source_unit` that differs from the audit's unit without a `scale` is refused.

## P&ID review

```json
"pid_review": {
  "source": "Drawing number or file name",
  "items": {
    "dp_transmitters": {"status": "not_shown", "assets": ["E-301"], "evidence": "PDT-301 on the shell side only"}
  }
}
```

`status` is `present`, `not_shown` or `unclear`. `assets` limits an item to the listed exchangers. The keys are listed in [pid_review.md](pid_review.md); an unknown key is refused.
