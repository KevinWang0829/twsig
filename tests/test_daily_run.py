import datetime
import fcntl
import gc
import hashlib
import json
import os
import weakref
from zoneinfo import ZoneInfo

import pytest
from desk_helpers import buy, cut_world, ev, events_for, make_desk_world, set_complete, write_rules

from twsig import anchor, config, ledger, notifylog, panel
from twsig.daily import run

TAIPEI = ZoneInfo("Asia/Taipei")


@pytest.fixture(scope="module")
def desk(tmp_path_factory):
    return make_desk_world(tmp_path_factory.mktemp("desk"))


def at(day, hhmm):
    """A Taipei-time datetime on `day` at `hhmm`."""
    h, m = map(int, hhmm.split(":"))
    return datetime.datetime.fromisoformat(day).replace(hour=h, minute=m, tzinfo=TAIPEI)


def next_day(day):
    return (datetime.date.fromisoformat(day) + datetime.timedelta(days=1)).isoformat()


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def ok():
    return {"twse": "ok", "tpex": "ok"}


def boom():
    raise AssertionError("the updater must not be called")


class World:
    """One test's copy of the desk world: databases cut at `px` and complete through `tw`/`tp`, a rule file
    decided on `decided`, a home folder with a ledger of `events`, an anchor file outside the home."""

    def __init__(self, desk, tmp_path, monkeypatch, px, tw=None, tp=None, decided=None, events=None):
        self.desk, self.D = desk, desk["D"]
        cfg = cut_world(desk, tmp_path / "data", px, tw, tp)
        for k, v in cfg.items():
            monkeypatch.setattr(config, k, v)
        write_rules(tmp_path / "rules", decided or self.d)
        monkeypatch.setattr(config, "RULES_DIR", tmp_path / "rules")
        self.tw, self.tp = cfg["TWSE_DB"], cfg["TPEX_DB"]
        self.home = tmp_path / "home"
        self.home.mkdir()
        self.anc = tmp_path / "keep" / "anchor.jsonl"
        self.ledger = self.home / "ledger.jsonl"
        self.log = self.home / "log" / "notify.jsonl"
        if events is None:
            events = base(self.D)
        if events:
            events_for(*events, path=self.ledger)

    @property
    def d(self):
        return self.D[230]

    def run(self, now, **kw):
        kw.setdefault("updater", ok)
        return run.run(self.home, self.anc, now, **kw)

    def lines(self):
        return [json.loads(x) for x in self.log.read_text(encoding="utf-8").splitlines()] if self.log.exists() else []

    def day_lines(self):
        return [x for x in self.lines() if x["kind"] == "day"]

    def day_dir(self, day):
        return self.home / "days" / day


def base(D):
    """Cash, then one steady holding (1103, never below its line) bought before the test days."""
    return [ev("cash", D[220], amount=1_000_000.0, note="start"),
            buy("S1", "1103", D[225], 100, 82.5)]


def tree_bytes(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


FILES = ["inputs.json", "plan.json", "ranking.json", "series.json", "state.json"]


def test_first_final_run_writes_files_log_anchor_and_auto_picks(desk, tmp_path, monkeypatch):
    w = World(desk, tmp_path, monkeypatch, px=desk["D"][230])
    D = w.d
    st = w.run(at(next_day(D), "07:00"))
    assert st["ok"] and st["problems"] == []
    assert st["final"]["dates"] == [D] and st["current"] == {"date": D, "kind": "final"}
    assert st["ledger"] == "ok" and st["update"] == ok() and st["provisional"] is None
    assert st["ran_at"] == f"{next_day(D)}T07:00+08:00"
    assert st["data_through"] == {"twse": D, "tpex": D}
    assert st["changed_from_provisional"] is None
    assert sorted(p.name for p in w.day_dir(D).iterdir() if p.is_file()) == FILES
    last = w.lines()[-1]
    det = last["detail"]
    assert last["kind"] == "day" and last["date"] == D and last["backfilled"] is False
    for name in ("inputs", "state", "plan"):
        assert det[f"{name}_sha256"] == sha256((w.day_dir(D) / f"{name}.json").read_bytes())
    assert det["written_at"] == st["ran_at"] and det["provisional_seen"] is False
    assert det["notices"] == len(w.lines()) - 1
    assert anchor.last(w.anc)["count"] == st["final"]["lines"] == len(w.lines())
    assert anchor.check(w.log, w.anc) == []
    plan = json.loads((w.day_dir(D) / "plan.json").read_text(encoding="utf-8"))
    autos = [c for c in plan["candidates"] if c["auto"]]
    assert [c["code"] for c in autos] == [desk["single_code"]]
    picks = [e for e in ledger.read(w.ledger) if e["type"] == "pick" and e["by"] == "auto"]
    assert [(p["code"], p["plan_date"], p["kind"], p["amount"], p["date"], p["idea"]) for p in picks] == \
        [(desk["single_code"], D, "entry", plan["slots"]["amount"], next_day(D), None)]
    assert picks[0]["at"] == st["ran_at"]
    inp = json.loads((w.day_dir(D) / "inputs.json").read_text(encoding="utf-8"))
    assert [h["code"] for h in inp["holdings"]] == ["1103"] and inp["settings"] == {"trend_rule": False,
                                                                                    "stock_share": 0.2}
    ranking = json.loads((w.day_dir(D) / "ranking.json").read_text(encoding="utf-8"))
    assert ranking and all({"code", "ratio", "rank_pct"} <= set(r) for r in ranking)
    series = json.loads((w.day_dir(D) / "series.json").read_text(encoding="utf-8"))
    assert series["date"] == D and {"1103", desk["single_code"]} <= set(series["series"])
    assert st["next_session"] == w.D[231] and st["open_items"] >= 1         # at least the automatic purchase
    assert st["open_items"] == len([i for i in _view(w, D)["items"]])


def _view(w, day, kind="final"):
    from twsig import calendar
    from twsig.daily import view
    d = w.day_dir(day) if kind == "final" else w.day_dir(day) / "provisional"
    p = json.loads((d / "plan.json").read_text(encoding="utf-8"))
    return view.build(p, ledger.book(ledger.read(w.ledger)), calendar.next_session(day, set()))


def test_evening_run_is_provisional_only(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[231], tw=D[230], tp=D[230])
    D1 = D[231]
    st = w.run(at(D1, "21:30"))
    assert st["ok"], st["problems"]
    # the list to act on stays the newest final one; the provisional one gives only the newest prices
    assert st["provisional"] == {"date": D1} and st["current"] == {"date": D[230], "kind": "final"}
    assert st["latest"] == {"date": D1, "kind": "provisional", "next_session": D[232]}
    assert (w.day_dir(D1) / "provisional" / "plan.json").exists() and not (w.day_dir(D1) / "plan.json").exists()
    assert sorted(p.name for p in (w.day_dir(D1) / "provisional").iterdir()) == FILES
    assert D1 not in [x["date"] for x in w.day_lines()]
    assert D1 not in st["final"]["dates"]
    plan = json.loads((w.day_dir(D1) / "provisional" / "plan.json").read_text(encoding="utf-8"))
    assert plan["date"] == D1 and plan["provisional"] is True and plan["final"] is False
    assert st["next_session"] == D1
    assert json.loads((w.home / "scorecard.json").read_text(encoding="utf-8"))["date"] == D1


# Review Focus 5
def test_a_run_before_seven_does_not_finalise_yesterday(desk, tmp_path, monkeypatch):
    D = desk["D"]
    D1 = D[231]
    w = World(desk, tmp_path, monkeypatch, px=D1)
    st = w.run(at(next_day(D1), "01:00"))
    assert D1 not in st["final"]["dates"] and st["final"]["dates"] == [D[230]]
    assert st["current"] == {"date": D[230], "kind": "final"} and st["provisional"] == {"date": D1}
    assert st["latest"]["date"] == D1 and st["latest"]["kind"] == "provisional"
    prov = json.loads((w.day_dir(D1) / "provisional" / "plan.json").read_text(encoding="utf-8"))
    assert prov["provisional"] is False and prov["final"] is True        # complete, only not yet 07:00
    st = w.run(at(next_day(D1), "06:59"))
    assert st["final"]["dates"] == [] and st["current"] == {"date": D[230], "kind": "final"}
    st = w.run(at(next_day(D1), "07:00"))
    assert st["final"]["dates"] == [D1] and st["changed_from_provisional"] is False
    assert st["current"] == {"date": D1, "kind": "final"} and st["provisional"] is None
    det = w.day_lines()[-1]["detail"]
    assert w.day_lines()[-1]["date"] == D1
    assert det["provisional_seen"] is True and det["provisional_same"] is True


def test_changed_from_provisional_is_reported(desk, tmp_path, monkeypatch):
    D = desk["D"]
    D1 = D[231]
    w = World(desk, tmp_path, monkeypatch, px=D1, tw=D[230], tp=D[230])
    w.run(at(D1, "21:30"))
    assert (w.day_dir(D1) / "provisional" / "plan.json").exists()
    ledger.append(w.ledger, ev("sell", D1, code="1103", shares=100, price=83.0, fee=20, tax=24, plan_date=None),
                  f"{D1}T22:00+08:00")
    set_complete(w.tw, D1)
    set_complete(w.tp, D1)
    st = w.run(at(next_day(D1), "07:00"))
    assert st["final"]["dates"] == [D1] and st["changed_from_provisional"] is True
    det = w.day_lines()[-1]["detail"]
    assert det["provisional_seen"] is True and det["provisional_same"] is False


def test_catch_up_runs_each_missed_day_in_order_with_that_days_book(desk, tmp_path, monkeypatch):
    D = desk["D"]
    events = base(D) + [buy("X1", "2401", D[231], 200, 49.0)]
    w = World(desk, tmp_path, monkeypatch, px=D[232], events=events)
    st = w.run(at(next_day(D[232]), "08:30"))
    assert st["ok"], st["problems"]
    assert st["final"]["dates"] == [D[230], D[231], D[232]]
    assert [x["date"] for x in w.day_lines()] == [D[230], D[231], D[232]]
    holdings = {d: [h["code"] for h in json.loads((w.day_dir(d) / "inputs.json").read_text())["holdings"]]
                for d in D[230:233]}
    assert holdings == {D[230]: ["1103"], D[231]: ["1103", "2401"], D[232]: ["1103", "2401"]}
    seqs = [x["seq"] for x in w.lines()]
    assert seqs == list(range(1, len(seqs) + 1))
    auto = [e for e in ledger.read(w.ledger) if e["type"] == "pick"]
    assert all(p["plan_date"] == D[232] for p in auto)            # an earlier caught-up day gets no automatic pick
    assert st["current"] == {"date": D[232], "kind": "final"}


def test_catch_up_keeps_only_one_days_panels_alive(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[232])
    real, alive = panel.load_panel, []

    def spy(path, asof=None, provisional=False):
        gc.collect()
        older = [a for a, r in alive if r() is not None and a < asof]
        assert older == [], f"panels of {older} still alive while loading {asof}"
        P = real(path, asof=asof, provisional=provisional)
        alive.append((asof, weakref.ref(P)))
        keys.append((str(path), asof, provisional))
        return P

    keys = []

    monkeypatch.setattr(panel, "load_panel", spy)
    st = w.run(at(next_day(D[232]), "08:30"))
    assert st["final"]["dates"] == [D[230], D[231], D[232]]
    assert [a for a, _ in alive] == sorted(a for a, _ in alive)
    assert len(keys) == len(set(keys))                            # each panel is loaded once (the memo)


def test_days_before_the_ledger_start_are_backfilled_market_only(desk, tmp_path, monkeypatch):
    D = desk["D"]
    events = [ev("cash", D[230], amount=1_000_000.0, note="start")]
    w = World(desk, tmp_path, monkeypatch, px=D[230], decided=D[227], events=events)
    st = w.run(at(next_day(D[230]), "07:00"))
    assert st["ok"], st["problems"]
    assert st["final"]["dates"] == [D[230]] and st["final"]["backfilled"] == [D[227], D[228], D[229]]
    assert all(not (w.day_dir(d) / "plan.json").exists() for d in st["final"]["backfilled"])
    assert all((w.day_dir(d) / "plan.json").exists() for d in st["final"]["dates"])
    days = w.day_lines()
    assert [x["date"] for x in days] == [D[227], D[228], D[229], D[230]]
    for x in days[:3]:
        assert x["backfilled"] is True and x["kind"] == "day"
        assert (x["detail"]["inputs_sha256"], x["detail"]["state_sha256"], x["detail"]["plan_sha256"]) == \
            (None, None, None)
        assert not w.day_dir(x["date"]).exists()
    assert all(x["backfilled"] for x in w.lines() if x["date"] < D[230])
    assert all(x["kind"] in notifylog.MARKET_KINDS + ("day",) for x in w.lines() if x["date"] < D[230])
    assert days[3]["backfilled"] is False and days[3]["detail"]["plan_sha256"] is not None
    assert anchor.check(w.log, w.anc) == []


def test_otc_lag_stops_at_the_first_non_final_day_and_says_which_database(desk, tmp_path, monkeypatch):
    D = desk["D"]
    events = base(D) + [buy("O1", desk["otc_code"], D[226], 10, 400.0)]
    w = World(desk, tmp_path, monkeypatch, px=D[232], tw=D[232], tp=D[230], events=events)
    st = w.run(at(next_day(D[232]), "07:30"))
    assert not st["ok"]
    assert st["final"]["dates"] == [D[230]]
    assert [x["date"] for x in w.day_lines()] == [D[230]]
    assert len(st["problems"]) == 1
    p = st["problems"][0]
    assert D[231] in p and "tpex" in p and D[230] in p and "not final" in p
    assert not w.day_dir(D[231]).exists()
    assert st["provisional"] == {"date": D[232]}
    # what is to be done waits for the complete data: the newest final list
    assert st["current"] == {"date": D[230], "kind": "final"}
    assert st["latest"]["date"] == D[232] and st["latest"]["kind"] == "provisional"
    assert st["data_through"] == {"twse": D[232], "tpex": D[230]}


def test_anchor_problem_blocks_the_log_but_still_gives_a_provisional_list(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[231], tw=D[230], tp=D[230])
    now = at(next_day(D[230]), "07:00")
    w.run(now)
    prov = w.day_dir(D[231]) / "provisional"
    assert (prov / "plan.json").exists()
    for p in prov.iterdir():
        p.unlink()
    prov.rmdir()
    cut = b"".join(w.log.read_bytes().splitlines(keepends=True)[:-1])
    w.log.write_bytes(cut)
    anchor_before, ledger_before = w.anc.read_bytes(), w.ledger.read_bytes()
    set_complete(w.tw, D[231])                       # D[231] would now be final, but the log is not trusted
    set_complete(w.tp, D[231])
    calls = []
    st = w.run(at(next_day(D[231]), "07:00"), updater=lambda: calls.append(1) or ok())
    assert calls == [1] and st["update"] == ok()                  # the data are still refreshed
    assert not st["ok"] and any("fewer than" in p for p in st["problems"])
    assert st["final"] == {"dates": [], "backfilled": [], "lines": 0}
    assert w.log.read_bytes() == cut and w.anc.read_bytes() == anchor_before
    assert w.ledger.read_bytes() == ledger_before
    assert not (w.day_dir(D[231]) / "plan.json").exists()
    assert (prov / "plan.json").exists() and st["provisional"] == {"date": D[231]}
    assert st["current"] == {"date": D[231], "kind": "provisional"}


def test_damaged_log_is_reported_and_nothing_final_is_written(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    w.log.parent.mkdir()
    w.log.write_bytes(b"not a line\n")
    st = w.run(at(next_day(D[230]), "07:00"))
    assert not st["ok"] and any(p.startswith("line 1:") for p in st["problems"])
    assert w.log.read_bytes() == b"not a line\n" and not w.anc.exists()
    assert not (w.day_dir(D[230]) / "plan.json").exists()


def test_damaged_ledger_is_reported_and_nothing_is_written(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230], events=[])
    w.ledger.write_bytes(b"not json\n")
    st = w.run(at(next_day(D[230]), "07:00"))
    assert not st["ok"] and st["ledger"] == "damaged"
    assert st["problems"] and st["problems"][0].startswith("line 1: not valid JSON")
    assert not (w.home / "days").exists() and not (w.home / "log").exists() and not w.anc.exists()
    assert w.ledger.read_bytes() == b"not json\n"
    assert st["current"] is None and st["open_items"] == 0


def test_update_failure_is_reported_and_the_run_continues(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    st = w.run(at(next_day(D[230]), "07:00"), updater=lambda: {"twse": "ok", "tpex": "failed"})
    assert st["update"] == {"twse": "ok", "tpex": "failed"}
    assert not st["ok"] and st["problems"] == ["update of tpex failed"]
    assert st["final"]["dates"] == [D[230]]


def test_default_updater_updates_both_markets_one_failing_alone(desk, tmp_path, monkeypatch):
    from twsig import update
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    calls = []

    def fake(db_path, end=None, fetcher=None, today=None):
        calls.append((db_path, today))
        if db_path == config.TWSE_DB:
            raise RuntimeError("exchange down")
        return {}

    monkeypatch.setattr(update, "run", fake)
    st = run.run(w.home, w.anc, at(next_day(D[230]), "07:00"))
    assert calls == [(config.TWSE_DB, next_day(D[230])), (config.TPEX_DB, next_day(D[230]))]
    assert st["update"] == {"twse": "failed", "tpex": "ok"} and st["problems"] == ["update of twse failed"]
    assert st["final"]["dates"] == [D[230]]
    calls.clear()
    st = run.run(w.home, w.anc, at(next_day(D[230]), "07:00"), do_update=False)
    assert calls == [] and st["update"] is None and st["ok"]


def test_rerun_is_idempotent(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[231], tw=D[230], tp=D[230])
    now = at(next_day(D[230]), "07:00")
    first = w.run(now)
    before = (tree_bytes(w.home / "days"), w.log.read_bytes(), w.ledger.read_bytes(), w.anc.read_bytes())
    again = w.run(now)
    after = (tree_bytes(w.home / "days"), w.log.read_bytes(), w.ledger.read_bytes(), w.anc.read_bytes())
    assert after == before
    assert again["final"] == {"dates": [], "backfilled": [], "lines": 0} and again["ok"]
    assert again["current"] == first["current"] and again["open_items"] == first["open_items"]


def test_a_stored_file_without_a_day_line_that_differs_is_set_aside(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    w.day_dir(D[230]).mkdir(parents=True)
    (w.day_dir(D[230]) / "plan.json").write_bytes(b"{}\n")
    st = w.run(at(next_day(D[230]), "07:00"))
    assert st["ok"], st["problems"]
    assert st["superseded"] == [D[230]] and st["final"]["dates"] == [D[230]]
    aside = w.day_dir(D[230]) / "superseded" / "1"
    assert sorted(p.name for p in aside.iterdir()) == ["plan.json"] and (aside / "plan.json").read_bytes() == b"{}\n"
    assert sorted(p.name for p in w.day_dir(D[230]).iterdir() if p.is_file()) == FILES
    assert w.day_lines()[-1]["detail"]["plan_sha256"] == sha256((w.day_dir(D[230]) / "plan.json").read_bytes())
    assert st["current"] == {"date": D[230], "kind": "final"}
    assert len([e for e in ledger.read(w.ledger) if e["type"] == "pick"]) == 1


def test_final_stored_files_that_differ_are_still_never_overwritten(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    now = at(next_day(D[230]), "07:00")
    assert w.run(now)["final"]["dates"] == [D[230]]
    stored = tree_bytes(w.day_dir(D[230]))
    texts = {n: (w.day_dir(D[230]) / n).read_text(encoding="utf-8") for n in FILES}
    r = run._Run(w.home, w.anc, now, lambda: now)
    assert r.store(D[230], texts) is True and r.problems == [] and r.superseded == []   # same bytes: kept as they are
    texts["plan.json"] = "{}\n"
    assert r.store(D[230], texts) is False
    assert r.problems == [f"days/{D[230]}/plan.json differs from the stored one"] and r.superseded == []
    assert tree_bytes(w.day_dir(D[230])) == stored and not (w.day_dir(D[230]) / "superseded").exists()


def test_stored_files_without_a_day_line_are_provisional_until_the_rerun_appends(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    now = at(next_day(D[230]), "07:00")
    real = notifylog.locked

    def busy(path, wait=5.0):
        raise notifylog.LogLocked(f"the log {path} is in use by another run")

    monkeypatch.setattr(notifylog, "locked", busy)
    st = w.run(now)
    assert not st["ok"] and st["problems"] == [f"the log {w.log} is in use by another run"]
    assert sorted(p.name for p in w.day_dir(D[230]).iterdir() if p.is_file()) == FILES
    assert w.day_lines() == [] and st["final"] == {"dates": [], "backfilled": [], "lines": 0}
    assert st["current"] == {"date": D[230], "kind": "provisional"}
    assert run.current(w.home)["dir"] == w.day_dir(D[230]) / "provisional"
    assert not [e for e in ledger.read(w.ledger) if e["type"] == "pick"]
    stored = tree_bytes(w.day_dir(D[230]))
    monkeypatch.setattr(notifylog, "locked", real)
    st = w.run(now)
    assert st["ok"] and st["final"]["dates"] == [D[230]] and st["current"] == {"date": D[230], "kind": "final"}
    assert tree_bytes(w.day_dir(D[230])) == stored
    assert [x["date"] for x in w.day_lines()] == [D[230]]
    assert len([e for e in ledger.read(w.ledger) if e["type"] == "pick"]) == 1


def test_picks_lost_by_a_crashed_run_are_written_by_the_next_exactly_once(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    now = at(next_day(D[230]), "07:00")
    real = run._Run.auto_picks

    def crash(self):
        raise RuntimeError("power cut")

    monkeypatch.setattr(run._Run, "auto_picks", crash)
    with pytest.raises(RuntimeError):
        w.run(now)
    assert [x["date"] for x in w.day_lines()] == [D[230]]
    assert not [e for e in ledger.read(w.ledger) if e["type"] == "pick"]
    monkeypatch.setattr(run._Run, "auto_picks", real)
    for _ in range(2):
        st = w.run(now)
        assert st["ok"] and st["final"]["dates"] == []
        picks = [e for e in ledger.read(w.ledger) if e["type"] == "pick"]
        assert [(p["code"], p["plan_date"], p["by"]) for p in picks] == [(desk["single_code"], D[230], "auto")]


def test_an_unpicked_automatic_candidate_is_not_picked_again(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    now = at(next_day(D[230]), "07:00")
    w.run(now)
    ledger.append(w.ledger, ev("unpick", next_day(D[230]), code=desk["single_code"], plan_date=D[230]),
                  f"{next_day(D[230])}T07:10+08:00")
    before = w.ledger.read_bytes()
    st = w.run(now)
    assert st["ok"] and w.ledger.read_bytes() == before
    assert ledger.book(ledger.read(w.ledger))["picks"] == []


def test_auto_pick_is_dated_by_now_and_stamped_by_the_clock(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    late = at(next_day(next_day(D[230])), "00:05")
    w.run(at(next_day(D[230]), "23:58"), clock=lambda: late)
    (p,) = [e for e in ledger.read(w.ledger) if e["type"] == "pick"]
    assert p["date"] == next_day(D[230]) and p["at"] == f"{next_day(next_day(D[230]))}T00:05+08:00"


def test_unreadable_provisional_plan_counts_as_not_seen(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    prov = w.day_dir(D[230]) / "provisional"
    prov.mkdir(parents=True)
    (prov / "plan.json").write_bytes(b"{not json")
    st = w.run(at(next_day(D[230]), "07:00"))
    assert st["problems"] == [f"days/{D[230]}/provisional/plan.json cannot be read (JSONDecodeError)"]
    assert st["final"]["dates"] == [D[230]] and st["changed_from_provisional"] is None
    det = w.day_lines()[-1]["detail"]
    assert det["provisional_seen"] is False and det["provisional_same"] is None
    assert json.loads((w.home / "status.json").read_text(encoding="utf-8")) == st
    assert st["current"] == {"date": D[230], "kind": "final"}


def test_a_database_error_is_reported_in_the_status(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    w.tw.write_bytes(b"this is not a database" * 100)
    st = w.run(at(next_day(D[230]), "07:00"))
    assert not st["ok"] and st["update"] == ok()
    assert len(st["problems"]) == 1 and st["problems"][0].startswith("the run stopped on a DatabaseError")
    assert json.loads((w.home / "status.json").read_text(encoding="utf-8")) == st
    assert not (w.home / "log").exists()


# Review Focus 4
def test_second_run_while_locked_does_nothing(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    before = w.ledger.read_bytes()
    fd = os.open(w.home / ".lock", os.O_RDWR | os.O_CREAT)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        st = w.run(at(next_day(D[230]), "07:00"), updater=boom)
    finally:
        os.close(fd)
    assert st["ok"] is False and st["problems"] == ["another run is in progress"]
    assert not (w.home / "log").exists() and not (w.home / "days").exists()
    assert not (w.home / "status.json").exists() and w.ledger.read_bytes() == before


def test_status_file_matches_the_return_value(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[231], tw=D[230], tp=D[230])
    st = w.run(at(D[231], "21:30"))
    assert json.loads((w.home / "status.json").read_text(encoding="utf-8")) == st
    assert set(st) == {"ok", "ran_at", "update", "ledger", "data_through", "final", "provisional", "current",
                       "changed_from_provisional", "open_items", "awaiting_choice", "next_session", "latest", "superseded",
                       "backup", "scorecard", "problems"}
    assert st["superseded"] == []


def test_empty_ledger_does_nothing_but_update(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230], events=[])
    st = w.run(at(next_day(D[230]), "07:00"))
    assert st["ok"] and st["ledger"] == "empty" and st["update"] == ok() and st["problems"] == []
    assert st["final"] == {"dates": [], "backfilled": [], "lines": 0} and st["provisional"] is None and st["current"] is None
    assert st["awaiting_choice"] == 0
    assert not (w.home / "days").exists() and not (w.home / "log").exists()
    assert json.loads((w.home / "status.json").read_text(encoding="utf-8")) == st


def test_written_at_is_taken_just_before_each_append(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    late = at(next_day(D[230]), "09:05")
    st = w.run(at(next_day(D[230]), "08:55"), clock=lambda: late)
    assert st["ran_at"] == f"{next_day(D[230])}T08:55+08:00"
    assert w.day_lines()[-1]["detail"]["written_at"] == f"{next_day(D[230])}T09:05+08:00"
    assert anchor.last(w.anc)["at"] == f"{next_day(D[230])}T09:05+08:00"


def test_naive_now_is_refused(tmp_path):
    with pytest.raises(ValueError):
        run.run(tmp_path, tmp_path / "a.jsonl", datetime.datetime(2026, 12, 1, 7, 0), updater=ok)


def _closed(home, day, backfilled=False):
    """Close `day` in the home's log with a minimal day line."""
    s = {"date": day, "market": {"index_close": 1.0}, "rules_version": "v"}
    e = notifylog.day_entry(s, 0, {"inputs_sha256": None, "state_sha256": None, "plan_sha256": None},
                            f"{next_day(day)}T07:00+08:00", None)
    (home / "log").mkdir(exist_ok=True)
    notifylog.append(home / "log" / "notify.jsonl", [e], backfilled, written_on=next_day(day))


def test_latest_prefers_the_final_list_of_the_newest_day(tmp_path):
    assert run.latest(tmp_path) is None
    day1 = tmp_path / "days" / "2026-12-01"
    (day1 / "provisional").mkdir(parents=True)
    (day1 / "plan.json").write_text("{}\n")
    (day1 / "provisional" / "plan.json").write_text("{}\n")
    # stored but not in the log: the provisional list
    assert run.latest(tmp_path) == {"date": "2026-12-01", "kind": "provisional", "dir": day1 / "provisional"}
    (day1 / "provisional" / "plan.json").unlink()
    assert run.latest(tmp_path) == {"date": "2026-12-01", "kind": "provisional", "dir": day1}
    _closed(tmp_path, "2026-11-30", backfilled=True)              # a back-filled day line makes nothing final
    assert run.latest(tmp_path)["kind"] == "provisional"
    _closed(tmp_path, "2026-12-01")
    assert run.latest(tmp_path) == {"date": "2026-12-01", "kind": "final", "dir": day1}
    (tmp_path / "days" / "2026-12-02" / "provisional").mkdir(parents=True)
    (tmp_path / "days" / "2026-12-02" / "provisional" / "plan.json").write_text("{}\n")
    assert run.latest(tmp_path) == {"date": "2026-12-02", "kind": "provisional",
                                    "dir": tmp_path / "days" / "2026-12-02" / "provisional"}
    log = tmp_path / "log" / "notify.jsonl"
    log.write_bytes(log.read_bytes() + b"damaged\n")                # a damaged log: no day is final, no raise
    (tmp_path / "days" / "2026-12-02" / "provisional" / "plan.json").unlink()
    assert run.latest(tmp_path) == {"date": "2026-12-01", "kind": "provisional", "dir": day1}
    assert run.FINAL_HOUR == 7


def test_current_is_the_newest_final_list_once_there_is_one(tmp_path):
    assert run.current(tmp_path) is None
    day1 = tmp_path / "days" / "2026-12-01"
    (day1 / "provisional").mkdir(parents=True)
    (day1 / "provisional" / "plan.json").write_text("{}\n")
    # no final list yet: the newest one
    assert run.current(tmp_path) == {"date": "2026-12-01", "kind": "provisional", "dir": day1 / "provisional"}
    (day1 / "plan.json").write_text("{}\n")
    _closed(tmp_path, "2026-12-01")
    day2 = tmp_path / "days" / "2026-12-02"
    (day2 / "provisional").mkdir(parents=True)
    (day2 / "provisional" / "plan.json").write_text("{}\n")
    (day2 / "plan.json").write_text("{}\n")                          # stored, not yet in the log
    assert run.current(tmp_path) == {"date": "2026-12-01", "kind": "final", "dir": day1}
    assert run.latest(tmp_path)["date"] == "2026-12-02"
    _closed(tmp_path, "2026-12-02")
    assert run.current(tmp_path) == {"date": "2026-12-02", "kind": "final", "dir": day2}


def test_a_ledger_dated_after_the_list_day_is_reported(desk, tmp_path, monkeypatch):
    D = desk["D"]
    events = [ev("cash", D[231], amount=1_000_000.0, note="start")]       # dated the calendar day, not the list day
    w = World(desk, tmp_path, monkeypatch, px=D[230], events=events)
    st = w.run(at(D[230], "21:30"))
    assert not st["ok"]
    assert st["problems"] == [f"the ledger has no event dated on or before {D[230]}; nothing can be listed for it"]
    assert st["provisional"] is None and st["current"] is None and st["open_items"] == 0
    assert not (w.day_dir(D[230]) / "provisional").exists()
    st = w.run(at(next_day(D[230]), "07:00"))                               # the day is back-filled, not listed
    assert st["final"]["backfilled"] == [D[230]] and st["final"]["dates"] == []
    assert st["problems"] == [f"the ledger has no event dated on or before {D[230]}; nothing can be listed for it"]


def test_next_session_is_never_a_past_date(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    st = w.run(at(D[233], "08:00"))                                         # the data stopped three sessions ago
    assert st["current"] == {"date": D[230], "kind": "final"} and st["next_session"] == D[233]
    st = w.run(at(next_day(D[230]), "07:00"))
    assert st["next_session"] == D[231]


def test_awaiting_choice_counts_the_candidates_that_can_still_be_picked(desk, tmp_path, monkeypatch):
    D = desk["D"]
    day = desk["two_day"]
    i = D.index(day)
    w = World(desk, tmp_path, monkeypatch, px=day, decided=day,
              events=[ev("cash", D[i - 10], amount=1_000_000.0, note="start"),
                      *(buy(f"H{k}", c, D[i - 10], 10, 60.0) for k, c in enumerate(("1103", "2401", "2402", "2305")))])
    st = w.run(at(next_day(day), "07:00"))
    assert st["ok"], st["problems"]
    v = _view(w, day)
    assert [c["code"] for c in v["candidates"]] == desk["two_codes"] and not any(c["auto"] for c in v["candidates"])
    assert st["awaiting_choice"] == sum(c["can_pick"] for c in v["candidates"]) == 2


def test_auto_picks_of_an_older_day_seen_provisionally_are_written_before_the_newer_day(desk, tmp_path, monkeypatch):
    D = desk["D"]
    d1, d2 = D[230], D[231]
    w = World(desk, tmp_path, monkeypatch, px=d1, decided=d1)
    st = w.run(at(d1, "21:30"))                                              # the evening list of d1 is seen
    assert st["provisional"] == {"date": d1} and st["final"]["dates"] == []
    for k, v in cut_world(desk, tmp_path / "data2", d2).items():             # then the Mac is off a day
        monkeypatch.setattr(config, k, v)
    st = w.run(at(next_day(d2), "08:00"))                                    # d1 and d2 finalised in one run
    assert st["ok"], st["problems"]
    assert st["final"]["dates"] == [d1, d2]
    lines = {x["date"]: x["detail"] for x in w.day_lines()}
    assert lines[d1]["provisional_seen"] is True
    picks = [e for e in ledger.read(w.ledger) if e["type"] == "pick"]
    assert [(p["code"], p["plan_date"], p["by"], p["date"]) for p in picks if p["plan_date"] == d1] == \
        [(desk["single_code"], d1, "auto", next_day(d1))]
    plan2 = json.loads((w.day_dir(d2) / "plan.json").read_text(encoding="utf-8"))
    assert [(p["code"], p["signal_date"]) for p in plan2["pending"]] == [(desk["single_code"], d1)]
    seqs = [e["seq"] for e in ledger.read(w.ledger)]
    again = w.run(at(next_day(d2), "08:00"))                                 # idempotent
    assert again["ok"] and [e["seq"] for e in ledger.read(w.ledger)] == seqs


def test_auto_picks_of_an_older_day_not_seen_are_not_written(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[231], decided=D[230])
    st = w.run(at(next_day(D[231]), "08:00"))
    assert st["final"]["dates"] == [D[230], D[231]]
    assert all(p["plan_date"] == D[231] for p in ledger.read(w.ledger) if p["type"] == "pick")


def _busy(path, wait=5.0):
    raise notifylog.LogLocked(f"the log {path} is in use by another run")


def test_unlogged_stored_files_that_differ_are_set_aside(desk, tmp_path, monkeypatch):
    D = desk["D"]
    day = D[230]
    w = World(desk, tmp_path, monkeypatch, px=day)
    now = at(next_day(day), "07:00")
    real = notifylog.locked
    monkeypatch.setattr(notifylog, "locked", _busy)              # the files are stored, the log is not written
    st = w.run(now)
    assert not st["ok"] and w.day_lines() == [] and st["superseded"] == []
    old = tree_bytes(w.day_dir(day))
    old_files = {n: (w.day_dir(day) / n).read_bytes() for n in FILES}
    ledger.append(w.ledger, ev("cash", day, amount=5000.0, note="late"), f"{next_day(day)}T07:05+08:00")
    monkeypatch.setattr(notifylog, "locked", real)
    st = w.run(now)
    assert st["ok"], st["problems"]
    assert st["superseded"] == [day] and (w.day_dir(day) / "superseded" / "1" / "plan.json").exists()
    aside = w.day_dir(day) / "superseded" / "1"
    assert {n: (aside / n).read_bytes() for n in FILES} == old_files and sorted(p.name for p in aside.iterdir()) == FILES
    assert (w.day_dir(day) / "plan.json").read_bytes() != old_files["plan.json"]           # the cash is in it
    (line,) = [x for x in w.day_lines() if x["date"] == day]
    assert line["detail"]["plan_sha256"] == sha256((w.day_dir(day) / "plan.json").read_bytes())
    assert st["final"]["dates"] == [day] and st["current"] == {"date": day, "kind": "final"}
    assert json.loads((w.home / "status.json").read_text(encoding="utf-8"))["superseded"] == [day]
    again = w.run(now)
    assert again["ok"] and again["superseded"] == [] and not (w.day_dir(day) / "superseded" / "2").exists()
    assert old != tree_bytes(w.day_dir(day))


def test_set_aside_takes_the_smallest_unused_number(desk, tmp_path, monkeypatch):
    D = desk["D"]
    day = D[230]
    w = World(desk, tmp_path, monkeypatch, px=day)
    (w.day_dir(day) / "superseded" / "2").mkdir(parents=True)
    (w.day_dir(day) / "plan.json").write_bytes(b"{}\n")
    st = w.run(at(next_day(day), "07:00"))
    assert st["ok"] and st["superseded"] == [day]
    assert (w.day_dir(day) / "superseded" / "1" / "plan.json").read_bytes() == b"{}\n"
    assert list((w.day_dir(day) / "superseded" / "2").iterdir()) == []


def _two_days_seen(desk, tmp_path, monkeypatch):
    """A world where the evening list of d1 was seen, then d2's data arrived: the next morning run makes both final."""
    D = desk["D"]
    d1, d2 = D[230], D[231]
    w = World(desk, tmp_path, monkeypatch, px=d1, decided=d1)
    assert w.run(at(d1, "21:30"))["provisional"] == {"date": d1}
    for k, v in cut_world(desk, tmp_path / "data2", d2).items():
        monkeypatch.setattr(config, k, v)
    return w, d1, d2


def _picks_of(w, day):
    return [(p["code"], p["plan_date"], p["by"], p["date"]) for p in ledger.read(w.ledger)
            if p["type"] == "pick" and p["plan_date"] == day]


def test_older_days_picks_are_written_by_a_later_run_after_a_crash(desk, tmp_path, monkeypatch):
    w, d1, d2 = _two_days_seen(desk, tmp_path, monkeypatch)
    real = run._Run.write_picks

    def crash(self, day, date):
        if day == d1:
            raise RuntimeError("power cut")
        return real(self, day, date)

    monkeypatch.setattr(run._Run, "write_picks", crash)
    with pytest.raises(RuntimeError):
        w.run(at(next_day(d2), "08:00"))
    assert [x["date"] for x in w.day_lines()] == [d1] and _picks_of(w, d1) == []
    monkeypatch.setattr(run._Run, "write_picks", real)
    st = w.run(at(next_day(d2), "08:00"))
    assert st["ok"], st["problems"]
    assert st["final"]["dates"] == [d2]
    assert _picks_of(w, d1) == [(desk["single_code"], d1, "auto", next_day(d1))]
    plan2 = json.loads((w.day_dir(d2) / "plan.json").read_text(encoding="utf-8"))
    assert [(p["code"], p["signal_date"]) for p in plan2["pending"]] == [(desk["single_code"], d1)]
    seqs = [e["seq"] for e in ledger.read(w.ledger)]
    assert w.run(at(next_day(d2), "08:00"))["ok"] and [e["seq"] for e in ledger.read(w.ledger)] == seqs


def test_a_busy_ledger_lock_is_a_problem_line_and_the_run_goes_on(desk, tmp_path, monkeypatch):
    import fcntl
    import os
    w, d1, d2 = _two_days_seen(desk, tmp_path, monkeypatch)
    real = ledger.transaction
    monkeypatch.setattr(ledger, "transaction", lambda path, wait=5.0: real(path, 0.1))
    fd = os.open(w.ledger, os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        st = w.run(at(next_day(d2), "08:00"))
    finally:
        os.close(fd)
    assert st["problems"] and all("in use by another writer" in x for x in st["problems"]), st["problems"]
    assert not any("the run stopped" in x for x in st["problems"])
    assert st["provisional"] is not None and st["backup"] is not None and st["scorecard"] is not None
    assert (w.home / "backups").is_dir() and w.anc.exists()
    assert _picks_of(w, d1) == []


def test_a_run_with_nothing_to_write_never_waits_for_the_ledger_lock(desk, tmp_path, monkeypatch):
    import fcntl
    import os
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[231], decided=D[230])
    assert w.run(at(next_day(D[231]), "08:00"))["ok"]
    real = ledger.transaction
    monkeypatch.setattr(ledger, "transaction", lambda path, wait=5.0: real(path, 0.1))
    fd = os.open(w.ledger, os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        st = w.run(at(next_day(next_day(D[231])), "08:00"))
    finally:
        os.close(fd)
    assert st["ok"], st["problems"]


def test_auto_picks_of_the_last_five_days_are_completed_by_a_later_run(desk, tmp_path, monkeypatch):
    w, d1, d2 = _two_days_seen(desk, tmp_path, monkeypatch)
    real = run._Run.write_picks
    monkeypatch.setattr(run._Run, "write_picks", lambda self, day, date: True if day == d1 else real(self, day, date))
    st = w.run(at(next_day(d2), "08:00"))                        # d1's picks are lost (as by a crash)
    assert st["final"]["dates"] == [d1, d2] and _picks_of(w, d1) == []
    monkeypatch.setattr(run._Run, "write_picks", real)
    for _ in range(2):
        st = w.run(at(next_day(next_day(d2)), "08:00"))
        assert st["ok"] and st["final"]["dates"] == []
        assert _picks_of(w, d1) == [(desk["single_code"], d1, "auto", next_day(d1))]


def test_auto_picks_of_an_older_day_not_seen_are_never_completed(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[231], decided=D[230])
    w.run(at(next_day(D[231]), "08:00"))
    st = w.run(at(next_day(next_day(D[231])), "08:00"))
    assert st["ok"] and _picks_of(w, D[230]) == []


def test_a_crash_before_the_newest_days_picks_leaves_the_next_days_plan_the_same(desk, tmp_path, monkeypatch):
    D = desk["D"]
    p_day, d = D[230], D[231]

    def two_runs(name, crash):
        """R1 makes p_day final (its provisional list never seen), crashing before `auto_picks` when `crash`;
        R2, a day later, makes d final. The stored plan of d and the picks of p_day."""
        w = World(desk, tmp_path / name, monkeypatch, px=p_day, decided=p_day)
        with monkeypatch.context() as m:
            if crash:
                def power_cut(self):
                    raise RuntimeError("power cut")
                m.setattr(run._Run, "auto_picks", power_cut)
                with pytest.raises(RuntimeError):
                    w.run(at(next_day(p_day), "07:00"))
            else:
                assert w.run(at(next_day(p_day), "07:00"))["final"]["dates"] == [p_day]
        assert w.day_lines()[-1]["detail"]["provisional_seen"] is False
        for k, v in cut_world(desk, tmp_path / name / "data2", d).items():
            monkeypatch.setattr(config, k, v)
        st = w.run(at(next_day(d), "07:00"))
        assert st["ok"] and st["final"]["dates"] == [d], st["problems"]
        return (w.day_dir(d) / "plan.json").read_bytes(), _picks_of(w, p_day)

    crashed, plain = two_runs("crashed", True), two_runs("plain", False)
    assert crashed[1] == plain[1] == [(desk["single_code"], p_day, "auto", next_day(p_day))]
    assert crashed[0] == plain[0]
    assert [x["code"] for x in json.loads(crashed[0])["pending"]] == [desk["single_code"]]


# ---- dated backups of the ledger and the log

def _backup_world(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    return D, w, w.run(at(next_day(D[230]), "07:00"))


def _folders(w):
    return sorted(p.name for p in (w.home / "backups").iterdir())


def test_first_run_backs_up_the_ledger_and_the_log(desk, tmp_path, monkeypatch):
    D, w, st = _backup_world(desk, tmp_path, monkeypatch)
    today = next_day(D[230])
    assert st["ok"] and st["backup"] == {"date": today, "files": ["ledger.jsonl", "notify.jsonl"]}
    assert run.BACKUP_KEEP == 30
    assert (w.home / "backups" / today / "ledger.jsonl").read_bytes() == w.ledger.read_bytes()
    assert (w.home / "backups" / today / "notify.jsonl").read_bytes() == w.log.read_bytes()
    assert sorted(p.name for p in (w.home / "backups" / today).iterdir()) == ["ledger.jsonl", "notify.jsonl"]
    assert json.loads((w.home / "status.json").read_text(encoding="utf-8"))["backup"] == st["backup"]


def test_unchanged_files_are_not_copied_again(desk, tmp_path, monkeypatch):
    D, w, st = _backup_world(desk, tmp_path, monkeypatch)
    again = w.run(at(next_day(next_day(D[230])), "20:00"))
    assert again["ok"] and again["backup"] is None
    assert _folders(w) == [next_day(D[230])]


def test_the_same_day_overwrites_that_days_copy(desk, tmp_path, monkeypatch):
    D, w, st = _backup_world(desk, tmp_path, monkeypatch)
    today = next_day(D[230])
    ledger.append(w.ledger, ev("cash", D[230], amount=5.0, note="more"), f"{today}T08:00+08:00")
    again = w.run(at(today, "09:00"))
    assert again["backup"] == {"date": today, "files": ["ledger.jsonl"]}
    assert _folders(w) == [today]
    assert (w.home / "backups" / today / "ledger.jsonl").read_bytes() == w.ledger.read_bytes()


def test_only_the_changed_file_is_copied(desk, tmp_path, monkeypatch):
    D, w, st = _backup_world(desk, tmp_path, monkeypatch)
    day2 = next_day(next_day(D[230]))
    ledger.append(w.ledger, ev("cash", D[230], amount=5.0, note="more"), f"{day2}T08:00+08:00")
    again = w.run(at(day2, "20:00"))
    assert again["ok"] and again["backup"] == {"date": day2, "files": ["ledger.jsonl"]}
    assert sorted(p.name for p in (w.home / "backups" / day2).iterdir()) == ["ledger.jsonl"]
    assert (w.home / "backups" / day2 / "ledger.jsonl").read_bytes() == w.ledger.read_bytes()
    # the newest copy of each name is what a later run compares with
    third = w.run(at(next_day(day2), "20:00"))
    assert third["backup"] is None and _folders(w) == [next_day(D[230]), day2]


def test_only_thirty_backups_are_kept(desk, tmp_path, monkeypatch):
    D, w, st = _backup_world(desk, tmp_path, monkeypatch)
    old = [(datetime.date(2000, 1, 1) + datetime.timedelta(days=i)).isoformat() for i in range(31)]
    for d in old:
        (w.home / "backups" / d).mkdir(parents=True, exist_ok=True)
        (w.home / "backups" / d / "ledger.jsonl").write_bytes(b"old\n")
    again = w.run(at(next_day(next_day(D[230])), "20:00"))      # nothing to copy: it still prunes
    assert again["ok"] and again["backup"] is None
    assert _folders(w) == old[2:] + [next_day(D[230])]
    assert len(_folders(w)) == 30


def test_non_date_entries_and_links_in_backups_are_left_alone(desk, tmp_path, monkeypatch):
    D, w, st = _backup_world(desk, tmp_path, monkeypatch)
    b = w.home / "backups"
    b.mkdir(exist_ok=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("x", encoding="utf-8")
    (b / "notes").mkdir()
    (b / "notes" / "a.txt").write_text("a", encoding="utf-8")
    (b / "2000-13-45").mkdir()
    (b / "readme.txt").write_text("r", encoding="utf-8")
    (b / "1999-01-01").symlink_to(outside, target_is_directory=True)     # oldest of all, but a link
    for i in range(31):
        (b / (datetime.date(2000, 1, 1) + datetime.timedelta(days=i)).isoformat()).mkdir()
    w.run(at(next_day(next_day(D[230])), "20:00"))
    assert (outside / "keep.txt").read_text(encoding="utf-8") == "x"
    assert (b / "1999-01-01").is_symlink()
    assert (b / "notes" / "a.txt").exists() and (b / "2000-13-45").is_dir() and (b / "readme.txt").exists()
    dated = sorted(p.name for p in b.iterdir() if p.is_dir() and not p.is_symlink() and run.inputs_mod.is_date(p.name))
    assert len(dated) == 30 and "2000-01-01" not in dated


def test_no_backup_and_no_pruning_when_the_anchor_check_fails(desk, tmp_path, monkeypatch):
    D, w, st = _backup_world(desk, tmp_path, monkeypatch)
    old = [(datetime.date(2000, 1, 1) + datetime.timedelta(days=i)).isoformat() for i in range(31)]
    for d in old:
        (w.home / "backups" / d).mkdir(parents=True, exist_ok=True)
    before = _folders(w)
    w.log.write_bytes(b"".join(w.log.read_bytes().splitlines(keepends=True)[:-1]))
    ledger.append(w.ledger, ev("cash", D[230], amount=5.0, note="more"), f"{next_day(D[230])}T21:00+08:00")
    again = w.run(at(next_day(next_day(D[230])), "20:00"))
    assert not again["ok"] and any("fewer than" in p for p in again["problems"])
    assert again["backup"] is None and _folders(w) == before


def test_no_backup_of_a_damaged_ledger(desk, tmp_path, monkeypatch):
    D, w, st = _backup_world(desk, tmp_path, monkeypatch)
    old = [(datetime.date(2000, 1, 1) + datetime.timedelta(days=i)).isoformat() for i in range(31)]
    for d in old:
        (w.home / "backups" / d).mkdir(parents=True, exist_ok=True)
    before = _folders(w)
    w.ledger.write_bytes(b"not json\n")
    again = w.run(at(next_day(next_day(D[230])), "20:00"))
    assert again["ledger"] == "damaged" and again["backup"] is None and _folders(w) == before
    assert (w.home / "backups" / next_day(D[230]) / "ledger.jsonl").read_bytes() != b"not json\n"


def test_an_empty_ledger_has_nothing_to_back_up(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230], events=[])
    st = w.run(at(next_day(D[230]), "07:00"))
    assert st["ok"] and st["backup"] is None and not (w.home / "backups").exists()


def test_a_failed_prune_is_a_problem_and_the_run_goes_on(desk, tmp_path, monkeypatch):
    D, w, st = _backup_world(desk, tmp_path, monkeypatch)
    old = [(datetime.date(2000, 1, 1) + datetime.timedelta(days=i)).isoformat() for i in range(31)]
    for d in old:
        (w.home / "backups" / d).mkdir(parents=True, exist_ok=True)
    calls = []

    def boom(path, *a, **k):
        calls.append(path.name)
        raise PermissionError("no")
    monkeypatch.setattr(run.shutil, "rmtree", boom)
    again = w.run(at(next_day(next_day(D[230])), "20:00"))
    assert not again["ok"] and again["current"] == {"date": D[230], "kind": "final"}
    assert again["problems"] == [f"backup pruning failed: {old[0]}: PermissionError",
                                 f"backup pruning failed: {old[1]}: PermissionError"]
    assert calls == old[:2]                                   # the second is still tried
    assert json.loads((w.home / "status.json").read_text(encoding="utf-8")) == again


def test_a_failed_copy_is_a_problem_and_the_run_goes_on(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    real = run.fsutil.write_bytes_atomic

    def flaky(path, data):
        if path.name == "ledger.jsonl":
            raise OSError("disk full")
        real(path, data)
    monkeypatch.setattr(run.fsutil, "write_bytes_atomic", flaky)
    st = w.run(at(D[230], "21:30"))                             # a provisional run
    assert not st["ok"] and st["problems"] == ["backup failed: ledger.jsonl: OSError"]
    assert st["backup"] is None                                 # no log yet in a provisional run
    assert st["provisional"] == {"date": D[230]} and (w.home / "status.json").exists()
    assert not (w.home / "backups" / D[230] / "ledger.jsonl").exists()


def test_the_run_dates_folder_is_never_pruned(desk, tmp_path, monkeypatch):
    D, w, st = _backup_world(desk, tmp_path, monkeypatch)
    today = next_day(next_day(D[230]))
    (w.home / "backups" / today).mkdir()
    (w.home / "backups" / today / "marker").write_text("m", encoding="utf-8")
    for i in range(31):
        (w.home / "backups" / (datetime.date(2100, 1, 1) + datetime.timedelta(days=i)).isoformat()).mkdir(
            parents=True, exist_ok=True)
    w.run(at(today, "20:00"))
    assert (w.home / "backups" / today / "marker").exists()


def test_a_file_named_like_a_date_stays_and_a_folder_holding_a_link_goes(desk, tmp_path, monkeypatch):
    D, w, st = _backup_world(desk, tmp_path, monkeypatch)
    b = w.home / "backups"
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("x", encoding="utf-8")
    (b / "1999-01-01").write_text("file", encoding="utf-8")
    (b / "2000-01-01").mkdir()
    (b / "2000-01-01" / "link").symlink_to(outside, target_is_directory=True)
    for i in range(1, 31):
        (b / (datetime.date(2000, 1, 1) + datetime.timedelta(days=i)).isoformat()).mkdir()
    w.run(at(next_day(next_day(D[230])), "20:00"))
    assert (b / "1999-01-01").read_text(encoding="utf-8") == "file"
    assert not (b / "2000-01-01").exists() and (outside / "keep.txt").read_text(encoding="utf-8") == "x"


# ---- the scorecard (scorecard.json)

def _scorecard(w):
    return json.loads((w.home / "scorecard.json").read_text(encoding="utf-8"))


def test_run_writes_the_scorecard_for_the_current_list(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    st = w.run(at(next_day(D[230]), "07:00"))
    sc = _scorecard(w)
    assert st["ok"] and st["scorecard"] is True and sc["format"] == 1 and sc["date"] == D[230]
    assert set(sc) == {"format", "date", "account", "record", "items", "sources", "ideas"}
    # the day's one candidate, ticked automatically and still waiting; nothing to count yet, no idea
    assert [(i["type"], i["code"], i["plan_date"], i["status"], i["by"]) for i in sc["items"]] == \
        [("buy", desk["single_code"], D[230], "open", "auto")]
    assert sc["sources"] == [] and sc["ideas"] == []
    a = sc["account"]
    assert a["dates"] == D[220:231] and a["dates"][-1] == D[230] and len(a["value"]) == len(a["dates"])
    assert len(a["benchmark"]) == len(a["dates"]) and a["flows"] == []
    assert a["value"][0] == a["benchmark"][0] == 1_000_000.0
    assert a["value"][-1] == pytest.approx(1_000_000.0 - 100 * 82.5 - 20 + 100 * (60.0 + 0.1 * 230))
    core = [50.0 + 0.05 * i for i in range(231)]
    assert a["benchmark"][-1] == pytest.approx(1_000_000.0 * core[230] / core[220])
    rec = sc["record"]
    assert (rec["lines"], rec["days"], rec["backfilled"], rec["late"], rec["missing"], rec["restarted"],
            rec["problems"]) == (len(w.lines()), 1, 0, [], [], False, [])
    assert (w.home / "scorecard.json").read_text(encoding="utf-8") == run.scorecard.dumps(sc)
    assert "scorecard.json" not in {p.name for p in (w.home / "backups").rglob("*")}


def test_the_scorecards_account_starts_at_the_first_event_that_carries_value(desk, tmp_path, monkeypatch):
    D = desk["D"]
    events = [ev("idea", D[216], id="i1", code="2401", source="朋友", reason="", wrong_if="")] + base(D)
    w = World(desk, tmp_path, monkeypatch, px=D[230], events=events)
    st = w.run(at(next_day(D[230]), "07:00"))
    a = _scorecard(w)["account"]
    assert st["scorecard"] is True and a["dates"] == D[220:231]
    assert a["value"][0] == a["benchmark"][0] == 1_000_000.0 and a["flows"] == []


def test_a_provisional_list_gets_its_scorecard_too(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[231], tw=D[230], tp=D[230])
    st = w.run(at(D[231], "21:30"))
    assert st["latest"]["date"] == D[231] and st["latest"]["kind"] == "provisional" and st["scorecard"] is True
    assert st["current"] == {"date": D[230], "kind": "final"}
    sc = _scorecard(w)
    assert sc["date"] == D[231] and sc["account"]["dates"][-1] == D[231]


def test_a_rerun_rewrites_the_same_scorecard(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    now = at(next_day(D[230]), "07:00")
    w.run(now)
    before = (w.home / "scorecard.json").read_bytes()
    (w.home / "scorecard.json").unlink()
    again = w.run(now)
    assert again["final"]["dates"] == [] and again["scorecard"] is True
    assert (w.home / "scorecard.json").read_bytes() == before


def test_no_scorecard_for_an_empty_ledger(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230], events=[])
    st = w.run(at(next_day(D[230]), "07:00"))
    assert st["ok"] and st["scorecard"] is False and not (w.home / "scorecard.json").exists()


def test_a_damaged_ledger_leaves_the_old_scorecard_alone(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230])
    w.run(at(next_day(D[230]), "07:00"))
    before = (w.home / "scorecard.json").read_bytes()
    with open(w.ledger, "ab") as f:
        f.write(b"not json\n")
    st = w.run(at(next_day(D[230]), "08:00"))
    assert st["ledger"] == "damaged" and st["scorecard"] is False
    assert (w.home / "scorecard.json").read_bytes() == before


def test_the_scorecard_record_shows_the_runs_own_record_problems(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[231], tw=D[230], tp=D[230])
    w.run(at(next_day(D[230]), "07:00"))
    w.anc.write_text(w.anc.read_text(encoding="utf-8").replace('"count": ', '"count": 1'), encoding="utf-8")
    st = w.run(at(D[231], "21:30"))
    rec = _scorecard(w)["record"]
    assert st["scorecard"] is True and rec["problems"] and set(rec["problems"]) <= set(st["problems"])
    assert rec["lines"] is None and rec["days"] is None and rec["missing"] is None


def _otc_events(D):
    """A listed holding and an OTC lot held for two sessions, then set to 0 shares: the OTC code is in the
    ledger but not in any day's state."""
    return base(D) + [buy("O1", "6488", D[226], 10, 400.0),
                      ev("set_shares", D[228], lot="O1", shares=0, note="moved away")]


def test_the_otc_panel_is_loaded_for_ledger_codes_not_listed(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230], events=_otc_events(D))
    real, keys = panel.load_panel, []

    def spy(path, asof=None, provisional=False):
        keys.append((str(path), asof, provisional))
        return real(path, asof=asof, provisional=provisional)

    monkeypatch.setattr(panel, "load_panel", spy)
    st = w.run(at(next_day(D[230]), "07:00"))
    assert st["ok"] and st["scorecard"] is True
    assert (str(w.tp), D[230], False) in keys and len(keys) == len(set(keys))


def test_locked_otc_data_values_those_codes_at_cost(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[230], events=_otc_events(D))
    monkeypatch.setattr(config, "OTC_REGISTRATION", tmp_path / "no-registration.md")
    st = w.run(at(next_day(D[230]), "07:00"))
    assert st["scorecard"] is True
    a = _scorecard(w)["account"]
    cash = 1_000_000.0 - 100 * 82.5 - 20 - 10 * 400.0 - 20
    i = a["dates"].index(D[227])
    assert a["value"][i] == pytest.approx(cash + 100 * (60.0 + 0.1 * 227) + 10 * 400.0)


def _scorecard_lines(st):
    return [p for p in st["problems"] if p.startswith("the scorecard")]


def _broken_run(desk, tmp_path, monkeypatch, px, breaker):
    """A run whose scorecard step fails through `breaker(world)`; also the same run in a second world without
    the failure, for comparison."""
    D = desk["D"]
    tw = D[230]
    plain = World(desk, tmp_path / "plain", monkeypatch, px=px, tw=tw, tp=tw)
    now = at(D[231], "21:30") if px == D[231] else at(next_day(D[230]), "07:00")
    good = plain.run(now)
    w = World(desk, tmp_path / "broken", monkeypatch, px=px, tw=tw, tp=tw)
    breaker(w)
    st = w.run(now)
    return w, st, good


def _same_but_the_scorecard(w, st, good):
    assert json.loads((w.home / "status.json").read_text(encoding="utf-8")) == st
    assert st["scorecard"] is False and len(_scorecard_lines(st)) == 1
    assert [p for p in st["problems"] if not p.startswith("the scorecard")] == good["problems"] == []
    for k in ("current", "final", "provisional", "open_items", "awaiting_choice", "next_session", "latest", "ledger"):
        assert st[k] == good[k], k
    new = st["latest"]                                   # the scorecard is the newest list's
    d = w.day_dir(new["date"]) if new["kind"] == "final" else w.day_dir(new["date"]) / "provisional"
    assert (d / "plan.json").exists()
    assert anchor.check(w.log, w.anc) == [] and anchor.last(w.anc)["count"] == len(w.lines())
    return new["date"]


def test_a_scorecard_that_cannot_be_written_is_one_problem_and_the_run_goes_on(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w, st, good = _broken_run(desk, tmp_path, monkeypatch, D[231], lambda w: (w.home / "scorecard.json").mkdir())
    day = _same_but_the_scorecard(w, st, good)
    assert day == D[231] and _scorecard_lines(st)[0].startswith(f"the scorecard for {day} cannot be made "
                                                                "(IsADirectoryError")
    assert (w.home / "scorecard.json").is_dir()


@pytest.mark.parametrize("px_at", [230, 231])
@pytest.mark.parametrize("error", [TypeError, ValueError, ZeroDivisionError])
def test_any_error_of_the_scorecard_is_one_problem_line_for_the_current_day(desk, tmp_path, monkeypatch, error,
                                                                            px_at):
    D = desk["D"]

    def boom(*a, **k):
        raise error("boom")

    w, st, good = _broken_run(desk, tmp_path, monkeypatch, D[px_at],
                              lambda w: monkeypatch.setattr(run.scorecard, "account", boom))
    day = _same_but_the_scorecard(w, st, good)
    assert day == D[px_at]
    assert _scorecard_lines(st) == [f"the scorecard for {day} cannot be made ({error.__name__}: boom)"]
    assert not (w.home / "scorecard.json").exists()


def test_a_failed_scorecard_leaves_the_old_one_as_it_was(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[231], tw=D[230], tp=D[230])
    w.run(at(next_day(D[230]), "07:00"))
    before = (w.home / "scorecard.json").read_bytes()

    def boom(*a, **k):
        raise TypeError("boom")

    monkeypatch.setattr(run.scorecard, "account", boom)
    st = w.run(at(D[231], "21:30"))
    assert st["scorecard"] is False and (w.home / "scorecard.json").read_bytes() == before


def test_a_damaged_final_list_is_one_scorecard_problem_naming_its_day(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = World(desk, tmp_path, monkeypatch, px=D[231])
    now = at(next_day(D[231]), "07:00")
    first = w.run(now)
    assert first["ok"] and first["final"]["dates"] == [D[230], D[231]]
    before = (w.home / "scorecard.json").read_bytes()
    p = w.day_dir(D[230]) / "plan.json"
    obj = json.loads(p.read_text(encoding="utf-8"))
    del obj["sells"]
    p.write_text(json.dumps(obj), encoding="utf-8")
    st = w.run(now)
    assert st["scorecard"] is False and st["problems"] == [
        f"the scorecard for {D[231]} cannot be made (ValueError: the list of {D[230]} cannot be read for the "
        "scorecard (KeyError: 'sells'))"]
    for k in ("current", "provisional", "open_items", "awaiting_choice", "next_session", "ledger"):
        assert st[k] == first[k], k
    assert (w.home / "scorecard.json").read_bytes() == before
    assert json.loads((w.home / "status.json").read_text(encoding="utf-8")) == st


# ---- the run lock waits a little: a short holder (the local server's probe) does not make a run refuse itself

def hold(path):
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return fd


def test_the_run_lock_waits_for_a_short_holder(tmp_path):
    import threading
    from twsig.daily import home as home_mod
    fd = hold(tmp_path / ".lock")
    t = threading.Timer(0.2, lambda: os.close(fd))
    t.start()
    try:
        with home_mod.run_lock(tmp_path / ".lock") as held:
            assert held is True
    finally:
        t.join()


def test_the_run_lock_refuses_after_its_wait(tmp_path):
    import time
    from twsig.daily import home as home_mod
    fd = hold(tmp_path / ".lock")
    try:
        for wait, low in ((0.3, 0.3), (0, 0.0)):
            start = time.monotonic()
            with home_mod.run_lock(tmp_path / ".lock", wait=wait) as held:
                took = time.monotonic() - start
                assert held is False
            assert low <= took < low + 0.5, (wait, took)
        start = time.monotonic()
        with home_mod.run_lock(tmp_path / ".lock") as held:          # the default: about one second
            assert held is False
        assert 1.0 <= time.monotonic() - start < 1.5
    finally:
        os.close(fd)


# ---- an automatic pick is written only while view.can_pick accepts it (ruling R30)

def _four_held_and_an_idea_pick(D, day):
    """Four stocks held when `day` closes (one place free for the day's one new candidate, ticked automatically)
    and, recorded after the list, an idea bought for that same day: the idea takes the place."""
    return base(D) + [buy("S2", "6488", D[225], 10, 400.0), buy("S3", "6489", D[225], 100, 20.0),
                      buy("S4", "2402", D[225], 100, 10.0),
                      ev("idea", day, id="i1", code="2304", source="x", reason="r", wrong_if="w"),
                      ev("pick", day, code="2304", plan_date=day, kind="idea", amount=50000.0, by="user",
                         idea="i1")]


def test_no_automatic_pick_when_a_same_day_idea_pick_took_the_place(desk, tmp_path, monkeypatch):
    D = desk["D"]
    day = D[230]
    w = World(desk, tmp_path, monkeypatch, px=day, events=_four_held_and_an_idea_pick(D, day))
    st = w.run(at(next_day(day), "07:00"))
    assert st["ok"], st["problems"]
    plan = json.loads((w.day_dir(day) / "plan.json").read_text(encoding="utf-8"))
    assert [(c["code"], c["auto"]) for c in plan["candidates"]] == [(desk["single_code"], True)]
    assert [(p["code"], p["by"]) for p in ledger.book(ledger.read(w.ledger))["picks"]] == [("2304", "user")]
    v = _view(w, day)
    assert v["slots"]["free"] == 0
    assert not [i for i in v["items"] if i["code"] == desk["single_code"]]
    (c,) = v["candidates"]
    assert (c["picked"], c["can_pick"]) == (False, False)
    # the idea pick cancelled: the automatic candidate has its place again, and the next run writes its pick
    ledger.append(w.ledger, ev("unpick", next_day(day), code="2304", plan_date=day), f"{next_day(day)}T07:10+08:00")
    assert _view(w, day)["candidates"][0]["picked"] is True
    w.run(at(next_day(day), "07:20"))
    assert sorted((p["code"], p["by"]) for p in ledger.book(ledger.read(w.ledger))["picks"]) == \
        [(desk["single_code"], "auto")]



def test_write_picks_gives_the_one_place_left_to_the_first_automatic_candidate(tmp_path):
    """Three automatic candidates (two new, one buy-back) and, after the list, an idea pick of the same day: one
    place is left, so only the buy-back is picked (buy-backs first, then code order)."""
    from test_daily_view import IDEA, IDEA_PICK, D as day, auto_plan, opens
    from test_daily_view import BASE
    home = tmp_path / "home"
    (home / "days" / day).mkdir(parents=True)
    p = auto_plan(("1802", "entry"), ("1803", "entry"), ("2105", "rebuy"))
    (home / "days" / day / "plan.json").write_text(json.dumps(p), encoding="utf-8")
    events_for(*BASE, *opens("2330"), IDEA, IDEA_PICK, path=home / "ledger.jsonl")
    now = at("2026-11-28", "07:00")
    r = run._Run(home, tmp_path / "anchor.jsonl", now, lambda: now)
    assert r.write_picks(day, "2026-11-28") and r.problems == []
    picks = [(e["code"], e["by"]) for e in ledger.read(home / "ledger.jsonl") if e["type"] == "pick"]
    assert picks == [("2002", "user"), ("2105", "auto")]
    # without the idea pick both places go: the buy-back, then the first new candidate in code order
    home2 = tmp_path / "home2"
    (home2 / "days" / day).mkdir(parents=True)
    (home2 / "days" / day / "plan.json").write_text(json.dumps(p), encoding="utf-8")
    events_for(*BASE, *opens("2330"), IDEA, path=home2 / "ledger.jsonl")
    r2 = run._Run(home2, tmp_path / "anchor2.jsonl", now, lambda: now)
    assert r2.write_picks(day, "2026-11-28")
    assert [e["code"] for e in ledger.read(home2 / "ledger.jsonl") if e["type"] == "pick"] == ["2105", "1802"]
