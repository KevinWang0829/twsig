"""Chart series: a stock's price and its 60-session line in today's price terms.

Both lists are the adjusted close and the 60-session mean of it (`signals.exitline.ma60`), multiplied by
today's close over today's adjusted close: the same scaling as `exit.line` of the daily state, so the last
line value equals it. Only rows on or before the date are read. A stock that changed market is drawn from its
current market only (the market the daily state reports; no `join`). Values are plain floats or None (JSON-safe).
"""
from __future__ import annotations

import numpy as np

from twsig.panel import Panel
from twsig.signals import exitline


def _floats(a) -> list:
    return [None if np.isnan(x) else float(x) for x in a]


def one(P: Panel, code: str, date: str, sessions: int = 250) -> "dict | None":
    """The series of `code` over the last `sessions` sessions up to `date`, or None if it never traded by then."""
    pos = int(P.dates.searchsorted(date, side="right")) - 1
    if code not in P.codes or pos < 0 or not P.traded[code].values[:pos + 1].any():
        return None
    adj = P.adj[code]
    close = float(P.close[code].ffill().values[pos])
    scale = close / float(adj.values[pos])
    lo = max(0, pos - sessions + 1)
    price = adj.values[lo:pos + 1].astype(float) * scale
    line = exitline.ma60(adj).values[lo:pos + 1].astype(float) * scale
    return {"code": code, "market": P.market, "dates": [str(d) for d in P.dates[lo:pos + 1]],
            "price": _floats(price), "line": _floats(line)}


def bundle(panels: dict, codes: dict, date: str) -> dict:
    """The series of each code of `codes` ({code: market or None}): from the panel of its market (the market the
    daily state reports for it), or, when the market is None, from the first panel it appears in (listed
    first). A code its panel does not have (or whose panel is not loaded) is left out."""
    out = {}
    for code, market in codes.items():
        order = (panels.get("twse"), panels.get("tpex")) if market is None else (panels.get(market),)
        P = next((p for p in order if p is not None and code in p.codes), None)
        s = None if P is None else one(P, code, date)
        if s is not None:
            out[code] = s
    return {"date": date, "series": out}
