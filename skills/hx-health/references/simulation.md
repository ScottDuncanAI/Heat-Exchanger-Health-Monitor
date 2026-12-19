# Simulated demo

`scripts/simulate.py` writes a fictional unit with two exchangers, drawn in [examples/demo/pid.svg](../../../examples/demo/pid.svg) in the repository:

- **E-301, feed/effluent exchanger.** 2 shells in series, 650 ft². Reactor effluent in the tubes heats feed in the shell. FT-305 meters the feed; the effluent is the same mass flow, so both duties use one meter. A hand bypass HV-302 sits around the shell side, and TI-304 reads the feed after the bypass tie-in. PDT-301 measures the shell side only. Lost recovery is made up in steam heater E-302.
- **E-310, product cooler.** 1 shell, 900 ft². Effluent in the shell, cooling water in the tubes. TIC-311 holds the product outlet at 110 °F with TV-310 on the cooling-water return (limit 112 °F). FT-310, TI-312, TI-313 and PDT-310 on the cooling-water side.

## How it is made

- Both exchangers are rated each minute with the ε-NTU method for the actual arrangement (1-2N shells), with film coefficients that change with flow as in the TEMA datasheet, plus the fouling resistance at that time. The cooler's cooling-water flow is found each minute to hold the outlet at its setpoint, up to the valve's maximum.
- Feed rate follows a daily cycle with noise; cooling-water supply temperature follows the season, a daily cycle and a planted warm spell.
- Readings pass through the vendored HistorianSim instrument models (lag, noise, resolution) and swinging-door compression. The export is every 5 minutes, as a historian would interpolate it.
- The answer key goes in `truth/`: hourly true fouling resistance, true lost duty, true limited hours, and the planted events.

## Planted events (seed 7)

| Event | Days | What happens |
|---|---|---|
| E-310 tube-side fouling | 10 onward | Asymptotic, levelling off near 0.003 |
| E-310 cleaning | 75 | Fouling reset to zero; a new cycle starts |
| E-301 shell-side fouling | 30 onward | Linear, 0.00004 per day |
| E-301 bypass passing | 50–56 | 15% of the feed goes around the bundle with HV-302 reading closed |
| Warm cooling water | 60–74 | Supply 7 °F warmer: E-310 runs out of cooling water |
| TI-304 drift (decoy) | 100–112 | The thermocouple reads 7 °F high. Must be named, not valued |
| Rate cut (decoy) | 85–90 | Feed cut 25%. U falls with flow; must not be called fouling |

Seed 29 is the holdout: the same unit with different timings and sizes. Other seeds draw a random case.
