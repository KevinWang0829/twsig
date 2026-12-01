# 專案二之二：引擎補強、成績單與本機介面 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把第一份計畫留下的三個缺口補上，算出成績單，並讓引擎以一個只聽本機的小伺服器提供畫面需要的全部資料與動作；做完後，畫面（下一份計畫）只要對著這個本機介面寫。

**Architecture:** 規則與帳務仍然全部在 Python 的 `twsig`。新增 `twsig serve`：只綁 `127.0.0.1` 的 HTTP 伺服器（標準函式庫），回傳 JSON、提供靜態網頁檔；快的動作（看清單、記帳）在伺服器行程裡直接做，不匯入 pandas；慢的每日執行由伺服器另開 `twsig daily` 子行程。Mac 外殼（再下一份計畫）只負責開視窗、啟動這個伺服器、排程與通知。成績單在每日執行時算好存成檔案。

**Tech Stack:** Python 3.9、pandas 2.0.0、numpy 1.24.2、pytest；HTTP 伺服器、SQLite、JSON、雜湊只用標準函式庫。不加新套件。

**Spec:** `docs/2026-11-28-Mac桌面軟體-design.md`（第五、六、七、八、九、十一、十三節，以及最後一節第 26、27、30、31 項留下的事）。引擎現在的格式與指令在 `docs/操作清單格式.md`、`docs/每日狀態格式.md`、`docs/指令說明.md`；它們是這份計畫改動的起點，也是做完之後必須仍然說實話的文件。

**專案二分三份計畫（這是第二份的第一段）：**

1. **這一份**：引擎補強、成績單、本機介面。做完可以用瀏覽器或 `curl` 對本機介面做完一整天的流程。
2. **下一份（畫面）**：六個頁面（今天、持股、候選、點子、成績單、設定），照 `clean-frontend` 與設計第五節，由這個伺服器提供；做完使用者就能在瀏覽器裡用。等這一份做完、介面定下來再寫。
3. **再下一份（Mac 外殼）**：原生視窗、背景排程、Mac 通知、第一次使用的流程。

**這份計畫不包含：** 任何畫面檔（HTML／CSS／JS）、Mac 外殼、排程、Mac 通知、新的研究或規則。

**執行前提：** 在主資料夾 `~/Desktop/股票提醒` 的分支 `feat/twsig-desk-api`（從 `main` 開，這份計畫已提交在上面）。不合併、不推送，除非使用者要求。`data/tw.db`、`data/tpex.db` 已存在；任何 Task 都不執行 `python -m twsig update`。

## Global Constraints

- 第一份計畫的 Global Constraints 全部沿用（`docs/superpowers/plans/2026-11-28-twsig-desk-engine.md`）：凍結的檔案（`registrations/`、`rules/`、`reports/回測結果.json`、`reports/上櫃檢驗結果.json` 不得改；不執行 `otc-verify`、`finalize-rules`、`backtest`）、`backtest/spec.py`／`engine.py`／`market.py`／`signals/*`／`studies/*`／`panel.py` 不得修改、一套邏輯（空位、金額、候選、成交順序只在 `daily/plan.py`）、同樣的輸入同樣的位元組（每日狀態與清單檔不讀時鐘與日曆）、帳本只往後加、不自動修復、時間一律台北時間、`pytest -q` 全綠且輸出乾淨才 commit。
- **精確模式不動。** `plan.settle` 在 `whole_shares` 為假時的每一個運算都不得改；`tests/test_plan_parity.py` 不得修改，`tests/test_desk_seed.py` 的回測對答案必須照樣通過。
- **上櫃資料只作營運用途。** 成績單只計算使用者自己帳上出現過的代號（持股、賣出、勾選、點子）的結果；不得對上櫃股票做任何超出使用者自己項目的統計，測試與輸出不得印出上櫃股價或報酬。候選與營收排名仍只用上市面板。
- **快的路徑不匯入 pandas／numpy。** `ledger`、`daily/plan`、`daily/view`、`daily/home`、`daily/desk`、`daily/restart`、`anchor`、`calendar`、`extra`、`taipei`、`rulespage`、`serve`，以及指令 `view`、`ledger …`、`anchor check`、`log restart`、`setup`、`rules-page`、`serve`。伺服器行程裡只有另開的 `daily` 子行程會用到 pandas。
- **伺服器只聽本機。** 只綁 `127.0.0.1`；每個請求都要帶這次啟動的金鑰（cookie）；檢查 `Host`；會改東西的請求必須是同源的 `POST`、`Content-Type: application/json`。不開任何對外的連線。
- **格式版本維持 1。** 還沒有任何真實的使用者資料夾，所以清單檔、狀態檔、帳本新增欄位或事件不升版本；三份文件要同步說清楚新增了什麼。
- **文件說實話。** 每個 Task 改到格式或指令時，在同一個 commit 更新 `docs/操作清單格式.md`、`docs/每日狀態格式.md`、`docs/指令說明.md` 對應的段落；Task 11 另寫 `docs/本機介面.md`。
- 數值：最多 5 檔、買進等待 5 個交易日、買回 120 個交易日、正式清單不早於隔天台北時間 07:00、備份保留 30 份。

## Review Focus

1. **沒有金鑰、或從別的網頁送來的請求**：伺服器回 403，帳本與任何檔案都沒有被動到。（Task 10）
2. **連按兩次「更新」**：第二次得到「已經在跑」，同一時間只有一個 `daily` 子行程。（Task 10）
3. **第一次設定按了兩次，或帳本已經有東西**：拒絕，帳本一個位元組都沒變。（Task 9）
4. **帳上有查不到股價的代號**（00646、打錯的代號）：成績單照樣算得出來，那一筆用成本或自己填的金額，不當機。（Task 6）
5. **紀錄和指紋檔都沒問題時按了「重新開始紀錄」**：拒絕，沒有任何檔案被改名。（Task 3）

---

## 檔案結構

| 檔案 | 責任 |
|---|---|
| `src/twsig/daily/view.py`、`daily/plan.py`（改） | 作廢重輸的混合情況；清單檔的賣出列帶每一筆持股的股數 |
| `src/twsig/daily/state.py`、`daily/stocks.py`（改） | 資料落後的持股帶著「已知的跌破」 |
| `src/twsig/daily/restart.py`（新，只用標準函式庫） | 紀錄出問題後保留舊檔、開新紀錄 |
| `src/twsig/notifylog.py`、`daily/home.py`、`daily/run.py`（改） | `restart` 行、未寫進紀錄的檔改放一旁、自動勾選補寫、備份、成績單檔 |
| `src/twsig/ledger.py`（改） | 事件 `dividend`、`ack`；帳多 `acks` |
| `src/twsig/daily/desk.py`（新，只用標準函式庫） | 使用者資料夾的讀寫動作：現在的清單、待辦清單、記一筆、抽籤、第一次設定、待確認的除權息 |
| `src/twsig/daily/scorecard.py`（新） | 成績單：帳戶曲線、紀錄是否完整、每一筆、每個來源、點子 |
| `src/twsig/rulespage.py`（新，只用標準函式庫） | 規則頁要顯示的數字，全部從規則檔與結果檔讀 |
| `src/twsig/serve.py`（新，只用標準函式庫） | 本機 HTTP 伺服器 |
| `src/twsig/__main__.py`（改） | 指令 `log restart`、`setup`、`rules-page`、`serve`；既有 desk 指令改呼叫 `daily/desk.py` |
| `docs/本機介面.md`（新）與三份既有文件（改） | 介面與格式文件 |

使用者資料夾新增的東西（所有 Task 共用）：

```
<home>/scorecard.json                 每次每日執行重寫
<home>/backups/YYYY-MM-DD/{ledger.jsonl,notify.jsonl}
<home>/days/YYYY-MM-DD/superseded/<n>/…   沒寫進紀錄、後來被重算取代的檔
<home>/log/notify.<時間>.old.jsonl     重新開始紀錄時保留的舊檔
```

---

### Task 1: 待辦清單：作廢重輸的混合情況

第一份計畫最後留下的角落（設計文件最後一節第 30、31 項）：清單的一筆賣出含同一檔的兩筆持股，其中一筆被作廢後重新輸入時，待辦清單漏列重新輸入的那一筆。

**Files:**
- Modify: `src/twsig/daily/plan.py`（`build`：賣出列多 `lot_shares`）、`src/twsig/daily/view.py`（`build` 裡處理 `plan["sells"]` 的那一段）
- Modify: `docs/操作清單格式.md`（第三節 `sells`、第四節 `done`／`shares`／`issues`）
- Test: `tests/test_daily_plan.py`、`tests/test_daily_view.py`、`tests/test_desk_end_to_end.py`

**Interfaces:**
- Consumes: `ledger.book` 的 `lots`、`closed_lots`、`managed`、`skips`、`sold`。
- Produces: 清單檔 `sells[*]["lot_shares"]`：`{lot: 那一天這筆持股的股數}`，鍵就是 `lots` 裡的名字，值的和等於 `shares`。

待辦清單對清單檔每一列賣出（代號、`lots`、`lot_shares`）的判斷，逐筆持股看現在的帳：

- **還有股數的**（在 `lots` 裡）：算它現在的股數。
- **已經歸零的**（在 `closed_lots` 裡）：算 0。
- **消失的**（兩邊都沒有，也就是被 `void` 作廢）：把它在 `lot_shares` 的股數加進「待補」。
- 「補得到的」= min(待補, 這個代號現在在**這一列沒列**的持股裡的股數)。
- 這一列的 `shares` = 還有股數的那幾筆的和 + 補得到的。補得到的大於 0 時，`issues` 加一筆 `{"code", "status": "changed_since_plan"}`。
- `shares` 是 0 時：這一列所列的持股沒有任何一筆消失 → `done`；有消失的，而這個代號現在在帳上的 `sold` 裡、`sell_date` 不早於清單日 → `done`（作廢重輸後賣光了）；其餘情況不列在 `items`、`done`、`skipped` 任何一個。
- 「略過這次」與「自己管」的處理不變（先判斷 `done`，再 `skipped`，再自己管）。
- 清單檔沒有 `lot_shares`（舊檔）時，待補用這一列的 `shares` 減掉還有股數的那幾筆的和（最小 0）。

- [ ] **Step 1: 寫失敗的測試**

`tests/test_daily_plan.py`：

```python
def test_sell_rows_carry_the_shares_of_each_lot(desk):
    # 同一檔兩筆都跌破的持股 L1（100 股）、L2（40 股）
    row = [s for s in p["sells"] if s["code"] == code][0]
    assert row["lot_shares"] == {"L1": 100, "L2": 40} and sum(row["lot_shares"].values()) == row["shares"]
```

`tests/test_daily_view.py`（清單檔手寫：2327 的賣出列 `lots: ["L1", "L9"]`、`lot_shares: {"L1": 160, "L9": 50}`、`shares: 210`）：

```python
def test_one_lot_voided_and_reentered_while_the_other_is_open():
    # void L1；open L1b 2327 160 股；L9 還在
    v = view.build(PLAN2, bk, "2026-11-30")
    assert item(v, "sell:2327")["shares"] == 210
    assert {"code": "2327", "status": "changed_since_plan"} in v["issues"]

def test_the_cap_does_not_count_shares_already_sold_from_the_row():
    # L9 賣光（50 股）；void L1；另外有一筆清單沒列的 2327 持股 300 股
    assert item(v, "sell:2327")["shares"] == 160          # 不是 210

def test_voided_reentered_and_sold_out_is_done():
    # void L1（列只有 L1）；open L1b 160；sell 2327 160，日期在清單日之後
    assert v["done"] == ["sell:2327"] and "sell:2327" not in ids(v)

def test_voided_and_never_held_again_is_in_no_list():
    # void L1，之後沒有任何 2327 的事件
    assert "sell:2327" not in ids(v) + v["done"] + v["skipped"]

def test_a_plan_file_without_lot_shares_still_works():      # 拿掉 lot_shares：待補 = shares − 還在的
```

`tests/test_desk_end_to_end.py`：作廢 L2、重輸 L2b、賣光 L2b 的那一步，預期改回 `done` 含那一筆賣出。

- [ ] **Step 2: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_daily_plan.py tests/test_daily_view.py tests/test_desk_end_to_end.py -q`
Expected: 新測試 FAIL（沒有 `lot_shares`；混合情況只列 50 股）。

- [ ] **Step 3: 實作並更新文件的對應段落**

- [ ] **Step 4: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_daily_plan.py tests/test_daily_view.py tests/test_desk_end_to_end.py tests/test_plan_parity.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add src/twsig/daily/plan.py src/twsig/daily/view.py docs/操作清單格式.md tests/test_daily_plan.py tests/test_daily_view.py tests/test_desk_end_to_end.py
git commit -m "View: a voided and re-entered lot of a multi-lot sale is still listed; plan rows carry each lot's shares"
```

---

### Task 2: 資料落後的持股帶著已知的跌破

設計文件最後一節第 26 項：上櫃資料落後的那幾晚，上櫃持股的賣出從最新的暫定清單消失。賣出線一旦跌破就不會再變（`exit.breached_on`），所以用那個市場資料完整到的最後一天判斷就夠了。

**Files:**
- Modify: `src/twsig/daily/state.py`（`build` 裡 `m not in days` 的分支）、`src/twsig/daily/stocks.py`（`KEYS` 加 `as_of`）、`src/twsig/daily/plan.py`（`facts`／`build`）
- Modify: `docs/每日狀態格式.md`（`stocks[]` 的 `as_of`、`data_behind` 的說明）、`docs/操作清單格式.md`（第三節 `sells`、`issues`，第九節那一條限制）
- Test: `tests/test_daily_state.py`、`tests/test_daily_plan.py`、`tests/test_notifylog.py`

**Interfaces:**
- Consumes: `stocks.Day`、`stocks.state`、`state.build` 已載入的面板。
- Produces:
  - 每日狀態每一筆多一個鍵 `as_of`：平常是 `null`。`status` 是 `data_behind`、而那個市場的面板已載入且有不晚於狀態日的交易日時，`as_of` 是那個面板最後一個交易日 L；這一筆另外有 `close`（L 的收盤）、`effective_date`，以及持股（不是 0050）在 L 那天照 `stocks.state` 算出的 `exit`（只有那天的狀態是 `ok` 時才帶，否則 `null`）。其他區塊照舊是 `null`，`status` 照舊是 `data_behind`。
  - 清單檔：`status` 是 `data_behind`、`exit.breached_on` 有值的持股，照樣併進 `sells`；那一列多 `as_of`（平常的列是 `null`），`close` 用這一筆的 `close`。`issues` 照舊列出 `{code, status: "data_behind"}`。

要點：

- 參考日晚於 L 的持股（在落後期間才買的），那天的 `stocks.state` 不是 `ok`，所以沒有 `exit`，和現在一樣只在 `issues`。
- 落後期間才第一次跌破的，要等資料到了才看得到；這一點寫進文件第九節，取代現在那一條。
- `notifylog.derive` 只看 `ok` 的股票，不變：帶 `as_of` 的那一筆不會產生任何通知。
- 用得到上櫃資料而它落後時，狀態本來就不是正式的；這個 Task 不改 `final` 的判斷。

- [ ] **Step 1: 寫失敗的測試**

`tests/test_daily_state.py`（用既有的世界，把上櫃資料庫的 `complete_through` 設在一個上櫃持股已經跌破之後、狀態日之前的日子）：

```python
def test_a_lagging_otc_holding_keeps_its_known_breach(world, tmp_path, monkeypatch):
    e = entry(s, otc_code)
    assert e["status"] == "data_behind" and e["as_of"] == otc_through
    assert e["exit"]["breached_on"] == known_breach_day and e["close"] is not None
    assert e["revenue"] is None and e["crowd"] is None and e["since"] is None and e["notices"] is None
    assert s["final"] is False

def test_a_holding_bought_during_the_lag_has_no_exit(world, tmp_path, monkeypatch):
    assert e["status"] == "data_behind" and e["as_of"] == otc_through and e["exit"] is None

def test_as_of_is_null_for_every_ordinary_entry(env):
    assert all(x["as_of"] is None for x in s["stocks"])
```

`tests/test_daily_plan.py`：

```python
def test_a_known_breach_is_listed_while_its_market_lags(desk):
    row = [x for x in p["sells"] if x["code"] == otc_code][0]
    assert row["as_of"] == otc_through and {"code": otc_code, "status": "data_behind"} in p["issues"]
def test_ordinary_sell_rows_have_as_of_null(desk):
```

`tests/test_notifylog.py`：`derive` 對帶 `as_of` 的那一筆不產生通知。

- [ ] **Step 2: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_daily_state.py tests/test_daily_plan.py tests/test_notifylog.py -q`
Expected: 新測試 FAIL（沒有 `as_of`）。

- [ ] **Step 3: 實作；更新所有斷言每一筆鍵集合的既有測試（不得刪測試）；更新兩份文件**

- [ ] **Step 4: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_daily_state.py tests/test_daily_plan.py tests/test_notifylog.py tests/test_daily_join.py tests/test_daily_run.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add src/twsig/daily/state.py src/twsig/daily/stocks.py src/twsig/daily/plan.py docs/每日狀態格式.md docs/操作清單格式.md tests/
git commit -m "A holding whose market data lag keeps its known breach, and its sale stays listed"
```

---

### Task 3: 紀錄出問題後的接續

設計文件最後一節第 27 項與第 31 項之一。現在通知紀錄或指紋檔出問題時，每日執行只會停下來；這個 Task 提供使用者明白按下之後的接續，並處理兩個相關的小洞。

**Files:**
- Create: `src/twsig/daily/restart.py`
- Modify: `src/twsig/notifylog.py`（`restart` 行）、`src/twsig/daily/home.py`、`src/twsig/daily/run.py`、`src/twsig/__main__.py`（指令 `log restart`）
- Modify: `docs/每日狀態格式.md`（第六節）、`docs/操作清單格式.md`（第一、五、六、九節）、`docs/指令說明.md`
- Test: `tests/test_log_restart.py`、`tests/test_notifylog_day.py`、`tests/test_daily_run.py`

**Interfaces:**
- Consumes: `notifylog.verify`／`tail`／`locked`／`day_lines`、`anchor.check`／`record`、`fsutil`。
- Produces:
  - `notifylog.RESTART_KIND = "restart"`；`notifylog.restart_entry(date: str, detail: dict, rules_version: str) -> dict`：`id = _id(date, "restart", None)`、`code`／`name`／`market`／`tested` 是 `None`、`level` 是 `""`、`price` 是 `0.0`；`detail` 剛好有 `old_log`、`old_lines`、`old_last_hash`、`old_sha256`、`resume_after` 五個鍵。
  - `verify`：`restart` 行只能是第 1 行（否則 `line N: a restart line is only allowed as the first line`）；`detail` 不對是 `line N: malformed restart line`。
  - `Log.closed_through`：`restart` 行的 `detail.resume_after` 不是 `null` 時，它也算一個已結束的日子（和 `day` 行取較晚的）。
  - `home.restart_point(log_path) -> "str | None"`（第一行是 `restart` 行時它的 `resume_after`；紀錄有問題時 `None`）。`home.is_final(home, day, finals)`：`day` 不晚於 `restart_point` 而且 `days/<day>/plan.json` 存在時也算正式（`finals` 的呼叫端把 `restart_point` 一起傳進來；確切的參數形狀由實作者定，但 `home.current` 與 `run` 必須用同一個函式）。
  - `restart.Refused(ValueError)`，屬性 `problems`。
  - `restart.restart(home: Path, anchor_path: Path, at: str, rules_version: str, decided_on: str) -> dict`：回傳 `{"old_log", "old_anchor", "resume_after", "problems_before": [...]}`。
  - 指令 `python -m twsig log restart --home DIR --anchor PATH`：印回傳的 JSON；拒絕時每個問題一行到 stderr、結束碼 1。不匯入 pandas／numpy。
  - 狀態檔多 `superseded`：這次被改放一旁的日子（清單，平常是空的）。

`restart.restart` 的規則：

1. 先算「現在有什麼問題」：`anchor.check(log, anchor)`（它已經包含 `notifylog.verify`）。**沒有任何問題就拒絕**：`the log and the anchor agree; there is nothing to restart`，什麼都不動。
2. 取每日執行的鎖（`<home>/.lock`，不等待）；拿不到就拒絕 `another run is in progress`。
3. `resume_after` = `days/` 裡五個正式檔都在的日子中最新的一天；沒有就是 `null`。
4. 把 `log/notify.jsonl` 改名成 `log/notify.<at 去掉冒號與加號>.old.jsonl`（位元組不動；檔案不存在就跳過，`old_log` 是 `null`）；指紋檔存在時改名成 `<原名>.<同一個時間>.old`。
5. 開新的紀錄，第一行是 `restart_entry`：`date` 是 `resume_after`，`resume_after` 是 `null` 時用 `decided_on`；`detail.old_lines` 是舊檔裡以換行結尾的行數，`old_last_hash` 是舊檔最後一個能解析的行的 `hash`（沒有就 `null`），`old_sha256` 是舊檔位元組的 SHA-256（沒有舊檔時三個都是 0／`null`）。`written_on` 是 `at` 的日期。
6. `anchor.record` 寫新的指紋檔。
7. 任何一步失敗：已經改名的檔不改回來（不自動修復），錯誤照實丟出，訊息說出哪一步、哪個檔。

`run` 的三個改動：

- **接續**：`finals` 從 `closed_through` 的下一個交易日開始（這已經是現在的行為；`restart` 行讓 `closed_through` 等於 `resume_after`），所以新紀錄不會重算舊紀錄裡的日子，也不會拿它們和存檔比。
- **沒寫進紀錄的存檔**：要寫正式的那一天 S，如果 `days/S/` 已經有檔而內容不同，**而且 S 不是正式的**（紀錄裡沒有它的 `day` 行，也不在 `restart_point` 之前）：把 `days/S/` 裡那五個檔搬到 `days/S/superseded/<n>/`（n 從 1 起，取還沒用過的最小數字），再寫新的，照常寫紀錄；狀態檔的 `superseded` 列出 S。S 是正式的而內容不同時，照舊不覆寫、列進 `problems`、那一天不寫紀錄。
- **自動勾選補寫**：每次執行（核對沒有問題時），對紀錄裡最近 5 個非補寫的 `day` 行的日子，由舊到新：最新的那一天照舊（`date` 是執行當天）；較早的日子只有 `provisional_seen` 為真時才寫，`date` 是那一天的隔天（日曆日）。仍然以帳本原始事件裡有沒有（代號, 那一天）的 `pick` 或 `unpick` 判斷，所以重跑、中斷後再跑都不會重複。

- [ ] **Step 1: 寫失敗的測試**

`tests/test_log_restart.py`（用 `tests/desk_helpers.py` 的世界先跑出三個正式日）：

```python
# Review Focus 5
def test_restart_is_refused_when_nothing_is_wrong(desk, tmp_path):
    before = snapshot(home, anchor)                      # 每個檔的名字與位元組
    with pytest.raises(restart.Refused) as e: restart.restart(home, anchor, AT, version, decided)
    assert e.value.problems == ["the log and the anchor agree; there is nothing to restart"]
    assert snapshot(home, anchor) == before

def test_restart_after_trailing_lines_were_removed(desk, tmp_path):
    cut_last_lines(log, 2)
    r = restart.restart(home, anchor, AT, version, decided)
    old = home / "log" / r["old_log"]
    assert old.read_bytes() == cut_bytes and r["resume_after"] == D3
    first = json.loads((home / "log/notify.jsonl").read_text().splitlines()[0])
    assert first["kind"] == "restart" and first["date"] == D3 and first["detail"]["old_sha256"] == sha256(cut_bytes)
    assert first["detail"]["old_lines"] == n_before - 2 and notifylog.verify(home / "log/notify.jsonl") == []
    assert anchor_mod.check(home / "log/notify.jsonl", anchor) == []

def test_run_after_restart_continues_from_the_next_day_without_touching_stored_days(desk, tmp_path):
    # restart 之後往帳本加一筆日期在 D1 的事件（會讓 D1 重算出不同內容），再跑 D4
    st = run.run(home, anchor, at(next_day(D4), "07:00"), updater=ok)
    assert st["ok"] and st["final"]["dates"] == [D4] and stored_bytes(D1, D2, D3) == before
    assert run.current(home) == {"date": D4, "kind": "final", "dir": home / "days" / D4}

def test_days_before_the_restart_point_still_count_as_final(desk, tmp_path):   # home.is_final(D3) 為真、D4 還沒跑時 current 是 D3 final
def test_restart_with_no_stored_day_uses_the_decision_date(desk, tmp_path):
def test_restart_is_refused_while_a_run_holds_the_lock(desk, tmp_path):
def test_restart_command_prints_json_and_imports_no_pandas(desk, tmp_path):
```

`tests/test_notifylog_day.py`：`restart` 行不在第 1 行、`detail` 缺鍵，各回一個問題；`closed_through` 取 `resume_after`。

`tests/test_daily_run.py`：

```python
def test_unlogged_stored_files_that_differ_are_set_aside(desk, tmp_path):
    # 紀錄鎖住讓第一次只存檔不寫紀錄；加一筆日期在 D 的事件；再跑
    assert st["ok"] and st["superseded"] == [D] and (home / "days" / D / "superseded" / "1" / "plan.json").exists()
    assert day_line(D)["detail"]["plan_sha256"] == sha256((home / "days" / D / "plan.json").read_bytes())
def test_final_stored_files_that_differ_are_still_never_overwritten(desk, tmp_path):   # 既有測試的行為保留
def test_older_days_picks_are_written_by_a_later_run_after_a_crash(desk, tmp_path):
    # 兩天一起寫成正式，較早那天暫定清單看過；第一次執行在寫較早那天的勾選時丟例外；第二次執行補上，剛好一筆
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_log_restart.py tests/test_notifylog_day.py tests/test_daily_run.py -q`
Expected: 匯入失敗（`restart` 不存在）與新測試 FAIL。

- [ ] **Step 3: 實作；更新三份文件（第九節那一條「還沒有自動接續的方法」改寫成現在的做法與它的限制：舊紀錄裡的日子在新紀錄沒有 `day` 行，靠 `restart` 行的 `resume_after` 與存檔認定）**

- [ ] **Step 4: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_log_restart.py tests/test_notifylog_day.py tests/test_daily_run.py tests/test_anchor.py tests/test_desk_end_to_end.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add src/twsig/daily/restart.py src/twsig/notifylog.py src/twsig/daily/home.py src/twsig/daily/run.py src/twsig/__main__.py docs/ tests/test_log_restart.py tests/test_notifylog_day.py tests/test_daily_run.py
git commit -m "Restart the log after damage, set unlogged stored files aside, complete older days' automatic picks"
```

---

### Task 4: 備份

設計第七節：帳本和通知紀錄是無法重算的資料，軟體要自動保留舊的副本。

**Files:**
- Modify: `src/twsig/daily/run.py`
- Modify: `docs/操作清單格式.md`（第一、五節）
- Test: `tests/test_daily_run.py`

**Interfaces:**
- Produces: `run.BACKUP_KEEP = 30`；狀態檔多 `backup`：`{"date": 執行當天, "files": [這次複製的檔名]}`，這次沒有複製任何檔時是 `null`。

規則：每次執行，在帳本讀得到、而且通知紀錄與指紋檔核對沒有問題時，於正式日與自動勾選都做完之後：把 `ledger.jsonl`、`log/notify.jsonl` 各自和 `backups/` 裡最新一份同名的檔比位元組，不同（或還沒有備份）才複製到 `backups/<執行當天>/`（同一天再跑會覆寫當天的那一份）。複製用 `fsutil.write_atomic` 的做法（寫完整才換上）。之後只保留日期最新的 30 個備份資料夾，更舊的整個刪掉。帳本或紀錄有問題時不備份，也不刪任何備份。

- [ ] **Step 1: 寫失敗的測試**

```python
def test_first_run_backs_up_the_ledger_and_the_log(desk, tmp_path):
    assert st["backup"] == {"date": today, "files": ["ledger.jsonl", "notify.jsonl"]}
    assert (home / "backups" / today / "ledger.jsonl").read_bytes() == (home / "ledger.jsonl").read_bytes()
def test_unchanged_files_are_not_copied_again(desk, tmp_path):          # 隔天再跑、兩個檔都沒變：backup 是 None，沒有新資料夾
def test_only_the_changed_file_is_copied(desk, tmp_path):
def test_only_thirty_backups_are_kept(desk, tmp_path):                  # 先造 31 個舊資料夾：跑完剩 30 個，最舊的不見
def test_no_backup_and_no_pruning_when_the_anchor_check_fails(desk, tmp_path):
def test_no_backup_of_a_damaged_ledger(desk, tmp_path):
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_daily_run.py -q -k backup`
Expected: FAIL（狀態檔沒有 `backup`）。

- [ ] **Step 3: 實作並更新文件；更新斷言狀態檔鍵集合的既有測試**

- [ ] **Step 4: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_daily_run.py tests/test_main_desk.py tests/test_desk_end_to_end.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add src/twsig/daily/run.py docs/操作清單格式.md tests/test_daily_run.py tests/test_main_desk.py
git commit -m "Daily run keeps dated backups of the ledger and the log"
```

---

### Task 5: 帳本：股利與確認；待確認的除權息

設計第七節：除權息、減資、面額變更由軟體提示，使用者確認後才改帳。清單檔的 `actions` 只出現在事件當天，所以要有一個地方把還沒確認的收起來。

**Files:**
- Create: `src/twsig/daily/desk.py`
- Modify: `src/twsig/ledger.py`
- Modify: `docs/操作清單格式.md`（第二節的事件表與帳；第三節 `actions`）
- Test: `tests/test_ledger.py`、`tests/test_desk.py`

**Interfaces:**
- Produces:
  - 帳本事件 `dividend`：`code`、`amount`（> 0）、`note`（文字）。現金加 `amount`。它不是存入（成績單不把它當成外來的錢，見 Task 6）。
  - 帳本事件 `ack`：`what`（目前只有 `"action"`）、`code`、`on`（日期）、`kind`（文字）。不動現金與持股。
  - `ledger.book(...)["acks"]`：`[{what, code, on, kind}]`，依（`on`, `code`, `kind`）排序。
  - `desk.pending_actions(home: Path, bk: dict) -> list`：把 `days/*/plan.json` 與 `days/*/provisional/plan.json` 的 `actions` 全部收起來，同一個（`code`, `date`, `kind`）只留一筆，去掉帳上已經有對應 `ack`（`code`、`on == date`、`kind` 相同）的，依（`date`, `code`, `kind`）排序，每筆 `{code, market, kind, date}`。讀不到或不是 JSON 的清單檔跳過。
- `daily/desk.py` 只匯入標準函式庫與 `twsig` 裡不帶 pandas／numpy 的模組。

- [ ] **Step 1: 寫失敗的測試**

`tests/test_ledger.py`：

```python
def test_dividend_adds_cash():                         # cash 1000；dividend 2330 amount 450 -> 1450
def test_ack_changes_nothing_but_is_listed():
    assert bk["acks"] == [{"what": "action", "code": "2330", "on": "2026-12-17", "kind": "exr"}] and same_lots_and_cash
def test_dividend_and_ack_field_checks():              # amount <= 0、what 不是 "action"、on 不是日期：各一個問題
```

`tests/test_desk.py`：

```python
def test_pending_actions_collects_across_days_and_drops_the_acknowledged(tmp_path):
    # days/2026-12-17/plan.json actions: 2330 exr；days/2026-12-18/provisional/plan.json actions: 2454 red；另一個日子重複列 2330 exr
    assert desk.pending_actions(home, bk_without_acks) == [two rows in date order]
    assert desk.pending_actions(home, bk_with_ack_for_2330) == [the 2454 row]
def test_pending_actions_skips_unreadable_plan_files(tmp_path):
def test_desk_imports_no_pandas():                     # 子行程裡匯入 twsig.daily.desk 之後 sys.modules 沒有 pandas／numpy
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_ledger.py tests/test_desk.py -q`
Expected: FAIL。

- [ ] **Step 3: 實作並更新文件；更新斷言帳的鍵集合的既有測試**

- [ ] **Step 4: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_ledger.py tests/test_desk.py tests/test_daily_view.py tests/test_plan_parity.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add src/twsig/ledger.py src/twsig/daily/desk.py docs/操作清單格式.md tests/test_ledger.py tests/test_desk.py
git commit -m "Ledger: dividends and acknowledgements; pending corporate actions collected across days"
```

---

### Task 6: 成績單（一）：帳戶與紀錄

設計第五節第 5 點的後兩項：帳戶整體對照「同一筆錢全放 0050」，以及紀錄是否完整。

**Files:**
- Create: `src/twsig/daily/scorecard.py`
- Modify: `src/twsig/daily/run.py`（每次執行寫 `scorecard.json`）
- Modify: `docs/操作清單格式.md`（新的一節「成績單檔」與第一節的檔案表）
- Test: `tests/test_scorecard.py`、`tests/test_daily_run.py`

**Interfaces:**
- Consumes: `ledger.book(events, asof)`、`panel.Panel`（`close`、`adj`、`dates`）、`notifylog.day_lines`／`on_time`／`missing_days`、`anchor.check`、`calendar.next_session`。
- Produces:
  - `scorecard.account(events: list, panels: dict, extra_value, first: str, last: str) -> dict`
    - `panels`：`{"twse": Panel, "tpex": Panel 或缺}`；`extra_value(key, shares, value, day) -> float`：其他資產在那一天的金額（呼叫端用 `extra.closes` 與帳上的 `value` 提供；測試裡用假的）。
    - 回傳 `{"dates": [...], "value": [...], "benchmark": [...], "flows": [{"date", "amount"}]}`：`dates` 是 `first` 到 `last` 的上市交易日。
    - `value[t]` = 那一天的帳（`asof` 那一天）的現金 + 每一筆持股 `shares ×` 那一天的收盤（那一天沒成交用上一次的收盤；代號不在任何面板、或到那一天還沒有收盤時用 `cost`）+ 其他資產。
    - `benchmark`：0050 的還原收盤 `c`。第一天的單位數 `u = value[0] ÷ c[0]`；之後每一筆 `cash` 事件（存入或提出）在它日期當天或之後的第一個交易日 `d` 把 `u` 加上 `amount ÷ c[d]`；`benchmark[t] = u × c[t]`。`dividend`、`set_cash`、`set_shares`、`other` 不算外來的錢。`flows` 列出算進去的每一筆。
    - 0050 不在面板時 `ValueError`。
  - `scorecard.record(log_path, anchor_path, sessions: list, closed_days: set) -> dict`：`{"lines", "days", "backfilled", "late": [日期], "missing": [日期], "restarted": 布林, "problems": anchor.check 的結果}`。`late` 是 `day` 行（非補寫）裡 `notifylog.on_time(行, calendar.next_session(日期, closed_days))` 為假的日子；`missing` 是 `sessions` 裡從紀錄第一個 `day` 行（或 `restart` 行的 `resume_after` 之後）到最後一個 `day` 行之間沒有 `day` 行的日子；紀錄有問題時 `lines` 等數字都是 `null`、只給 `problems`。
  - `scorecard.dumps(obj) -> str`（鍵排序、`ensure_ascii=False`、不含 NaN、結尾換行）。
  - `<home>/scorecard.json`：`{"format": 1, "date": 資料日, "account": …, "record": …, "items": [], "sources": [], "ideas": []}`（後三個由 Task 7 填）。每次每日執行在算出現在那一份清單之後重寫（正式或暫定都寫，用那一天已載入的面板；帳本裡出現過的代號有不在上市面板裡的、而上櫃資料庫存在時，另外載入上櫃面板給成績單用，載入失敗或資料鎖著就不載，那些代號用成本估）；帳本讀不到、或沒有任何清單時不寫、也不刪舊的。狀態檔多 `scorecard`：`true`／`false`（這次有沒有寫）。

- [ ] **Step 1: 寫失敗的測試**

`tests/test_scorecard.py`（面板用 `tests/helpers.py` 的 `make_db`／`bars` 做小的合成資料庫再 `panel.load_panel`；數字自己算得出來）：

```python
def test_value_is_cash_plus_holdings_at_each_days_close():
    # 0050 每天 100、101、102…；1101 每天 50、55、60；帳：第 0 天 cash 1000、open 1101 10 股
    a = scorecard.account(events, panels, no_extra, D[0], D[2])
    assert a["dates"] == D[:3] and a["value"] == [1500.0, 1550.0, 1600.0]

def test_benchmark_is_the_same_money_in_0050_and_follows_deposits():
    # 第 1 天 cash +1010
    assert a["benchmark"][0] == 1500.0
    assert a["benchmark"][1] == pytest.approx(1500 / 100 * 101 + 1010)
    assert a["flows"] == [{"date": D[1], "amount": 1010.0}]

def test_a_dividend_is_not_a_deposit():
    # 第 1 天 dividend 1101 amount 20：value 多 20、benchmark 不多、flows 空的
def test_a_trade_changes_holdings_from_its_own_day():     # 第 1 天 sell 1101 10 股 @55：value[1] 用現金、不再有持股
def test_a_day_without_a_trade_uses_the_last_close():

# Review Focus 4
def test_a_code_without_any_price_is_valued_at_cost_and_other_assets_by_the_callback():
    # open "00646" 200 股 cost 75.9（不在面板）；other key "x" value 5000
    assert a["value"][0] == pytest.approx(cash + 200 * 75.9 + 5000)

def test_missing_core_raises():
def test_record_counts_lines_days_late_and_missing(tmp_path):
    # 用 tests/test_notifylog_day.py 的 forge 做一份紀錄：三個 day 行，其中一個 written_at 晚於隔天 09:00，中間缺一個交易日
    r = scorecard.record(log, anc, sessions, set())
    assert (r["days"], r["late"], r["missing"], r["problems"]) == (3, [late_day], [missing_day], [])
def test_record_of_a_damaged_log_only_reports_problems(tmp_path):
```

`tests/test_daily_run.py`：

```python
def test_run_writes_the_scorecard_for_the_current_list(desk, tmp_path):
    sc = json.loads((home / "scorecard.json").read_text())
    assert st["scorecard"] is True and sc["format"] == 1 and sc["date"] == D
    assert sc["account"]["dates"][-1] == D and len(sc["account"]["value"]) == len(sc["account"]["dates"])
def test_no_scorecard_for_an_empty_ledger(desk, tmp_path):
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_scorecard.py tests/test_daily_run.py -q`
Expected: 匯入失敗（`scorecard` 不存在）。

- [ ] **Step 3: 實作並更新文件**

`account` 每天呼叫一次 `ledger.book(events, asof=日)`；帳本的事件數與天數都不大，不需要另外做快取。

- [ ] **Step 4: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_scorecard.py tests/test_daily_run.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add src/twsig/daily/scorecard.py src/twsig/daily/run.py docs/操作清單格式.md tests/test_scorecard.py tests/test_daily_run.py
git commit -m "Scorecard: account value against the same money in 0050; the record's completeness"
```

---

### Task 7: 成績單（二）：每一筆、每個來源、點子

設計第五節第 5 點的其餘部分。

**Files:**
- Modify: `src/twsig/daily/scorecard.py`、`src/twsig/daily/run.py`
- Modify: `docs/操作清單格式.md`（成績單檔那一節）
- Test: `tests/test_scorecard.py`、`tests/test_desk_end_to_end.py`

**Interfaces:**
- Consumes: 正式日的清單檔（`days/<S>/plan.json`，S 是 `home` 認定為正式的日子，由舊到新）、帳本的原始事件、面板的還原收盤與開盤、現在那一份每日狀態的點子。
- Produces:
  - `scorecard.items(plans: list, events: list, panels: dict, date: str) -> list`（`plans` 是由舊到新的正式清單檔）
  - `scorecard.sources(items: list) -> list`
  - `scorecard.ideas(events: list, state: dict) -> list`
  - `scorecard.json` 的 `items`、`sources`、`ideas` 由這三個函式填。

`items` 的每一筆（先列賣出、再列買進，各自依日期、再依代號）：

**賣出**（一次跌破一筆，鍵是（代號, `signal_date`））：

| 欄位 | 內容 |
|---|---|
| `type` | `"sell"` |
| `code`, `name`, `market` | 取自第一次列出它的清單檔 |
| `signal_date` | 第一次跌破的日子 |
| `listed_on` | 第一次列出它的正式清單日 |
| `plan_close`, `shares` | 那一份清單的收盤與股數 |
| `skips` | 帳本裡這個代號、`plan_date` 不早於 `listed_on` 的 `skip` 筆數（到下一筆同代號的賣出紀錄為止） |
| `fills` | 帳本裡這個代號、`date` 晚於 `listed_on` 的 `sell`（到下一筆同代號的賣出紀錄的 `listed_on` 為止）：`[{date, shares, price}]` |
| `status` | `"done"`（`fills` 的股數和不小於 `shares`）、`"self"`（現在帳上標成自己管）、`"open"`（其餘） |
| `sessions_late` | 第一筆 `fill` 的日期是 `listed_on` 之後第幾個交易日，減 1（隔天就賣是 0）；沒有 `fill` 是 `null` |
| `since` | `{"stock", "core", "higher"}`：這個代號與 0050 從 `listed_on` 收盤到 `date` 收盤的還原報酬；`higher` = `stock > 0`（賣出之後股價有沒有更高）。算不出來時三個都是 `null` |

**買進**（鍵是（代號, 清單日））：正式清單檔的每一個候選、帳本裡每一筆 `pick`（含從點子勾選的）各一筆，同一個鍵合成一筆：

| 欄位 | 內容 |
|---|---|
| `type` | `"buy"` |
| `kind` | `"entry"`、`"rebuy"`、`"idea"` |
| `source` | 點子的來源文字（`kind` 是 `idea` 時，取帳本裡那個點子，含已結束的）；其他是 `null` |
| `code`, `name`, `plan_date`, `amount`, `plan_close` | 取自清單檔的候選或 `slots.amount`；清單檔裡沒有的（點子）`name` 取每日狀態、`plan_close` 取 `closes` |
| `by` | 最後一筆有效 `pick` 的 `by`；沒有勾選是 `null` |
| `fill` | 對應的 `buy`（`source.plan_date` 等於清單日、代號相同）：`{date, shares, price, open, vs_open}`，`open` 是成交那天的開盤價（沒有是 `null`），`vs_open` = `price ÷ open − 1` |
| `status` | `"bought"`、`"unpicked"`（最後一個勾選事件是 `unpick`）、`"not_picked"`（候選從沒勾選，而且清單日之後已經過了 5 個交易日或有更新的正式清單）、`"expired"`（勾選了，5 個交易日內沒有 `buy`）、`"open"`（還在等） |
| `since` | `{"stock", "core", "beat"}`：`bought` 從成交日收盤、其他從清單日收盤，到 `date` 收盤的還原報酬；`beat` = `stock > core` |

`sources`：把 `items` 裡的買進依來源分組，來源的名字是 `"entry"`、`"rebuy"`、`"idea:" + source`（`source` 是空字串或 `null` 時是 `"idea:"`）。每組 `{source, bought, bought_beat, not_bought, not_bought_beat}`：`bought` 是 `status == "bought"` 的筆數，`not_bought` 是其餘（不含 `open`）；`*_beat` 是其中 `since.beat` 為真的筆數（`since` 算不出來的不計入 `*_beat`）。依名字排序。

`ideas`：帳本裡每一個點子（含已結束的）`{id, code, name, date, source, ended, bought, since}`：`bought` 是帳本裡有沒有 `source.idea` 等於這個 `id` 的 `buy`；`since` 取每日狀態裡這個點子的 `since`（`{stock_return, core_return}`），每日狀態沒有它（已結束）時 `null`。

上櫃：這三個函式只碰使用者自己的代號；對上櫃代號用上櫃面板（有的話），沒有面板時 `since`、`open` 是 `null`。

- [ ] **Step 1: 寫失敗的測試**

`tests/test_scorecard.py`（清單檔手寫、面板合成，報酬自己算得出來）：

```python
def test_a_sale_done_the_next_session_is_done_and_on_time():
    it = sell_item(items, "1101")
    assert (it["status"], it["sessions_late"], it["skips"]) == ("done", 0, 0)
    assert it["fills"] == [{"date": D[11], "shares": 100, "price": 49.0}]
    assert it["since"] == {"stock": pytest.approx(r_stock), "core": pytest.approx(r_core), "higher": r_stock > 0}

def test_a_sale_skipped_twice_then_done_three_sessions_late():      # skips 2、sessions_late 2
def test_a_sale_of_a_self_managed_code():                           # status "self"
def test_a_partial_fill_is_still_open():
def test_the_same_code_breaching_twice_gives_two_records():         # 賣出、買回、再跌破：兩筆，fills 各歸各的

def test_a_bought_candidate_measures_from_its_fill_and_against_the_open():
    it = buy_item(items, "1102", D[10])
    assert it["status"] == "bought" and it["by"] == "auto"
    assert it["fill"]["vs_open"] == pytest.approx(51.0 / 50.0 - 1)
    assert it["since"]["beat"] == (it["since"]["stock"] > it["since"]["core"])

def test_candidate_statuses():
    # 沒勾 -> not_picked；自動勾選後 unpick -> unpicked；勾了 5 個交易日沒買 -> expired；昨天才勾 -> open
def test_an_idea_purchase_carries_its_source_even_after_the_idea_ended():

def test_sources_count_bought_and_not_bought_and_who_beat_the_core():
    assert scorecard.sources(items) == [
        {"source": "entry", "bought": 1, "bought_beat": 1, "not_bought": 2, "not_bought_beat": 0},
        {"source": "idea:朋友", "bought": 1, "bought_beat": 0, "not_bought": 0, "not_bought_beat": 0},
        {"source": "rebuy", "bought": 0, "bought_beat": 0, "not_bought": 1, "not_bought_beat": 1}]

def test_ideas_list_bought_and_ended_and_take_since_from_the_state():
def test_items_of_a_code_without_prices_have_null_since():
```

`tests/test_desk_end_to_end.py`：一週跑完後 `scorecard.json` 的 `items` 裡，那一筆晚一天補記的成交 `sessions_late` 是 1，被略過一次的賣出 `skips` 是 1，標成自己管的是 `"self"`。

- [ ] **Step 2: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_scorecard.py tests/test_desk_end_to_end.py -q`
Expected: 新測試 FAIL。

- [ ] **Step 3: 實作並更新文件**

- [ ] **Step 4: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_scorecard.py tests/test_desk_end_to_end.py tests/test_daily_run.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add src/twsig/daily/scorecard.py src/twsig/daily/run.py docs/操作清單格式.md tests/test_scorecard.py tests/test_desk_end_to_end.py
git commit -m "Scorecard: every listed sale and candidate, what was done, and how each source fared"
```

---

### Task 8: 規則頁的資料

設計第五節第 6 點：規則頁的數字一律從檔案讀，不寫死在程式或畫面裡。

**Files:**
- Create: `src/twsig/rulespage.py`
- Modify: `src/twsig/__main__.py`（指令 `rules-page`）、`docs/指令說明.md`
- Test: `tests/test_rulespage.py`

**Interfaces:**
- Consumes: `rules/rules.json`、`reports/回測結果.json`、`reports/探索/個股比例.json`（三個都只讀）。
- Produces: `rulespage.build(rules_path, result_path, explore_path) -> dict`；指令 `python -m twsig rules-page` 印它（用 `config.RULES_DIR / "rules.json"`、`config.REPORTS / "回測結果.json"`、`config.REPORTS / "探索" / "個股比例.json"`）。只用標準函式庫。

回傳：

```
{"rules_version": rules["version"], "decided_on": rules["decided_on"],
 "core": {"code": rules["core"]["etf"], "cagr", "mdd"},                 # 結果檔 benchmarks["0050"]["full"]
 "main": {"share", "trend", "cagr", "mdd", "dd_ratio", "gap_cagr", "return_ok", "drawdown_ok", "passed"},   # 結果檔 q4["main"]
 "combos": [{"share", "trend", "kind": "registered", "cagr", "mdd", "dd_ratio", "beats"}],   # 結果檔 q4["combos"]，依 (share, trend 假先)
 "explored": [{"share", "trend", "kind": "explored", "cagr", "cagr_low", "cagr_high", "mdd", "mdd_low", "mdd_high"}],   # 探索檔 scenarios，全期；依 (share, trend)
 "explore_note": 探索檔的 note 或 None,
 "trend": rules["trend"]["backtest"] 的 on／off 全期 {cagr, mdd, switches},
 "levels": {"exit", "rebuy", "revenue", "crowd", "shock", "rebound", "limit_up", "trend", "notices"},
 "facts": {"shaken_out_share", "exit_evidence", "rebuy_evidence", "revenue_evidence", "crowd_evidence",
           "shock_history", "false_start_share", "limit_up_evidence"}}       # 規則檔對應的區塊原樣帶出
```

- `share`、`trend` 從情境字串解析：`"w=0.2,exit=MA60,rebuy=1,trend=1"` → `0.2`、`True`；探索檔的鍵是 `"w=0.6,trend=0"` 這種。
- 探索檔每個情境 `full` 裡 `cagr`、`mdd` 各是一個帶中位數與上下一成的物件；實作時讀檔確認鍵名（預期 `median`、`p10`、`p90`），`cagr`／`mdd` 取中位數，`*_low`／`*_high` 取 `p10`／`p90`。只取 `share` 大於 0.4 的情境（0／0.2／0.4 用登記的結果）。
- 探索檔不存在：`explored` 是 `[]`、`explore_note` 是 `None`。規則檔或結果檔不存在、或缺需要的鍵：`ValueError`，訊息說出哪個檔、哪個鍵。
- 這個函式不寫任何檔。

- [ ] **Step 1: 寫失敗的測試**

```python
def test_build_from_small_hand_written_files(tmp_path):
    # 手寫三個小檔：rules（version、decided_on、core.etf、trend.backtest、各 level、各 evidence）、
    # result（benchmarks.0050.full、q4.main、q4.combos 六筆）、explore（scenarios 四筆 w=0.4/0.6 × trend 0/1）
    r = rulespage.build(rp, sp, ep)
    assert [(c["share"], c["trend"]) for c in r["combos"]] == [(0.0, False), (0.0, True), (0.2, False), (0.2, True), (0.4, False), (0.4, True)]
    assert all(c["kind"] == "registered" for c in r["combos"])
    assert [(e["share"], e["trend"]) for e in r["explored"]] == [(0.6, False), (0.6, True)]
    assert r["main"]["passed"] is False and r["main"]["share"] == 0.2 and r["main"]["trend"] is True
    assert r["levels"]["rebuy"] == "參考" and r["facts"]["shaken_out_share"] == [0.5, 0.55]

def test_missing_explore_file_gives_an_empty_list(tmp_path):
def test_missing_key_names_the_file_and_the_key(tmp_path):
    with pytest.raises(ValueError, match="回測結果.json.*q4"): ...
def test_command_prints_json_and_imports_no_pandas(tmp_path, monkeypatch):

@seed                                                    # 真實的三個檔（只讀）
def test_real_files_give_six_registered_and_six_explored():
    r = rulespage.build(config.RULES_DIR / "rules.json", config.REPORTS / "回測結果.json", config.REPORTS / "探索" / "個股比例.json")
    assert len(r["combos"]) == 6 and len(r["explored"]) == 6
    assert r["main"]["passed"] is False and r["core"]["mdd"] == pytest.approx(-0.5575, abs=1e-4)
    assert r["rules_version"] == "2026-11-28-eaf4e83f"
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_rulespage.py -q`
Expected: 匯入失敗。

- [ ] **Step 3: 實作並更新文件**

- [ ] **Step 4: 跑測試確認通過，再跑全部；確認凍結的檔沒被動到**

Run: `.venv/bin/pytest tests/test_rulespage.py -q && .venv/bin/pytest -q && git status --short registrations rules reports`
Expected: 全部 PASS；`git status` 沒有輸出。

- [ ] **Step 5: Commit**

```bash
git add src/twsig/rulespage.py src/twsig/__main__.py docs/指令說明.md tests/test_rulespage.py
git commit -m "Rules page data: every figure read from the rule file and the result files"
```

---

### Task 9: `desk` 模組：共用的動作與第一次設定

現在「現在那一份清單」「待辦清單」「記一筆」「抽籤」的邏輯在 `__main__.py` 裡，伺服器用不到。這個 Task 把它們搬成函式，指令與伺服器共用，並加上第一次設定。

**Files:**
- Modify: `src/twsig/daily/desk.py`、`src/twsig/__main__.py`
- Modify: `docs/操作清單格式.md`（第二節「日期的約定」）、`docs/指令說明.md`
- Test: `tests/test_desk.py`、`tests/test_main_desk.py`（既有測試不得改預期，除非是錯誤訊息的出處）

**Interfaces:**
- Consumes: `ledger`、`view`、`home.current`、`calendar.next_open`／`closed_days`、`taipei`、`plan` 檔。
- Produces（都在 `daily/desk.py`，只用標準函式庫；`home` 是 `Path`，`now` 是帶時區的 `datetime`）：
  - `desk.Refused(ValueError)`，屬性 `problems: list[str]`。
  - `desk.current_plan(home) -> "tuple[dict, str] | None"`：（清單檔, `kind`）。
  - `desk.view(home, now) -> "dict | None"`：`twsig view` 現在印的內容（含 `kind`）。
  - `desk.book(home, asof=None) -> dict`
  - `desk.add_event(home, event: dict, now) -> dict`：`twsig ledger add` 現在做的全部檢查（未來日期、`pick`／`skip`／`unpick` 對現在清單的檢查、`ack` 必須對得上一筆待確認的除權息），成功回傳寫入的那一行；拒絕丟 `Refused`，帳本與資料夾都不變。
  - `desk.draw(home, kind: str, now, choose=None) -> list`：`choose(n, k) -> list[int]` 預設用 `numpy.random.default_rng().choice`（只有這個函式在呼叫時才匯入 numpy）。
  - `desk.day(home) -> "dict | None"`：現在那一份清單的 `{"date", "kind", "state", "plan", "ranking"}`（三個檔的內容）。
  - `desk.series(home, code: str) -> "dict | None"`：現在那一份清單的 `series.json` 裡那個代號。
  - `desk.list_day(db_path=None) -> "str | None"`：上市資料庫 `px` 的最大日期（預設 `config.TWSE_DB`；資料庫不存在回 `None`）。這就是第一次設定的接手日。
  - `desk.setup(home, payload: dict, now, list_day: str) -> list`：回傳寫入的行。
  - 指令 `python -m twsig setup --home DIR --json 檔案`（`-` 表示標準輸入）：`list_day` 用 `desk.list_day()`；印 `{"list_day", "events": 筆數}`。
- `__main__.py` 的 `view`、`ledger add`、`ledger book`、`ledger draw` 改成呼叫這些函式；它們印出的內容、結束碼、錯誤訊息都不變。

`setup` 的 `payload`：

```json
{"settings": {"trend_rule": false, "stock_share": 0.2},
 "cash": 20000,
 "holdings": [{"code": "2327", "shares": 160, "cost": 344.0, "buy_date": null}],
 "others": [{"key": "00646", "name": "元大S&P500", "shares": 100, "value": 10000}]}
```

規則：

- 帳本已經有任何事件（含被作廢的）就拒絕：`the ledger already has events; setup is only for an empty ledger`。
- `list_day` 是 `None` 就拒絕：`no listed price data; run the update first`。
- 依序產生事件，全部用 `date = list_day`：一筆 `settings`（`payload["settings"]` 可以是九個設定的任意幾個；省略或空的就不產生）、一筆 `cash`（`amount` 是 `payload["cash"]`，`note` 是 `"setup"`；0 就不產生）、每一筆持股一筆 `open`（`lot` 是 `"open-1"`、`"open-2"`…依 `payload` 的順序）、每一筆其他資產一筆 `other`。
- 先把全部事件各自 `ledger.check_event`、再整批用 `ledger.book` 檢查一次，有任何問題就拒絕（每個問題標出是 `holdings[1].cost` 這種位置），一筆都不寫；全部通過才逐筆 `ledger.append`。
- `payload` 不認得的鍵算錯誤。`holdings`、`others` 可以是空的或省略；`cash` 必填（可以是 0）。

- [ ] **Step 1: 寫失敗的測試**

`tests/test_desk.py`：

```python
PAYLOAD = {...範例帳戶的六檔持股、cash 30000、other 00646...}

def test_setup_writes_everything_on_the_list_day(tmp_path):
    lines = desk.setup(home, PAYLOAD, NOW, "2026-11-27")
    assert [x["type"] for x in lines] == ["settings", "cash"] + ["open"] * 6 + ["other"]
    assert {x["date"] for x in lines} == {"2026-11-27"}
    bk = desk.book(home, "2026-11-27")
    assert bk["cash"] == 20000 and [l["lot"] for l in bk["lots"]] == sorted(f"open-{i}" for i in range(1, 7))

# Review Focus 3
def test_setup_twice_is_refused_and_changes_nothing(tmp_path):
    before = (home / "ledger.jsonl").read_bytes()
    with pytest.raises(desk.Refused) as e: desk.setup(home, PAYLOAD, NOW, "2026-11-27")
    assert e.value.problems == ["the ledger already has events; setup is only for an empty ledger"]
    assert (home / "ledger.jsonl").read_bytes() == before

def test_setup_with_one_bad_row_writes_nothing_and_names_the_row(tmp_path):
    # holdings[1].cost = -5
    assert any(p.startswith("holdings[1].cost") for p in e.value.problems) and not (home / "ledger.jsonl").exists()
def test_setup_without_price_data_is_refused(tmp_path):
def test_setup_unknown_key_is_refused(tmp_path):
def test_list_day_is_the_newest_listed_price_day(tmp_path):       # 合成資料庫；資料庫不存在回 None
def test_day_and_series_read_the_current_list(desk_world, tmp_path):
def test_add_event_refusals_leave_the_ledger_unchanged(desk_world, tmp_path):   # 未來日期、不在候選裡的 pick、對不上的 ack
def test_draw_uses_the_given_chooser(desk_world, tmp_path):       # choose=lambda n, k: [0]：抽到依代號排序的第一檔
```

`tests/test_main_desk.py`：既有測試全部照樣通過；另加 `test_setup_command_reads_stdin_and_prints_the_list_day`。

- [ ] **Step 2: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_desk.py tests/test_main_desk.py -q`
Expected: 新測試 FAIL。

- [ ] **Step 3: 實作（先搬、再加 `setup`）；更新兩份文件**

- [ ] **Step 4: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_desk.py tests/test_main_desk.py tests/test_desk_end_to_end.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add src/twsig/daily/desk.py src/twsig/__main__.py docs/操作清單格式.md docs/指令說明.md tests/test_desk.py tests/test_main_desk.py
git commit -m "Desk module: the actions shared by the commands and the server; first-time setup"
```

---

### Task 10: 本機伺服器

**Files:**
- Create: `src/twsig/serve.py`
- Modify: `src/twsig/__main__.py`（指令 `serve`）、`docs/指令說明.md`
- Test: `tests/test_serve.py`

**Interfaces:**
- Consumes: `desk`（Task 5、9）、`rulespage`（Task 8）、`restart`（Task 3）、`anchor.check`／`last`、`ledger.read`、`<home>/status.json`、`<home>/scorecard.json`。
- Produces:
  - `serve.make_server(home: Path, anchor: Path, token: str, web_dir: "Path | None" = None, port: int = 0, spawn=None, now=None) -> http.server.ThreadingHTTPServer`：綁 `127.0.0.1`；`spawn(update: bool) -> 物件`（要有 `poll()`，回 `None` 表示還在跑）預設用 `subprocess.Popen` 開 `[sys.executable, "-m", "twsig", "daily", "--home", …, "--anchor", …]`（`update` 為假時加 `--no-update`）；`now()` 預設回現在的時間（測試用固定的）。
  - `serve.ROUTES`：伺服器實際註冊的 `(方法, 路徑)` 清單（例如 `("GET", "/api/view")`），分派請求時就是查這張表；Task 11 用它核對文件。
  - 指令 `python -m twsig serve --home DIR --anchor PATH [--port N] [--web DIR]`：自己產生金鑰（`secrets.token_urlsafe(32)`），啟動後印一行 JSON `{"url": "http://127.0.0.1:<port>/?key=<token>", "port": N}` 並 flush，然後一直服務到被中斷。不匯入 pandas／numpy。

安全（每一條都有測試）：

- 只綁 `127.0.0.1`。
- `GET /?key=<token>`：金鑰正確時回 `302` 到 `/`，並設 cookie `twsig=<token>; HttpOnly; SameSite=Strict; Path=/`；金鑰錯回 `403`。
- 其他每一個請求（含靜態檔）都要帶正確的 cookie，否則 `403`，內容是 `{"problems": ["not authorised"]}`。
- `Host` 必須是 `127.0.0.1:<port>` 或 `localhost:<port>`，否則 `403`。
- `POST` 另外要求：`Content-Type` 是 `application/json`；有 `Origin` 標頭時必須等於 `http://127.0.0.1:<port>` 或 `http://localhost:<port>`；本文是 JSON 物件、不超過 1 MB。不符合回 `400` 或 `403`，什麼都不做。
- 不回 `Access-Control-*` 標頭。靜態檔只從 `web_dir` 裡給，路徑不得跑出它（`..`、絕對路徑、符號連結到外面都是 `404`）；沒有 `web_dir` 時 `/` 回 `404`。

端點（都回 `application/json; charset=utf-8`；成功 `200`；被拒絕 `400`，內容 `{"problems": [...]}`；沒有資料可回的 `GET` 回 `200` 與 `null`）：

| 方法與路徑 | 做什麼 |
|---|---|
| `GET /api/status` | `status.json` 的內容（沒有是 `null`） |
| `GET /api/view` | `desk.view(home, now())` |
| `GET /api/day` | `desk.day(home)` |
| `GET /api/series?code=X` | `desk.series(home, X)` |
| `GET /api/book` | `desk.book(home)`；`?asof=日期` 時是那一天的帳 |
| `GET /api/events` | `ledger.read` 的全部行 |
| `GET /api/actions` | `desk.pending_actions(home, desk.book(home))` |
| `GET /api/scorecard` | `scorecard.json` 的內容 |
| `GET /api/rules` | `rulespage.build(...)`（用 `config` 的三個路徑） |
| `GET /api/anchor` | `{"problems": anchor.check(...), "last": anchor.last(...)}`；指紋檔本身壞掉時 `last` 是 `null`、問題在 `problems` |
| `GET /api/setup` | `{"needed": 帳本沒有任何事件, "list_day": desk.list_day()}` |
| `GET /api/run` | `{"running": 布林, "status": status.json 的內容}` |
| `POST /api/event` | 本文是事件；`desk.add_event`；回寫入的那一行 |
| `POST /api/draw` | 本文 `{"kind": "entry" 或 "rebuy"}`；`desk.draw`；回寫入的行 |
| `POST /api/setup` | 本文是 Task 9 的 `payload`；`desk.setup(home, payload, now(), desk.list_day())`；回 `{"list_day", "events"}` |
| `POST /api/run` | 本文 `{"update": 布林}`；已經在跑時回 `409` 與 `{"problems": ["a run is already in progress"]}`；否則 `spawn(update)`，回 `202` 與 `{"started": true}` |
| `POST /api/log/restart` | 本文必須是 `{"confirm": true}`；`restart.restart(...)`（`rules_version`、`decided_on` 從規則檔讀）；回它的結果 |

- 「正在跑」的判斷：這個伺服器開的子行程還沒結束，或 `<home>/.lock` 目前被別的行程鎖住（用不等待的 `flock` 試一下再放開）。判斷與 `spawn` 之間用一把執行緒鎖，連按兩次只會開一個。
- `LedgerError`、`desk.Refused`、`restart.Refused`、`ValueError`（讀規則頁的檔）轉成 `400` 與它們的問題；其他例外回 `500` 與 `{"problems": ["internal error: <例外類別>"]}`，並把完整的錯誤寫到 stderr。
- 不記錄請求內容到任何檔案。

- [ ] **Step 1: 寫失敗的測試**

`tests/test_serve.py`（每個測試在背景執行緒起一個 `make_server(..., port=0)`，用 `urllib.request` 打；有一個小工具 `client(server)` 先 `GET /?key=…` 拿 cookie）：

```python
def test_key_sets_the_cookie_and_redirects(srv):
def test_wrong_key_is_403(srv):

# Review Focus 1
def test_requests_without_the_cookie_are_403_and_change_nothing(srv, home):
    before = snapshot(home)
    for method, path, body in [("GET", "/api/view", None), ("POST", "/api/event", EVENT), ("POST", "/api/run", {"update": False})]:
        assert status(raw(method, path, body)) == 403
    assert snapshot(home) == before and srv.spawned == []
def test_a_post_from_another_origin_is_403(cli, home):        # 帶 cookie，但 Origin: http://evil.example
def test_a_wrong_host_header_is_403(cli):
def test_a_post_that_is_not_json_is_400(cli):
def test_no_cors_headers(cli):
def test_static_files_stay_inside_the_web_folder(cli_with_web):   # /../ledger.jsonl、/%2e%2e/…、指到外面的符號連結：404

def test_get_endpoints_return_what_the_desk_functions_return(cli, home):
    assert cli.get("/api/view") == desk.view(home, NOW) and cli.get("/api/book") == desk.book(home)
    assert cli.get("/api/day")["date"] == D and cli.get("/api/series?code=1101")["code"] == "1101"
    assert cli.get("/api/setup") == {"needed": False, "list_day": D}
def test_empty_home_returns_nulls_and_setup_needed(cli_empty):
def test_post_event_appends_and_returns_the_line(cli, home):
def test_post_event_refusal_is_400_with_problems_and_changes_nothing(cli, home):
def test_post_setup_then_get_book(cli_empty, home_empty):
def test_post_draw(cli, home):

# Review Focus 2
def test_two_run_requests_start_one_process(cli, srv):
    r1, r2 = cli.post("/api/run", {"update": False}), cli.post("/api/run", {"update": False})
    assert (r1.status, r2.status) == (202, 409) and len(srv.spawned) == 1
    assert cli.get("/api/run")["running"] is True
    srv.spawned[0].finish(); assert cli.get("/api/run")["running"] is False
def test_run_is_refused_while_another_process_holds_the_lock(cli, srv, home):
def test_restart_needs_confirm_and_reports_refusal(cli, home):   # 沒有 confirm：400；紀錄沒問題：400 與那一句
def test_an_internal_error_is_500_without_details(cli, monkeypatch):
def test_serve_module_imports_no_pandas():
def test_serve_command_prints_one_json_line_and_serves(tmp_path):
    # 子行程啟動 `python -m twsig serve --home … --anchor … --port 0`，讀第一行 JSON，打 /?key=… 再打 /api/setup，然後結束它
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_serve.py -q`
Expected: 匯入失敗（`serve` 不存在）。

- [ ] **Step 3: 實作 `serve.py` 與指令；更新 `docs/指令說明.md`**

- [ ] **Step 4: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_serve.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS，沒有殘留的執行緒或子行程警告。

- [ ] **Step 5: Commit**

```bash
git add src/twsig/serve.py src/twsig/__main__.py docs/指令說明.md tests/test_serve.py
git commit -m "Local server: the desk over HTTP on 127.0.0.1, with a session key"
```

---

### Task 11: 介面文件與真實資料驗收

**Files:**
- Create: `docs/本機介面.md`
- Modify: `docs/操作清單格式.md`、`docs/指令說明.md`（只補漏掉的）、`docs/2026-11-28-Mac桌面軟體-design.md`（只在最後加一節「第二份實作計畫執行時的裁定」）
- Test: `tests/test_desk_seed.py`（加在既有檔案裡）、`tests/test_docs_api.py`

**Interfaces:**
- Consumes: 全部；`data/tw.db`、`data/tpex.db`（只讀）。
- Produces: `docs/本機介面.md`——下一份計畫（畫面）只照它寫。

`docs/本機介面.md`（白話繁體中文，比照 `docs/操作清單格式.md` 的寫法）要有：怎麼啟動與那一行 JSON；金鑰、cookie、`Host`、`POST` 的規定；每一個端點（方法、路徑、本文、回傳、被拒絕時的樣子）；回傳內容各自指到 `docs/操作清單格式.md` 或 `docs/每日狀態格式.md` 的哪一節；成績單檔與規則頁資料的每一個欄位；一天的流程對應到哪些端點（第一次設定 → 執行 → 看清單 → 記成交 → 勾選／抽籤 → 略過／自己管 → 確認除權息 → 紀錄出問題時的接續）；畫面必須自己處理的事（把 `issues` 的 `data_behind`、`changed_since_plan` 明顯顯示；除權息從 `/api/actions` 拿；改了不是成交的東西之後呼叫 `POST /api/run` `{"update": false}`）。

這個 Task 不改產品程式。發現問題時回到負責的 Task 修（先補一個會失敗的測試）。

- [ ] **Step 1: 寫 `tests/test_docs_api.py`**

```python
def test_the_api_document_lists_every_route_the_server_has():
    text = Path("docs/本機介面.md").read_text(encoding="utf-8")
    for method, path in serve.ROUTES:                      # serve.py 匯出它實際註冊的 (方法, 路徑) 清單
        assert f"`{method} {path}`" in text
def test_the_format_document_lists_every_key_of_the_scorecard_and_the_status():
    # 用合成世界跑一次 run，取 scorecard.json 與 status.json 的每一個頂層鍵與 items／sources／ideas 每一列的鍵，文件裡都要有
```

（`serve.ROUTES` 是 Task 10 的一部分；Task 10 沒有匯出時，這個 Task 回報 NEEDS_CONTEXT，由控制者決定在哪裡補。）

- [ ] **Step 2: 寫真實資料的驗收測試**（加在 `tests/test_desk_seed.py`，標 `@pytest.mark.seed`）

```python
def test_first_day_through_the_local_server(tmp_path):
    """Design section 四 once more, this time through setup, one run and the server."""
    home, anc = tmp_path / "home", tmp_path / "anchor" / "anchor.jsonl"
    desk.setup(home, PAYLOAD, NOW, "2026-11-27")           # 範例帳戶：六檔持股、現金 30000、其他資產 00646 value 10000
    st = run.run(home, anc, NOW, do_update=False)          # NOW 取資料完整日之後某天的 08:00 台北時間
    assert st["ledger"] == "ok" and st["current"] is not None and st["scorecard"] is True
    srv = serve.make_server(home, anc, "k", spawn=never)
    v = get(srv, "/api/view")
    sells = sorted(i["code"] for i in v["items"] if i["id"].startswith("sell:"))
    assert sells == ["1432", "2313", "2327", "2330", "2348", "2449"]
    core = [i for i in v["items"] if i["id"] == "core"][0]
    assert core["action"] == "buy" and core["shares"] == 1328
    sc = get(srv, "/api/scorecard")
    assert sc["account"]["value"][0] == pytest.approx(133339.1, abs=1) and sc["account"]["benchmark"][0] == sc["account"]["value"][0]
    r = get(srv, "/api/rules")
    assert len(r["combos"]) == 6 and r["main"]["passed"] is False
    assert get(srv, "/api/setup") == {"needed": False, "list_day": desk.list_day()}
```

（這個測試釘在 2026-11-27：如果資料庫已經更新到更後面的日子，`run` 會多算幾天，`current` 不再是 11-27；這時把斷言改成用 `asof` 2026-11-27 的那一天的檔，並在報告裡寫明原因。六檔的清單、1487 股、153,368 元這三個數字來自設計第四節與第一份計畫的驗收。）

- [ ] **Step 3: 跑真實資料的測試與一次實際的伺服器**

```bash
.venv/bin/pytest tests/test_desk_seed.py tests/test_docs_api.py -q
H=$(mktemp -d); A=$(mktemp -d)/anchor.jsonl
.venv/bin/python -m twsig setup --home "$H" --json - < 一個含六檔持股的暫存 JSON 檔
.venv/bin/python -m twsig daily --home "$H" --anchor "$A" --no-update
.venv/bin/python -m twsig serve --home "$H" --anchor "$A" --port 0 &     # 讀它印的那一行，取 url
# 用 curl 帶 cookie 打 /api/view、/api/day、/api/scorecard、/api/rules，各量一次時間；然後結束伺服器、刪掉兩個暫存資料夾
```

Expected: 測試全部 PASS；`/api/view` 與 `/api/rules` 各在 0.2 秒內回來；伺服器行程結束後沒有殘留的子行程；`data/*.db` 的位元組沒有變（前後各算一次 SHA-1）。把輸出與時間寫進報告。

- [ ] **Step 4: 確認研究沒有被動到**

Run: `.venv/bin/python -m twsig research; git status --short registrations rules reports`
Expected: `research` 回報全部一致、結束碼 0；`git status` 對這三個資料夾沒有任何輸出。（這份計畫沒有改回測報告追蹤的任何檔案；如果 `reports/回測報告.md` 變了，停下來回報是哪一個 commit 動到的。）

- [ ] **Step 5: 全部測試與最後檢查**

Run: `.venv/bin/pytest -q && git diff --stat main HEAD -- registrations rules reports/回測結果.json reports/上櫃檢驗結果.json src/twsig/backtest/spec.py src/twsig/backtest/engine.py src/twsig/backtest/market.py src/twsig/signals src/twsig/studies src/twsig/panel.py tests/test_plan_parity.py`
Expected: 測試全部 PASS；`git diff --stat` 沒有輸出。

- [ ] **Step 6: 在設計文件最後加「第二份實作計畫執行時的裁定」（執行紀錄 `progress.md` 裡每一條 `Ruling`，白話、各附代價；沒有就寫「沒有」），Commit**

```bash
git add docs/本機介面.md docs/操作清單格式.md docs/指令說明.md docs/2026-11-28-Mac桌面軟體-design.md tests/test_desk_seed.py tests/test_docs_api.py
git commit -m "Local API document; acceptance on real data through setup, one run and the server"
```

---

## 這份計畫做完之後

- 下一份計畫（畫面）照 `docs/本機介面.md` 與設計第五節寫：六個頁面的靜態檔放在 `app/web/`，由 `twsig serve --web app/web` 提供；Geist 字體與 Reicon 圖示放進專案（需要下載開源檔案，屆時先徵得使用者同意）；用瀏覽器實際開啟、執行 `clean-frontend` 的檢查腳本驗收。
- 再下一份計畫（Mac 外殼）：啟動伺服器、視窗、每天 21:30 與 07:00 的排程、Mac 通知、把存檔指紋另存一份到偏好設定（`GET /api/anchor` 與 `anchor check --count --hash`）。
- 第一份計畫擱下的小項（`.superpowers/sdd/2026-11-28-twsig-desk-engine/progress.md` 裡標 `minor (deferred)`、整體審查判定 "may stay" 的）這份計畫不處理；等三份都做完再決定要不要另開一輪。
