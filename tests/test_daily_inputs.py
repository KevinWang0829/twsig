import json

import pytest

from twsig.daily import inputs

GOOD = {"settings": {"trend_rule": False, "stock_share": 0.2},
        "holdings": [{"code": "2330", "buy_date": "2026-03-02", "shares": 100, "price": 950.0},
                     {"code": "2330", "buy_date": "2026-04-01", "shares": 50, "price": 1000}],
        "sold": [{"code": "2327", "sell_date": "2026-09-01"}],
        "ideas": [{"code": "3008", "date": "2026-05-04", "source": "朋友", "reason": "", "wrong_if": ""}]}


def write(tmp_path, obj):
    p = tmp_path / "in.json"
    p.write_text(obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    return p


def problems(tmp_path, obj):
    with pytest.raises(inputs.InputError) as e:
        inputs.load(write(tmp_path, obj))
    assert isinstance(e.value, ValueError)
    return e.value.problems


def test_good_file_loads_with_several_purchases_of_one_code(tmp_path):
    got = inputs.load(write(tmp_path, GOOD))
    assert got == GOOD
    assert [h["code"] for h in got["holdings"]] == ["2330", "2330"]


def test_defaults_for_optional_parts(tmp_path):
    got = inputs.load(write(tmp_path, {"holdings": []}))
    assert got == {"settings": {"trend_rule": False, "stock_share": 0.2}, "holdings": [], "sold": [], "ideas": []}
    got = inputs.load(write(tmp_path, {"settings": {"stock_share": 0.4}, "holdings": []}))
    assert got["settings"] == {"trend_rule": False, "stock_share": 0.4}


def test_inputs_reject_bad_rows_with_position(tmp_path):
    bad = {"settings": {"trend_rule": "yes", "stock_share": 1.5, "color": 1},
           "holdings": [{"code": "2330", "buy_date": "2026-03-02", "shares": 100, "price": 950.0},
                        {"code": 2330, "buy_date": "2026-02-30", "shares": 0, "price": -1},
                        {"buy_date": "2026/03/02", "shares": "1", "price": 10, "note": "x"}],
           "sold": [{"code": "2327"}],
           "ideas": [{"code": "3008", "date": "2026-05-04", "source": 1, "reason": "r"}],
           "extra": []}
    got = problems(tmp_path, bad)
    want = ["extra: unknown key",
            "settings.trend_rule: must be true or false",
            "settings.stock_share: must be a number from 0 to 1",
            "settings.color: unknown key",
            "holdings[1].code: must be a non-empty text without spaces",
            "holdings[1].buy_date: must be a date YYYY-MM-DD",
            "holdings[1].shares: must be a number > 0",
            "holdings[1].price: must be a number > 0",
            "holdings[2].code: missing",
            "holdings[2].buy_date: must be a date YYYY-MM-DD",
            "holdings[2].shares: must be a number > 0",
            "holdings[2].note: unknown key",
            "sold[0].sell_date: missing",
            "ideas[0].source: must be text",
            "ideas[0].wrong_if: missing"]
    assert got == want


def test_structure_errors(tmp_path):
    assert problems(tmp_path, "{not json") [0].startswith("file: not valid JSON")
    assert problems(tmp_path, []) == ["file: must be a JSON object"]
    assert problems(tmp_path, {}) == ["holdings: missing"]
    assert problems(tmp_path, {"holdings": {}, "sold": None, "settings": []}) == [
        "settings: must be an object", "holdings: must be a list", "sold: must be a list"]
    assert problems(tmp_path, {"holdings": [3]}) == ["holdings[0]: must be an object"]
    assert problems(tmp_path, {"holdings": [{"code": "2330", "buy_date": "2026-03-02", "shares": True,
                                             "price": float("inf")}]}) == [
        "holdings[0].shares: must be a number > 0", "holdings[0].price: must be a number > 0"]


def test_message_lists_every_problem(tmp_path):
    with pytest.raises(ValueError) as e:
        inputs.load(write(tmp_path, {"holdings": [{}]}))
    assert str(e.value).splitlines() == e.value.problems
    assert len(e.value.problems) == 4


def test_optional_row_id(tmp_path):
    ok = {"holdings": [{**GOOD["holdings"][0], "id": "a"}], "ideas": [{**GOOD["ideas"][0], "id": ""}]}
    got = inputs.load(write(tmp_path, ok))
    assert got["holdings"][0]["id"] == "a" and got["ideas"][0]["id"] == ""
    assert problems(tmp_path, {"holdings": [{**GOOD["holdings"][0], "id": 7}]}) == ["holdings[0].id: must be text"]
    assert problems(tmp_path, {"settings": {"id": "x"}, "holdings": []}) == ["settings.id: unknown key"]


def test_not_utf8(tmp_path):
    p = tmp_path / "in.json"
    p.write_bytes('{"holdings": [], "x": "媽"}'.encode("big5"))
    with pytest.raises(inputs.InputError) as e:
        inputs.load(p)
    assert e.value.problems == ["file: not UTF-8"]


def test_from_obj_is_what_load_gives(tmp_path):
    for obj in (GOOD, {"holdings": []}, {"settings": {"trend_rule": True}, "holdings": GOOD["holdings"]}):
        path = write(tmp_path, obj)
        assert inputs.load(path) == inputs.from_obj(json.loads(path.read_text(encoding="utf-8")))
    assert inputs.from_obj({"holdings": []}) == {"settings": inputs.DEFAULT_SETTINGS, "holdings": [], "sold": [],
                                                 "ideas": []}
    with pytest.raises(inputs.InputError) as e:
        inputs.from_obj({"holdings": [{"code": "2330"}]})
    assert e.value.problems == problems(tmp_path, {"holdings": [{"code": "2330"}]})
