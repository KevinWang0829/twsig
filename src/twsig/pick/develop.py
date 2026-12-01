"""Development runner: one direction with one set of parameters on the development data, every attempt logged.

Nothing dated after `settings.DESIGN[1]` is read: the panel, the index and the US closes are all cut there.
Each run appends one JSON line to `settings.TRIALS`."""
import datetime
import json
import math
import numbers

import pandas as pd

from twsig import config, panel
from twsig.daily import candidates
from twsig.pick import calendar, directions, evaluate, news, settings
from twsig.taipei import TAIPEI

DIRECTIONS = ("us_gap", "quiet_strength", "industry_lift")


def _spec(direction: str) -> tuple:
    """(defaults, sample) of a direction; KeyError for an unknown name."""
    return {"us_gap": (directions.US_GAP, settings.US_DESIGN),
            "quiet_strength": (directions.QUIET_STRENGTH, settings.NEWS_DESIGN),
            "industry_lift": (directions.INDUSTRY_LIFT, settings.DESIGN)}[direction]


def _plain(x):
    """JSON-ready copy: numpy numbers become Python numbers, NaN and infinity become None."""
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if isinstance(x, bool) or x is None or isinstance(x, str):
        return x
    if isinstance(x, numbers.Integral):
        return int(x)
    if isinstance(x, numbers.Real):
        return float(x) if math.isfinite(float(x)) else None
    return x


def _scores(direction: str, P, params: dict):
    if direction == "us_gap":
        us = directions.load_us(settings.US_DB, asof=settings.DESIGN[1])
        us = us[us.index <= settings.DESIGN[1]]                    # the cut, whatever the loader did
        return directions.us_gap(P, us, params)
    if direction == "quiet_strength":
        counts = news.daily_counts(settings.NEWS_DB, candidates.names(config.TWSE_DB),
                                  pd.DatetimeIndex(pd.to_datetime(P.dates)))
        return directions.quiet_strength(P, counts, params)
    industry = directions.load_industry(config.TWSE_DB, codes=P.codes)
    return directions.industry_lift(P, industry, params)


def run(direction: str, params: dict, note: str) -> dict:
    """Evaluate `direction` with `params` (missing ones take the defaults) on the development data, append
    {time, direction, params, note, sample, summary} to `settings.TRIALS` and return the summary (NaN as None).
    KeyError for an unknown direction, ValueError for bad parameters; nothing is logged then."""
    defaults, sample = _spec(direction)
    params = directions._params(defaults, params)
    end = settings.DESIGN[1]
    P = panel.load_panel(config.TWSE_DB, asof=end)
    index = panel.load_index(config.TWSE_DB, asof=end)[config.TR_INDEX]
    scores = _scores(direction, P, params)
    weeks = calendar.week_ends(P.dates, sample[0], sample[1])
    picks = directions.top(scores, weeks, settings.N_PICKS)
    summary = _plain(evaluate.summary(evaluate.weekly(evaluate.forward(P, picks, index)), sample))
    row = {"time": datetime.datetime.now(TAIPEI).isoformat(timespec="seconds"), "direction": direction,
           "params": _plain(params), "note": note, "sample": list(sample), "summary": summary}
    line = json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False)
    settings.TRIALS.parent.mkdir(parents=True, exist_ok=True)
    with open(settings.TRIALS, "a", encoding="utf-8") as f:
        f.write(line + "\n")
        f.flush()
    return summary
