"""Development runner for the buy-back timing research (docs/2026-12-02-買回時機-design.md).

One run: rule 甲 against rule 乙 (甲 plus a walk-forward logistic trigger) at each threshold in
`settings.REBUY_THRESHOLDS`, on events sold up to `settings.DESIGN[1]` only. Every run is appended
to `settings.REBUY_TRIALS`; `settings.REBUY_CAP` runs without a bugfix note are the limit."""
from __future__ import annotations

import datetime
import json
import math
import numbers

import numpy as np
import pandas as pd

from twsig import config, stats
from twsig.panel import load_panel
from twsig.taipei import TAIPEI
from twsig.timing import rebuy, rebuy_model, settings

PARAMS = {"drop": "", "label_days": 60}


def _plain(x):
    """JSON-ready copy: numpy numbers become Python numbers, NaN and infinity become None."""
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if x is None or isinstance(x, str):
        return x
    if isinstance(x, numbers.Integral):
        return int(x)
    if isinstance(x, numbers.Real):
        return float(x) if math.isfinite(float(x)) else None
    return x


def _params(params: dict) -> tuple[list[str], int]:
    """(kept feature names, label_days); ValueError for anything not allowed."""
    bad = sorted(set(params) - set(PARAMS))
    if bad:
        raise ValueError(f"unknown parameter {bad[0]!r} (allowed: {', '.join(PARAMS)})")
    drop = params.get("drop", PARAMS["drop"])
    if not isinstance(drop, str):
        raise ValueError("drop must be comma-separated feature names")
    names = [s.strip() for s in drop.split(",") if s.strip()]
    for name in names:
        if name not in rebuy_model.FEATURES:
            raise ValueError(f"unknown feature {name!r} in drop (features: {', '.join(rebuy_model.FEATURES)})")
    days = params.get("label_days", PARAMS["label_days"])
    if isinstance(days, bool) or not isinstance(days, int) or days < 5:
        raise ValueError("label_days must be an integer of at least 5")
    return [f for f in rebuy_model.FEATURES if f not in names], days


def _check_cap(bugfix) -> None:
    """ValueError("trial cap reached") when the log holds REBUY_CAP lines without a bugfix note and this run has none."""
    n = 0
    if settings.REBUY_TRIALS.exists():
        with open(settings.REBUY_TRIALS, encoding="utf-8") as f:
            n = sum(1 for line in f if line.strip() and json.loads(line).get("bugfix") is None)
    if n >= settings.REBUY_CAP and bugfix is None:
        raise ValueError("trial cap reached")


def select(per_threshold: dict) -> tuple[float, bool]:
    """(threshold, dd_ok): the highest d_t among thresholds with D_b >= D_a - DD_SLACK (a tie goes to the
    higher threshold); when none qualifies the highest d_t overall with dd_ok False. A missing d_t is lowest."""
    def key(item):
        thr, r = item
        t = r.get("d_t")
        return (-math.inf if t is None or not math.isfinite(t) else float(t), float(thr))

    def ok(r):
        a, b = r.get("D_a"), r.get("D_b")
        return a is not None and b is not None and b >= a - settings.DD_SLACK

    items = [(float(k), v) for k, v in per_threshold.items()]
    good = [it for it in items if ok(it[1])]
    thr = max(good or items, key=key)[0]
    return thr, bool(good)


def _mean(x) -> float:
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    return float(x.mean()) if len(x) else math.nan


def _median(x) -> float:
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    return float(np.median(x)) if len(x) else math.nan


def _threshold_row(cmp: pd.DataFrame) -> dict:
    d = (cmp.R_b - cmp.R_a).to_numpy(dtype=float)
    cm = stats.cluster_mean(d, cmp.year.astype(str).to_numpy())
    ba = cmp.buy_a.notna().to_numpy()
    bb = cmp.buy_b.notna().to_numpy()
    fa = cmp.buy_a.where(cmp.buy_a.notna(), np.nan).astype(float).to_numpy()
    fb = cmp.buy_b.where(cmp.buy_b.notna(), np.nan).astype(float).to_numpy()
    both = ba & bb
    early = both & (fb < fa)
    base = early | (~ba & bb)
    failed = (cmp.failed_b.to_numpy(dtype=float) >= 1)
    n = len(cmp)
    return dict(n=cm["n"], clusters=cm["clusters"], d_mean=cm["mean"], d_t=cm["t"],
                D_a=_mean(cmp.D_a), D_b=_mean(cmp.D_b),
                earlier=_mean(fa[both] - fb[both]),
                ratio_a_med=_median(cmp.ratio_a.astype(float)), ratio_b_med=_median(cmp.ratio_b.astype(float)),
                failed_share=float(failed.sum() / base.sum()) if base.sum() else 0.0,
                changed=float(np.mean(d != 0)) if n else math.nan)


def run(params: dict, note: str, bugfix: str | None = None, db=config.TWSE_DB) -> dict:
    """One logged development trial; returns the logged dict. ValueError for bad parameters or the cap
    (nothing is read or written then)."""
    kept, label_days = _params(params)
    _check_cap(bugfix)
    P = load_panel(db, asof=settings.DESIGN[1])
    index = P.idx[config.TR_INDEX]
    evs = rebuy.events(P, {"design": settings.DESIGN})
    a = rebuy.rule_a(P)
    df = rebuy_model.rows(P, index, evs, a, label_days)
    p = rebuy_model.walk_forward(df, kept, settings.REBUY_FIRST_YEAR, settings.REBUY_C)
    first = str(settings.REBUY_FIRST_YEAR)
    keep = [i for i, ev in enumerate(evs) if ev.year >= first]
    sub = [evs[i] for i in keep]
    n = len(P.dates)
    per = {}
    for thr in settings.REBUY_THRESHOLDS:
        trig = rebuy_model.triggers(df, p, thr, evs, n)
        cmp = rebuy.compare_events(P, index, sub, {j: trig[i] for j, i in enumerate(keep)})
        per[str(thr)] = _threshold_row(cmp)
    thr, dd_ok = select(per)
    sel = per[str(thr)]
    c1 = bool(sel["d_mean"] is not None and math.isfinite(sel["d_mean"]) and sel["d_mean"] > 0
              and math.isfinite(sel["d_t"]) and sel["d_t"] >= 2)
    fit_rows = df[df.train & np.isfinite(df.y)]
    coef = {}
    if len(fit_rows):
        m = rebuy_model.fit(fit_rows[kept].to_numpy(dtype=float), fit_rows.y.to_numpy(dtype=float),
                            settings.REBUY_C)
        coef = {f: float(w) for f, w in zip(kept, m["w"])}
    row = _plain({"time": datetime.datetime.now(TAIPEI).isoformat(timespec="seconds"),
                  "params": {"drop": ",".join(f for f in rebuy_model.FEATURES if f not in kept),
                             "label_days": label_days},
                  "note": note, "bugfix": bugfix, "n_events": len(sub), "rows": len(df),
                  "per_threshold": per, "selected": {"threshold": thr, "dd_ok": dd_ok}, "c1": c1,
                  "coef": coef})
    line = json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False)
    settings.REBUY_TRIALS.parent.mkdir(parents=True, exist_ok=True)
    with open(settings.REBUY_TRIALS, "a", encoding="utf-8") as f:
        f.write(line + "\n")
        f.flush()
    return row
