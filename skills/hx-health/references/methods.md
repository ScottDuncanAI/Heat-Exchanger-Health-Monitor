# Methods

## Data

The export is aligned to a grid and averaged over `interval_minutes` (default 60). An interval is valid when the four temperatures have at least 75% coverage, both flows are positive, each side changes temperature by more than 2 °F, the F correction is at least 0.75 (TEMA's practical lower limit; below it the arrangement is near a temperature cross), and neither inlet moved by more than `steady_limit_f` (standard deviation) within it.

## Duty and closure

- Hot duty `Q_h = m_h · cp_h · (T_h,in − T_h,out)`; cold duty `Q_c = m_c · cp_c · (T_c,out − T_c,in)`.
- Closure `(Q_h − Q_c) / mean(Q_h, Q_c)`. Its healthy median and spread are learned from the healthy period. When the 24 h rolling median moves more than max(3%, 3σ) from the healthy median, the balance does not close and the interval is not used for fouling or cost.
- With one flow, the other side's flow is inferred from the balance and closure cannot be checked.

## U and the F correction

- `LMTD` from the terminal differences (counterflow). For shell-and-tube, `F` is the Bowman correction for N shell passes (TEMA 1-2N), from R and P; intervals with F below 0.75 or undefined are left out.
- `U = Q / (A · F · LMTD)`.

## Clean U at today's flows

Clean U changes with flow, so a raw U trend confuses rate changes with fouling. The audit models it as a Wilson form:

`1/U_clean = a + b / m_tube^n_t + c / m_shell^n_s`

- **With datasheet film coefficients** (recommended): `b` and `c` are fixed from the design film coefficients at design flows, so only the wall term `a` is fitted to the healthy period. This stays right even when the healthy period covers a narrow flow range.
- **Without them:** all three terms are fitted to the healthy period by least squares (falling back to one-sided or constant forms if a term is not supported by the data). This needs a healthy period with a real range of flows.
- **Fouling resistance** `Rf = 1/U − 1/U_clean`. Intervals with flows outside 0.7× the healthy minimum to 3× the healthy maximum are not used: the model would be extrapolating.

## ΔP

Each side's pressure drop is normalized to flow as `ΔP / m^1.8` and compared with the healthy median. A rise of more than 8% names the fouling side.

## Cleanings, cycles and trend

- Cleanings are found where the daily median Rf drops by more than half, below half its level a week earlier, and stays down; the time is pinned to the 6 h rolling median crossing the midpoint. Known dates in `cleanings` are used too. Cleanings split the period into cycles.
- In each cycle a fouling trend is fitted to daily Rf by robust least squares, choosing by AIC between a linear form `Rf = r0 + k·max(0, t − t0)` and an asymptotic (Kern–Seaton) form `Rf = r0 + R∞(1 − e^(−(t − t0)/τ))`, each with an induction period `t0`.
- Intervals that sit well off the trend for hours, with a step in U, are events: a bypass when the bundle ΔP fell more than 6% at the same flow, otherwise a sudden loss.
- **Fouling finding:** daily Rf above the threshold max(¼ of `rf_design`, 4σ of healthy Rf, 0.0001) for 3 days or more.

## Forecast and cleaning optimization

- If Rf is still rising, the trend is extended to the date it reaches `rf_design`.
- With a price and a cleaning cost, the lost-duty cost rate is related to Rf (cost per hour ≈ k·Rf, fitted on the cycle), and the cleaning interval T that minimizes `(C_clean + ∫₀ᵀ k·Rf(t) dt) / T` is found. For linear fouling this is the classical `T* = √(2·C_clean / (k·rate))`.
- The cost of waiting another 30 days past the optimum is reported as the extra lost recovery.

## Lost duty and value

- Lost duty is the duty the exchanger would deliver at clean U minus the duty at actual U, with the same inlet temperatures and flows (ε-NTU rating with the same F arrangement), in MMBtu/h.
- Energy in the period is lost duty × hours, scaled up for unusable intervals inside the finding window.
- Cost and CO₂ use the exchanger's `price` and `co2_kg_per_unit` per MMBtu of the utility that makes up the duty. The annual scenario is the current lost-duty rate × `annual_hours`. A fouling cycle ended by a cleaning counts in the period, not in the annual scenario.
- `route: none` records the lost duty but does not value it.
- Uncertainty is the lost duty from shifting Rf by its healthy scatter.

## Instrument suspect

When closure fails, each reading in turn is corrected so the balance closes as it did when healthy, U is recomputed, and the reading whose correction keeps Rf closest to the fouling trend either side of the window is named. If no single reading clearly does, all are listed.

## Cooling-water limit

Intervals with the cooling-water valve at or above `valve_open_pct` and the limited outlet beyond `outlet_limit` form the finding, merged across gaps under 36 h. The report quotes the outlet, the cooling-water supply temperature against the healthy period, and the fouling resistance at the time.

## Standards and practice

- TEMA Standards (10th ed.) for the F correction, shell pass arrangements and fouling resistances.
- ASME PTC 12.5 (single-phase heat exchangers) and AIChE Equipment Testing Procedure for heat exchangers, for the heat balance closure check and test conduct.
- HTRI and Kern–Seaton fouling models for the asymptotic trend; the cleaning schedule follows the classic cost-per-day minimization (e.g. Epstein; Ma and Epstein).
