"""Numbers the spike produced on data/tw.db truncated at config.SPIKE_ASOF; the library must reproduce them.

Shared by the seed tests (tests/targets.py re-exports this module) and `python -m twsig reproduce`.
"""

SHAPE = (5134, 1262, 448)                       # dates, codes, unknown reference prices
RET_0050_SPLIT = ("2025-06-18", 0.00869, 1e-5)
YAGEO = {"date": "2026-11-20", "code": "2327", "adj": 48.11337, "adj_tol": 1e-4, "ret": -0.08217, "ret_tol": 1e-5}
UNIV_COUNTS = {"2026-11-20": 499, "2010-06-30": 336}
LIMIT_COUNTS = {"date": "2026-11-20", "lu": 3, "ld": 153}
YEAR_0050 = {2019: 0.3352, 2022: -0.2137, 2024: 0.4864, 2025: 0.3687}
YEAR_TOL = 2e-4

# Registered event studies (spike/tests.py h1-h3, spike/data/design.json and holdout.json)
H1 = {"design": dict(diff=0.02481, t=5.46539, n1=9087, n0=9087, clusters=141),
      "holdout": dict(diff=0.06950, t=8.58047, n1=8281, n0=8279, clusters=92)}
H2 = {"design": dict(n_events=2056, ex60=-0.00434, crash_m1=0.12974, crash_m0=0.08163, crash_all=0.11381),
      "holdout": dict(n_events=2081, ex60=0.05470, crash_m1=0.18049, crash_m0=0.07584, crash_all=0.14368)}
H3 = {"design": dict(n_events=1197, n_classified=307, n1=142, n0=165, ex60=0.01715, ex120=0.02058),
      "holdout": dict(n_events=1046, n_classified=318, n1=148, n0=170, ex60=0.09605, ex120=0.15643)}

# Rebound days, swing trades (spike/aftershock.py, spike/swing.py) and two descriptive statistics (spec appendix)
REBOUND = {"design": dict(n_days=35, false_start=0.48571, diff=0.01019, t=3.80361, n1=1623, n0=8725),
           "holdout": dict(n_days=17, false_start=0.41176, diff=0.01725, t=2.49590, n1=515, n0=7766)}
REBOUND_LAST_DAY = "2026-11-23"
SWING = {"design": dict(n=5572, w1=-0.00222, R_hold=0.06134, R_mkt=0.06355, D_hold=-0.32632, D_mkt=-0.16311, beats=0.40183,
                        w2=0.00991, T15=(0.00767, 0.27279), T25=(0.00374, 0.13581), MA60=(0.00835, 0.32702)),
         "holdout": dict(n=4533, w1=-0.04780, R_hold=0.21027, R_mkt=0.25807, D_hold=-0.33727, D_mkt=-0.18315, beats=0.34414,
                         w2=0.04865, T15=(0.03094, 0.28895), T25=(0.01147, 0.13523), MA60=(0.04689, 0.28997))}
SWING_VERDICTS = dict(W1="不通過", W2="不通過", W3_selected="MA60", W3="不通過")
SHOCK = dict(n=38, median_days_to_low=12, share_higher_60=0.71, n_above200=11, n_below200=27)
# The same definition on the stock panel's index, which starts 2006-01-02 (docs/reproduction-notes.md)
SHOCK_FROM_2006 = dict(n=36, share_higher_60=0.722, n_above200=10, n_below200=26)
DOUBLING = {"2007-2017": dict(doubled=0.031, beats=0.37), "2019-2025": dict(doubled=0.070, beats=0.32)}
# Verdicts of the registered event studies (spike/測試結果.md, 總表)
H_VERDICTS = {"H1": "通過", "H2": "不通過", "H3": "不通過"}
