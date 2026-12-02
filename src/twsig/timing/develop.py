"""Development runner: one direction with one set of parameters on the development data, every attempt logged.

Nothing dated after `settings.DESIGN[1]` is read: the panel, the index, the US closes and the macro series are
all cut there. Each run appends one JSON line to `settings.TRIALS`; a direction stops at CAP_PER_DIRECTION
runs and the whole log at CAP_TOTAL (RuntimeError, nothing is read or written)."""
import datetime
import json
import math
import numbers

from twsig import config, panel
from twsig.pick import directions
from twsig.pick import settings as pick_settings
from twsig.taipei import TAIPEI
from twsig.timing import core, rules, settings, state, trades

DIRECTIONS = ("rev_hold", "panic", "gate", "us_night", "core", "rel_break", "confirm")

_DEFAULTS = {"rev_hold": rules.REV_HOLD, "panic": rules.PANIC, "gate": rules.GATE,
             "us_night": rules.US_NIGHT, "core": core.CORE, "rel_break": rules.REL_BREAK,
             "confirm": rules.CONFIRM}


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


def _check_cap(direction: str) -> None:
    """RuntimeError when the log already holds CAP_PER_DIRECTION runs of `direction` or CAP_TOTAL runs."""
    total = same = 0
    if settings.TRIALS.exists():
        with open(settings.TRIALS, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                total += 1
                same += json.loads(line).get("direction") == direction
    if same >= settings.CAP_PER_DIRECTION:
        raise RuntimeError(f"{direction} already has {same} logged runs (cap {settings.CAP_PER_DIRECTION})")
    if total >= settings.CAP_TOTAL:
        raise RuntimeError(f"the trial log already has {total} runs (cap {settings.CAP_TOTAL})")


def _macro(end: str):
    macro = state.load_macro(pick_settings.US_DB, asof=end)
    return macro[macro.index <= end]                       # the cut, whatever the loader did


def run(direction: str, params: dict, note: str) -> dict:
    """Evaluate `direction` with `params` (missing ones take the defaults) on the development data, append
    {time, direction, params, note, sample, summary} to `settings.TRIALS` and return the summary (NaN as None).
    KeyError for an unknown direction, ValueError for bad parameters, RuntimeError at a cap; nothing is
    logged then."""
    if direction not in DIRECTIONS:
        raise KeyError(direction)
    if direction == "core":
        params = core._params(params)
    elif direction == "confirm":
        params = rules.parse_confirm(params)
    else:
        params = rules.parse(_DEFAULTS[direction], params)
    _check_cap(direction)
    end = settings.DESIGN[1]
    sample = settings.US_DESIGN if direction == "us_night" else settings.DESIGN
    if direction == "core":
        index = panel.load_index(config.TWSE_DB, asof=end)[config.TR_INDEX]
        summary = core.run(index.dropna(), _macro(end), params, {"design": sample})["design"]
    else:
        P = panel.load_panel(config.TWSE_DB, asof=end)
        index = panel.load_index(config.TWSE_DB, asof=end)[config.TR_INDEX]
        if direction == "rev_hold":
            rule = rules.rev_hold(P, params)
        elif direction == "panic":
            rule = rules.panic(P, _macro(end), params)
        elif direction == "gate":
            rule = rules.gate(P, _macro(end), params)
        elif direction == "rel_break":
            rule = rules.rel_break(P, index, params)
        elif direction == "confirm":
            rule = rules.confirm(P, params)
        else:
            us = directions.load_us(pick_settings.US_DB, asof=end)
            rule = rules.us_night(P, us[us.index <= end], params)
        df = trades.compare(P, index, rule, {"design": sample})
        summary = trades.summary(df, "design")
    summary = _plain(summary)
    row = {"time": datetime.datetime.now(TAIPEI).isoformat(timespec="seconds"), "direction": direction,
           "params": _plain(params), "note": note, "sample": list(sample), "summary": summary}
    line = json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False)
    settings.TRIALS.parent.mkdir(parents=True, exist_ok=True)
    with open(settings.TRIALS, "a", encoding="utf-8") as f:
        f.write(line + "\n")
        f.flush()
    return summary
