"""Heat exchanger thermal relations: duty, LMTD and F, ε-NTU, clean-U model, fouling fits.

Units: temperatures °F, mass flow lb/h, cp Btu/lb·°F, area ft², U Btu/h·ft²·°F,
fouling resistance h·ft²·°F/Btu, duty Btu/h.
"""
from __future__ import annotations

import math

import numpy as np

SQRT_EPS = 1e-9


def duty(m, cp, t_in, t_out):
    """Sensible duty, positive when the stream gives up heat (t_in > t_out)."""
    return np.asarray(m, float) * cp * (np.asarray(t_in, float) - np.asarray(t_out, float))


def lmtd(th_in, th_out, tc_in, tc_out):
    """Counterflow log-mean temperature difference. NaN where a terminal difference is not positive."""
    d1 = np.asarray(th_in, float) - np.asarray(tc_out, float)
    d2 = np.asarray(th_out, float) - np.asarray(tc_in, float)
    out = np.full(np.broadcast(d1, d2).shape, np.nan)
    ok = (d1 > 0) & (d2 > 0)
    near = ok & (np.abs(d1 - d2) < 1e-6 * np.maximum(d1, 1))
    reg = ok & ~near
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(reg, (d1 - d2) / np.log(np.where(reg, d1 / d2, 1.0)), out)
    return np.where(near, (d1 + d2) / 2, out)


def f_factor(th_in, th_out, tc_in, tc_out, shell_passes: int = 1, arrangement: str = "shell_and_tube"):
    """LMTD correction factor F for N shell passes and 2N or more tube passes (Bowman, Mueller and Nagle).

    Counterflow (double-pipe, plate in true counterflow) returns 1. NaN where F is undefined
    (a temperature cross the arrangement cannot achieve).
    """
    shape = np.broadcast(np.asarray(th_in), np.asarray(tc_in)).shape
    if arrangement == "counterflow":
        return np.ones(shape)
    th_in, th_out, tc_in, tc_out = (np.asarray(x, float) for x in (th_in, th_out, tc_in, tc_out))
    with np.errstate(divide="ignore", invalid="ignore"):
        r = (th_in - th_out) / (tc_out - tc_in)
        p = (tc_out - tc_in) / (th_in - tc_in)
        n = float(shell_passes)
        # Per-shell P for N identical shells in series.
        x = ((1 - r * p) / (1 - p)) ** (1 / n)
        p1 = np.where(np.abs(r - 1) < 1e-6, p / (n - (n - 1) * p), (x - 1) / (x - r))
        s = np.sqrt(r * r + 1)
        num_r1 = p1 * math.sqrt(2) / (1 - p1)
        den_r1 = np.log((2 - p1 * (2 - math.sqrt(2))) / (2 - p1 * (2 + math.sqrt(2))))
        num = s * np.log((1 - p1) / (1 - r * p1))
        den = (r - 1) * np.log((2 - p1 * (r + 1 - s)) / (2 - p1 * (r + 1 + s)))
        f = np.where(np.abs(r - 1) < 1e-6, num_r1 / den_r1, num / den)
    f = np.where(np.isfinite(f) & (f > 0) & (f <= 1.0 + 1e-9), np.minimum(f, 1.0), np.nan)
    return f


def effectiveness(ntu, cr, shell_passes: int = 1, arrangement: str = "shell_and_tube"):
    """ε for counterflow, or N shell passes with an even number of tube passes per shell."""
    ntu, cr = np.asarray(ntu, float), np.asarray(cr, float)
    if arrangement == "counterflow":
        with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
            e = np.exp(-ntu * (1 - cr))
            eps = np.where(np.abs(1 - cr) < 1e-9, ntu / (1 + ntu), (1 - e) / (1 - cr * e))
        return eps
    n = int(shell_passes)
    ntu1 = ntu / n
    s = np.sqrt(1 + cr * cr)
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        e = np.exp(-ntu1 * s)
        eps1 = 2 / (1 + cr + s * (1 + e) / (1 - e))
        if n == 1:
            return eps1
        z = ((1 - eps1 * cr) / (1 - eps1)) ** n
        return np.where(np.abs(1 - cr) < 1e-9, n * eps1 / (1 + (n - 1) * eps1), (z - 1) / (z - cr))


def outlet_temps(ua, m_hot, cp_hot, th_in, m_cold, cp_cold, tc_in, shell_passes=1, arrangement="shell_and_tube"):
    """Outlet temperatures and duty for given UA and inlet conditions (ε-NTU rating)."""
    ch = np.asarray(m_hot, float) * cp_hot
    cc = np.asarray(m_cold, float) * cp_cold
    cmin, cmax = np.minimum(ch, cc), np.maximum(ch, cc)
    q = effectiveness(np.asarray(ua, float) / cmin, cmin / cmax, shell_passes, arrangement) * cmin * (np.asarray(th_in, float) - np.asarray(tc_in, float))
    return np.asarray(th_in) - q / ch, np.asarray(tc_in) + q / cc, q


# ---------------------------------------------------------------- clean-U flow model

def wilson_fit(inv_u, m_tube, m_shell, exp_tube=0.8, exp_shell=0.6):
    """Fit 1/U_clean = a + b/m_tube^nt + c/m_shell^ns on healthy data.

    Film coefficients rise with flow, so clean U must be predicted at today's flows before
    any comparison. Terms that cannot be separated (flows that move together, or too little
    flow variation) are combined or dropped, and the returned dict says which.
    """
    y = np.asarray(inv_u, float)
    xt = np.asarray(m_tube, float) ** -exp_tube
    xs = np.asarray(m_shell, float) ** -exp_shell
    ok = np.isfinite(y) & np.isfinite(xt) & np.isfinite(xs)
    y, xt, xs = y[ok], xt[ok], xs[ok]
    model = {"a": float(np.median(y)) if y.size else np.nan, "b": 0.0, "c": 0.0, "form": "constant",
             "exp_tube": exp_tube, "exp_shell": exp_shell, "n": int(y.size)}
    if y.size < 12:
        return model

    def cv(x):
        return float(np.std(x) / np.mean(x)) if np.mean(x) else 0.0

    corr = float(np.corrcoef(xt, xs)[0, 1]) if cv(xt) > 1e-6 and cv(xs) > 1e-6 else 1.0
    candidates = []
    if cv(xt) > 0.02 and cv(xs) > 0.02 and abs(corr) < 0.9:
        candidates.append(("both", np.column_stack([np.ones_like(y), xt, xs])))
    if cv(xt) > 0.02:
        candidates.append(("tube", np.column_stack([np.ones_like(y), xt])))
    if cv(xs) > 0.02:
        candidates.append(("shell", np.column_stack([np.ones_like(y), xs])))
    for form, design in candidates:
        coef, *_ = np.linalg.lstsq(design, y, rcond=None)
        if np.all(coef[1:] > 0) and coef[0] > -0.5 * float(np.median(y)):
            model.update(a=float(coef[0]), form=form)
            if form == "both":
                model.update(b=float(coef[1]), c=float(coef[2]))
            elif form == "tube":
                model.update(b=float(coef[1]))
            else:
                model.update(c=float(coef[1]))
            break
    return model


def datasheet_fit(inv_u, m_tube, m_shell, h_tube, m_tube_ref, h_shell, m_shell_ref, exp_tube=0.8, exp_shell=0.6):
    """1/U_clean with flow scaling fixed by the datasheet film coefficients; only the constant is fitted.

    The constant absorbs wall resistance and any offset between the datasheet and the
    healthy period. Used when the TEMA sheet gives film coefficients, because healthy data
    rarely move the two flows independently enough to separate them.
    """
    b = (1.0 / h_tube) * m_tube_ref ** exp_tube
    c = (1.0 / h_shell) * m_shell_ref ** exp_shell
    y = np.asarray(inv_u, float) - b * np.asarray(m_tube, float) ** -exp_tube - c * np.asarray(m_shell, float) ** -exp_shell
    y = y[np.isfinite(y)]
    return {"a": float(np.median(y)) if y.size else np.nan, "b": float(b), "c": float(c), "form": "datasheet",
            "exp_tube": exp_tube, "exp_shell": exp_shell, "n": int(y.size)}


def predict_inv_u(model, m_tube, m_shell):
    mt = np.asarray(m_tube, float)
    ms = np.asarray(m_shell, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return model["a"] + model["b"] * mt ** -model["exp_tube"] + model["c"] * ms ** -model["exp_shell"]


# ---------------------------------------------------------------- fouling trend and forecast

def _clean(days, rf):
    t, y = np.asarray(days, float), np.asarray(rf, float)
    ok = np.isfinite(t) & np.isfinite(y)
    return t[ok], y[ok]


def fit_linear(days, rf, onset=None):
    """Rf = r0 + rate·max(0, t − onset). With no onset, a straight line over the whole span."""
    t, y = _clean(days, rf)
    if t.size < 3:
        return None
    t0 = float(t.min()) if onset is None else float(onset)
    x = np.maximum(0.0, t - t0)
    if np.ptp(x) <= 0:
        return None
    design = np.column_stack([np.ones_like(x), x])
    coef, *_ = np.linalg.lstsq(design, y, rcond=None)
    sse = float(np.sum((y - design @ coef) ** 2))
    return {"form": "linear", "rate_per_day": float(coef[1]), "intercept": float(coef[0]), "t0": t0,
            "sse": sse, "n": int(t.size), "onset": onset is not None}


def fit_asymptotic(days, rf, onset=None):
    """Kern-Seaton: Rf = r0 + rinf·(1 − exp(−max(0, t − onset)/τ)), τ found by a scan."""
    t, y = _clean(days, rf)
    if t.size < 5 or np.ptp(t) < 4:
        return None
    t0 = float(t.min()) if onset is None else float(onset)
    best = None
    span = float(t.max() - t0)
    if span <= 1:
        return None
    for tau in np.geomspace(max(span / 20, 0.5), span * 6, 60):
        x = 1 - np.exp(-np.maximum(0.0, t - t0) / tau)
        design = np.column_stack([np.ones_like(x), x])
        coef, *_ = np.linalg.lstsq(design, y, rcond=None)
        if coef[1] <= 0:
            continue
        sse = float(np.sum((y - design @ coef) ** 2))
        if best is None or sse < best["sse"]:
            best = {"form": "asymptotic", "r0": float(coef[0]), "rinf": float(coef[1]), "tau_days": float(tau),
                    "t0": t0, "sse": sse, "n": int(t.size), "onset": onset is not None}
    return best


def choose_trend(days, rf):
    """Linear or Kern-Seaton fouling trend, with or without an induction period, chosen by AIC.

    Fouling often starts after a clean spell (an induction period), so the onset day is
    scanned. Every extra parameter has to earn its place.
    """
    t, y = _clean(days, rf)
    if t.size < 3:
        return None
    n = t.size

    def aic(f, k):
        return n * math.log(max(f["sse"], 1e-30) / n) + 2 * k

    candidates = []
    for f, k in ((fit_linear(t, y), 2), (fit_asymptotic(t, y), 3)):
        if f:
            candidates.append((aic(f, k), f))
    if n >= 8:
        for onset in np.arange(t.min() + 2, t.max() - 4, 1.0):
            for f, k in ((fit_linear(t, y, onset), 3), (fit_asymptotic(t, y, onset), 4)):
                if f and (f["form"] != "linear" or f["rate_per_day"] > 0):
                    candidates.append((aic(f, k), f))
    candidates.sort(key=lambda c: c[0])
    best = candidates[0][1]
    # A Kern-Seaton fit whose time constant runs far past the data is a straight line in disguise.
    if best["form"] == "asymptotic" and best["tau_days"] > 3 * (t.max() - best["t0"]):
        lin = [c for c in candidates if c[1]["form"] == "linear" and c[1]["onset"] == best["onset"]]
        if lin:
            best = lin[0][1]
    return best


def trend_value(trend, days):
    t = np.asarray(days, float)
    if trend is None:
        return np.full_like(t, np.nan)
    x = np.maximum(0.0, t - trend["t0"])
    if trend["form"] == "linear":
        return trend["intercept"] + trend["rate_per_day"] * x
    return trend["r0"] + trend["rinf"] * (1 - np.exp(-x / trend["tau_days"]))


def days_to_reach(trend, level, start_day, horizon_days=1500):
    """First day (relative to the same origin) the trend reaches ``level``, or None."""
    if trend is None or level is None:
        return None
    grid = np.arange(start_day, start_day + horizon_days, 0.25)
    values = trend_value(trend, grid)
    hit = np.flatnonzero(values >= level)
    return float(grid[hit[0]]) if hit.size else None


def optimal_cleaning(trend, cost_per_rf_hour, cleaning_cost, cycle_start_day, current_day):
    """Cleaning interval that minimizes (cleaning cost + lost-duty cost) per day.

    ``cost_per_rf_hour`` converts fouling resistance to lost-duty cost per hour (fitted
    from the audit's own data). The fouling trend is re-zeroed at the cycle start.
    """
    if trend is None or not cost_per_rf_hour or not cleaning_cost or cost_per_rf_hour <= 0:
        return None
    base = float(trend_value(trend, [cycle_start_day])[0])
    grid = np.arange(cycle_start_day + 1, cycle_start_day + 1500, 0.5)
    rf = np.maximum(trend_value(trend, grid) - base, 0)
    loss = np.cumsum(rf * cost_per_rf_hour * 24 * 0.5)
    rate = (cleaning_cost + loss) / (grid - cycle_start_day)
    i = int(np.argmin(rate))
    if i == len(grid) - 1:
        return None
    day = float(grid[i])
    # Cost of the next 30 days of fouling compared with a just-cleaned exchanger.
    ahead = np.arange(max(current_day, cycle_start_day), max(current_day, cycle_start_day) + 30, 0.5)
    wait_cost = float(np.sum(np.maximum(trend_value(trend, ahead) - base, 0) * cost_per_rf_hour * 24 * 0.5))
    return {"interval_days": day - cycle_start_day, "day": day, "cost_per_day": float(rate[i]),
            "wait_30_days_cost": wait_cost}
