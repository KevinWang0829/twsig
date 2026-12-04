"""End to end on the synthetic desk world: the daily run and the open items over consecutive days, through the
real ledger, with the trades a user records (design of the desk engine, final review, recommendation 3)."""
import json

import pytest
from desk_helpers import cut_world, ev, make_desk_world
from test_daily_run import World, at, next_day, ok

from twsig import anchor, calendar, config, ledger, notifylog
from twsig.daily import view


@pytest.fixture(scope="module")
def desk(tmp_path_factory):
    return make_desk_world(tmp_path_factory.mktemp("desk"))


class Desk:
    """A home folder driven day by day: `data(k)` gives the databases with rows up to session k, `evening(k)` and
    `morning(k)` run the daily run as the shell would, `add` records an event through the ledger."""

    def __init__(self, desk, tmp_path, monkeypatch, first):
        self.desk, self.D, self.tmp, self.mp = desk, desk["D"], tmp_path, monkeypatch
        self.w = World(desk, tmp_path, monkeypatch, px=self.D[first], decided=self.D[first], events=[])
        self.finalised = []

    def data(self, k):
        for name, path in cut_world(self.desk, self.tmp / f"data-{k}", self.D[k]).items():
            self.mp.setattr(config, name, path)

    def add(self, event, when):
        return ledger.append(self.w.ledger, event, when)

    def run(self, now):
        st = self.w.run(now, updater=ok)
        assert st["ok"], st["problems"]
        self.finalised += st["final"]["dates"]
        self.check()
        return st

    def evening(self, k):
        self.data(k)
        return self.run(at(self.D[k], "21:30"))

    def morning(self, k):
        return self.run(at(next_day(self.D[k]), "07:30"))

    def check(self):
        """The log, the anchor and the stored days agree after every run."""
        w = self.w
        if not w.log.exists():
            return
        assert notifylog.verify(w.log) == []
        assert anchor.check(w.log, w.anc) == []
        days = [x["date"] for x in w.day_lines()]
        assert days == self.finalised and len(set(days)) == len(days)
        assert all((w.day_dir(d) / "plan.json").exists() for d in days)

    def view(self, today):
        """The open items of the current list, as `twsig view` builds them on `today`."""
        from twsig.daily.home import current
        cur = current(self.w.home)
        p = json.loads((cur["dir"] / "plan.json").read_text(encoding="utf-8"))
        nxt = calendar.next_open(p["date"], today, set())
        return view.build(p, ledger.book(ledger.read(self.w.ledger)), nxt), cur


def ids(v):
    return [i["id"] for i in v["items"]]


def stamp(day, hhmm):
    return f"{day}T{hhmm}+08:00"


def test_a_week_at_the_desk(desk, tmp_path, monkeypatch):
    D = desk["D"]
    w = Desk(desk, tmp_path, monkeypatch, 226)
    k0 = D[226]
    breach, steady, single = desk["breach_code"], desk["steady_code"], desk["single_code"]

    # first setup on the 接手日 (the list day), for holdings the user already has
    for e in (ev("cash", k0, amount=300_000.0, note="start"),
              ev("open", k0, lot="C1", code="0050", shares=1000, cost=55.0, buy_date=None),
              ev("open", k0, lot="L1", code=breach, shares=100, cost=110.0, buy_date=D[190]),
              ev("open", k0, lot="S1", code=steady, shares=100, cost=70.0, buy_date=D[190])):
        w.add(e, stamp(k0, "20:00"))
    st = w.evening(226)
    assert st["provisional"] == {"date": k0} and st["current"] == {"date": k0, "kind": "provisional"}
    v, _ = w.view(k0)
    assert ids(v) == [f"sell:{breach}", "core"] and v["items"][0]["shares"] == 100
    assert st["open_items"] == 2 and st["awaiting_choice"] == 0 and st["next_session"] == D[227]
    st = w.morning(226)
    assert st["final"]["dates"] == [k0] and st["current"] == {"date": k0, "kind": "final"}
    assert st["changed_from_provisional"] is False

    # the open of D[227]: a partial fill, then self-managed, sold out on the user's own and bought again
    d1 = D[227]
    w.add(ev("sell", d1, code=breach, shares=60, price=150.0, fee=20, tax=27, plan_date=k0), stamp(d1, "09:10"))
    v, _ = w.view(d1)
    assert [(i["id"], i["shares"]) for i in v["items"] if i["action"] == "sell"] == [(f"sell:{breach}", 40)]
    assert v["done"] == []
    w.add(ev("manage", d1, code=breach, mode="self"), stamp(d1, "09:20"))
    v, _ = w.view(d1)
    assert f"sell:{breach}" not in ids(v) + v["done"] + v["skipped"]
    w.add(ev("sell", d1, code=breach, shares=40, price=149.0, fee=20, tax=17, plan_date=None), stamp(d1, "10:00"))
    v, _ = w.view(d1)
    assert v["done"] == [f"sell:{breach}"]
    w.add(ev("buy", d1, lot="L2", code=breach, shares=30, price=148.0, fee=20,
             source={"kind": "manual", "plan_date": None, "idea": None}), stamp(d1, "11:00"))
    assert ledger.book(ledger.read(w.w.ledger))["managed"] == {}             # the mark ended with the holding
    w.evening(227)
    st = w.morning(227)
    assert st["final"]["dates"] == [d1]
    p1 = json.loads((w.w.day_dir(d1) / "plan.json").read_text(encoding="utf-8"))
    assert [(s["code"], s["lots"], s["breached_at_entry"]) for s in p1["sells"]] == [(breach, ["L2"], True)]

    # the open of D[228]: the user skips the sale of the plan of D[227]
    d2 = D[228]
    w.add(ev("skip", d2, code=breach, plan_date=d1), stamp(d2, "08:30"))
    v, _ = w.view(d2)
    assert v["skipped"] == [f"sell:{breach}"] and f"sell:{breach}" not in ids(v)
    w.evening(228)
    st = w.morning(228)
    v, cur = w.view(next_day(d2))
    assert cur["date"] == d2 and ids(v)[0] == f"sell:{breach}" and v["skipped"] == []     # listed again
    # the entry of L2 was wrong: voided and entered again
    seq = next(e["seq"] for e in ledger.read(w.w.ledger) if e.get("lot") == "L2")
    w.add(ev("void", D[229], target=seq), stamp(D[229], "08:40"))
    w.add(ev("buy", d1, lot="L2b", code=breach, shares=30, price=148.5, fee=20,
             source={"kind": "manual", "plan_date": None, "idea": None}), stamp(D[229], "08:41"))
    v, _ = w.view(D[229])
    s = [i for i in v["items"] if i["id"] == f"sell:{breach}"][0]
    assert s["shares"] == 30 and {"code": breach, "status": "changed_since_plan"} in v["issues"]
    assert f"sell:{breach}" not in v["done"]
    w.add(ev("sell", D[229], code=breach, shares=30, price=151.0, fee=20, tax=13, plan_date=d2), stamp(D[229], "09:05"))
    v, _ = w.view(D[229])
    # the plan's lot L2 was voided and entered again as L2b, which is now sold out after the plan day: done
    assert v["done"] == [f"sell:{breach}"] and f"sell:{breach}" not in ids(v) and v["issues"] == []

    # D[229] and D[230]: the candidate of D[230] is ticked automatically
    w.evening(229)
    w.morning(229)
    d4 = D[230]
    st = w.evening(230)
    v, cur = w.view(d4)
    # in the evening what is to be done is still the morning's final list; the newest prices are D[230]'s
    assert cur == {"date": D[229], "kind": "final", "dir": w.w.day_dir(D[229])}
    assert st["latest"]["date"] == d4 and f"buy:{single}" not in ids(v)
    prov = json.loads((w.w.day_dir(d4) / "provisional" / "plan.json").read_text(encoding="utf-8"))
    assert [c["code"] for c in prov["candidates"] if c["auto"]] == [single]
    st = w.morning(230)
    picks = [e for e in ledger.read(w.w.ledger) if e["type"] == "pick"]
    assert [(p["code"], p["plan_date"], p["by"]) for p in picks] == [(single, d4, "auto")]
    v, _ = w.view(next_day(d4))
    buy = [i for i in v["items"] if i["id"] == f"buy:{single}"][0]
    assert buy["amount"] + buy["cost"] <= v["slots"]["amount"]

    # the purchase at the open of D[231] is recorded only after that day's list is final
    d5 = D[231]
    w.evening(231)
    w.morning(231)
    p5 = json.loads((w.w.day_dir(d5) / "plan.json").read_text(encoding="utf-8"))
    assert [(x["code"], x["signal_date"]) for x in p5["pending"]] == [(single, d4)]
    v, _ = w.view(next_day(d5))
    assert f"buy:{single}" in ids(v)
    w.add(ev("buy", d5, lot="N1", code=single, shares=buy["shares"], price=buy["price"], fee=20,
             source={"kind": "entry", "plan_date": d4, "idea": None}), stamp(next_day(d5), "09:00"))
    v, _ = w.view(next_day(d5))
    assert v["done"] == [f"buy:{single}"] and f"buy:{single}" not in ids(v)
    assert ledger.book(ledger.read(w.w.ledger))["picks"] == []
    w.evening(232)
    st = w.morning(232)
    p6 = json.loads((w.w.day_dir(D[232]) / "plan.json").read_text(encoding="utf-8"))
    assert p6["pending"] == [] and single in p6["held"]
    assert w.finalised == D[226:233]
    status = json.loads((w.w.home / "status.json").read_text(encoding="utf-8"))
    assert status == st and status["current"] == {"date": D[232], "kind": "final"}

    # a stock the user buys on his own is listed for sale that evening; he then manages it himself
    d7, other = D[233], "2401"
    w.add(ev("buy", d7, lot="M1", code=other, shares=100, price=46.6, fee=20,
             source={"kind": "manual", "plan_date": None, "idea": None}), stamp(d7, "09:30"))
    w.evening(233)
    w.morning(233)
    p7 = json.loads((w.w.day_dir(d7) / "plan.json").read_text(encoding="utf-8"))
    assert [s["code"] for s in p7["sells"]] == [other]
    w.add(ev("manage", D[234], code=other, mode="self"), stamp(D[234], "08:30"))
    st = w.evening(234)
    assert st["scorecard"] is True
    sc = json.loads((w.w.home / "scorecard.json").read_text(encoding="utf-8"))
    sells = {(i["code"], i["listed_on"]): i for i in sc["items"] if i["type"] == "sell"}
    assert sorted(sells) == [(breach, k0), (breach, d1), (other, d7)]
    first = sells[(breach, k0)]
    assert (first["status"], first["skips"], first["sessions_late"], first["shares"]) == ("done", 0, 0, 100)
    assert [(f["shares"], f["price"]) for f in first["fills"]] == [(60, 150.0), (40, 149.0)]
    again = sells[(breach, d1)]                    # the sale skipped once and recorded one session late
    assert (again["status"], again["skips"], again["sessions_late"], again["signal_date"]) == ("done", 1, 1, d1)
    assert sells[(other, d7)]["status"] == "self" and sells[(other, d7)]["fills"] == []
    bought = [i for i in sc["items"] if i["type"] == "buy" and i["code"] == single]
    assert [(i["plan_date"], i["status"], i["by"], i["fill"]["date"]) for i in bought] == [(d4, "bought", "auto", d5)]
    assert {"source": "entry", "bought": 1, "bought_beat": bought[0]["since"]["beat"] * 1, "not_bought": 0,
            "not_bought_beat": 0} in sc["sources"]
