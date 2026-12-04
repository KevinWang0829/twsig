"""The daily run: update the data, catch up the missed days, make each day final from 07:00 Taipei time on the
following calendar day, give a provisional list for the newest day, write the notification log and the anchor,
and leave a status file. The shell calls it every morning, and while the app is open from the evening time on, on
wake and on launch. The provisional list gives the pages the newest prices (`home.latest`); what is to be done
comes from the newest final list (`home.current`).

Home folder: `ledger.jsonl`, `log/notify.jsonl`, `days/<date>/` (final files), `days/<date>/provisional/`,
`days/<date>/superseded/<n>/` (stored files of a day the log never closed, set aside), `scorecard.json` (the
scorecard of the newest list, rewritten by every run that has one), `status.json`, `.lock`.
Nothing is repaired: a damaged ledger, log or anchor is reported in `problems` and no final file or log line is
written. Every time comes from `now` (or the `clock` given with it), never from the machine's clock, so a run is
reproducible.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import logging
import os
import shutil
import sqlite3
from pathlib import Path

from twsig import anchor, calendar, config, db, extra, fsutil, ledger, notifylog, panel, update
from twsig import rules as rules_mod
from twsig.daily import candidates, inputs as inputs_mod, plan as plan_mod, scorecard, series, state, view
from twsig.daily.home import FILES, current, latest, final_days as _final_days, is_final as _is_final, restart_point
from twsig.daily.home import record_problems, run_lock as _run_lock

FINAL_HOUR = 7                    # a day is final no earlier than 07:00 Taipei time on the next calendar day
MEMO_MAX = 3                      # panels kept by the loader of one run
BACKUP_KEEP = 30                  # dated backup folders kept in `backups/`
AUTO_DAYS = 5                     # the newest final days whose automatic picks a run completes
_PLAN_ONLY = ("final", "provisional", "data_through")    # left out when a provisional list is compared

log = logging.getLogger("twsig.daily.run")


class _Memo:
    """`load(db_path, asof=, provisional=)` for `state.build`, keeping at most MEMO_MAX panels of this run."""

    def __init__(self):
        self._panels = {}

    @staticmethod
    def _key(path, asof, provisional):
        return str(path), asof, bool(provisional)

    def __call__(self, path, asof=None, provisional=False):
        key = self._key(path, asof, provisional)
        if key not in self._panels:
            while len(self._panels) >= MEMO_MAX:
                self._panels.pop(next(iter(self._panels)))
            self._panels[key] = panel.load_panel(path, asof=asof, provisional=provisional)
        return self._panels[key]

    def loaded(self, path, asof, provisional):
        """The panel already loaded for this key, or None (nothing is loaded)."""
        return self._panels.get(self._key(path, asof, provisional))

    def clear(self):
        self._panels.clear()


def _dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _final_from(day: str) -> datetime.datetime:
    d = datetime.date.fromisoformat(day) + datetime.timedelta(days=1)
    return datetime.datetime(d.year, d.month, d.day, FINAL_HOUR, tzinfo=update.TAIPEI)


def _ro(path):
    path = Path(path)
    if not path.exists():
        return None
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=60)


def _through(path):
    con = _ro(path)
    if con is None:
        return None
    try:
        return db.complete_through(con)
    finally:
        con.close()


def _sessions(first_after, last):
    """Listed sessions in px after `first_after` (None: from the start) up to `last`, oldest first."""
    con = _ro(config.TWSE_DB)
    if con is None:
        return []
    try:
        return [d for (d,) in con.execute("SELECT DISTINCT date FROM px WHERE date>? AND date<=? ORDER BY date",
                                          (first_after or "", last))]
    finally:
        con.close()


def _last_px():
    con = _ro(config.TWSE_DB)
    if con is None:
        return None
    try:
        return con.execute("SELECT max(date) FROM px").fetchone()[0]
    finally:
        con.close()


def _update_all(today: str) -> dict:
    """Update both markets (as `python -m twsig update --market all`), the second even if the first fails."""
    out = {}
    for market in db.MARKETS:
        path = config.TWSE_DB if market == "twse" else config.TPEX_DB
        try:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            db.connect(path, market).close()
            update.run(path, today=today)
            out[market] = "ok"
        except Exception:
            log.exception("update of %s failed", market)
            out[market] = "failed"
    return out


def _day(day: str, events: list, rule: dict, rules_path: Path, memo: _Memo, provisional: bool, final_only: bool):
    """(state, plan, {file name: text}) of `day` from the ledger's book on that day. When `final_only` and the
    state is not final, (state, None, None)."""
    bk = ledger.book(events, asof=day)
    inp_text = _dumps(ledger.inputs(bk))
    st = state.build(day, inputs_mod.from_obj(json.loads(inp_text)), rules_path, provisional=provisional, load=memo)
    if final_only and not st["final"]:
        return st, None, None
    P = memo(config.TWSE_DB, asof=day, provisional=provisional)
    watch = sorted({p["code"] for p in bk["picks"]} | {i["code"] for i in bk["ideas"]})
    cands = candidates.build(P, day, candidates.names(config.TWSE_DB), watch=watch)
    by_market = {}
    for e in st["stocks"]:
        if e["market"] is not None:
            by_market.setdefault(e["market"], set()).add(e["code"])
    known = {c for cs in by_market.values() for c in cs}
    by_market.setdefault("twse", set()).update(p["code"] for p in bk["picks"] if p["code"] not in known)
    cands["actions"] = candidates.actions_on({"twse": config.TWSE_DB, "tpex": config.TPEX_DB}, by_market, day)
    extra_closes = extra.closes([o["key"] for o in bk["others"]], day, [config.TWSE_DB, config.TPEX_DB])
    p = plan_mod.build(st, bk, cands, extra_closes, rule)
    codes = sorted({l["code"] for l in bk["lots"]} | {s["code"] for s in bk["sold"]} | {i["code"] for i in bk["ideas"]}
                   | {c["code"] for c in p["candidates"]} | {x["code"] for x in p["pending"]})
    markets = {e["code"]: e["market"] for e in st["stocks"] if e["market"] is not None}
    markets.update({c["code"]: c["market"] for c in p["candidates"]})
    codes = {c: markets.get(c) for c in codes}
    panels = {"twse": P, "tpex": memo.loaded(config.TPEX_DB, day, provisional)}
    texts = {"inputs.json": inp_text, "state.json": state.dumps(st), "plan.json": plan_mod.dumps(p),
             "ranking.json": _dumps(cands["ranking"]), "series.json": _dumps(series.bundle(panels, codes, day))}
    return st, p, texts


def _next_day(day: str) -> str:
    return (datetime.date.fromisoformat(day) + datetime.timedelta(days=1)).isoformat()


def _strip(p: dict) -> dict:
    return {k: v for k, v in p.items() if k not in _PLAN_ONLY}


class _Run:
    def __init__(self, home: Path, anchor_path: Path, now: datetime.datetime, clock):
        self.home, self.anchor_path, self.now, self.clock = home, Path(anchor_path), now, clock
        self.ledger_path = home / "ledger.jsonl"
        self.log_path = home / "log" / "notify.jsonl"
        self.problems = []
        self.final_dates, self.backfilled, self.lines = [], [], 0
        self.superseded = []
        self.changed = None
        self.provisional = None
        self.memo = _Memo()
        self.listed = None              # (date, provisional) of the list whose panels the memo still holds
        self.out = {}

    def final(self) -> dict:
        """The status's `final`: days written as final (with their files), back-filled days, lines added."""
        return {"dates": list(self.final_dates), "backfilled": list(self.backfilled), "lines": self.lines}

    def stamp(self) -> str:
        return update.taipei_stamp(self.clock())

    # ---- final days

    def append(self, make, backfilled: bool = False) -> bool:
        """Append `make(written_at)` to the log under its lock; `written_at` is stamped there, just before the
        write. False (and the problem recorded) when nothing could be written."""
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with notifylog.locked(self.log_path) as lg:
                if lg.problems:
                    self.problems += lg.problems
                    return False
                at = self.stamp()
                self.lines += lg.append(make(at), backfilled, written_on=at[:10])
                return True
        except (notifylog.LogLocked, notifylog.LogDamaged, OSError) as e:
            self.problems.append(" ".join(str(e).split()))
        except notifylog.DayClosed as e:
            self.problems.append(f"the day {e.args[0]} is already closed in the log")
        return False

    def finals(self, events: list, rule: dict, rules_path: Path, through: str) -> None:
        """Make every day final that can be, oldest first, from the session after the log's last closed day (a
        day line, or a restart line's `resume_after`; see the module docstring). Before a day's list is computed,
        the final day before it (the newest day line not back-filled) gets its automatic picks, dated the calendar
        day after it, so the newer day's plan counts them as waiting purchases (`write_picks`): a day made final
        earlier in this run only when its provisional list had been seen; the log's newest final day at the start
        of the run always (a run that stopped before `auto_picks` would have written them)."""
        start = ledger.book(events)["start"] or "9999-12-31"     # every event voided: no day has a book
        closed = notifylog.closed_through(self.log_path)
        days = [d for d in _sessions(closed, through) if d >= rule["decided_on"] and self.now >= _final_from(d)]
        before = [d for d in days if d < start]
        if before:
            try:
                ms = state.market_states(before[0], before[-1], rules_path)
            except (state.Refused, ValueError, OSError) as e:
                self.problems.append(" ".join(str(e).split()))
                return
            no_hashes = {"inputs_sha256": None, "state_sha256": None, "plan_sha256": None}
            shaped = [{"date": m["date"], "market": m, "rules_version": rule["version"],
                       "settings": ledger.inputs(ledger.book(events, asof=m["date"]))["settings"]} for m in ms]

            def backfill(at):
                out = []
                for s in shaped:
                    day = notifylog.market_only(s)
                    out += day + [notifylog.day_entry(s, len(day), no_hashes, at, None)]
                return out

            if not self.append(backfill, backfilled=True):
                return
            self.backfilled += [m["date"] for m in ms]
        listed = [d for d in days if d >= start]
        # the newest final day of the log at the start of the run is due its picks whether or not its provisional
        # list was seen: a run that did not stop before `auto_picks` wrote them as the newest day's
        prev = ([None] + [x for x in notifylog.day_lines(self.log_path) if not x["backfilled"]])[-1]
        prev = None if prev is None else (prev["date"], True)
        for d in listed:
            if prev is not None and prev[1] and (self.home / "days" / prev[0] / "plan.json").exists():
                # dated the calendar day after it, as a run on time would have written them: this day's book
                # (`asof` this day) must hold them
                if not self.write_picks(prev[0], _next_day(prev[0])):
                    break
                events = ledger.read(self.ledger_path)
            self.memo.clear()
            try:
                st, p, texts = _day(d, events, rule, rules_path, self.memo, provisional=False, final_only=True)
            except (state.Refused, ValueError, OSError) as e:
                self.problems.append(f"{d}: {' '.join(str(e).split())}")
                break
            if p is None:
                self.problems.append(f"the state for {d} is not final ({state.not_final_why(st)})")
                break
            if not self.store(d, texts):
                break
            prov_path = self.home / "days" / d / "provisional" / "plan.json"
            prov = None
            if prov_path.exists():
                try:
                    prov = {"same": _strip(json.loads(prov_path.read_text(encoding="utf-8"))) == _strip(p)}
                except (OSError, ValueError, AttributeError) as e:     # counted as no provisional list seen
                    self.problems.append(f"days/{d}/provisional/plan.json cannot be read ({type(e).__name__})")
            hashes = {f"{k}_sha256": _sha(texts[f"{k}.json"]) for k in ("inputs", "state", "plan")}
            notes = notifylog.derive(st)
            if not self.append(lambda at: notes + [notifylog.day_entry(st, len(notes), hashes, at, prov)]):
                break
            self.final_dates.append(d)
            self.changed = None if prov is None else not prov["same"]
            prev = (d, prov is not None)
            self.listed = (d, False)
        # the memo keeps the last day's panels for the scorecard; the next list to load clears it first

    def store(self, day: str, texts: dict) -> bool:
        """Write the day's final files. Stored files with other content are kept: a final day's (`is_final`) are
        reported and nothing is written; a day the log never closed has its stored files moved to
        `superseded/<n>/` (the smallest unused n) before the new ones are written."""
        d = self.home / "days" / day
        differ = [n for n in FILES if (d / n).exists() and (d / n).read_bytes() != texts[n].encode("utf-8")]
        if differ:
            # Defensive: `finals` only computes days after the log's last closed day, none of which is final, so
            # this refusal is not reached through it; it guards the rule that a final day's files never change.
            if _is_final(self.home, day, _final_days(self.log_path, strict=True), restart_point(self.log_path)):
                self.problems += [f"days/{day}/{n} differs from the stored one" for n in differ]
                return False
            self.set_aside(day)
        d.mkdir(parents=True, exist_ok=True)
        for n in FILES:
            if not (d / n).exists():
                fsutil.write_atomic(d / n, texts[n])
        return True

    def set_aside(self, day: str) -> None:
        """Move the stored final files of `day` (never logged) to `days/<day>/superseded/<n>/`."""
        d = self.home / "days" / day
        (d / "superseded").mkdir(parents=True, exist_ok=True)
        n = 1
        while True:
            try:
                (d / "superseded" / str(n)).mkdir()
                break
            except FileExistsError:
                n += 1
        to = d / "superseded" / str(n)
        for name in FILES:
            if (d / name).exists():
                os.rename(d / name, to / name)
        fsutil.fsync_dir(to)
        fsutil.fsync_dir(d)
        if day not in self.superseded:
            self.superseded.append(day)

    def auto_picks(self) -> None:
        """A `pick` (by auto) for each automatic candidate of the last AUTO_DAYS days the log holds as final (its
        day lines that are not back-filled), oldest first, unless the ledger has any pick or unpick event of
        that (code, day): the newest day's dated the run's Taipei date; an older day's only when its provisional
        list had been seen (`provisional_seen`), dated the calendar day after it. Read from the log, so picks a
        crashed or refused earlier run did not write are written by the next."""
        rows = [x for x in notifylog.day_lines(self.log_path) if not x["backfilled"]][-AUTO_DAYS:]
        for i, x in enumerate(rows):
            day, newest = x["date"], i == len(rows) - 1
            if not (newest or x["detail"]["provisional_seen"]):
                continue
            if not (self.home / "days" / day / "plan.json").exists():
                continue
            if not self.write_picks(day, update.taipei_today(self.now) if newest else _next_day(day)):
                return

    def write_picks(self, day: str, date: str) -> bool:
        """The automatic picks of the stored final plan of `day`, dated `date`, for each automatic candidate the
        ledger has no pick or unpick event of and that `view.can_pick` accepts at that moment (ruling R30: a pick
        of that day recorded after the list may have taken the place). Taken in the view's order (buy-backs first,
        then code order), each written pick counted before the next is checked; the check and the writes are done
        under one hold of the ledger's lock. False (and the problem recorded) when one cannot be written."""
        try:
            p = json.loads((self.home / "days" / day / "plan.json").read_text(encoding="utf-8"))
            todo = view._auto_order(p)
            amount = p["slots"]["amount"]
            # the check sees the not yet written automatic candidates as plain ones: a written one is a pick
            plain = {**p, "candidates": [{**c, "auto": False} for c in p["candidates"]]}
        except (OSError, ValueError, KeyError, TypeError) as e:
            self.problems.append(f"days/{day}/plan.json cannot be read ({type(e).__name__})")
            return False
        events = ledger.read(self.ledger_path)
        seen = {(e["code"], e["plan_date"]) for e in events if e["type"] in ("pick", "unpick")}
        if all((c["code"], day) in seen for c in todo):
            return True                                          # nothing to write: the lock is not taken
        try:
            with ledger.transaction(self.ledger_path) as tx:     # read, check and write under one hold of the lock
                seen = {(e["code"], e["plan_date"]) for e in tx.events if e["type"] in ("pick", "unpick")}
                for c in todo:
                    if (c["code"], day) in seen:
                        continue
                    if view.can_pick(plain, ledger.book(tx.events), c["code"], c["kind"]) is None:
                        ev = {"type": "pick", "date": date, "code": c["code"], "plan_date": day,
                              "kind": c["kind"], "amount": amount, "by": "auto", "idea": None}
                        tx.append(ev, self.stamp())
        except ledger.LedgerError as e:                          # a busy lock too: one problem line, the run goes on
            self.problems += e.problems
            return False
        return True

    def record(self) -> None:
        try:
            anchor.record(self.log_path, self.anchor_path, self.stamp())
        except anchor.AnchorMismatch as e:
            self.problems += e.problems
        except (notifylog.LogDamaged, OSError, ValueError) as e:
            self.problems.append(" ".join(str(e).split()))

    # ---- backups

    def backup(self) -> "dict | None":
        """Copy `ledger.jsonl` and `log/notify.jsonl` to `backups/<run's date>/` when their bytes differ from the
        newest copy of the same name in `backups/` (or there is none), then keep only the BACKUP_KEEP newest
        date folders. Nothing is done (None, nothing deleted) unless the ledger reads and the record check
        finds nothing wrong now, after this run's own writes. Returns {"date", "files"} or None when nothing
        was copied. A copy or a prune that fails is a problem line (`backup failed: <file>: <error class>`,
        `backup pruning failed: <folder>: <error class>`); the others are still tried and the run goes on."""
        if record_problems(self.home, self.anchor_path):
            return None
        try:
            ledger.read(self.ledger_path)
        except ledger.LedgerError:
            return None
        root = self.home / "backups"
        today = update.taipei_today(self.now)
        copied = []
        for src in (self.ledger_path, self.log_path):
            try:
                if not src.is_file():
                    continue
                data = src.read_bytes()
                newest = next((p for p in (root / d / src.name for d in reversed(_backup_dates(root)))
                               if p.is_file()), None)
                if newest is not None and newest.read_bytes() == data:
                    continue
                (root / today).mkdir(parents=True, exist_ok=True)
                fsutil.write_bytes_atomic(root / today / src.name, data)
                copied.append(src.name)
            except OSError as e:               # the run goes on: a failed copy must not stop the daily list
                self.problems.append(f"backup failed: {src.name}: {type(e).__name__}")
        try:
            old = [d for d in _backup_dates(root)[:-BACKUP_KEEP] if d != today]      # today's is never pruned
        except OSError as e:
            self.problems.append(f"backup pruning failed: backups: {type(e).__name__}")
            old = []
        for d in old:
            try:
                shutil.rmtree(root / d)
            except OSError as e:
                self.problems.append(f"backup pruning failed: {d}: {type(e).__name__}")
        return {"date": today, "files": copied} if copied else None

    # ---- provisional list

    def provisional_list(self, events: list, rule: dict, rules_path: Path, through) -> None:
        last = _last_px()
        if last is None or _is_final(self.home, last, _final_days(self.log_path), restart_point(self.log_path)):
            return
        if ledger.book(events, asof=last)["start"] is None:
            self.problems.append(f"the ledger has no event dated on or before {last}; nothing can be listed for it")
            return
        prov = through is None or last > through
        self.memo.clear()
        self.listed = None
        try:
            _, _, texts = _day(last, events, rule, rules_path, self.memo, provisional=prov, final_only=False)
        except (state.Refused, ValueError, OSError) as e:
            self.memo.clear()
            self.problems.append(f"{last} (provisional): {' '.join(str(e).split())}")
            return
        except BaseException:
            self.memo.clear()
            raise
        self.listed = (last, prov)             # its panels stay in the memo for the scorecard
        d = self.home / "days" / last / "provisional"
        d.mkdir(parents=True, exist_ok=True)
        for n in FILES:
            fsutil.write_atomic(d / n, texts[n])
        self.provisional = {"date": last}

    # ---- the scorecard

    def panels(self, day: str, events: list, provisional: bool) -> dict:
        """The scorecard's panels for the list of `day`, from the memo (the ones that list loaded in this run, or
        loaded now): {"twse", "tpex"}. The OTC panel only when a code of the ledger's lots is not in the listed
        panel and the OTC database exists and loads (not locked, not busy); otherwise "tpex" is None."""
        P = self.memo(config.TWSE_DB, asof=day, provisional=provisional)
        panels = {"twse": P, "tpex": None}
        codes = {e["code"] for e in events if e["type"] in ("open", "buy")}
        if any(c not in P.codes for c in codes) and Path(config.TPEX_DB).exists():
            try:
                panels["tpex"] = self.memo(config.TPEX_DB, asof=day, provisional=provisional)
            except (panel.OtcLocked, sqlite3.Error, OSError):
                pass                              # those codes are valued at cost
        return panels

    def account(self, day: str, events: list, panels: dict) -> dict:
        """The scorecard's account for the list of `day`, from the ledger's first event that carries value
        (`scorecard.first_value_day`) to `day`, on `panels`
        (`self.panels`). Codes of the ledger's lots that no loaded panel holds are valued at cost."""
        closes = {}

        def extra_value(key, shares, value, d):
            if d not in closes:
                keys = sorted({e["key"] for e in events if e["type"] == "other"})
                closes[d] = extra.closes(keys, d, [config.TWSE_DB, config.TPEX_DB])
            x = closes[d].get(key)
            if x is not None and shares is not None:
                return shares * x["close"]
            return value if value is not None else 0.0

        first = scorecard.first_value_day(events) or day
        return scorecard.account(events, panels, extra_value, first, day)

    def write_scorecard(self, events: list) -> bool:
        """The run's last step before the status: write `scorecard.json` for the newest list (`home.latest`),
        once, after the lists, the log, the anchor, the automatic picks and the backup. The record part comes
        from `record_problems`, the same check the run blocks on: with problems, only they are given. The items
        come from the plan files of the final days (`is_final`) up to that list's date, oldest first, and the
        ledger; the names and the ideas' `since` from that list's own `state.json`. False when
        there is no list, or when anything fails (any exception: one problem line naming its class; the old
        file is left as it was, and the run goes on)."""
        day = None
        try:
            cur = latest(self.home)
            if cur is None:
                return False
            day = cur["date"]
            if self.listed is not None and self.listed[0] == day:
                prov = self.listed[1]                 # the panels that list loaded are still in the memo
            else:
                self.memo.clear()
                prov = cur["kind"] == "provisional"
            panels = self.panels(day, events, prov)
            acct = self.account(day, events, panels)
            finals, restart = _final_days(self.log_path), restart_point(self.log_path)
            plans = [json.loads((self.home / "days" / d / "plan.json").read_text(encoding="utf-8"))
                     for d in _stored_dates(self.home) if d <= day and _is_final(self.home, d, finals, restart)]
            st = json.loads((cur["dir"] / "state.json").read_text(encoding="utf-8"))
            its = scorecard.items(plans, events, panels, day, state=st)
            problems = record_problems(self.home, self.anchor_path)
            if problems:
                rec = scorecard.unreadable(problems)
            else:
                try:
                    closed = calendar.closed_days(config.TWSE_DB)
                except sqlite3.Error:
                    closed = set()           # the problem line is `_where`'s, which reads the same table next
                rec = scorecard.record(self.log_path, self.anchor_path, _sessions(None, day), closed)
            obj = {"format": 1, "date": day, "account": acct, "record": rec, "items": its,
                   "sources": scorecard.sources(its), "ideas": scorecard.ideas(events, st)}
            fsutil.write_atomic(self.home / "scorecard.json", scorecard.dumps(obj))
            return True
        except Exception as e:                       # a derived file: its failure never stops the run
            what = "the scorecard" if day is None else f"the scorecard for {day}"
            self.problems.append(f"{what} cannot be made ({type(e).__name__}: {' '.join(str(e).split())})")
            return False
        finally:
            self.memo.clear()
            self.listed = None


def _stored_dates(home: Path) -> list:
    """The names of the date folders in `days/`, oldest first."""
    d = home / "days"
    return sorted(p.name for p in d.iterdir() if p.is_dir() and inputs_mod.is_date(p.name)) if d.is_dir() else []


def _backup_dates(root: Path) -> list:
    """The names of the folders directly under `root` that are dates (real folders, never links), oldest first."""
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir() if inputs_mod.is_date(p.name) and p.is_dir() and not p.is_symlink())


def _status(ran_at, problems, **kw) -> dict:
    out = {"ok": not problems, "ran_at": ran_at, "update": None, "ledger": None,
           "data_through": {"twse": None, "tpex": None}, "final": {"dates": [], "backfilled": [], "lines": 0},
           "provisional": None,
           "current": None, "changed_from_provisional": None, "open_items": 0, "awaiting_choice": 0,
           "next_session": None, "latest": None, "superseded": [], "backup": None, "scorecard": False,
           "problems": list(problems)}
    out.update(kw)
    return out


def run(home: Path, anchor_path: Path, now: datetime.datetime, do_update: bool = True, updater=None,
        clock=None) -> dict:
    """One daily run (see the module docstring); returns the status, which is also written to `status.json`.
    `now` must carry a time zone; `clock` (default: `now`) gives the time of each write to the log and ledger."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must carry a time zone")
    home = Path(home)
    home.mkdir(parents=True, exist_ok=True)
    ran_at = update.taipei_stamp(now)
    with _run_lock(home / ".lock") as held:
        if not held:
            return _status(ran_at, ["another run is in progress"])
        r = _Run(home, anchor_path, now, clock or (lambda: now))
        try:
            out = _work(r, do_update, updater)
        except (sqlite3.Error, ledger.LedgerError, notifylog.LogDamaged, OSError) as e:
            r.problems.append(f"the run stopped on a {type(e).__name__}: {' '.join(str(e).split())}")
            out = {**r.out, "final": r.final(), "provisional": r.provisional, "changed_from_provisional": r.changed,
                   "superseded": list(r.superseded)}
        status = _status(ran_at, r.problems, **out)
        fsutil.write_atomic(home / "status.json", _dumps(status))
        return status


def _work(r: _Run, do_update: bool, updater) -> dict:
    out = r.out                     # filled as the run goes, so a run that stops still reports what it did
    if do_update:
        try:
            res = (updater or (lambda: _update_all(update.taipei_today(r.now))))()
        except Exception:
            log.exception("the update failed")
            res = {m: "failed" for m in db.MARKETS}
        out["update"] = res
        r.problems += [f"update of {m} failed" for m in db.MARKETS if res.get(m) != "ok"]
    blocked = record_problems(r.home, r.anchor_path)        # blocks the final days and the log only
    r.problems += blocked
    out["data_through"] = {"twse": _through(config.TWSE_DB), "tpex": _through(config.TPEX_DB)}
    try:
        events = ledger.read(r.ledger_path)
    except ledger.LedgerError as e:
        r.problems += e.problems
        out["ledger"] = "damaged"
        return {**out, **_where(r, None)}
    out["ledger"] = "ok" if events else "empty"
    if events:
        rules_path = config.RULES_DIR / "rules.json"
        try:
            rule = rules_mod.load(rules_path)
        except (OSError, ValueError, KeyError) as e:
            r.problems.append(f"rule file {rules_path} cannot be used ({' '.join(str(e).split())})")
            out["backup"] = r.backup()
            return {**out, **_where(r, events)}
        through = out["data_through"]["twse"]
        if not blocked:
            if through is not None:
                r.finals(events, rule, rules_path, through)
            r.auto_picks()
            r.record()
            events = ledger.read(r.ledger_path)            # with the automatic picks just written
        out["backup"] = r.backup()                         # after the final days and the automatic picks
        r.provisional_list(events, rule, rules_path, through)
        out["scorecard"] = r.write_scorecard(events)
    else:
        out["backup"] = r.backup()
    out.update(final=r.final(), provisional=r.provisional, changed_from_provisional=r.changed,
               superseded=list(r.superseded))
    return {**out, **_where(r, events)}


def _where(r: _Run, events) -> dict:
    """current, open_items, awaiting_choice and next_session of the current list (`home.current`, the strategy);
    the items and the candidates need the book (`events`). `latest`: {"date", "kind", "next_session"} of the newest
    list (`home.latest`), whose prices the pages show. The next session is never before the run's Taipei date
    (`calendar.next_open`)."""
    cur = current(r.home)
    if cur is None:
        return {"current": None, "open_items": 0, "awaiting_choice": 0, "next_session": None, "latest": None}
    today = update.taipei_today(r.now)
    try:
        closed = calendar.closed_days(config.TWSE_DB)
    except sqlite3.Error as e:
        r.problems.append(f"the holiday table cannot be read ({e})")
        closed = set()
    nxt = calendar.next_open(cur["date"], today, closed)
    new = latest(r.home) or cur
    newest = {"date": new["date"], "kind": new["kind"], "next_session": calendar.next_open(new["date"], today, closed)}
    items = awaiting = 0
    if events is not None:
        where = cur["dir"].relative_to(r.home) / "plan.json"
        try:
            p = json.loads((cur["dir"] / "plan.json").read_text(encoding="utf-8"))
            v = view.build(p, ledger.book(events), nxt)
            items, awaiting = len(v["items"]), sum(1 for c in v["candidates"] if c["can_pick"])
        except (OSError, ValueError, KeyError, TypeError) as e:
            r.problems.append(f"{where} cannot be read as a list ({type(e).__name__}: {' '.join(str(e).split())})")
    return {"current": {"date": cur["date"], "kind": cur["kind"]}, "open_items": items, "awaiting_choice": awaiting,
            "next_session": nxt, "latest": newest}
