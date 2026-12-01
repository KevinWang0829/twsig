"""Daily state, market-wide part: sharp-fall notice, rebound day with its limit-up list, trend state.

Everything comes from `signals.shock.table` and `signals.trend.state` run on the listed total-return
index cut at `date`; the rule file only supplies evidence levels (and is checked against the signal
modules' registered constants).
"""
from __future__ import annotations

import pandas as pd

from twsig import config
from twsig.backtest import spec
from twsig.daily import inputs
from twsig.signals import shock, trend


def _check_rules(rules: dict) -> None:
    """The rule file mirrors the registered constants; a file from another code version must not mislabel."""
    want = {("shock", "drop"): -shock.STRESS, ("shock", "spacing"): shock.ALERT_SPACING,
            ("trend", "ma"): spec.TREND_MA, ("trend", "default_on"): inputs.DEFAULT_SETTINGS["trend_rule"]}
    for (sec, key), const in want.items():
        got = (rules.get(sec) or {}).get(key)
        if got != const:
            raise ValueError(f"rule file {sec}.{key} = {got!r} differs from the code's registered {const!r}")
    for sec, key in (("shock", "level"), ("rebound", "level"), ("rebound", "limit_up_level"), ("trend", "level")):
        if not isinstance((rules.get(sec) or {}).get(key), str):
            raise ValueError(f"rule file {sec}.{key} is missing or not a string")


def _num(x):
    return None if pd.isna(x) else float(x)


def _name(names: dict, code) -> str:
    v = names.get(code)
    return v if isinstance(v, str) else ""


def _limit_up(P, market: str, date: str, names: dict) -> list:
    if P is None:
        raise ValueError(f"{date} is a rebound day but no {market} panel was given")
    if date not in P.dates:
        raise ValueError(f"{date} is not a date of the {market} panel (the panel must cover the day)")
    hit = P.lu.loc[date].astype(bool) & P.univ.loc[date].astype(bool)
    return [{"code": str(c), "name": _name(names, c), "market": market} for c in sorted(hit.index[hit.values])]


def state(index: pd.DataFrame, date: str, rules: dict, P_twse, P_otc, names: dict) -> dict:
    _check_rules(rules)
    s = index[config.TR_INDEX].astype(float)
    s = s[s.index <= date]
    if date not in s.index:
        raise ValueError(f"{date} is not an index session")
    pos = len(s) - 1
    tb = shock.table(s)
    row = tb.loc[date]

    alerts = tb.index[tb.shock_alert.values]
    last = str(alerts[-1]) if len(alerts) else None
    since = pos - s.index.get_loc(last) if last else None

    tstate = trend.state(s)
    month = pd.Index(s.index).astype(str).str[:7]
    opens = pd.Series(month != pd.Series(month).shift(1).values, index=s.index)
    opens.iloc[0] = False                                   # the series' first session has no previous state
    flipped = opens & (tstate != tstate.shift(1))
    flips = flipped.index[flipped.values]

    rebound_today = bool(row.rebound_day)
    limit_up, markets = [], ["twse"] if P_otc is None else ["twse", "tpex"]
    if rebound_today:
        limit_up = _limit_up(P_twse, "twse", date, names)
        if P_otc is not None:
            limit_up += _limit_up(P_otc, "tpex", date, names)

    return {
        "date": date,
        "index_close": float(s.loc[date]),
        "dd20": _num(row.dd20),
        "shock": {"alert_today": bool(row.shock_alert), "last_alert": last, "sessions_since": since,
                  "above200": bool(row.above200), "level": rules["shock"]["level"]},
        "rebound": {"today": rebound_today, "level": rules["rebound"]["level"], "limit_up": limit_up,
                    "limit_up_markets": markets, "limit_up_level": rules["rebound"]["limit_up_level"]},
        "trend": {"out": bool(tstate.loc[date]), "since": str(flips[-1]) if len(flips) else None,
                  "changed_today": bool(flipped.loc[date]),
                  "out_if_month_ends_today": bool(trend.below(s)[pos]), "level": rules["trend"]["level"]},
    }
