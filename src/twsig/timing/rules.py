"""The stock-level timing directions, each a `trades.Rule` against the 60-day-mean exit.

Every flag on a session uses only what is known when it acts: closes and revenue public up to that
session (an exit flag acts at the next open), US closes dated strictly before it (`state`,
`directions.us_aligned`), and for flags acting at the session's own open (`wait_buy`, `wait_sell`) a
US mapping fitted on sessions before it.
"""
from __future__ import annotations

import math
import numbers

import numpy as np
import pandas as pd

from twsig.panel import Panel
from twsig.pick.directions import us_aligned, us_fit
from twsig.signals import revenue
from twsig.timing import state
from twsig.timing.trades import Rule, base_rule

REV_HOLD = {"ratio": 1.0, "floor": 0.25}
PANIC = {"mode": "hold", "level": 30.0, "floor": 0.25, "fast": 20}
GATE = {"vix": 30.0, "rate": "none"}
US_NIGHT = {"move": 0.02, "window": 250, "refit": 20, "min_obs": 200}
REL_BREAK = {"days": 60, "floor": 0.25}
CONFIRM = {"days": 3}

CHOICES = {"mode": ("hold", "early"), "rate": state.RATE_STATES, "freq": ("daily", "monthly")}
INT_MIN = {"days": 1, "fast": 1, "window": 1, "refit": 1, "min_obs": 3}
POSITIVE = ("ratio", "level", "move")       # real parameters that must be > 0


def parse(defaults: dict, params: dict | None) -> dict:
    """`defaults` updated with `params`, checked: no unknown key, strings among their choices, integers
    whole and >= their minimum, every other value a finite real number (not a bool) in its range."""
    params = dict(params or {})
    unknown = set(params) - set(defaults)
    if unknown:
        raise ValueError(f"unknown parameters {sorted(unknown)}; expected {sorted(defaults)}")
    out = {**defaults, **params}
    for k, v in out.items():
        if k in CHOICES:
            if not isinstance(v, str) or v not in CHOICES[k]:
                raise ValueError(f"{k} must be one of {CHOICES[k]}, got {v!r}")
            continue
        if isinstance(v, bool) or not isinstance(v, numbers.Real) or not math.isfinite(v):
            raise ValueError(f"{k} must be a finite number, got {v!r}")
        if k in INT_MIN:
            if not float(v).is_integer() or v < INT_MIN[k]:
                raise ValueError(f"{k} must be an integer >= {INT_MIN[k]}, got {v!r}")
            out[k] = int(v)
            continue
        out[k] = float(v)
        if k in POSITIVE and not out[k] > 0:
            raise ValueError(f"{k} must be > 0, got {v!r}")
        if k == "floor" and not 0 < out[k] < 1:
            raise ValueError(f"floor must be in (0, 1), got {v!r}")
        if k == "vix" and out[k] < 0:
            raise ValueError(f"vix must be >= 0, got {v!r}")
    return out


def _sessions(P: Panel) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(pd.to_datetime(P.dates))


def _by_session(flag: pd.Series, P: Panel) -> np.ndarray:
    """A per-session bool Series as a dates x codes array."""
    return np.repeat(flag.to_numpy(bool)[:, None], len(P.codes), axis=1)


def rev_hold(P: Panel, params: dict | None = None) -> Rule:
    """Keep holding through a close below the 60-day mean while the revenue ratio (`ratio_asof`) is at
    least `ratio`; no revenue counts as not strong. `floor` as in `Rule`."""
    p = parse(REV_HOLD, params)
    ratio = revenue.ratio_asof(P).to_numpy(float)
    with np.errstate(invalid="ignore"):
        strong = ratio >= p["ratio"]
    return Rule(exit=base_rule(P).exit & ~strong, floor=p["floor"])


def panic(P: Panel, macro: pd.DataFrame, params: dict | None = None) -> Rule:
    """Selling in a panic (VIX >= `level`, seen from the previous US day).

    mode "hold": a close below the 60-day mean does not sell during a panic; `floor` as in `Rule`.
    mode "early": also sell after a panic close below the `fast`-session mean; no floor."""
    p = parse(PANIC, params)
    below = base_rule(P).exit
    fear = _by_session(state.bad(_sessions(P), macro, p["level"], "none"), P)
    if p["mode"] == "hold":
        return Rule(exit=below & ~fear, floor=p["floor"])
    fast = P.adj.rolling(p["fast"], min_periods=p["fast"]).mean()
    under = (P.adj < fast).to_numpy(bool)
    return Rule(exit=below | (fear & under), floor=None)


def gate(P: Panel, macro: pd.DataFrame, params: dict | None = None) -> Rule:
    """No new purchase on a signal day in a bad market state (`state.bad` with `vix`, `rate`)."""
    p = parse(GATE, params)
    if p["vix"] == 0 and p["rate"] == "none":
        raise ValueError("gate needs vix > 0 or a rate state other than 'none'")
    skip = _by_session(state.bad(_sessions(P), macro, p["vix"], p["rate"]), P)
    return Rule(exit=base_rule(P).exit, skip=skip)


def us_night(P: Panel, us: pd.DataFrame, params: dict | None = None) -> Rule:
    """Move a purchase (sale) due at a session's open to the next open when the stock's US counterpart
    fell (rose) by at least `move` overnight.

    The counterpart is `us_fit`'s mapping (look 1) from the latest refit strictly before the session, so
    the fit never includes the session's own close. The overnight move on session q is the counterpart's
    aligned close on q over that on q-1 (US closes dated before q). No mapping or no move: no wait."""
    p = parse(US_NIGHT, params)
    T, N = P.adj.shape
    wait_buy, wait_sell = np.zeros((T, N), bool), np.zeros((T, N), bool)
    _, best_s, _, cands = us_fit(P, us, {"window": p["window"], "refit": p["refit"],
                                            "min_obs": p["min_obs"], "look": 1})
    if cands and T > 1:
        C = us_aligned(_sessions(P), us[cands]).to_numpy(float)
        q = np.arange(1, T)
        s = best_s[(q - 1) // p["refit"]]                  # latest refit at or before q - 1
        x = np.take_along_axis(C[q] / C[q - 1] - 1.0, np.clip(s, 0, None), axis=1)
        x = np.where(s >= 0, x, np.nan)
        with np.errstate(invalid="ignore"):
            wait_buy[1:] = x <= -p["move"]
            wait_sell[1:] = x >= p["move"]
    return Rule(exit=base_rule(P).exit, wait_buy=wait_buy, wait_sell=wait_sell)


def rel_break(P: Panel, index: pd.Series, params: dict | None = None) -> Rule:
    """A close below the 60-day mean sells only when the stock also fell against the market: its price
    relative to `index` (adjusted close over the index, the index carried forward) is below that ratio's
    `days`-session mean. Fewer than `days` values: no sale. `floor` as in `Rule`."""
    p = parse(REL_BREAK, params)
    ix = pd.Series(index, dtype=float).reindex(P.dates).ffill().to_numpy()
    rel = P.adj.div(pd.Series(ix, index=P.adj.index), axis=0)
    mean = rel.rolling(p["days"], min_periods=p["days"]).mean()
    with np.errstate(invalid="ignore"):
        weak = (rel < mean).to_numpy(bool)
    return Rule(exit=base_rule(P).exit & weak, floor=p["floor"])


def parse_confirm(params: dict | None) -> dict:
    p = parse(CONFIRM, params)
    if p["days"] < 2:
        raise ValueError(f"days must be >= 2 (1 is the base rule), got {p['days']!r}")
    return p


def confirm(P: Panel, params: dict | None = None) -> Rule:
    """Sell only after `days` sessions in a row (the session itself included) closed below the 60-day
    mean; one close back at or above it, or without a mean, starts the count again."""
    p = parse_confirm(params)
    below = pd.DataFrame(base_rule(P).exit.astype(float), index=P.adj.index, columns=P.adj.columns)
    run = below.rolling(p["days"], min_periods=p["days"]).sum()
    return Rule(exit=(run == p["days"]).to_numpy(bool))
