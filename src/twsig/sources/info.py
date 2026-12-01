"""Stock list (FinMind TaiwanStockInfo and TaiwanStockDelisting) kept in the `info` table."""
from . import revenue

INFO_DATASET = "TaiwanStockInfo"
DELISTING_DATASET = "TaiwanStockDelisting"
MARKET_TYPES = ("twse", "tpex")      # FinMind's `type` for listed and OTC rows ("emerging" is not kept)
DELISTED = "delisted"                # market tag of a delisted code the info dataset no longer lists


def url(dataset: str) -> str:
    return f"{revenue.FINMIND}?dataset={dataset}"


def _ordinary(code: str) -> bool:
    return bool(revenue.STOCK_CODE.match(code)) and not code.startswith("91")


def parse_info(payload: dict) -> "list[tuple[str, str, str, str]]":
    """(code, name, market, industry), one row per ordinary-stock code.

    FinMind returns one row per (stock, industry) and may repeat a stock; the first row wins.
    `market` is FinMind's `type`; emerging-market rows are dropped.
    """
    out, seen = [], set()
    for r in revenue._finmind_data(payload):
        code = str(r.get("stock_id", "")).strip()
        if code in seen or not _ordinary(code) or r.get("type") not in MARKET_TYPES:
            continue
        seen.add(code)
        out.append((code, r.get("stock_name"), r["type"], r.get("industry_category")))
    return out


def parse_delisting(payload: dict) -> "list[tuple[str, str, str]]":
    """(code, name, delisting date) per ordinary-stock code."""
    return [(str(r["stock_id"]).strip(), r.get("stock_name"), r.get("date"))
            for r in revenue._finmind_data(payload) if _ordinary(str(r.get("stock_id", "")).strip())]


def store(con, info, delisting, mark: str) -> int:
    """Write this database's part of the stock list and the monthly done-mark in one transaction.

    Kept: listed rows of the database's own market, and delisted codes that appear in its `px`.
    Existing rows are updated, never deleted, and an existing `delisted` date is never cleared.
    Returns the number of rows written.
    """
    from .. import db

    market = db.market(con)
    in_px = {c for (c,) in con.execute("SELECT DISTINCT code FROM px")}
    listed = {c: (n, m, i) for c, n, m, i in info if m == market}
    gone = {}
    for c, n, d in delisting:
        if c in in_px or c in listed:
            gone.setdefault(c, (n, d))
    try:
        con.execute("BEGIN")
        con.executemany("INSERT INTO info(code, name, market, industry) VALUES(?,?,?,?) "
                        "ON CONFLICT(code) DO UPDATE SET name=excluded.name, market=excluded.market, "
                        "industry=excluded.industry", [(c, *v) for c, v in listed.items()])
        for c, (n, d) in gone.items():
            con.execute("INSERT INTO info(code, name, market, industry, delisted) VALUES(?,?,?,NULL,?) "
                        "ON CONFLICT(code) DO UPDATE SET delisted=COALESCE(info.delisted, excluded.delisted)",
                        (c, n, DELISTED, d))
        total = len(listed) + len(gone)
        con.execute("INSERT OR REPLACE INTO done VALUES('info',?,?)", (mark, total))
        con.commit()
    except BaseException:
        con.rollback()
        raise
    return total
