"""The whole daily state: the market part, one entry per input item, and what the state rests on.

A pure function of the databases (rows dated on or before the state date), the rule file and the user's
input file: no clock is read and nothing of "now" is written. The format is docs/每日狀態格式.md.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np

from twsig import config, db, panel, rules as rules_mod
from twsig.daily import join
from twsig.daily import market as market_part
from twsig.daily import stocks
from twsig.signals import crowd
from twsig.sources import notices as notices_src

FORMAT = 1
Refused = stocks.Refused
MARKETS = ("twse", "tpex")
LISTS = (("holdings", "holding"), ("sold", "sold"), ("ideas", "idea"))


def _open(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=60)


def _info(con) -> dict:
    return {c: (n if isinstance(n, str) else "", m) for c, n, m in con.execute("SELECT code, name, market FROM info")}


def _market_of(code: str, info: dict, cons: dict, date: str):
    """The market a code belongs to: the info table that lists it as trading there; otherwise (delisted)
    the database whose prices up to `date` contain it last; otherwise any info table that knows it."""
    active = [m for m in MARKETS if info.get(m, {}).get(code, (None, None))[1] == m]
    if len(active) == 1:
        return active[0]
    last = {}
    for m in active or [m for m in MARKETS if m in cons]:
        d = cons[m].execute("SELECT max(date) FROM px WHERE code=? AND date<=?", (code, date)).fetchone()[0]
        if d:
            last[m] = d
    if last:
        return max(last, key=lambda m: (last[m], m == "twse"))
    known = active or [m for m in MARKETS if code in info.get(m, {})]
    return known[0] if known else None


def _name(code: str, market, info: dict) -> str:
    for m in ([market] if market else []) + list(MARKETS):
        if code in info.get(m, {}):
            return info[m][code][0]
    return ""


def _names(info: dict) -> dict:
    """code -> name, the market that lists the code as trading taking precedence."""
    out = {}
    for m in MARKETS:
        for c, (n, _) in info.get(m, {}).items():
            out.setdefault(c, n)
    for m in MARKETS:
        for c, (n, mk) in info.get(m, {}).items():
            if mk == m:
                out[c] = n
    return out


def _state_date(con, date, provisional: bool, warnings: list) -> str:
    """The listed session the state is for: `date` snapped to the latest session on or before it, which must
    not be after complete_through unless `provisional`."""
    complete = db.complete_through(con)
    if date is None:
        date = con.execute("SELECT max(date) FROM px").fetchone()[0] if provisional else complete
        if date is None:
            raise Refused("the listed database records no complete_through day; run `python -m twsig update`")
    session = con.execute("SELECT max(date) FROM px WHERE date<=?", (date,)).fetchone()[0]
    if session is None:
        raise Refused(f"the listed database has no session on or before {date}")
    if not provisional and (complete is None or session > complete):
        raise Refused(f"{date} is after the day the listed data are complete through ({complete}); "
                      "use --provisional to build a provisional state")
    if session != date:
        warnings.append(f"{date} is not a listed market session; the state is for the session before it, {session}")
    return session


def _first(con, code: str, date: str):
    return con.execute("SELECT min(date) FROM px WHERE code=? AND date<=?", (code, date)).fetchone()[0]


def _other(m) -> str:
    return "tpex" if m == "twse" else "twse"


def _joinable(code: str, m, cons: dict, date: str) -> bool:
    """The code has prices in both databases (up to `date`) and the other market's first is the earlier."""
    if m is None or _other(m) not in cons:
        return False
    oth = _first(cons[_other(m)], code, date)
    cur = _first(cons[m], code, date)
    return oth is not None and (cur is None or oth < cur)


def _actions(con, codes, date: str) -> dict:
    """code -> the set of dates of its rows in the actions table (on or before `date`), for `codes` only."""
    out = {c: set() for c in codes}
    if codes:
        marks = ",".join("?" * len(codes))
        for c, d in con.execute(f"SELECT code, date FROM actions WHERE date<=? AND code IN ({marks})",
                                (date, *sorted(codes))):
            out[c].add(d)
    return out


def _moved(item: dict, role: str, m, cons: dict, date: str):
    """(current market's first date, other market, its first date) when the reference date is before the code's
    first price row in its market, the other market's database has earlier rows for the code, and the reference
    date (snapped to the other market's next session) is on or after the other market's first row; else None."""
    ref = item[stocks.REF_KEY[role]]
    other = _other(m)
    if m is None or other not in cons or ref > date:
        return None
    cur = _first(cons[m], item["code"], date)
    if cur is not None and ref >= cur:
        return None
    oth = _first(cons[other], item["code"], date)
    if oth is None or (cur is not None and oth >= cur):
        return None
    snapped = cons[other].execute("SELECT min(date) FROM px WHERE date>=?", (ref,)).fetchone()[0]
    if snapped is None or snapped < oth:          # the reference date predates both histories: before_data
        return None
    return cur, other, oth


def _check_ref(ref) -> None:
    if not isinstance(ref, dict) or not isinstance(ref.get("sorted"), dict) or len(ref.get("terc") or []) != 2:
        raise ValueError("the crowd reference lacks 'sorted' or a two-value 'terc'")
    for c in crowd.COMPONENTS:
        if not isinstance(ref["sorted"].get(c), list):
            raise ValueError(f"the crowd reference lacks the sorted values of {c!r}")


def _crowd_ref(rules_path: Path, rule: dict) -> dict:
    return json.loads((rules_path.parent / rule["crowd"]["ref_file"]).read_text(encoding="utf-8"))


def _load_rules(rules_path: Path):
    """(rule dict, crowd reference) after every check the state makes of the rule file."""
    try:
        rule = rules_mod.load(rules_path)
        market_part._check_rules(rule)
        crowd_ref = _crowd_ref(rules_path, rule)
        _check_ref(crowd_ref)
    except (OSError, ValueError, KeyError, TypeError) as e:
        what = f"{type(e).__name__}: {e}" if not isinstance(e, ValueError) else str(e)
        raise Refused(f"rule file {rules_path} or its crowd reference cannot be used ({' '.join(what.split())})") from e
    stocks.check_rules(rule)
    return rule, crowd_ref


def build(date, inputs: dict, rules_path, provisional: bool = False, load=None) -> dict:
    """The daily state for `date` (None: the listed database's complete_through day; provisional: its last
    price day) from the input dict of `inputs.load`, the rule file at `rules_path` and the databases at
    config.TWSE_DB / config.TPEX_DB. Every panel is loaded through `load(db_path, asof=, provisional=)`
    (default `panel.load_panel`). A code whose other market holds its earlier history is computed on the
    two histories joined (`daily.join`) when the seam allows it."""
    load = load or panel.load_panel
    rules_path = Path(rules_path)
    rule, crowd_ref = _load_rules(rules_path)
    if not Path(config.TWSE_DB).exists():
        raise Refused(f"the listed database {config.TWSE_DB} does not exist; run `python -m twsig update --market all`")
    warnings = []

    cons = {"twse": _open(config.TWSE_DB)}
    tpex_exists = Path(config.TPEX_DB).exists()
    try:
        if tpex_exists:
            cons["tpex"] = _open(config.TPEX_DB)
        date = _state_date(cons["twse"], date, provisional, warnings)
        through = {m: (db.complete_through(cons[m]) if m in cons else None) for m in MARKETS}
        info = {m: _info(c) for m, c in cons.items()}
        items = [(role, item, _market_of(item["code"], info, cons, date))
                 for key, role in LISTS for item in inputs[key]]
        moved = [_moved(item, role, m, cons, date) for role, item, m in items]
        joinable = [_joinable(item["code"], m, cons, date) for _, item, m in items]
        jcodes = {item["code"] for (_, item, _), j in zip(items, joinable) if j}
        acts = {mk: _actions(c, jcodes, date) for mk, c in cons.items()} if jcodes else {}
        notices = {m: notices_src.active(c, date) for m, c in cons.items()}
    finally:
        for c in cons.values():
            c.close()
    names = _names(info)
    final = (not provisional) and through["twse"] is not None and date <= through["twse"]

    P_twse = load(config.TWSE_DB, asof=date, provisional=provisional)
    index = panel.load_index(config.TWSE_DB, asof=date)
    mstate = market_part.state(index, date, rule, P_twse, None, names)
    otc_needed = any(m == "tpex" for _, _, m in items) or (tpex_exists and mstate["rebound"]["today"])
    if final and otc_needed and (through["tpex"] is None or date > through["tpex"]):
        final = False
        warnings.append(f"the state is not final: it needs the OTC database, which is complete through "
                        f"{through['tpex']}, before {date}")

    P_otc, otc_locked = None, False
    if tpex_exists and otc_needed:
        try:
            P_otc = load(config.TPEX_DB, asof=date, provisional=provisional)
        except panel.OtcLocked:
            otc_locked = True
            warnings.append(f"OTC data are locked ({config.OTC_REGISTRATION} does not exist): OTC stocks are "
                            "shown as locked and the rebound list covers listed stocks only")
    otc_day = P_otc is not None and date in P_otc.dates
    if P_otc is not None and not otc_day:
        warnings.append(f"the tpex data are complete through {through['tpex']}, before {date}: OTC stocks are "
                        "shown as data_behind" + (" and the rebound list covers listed stocks only"
                                                  if mstate["rebound"]["today"] else ""))
    if otc_day and mstate["rebound"]["today"]:
        mstate = market_part.state(index, date, rule, P_twse, P_otc, names)

    days = {"twse": stocks.Day(P_twse, "twse", date, notices["twse"])}
    if otc_day:
        days["tpex"] = stocks.Day(P_otc, "tpex", date, notices["tpex"])
    # a market whose loaded panel ends before the state date: its entries are data_behind and carry what the
    # last session L of that panel says (close, effective date, exit line), since a breach never un-happens
    lag = {}
    if P_otc is not None and not otc_day:
        past = P_otc.dates[P_otc.dates <= date]
        if len(past):
            lag["tpex"] = stocks.Day(P_otc, "tpex", str(past[-1]), notices["tpex"])
    core = P_twse.adj[config.CORE_ETF] if config.CORE_ETF in P_twse.codes else None

    # panels of the old market, loaded only to join an old history (the OTC panel at most once). The join is
    # made only when the old market's database is complete through the session before the code's first trade
    # in its current market; otherwise the code is not joined and the state is not final (`covered`)
    old_panels = {"twse": P_twse}
    if P_otc is not None or otc_locked:
        old_panels["tpex"] = P_otc

    def old_panel(mk):
        if mk not in old_panels:
            try:
                old_panels[mk] = load(config.TPEX_DB, asof=date, provisional=provisional)
            except panel.OtcLocked:
                old_panels[mk] = None
        return old_panels[mk]

    seams, joined_days = {}, {}

    def covered(code, day) -> bool:
        """The other database is complete through the current market's session before the code's first trade
        there (always true for a provisional state, which joins on whatever rows exist)."""
        P, m, other = day.P, day.market, _other(day.market)
        if provisional or code not in P.codes:
            return True
        tr = np.flatnonzero(P.traded[code].values.astype(bool) & (P.dates <= day.date))
        if not len(tr):
            return True
        prev = str(P.dates[tr[0] - 1]) if tr[0] > 0 else None
        if through[other] is not None and (prev is None or through[other] >= prev):
            return True
        nonlocal final
        final = False
        before = f", before {prev}, the session before its first {m} price" if prev else ""
        warnings.append(f"the state is not final: {code} needs the {other} database, which is complete through "
                        f"{through[other]}{before}")
        return False

    def seam_of(code, day):
        """(the seam dict or the reason it cannot be joined, the Day of the joined panel or None), on the session
        of `day` (the state date, or the last session of a lagging market)."""
        if code not in seams:
            m, d, joined = day.market, day.date, None
            other = _other(m)
            P_old = old_panel(other) if covered(code, day) else False
            if P_old is False:
                s = f"{other} data behind"
            elif P_old is None:
                s = "otc locked"
            else:
                # for a lagging market (d = L) old-market actions after L are not visible yet
                s = join.seam(day.P, P_old, code, d, {x for x in acts[m][code] if x <= d},
                              {x for x in acts[other][code] if x <= d})
                if isinstance(s, dict):
                    joined = stocks.Day(join.patched(day.P, P_old, code, s), m, d, notices[m])
            seams[code], joined_days[code] = s, joined
        return seams[code], joined_days[code]

    told = set()

    def tell(line):
        if line not in told:
            told.add(line)
            warnings.append(line)

    out = []
    for (role, item, m), mv, jn in zip(items, moved, joinable):
        code, name = item["code"], _name(item["code"], m, info)
        if m is None:
            out.append(stocks.blank(code, role, item, None, "", "no_data"))
            if not tpex_exists:
                warnings.append(f"{code}: not found in the listed database, and the OTC database "
                                f"{config.TPEX_DB} is absent (the code may be an OTC stock)")
        elif m == "tpex" and otc_locked:
            out.append(stocks.blank(code, role, item, m, name, "locked"))
        elif m not in days:
            e = stocks.blank(code, role, item, m, name, "data_behind")
            if m in lag:
                s, jday = seam_of(code, lag[m]) if jn else (None, None)
                at = stocks.state(jday or lag[m], item, role, rule, crowd_ref, core, name)
                e.update(as_of=lag[m].date, close=at["close"], effective_date=at["effective_date"],
                         exit=at["exit"] if at["status"] == "ok" else None)
                if jday is not None:
                    e["joined_from"] = {"market": _other(m), "first": s["first"], "last_old": s["last_old"]}
                    tell(f"{code}: joined with its {_other(m)} history up to {s['last_old']}")
            out.append(e)
        else:
            s, jday = seam_of(code, days[m]) if jn else (None, None)
            if jday is not None:
                e = stocks.state(jday, item, role, rule, crowd_ref, core, name)
                e["joined_from"] = {"market": _other(m), "first": s["first"], "last_old": s["last_old"]}
                tell(f"{code}: joined with its {_other(m)} history up to {s['last_old']}")
                out.append(e)
                continue
            e = stocks.state(days[m], item, role, rule, crowd_ref, core, name)
            if e["status"] == "before_data" and not tpex_exists:
                warnings.append(f"{code}: the reference date is before its first {m} price, and the OTC database "
                                f"{config.TPEX_DB} is absent, so an earlier OTC history could not be checked")
            if e["status"] == "before_data" and mv is not None:
                cur, other, oth = mv
                e["status"] = "moved_market"
                warnings.append(f"{code}: the reference date {item[stocks.REF_KEY[role]]} is before its first {m} "
                                f"price ({cur or 'none up to ' + date}); the {other} database has prices from {oth}; "
                                f"the two histories are not joined ({s})")
            elif s is not None and e["status"] != "before_data":
                tell(f"{code}: not joined with its {_other(m)} history ({s})")
            out.append(e)

    return {"format": FORMAT, "date": date, "final": final, "provisional": bool(provisional),
            "data_through": through, "rules_version": rule["version"], "settings": dict(inputs["settings"]),
            "market": mstate, "stocks": out, "warnings": warnings}


def market_states(first: str, last: str, rules_path) -> list:
    """The `market` part of the final state of every listed session from `first` to `last` (both inclusive,
    `last` not after the listed data's complete_through day), in date order, from one loaded panel and index.
    Each element equals `build(day, ..., rules_path)["market"]` for that day."""
    rules_path = Path(rules_path)
    rule, _ = _load_rules(rules_path)
    if not Path(config.TWSE_DB).exists():
        raise Refused(f"the listed database {config.TWSE_DB} does not exist; run `python -m twsig update --market all`")
    tpex_exists = Path(config.TPEX_DB).exists()
    cons = {"twse": _open(config.TWSE_DB)}
    try:
        if tpex_exists:
            cons["tpex"] = _open(config.TPEX_DB)
        complete = db.complete_through(cons["twse"])
        if complete is None or last > complete:
            raise Refused(f"{last} is after the day the listed data are complete through ({complete})")
        names = _names({m: _info(c) for m, c in cons.items()})
    finally:
        for c in cons.values():
            c.close()
    P_twse = panel.load_panel(config.TWSE_DB, asof=last)
    index = panel.load_index(config.TWSE_DB, asof=last)
    days = [d for d in P_twse.dates if first <= d <= last and d in index.index]
    P_otc, tried = None, False
    out = []
    for d in days:
        m = market_part.state(index, d, rule, P_twse, None, names)
        if m["rebound"]["today"] and tpex_exists:
            if not tried:
                tried = True
                try:
                    P_otc = panel.load_panel(config.TPEX_DB, asof=last)
                except panel.OtcLocked:
                    P_otc = None
            if P_otc is not None and (P_otc.complete_through is None or d > P_otc.complete_through):
                raise Refused(f"{d} is a rebound day after the day the OTC data are complete through "
                              f"({P_otc.complete_through}): its limit-up list would cover listed stocks only")
            if P_otc is not None and d in P_otc.dates:
                m = market_part.state(index, d, rule, P_twse, P_otc, names)
        out.append(m)
    return out


def not_final_why(s: dict) -> str:
    """Which database is behind for a non-final state (one line, for refusals and run problems)."""
    through = s["data_through"]
    if through["twse"] is None or s["date"] > through["twse"]:
        return f"the twse database is complete through {through['twse']}"
    return f"the tpex database is complete through {through['tpex']}, and this state needs it"


def dumps(s: dict) -> str:
    """The file form of the state: canonical JSON (sorted keys, UTF-8, no NaN) with a trailing newline."""
    return json.dumps(s, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"
