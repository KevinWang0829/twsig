import urllib.error

import pytest

from helpers import FIXTURES, FakeTransport

from twsig.pick import settings, sources_us, store



def load(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


HTML = "<!DOCTYPE html><html><body>not found</body></html>"


def fetcher(routes):
    from twsig.fetch import Fetcher
    t = FakeTransport(routes)
    return Fetcher(1.5, transport=t, sleep=lambda s: None, clock=lambda: 0.0), t


def test_series_lists_follow_the_rule():
    assert settings.US_SERIES[:3] == ("NASDAQCOM", "NASDAQ100", "NASDAQSOX")
    inds = [s for s in settings.US_SERIES if s.startswith("NASDAQNQUSB") and len(s) == len("NASDAQNQUSB10T")]
    assert [s[11:13] for s in inds] == ["10", "15", "20", "30", "35", "40", "45", "50", "55", "60", "65"]
    assert all(s.endswith("T") for s in settings.US_SERIES[3:])
    assert all(s[11:15] == "1010" for s in settings.US_SERIES if len(s) > 14)
    assert len(set(settings.US_SERIES)) == len(settings.US_SERIES)
    assert settings.FRED_SERIES == ("VIXCLS", "DFF", "DFEDTARU", "DFEDTARL", "DGS10", "DGS2")


def test_fred_url():
    assert sources_us.fred_url("DGS10") == "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10"


def test_parse_fred_skips_missing_values():
    rows = sources_us.parse_fred(load("fred_VIXCLS.csv"), "VIXCLS")
    assert len(rows) == 29  # 30 data rows, one is "."
    assert rows[0] == ("1990-01-02", "VIXCLS", 17.24)
    assert all(isinstance(r[2], float) for r in rows)
    assert "1990-01-15" not in {r[0] for r in rows}
    sox = sources_us.parse_fred(load("fred_NASDAQSOX.csv"), "NASDAQSOX")
    assert "2004-09-06" not in {r[0] for r in sox}  # empty value
    assert sox[0] == ("2004-09-02", "NASDAQSOX", 377.58)


def test_parse_fred_rejects_a_non_csv_answer():
    with pytest.raises(sources_us.NotFound):
        sources_us.parse_fred(HTML, "NASDAQNQUSB1010T")


def test_run_writes_every_series_and_reports_failures(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "US_SERIES", ("NASDAQSOX", "BADONE", "GONE"))
    monkeypatch.setattr(settings, "FRED_SERIES", ("VIXCLS", "DGS2"))
    f, t = fetcher({
        "id=NASDAQSOX": load("fred_NASDAQSOX.csv"),
        "id=VIXCLS": load("fred_VIXCLS.csv"),
        "id=DGS2": "observation_date,DGS2\n2020-01-02,1.5\n2020-01-03,.\n",
        "id=BADONE": HTML,
        "id=GONE": RuntimeError("boom"),
    })
    monkeypatch.setattr(sources_us, "MAX_FAILS", 2)
    db = tmp_path / "us.db"
    res = sources_us.run(db, f)
    assert res["NASDAQSOX"] == 29 and res["VIXCLS"] == 29 and res["DGS2"] == 1
    assert res["missing"] == ["BADONE"]
    assert res["failed"] == ["GONE"]
    con = store.connect_ro(db)
    assert con.execute("select count(*) from us_px where ticker='NASDAQSOX'").fetchone()[0] == 29
    assert con.execute("select count(*) from macro where series='VIXCLS'").fetchone()[0] == 29
    assert con.execute("select count(*) from macro where series='NASDAQSOX'").fetchone()[0] == 0
    con.close()


def test_run_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "US_SERIES", ("NASDAQSOX",))
    monkeypatch.setattr(settings, "FRED_SERIES", ("VIXCLS",))
    routes = {"id=NASDAQSOX": load("fred_NASDAQSOX.csv"), "id=VIXCLS": load("fred_VIXCLS.csv")}
    db = tmp_path / "us.db"
    sources_us.run(db, fetcher(routes)[0])
    con = store.connect_ro(db)
    n1 = con.execute("select (select count(*) from us_px)+(select count(*) from macro)").fetchone()[0]
    con.close()
    sources_us.run(db, fetcher(routes)[0])
    con = store.connect_ro(db)
    n2 = con.execute("select (select count(*) from us_px)+(select count(*) from macro)").fetchone()[0]
    con.close()
    assert n1 == n2 == 58


def test_default_transport_treats_http_404_as_a_non_csv_answer(monkeypatch):
    def boom(req, timeout=0):
        raise urllib.error.HTTPError("u", 404, "nf", {}, None)
    monkeypatch.setattr(sources_us.urllib.request, "urlopen", boom)
    assert sources_us.default_transport("http://x") == ""
