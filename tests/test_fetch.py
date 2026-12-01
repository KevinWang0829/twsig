import pytest

from twsig.fetch import Fetcher, FetchError


def test_paces_requests():
    t = [0.0]
    slept = []
    f = Fetcher(1.7, transport=lambda u: "{}", sleep=lambda s: (slept.append(s), t.__setitem__(0, t[0] + s)), clock=lambda: t[0])
    f.get_json("u")
    f.get_json("u")
    assert slept == [pytest.approx(1.7)]


def test_backoff_then_success():
    calls = iter([OSError("x"), OSError("x"), '{"a": 1}'])
    slept = []

    def tr(u):
        v = next(calls)
        if isinstance(v, Exception):
            raise v
        return v

    f = Fetcher(0, transport=tr, sleep=slept.append, clock=lambda: 0.0)
    assert f.get_json("u") == {"a": 1} and slept == [40, 80]


def test_non_json_is_retried():
    calls = iter(["<html>busy</html>", '{"ok": true}'])
    slept = []
    f = Fetcher(0, transport=lambda u: next(calls), sleep=slept.append, clock=lambda: 0.0)
    assert f.get_json("u") == {"ok": True}
    assert slept == [40]


def test_gives_up_after_12():
    slept = []
    n = [0]

    def tr(u):
        n[0] += 1
        raise OSError("x")

    f = Fetcher(0, transport=tr, sleep=slept.append, clock=lambda: 0.0)
    with pytest.raises(FetchError):
        f.get_json("u")
    assert n[0] == 12
    assert slept == [40, 80, 160, 320, 640, 900, 900, 900, 900, 900, 900]


def test_backoff_resets_per_call():
    slept = []
    calls = iter([OSError("x"), "{}", OSError("x"), "{}"])

    def tr(u):
        v = next(calls)
        if isinstance(v, Exception):
            raise v
        return v

    f = Fetcher(0, transport=tr, sleep=slept.append, clock=lambda: 0.0)
    f.get_json("u")
    f.get_json("u")
    assert slept == [40, 40]


def test_logs_each_failed_attempt(caplog):
    calls = iter([OSError("connection reset"), "<html>busy</html>", '{"a": 1}'])

    def tr(u):
        v = next(calls)
        if isinstance(v, Exception):
            raise v
        return v

    f = Fetcher(0, transport=tr, sleep=lambda s: None, clock=lambda: 0.0)
    with caplog.at_level("WARNING", logger="twsig.fetch"):
        f.get_json("https://example.test/q?date=1")
    recs = [r for r in caplog.records if r.name == "twsig.fetch"]
    assert [r.levelname for r in recs] == ["WARNING", "WARNING"]
    assert "OSError" in recs[0].getMessage() and "connection reset" in recs[0].getMessage()
    assert "https://example.test/q?date=1" in recs[0].getMessage() and "40" in recs[0].getMessage()
    assert "JSONDecodeError" in recs[1].getMessage() and "80" in recs[1].getMessage()


def test_logs_give_up(caplog):
    def tr(u):
        raise OSError("x")

    f = Fetcher(0, transport=tr, sleep=lambda s: None, clock=lambda: 0.0)
    with caplog.at_level("WARNING", logger="twsig.fetch"), pytest.raises(FetchError):
        f.get_json("u")
    recs = [r for r in caplog.records if r.name == "twsig.fetch"]
    assert len(recs) == 12 and recs[-1].levelname == "ERROR" and "giving up" in recs[-1].getMessage()
