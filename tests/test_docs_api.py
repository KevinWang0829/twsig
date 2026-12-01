"""The documents the app's pages are built from say what the code does: every route of the local server is in
docs/本機介面.md, every key of the scorecard and of the status file the daily run really writes is in the
matching section of docs/操作清單格式.md (and the scorecard's in docs/本機介面.md too), and every key of the rules
page data is in docs/本機介面.md."""
import json
import re

import pytest
from desk_helpers import buy, ev, sell
from test_daily_run import World, at, next_day

from test_serve import login, start, world  # noqa: F401  (fixtures: a home with a list of 2026-11-27)

from twsig import config, ledger, serve

API = config.ROOT / "docs" / "本機介面.md"
FORMAT = config.ROOT / "docs" / "操作清單格式.md"


def test_the_api_document_lists_every_route_the_server_has():
    text = API.read_text(encoding="utf-8")
    assert serve.ROUTES
    missing = [f"{m} {p}" for m, p in serve.ROUTES if f"`{m} {p}`" not in text]
    assert missing == []


def section(text: str, head: str) -> str:
    """The text of the `## ` section whose heading starts with `head`, up to the next `## ` heading."""
    parts = re.split(r"(?m)^## ", text)
    found = [p for p in parts if p.startswith(head)]
    assert len(found) == 1, head
    return found[0]


def backticked_words(text: str) -> set:
    """Every word inside a backtick span: `{date, shares, price}` names three keys. Known limit: a key whose name
    is also a word used in some other backtick span of the same section (`open`, `date`, `kind`) passes even when
    the document never describes that key itself."""
    return {w for span in re.findall(r"`([^`\n]+)`", text) for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", span)}


def keys_of(obj) -> set:
    """Every key of every object in a JSON value, at any depth."""
    if isinstance(obj, dict):
        return set(obj) | {k for v in obj.values() for k in keys_of(v)}
    if isinstance(obj, list):
        return {k for v in obj for k in keys_of(v)}
    return set()


@pytest.fixture(scope="module")
def desk(tmp_path_factory):
    from desk_helpers import make_desk_world
    return make_desk_world(tmp_path_factory.mktemp("desk"))


def test_the_format_document_lists_every_key_of_the_scorecard_and_the_status(desk, tmp_path, monkeypatch):
    D = desk["D"]
    single = desk["single_code"]
    events = [ev("cash", D[220], amount=1_000_000.0, note="start"),
              ev("open", D[220], lot="L1", code=desk["breach_code"], shares=100, cost=110.0, buy_date=D[190]),
              buy("S1", desk["steady_code"], D[225], 100, 82.5),
              ev("idea", D[221], id="i1", code="2401", source="朋友", reason="r", wrong_if="w"),
              sell(desk["breach_code"], D[228], 100, 140.0, tax=42, plan_date=D[226]),
              ev("cash", D[229], amount=5000.0, note="deposit"),
              buy("N1", single, D[231], 100, 50.0, kind="entry", plan_date=D[230])]
    w = World(desk, tmp_path, monkeypatch, px=D[231], decided=D[226], events=events)
    st = w.run(at(next_day(D[231]), "07:00"))
    assert st["ok"] and st["scorecard"] is True and st["final"]["dates"] == D[226:232], st["problems"]
    status = json.loads((w.home / "status.json").read_text(encoding="utf-8"))
    sc = json.loads((w.home / "scorecard.json").read_text(encoding="utf-8"))
    # every kind of row is really there, so every row's keys are checked
    assert {i["type"] for i in sc["items"]} == {"sell", "buy"}
    assert any(i["fill"] is not None for i in sc["items"] if i["type"] == "buy")
    assert any(i["fills"] for i in sc["items"] if i["type"] == "sell")
    assert sc["sources"] and sc["ideas"] and sc["account"]["flows"] and status["backup"] is not None

    text = FORMAT.read_text(encoding="utf-8")
    sc_words = backticked_words(section(text, "十、成績單檔"))
    st_words = backticked_words(section(text, "五、狀態檔"))
    assert sorted(keys_of(sc) - sc_words) == []
    assert sorted(keys_of(status) - st_words) == []
    api_words = backticked_words(section(API.read_text(encoding="utf-8"), "五、成績單檔"))
    assert sorted(keys_of(sc) - api_words) == []
    # `kind` and `code` are words of other spans too: the flows row must name all four of its keys in one span
    flows = keys_of(sc["account"]["flows"])
    assert flows == {"date", "amount", "kind", "code"}
    for doc in (section(text, "十、成績單檔"), section(API.read_text(encoding="utf-8"), "五、成績單檔")):
        spans = [set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", s)) for s in re.findall(r"`([^`\n]+)`", doc)]
        assert any(flows <= s for s in spans)
    assert all("first_listed" in i for i in sc["items"] if i["type"] == "buy")


def test_the_api_document_lists_every_key_of_the_rules_page_data():
    from twsig import rulespage
    r = rulespage.build(config.RULES_DIR / "rules.json", config.REPORTS / "回測結果.json",
                        config.REPORTS / "探索" / "個股比例.json")
    assert r["combos"] and r["explored"]
    facts = r.pop("facts")                     # each block is the rule file's own, carried as it is
    words = backticked_words(section(API.read_text(encoding="utf-8"), "六、規則頁資料"))
    assert sorted((keys_of(r) | set(r) | set(facts)) - words) == []


def event_examples() -> list:
    """Every fenced ```json block of docs/本機介面.md section 七 that is an event (has a "type")."""
    blocks = re.findall(r"```json\n(.*?)```", section(API.read_text(encoding="utf-8"), "七、一天的流程"), re.S)
    out = [json.loads(b) for b in blocks]
    return [e for e in out if isinstance(e, dict) and "type" in e]


def test_every_event_example_of_the_days_flow_is_accepted_and_every_kind_has_one():
    examples = event_examples()
    assert [(e["type"], ledger.check_event(e)) for e in examples if ledger.check_event(e)] == []
    assert {e["type"] for e in examples} == set(ledger.FIELDS)      # a page may send every kind of event


ORDER = ["settings", "buy", "sell", "pick:entry", "unpick", "skip", "manage", "set_shares", "dividend", "ack", "cash",
         "set_cash", "other", "idea", "pick:idea", "idea_end", "void", "open"]


def test_the_event_examples_are_written_by_the_server(start, world):
    """Posted in the order of a day, to a home whose current list is 2026-11-27 (today 2026-11-28): each is
    written as it stands; only the void's target is the seq of a line written before it."""
    def name(e):
        return e["type"] + (":" + e["kind"] if e["type"] == "pick" else "")
    by_name = {name(e): e for e in event_examples()}
    assert sorted(by_name) == sorted(ORDER)
    cli = login(start(world["home"], world["anchor"]))
    written = {}
    for n in ORDER:
        e = dict(by_name[n])
        if n == "void":
            e["target"] = written["other"]["seq"]
        r = cli.post("/api/event", e)
        assert r.status == 200, (n, r.json)
        assert {k: v for k, v in r.json.items() if k not in ("seq", "at")} == e
        written[n] = r.json
    bk = cli.get("/api/book")
    assert bk["others"] == [] and bk["cash"] == 80000.0 and bk["settings"]["fee_discount"] == 0.6
