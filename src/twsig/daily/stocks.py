"""Daily state, per-stock part: what the researched rules say today about one holding, sold stock or idea.

Every value comes from the registered signal functions (`signals.revenue`, `signals.exitline`,
`signals.crowd`, `signals.washout`) and the 60-session mean, high and buy-back condition of `signals.exitline`
(shared with `backtest/market.build`), read only on rows dated on or before the state date. Days are
market sessions of the stock's own market; on a day the stock did not trade its adjusted close is the
carried-forward one (as the panel builds it). The format is documented in docs/每日狀態格式.md.
"""
from __future__ import annotations

from functools import cached_property

import numpy as np
import pandas as pd

from twsig import config
from twsig.backtest import spec
from twsig.panel import Panel
from twsig.signals import crowd, exitline, revenue, washout

ROLES = ("holding", "sold", "idea")
REF_KEY = {"holding": "buy_date", "sold": "sell_date", "idea": "date"}
EXIT_RULES = ("MA60", "T15")            # the single-line rules the daily state supports
ACTIVE_SESSIONS = 60                    # a halted stock: no trade in this many sessions up to the date
WASHOUT_LOOKBACK = 250                  # latest crash event within this many sessions
REFERENCE_MARKET = "twse"               # the crowd reference was built on the listed market
KEYS = ("code", "name", "market", "role", "status", "core", "effective_date", "close", "traded_today",
        "in_universe", "tested", "joined_from", "as_of", "input", "revenue", "exit", "rebuy", "crowd", "notices", "washout",
        "since")


class Refused(ValueError):
    """The daily state cannot be built as asked (date, rule file, unsupported rule); the message is safe to print."""


def check_rules(rules: dict) -> None:
    """The rule file must name a supported exit rule and mirror the code's registered constants."""
    rule = (rules.get("exit") or {}).get("rule")
    if rule not in EXIT_RULES:
        raise Refused(f"the daily state does not support the exit rule {rule!r} (supported: {', '.join(EXIT_RULES)})")
    want = {("exit", "ma_days"): spec.MA_DAYS, ("exit", "rebuy_window"): spec.REBUY_WINDOW,
            ("exit", "rebuy_high"): spec.REBUY_HIGH, ("crowd", "runup"): crowd.RUNUP,
            ("crowd", "window"): crowd.RUNUP_WINDOW, ("revenue", "publish_day"): config.REV_PUBLISH_DAY,
            ("core", "etf"): config.CORE_ETF}
    for (sec, key), const in want.items():
        got = (rules.get(sec) or {}).get(key)
        if got != const:
            raise Refused(f"rule file {sec}.{key} = {got!r} differs from the code's registered {const!r}")
    for sec, key in (("revenue", "level"), ("exit", "level"), ("exit", "rebuy_level"), ("crowd", "level"),
                     ("notices", "level")):
        if not isinstance((rules.get(sec) or {}).get(key), str):
            raise Refused(f"rule file {sec}.{key} is missing or not a string")
    if not isinstance((rules.get("exit") or {}).get("rebuy"), bool):
        raise Refused("rule file exit.rebuy is missing or not true/false")
    if not isinstance((rules.get("washout") or {}).get("enabled"), bool):
        raise Refused("rule file washout.enabled is missing or not true/false")


def _f(x):
    """A JSON float; NaN becomes None."""
    return None if x is None or pd.isna(x) else float(x)


class Day:
    """One market's panel on the state date, with the whole-panel signals computed once for all its stocks.

    `P` may extend past `date`: only rows on or before `date` are read (the crash classification reads
    40 sessions after an event only once those sessions are on or before `date`)."""

    def __init__(self, P: Panel, market: str, date: str, notices: pd.DataFrame):
        if date not in P.dates:
            raise ValueError(f"{date} is not a session of the {market} panel")
        self.P, self.market, self.date, self.notices = P, market, date, notices
        self.pos = int(P.dates.get_loc(date))

    @cached_property
    def ratio(self) -> pd.Series:
        return revenue.ratio_asof(self.P).loc[self.date]

    @cached_property
    def rank_pool(self) -> np.ndarray:
        """Sorted ratios of the in-range stocks of this market on the date (ratio known)."""
        r = self.ratio[self.P.univ.loc[self.date].astype(bool).values]
        return np.sort(r.dropna().values)

    @cached_property
    def published_today(self) -> bool:
        """The date is the first session of this market on or after day 11 of its month."""
        d = self.date
        if int(d[8:10]) < config.REV_PUBLISH_DAY:
            return False
        if self.pos == 0:
            return True
        prev = self.P.dates[self.pos - 1]
        return prev[:7] != d[:7] or int(prev[8:10]) < config.REV_PUBLISH_DAY

    @cached_property
    def runup(self) -> pd.DataFrame:
        return crowd.runup_events(self.P)

    @cached_property
    def components(self) -> dict:
        return crowd.components(self.P)

    @cached_property
    def crashes(self) -> pd.DataFrame:
        return washout.events(self.P)


def blank(code: str, role: str, item: dict, market, name: str, status: str) -> dict:
    """An entry with only its identity and status (every block null)."""
    out = dict.fromkeys(KEYS)
    out.update(code=code, name=name, market=market, role=role, status=status, core=code == config.CORE_ETF,
               input=dict(item))
    return out


def _revenue(day: Day, code: str, rules: dict) -> dict:
    k = revenue.published_k(day.date)
    r = _f(day.ratio.get(code, np.nan))
    pool = day.rank_pool
    rank = None if r is None or not len(pool) else 100.0 * np.searchsorted(pool, r, side="right") / len(pool)
    return {"month": f"{(k) // 12:04d}-{k % 12 + 1:02d}", "ratio": r, "rank_pct": _f(rank),
            "at_high": None if r is None else bool(r >= 1.0), "published_today": day.published_today,
            "level": rules["revenue"]["level"]}


def _exit(day: Day, code: str, ie: int, close: float, rules: dict) -> dict:
    P, pos, rule = day.P, day.pos, rules["exit"]["rule"]
    if rule not in EXIT_RULES:
        raise Refused(f"the daily state does not support the exit rule {rule!r}")
    adj_full = P.adj[code]
    a = adj_full.values[ie:pos + 1].astype(float)
    ma = exitline.ma60(adj_full).values[ie:pos + 1].astype(float)
    flags = exitline.exit_flags(a, ma)[rule]
    line_adj = ma[-1] if rule == "MA60" else exitline.trailing_line(a, spec.T15)[-1]
    line = _f(line_adj * close / a[-1])
    hits = np.flatnonzero(flags)
    return {"rule": rule, "line": line, "close": close, "distance": None if line is None else close / line - 1.0,
            "breached": bool(flags[-1]), "breached_on": str(P.dates[ie + hits[0]]) if len(hits) else None,
            "breached_at_entry": bool(len(hits) and hits[0] == 0), "level": rules["exit"]["level"]}


def _rebuy(day: Day, code: str, ie: int, rules: dict) -> "dict | None":
    if not rules["exit"]["rebuy"]:
        return None
    P, pos, W = day.P, day.pos, spec.REBUY_WINDOW
    adj = P.adj[code]
    ok = exitline.rebuy_ok(P.univ[code].fillna(False).astype(bool), adj).values
    elapsed = pos - ie
    is_open = 1 <= elapsed <= W
    hits = np.flatnonzero(ok[ie + 1:min(ie + W, pos) + 1])
    return {"sessions_elapsed": elapsed, "sessions_left": max(0, W - elapsed), "window_open": is_open,
            "window_ends": str(P.dates[ie + W]) if ie + W <= pos else None,
            "met_today": bool(is_open and ok[pos]),
            "met_first_on": str(P.dates[ie + 1 + hits[0]]) if len(hits) else None,
            "level": rules["exit"]["rebuy_level"]}


def _crowd(day: Day, code: str, rules: dict, crowd_ref: dict) -> dict:
    lo = max(0, day.pos - ACTIVE_SESSIONS + 1)
    hits = np.flatnonzero(day.runup[code].values[lo:day.pos + 1])
    out = {"active": bool(len(hits)), "event_date": None, "score_pct": None, "top_third": False,
           "reference_market": REFERENCE_MARKET, "level": rules["crowd"]["level"]}
    if len(hits):
        ev = day.P.dates[lo + hits[-1]]
        vals = pd.DataFrame({c: [day.components[c].at[ev, code]] for c in crowd.COMPONENTS})
        sc = _f(crowd.score(vals, {c: np.asarray(crowd_ref["sorted"][c], float) for c in crowd.COMPONENTS}).iloc[0])
        out.update(event_date=str(ev), score_pct=None if sc is None else 100.0 * sc,
                   top_third=bool(sc is not None and sc >= crowd_ref["terc"][1]))
    return out


def _notices(day: Day, code: str, rules: dict) -> list:
    n = day.notices
    rows = n[n.code == code]
    return [{"kind": r.kind, "start": r.start, "end": r.end, "detail": r.detail, "new_today": r.start == day.date,
             "level": rules["notices"]["level"]}
            for r in rows.itertuples()]


def _washout(day: Day, code: str, rules: dict) -> "dict | None":
    if not rules["washout"]["enabled"]:
        return None
    lo = max(0, day.pos - WASHOUT_LOOKBACK + 1)
    hits = np.flatnonzero(day.crashes[code].values[lo:day.pos + 1])
    if not len(hits):
        return None
    ev_pos = lo + hits[-1]
    ev = str(day.P.dates[ev_pos])
    if day.pos - ev_pos < washout.HORIZON:
        state = "pending"
    else:
        v = washout.classify(day.P, pd.DataFrame({"date": [ev], "code": [code]}))[0]
        state = "neither" if np.isnan(v) else ("washed" if v == 1.0 else "rebuilt")
    return {"state": state, "event_date": ev, "level": rules["washout"]["level"]}


def _since(day: Day, code: str, ie: int, role: str, item: dict, core_adj) -> dict:
    P, pos = day.P, day.pos
    a = P.adj[code].values
    sr = float(a[pos] / a[ie] - 1.0)
    out = {"from": str(P.dates[ie]), "stock_return": sr, "core_return": None}
    if core_adj is not None:
        c = core_adj.dropna()
        c0, c1 = c[c.index <= P.dates[ie]], c[c.index <= day.date]
        if len(c0) and len(c1):
            out["core_return"] = float(c1.iloc[-1] / c0.iloc[-1] - 1.0)
    if role == "holding":
        close0 = float(P.close[code].ffill().values[ie])
        out["return_on_price"] = (1.0 + sr) * close0 / float(item["price"]) - 1.0
    return out


def state(day: Day, item: dict, role: str, rules: dict, crowd_ref: dict, core_adj, name: str) -> dict:
    """The entry for one input item of `role` in the market of `day` (its code is in that market).

    Statuses decided here, in this order: future_date, before_data, not_trading, ok. `core_adj` is the
    adjusted close of 0050 on listed sessions (None: core_return is null)."""
    if role not in ROLES:
        raise ValueError(f"unknown role {role!r}")
    P, pos, code, date = day.P, day.pos, item["code"], day.date
    ref = item[REF_KEY[role]]
    out = blank(code, role, item, day.market, name, "ok")
    have = code in P.codes
    if have:
        close = _f(P.close[code].ffill().values[pos])
        traded = P.traded[code].values.astype(bool)
        out.update(close=close, traded_today=bool(traded[pos]),
                   in_universe=bool(P.univ[code].fillna(False).values[pos]))
        out["tested"] = out["in_universe"]
    else:
        out.update(traded_today=False, in_universe=False, tested=False)
    first = str(P.dates[np.flatnonzero(traded)[0]]) if have and traded[:pos + 1].any() else None
    if ref > date:
        out["status"] = "future_date"
        return out
    if first is None or ref < first:
        out["status"] = "before_data"
        return out
    ie = int(P.dates.searchsorted(ref))           # the first session on or after the reference date
    out["effective_date"] = str(P.dates[ie])
    if not traded[max(0, pos - ACTIVE_SESSIONS + 1):pos + 1].any():
        out["status"] = "not_trading"
        return out

    out["revenue"] = _revenue(day, code, rules)
    out["notices"] = _notices(day, code, rules)
    out["washout"] = _washout(day, code, rules)
    signals = not out["core"]       # no buy/sell signal for the core position (design 六): no exit, rebuy, crowd
    if role == "holding" and signals:
        out["exit"] = _exit(day, code, ie, close, rules)
    if role == "sold" and signals:
        out["rebuy"] = _rebuy(day, code, ie, rules)
    if role in ("holding", "idea"):
        if signals:
            out["crowd"] = _crowd(day, code, rules, crowd_ref)
        out["since"] = _since(day, code, ie, role, item, core_adj)
    return out
