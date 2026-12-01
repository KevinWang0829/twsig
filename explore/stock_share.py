"""Exploratory run, outside the registration: the registered rules with a larger stock share.

NOT part of registrations/完整回測登記.md. The registered backtest computed shares 0, 0.2 and 0.4 only;
this script reruns the same engine, the same rules (exit MA60, buy-back on), the same 200 seeds and the
same listed-market data (data/tw.db, cut at spec.ASOF) with shares 0.6, 0.8 and 1.0, trend rule on and
off. Share 0.4 is recomputed as a check against reports/回測結果.json. It reads no OTC data, changes no
registered file and decides nothing: the figures are a reference, not a verified result.

Run:  .venv/bin/python explore/stock_share.py
Writes reports/探索/個股比例.json (figures) — the note beside it is written by hand from that file.
"""
from __future__ import annotations

import json
import multiprocessing as mp
import subprocess
import sys

import numpy as np

from twsig import config, panel
from twsig.backtest import engine, market, metrics, spec

SHARES = (0.4, 0.6, 0.8, 1.0)          # 0.4 is the check against the registered result
EXIT, REBUY = "MA60", True
OUT = config.REPORTS / "探索" / "個股比例.json"
REGISTERED = config.REPORTS / "回測結果.json"

_M = None


def _one(job):
    share, trend, seed = job
    r = engine.simulate(_M, engine.Config(share, EXIT, REBUY, trend, seed))
    per = metrics.summarize_periods(r.dates, r.value)
    frac = r.stocks / r.value
    return {"per": per, "buys": int(r.counts["buys"]),
            "stock_frac_mean": float(frac.mean()), "stock_frac_max": float(frac.max())}


def _q(xs):
    a = np.asarray(xs, dtype=float)
    return {"median": float(np.median(a)), "p10": float(np.percentile(a, 10)), "p90": float(np.percentile(a, 90))}


def main() -> int:
    global _M
    _M = market.build(panel.load_panel(config.TWSE_DB, asof=spec.ASOF),
                      panel.load_index(config.TWSE_DB, asof=spec.ASOF))
    if _M.dates[-1] != spec.ASOF:
        print(f"data end on {_M.dates[-1]}, not on {spec.ASOF}", file=sys.stderr)
        return 1
    seeds = [int(s) for s in spec.SEEDS]
    jobs = [(w, tr, s) for w in SHARES for tr in (False, True) for s in seeds]
    with mp.get_context("fork").Pool(8) as pool:
        res = pool.map(_one, jobs, chunksize=10)
    out = {"note": "exploratory; outside the registration; not a verified result",
           "asof": spec.ASOF, "start": spec.START, "seeds": len(seeds), "exit": EXIT, "rebuy": REBUY,
           "commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=config.ROOT, capture_output=True,
                                    text=True).stdout.strip(),
           "scenarios": {}}
    i = 0
    for w in SHARES:
        for tr in (False, True):
            runs = res[i:i + len(seeds)]
            i += len(seeds)
            sc = {"buys": _q([r["buys"] for r in runs]),
                  "stock_frac_mean": _q([r["stock_frac_mean"] for r in runs]),
                  "stock_frac_max": _q([r["stock_frac_max"] for r in runs])}
            for p in spec.PERIODS:
                sc[p] = {k: _q([r["per"][p][k] for r in runs]) for k in ("cagr", "mdd", "worst_year")}
            sc["worst_year_label"] = {}
            for r in runs:
                y = r["per"]["full"]["worst_year_label"]
                sc["worst_year_label"][y] = sc["worst_year_label"].get(y, 0) + 1
            out["scenarios"][f"w={w:g},trend={int(tr)}"] = sc

    # check: share 0.4 must reproduce the registered medians exactly
    reg = json.loads(REGISTERED.read_text(encoding="utf-8"))["scenarios"]
    check = {}
    for tr in (0, 1):
        a = out["scenarios"][f"w=0.4,trend={tr}"]["full"]
        b = reg[f"w=0.4,exit=MA60,rebuy=1,trend={tr}"]["full"]
        check[f"trend={tr}"] = {k: a[k]["median"] == b[k]["median"] for k in ("cagr", "mdd")}
    out["check_w0.4_equals_registered"] = check
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True, allow_nan=False) + "\n",
                   encoding="utf-8")
    print(OUT)
    print(json.dumps(check))
    return 0 if all(v for c in check.values() for v in c.values()) else 2


if __name__ == "__main__":
    raise SystemExit(main())
