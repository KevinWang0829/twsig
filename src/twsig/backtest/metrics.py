"""Registered metrics of the full backtest (registrations/完整回測登記.md, 指標).

A curve is a list of trading dates with one daily closing value each. A segment is the curve cut to
a period and rebased so that its base is 1: the full period and 2007-2018 are based on the starting
capital before the first open of spec.START (base date = that day), the 2019-onward segment on the
last close before 2019-01-01 (base date = that day). The base counts as a high point.
"""
from __future__ import annotations

from datetime import date

import numpy as np

from twsig.backtest import spec

DAYS_PER_YEAR = 365.25
SUMMARY_KEYS = ("cagr", "mdd", "worst_year", "worst_year_label", "worst_year_partial",
                "recovery_days", "recovery_open")


def _day(s: str) -> date:
    return date.fromisoformat(s)


def summarize(dates, value, period, base_value: float, base_date: str) -> dict:
    """Metrics of the curve `dates`/`value` cut to `period` = (first, last) date, inclusive.

    `base_value` is the segment's starting value and `base_date` its date: either the first date in
    the period (the base stands before that day's first open, trading position 0 like that day) or
    an earlier date (the previous trading day's close, position -1).
      cagr: (end / base) ** (365.25 / calendar days from base_date to the last date) - 1
      mdd: largest fall from a running high (base included) to a later close, <= 0
      worst_year: smallest calendar-year return, each year from the previous year's last close
        (the first year from the base); worst_year_partial: that year is the period's last year and
        the period ends before its 31 December; ties go to the earlier year
      recovery_days: largest number of trading days from a running high to the first later close
        not below it (0 if the curve never falls below a high); a high not regained by the end is
        counted to the end, and recovery_open says the largest one is such an open stretch
    """
    d = list(dates)
    v = np.asarray(value, dtype=float)
    if v.ndim != 1 or len(d) != v.size:
        raise ValueError(f"dates ({len(d)}) and value ({v.shape}) must match")
    first, last = period
    sel = [i for i, x in enumerate(d) if first <= x <= last]
    if not sel:
        raise ValueError(f"no dates in period {period}")
    seg_d = d[sel[0]:sel[-1] + 1]
    if not (np.isfinite(base_value) and base_value > 0):
        raise ValueError(f"base value must be positive, got {base_value}")
    if base_date > seg_d[0]:
        raise ValueError(f"base date {base_date} is after the segment's first date {seg_d[0]}")
    seg = v[sel[0]:sel[-1] + 1] / base_value
    if not np.isfinite(seg).all() or (seg <= 0).any():
        raise ValueError("curve values must be finite and positive")
    days = (_day(seg_d[-1]) - _day(base_date)).days
    if days <= 0:
        raise ValueError("a segment needs at least one calendar day")
    cagr = float(seg[-1] ** (DAYS_PER_YEAR / days) - 1.0)

    ext = np.concatenate(([1.0], seg))
    mdd = float(min(0.0, (ext / np.maximum.accumulate(ext) - 1.0).min()))

    years, prev = {}, 1.0
    for i, x in enumerate(seg_d):
        if i + 1 == len(seg_d) or seg_d[i + 1][:4] != x[:4]:
            years[x[:4]] = float(seg[i] / prev - 1.0)
            prev = seg[i]
    label = min(years, key=lambda y: (years[y], y))
    partial = label == seg_d[-1][:4] and last < f"{label}-12-31"

    pos = np.arange(len(seg))
    base_pos = 0 if base_date == seg_d[0] else -1
    peak, peak_pos, below = 1.0, base_pos, False
    longest, is_open = 0, False
    for x, p in zip(seg, pos):
        if x >= peak:
            if below and p - peak_pos > longest:
                longest, is_open = int(p - peak_pos), False
            peak, peak_pos, below = x, p, False
        else:
            below = True
    if below and int(pos[-1] - peak_pos) >= longest:
        longest, is_open = int(pos[-1] - peak_pos), True
    return {"cagr": cagr, "mdd": mdd, "worst_year": years[label], "worst_year_label": label,
            "worst_year_partial": bool(partial), "recovery_days": longest, "recovery_open": is_open}


def summarize_periods(dates, value, base_value: float = 1.0, periods: dict | None = None) -> dict:
    """{period key: summarize(...)} with the registered bases.

    A period starting on the curve's first date is based on `base_value` at that date; a later
    period on the last close before it. A period starting before the curve is an error."""
    periods = spec.PERIODS if periods is None else periods
    d = list(dates)
    v = np.asarray(value, dtype=float)
    out = {}
    for key, (first, last) in periods.items():
        if first == d[0]:
            base = (float(base_value), d[0])
        elif first > d[0]:
            i = max(i for i, x in enumerate(d) if x < first)
            base = (float(v[i]), d[i])
        else:
            raise ValueError(f"period {key} starts {first}, before the curve's first date {d[0]}")
        out[key] = summarize(d, v, (first, last), *base)
    return out


def spread(runs: list) -> dict:
    """Across runs with the same keys: numbers -> {median, p10, p90} (numpy.median; numpy.percentile
    with its default linear interpolation); booleans -> {n_true, n}; strings -> {counts: {value: n}}."""
    if not runs:
        raise ValueError("spread needs at least one run")
    keys = set(runs[0])
    if any(set(r) != keys for r in runs):
        raise ValueError("all runs must have the same keys")
    out = {}
    for k in sorted(keys):
        xs = [r[k] for r in runs]
        if all(isinstance(x, (bool, np.bool_)) for x in xs):
            out[k] = {"n_true": int(sum(bool(x) for x in xs)), "n": len(xs)}
        elif all(isinstance(x, str) for x in xs):
            c = {}
            for x in xs:
                c[x] = c.get(x, 0) + 1
            out[k] = {"counts": dict(sorted(c.items()))}
        elif all(isinstance(x, (int, float, np.integer, np.floating)) and not isinstance(x, (bool, np.bool_))
                 for x in xs):
            a = np.asarray(xs, dtype=float)
            out[k] = {"median": float(np.median(a)), "p10": float(np.percentile(a, 10)),
                      "p90": float(np.percentile(a, 90))}
        else:
            raise ValueError(f"key {k} mixes value types")
    return out
