# Interpreting results

Each finding has a status:

- `quantified`: a corroborated problem. It has an energy and cost value when the exchanger has a price; otherwise the report says why it is not valued (for example a cooler whose outlet is held by more cooling water).
- `lead`: worth checking, with no value claimed. Instrument problems are always leads.
- `normal`: an operating change (rate, cooling water temperature) during which the exchanger stayed on its fouling trend.
- `excluded`: data the audit could not use, such as many hours at flows outside the healthy range.

## Findings

| Finding | What it means | What it rules out | First check |
|---|---|---|---|
| Fouling (tube side / shell side) | The fouling resistance, 1/U − 1/U_clean at today's flows, stayed above the threshold for 3 days or more, with the heat balance closing. The side is the one whose ΔP rose more than 8% at the same flow. | A temperature error (closure), a flow change (U_clean follows flow), a step event | Plan the cleaning of that side; the report gives the forecast and lowest-cost date |
| Fouling (side unknown) | As above, with no ΔP to tell the side | | Add ΔP, or inspect both sides at the next cleaning |
| Bypass passing | U fell in a step while the bundle ΔP fell at the same metered flow: part of the flow went around the bundle | Fouling (gradual, ΔP rises) | Check the bypass valve against its indicated position |
| Sudden U loss | U fell in a step with no ΔP evidence of a bypass | Gradual fouling | Flow maldistribution, a stuck valve, a gas pocket, or an instrument step |
| Heat balance does not close | Hot and cold duties stopped agreeing. A reading is wrong, not the exchanger. Fouling and cost are not counted while closure is off | Fouling | Check the named tag, or all four temperatures and both flows if no single tag explains it |
| Cooling water limited | The cooling-water valve was fully open and the outlet ran above its limit | | The report says whether fouling, warm supply or both caused it |
| Cleaning detected | The fouling resistance dropped by more than half in a day and stayed down | | Confirm against maintenance records |

## Health table

- **U now / clean:** the median U over the last 7 usable days against the model's clean U at the same flows. Comparing raw U across different flows is misleading; this comparison is not.
- **Rf now:** the fouling resistance. Compare it with the design allowance from the datasheet.
- **ΔP change:** each side's pressure drop, corrected to the same flow (ΔP / flow^1.8), against the healthy period.
- **Outlook:** the date the trend reaches the design allowance, "past design allowance", or the level a levelling-off (asymptotic) trend approaches; and the lowest-cost cleaning date when a price and cleaning cost are given.

## What the lowest-cost cleaning date means

It balances the cost of one cleaning against the cost of lost heat recovery, which grows as the exchanger fouls: the interval that minimizes total cost per day over a cycle. It assumes fouling continues on the fitted trend and that each cleaning returns the exchanger to clean. It is an economic optimum, not a limit: the design allowance or a production limit can come first.
