from twsig import config as c


def test_costs():
    assert abs(c.FEE * 2 + c.TAX_STOCK - c.COST_ROUNDTRIP) < 1e-12
    assert c.COST_ROUNDTRIP == 0.00585


def test_paths():
    assert c.TWSE_DB.name == "tw.db" and c.TPEX_DB.name == "tpex.db"
    assert (c.ROOT / "pyproject.toml").exists()
