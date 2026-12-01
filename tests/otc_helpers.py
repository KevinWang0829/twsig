"""Hand-written results of `otc.verify` for the OTC report and command tests (no data is read).

Every figure is a distinct sentinel. `sample_result(passed)` sets each check's figures on the passing or the
failing side of its registered bars, so the `passed` flags agree with the thresholds; levels are
`otc.levels` of the flags."""
import copy

from twsig.studies import otc

TH = otc.TH
ASOF = "2026-11-26"

# per check: (figures when it passes, figures when it fails)
FIGS = {
    "revenue": ({"diff": 0.0263, "t": 3.17}, {"diff": 0.0091, "t": 2.71}),
    "limit_up": ({"diff": 0.0144, "t": 2.63}, {"diff": 0.0077, "t": 1.43}),
    "exit": ({"gap": -0.0042, "reduction": 0.3561}, {"gap": 0.0218, "reduction": 0.2843}),
    "washout": ({"diff": 0.0352, "t": 2.94}, {"diff": 0.0047, "t": 2.22}),
}
PARTS = {"2008-2018": {"period": ["2008-01-01", "2018-12-31"], "n_events": 1123, "n_classified": 289,
                       "n1": 131, "n0": 143, "clusters": 101, "diff": 0.0213, "t": 1.37},
         "2019-": {"period": ["2019-01-01", ASOF], "n_events": 845, "n_classified": 201,
                   "n1": 91, "n0": 99, "clusters": 70, "diff": 0.0478, "t": 2.41}}


def sample_result(passed=(True, True, True, True)) -> dict:
    a, b, c, d = (FIGS[k][0 if ok else 1] for k, ok in zip(("revenue", "limit_up", "exit", "washout"), passed))
    period = ["2008-01-01", ASOF]
    whole = {"period": period, "n_events": 2031, "n_classified": 517, "n1": 233, "n0": 251, "clusters": 177, **d}
    checks = {
        "revenue": {"period": period, **a, "n1": 9011, "n0": 8997, "clusters": 212, "months": 213,
                    "thresholds": {"diff_min": TH["rev_min"], "t_min": TH["t_min"]}, "passed": passed[0]},
        "limit_up": {"period": period, "n_days": 41, "n_days_used": 39, **b, "n1": 1311, "n0": 7433, "clusters": 38,
                     "thresholds": {"diff_min": TH["lu_min"], "t_min": TH["t_min"]}, "passed": passed[1]},
        "exit": {"period": period, "rule": "MA60", "n": 6129, "stocks": 587, **c, "gap_t": -0.61, "gap_clusters": 211,
                 "D_hold": -0.3377, "D_rule": -0.2174,
                 "thresholds": {"gap_min": TH["exit_gap"], "reduction_min": TH["exit_reduction"]}, "passed": passed[2]},
        "washout": {**{k: whole[k] for k in ("diff", "t", "n1", "n0", "clusters", "n_events", "n_classified")},
                    "periods": {"whole": whole, **copy.deepcopy(PARTS)},
                    "thresholds": {"diff_above": TH["wash_min"], "t_min": TH["t_min"], "parts_above": 0.0},
                    "passed": passed[3]},
    }
    return {"asof": ASOF, "period": period, "rule": "MA60", "thresholds": dict(TH),
            "data": {"otc": {"last_date": ASOF, "complete_through": ASOF, "days_in_period": 4611},
                     "listed": {"last_date": ASOF, "complete_through": "2026-11-27", "days_in_period": 4633}},
            "checks": checks, "levels": otc.levels(checks),
            "masked": [{"date": "2007-07-16", "code": "5491", "first": "2007-07-16", "last": "2008-07-21",
                        "universe_days_removed": 187},
                       {"date": "2007-07-30", "code": "3086", "first": "2007-07-30", "last": "2008-08-04",
                        "universe_days_removed": 203},
                       {"date": "2007-08-08", "code": "8121", "first": "2007-08-08", "last": "2008-08-13",
                        "universe_days_removed": 149}]}
