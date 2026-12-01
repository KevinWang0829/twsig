"""A small synthetic world for the desk engine (plan file, view, daily run, notification log) and ledger tools.

`make_desk_world(root)` writes a listed and an OTC database, the OTC registration file and a rule file under
`root` and returns a dict naming every path, date and code the tests rely on. The world is built so that the
backtest's `market.build` accepts its listed panel (it starts on `spec.START`, 0050 trades from the first day).
"""
import json
import os
import sqlite3
from pathlib import Path

import numpy as np
from helpers import bars, bdays, make_db
from test_daily_state import REF, add_tables

from twsig import config, ledger, rules
from twsig.backtest import spec

N = 400                                     # listed sessions, from spec.START
DATES = bdays(spec.START, N)
TOP_1101, FALL_1101 = 200, 15               # 1101 rises to session 200, falls 15 sessions, then recovers
SELL_1102, RISE_1102 = 150, 200             # 1102 is sold on session 150; it is flat, then rises from 201
JUMPS = {"2305": 230, "2301": 260, "2302": 260, "2303": 300, "2304": 301}   # one +6% close each: a 120-day high
GROWTH = {"2301": 1.05, "2302": 1.04, "2303": 1.03, "2304": 1.06, "2305": 1.02}  # monthly revenue growth
NONE_DAY = 280
EXTRA_KEY = "00679B"
NAMES = {"0050": "元大台灣50", "1101": "台泥", "1102": "亞泥", "1103": "嘉泥", "2301": "光寶科", "2302": "麗正",
         "2303": "聯電", "2304": "台光", "2305": "全友", "2401": "凌陽", "2402": "毅嘉"}
OTC_NAMES = {"6488": "環球晶", "6489": "某某"}

PYTHONPATH_SRC = {**os.environ, "PYTHONPATH": str(config.ROOT / "src")}


def closes_1101():
    up = [100.0 + 0.3 * i for i in range(TOP_1101 + 1)]
    down = [up[-1] - 2.0 * k for k in range(1, FALL_1101 + 1)]
    rise = [down[-1] + 1.5 * k for k in range(1, N - len(up) - len(down) + 1)]
    return up + down + rise


def closes_1102():
    return [80.0] * (RISE_1102 + 1) + [80.0 * 1.01 ** (i - RISE_1102) for i in range(RISE_1102 + 1, N)]


def closes_jump(at):
    return [50.0 * 0.9997 ** i * (1.06 if i >= at else 1.0) for i in range(N)]


def closes_down():
    return [50.0 * 0.9997 ** i for i in range(N)]


def tr_values():
    v, x = [], 100.0
    for i in range(N):
        x *= 1.001 if i < 250 else (0.9975 if i < 330 else 1.0015)
        v.append(x)
    return v


def ma60_breaches(c):
    """Positions where the close is below the mean of the 60 closes up to and including it."""
    c = np.asarray(c, float)
    return [i for i in range(59, len(c)) if c[i] < c[i - 59:i + 1].mean()]


def _months(code, first_value, growth):
    out, v = [], first_value
    for y in (2005, 2006, 2007, 2008):
        for m in range(1, 13):
            out.append((code, y, m, v))
            v *= growth
    return out


def _below_200(v):
    v = np.asarray(v, float)
    return [i >= 199 and v[i] < v[i - 199:i + 1].mean() for i in range(len(v))]


def _trend_out(v):
    """Per session: the previous calendar month's last session closed below its 200-session mean."""
    below, month = _below_200(v), [d[:7] for d in DATES]
    last = {}
    for i, m in enumerate(month):
        last[m] = below[i]
    keys = sorted(last)
    prev = {m: (last[keys[k - 1]] if k else False) for k, m in enumerate(keys)}
    return [prev[m] for m in month]


def write_rules(d, decided_on):
    """A rule file in `d` that `rules.load` accepts: the project's rule file decided on `decided_on`."""
    d.mkdir(parents=True, exist_ok=True)
    r = json.loads((config.RULES_DIR / "rules.json").read_text(encoding="utf-8"))
    ref_bytes = rules.dumps(REF).encode("utf-8")
    (d / r["crowd"]["ref_file"]).write_bytes(ref_bytes)
    r["crowd"]["ref_sha256"] = rules.sha256_bytes(ref_bytes)
    r["decided_on"] = decided_on
    r["version"] = rules.version_of(r)
    path = d / "rules.json"
    path.write_text(rules.dumps(r), encoding="utf-8")
    return path


def make_desk_world(root, tw_complete=None, tp_complete=None):
    """Write the world under `root` and return a dict with these keys:

    paths: `tw`, `tp` (listed and OTC databases), `reg` (OTC registration file), `rules` (rule file, decided
    on the first day), `config` ({config attribute: path} to monkeypatch: TWSE_DB, TPEX_DB, OTC_REGISTRATION).
    `D`: the listed sessions (N of them, from spec.START; the OTC database has the same sessions).
    `names`: code -> name of the listed info table; `otc_names` likewise.
    Holdings: `breach_code` "1101" rises, falls and recovers; its first close below the 60-session mean on or
    after session 60 is `breach_day` (index `breach_at`); `recover_day` (index `recover_at`) is the first later
    session whose close is back above the mean, after which it never breaks again. `steady_code` "1103" rises
    every session (never below its mean). `core` "0050" rises every session.
    Buy-back: `sold_code` "1102" (meant to be sold on `sell_day`, index `sell_at`) is flat, then rises from
    session `rebuy_first_at` (`rebuy_first`) on; it meets the buy-back condition every session from then to beyond
    the window end `rebuy_last` (sell + 120 sessions).
    Candidates (listed, growing revenue): `entry_days` {date: [codes]} for the days with a new candidate:
    `two_day` has two (`two_codes`), `one_day` one (`one_code`), the session after it one more, and
    `single_day` one (`single_code`); `none_day` has none and lies between them. "2401" and "2402" have
    revenue (ratio 1.0 and below 1) but never a 120-day high: ranking only.
    Trend: `trend_out_day` is a session whose month the core is out (the previous month ended below the
    200-session mean of the total-return index); `trend_in_day` one that is in.
    `otc_code` "6488": an OTC stock rising every session. `extra_key`: a code with closes in px_extra.
    `check_days`: the key days above, for comparisons against the backtest's Market.
    """
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    D = DATES
    rows = bars("0050", D, [50.0 + 0.05 * i for i in range(N)])
    rows += bars("1101", D, closes_1101())
    rows += bars("1102", D, closes_1102())
    rows += bars("1103", D, [60.0 + 0.1 * i for i in range(N)])
    for code, at in JUMPS.items():
        rows += bars(code, D, closes_jump(at))
    rows += bars("2401", D, closes_down()) + bars("2402", D, closes_down())
    rev = _months("1101", 1000.0, 0.99) + _months("2401", 500.0, 1.0) + _months("2402", 800.0, 0.98)
    for code, g in GROWTH.items():
        rev += _months(code, 300.0, g)
    tw = make_db(root, "twse", px=rows, idx=[(d, config.TR_INDEX, x) for d, x in zip(D, tr_values())], rev=rev,
                 name="tw.db")
    add_tables(tw, tw_complete or D[-1], info=[(c, n, "twse", "", None) for c, n in NAMES.items()])
    con = sqlite3.connect(tw)
    con.executemany("INSERT INTO px_extra VALUES(?,?,?,?)",
                    [(d, EXTRA_KEY, "元大美債20年", 30.0 + 0.01 * i) for i, d in enumerate(D)])
    con.commit()
    con.close()

    tp = make_db(root, "tpex", px=bars("6488", D, [300.0 + 0.5 * i for i in range(N)]) + bars("6489", D, [20.0] * N),
                 name="tpex.db")
    add_tables(tp, tp_complete or D[-1], info=[(c, n, "tpex", "", None) for c, n in OTC_NAMES.items()])
    reg = root / "上櫃檢驗登記.md"
    reg.write_text("x", encoding="utf-8")
    rp = write_rules(root / "rules", D[0])

    c1101 = closes_1101()
    hits = ma60_breaches(c1101)
    breach = hits[0]
    c = np.asarray(c1101)
    recover = next(i for i in range(breach + 1, N) if c[i] > c[i - 59:i + 1].mean())
    assert all(h < recover for h in hits), "1101 breaks its mean again after recovering"
    entry_days = {}
    for code, at in sorted(JUMPS.items()):
        entry_days.setdefault(D[at], []).append(code)
    out = _trend_out(tr_values())
    out_at = next(i for i in range(N) if out[i])
    in_at = next(i for i in range(out_at, -1, -1) if not out[i] and i > 200)
    sell, first = SELL_1102, RISE_1102 + 1
    keys = [breach, recover, recover + 10, first, sell + spec.REBUY_WINDOW, sell + spec.REBUY_WINDOW + 1,
            JUMPS["2305"], JUMPS["2301"], NONE_DAY, JUMPS["2303"], JUMPS["2304"], out_at, in_at, N - 1]
    return {"tw": tw, "tp": tp, "reg": reg, "rules": rp,
            "config": {"TWSE_DB": tw, "TPEX_DB": tp, "OTC_REGISTRATION": reg},
            "D": D, "names": dict(NAMES), "otc_names": dict(OTC_NAMES),
            "breach_code": "1101", "breach_at": breach, "breach_day": D[breach],
            "recover_at": recover, "recover_day": D[recover], "steady_code": "1103", "core": "0050",
            "sold_code": "1102", "sell_at": sell, "sell_day": D[sell], "rebuy_first_at": first,
            "rebuy_first": D[first], "rebuy_last": D[sell + spec.REBUY_WINDOW],
            "entry_days": entry_days, "two_day": D[JUMPS["2301"]], "two_codes": ["2301", "2302"],
            "one_day": D[JUMPS["2303"]], "one_code": "2303", "single_day": D[JUMPS["2305"]], "single_code": "2305",
            "none_day": D[NONE_DAY], "trend_out_day": D[out_at], "trend_in_day": D[in_at],
            "otc_code": "6488", "extra_key": EXTRA_KEY, "check_days": sorted({D[k] for k in keys})}


def use(monkeypatch, desk):
    """Point config at the world's databases and registration file."""
    for k, v in desk["config"].items():
        monkeypatch.setattr(config, k, v)


def ev(etype, date, /, **fields):
    """One ledger event (without seq and at)."""
    return {"type": etype, "date": date, **fields}


def buy(lot, code, date, shares, price, fee=20, kind="manual", plan_date=None, idea=None):
    return ev("buy", date, lot=lot, code=code, shares=shares, price=price, fee=fee,
              source={"kind": kind, "plan_date": plan_date, "idea": idea})


def sell(code, date, shares, price, fee=20, tax=0, plan_date=None):
    return ev("sell", date, code=code, shares=shares, price=price, fee=fee, tax=tax, plan_date=plan_date)


def pick(code, plan_date, kind="entry", amount=40000.0, by="user", idea=None, date=None):
    return ev("pick", date or plan_date, code=code, plan_date=plan_date, kind=kind, amount=amount, by=by, idea=idea)


def events_for(*events, path=None, time="20:00"):
    """Number the events (`seq` from 1, `at` = their own date at `time` Taipei time), check each one and the
    book they add up to, and return them; with `path`, also write them there as a ledger file."""
    out = []
    for i, e in enumerate(events, 1):
        e = {**e, "seq": i, "at": f"{e['date']}T{time}+08:00"}
        problems = ledger.check_event(e)
        if problems:
            raise ValueError(f"event {i}: {problems}")
        out.append(e)
    ledger.book(out)
    if path is not None:
        Path(path).write_text("".join(ledger._dumps(e) + "\n" for e in out), encoding="utf-8")
    return out


def set_complete(db_path, day):
    """Set the database's complete_through day."""
    con = sqlite3.connect(db_path)
    con.execute("INSERT OR REPLACE INTO meta VALUES('complete_through', ?)", (day,))
    con.commit()
    con.close()


def cut_world(desk, root, px_through, tw_complete=None, tp_complete=None):
    """Copies of the world's two databases under `root` holding rows up to `px_through` only, complete through
    `tw_complete` / `tp_complete` (default `px_through`); returns the `config` dict for `use`-style patching."""
    from test_daily_state import cut_db

    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    tw, tp = root / "tw.db", root / "tpex.db"
    cut_db(desk["tw"], tw, px_through)
    cut_db(desk["tp"], tp, px_through)
    set_complete(tw, tw_complete or px_through)
    set_complete(tp, tp_complete or px_through)
    return {"TWSE_DB": tw, "TPEX_DB": tp, "OTC_REGISTRATION": desk["reg"]}
