# 選股研究（二）：什麼時候買賣 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 做出買賣時機的研究工具與五個時機方向（四個個股的、一個 0050 的），在上市 2007–2018 的開發資料上和現在的「跌破季線就賣」與「長期趨勢規則」比，寫好登記檔（使用者看過才提交），再在 2019 年以後的資料上只做一次第二次檢查，寫出照實的報告。

**Architecture:** 新程式放在新的子套件 `src/twsig/timing/`。個股的方向都在同一批交易上比：「波段三」的交易（上市股票創 120 日新高後買進、看 250 個交易日，`registrations/波段假設.md`、`studies/swing.py`），每一筆同時算季線賣法（基準）和新方法，比報酬差。0050 的方向用加權報酬指數做每月進出，和 `signals.trend.state` 比。美股、VIX、利率讀第一份計畫下載好的 `data/pick/us.db`（唯讀）；台美對應關係沿用 `pick.directions.us_fit`。

**Tech Stack:** Python 3.9、pandas、numpy、sqlite3；pytest。

**Spec:** `docs/2026-12-01-選股研究-design.md`（第五節 B、第六節、第九節第 5、6 點、第九之二節）。

這是三份計畫的第二份。第一份（選股）停在開發結果（`reports/選股開發結果.md`），使用者 2026-12-02 決定不登記、不檢查。第三份把通過的方法接進 App，要等這一份的結果才寫。

## Global Constraints

- **不改** `report.COMPUTATION_FILES` 列的任何檔案（`src/twsig/backtest/report.py` 約第 33 行：backtest 的 spec/market/engine/metrics/questions、signals 的 exitline/trend/revenue、studies/swing、`panel.py`、`stats.py`、`config.py`、`db.py`）；`tests/test_backtest_report.py` 會擋。可以 import 它們。新常數放 `src/twsig/timing/settings.py`。
- **不改** `registrations/` 既有的檔、`reports/回測結果.json`、`reports/上櫃檢驗結果.json`、`reports/選股開發結果.md`、`rules/*`、`data/*.db`、`data/pick/*`、`spike/`、`src/twsig/pick/`（只 import）。新研究只**新增**：`registrations/時機假設.md`、`reports/時機開發結果.md`、`reports/時機檢驗結果.json`、`reports/時機檢驗結果.md`。
- **不執行** `python -m twsig update`、`otc-verify`、`finalize-rules`、`backtest`、`research`、`pick data`；`twsig daily` 只能加 `--no-update`。新指令一律叫 `python -m twsig timing <子命令>`。這份計畫**不連網**。
- **上櫃的歷史報酬不看**：只用上市 `Panel`（`panel.load_panel(config.TWSE_DB, ...)`）；`timing` 底下不得 import `twsig.studies.otc`，不得開 `data/tpex.db`。
- **開發資料**：交易的訊號日與 250 日評估期結束日都在 2007-01-01～2018-12-31（`settings.DESIGN`）；美股方向的訊號日從 2012-01-01 起（`settings.US_DESIGN`，美股產業指數 2011 年才有）。開發期間任何程式、筆記本、臨時指令都不得讀 2019-01-01 以後的資料（載入時就截：`load_panel(..., asof=settings.DESIGN[1])`，美股與總體資料同樣截在這一天）。**第二次檢查**（2019-01-01～`settings.HOLDOUT_END`）只在 `registrations/時機假設.md` 提交之後跑一次（Task 7 的指令會檢查）。
- 每一次開發嘗試都寫進 `data/timing/trials.jsonl`（Task 4），每個方向最多 8 組、合計最多 40 組，報告寫出總數。
- 畫面與 App 不在這份計畫裡改。
- `python -m twsig` 的快速指令不得因為新指令而載入 pandas（`tests/test_main_desk.py::test_fast_commands_do_not_import_pandas`）：`timing` 子命令在自己的函式裡才 import `twsig.timing`。
- `data/` 已在 `.gitignore`：試驗紀錄不進版本控制。
- 每個 Task 結束時 `.venv/bin/pytest -q` 全過（約 8 分鐘；跑在背景）。
- 專案在 iCloud 同步底下：出現 `name 2.ext` 的重複檔時，比對後刪除。

## Review Focus

1. **台美時差造成的偷看**：台股 t 日收盤時做的判斷（賣出訊號、是否新買進）只能用日期**嚴格早於** t 的美股收盤；t 日開盤前的判斷（延後買賣）同樣只能用日期嚴格早於 t 的美股收盤。一律經由 `pick.directions.us_aligned`。Task 1、3 的測試釘住。
2. **基準要和已登記的波段三一模一樣**：季線賣法在新工具裡算出的每一筆報酬、回檔、是否出場、持有天數，要和 `swing.trades` 的 `R_MA60`、`D_MA60`、`x_MA60`、`days_MA60` 完全相同（合成資料測試 + Task 2 的實際資料核對）。否則所有比較都失準。
3. **新方法買不到時**：交易的集合由基準決定；新方法在 6 天內買不到（或被市場狀態擋下）時，那一筆的報酬是「錢放在大盤」的 `R_mkt`，不是把那一筆丟掉。Task 2 的測試釘住。
4. **月營收公布前偷看**：營收一律用 `signals.revenue.ratio_asof`；Task 3 有「改掉某日之後的營收與價格，該日以前的賣出訊號不變」的測試（`helpers.assert_no_lookahead`）。
5. **第二次檢查跑兩次**：`timing holdout` 第二次執行必須拒絕（結果檔已存在），Task 7 的測試釘住。

---

### Task 1: `twsig.timing` 子套件、設定與市場狀態

**Files:**
- Create: `src/twsig/timing/__init__.py`, `src/twsig/timing/settings.py`, `src/twsig/timing/state.py`
- Test: `tests/test_timing_state.py`

**Interfaces:**
- Consumes: `pick.settings.US_DB`, `pick.store.connect_ro`, `pick.directions.us_aligned`
- Produces:
  - `settings.TIMING_DIR = config.ROOT / "data" / "timing"`, `settings.TRIALS = TIMING_DIR / "trials.jsonl"`
  - `settings.DESIGN = config.DESIGN`, `settings.US_DESIGN = pick.settings.US_DESIGN`, `settings.HOLDOUT = (pick.settings.HOLDOUT_START, pick.settings.HOLDOUT_END)`
  - `settings.CAP_PER_DIRECTION = 8`, `settings.CAP_TOTAL = 40`, `settings.DD_SLACK = 0.03`
  - `settings.RATE_SMOOTH = 20`, `settings.RATE_LOOK = 126`, `settings.RATE_STEP = 0.25`
  - `state.load_macro(db: Path, asof: str | None = None) -> pd.DataFrame`：`macro` 表（列 = 美國日期 ≤ asof，欄 = series id），唯讀。
  - `state.vix(sessions, macro) -> pd.Series`：每個台股交易日能看到的 VIX（`us_aligned(sessions, macro[["VIXCLS"]])`）。
  - `state.rate(sessions, macro) -> pd.Series`：每個台股交易日的利率狀態 `"hiking" | "cutting" | "flat"`（NaN 時 `"flat"`）：`DFF` 取最近 `RATE_SMOOTH` 筆平均 s，`s − s 往前 RATE_LOOK 筆 ≥ RATE_STEP` 是 hiking、`≤ −RATE_STEP` 是 cutting；先在美國日期上算好，再用 `us_aligned` 對到台股。
  - `state.bad(sessions, macro, vix_level: float, rate: str) -> pd.Series`（bool）：`vix_level > 0` 且 VIX ≥ vix_level，或 `rate != "none"` 且利率狀態等於 `rate`。

- [ ] **Step 1: 寫測試**：`test_vix_on_a_session_uses_the_previous_us_day`（美國 D 日的 VIX 對到台股 D+1，台股 D 日看到的是 D−1）、`test_rate_state_marks_hiking_and_cutting`（合成 DFF：平 200 天、升 1 點、平、降 1 點）、`test_bad_combines_vix_and_rate`、`test_load_macro_cuts_at_asof`、`test_settings_are_outside_the_frozen_files`。
- [ ] **Step 2: 跑測試，確認失敗**：`.venv/bin/pytest tests/test_timing_state.py -q`，預期 `ModuleNotFoundError: twsig.timing`。
- [ ] **Step 3: 實作** 三個檔。
- [ ] **Step 4: 跑測試，確認通過**；提交：`git commit -m "timing: package, settings and the market state (VIX, rate cycle)"`

### Task 2: 交易工具（同一批交易上比基準與新方法）

**Files:**
- Create: `src/twsig/timing/trades.py`
- Test: `tests/test_timing_trades.py`

**Interfaces:**
- Consumes: `swing.signals`、`swing.mdd`、`swing.H`、`swing.ENTRY_DAYS`、`swing.CB/CS/MB/MS`、`exitline.ma60`、`stats.cluster_mean`
- Produces:
  - `@dataclass(frozen=True) class Rule`：`exit: np.ndarray`（日期 × 代號的 bool，收盤時「持有就在下一個開盤賣」）、`floor: float | None = None`（從買進日起最高還原收盤回落這個比例也賣，None 不用）、`skip: np.ndarray | None = None`（訊號日為 True 的交易不買，錢放大盤）、`wait_buy: np.ndarray | None = None`、`wait_sell: np.ndarray | None = None`（某個交易日為 True：原本要在這個開盤買／賣的，延到下一個可成交的開盤，**最多延一次**）。
  - `trades.base_rule(P) -> Rule`：`exit = P.adj < exitline.ma60(P.adj)`，其他都不用（就是季線賣法）。
  - `trades.compare(P, index: pd.Series, rule: Rule, samples: dict) -> pd.DataFrame`：一列一筆交易，欄位 `date, code, sample, year, R_base, D_base, x_base, days_base, R_v, D_v, x_v, days_v, entered_v, R_mkt, D_mkt`。交易集合、買進日、評估期、賣出後放大盤、成本、樣本歸屬全部照 `swing.trades`（訊號日 t，t+1..t+6 第一個有開盤且不鎖漲停的開盤買，看到 t+250，出場訊號隔天第一個有開盤且不鎖跌停的開盤賣，賣後放 `index` 到期末）。新方法：`skip[t]` 為 True，或 6 天內買不到（含延後一次之後），或買進之後路徑有 NaN → `R_v = R_mkt`、`D_v = D_mkt`、`entered_v = False`。
  - `trades.summary(df, sample: str) -> dict`：該樣本的 `n`、`clusters`、`d_mean`、`d_t`（`stats.cluster_mean(R_v − R_base, year)`）、`R_base`、`R_v`、`D_base`、`D_v`（平均）、`changed`（`R_v != R_base` 的比例）。
  - `trades.verdict(design: dict, holdout: dict) -> tuple[str, dict]`：c1 開發期 `d_mean > 0` 且 `d_t ≥ 2`；c2 第二次檢查 `d_mean > 0` 且 ≥ 開發期 `d_mean` 的一半；c3 兩段都 `D_v ≥ D_base − settings.DD_SLACK`（回檔是負數：不比季線深超過 3 個百分點）。三條都成立才 `"通過"`。

- [ ] **Step 1: 寫測試**（合成資料照 `tests/test_studies_swing.py` 的做法，`helpers.make_db` + `bars`）：`test_base_rule_reproduces_swing_ma60`（幾種路徑：沒出場、出場後放大盤、賣出日鎖跌停順延、評估期尾端出場訊號沒有可賣的開盤；`R/D/x/days` 和 `swing.trades` 的 `_MA60` 欄位相等）、`test_floor_sells_after_the_drop_from_the_high`、`test_skipped_trade_earns_the_market`、`test_wait_buy_moves_the_purchase_once`（連兩天都延後時第二天照買）、`test_wait_sell_moves_the_sale_once`、`test_variant_that_cannot_buy_earns_the_market_and_keeps_the_trade`、`test_verdict_needs_all_three_conditions`。
- [ ] **Step 2: 失敗 → 實作 → 通過**。
- [ ] **Step 3: 實際資料核對**（只讀開發期）：`P = load_panel(config.TWSE_DB, asof="2018-12-31")`，`compare(P, P.idx[config.TR_INDEX], base_rule(P), {"design": config.DESIGN})` 的 `R_base` 等四欄和 `swing.trades(P, samples={"design": config.DESIGN})` 的 `_MA60` 欄逐列相等；把筆數與平均寫進任務報告。
- [ ] **Step 4: 提交**：`git commit -m "timing: trade harness comparing a rule with the 60-day-mean exit on the swing trades"`

### Task 3: 五個時機方向

**Files:**
- Create: `src/twsig/timing/rules.py`, `src/twsig/timing/core.py`
- Test: `tests/test_timing_rules.py`, `tests/test_timing_core.py`

**Interfaces:**
- Consumes: `trades.Rule`、`trades.base_rule`、`state.bad`、`state.vix`、`revenue.ratio_asof`、`exitline.ma60`、`pick.directions.us_fit`、`pick.directions.us_aligned`、`pick.directions.us_candidates`、`trend.state`
- Produces（每個方向的預設參數是模組常數；參數名稱不認得、型別或範圍不對時 `ValueError`）：
  - `rules.rev_hold(P, params) -> Rule`：**營收還強就不賣**。`REV_HOLD = {"ratio": 1.0, "floor": 0.25}`。`exit = 跌破季線 且 not (ratio_asof ≥ ratio)`（沒有營收資料算「不強」）；`floor` 照 Rule。
  - `rules.panic(P, macro, params) -> Rule`：**市場恐慌時的賣法**。`PANIC = {"mode": "hold", "level": 30.0, "floor": 0.25, "fast": 20}`。恐慌 = `state.bad(..., vix_level=level, rate="none")`。`mode="hold"`：`exit = 跌破季線 且 not 恐慌`，`floor` 照 Rule；`mode="early"`：`exit = 跌破季線 或（恐慌 且 收盤 < fast 日平均）`，`floor=None`。
  - `rules.gate(P, macro, params) -> Rule`：**市場狀態決定要不要新買進**。`GATE = {"vix": 30.0, "rate": "none"}`（`rate` 是 `"none" | "hiking" | "cutting"`；`vix=0` 且 `rate="none"` 時拒絕）。`skip = state.bad(...)`，`exit` 同基準。
  - `rules.us_night(P, us, params) -> Rule`：**美股前一晚調整買賣日**。`US_NIGHT = {"move": 0.02, "window": 250, "refit": 20, "min_obs": 200}`。每檔股票的對應美股序列與 β 用 `us_fit(P, us, {window, refit, min_obs, look: 1})`（最近一次重算，只用當時以前的資料）；某交易日 q 的「前一晚」= 對應序列在 `us_aligned` 上 q 對 q−1 的報酬。`wait_buy[q] = 前一晚 ≤ −move`，`wait_sell[q] = 前一晚 ≥ +move`；沒有對應的股票不延後。`exit` 同基準。
  - `core.run(tr: pd.Series, macro, params, periods: dict) -> dict`：**0050 的進出**。`CORE = {"freq": "daily", "vix": 30.0, "back": 20.0, "rate": "none"}`（`freq` 是 `"daily" | "monthly"`；`back < vix`，否則拒絕）。
    - `freq="daily"`（使用者 2026-12-02 同意：恐慌幾天內就爆發，一個月看一次太慢）：每個交易日 t 的狀態只用日期嚴格早於 t 的美股收盤（`state.vix`、`state.rate`）。持有中，VIX ≥ `vix`（或 `rate != "none"` 且利率狀態等於 `rate`）就改成空手；空手中，要 VIX ≤ `back` 而且利率條件不成立才買回（兩個門檻分開，VIX 在門檻附近上下晃時不會一直進出）。狀態改變的那一天在收盤換手。
    - `freq="monthly"`：每個月的狀態由上個月最後一個交易日決定（和 `trend.state` 同樣只看上個月以前）：`state.bad(..., vix, rate)` 為 True 就整個月不持有，`back` 不用；在每個月第一個交易日收盤換手。
    - 在加權報酬指數上模擬（當作 0050）：換手的那一天，當天的報酬照換手前的狀態算，賣出扣 `FEE + TAX_ETF`、買進扣 `FEE`，空手時報酬 0。同樣的模擬也跑 `trend.state(tr)`（長期趨勢規則）和一直持有。回 `{period: {"rule"|"trend"|"hold": {"cagr", "mdd", "switches"}}}`，每段從該段第一天以 1.0 起算。
  - `core.verdict(result: dict) -> tuple[str, dict]`：c1 開發期 `rule.cagr ≥ trend.cagr` 且 `rule.mdd ≥ trend.mdd`；c2 第二次檢查同樣兩條。兩條都成立才 `"通過"`。

- [ ] **Step 1: 寫測試**：每個方向一個手算的小例子；`test_rev_hold_has_no_lookahead`、`test_panic_has_no_lookahead`（`helpers.assert_no_lookahead`，改掉某日之後的價格、營收、VIX，該日以前的 `exit` 不變）；`test_gate_uses_the_previous_us_day`；`test_us_night_uses_the_us_close_before_the_open`（美國 q 日當天的大跌不能延後 q 日的買進，只能影響 q+1）；`test_us_night_without_a_mapping_never_waits`；`test_core_month_state_reads_only_the_previous_month`；`test_core_daily_leaves_at_vix_and_returns_only_below_back`（合成 VIX：29→31 賣出、31→25 仍空手、25→19 買回）；`test_core_daily_uses_the_previous_us_day`；`test_core_trend_matches_trend_state_switches`；`test_core_verdict_needs_both_periods`；`test_unknown_parameter_is_refused`。
- [ ] **Step 2: 失敗 → 實作 → 通過**。
- [ ] **Step 3: 提交**：`git commit -m "timing: the five directions (rev_hold, panic, gate, us_night, core)"`

### Task 4: 開發工具：在開發期資料上試、記錄每一次嘗試

**Files:**
- Create: `src/twsig/timing/develop.py`, `tests/test_timing_develop.py`
- Modify: `src/twsig/__main__.py`（加 `timing` 子命令群：`timing develop`；`timing holdout` 在 Task 7 才加）、`docs/指令說明.md`

**Interfaces:**
- Produces:
  - `develop.DIRECTIONS = ("rev_hold", "panic", "gate", "us_night", "core")`
  - `develop.run(direction: str, params: dict, note: str) -> dict`：載入上市 `Panel`、指數、美股、總體資料，全部截在 `settings.DESIGN[1]`；個股方向算 `trades.compare(..., {"design": 樣本})` → `trades.summary(df, "design")`（`us_night` 的樣本是 `settings.US_DESIGN`，其他是 `settings.DESIGN`）；`core` 算 `core.run(..., {"design": settings.DESIGN})`。把 `{time, direction, params（含預設值）, note, sample, summary}` 追加到 `settings.TRIALS`；回 summary（NaN 成 None）。該方向在紀錄裡已經有 `CAP_PER_DIRECTION` 組，或全部已有 `CAP_TOTAL` 組時拒絕（`RuntimeError`，什麼都不寫）。
  - CLI：`python -m twsig timing develop <direction> [--param k=v ...] --note "..."`，印出一行 `develop: <direction> <summary JSON>`；字串參數（`mode`、`rate`）照字串、數字照數字。
- [ ] **Step 1: 寫測試**：`test_develop_never_loads_past_the_design_end`（monkeypatch 載入函式檢查 `asof`）、`test_every_run_is_appended_to_the_trial_log`、`test_develop_refuses_past_the_cap`、`test_cli_timing_develop_prints_one_line`、`test_timing_command_does_not_import_pandas_at_startup`（併入既有的快速指令測試即可）。
- [ ] **Step 2: 失敗 → 實作 → 通過**；更新 `docs/指令說明.md`（照 `pick develop` 那一段的寫法）；提交。

### Task 5: 開發（研究，控制者主持）與開發報告

**Files:**
- Create: `reports/時機開發結果.md`

- [ ] **Step 1: 每個方向先跑預設參數**，一律經由 `timing develop`，讓它進 `trials.jsonl`。
- [ ] **Step 2: 視結果調整**：只能改既有的參數（不加新資料、不改程式）；每個方向最多 8 組、合計最多 40 組。最後選定的一組：該方向 `d_t` 最高（`core` 是年化報酬高於趨勢規則且回檔較淺的組裡年化報酬最高；都沒有就選預設），平手選和預設差最少的。
- [ ] **Step 3: 寫 `reports/時機開發結果.md`**：先講結論；每個方向試了哪幾組、每組的數字（個股：`n / d_mean / d_t / R_base / R_v / D_base / D_v / changed`；`core`：三種做法的年化報酬、最大回檔、換手次數）、選定的那一組與理由；沒有用的方向照實寫；限制（年度分群只有十幾群、VIX 恐慌與升降息的次數很少、美股方向只有 2012–2018、2019 年以後的資料在專案裡已用過多次）。提交。

### Task 3b: 兩個追加的方向（使用者 2026-12-02 加入）

使用者看完開發結果後提出：這次大跌又反彈，起漲時工具還因為跌破季線叫他賣，照做會虧。他要求兩個想法都測（「兩個都加進去測」）。這兩個方向是**看過 Task 5 結果與近期行情之後才想到的**，報告與登記檔都要寫明。

**Files:**
- Modify: `src/twsig/timing/rules.py`, `src/twsig/timing/develop.py`, `docs/指令說明.md`
- Test: `tests/test_timing_rules.py`, `tests/test_timing_develop.py`

**Interfaces:**
- Produces:
  - `rules.rel_break(P, index: pd.Series, params) -> Rule`：**跟著大盤一起跌就不算**。`REL_BREAK = {"days": 60, "floor": 0.25}`。相對價 = 還原收盤 ÷ 加權報酬指數（對齊 `P.dates`，指數缺值往前帶）；`exit = 跌破季線 且 相對價 < 相對價的 days 日平均`（平均不足 days 個值時不成立）；`floor` 照 Rule（大盤一起崩跌時的保護）。
  - `rules.confirm(P, params) -> Rule`：**跌破後先等幾天，站回季線就取消**。`CONFIRM = {"days": 3}`。`exit[t] = 最近 days 個交易日（含 t）的收盤都低於季線`；中間任何一天站回（收盤 ≥ 季線）就重新算。`days=1` 等於基準，拒絕（`days ≥ 2`）。
  - `develop.DIRECTIONS` 加上 `"rel_break"`、`"confirm"`；`rel_break` 的樣本是 `settings.DESIGN`，指數用已經截在 2018-12-31 的那一份；`confirm` 同 `settings.DESIGN`。上限不變（每個方向 8 組、合計 40 組；已用 27 組）。
- [ ] **Step 1: 寫測試**：每個方向一個手算的小例子；`test_rel_break_holds_when_the_market_falls_too`（股票和指數一起跌破、相對價沒跌破 → 不賣）；`test_confirm_resets_when_the_close_gets_back_above`；`test_confirm_refuses_one_day`；兩個方向各一個 `helpers.assert_no_lookahead`；`test_develop_runs_the_two_new_directions`（照既有 develop 測試的做法，檢查樣本與傳進去的指數截在 2018-12-31）。
- [ ] **Step 2: 失敗 → 實作 → 通過**；`docs/指令說明.md` 的 `timing develop` 段加上兩個方向與參數；全套測試；提交：`git commit -m "timing: two added directions (rel_break, confirm)"`

### Task 5b: 兩個追加方向的開發與報告補充

- [ ] **Step 1: 每個方向先跑預設，再跑事先排好的變化**：`rel_break` — 預設、days=20、days=120、floor=0.30；`confirm` — 預設（3 天）、days=2、days=5、days=10。每個方向最多再追加 1 組看過結果才決定的。一律經由 `timing develop`。
- [ ] **Step 2: 選定**：同 Task 5（`d_t` 最高，平手選和預設差最少的）。
- [ ] **Step 3: 在 `reports/時機開發結果.md` 加一節「追加的兩個方向」**：使用者為什麼提出（這次行情的經驗）、它們是看過前面結果之後才加的、每組的數字、選定的一組、總組數更新（前面 27 組加上這兩個方向的組數）；結論一節同步更新。提交。

### Task 6: 登記（使用者看過之後才提交）

**Files:**
- Create: `registrations/時機假設.md`

- [ ] **Step 1: 寫登記檔**，格式照 `registrations/上櫃檢驗登記.md`：開頭寫「測試前寫定」與日期；「已經看過什麼」（開發期的結果；2019 年以後的上市資料在專案裡已用過多次；第一份計畫看過 2007–2018 的美股與新聞資料）；每個要檢驗的方向的**完整規則與參數**（開發選定的那一組；開發期的 `d_t` 沒到 2 的方向照樣可以登記，但要寫明它照規則已經不會通過）；判定標準就是 `trades.verdict` 與 `core.verdict`（照抄條件）；第二次檢查的期間 `2019-01-01～2026-11-20`；開發期試過的總組數；一段 ```json 區塊（`{"directions": {名稱: 參數}}`）給程式讀；「變更紀錄」一節（空）。
- [ ] **Step 2: 控制者把登記檔的白話摘要給使用者看**，使用者同意後才提交。提交之後這份檔不再改規則（只能在變更紀錄裡記措辭或實作上不得不補的細節）。

### Task 7: 第二次檢查（只跑一次）與報告

**Files:**
- Create: `src/twsig/timing/holdout.py`, `src/twsig/timing/holdout_report.py`, `tests/test_timing_holdout.py`
- Modify: `src/twsig/__main__.py`（加 `timing holdout`）、`docs/指令說明.md`
- Output: `reports/時機檢驗結果.json`, `reports/時機檢驗結果.md`

**Interfaces:**
- Produces:
  - `holdout.run(registration: Path, out_json: Path) -> dict`：拒絕的情況——登記檔不存在、登記檔有未提交的修改（`git status --porcelain` 有它）、`out_json` 已存在。讀登記檔的 json 區塊，載入上市 `Panel`（`asof = settings.HOLDOUT[1]`）與截在同一天的美股、總體資料；每個登記的方向算開發期與第二次檢查的 summary 與 verdict（個股：`trades.compare` 的 samples 是 `{"design": 開發樣本, "holdout": settings.HOLDOUT}`）；寫 JSON（`ensure_ascii=False, sort_keys=True, indent=1, allow_nan=False`，帶 `commit`、登記檔的 sha256），用 `fsutil.publish` 不覆寫。
  - `holdout_report.render(result: dict) -> str`：白話報告，先講結論，每個方向兩段的數字，照實寫限制。
  - CLI：`python -m twsig timing holdout`。
- [ ] **Step 1: 寫測試**：`test_refuses_without_a_committed_registration`、`test_refuses_a_second_run`、`test_result_carries_the_registration_hash`、`test_render_states_every_verdict`（合成的 result）。
- [ ] **Step 2: 失敗 → 實作 → 通過**；提交。
- [ ] **Step 3: 使用者同意登記之後，只跑一次** `python -m twsig timing holdout`；寫出報告；提交結果檔與報告。
- [ ] **Step 4: 控制者把結論用白話告訴使用者**：哪些方向通過、數字、限制；通過的方向進第三份計畫（接進 App 的今日操作），全部沒通過就停下來討論。

---

## 自我檢查紀錄

- 設計第五節 B 第 1 點（市場狀態：VIX、利率決定要不要新買進、要不要提早賣）→ Task 3 的 `gate`、`panic`；0050 的進出（第九節第 5 點）→ `core`。
- 第 2 點（美股前一晚提前或延後）→ `us_night`；台美對應關係用滾動時間窗與產業指數（第九節第 6 點）→ 沿用 `us_fit`。
- 第 3 點（和跌破季線放在同一套檢驗下比、贏了才換）→ Task 2 的基準與 `verdict`；`rev_hold` 是額外的、結合營收的賣法（使用者要的「多種資料一起判讀」）。
- 第六節的限制→全域限制；第九之二節的檢驗做法→Task 2、3。
- 資料分工與先登記後檢查→全域限制、Task 4–7。
