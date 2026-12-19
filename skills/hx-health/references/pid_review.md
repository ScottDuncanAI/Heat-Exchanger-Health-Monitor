# P&ID review: capital checklist

Check each exchanger's P&ID for the items below. Record each as `present`, `not_shown` or `unclear`, with a short `evidence` note of what you saw and, where it applies to some exchangers only, an `assets` list.

- Mark `not_shown` only when the drawing covers that area in enough detail to show it. P&IDs often leave out the cooling tower, analyzers or the maintenance arrangement: those are `unclear`, not missing.
- The report ranks `not_shown` items tied to a problem the audit measured first, by that problem's annual cost, and quotes the readings behind it. Others follow in the order below. `unclear` items are listed as things to check on site.

| Key | What to look for | Present when | Ties to |
|---|---|---|---|
| `missing_temperature` | A temperature indicator or transmitter on all four nozzles of each exchanger | Every nozzle has a TI/TT with a historian tag (local gauges do not count) | heat balance problems |
| `missing_flow` | A flow meter on each side, or a flow on one side plus a reliable flow for the other from a neighbouring unit | Both duties can be calculated independently | heat balance problems |
| `dp_transmitters` | A differential pressure transmitter across each side (PDT/PDI) | Both sides have one; a single side is `not_shown` for the other | fouling whose side is unknown |
| `spare_exchanger` | A parallel or spare shell with block valves, so one can be isolated and cleaned | A spare, or a parallel train that can carry the load | fouling |
| `online_cleaning` | A sponge ball or brush-and-basket system on a cooling-water inlet | The system is drawn on the CW side | cooling-water-side fouling, cooling-water limits |
| `cw_treatment` | Side-stream filtration and chemical treatment on the cooling-water system | Shown on the utility P&ID; usually off the drawing, so usually `unclear` | cooling-water-side fouling, cooling-water limits |
| `tight_shutoff_bypass` | A bypass with a tight-shutoff valve, or a block valve in series with the control valve | The bypass can be closed tight | bypass leakage, sudden loss |
| `added_area` | Spare area: a second shell, enhanced tubes, or a larger bundle | Margin is drawn | cooling-water limits |
