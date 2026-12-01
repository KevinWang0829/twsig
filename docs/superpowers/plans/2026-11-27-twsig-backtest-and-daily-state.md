# 台股訊號工具（專案一之二）：完整回測、上櫃檢驗、規則檔與每日狀態 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 用第一份計畫做好的資料與函式庫，回答設計文件登記的六個問題（四個用上市完整回測、兩個用上櫃資料各一次），並產出專案二要讀的規則檔、每日狀態與通知紀錄。

**Architecture:** 在套件 `twsig` 裡加四塊。(1) 資料層補上「資料完整到哪一天」、月營收補缺、股票名單、注意與處置股公告。(2) `backtest`：把 `Panel` 轉成陣列，逐日模擬一筆錢，200 個亂數種子，依事前登記的規則自動判定。(3) `studies/otc`：四項上櫃檢驗，先在上市資料上預演、確認程式重現已知數字，登記後只算一次。(4) `rules`、`daily`、`notifylog`：規則檔、每日狀態、只能新增的通知紀錄，和回測共用同一套訊號函式。

**Tech Stack:** Python 3.9、pandas 2.0.0、numpy 1.24.2、pytest；HTTP、SQLite、JSON、雜湊只用標準函式庫。

**Spec:** `docs/2026-11-26-台股訊號工具-design.md`（第六節、第八節 3–5、「定案後的修訂」）。登記檔在 `registrations/`。第一份計畫是 `docs/superpowers/plans/2026-11-26-twsig-data-and-library.md`，它留下的待辦在執行紀錄 `.superpowers/sdd/2026-11-26-twsig-data-and-library/progress.md`（R20、R21）。

**這份計畫不包含**（屬於專案二）：抓新聞、盤中報價、通知與畫面、點子與買賣紀錄的輸入介面、成績單頁面、AI。

**執行前提：** 從 `main` 開新分支 `feat/twsig-backtest`。`data/tw.db` 與 `data/tpex.db` 已下載完成。

## Global Constraints

- 第一份計畫的 Global Constraints 全部沿用（免費資料與請求間隔、可續傳、不偷看未來、成本、漲跌幅上限、股票範圍、樣本期間、報告用白話繁體中文、每個 Task 結束 `pytest -q` 全綠才 commit）。
- **先登記再計算。** `registrations/完整回測登記.md` 存在並 commit 之前，不得用真實資料執行回測；之後不得更改本文件「回測規則」一節的任何數值。回測引擎的測試一律用合成資料。
- **上櫃防火牆。** `registrations/上櫃檢驗登記.md` 只能在 Task 10 建立，而且要使用者明確同意。在那之前照舊：不計算、不輸出、不查看任何上櫃價格、漲跌或報酬。上櫃檢驗只算一次；結果檔存在時指令拒絕重算。
- **一套邏輯。** 回測、上櫃檢驗、每日狀態用同一批 `signals` 函式，不得各寫一份。
- **結果不論好壞都寫進報告。** 判定由程式依登記的門檻產生，實作者不得因為結果難看而改定義、門檻、種子或期間。發現程式錯誤時：修正、在報告的「變更紀錄」寫明改了什麼與改之前的數字，再重算。
- 成本一律用乘法：買進價值 ×(1−0.001425)；賣個股 ×(1−0.001425−0.003)；賣 0050 ×(1−0.001425−0.001)。
- 每日狀態與通知紀錄只由「資料 + 規則檔 + 使用者輸入檔」決定，同樣的輸入必須產生同樣的輸出。

## 回測規則（Task 4 把這一節寫成登記檔）

標「裁定」的是設計文件沒有寫、由計畫作者決定的細節，請使用者在閱讀時檢查。

**資金與標的**
- 期間：2007 年第一個交易日（2007-01-02）到「回測截止日」。回測截止日是登記當天上市資料庫的 `complete_through`，寫進登記檔後不再更動。
- 起始資金 1.0。第一天開盤全部買進 0050（還原開盤價，扣買進成本）。每天用還原收盤價計算總資產。期末不結清。價格用還原價，等於股利不花成本再投入，策略與對照組相同（裁定）。
- 個股占比 w ∈ {0, 0.2, 0.4}；最多同時 5 檔。

**候選（機械替代品）**
- 第 t 天收盤後的候選：`studies.swing.signals(P)` 在 t 為真（在股票範圍內、還原收盤創 120 日新高、同一檔 120 個交易日內第一次），而且 `signals.revenue.ratio_asof(P)` 在 t ≥ 1.0（裁定：先取 120 日內第一次的新高，再看營收）。已持有或已在等待買進的股票不算候選。
- 空位 = 5 −（持有檔數 + 等待買進檔數）。收盤時個股總市值 ≥ 總資產 × w 就不買新的。
- 候選多於空位時隨機抽：`numpy.random.default_rng(seed)`，seed = 0…199，候選依代號排序後 `rng.choice(n, k, replace=False)`；每一次模擬一個產生器，依日期順序使用。沒抽中的候選直接放棄（裁定）。

**買進**
- 每檔金額 A = t 日收盤總資產 × w ÷ 5（裁定：用訊號日收盤的總資產）。
- t+1 開盤成交；當天沒有開盤價或整天鎖漲停（`locked_up`）就順延，最多等 5 個交易日（t+1…t+5），仍買不到就取消（裁定）。
- 付款：先用現金，不足的部分賣出同額市值的 0050（扣賣出成本），得款全數買進個股（扣買進成本）。可用的錢不到 A 時有多少買多少（裁定）。

**賣出線**（都用買進日起的還原收盤價，買進當天的收盤也算）
- `T15`：收盤 ≤ 買進後最高收盤 × 0.85。
- `MA60`：收盤 < 60 日平均收盤（含當天，滿 60 筆才算）。
- `SPLIT`：第一次碰到 T15 的條件賣一半股數，第一次碰到「收盤 ≤ 買進後最高收盤 × 0.75」賣其餘；兩個條件同一天成立就全賣。全部賣完才空出位置（裁定）。
- `HOLD250`（對照組）：買進日起第 250 個交易日賣出。
- 成交：條件成立的隔天開盤；沒有開盤價或整天鎖跌停就順延，不設期限。得款同一個開盤買進 0050；趨勢規則讓核心部位空手時，得款留作現金（裁定）。
- 持股連續 60 個交易日沒有成交（停牌或下市），以最後一個還原收盤價扣賣出成本結清，並計入「停止交易而結清」的筆數（裁定）。

**買回**（只在第 2 題）
- 賣出成交日起 120 個交易日內，某天收盤同時符合：在股票範圍內、收盤 > 60 日平均、收盤 ≥ 過去 60 個交易日最高收盤 → 成為買回候選，優先於新候選取得空位；買回候選多於空位時用同一個產生器抽。金額與成交方式同買進。買回後重新起算賣出線；再被賣出後重新起算 120 天（裁定）。

**長期趨勢規則**
- 指數：發行量加權股價報酬指數，用資料庫的完整歷史（2005-01-03 起）算 200 日平均。
- 每個月的第一個交易日開盤前，看上一個交易日（即上個月最後一個交易日）的收盤：低於當天的 200 日平均 → 這個月核心部位空手；否則持有。狀態改變時在這個開盤賣出全部 0050（扣賣出成本）或把全部現金買回 0050（扣買進成本）。現金利息 0。這和「月底判斷、隔天開盤執行」是同一批交易，但每日狀態不需要預知哪一天是月底（裁定）。
- 規則打開時只管核心部位；個股照自己的賣出線。空手期間買個股直接用現金。

**指標**
- 年化報酬 =（期末 ÷ 期初）^(365.25 ÷ 日曆天數) − 1。
- 最大回檔：每日收盤總資產，從之前最高點到之後最低點的最大跌幅。
- 最差的一年：各日曆年度報酬的最小值（不完整的年度照列並註明）。
- 回到高點最久：某個高點到之後第一次收盤不低於它的交易日數的最大值；到期末還沒回去的算到期末並註明。
- 交易次數：個股買進、個股賣出（分批各算一次）、趨勢規則切換，各自列出。
- 分段：全期、2007–2018、2019 至截止日。分段是同一次模擬的同一條資產曲線切開、各自從 1 起算。
- 200 次抽選報告每個指標的中位數、第 10 與第 90 百分位。判定只看全期的中位數。
- 對照：0050（第一天開盤買進抱到底，主要比較對象）；加權報酬指數（不計成本，只當參考）。

**四個問題的判定**（依序；前一題的結論是後一題的設定）
1. **賣出線。** 情境：w = 0.4，不買回，趨勢規則關。候選 `T15`、`MA60`、`SPLIT`，對照 `HOLD250`。年化報酬 ≥ HOLD250 的年化報酬 − 0.5 個百分點的候選裡，選最大回檔最小的；沒有任何候選符合時選年化報酬最高的，並記下它比 HOLD250 少幾個百分點。完全相同時依 T15、MA60、SPLIT 的順序。
2. **買回。** 情境同上，用第 1 題選出的賣出線。買回的年化報酬高出不買回 ≥ 0.3 個百分點，而且最大回檔沒有加深超過 1 個百分點 → 採用買回；否則不買回。
3. **趨勢規則。** w = 0（單一次模擬，沒有抽選）。列出趨勢規則開與關的年化報酬、最大回檔、最差的一年、切換次數，全期與兩段。不判定通過與否；等級最高是「參考」。
4. **整套做法。** 六種組合：w ∈ {0, 0.2, 0.4} × 趨勢規則 {關, 開}，賣出線與買回用前兩題的結論。每一種列出對 0050 的年化報酬差距與最大回檔比值，以及有沒有贏 0050。主要判定的組合是 w = 0.2、趨勢規則開：年化報酬 ≥ 0050 − 1 個百分點（「報酬差不多」），而且最大回檔 ≤ 0050 的一半（「回檔少一半」），兩項都達標才算通過。趨勢規則關的組合不判定回檔那一項。

## 上櫃檢驗的規則（Task 9 寫成草稿，Task 10 經使用者同意後登記）

- 期間：2008-01-01 到「上櫃截止日」（登記當天 `data/tpex.db` 的 `complete_through`）。2007 年只當暖身。
- 股票範圍、進場價、超額報酬、分群與 t 值的算法都和上市的登記檔相同（`events.h1`、`rebound.run`、`swing.trades`、`events.h3`），只把股票換成上櫃。超額報酬減的是上櫃股票範圍的平均。
- **可疑資料的處理（R21）。** 三筆原因未查明的超限紀錄（2007-07-16 5491、2007-07-30 3086、2007-08-08 8121）：這三檔在可疑日之後 251 個交易日內不算在股票範圍裡（不產生事件，也不進平均）。這條規則不看任何價格就能執行。
- **已知限制。** 上櫃 2007–2012 年沒有減資恢復買賣的參考價，那些日子用開盤價當基準（和上市 2011 年以前相同）；面額變更同理。
- 四項檢驗與門檻：
  - (a) 月營收創高：前 20% 減後 20% 的 60 日超額報酬 > 0、t ≥ 2、而且 ≥ 1.24 個百分點。
  - (b) 起漲日收漲停：起漲日用加權報酬指數認定；上櫃股票收漲停減其餘的 5 日超額報酬 > 0、t ≥ 2、而且 ≥ 0.51 個百分點。
  - (c) 賣出線：第 1 題選出的那一種，照波段三的逐筆做法（創 120 日新高進場、看 250 個交易日、賣出後錢放加權報酬指數）。平均報酬減抱滿 ≥ −1.5 個百分點，而且平均最大回檔縮小 ≥ 30%。第 1 題選到 `SPLIT` 時，逐筆的做法是一半照 T15、一半照 T25 各自計算後平均。
  - (d) 融資洗出：洗出組減重新堆高組的 60 日超額報酬 > 0、t ≥ 2、> 0.585%，而且 2008–2018 與 2019 至截止日兩段各自 > 0。
- 結論：(a)(b)(c) 成立的等級是「通過」，不成立的是「參考」並註明兩個市場結果不一致。(d) 成立才進工具，等級「通過（上櫃）」；不成立就不採用。
- 四項一次算完，結果寫入 `reports/上櫃檢驗結果.json`（納入版本控制）。算完不再用上櫃資料檢驗別的想法。

## Review Focus

1. **回測偷看未來。** 把資料截到某一天再跑同一個種子，資產曲線必須和完整那次的前段逐日相同。（Task 6）
2. **錢憑空出現或消失。** 每天「現金 + 核心 + 個股」等於總資產；現金與持股不為負；全部成本加總等於各筆成交金額乘費率。（Task 6）
3. **更新跑到一半失敗。** 股價已到今天、融資或除權息還沒到時，`complete_through` 不能前進，每日狀態不能把半天的資料當成定案。（Task 1、13）
4. **使用者輸入檔裡的股票沒有資料。** 代號打錯、已下市、停牌中、在股票範圍外、買進日是非交易日或早於資料起點：每日狀態要逐檔標明原因並繼續產生其他檔，不能整個當掉。（Task 13）
5. **通知紀錄被重複寫入或改動。** 同一天重跑不得多出重複的紀錄；任何一行被改過，`verify` 要指出是哪一行。（Task 14）

## File Structure

```
registrations/完整回測登記.md        Task 4
registrations/上櫃檢驗登記.md        Task 10（之前只有 registrations/草稿/ 下的草稿）
rules/rules.json, rules/crowd_ref.json   Task 11（納入版本控制）
reports/回測結果.json, 回測報告.md   Task 7、8
reports/上櫃檢驗結果.json, 上櫃檢驗結果.md   Task 10
docs/每日狀態格式.md                 Task 13
src/twsig/
  db.py, update.py, panel.py        改：complete_through、notice 資料表、provisional
  sources/revenue.py                改：缺月偵測
  sources/info.py                   新：股票名單（FinMind）
  sources/notices.py                新：注意股與處置股公告
  signals/trend.py                  新：長期趨勢規則的狀態
  backtest/spec.py                  登記的常數與登記檔檢查
  backtest/market.py                Panel → 陣列、候選、買回條件
  backtest/engine.py                逐日模擬
  backtest/metrics.py               指標
  backtest/questions.py             四個問題的情境、判定、執行
  backtest/report.py                回測報告
  studies/swing.py                  改：samples 與 SPLIT
  studies/otc.py                    四項上櫃檢驗與判定
  rules.py                          規則檔的產生與讀取
  daily/inputs.py                   使用者輸入檔的格式與檢查
  daily/market.py                   大盤與全市場狀態
  daily/stocks.py                   個股與點子狀態
  daily/state.py                    組合成每日狀態
  notifylog.py                      通知的產生、寫入、驗證
  __main__.py                       新指令：backtest、otc-verify、finalize-rules、state、notify、research
tests/
  bt_helpers.py                     直接建立合成 Market 的工具
  test_*.py
```

---

## 第一階段：資料補強

### Task 1: 資料完整到哪一天

**Files:**
- Modify: `src/twsig/db.py`, `src/twsig/update.py`, `src/twsig/panel.py`, `src/twsig/studies/report.py`, `src/twsig/datacheck.py`
- Test: `tests/test_update.py`, `tests/test_panel.py`, `tests/test_datacheck.py`

**Interfaces:**
- Produces:
  - `update.contiguous_through(con, market: str) -> str | None`：最晚的交易日 d，使得各逐日階段（`prices`、`margin`，以及 `daytrade` 自它的 `FIRST` 日起）在自己的起始日到 d 之間每個交易日都有完成記號。
  - `update.run(...)` 在所有階段都成功結束後，把 `contiguous_through` 的結果寫入 `meta('complete_through', d)`；任何階段丟出例外時不寫。
  - `db.complete_through(con) -> str | None`：讀 `meta`；沒有這個鍵回 `None`。
  - `panel.load_panel(db_path, asof=None, provisional=False) -> Panel`：`provisional` 為假而且 `complete_through` 存在時，實際截止日是 `min(asof, complete_through)`。`Panel` 新增欄位 `complete_through: str | None`（資料庫的值）與 `provisional: bool`。
  - `panel.load_index(db_path, asof=None) -> pd.DataFrame`：`idx` 資料表的完整歷史（2005-01-03 起），列是日期、欄是指數名稱。`studies.report.full_index` 改成呼叫它（重現結果不得改變）。
  - `python -m twsig update --market all`：依序更新兩個市場。

- [ ] **Step 1: 寫測試**（合成資料庫，`tests/helpers.make_db`）

```python
def test_contiguous_through_stops_at_first_gap(tmp_path):
    # tdays d1..d5; prices done d1..d5, margin done d1..d3 -> "d3"
def test_daytrade_not_required_before_its_first_day(tmp_path):
    # 2013 days with prices+margin only -> last 2013 day
def test_run_writes_complete_through_only_on_success(tmp_path):
    # FakeTransport that fails in the margin stage: meta key absent / unchanged afterwards
def test_load_panel_cuts_at_complete_through(tmp_path):
    # px to d5, meta complete_through=d3: load_panel(db).dates[-1]==d3; asof=d2 -> d2;
    # provisional=True -> d5 and P.provisional is True; no meta key -> d5
def test_load_index_keeps_rows_before_first_price_day(tmp_path):
    # idx rows dated before the first px date are returned
```

- [ ] **Step 2:** 執行，確認失敗。實作。`datacheck`：把涵蓋檢查列出的缺漏日期計入 `problems`；`_yesterday` 改用 `update.taipei_today()` 推算（ledger 的兩項殘留小問題）。
- [ ] **Step 3:** `pytest -q` 全綠（seed 測試與重現 87 項不變）。執行 `python -m twsig update --market all`，確認兩個資料庫的 `complete_through` 都是最新的完整交易日。如果卡在過去某一天，回報那一天與缺記號的階段，不得自行補記號或改寫判斷方式。Commit。

---

### Task 2: 月營收補缺、股票名單、驗收補強

**Files:**
- Create: `src/twsig/sources/info.py`, `tests/test_info.py`, `tests/fixtures/finmind_stock_info.json`, `tests/fixtures/finmind_delisting.json`
- Modify: `src/twsig/sources/revenue.py`, `src/twsig/update.py`, `src/twsig/datacheck.py`, `docs/data-sources.md`
- Test: `tests/test_revenue_source.py`, `tests/test_update.py`, `tests/test_datacheck.py`

**Interfaces:**
- Produces:
  - `revenue.codes_with_gaps(con, today: str) -> list[str]`：已有歷史記號的代號中，(a) 第一個與最後一個已存月份之間有缺月，或 (b) 最後一個已存月份早於 `signals.revenue.published_k(today)` 而且最近 20 個交易日有成交。
  - `update._revenue`：對 `codes_with_gaps` 的每個代號重抓 FinMind 全部歷史；每個（代號、目標月份）只試一次，用完成記號 `('revgap', f"{code}-{k}")` 記錄。
  - `info.parse_info(payload) -> list[tuple]`（`(code, name, market, industry)`，market 取 FinMind 的 `type`）、`info.parse_delisting(payload) -> list[tuple]`（`(code, name, date)`）。資料集是 FinMind 的 `TaiwanStockInfo` 與 `TaiwanStockDelisting`（試作的 `spike/download_rev.py:52-63` 用過）。
  - `update._info(con, market, finmind, today)`：每個月第一次更新時重抓（完成記號 `('info', 'YYYY-MM')`）。每個資料庫只留自己市場的代號，以及在自己的 `px` 出現過的已下市代號；不刪除既有資料列。
  - `datacheck.revenue_coverage(con, end) -> pd.DataFrame`：2007-01 起每個營收月份，「公布月份有成交的普通股代號數」與「其中有該月營收的代號數」。
  - `datacheck` 報告新增「月營收涵蓋」一段；涵蓋率低於 90% 的月份列為待查並計入 `problems`。0050 一段在既有的發行公司數字旁，加上 2019 與 2022 年的市價含息報酬對照（R18）。

- [ ] **Step 1:** 用 `Fetcher` 各抓一次兩個 FinMind 資料集，裁剪成固定檔（各留 5 筆，含上市、上櫃、已下市各至少一筆），把欄位名稱與意義補進 `docs/data-sources.md`。
- [ ] **Step 2: 寫測試。** `codes_with_gaps` 的三種情況（中間缺月、最後一個月落後且仍在交易、最後一個月落後但已停止交易 → 不列入）；補抓只試一次；`parse_info` 與 `parse_delisting` 對固定檔的結果；`_info` 不把別的市場的代號寫進來、不清掉既有的 `delisted`；`revenue_coverage` 在合成資料上的兩個月份。
- [ ] **Step 3:** 確認失敗，實作，跑到通過。
- [ ] **Step 4: 0050 市價報酬。** 找一個和本專案資料無關的來源（第一份計畫用過的 MoneyDJ 頁面，或發行公司、證交所公布的市價報酬），查 0050 在 2019 與 2022 年的市價含息年報酬，連同網址寫進 `datacheck`。查不到的年度寫「未查到」，不得用自己的資料回推。差距照實列出，不調整任何數字、不放寬 0.5 個百分點的標準。
- [ ] **Step 5:** 執行 `python -m twsig update --market all` 與兩個市場的 `check`。上市的 `check` 若因營收涵蓋率出現待查月份，照實留在報告並回報，不得調整 90% 的門檻。上櫃的 `check` 預期仍以代碼 1 結束（三筆尚未查明）；名稱欄此時應該有值。Commit 程式與重新產生的 `reports/資料驗收.md`。

---

### Task 3: 注意股與處置股公告

**Files:**
- Create: `src/twsig/sources/notices.py`, `tests/test_notices.py`, `tests/fixtures/*notice*.json`（四份：兩個市場 × 兩種公告）
- Modify: `src/twsig/db.py`, `src/twsig/update.py`, `docs/data-sources.md`

**Interfaces:**
- Produces:
  - 資料表 `notice(date TEXT, code TEXT, kind TEXT, start TEXT, end TEXT, detail TEXT, PRIMARY KEY(date, code, kind))`；`kind` 是 `"attention"` 或 `"disposition"`；注意股的 `start`、`end` 都等於公告日。
  - `notices.FIRST = "2026-01"`（裁定：公告只用來顯示目前狀態，不做研究，所以只從 2026 年起存）。
  - `notices.url(market, kind, start, end) -> str`、`notices.parse(market, kind, payload) -> list[tuple]`。
  - 更新流程新增階段：每個月一個期間 `ntc-YYYYMM`，完成記號的規則和除權息期間相同（期間結束滿 7 天才標記，未結束的每次重抓）。
  - `notices.active(con, date: str) -> pd.DataFrame`：`date` 當天生效的公告（`start ≤ date ≤ end`），欄位 `code, kind, start, end, detail`。

- [ ] **Step 1: 確認來源。** 候選網址（未經確認）：證交所 `https://www.twse.com.tw/rwd/zh/announcement/notice` 與 `.../announcement/punish`（參數 `response=json&startDate=YYYYMMDD&endDate=YYYYMMDD`）；櫃買中心 `https://www.tpex.org.tw/www/zh-tw/bulletin/attention` 與 `.../bulletin/disposal`（參數 `startDate=YYYY/MM/DD&endDate=YYYY/MM/DD&response=json`）。各抓一個有資料的月份，確認欄位（代號、公告日、處置起訖日），存成固定檔，把確認過的網址、欄位、「沒有資料」的回應樣子寫進 `docs/data-sources.md`。任何一個來源確認不了：停下來回報，不要改抓網頁或找付費來源。
- [ ] **Step 2: 寫測試。** 四份固定檔各自解析出的筆數與第一筆的 `(date, code, kind, start, end)`；日期格式錯誤的回應被拒絕；`active` 在處置期間的第一天、最後一天、隔天的結果；未結束的月份重抓後不標記。
- [ ] **Step 3:** 確認失敗，實作，跑到通過。執行 `python -m twsig update --market all`，回報兩個資料庫各存了幾筆公告。Commit。

---

## 第二階段：完整回測

### Task 4: 登記完整回測

**Files:**
- Create: `registrations/完整回測登記.md`, `src/twsig/backtest/__init__.py`, `src/twsig/backtest/spec.py`, `tests/test_backtest_spec.py`

**Interfaces:**
- Produces（`backtest/spec.py`）：`START="2007-01-02"`, `ASOF`（回測截止日，本 Task 填入）, `SEEDS=range(200)`, `MAX_POS=5`, `SHARES=(0.0, 0.2, 0.4)`, `BUY_WAIT=5`, `REBUY_WINDOW=120`, `REBUY_HIGH=60`, `HALT_DAYS=60`, `HOLD_DAYS=250`, `T15=0.15`, `T25=0.25`, `MA_DAYS=60`, `TREND_MA=200`, `EXIT_RULES=("T15","MA60","SPLIT")`, `CONTROL="HOLD250"`, `Q1_GAP=0.005`, `Q2_GAIN=0.003`, `Q2_DD=0.01`, `Q4_GAP=0.01`, `Q4_DD_RATIO=0.5`, `PERIODS={"full": (START, ASOF), "p1": (START, "2018-12-31"), "p2": ("2019-01-01", ASOF)}`, `REGISTRATION=config.ROOT/"registrations/完整回測登記.md"`, `require_registration() -> None`（檔案不存在時丟 `RuntimeError`）。

- [ ] **Step 1:** 執行 `python -m twsig update --market twse`，讀出 `complete_through`，當作回測截止日。
- [ ] **Step 2:** 把本文件「回測規則」一節完整寫成 `registrations/完整回測登記.md`：白話繁體中文，格式比照 `registrations/波段假設.md`；開頭註明登記日期、回測截止日、「以下內容在計算之前寫定」；每條「裁定」照樣標明；結尾留「變更紀錄」一節（目前空白）。內容不得增刪規則或更動數值。
- [ ] **Step 3:** 寫 `spec.py` 與測試（常數等於上面所列；`require_registration` 在檔案存在與不存在時的行為，用 `monkeypatch` 換路徑）。`pytest -q` 全綠。
- [ ] **Step 4:** Commit（登記檔與常數同一個 commit）。此後「回測規則」的數值不得更改。

---

### Task 5: 趨勢狀態與回測用的市場陣列

**Files:**
- Create: `src/twsig/signals/trend.py`, `src/twsig/backtest/market.py`, `tests/test_signals_trend.py`, `tests/test_backtest_market.py`, `tests/bt_helpers.py`

**Interfaces:**
- Consumes: `Panel`, `panel.load_index`, `studies.swing.signals`, `signals.revenue.ratio_asof`, `backtest.spec`。
- Produces:
  - `signals.trend.state(tr: pd.Series) -> pd.Series`（布林，索引同 `tr`）：某日為真 = 這一天所在月份核心部位空手。算法：每個日期取「上一個日曆月份最後一個有指數的日期 m」，值是 `tr[m] < tr.rolling(200).mean()[m]`；m 不存在或平均還沒有 200 筆時為假。
  - `backtest.market.Market`（dataclass）：`dates: list[str]`, `codes: list[str]`, `aopen, adj: np.ndarray`（日 × 檔）, `locked_up, locked_dn, traded, cand, rebuy_ok: np.ndarray`（布林）, `ma60: np.ndarray`, `core_open, core_close: np.ndarray`（0050 的還原開盤與收盤）, `trend_out: np.ndarray`（布林）, `tr: np.ndarray`（加權報酬指數，對齊 `dates`）, `start: int`（`spec.START` 的位置）。
  - `backtest.market.build(P: Panel, index: pd.DataFrame) -> Market`：`cand = swing.signals(P) & (ratio_asof(P) >= 1.0)`；`rebuy_ok = univ & (adj > ma60) & (adj >= adj.rolling(60, min_periods=60).max())`；`trend_out` 用 `index` 的完整歷史算好再對齊 `P.dates`。0050 不在 `P.codes` 或在 `START` 當天沒有開盤價時丟 `ValueError`。
  - `tests/bt_helpers.make_market(n_days, core=100.0, stocks=None, cand=None, start="2007-01-02", **overrides) -> Market`：直接建立合成的 `Market`（`stocks` 是 `{代號: 收盤價串列}`，開盤價預設等於當天收盤；`cand` 是 `{代號: [日序]}`；`overrides` 可以指定任何欄位的陣列）。

- [ ] **Step 1: 寫測試**

```python
def test_trend_uses_previous_month_end_only():
    # daily index: 250 days at 100, then a drop to 80 on the last day of month M
    # state is False through month M, True on every day of month M+1
def test_trend_no_lookahead():
    # state(tr[:k]) equals state(tr)[:k] for several k (including mid-month and month ends)
def test_trend_false_until_200_values():
def test_build_candidates_need_new_high_and_revenue(tmp_path):
    # make_db: a stock at a 120-day high with ratio 0.9 -> not a candidate; with 1.0 -> candidate
def test_build_requires_core_etf(tmp_path):      # no 0050 rows -> ValueError
def test_build_no_lookahead(tmp_path):           # cand/rebuy_ok/trend_out rows up to d equal those from a panel cut at d
```

- [ ] **Step 2:** 確認失敗，實作，跑到通過。Commit。

---

### Task 6: 逐日模擬引擎

**Files:**
- Create: `src/twsig/backtest/engine.py`, `tests/test_backtest_engine.py`

**Interfaces:**
- Consumes: `Market`, `backtest.spec`, `config`。
- Produces:
  - `engine.Config(share: float, exit_rule: str, rebuy: bool = False, trend: bool = False, seed: int = 0)`；`exit_rule` ∈ `("T15","MA60","SPLIT","HOLD250")`。
  - `engine.Trade(date: str, code: str, side: str, amount: float, cost: float, reason: str)`；`side` ∈ `("buy","sell","core_buy","core_sell")`；`reason` ∈ `("entry","rebuy","exit","half","hold250","halt","fund","proceeds","trend","start")`。
  - `engine.Result(dates: list[str], value: np.ndarray, cash: np.ndarray, core: np.ndarray, stocks: np.ndarray, trades: list[Trade], n_halt: int)`（陣列從 `m.start` 起，每天收盤的金額）。
  - `engine.simulate(m: Market, cfg: Config, end: int | None = None) -> Result`：照「回測規則」一節逐日執行。每天的順序固定：(1) 開盤：趨勢切換、賣出、買進（含買回），依此順序；(2) 收盤：計價、檢查賣出線與停止交易、決定明天要賣的；(3) 收盤：算空位、取買回候選與新候選、抽選、排入等待買進。
  - 賣出線的條件必須和 `signals.exitline` 一致：引擎可以為了速度逐日累計最高收盤，但要有測試證明它賣出的日子等於 `exitline.exit_flags` 在同一條價格路徑上第一次為真的日子（T15、T25、MA60 三種）。

- [ ] **Step 1: 寫測試**（全部用 `bt_helpers.make_market`）

```python
F, TS, TE = 0.001425, 0.003, 0.001
def test_no_stocks_equals_core_buy_and_hold():
    m = make_market(30, core=[100 + i for i in range(30)])
    r = simulate(m, Config(share=0.0, exit_rule="T15"))
    assert np.allclose(r.value, (1 - F) * m.core_close / m.core_open[0])
def test_single_buy_exact_value():
    # core flat 100, stock flat 50, candidate on day 3, share 0.4
    # T = 1 - F ; A = T * 0.4 / 5 ; value from day 4 on == T - A * (1 - (1 - F - TE) * (1 - F))
def test_buy_deferred_past_locked_limit_up_and_cancelled_after_5_days():
def test_no_new_buy_when_stock_value_at_cap():
def test_t15_sells_next_open_and_proceeds_go_to_core():
    # stock 50,60,70,59 (59 <= 70*0.85) -> sell at next open; exact value with sell cost F+TS and core buy cost F
def test_sell_deferred_while_locked_limit_down():
def test_split_sells_half_then_rest_and_frees_slot_only_at_the_end():
def test_split_sells_all_when_both_lines_break_the_same_day():
def test_ma60_needs_60_closes():
def test_exit_days_match_signals_exitline():
    # 50 random price paths: the engine's exit signal day for T15 / MA60 and both SPLIT legs equals the first True of
    # exitline.exit_flags(path, ma60) for T15 / MA60 / T15 and T25
def test_hold250_sells_on_day_250():
def test_halted_60_days_is_settled_at_last_close_and_counted():
def test_rebuy_has_priority_within_120_days_and_not_after():
def test_draw_is_reproducible_and_depends_on_seed():
    # 8 candidates the same day, 5 slots: same seed -> same codes; seeds 0..9 give at least 2 different sets
def test_trend_out_moves_core_to_cash_on_first_day_of_month_and_back():
    # exact value with F+TE on the way out and F on the way back; cash earns nothing
def test_stock_sale_proceeds_stay_cash_while_trend_out():
def test_prefix_equals_run_on_truncated_market():
    # random synthetic market (rng seed 1, 400 days, 30 stocks, random candidates):
    # for k in (150, 250, 399): simulate(m, cfg, end=k).value == simulate(m, cfg).value[:k+1-m.start]
    # and the same when the Market is rebuilt from arrays cut at k
def test_accounting_identity_and_no_negative_balances():
    # same random market, all four exit rules, rebuy on/off, trend on/off:
    # value == cash + core + stocks every day; all three >= -1e-12;
    # sum(t.cost) == sum over trades of amount * the rate for its side
```

- [ ] **Step 2:** 確認失敗。實作 `simulate`。不得讀取任何 `m` 在第 t 天之後的列來決定第 t 天的事（成交當天的開盤價與鎖漲跌停旗標屬於當天）。
- [ ] **Step 3:** `pytest -q` 全綠。這個 Task 不得用真實資料執行引擎。Commit。

---

### Task 7: 指標、四個問題、正式執行

**Files:**
- Create: `src/twsig/backtest/metrics.py`, `src/twsig/backtest/questions.py`, `tests/test_backtest_metrics.py`, `tests/test_backtest_questions.py`, `reports/回測結果.json`
- Modify: `src/twsig/__main__.py`

**Interfaces:**
- Consumes: `engine.simulate`, `Market`, `spec`。
- Produces:
  - `metrics.summarize(dates: list[str], value: np.ndarray, period: tuple[str, str]) -> dict`，鍵：`cagr, mdd, worst_year, worst_year_label, worst_year_partial, recovery_days, recovery_open`。
  - `metrics.spread(runs: list[dict]) -> dict`：每個數值鍵的 `{"median", "p10", "p90"}`。
  - `questions.run_scenario(m, share, exit_rule, rebuy, trend, seeds) -> dict`：`{"full": spread, "p1": spread, "p2": spread, "counts": spread}`；`share == 0` 時只跑一次。
  - `questions.decide_q1(scen: dict) -> dict`（`{"selected", "within_gap": bool, "cost_pp", "table"}`）、`decide_q2(no: dict, yes: dict) -> dict`（`{"rebuy": bool, ...}`）、`judge_q4(combos: list, bench: dict) -> dict`（每個組合的 `gap_cagr, dd_ratio, beats`；`main` 的 `return_ok, drawdown_ok, passed`）。
  - `questions.run_all(m: Market, out: Path) -> dict`：先呼叫 `spec.require_registration()`；依序算對照組、第 1 至 4 題；結果寫成 JSON（含 `asof`、`seeds`、每個情境的數字、每題的判定、程式版本的 git commit）。
  - `python -m twsig backtest`：載入上市 `Panel`（`asof=spec.ASOF`）與 `load_index`，`build`，`run_all`，寫 `reports/回測結果.json`。

- [ ] **Step 1: 寫測試**

```python
def test_summarize_known_path():
    # value 1.0 -> 1.5 -> 0.9 -> 1.2 over known dates: mdd == -0.4, cagr from the formula, recovery_open True
def test_worst_year_and_partial_flag():
def test_spread_median_and_tails():
def test_q1_picks_smallest_drawdown_among_rules_within_half_point():
    # HOLD250 cagr .10; T15 .097/-.30; MA60 .096/-.28; SPLIT .090/-.20 -> MA60, within_gap True
def test_q1_falls_back_to_highest_return_and_reports_cost():
    # all three more than 0.5 pp below -> highest cagr, cost_pp == control - selected
def test_q1_tie_order():
def test_q2_needs_both_conditions():        # +0.3 pp and drawdown not deeper by more than 1 pp; boundary values included
def test_q4_main_combo_needs_return_and_half_drawdown():
def test_q4_does_not_judge_drawdown_when_trend_off():
def test_run_all_refuses_without_registration(monkeypatch):
def test_run_all_is_deterministic_on_a_synthetic_market():   # two calls -> identical JSON apart from the commit field
```

- [ ] **Step 2:** 確認失敗，實作，跑到通過。Commit 程式（還沒有結果檔）。
- [ ] **Step 3: 正式執行。** 確認 `registrations/完整回測登記.md` 已在 git 裡。執行 `python -m twsig backtest`（預期 60 分鐘內完成；太慢時可以用 `multiprocessing` 平行處理種子，但結果必須和單一行程逐一計算的相同，並補一個測試證明）。
- [ ] **Step 4:** 檢查結果只做兩件事：`w = 0`、趨勢規則關的組合等於 0050 對照組；重跑一次得到相同的 JSON。**不得因為任何數字好看或難看而回頭修改引擎、規則或門檻。** 發現程式錯誤時照 Global Constraints 的「變更紀錄」規定處理並回報。Commit `reports/回測結果.json`。

---

### Task 8: 回測報告

**Files:**
- Create: `src/twsig/backtest/report.py`, `tests/test_backtest_report.py`, `reports/回測報告.md`
- Modify: `src/twsig/__main__.py`（`backtest` 指令在寫完 JSON 後產生報告；`backtest --report-only` 只從 JSON 重新產生報告）

**Interfaces:**
- Consumes: `reports/回測結果.json` 的結構（Task 7）。
- Produces: `report.render(results: dict) -> str`、`report.write(results, path)`。

報告必須包含（白話繁體中文，讀者不是工程師，格式比照 `spike/波段測試結果.md`）：
1. 一段「先講結論」：四題各一句話，第 4 題通過與否照實寫；沒通過時寫差多少。
2. 這次回測怎麼做的（十行內），以及它**不能**說明什麼：個股是機械替代品不是真實的點子；2019 年以後的上市資料已經用過多次；只有一段歷史。
3. 第 1 題：四種做法的年化報酬、最大回檔、最差的一年、回到高點最久、交易次數（中位數，附第 10 與第 90 百分位），選了哪一種與理由；這份保險每年花掉多少報酬。
4. 第 2 題：買回與不買回的對照與結論。
5. 第 3 題：趨勢規則開與關，全期與兩段；一句話說明「回檔少一半」和「贏大盤」在這段歷史裡是不是二選一。
6. 第 4 題：六種組合的表，各自對 0050 的差距、有沒有贏 0050；主要判定的組合與結果。
7. 每個數字的單位與方向（例如最大回檔是負數、越接近 0 越好）在表格前說明一次。
8. 註明這是研究結果，不是投資建議，也不保證未來。

- [ ] **Step 1: 寫測試**：用一份手寫的小結果 dict——`render` 含有上面第 1 至 8 項的標題；第 4 題沒通過時出現「沒有通過」與差距的數字；選到 fallback 時出現每年花掉的百分點；文字裡沒有「穩賺」「保證獲利」「建議買進」。
- [ ] **Step 2:** 實作，跑到通過。用真實的 `reports/回測結果.json` 產生 `reports/回測報告.md`，自己讀一遍：每個數字都能在 JSON 裡找到。Commit。

---

## 第三階段：上櫃檢驗

### Task 9: 四項檢驗的程式與上市預演

**Files:**
- Create: `src/twsig/studies/otc.py`, `tests/test_studies_otc.py`, `registrations/草稿/上櫃檢驗登記（草稿）.md`
- Modify: `src/twsig/studies/swing.py`
- Test: `tests/test_studies_swing.py`

**Interfaces:**
- Consumes: `events.h1`, `events.h3`, `rebound.run`, `swing.trades`, `swing._sample_summary`, `reports/回測結果.json`（第 1 題選出的賣出線）。
- Produces:
  - `swing.trades(P, index=None, samples=None, rules=RULES)`：`samples` 是 `{名稱: (起, 迄)}`，預設 `{"design": config.DESIGN, "holdout": config.HOLDOUT}`；`rules` 含 `"SPLIT"` 時多出 `R_SPLIT`、`D_SPLIT` 等欄位（資產曲線是 T15 與 T25 兩條曲線各半的平均）。預設參數下輸出與現在完全相同。
  - `otc.SUSPECT = (("2007-07-16","5491"), ("2007-07-30","3086"), ("2007-08-08","8121"))`、`otc.SUSPECT_DAYS = 251`。
  - `otc.mask_suspects(P: Panel) -> Panel`：回傳 `univ` 在可疑日起 251 個交易日內對該代號為假的新 `Panel`（其他欄位不變）；代號不在 `P.codes` 時不做任何事。
  - `otc.check_revenue(P, period) -> dict`、`otc.check_limit_up(P_index, P_stock, period) -> dict`、`otc.check_exit(P, rule, period) -> dict`、`otc.check_washout(P, periods: dict) -> dict`：各自回傳數字與 `passed: bool`，門檻是 `otc.TH = {"rev_min": 0.0124, "lu_min": 0.0051, "exit_gap": -0.015, "exit_reduction": 0.30, "wash_min": 0.00585, "t_min": 2.0}`。
  - `otc.run(P_twse, P_otc, rule, asof) -> dict`、`otc.levels(results) -> dict`（(a)(b)(c) → `"通過"` 或 `"參考"`；(d) → `"通過（上櫃）"` 或 `"不採用"`）。

- [ ] **Step 1: 寫測試**

```python
def test_trades_default_output_unchanged():          # seed: equals the pinned spike comparison already in the suite
def test_trades_custom_samples_and_split_columns():  # synthetic: SPLIT path is the mean of the T15 and T25 paths
def test_mask_suspects_drops_code_for_251_days_only():
def test_thresholds_on_synthetic_results():          # each check: just above / just below every bar
def test_levels_mapping():
@pytest.mark.seed
def test_rehearsal_on_listed_market_reproduces_targets():
    # check_revenue / check_limit_up / check_exit(rule="T15") / check_washout on the TWSE panel with config.DESIGN
    # (and HOLDOUT) return the same diff, t and counts as tests/targets.py for h1, rebound, swing W3 and h3
def test_otc_module_cannot_run_while_locked():       # load_panel on a tpex-tagged db raises OtcLocked (no registration)
```

- [ ] **Step 2:** 確認失敗，實作，跑到通過。預演測試是這個 Task 的重點：上櫃只能算一次，程式必須先在已知答案的上市資料上證明正確。
- [ ] **Step 3:** 把本文件「上櫃檢驗的規則」一節寫成草稿 `registrations/草稿/上櫃檢驗登記（草稿）.md`（白話繁體中文；賣出線填入第 1 題的結論；截止日留空）。**不得**建立 `registrations/上櫃檢驗登記.md`。確認防火牆仍然關著。Commit。

---

### Task 10: 登記並執行上櫃檢驗（需要使用者同意）

**Files:**
- Create: `registrations/上櫃檢驗登記.md`, `reports/上櫃檢驗結果.json`, `reports/上櫃檢驗結果.md`, `tests/test_main_otc.py`
- Modify: `src/twsig/__main__.py`, `src/twsig/studies/otc.py`（報告文字）

**Interfaces:**
- Produces: `python -m twsig otc-verify`：`reports/上櫃檢驗結果.json` 已存在時不重算，只重新產生報告；不存在時要求登記檔存在，載入兩個 `Panel`，套用 `mask_suspects`，執行 `otc.run`，寫 JSON 與報告。

- [ ] **Step 1: 停下來請使用者確認。** 這一步打開防火牆，用掉專案唯一沒碰過的樣本，無法復原。把草稿交給使用者看，說明：四項檢驗與門檻、賣出線是哪一種、可疑的三檔怎麼處理、算完之後上櫃資料不再用來檢驗別的想法。得到明確同意才繼續；使用者要求修改時先改草稿再請他確認。
- [ ] **Step 2:** 寫測試（合成的兩個小資料庫、`monkeypatch` 路徑）：沒有登記檔時指令失敗而且不寫任何檔案；有結果檔時不重算（把 `otc.run` 換成會丟例外的函式，指令仍成功）。實作。`pytest -q` 全綠。Commit 程式。
- [ ] **Step 3:** 執行 `python -m twsig update --market tpex`，讀出 `complete_through`。把草稿移到 `registrations/上櫃檢驗登記.md`，填入登記日期與上櫃截止日，Commit（只有登記檔）。
- [ ] **Step 4:** 執行 `python -m twsig otc-verify` 一次。Commit `reports/上櫃檢驗結果.json` 與 `reports/上櫃檢驗結果.md`。報告比照 `reports/回測報告.md` 的寫法：四項各自的數字、門檻、成立與否、對工具的影響；照實寫，不成立的不找理由。
- [ ] **Step 5:** 不得再對上櫃資料執行其他研究計算。回報四項結果。

---

## 第四階段：規則檔、每日狀態、通知紀錄

### Task 11: 規則檔

**Files:**
- Create: `src/twsig/rules.py`, `tests/test_rules.py`, `rules/rules.json`, `rules/crowd_ref.json`
- Modify: `src/twsig/__main__.py`

**Interfaces:**
- Consumes: `reports/回測結果.json`、`reports/上櫃檢驗結果.json`、`data/derived/reproduce.json`（`python -m twsig reproduce` 的輸出；不存在時先執行一次）、`events.h2`（設計樣本的擁擠分數參考值）。
- Produces:
  - `rules.build(backtest: dict, otc: dict, reproduce: dict, crowd_ref_sha: str, decided_on: str) -> dict`，結構：

```json
{"format": 1, "version": "<decided_on>-<內容雜湊前 8 碼>", "decided_on": "YYYY-MM-DD",
 "core": {"etf": "0050"},
 "revenue": {"level": "通過|參考", "publish_day": 11, "otc_note": bool},
 "exit": {"rule": "T15|MA60|SPLIT", "rebuy": bool, "level": "通過|參考", "cost_pp": number|null,
          "shaken_out_share": [number, number]},
 "crowd": {"level": "參考", "runup": 0.5, "window": 60, "ref_file": "crowd_ref.json", "ref_sha256": "..."},
 "shock": {"level": "參考", "drop": 0.07, "spacing": 40, "history": {"all": {...}, "above200": {...}, "below200": {...}}},
 "rebound": {"level": "參考", "limit_up_level": "通過|參考", "false_start_share": [number, number]},
 "trend": {"level": "參考", "ma": 200, "default_on": false, "backtest": {...第 3 題的差距...}},
 "washout": {"enabled": bool, "level": "通過（上櫃）"|null},
 "notices": {"level": "未檢驗"},
 "overall": {"q4_main_passed": bool, "gap_cagr": number, "dd_ratio": number}}
```

    `exit.shaken_out_share` 是重現結果裡「賣出後股票反而更高」的比例（調整與驗證兩段；`SPLIT` 用 T15 的數字）。`shock.history` 是急跌長度描述統計的摘要（次數、到最低點天數的中位數與中間一半的範圍、再跌幅度中位數、60 日後較高的比例）。`rebound.false_start_share` 是兩段樣本的又破底比例。這三組數字都從 `reproduce` 的結果取，不重新定義。
  - `rules.crowd_reference(P: Panel) -> dict`：`events.h2(P, config.DESIGN)` 回傳的 `ref`，轉成可以存成 JSON 的串列。
  - `rules.write(rule: dict, path)`、`rules.load(path) -> dict`（`version` 與內容不符、或 `crowd_ref.json` 的雜湊不符時丟 `ValueError`）。
  - `python -m twsig finalize-rules`：產生兩個檔。規則檔已存在而且內容相同時不做任何事；內容不同時拒絕覆寫，除非加 `--new-version`（舊檔改名成 `rules/rules-<舊版本>.json` 保留）。

- [ ] **Step 1: 寫測試。** `build` 對四種輸入組合的等級對應（賣出線在上櫃成立與否、洗出成立與否、第 1 題是否落到 fallback → `cost_pp` 有值）；`version` 隨內容改變；`load` 拒絕被改過的檔；`finalize-rules` 不覆寫既有版本；使用者自己決定的參數（趨勢規則開關、個股占比）**不在**規則檔裡。
- [ ] **Step 2:** 實作，跑到通過。執行 `python -m twsig finalize-rules`，`decided_on` 用當天（台北時間）。Commit 程式與兩個規則檔。

---

### Task 12: 每日狀態——大盤與全市場

**Files:**
- Create: `src/twsig/daily/__init__.py`, `src/twsig/daily/market.py`, `tests/test_daily_market.py`

**Interfaces:**
- Consumes: `signals.shock.table`, `signals.trend.state`, `panel.load_index`, `Panel`, `rules.load`。
- Produces: `daily.market.state(index: pd.DataFrame, date: str, rules: dict, P_twse: Panel, P_otc: Panel | None, names: dict) -> dict`，鍵：

```json
{"index_close": number, "dd20": number,
 "shock": {"alert_today": bool, "last_alert": "YYYY-MM-DD"|null, "sessions_since": int|null, "above200": bool, "level": "參考"},
 "rebound": {"today": bool, "level": "參考",
             "limit_up": [{"code": "...", "name": "...", "market": "twse|tpex"}], "limit_up_level": "通過|參考"},
 "trend": {"out": bool, "since": "YYYY-MM-DD"|null, "changed_today": bool, "level": "參考"}}
```

  `limit_up` 只在 `rebound.today` 為真時列出：當天在股票範圍內而且收漲停（`P.lu`）的股票，依代號排序；`P_otc` 是 `None` 時只列上市。`trend.changed_today` 為真 = `date` 是當月第一個交易日而且狀態和上個月不同。`date` 不在指數資料裡時丟 `ValueError`。

- [ ] **Step 1: 寫測試**：合成指數——急跌日 `alert_today` 為真、之後 40 個交易日內不再為真、`sessions_since` 逐日加一；起漲日列出收漲停的股票、非起漲日是空的；趨勢在月初改變時 `changed_today` 為真；**不偷看未來**：把指數與 `Panel` 截到 `date` 再算，結果相同（用 `tests/helpers.assert_no_lookahead` 的做法）；seed 測試：2026-11-24 的結果和 `signals.shock.table` 在那一天的列一致。
- [ ] **Step 2:** 實作，跑到通過。Commit。

---

### Task 13: 每日狀態——個股、點子、輸出檔

**Files:**
- Create: `src/twsig/daily/inputs.py`, `src/twsig/daily/stocks.py`, `src/twsig/daily/state.py`, `tests/test_daily_inputs.py`, `tests/test_daily_stocks.py`, `tests/test_daily_state.py`, `docs/每日狀態格式.md`, `tests/fixtures/inputs_example.json`
- Modify: `src/twsig/__main__.py`

**Interfaces:**
- Consumes: `signals.revenue.ratio_asof`, `signals.exitline`, `signals.crowd`, `signals.washout`, `rules.load`, `notices.active`, `daily.market.state`, `panel.load_panel(..., provisional=)`。
- Produces:
  - 輸入檔（JSON）：

```json
{"settings": {"trend_rule": false, "stock_share": 0.2},
 "holdings": [{"code": "2330", "buy_date": "2026-03-02", "shares": 100, "price": 950.0}],
 "ideas": [{"code": "2327", "date": "2026-05-04", "source": "朋友", "reason": "...", "wrong_if": "..."}]}
```

  - `inputs.load(path) -> dict`：格式錯誤時丟 `ValueError`，訊息指出是第幾筆的哪個欄位。同一個代號可以有多筆買進。
  - `stocks.state(P: Panel, date: str, item: dict, role: str, rules: dict, crowd_ref: dict, core_adj: pd.Series, notices: pd.DataFrame, names: dict) -> dict`：

```json
{"code": "...", "name": "...", "market": "twse|tpex", "role": "holding|idea", "status": "ok|no_data|not_trading|before_data|locked",
 "in_universe": bool, "tested": bool,
 "revenue": {"month": "YYYY-MM", "ratio": number, "rank_pct": number, "at_high": bool, "published_today": bool, "level": "..."} | null,
 "exit": {"rule": "...", "line": number, "close": number, "distance": number, "breached": bool, "breached_on": "YYYY-MM-DD"|null,
          "half_sold_on": "YYYY-MM-DD"|null, "level": "..."} | null,
 "crowd": {"active": bool, "event_date": "YYYY-MM-DD"|null, "score_pct": number|null, "top_third": bool, "level": "參考"},
 "notices": [{"kind": "attention|disposition", "start": "...", "end": "...", "new_today": bool}],
 "washout": {"state": "pending|washed|rebuilt|neither", "event_date": "...", "level": "..."} | null,
 "since": {"from": "YYYY-MM-DD", "stock_return": number, "core_return": number}}
```

    - `exit` 只給持股：賣出線從 `buy_date`（非交易日就用之後第一個交易日）起用還原收盤價計算，再換回目前的股價（`line = 還原線 × 當天收盤 ÷ 當天還原收盤`）；`breached_on` 是買進後第一次收盤碰線的日期；`SPLIT` 規則另給 `half_sold_on`，而且 `line` 是下一條還沒碰到的線。
    - `revenue.rank_pct` 是當天股票範圍內比值由高到低的百分位；`published_today` 為真 = `date` 是當月第 11 日以後的第一個交易日。
    - `crowd.active` 為真 = 最近 60 個交易日內有飆股事件（`crowd.runup_events`）；`top_third` 用規則檔指向的參考值。
    - `washout` 只在 `rules["washout"]["enabled"]` 為真時計算，否則是 `null`。啟用時：取該股最近 250 個交易日內最後一次崩跌事件（`washout.events`）；沒有事件是 `null`；事件後不滿 40 個交易日是 `pending`；滿了之後用 `washout.classify` 的結果（洗出、重新堆高、兩者皆非）。
    - `tested` 為假 = 當天不在股票範圍內；畫面要註明規則沒有在這類股票上測過。
    - `status`：`no_data`（代號不在任何資料庫）、`not_trading`（最近 60 個交易日沒有成交）、`before_data`（買進日早於該股第一筆資料）、`locked`（上櫃股票而防火牆未開）。不是 `ok` 時其他欄位是 `null`，但仍回傳這一筆。
  - `state.build(date: str | None, inputs: dict, rules_path: Path, provisional: bool = False) -> dict`：

```json
{"format": 1, "date": "YYYY-MM-DD", "final": bool, "data_through": {"twse": "...", "tpex": "..."|null},
 "rules_version": "...", "settings": {...}, "market": {...}, "stocks": [...], "warnings": ["..."]}
```

    `date` 是 `None` 時用上市的 `complete_through`（`provisional` 時用資料庫裡最後一個有股價的日子）。`date` 晚於 `complete_through` 而且不是 `provisional` 時丟 `ValueError`。`date` 不是交易日時改用之前最近的交易日並在 `warnings` 註明。上櫃 `Panel` 只在輸入檔含上櫃代號、或當天是起漲日時才載入。
  - `python -m twsig state [--date D] --inputs PATH --out PATH [--provisional]`。
  - `docs/每日狀態格式.md`：每個欄位的意義、單位、可能的值，以及輸入檔的格式。專案二只依這份文件讀檔。

- [ ] **Step 1: 寫測試**

```python
def test_inputs_reject_bad_rows_with_position():
def test_exit_line_in_todays_prices_across_a_dividend():
    # stock 100 -> ex-dividend day (ref 95) -> flat: the line in today's prices is 0.85 * highest *adjusted* close
    # converted with close/adj; it does not jump on the ex-dividend day beyond the dividend itself
def test_exit_line_survives_a_split():               # 4-for-1 par change with a 'par' action row
def test_breached_on_is_first_touch_and_stays():
def test_split_rule_reports_half_then_next_line():
def test_buy_date_on_a_holiday_uses_next_trading_day():
def test_statuses_for_unknown_code_halted_stock_and_early_buy_date():
def test_out_of_universe_stock_is_reported_untested():
def test_revenue_published_today_flag_and_rank():
def test_crowd_top_third_uses_reference_file():
def test_washout_absent_when_rule_disabled():
def test_washout_pending_before_40_days_then_classified():
def test_idea_return_vs_core_since_idea_date():
def test_state_no_lookahead(tmp_path):                # build on a db cut at D equals build on the full db for D
def test_state_refuses_date_after_complete_through_unless_provisional(tmp_path):
def test_state_same_inputs_same_bytes(tmp_path):       # json.dumps(sort_keys=True) identical across two runs
def test_otc_holding_is_locked_without_registration(tmp_path, monkeypatch):
@pytest.mark.seed
def test_state_on_real_data_with_example_inputs():     # runs for the latest complete day, every stock has a status
```

- [ ] **Step 2:** 確認失敗，實作，跑到通過。
- [ ] **Step 3:** 寫 `docs/每日狀態格式.md`。用 `tests/fixtures/inputs_example.json`（兩檔持股、一個點子、一個打錯的代號）在真實資料上執行一次，確認輸出符合文件。Commit。

---

### Task 14: 通知紀錄

**Files:**
- Create: `src/twsig/notifylog.py`, `tests/test_notifylog.py`
- Modify: `src/twsig/__main__.py`, `docs/每日狀態格式.md`（加「通知紀錄」一節）

**Interfaces:**
- Consumes: `state.build` 的輸出。
- Produces:
  - `notifylog.derive(state: dict) -> list[dict]`：只由當天的狀態決定。種類與觸發條件：
    - `shock`：`market.shock.alert_today`
    - `rebound`：`market.rebound.today`（`detail` 含漲停名單）
    - `trend`：`market.trend.changed_today` 而且 `settings.trend_rule` 為真
    - `exit`：持股的 `exit.breached_on == date`（`SPLIT` 的第一批用 `exit_half`，條件是 `half_sold_on == date`）
    - `revenue`：持股或點子的 `revenue.published_today`
    - `crowd`：`crowd.event_date == date` 而且 `top_third`
    - `notice`：任何一則公告的 `new_today`
    每筆：`{"id", "date", "kind", "code"|null, "level", "price", "detail", "rules_version"}`；`id` 是 `date|kind|code` 的 SHA-1；`price` 是當天收盤價（大盤通知用指數收盤）。
  - `notifylog.append(path: Path, entries: list[dict], backfilled: bool = False) -> int`：JSON Lines，只能新增。每行多三個欄位：`backfilled`、`prev`（上一行的 `hash`，第一行是 64 個 0）、`hash`（這一行除了 `hash` 以外的內容加上 `prev` 的 SHA-256）。`id` 已在檔案裡的不再寫入。回傳新增筆數。以新增模式開檔，不改寫既有內容。
  - `notifylog.verify(path) -> list[str]`：回傳有問題的行（雜湊不符、`prev` 接不上、JSON 壞掉）；沒有問題回空串列。
  - `python -m twsig notify [--date D] --inputs PATH --log PATH [--backfill-from D0]`：`state.final` 為假時拒絕寫入。`--backfill-from` 對 D0 到 `--date`（預設最新完整日）之間每個交易日依序執行，只寫大盤與全市場的種類（`shock`、`rebound`、`trend`），並標 `backfilled`。寫入前先 `verify`，有問題就停下來。

- [ ] **Step 1: 寫測試**

```python
def test_derive_each_kind_from_a_handwritten_state():
def test_derive_nothing_on_a_quiet_day():
def test_trend_notification_needs_the_user_setting():
def test_append_is_idempotent():                       # same entries twice -> second call returns 0, file unchanged
def test_chain_detects_edit_delete_and_reorder():       # verify names the line
def test_append_never_rewrites_existing_bytes():        # prefix of the file is byte-identical after another append
def test_notify_refuses_provisional_state(tmp_path):
def test_backfill_writes_market_kinds_only_and_marks_them(tmp_path):
def test_each_entry_carries_rules_version():
```

- [ ] **Step 2:** 確認失敗，實作，跑到通過。Commit。

---

### Task 15: 一個指令重跑全部、收尾

**Files:**
- Modify: `src/twsig/__main__.py`, `tests/test_main.py`, `docs/2026-11-26-台股訊號工具-design.md`（「定案後的修訂」加一段）, `docs/data-sources.md`
- Create: `docs/指令說明.md`

**Interfaces:**
- Produces: `python -m twsig research`：依序 (1) `reproduce`（87 項對照）；(2) 重新執行完整回測，和 `reports/回測結果.json` 逐項比較，除 `commit` 外必須完全相同，不同就以非 0 結束並列出差異，**不覆寫**既有結果；(3) 從既有的 `reports/上櫃檢驗結果.json` 重新產生報告（不重算）；(4) 重新產生 `reports/回測報告.md`。

- [ ] **Step 1:** 寫測試（合成資料、`monkeypatch` 路徑）：結果相同時以 0 結束；回測結果不同時以非 0 結束而且結果檔沒有被改動；上櫃那一步不呼叫 `otc.run`。實作，跑到通過。
- [ ] **Step 2:** `docs/指令說明.md`：每個指令一句話說明做什麼、多久、產生哪些檔案（`update`、`check`、`reproduce`、`backtest`、`otc-verify`、`finalize-rules`、`state`、`notify`、`research`）。
- [ ] **Step 3:** 設計文件「定案後的修訂」加一段，列出這份計畫的裁定（「回測規則」一節裡標「裁定」的各點、R21 的處理、公告只從 2026 年起存、趨勢規則改用月初判斷的寫法），並註明都寫在兩份登記檔裡。
- [ ] **Step 4:** 完整驗證：`pytest -q` 全綠；`python -m twsig update --market all` 第二次執行沒有新增；`python -m twsig research` 以 0 結束；`python -m twsig state` 與 `notify` 用範例輸入檔各執行一次；`python -m twsig check --market twse` 以 0 結束（或只剩 Task 2 回報過的待查項目）。Commit。

---

## 完成的標準

- 兩份登記檔都在計算之前 commit；`git log` 看得出登記檔早於對應的結果檔。
- `reports/回測報告.md` 回答了第 1 至 4 題，`reports/上櫃檢驗結果.md` 回答了第 5、6 題；沒有通過的照實寫。
- `rules/rules.json` 存在，內容由結果檔依登記的規則自動產生。
- `python -m twsig state` 對給定日期與輸入檔產生符合 `docs/每日狀態格式.md` 的輸出；截掉之後的資料，同一天的輸出不變。
- 通知紀錄只能新增，改動會被 `verify` 抓到。
- `python -m twsig research` 重跑全部檢驗，結果和已 commit 的相同。
- 上櫃資料只被用於登記的四項檢驗。
