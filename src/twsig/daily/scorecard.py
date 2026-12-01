"""The scorecard (`<home>/scorecard.json`, docs/操作清單格式.md section 「成績單檔」): the account's value day by day
against the same money all in 0050, whether the notification record is complete, every sale the final lists asked
for and every purchase candidate with what the user did about it (`items`), how each source of purchases fared
(`sources`), and the ideas (`ideas`).

`account` and `items` read the panels they are given (pandas objects) through their own methods; this module
imports neither pandas nor numpy itself. `record`, `sources`, `ideas` and `dumps` need the standard library,
`notifylog`, `anchor` and `calendar` only. It computes no trading rule: it only adds up what the ledger, the log
and the stored lists say. Prices are read only for the codes of the user's own lists and ledger.
"""
from __future__ import annotations

import bisect
import json
import math

from twsig import anchor, calendar, ledger, notifylog
from twsig.backtest.spec import BUY_WAIT
from twsig.config import CORE_ETF

RECORD_KEYS = ("lines", "days", "backfilled", "late", "missing", "restarted")


def dumps(obj) -> str:
    """Keys sorted, UTF-8 text as is, a final newline; NaN and infinity are refused (ValueError)."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"


def _points(frame, code, last):
    """(dates, values) of the code's non-missing values in a panel's frame up to `last`, oldest first."""
    s = frame[code].dropna()
    s = s[s.index <= last]
    return [str(d) for d in s.index], [float(x) for x in s.values]


def _series(P, code, last, field="close"):
    """`_points` of the code's closes (or another of the panel's frames, `field`) in panel P; None when P is None
    or does not hold the code."""
    return None if P is None or code not in P.codes else _points(getattr(P, field), code, last)


def _at(series, day):
    """The value of the newest date on or before `day` in (dates, values), with its date; None when there is none."""
    i = bisect.bisect_right(series[0], day) - 1
    return None if i < 0 else (series[0][i], series[1][i])


def _close(found, day):
    """The newest close on or before `day` over every panel holding the code (None: none yet)."""
    best = None
    for s in found:
        hit = _at(s, day)
        if hit is not None and (best is None or hit[0] > best[0]):
            best = hit
    return None if best is None else best[1]


def _finite(x: float, what: str) -> float:
    if not math.isfinite(x):
        raise ValueError(f"the scorecard's {what} is not a finite number")
    return float(x)


VALUE_EVENTS = ("cash", "open", "buy", "set_cash", "other")   # the events that can bring value into the book


def first_value_day(events: list) -> "str | None":
    """The date of the first live (not voided) event that carries value (`VALUE_EVENTS`; a `set_shares` needs a
    lot that already exists, so it never does); None when there is none. Events dated before it (an idea, a
    setting, a `manage`) hold no money, so the account does not start with them."""
    days = [e["date"] for e in ledger.live(events) if e["type"] in VALUE_EVENTS]
    return min(days) if days else None


def account(events: list, panels: dict, extra_value, first: str, last: str) -> dict:
    """{"dates", "value", "benchmark", "flows"} over the listed sessions (the dates of the "twse" panel) from
    `first`, or from `first_value_day(events)` when that is later, to `last`. `value[t]`: the book on that day
    (`ledger.book(events, asof=day)`): cash, plus each lot's shares times the code's newest close on or before
    that day in any panel (its cost per share when no panel has one), plus `extra_value(key, shares, value, day)`
    for each other asset. `benchmark[t]`: units of 0050 (adjusted close `c`) bought with value[0] on the first
    day, plus `amount / c[d]` for each flow on the first session `d` on or after its event's date. A flow is a
    live `cash` event (`amount`) or a live `open` (shares times the code's newest close on or before `d`, its
    cost per share when there is none) dated after the first day; one dated on or before the first day is
    already in value[0], one whose session is after `last` is left out. `dividend`, `set_cash`, `set_shares` and
    `other` are never flows. `flows` lists the counted ones, by (date, seq): {date: d, amount, kind: "cash" or
    "open", code: the open's code, null for cash}. No event that carries value, or no session in the range:
    empty lists. 0050 not in the "twse" panel, or without an adjusted close on or before the first day:
    ValueError."""
    P = panels["twse"]
    if CORE_ETF not in P.codes:
        raise ValueError(f"{CORE_ETF} is not in the listed panel: the scorecard has no benchmark")
    start = first_value_day(events)
    if start is None:
        return {"dates": [], "value": [], "benchmark": [], "flows": []}
    first = max(first, start)
    dates = [str(d) for d in P.dates if first <= str(d) <= last]
    if not dates:
        return {"dates": [], "value": [], "benchmark": [], "flows": []}
    adj = _points(P.adj, CORE_ETF, last)
    c = []
    for d in dates:
        hit = _at(adj, d)
        if hit is None:
            raise ValueError(f"{CORE_ETF} has no adjusted close on or before {d}: the scorecard has no benchmark")
        c.append(hit[1])

    codes = sorted({e["code"] for e in events if e["type"] in ("open", "buy")})
    prices = {code: [s for s in (_series(panels.get(m), code, last) for m in ("twse", "tpex")) if s is not None]
              for code in codes}
    value = []
    for d in dates:
        bk = ledger.book(events, asof=d)
        v = bk["cash"]
        for lot in bk["lots"]:
            px = _close(prices[lot["code"]], d)
            v += lot["shares"] * (lot["cost"] if px is None else px)
        for o in bk["others"]:
            v += float(extra_value(o["key"], o["shares"], o["value"], d))
        value.append(_finite(v, f"value on {d}"))

    add = {}
    for e in ledger.live(events):                  # in (date, seq) order
        if e["type"] not in ("cash", "open") or e["date"] <= dates[0]:
            continue
        i = bisect.bisect_left(dates, e["date"])
        if i >= len(dates):
            continue
        if e["type"] == "cash":
            flow = {"amount": float(e["amount"]), "kind": "cash", "code": None}
        else:
            px = _close(prices[e["code"]], dates[i])
            flow = {"amount": _finite(e["shares"] * (e["cost"] if px is None else px), f"open on {dates[i]}"),
                    "kind": "open", "code": e["code"]}
        add.setdefault(i, []).append(flow)
    units = value[0] / c[0]
    benchmark, flows = [], []
    for t, d in enumerate(dates):
        for flow in add.get(t, []):
            units += flow["amount"] / c[t]
            flows.append({"date": d, **flow})
        benchmark.append(_finite(units * c[t], f"benchmark on {d}"))
    return {"dates": dates, "value": value, "benchmark": benchmark, "flows": flows}


def unreadable(problems: list) -> dict:
    """The record of a log with problems: every count null, only the problems."""
    return {**{k: None for k in RECORD_KEYS}, "problems": list(problems)}


def record(log_path, anchor_path, sessions: list, closed_days: set) -> dict:
    """{"lines", "days", "backfilled", "late", "missing", "restarted", "problems"} of the notification log.
    `lines`: its line count; `days`: its `day` lines; `backfilled`: how many of them are back-filled; `late`: the
    dates of the day lines not back-filled that were not written before 09:00 Taipei time on the next session
    (`calendar.next_session` with `closed_days`); `missing`: the `sessions` from the first day line (after a
    restart line with a `resume_after`: from the first session after it) to the last day line that have no day
    line; `restarted`: whether the log begins with a restart line. When `anchor.check` finds problems, only
    `problems` is given and every other value is null."""
    problems = anchor.check(log_path, anchor_path)
    if problems:
        return unreadable(problems)
    days = notifylog.day_lines(log_path)
    restart = notifylog.restart_line(log_path)
    late = [x["date"] for x in days
            if not x["backfilled"] and not notifylog.on_time(x, calendar.next_session(x["date"], closed_days))]
    missing = []
    if days:
        have = {x["date"] for x in days}
        after = None if restart is None else restart["detail"]["resume_after"]
        lo, hi = days[0]["date"], days[-1]["date"]
        missing = [s for s in sessions
                   if (s > after if after is not None else s >= lo) and s <= hi and s not in have]
    return {"lines": notifylog.tail(log_path)["count"], "days": len(days),
            "backfilled": sum(1 for x in days if x["backfilled"]), "late": late, "missing": missing,
            "restarted": restart is not None, "problems": []}


# ---- every listed sale and candidate, each source of purchases, the ideas

class _Prices:
    """The adjusted closes and opens of the user's own codes up to `date`: each code from the first loaded panel
    holding it, in the order of its own market (when known), "twse", "tpex"."""

    def __init__(self, panels: dict, date: str):
        self.panels, self.date, self._memo = panels, date, {}
        P = panels.get("twse")
        self.sessions = [] if P is None else [str(d) for d in P.dates if str(d) <= date]

    def series(self, code, market, field):
        key = (code, market, field)
        if key not in self._memo:
            found = None
            for m in dict.fromkeys([market, "twse", "tpex"]):
                found = _series(self.panels.get(m), code, self.date, field) if m else None
                if found is not None:
                    break
            self._memo[key] = found
        return self._memo[key]

    def between(self, after: str, before: str) -> int:
        """The listed sessions (up to the date) after `after` and before `before`."""
        return max(0, bisect.bisect_left(self.sessions, before) - bisect.bisect_right(self.sessions, after))

    def after(self, day: str) -> int:
        """The listed sessions after `day`, up to the date."""
        return len(self.sessions) - bisect.bisect_right(self.sessions, day)

    def returns(self, code, market, start):
        """(stock, core): adjusted returns from the close of `start` (the newest on or before it) to the close of
        the date; (None, None) when either cannot be had (no prices, `start` after the date)."""
        if start > self.date:
            return None, None
        out = []
        for c, m in ((code, market), (CORE_ETF, "twse")):
            s = self.series(c, m, "adj")
            a0 = None if s is None else _at(s, start)
            a1 = None if s is None else _at(s, self.date)
            if a0 is None or a1 is None or not a0[1] > 0:
                return None, None
            r = a1[1] / a0[1] - 1.0
            if not math.isfinite(r):
                return None, None
            out.append(float(r))
        return out[0], out[1]

    def open_on(self, code, market, day):
        """The open of `day` itself; None when the code has none that day."""
        s = self.series(code, market, "open")
        if s is None:
            return None
        i = bisect.bisect_left(s[0], day)
        return float(s[1][i]) if i < len(s[0]) and s[0][i] == day else None


def _list(p: dict) -> dict:
    """What the scorecard reads of one final plan file: {date, sells, candidates, amount, slots, closes}, where
    `slots` is {"entry": slots.entry_slots, "rebuy": slots.rebuy_slots}. A file that lacks any of it raises
    ValueError naming the list's day (a final file is never repaired or skipped)."""
    day = p.get("date") if isinstance(p, dict) else None
    try:
        return {"date": p["date"],
                "sells": [{k: s[k] for k in ("code", "name", "market", "signal_date", "close", "shares")}
                          for s in p["sells"]],
                "candidates": [{k: c[k] for k in ("code", "name", "market", "kind", "close")}
                               for c in p["candidates"]],
                "amount": p["slots"]["amount"],
                "slots": {"entry": p["slots"]["entry_slots"], "rebuy": p["slots"]["rebuy_slots"]},
                "closes": dict(p["closes"])}
    except (KeyError, TypeError, AttributeError, ValueError) as e:
        raise ValueError(f"the list of {day} cannot be read for the scorecard "
                         f"({type(e).__name__}: {' '.join(str(e).split())})") from e


def _num(x):
    return None if x is None else float(x)


def _sells(plans, live, prices, managed):
    first = {}
    for p in plans:
        for s in p["sells"]:
            key = (s["code"], s["signal_date"])
            if key not in first:
                first[key] = (p["date"], s)
    by_code = {}
    for (code, _), (listed_on, s) in first.items():
        by_code.setdefault(code, []).append((listed_on, s))
    out = []
    for code, recs in by_code.items():
        recs.sort(key=lambda r: (r[0], r[1]["signal_date"]))
        for i, (listed_on, s) in enumerate(recs):
            nxt = recs[i + 1][0] if i + 1 < len(recs) else None
            skips = sum(1 for e in live if e["type"] == "skip" and e["code"] == code and e["plan_date"] >= listed_on
                        and (nxt is None or e["plan_date"] < nxt))
            fills = [{"date": e["date"], "shares": e["shares"], "price": float(e["price"])} for e in live
                     if e["type"] == "sell" and e["code"] == code and e["date"] > listed_on
                     and (nxt is None or e["date"] <= nxt)]
            if sum(f["shares"] for f in fills) >= s["shares"]:
                status = "done"
            elif code in managed:
                status = "self"
            else:
                status = "open"
            stock, core = prices.returns(code, s["market"], listed_on)
            out.append({"type": "sell", "code": code, "name": s["name"], "market": s["market"],
                        "signal_date": s["signal_date"], "listed_on": listed_on, "plan_close": _num(s["close"]),
                        "shares": s["shares"], "skips": skips, "fills": fills, "status": status,
                        "sessions_late": prices.between(listed_on, fills[0]["date"]) if fills else None,
                        "since": {"stock": stock, "core": core, "higher": None if stock is None else stock > 0}})
    return sorted(out, key=lambda x: (x["signal_date"], x["code"], x["listed_on"]))


def _buys(plans, live, prices, names):
    by_date = {p["date"]: p for p in plans}
    newest = plans[-1]["date"] if plans else None
    ideas = {e["id"]: e for e in live if e["type"] == "idea"}
    rows = {}
    for p in plans:
        for c in p["candidates"]:
            rows.setdefault((c["code"], p["date"]), {"cand": c, "picks": []})
    for e in live:
        if e["type"] == "pick":
            rows.setdefault((e["code"], e["plan_date"]), {"cand": None, "picks": []})
    for e in live:                     # an unpick alone (no candidate, no pick that counts) makes no record
        if e["type"] in ("pick", "unpick") and (e["code"], e["plan_date"]) in rows:
            rows[(e["code"], e["plan_date"])]["picks"].append(e)
    out = []
    for (code, day), r in rows.items():
        c, p = r["cand"], by_date.get(day)
        picks = [e for e in r["picks"] if e["type"] == "pick"]
        last = r["picks"][-1] if r["picks"] else None
        kind = c["kind"] if c is not None else picks[-1]["kind"] if picks else None
        source = None
        if kind == "idea":
            idea = ideas.get(next((e["idea"] for e in reversed(picks) if e["idea"] is not None), None))
            source = None if idea is None else idea["source"]
        market = c["market"] if c is not None else None
        if c is not None:
            name, close = c["name"], _num(c["close"])
        else:
            name = names.get(code)
            close = None if p is None else _num(p["closes"].get(code))
        buys = [e for e in live if e["type"] == "buy" and e["code"] == code and e["source"]["plan_date"] == day]
        fill = None
        if buys:
            b = buys[0]
            o = prices.open_on(code, market, b["date"])
            fill = {"date": b["date"], "shares": b["shares"], "price": float(b["price"]), "open": o,
                    "vs_open": None if o is None or not o > 0 else float(b["price"]) / o - 1.0}
        waited = prices.after(day) >= BUY_WAIT
        if fill is not None:
            status = "bought"
        elif not picks and c is not None and p["slots"][kind] == 0:
            status = "no_slot"                # the rules gave this kind no slot on that list: nothing to pass on
        elif last is not None and last["type"] == "unpick":
            status = "unpicked"
        elif not picks:
            status = "not_picked" if waited or (newest is not None and newest > day) else "open"
        else:
            status = "expired" if waited else "open"
        stock, core = prices.returns(code, market, fill["date"] if fill is not None else day)
        out.append({"type": "buy", "kind": kind, "source": source, "code": code, "name": name, "plan_date": day,
                    "amount": None if p is None else _num(p["amount"]), "plan_close": close,
                    "by": picks[-1]["by"] if picks else None, "fill": fill, "status": status,
                    "since": {"stock": stock, "core": core, "beat": None if stock is None else stock > core}})
    out.sort(key=lambda x: (x["plan_date"], x["code"]))
    picked = {key for key, r in rows.items() if any(e["type"] == "pick" for e in r["picks"])}
    _first_listed(out, [p["date"] for p in plans], picked)
    return out


def _first_listed(buys: list, list_days: list, picked: set) -> None:
    """Set each purchase record's `first_listed`: the list day of the first record of its run. A record R of a
    final list continues the run of the previous record P of the same code and source name when P was not
    `bought` and either R's list is the final list right after P's (`list_days`, oldest first), or P was picked
    (its (code, list day) is in `picked`, whatever became of the pick) and R's list is at most `BUY_WAIT` final
    lists after P's: a picked stock is off the candidate list while its pick waits. A `bought` record ends its
    run; a record of a day with no final list starts and ends its own."""
    index = {d: i for i, d in enumerate(list_days)}
    prev = {}                                      # (code, source name) -> (list index, picked, bought, first_listed)
    for it in buys:                                # by plan_date
        key, i = (it["code"], _source_name(it)), index.get(it["plan_date"])
        before = prev.get(key)
        joined = (i is not None and before is not None and before[0] is not None and not before[2]
                  and (i - before[0] == 1 or (before[1] and 0 < i - before[0] <= BUY_WAIT)))
        it["first_listed"] = before[3] if joined else it["plan_date"]
        prev[key] = (i, (it["code"], it["plan_date"]) in picked, it["status"] == "bought", it["first_listed"])


def items(plans: list, events: list, panels: dict, date: str, state: "dict | None" = None) -> list:
    """One record for every sale the final lists `plans` (oldest first) asked for, keyed (code, signal_date), and
    for every purchase candidate of those lists and every pick in the ledger, keyed (code, plan date): sales
    first, then purchases, each by date (a sale's `signal_date`, a purchase's `plan_date`), then code. Returns
    are adjusted, from a close (the newest on or before the starting day) to the close of `date`, read from
    `panels` ({"twse", "tpex"}: each may be None) for these codes only. A name a list does not give comes from
    `state` (the current daily state: its entry for the code), else null. Voided events never count. A purchase
    record carries `first_listed` (`_first_listed`); a never-picked candidate whose kind had no slot on its list
    (`slots.<kind>_slots` 0) has status `no_slot` instead of `not_picked`."""
    plans = [_list(p) for p in plans]
    live = ledger.live(events)
    prices = _Prices(panels, date)
    managed = ledger.book(events)["managed"]
    names = {}
    for e in (state or {}).get("stocks", []):
        if e.get("name"):
            names.setdefault(e["code"], e["name"])
    return _sells(plans, live, prices, managed) + _buys(plans, live, prices, names)


def _source_name(it) -> str:
    return "idea:" + (it["source"] or "") if it["kind"] == "idea" else str(it["kind"])


def sources(items: list) -> list:
    """The purchases of `items` grouped by source ("entry", "rebuy", "idea:<source>"), sorted by name, counted
    in episodes: the records of one (source name, code, `first_listed`), without the `no_slot` ones. An episode
    with a `bought` record is one `bought` (and `bought_beat` when that record's `since.beat` is true); else one
    whose latest record is `open` is not counted yet; else it is one `not_bought` (and `not_bought_beat` when the
    `since.beat` of its earliest record is true: from the first day the user could have bought). An episode with
    no record left is not counted; a source with no episode counted is not listed."""
    episodes = {}
    for it in items:                               # by plan_date
        if it["type"] == "buy" and it["status"] != "no_slot":
            episodes.setdefault((_source_name(it), it["code"], it["first_listed"]), []).append(it)
    out = {}
    for (name, _, _), recs in episodes.items():
        recs.sort(key=lambda r: r["plan_date"])
        bought = next((r for r in recs if r["status"] == "bought"), None)
        if bought is None and recs[-1]["status"] == "open":
            continue
        k, counted = ("bought", bought) if bought is not None else ("not_bought", recs[0])
        g = out.setdefault(name, {"source": name, "bought": 0, "bought_beat": 0, "not_bought": 0,
                                  "not_bought_beat": 0})
        g[k] += 1
        g[k + "_beat"] += 1 if counted["since"]["beat"] is True else 0
    return [out[k] for k in sorted(out)]


def ideas(events: list, state: dict) -> list:
    """Every idea in the ledger (ended ones too), by (date, id): whether a purchase came from it and, from the
    current daily state `state`, its name and `since` ({stock_return, core_return}; null when the state has no
    entry for it or no `since`)."""
    live = ledger.live(events)
    ended = {e["id"] for e in live if e["type"] == "idea_end"}
    bought = {e["source"]["idea"] for e in live if e["type"] == "buy"}
    entries = {(e.get("input") or {}).get("id"): e for e in (state or {}).get("stocks", []) if e.get("role") == "idea"}
    out = []
    for e in live:
        if e["type"] != "idea":
            continue
        st = entries.get(e["id"])
        since = None if st is None else st.get("since")
        out.append({"id": e["id"], "code": e["code"], "name": None if st is None else st.get("name"),
                    "date": e["date"], "source": e["source"], "ended": e["id"] in ended, "bought": e["id"] in bought,
                    "since": None if since is None else {"stock_return": _num(since["stock_return"]),
                                                         "core_return": _num(since["core_return"])}})
    return sorted(out, key=lambda x: (x["date"], x["id"]))
