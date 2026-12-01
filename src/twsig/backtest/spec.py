"""Registered constants of the full portfolio backtest.

Fixed in registrations/完整回測登記.md before any backtest was computed;
these values must not change.
"""
from twsig import config

START = "2007-01-02"
ASOF = "2026-11-26"  # complete_through of data/tw.db on the registration day

SEEDS = range(200)
MAX_POS = 5
SHARES = (0.0, 0.2, 0.4)
BUY_WAIT = 5
REBUY_WINDOW = 120
REBUY_HIGH = 60
HALT_DAYS = 60
HOLD_DAYS = 250
T15 = 0.15
T25 = 0.25
MA_DAYS = 60
TREND_MA = 200
EXIT_RULES = ("T15", "MA60", "SPLIT")
CONTROL = "HOLD250"

Q1_SHARE = 0.4        # question 1 (and 2) scenario: w = 0.4, no buy-back, trend off
Q1_GAP = 0.005
Q2_GAIN = 0.003
Q2_DD = 0.01
Q4_GAP = 0.01
Q4_DD_RATIO = 0.5
Q4_MAIN_SHARE = 0.2   # question 4 main verdict: w = 0.2 with the trend rule on

PERIODS = {"full": (START, ASOF),
           "p1": (START, "2018-12-31"),
           "p2": ("2019-01-01", ASOF)}

REGISTRATION = config.ROOT / "registrations/完整回測登記.md"


def require_registration() -> None:
    """Refuse to run the backtest unless the registration is in place."""
    if not REGISTRATION.exists():
        raise RuntimeError(f"backtest not registered: {REGISTRATION} missing")
