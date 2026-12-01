import pytest

from twsig import config
from twsig.backtest import spec


def test_constants():
    assert spec.START == "2007-01-02"
    assert spec.ASOF == "2026-11-26"
    assert spec.SEEDS == range(200)
    assert spec.MAX_POS == 5
    assert spec.SHARES == (0.0, 0.2, 0.4)
    assert spec.BUY_WAIT == 5
    assert spec.REBUY_WINDOW == 120
    assert spec.REBUY_HIGH == 60
    assert spec.HALT_DAYS == 60
    assert spec.HOLD_DAYS == 250
    assert spec.T15 == 0.15
    assert spec.T25 == 0.25
    assert spec.MA_DAYS == 60
    assert spec.TREND_MA == 200
    assert spec.EXIT_RULES == ("T15", "MA60", "SPLIT")
    assert spec.CONTROL == "HOLD250"
    assert spec.Q1_SHARE == 0.4
    assert spec.Q1_GAP == 0.005
    assert spec.Q2_GAIN == 0.003
    assert spec.Q2_DD == 0.01
    assert spec.Q4_GAP == 0.01
    assert spec.Q4_DD_RATIO == 0.5
    assert spec.Q4_MAIN_SHARE == 0.2
    assert spec.PERIODS == {"full": ("2007-01-02", "2026-11-26"),
                            "p1": ("2007-01-02", "2018-12-31"),
                            "p2": ("2019-01-01", "2026-11-26")}
    assert spec.REGISTRATION == config.ROOT / "registrations/完整回測登記.md"


def test_registration_file_mentions_cutoff():
    text = spec.REGISTRATION.read_text(encoding="utf-8")
    assert spec.ASOF in text and "變更紀錄" in text


def test_require_registration_present():
    spec.require_registration()


def test_require_registration_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(spec, "REGISTRATION", tmp_path / "missing.md")
    with pytest.raises(RuntimeError):
        spec.require_registration()
