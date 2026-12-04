"""What the user's desk needs from the day folders, without pandas or numpy.

`pending_actions` gathers the corporate-action notices (`actions` of every plan file) that the user has not yet
confirmed with an `ack` event: a plan lists an action only on the day it happens, so this is the one place to ask
"what still needs the user's confirmation".

The rest of the module is what the desk commands (`twsig view`, `ledger add|book|draw`, `anchor check`, `setup`) and
the local server share: one implementation of each action. Standard library and the fast modules only (numpy is
imported inside `draw`, and only when no `choose` is given); a refusal is `Refused`, and when it is raised nothing
was written (`draw` may have written some lines before one failed: they are in `Refused.written`).
"""
from __future__ import annotations

import errno
import json
import math
import numbers
import sqlite3
from pathlib import Path

from twsig import anchor as anchor_mod
from twsig import calendar, config, ledger, taipei
from twsig.daily import home as home_mod
from twsig.daily import view as view_mod


class Refused(ValueError):
    """An action is refused: `problems` (a non-empty list of English lines) says why; `str(e)` joins them with
    "; ". `written` lists the ledger lines `draw` had already written when it stopped (empty otherwise)."""

    def __init__(self, problems, written=None):
        self.problems = [str(p) for p in problems] or ["refused"]
        self.written = list(written or [])
        super().__init__("; ".join(self.problems))


def os_line(e: OSError) -> str:
    """One line for an OSError: its class, errno name, message and file."""
    code = errno.errorcode.get(e.errno, "no errno") if e.errno is not None else "no errno"
    where = f" ({e.filename})" if e.filename else ""
    return f"{type(e).__name__}: {code} {e.strerror or ''}{where}".rstrip()


def _actions_of(path: Path) -> list:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = doc.get("actions") if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        return []
    return [r for r in rows if isinstance(r, dict) and all(isinstance(r.get(k), str) for k in ("code", "kind", "date"))]


def pending_actions(home: Path, bk: dict) -> list:
    """The notices in `days/*/plan.json` and `days/*/provisional/plan.json` with no matching `ack` in the book
    (`code`, `on == date`, `kind`), one per (code, date, kind), sorted by (date, code, kind). Each is
    `{code, market, kind, date}`. A plan file that cannot be read, or is not a JSON object with a list of
    `actions`, is skipped."""
    done = {(a["code"], a["on"], a["kind"]) for a in bk.get("acks", [])}
    found = {}
    days = Path(home) / "days"
    paths = sorted(days.glob("*/plan.json")) + sorted(days.glob("*/provisional/plan.json"))
    for path in paths:
        for r in _actions_of(path):
            key = (r["code"], r["date"], r["kind"])
            if key not in done and key not in found:
                found[key] = {"code": r["code"], "market": r.get("market"), "kind": r["kind"], "date": r["date"]}
    return [found[k] for k in sorted(found, key=lambda k: (k[1], k[0], k[2]))]


# ---- reading: the current list and the book

def _events(home) -> list:
    try:
        return ledger.read(Path(home) / "ledger.jsonl")
    except ledger.LedgerError as e:
        raise Refused(e.problems) from None


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Refused([f"{path} cannot be read ({type(e).__name__})"]) from None


def _current(home):
    """(plan dict, the list's folder, "final" | "provisional") of the current list (`daily.home.current`), or None
    when there is none."""
    cur = home_mod.current(home)
    if cur is None:
        return None
    path = cur["dir"] / "plan.json"
    try:
        p = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(p, dict) or not isinstance(p.get("date"), str):
            raise ValueError("not a plan object")
    except ValueError as e:
        raise Refused([f"{path} cannot be read as a list ({type(e).__name__})"]) from None
    return p, cur["dir"], cur["kind"]


def current_plan(home) -> "tuple[dict, str] | None":
    """(the current list's plan file, its `kind`: "final" | "provisional"), or None when there is no list."""
    cur = _current(home)
    return None if cur is None else (cur[0], cur[2])


def _next_session(day: str, now) -> str:
    """The open the list of `day` is for (`calendar.next_open` with today's Taipei date), from the listed
    database's holiday table (only weekends when it has none)."""
    import sys
    try:
        closed = calendar.closed_days(config.TWSE_DB)
    except sqlite3.Error as e:
        print(f"the holiday table cannot be read ({e}); the next session is taken to be the next weekday",
              file=sys.stderr)
        closed = set()
    return calendar.next_open(day, taipei.taipei_today(now), closed)


def _view_of(home, now, events: list) -> "dict | None":
    cur = _current(home)
    if cur is None:
        return None
    p, folder, kind = cur
    bk = ledger.book(events)
    try:
        v = view_mod.build(p, bk, _next_session(p["date"], now))
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise Refused([f"{folder / 'plan.json'} cannot be read as a list ({type(e).__name__}: {e})"]) from None
    return {**v, "kind": kind}


def view(home, now) -> "dict | None":
    """What `twsig view` prints: the open items of the current list (`daily.view.build`) with `kind`, from the stored
    plan, the ledger and the holiday table; None when there is no list."""
    return _view_of(home, now, _events(home))


def book(home, asof=None) -> dict:
    """What the ledger adds up to (`ledger.book`), to `asof` when given."""
    try:
        return ledger.book(_events(home), asof=asof)
    except ledger.LedgerError as e:
        raise Refused(e.problems) from None


def day(home) -> "dict | None":
    """The current list's plan and ranking (`home.current`, what is to be done) and the newest list's state
    (`home.latest`, the newest prices): {"date", "kind", "state", "plan", "ranking", "latest": {"date", "kind"}};
    "date" and "kind" are the current list's, "latest" the newest list's (the state's). None when there is no list.
    A file that cannot be read is a refusal."""
    cur = _current(home)
    if cur is None:
        return None
    p, folder, kind = cur
    new = home_mod.latest(home)
    state_dir = folder if new is None else new["dir"]
    newest = {"date": p["date"], "kind": kind} if new is None else {"date": new["date"], "kind": new["kind"]}
    return {"date": p["date"], "kind": kind, "state": _read_json(state_dir / "state.json"), "plan": p,
            "ranking": _read_json(folder / "ranking.json"), "latest": newest}


CHART_SESSIONS = 250      # `series.one`'s window
CHART_MARGIN = 150        # sessions read before it: the 60-session line's 59 and a margin


def _series_rows(folder: Path) -> dict:
    doc = _read_json(folder / "series.json")
    rows = doc.get("series") if isinstance(doc, dict) else None
    if not isinstance(rows, dict):
        raise Refused([f"{folder / 'series.json'} cannot be read as chart series"])
    return rows


def series(home, code: str) -> "dict | None":
    """`code`'s chart to the newest prices: its entry of the newest list's `series.json` (`home.latest`), else of the
    current list's; else, when `code` is a row of a ranking of the two (`ranking.json`: a list of rows; its stocks
    are not stored), its series computed now from the listed database as of the newest list's date
    (`ranking_series`); None without a list or for any other code."""
    cur = _current(home)
    if cur is None:
        return None
    new = home_mod.latest(home)
    folders = [cur[1]] if new is None or new["dir"] == cur[1] else [new["dir"], cur[1]]
    for folder in folders:
        rows = _series_rows(folder)
        if code in rows:
            return rows[code]
    for folder in folders:
        ranking = _read_json(folder / "ranking.json")
        if isinstance(ranking, list) and any(isinstance(r, dict) and r.get("code") == code for r in ranking):
            plan = cur[0] if len(folders) == 1 else _read_json(new["dir"] / "plan.json")
            return ranking_series(code, plan["date"], plan.get("provisional") is True)
    return None


def ranking_series(code: str, date: str, provisional: bool = False) -> "dict | None":
    """`series.one` of the listed stock `code` on `date`, from the listed database only (`config.TWSE_DB`, never
    the OTC one), loaded the way the daily run loaded the list of `date` (`asof` that day, `provisional` as the
    list was) but only `code`'s rows from `CHART_SESSIONS + CHART_MARGIN` sessions before `date` on
    (`series.slice_panel`; the chart's ratios are those of the full panel). None when the database is missing, cannot
    be read or is not the listed market's, or the stock never traded by then."""
    path = Path(config.TWSE_DB)
    if not path.exists():
        return None
    from twsig.daily import series as series_mod     # pandas: only when a chart is asked for
    try:
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            row = con.execute("SELECT DISTINCT date FROM px WHERE date<=? ORDER BY date DESC LIMIT 1 OFFSET ?",
                              (date, CHART_SESSIONS + CHART_MARGIN - 1)).fetchone()
        finally:
            con.close()
        P = series_mod.slice_panel(path, [code], date, None if row is None else row[0], provisional)
    except (sqlite3.Error, OSError):
        return None
    if P is None:
        return None
    return series_mod.one(P, code, date)


MARKET_SESSIONS = 250     # `market_series`'s window, the same as a stock's chart


def market_series(home) -> "dict | None":
    """The market's chart: the total-return index (`config.TR_INDEX`) over the last `MARKET_SESSIONS` sessions up
    to the newest list's date (`home.latest`), and its 200-session mean (the line `signals.shock.table`'s `above200` compares it
    with; None while fewer than 200 sessions precede a day): {"date", "dates", "price", "line"}. Read from the listed
    database only, the way the daily state reads the index (`panel.load_index` as of the list's date). None without
    a list, when the database is missing or cannot be read, or when it has no index session by that date."""
    new = home_mod.latest(home)
    if new is None:
        return None
    date = new["date"]
    path = Path(config.TWSE_DB)
    if not path.exists():
        return None
    from twsig import panel                           # pandas: only when the chart is asked for
    try:
        index = panel.load_index(path, asof=date)
    except (sqlite3.Error, OSError):
        return None
    if config.TR_INDEX not in index.columns:
        return None
    s = index[config.TR_INDEX].astype(float).dropna()
    s = s[s.index <= date]
    if s.empty:
        return None
    line = s.rolling(200).mean()
    lo = max(0, len(s) - MARKET_SESSIONS)

    def floats(a):
        return [None if x != x else float(x) for x in a]
    return {"date": date, "dates": [str(d) for d in s.index[lo:]], "price": floats(s.values[lo:]),
            "line": floats(line.values[lo:])}


def anchor(home, anchor_path, expect=None) -> dict:
    """What `twsig anchor check` prints: {"problems", "last"}. The problems are `daily.home.record_problems`
    (the log against the anchor file, restart-aware); `expect` ({"count", "last_hash"}, kept elsewhere) adds the
    `expected: ` problems. `last` is the anchor file's last line, None when it has none or is damaged."""
    log = Path(home) / "log" / "notify.jsonl"
    try:
        problems = home_mod.record_problems(home, anchor_path)
        if expect is not None:
            problems += [m for m in anchor_mod.check(log, anchor_path, expect) if m.startswith("expected: ")]
    except OSError as e:
        problems = [os_line(e)]
    try:
        last = anchor_mod.last(anchor_path)
    except (ValueError, OSError):            # a damaged anchor file: its problems are in `problems`
        last = None
    return {"problems": problems, "last": last}


# ---- writing: one event, a draw. Every check that depends on the ledger, the current list or the free slots is made
# inside one `ledger.transaction`, so the writer that comes second sees the first one's line.

def _check_pick(home, ev: dict, events: list) -> None:
    """A pick must be for the current list's date, allowed by `view.can_pick` and of the list's per-stock amount."""
    cur = current_plan(home)
    if cur is None:
        raise Refused([f"pick: no current plan in {Path(home) / 'days'} to check it against"])
    p = cur[0]
    problems = []
    if ev["plan_date"] != p["date"]:
        problems.append(f"plan_date: is {ev['plan_date']}, but the current plan is for {p['date']}")
    bk = ledger.book(events)
    if ev["kind"] == "idea":
        idea = next((i for i in bk["ideas"] if i["id"] == ev["idea"]), None)
        if idea is None or idea["code"] != ev["code"]:
            problems.append(f"idea: {ev['idea']!r} is not the id of an open idea of {ev['code']}")
    try:
        why = view_mod.can_pick(p, bk, ev["code"], ev["kind"])
        amount = p["slots"]["amount"]
    except (KeyError, TypeError, AttributeError) as e:
        raise Refused([f"the current plan cannot be read as a list ({type(e).__name__}: {e})"]) from None
    if why is not None:
        problems.append(why)
    if ev["amount"] != amount:
        problems.append(f"amount: is {ev['amount']}, but the plan's slots.amount is {amount}")
    if problems:
        raise Refused(problems)


def _check_skip(home, ev: dict) -> None:
    """A skip must name a sale of the current plan (its date and one of its `sells`)."""
    cur = current_plan(home)
    p = None if cur is None else cur[0]
    sells = {s.get("code") for s in (p or {}).get("sells") or [] if isinstance(s, dict)}
    if p is None or ev["plan_date"] != p["date"] or ev["code"] not in sells:
        raise Refused([f"skip: {ev['code']} is not a sale of the plan of {ev['plan_date']}"])


def _check_unpick(home, ev: dict, events: list) -> None:
    """An unpick must name a candidate of the current plan or an open pick of the book."""
    cur = current_plan(home)
    p = None if cur is None else cur[0]
    cands = {c.get("code") for c in (p or {}).get("candidates") or [] if isinstance(c, dict)}
    if p is not None and ev["plan_date"] == p["date"] and ev["code"] in cands:
        return
    if any((x["code"], x["plan_date"]) == (ev["code"], ev["plan_date"]) for x in ledger.book(events)["picks"]):
        return
    raise Refused([f"unpick: {ev['code']} is neither a candidate of the plan of {ev['plan_date']} nor an open pick"])


def _check_ack(home, ev: dict, events: list) -> None:
    """An ack must match a pending action (`pending_actions`): the same code and kind, on the action's date."""
    pending = pending_actions(home, ledger.book(events))
    if not any((a["code"], a["date"], a["kind"]) == (ev["code"], ev["on"], ev["kind"]) for a in pending):
        raise Refused([f"ack: {ev['code']} has no unconfirmed action {ev['kind']} on {ev['on']}"])


def add_event(home, event: dict, now) -> dict:
    """Append one event to `<home>/ledger.jsonl` and return the line written (`seq` and `at` added; `at` is `now`
    in Taipei time). Refused, with nothing written and no folder left behind, when its fields are wrong, its date
    is after today (Taipei), the book no longer adds up with it, or it fails the check of its kind against the
    current list: `pick`, `skip`, `unpick` (the current plan and the free slots) and `ack` (it must match a
    pending action; one already acknowledged matches none). What needs neither the ledger nor the list (the
    event's own fields, `seq`/`at`, the date, `idea` of an entry or rebuy pick) is checked first, before any folder
    is made or the lock is taken; every check that reads the ledger or the list and the writing are made under one
    hold of the ledger's lock (`ledger.transaction`), so two writers cannot
    both pass a check that only one of them may: the one that comes second sees the first one's line."""
    problems = ledger.check_event(event)
    if problems:
        raise Refused(problems)
    today = taipei.taipei_today(now)
    if event["date"] > today:
        raise Refused([f"date: {event['date']} is after today ({today}, Taipei time)"])
    kind = event["type"]
    if kind == "pick" and event["kind"] in ("entry", "rebuy") and event["idea"] is not None:
        raise Refused([f"idea: must be null for a pick of kind {event['kind']}"])
    stamp = taipei.taipei_stamp(now)
    home = Path(home)
    needs_state = kind in ("pick", "skip", "unpick", "ack")

    def check(events: list) -> None:
        if kind == "pick":
            _check_pick(home, event, events)
        elif kind == "skip":
            _check_skip(home, event)
        elif kind == "unpick":
            _check_unpick(home, event, events)
        elif kind == "ack":
            _check_ack(home, event, events)

    try:
        if not needs_state:
            ledger.check_appendable(event, stamp)                 # before any folder or lock, as `ledger.append` does
        elif not home.is_dir():
            check([])                                              # no folder: no list; refuses without making one
    except ledger.LedgerError as e:
        raise Refused(e.problems) from None
    made = [d for d in (home, *home.parents) if not d.exists()]          # removed again on a refusal
    home.mkdir(parents=True, exist_ok=True)
    try:
        with ledger.transaction(home / "ledger.jsonl") as tx:
            check(tx.events)
            return tx.append(event, stamp)
    except ledger.LedgerError as e:
        _remove_dirs(made)
        raise Refused(e.problems) from None
    except Refused:
        _remove_dirs(made)
        raise


def _remove_dirs(made) -> None:
    for d in made:
        try:
            d.rmdir()
        except OSError:
            break


def _default_choose(n: int, k: int) -> list:
    import numpy as np
    return [int(i) for i in np.random.default_rng().choice(n, k, replace=False)]


def _indexes(choose, n: int, k: int) -> list:
    """`choose(n, k)`, which must be exactly `k` distinct whole numbers in `range(n)` (else ValueError)."""
    idx = list(choose(n, k))
    if (len(idx) != k or len(set(idx)) != k or any(
            not isinstance(i, numbers.Integral) or isinstance(i, bool) or not 0 <= i < n for i in idx)):
        raise ValueError(f"choose({n}, {k}) must give {k} distinct whole numbers from 0 to {n - 1}, not {idx!r}")
    return [int(i) for i in idx]


def draw(home, kind: str, now, choose=None) -> list:
    """Draw the remaining slots of `kind` ("entry" or "rebuy") among the current list's candidates of that kind not
    yet ticked (sorted by code) and write one `pick` (`by: "draw"`) for each, in code order; returns the lines
    written. `choose(n, k)` picks `k` of the `n` sorted candidates and must give exactly `k` distinct whole
    numbers in `range(n)` (else ValueError, before anything is written); the default is
    `numpy.random.default_rng().choice` without a seed, as the backtest draws. The free slots are counted and the
    lines written under one hold of the ledger's lock (`ledger.transaction`).

    Contract: after any exception out of `draw`, `e.written` lists every line known to have been written (a list,
    empty when none). The ledger equals its state before the call plus those lines, except that after an OSError it
    may also hold the line being written when it failed (a failed fsync or a short write): the caller must read the
    ledger again."""
    written = []
    try:
        _draw(home, kind, now, choose, written)
    except Exception as e:
        e.written = written
        raise
    return written


def _draw(home, kind: str, now, choose, written: list) -> None:
    if kind not in ("entry", "rebuy"):
        raise Refused([f"draw: kind must be entry or rebuy, not {kind!r}"])
    if home_mod.current(home) is None:
        raise Refused([f"draw: no current plan in {Path(home) / 'days'}"])
    try:
        with ledger.transaction(Path(home) / "ledger.jsonl") as tx:
            v = _view_of(home, now, tx.events)
            if v is None:
                raise Refused([f"draw: no current plan in {Path(home) / 'days'}"])
            left = v["slots"][kind + "_left"]
            pool = sorted(c["code"] for c in v["candidates"] if c["kind"] == kind and not c["picked"])
            if left <= 0:
                raise Refused([f"draw: no {kind} slot left in the plan of {v['plan_date']}"])
            if not pool:
                raise Refused([f"draw: no {kind} candidate left to draw from in the plan of {v['plan_date']}"])
            k = min(left, len(pool))
            chosen = sorted(pool[i] for i in _indexes(choose or _default_choose, len(pool), k))
            for code in chosen:
                ev = {"type": "pick", "date": taipei.taipei_today(now), "code": code, "plan_date": v["plan_date"],
                      "kind": kind, "amount": v["slots"]["amount"], "by": "draw", "idea": None}
                written.append(tx.append(ev, taipei.taipei_stamp(now)))
    except ledger.LedgerError as e:
        raise Refused(e.problems, written) from None


# ---- first-time setup

_SETUP_KEYS = ("settings", "cash", "holdings", "others")
_HOLDING_KEYS = ("code", "shares", "cost", "buy_date")
_OTHER_KEYS = ("key", "name", "shares", "value")


def list_day(db_path=None) -> "str | None":
    """The newest day of the listed database's `px` table (default `config.TWSE_DB`): the day first-time setup takes
    over on. None when the database does not exist (it is never created; it is opened read-only) or has no price.
    A file that cannot be read as a database is a refusal."""
    path = Path(config.TWSE_DB if db_path is None else db_path)
    if not path.exists():
        return None
    try:
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            return con.execute("SELECT MAX(date) FROM px").fetchone()[0]
        finally:
            con.close()
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return None
        raise Refused([f"the listed price data cannot be read ({type(e).__name__})"]) from None
    except sqlite3.Error as e:
        raise Refused([f"the listed price data cannot be read ({type(e).__name__})"]) from None


def _finite_number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _setup_events(payload, list_day: str):
    """(events, the place of each, the problems found) for a setup payload. An unknown key is a problem and is
    left out of its event, so the rest of the row is still checked."""
    problems, events, places = [], [], []
    if not isinstance(payload, dict):
        return [], [], ["payload: must be an object"]
    problems.extend(f"{k}: unknown key" for k in payload if k not in _SETUP_KEYS)
    settings = payload.get("settings", {})
    if not isinstance(settings, dict):
        problems.append("settings: must be an object")
    else:
        problems.extend(f"settings.{k}: unknown key" for k in settings if k not in ledger.FIELDS["settings"])
        known = {k: v for k, v in settings.items() if k in ledger.FIELDS["settings"]}
        if known:
            events.append({"type": "settings", "date": list_day, **known})
            places.append("settings")
    cash = payload.get("cash")
    if "cash" not in payload:
        problems.append("cash: missing")
    elif not _finite_number(cash) or cash < 0:
        problems.append("cash: must be a number >= 0")
    elif cash > 0:
        events.append({"type": "cash", "date": list_day, "amount": cash, "note": "setup"})
        places.append("cash")
    for name, keys, head in (("holdings", _HOLDING_KEYS, lambda i: {"type": "open", "lot": f"open-{i + 1}",
                                                                     "buy_date": None}),
                             ("others", _OTHER_KEYS, lambda i: {"type": "other"})):
        rows = payload.get(name, [])
        if not isinstance(rows, list):
            problems.append(f"{name}: must be a list")
            continue
        for i, r in enumerate(rows):
            place = f"{name}[{i}]"
            if not isinstance(r, dict):
                problems.append(f"{place}: must be an object")
                continue
            problems.extend(f"{place}.{k}: unknown key" for k in r if k not in keys)
            events.append({**head(i), "date": list_day, **{k: v for k, v in r.items() if k in keys}})
            places.append(place)
    return events, places, problems


def setup(home, payload: dict, now, list_day: str) -> list:
    """First-time setup of an empty ledger: write the user's starting account as events, all dated `list_day` (the
    day of the first list, `desk.list_day()`; not the calendar day of the setup), and return the lines written, in
    this order: one `settings` (when `payload["settings"]` names any), one `cash` (when `payload["cash"]` > 0),
    one `open` per holding (lots `open-1`, `open-2`, ... in the payload's order; the same code twice is two
    lots; a missing `buy_date` is null, a `buy_date` is null or a date not after `list_day`), one `other` per
    other asset. `cash` is required; an unknown key anywhere is a problem.

    Everything is checked first, each event with `ledger.check_event` and the whole batch with `ledger.book`;
    every problem is reported together, one line for each, prefixed with its place (`holdings[1].cost`). Refused,
    with nothing written and no folder left behind, also when `list_day` is None or the ledger already has any
    event (a voided one counts; a damaged ledger is refused with its own problems). That check and the writing
    are under one hold of the ledger's lock (`ledger.transaction`). The lines are appended one by one: if one
    cannot be written the OSError is raised and the lines before it stay (the ledger is append-only, nothing is
    undone); a rerun is then refused as above."""
    if list_day is None:
        raise Refused(["no listed price data; run the update first"])
    stamp = taipei.taipei_stamp(now)
    events, places, problems = _setup_events(payload, list_day)
    for i, (ev, place) in enumerate(zip(events, places)):
        found = ledger.check_event({**ev, "seq": i + 1, "at": stamp})
        problems.extend(f"{place}.{p}" for p in found)
        if (place.startswith("holdings") and ev["buy_date"] is not None
                and not any(p.startswith("buy_date:") for p in found) and ev["buy_date"] > list_day):
            problems.append(f"{place}.buy_date: is after the list day {list_day}")
    if not problems:
        try:
            ledger.book([{**ev, "seq": i + 1, "at": stamp} for i, ev in enumerate(events)])
        except ledger.LedgerError as e:
            for msg in e.problems:
                seq = msg.split(":", 1)[0].split()
                where = places[int(seq[1]) - 1] if len(seq) == 2 and seq[0] == "line" and seq[1].isdigit() else None
                problems.append(f"{where}: {msg}" if where else msg)
    if problems:
        raise Refused(problems)
    home = Path(home)
    made = [d for d in (home, *home.parents) if not d.exists()]
    home.mkdir(parents=True, exist_ok=True)
    try:
        with ledger.transaction(home / "ledger.jsonl") as tx:
            if tx.events:
                raise Refused(["the ledger already has events; setup is only for an empty ledger"])
            return [tx.append(ev, stamp) for ev in events]
    except ledger.LedgerError as e:
        _remove_dirs(made)
        raise Refused(e.problems) from None
    except Refused:
        _remove_dirs(made)
        raise
