"""Constants of the stock-selection research (kept out of the frozen computation files)."""
from twsig import config

PICK_DIR = config.ROOT / "data" / "pick"
US_DB = PICK_DIR / "us.db"
NEWS_DB = PICK_DIR / "news.db"
TRIALS = PICK_DIR / "trials.jsonl"

DESIGN = config.DESIGN
NEWS_DESIGN = ("2013-07-01", "2018-12-31")
# us_gap: the US sector indices start in 2011 and the stock-to-series mapping needs 200 observations, so
# the first usable list days are in 2012.
US_DESIGN = ("2012-01-01", "2018-12-31")
HOLDOUT_START = "2019-01-01"
HOLDOUT_END = "2026-11-20"  # same cut-off as config.HOLDOUT[1]

N_PICKS = 5
HOLD = 60  # trading days

# FRED series stored in us_px (ticker = FRED id), chosen by a fixed rule, not by hindsight:
# 1. the three broad Nasdaq indices; 2. every Nasdaq US Benchmark ICB industry total-return index;
# 3. the Technology subsector total-return indices (eight-digit ICB codes starting 1010).
# A subsector code that FRED does not publish is skipped and recorded by sources_us.run under "missing".
ICB_INDUSTRIES = ("10", "15", "20", "30", "35", "40", "45", "50", "55", "60", "65")
ICB_TECH_SUBSECTORS = ("10101010", "10101012", "10101015", "10101020", "10102005", "10102010",
                       "10102015", "10102020", "10102030", "10102035")
US_SERIES: tuple = (("NASDAQCOM", "NASDAQ100", "NASDAQSOX")
                    + tuple(f"NASDAQNQUSB{c}T" for c in ICB_INDUSTRIES)
                    + tuple(f"NASDAQNQUSB{c}T" for c in ICB_TECH_SUBSECTORS))
# macro table
FRED_SERIES = ("VIXCLS", "DFF", "DFEDTARU", "DFEDTARL", "DGS10", "DGS2")
