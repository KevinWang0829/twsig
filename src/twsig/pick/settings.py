"""Constants of the stock-selection research (kept out of the frozen computation files)."""
from twsig import config

PICK_DIR = config.ROOT / "data" / "pick"
US_DB = PICK_DIR / "us.db"
NEWS_DB = PICK_DIR / "news.db"
TRIALS = PICK_DIR / "trials.jsonl"

DESIGN = config.DESIGN
NEWS_DESIGN = ("2013-07-01", "2018-12-31")
HOLDOUT_START = "2019-01-01"
HOLDOUT_END = "2026-11-20"  # same cut-off as config.HOLDOUT[1]

N_PICKS = 5
HOLD = 60  # trading days

US_TICKERS: tuple = ()   # Task 2 fills this in
FRED_SERIES: tuple = ()  # Task 2 fills this in
