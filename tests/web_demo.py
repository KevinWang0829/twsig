"""Demo scenarios for the desk's pages, built by the real engine on the synthetic desk world.

Every scenario is a home folder made the way a user makes one: first-time setup (`desk.setup`), events recorded
through `desk.add_event` and daily runs (`run.run`), each at a fixed Taipei time, on copies of the synthetic
databases of `desk_helpers.make_desk_world` cut day by day (2007 and 2008 sessions). Nothing under a home is
written by hand. `snapshot` reads a scenario back through a real `serve.make_server` over HTTP, exactly what a page
receives; the page tests use those snapshots as fixtures (`app/tests/fixtures/<scenario>.json`). An endpoint
that refuses is null in a snapshot, with its lines in the top-level `problems` map under its path.

A fixture's `/api/rules` comes from the repository's real rule files, while the plans in the same fixture were made
with the scenario's own rule file (the project's, with the synthetic world's crowd reference and decision day), so
their `rules_version` and `decided_on` differ by construction: pages never compare them, and never derive
provisional or final from `decided_on` (they use `view.kind`).

The scenarios:
    setup    empty home, listed data present: first-time setup is needed
    first    just set up: six holdings all below their lines (one outside the tested universe), cash, one other
             asset; a provisional list of six sales in code order and a 0050 purchase
    week     a week of use: a sale due today, a steady holding, 0050, a sale skipped once then done one session
             late, a self-managed holding, a buy-back waiting, two new candidates for one place, ideas bought, not
             bought and ended, a deposit, an unconfirmed dividend, a list made final late, a holding under a
             disposition notice, an idea in a crowd run-up
    behind   the OTC data lag: a known breach listed with `as_of`, a `data_behind` issue
    trouble  the listed update failed and the log is behind its anchor; the list is still there
    quiet    a list with nothing to do
    changed  the final list differs from the evening's provisional one
    acted    `first` the next morning after acting: sales done and skipped, a lot voided and entered again
             (`changed_since_plan`), an idea of a code with no prices ticked after the list (`no_price`; it takes
             the one free place: `slots.free` 0), and the scorecard of the run after it (a purchase item with no return)
    full     no free place: a candidate with no place (`no_slot`), a ticked purchase that expired, an idea that
             cannot be bought, an idea of a code with no prices (no return)
    nodata   nothing downloaded: no listed database and an empty home, before any run
    nodownload  `nodata` after a run whose update of both markets failed: problem lines, still no list day
    alert    a rebound day after a shock notice, with a stock at its limit
    shock    the day the shock notice fires, in the world of `alert`

    .venv/bin/python tests/web_demo.py --scenario week [--port 0]   serve one scenario with app/web until stopped
    .venv/bin/python tests/web_demo.py --write-fixtures             rewrite app/tests/fixtures/*.json
"""
from __future__ import annotations

import argparse
import atexit
import contextlib
import json
import secrets
import shutil
import signal
import sqlite3
import sys
import tempfile
import threading
from pathlib import Path

from desk_helpers import buy, closes_1101, closes_1102, closes_down, cut_world, ev, make_desk_world, sell, write_rules
from helpers import bars
from test_daily_run import at, next_day, ok
from test_daily_state import add_px
from test_serve import TOKEN, login

from twsig import config, ledger, serve
from twsig.daily import desk
from twsig.daily import home as home_mod
from twsig.daily import run

SCENARIOS = ("setup", "first", "week", "behind", "trouble", "quiet", "changed", "acted", "full", "nodata",
             "nodownload", "alert", "shock")
WEB_DIR = config.ROOT / "app" / "web"
FIXTURES = config.ROOT / "app" / "tests" / "fixtures"
GETS = ("/api/setup", "/api/status", "/api/view", "/api/day", "/api/book", "/api/events", "/api/actions",
        "/api/scorecard", "/api/rules", "/api/anchor", "/api/run", "/api/market")
SHIFTED = ("1104", "環泥")           # a listed stock on 1101's path 55 sessions later: it breaks its line on D[260]
SHIFT = 55
THIN = ("2403", "友尚")               # a listed stock below its line every session, traded too thinly for the universe
THIN_VALUE = 1e7                     # a day's traded value, below config.UNIV_VAL20
LAGGING = ("6490", "櫃落")           # an OTC stock on 1101's path (it breaks its line on D[205])
LIMIT_UP = ("2408", "南亞科")         # a listed stock closing at its +7% limit on the rebound day of `alert`
RUNUP = ("1109", "信大")             # a listed stock on 1102's path: up 50% in 60 sessions by D[242] (a crowd run-up)
NO_DATA = "2330"                     # a code no database of the synthetic world has
REBOUND_AT = 258
_WORLD = {}
_PATCHED = ("TWSE_DB", "TPEX_DB", "OTC_REGISTRATION", "RULES_DIR")


def _world() -> dict:
    """The synthetic desk world, made once per process in a temporary folder removed at exit."""
    if not _WORLD:
        d = Path(tempfile.mkdtemp(prefix="twsig-demo-world-"))
        atexit.register(shutil.rmtree, d, True)
        _WORLD.update(make_desk_world(d / "world"))
    return _WORLD


@contextlib.contextmanager
def using(root: Path, rules: bool = True):
    """Point `config` at the scenario's databases under `root` (and, with `rules`, its rule file); restored after."""
    root = Path(root)
    old = {k: getattr(config, k) for k in _PATCHED}
    config.TWSE_DB, config.TPEX_DB = root / "data" / "tw.db", root / "data" / "tpex.db"
    config.OTC_REGISTRATION = root / "data" / "上櫃檢驗登記.md"
    if rules:
        config.RULES_DIR = root / "rules"
    try:
        yield
    finally:
        for k, v in old.items():
            setattr(config, k, v)


class _Scene:
    """One scenario's folder: `world/` (its full databases), `data/` (those cut at a day), `rules/`, `home/`,
    `keep/anchor.jsonl`. Made and driven inside `using(root, rules=False)`, which it then points at its rule file."""

    def __init__(self, root: Path, decided_at: int, otc_through_at: "int | None" = None):
        w = _world()
        self.root, self.D = Path(root), w["D"]
        self.home, self.anchor = self.root / "home", self.root / "keep" / "anchor.jsonl"
        self.otc_through_at = otc_through_at
        (self.root / "world").mkdir(parents=True)
        (self.root / "data").mkdir()
        shutil.copy(w["tw"], self.root / "world" / "tw.db")
        shutil.copy(w["tp"], self.root / "world" / "tpex.db")
        shutil.copy(w["reg"], self.root / "data" / "上櫃檢驗登記.md")
        write_rules(self.root / "rules", self.D[decided_at])      # from the project's rule file, so before:
        config.RULES_DIR = self.root / "rules"                     # `using` restores it
        self.desk = {**w, "tw": self.root / "world" / "tw.db", "tp": self.root / "world" / "tpex.db",
                     "reg": self.root / "data" / "上櫃檢驗登記.md"}

    def data(self, k: int, tw_at: "int | None" = None) -> None:
        """The databases with rows up to session `k`, complete through `tw_at` (default `k`) for the listed one and
        through `otc_through_at` (default the same) for the OTC one."""
        tw = self.D[tw_at if tw_at is not None else k]
        tp = self.D[min(k, self.otc_through_at)] if self.otc_through_at is not None else tw
        cut_world(self.desk, self.root / "data", self.D[k], tw, tp)

    def setup(self, payload: dict, now) -> list:
        return desk.setup(self.home, payload, now, desk.list_day())

    def add(self, event: dict, now) -> dict:
        return desk.add_event(self.home, event, now)

    def run(self, now, updater=ok, expect_ok=True, do_update=True) -> dict:
        st = run.run(self.home, self.anchor, now, do_update=do_update, updater=updater)
        if expect_ok and not st["ok"]:
            raise AssertionError(f"the run of {now} has problems: {st['problems']}")
        return st

    def evening(self, k: int, **kw) -> dict:
        self.data(k)
        return self.run(at(self.D[k], "21:30"), **kw)

    def morning(self, k: int, **kw) -> dict:
        """The run before the open after session `k` (its list becomes final)."""
        return self.run(at(next_day(self.D[k]), "07:30"), **kw)

    def view(self, now) -> dict:
        return desk.view(self.home, now)

    def item(self, now, item_id: str) -> dict:
        """The open item `item_id` of the current list at `now` (what the page shows the user to fill)."""
        return next(i for i in self.view(now)["items"] if i["id"] == item_id)

    def slots_amount(self) -> float:
        return desk.current_plan(self.home)[0]["slots"]["amount"]


def _add_action(db_path, code, day):
    """A cash dividend of `code` going ex on `day`: one `exr` row of the `actions` table (the kind the exchanges
    write for an ex-dividend day), 1.0 off the close before."""
    con = sqlite3.connect(db_path)
    try:
        (before,) = con.execute("SELECT close FROM px WHERE code=? AND date<? ORDER BY date DESC LIMIT 1",
                                (code, day)).fetchone()
        con.execute("INSERT INTO actions VALUES(?,?,?,?,?)", (day, code, "exr", before, before - 1.0))
        con.commit()
    finally:
        con.close()


def _rebound_index(db_path, at: int) -> None:
    """The total-return index 8% below its level of session `at - 6` for the five sessions before `at`, then 2.5%
    above that from `at` on (rows of the `idx` table)."""
    con = sqlite3.connect(db_path)
    try:
        rows = con.execute("SELECT date, close FROM idx WHERE name=? ORDER BY date", (config.TR_INDEX,)).fetchall()
        base = rows[at - 6][1]
        for i, (d, _) in enumerate(rows[at - 5:], at - 5):
            con.execute("UPDATE idx SET close=? WHERE name=? AND date=?",
                        (base * 0.92 * (1.025 if i >= at else 1.0), config.TR_INDEX, d))
        con.commit()
    finally:
        con.close()


def _add_notice(db_path, code, day, kind, start, end, detail) -> None:
    """One exchange notice of `code` announced on `day` (a row of the `notice` table)."""
    con = sqlite3.connect(db_path)
    try:
        con.execute("INSERT INTO notice VALUES(?,?,?,?,?,?)", (day, code, kind, start, end, detail))
        con.commit()
    finally:
        con.close()


def _add_thin(s: "_Scene") -> None:
    add_px(s.desk["tw"], bars(THIN[0], s.D, closes_down(), val=THIN_VALUE), info=[(THIN[0], THIN[1], "twse", "", None)])


# ---- the scenarios: each returns its scene and its fixed "now"

def _week(root: Path):
    """A week at the desk, D[254] to D[260]; "now" is the morning after the list of D[260] became final.

    Taken over on D[254] with 0050, 1103 (steady), 1104 (breaks its line on D[260]), 2401 (below its line: skipped
    once, then sold one session late) and 1102 (sold on the user's own on D[258]: a buy-back candidate of D[259],
    ticked automatically, still waiting). An idea of the thin 2403 is ticked, bought and then managed by the user;
    an idea of 1109 (a crowd run-up on 1102's path) is not bought; an idea of 2304 is ended on D[257]; 50 000 is
    deposited on D[257]; 1103 goes ex-dividend on D[257] (not yet confirmed) and is under a disposition notice
    from D[259]. The morning run after D[256] is missed: that list is made final by
    the evening run of D[257], late. The list of D[260] has two new candidates for one slot."""
    s = _Scene(root, 254)
    D = s.D
    add_px(s.desk["tw"], bars(SHIFTED[0], D, [100.0] * SHIFT + closes_1101()[:len(D) - SHIFT]), info=[
        (SHIFTED[0], SHIFTED[1], "twse", "", None)])
    _add_thin(s)
    _add_action(s.desk["tw"], "1103", D[257])
    add_px(s.desk["tw"], bars(RUNUP[0], D, closes_1102()), info=[(RUNUP[0], RUNUP[1], "twse", "", None)])
    _add_notice(s.desk["tw"], "1103", D[258], "disposition", D[259], D[268], "第一次處置")
    s.data(254)
    k0 = D[254]
    s.setup({"cash": 1_000_000, "holdings": [
        {"code": "0050", "shares": 3000, "cost": 55.0},
        {"code": "1103", "shares": 100, "cost": 70.0, "buy_date": D[190]},
        {"code": SHIFTED[0], "shares": 100, "cost": 105.0, "buy_date": D[190]},
        {"code": "2401", "shares": 200, "cost": 48.0, "buy_date": D[200]},
        {"code": "1102", "shares": 100, "cost": 90.0, "buy_date": D[100]}]}, at(k0, "20:00"))
    s.evening(254)
    s.morning(254)
    d = D[255]
    s.add(ev("skip", d, code="2401", plan_date=k0), at(d, "08:30"))
    s.add(ev("idea", d, id="i1", code=THIN[0], source="朋友", reason="營收連續成長", wrong_if="跌破季線"), at(d, "08:40"))
    s.add(ev("idea", d, id="i2", code=RUNUP[0], source="新聞", reason="新產能開出", wrong_if="毛利率下滑"),
          at(d, "08:45"))
    s.add(ev("idea", d, id="i3", code="2304", source="電視", reason="接單轉強", wrong_if="訂單消失"), at(d, "08:50"))
    s.evening(255)
    s.morning(255)
    d, p = D[256], D[255]
    s.add(ev("pick", d, code=THIN[0], plan_date=p, kind="idea", amount=s.slots_amount(), by="user", idea="i1"),
          at(d, "08:20"))
    b = s.item(at(d, "08:21"), "buy:" + THIN[0])
    s.add(sell("2401", d, 200, 46.2, tax=27, plan_date=p), at(d, "09:05"))
    s.add(buy("I1", THIN[0], d, b["shares"], b["price"], kind="idea", plan_date=p, idea="i1"), at(d, "09:10"))
    s.evening(256)                           # no morning run after it: the next run makes it final, late
    d = D[257]
    s.add(ev("manage", d, code=THIN[0], mode="self"), at(d, "08:30"))
    s.add(ev("idea_end", d, id="i3"), at(d, "08:35"))
    s.add(ev("cash", d, amount=50_000.0, note="deposit"), at(d, "12:00"))
    s.evening(257)
    s.morning(257)
    d = D[258]
    s.add(sell("1102", d, 100, 136.0, tax=40), at(d, "09:20"))
    s.evening(258)
    s.morning(258)
    s.evening(259)
    s.morning(259)
    s.evening(260)
    s.morning(260)
    return s, at(next_day(D[260]), "08:00")


def _setup(root: Path):
    """An empty home on the evening of D[254]: nothing recorded, no run yet."""
    s = _Scene(root, 254)
    s.data(254)
    return s, at(s.D[254], "20:00")


def _first(root: Path):
    """First-time setup on the evening of D[355] for six holdings that are all below their lines (one of them the
    thin 2403, outside the tested universe), cash and one other asset, then that evening's run (a provisional
    list)."""
    s = _Scene(root, 355)
    D, k = s.D, s.D[355]
    _add_thin(s)
    s.data(355)
    s.setup({"cash": 2_000_000, "holdings": [
        {"code": "2301", "shares": 1000, "cost": 47.0, "buy_date": D[262]},
        {"code": "2302", "shares": 500, "cost": 49.5, "buy_date": D[262]},
        {"code": "2303", "shares": 2000, "cost": 46.0, "buy_date": D[301]},
        {"code": "2304", "shares": 300, "cost": 50.0},
        {"code": "2401", "shares": 800, "cost": 52.0, "buy_date": D[120]},
        {"code": THIN[0], "shares": 400, "cost": 51.0, "buy_date": D[200]}],
        "others": [{"key": s.desk["extra_key"], "name": "元大美債20年", "shares": 2000, "value": None}]},
        at(k, "20:10"))
    s.evening(355)
    return s, at(k, "21:40")


def _acted(root: Path):
    """`first`, then the open of D[356] after its list became final: 2301 and 2304 sold for the list, 2302's sale
    skipped, 2303's lot voided and entered again, an idea of 2330 (a code no database has) registered after the
    list and ticked, then a run without an update (its scorecard holds that pick, with no return)."""
    s, _ = _first(root)
    D, k = s.D, s.D[355]
    s.morning(355)
    d = D[356]
    s.add(sell("2301", d, 1000, 46.0, tax=138, plan_date=k), at(d, "09:05"))
    s.add(sell("2304", d, 300, 47.0, tax=42, plan_date=k), at(d, "09:06"))
    s.add(ev("skip", d, code="2302", plan_date=k), at(d, "09:10"))
    lot = next(e for e in desk.book(s.home)["lots"] if e["code"] == "2303")
    seq = next(e["seq"] for e in ledger.read(s.home / "ledger.jsonl") if e.get("lot") == lot["lot"])
    s.add(ev("void", d, target=seq), at(d, "09:20"))
    s.add(ev("open", k, lot="open-3b", code="2303", shares=2000, cost=46.5, buy_date=D[301]), at(d, "09:21"))
    s.add(ev("idea", d, id="i1", code=NO_DATA, source="同事", reason="龍頭", wrong_if="跌破年線"), at(d, "09:30"))
    s.add(ev("pick", d, code=NO_DATA, plan_date=k, kind="idea", amount=s.slots_amount(), by="user", idea="i1"),
          at(d, "09:31"))
    s.run(at(d, "09:32"), do_update=False)        # what the page asks for after an idea (docs/本機介面.md 八 11)
    return s, at(d, "09:40")


def _behind(root: Path):
    """The OTC data stop at D[210] while the listed data reach D[214]; an OTC holding broke its line on D[205]."""
    s = _Scene(root, 212, otc_through_at=210)
    D, k = s.D, s.D[214]
    add_px(s.desk["tp"], bars(LAGGING[0], D, closes_1101()), info=[(LAGGING[0], LAGGING[1], "tpex", "", None)])
    s.data(214)
    s.setup({"cash": 300_000, "holdings": [
        {"code": "0050", "shares": 1000, "cost": 55.0},
        {"code": "1103", "shares": 200, "cost": 70.0, "buy_date": D[150]},
        {"code": LAGGING[0], "shares": 100, "cost": 112.0, "buy_date": D[40]}]}, at(k, "20:00"))
    s.evening(214)
    return s, at(k, "21:40")


def _trouble(root: Path):
    """Two final days, then the log is put back to the app's own first backup of it (as a restore from an older
    copy would), and the next evening's update of the listed market fails."""
    s = _Scene(root, 240)
    D = s.D
    s.data(240)
    s.setup({"cash": 300_000, "holdings": [
        {"code": "0050", "shares": 1000, "cost": 55.0},
        {"code": "1103", "shares": 200, "cost": 70.0, "buy_date": D[150]}]}, at(D[240], "20:00"))
    for k in (240, 241):
        s.evening(k)
        s.morning(k)
    backups = s.home / "backups"
    first = next(d for d in sorted(backups.iterdir()) if (d / "notify.jsonl").is_file())
    shutil.copy(first / "notify.jsonl", s.home / "log" / "notify.jsonl")
    st = s.evening(242, updater=lambda: {"twse": "failed", "tpex": "ok"}, expect_ok=False)
    if "update of twse failed" not in st["problems"]:
        raise AssertionError(st["problems"])
    return s, at(s.D[242], "21:40")


def _quiet(root: Path):
    """Nothing to do: a steady holding, 0050 and less cash than one share of it on a day without candidates."""
    s = _Scene(root, 278)
    D = s.D
    s.data(278)
    s.setup({"cash": 30, "holdings": [
        {"code": "0050", "shares": 3000, "cost": 55.0},
        {"code": "1103", "shares": 200, "cost": 70.0, "buy_date": D[150]}]}, at(D[278], "20:00"))
    for k in (278, 279):
        s.evening(k)
        s.morning(k)
    return s, at(next_day(D[279]), "08:00")


def _changed(root: Path):
    """The evening list of D[230] is made before the day's data are complete; a sale of that day is recorded after
    it; the final list of the next morning differs from it."""
    s = _Scene(root, 229)
    D = s.D
    s.data(229)
    s.setup({"cash": 300_000, "holdings": [
        {"code": "0050", "shares": 1000, "cost": 55.0},
        {"code": "1103", "shares": 200, "cost": 70.0, "buy_date": D[150]}]}, at(D[229], "20:00"))
    s.evening(229)
    s.morning(229)
    k = D[230]
    s.data(230, tw_at=229)
    s.run(at(k, "21:30"))
    s.add(sell("1103", k, 200, 83.0, tax=49), at(k, "22:00"))
    s.data(230)
    st = s.morning(230)
    if st["changed_from_provisional"] is not True:
        raise AssertionError(st)
    return s, at(next_day(k), "07:45")


def _full(root: Path):
    """No free place: five stocks held from D[253]; 1102 is sold on D[254], its buy-back is ticked automatically for
    the list of D[255] and never bought (expired after five sessions); 2305 is bought on the user's own on D[256].
    The list of D[260] has two new candidates and no place for them (`no_slot`). Ideas: 2303 (no place to buy it
    in) and 2330, a code no database has (no return)."""
    s = _Scene(root, 253)
    D = s.D
    s.data(253)
    s.setup({"cash": 2_000_000, "holdings": [
        {"code": "0050", "shares": 2000, "cost": 55.0},
        {"code": "1101", "shares": 100, "cost": 120.0, "buy_date": D[150]},
        {"code": "1102", "shares": 100, "cost": 90.0, "buy_date": D[100]},
        {"code": "1103", "shares": 100, "cost": 70.0, "buy_date": D[190]},
        {"code": "2401", "shares": 200, "cost": 48.0, "buy_date": D[200]},
        {"code": "6488", "shares": 20, "cost": 300.0, "buy_date": D[190]}]}, at(D[253], "20:00"))
    s.evening(253)
    s.morning(253)
    d = D[254]
    s.add(sell("1102", d, 100, 134.0, tax=40), at(d, "09:15"))
    s.add(ev("idea", d, id="i1", code="2303", source="新聞", reason="新產能開出", wrong_if="毛利率下滑"), at(d, "12:00"))
    s.add(ev("idea", d, id="i2", code=NO_DATA, source="朋友", reason="龍頭", wrong_if="跌破年線"), at(d, "12:05"))
    for k in range(254, 261):
        if k == 256:
            b = D[256]
            s.add(buy("M1", "2305", b, 1000, 49.5), at(b, "09:30"))
        s.evening(k)
        s.morning(k)
    return s, at(next_day(D[260]), "08:00")


def _nodata(root: Path):
    """Nothing downloaded yet: no listed database, an empty home."""
    s = _Scene(root, 254)
    return s, at(s.D[254], "20:00")


def _market_day(root: Path, list_at: int):
    """The rebound world: the index falls 8% five sessions before D[REBOUND_AT] (the shock notice fires on
    D[REBOUND_AT - 5]) and rises 2.5% on D[REBOUND_AT] (a rebound day), when 2408 closes at its limit. Set up the
    session before `list_at` with 0050 and 1103; the list of D[list_at] is final."""
    s = _Scene(root, list_at - 1)
    D, R = s.D, REBOUND_AT
    _rebound_index(s.desk["tw"], R)
    add_px(s.desk["tw"], bars(LIMIT_UP[0], D, [50.0] * R + [53.5] * (len(D) - R)),
           info=[(LIMIT_UP[0], LIMIT_UP[1], "twse", "", None)])
    s.data(list_at - 1)
    s.setup({"cash": 300_000, "holdings": [
        {"code": "0050", "shares": 1000, "cost": 55.0},
        {"code": "1103", "shares": 200, "cost": 70.0, "buy_date": D[150]}]}, at(D[list_at - 1], "20:00"))
    for k in (list_at - 1, list_at):
        s.evening(k)
        s.morning(k)
    return s, at(next_day(D[list_at]), "08:00")


def _alert(root: Path):
    """The list of the rebound day D[258], with 2408 at its limit."""
    return _market_day(root, REBOUND_AT)


def _shock(root: Path):
    """The list of the day the shock notice fires, D[253], in the same world as `alert`."""
    return _market_day(root, REBOUND_AT - 5)


def _nodownload(root: Path):
    """`nodata`, then a daily run whose update of both markets fails: problem lines, still no list day."""
    s, now = _nodata(root)
    s.run(now, updater=lambda: {"twse": "failed", "tpex": "failed"}, expect_ok=False)
    return s, at(s.D[254], "20:05")


BUILDERS = {"setup": _setup, "first": _first, "week": _week, "behind": _behind, "trouble": _trouble,
            "quiet": _quiet, "changed": _changed, "acted": _acted, "full": _full, "nodata": _nodata,
            "nodownload": _nodownload, "alert": _alert, "shock": _shock}


def build(scenario: str, root: Path):
    """Build `scenario` under `root` (a folder that does not exist yet): (home folder, anchor file, its "now")."""
    root = Path(root)
    root.mkdir(parents=True)
    with using(root, rules=False):
        s, now = BUILDERS[scenario](root)
    return s.home, s.anchor, now


# ---- reading a scenario back as a page does

def _no_run(update):
    raise AssertionError("a snapshot starts no run")


def _series_codes(home: Path) -> list:
    """The codes of the current list's chart series file (none without a list)."""
    cur = home_mod.current(home)
    if cur is None:
        return []
    return sorted(json.loads((cur["dir"] / "series.json").read_text(encoding="utf-8"))["series"])


@contextlib.contextmanager
def _serving(server):
    t = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        t.join(5)


def snapshot(scenario: str, root: Path) -> dict:
    """Build `scenario` under `root` and read every GET endpoint of a real server on it, at the scenario's "now",
    over HTTP with the cookie; `series` is `GET /api/series?code=` for each code of the current list's series
    file. The rules page comes from the project's own rule and result files. An endpoint that refuses (400) is
    null in the snapshot and its `problems` lines are in `problems` under its path, the shape a page's loading
    gives; any other status than 200 or 400 is an error."""
    home, anchor, now = build(scenario, root)
    problems = {}
    with using(root, rules=False), _serving(serve.make_server(home, anchor, TOKEN, spawn=_no_run,
                                                              now=lambda: now)) as srv:
        cli = login(srv)

        def get(path):
            r = cli.request("GET", path)
            if r.status == 400:
                problems[path] = r.json["problems"]
                return None
            if r.status != 200:
                raise AssertionError(f"GET {path}: {r.status} {r.data!r}")
            return r.json
        out = {path: get(path) for path in GETS}
        out["series"] = {code: get(f"/api/series?code={code}") for code in _series_codes(home)}
    out.update(scenario=scenario, now=now.isoformat(), today=out["/api/setup"]["today"], problems=problems)
    return out


def fixture_text(snap: dict) -> str:
    return json.dumps(snap, ensure_ascii=False, sort_keys=True, indent=1) + "\n"


def write_fixtures(out_dir: Path = FIXTURES) -> list:
    """Write `<scenario>.json` for every scenario into `out_dir`; returns the paths written."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    with tempfile.TemporaryDirectory(prefix="twsig-demo-") as work:
        for name in SCENARIOS:
            path = out_dir / f"{name}.json"
            path.write_text(fixture_text(snapshot(name, Path(work) / name)), encoding="utf-8")
            written.append(path)
    return written


# ---- the demo command

class _Run:
    """A daily run of the demo's home in a background thread; `poll()` is None while it runs, then 0."""

    def __init__(self, home: Path, anchor: Path, now):
        self.thread = threading.Thread(target=run.run, args=(home, anchor, now), kwargs={"do_update": False},
                                       daemon=True)
        self.thread.start()

    def poll(self):
        return None if self.thread.is_alive() else 0


NOTICE = ("demo: scenario {name} at {now}; POST /api/run runs the real daily run on this home in this process "
          "at that time, never downloading (the update flag is ignored)")


def serve_demo(scenario: str, port: int = 0) -> int:
    """Build `scenario` in a new temporary folder and serve it with the app's pages at the scenario's "now" until
    SIGINT or SIGTERM; the folder is removed after. One stdout line {"url"}; one notice on stderr."""
    work = Path(tempfile.mkdtemp(prefix="twsig-demo-"))
    try:
        root = work / scenario
        home, anchor, now = build(scenario, root)
        token = secrets.token_urlsafe(32)
        with using(root):                    # the runs started from the page use the scenario's rule file
            server = serve.make_server(home, anchor, token, web_dir=WEB_DIR, port=port,
                                       spawn=lambda update: _Run(home, anchor, now), now=lambda: now)

            def stop(signum, frame):         # shutdown() waits for serve_forever, so not from this thread
                threading.Thread(target=server.shutdown, daemon=True).start()
            signal.signal(signal.SIGINT, stop)
            signal.signal(signal.SIGTERM, stop)
            p = server.server_address[1]
            print(NOTICE.format(name=scenario, now=now.isoformat()), file=sys.stderr, flush=True)
            print(json.dumps({"url": f"http://127.0.0.1:{p}/?key={token}"}), flush=True)
            try:
                server.serve_forever()
            finally:
                server.server_close()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Serve one demo scenario (built by the engine on the synthetic desk world) with app/web, or "
                    "rewrite the page tests' fixtures.",
        epilog="The server's clock is the scenario's fixed time. POST /api/run runs the real daily run on the "
               "demo's home in a background thread at that time and never downloads: the update flag is ignored.")
    ap.add_argument("--scenario", choices=SCENARIOS, help="the scenario to serve")
    ap.add_argument("--port", type=int, default=0, help="the port on 127.0.0.1 (default 0: the system picks)")
    ap.add_argument("--write-fixtures", action="store_true",
                    help=f"write every scenario's snapshot to {FIXTURES.relative_to(config.ROOT)}/<scenario>.json")
    args = ap.parse_args(argv)
    if args.write_fixtures:
        for path in write_fixtures():
            print(path.relative_to(config.ROOT))
        return 0
    if args.scenario is None:
        ap.error("give --scenario or --write-fixtures")
    return serve_demo(args.scenario, args.port)


if __name__ == "__main__":
    sys.exit(main())
