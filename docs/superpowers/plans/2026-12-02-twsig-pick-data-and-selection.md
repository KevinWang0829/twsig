# 選股研究（一）：新資料與「挑哪幾檔」的研究 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 下載研究需要的新資料（美股產業 ETF、VIX、利率、櫃買報酬指數、每天的新聞標題），做出每週選股的研究工具與三個選股方向，在上市 2007–2018 的開發資料上做完開發，寫好登記檔，再在上市 2019 年以後的資料上只做一次第二次檢查，寫出照實的報告。

**Architecture:** 全部新程式放在新的子套件 `src/twsig/pick/`，新資料放在新的資料庫 `data/pick/us.db`、`data/pick/news.db`（不動 `data/tw.db`、`data/tpex.db`）。研究只讀上市的 `Panel`（`panel.load_panel(config.TWSE_DB, ...)`），用和專案原本一樣的「先登記再計算、第二次檢查只看一次」做法；指令是新的 `python -m twsig pick ...` 子命令。

**Tech Stack:** Python 3.9、pandas、numpy、sqlite3、標準函式庫的 urllib（經由既有的 `twsig.fetch.Fetcher`）；pytest。

**Spec:** `docs/2026-12-01-選股研究-design.md`（全部；特別是第四、五、六、九節）。

這是三份計畫的第一份。第二份是「什麼時候買賣」（設計第五節 B）；第三份把通過的方法接進 App（設計第七節）。第二、三份要等這一份的結果才寫。

## Global Constraints

- **不改** `report.COMPUTATION_FILES` 列的任何檔案（`src/twsig/backtest/report.py` 約第 33 行：backtest 的 spec/market/engine/metrics/questions、signals 的 exitline/trend/revenue、studies/swing、`panel.py`、`stats.py`、`config.py`、`db.py`）；`tests/test_backtest_report.py` 會擋。新常數放 `src/twsig/pick/settings.py`，新資料表的 schema 放 `src/twsig/pick/store.py`。可以 import 它們。
- **不改** `registrations/` 既有的檔、`reports/回測結果.json`、`reports/上櫃檢驗結果.json`、`rules/*`、`data/tw.db`、`data/tpex.db`、`spike/` 底下的任何東西。新研究只**新增**檔案：`registrations/選股假設.md`、`reports/選股開發結果.md`、`reports/選股檢驗結果.json`、`reports/選股檢驗結果.md`。
- **不執行** `python -m twsig update`、`otc-verify`、`finalize-rules`、`backtest`、`research`；`twsig daily` 只能加 `--no-update`。新指令一律叫 `python -m twsig pick <子命令>`。
- **上櫃的歷史報酬不看**：研究（開發與第二次檢查）只用上市的 `Panel`。不得用 `data/tpex.db` 算任何報酬或超額報酬；`pick` 底下的程式不得 import `twsig.studies.otc`。（上櫃股票之後會進名單，由第三份計畫處理，用的是名單公布之後的新資料。）
- **開發資料**：上市 2007-01-01～2018-12-31（`config.DESIGN`）；新聞方向只有 2013-07 起的新聞，開發期是 2013-07-01～2018-12-31。**第二次檢查**：上市 2019-01-01～`settings.HOLDOUT_END`，只在 `registrations/選股假設.md` 寫好並提交之後跑一次（Task 9 的指令會檢查）。開發期間任何程式、筆記本、臨時指令都不得讀 2019-01-01 以後的報酬。
- 每一組開發時試過的設定都寫進 `data/pick/trials.jsonl`（Task 7），報告寫出總數。
- 網路：只有下載的 Task（2、3、4）會連網，且只連這份計畫列出的網址；測試一律用 `tests/helpers.FakeTransport`，不連網。
- 免費資料：不註冊、不用金鑰、不付費。
- 畫面與 App 不在這份計畫裡改。
- `python -m twsig` 的快速指令不得因為新指令而載入 pandas（`tests/test_main_desk.py::test_fast_commands_do_not_import_pandas`）：`pick` 子命令在自己的函式裡才 import `twsig.pick` 的模組。
- `data/` 已在 `.gitignore`：新資料庫不進版本控制。
- 每個 Task 結束時 `.venv/bin/pytest -q` 全過（約 8 分鐘；跑在背景）。
- 專案在 iCloud 同步底下：出現 `name 2.ext` 的重複檔時，比對後刪除。

## Review Focus

1. **台美時差造成的偷看**：美股 D 日收盤要對到台股 D+1 日（台北日期嚴格大於美國日期的第一個台股交易日）。週五台股名單只能用到週四美國收盤。Task 5 的測試釘住。
2. **月營收公布前偷看**：營收一律用 `panel.Panel.rev`（已按每月 11 日公布規則截掉）或 `signals.revenue.ratio_asof`；不得自己讀 `rev` 表。Task 6、8 各有一個「改掉 asof 之後的資料，訊號不變」的測試（`helpers.assert_no_lookahead`）。
3. **新聞時間**：新聞歸到台北發布日的下一個交易日（收盤後的新聞算當天、隔天開盤前看得到——沿用 `registrations/新聞假設.md` 的規則）；週名單只能用到名單日（含）的新聞。Task 4 的測試釘住。
4. **產業分類是今天的**：`info.industry` 是現在的分類，用在歷史上有輕微偷看；報告要寫出來，不能假裝沒有。
5. **第二次檢查跑兩次**：`pick holdout` 第二次執行時必須拒絕（結果檔已存在且雜湊相符），Task 9 的測試釘住。

---

### Task 1: `twsig.pick` 子套件、設定與資料庫

**Files:**
- Create: `src/twsig/pick/__init__.py`, `src/twsig/pick/settings.py`, `src/twsig/pick/store.py`
- Test: `tests/test_pick_store.py`

**Interfaces:**
- Produces:
  - `settings.PICK_DIR = config.ROOT / "data" / "pick"`, `settings.US_DB = PICK_DIR / "us.db"`, `settings.NEWS_DB = PICK_DIR / "news.db"`, `settings.TRIALS = PICK_DIR / "trials.jsonl"`
  - `settings.DESIGN = config.DESIGN`, `settings.NEWS_DESIGN = ("2013-07-01", "2018-12-31")`, `settings.HOLDOUT_START = "2019-01-01"`, `settings.HOLDOUT_END = "2026-11-20"`（和 `config.HOLDOUT` 同一個截止日）
  - `settings.N_PICKS = 5`, `settings.HOLD = 60`（交易日），`settings.US_TICKERS`（Task 2 的清單），`settings.FRED_SERIES`（Task 2）
  - `store.US_SCHEMA`：`us_px(date TEXT, ticker TEXT, close REAL, PRIMARY KEY(date, ticker))`、`macro(date TEXT, series TEXT, value REAL, PRIMARY KEY(date, series))`、`tw_idx(date TEXT, name TEXT, close REAL, PRIMARY KEY(date, name))`、`done(stage TEXT, key TEXT, n INTEGER, PRIMARY KEY(stage, key))`
  - `store.NEWS_SCHEMA`：`news(id INTEGER PRIMARY KEY, ts INTEGER, title TEXT, tags TEXT)`、`done(...)`（和 `spike/download_news.py` 相同的欄位，方便把研究階段的資料搬過來）
  - `store.connect(path: Path, schema: str) -> sqlite3.Connection`（建資料夾與表）、`store.connect_ro(path: Path) -> sqlite3.Connection`（`?mode=ro`）

- [ ] **Step 1: 寫測試** `test_connect_creates_the_tables_and_the_folder`（`tmp_path/"a"/"us.db"` 不存在，connect 後四張表都在）、`test_connect_ro_refuses_writes`（寫入時 `sqlite3.OperationalError`）、`test_settings_are_outside_the_frozen_files`（`settings.__file__` 不在 `report.COMPUTATION_FILES`，且 `settings.HOLDOUT_END == config.HOLDOUT[1]`）。
- [ ] **Step 2: 跑測試，確認失敗**：`.venv/bin/pytest tests/test_pick_store.py -q`，預期 `ModuleNotFoundError: twsig.pick`。
- [ ] **Step 3: 實作** 上面三個檔。
- [ ] **Step 4: 跑測試，確認通過**。
- [ ] **Step 5: 提交**：`git add src/twsig/pick tests/test_pick_store.py && git commit -m "pick: package, settings and the two new databases"`

### Task 2: 美股產業 ETF、VIX 與利率的下載

**Files:**
- Create: `src/twsig/pick/sources_us.py`, `tests/test_pick_sources_us.py`, `tests/fixtures/fred_VIXCLS.csv`, `tests/fixtures/us_SOXX.csv`
- Modify: `src/twsig/pick/settings.py`（加清單）

**Interfaces:**
- Consumes: `store.connect`, `fetch.Fetcher`
- Produces:
  - `settings.US_TICKERS`：依規則挑、不憑今天的眼光——**2007 年以前就上市的美國產業 ETF**：SPDR 九檔 `XLB XLE XLF XLI XLK XLP XLU XLV XLY`、iShares `SOXX`（半導體）、`IGV`（軟體）、`IYZ`（電信）、`IBB`（生技），加上大盤 `SPY`、`QQQ`。
  - `settings.FRED_SERIES = ("VIXCLS", "DFF", "DFEDTARU", "DFEDTARL", "DGS10", "DGS2")`
  - `sources_us.fred_url(series: str) -> str` = `https://fred.stlouisfed.org/graph/fredgraph.csv?id=<series>`
  - `sources_us.parse_fred(text: str, series: str) -> list[tuple[str, str, float]]`（略過 `.` 和空值）
  - `sources_us.price_url(ticker: str) -> str` 與 `sources_us.parse_prices(text: str, ticker: str) -> list[tuple[str, str, float]]`：來源在 Step 1 決定（見下）
  - `sources_us.run(db: Path, fetcher: Fetcher | None = None) -> dict`：每個 ticker、每個序列整段重抓、覆寫（`INSERT OR REPLACE`），回 `{ticker_or_series: rows}`；任何一個失敗不中斷其他，失敗的寫進回傳的 `"failed"` 清單。
- `Fetcher` 目前只有 `get_json`；CSV 要加文字版本時，**不改 `fetch.py`**（它不在凍結名單，但保持它單純）：在 `sources_us.py` 裡用 `Fetcher` 同樣的節奏與重試邏輯包一個 `get_text(url)`，傳輸層可注入（測試用 `FakeTransport`）。

- [ ] **Step 1: 決定股價來源（控制者核可）**：依序試 `https://stooq.com/q/d/l/?s=soxx.us&i=d`（CSV，免金鑰）。只發一個請求、看回應：是 CSV 且有 2007 年以前的資料就用它；要金鑰、驗證碼或資料不足時，回報控制者，不要自己換成需要註冊的來源。把決定與實際看到的第一列寫進 `docs/data-sources.md` 新的一節「美股與總體（pick）」。
- [ ] **Step 2: 存兩個 fixture**：`fred_VIXCLS.csv`（真實回應的前 30 列，含一列 `.`）與 `us_SOXX.csv`（前 30 列）。
- [ ] **Step 3: 寫測試**：`test_parse_fred_skips_missing_values`、`test_parse_prices_reads_date_and_close`、`test_run_writes_every_ticker_and_series_and_reports_failures`（FakeTransport：一個 ticker 回例外，其他照常寫入，`"failed"` 只列那一個）、`test_run_is_idempotent`（跑兩次列數相同）。
- [ ] **Step 4: 跑測試確認失敗 → 實作 → 跑測試確認通過**。
- [ ] **Step 5: 實際下載一次**（控制者核可網路使用後）：`.venv/bin/python -c "from twsig.pick import sources_us, settings; print(sources_us.run(settings.US_DB))"`，確認每個 ticker 都有 2007 年以前的資料（`IGV`、`SOXX` 2001 起），寫進報告草稿的「資料」一節。
- [ ] **Step 6: 提交**（不提交 `data/pick/`；確認 `.gitignore` 已忽略 `data/`）。

### Task 3: 櫃買報酬指數

**Files:**
- Create: `src/twsig/pick/sources_tpex_index.py`, `tests/test_pick_sources_tpex_index.py`, `tests/fixtures/tpex_index_<YYYYMM>.json`

**Interfaces:**
- Produces: `sources_tpex_index.run(db: Path, start: str = "2007-01-02", fetcher=None) -> dict` 把每天的「櫃買指數」與「櫃買報酬指數」收盤寫進 `us.db` 的 `tw_idx`（`name` 用 `"櫃買指數"`、`"櫃買報酬指數"`），進度記在 `done(stage="tpex_idx", key="YYYY-MM")`；當月不標記完成。

- [ ] **Step 1: 找來源**：在櫃買中心網站找每日指數歷史的 JSON 端點（先試 `https://www.tpex.org.tw/` 指數資訊頁的資料介面）。只發少量請求確認格式與起點，把網址、起點、欄位寫進 `docs/data-sources.md`「美股與總體（pick）」那一節。報酬指數的起點若晚於 2007，照實記下；找不到報酬指數時回報控制者（第三份計畫才用到，這一份不阻塞）。
- [ ] **Step 2: 存一個月的 fixture，寫測試**：`test_parse_month_reads_both_indices`、`test_current_month_is_not_marked_done`。
- [ ] **Step 3: 失敗 → 實作 → 通過**；實際下載一次。
- [ ] **Step 4: 提交**。

### Task 4: 新聞標題：搬入研究階段的資料、每天補抓、標題對應股票

**Files:**
- Create: `src/twsig/pick/news.py`, `tests/test_pick_news.py`, `tests/fixtures/cnyes_newslist.json`

**Interfaces:**
- Consumes: `spike/download_news.py`、`spike/news_tests.py` 的做法（**只讀、照抄邏輯到新檔，不 import spike**）
- Produces:
  - `news.import_spike(src: Path, dst: Path) -> int`：把 `spike/data/news.db` 的 `news` 列複製進 `settings.NEWS_DB`（`INSERT OR IGNORE`），回新增列數。`src` 以唯讀開啟。
  - `news.update(dst: Path, today: str, fetcher=None) -> dict`：從資料庫最新一天的前一天補抓到 `today`（台北日期），一天一天抓，和 spike 相同的 API：`https://api.cnyes.com/media/api/v1/newslist/category/tw_stock?startAt=<unix>&endAt=<unix>&limit=30&page=N`，`pause=0.8`。
  - `news.matcher(names: dict[str, str], tagged: pd.DataFrame | None) -> Callable[[str], set[str]]`：照 `spike/news_tests.py` 的 `norm`／`build_matcher` 規則（去掉 `*`、`-KY`、`-DR`、`-創`；最長比對；`(dddd` 也算；在 2018 年以後有網站標記的新聞裡標記一致率低於 50% 的簡稱剔除）。`names` 可以同時包含上市和上櫃股票。
  - `news.daily_counts(db: Path, names: dict[str, str], sessions: pd.DatetimeIndex) -> pd.DataFrame`：日期 × 代號的標題數。台北發布日對到「該日（含）之後的第一個交易日」；收盤後的新聞算當天；同一檔同一標題只算一次。

- [ ] **Step 1: 寫測試**：`test_import_spike_is_idempotent`（兩次匯入，第二次回 0）、`test_matcher_strips_suffixes_and_prefers_the_longest_name`（「統一超」不算進「統一」）、`test_daily_counts_moves_weekend_news_to_monday_and_counts_a_title_once`、`test_update_fetches_one_day_at_a_time`（FakeTransport 的 `.calls` 每天一個 startAt）。
- [ ] **Step 2: 失敗 → 實作 → 通過**。
- [ ] **Step 3: 實際匯入與補抓**：`import_spike(ROOT/"spike/data/news.db", settings.NEWS_DB)`，再 `update(settings.NEWS_DB, today=<今天>)`；記下列數與最早、最晚日期。
- [ ] **Step 4: 提交**。

### Task 5: 週名單的研究工具（日期、宇宙、往後 60 天的超額報酬、統計）

**Files:**
- Create: `src/twsig/pick/calendar.py`, `src/twsig/pick/evaluate.py`, `tests/test_pick_evaluate.py`

**Interfaces:**
- Consumes: `panel.Panel`、`stats.entry_price`、`stats.cluster_mean`
- Produces:
  - `calendar.week_ends(sessions: pd.DatetimeIndex, start: str, end: str) -> pd.DatetimeIndex`：每個日曆週的最後一個交易日。
  - `calendar.us_for_tw(tw_sessions: pd.DatetimeIndex, us_dates: pd.DatetimeIndex) -> pd.Series`：每個台股交易日 → 最近一個**日期嚴格早於它**的美股交易日。
  - `evaluate.forward(P: Panel, picks: dict[pd.Timestamp, list[str]], index: pd.Series, hold: int = settings.HOLD) -> pd.DataFrame`：每列一個（週末日, 代號）：`entry`（`stats.entry_price` 的價格，名單日後下一個可成交的開盤）、`exit`（進場後第 `hold` 個交易日的還原收盤；期間停牌照 `adj` 的沿用）、`ret`、`idx_ret`（同期報酬指數，從進場日前一天收盤到出場日收盤）、`excess = ret - idx_ret - config.COST_ROUNDTRIP`、`univ_excess`（同一週宇宙等權平均的同期超額，用來看「挑的有沒有比隨便挑好」）。出場日超過資料尾端的不列。
  - `evaluate.weekly(df) -> pd.DataFrame`：每週一列：`pick_excess`（當週名單的平均 `excess`）、`sel = pick_excess - univ_excess`。
  - `evaluate.summary(weekly: pd.DataFrame, sample: tuple[str, str]) -> dict`：`n_weeks`、`mean_excess`、`t_excess`、`mean_sel`、`t_sel`；t 值用 `stats.cluster_mean`，叢集是「進場日所在的日曆季」（60 天持有期會讓相鄰幾週重疊，季叢集讓重疊的週落在同一群）。
  - `evaluate.verdict(design: dict, holdout: dict) -> tuple[str, dict]`：和 `stats.verdict` 同一條規則（開發期 `t_sel ≥ 2` 且 `mean_sel > 0`；第二次檢查 `mean_sel > 0` 且 ≥ 開發期的一半；開發期 `mean_excess > 0`），回 `("通過"|"不通過", 各條件)`。

- [ ] **Step 1: 寫測試**：用 `tests/helpers.make_db` + `bars` 做 3 檔、200 天的合成資料：`test_week_ends_take_the_last_session_of_each_week`（含週五休市的那一週）、`test_us_for_tw_never_uses_the_same_calendar_day`、`test_forward_buys_next_open_and_sells_after_hold_sessions`（手算一檔的數字）、`test_forward_skips_a_locked_limit_up_open`、`test_forward_drops_picks_whose_exit_is_past_the_data`、`test_summary_clusters_by_entry_quarter`、`test_verdict_needs_all_three_conditions`。
- [ ] **Step 2: 失敗 → 實作 → 通過**。
- [ ] **Step 3: 提交**。

### Task 6: 三個選股方向的分數

**Files:**
- Create: `src/twsig/pick/directions.py`, `tests/test_pick_directions.py`

**Interfaces:**
- Consumes: `Panel`、`signals.revenue.ratio_asof`、`news.daily_counts`、`calendar.us_for_tw`、`us.db`、`daily.candidates.names` 或 `info` 表（產業）
- Produces：每個方向是一個函式，`(P, data, params) -> pd.DataFrame`（日期 × 代號的分數，越高越好；不在宇宙或資料不足的是 NaN），只用到該日（含）以前的資料：
  - `us_gap(P, us: pd.DataFrame, params: dict)`：**美股到台股的供應鏈落差**。對每一檔、每一個 `settings.US_TICKERS`（不含 SPY/QQQ），用過去 `params["window"]`（預設 250）個台股交易日，回歸「台股當日報酬」對「對應美股前一日報酬」，取 t 值最大且觀察數 ≥ 200 的 ETF 為它的對應、記下 β。分數 = β × 該 ETF 過去 `params["look"]`（預設 5）個美股交易日的報酬 − 該股同一段台股報酬。對應每 `params["refit"]`（預設 20）個交易日重算一次，只用重算當日以前的資料。
  - `quiet_strength(P, counts: pd.DataFrame, params: dict)`：**營收轉強但還沒被注意**。只看 `ratio_asof ≥ params["ratio"]`（預設 1.0）的宇宙股票；分數 = −（過去 `params["days"]`（預設 20）個交易日的新聞數）+ 很小的 `ratio` 平手決勝。新聞資料開始前（2013-07 以前）全部 NaN。
  - `industry_lift(P, industry: pd.Series, params: dict)`：**產業一起轉強**。每個產業（宇宙裡至少 `params["min_members"]`（預設 5）檔）的成員最新已公布月營收加總，算年增率；分數 = 年增率減去 `params["lag"]`（預設 3）個月前的年增率（加速度），同產業的股票共用產業分數，再加 `ratio_asof` 的排名百分位 × 0.01 作產業內的排序。
  - `top(scores: pd.DataFrame, dates: pd.DatetimeIndex, n: int = settings.N_PICKS) -> dict[pd.Timestamp, list[str]]`：每個日期取分數最高的 n 檔（平手依代號），少於 n 檔就照實少。

- [ ] **Step 1: 寫測試**（合成資料）：每個方向一個「手算的小例子對得上」測試；每個方向一個 `helpers.assert_no_lookahead`（把某日之後的價格、營收、新聞改掉，該日以前的分數不變）；`test_us_gap_uses_the_previous_us_day`（美股同一天的變動不能進來）；`test_quiet_strength_is_nan_before_news_start`；`test_top_breaks_ties_by_code_and_returns_fewer_when_short`。
- [ ] **Step 2: 失敗 → 實作 → 通過**。
- [ ] **Step 3: 提交**。

### Task 7: 開發：在開發期資料上試、記錄每一次嘗試

**Files:**
- Create: `src/twsig/pick/develop.py`, `tests/test_pick_develop.py`
- Modify: `src/twsig/__main__.py`（加 `pick` 子命令群：`pick data`、`pick develop`、`pick holdout`；`pick data` 依序跑 Task 2、3、4 的下載）、`docs/指令說明.md`（新指令的說明）

**Interfaces:**
- Produces:
  - `develop.run(direction: str, params: dict, note: str) -> dict`：載入上市 `Panel`（`asof` = 開發期最後一天 `settings.DESIGN[1]`，**不讀之後的資料**）、算分數、取每週前 5、`evaluate.forward` → `weekly` → `summary(..., sample)`；把 `{time, direction, params, note, summary}` 追加到 `settings.TRIALS`；回 summary。新聞方向的 sample 是 `settings.NEWS_DESIGN`。
  - CLI：`python -m twsig pick develop <direction> [--param k=v ...] --note "..."`，印出 summary 一行。
- [ ] **Step 1: 寫測試**：`test_develop_never_loads_past_the_design_end`（monkeypatch `panel.load_panel` 檢查 `asof`）、`test_every_run_is_appended_to_the_trial_log`、`test_cli_pick_develop_prints_one_line`。
- [ ] **Step 2: 失敗 → 實作 → 通過**；提交。
- [ ] **Step 3: 開發（研究，控制者主持）**：每個方向先跑預設參數，再視結果調整；**每一次**都經由 `pick develop`，讓它進 `trials.jsonl`。每個方向最多 12 組（三個方向合計不超過 36 組，記在報告裡）。可以加入新的參數，但不能加入新的資料。
- [ ] **Step 4: 寫 `reports/選股開發結果.md`**：每個方向試了哪幾組、每組的 `n_weeks / mean_excess / t_excess / mean_sel / t_sel`、最後選定的那一組與理由、沒用的方向照實寫；資料一節（各來源的起點、新聞與產業分類的限制、Review Focus 第 4 點）。提交。

### Task 8: 登記（使用者看過之後才提交）

**Files:**
- Create: `registrations/選股假設.md`

- [ ] **Step 1: 寫登記檔**，格式照 `registrations/上櫃檢驗登記.md`：開頭寫「測試前寫定」與日期；「已經看過什麼」（開發期的結果、2019 年以後的上市資料在專案裡已用過多次、新聞的 2019 年以後資料曾在新聞假設看過一次）；每個要檢驗的方向的**完整規則與參數**（從開發選定的那一組）；判定標準就是 `evaluate.verdict`（照抄條件）；第二次檢查的期間 `2019-01-01～2026-11-20`；開發期試過的總組數；「變更紀錄」一節（空）。
- [ ] **Step 2: 控制者把登記檔的白話摘要給使用者看**，使用者同意後才提交。提交之後這份檔不再改規則（只能在變更紀錄裡記措辭或實作上不得不補的細節）。

### Task 9: 第二次檢查（只跑一次）與報告

**Files:**
- Create: `src/twsig/pick/holdout.py`, `src/twsig/pick/holdout_report.py`, `tests/test_pick_holdout.py`
- Output: `reports/選股檢驗結果.json`, `reports/選股檢驗結果.md`

**Interfaces:**
- Produces:
  - `holdout.run(registration: Path, out_json: Path) -> dict`：拒絕的情況——登記檔不存在、登記檔有未提交的修改（`git status --porcelain` 有它）、`out_json` 已存在（第二次執行）。讀登記檔裡的方向與參數（登記檔裡放一段 ```json 區塊給程式讀，Task 8 寫進去），載入上市 `Panel`（`asof = settings.HOLDOUT_END`），算開發期與第二次檢查期的 summary、`evaluate.verdict`；寫 JSON（`ensure_ascii=False, sort_keys=True, indent=1, allow_nan=False`，帶 `commit`、登記檔的 sha256）；用 `fsutil.publish` 不覆寫。
  - `holdout_report.render(result: dict) -> str`：白話的報告，先講結論，每個方向的數字分兩段列，照實寫限制（Review Focus 4、2019 年以後的資料偏樂觀、開發試過的組數）。
  - CLI：`python -m twsig pick holdout`。
- [ ] **Step 1: 寫測試**：`test_refuses_without_a_committed_registration`、`test_refuses_a_second_run`、`test_result_carries_the_registration_hash`、`test_render_states_every_verdict`（合成的 result）。
- [ ] **Step 2: 失敗 → 實作 → 通過**；提交。
- [ ] **Step 3: 只跑一次** `python -m twsig pick holdout`；寫出報告；提交結果檔與報告。
- [ ] **Step 4: 控制者把結論用白話告訴使用者**：哪些方向通過、數字、限制；通過的方向進第三份計畫（接進 App 並開始往前驗證），全部沒通過就照設計第九節第 1 點停下來討論。

---

## 自我檢查紀錄

- 設計第四節的每個新資料都有 Task（美股 ETF、VIX、利率→2；櫃買指數→3；新聞→4）。
- 設計第五節 A 的三個方向→6；資料分工→全域限制與 7、9；成功判定→5 的 `verdict`。
- 設計第五節 B、第七節不在這份計畫（第二、三份）。
- 第九節：第 2 點（固定持有 60 天、和所屬市場報酬指數比）→5；第 3 點（上櫃只套用）→全域限制；第 4 點（每天抓新聞）→4 的 `update`（排程接線在第三份）；第 6 點（滾動對應、用產業 ETF）→2 的清單與 6 的 `us_gap`。
