# 台股訊號工具（專案一之一）：資料與研究函式庫 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 建立可每日更新的上市與上櫃資料庫，以及一套有測試的研究函式庫，並用它重現試作階段已登記的檢驗結果。

**Architecture:** 一個 Python 套件 `twsig`。資料層把交易所公開報表存進本機 SQLite（上市 `data/tw.db`、上櫃 `data/tpex.db`，兩者同一套資料表）。`panel` 把資料庫讀成寬表並算出還原價、漲跌停與股票範圍；`signals` 是「到某一天為止的資料 → 那一天的狀態」的純函式；`studies` 用這些函式重跑登記過的檢驗，和試作的數字對照。

**Tech Stack:** Python 3.9、pandas 2.0.0、numpy 1.24.2、pytest；HTTP 與 SQLite 只用標準函式庫。

**Spec:** `docs/2026-11-26-台股訊號工具-design.md`。定義的原始出處在 `spike/`（`假設清單.md`、`餘波假設.md`、`波段假設.md`、`lab.py`、`tests.py`、`aftershock.py`、`swing.py`、`download.py`、`download_rev.py`）。試作程式只當對照答案，不 import。

**這份計畫不包含**（留給第二份計畫）：完整資金回測、六個登記問題、上櫃驗證的計算、趨勢規則、分兩批賣出與買回、規則檔、每日狀態輸出、通知紀錄、注意股與處置股公告。

**執行前提：** 專案根目錄就是放著 `docs/` 與 `spike/` 的那個資料夾（使用者選定的專案資料夾），`spike/data/tw.db` 在裡面。所有路徑都相對於這個根目錄。

## Global Constraints

- 只用免費資料來源。對同一主機的請求間隔：證交所與櫃買中心 ≥ 1.7 秒，FinMind ≥ 12.5 秒。
- 所有下載可重複執行、中斷後可接續；同一天的資料列與完成記號在同一個交易內寫入。
- 已下市股票保留在資料裡。
- 任何訊號在日期 t 的值只能用 t 當天收盤前已公布的資料。月營收自每月 11 日起才視為上月已公布。
- 成本：手續費 0.1425%（買賣各一次），個股賣出證交稅 0.3%，ETF 賣出證交稅 0.1%。來回成本 0.585%。
- 漲跌幅上限：2015-06-01 以前 7%，當天起 10%。漲跌停判定容許 0.6 個百分點。
- 股票範圍：代號符合 `^[1-9]\d{3}$` 且不以 `91` 開頭；20 日平均成交金額 ≥ 3,000 萬元（至少 15 日有資料）；收盤價 ≥ 10 元；當日有成交。
- 樣本：調整 2007-01-01 至 2018-12-31；驗證 2019-01-01 至 2026-11-20。重現時資料截到 2026-11-24。
- **上櫃防火牆**：`registrations/上櫃檢驗登記.md` 不存在時，任何程式都不得輸出上櫃股票的報酬數字。這份計畫內不建立該檔。
- 給使用者看的報告用繁體中文白話；程式的識別字與註解用英文。
- 每個 Task 結束時 `pytest -q` 全綠才能 commit。

## Review Focus

1. **當天資料還沒公布就執行更新。** 證交所回「沒有符合條件的資料」時，近 7 個日曆天內的日期不能被記成已完成，否則那天永遠是空的。（Task 3）
2. **月營收兩個來源單位不同。** FinMind 是元，交易所開放資料是千元；混用會讓「創高比」錯 1000 倍。（Task 4）
3. **下載中斷。** 一天的資料寫到一半被中斷，重跑後不能留下半天的資料卻標成完成。（Task 3）
4. **櫃買中心的漲跌欄是文字。** 除權息日顯示「除息」「除權」，必須轉成「不比價」而不是 0 或當掉。（Task 5）
5. **停牌很久之後恢復交易、或中途下市的股票。** 還原價不能出現假的暴漲暴跌，下市後價格維持最後成交價。（Task 6）

## File Structure

```
pyproject.toml              套件設定、pytest 設定
.gitignore                  data/、.venv/、*.db、spike/data/、.superpowers/
registrations/              登記檔（從 spike/ 複製的四份假設檔，之後的登記也放這裡）
src/twsig/
  config.py                 常數（成本、上限、範圍門檻、樣本期間、路徑）
  db.py                     資料表定義、連線、完成記號
  fetch.py                  有間隔與退避的 JSON 下載器
  sources/twse.py           證交所報表的解析函式與網址
  sources/tpex.py           櫃買中心報表的解析函式與網址
  sources/revenue.py        FinMind（歷史、交易日）與開放資料（最新月）的月營收
  update.py                 依完成記號補資料的流程
  panel.py                  讀庫成寬表、還原價、漲跌停、股票範圍、上櫃防火牆
  stats.py                  分群 t 值、通過判定、事件工具、進場價與超額報酬
  signals/revenue.py        營收創高比與公布時點
  signals/crowd.py          飆股事件與擁擠分數
  signals/shock.py          急跌通知、起漲日、200 日線狀態
  signals/exitline.py       賣出線（回落 15%、25%、季線）
  signals/washout.py        崩跌後融資洗出或重新堆高
  studies/events.py         假設一、二、三的重現
  studies/rebound.py        起漲日與漲停個股的重現
  studies/swing.py          波段一、二、三的重現
  studies/descriptive.py    附錄兩項描述統計
  datacheck.py              資料驗收
  __main__.py               指令：update、check、reproduce
tests/
  helpers.py                建立小型測試資料庫、偷看未來的檢查
  fixtures/                 錄下來的報表回應（各一天，裁剪過）
  targets.py                試作的對照數字
  test_*.py
```

---

### Task 1: 專案骨架與接手既有資料

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `src/twsig/__init__.py`, `src/twsig/config.py`, `tests/test_config.py`
- Create: `registrations/`（複製 `spike/假設清單.md`、`spike/新聞假設.md`、`spike/餘波假設.md`、`spike/波段假設.md`）

**Interfaces:**
- Produces: `twsig.config` 的常數：
  `FEE=0.001425`, `TAX_STOCK=0.003`, `TAX_ETF=0.001`, `COST_ROUNDTRIP=0.00585`, `LIMIT_CHANGE="2015-06-01"`, `LIMIT_OLD=0.07`, `LIMIT_NEW=0.10`, `LIMIT_TOL=0.006`, `UNIV_VAL20=3e7`, `UNIV_MIN_PRICE=10.0`, `DESIGN=("2007-01-01","2018-12-31")`, `HOLDOUT=("2019-01-01","2026-11-20")`, `SPIKE_ASOF="2026-11-24"`, `REV_PUBLISH_DAY=11`, `TR_INDEX="發行量加權股價報酬指數"`, `PX_INDEX="發行量加權股價指數"`, `CORE_ETF="0050"`, `ROOT`（專案根目錄的 `Path`）, `TWSE_DB=ROOT/"data/tw.db"`, `TPEX_DB=ROOT/"data/tpex.db"`, `OTC_REGISTRATION=ROOT/"registrations/上櫃檢驗登記.md"`。

- [ ] **Step 1:** 在專案根目錄 `git init`。建立 `.venv`（`python3 -m venv .venv`），安裝 `pandas==2.0.0 numpy==1.24.2 pytest`。`pyproject.toml`：套件在 `src/twsig`，`requires-python=">=3.9"`，pytest 設 `pythonpath=["src"]`、`testpaths=["tests"]`、標記 `seed: needs data/tw.db`。
- [ ] **Step 2: 寫測試** `tests/test_config.py`

```python
from twsig import config as c
def test_costs():
    assert abs(c.FEE * 2 + c.TAX_STOCK - c.COST_ROUNDTRIP) < 1e-12
    assert c.COST_ROUNDTRIP == 0.00585
def test_paths():
    assert c.TWSE_DB.name == "tw.db" and c.TPEX_DB.name == "tpex.db"
    assert (c.ROOT / "pyproject.toml").exists()
```

- [ ] **Step 3:** 執行 `pytest -q`，預期失敗（沒有 `twsig.config`）。寫 `config.py`，再跑到通過。
- [ ] **Step 4: 接手既有上市資料。** 執行 `sqlite3 spike/data/tw.db "PRAGMA wal_checkpoint(TRUNCATE)"`，再把 `spike/data/tw.db` 複製到 `data/tw.db`。確認：`sqlite3 data/tw.db "select count(*) from tdays"` 印出 `5134`。
- [ ] **Step 5:** 複製四份登記檔到 `registrations/`。Commit（`spike/` 的 `.md` 與 `.py` 一併納入版本控制當紀錄，`spike/data/` 不納入）。

---

### Task 2: 資料庫與下載器

**Files:**
- Create: `src/twsig/db.py`, `src/twsig/fetch.py`, `tests/test_db.py`, `tests/test_fetch.py`

**Interfaces:**
- Produces:
  - `db.connect(path: Path, market: str) -> sqlite3.Connection`：建立缺少的資料表（定義逐字取自 `spike/download.py:17-32` 與 `spike/download_rev.py:13-18`，另加 `meta(key TEXT PRIMARY KEY, value TEXT)`），並寫入 `meta('market', market)`。`market` 只能是 `"twse"` 或 `"tpex"`；資料庫已有不同的 market 時丟 `ValueError`。
  - `db.market(con) -> str`
  - `db.is_done(con, stage: str, key: str) -> bool`
  - `db.save_day(con, stage: str, key: str, inserts: list[tuple[str, list[tuple]]], mark: bool) -> None`：在同一個交易內執行每個 `(INSERT OR REPLACE 語句, 資料列)`，`mark` 為真時寫完成記號（n 為第一組資料列的筆數）。
  - `fetch.Fetcher(pause: float, transport=None, sleep=time.sleep, clock=time.time)`；`Fetcher.get_json(url: str) -> dict`；失敗時依 `min(900, 20 * 2 ** min(fails, 6))` 秒退避，連續 12 次失敗丟 `fetch.FetchError`。`transport(url) -> str` 預設用 `urllib`，User-Agent `"Mozilla/5.0 (research-client)"`，逾時 40 秒。

- [ ] **Step 1: 寫測試**

```python
# tests/test_db.py
def test_connect_creates_schema_and_market(tmp_path):
    con = db.connect(tmp_path / "a.db", "twse")
    names = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    assert {"px","idx","margin","margin_mkt","inst","dt","actions","rev","info","done","tdays","meta"} <= names
    assert db.market(con) == "twse"
def test_market_mismatch(tmp_path):
    db.connect(tmp_path / "a.db", "twse").close()
    with pytest.raises(ValueError): db.connect(tmp_path / "a.db", "tpex")
def test_save_day_is_atomic(tmp_path):
    con = db.connect(tmp_path / "a.db", "twse")
    bad = [("INSERT OR REPLACE INTO dt VALUES(?,?,?)", [("2026-11-20","2327",1)]),
           ("INSERT OR REPLACE INTO nosuch VALUES(?)", [(1,)])]
    with pytest.raises(sqlite3.Error): db.save_day(con, "daytrade", "2026-11-20", bad, mark=True)
    assert con.execute("select count(*) from dt").fetchone()[0] == 0
    assert not db.is_done(con, "daytrade", "2026-11-20")

# tests/test_fetch.py
def test_paces_requests():
    t = [0.0]; slept = []
    f = Fetcher(1.7, transport=lambda u: "{}", sleep=lambda s: (slept.append(s), t.__setitem__(0, t[0] + s)), clock=lambda: t[0])
    f.get_json("u"); f.get_json("u")
    assert slept == [pytest.approx(1.7)]
def test_backoff_then_success():
    calls = iter([OSError("x"), OSError("x"), '{"a": 1}']); slept = []
    def tr(u):
        v = next(calls)
        if isinstance(v, Exception): raise v
        return v
    f = Fetcher(0, transport=tr, sleep=slept.append, clock=lambda: 0.0)
    assert f.get_json("u") == {"a": 1} and slept == [40, 80]
def test_gives_up_after_12():
    f = Fetcher(0, transport=lambda u: (_ for _ in ()).throw(OSError("x")), sleep=lambda s: None, clock=lambda: 0.0)
    with pytest.raises(FetchError): f.get_json("u")
```

- [ ] **Step 2:** 跑測試確認失敗；實作 `db.py`、`fetch.py`；跑到通過。
- [ ] **Step 3:** 對接手的資料庫執行一次 `db.connect(config.TWSE_DB, "twse")`，確認 `meta` 有 `market=twse`。Commit。

---

### Task 3: 證交所資料來源與每日更新

**Files:**
- Create: `src/twsig/sources/twse.py`, `src/twsig/update.py`, `src/twsig/__main__.py`, `tests/helpers.py`, `tests/test_twse.py`, `tests/test_update.py`
- Create: `tests/fixtures/twse_MI_INDEX_20261120.json`, `twse_MI_MARGN_20261120.json`, `twse_TWTB4U_20261120.json`, `twse_TWT49U_202607.json`, `twse_TWTB8U_2025.json`, `twse_nodata.json`

**Interfaces:**
- Consumes: `db.*`, `fetch.Fetcher`
- Produces（解析邏輯逐段對照 `spike/download.py:39-48, 108-239`）：
  - `twse.num(s, cast=float)`, `twse.roc_to_iso(s: str) -> str`
  - `twse.is_no_data(payload: dict) -> bool`（`stat` 含「沒有符合」「查詢日期」「No Data」「請重新查詢」之一）
  - `twse.parse_prices(day, payload) -> tuple[list[tuple], list[tuple]]`（px 列、idx 列）
  - `twse.parse_margin(day, payload) -> tuple[list[tuple], list[tuple]]`（margin 列、margin_mkt 列）
  - `twse.parse_daytrade(day, payload) -> list[tuple]`
  - `twse.parse_actions(kind, payload) -> list[tuple]`（kind 為 `exr`、`red`、`par`）
  - `twse.URLS: dict[str, Callable[..., str]]`（網址樣式同試作）
  - `update.run(db_path: Path, end: str | None = None, fetcher: Fetcher | None = None, today: str | None = None) -> dict[str, int]`：依資料庫的 market 選來源；每個階段（`prices`、`margin`、`daytrade`、`actions`）對 `tdays` 裡沒有完成記號的日期由新到舊抓取；回傳各階段這次新完成的天數（`actions` 為月數與年數）。交易日清單的補齊與 `revenue` 階段在 Task 4 加入。
  - 指令：`python -m twsig update --market twse|tpex [--end YYYY-MM-DD]`
  - `tests/helpers.load(name: str) -> dict | list`（讀 `tests/fixtures/`）
  - `tests/helpers.FakeTransport(routes: dict[str, str | BaseException])`：可當 `Fetcher` 的 `transport`；網址包含某個鍵就回對應的字串或丟出對應的例外；`.count(substr: str) -> int` 回傳網址含該字串的呼叫次數。

**不再更新三大法人買賣超**（沒有任何採用的規則用到）。既有的 `inst` 資料表保留不動。

- [ ] **Step 1: 錄下測試用的回應。** 用 `Fetcher` 各抓一次上列報表，存成 fixture。`MI_INDEX` 那份只保留代號 `0050`、`2327`、`2330` 與兩個指數所在的資料列（表頭完整保留）。`twse_nodata.json` 抓一個週日的 `MI_INDEX`。
- [ ] **Step 2: 寫解析測試** `tests/test_twse.py`

```python
def test_prices():
    px, idx = twse.parse_prices("2026-11-20", load("twse_MI_INDEX_20261120.json"))
    assert ("2026-11-20","2327",305.5,314.5,295.0,296.0,69774078,21053043126,"-",26.5) in px
    assert ("2026-11-20","0050",87.25,88.05,83.95,84.45,874056273,74858941327,"-",5.75) in px
    assert ("2026-11-20","發行量加權股價報酬指數",83329.36) in idx
    assert ("2026-11-20","發行量加權股價指數",36033.29) in idx
def test_margin():
    rows, mkt = twse.parse_margin("2026-11-20", load("twse_MI_MARGN_20261120.json"))
    assert ("2026-11-20","2327",2291,4388,125,34691,759) in rows
    assert ("2026-11-20","融資金額(仟元)",484368360,435227267) in mkt
def test_daytrade():
    assert ("2026-11-20","2327",43611000) in twse.parse_daytrade("2026-11-20", load("twse_TWTB4U_20261120.json"))
def test_actions():
    assert ("2026-07-21","0050","exr",99.2,98.6) in twse.parse_actions("exr", load("twse_TWT49U_202607.json"))
    assert ("2025-08-25","2327","par",546.0,136.5) in twse.parse_actions("par", load("twse_TWTB8U_2025.json"))
def test_no_data_and_num():
    assert twse.is_no_data(load("twse_nodata.json"))
    assert twse.num("1,234.5") == 1234.5 and twse.num("--") is None and twse.num("<p>3</p>", int) == 3
    assert twse.roc_to_iso("115年07月21日") == "2026-07-21"
```

- [ ] **Step 3: 寫更新流程測試** `tests/test_update.py`

每個測試的準備相同：`con = db.connect(dbp, "twse")`，`tdays` 放入 `2026-11-20` 與 `2026-11-23`；`FakeTransport` 對含 `20261120` 的網址回對應的 fixture，對含 `20261123` 的網址回 `twse_nodata.json`，`actions` 的網址一律回 `twse_nodata.json`；`fetcher = Fetcher(0, transport=fake, sleep=lambda s: None)`。

```python
def test_recent_empty_day_is_not_marked(tmp_path):      # Review Focus 1
    update.run(dbp, fetcher=fetcher, today="2026-11-23")
    assert db.is_done(con, "prices", "2026-11-20")
    assert not db.is_done(con, "prices", "2026-11-23")
def test_old_empty_day_is_marked(tmp_path):
    update.run(dbp, fetcher=fetcher, today="2026-12-15")   # 2026-11-23 is now more than 7 calendar days old
    assert db.is_done(con, "prices", "2026-11-23")
def test_rerun_fetches_nothing_new(tmp_path):
    update.run(dbp, fetcher=fetcher, today="2026-12-15"); n = fake.count("MI_INDEX")
    out = update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert fake.count("MI_INDEX") == n and out["prices"] == 0 and out["margin"] == 0
def test_interrupted_day_leaves_no_rows(tmp_path):      # Review Focus 3
    fake.routes["MI_MARGN?date=20261120"] = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt): update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert con.execute("select count(*) from margin where date='2026-11-20'").fetchone()[0] == 0
    assert not db.is_done(con, "margin", "2026-11-20")
```

- [ ] **Step 4:** 跑測試確認失敗；實作 `helpers.py`、`twse.py`、`update.py`、`__main__.py` 的 `update`；跑到通過。
- [ ] **Step 5: 和既有資料對照。** 另開一個暫存資料庫，用新程式重抓 2026-11-20、2020-03-19、2015-06-01、2010-06-30、2007-01-02 五天的 `prices`、`margin`，逐列和 `data/tw.db` 比對。預期：五天的 `px`、`idx`、`margin`、`margin_mkt` 完全相同。把比對結果寫進 commit 訊息。Commit。

---

### Task 4: 月營收與交易日

**Files:**
- Create: `src/twsig/sources/revenue.py`, `tests/test_revenue_source.py`, `tests/fixtures/finmind_rev_2327.json`, `tests/fixtures/openapi_t187ap05_L.json`
- Modify: `src/twsig/update.py`（接上 `revenue` 階段與交易日清單）

**Interfaces:**
- Produces:
  - `revenue.parse_finmind(payload: dict) -> list[tuple[str,int,int,float]]`（code, ryear, rmonth, revenue；單位元）
  - `revenue.parse_openapi(payload: list[dict]) -> list[tuple[str,int,int,float]]`：民國年月（例如 `"11510"`）轉成 `(2026, 10)`；金額由千元乘 1000 轉成元。
  - `revenue.parse_trading_days(payload: dict) -> list[str]`
  - `revenue.codes_needing_history(con) -> list[str]`：`px` 裡符合股票範圍代號樣式、且沒有 `done('rev', code)` 的代號。
  - `update.run` 開頭補齊交易日清單：向 FinMind 查 `TaiwanStockPrice`、`data_id=2330`，從 `tdays` 的最後一天到 `today`，新日期寫入 `tdays`。
  - `update.run` 新增 `revenue` 階段：先用 FinMind 逐檔補歷史（`TaiwanStockMonthRevenue`、`start_date=2004-01-01`）；再抓交易所開放資料的最新月份整批寫入（上市 `https://openapi.twse.com.tw/v1/opendata/t187ap05_L`，上櫃 `https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O`）。同一個 `(code, ryear, rmonth)` 兩個來源都有時，保留 FinMind 的值。回傳值的 `revenue` 是這次新寫入的筆數。

- [ ] **Step 1:** 錄下兩個 fixture（FinMind 的 2327 全部歷史；開放資料的最新月份，只保留 2327、2330 兩筆）。讀開放資料的實際欄位名稱，寫進 `parse_openapi` 的常數。
- [ ] **Step 2: 寫測試**

```python
def test_finmind():
    rows = revenue.parse_finmind(load("finmind_rev_2327.json"))
    assert ("2327", 2026, 10, 17597421000.0) in rows and ("2327", 2026, 9, 17068153000.0) in rows
def test_openapi_units_match_finmind():                  # Review Focus 2
    fm = {(c, y, m): v for c, y, m, v in revenue.parse_finmind(load("finmind_rev_2327.json"))}
    for c, y, m, v in revenue.parse_openapi(load("openapi_t187ap05_L.json")):
        if (c, y, m) in fm:
            assert abs(v / fm[(c, y, m)] - 1) < 0.001
    assert any(c == "2327" for c, *_ in revenue.parse_openapi(load("openapi_t187ap05_L.json")))
def test_roc_month():
    assert revenue.parse_openapi([{**SAMPLE_ROW, YM_FIELD: "11510"}])[0][1:3] == (2026, 10)
def test_finmind_wins_on_conflict(tmp_path):
    con = db.connect(tmp_path / "a.db", "twse")
    revenue.store(con, [("2327", 2026, 10, 100.0)], source="finmind")
    revenue.store(con, [("2327", 2026, 10, 999.0), ("2327", 2026, 11, 5.0)], source="openapi")
    assert con.execute("select revenue from rev where code='2327' and rmonth=10").fetchone()[0] == 100.0
    assert con.execute("select revenue from rev where code='2327' and rmonth=11").fetchone()[0] == 5.0
def test_trading_days_extend(tmp_path):
    # tdays ends 2026-11-24 ; FakeTransport returns FinMind rows dated 2026-11-24, 2026-11-25, 2026-11-26
    update.run(dbp, fetcher=fetcher, today="2026-11-26")
    assert con.execute("select max(date), count(*) from tdays").fetchone() == ("2026-11-26", 3)
```

`revenue.store(con, rows, source: str) -> int`：`source="finmind"` 用 `INSERT OR REPLACE`，`source="openapi"` 用 `INSERT OR IGNORE`；回傳新寫入的筆數。

- [ ] **Step 3:** 跑測試確認失敗；實作；跑到通過。若錄 fixture 當下 FinMind 還沒有開放資料那個月份，`test_openapi_units_match_finmind` 的第二個 fixture 改錄前一次公布後的內容，務必有重疊月份。
- [ ] **Step 4:** 執行 `python -m twsig update --market twse`，補到最新交易日。確認 `select max(date) from px` 是最近一個交易日，`select max(ryear*100+rmonth) from rev where code='2330'` 是已公布的最新月份。Commit。

---

### Task 5: 櫃買中心資料來源與歷史資料下載

**Files:**
- Create: `src/twsig/sources/tpex.py`, `tests/test_tpex.py`, `tests/fixtures/tpex_*.json`
- Modify: `src/twsig/update.py`（market 為 `tpex` 時用這組來源）

**Interfaces:**
- Produces（每一列的欄位與 `twse` 的同名函式相同；上櫃沒有指數列與全市場融資列，所以各函式只回傳一個 list）：
  - `tpex.split_change(s: str) -> tuple[str, float | None]`
  - `tpex.parse_prices(day, payload) -> list[tuple]`（上櫃沒有指數列；只留代號符合 `^\d{4}$` 的）
  - `tpex.parse_margin(day, payload) -> list[tuple]`
  - `tpex.parse_daytrade(day, payload) -> list[tuple]`
  - `tpex.parse_actions(kind, payload) -> list[tuple]`
  - `tpex.is_no_data(payload) -> bool`
  - `tpex.URLS`

- [ ] **Step 1: 找出並確認報表網址。** 需要五種報表：每日收盤行情（全部上櫃股票）、融資融券餘額、當沖標的成交統計、除權除息計算結果、減資與面額變更的恢復買賣參考價。起點是櫃買中心新版網站的 JSON 介面，樣式如 `https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes?date=2024/11/01&type=EW&response=json`、`https://www.tpex.org.tw/www/zh-tw/margin/balance?date=2024/11/01&response=json`。每一種都要確認：2007-01-02（當沖為 2014-01-06）與最近一個交易日都拿得到資料。把確認過的網址、欄位名稱、最早可用日期寫進 `docs/data-sources.md`。某一種報表拿不到 2007 年時，在該檔寫明實際最早日期，並停下來回報，不要換成付費來源。
- [ ] **Step 2:** 各錄一份 fixture（行情只保留 `6488`、`8069`、`3105` 三檔與任一檔 ETF、任一檔權證的資料列，表頭完整；除權息那份要含至少一筆）。另錄一份除息日的行情，其中某一檔的漲跌欄是文字。
- [ ] **Step 3: 寫測試**

```python
def test_split_change():                                  # Review Focus 4
    assert tpex.split_change("+0.50") == ("+", 0.5)
    assert tpex.split_change("-1.20") == ("-", 1.2)
    assert tpex.split_change("0.00") == ("", 0.0)
    for s in ("除息", "除權", "除權息", "---", ""):
        assert tpex.split_change(s) == ("X", None)
def test_prices_keeps_only_four_digit_codes():
    rows = tpex.parse_prices(DAY, load("tpex_quotes.json"))
    assert {r[1] for r in rows} == {"6488", "8069", "3105"}
    r = next(r for r in rows if r[1] == "6488")
    assert r == (DAY, "6488", OPEN, HIGH, LOW, CLOSE, VOL, VAL, SIGN, CHG)   # values read off the fixture by hand
def test_exdividend_day_is_x():
    r = next(r for r in tpex.parse_prices(EXDAY, load("tpex_quotes_exday.json")) if r[1] == EXCODE)
    assert r[8] == "X" and r[9] is None
def test_margin_daytrade_actions(): ...   # one hand-checked row each, same tuple shapes as test_twse.py
```

`OPEN` 等常數由實作者從 fixture 的原始數字手抄進測試，成交股數的單位必須是股、成交金額是元（櫃買報表若以千股或千元列示，在解析時換算）。

- [ ] **Step 4:** 跑測試確認失敗；實作；跑到通過。
- [ ] **Step 5: 開始下載歷史資料。** 在背景執行 `python -m twsig update --market tpex`，記錄檔寫到 `data/update_tpex.log`。約 13,000 次請求加上逐檔月營收，預計超過十小時；期間電腦與應用程式不能關。下載中可以繼續做 Task 6 之後的工作（它們只用上市資料）。
- [ ] **Step 6:** Commit 程式與 `docs/data-sources.md`。下載完成後的驗收在 Task 11。

---

### Task 6: 寬表、還原價、漲跌停與股票範圍

**Files:**
- Create: `src/twsig/panel.py`, `tests/targets.py`, `tests/test_panel.py`
- Modify: `tests/helpers.py`（加入 `make_db`、`assert_no_lookahead`）

**Interfaces:**
- Consumes: `db.market`, `config.*`
- Produces:
  - `panel.Panel`（dataclass）：`dates: pd.Index`（ISO 字串）、`codes: pd.Index`；寬表 `open, high, low, close, vol, val, sign, chg, ret, adj, adj_open, mbal, dtv`（列為日期、欄為代號）；布林寬表 `traded, lu, ld, locked_up, locked_dn, univ, unknown_ref`；`idx: DataFrame`（欄為指數名稱）、`mkt_margin: DataFrame`、`rev: DataFrame`（`code, ryear, rmonth, revenue`）、`n_unknown_ref: int`、`market: str`。
  - `panel.load_panel(db_path: Path, asof: str | None = None) -> Panel`：只讀 `date <= asof` 的資料；月營收只讀到 `asof` 當天已公布的月份（每月 11 日起才算上月已公布）。market 為 `tpex` 且 `config.OTC_REGISTRATION` 不存在時丟 `panel.OtcLocked`。上櫃資料庫沒有指數，`idx` 與 `mkt_margin` 改讀 `config.TWSE_DB`。
  - `panel._build(con, asof) -> Panel`：不檢查防火牆，只給 `datacheck` 用。
  - `tests/helpers.make_db(tmp_path, market="twse", px=[...], actions=[...], margin=[...], dt=[...], idx=[...], rev=[...]) -> Path`
  - `tests/helpers.assert_no_lookahead(fn: Callable[[Panel], pd.DataFrame | pd.Series], db_path: Path, dates: list[str]) -> None`：對每個日期 d，比較 `fn(load_panel(db, asof=d))` 在 d 那一列和 `fn(load_panel(db))` 在 d 那一列，必須相同。

還原報酬的規則是 `spike/假設清單.md` 變更紀錄第 10 點，對照實作在 `spike/lab.py:27-69`。漲跌停與範圍對照 `spike/lab.py:63-75`。

- [ ] **Step 1: 寫合成資料測試** `tests/test_panel.py`

```python
def test_ordinary_day_uses_exchange_change():
    # A: 2020-01-02 close 100 ; 2020-01-03 close 105 sign '+' chg 5
    assert P.ret.loc["2020-01-03", "1101"] == pytest.approx(0.05)
def test_split_absorbed_by_exchange_change():
    # prev close 188.65 ; next day open 47.5 close 47.57 sign '+' chg 0.41
    assert P.ret.loc[d2, "1101"] == pytest.approx(47.57 / 47.16 - 1)
def test_x_day_with_reference_price():
    # sign 'X', actions(before=100, ref=96), close 97
    assert P.ret.loc[d2, "1101"] == pytest.approx(97 / 96 - 1)
def test_x_day_halt_resume_within_limit():               # Review Focus 5
    # prev close 100, five days with no rows, then sign 'X', open 104, close 105, no action record
    assert P.ret.loc[d7, "1101"] == pytest.approx(0.05) and not P.unknown_ref.loc[d7, "1101"]
def test_x_day_unknown_reference():
    # prev close 100 ; sign 'X', open 30, close 31, no action record
    assert P.ret.loc[d2, "1101"] == pytest.approx(31 / 30 - 1) and P.n_unknown_ref == 1
def test_delisted_price_is_carried_forward():            # Review Focus 5
    # 1101 has rows until d3, another stock trades until d6
    assert P.adj.loc[d6, "1101"] == P.adj.loc[d3, "1101"] and not P.traded.loc[d6, "1101"]
def test_limit_up_thresholds():
    # 2015-05-29: ret 0.065, close == high -> lu ; 2015-06-01: ret 0.065 -> not lu ; ret 0.095 -> lu
    # high == low on a limit-up day -> locked_up
def test_universe():
    # 20 days of val 4e7, close 12 -> in ; close 9.9 -> out ; val 2e7 -> out ; codes "0050", "9105" -> out
    # only 14 days of history -> out ; 15 days -> in
def test_asof_truncation_matches_full_load():
    full, cut = load_panel(dbp), load_panel(dbp, asof=d5)
    pd.testing.assert_frame_equal(cut.ret, full.ret.loc[:d5]); pd.testing.assert_frame_equal(cut.univ, full.univ.loc[:d5])
def test_otc_locked(tmp_path, monkeypatch):
    dbp = make_db(tmp_path, market="tpex", px=[...])
    monkeypatch.setattr(config, "OTC_REGISTRATION", tmp_path / "missing.md")
    with pytest.raises(panel.OtcLocked): load_panel(dbp)
    (tmp_path / "missing.md").write_text("x"); load_panel(dbp)
```

- [ ] **Step 2: 寫對照既有資料的測試**（`@pytest.mark.seed`，`data/tw.db` 不存在時跳過）

```python
P = load_panel(config.TWSE_DB, asof=config.SPIKE_ASOF)
def test_shape(): assert (len(P.dates), len(P.codes), P.n_unknown_ref) == (5134, 1262, 448)
def test_0050_split_day(): assert P.ret.loc["2025-06-18", "0050"] == pytest.approx(0.00869, abs=1e-5)
def test_yageo():
    assert P.adj.loc["2026-11-20", "2327"] == pytest.approx(48.11337, abs=1e-4)
    assert P.ret.loc["2026-11-20", "2327"] == pytest.approx(-0.08217, abs=1e-5)
def test_universe_counts():
    assert int(P.univ.loc["2026-11-20"].sum()) == 499 and int(P.univ.loc["2010-06-30"].sum()) == 336
def test_limit_counts():
    u = P.univ.loc["2026-11-20"]
    assert int((P.lu.loc["2026-11-20"] & u).sum()) == 3 and int((P.ld.loc["2026-11-20"] & u).sum()) == 153
def test_0050_calendar_years():
    a = P.adj["0050"]
    for y, r in ((2019, 0.3352), (2022, -0.2137), (2024, 0.4864), (2025, 0.3687)):
        assert year_return(a, y) == pytest.approx(r, abs=2e-4)
```

- [ ] **Step 3:** 跑測試確認失敗；實作 `panel.py` 與 `helpers.py`；跑到通過（含 `pytest -q -m seed`）。Commit。

---

### Task 7: 統計與事件工具

**Files:**
- Create: `src/twsig/stats.py`, `tests/test_stats.py`

**Interfaces:**
- Consumes: `panel.Panel`
- Produces（對照 `spike/lab.py:98-177`、`spike/swing.py:109-116`）：
  - `stats.cluster_diff(y, d, cluster) -> dict`（鍵：`diff, t, n1, n0, m1, m0, clusters`；任一組少於 5 筆時 `diff`、`t` 為 NaN）
  - `stats.cluster_mean(x, cluster) -> dict`（鍵：`mean, t, n, clusters`）
  - `stats.verdict(design: dict, holdout: dict, expect_sign: int) -> tuple[str, dict]`（回傳 `"通過"` 或 `"不通過"`）
  - `stats.first_in_window(flag: pd.DataFrame, window: int) -> pd.DataFrame`
  - `stats.entry_price(P: Panel, max_wait: int = 5) -> pd.DataFrame`
  - `stats.fwd_excess(P: Panel, n: int, entry: pd.DataFrame | None = None) -> tuple[pd.DataFrame, pd.DataFrame]`
  - `stats.stack_events(mask) -> pd.DataFrame`、`stats.pick(frame, ev) -> np.ndarray`
  - `stats.in_sample(dates, sample: tuple[str,str], lead: int) -> np.ndarray`：事件日 ≥ 樣本起日，且事件日之後第 `lead` 個交易日 ≤ 樣本迄日。

- [ ] **Step 1: 寫測試**

```python
def test_cluster_diff_equals_plain_difference():
    y = [1, 2, 3, 4, 5, 11, 12, 13, 14, 15]; d = [0]*5 + [1]*5
    r = stats.cluster_diff(y, d, list(range(10)))
    assert r["diff"] == pytest.approx(10.0) and (r["n1"], r["n0"], r["clusters"]) == (5, 5, 10)
def test_cluster_diff_fewer_clusters_lower_t():
    y = np.r_[np.zeros(50), np.ones(50)] + np.tile([0.1, -0.1], 50); d = np.r_[np.zeros(50), np.ones(50)]
    many = stats.cluster_diff(y, d, np.arange(100)); few = stats.cluster_diff(y, d, np.arange(100) // 25)
    assert many["diff"] == pytest.approx(few["diff"]) and abs(few["t"]) != abs(many["t"])
def test_cluster_diff_too_few(): assert np.isnan(stats.cluster_diff([1,2,3,4,5,6], [0,0,0,0,1,1], [1]*6)["diff"])
def test_verdict():
    d = dict(diff=0.02, t=3.0); assert stats.verdict(d, dict(diff=0.011, t=1.0), +1)[0] == "通過"
    assert stats.verdict(d, dict(diff=0.009, t=5.0), +1)[0] == "不通過"       # less than half
    assert stats.verdict(dict(diff=0.02, t=1.9), dict(diff=0.03, t=5.0), +1)[0] == "不通過"
    assert stats.verdict(dict(diff=0.005, t=4.0), dict(diff=0.005, t=4.0), +1)[0] == "不通過"   # below cost 0.00585
    assert stats.verdict(dict(diff=-0.02, t=-3.0), dict(diff=-0.02, t=-1), +1)[0] == "不通過"
def test_first_in_window():
    f = pd.DataFrame({"a": [1, 1, 0, 1, 0, 1]}, dtype=bool)
    assert stats.first_in_window(f, 2)["a"].tolist() == [True, False, False, True, False, False]
def test_entry_price_skips_locked_limit_up():
    # day t+1 locked limit-up, day t+2 normal with adj_open 11.0 -> entry at t is 11.0 ; six locked days in a row -> NaN
def test_fwd_excess_subtracts_universe_mean():
    # two universe stocks with forward returns +10% and -10% -> excess +0.10 and -0.10
def test_in_sample():
    # dates 2018-12-20..2019-01-10: an event on 2018-12-24 with lead 5 crosses into 2019 -> False for DESIGN
```

- [ ] **Step 2:** 跑測試確認失敗；實作；跑到通過。Commit。

---

### Task 8: 訊號函式

**Files:**
- Create: `src/twsig/signals/__init__.py`, `revenue.py`, `crowd.py`, `shock.py`, `exitline.py`, `washout.py`
- Create: `tests/test_signals_revenue.py`, `test_signals_crowd.py`, `test_signals_shock.py`, `test_signals_exitline.py`, `test_signals_washout.py`

**Interfaces:**
- Consumes: `Panel`, `stats.first_in_window`
- Produces：
  - `signals.revenue.ratio_table(rev: pd.DataFrame) -> pd.DataFrame`：列為月份索引 `k = ryear*12 + rmonth - 1`（連續補齊），欄為代號；值為當月營收 ÷ 之前 12 個月的最大值；之前不滿 12 個月或最大值 ≤ 0 時為 NaN。
  - `signals.revenue.published_k(date: str) -> int`：`y*12 + m - (2 if day >= 11 else 3)`。
  - `signals.revenue.ratio_asof(P: Panel) -> pd.DataFrame`：列為交易日、欄為代號，每天取 `published_k(date)` 那個月的比值。
  - `signals.crowd.runup_events(P) -> pd.DataFrame`（布林）：60 日還原漲幅 ≥ 50%、當日還原收盤等於 60 日最高、在範圍內；同一檔 60 個交易日內只取第一次。
  - `signals.crowd.components(P) -> dict[str, pd.DataFrame]`，鍵 `lu20, mchg, dts`（定義對照 `spike/tests.py:84-89`）。
  - `signals.crowd.score(values: pd.DataFrame, ref: dict[str, np.ndarray]) -> pd.Series`：三項各自對 `ref` 的已排序數列取百分位（`searchsorted(side="right") / len`），忽略缺值後取平均。
  - `signals.shock.table(tr: pd.Series) -> pd.DataFrame`，欄：`ret`、`dd20`（收盤 ÷ 含當天的 20 日最高收盤 − 1）、`stressed`（`dd20` 的 10 日最小值 ≤ −0.07）、`rebound_day`（`stressed` 且 `ret ≥ 0.02`，10 個交易日內只取第一次）、`shock_alert`（`dd20 ≤ −0.07` 且距上一次超過 40 個交易日；前 200 個交易日不發）、`above200`（收盤 > 200 日平均收盤）。
  - `signals.exitline.trailing_line(close: np.ndarray, pct: float) -> np.ndarray`：進場後最高收盤 × (1 − pct)，只升不降。
  - `signals.exitline.exit_flags(close: np.ndarray, ma60: np.ndarray) -> dict[str, np.ndarray]`，鍵 `T15`（`close <= trailing_line(close, 0.15)`）、`T25`、`MA60`（`close < ma60`）。
  - `signals.washout.events(P) -> pd.DataFrame`（布林）：還原收盤 < 250 日最高（至少 200 日）的 60%、在範圍內；250 個交易日內只取第一次。
  - `signals.washout.classify(P, ev: pd.DataFrame) -> np.ndarray`：事件後第 40 個交易日仍在範圍內、事件日融資餘額 ≥ 100 張時，融資變動 ≤ −20% 為 `1.0`（洗出）、≥ +20% 為 `0.0`（重新堆高），其餘 NaN。

- [ ] **Step 1: 寫測試**

```python
# revenue
def test_published_k():
    assert revenue.published_k("2026-11-11") == 2026 * 12 + 9      # October revenue
    assert revenue.published_k("2026-11-10") == 2026 * 12 + 8      # September revenue
    assert revenue.published_k("2026-01-05") == 2025 * 12 + 10     # November revenue
def test_ratio_table():
    # 12 months of 100 then 120 -> 1.2 ; then 90 -> 0.75 ; a stock with 11 prior months -> NaN ; a gap month -> NaN row kept
# crowd
def test_score_percentile_average():
    ref = {"lu20": np.array([0., 1, 2, 3]), "mchg": np.array([0., 1, 2, 3]), "dts": np.array([0., 1, 2, 3])}
    v = pd.DataFrame({"lu20": [3.0, 0.0], "mchg": [1.0, np.nan], "dts": [np.nan, np.nan]})
    assert crowd.score(v, ref).tolist() == [pytest.approx((1.0 + 0.5) / 2), pytest.approx(0.25)]
def test_runup_event_once_per_60_days(): ...   # synthetic +60% in 60 days, flagged once
# shock
def test_rebound_day_definition():
    # index flat 100 for 30 days, falls to 92 over 3 days, +0.5%, +2.5%, +3% -> rebound_day only on the +2.5% day
def test_shock_alert_spacing():
    # two falls below -7% twenty days apart -> one alert ; forty-one days apart -> two
def test_rebound_requires_stress_within_10_days():
    # +2.5% day eleven trading days after dd20 last touched -7% -> not a rebound_day
# exitline
def test_trailing_line():
    c = np.array([1.0, 1.2, 1.1, 1.02, 1.0])
    assert exitline.trailing_line(c, 0.15) == pytest.approx([0.85, 1.02, 1.02, 1.02, 1.02])
    f = exitline.exit_flags(c, np.array([np.nan, 1.0, 1.15, 1.0, 1.0]))
    assert f["T15"].tolist() == [False, False, False, True, True]
    assert f["T25"].tolist() == [False] * 5
    assert f["MA60"].tolist() == [False, False, True, False, False]
# washout
def test_classify():
    # margin 1000 -> 700 at +40 days: 1.0 ; 1000 -> 1300: 0.0 ; 1000 -> 900: NaN ; 50 -> 10: NaN ; out of universe at +40: NaN
# all signals
@pytest.mark.seed
@pytest.mark.parametrize("fn", [revenue.ratio_asof, crowd.runup_events, lambda P: crowd.components(P)["mchg"],
                                lambda P: shock.table(P.idx[config.TR_INDEX].astype(float)), washout.events])
def test_no_lookahead(fn):
    assert_no_lookahead(fn, config.TWSE_DB, ["2012-03-12", "2020-03-19", "2026-11-20"])
```

- [ ] **Step 2:** 跑測試確認失敗；實作五個模組；跑到通過。Commit。

---

### Task 9: 重現假設一、二、三

**Files:**
- Create: `src/twsig/studies/__init__.py`, `src/twsig/studies/events.py`, `tests/test_studies_events.py`
- Modify: `tests/targets.py`

**Interfaces:**
- Consumes: `Panel`, `stats.*`, `signals.revenue`, `signals.crowd`, `signals.washout`
- Produces：
  - `studies.events.h1(P, sample) -> dict`（鍵 `ex60`、`months`）
  - `studies.events.h2(P, sample, ref: dict | None = None) -> tuple[dict, dict]`：`ref` 的格式是 `{"sorted": {"lu20": ndarray, "mchg": ndarray, "dts": ndarray}, "terc": (lo, hi)}`，其中 `sorted` 直接傳給 `signals.crowd.score`。`ref` 為 None 時用這個樣本自己的事件建立並回傳；有給就沿用。結果鍵 `n_events`、`ex60`、`crash30`、`all_events_crash_rate`。
  - `studies.events.h3(P, sample) -> dict`（鍵 `n_events`、`n_classified`、`ex60`、`ex120`）
  - 定義出處：`registrations/假設清單.md`；計算細節對照 `spike/tests.py:50-139`。事件以月份分群。

- [ ] **Step 1:** 把對照數字寫進 `tests/targets.py`：

```python
H1 = {"design": dict(diff=0.02481, t=5.46539, n1=9087, n0=9087, clusters=141),
      "holdout": dict(diff=0.06950, t=8.58047, n1=8281, n0=8279, clusters=92)}
H2 = {"design": dict(n_events=2056, ex60=-0.00434, crash_m1=0.12974, crash_m0=0.08163, crash_all=0.11381),
      "holdout": dict(n_events=2081, ex60=0.05470, crash_m1=0.18049, crash_m0=0.07584, crash_all=0.14368)}
H3 = {"design": dict(n_events=1197, n_classified=307, n1=142, n0=165, ex60=0.01715, ex120=0.02058),
      "holdout": dict(n_events=1046, n_classified=318, n1=148, n0=170, ex60=0.09605, ex120=0.15643)}
```

- [ ] **Step 2: 寫測試**（`@pytest.mark.seed`；`P = load_panel(config.TWSE_DB, asof=config.SPIKE_ASOF)`）：兩個樣本各自斷言筆數完全相同、平均值與差距的絕對誤差 ≤ 1e-4、t 值誤差 ≤ 0.01。`h2` 的驗證樣本必須傳入調整樣本回傳的 `ref`。
- [ ] **Step 3:** 跑測試確認失敗；實作；跑到通過。數字對不上時，先逐項對照 `spike/tests.py` 找出差異；只有在確認是試作的錯誤時才改對照值，並把原因寫進 `docs/reproduction-notes.md`。Commit。

---

### Task 10: 重現起漲日、波段與描述統計

**Files:**
- Create: `src/twsig/studies/rebound.py`, `src/twsig/studies/swing.py`, `src/twsig/studies/descriptive.py`
- Create: `tests/test_studies_rebound.py`, `tests/test_studies_swing.py`, `tests/test_studies_descriptive.py`
- Modify: `tests/targets.py`

**Interfaces:**
- Consumes: `Panel`, `stats.*`, `signals.shock`, `signals.exitline`, `signals.revenue`
- Produces：
  - `studies.rebound.run(P, sample, stock_panel: Panel | None = None) -> dict`，鍵 `n_days`、`false_start_share`、`limit_up`（`cluster_diff` 的結果，以起漲日分群）。起漲日一律由 `P` 的加權報酬指數認定；`stock_panel` 有給時，個股改用它（第二份計畫的上櫃驗證會用到）。定義出處 `registrations/餘波假設.md`，對照 `spike/aftershock.py:53-98`。
  - `studies.swing.trades(P, index: pd.Series | None = None) -> pd.DataFrame`：每筆交易一列，欄位同 `spike/swing.py:93-101`。`index` 是賣出後承接資金的指數，預設為 `P` 的加權報酬指數。
  - `studies.swing.summary(trades: pd.DataFrame) -> dict`：鍵與 `spike/data/swing.json` 相同，含 `W1_verdict`、`W2_verdict`、`W3_selected`、`W3_verdict`。定義出處 `registrations/波段假設.md`。
  - `studies.descriptive.shock_lengths(tr: pd.Series) -> pd.DataFrame`、`studies.descriptive.doubling(P) -> pd.DataFrame`：定義在 spec 附錄。

- [ ] **Step 1:** 對照數字加入 `tests/targets.py`：

```python
REBOUND = {"design": dict(n_days=35, false_start=0.48571, diff=0.01019, t=3.80361, n1=1623, n0=8725),
           "holdout": dict(n_days=17, false_start=0.41176, diff=0.01725, t=2.49590, n1=515, n0=7766)}
REBOUND_LAST_DAY = "2026-11-23"
SWING = {"design": dict(n=5572, w1=-0.00222, R_hold=0.06134, R_mkt=0.06355, D_hold=-0.32632, D_mkt=-0.16311, beats=0.40183,
                        w2=0.00991, T15=(0.00767, 0.27279), T25=(0.00374, 0.13581), MA60=(0.00835, 0.32702)),
         "holdout": dict(n=4533, w1=-0.04780, R_hold=0.21027, R_mkt=0.25807, D_hold=-0.33727, D_mkt=-0.18315, beats=0.34414,
                         w2=0.04865, T15=(0.03094, 0.28895), T25=(0.01147, 0.13523), MA60=(0.04689, 0.28997))}
SWING_VERDICTS = dict(W1="不通過", W2="不通過", W3_selected="MA60", W3="不通過")
SHOCK = dict(n=38, median_days_to_low=12, share_higher_60=0.71, n_above200=11, n_below200=27)
DOUBLING = {"2007-2017": dict(doubled=0.031, beats=0.37), "2019-2025": dict(doubled=0.070, beats=0.32)}
```

（`T15` 等的兩個數字是對抱滿的平均報酬差距與回檔縮小幅度。）

- [ ] **Step 2: 寫測試**（`@pytest.mark.seed`，資料截到 `SPIKE_ASOF`）：筆數完全相同；平均值誤差 ≤ 1e-4；t 值誤差 ≤ 0.01；`SHOCK` 的比例誤差 ≤ 0.01、`DOUBLING` 誤差 ≤ 0.005。另加一個不需要資料庫的測試：

```python
def test_exit_sale_goes_to_index():
    # one stock: buy at 10, closes 10, 12, 10 (-16.7% from high -> T15 fires), next open 9.9, then 20
    # index: flat 100 until the sale day, then +10% by the end
    # R_T15 == 9.9/10 * (1-FEE) * (1-FEE-TAX_STOCK) * (1-FEE) * 1.10 * (1-FEE-TAX_ETF) - 1 ; R_hold uses the final 20
def test_locked_limit_down_defers_sale():
    # exit signal, next day locked limit-down (high == low), sold at the following open
```

- [ ] **Step 3:** 跑測試確認失敗；實作三個模組；跑到通過。對不上時的處理同 Task 9。Commit。

---

### Task 11: 資料驗收、重現報告與上櫃資料檢查

**Files:**
- Create: `src/twsig/datacheck.py`, `src/twsig/studies/report.py`, `tests/test_datacheck.py`
- Modify: `src/twsig/__main__.py`（加入 `check`、`reproduce`）
- Create（執行產生）: `reports/資料驗收.md`, `reports/重現結果.md`

**Interfaces:**
- Consumes: 前面全部
- Produces：
  - `datacheck.coverage(con) -> pd.DataFrame`：每個階段每一年的交易日數、已完成天數、有資料天數、缺漏日期。
  - `datacheck.limit_violations(db_path: Path, asof: str | None = None) -> pd.DataFrame`：範圍內還原報酬絕對值超過當時上限加 0.6 個百分點的 `(date, code)`。**回傳內容不含報酬數字**，只有日期、代號、是否為掛牌後前五個交易日。內部用 `panel._build`。
  - `datacheck.etf_years(P, issuer: dict[int, float]) -> pd.DataFrame`：0050 各年度還原報酬與發行公司公布數字的差距。
  - 指令：`python -m twsig check --market twse|tpex` 寫 `reports/資料驗收.md`；`python -m twsig reproduce` 寫 `reports/重現結果.md` 與 `data/derived/reproduce.json`。

- [ ] **Step 1: 寫測試**

```python
def test_coverage_reports_missing_day(tmp_path): ...     # tdays has 3 days, prices done for 2 -> one missing date listed
def test_limit_violations_returns_no_returns(tmp_path):
    dbp = make_db(tmp_path, market="tpex", px=[...])      # one stock jumps +30% in the universe
    v = datacheck.limit_violations(dbp)
    assert list(v.columns) == ["date", "code", "first_five_days"] and len(v) == 1
def test_limit_violations_works_while_otc_locked(tmp_path, monkeypatch): ...   # no registration file -> still returns the frame
def test_etf_years():
    # synthetic adj series +10% in 2020 ; issuer {2020: 0.103} -> diff -0.003
```

- [ ] **Step 2:** 跑測試確認失敗；實作；跑到通過。
- [ ] **Step 3: 上市驗收。** 從發行公司（元大投信）網站查 0050 的年度含息報酬，取 2019、2022、2024 三年，連同網址寫進 `datacheck` 的常數。執行 `python -m twsig check --market twse`。預期：三個年度差距都在 0.5 個百分點內；資料截到 2026-11-24 時範圍內超出上限的有 9 筆，報告逐筆列出並註明原因（查證交所公告：新掛牌前五日、恢復交易等）；沒有缺漏日期。有無法解釋的筆數時停下來回報。
- [ ] **Step 4: 重現報告。** 執行 `python -m twsig reproduce`。`reports/重現結果.md` 用繁體中文列出每一項的試作數字、這次的數字、是否相符，格式比照 `spike/測試結果.md` 的總表。不重現的項目（假設三之二、四、五、大漲大跌日的餘波、新聞）在報告開頭註明「不採用，原始結果見 `spike/`」。
- [ ] **Step 5: 上櫃資料檢查。** 等 Task 5 的背景下載完成（`data/update_tpex.log` 出現完成訊息，且 `python -m twsig update --market tpex` 再跑一次沒有新增）。執行 `python -m twsig check --market tpex`。預期：2007-01-02 起沒有缺漏日期（當沖自 2014-01-06）；每年的股票檔數與櫃買中心年報的上櫃家數同一量級；超出上限的 `(date, code)` 逐筆列出原因。**不得**對上櫃資料呼叫 `load_panel`、任何 `studies` 或自行計算報酬。
- [ ] **Step 6:** 確認 `config.OTC_REGISTRATION` 不存在、`pytest -q` 與 `pytest -q -m seed` 全綠。Commit 程式與兩份報告。

---

## 完成的標準

- `python -m twsig update --market twse` 與 `--market tpex` 各自可重複執行，第二次執行沒有新增。
- `pytest -q -m seed` 全綠：新函式庫重現了試作的假設一、二、三、起漲日、波段與兩項描述統計。
- `reports/資料驗收.md`（上市與上櫃）與 `reports/重現結果.md` 存在，且沒有未解釋的差異。
- 上櫃資料已下載並通過筆數與上限檢查；沒有任何上櫃報酬被計算或輸出。
