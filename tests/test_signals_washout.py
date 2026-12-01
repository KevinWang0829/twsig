from types import SimpleNamespace

import numpy as np
import pandas as pd

from twsig import stats
from twsig.signals import washout


def idx(n):
    return pd.Index(pd.bdate_range("2020-01-01", periods=n).strftime("%Y-%m-%d"), name="date")


def test_events_once_per_250_days():
    n = 700
    p = np.full(n, 100.0)
    p[300:] = 55.0                                             # below 60% of the 250-day high from day 300
    p[600:] = 100.0
    adj = pd.DataFrame({"1101": p, "2330": np.full(n, 100.0)}, index=idx(n))
    P = SimpleNamespace(adj=adj, univ=adj.notna())
    ev = washout.events(P)
    assert np.flatnonzero(ev["1101"].values).tolist() == [300]
    assert not ev["2330"].any()
    ev2 = washout.events(SimpleNamespace(adj=adj, univ=adj.notna() & False))
    assert not ev2.values.any()


def test_events_need_200_days_of_history():
    p = np.r_[np.full(150, 100.0), np.full(100, 50.0)]
    adj = pd.DataFrame({"1101": p}, index=idx(250))
    ev = washout.events(SimpleNamespace(adj=adj, univ=adj.notna()))
    assert np.flatnonzero(ev["1101"].values).tolist() == [199]


def _P(n=100):
    d = idx(n)
    mbal = pd.DataFrame({c: np.nan for c in "ABCDE"}, index=d)
    univ = pd.DataFrame(True, index=d, columns=list("ABCDE"))
    for c, (m0, m40) in dict(A=(1000, 700), B=(1000, 1300), C=(1000, 900), D=(50, 10), E=(1000, 700)).items():
        mbal.loc[d[10], c], mbal.loc[d[50], c] = m0, m40
    univ.loc[d[50], "E"] = False
    return SimpleNamespace(mbal=mbal, univ=univ), d


def test_classify():
    P, d = _P()
    ev = pd.DataFrame({"date": d[10], "code": list("ABCDE")})
    out = washout.classify(P, ev)
    assert out[:2].tolist() == [1.0, 0.0] and np.isnan(out[2:]).all()


def test_classify_accepts_event_frame_and_missing_future():
    P, d = _P()
    flag = pd.DataFrame(False, index=d, columns=list("ABCDE"))
    flag.loc[d[10], ["A", "B"]] = True
    flag.loc[d[90], "A"] = True                                # no day +40 in the data
    out = washout.classify(P, flag)
    assert out.tolist()[:2] == [1.0, 0.0] and np.isnan(out[2])
    assert len(out) == len(stats.stack_events(flag))
