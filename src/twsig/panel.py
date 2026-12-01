"""Wide panel: prices, adjusted (total-return) series, limit flags and the tradable universe.

Every later module reads market data through `load_panel`. Values on a date only depend on
rows dated on or before it, so a panel truncated at `asof` equals the full panel cut at `asof`.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from twsig import config, db

STOCK = re.compile(r"^[1-9]\d{3}$")
# An 'X' day without a reference record whose open is within limit + this gap of the previous
# close is a halt resuming (spike/lab.py; distinct from the 0.6 pp limit-detection tolerance).
HALT_GAP_TOL = 0.005
_PX_NUM = ("open", "high", "low", "close", "vol", "val", "chg")


class OtcLocked(RuntimeError):
    """OTC data stays closed until registrations/上櫃檢驗登記.md exists."""


@dataclass
class Panel:
    market: str
    dates: pd.Index
    codes: pd.Index
    open: pd.DataFrame
    high: pd.DataFrame
    low: pd.DataFrame
    close: pd.DataFrame
    vol: pd.DataFrame
    val: pd.DataFrame
    sign: pd.DataFrame
    chg: pd.DataFrame
    ret: pd.DataFrame
    adj: pd.DataFrame
    adj_open: pd.DataFrame
    mbal: pd.DataFrame
    dtv: pd.DataFrame
    traded: pd.DataFrame
    lu: pd.DataFrame
    ld: pd.DataFrame
    locked_up: pd.DataFrame
    locked_dn: pd.DataFrame
    univ: pd.DataFrame
    unknown_ref: pd.DataFrame
    n_unknown_ref: int
    idx: pd.DataFrame
    mkt_margin: pd.DataFrame
    rev: pd.DataFrame
    complete_through: str | None = None    # the database's own "data complete through" day
    provisional: bool = False              # True: loaded past complete_through on request
    suspects_masked: bool = False          # True: studies.otc.mask_suspects has been applied


def _open_ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=60)


def load_panel(db_path: Path, asof: str | None = None, provisional: bool = False) -> Panel:
    """Load the panel from `db_path` using only rows dated on or before `asof` (None: everything).

    Unless `provisional`, the cut is also never later than the database's `complete_through` day,
    as if the caller had passed `min(asof, complete_through)`."""
    con = _open_ro(db_path)
    try:
        if db.market(con) != "twse" and not Path(config.OTC_REGISTRATION).exists():   # fail closed
            raise OtcLocked(f"OTC data is locked until {config.OTC_REGISTRATION} exists")
        return _build(con, asof, provisional)
    finally:
        con.close()


def load_index(db_path: Path, asof: str | None = None) -> pd.DataFrame:
    """The whole `idx` history (from 2005-01-03) up to `asof`: rows are dates, columns index names."""
    con = _open_ro(db_path)
    try:
        t = _rows(con, "SELECT date,name,close FROM idx WHERE date<=?", asof, ["date", "name", "close"])
    finally:
        con.close()
    return _long(t, "name", pd.Index(sorted(t.date.unique()), name="date"))


def _rows(con, sql, asof, cols):
    rows = con.execute(sql, (asof or "9999-12-31",)).fetchall()
    return pd.DataFrame.from_records(rows, columns=cols)


def _wide(t: pd.DataFrame, col: str, dates: pd.Index, codes: pd.Index) -> pd.DataFrame:
    t = t[t.code.isin(codes) & t.date.isin(dates)]
    out = np.full((len(dates), len(codes)), np.nan)
    out[dates.get_indexer(t.date), codes.get_indexer(t.code)] = np.asarray(t[col], dtype=float)
    return pd.DataFrame(out, index=dates, columns=codes)


def _long(t: pd.DataFrame, key: str, dates: pd.Index) -> pd.DataFrame:
    if t.empty:
        return pd.DataFrame(index=dates)
    w = t.pivot(index="date", columns=key, values=t.columns[2]).reindex(dates)
    w.columns.name = None
    return w


def _market_tables(con, asof, dates):
    idx = _rows(con, "SELECT date,name,close FROM idx WHERE date<=?", asof, ["date", "name", "close"])
    mm = _rows(con, "SELECT date,item,bal FROM margin_mkt WHERE date<=?", asof, ["date", "item", "bal"])
    return _long(idx, "name", dates), _long(mm, "item", dates)


def _published(rev: pd.DataFrame, asof: str | None) -> pd.DataFrame:
    """Keep months whose revenue is public on `asof`: month m is public from day 11 of month m+1."""
    if asof is None or rev.empty:
        return rev.reset_index(drop=True)
    y = rev.ryear.astype(int) + (rev.rmonth.astype(int) == 12)
    m = rev.rmonth.astype(int) % 12 + 1
    pub = [f"{a:04d}-{b:02d}-{config.REV_PUBLISH_DAY:02d}" for a, b in zip(y, m)]
    return rev[np.array(pub) <= asof].reset_index(drop=True)


def _build(con: sqlite3.Connection, asof: str | None, provisional: bool = False) -> Panel:
    """Build the panel from an open connection. Does not check the OTC firewall (datacheck only)."""
    market = db.market(con)
    complete = db.complete_through(con)
    if complete is not None and not provisional:
        asof = complete if asof is None else min(asof, complete)
    px = _rows(con, "SELECT date,code,open,high,low,close,vol,val,sign,chg FROM px WHERE date<=?", asof,
               ["date", "code", *_PX_NUM[:6], "sign", "chg"])
    dates = pd.Index(sorted(px.date.unique()), name="date")
    codes = pd.Index(sorted(px.code.unique()), name="code")
    w = {f: _wide(px, f, dates, codes) for f in _PX_NUM}
    sign = pd.DataFrame(np.full((len(dates), len(codes)), np.nan, dtype=object), index=dates, columns=codes)
    sign.values[dates.get_indexer(px.date), codes.get_indexer(px.code)] = px.sign.to_numpy(dtype=object)
    open_, high, low, close, chg = w["open"], w["high"], w["low"], w["close"], w["chg"]

    # --- adjusted returns (registrations/假設清單.md, change log item 10) -------------------
    act = _rows(con, "SELECT date,code,before,ref FROM actions WHERE date<=?", asof, ["date", "code", "before", "ref"])
    act = act[act.code.isin(codes) & act.date.isin(dates) & (act.before > 0) & (act.ref > 0)]
    act = act.assign(f=act.ref / act.before)
    fac = act.groupby(["date", "code"]).f.prod().unstack().reindex(index=dates, columns=codes)
    prev = close.ffill().shift(1)
    # Ordinary days: the exchange's change column measures from the right reference price.
    s = sign.values
    sgn = np.where(s == "+", 1.0, np.where(s == "-", -1.0, np.where(s == "", 0.0, np.nan)))
    base = close - pd.DataFrame(sgn, index=dates, columns=codes) * chg.fillna(0.0)
    # 'X' days (no comparable change; chg is never used): reference on record -> prev x factor;
    # none and gap within the limit -> prev (a halt); none and gap beyond -> today's open.
    isx = sign == "X"
    lim = pd.Series(np.where(dates < config.LIMIT_CHANGE, config.LIMIT_OLD, config.LIMIT_NEW), index=dates)
    within = (open_ / prev - 1.0).abs().le(lim + HALT_GAP_TOL, axis=0)
    base_x = (prev * fac).where(fac.notna(), prev.where(within, open_))
    base = base.where(~isx, base_x)
    unknown = isx & fac.isna() & ~within & prev.notna() & close.notna()   # tpex no-trade rows: 'X', no close
    ret = close / base - 1.0
    started = close.notna().cumsum() > 0
    adj = (1.0 + ret.fillna(0.0)).cumprod().where(started)      # carried through halts and delisting
    adj_open = open_ * (adj / close.ffill())
    traded = close.notna()

    # --- limit-up / limit-down closes -------------------------------------------------------
    thr = lim - config.LIMIT_TOL
    lu = ret.ge(thr, axis=0) & (close == high)
    ld = ret.le(-thr, axis=0) & (close == low)

    # --- universe ---------------------------------------------------------------------------
    common = np.array([bool(STOCK.match(c)) and not c.startswith("91") for c in codes])
    val20 = w["val"].rolling(20, min_periods=15).mean()
    univ = (val20 >= config.UNIV_VAL20) & (close >= config.UNIV_MIN_PRICE) & traded & common[None, :]

    # --- other tables -----------------------------------------------------------------------
    mbal = _wide(_rows(con, "SELECT date,code,mbal FROM margin WHERE date<=?", asof, ["date", "code", "mbal"]),
                 "mbal", dates, codes)
    dtv = _wide(_rows(con, "SELECT date,code,shares FROM dt WHERE date<=?", asof, ["date", "code", "shares"]),
                "shares", dates, codes)
    if market == "tpex":                     # the OTC database has no index or market margin
        twse = Path(config.TWSE_DB)
        if twse.exists():
            tcon = _open_ro(twse)
            try:
                t_asof, t_complete = asof, db.complete_through(tcon)
                if t_complete is not None and not provisional:     # never past what TWSE has complete
                    t_asof = t_complete if asof is None else min(asof, t_complete)
                idx, mkt_margin = _market_tables(tcon, t_asof, dates)
            finally:
                tcon.close()
        else:
            idx, mkt_margin = pd.DataFrame(index=dates), pd.DataFrame(index=dates)
    else:
        idx, mkt_margin = _market_tables(con, asof, dates)
    rev = pd.DataFrame.from_records(con.execute("SELECT code,ryear,rmonth,revenue FROM rev").fetchall(),
                                    columns=["code", "ryear", "rmonth", "revenue"])

    return Panel(market=market, dates=dates, codes=codes, open=open_, high=high, low=low, close=close,
                 vol=w["vol"], val=w["val"], sign=sign, chg=chg, ret=ret, adj=adj, adj_open=adj_open,
                 mbal=mbal, dtv=dtv, traded=traded, lu=lu, ld=ld, locked_up=lu & (high == low),
                 locked_dn=ld & (high == low), univ=univ, unknown_ref=unknown,
                 n_unknown_ref=int(unknown.values.sum()), idx=idx, mkt_margin=mkt_margin,
                 rev=_published(rev, asof), complete_through=complete, provisional=provisional)
