"""Project-wide constants for twsig."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Costs
FEE = 0.001425
TAX_STOCK = 0.003
TAX_ETF = 0.001
COST_ROUNDTRIP = 0.00585

# Price limit
LIMIT_CHANGE = "2015-06-01"
LIMIT_OLD = 0.07
LIMIT_NEW = 0.10
LIMIT_TOL = 0.006

# Universe
UNIV_VAL20 = 3e7
UNIV_MIN_PRICE = 10.0

# Samples
DESIGN = ("2007-01-01", "2018-12-31")
HOLDOUT = ("2019-01-01", "2026-11-20")
SPIKE_ASOF = "2026-11-24"

# Monthly revenue counts as published from this day of the following month
REV_PUBLISH_DAY = 11

TR_INDEX = "發行量加權股價報酬指數"
PX_INDEX = "發行量加權股價指數"
CORE_ETF = "0050"

TWSE_DB = ROOT / "data/tw.db"
TPEX_DB = ROOT / "data/tpex.db"
OTC_REGISTRATION = ROOT / "registrations/上櫃檢驗登記.md"

REPORTS = ROOT / "reports"
RULES_DIR = ROOT / "rules"
DERIVED = ROOT / "data/derived"
