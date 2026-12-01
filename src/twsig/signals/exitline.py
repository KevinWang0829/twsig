"""Exit lines for a position held since entry (spike/swing.py)."""
from __future__ import annotations

import numpy as np

from twsig.backtest import spec


def trailing_line(close: np.ndarray, pct: float) -> np.ndarray:
    """Highest close since entry times (1 - pct); never falls."""
    return np.fmax.accumulate(np.asarray(close, float)) * (1.0 - pct)


def exit_flags(close: np.ndarray, ma60: np.ndarray) -> dict:
    close = np.asarray(close, float)
    return {"T15": close <= trailing_line(close, 0.15),
            "T25": close <= trailing_line(close, 0.25),
            "MA60": close < np.asarray(ma60, float)}


# --- the registered 60-session mean, 60-session high and buy-back condition (registrations/完整回測登記.md) ---
# Arguments are frames (dates x codes) or series of the adjusted close carried forward on days without a trade;
# the backtest (`backtest.market.build`) and the daily state both call these.

def ma60(adj):
    """Mean of the last 60 adjusted closes including the day; NaN before 60 sessions."""
    return adj.rolling(spec.MA_DAYS, min_periods=spec.MA_DAYS).mean()


def hi60(adj):
    """Highest of the last 60 adjusted closes including the day; NaN before 60 sessions."""
    return adj.rolling(spec.REBUY_HIGH, min_periods=spec.REBUY_HIGH).max()


def rebuy_ok(univ, adj):
    """Buy-back condition at the close: in the universe, adjusted close > ma60 and >= hi60."""
    return univ & (adj > ma60(adj)) & (adj >= hi60(adj))
