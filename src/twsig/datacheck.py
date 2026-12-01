"""Data acceptance checks and the report reports/資料驗收.md (`python -m twsig check --market twse|tpex`).

The OTC (tpex) section never shows a return: only day counts, stock counts and the (date, code) of
price moves beyond the limit. `limit_violations` builds the panel with `panel._build`, which skips the
OTC firewall, and returns no return figures.
"""
from __future__ import annotations

import datetime
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

from twsig import config, db, panel, update
from twsig.update import BY_DAY_STAGES, SOURCES

# --- 0050 yearly total return published by the issuer ------------------------------------
# 元大投信, 元大台灣卓越50證券投資信託基金 簡式公開說明書 (printed 115-10-28 = 2026-10-28), page 2,
# 「最近十年度各年度基金報酬率」: fund NAV, full calendar year, distributions reinvested
# (source of the figures: SITCA). Linked from https://www.yuantaetfs.com/product/detail/0050/download
ISSUER_URL = "https://www.yuantafunds.com/fund/download/1066台灣卓越50-簡式公開說明書.pdf"
ISSUER_0050 = {2019: 0.3299, 2022: -0.2179, 2024: 0.4815}
ETF_TOL = 0.005
# A market-price figure for comparison: MoneyDJ's yearly return table for 0050 shows 48.64% for 2024.
PRICE_SOURCE_URL = "https://www.moneydj.com/etf/ea/et019000.djhtm?etfid=0050.TW"
PRICE_SOURCE_2024 = 0.4864
# Market-price returns (distributions included) for each year of ISSUER_0050; None = not found (2026-11-27).
# MoneyDJ's table only covers 2023-2025; Yuanta's and Yahoo's pages show trailing periods only; the one calendar-year
# table found for 2022 (etfinfo.tw, -20.82%) adds dividends back without reinvesting, which is not comparable.
# No year is ever back-computed from this project's own prices.
PRICE_0050 = {2019: None, 2022: None, 2024: PRICE_SOURCE_2024}

# --- TWSE moves beyond the limit, explained from the exchange's own ex-rights table -----------
# TWT49U for the day (https://www.twse.com.tw/rwd/zh/exRight/TWT49U?startDate=YYYYMMDD&endDate=YYYYMMDD
# &response=json), fetched 2026-11-26: the exchange's published limit-up price (漲停價格), the opening
# reference it is computed from (開盤競價基準) and the ex-rights reference price (除權息參考價). At run time
# the day's high and close are read from px and the reference from actions; the case counts as explained
# only if the close and high do not pass `limit_up`, the stored reference equals the one in actions, and
# the reference is below the opening base (which is why the adjusted return looks beyond the limit).
TWSE_LIMIT_CASES = {
    ("2007-06-29", "3058"): dict(limit_up=30.90, base=28.90, ref=27.81),
    ("2008-01-02", "3315"): dict(limit_up=57.20, base=53.50, ref=53.15),
    ("2009-10-15", "3514"): dict(limit_up=54.90, base=51.40, ref=49.58),
    ("2010-10-14", "1457"): dict(limit_up=12.75, base=11.95, ref=11.59),
    ("2021-01-13", "6224"): dict(limit_up=113.0, base=103.0, ref=101.05),
    ("2023-03-06", "8033"): dict(limit_up=62.30, base=56.70, ref=55.24),
    ("2026-07-13", "7610"): dict(limit_up=2425.0, base=2210.0, ref=2181.01),
    ("2026-09-02", "2464"): dict(limit_up=202.0, base=184.0, ref=182.30),
    ("2026-10-02", "6834"): dict(limit_up=131.0, base=119.5, ref=115.48),
}
PRICE_EPS = 1e-6           # prices are stored with two decimals
TWT49U_URL = "https://www.twse.com.tw/rwd/zh/exRight/TWT49U?startDate={d}&endDate={d}&response=json"
# --- TPEx moves beyond the limit, explained from non-price facts only (OTC firewall) -----------
# TPEx 除權息計算結果表 for the day (EXDAILYQ_URL), fetched 2026-11-27; only non-price fields were read:
# 權/息 (kind) = 除權 or 除權息 and 現金增資股數 > 0 (a cash capital increase subscribed at a set price). TPEx
# publishes the day's limit prices and 開始交易基準價 separately from the 除權息參考價; with a cash
# issue the two differ, and the adjusted return is measured from the 除權息參考價. At run time a case
# counts as explained only if actions has an exr row that day and the day's change column says 'X'.
# No OTC price was looked at: the mechanism is not verified with prices.
TPEX_LIMIT_CASES = {
    ("2009-12-10", "3553"): dict(kind="除權", cash_shares=4000000),
    ("2012-08-03", "3680"): dict(kind="除權息", cash_shares=6500000),
    ("2013-08-28", "4162"): dict(kind="除權", cash_shares=8000000),
    ("2014-07-07", "3360"): dict(kind="除權", cash_shares=20000000),
    ("2025-12-22", "4991"): dict(kind="除權", cash_shares=6000000),
    ("2026-10-27", "3691"): dict(kind="除權", cash_shares=10000000),
}
EXDAILYQ_URL = "https://www.tpex.org.tw/www/zh-tw/bulletin/exDailyQ?startDate={d}&endDate={d}&response=json"
LIMIT_CASES = {"twse": TWSE_LIMIT_CASES, "tpex": TPEX_LIMIT_CASES}

# --- TPEx's own count of listed (上櫃) companies: {year: (count at year end, new listings that year)} --
# 2006-2020: 櫃買中心 109 年度年鑑「歷年上櫃公司家數變動情形一覽表」(TPEX_FACTBOOK_URL), columns 新上櫃家數
# and 至年底上櫃公司合計. 2021-2025: 櫃買中心電子報 115 年 06 月「上櫃股票交易統計概要」(TPEX_EPAPER_URL),
# column 上櫃家數 (it gives 782 for 2020, the same as the yearbook); new listings not given there.
TPEX_FACTBOOK_URL = ("https://www.tpex.org.tw/storage/publish/factbook/109/03_4 上櫃公司家數變動情形一覽表 "
                     "Overview of Changes to TPEx Listing.doc")
TPEX_EPAPER_URL = "https://www.tpex.org.tw/epaper/monthly/202606/zh/statistical_1.html"
TPEX_OFFICIAL = {
    2006: (531, 41), 2007: (547, 42), 2008: (539, 26), 2009: (546, 25), 2010: (564, 27), 2011: (607, 51),
    2012: (638, 42), 2013: (658, 29), 2014: (685, 33), 2015: (712, 34), 2016: (732, 36), 2017: (744, 23),
    2018: (766, 31), 2019: (775, 20), 2020: (782, 19),
    2021: (788, None), 2022: (808, None), 2023: (816, None), 2024: (838, None), 2025: (874, None),
}

TITLES = {"twse": "## 上市（證交所）", "tpex": "## 上櫃（櫃買中心）"}
STAGE_NAMES = {"prices": "股價", "margin": "融資", "daytrade": "當沖"}
HEADER = """# 資料驗收

這份報告由程式產生：`python -m twsig check --market twse` 寫「上市」一節，`--market tpex` 寫「上櫃」一節，
重跑會更新自己那一節，不動另一節。這是檢查資料是否完整、正確的紀錄，不是投資建議。
"""


def _ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=60)


def _yesterday() -> str:
    return (datetime.date.fromisoformat(update.taipei_today()) - datetime.timedelta(days=1)).isoformat()


# --- checks -------------------------------------------------------------------------------

def coverage(con: sqlite3.Connection, end: str | None = None) -> pd.DataFrame:
    """Per by-day stage and year: trading days from the stage's first date up to `end` (default
    yesterday), days marked done, days done with at least one row, and the dates without data
    (not done, or done with zero rows)."""
    src = SOURCES[db.market(con)]
    end = end or _yesterday()
    tdays = [d for (d,) in con.execute("SELECT date FROM tdays WHERE date<=? ORDER BY date", (end,))]
    rows = []
    for stage in BY_DAY_STAGES:
        done = dict(con.execute("SELECT key, n FROM done WHERE stage=?", (stage,)).fetchall())
        days = [d for d in tdays if d >= src.FIRST[stage]]
        for year in sorted({int(d[:4]) for d in days}):
            ds = [d for d in days if int(d[:4]) == year]
            rows.append(dict(stage=stage, year=year, trading_days=len(ds), done=sum(d in done for d in ds),
                             with_data=sum((done.get(d) or 0) > 0 for d in ds),
                             missing=[d for d in ds if not (done.get(d) or 0) > 0]))
    return pd.DataFrame(rows, columns=["stage", "year", "trading_days", "done", "with_data", "missing"])


REV_FIRST_MONTH = "2007-01"    # first revenue month checked
REV_MIN_SHARE = 0.9            # a month below this share is listed as 待查 and counts as a problem


def revenue_coverage(con: sqlite3.Connection, end: str | None = None) -> pd.DataFrame:
    """Per revenue month from 2007-01 that is public by `end`: `traded` = ordinary-stock codes (universe
    code rule) with volume in the month it is published (the next calendar month, up to `end`) and
    `with_rev` = how many of them have that month's revenue. Months with no traded code are left out.
    Only code presence is read, never a price. Columns: month, traded, with_rev, share."""
    from twsig.signals.revenue import published_k
    from twsig.sources.revenue import STOCK_CODE

    end = end or _yesterday()
    ok = lambda c: bool(STOCK_CODE.match(c)) and not c.startswith("91")
    traded: dict = {}
    for m, c in con.execute("SELECT DISTINCT substr(date,1,7), code FROM px WHERE vol>0 AND date<=?", (end,)):
        if ok(c):
            traded.setdefault(m, set()).add(c)
    have: dict = {}
    for c, k in con.execute("SELECT code, ryear*12+rmonth-1 FROM rev"):
        have.setdefault(k, set()).add(c)
    first = int(REV_FIRST_MONTH[:4]) * 12 + int(REV_FIRST_MONTH[5:]) - 1
    rows = []
    for k in range(first, published_k(end) + 1):
        pub = k + 1                                   # the calendar month after the revenue month
        pm = f"{pub // 12}-{pub % 12 + 1:02d}"
        t = traded.get(pm, set())
        if t:
            n = len(t & have.get(k, set()))
            rows.append(dict(month=f"{k // 12}-{k % 12 + 1:02d}", traded=len(t), with_rev=n, share=n / len(t)))
    return pd.DataFrame(rows, columns=["month", "traded", "with_rev", "share"])


def last_trading_day(con: sqlite3.Connection, end: str) -> str | None:
    """The last date of the trading-day list on or before `end` (None: the list is empty)."""
    return con.execute("SELECT max(date) FROM tdays WHERE date<=?", (end,)).fetchone()[0]


def missing_index_days(con: sqlite3.Connection, end: str | None = None) -> list:
    """Trading days up to `end` that have prices but no total-return index row (config.TR_INDEX)."""
    end = end or _yesterday()
    return [d for (d,) in con.execute(
        "SELECT DISTINCT p.date FROM px p WHERE p.date<=? AND NOT EXISTS "
        "(SELECT 1 FROM idx i WHERE i.date=p.date AND i.name=?) ORDER BY p.date", (end, config.TR_INDEX))]


def stock_counts(con: sqlite3.Connection, end: str | None = None) -> pd.Series:
    """Number of common stocks (universe code rule) with at least one close in each year up to `end`."""
    end = end or _yesterday()
    rows = con.execute("SELECT DISTINCT substr(date,1,4), code FROM px WHERE close IS NOT NULL AND date<=?",
                       (end,)).fetchall()
    t = pd.DataFrame(rows, columns=["year", "code"])
    t = t[[bool(panel.STOCK.match(c)) and not c.startswith("91") for c in t.code]]
    out = t.groupby("year").code.nunique()
    out.index = out.index.astype(int)
    return out


def listing_days(con: sqlite3.Connection, codes) -> dict:
    """{code: its first five px dates} for codes whose first row comes after the database's first date
    (a listing we can see; before that the first row is only where the data starts)."""
    start = con.execute("SELECT min(date) FROM px").fetchone()[0]
    out = {}
    for c in codes:
        first = [d for (d,) in con.execute("SELECT date FROM px WHERE code=? ORDER BY date LIMIT 5", (c,))]
        if first and first[0] > start:
            out[c] = set(first)
    return out


def evidence(con: sqlite3.Connection, date: str, code: str) -> dict:
    """Non-price facts about `code` on `date`: its first px date, the kinds of actions rows that day,
    whether the day's change column is not an ordinary number ('X': text such as 除權息, an unsigned
    non-zero change, or no trade; it does not by itself prove an ex-rights day), and the last earlier day with a
    close plus the number of trading days in between without one. No price is read out."""
    listed = con.execute("SELECT min(date) FROM px WHERE code=?", (code,)).fetchone()[0]
    kinds = tuple(sorted({k for (k,) in con.execute(
        "SELECT kind FROM actions WHERE date=? AND code=?", (date, code))}))
    mark = con.execute("SELECT sign='X' FROM px WHERE date=? AND code=?", (date, code)).fetchone()
    prev = con.execute("SELECT max(date) FROM px WHERE code=? AND date<? AND close IS NOT NULL",
                       (code, date)).fetchone()[0]
    idle = 0 if prev is None else con.execute(
        "SELECT count(*) FROM tdays WHERE date>? AND date<?", (prev, date)).fetchone()[0]
    return dict(listed=listed, kinds=kinds, ex_mark=bool(mark and mark[0]), prev_traded=prev, idle_days=idle)


KIND_NAMES = {"exr": "除權息", "red": "減資恢復買賣", "par": "面額變更恢復買賣"}


def _facts(ev: dict) -> str:
    """The facts of `evidence` in words (dates and kinds only)."""
    out = [f"第一筆行情 {ev['listed']}"]
    if ev["kinds"]:
        out.append("資料庫當天有" + "、".join(KIND_NAMES.get(k, k) for k in ev["kinds"]) + "紀錄")
    else:
        out.append("資料庫當天沒有除權息、減資或面額變更紀錄")
    if ev["ex_mark"]:
        out.append(NOTNUM)
    if ev["prev_traded"] is None:
        out.append("之前沒有成交紀錄")
    elif ev["idle_days"]:
        out.append(f"前一個有成交的交易日是 {ev['prev_traded']}，中間有 {ev['idle_days']} 個交易日沒有成交")
    else:
        out.append(f"前一個有成交的交易日是 {ev['prev_traded']}（前一個交易日）")
    return "已知事實：" + "；".join(out) + "。"


def limit_violations(db_path: Path, asof: str | None = None) -> pd.DataFrame:
    """(date, code) in the universe whose adjusted return passes the day's limit + LIMIT_TOL.

    Columns date, code, first_five_days (one of the first five trading days after listing, when the
    exchange sets no limit). No return figures are returned.
    """
    con = _ro(db_path)
    try:
        P = panel._build(con, asof)
        lim = pd.Series(np.where(P.dates < config.LIMIT_CHANGE, config.LIMIT_OLD, config.LIMIT_NEW), index=P.dates)
        over = P.ret.abs().gt(lim + config.LIMIT_TOL, axis=0) & P.univ
        r, c = np.nonzero(over.values)
        dates, codes = list(P.dates[r]), list(P.codes[c])
        del P, over
        first = listing_days(con, sorted(set(codes)))
    finally:
        con.close()
    v = pd.DataFrame({"date": dates, "code": codes}, columns=["date", "code"])
    v["first_five_days"] = [d in first.get(c, ()) for d, c in zip(v.date, v.code)]
    return v.sort_values(["date", "code"]).reset_index(drop=True)


def _year_end(a: pd.Series, year: int) -> float:
    a = a[(a.index >= f"{year}-01-01") & (a.index <= f"{year}-12-31")].dropna()
    return a.iloc[-1] if len(a) else np.nan


def etf_years(P: panel.Panel, issuer: dict) -> pd.DataFrame:
    """0050's calendar-year adjusted return (last close of the year over the last close of the year
    before) against the issuer's figure; diff = data - issuer. Index: year."""
    a = P.adj[config.CORE_ETF]
    rows = {y: dict(data=_year_end(a, y) / _year_end(a, y - 1) - 1.0, issuer=r) for y, r in sorted(issuer.items())}
    out = pd.DataFrame.from_dict(rows, orient="index", columns=["data", "issuer"])
    out["diff"] = out.data - out.issuer
    return out


# --- report -------------------------------------------------------------------------------

def merge_section(text: str, market: str, section: str) -> str:
    """The report with `market`'s section replaced by `section`; the other market's section is kept."""
    parts, cur = {}, None
    for line in text.splitlines(keepends=True):
        if line.startswith("## "):
            cur = next((m for m, t in TITLES.items() if line.startswith(t[:5])), None)
            if cur:
                parts[cur] = ""
        if cur:
            parts[cur] += line
    parts[market] = section
    body = "\n".join(parts[m].rstrip("\n") + "\n" for m in TITLES if m in parts)
    return HEADER + "\n" + body


def _names(con) -> dict:
    return dict(con.execute("SELECT code, name FROM info").fetchall())


TDAYS_LAG = 7              # calendar days the trading-day list may end before the end of the check


def _tdays_problems(last: str | None, end: str) -> list:
    if last is None:
        return [f"no trading days up to {end}"]
    if (datetime.date.fromisoformat(end) - datetime.date.fromisoformat(last)).days > TDAYS_LAG:
        return [f"trading-day list ends {last}, more than {TDAYS_LAG} days before {end}"]
    return []


def _coverage_part(cov: pd.DataFrame, counts: pd.Series, market: str, end: str, last: str | None) -> list:
    src = SOURCES[market]
    starts = "、".join(f"{STAGE_NAMES[s]} {src.FIRST[s]}" for s in BY_DAY_STAGES)
    out = ["### 一、每天的資料有沒有缺", "",
           f"交易日清單來自 FinMind。每一項從它的第一天算起（{starts}），算到 {last or end}"
           f"（交易日清單裡 {end} 以前的最後一個交易日）。"
           "表中「有資料／交易日」的「有資料」是下載完成而且至少有一筆資料的天數；"
           "下載完成但一筆都沒有的日子也算缺漏。最後一欄是當年有成交的普通股檔數（四位數代號，不含 91 開頭）。", ""]
    if _tdays_problems(last, end) and last is not None:
        lag = (datetime.date.fromisoformat(end) - datetime.date.fromisoformat(last)).days
        out += [f"**交易日清單只到 {last}，比要檢查的 {end} 早了 {lag} 天；之後的日子沒有檢查。**"
                "交易日清單要先更新（`python -m twsig update`），這一項才算完整。", ""]
    if cov.empty:
        return out + ["資料庫裡沒有交易日清單，無法檢查。", ""]
    years = sorted(cov.year.unique())
    official = market == "tpex"
    extra = " 櫃買中心年底上櫃家數 | 上年底加當年新上櫃 |" if official else ""
    out += ["| 年 | " + " | ".join(STAGE_NAMES[s] for s in BY_DAY_STAGES) + " | 普通股檔數 |" + extra,
            "|---|" + "---|" * (len(BY_DAY_STAGES) + 1 + 2 * official)]
    for y in years:
        cells = []
        for s in BY_DAY_STAGES:
            r = cov[(cov.stage == s) & (cov.year == y)]
            cells.append("—" if r.empty else f"{int(r.with_data.iloc[0])}／{int(r.trading_days.iloc[0])}")
        row = f"| {y} | " + " | ".join(cells) + f" | {int(counts.get(y, 0))} |"
        if official:
            row += " " + " | ".join(_official_cells(y)) + " |"
        out.append(row)
    out.append("")
    if official:
        out += _official_notes(counts)
    missing = {s: sum(cov[cov.stage == s].missing, []) for s in BY_DAY_STAGES}
    if not any(missing.values()):
        out.append("**缺漏日期：沒有。**")
    else:
        out.append("**缺漏日期：**")
        out.append("")
        for s, ds in missing.items():
            if ds:
                out.append(f"- {STAGE_NAMES[s]}（{len(ds)} 天）：" + "、".join(ds))
    return out + [""]


def _official_cells(year: int) -> list:
    """[TPEx's year-end count, previous year-end + new listings that year] ('未查到' / '—' when unknown)."""
    end, new = TPEX_OFFICIAL.get(year, (None, None))
    prev = TPEX_OFFICIAL.get(year - 1, (None, None))[0]
    return ["未查到" if end is None else str(end), "—" if prev is None or new is None else str(prev + new)]


def _official_notes(counts: pd.Series) -> list:
    """Sources of TPEX_OFFICIAL and, per year, whether our count lies between TPEx's year-end count and
    the previous year-end plus new listings (or, without new listings, is at least the year-end count)."""
    inside, outside, above = [], [], []
    for y, (end, new) in sorted(TPEX_OFFICIAL.items()):
        if y not in counts.index:
            continue
        ours, prev = int(counts[y]), TPEX_OFFICIAL.get(y - 1, (None, None))[0]
        if prev is not None and new is not None:
            (inside if end <= ours <= prev + new else outside).append(y)
        elif ours >= end:
            above.append(y)
        else:
            outside.append(y)
    span = lambda ys: f"{ys[0]}～{ys[-1]}" if len(ys) > 1 and ys[-1] - ys[0] == len(ys) - 1 else "、".join(map(str, ys))
    out = [f"- 「櫃買中心年底上櫃家數」2006～2020 年取自櫃買中心 109 年度年鑑「歷年上櫃公司家數變動情形一覽表」"
           f"（{TPEX_FACTBOOK_URL}），2021～2025 年取自櫃買中心電子報 115 年 6 月「上櫃股票交易統計概要」的上櫃家數"
           f"（{TPEX_EPAPER_URL}；兩份資料的 2020 年都是 782 家）。"
           f"{max(TPEX_OFFICIAL) + 1} 年以後的官方年底家數還沒查到，寫「未查到」。",
           "- 「上年底加當年新上櫃」是上一年底的家數加上當年新上櫃的家數（同一份年鑑），也就是當年最多可能有幾家公司在櫃買中心交易；"
           "2021 年以後的電子報沒有新上櫃家數，寫「—」。",
           "- 我們的「普通股檔數」是當年**任何一天**有成交的四位數代號，年中下櫃或改到上市市場交易的公司也算在內，"
           "所以應該不少於年底家數、不多於「上年底加當年新上櫃」。"]
    if inside:
        out.append(f"- {span(inside)} 年，我們的檔數都落在這兩個數字之間（含兩端）。")
    if above:
        out.append(f"- {span(above)} 年只有年底家數可比，我們的檔數不少於年底家數。")
    if outside:
        out.append(f"- **{'、'.join(map(str, outside))} 年不在預期範圍內，要查原因。**")
    return out + [""]


def _revenue_part(rc: pd.DataFrame) -> tuple:
    """(lines, problems): per-year summary and every month under REV_MIN_SHARE."""
    out = ["### 四、月營收涵蓋", "",
           "白話：每個月公布的營收，有幾成的股票在資料庫裡找得到。", "",
           f"每個營收月份（{REV_FIRST_MONTH} 起，到公布日已過的最後一個月），看「公布月份有成交的普通股代號」"
           "當中，有多少檔在資料庫裡有該月營收。只看代號有沒有出現，不看價格。"
           f"低於 {REV_MIN_SHARE * 100:.0f}% 的月份列為待查，並計入問題。", ""]
    if rc.empty:
        return out + ["沒有可檢查的月份。", ""], []
    low = rc[rc.share < REV_MIN_SHARE]
    out += ["| 年 | 月數 | 最低涵蓋率 | 最低的月份 | 低於門檻的月數 |", "|---|---|---|---|---|"]
    for y, g in rc.groupby(rc.month.str[:4]):
        w = g.loc[g.share.idxmin()]
        out.append(f"| {y} | {len(g)} | {w.share * 100:.1f}% | {w.month} | {int((g.share < REV_MIN_SHARE).sum())} |")
    out.append("")
    if low.empty:
        out += [f"**每個月份都在 {REV_MIN_SHARE * 100:.0f}% 以上。**", ""]
    else:
        out += [f"**待查月份（{len(low)} 個）：**", ""]
        out += [f"- {r.month}：{int(r.with_rev)}／{int(r.traded)}（{r.share * 100:.1f}%）" for r in low.itertuples()]
        out.append("")
    return out, [f"revenue coverage {r.month}: {int(r.with_rev)}/{int(r.traded)}" for r in low.itertuples()]


def _index_part(missing: list) -> list:
    if not missing:
        return [f"**報酬指數：**每個有股價的交易日都有「{config.TR_INDEX}」。", ""]
    return [f"**報酬指數：**有股價、卻沒有「{config.TR_INDEX}」的交易日（{len(missing)} 天）：" + "、".join(missing)
            + "。大盤的訊號和波段的比較都用這個指數，缺一天就會算錯，要補齊。", ""]


def _etf_part(e: pd.DataFrame) -> list:
    out = ["### 二、0050 每年的報酬和發行公司公布的數字", "",
           "用這份資料算出的 0050 每年含息報酬（還原收盤價），和元大投信公布的年度報酬相比。"
           f"差距在 {ETF_TOL * 100:.1f} 個百分點以內算相符。", "",
           "| 年 | 這份資料（收盤價，含息） | 元大投信公布（淨值，含息） | 差距（百分點） | 相符 | 市價含息（MoneyDJ） | 和這份資料的差距（百分點） |",
           "|---|---|---|---|---|---|---|"]
    for y, r in e.iterrows():
        ok = "是" if abs(r["diff"]) <= ETF_TOL else "**否**"
        price = PRICE_0050.get(y)
        pcells = "未查到 | —" if price is None else f"{price * 100:.2f}% | {(r.data - price) * 100:+.2f}"
        out.append(f"| {y} | {r.data * 100:.2f}% | {r.issuer * 100:.2f}% | {r['diff'] * 100:+.2f} | {ok} | {pcells} |")
    n_bad = int((e["diff"].abs() > ETF_TOL).sum())
    out += ["",
            f"- 發行公司數字的出處：元大投信《元大台灣卓越50證券投資信託基金 簡式公開說明書》"
            f"（刊印日期 115 年 10 月 28 日）第 2 頁「最近十年度各年度基金報酬率」，{ISSUER_URL}。"
            "該表的說明：以基金淨值計算完整曆年報酬，收益分配假設再投入。",
            "- 兩者算法不同：發行公司用的是基金**淨值**，這裡用的是交易所的**收盤價**。"
            "年底的收盤價和淨值常有一點差距（溢價或折價），這是年度報酬差零點幾個百分點的可能原因，這裡沒有另外查證。",
            _price_source_line(e),
            "- 「市價含息」欄是和本專案資料無關的來源列出的市價報酬；2019 與 2022 年「未查到」："
            "MoneyDJ 的年度表只有 2023～2025 年，元大投信與 Yahoo 股市的頁面只列近一年、近三年這類期間報酬，"
            "沒有逐年的市價含息報酬。沒有用本專案自己的股價回推，缺的年度就是缺。"
            "（另有 etfinfo.tw 列 2022 年 -20.82%，但它把配息直接加回、不假設再投入，算法不同，沒有放進表裡。）"]
    if n_bad:
        out.append(f"- **有 {n_bad} 年的差距超過 {ETF_TOL * 100:.1f} 個百分點**，已照實列出，沒有調整任何數字。")
    return out + [""]


def _price_source_line(e: pd.DataFrame) -> str:
    head = f"- 表中「市價含息」欄的出處：MoneyDJ，{PRICE_SOURCE_URL}（2024 年的數字只在表中列出）"
    if 2024 not in e.index or not np.isfinite(e.loc[2024, "data"]):
        return head + "；這份資料沒有算出 2024 年，無法比較。"
    data = e.loc[2024, "data"]
    if abs(data - PRICE_SOURCE_2024) <= 1e-4:
        return head + "，和這份資料一致。"
    return head + f"，和這份資料不一致（這份資料是 {data * 100:.2f}%）。"


def _reason(con, market: str, date: str, code: str, first_five: bool) -> tuple:
    """(explained, text). A stored case is explained only if the database still agrees with it."""
    if first_five:
        return True, "新掛牌的前五個交易日，交易所不設漲跌幅限制。"
    x = LIMIT_CASES[market].get((date, code))
    if x is None:
        if market == "tpex":
            return False, "**尚未查明。**" + _facts(evidence(con, date, code))
        return False, "**尚未查明。**"
    if market == "tpex":
        return _tpex_reason(con, date, code, x)
    url = TWT49U_URL.format(d=date.replace("-", ""))
    row = con.execute("SELECT high, close FROM px WHERE date=? AND code=?", (date, code)).fetchone()
    refs = [r for (r,) in con.execute("SELECT ref FROM actions WHERE date=? AND code=? AND kind='exr'", (date, code))]
    high, close = row if row else (None, None)
    ref = refs[0] if len(refs) == 1 else None
    bad = []
    if close is None or close > x["limit_up"] + PRICE_EPS or (high is not None and high > x["limit_up"] + PRICE_EPS):
        bad.append("收盤或最高超過交易所公布的漲停價")
    if ref is None or abs(ref - x["ref"]) > PRICE_EPS:
        bad.append(f"資料庫的除權息參考價（{'沒有' if ref is None else f'{ref:g} 元'}）和記錄的 {x['ref']:g} 元不同")
    if not x["ref"] < x["base"]:
        bad.append("記錄的參考價不低於開盤競價基準")
    src = f"（[證交所除權息表]({url})）"
    if bad:
        return False, "**不符：**" + "；".join(bad) + "。" + src
    return True, (f"除權息日。證交所當天公告的漲停價是 {x['limit_up']:g} 元（從開盤競價基準 {x['base']:g} 元算）；"
                  f"當天最高 {high:g} 元、收盤 {close:g} 元（證交所每日收盤行情，取自本資料庫），都沒有超過。"
                  f"還原報酬從比較低的除權息參考價 {ref:g} 元算起，所以看起來超過上限。{src}")


NOTNUM = "當天行情的漲跌欄不是一般的漲跌數字（櫃買中心在除權息等日子以文字標示，沒有成交時也是如此）"


def _tpex_reason(con, date: str, code: str, x: dict) -> tuple:
    """A stored OTC case, checked against non-price facts only. The ex-rights day rests on TPEx's table
    (recorded cash_shares) and the exr row in actions; the 'X' change column is supporting only. No OTC
    price is read."""
    ev = evidence(con, date, code)
    bad = []
    if "exr" not in ev["kinds"]:
        bad.append("資料庫當天沒有除權息紀錄")
    if not ev["ex_mark"]:
        bad.append("當天行情的漲跌欄是一般的漲跌數字")
    src = f"（[櫃買中心除權息計算結果表]({EXDAILYQ_URL.format(d=date.replace('-', '/'))})）"
    if bad:
        return False, "**不符：**" + "；".join(bad) + "。" + src
    return True, (f"櫃買中心除權息計算結果表當天列有這一筆：{x['kind']}，同時辦理現金增資 {x['cash_shares']:,} 股"
                  "（表中的「現金增資股數」）；資料庫也有這天的除權息紀錄。"
                  f"旁證：{NOTNUM}。見表後「除權日加現金增資」的說明。" + src)


TPEX_GROUP_NOTES = [
    "**除權日加現金增資**（上表註明這個原因的各筆）：櫃買中心的除權息計算結果表在「除權息參考價」之外，"
    "另外列出當天的漲停價、跌停價、「開始交易基準價」和不含現金增資的「減除股利參考價」。"
    "有現金增資時，除權息參考價把現金增資的認購價和配股率算進去，所以和另外幾個基準不同；"
    "這份資料的還原報酬從除權息參考價算起，當天的漲跌幅限制卻是從開始交易基準價算，所以看起來超過上限。"
    "這個原因只能解釋「看起來漲太多」的情形：現金增資的認購價低於市價時，除權息參考價會比較低，從它算起的漲幅就比較大。"
    "這幾筆是漲還是跌，屬於價格的事實；這份報告對上櫃照設計只列日期、代號和原因，所以方向沒有檢查。"
    "（櫃買中心規定漲跌幅從哪個基準算的條文，這次沒有查到原文；這是依上市市場的同樣規定和這張表的欄位推斷。）"
    "本報告上市一節的 9 筆也是除權息參考價低於漲跌幅基準的情形，已用交易所公布的價格逐筆證實。"
    "**上櫃的這幾筆沒有用任何價格驗證**，只依非價格的證據歸類：櫃買中心除權息計算結果表的這一筆和它的現金增資股數，以及資料庫的除權息紀錄；漲跌欄不是一般數字只是旁證。"
    "現金增資股數是 2026-11-27 從櫃買中心的表讀出、記在程式裡的，執行檢查時不會重新讀取。",
    "**2008 年以前尚未查明的各筆**：櫃買中心 2008 年以前的舊除權息表（exDailyQHis）只有價格欄和查詢連結，沒有現金增資的欄位，"
    "所以無法只用非價格的證據確認原因。表中列出的是已知事實，沒有推測原因。",
]


def _limit_part(con, v: pd.DataFrame, names: dict, market: str, asof: str | None) -> tuple:
    """(lines, problems): problems name every row not explained and every stored case not found."""
    cut = f"資料截至 {asof}" if asof else "全部資料"
    out = ["### 三、漲跌幅超過上限的紀錄", "",
           "在股票範圍內（20 日平均成交金額 3,000 萬元以上、股價 10 元以上、當天有成交的普通股），"
           "還原報酬（把除權息算進去的當天漲跌）超過當天漲跌幅上限（2015-06-01 以前 7%，之後 10%）再加 0.6 個百分點的紀錄。"
           f"{cut}，共 {len(v)} 筆。每一筆都要有原因。"
           + ("上櫃的這項比較只在程式內部進行，表中只列日期、代號和原因，不列漲跌的大小。" if market == "tpex" else ""), ""]
    problems = []
    if v.empty:
        out += ["沒有這種紀錄。", ""]
    else:
        out += ["| 日期 | 代號 | 名稱 | 掛牌後前五個交易日 | 原因 |", "|---|---|---|---|---|"]
        for r in v.itertuples():
            ok, why = _reason(con, market, r.date, r.code, bool(r.first_five_days))
            if not ok:
                problems.append(f"{r.date} {r.code}: {'not explained' if '尚未查明' in why else 'stored reason does not match the data'}")
            out.append(f"| {r.date} | {r.code} | {names.get(r.code) or ''} | {'是' if r.first_five_days else '否'} | {why} |")
        out.append("")
        out.append(f"**{len(v)} 筆都有原因。**" if not problems else f"**有 {len(problems)} 筆尚未查明或不符。**")
        out.append("")
        if market == "tpex":
            if any(k in LIMIT_CASES["tpex"] for k in zip(v.date, v.code)):
                out += [TPEX_GROUP_NOTES[0], ""]
            if any(p.endswith("not explained") and p[:4] < "2008" for p in problems):
                out += [TPEX_GROUP_NOTES[1], ""]
    found = set(zip(v.date, v.code))
    stale = sorted(k for k in LIMIT_CASES[market] if k not in found and (asof is None or k[0] <= asof))
    if stale:
        out += ["**已記錄、但這次沒有找到的紀錄**（資料可能被更正或重新下載，記錄的原因要重新確認）：", ""]
        out += [f"- {d} {c}" for d, c in stale]
        out.append("")
        problems += [f"{d} {c}: stored case not found among the violations" for d, c in stale]
    return out, problems


def section(market: str, db_path: Path, asof: str | None, end: str, etf: bool = True) -> tuple:
    """(text, problems) for `market`'s section."""
    v = limit_violations(db_path, asof)
    con = _ro(db_path)
    try:
        if db.market(con) != market:
            raise ValueError(f"{db_path} is not a {market} database")
        cov, counts, names = coverage(con, end), stock_counts(con, end), _names(con)
        last = last_trading_day(con, end)
        no_index = missing_index_days(con, end) if market == "twse" else []
        limit_lines, limit_problems = _limit_part(con, v, names, market, asof)
        rev_lines, rev_problems = _revenue_part(revenue_coverage(con, end))
    finally:
        con.close()
    problems = _tdays_problems(last, end) + [f"index: no {config.TR_INDEX} row on {d}" for d in no_index]
    problems += limit_problems + rev_problems
    problems += [f"{r.stage}: no data on {d}" for r in cov.itertuples() for d in r.missing]
    lines = [TITLES[market], "",
             f"資料庫：`{Path(db_path).name}`。檢查日期：{update.taipei_today()}。", ""]
    lines += _coverage_part(cov, counts, market, end, last)
    if market == "twse":
        lines += _index_part(no_index)
    if market == "twse" and etf:
        lines += _etf_part(etf_years(panel.load_panel(db_path, asof=asof), ISSUER_0050))
    else:
        lines += ["### 二、報酬", "",
                  "這份上櫃報告照設計不顯示任何報酬：第三項檢查漲跌幅時，當天還原後的漲跌只在程式內部和上限比較，"
                  "大小不顯示也不存下。報告只列天數、檔數，以及哪些日子的哪些股票超出漲跌幅上限（日期、代號和原因）。"
                  "上櫃的四項檢驗結果在 `reports/上櫃檢驗結果.md`。", ""]
    lines += limit_lines + rev_lines
    return "\n".join(lines), problems


def run_check(market: str, db_path: Path, report_path: Path, asof: str | None = None,
              end: str | None = None, etf: bool = True) -> list:
    """Write `market`'s section of the acceptance report, keeping the other market's section.

    `asof` cuts the limit check (default None: all data). The report is always written in full.
    Returns the problems (a trading-day list ending early, trading days without the total-return
    index (twse), unexplained or mismatching rows, stored cases no longer found); empty when
    everything is in order. `etf=False` skips the 0050 part (tests).
    """
    end = end or _yesterday()
    text, problems = section(market, db_path, asof, end, etf)
    report_path = Path(report_path)
    old = report_path.read_text(encoding="utf-8") if report_path.exists() else ""
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(merge_section(old, market, text), encoding="utf-8")
    return problems
