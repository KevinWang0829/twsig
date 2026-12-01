# 專案二之一：研究引擎的擴充（帳本、操作清單、紀錄防護）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在既有的 Python 套件 `twsig` 裡加上帳本、每天的操作清單、和回測一致的驗證、換市場接合、紀錄的兩道防護與每日執行指令，讓「不需要任何畫面，用指令就能產生每天的清單」。

**Architecture:** 規則的決定只有一份：`daily/plan.py` 的 `decide`（空位、每檔金額、候選分組）與 `settle`（同一個開盤的成交順序），真實帳戶與重播測試都呼叫它。真實帳戶的事實來自每日狀態、帳本與上市面板；重播測試的事實來自回測的 `Market` 陣列，兩條路的事實另有測試證明相同。帳本是只往後加的 JSON Lines；每天正式的輸入檔、狀態檔、清單檔存成檔案，雜湊寫進通知紀錄的 `day` 行。畫面要用的東西（`view`）只用存下來的清單與帳本計算，不讀市場資料。

**Tech Stack:** Python 3.9、pandas 2.0.0、numpy 1.24.2、pytest；SQLite、JSON、雜湊、檔案鎖只用標準函式庫。不加新套件。

**Spec:** `docs/2026-11-28-Mac桌面軟體-design.md`（第六、七、八、九、十、十五節）。回測規則的權威是 `registrations/完整回測登記.md` 與 `src/twsig/backtest/engine.py`。既有格式在 `docs/每日狀態格式.md`、指令在 `docs/指令說明.md`。

**這份計畫不包含**（屬於第二份計畫）：Mac 外殼、畫面、背景排程、Mac 通知、第一次使用的流程、成績單的計算（需要時在第二份計畫加引擎指令）、帳本與通知紀錄的自動備份、把存檔指紋另存到 App 偏好設定（引擎這邊提供 `--count`／`--hash` 讓外殼核對）。

**執行前提：** 在主資料夾（`data/` 與 `.venv` 所在的 `~/Desktop/股票提醒`）從 `design/mac-app` 開新分支 `feat/twsig-desk`，全部工作在那裡做。不合併、不推送，除非使用者要求。`data/tw.db`、`data/tpex.db` 已存在。

## Global Constraints

- 專案一兩份計畫的 Global Constraints 全部沿用（`.superpowers/sdd/2026-11-27-twsig-backtest-and-daily-state/implementer-rules.md` 的 Global constraints 一節）：免費資料與請求間隔（證交所、櫃買 ≥ 1.7 秒，FinMind ≥ 12.5 秒）、可續傳、不偷看未來、成本、股票範圍、`data/*.db` 只能由 `python -m twsig update` 改、每個 Task 結束 `pytest -q` 全綠才 commit、識別字與註解用英文、給使用者看的文件用白話繁體中文。
- **凍結的檔案。** 不得手動刪改 `registrations/` 下任何檔案、`reports/回測結果.json`、`reports/上櫃檢驗結果.json`、`rules/*`。`python -m twsig otc-verify` 不得重算。每個 Task 結束時 `git status --short registrations reports/回測結果.json reports/上櫃檢驗結果.json rules` 必須沒有輸出。
- **上櫃資料只作營運用途。** `data/tpex.db` 只能用在：使用者持股、已賣出、點子的每日狀態；公告；資料檢查；換市場接合；其他資產的收盤價。候選名單與營收排名只用上市面板，函式收到上櫃面板要拒絕。任何測試或除錯輸出都不得印出上櫃股價、漲跌或報酬的統計；對真實資料的檢查只列代號、日期、筆數。
- **一套邏輯。** 空位、每檔金額、候選、成交順序只在 `daily/plan.py`；賣出線、買回、營收、趨勢只用既有的 `signals` 與每日狀態。`view`、`ledger`、`anchor` 不算任何規則。
- **回測常數不變。** `backtest/spec.py`、`backtest/engine.py`、`backtest/market.py`、`signals/*`、`studies/*` 不得修改。做完後 `python -m twsig research` 仍須回報全部一致。
- **同樣的輸入，同樣的位元組。** 每日狀態、清單檔（`plan.build`）只由資料、規則檔、帳本決定，不讀時鐘、不依賴日曆。
- **帳只因使用者而變。** 帳本只往後加；更正是新的一筆。引擎自己只會寫一種事件：自動勾選（`pick`，`by: "auto"`）。
- **不自動修復。** 帳本、通知紀錄、存檔指紋有問題時，指令說清楚並停下，不截斷、不重寫。
- 數值：最多 5 檔（`spec.MAX_POS`）、買進等待 5 個交易日（`spec.BUY_WAIT`）、買回 120 個交易日（`spec.REBUY_WINDOW`）、手續費 0.1425%、個股證交稅 0.3%、ETF 證交稅 0.1%；最低手續費預設 20 元、最低下單金額預設 1,000 元；正式清單不早於隔天台北時間 07:00。
- 時間一律用台北時間（`update.taipei_today` 的做法），不依賴電腦的時區。

## Review Focus

這五種情況設計文件沒有逐一寫測試，但使用者一定會碰到。每一項的測試已經加在負責的 Task 裡。

1. **帳本檔寫到一半當機**（最後一行沒寫完）：`ledger.read` 明白拒絕並指出行號，不自己修，其他指令不會用半套帳算清單。（Task 1）
2. **記錄的賣出多於帳上的股數，或賣一檔沒有的股票**：`ledger.append` 拒絕並說明差多少，帳不變。（Task 1）
3. **帳上有資料庫查不到的代號**（打錯，或把 00646 當個股輸入）：清單照樣產生，那一筆用成本計價、列在 `issues`，不產生賣出。（Task 6）
4. **同一時間跑了兩次每日執行**（開機補跑撞上排程）：後到的那次印一行後結束，通知紀錄與帳本都沒有重複的行。（Task 11）
5. **半夜就被叫醒執行**（例如 01:00 喚醒）：在隔天 07:00 之前不把前一天定成正式，只產生暫定清單。（Task 11）

---

## 檔案結構

| 檔案 | 責任 |
|---|---|
| `src/twsig/fsutil.py`（新） | 安全寫檔：`fsync_dir`、`publish`（搬自 `__main__.py`）、`write_atomic`、`append_line` |
| `src/twsig/ledger.py`（新，只用標準函式庫） | 帳本：事件的檢查、讀寫、任何日期的帳、產生每日狀態的輸入 |
| `src/twsig/daily/plan.py`（新） | `decide`、`settle`（規則的決定）；`facts`、`build`（每天的清單檔） |
| `src/twsig/daily/replay.py`（新） | 用 `Market` 陣列重播一個「照清單做」的人，和回測比對 |
| `src/twsig/daily/candidates.py`（新） | 上市面板上的新候選、營收排名、指定代號的收盤 |
| `src/twsig/daily/join.py`（新） | 換市場股票的還原價接合 |
| `src/twsig/daily/view.py`（新，只用標準函式庫） | 畫面用的清單：存下來的清單 + 現在的帳 + 下一個開盤日 |
| `src/twsig/daily/series.py`（新） | 走勢圖資料 |
| `src/twsig/daily/run.py`（新） | 每日執行：更新、補算、正式與暫定、寫紀錄、存指紋、狀態檔 |
| `src/twsig/calendar.py`（新，只用標準函式庫） | 下一個交易日 |
| `src/twsig/sources/holidays.py`（新） | 證交所休市日的解析 |
| `src/twsig/extra.py`（新，只用標準函式庫） | 其他資產的收盤價（讀 `px_extra`） |
| `src/twsig/anchor.py`（新，只用標準函式庫） | 存檔指紋的記錄與核對 |
| `src/twsig/notifylog.py`（改） | `day` 行、已結束的日子、行的雜湊查詢 |
| `src/twsig/daily/state.py`、`daily/stocks.py`（改） | 可注入的面板載入、換市場接合、`joined_from` |
| `src/twsig/sources/twse.py`、`tpex.py`、`db.py`、`update.py`（改） | `px_extra`、`holiday` 兩張表與下載 |
| `src/twsig/__main__.py`（改） | 新指令 `daily`、`view`、`ledger`、`anchor`；`update` 改成用到才匯入 |
| `docs/操作清單格式.md`（新）、`docs/每日狀態格式.md`、`docs/指令說明.md`（改） | 格式與指令文件 |
| `tests/desk_helpers.py`（新） | 合成的資料庫世界與帳本，供下列測試共用 |

使用者資料夾（`--home`，由外殼指定，不進版本控制）的結構，所有 Task 共用：

```
<home>/ledger.jsonl
<home>/log/notify.jsonl
<home>/days/YYYY-MM-DD/{inputs.json,state.json,plan.json,ranking.json,series.json}      正式
<home>/days/YYYY-MM-DD/provisional/{inputs.json,state.json,plan.json,ranking.json,series.json}  暫定
<home>/status.json
<home>/.lock
```

存檔指紋檔（`--anchor`）放在 `<home>` 以外的資料夾，由呼叫的人指定。

---

### Task 1: 安全寫檔與帳本

**Files:**
- Create: `src/twsig/fsutil.py`, `src/twsig/ledger.py`
- Modify: `src/twsig/__main__.py`（`_fsync_dir`、`_publish` 改成從 `fsutil` 匯入並刪掉本地的定義）、`src/twsig/notifylog.py`（`_fsync_dir` 同樣改用 `fsutil.fsync_dir`）
- Test: `tests/test_fsutil.py`, `tests/test_ledger.py`

**Interfaces:**
- Consumes: 無。
- Produces:
  - `fsutil.fsync_dir(d) -> None`、`fsutil.publish(tmp, target, text, state=None) -> None`（行為與原本 `__main__._publish` 相同）、`fsutil.write_atomic(path, text: str) -> None`（寫到 `path.tmp`、fsync、`os.replace`、fsync 資料夾）、`fsutil.append_line(path, line: str) -> None`（`O_APPEND`、寫完 fsync；`line` 必須以一個 `\n` 結尾，否則 `ValueError`）。
  - `ledger.DEFAULT_SETTINGS = {"trend_rule": False, "stock_share": 0.2, "fee_rate": 0.001425, "fee_discount": 1.0, "fee_min": 20, "tax_stock": 0.003, "tax_etf": 0.001, "min_order": 1000, "whole_shares": True}`
  - `ledger.LedgerError(ValueError)`，屬性 `problems: list[str]`。
  - `ledger.check_event(ev: dict) -> list[str]`：只檢查這一筆自己的欄位。
  - `ledger.read(path) -> list[dict]`：檔案不存在回 `[]`；任何問題丟 `LedgerError`。
  - `ledger.append(path, event: dict, at: str) -> dict`：檢查欄位，再用現有事件檢查和帳有沒有矛盾，寫一行，回傳寫入的那一行（多了 `seq`、`at`）。
  - `ledger.book(events: list, asof: "str | None" = None) -> dict`
  - `ledger.inputs(bk: dict) -> dict`：`docs/每日狀態格式.md` 第一節的輸入物件。

**事件**（每一筆都有 `type` 與 `date`（`YYYY-MM-DD`，這件事發生的日子）；檔案裡另有 `seq`（行號，從 1）與 `at`（寫入的台北時間 `YYYY-MM-DDTHH:MM+08:00`）。每一行是鍵依字母排序、`ensure_ascii=False`、不含 NaN 的 JSON；不認得的鍵算錯誤）：

| `type` | 其他欄位 |
|---|---|
| `settings` | `DEFAULT_SETTINGS` 的任意子集；`stock_share` 0 到 1；費率與稅率 ≥ 0；`fee_min`、`min_order` ≥ 0；兩個布林 |
| `open` | `lot`（文字，全檔唯一）、`code`、`shares` > 0、`cost` > 0（每股）、`buy_date`（日期或 `null`；`null` 表示用這筆的 `date`，也就是接手日） |
| `buy` | `lot`（唯一）、`code`、`shares` > 0、`price` > 0、`fee` ≥ 0、`source`: `{"kind": "entry"｜"rebuy"｜"idea"｜"manual"｜"core", "plan_date": 日期或 null, "idea": 文字或 null}` |
| `sell` | `code`、`shares` > 0、`price` > 0、`fee` ≥ 0、`tax` ≥ 0、`plan_date`（日期或 `null`） |
| `cash` | `amount`（不為 0，正是存入、負是提出）、`note`（文字） |
| `set_cash` | `cash` ≥ 0、`note`（對帳：把現金改成這個數字） |
| `set_shares` | `lot`、`shares` ≥ 0、`note`（對帳：把這一筆的股數改成這個數字） |
| `other` | `key`（代號或自訂文字）、`name`、`shares`（數字或 `null`）、`value`（數字或 `null`）；兩個都 `null` 表示移除 |
| `manage` | `code`、`mode`: `"self"`｜`"rules"` |
| `skip` | `code`、`plan_date` |
| `pick` | `code`、`plan_date`、`kind`: `"entry"`｜`"rebuy"`｜`"idea"`、`amount` > 0、`by`: `"user"`｜`"auto"`｜`"draw"`、`idea`（文字或 `null`） |
| `unpick` | `code`、`plan_date` |
| `idea` | `id`（唯一）、`code`、`source`、`reason`、`wrong_if`（三個都是文字，可以空） |
| `idea_end` | `id` |
| `void` | `target`（較早一筆的 `seq`；不能指向 `void`，也不能指向已經作廢的） |

**帳**（`book` 的回傳；先去掉被作廢的事件，只取 `date <= asof` 的，依（`date`, `seq`）的順序套用）：

```
{"asof": asof, "start": 第一筆事件的 date 或 None,
 "settings": DEFAULT_SETTINGS 蓋上所有 settings 事件,
 "cash": float,
 "lots": [{"lot","code","shares","cost","buy_date","source"}],   # shares > 0；依 (buy_date, lot) 排序；open 的 source 是 {"kind":"open","plan_date":None,"idea":None}
 "managed": {code: "self"},                                       # 只列 self
 "sold": [{"code","sell_date"}],                                  # 股數歸零、之後沒有再買的代號；不含 0050；依 code 排序
 "others": [{"key","name","shares","value"}],                     # 依 key 排序
 "ideas": [{"id","code","date","source","reason","wrong_if"}],    # 還沒結束的；依 (date, id)
 "picks": [{"code","plan_date","kind","amount","by","idea","date"}],  # 沒被 unpick，而且在 pick 的 date 當天或之後沒有 source.plan_date 相同、code 相同的 buy
 "skips": [{"code","plan_date"}]}
```

現金：`buy` 減 `shares × price + fee`；`sell` 加 `shares × price − fee − tax`；`cash` 加 `amount`；`set_cash` 直接設定；`open` 不動現金。`sell` 依（`buy_date`, `lot`）先進先出扣股數。

`inputs(bk)`：`settings` 只帶 `trend_rule`、`stock_share`；`holdings` 每個 lot 一列 `{"code","buy_date","shares","price": cost,"id": lot}`（含 0050）；`sold` 每列 `{"code","sell_date","id": "sold-" + code}`；`ideas` 每列帶 `id`。

- [ ] **Step 1: 寫 `tests/test_fsutil.py`**

```python
def test_write_atomic_replaces_whole_file(tmp_path): ...      # 先寫 "a\n" 再寫 "b\n"，讀到 "b\n"，資料夾裡沒有 .tmp
def test_append_line_requires_one_trailing_newline(tmp_path): ...   # "x" 與 "x\n\n" 都 ValueError，檔案不存在
def test_append_line_appends(tmp_path): ...                   # 兩次之後內容是 "a\nb\n"
def test_publish_never_overwrites(tmp_path): ...              # target 已存在時 FileExistsError，內容不變，tmp 被移除
```

- [ ] **Step 2: 寫 `tests/test_ledger.py`**（每個測試用 `tmp_path / "ledger.jsonl"`；`AT = "2026-11-30T08:00+08:00"`）

```python
def test_cash_and_fifo_sell():
    # open L1 2330 10 股 cost 2000 (date 11-27)；cash +20000；buy L2 2330 5 股 @2100 fee 20 (11-30)；sell 2330 12 股 @2200 fee 37 tax 79 (12-01)
    bk = ledger.book(events)
    assert bk["cash"] == 20000 - (5 * 2100 + 20) + (12 * 2200 - 37 - 79)
    assert [(l["lot"], l["shares"]) for l in bk["lots"]] == [("L2", 3)]

def test_book_asof_ignores_later_events():      # asof="2026-11-30" 時 12-01 的賣出不算：L1 10 股、L2 5 股
def test_sold_list_and_rebuy_clears_it():       # 全部賣光 -> sold 有 {"code","sell_date"}；之後再 buy 同代號 -> sold 沒有它
def test_core_code_never_in_sold():             # 0050 賣光不進 sold
def test_open_without_buy_date_uses_event_date():
def test_void_removes_an_event_and_cannot_be_voided_twice():
def test_set_cash_and_set_shares():
def test_manage_skip_pick_unpick_idea_roundtrip():   # picks 在對應的 buy 之後消失；idea_end 之後 ideas 沒有它
def test_inputs_shape_passes_the_state_input_check():
    assert inputs_mod.check(ledger.inputs(bk)) == []   # twsig.daily.inputs.check
def test_settings_defaults_and_override():

# Review Focus 1
def test_read_refuses_a_cut_off_last_line(tmp_path):
    # 寫兩行正常的，再接上沒有換行的半行
    with pytest.raises(ledger.LedgerError) as e: ledger.read(p)
    assert "line 3" in str(e.value) and p.read_bytes() == before     # 檔案沒被動過
def test_read_refuses_noncanonical_or_wrong_seq():

# Review Focus 2
def test_append_refuses_selling_more_than_held(tmp_path):
    with pytest.raises(ledger.LedgerError) as e: ledger.append(p, sell_11_shares_of_10, AT)
    assert "2330" in str(e.value) and "10" in str(e.value) and p.read_bytes() == before
def test_append_refuses_selling_a_code_not_held():
def test_append_refuses_duplicate_lot_unknown_key_and_bad_date():
```

- [ ] **Step 3: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_fsutil.py tests/test_ledger.py -q`
Expected: 匯入失敗（`fsutil`、`ledger` 還不存在）。

- [ ] **Step 4: 實作 `fsutil.py` 與 `ledger.py`，並把 `__main__.py`、`notifylog.py` 裡重複的 `_fsync_dir`、`_publish` 換成 `fsutil` 的**

`ledger.py` 只匯入標準函式庫與 `twsig.config`（為了 `CORE_ETF`）。`append` 的一致性檢查：把新事件接在現有事件後面呼叫 `book`（不帶 `asof`），捕捉股數不足、未知的 lot、重複的 lot 或 idea id、作廢對象不合法，全部轉成 `LedgerError`。

- [ ] **Step 5: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_fsutil.py tests/test_ledger.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS（既有 1186 項不受影響）。

- [ ] **Step 6: Commit**

```bash
git add src/twsig/fsutil.py src/twsig/ledger.py src/twsig/__main__.py src/twsig/notifylog.py tests/test_fsutil.py tests/test_ledger.py
git commit -m "Ledger: append-only account book, any-date positions, state inputs"
```

---

### Task 2: 規則的決定：`decide` 與 `settle`

**Files:**
- Create: `src/twsig/daily/plan.py`
- Test: `tests/test_daily_plan_core.py`

**Interfaces:**
- Consumes: `ledger.DEFAULT_SETTINGS`；`backtest.spec.MAX_POS`、`config.FEE`、`config.TAX_STOCK`、`config.TAX_ETF`。
- Produces:
  - `plan.decide(total: float, stock_val: float, share: float, held, pending, rebuy, entry) -> dict`
    回傳 `{"cap_reached": bool, "free": int, "amount": float, "rebuy": [code], "entry": [code], "rebuy_slots": int, "entry_slots": int, "auto": [code]}`。
  - `plan.fee(amount: float, settings: dict) -> float`、`plan.sell_cost(amount: float, settings: dict, core: bool) -> float`
  - `plan.settle(cash: float, core_shares: float, core_price, core_in: bool, sells: list, buys: list, settings: dict) -> dict`
    `sells`: `[{"code","shares","price"}]`；`buys`: `[{"code","amount","price","signal_date","kind"}]`；`core_price` 為 `None` 表示 0050 這個開盤沒有價格。
    回傳 `{"trades": [{"side": "core_sell"｜"sell"｜"buy"｜"core_buy", "code", "shares", "price", "amount", "cost", "reason"}], "cash": float, "core_shares": float}`。`reason`：`trend`、`exit`、`fund`、買進的 `kind`、`proceeds`。

`decide` 照 `backtest/engine.py` 收盤那一段（「candidates, slots and the draw」）：

- `cap_reached = stock_val >= total * share`；成立時 `free = 0`，`rebuy`、`entry`、`auto` 都是空的，兩個 slots 都是 0。
- 否則 `free = max(0, MAX_POS − len(held) − len(pending − held))`；`busy = held ∪ pending`；`rebuy` = 輸入的 `rebuy` 去掉 `busy`、依代號排序；`entry` = 輸入的 `entry` 去掉 `busy` 與已在 `rebuy` 的、依代號排序。
- `rebuy_slots = min(free, len(rebuy))`；`entry_slots = min(free − rebuy_slots, len(entry))`。
- `auto`：`len(rebuy) <= free` 時 `rebuy` 全部進 `auto`；`len(entry) <= free − rebuy_slots` 時 `entry` 全部進 `auto`。超額的那一組不自動選。
- `amount = total * share / MAX_POS`（`cap_reached` 時照算）。

`settle` 照登記「同一個開盤的成交順序」與 `engine.simulate` 的 (a)–(d)：

- (a) `core_in` 為假而 `core_shares > 0` 且有價格：賣出全部 0050（`reason: "trend"`）。
- (b) 依 `code` 順序賣出每一筆 `sells`。
- (c) 買進依（`signal_date`、`rebuy` 先於其他、`code`）排序。現金夠就付 `amount`；不夠就先付完現金，差額從 0050 賣出同額市值（`reason: "fund"`；0050 沒有價格或沒有股數時不賣），賣得的淨額全數加進這一筆的付款。輪到時可付的錢是 0 就沒有這筆買進。
- (d) `core_in` 為真且有價格、現金 > 0：全部買進 0050（`reason: "proceeds"`）。
- **精確模式**（`settings["whole_shares"]` 為假，重播用）：股數可以是小數；成本只用 `fee_rate`、`tax_stock`、`tax_etf` 照比例，和回測完全相同：買進付 `pay`，得 `pay × (1 − fee_rate) / price` 股，`cost = pay × fee_rate`；賣出 `g = shares × price`，入帳 `g × (1 − fee_rate − 稅率)`。
- **整股模式**（預設）：`fee(amount) = max(fee_min, floor(amount × fee_rate × fee_discount))`（`amount` 為 0 時是 0）；稅 `floor(amount × 稅率)`。買進：在預算 `pay` 內，最大的整數股數 `s` 使 `s × price + fee(s × price) <= pay`（`s` 為 0 就沒有這筆）。補差額的 0050 賣出：最小的整數股數使淨額 ≥ 差額，不超過持有。(d) 的現金低於 `min_order` 時不買。

- [ ] **Step 1: 寫 `tests/test_daily_plan_core.py`**

```python
EXACT = {**ledger.DEFAULT_SETTINGS, "whole_shares": False}
LIVE = dict(ledger.DEFAULT_SETTINGS)

def test_decide_free_slots_groups_and_auto():
    d = plan.decide(1000.0, 150.0, 0.2, {"1101", "1102"}, {"1103"}, ["1104"], ["1106", "1105"])
    assert d == {"cap_reached": False, "free": 2, "amount": 40.0, "rebuy": ["1104"], "entry": ["1105", "1106"],
                 "rebuy_slots": 1, "entry_slots": 1, "auto": ["1104"]}

def test_decide_cap_reached_offers_nothing():
    d = plan.decide(1000.0, 200.0, 0.2, {"1101"}, set(), ["1104"], ["1105"])
    assert d["cap_reached"] and d["free"] == 0 and d["rebuy"] == d["entry"] == d["auto"] == [] and d["amount"] == 40.0

def test_decide_drops_busy_codes_and_counts_a_double_candidate_as_rebuy():
    d = plan.decide(1000.0, 0.0, 0.2, {"1101"}, {"1102"}, ["1103", "1101"], ["1103", "1102", "1104"])
    assert d["rebuy"] == ["1103"] and d["entry"] == ["1104"] and d["auto"] == ["1103", "1104"]

def test_decide_oversubscribed_rebuy_leaves_no_entry_slots():   # free 1、rebuy 兩檔：rebuy_slots 1、entry_slots 0、auto []

def test_settle_exact_sale_goes_to_core():
    r = plan.settle(0.0, 10.0, 100.0, True, [{"code": "1101", "shares": 5.0, "price": 20.0}], [], EXACT)
    assert [t["side"] for t in r["trades"]] == ["sell", "core_buy"]
    assert r["cash"] == 0.0 and r["core_shares"] == pytest.approx(10.0 + 99.5575 * 0.998575 / 100.0, rel=1e-12)

def test_settle_exact_purchase_funded_from_core():
    r = plan.settle(100.0, 10.0, 100.0, True, [], [{"code": "1101", "amount": 300.0, "price": 50.0,
                                                    "signal_date": "2020-01-02", "kind": "entry"}], EXACT)
    buy = [t for t in r["trades"] if t["side"] == "buy"][0]
    assert buy["amount"] == pytest.approx(100.0 + 200.0 * (1 - 0.001425 - 0.001), rel=1e-12)   # 299.515
    assert r["core_shares"] == pytest.approx(8.0) and r["cash"] == 0.0

def test_settle_trend_out_sells_core_and_keeps_cash():          # core_in False：第一筆是 core_sell reason trend，沒有 core_buy
def test_settle_without_a_core_price_uses_cash_only():          # core_price None、現金 100、amount 300：買進金額 100，沒有任何 0050 交易
def test_settle_zero_money_means_no_purchase():                 # 現金 0、沒有 0050：trades 空
def test_settle_orders_purchases_by_signal_date_rebuy_then_code():

def test_settle_live_whole_shares_and_minimum_fee():
    r = plan.settle(6135.0, 0.0, None, True, [], [{"code": "2313", "amount": 6135.0, "price": 184.5,
                                                   "signal_date": "2026-11-27", "kind": "entry"}], LIVE)
    buy = r["trades"][0]
    assert buy["shares"] == 33 and buy["cost"] == 20 and r["cash"] == pytest.approx(6135.0 - 33 * 184.5 - 20)

def test_settle_live_sale_costs_are_floored():
    r = plan.settle(0.0, 0.0, None, False, [{"code": "2327", "shares": 160, "price": 344.0}], [], LIVE)
    assert r["trades"][0]["cost"] == 78 + 165 and r["cash"] == 55040 - 243

def test_settle_live_core_buy_and_min_order():
    r = plan.settle(137000.0, 0.0, 92.4, True, [], [], LIVE)
    assert r["trades"][0]["shares"] == 1480
    assert plan.settle(999.0, 0.0, 92.4, True, [], [], LIVE)["trades"] == []
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_daily_plan_core.py -q`
Expected: FAIL（`twsig.daily.plan` 不存在）。

- [ ] **Step 3: 實作 `decide`、`fee`、`sell_cost`、`settle`**

- [ ] **Step 4: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_daily_plan_core.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add src/twsig/daily/plan.py tests/test_daily_plan_core.py
git commit -m "Plan core: slot and candidate decision, same-open settlement"
```

---

### Task 3: 重播與回測一致（合成資料）

**Files:**
- Create: `src/twsig/daily/replay.py`
- Test: `tests/test_plan_parity.py`

**Interfaces:**
- Consumes: `plan.decide`、`plan.settle`（Task 2）；`ledger.book`（Task 1）；`backtest.engine.simulate(m, cfg, end=None) -> Result`、`engine.Config(share, exit_rule, rebuy, trend, seed)`；`backtest.market.Market`；`tests/bt_helpers.make_market`。
- Produces: `replay.follow(m: Market, cfg: engine.Config, end: "int | None" = None) -> dict`，回傳 `{"dates": [...], "value": np.ndarray, "events": list, "counts": {"buys": int, "sells": int, "halts": int}}`。只支援 `cfg.exit_rule == "MA60"`，其他值 `ValueError`。

`follow` 模擬一個照清單做的人，帳用 `ledger` 的事件（放在記憶體的 list，`seq` 自己編），設定是精確模式。每個交易日 t：

- **開盤**：`core_in = not m.trend_out[t]`（`cfg.trend` 為假時永遠為真）。把等待中的賣出裡當天有開盤價、沒有鎖跌停的，和等待中的買進裡當天有開盤價、沒有鎖漲停的，連同 `m.core_open[t]`（非有限值視為 `None`）交給 `plan.settle`；把回傳的每一筆成交寫成 `sell`／`buy` 事件（0050 用 `source.kind: "core"`）。買進等超過 `spec.BUY_WAIT` 個交易日就放棄。0050 沒有價格的日子，`core_in` 為假而尚未賣出的 0050 留到下一個有價格的開盤。
- **收盤**：持股連續 `spec.HALT_DAYS` 個交易日沒有成交就用當天的還原收盤價賣出（寫成 `sell` 事件，成本照個股賣出；這是回測的結清慣例，只有重播這樣做，那一檔不開始買回窗口）。每一筆持股從成交日起，收盤 `m.adj[t, j] < m.ma60[t, j]` 就排進等待賣出。算 `total`、`stock_val`，呼叫 `plan.decide`（`rebuy` 是 `m.rebuy_ok[t]` 為真、而且距離上次全數賣出成交 1 到 `spec.REBUY_WINDOW` 個交易日的代號，`cfg.rebuy` 為假時是空的；`entry` 是 `m.cand[t]` 為真的代號）。某一組超額時，用 `numpy.random.default_rng(cfg.seed)` 這個產生器、對那一組依代號排序後 `rng.choice(len(group), slots, replace=False)`，先買回組、再新候選組，只有超額而且那一組至少有一個空位時才呼叫（和回測的呼叫次序相同）。選中的排進等待買進，金額 `decide` 的 `amount`。
- 第一天開盤沒有任何等待中的單，`settle` 的 (d) 自然把全部現金（1.0）買進 0050（`core_in` 為真時）。

- [ ] **Step 1: 寫 `tests/test_plan_parity.py`**

```python
import numpy as np, pytest
from bt_helpers import make_market
from twsig.backtest import engine
from twsig.daily import replay

def same(m, cfg):
    a, b = engine.simulate(m, cfg), replay.follow(m, cfg)
    assert b["dates"] == a.dates
    np.testing.assert_allclose(b["value"], a.value, rtol=1e-9, atol=0)
    assert b["counts"] == {k: a.counts[k] for k in ("buys", "sells", "halts")}

def rich_market():
    """300 days, 8 stocks: rising then breaking below the 60-day mean at different times, one that
    recovers (rebuy_ok set by hand inside its window), more candidates than slots on two days,
    one locked limit-up open after a signal, one locked limit-down open after a breach,
    one stock that stops trading for 70 days, core without an open on days 150..154,
    trend_out True for the months covering days 100..160."""

@pytest.mark.parametrize("cfg", [
    engine.Config(share=0.2, exit_rule="MA60", rebuy=True, trend=True, seed=0),
    engine.Config(share=0.4, exit_rule="MA60", rebuy=True, trend=False, seed=3),
    engine.Config(share=0.4, exit_rule="MA60", rebuy=False, trend=False, seed=7),
    engine.Config(share=0.0, exit_rule="MA60", rebuy=True, trend=True, seed=0),
])
def test_follow_reproduces_the_backtest(cfg):
    same(rich_market(), cfg)

def test_rich_market_really_exercises_every_branch():
    r = engine.simulate(rich_market(), engine.Config(0.4, "MA60", True, True, 0))
    reasons = {t.reason for t in r.trades}
    assert {"entry", "rebuy", "exit", "halt", "fund", "proceeds", "trend", "start"} <= reasons
    assert r.counts["switches"] >= 2

def test_follow_starting_in_cash_when_trend_is_out_on_day_one():
    out = np.array([d[:7] in ("2007-01", "2007-02") for d in make_market(80).dates])     # whole months, as trend.state gives
    same(make_market(80, trend_out=out), engine.Config(0.2, "MA60", True, True, 0))

def test_follow_refuses_other_exit_rules():
    with pytest.raises(ValueError): replay.follow(make_market(5), engine.Config(0.2, "T15"))
```

`rich_market` 用 `make_market` 的 `stocks`、`cand` 與覆寫欄位（`locked_up`、`locked_dn`、`rebuy_ok`、`trend_out`、`core_open`）組出來；`test_rich_market_really_exercises_every_branch` 是保證這個市場沒有白做。

- [ ] **Step 2: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_plan_parity.py -q`
Expected: FAIL（`twsig.daily.replay` 不存在）。

- [ ] **Step 3: 實作 `replay.follow`**

如果某個情境對不上，先確認是 `follow` 的事實（哪一天排賣出、哪些代號是候選）錯，還是 `decide`／`settle` 和 `engine.simulate` 有出入。後者要改的是 `plan.py`（並補 Task 2 的測試），不得改 `backtest/engine.py`。

- [ ] **Step 4: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_plan_parity.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add src/twsig/daily/replay.py tests/test_plan_parity.py
git commit -m "Replay: a list-following account reproduces the registered backtest on synthetic markets"
```

---

### Task 4: 資料層新增：休市日與其他資產的收盤價

**Files:**
- Create: `src/twsig/sources/holidays.py`, `src/twsig/calendar.py`, `src/twsig/extra.py`
- Modify: `src/twsig/db.py`（`SCHEMA` 加兩張表）、`src/twsig/sources/twse.py`、`src/twsig/sources/tpex.py`（`parse_extra` 與 `day_inserts`）、`src/twsig/update.py`（休市日階段）
- Test: `tests/test_calendar.py`, `tests/test_px_extra.py`, `tests/fixtures/`（新增真實樣本）

**Interfaces:**
- Consumes: `update.run` 的階段寫法、`db.save_day`、`fetch.Fetcher`。
- Produces:
  - 表 `holiday(date TEXT PRIMARY KEY, name TEXT) WITHOUT ROWID`（只在上市資料庫有資料）、`px_extra(date TEXT, code TEXT, name TEXT, close REAL, PRIMARY KEY(date, code)) WITHOUT ROWID`（兩個資料庫都有）。
  - `calendar.closed_days(db_path) -> set`（`holiday` 表的日期；資料庫或表不存在回空集合）
  - `calendar.next_session(date: str, closed: set) -> str`（`date` 之後第一個不是週六、週日、也不在 `closed` 裡的日子）
  - `extra.closes(keys: list, date: str, db_paths: list) -> dict`：`{key: {"close": float, "date": str, "name": str}}`，取每個資料庫 `px_extra` 裡該代號在 `date` 當天或之前 10 個日曆天內最新的一筆；查不到的 key 不在回傳裡。
  - `twse.parse_extra(day, payload) -> list`、`tpex.parse_extra(day, payload) -> list`：行情表裡代號不是四位數字、而且有收盤價的列 `(day, code, name, close)`。
- `calendar.py`、`extra.py` 只匯入標準函式庫（`sqlite3`、`datetime`、`pathlib`）。

休市日的來源是證交所公布的年度休市日表。這個端點專案裡還沒有人用過，所以這個 Task 先做確認：

- [ ] **Step 1: 確認端點並存下樣本**

用專案的 `Fetcher`（遵守 1.7 秒間隔）抓一次 `https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule?response=json`，存成 `tests/fixtures/twse_holidays_2026.json`。看清楚欄位：日期的寫法（民國或西元）、哪一欄是說明、哪些列是休市、哪些列只是「開始交易日」「最後交易日」（那些不是休市）。把看到的規則寫在 `sources/holidays.py` 的模組說明裡。**如果端點不存在或格式無法判斷哪些是休市**：不要猜；這個 Task 只做 `px_extra` 與 `calendar.next_session`（`closed` 傳空集合時就是「下一個平日」），`holiday` 表保持空的，回報 DONE_WITH_CONCERNS 並寫明看到了什麼。

- [ ] **Step 2: 寫 `tests/test_calendar.py`**

```python
def test_next_session_skips_weekends():
    assert calendar.next_session("2026-11-27", set()) == "2026-11-30"          # 週五 -> 週一
def test_next_session_skips_closed_days():
    assert calendar.next_session("2026-02-26", {"2026-02-27"}) == "2026-03-02"  # 週四 -> 週五休市 -> 下週一，跨月
def test_closed_days_missing_database_or_table_is_empty(tmp_path): ...
def test_parse_holidays_from_the_real_sample():
    rows = holidays.parse(load("twse_holidays_2026.json"))
    assert ("2026-01-01", ...) 在 rows 裡；每個日期都是 2026 年的 YYYY-MM-DD；沒有「開始交易」「最後交易」那種列
def test_update_stores_holidays_once_per_year_and_refetches_the_current_year(tmp_path): ...   # 用 FakeTransport
```

- [ ] **Step 3: 寫 `tests/test_px_extra.py`**

```python
def test_twse_parse_extra_keeps_non_four_digit_codes_with_a_close():
    # 用既有的上市行情樣本（tests/fixtures 裡 parse_prices 測試用的那一份）
    rows = twse.parse_extra(day, payload)
    assert all(not re.fullmatch(r"\d{4}", r[1]) for r in rows) and all(r[3] is not None for r in rows)
    assert {r[1] for r in twse.parse_prices(day, payload)[0]}.isdisjoint({r[1] for r in rows})
def test_tpex_parse_extra_same_rule(): ...
def test_day_inserts_adds_px_extra_after_px_and_keeps_the_done_count():   # save_day 記的 n 仍是 px 的列數
def test_extra_closes_latest_within_ten_days(tmp_path):
    # px_extra: ("2026-11-20","00646","元大S&P500",75.0), ("2026-11-27","00646","元大S&P500",75.9)
    assert extra.closes(["00646", "nope"], "2026-11-28", [db]) == {"00646": {"close": 75.9, "date": "2026-11-27", "name": "元大S&P500"}}
    assert extra.closes(["00646"], "2026-12-20", [db]) == {}
```

（`twse.parse_prices` 回傳的形狀以現有程式為準；測試依它實際的回傳取代號。）

- [ ] **Step 4: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_calendar.py tests/test_px_extra.py -q`
Expected: FAIL。

- [ ] **Step 5: 實作**

`update.run` 新增休市日階段（只對上市資料庫）：完成記號 `('holiday', 'hol-YYYY')`；今年和明年各一次，今年的每次執行都重抓（表可能補登）；抓不到明年的不算錯。已經完成的交易日不重抓行情，所以 `px_extra` 只從這個改動之後下載的日子開始有資料；不補舊的日子。

- [ ] **Step 6: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_calendar.py tests/test_px_extra.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 7: Commit**

```bash
git add src/twsig/sources/holidays.py src/twsig/calendar.py src/twsig/extra.py src/twsig/db.py src/twsig/sources/twse.py src/twsig/sources/tpex.py src/twsig/update.py tests/test_calendar.py tests/test_px_extra.py tests/fixtures
git commit -m "Data: exchange holidays, closes of other securities"
```

---

### Task 5: 每日狀態：可注入的面板載入與換市場接合

**Files:**
- Create: `src/twsig/daily/join.py`
- Modify: `src/twsig/daily/state.py`、`src/twsig/daily/stocks.py`（`KEYS` 加 `joined_from`）
- Test: `tests/test_daily_join.py`；`tests/test_daily_state.py`（既有的 `test_moved_market_*` 依新行為調整）

**Interfaces:**
- Consumes: `panel.Panel`、`panel.load_panel`、`stocks.Day`、`stocks.state`。
- Produces:
  - `state.build(date, inputs, rules_path, provisional=False, load=None) -> dict`：`load` 是 `(db_path, asof=None, provisional=False) -> Panel`，預設 `panel.load_panel`；`state.build` 裡所有載入面板的地方都經過它。
  - `join.MAX_GAP = 10`
  - `join.seam(P_cur: Panel, P_old: Panel, code: str, date: str, cur_actions: set, old_actions: set) -> "dict | str"`：可接時回 `{"first": 新市場第一個成交日, "last_old": 舊市場最後一個成交日, "k": float}`；不可接時回原因文字（`"gap"`、`"action at the seam"`、`"no earlier history"`）。`cur_actions`／`old_actions` 是該代號在各自資料庫 `actions` 表裡的日期集合。
  - `join.patched(P_cur: Panel, P_old: Panel, code: str, s: dict) -> Panel`：`P_cur` 的淺複本，其中 `adj`、`close`、`traded`、`univ`、`adj_open` 五個表各自複製一份，並把 `code` 那一欄在 `s["first"]` 之前的列換成舊市場的值（`adj`、`adj_open` 乘上 `s["k"]`）。`P_cur` 本身不被改動。
  - 每日狀態每一筆多一個鍵 `joined_from`：`null`，或 `{"market": 舊市場, "first": ..., "last_old": ...}`。

接合的定義（設計第九節第 1 點）：

- 適用：代號在兩個資料庫都有股價，而且另一個市場的第一筆早於現在市場的第一筆。不論參考日在換市場之前或之後都接（之後的也要接，否則剛換市場的股票算不出季線）。
- `last_old` 是舊市場在 `first` 之前最後一個有成交的日子。可接的條件：`last_old` 與 `first` 之間隔的現在市場交易日不超過 `MAX_GAP`；`first` 當天在現在市場的 `actions` 沒有這個代號；舊市場的 `actions` 在 `last_old` 之後沒有這個代號。
- `k = adj_cur(first) / close_cur(first) × close_old(last_old) / adj_old(last_old)`，使得接起來的還原價從 `last_old` 到 `first` 的報酬等於兩天實際收盤價的比。
- 舊市場的列對齊到現在市場的交易日（`reindex`；舊市場有而現在市場沒有的日子捨去）。
- 接成功：那一筆用接好的面板算（`stocks.Day(patched, ...)`，每個接合的代號各一個 `Day`），狀態照常判斷，`joined_from` 有值，`warnings` 加一行 `"{code}: joined with its {market} history up to {last_old}"`。載入舊市場的面板不影響 `final`，也不算「用得到上櫃資料」。
- 接不成：參考日早於現在市場第一筆時維持 `moved_market`（和現在一樣），`warnings` 那一行的結尾改成說明原因；參考日不早於第一筆時照現在的方式算，`warnings` 加一行說明沒有接上與原因。上櫃資料鎖著（`OtcLocked`）時視為接不成，原因 `"otc locked"`。
- `actions` 的日期集合由 `state.build` 在開著資料庫連線的那一段查好（兩個資料庫各一次查詢，只取這些代號）。
- 研究與回測的程式不經過這裡：`join` 只被 `state.build` 呼叫。

- [ ] **Step 1: 寫 `tests/test_daily_join.py`**

```python
def world(tmp_path, gap=0, seam_action=False):
    """A stock 6001 traded on tpex for 150 sessions (closes 50 -> 80, with one 1:2 split on day 60
    recorded in tpex actions), then on twse from the next session (plus `gap` empty sessions) for 100
    sessions starting at the last OTC close and falling below its 60-day mean on twse day 20.
    Other twse stocks give the panel its full calendar."""

def test_seam_scales_the_old_history_to_the_raw_close_ratio(tmp_path):
    s = join.seam(P_tw, P_otc, "6001", date, set(), {split_day})
    assert s["first"] == first_twse_day and s["last_old"] == last_otc_day
    j = join.patched(P_tw, P_otc, "6001", s)
    assert j.adj.at[s["first"], "6001"] / j.adj.at[s["last_old"], "6001"] == pytest.approx(close_first / close_last_old)
    assert P_tw.adj["6001"].loc[:s["last_old"]].isna().all()            # the original panel is untouched
    # returns inside the old segment are unchanged by the scaling
    assert (j.adj["6001"].loc[a:b].pct_change().dropna().values == pytest.approx(P_otc.adj["6001"].loc[a:b].pct_change().dropna().values))

def test_seam_refuses_a_long_gap(tmp_path):         assert join.seam(..., gap=11 的世界) == "gap"
def test_seam_refuses_an_action_at_the_seam(tmp_path): assert join.seam(...) == "action at the seam"

def test_state_joins_a_holding_bought_before_the_move(tmp_path, monkeypatch):
    e = entry(state.build(date, {"holdings": [{"code": "6001", "buy_date": otc_day_100, "shares": 10, "price": 60.0}], ...}, rules))
    assert e["status"] == "ok" and e["market"] == "twse" and e["joined_from"]["market"] == "tpex"
    assert e["exit"]["breached_on"] == twse_day_20 and e["effective_date"] == otc_day_100
    assert s["final"] is True                          # loading the old market does not make the state depend on it

def test_state_joins_a_holding_bought_just_after_the_move(tmp_path, monkeypatch):
    # 買在 twse 第 5 天：沒有接合時季線是 null，接合後有值
    assert e["exit"]["line"] is not None and e["joined_from"] is not None

def test_state_keeps_moved_market_when_the_seam_cannot_be_joined(tmp_path, monkeypatch):
    assert e["status"] == "moved_market" and e["joined_from"] is None and "gap" in " ".join(s["warnings"])

def test_load_parameter_is_used_for_every_panel(tmp_path, monkeypatch):
    calls = []
    state.build(date, inp, rules, load=lambda p, asof=None, provisional=False: calls.append(p) or panel.load_panel(p, asof, provisional))
    assert config.TWSE_DB in calls

def test_other_entries_are_unaffected_by_a_join_in_the_same_state(tmp_path, monkeypatch):
    # 同一份輸入加一檔普通的 twse 持股：它的那一筆和沒有 6001 時逐鍵相同
```

- [ ] **Step 2: 調整 `tests/test_daily_state.py`**

`test_moved_market_when_the_other_database_has_the_earlier_history` 與 `test_moved_market_needs_the_reference_inside_the_other_history`：它們的世界在接縫處能不能接，照新規則決定預期（能接就改成預期 `ok` 與 `joined_from`；要保留 `moved_market` 的情境，把兩段之間的空檔拉到超過 10 個交易日）。每一筆的鍵集合多了 `joined_from`，相關的斷言一起更新。

- [ ] **Step 3: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_daily_join.py tests/test_daily_state.py -q`
Expected: 新測試 FAIL。

- [ ] **Step 4: 實作 `join.py`，改 `state.build` 與 `stocks.KEYS`**

- [ ] **Step 5: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_daily_join.py tests/test_daily_state.py tests/test_daily_stocks.py tests/test_notifylog.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 6: Commit**

```bash
git add src/twsig/daily/join.py src/twsig/daily/state.py src/twsig/daily/stocks.py tests/test_daily_join.py tests/test_daily_state.py
git commit -m "Daily state: join the two price histories of a stock that changed market"
```

---

### Task 6: 候選與每天的清單檔

**Files:**
- Create: `src/twsig/daily/candidates.py`, `tests/desk_helpers.py`
- Modify: `src/twsig/daily/plan.py`（加 `facts`、`build`、`dumps`）
- Test: `tests/test_daily_candidates.py`, `tests/test_daily_plan.py`

**Interfaces:**
- Consumes: `plan.decide`（Task 2）；`ledger.book`（Task 1）；`state.build`（Task 5）；`extra.closes`（Task 4）；`studies.swing.signals(P)`、`signals.revenue.ratio_asof(P)`、`signals.exitline.ma60`；`backtest.market.build`（只在測試裡對照）。
- Produces:
  - `candidates.build(P: Panel, date: str, names: dict, watch=()) -> dict`；`P.market != "twse"` 時 `ValueError("candidates use the listed market only")`。
    ```
    {"date": D,
     "sessions": [D 當天與之前共最多 6 個上市交易日，由舊到新],
     "core_close": 0050 在 D 的收盤（沒有就 None）,
     "entry": [{"code","name","close","ratio","rank_pct"}],            # (swing.signals(P) & (ratio_asof(P) >= 1.0)).loc[D] 為真；依 code
     "ranking": [{"code","name","ratio","rank_pct","close","line_distance"}],   # D 當天在股票範圍內、ratio 有值；依 ratio 由大到小、再依 code
     "closes": {code: close}}                                           # watch 裡在上市面板有收盤的代號
    ```
    `rank_pct` 的算法和 `stocks._revenue` 相同（範圍內有比值的股票中，比值不高於這一檔的比例 × 100）。`line_distance` = 還原收盤 ÷ 60 日平均 − 1（沒有 60 日平均時 `None`）。
  - `plan.facts(state: dict, bk: dict, cands: dict, extra_closes: dict) -> dict`
  - `plan.build(state: dict, bk: dict, cands: dict, extra_closes: dict, rules: dict) -> dict`
  - `plan.dumps(p: dict) -> str`（鍵排序、`ensure_ascii=False`、不含 NaN、結尾一個換行，和 `state.dumps` 相同）
  - `plan.CORE_NAME = "元大台灣50"`、`plan.SUBSTITUTE = "回測替代品"`
  - `tests/desk_helpers.py`：`make_desk_world(root) -> dict`（合成的上市與上櫃資料庫、規則檔、`config` 的 monkeypatch 用路徑，仿照 `tests/test_daily_state.py` 的 `make_world`／`write_rules`／`use`，另外保證：規則檔的 `decided_on` 是世界的第一天、有一天有兩檔新候選、有一檔持股在已知的某天跌破季線、有一檔賣出後在窗口內符合買回條件）、`events_for(...)`（產生帳本事件的小工具）、`PYTHONPATH_SRC`（在子行程裡能匯入 `src/twsig` 的環境變數 dict）。

清單檔（`plan.build` 的回傳，`format` 1）：

```
{"format": 1, "date": D, "final": state["final"], "provisional": state["provisional"],
 "rules_version": ..., "data_through": state["data_through"], "settings": bk["settings"],
 "totals": {"cash", "core", "stocks", "other", "total"},
 "core": {"code": "0050", "name": CORE_NAME, "close", "shares", "out_same_month", "out_next_month", "level": rules["trend"]["level"]},
 "sells": [{"code","name","market","lots": [lot],"shares","close","amount","signal_date","breached_at_entry","basis": "rules.exit","level": rules["exit"]["level"],"tested"}],
 "held": [code], "pending": [{"code","name","kind","amount","signal_date","close","sessions_left","idea"}],
 "slots": {"max": 5, "held": n, "pending": n, "free": n, "cap_reached": bool, "amount": A, "rebuy_slots": n, "entry_slots": n},
 "candidates": [{"code","name","market","kind": "rebuy"｜"entry","close","rank_pct","basis","level","tested","auto"}],
 "actions": [{"code","market","kind","date"}],
 "issues": [{"code","status"}],
 "shaken_out_share": rules["exit"]["shaken_out_share"]}
```

`facts` 與 `build` 的規則：

- **持股的市值**：每個 lot 用每日狀態裡同一個 `id` 那一筆的 `close`；`close` 是 `null` 時用 `cost`。每日狀態 `status` 不是 `ok` 的 lot，不論有沒有 `close`，都在 `issues` 列出 `{"code","status"}`（同一個代號、同一種狀態只列一次）。0050 的 lot 算進 `core`，其他 lot 算進 `stocks`。
- **其他資產**：`extra_closes` 裡有 `key` 而且 `shares` 不是 `null` 的，用 `shares × close`；否則用 `value`（`null` 當 0）。
- `total = cash + core + stocks + other`。
- **`held`**：帳上所有個股代號（不含 0050；「自己管」的也算）。
- **`pending`**：`bk["picks"]` 裡 `plan_date` 在 `cands["sessions"][-5:-1]`（D 之前 1 到 4 個交易日）的。`sessions_left` = 5 − 距離 D 的交易日數。`close` 先找每日狀態裡同代號的那一筆，再找 `cands["closes"]`，都沒有是 `None`。`plan_date` 等於 D 的 pick 不算（那是今天的候選被勾選，由 `view` 處理）；更早的視為過期，不列。
- **`sells`**：每個不是 0050、不在 `bk["managed"]` 的代號，把它的 lot 裡每日狀態 `status == "ok"` 而且 `exit.breached_on` 不是 `null` 的合成一列；`shares` 是這些 lot 的股數和，`signal_date` 是其中最早的 `breached_on`，`breached_at_entry` 是任一為真。
- **買回候選**：每日狀態裡 `role == "sold"`、`status == "ok"`、`rebuy.met_today` 為真的代號。**新候選**：`cands["entry"]` 的代號。兩者交給 `decide`（`stock_val` 是 `totals["stocks"]`，`share` 是 `settings["stock_share"]`）。
- **`candidates`**：`decide` 回傳的 `rebuy` 然後 `entry`。買回的 `basis` 是 `"rules.exit.rebuy"`、`level` 是 `rules["exit"]["rebuy_level"]`；新候選的 `basis` 是 `"registrations/完整回測登記.md#候選股票"`、`level` 是 `SUBSTITUTE`。`auto` 照 `decide`。
- **`core`**：`out_same_month` = `settings["trend_rule"] and state["market"]["trend"]["out"]`；`out_next_month` = `settings["trend_rule"] and state["market"]["trend"]["out_if_month_ends_today"]`。兩個都放，日曆由 `view` 決定用哪一個。`close` 用每日狀態裡 0050 那一筆的，沒有持有時用 `cands["core_close"]`。
- **`actions`**：帳上的代號在 D 當天有除權息、減資或面額變更（各自市場資料庫的 `actions` 表）。由呼叫的人查好放在 `cands["actions"]`（沒有這個鍵時當成空的；`candidates.build` 不查上櫃資料庫；這一項的查詢函式 `candidates.actions_on(db_paths: dict, codes_by_market: dict, date) -> list` 也放在這個模組，只讀 `actions` 表的 `date, code, kind`，回傳 `[{"code","market","kind","date"}]`）。
- 清單檔不讀時鐘、不含下一個開盤日。

- [ ] **Step 1: 寫 `tests/desk_helpers.py` 與 `tests/test_daily_candidates.py`**

```python
def test_entry_matches_the_backtest_candidate_array(desk):
    m = market.build(P, index)                       # twsig.backtest.market
    for d in desk["check_days"]:
        t = m.dates.index(d)
        assert [c["code"] for c in candidates.build(P, d, names)["entry"]] == sorted(np.array(m.codes)[m.cand[t]])
def test_ranking_is_universe_only_sorted_and_matches_the_state_rank(desk):
    # 排名裡某檔的 rank_pct == state.build 對同一檔 holding 給的 revenue.rank_pct
def test_sessions_are_the_last_six_listed_sessions(desk):
def test_watch_closes_and_core_close(desk):
def test_refuses_an_otc_panel(desk):
    with pytest.raises(ValueError, match="listed market only"): candidates.build(P_otc, d, names)
def test_no_lookahead(desk):                         # 把 d 之後的列刪掉的資料庫（test_daily_state.cut_db 的做法）給出相同的結果
```

- [ ] **Step 2: 寫 `tests/test_daily_plan.py`**

```python
def test_plan_lists_a_breached_holding_once_per_code(desk):
    # 帳：同一檔兩個 lot（一個跌破前買、一個跌破後才買且沒跌破）、另一檔沒跌破、0050 一個 lot、現金
    p = build_for(desk, events, desk["breach_day"])
    assert [(s["code"], s["shares"], s["lots"]) for s in p["sells"]] == [("1101", 100, ["L1"])]
    assert p["sells"][0]["basis"] == "rules.exit" and p["sells"][0]["signal_date"] == desk["breach_day"]

def test_self_managed_holding_is_not_listed_but_still_counts(desk):
    # manage 1101 self：sells 空；held 仍含 1101；slots.held 不變

def test_totals_and_slots(desk):                     # total = cash + core + stocks + other；amount = total * 0.2 / 5
def test_other_asset_priced_from_extra_or_manual_value(desk):
def test_candidates_levels_and_auto(desk):
    c = {x["code"]: x for x in p["candidates"]}
    assert c[rebuy_code]["level"] == rules["exit"]["rebuy_level"] and c[rebuy_code]["basis"] == "rules.exit.rebuy"
    assert c[entry_code]["level"] == "回測替代品" and c[entry_code]["basis"].startswith("registrations/")
def test_pending_picks_alive_for_four_plans_then_gone(desk):
    # pick plan_date = sessions[-2] -> pending, sessions_left 4；plan_date = 5 個交易日前 -> 不在 pending
def test_a_pick_for_todays_plan_is_ignored(desk):    # 有沒有那筆 pick，plan.dumps 的位元組相同
def test_core_block_carries_both_month_cases(desk):  # trend_rule 開：out_same_month / out_next_month 照 state；關：兩個都 False
def test_same_inputs_same_bytes(desk):
def test_no_lookahead(desk):                         # 資料庫截到 D，plan.dumps 相同

# 事實和回測的 Market 陣列一致（設計第十五節第 1 點的另一半）
def test_facts_agree_with_the_backtest_market(desk):
    m = market.build(P, index)
    for d in desk["check_days"]:
        t = m.dates.index(d)
        f = plan.facts(state_for(d), bk_for(d), cands_for(d), {})
        for lot in held_lots:                         # 每個照規則的 lot：今天收盤在季線下 <=> state 的 exit.breached
            assert state_entry(lot)["exit"]["breached"] == bool(m.adj[t, j] < m.ma60[t, j])
        assert f["entry"] == sorted(np.array(m.codes)[m.cand[t]])
        assert set(f["rebuy"]) == {c for c in sold_codes if m.rebuy_ok[t, j(c)] and 1 <= age(c, t) <= 120}
        assert f["core_out_same"] == bool(m.trend_out[t])

# Review Focus 3
def test_unknown_code_is_valued_at_cost_and_listed_as_an_issue(desk):
    # 帳上加一筆 open code "00646"（資料庫沒有）shares 200 cost 75.9
    assert {"code": "00646", "status": "no_data"} in p["issues"]
    assert p["totals"]["stocks"] == pytest.approx(其他個股市值 + 200 * 75.9) and all(s["code"] != "00646" for s in p["sells"])
```

`facts` 的回傳要有測試用到的鍵：`total`、`stock_val`、`held`、`pending`、`rebuy`、`entry`、`core_out_same`、`core_out_next`（其餘鍵由實作者決定）。

- [ ] **Step 3: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_daily_candidates.py tests/test_daily_plan.py -q`
Expected: FAIL。

- [ ] **Step 4: 實作 `candidates.py`，在 `plan.py` 加 `facts`、`build`、`dumps`**

- [ ] **Step 5: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_daily_candidates.py tests/test_daily_plan.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 6: Commit**

```bash
git add src/twsig/daily/candidates.py src/twsig/daily/plan.py tests/desk_helpers.py tests/test_daily_candidates.py tests/test_daily_plan.py
git commit -m "Plan file: sells, slots, candidates and the facts they rest on"
```

---

### Task 7: 畫面用的清單（`view`）

**Files:**
- Create: `src/twsig/daily/view.py`
- Test: `tests/test_daily_view.py`

**Interfaces:**
- Consumes: 清單檔（Task 6 的格式）、`ledger.book`（Task 1）、`plan.settle`（Task 2）。`view.py` 匯入 `plan` 會帶進 numpy／pandas，所以 **`settle`、`fee`、`sell_cost`、`decide` 要能在不匯入 pandas／numpy 的情況下使用**：這個 Task 把它們搬到新檔 `src/twsig/daily/rules_core.py`（只用標準函式庫與 `math`），`plan.py` 改成從那裡匯入並保留原名（`plan.decide` 等照樣可用）。
- Produces:
  - `view.build(plan: dict, bk: dict, next_session: str) -> dict`
  - `view.can_pick(plan: dict, bk: dict, code: str, kind: str) -> "str | None"`：可以勾選回 `None`，否則回原因（英文一行）。

`view.build` 的回傳：

```
{"format": 1, "plan_date": D, "final": bool, "provisional": bool, "for_open": next_session,
 "core_out": bool,
 "items": [{"id", "action": "sell"｜"buy", "code", "name", "shares", "price", "amount", "cost",
            "reason": "trend"｜"exit"｜"entry"｜"rebuy"｜"idea"｜"proceeds"｜"fund",
            "basis", "level", "tested", "signal_date", "sessions_left"}],
 "est_cost": float, "has_sells": bool, "shaken_out_share": [...],
 "done": [id], "skipped": [id],
 "candidates": [清單檔的每一個候選，多 "picked": bool、"can_pick": bool],
 "slots": {"free": int, "rebuy_left": int, "entry_left": int, "amount": float},
 "allocation": {"now": {"stocks","core","cash","other"}, "after": {...}},     # 各自占總資產的比例，四項相加為 1
 "actions": [...], "issues": [...]}
```

規則（`bk` 是現在的帳，不帶 `asof`）：

- `core_out` = `next_session[:7] != D[:7]` 時用清單檔的 `core.out_next_month`，否則用 `core.out_same_month`。
- **待賣**：清單檔 `sells` 的每一列，去掉：`lots` 在現在的帳上都已經沒有股數的（進 `done`）、`bk["skips"]` 裡有（`code`, `plan_date == D`）的（進 `skipped`）、現在標成自己管的。股數用現在帳上那些 lot 的股數。
- **待買**：清單檔的 `pending`，加上 `plan_date == D` 的 pick，加上清單檔裡 `auto` 為真、而帳上對（D, code）既沒有 `pick` 也沒有 `unpick` 的候選（暫定清單、或正式清單還沒寫入自動勾選時）。已經有對應 `buy` 的進 `done`。
- 把現在的現金、0050 股數、清單檔的 0050 收盤、`core_in = not core_out`、待賣、待買交給 `settle`（整股模式、清單檔的 `settings`），回傳的成交就是 `items`：`id` 是 `"sell:" + code`、`"buy:" + code`、`"core"`；0050 的 `core_sell`／`core_buy` 的 `action` 是 `sell`／`buy`、`code` 是 `"0050"`。`price` 是清單檔的收盤。
- `allocation.now` 用現在的帳與清單檔的收盤；`after` 是 `items` 全部照估計價成交之後。
- `slots`：`free` = 5 − 現在帳上的個股檔數 − 待買裡還沒持有的檔數（最小 0；清單檔 `cap_reached` 時是 0）；`rebuy_left`／`entry_left` = 清單檔的 `rebuy_slots`／`entry_slots` 減掉已勾選的同類檔數。
- 買進項目的 `basis`／`level`：候選照清單檔那一筆的；`kind` 是 `idea` 的是 `"idea"`／`"點子"`；0050 的項目 `basis` 是 `"rules.core"`（`reason` 是 `trend` 時 `"rules.trend"`、`level` 用清單檔 `core.level`），其餘 `level` 是 `""`。賣出項目照清單檔那一列。
- `can_pick`：`kind` 是 `rebuy`／`entry` 時，代號要在清單檔的候選裡、種類相同、還沒勾、該類還有名額；`kind` 是 `idea` 時，代號要是 `bk["ideas"]` 裡的、帳上沒有持有也沒有待買、`slots.free > 0`、清單檔沒有 `cap_reached`。

- [ ] **Step 1: 寫 `tests/test_daily_view.py`**（清單檔用手寫的 dict，帳用 `ledger.book`，不需要資料庫）

```python
PLAN = {...}   # D = "2026-11-27"：core close 92.4、shares 0、out_same_month False、out_next_month True；
               # sells: 2327 160 股 close 344 lots ["L1"]、2313 130 股 close 184.5 lots ["L2"]；candidates: 1802 entry auto True close 30.0、
               # slots amount 6134.0 free 1 entry_slots 1 rebuy_slots 0；settings = ledger.DEFAULT_SETTINGS

def test_items_follow_the_settlement_order():
    v = view.build(PLAN, bk, "2026-11-30")                 # 同一個月
    assert [i["id"] for i in v["items"]] == ["sell:2313", "sell:2327", "buy:1802", "core"]
    assert v["items"][-1]["action"] == "buy" and v["items"][-1]["reason"] == "proceeds"

def test_new_month_uses_the_month_end_branch():
    v = view.build(PLAN, bk_with_core, "2026-12-01")
    assert v["core_out"] and v["items"][0]["id"] == "core" and v["items"][0]["reason"] == "trend"
    assert all(i["id"] != "core" or i["action"] == "sell" for i in v["items"])      # 空手時不買 0050

def test_recorded_fill_moves_the_item_to_done_and_reprices_the_core_line():
    # 記一筆 sell 2327 160 @340：items 沒有 sell:2327、done 有；core 的金額用帳上的現金重算
def test_skip_hides_the_sale_for_this_plan_only():
    assert "sell:2327" in view.build(PLAN, bk_skip, "2026-11-30")["skipped"]
    assert "sell:2327" in ids(view.build({**PLAN, "date": "2026-11-30"}, bk_skip, "2026-12-01"))   # 隔天的清單又列出
def test_self_managed_sale_is_dropped():
def test_unpick_removes_an_auto_candidate():
def test_allocation_sums_to_one_before_and_after():
def test_core_line_absent_below_min_order():
def test_can_pick_rules():        # 不在候選裡、該類沒有名額、已勾過、idea 在 cap_reached 時，各回一個原因；合格回 None
def test_view_modules_do_not_import_pandas():
    out = subprocess.run([sys.executable, "-c",
        "import sys; import twsig.daily.view, twsig.ledger, twsig.calendar, twsig.extra, twsig.anchor; "
        "print('pandas' in sys.modules, 'numpy' in sys.modules)"], capture_output=True, text=True, env=PYTHONPATH_SRC)
    assert out.stdout.split() == ["False", "False"]
```

（`twsig.anchor` 在 Task 9 才有；這個測試在本 Task 先不含它，Task 9 再把它加進這一行。）

- [ ] **Step 2: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_daily_view.py -q`
Expected: FAIL。

- [ ] **Step 3: 把 `decide`、`fee`、`sell_cost`、`settle` 搬到 `daily/rules_core.py`（`plan.py` 轉匯入），實作 `view.py`**

`twsig/daily/__init__.py` 目前只有一行說明；確認它沒有匯入會帶進 pandas 的模組。

- [ ] **Step 4: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_daily_view.py tests/test_daily_plan_core.py tests/test_plan_parity.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add src/twsig/daily/rules_core.py src/twsig/daily/plan.py src/twsig/daily/view.py tests/test_daily_view.py
git commit -m "View: the open items of a stored plan from the ledger, without market data"
```

---

### Task 8: 通知紀錄的 `day` 行

**Files:**
- Modify: `src/twsig/notifylog.py`、`src/twsig/__main__.py`（`_notify`）
- Test: `tests/test_notifylog_day.py`；`tests/test_notifylog.py` 與 `tests/test_main*.py` 裡數行數的斷言照新行為更新

**Interfaces:**
- Consumes: 既有的 `notifylog.Log`、`locked`、`_id`、`_entry`、`derive`、`market_only`。
- Produces:
  - `notifylog.DAY_KIND = "day"`
  - `notifylog.DayClosed(RuntimeError)`
  - `notifylog.day_entry(state: dict, notices: int, hashes: dict, written_at: str, provisional: "dict | None") -> dict`
    `hashes` 的鍵：`inputs_sha256`、`state_sha256`、`plan_sha256`（值是 64 位十六進位或 `None`）。`provisional` 是 `None`（前一晚沒有暫定清單）或 `{"same": bool}`。
    回傳的通知：`id = _id(date, "day", None)`、`code`／`name`／`market`／`tested` 是 `None`、`level` 是 `""`、`price` 是 `state["market"]["index_close"]`、`detail = {"notices": n, **hashes, "written_at": written_at, "provisional_seen": provisional is not None, "provisional_same": None 或 bool}`。
  - `Log.closed_through -> "str | None"`（最後一個 `day` 行的日期）
  - `Log.append(...)`：新的通知（`id` 不在檔案裡）如果日期 ≤ `closed_through`，丟 `DayClosed`，什麼都不寫。
  - `notifylog.day_lines(path) -> list`（紀錄有問題時丟 `LogDamaged`）
  - `notifylog.missing_days(path, sessions: list) -> list`（`sessions` 裡沒有 `day` 行的日子）
  - `notifylog.line_hash(path, seq: int) -> "str | None"`（第 `seq` 行的 `hash`；超出範圍回 `None`；紀錄有問題時丟 `LogDamaged`）
  - `notifylog.on_time(day_line: dict, next_session: str) -> bool`：`detail["written_at"] < next_session + "T09:00+08:00"`。
- `written_at` 的格式是台北時間 `YYYY-MM-DDTHH:MM+08:00`；它的日期部分必須等於那一行的 `written_on`。

`verify` 新增的檢查：

- `kind == "day"` 的行：`detail` 要有上面七個鍵、型別正確、`written_at` 的日期等於 `written_on`；否則 `line N: malformed day line`。
- 任何一行的日期 ≤ 它前面某個 `day` 行的日期：`line N: dated D, on or before the closed day X (line M)`。

`_notify` 指令的改變：

- 平常：`derive(s)` 的通知後面接一筆 `day_entry`，`hashes` 是輸入檔原始位元組的 SHA-256、`state.dumps(s)` 位元組的 SHA-256、`plan_sha256: None`；`provisional` 傳 `None`。
- `--backfill-from`：每一個交易日的大盤通知後面接那一天的 `day_entry`（三個雜湊都是 `None`），整批 `backfilled=True`。
- 原本「比紀錄最後一行的日期更早就拒絕」的檢查保留；另外把 `DayClosed` 轉成一行拒絕訊息（`the day D is already closed in the log`）。
- 同一天重跑：所有 `id` 都已存在，新增 0 行（和現在相同）。

- [ ] **Step 1: 寫 `tests/test_notifylog_day.py`**

```python
def test_day_entry_shape():
    e = notifylog.day_entry(STATE, 2, {"inputs_sha256": "a" * 64, "state_sha256": "b" * 64, "plan_sha256": None},
                            "2026-12-01T07:00+08:00", {"same": True})
    assert e["kind"] == "day" and e["code"] is None and e["level"] == "" and e["price"] == STATE["market"]["index_close"]
    assert e["detail"] == {"notices": 2, "inputs_sha256": "a" * 64, "state_sha256": "b" * 64, "plan_sha256": None,
                           "written_at": "2026-12-01T07:00+08:00", "provisional_seen": True, "provisional_same": True}

def test_quiet_day_still_gets_a_day_line(tmp_path):          # 沒有任何通知的 state：append 之後檔案一行，kind day，notices 0
def test_closed_day_refuses_new_entries_and_writes_nothing(tmp_path):
    with pytest.raises(notifylog.DayClosed): log.append([late_notice_for_closed_day], written_on="2026-12-02")
    assert path.read_bytes() == before
def test_rerun_of_a_closed_day_adds_nothing(tmp_path):
def test_verify_flags_a_line_dated_on_or_before_a_closed_day(tmp_path):     # 手工組一個鏈正確但順序違規的檔
def test_verify_flags_a_malformed_day_line(tmp_path):
def test_missing_days(tmp_path):
    assert notifylog.missing_days(path, ["2026-11-30", "2026-12-01", "2026-12-02"]) == ["2026-12-01"]
def test_line_hash(tmp_path):                                # 第 1 行、最後一行、超出範圍 None
def test_on_time():
    assert notifylog.on_time({"detail": {"written_at": "2026-12-01T07:00+08:00"}}, "2026-12-01") is True
    assert notifylog.on_time({"detail": {"written_at": "2026-12-01T09:00+08:00"}}, "2026-12-01") is False
def test_notify_command_appends_the_day_line_last(env, tmp_path, monkeypatch):     # 用 test_notifylog.py 既有的指令測試世界
def test_backfill_writes_a_backfilled_day_line_per_session(env, tmp_path, monkeypatch):
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_notifylog_day.py -q`
Expected: FAIL。

- [ ] **Step 3: 實作；更新既有測試裡受影響的行數與輸出斷言**

既有測試如果斷言「安靜的一天新增 0 行」，現在是 1 行（`day`）；逐一改成新的預期，不得刪掉測試。

- [ ] **Step 4: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_notifylog_day.py tests/test_notifylog.py tests/test_main.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add src/twsig/notifylog.py src/twsig/__main__.py tests/test_notifylog_day.py tests/test_notifylog.py tests/test_main.py
git commit -m "Notification log: a closing line per day, so a quiet day differs from a day not run"
```

---

### Task 9: 存檔指紋

**Files:**
- Create: `src/twsig/anchor.py`
- Test: `tests/test_anchor.py`；`tests/test_daily_view.py`（`test_view_modules_do_not_import_pandas` 加上 `twsig.anchor`）

**Interfaces:**
- Consumes: `notifylog.tail`、`notifylog.verify`、`notifylog.line_hash`（Task 8）；`fsutil.append_line`（Task 1）。`notifylog` 只用標準函式庫，所以 `anchor` 也不會帶進 pandas。
- Produces:
  - `anchor.record(log_path, anchor_path, at: str) -> dict`：讀 `notifylog.tail(log_path)`，和指紋檔最後一行的 `count`、`last_hash` 不同時，往指紋檔加一行 `{"at", "count", "last_hash", "last_date"}`（鍵排序的 JSON）；回傳現在的指紋（不論有沒有新增）。紀錄是空的（`count` 0）時不寫。
  - `anchor.check(log_path, anchor_path, expect: "dict | None" = None) -> list`：回傳問題（英文，每個一行）；沒有問題回 `[]`。
  - `anchor.last(anchor_path) -> "dict | None"`

`check` 的規則，依序：

1. `notifylog.verify(log_path)` 的每個問題原樣列出。有任何一個就不再往下檢查。
2. 指紋檔存在但有一行不是合法的 JSON、缺鍵、或 `count` 比上一行小：`anchor line N: ...`。
3. 取指紋檔最後一行 A（沒有指紋檔就跳過）：紀錄的行數 < `A.count` → `the log has N lines, fewer than the M recorded on <A.at>`；`line_hash(log, A.count) != A.last_hash` → `line M of the log no longer has the recorded hash`。
4. `expect`（外殼自己另存的那一份，`{"count", "last_hash"}`）用同樣兩條規則再核對一次，訊息開頭加 `expected: `。

- [ ] **Step 1: 寫 `tests/test_anchor.py`**

```python
def test_record_appends_only_when_the_tail_changed(tmp_path):
def test_check_passes_for_a_grown_log(tmp_path):                 # 記錄後紀錄又多了幾行：沒有問題
def test_check_catches_trailing_lines_removed(tmp_path):
    # 5 行的紀錄記了指紋，砍掉最後 2 行（剩下的鏈仍然完整，notifylog.verify 沒有問題）
    assert anchor.check(log, anc) == ["the log has 3 lines, fewer than the 5 recorded on 2026-12-01T07:00+08:00"]
def test_check_catches_a_full_rewrite(tmp_path):
    # 把紀錄整份重寫成另一條合法的鏈（同樣 5 行、內容不同）
    assert anchor.check(log, anc) == ["line 5 of the log no longer has the recorded hash"]
def test_check_with_expect_catches_a_deleted_anchor_file(tmp_path):
    assert anchor.check(log_cut, missing_anchor, expect={"count": 5, "last_hash": h}) == ["expected: the log has 3 lines, fewer than the 5 recorded"]
def test_check_reports_log_damage_first(tmp_path):
def test_check_flags_a_malformed_or_decreasing_anchor_file(tmp_path):
def test_empty_log_records_nothing(tmp_path):
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_anchor.py -q`
Expected: FAIL。

- [ ] **Step 3: 實作 `anchor.py`**

- [ ] **Step 4: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_anchor.py tests/test_daily_view.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add src/twsig/anchor.py tests/test_anchor.py tests/test_daily_view.py
git commit -m "Anchor: keep the log's count and last hash elsewhere, and check against them"
```

---

### Task 10: 走勢圖資料

**Files:**
- Create: `src/twsig/daily/series.py`
- Test: `tests/test_daily_series.py`

**Interfaces:**
- Consumes: `panel.Panel`、`signals.exitline.ma60`。
- Produces:
  - `series.one(P: Panel, code: str, date: str, sessions: int = 250) -> "dict | None"`：代號不在面板或到 `date` 為止沒有成交回 `None`；否則 `{"code", "market": P.market, "dates": [...], "price": [...], "line": [...]}`，取 `date` 當天與之前共最多 `sessions` 個交易日；`price[i] = adj[i] × close(date) / adj(date)`、`line[i] = ma60[i] × close(date) / adj(date)`（和每日狀態 `exit.line` 同一種換算）；沒有值的位置是 `None`。
  - `series.bundle(panels: dict, codes: list, date: str) -> dict`：`panels` 是 `{"twse": P, "tpex": P 或缺}`；每個代號用它出現的第一個面板（先 `twse`）；回傳 `{"date": date, "series": {code: one(...) 的結果}}`，查不到的代號不列。
- 換過市場的股票這一版只畫現在市場的那一段（不經過 `join`）；這一點寫進 Task 12 的文件。

- [ ] **Step 1: 寫 `tests/test_daily_series.py`**

```python
def test_last_point_is_todays_close_and_line_matches_the_state_exit_line(desk):
    s = series.one(P, "1101", d)
    assert s["price"][-1] == pytest.approx(close_today) and s["dates"][-1] == d
    assert s["line"][-1] == pytest.approx(state_entry["exit"]["line"])
def test_scaling_survives_an_ex_dividend_day(desk):     # 除息日前後 price 的比等於還原報酬，不是原始收盤的比
def test_window_length_and_leading_nones(desk):         # sessions=30：長度 30；上市未滿 60 日的股票 line 前段是 None
def test_unknown_code_is_none(desk):
def test_bundle_prefers_the_listed_panel_and_skips_unknown_codes(desk):
def test_no_lookahead(desk):
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_daily_series.py -q`
Expected: FAIL。

- [ ] **Step 3: 實作 `series.py`**

- [ ] **Step 4: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_daily_series.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add src/twsig/daily/series.py tests/test_daily_series.py
git commit -m "Chart series: price and the 60-day line in today's price terms"
```

---

### Task 11: 每日執行

**Files:**
- Create: `src/twsig/daily/run.py`
- Test: `tests/test_daily_run.py`

**Interfaces:**
- Consumes: `ledger.read`／`book`／`inputs`／`append`（Task 1）；`state.build(..., load=)`、`state.dumps`（Task 5）；`candidates.build`／`actions_on`、`plan.build`／`dumps`（Task 6）；`view.build`（Task 7）；`notifylog.locked`／`derive`／`market_only`／`day_entry`（Task 8）；`anchor.check`／`record`（Task 9）；`series.bundle`（Task 10）；`calendar.closed_days`／`next_session`、`extra.closes`（Task 4）；`state.market_states`、`rules.load`、`fsutil.write_atomic`。
- Produces:
  - `run.FINAL_HOUR = 7`
  - `run.run(home: Path, anchor_path: Path, now: datetime.datetime, do_update: bool = True, updater=None) -> dict`：`now` 必須帶時區；`updater` 是 `() -> dict`（預設呼叫 `update.run` 更新兩個市場，回傳 `{"twse": "ok"｜"failed", "tpex": "ok"｜"failed"}`，一個失敗另一個照做）。回傳狀態（同時寫進 `<home>/status.json`）。
  - `run.current(home: Path) -> "dict | None"`：`{"date", "kind": "final"｜"provisional", "dir": Path}`，取 `days/` 裡日期最大的那一天，那天有正式的就用正式的。

`run` 的流程：

1. 取 `<home>/.lock` 的獨占鎖（`flock`，不等待）。拿不到：回傳 `{"ok": False, "problems": ["another run is in progress"], ...}`，什麼都不做、不寫 `status.json`。
2. `anchor.check(log, anchor_path)` 有問題：`problems` 記下，**不寫紀錄、不寫任何正式的檔**，直接跳到第 6 步（暫定清單照做，讓使用者仍然有清單可看）。
3. `do_update` 為真時執行 `updater()`，結果記進狀態。失敗不中斷。
4. 帳本是空的（沒有事件）：狀態 `{"ok": True, "ledger": "empty"}`，結束。帳本讀取失敗（`LedgerError`）：`problems` 記下每個問題，結束。
5. **正式**：令 `C` = 上市資料庫的 `complete_through`、`L0` = 帳本的 `start`、`R` = 規則檔的 `decided_on`、`X` = 紀錄的 `closed_through`。要處理的日子是上市資料庫 `px` 的交易日 S，`max(R, X 的下一天) <= S <= C`，由舊到新，而且**只處理 `now`（台北時間）已經到了 S 的隔天 07:00 之後的 S**。
   - `S < L0`（軟體上線前）：這些日子合成一批，用 `state.market_states` 取大盤部分，寫大盤通知與每天一筆 `day_entry`（雜湊都是 `None`），`backfilled=True`。
   - `S >= L0`：`bk = ledger.book(events, asof=S)`；`inp = ledger.inputs(bk)`；`st = state.build(S, 補上預設值的 inp, rules_path, load=memo)`。`st["final"]` 為假：`problems` 記下（照 `__main__._not_final_why` 的說法指出哪個資料庫落後），停止處理更後面的日子。否則算 `cands`（用同一個 `memo` 載入的上市面板，`watch` 是待買與點子的代號；`cands["actions"]` 用 `candidates.actions_on` 查帳上代號在 S 當天的事件）、`extra_closes`（其他資產的 key）、`plan`、`ranking`（`cands["ranking"]`）、`series`（持股、已賣出、點子、候選、待買的代號），用 `fsutil.write_atomic` 寫進 `days/S/`（`inputs.json`、`state.json`、`plan.json`、`ranking.json`、`series.json`；已經存在而內容不同時，不覆寫，`problems` 記一行 `days/S/<file> differs from the stored one`，這一天不寫紀錄）。然後在紀錄的鎖裡 `append(derive(st) + [day_entry(st, n, 三個檔的雜湊, written_at, provisional)])`，`provisional` 是 `None`（`days/S/provisional/plan.json` 不存在）或 `{"same": 兩份清單去掉 "final"、"provisional"、"data_through" 三個鍵後相等}`。
   - 最新的那一個 S：把清單檔裡 `auto` 為真、帳上對（S, code）沒有 `pick` 也沒有 `unpick` 的候選，各寫一筆 `pick`（`by: "auto"`、`amount` 是 `slots.amount`、`date` 是 `now` 的台北日期）。較早補算的日子不寫。
   - 全部做完後 `anchor.record(log, anchor_path, written_at)`。
6. **暫定**（還沒寫進紀錄的清單）：令 `P` = 上市資料庫 `px` 的最大日期。`days/P/plan.json` 不存在時：用 `asof=P` 的帳、`state.build(P, ...)`（`P > C` 時加 `provisional=True`；`P <= C` 時不加，照正式的算法算但不寫紀錄）產生同一組五個檔，寫進 `days/P/provisional/`（可以覆寫）。這包含三種情況：當天晚上資料還不算完整、資料完整了但還沒到隔天 07:00、以及 `P` 早於規則檔決定日（永遠不會寫進紀錄，第一次設定時的第一張清單就是這種）。`status` 與 `run.current` 裡的 `kind: "provisional"` 指的就是「還沒寫進紀錄」。
7. 狀態（寫進 `status.json`，並回傳）：

```
{"ok": bool, "ran_at": written_at, "update": {...} 或 None, "ledger": "ok"｜"empty"｜"damaged",
 "data_through": {"twse", "tpex"},
 "final": {"dates": [這次寫成正式的日子], "lines": 新增的行數},
 "provisional": {"date": P} 或 None,
 "current": {"date", "kind"} 或 None,
 "changed_from_provisional": None 或 bool,          # 最新那個正式日的 provisional.same 的相反
 "open_items": view.build(...)["items"] 的筆數（current 那一份清單，下一個開盤日用 calendar），沒有清單時 0,
 "next_session": ...,
 "problems": [...]}
```

`memo` 是以（資料庫路徑, `asof`, `provisional`）為鍵的載入快取，只在這一次 `run` 裡有效，最多留 3 個面板。`written_at` 由 `now` 換成台北時間得到。

- [ ] **Step 1: 寫 `tests/test_daily_run.py`**（用 `desk_helpers.make_desk_world`；`updater` 傳假的；`now` 用固定的台北時間）

```python
def at(day, hhmm): ...     # 台北時間的 datetime

def test_first_final_run_writes_files_log_anchor_and_auto_picks(desk, tmp_path):
    st = run.run(home, anc, at(next_day(D), "07:00"), updater=ok)
    assert st["ok"] and st["final"]["dates"] == [D] and st["current"] == {"date": D, "kind": "final"}
    assert sorted(p.name for p in (home / "days" / D).iterdir() if p.is_file()) == ["inputs.json", "plan.json", "ranking.json", "series.json", "state.json"]
    last = json.loads((home / "log/notify.jsonl").read_text().splitlines()[-1])
    assert last["kind"] == "day" and last["detail"]["plan_sha256"] == sha256((home / "days" / D / "plan.json").read_bytes())
    assert anchor.last(anc)["count"] == st["final"]["lines"]
    assert [e for e in ledger.read(home / "ledger.jsonl") if e["type"] == "pick" and e["by"] == "auto"]     # D 那天有可自動勾選的候選

def test_evening_run_is_provisional_only(desk, tmp_path):
    # 資料庫：px 有 D+1 的列，但 complete_through 還是 D；now = D+1 21:30
    st = run.run(home, anc, at(D1, "21:30"), updater=ok)
    assert st["provisional"] == {"date": D1} and st["current"] == {"date": D1, "kind": "provisional"}
    assert (home / "days" / D1 / "provisional" / "plan.json").exists() and not (home / "days" / D1 / "plan.json").exists()
    assert no_day_line_for(D1)

# Review Focus 5
def test_a_run_before_seven_does_not_finalise_yesterday(desk, tmp_path):
    # complete_through 已經是 D1；now = D1 的隔天 01:00
    st = run.run(home, anc, at(next_day(D1), "01:00"), updater=ok)
    assert D1 not in st["final"]["dates"] and st["current"] == {"date": D1, "kind": "provisional"}
    st = run.run(home, anc, at(next_day(D1), "07:00"), updater=ok)
    assert st["final"]["dates"] == [D1] and st["changed_from_provisional"] is False

def test_changed_from_provisional_is_reported(desk, tmp_path):       # 暫定之後往帳本加一筆 D1 當天的賣出，再跑正式：True，day 行 provisional_same False
def test_catch_up_runs_each_missed_day_in_order_with_that_days_book(desk, tmp_path):
    # 三天沒跑、中間那天有一筆買進：三個 day 行依序；每天 inputs.json 的 holdings 是那一天的
def test_days_before_the_ledger_start_are_backfilled_market_only(desk, tmp_path):
def test_otc_lag_stops_at_the_first_non_final_day_and_says_which_database(desk, tmp_path):
def test_anchor_problem_blocks_the_log_but_still_gives_a_provisional_list(desk, tmp_path):
    # 先跑一次正式，砍掉紀錄最後一行，再跑
    assert not st["ok"] and any("fewer than" in p for p in st["problems"]) and log_bytes_unchanged
def test_damaged_ledger_is_reported_and_nothing_is_written(desk, tmp_path):
def test_update_failure_is_reported_and_the_run_continues(desk, tmp_path):
def test_rerun_is_idempotent(desk, tmp_path):                        # 同樣的 now 再跑一次：紀錄、帳本、days/ 的位元組都相同
def test_stored_final_file_is_never_overwritten(desk, tmp_path):

# Review Focus 4
def test_second_run_while_locked_does_nothing(desk, tmp_path):
    fd = os.open(home / ".lock", os.O_RDWR | os.O_CREAT); fcntl.flock(fd, fcntl.LOCK_EX)
    st = run.run(home, anc, at(next_day(D), "07:00"), updater=boom)     # boom 被呼叫就失敗
    assert st["ok"] is False and st["problems"] == ["another run is in progress"]
    assert not (home / "log").exists() and ledger_bytes_unchanged

def test_status_file_matches_the_return_value(desk, tmp_path):
def test_empty_ledger_does_nothing_but_update(desk, tmp_path):
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_daily_run.py -q`
Expected: FAIL。

- [ ] **Step 3: 實作 `run.py`**

- [ ] **Step 4: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_daily_run.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add src/twsig/daily/run.py tests/test_daily_run.py
git commit -m "Daily run: catch up, finalise after 07:00, provisional list, log, anchor, status"
```

---

### Task 12: 指令與文件

**Files:**
- Modify: `src/twsig/__main__.py`
- Create: `docs/操作清單格式.md`
- Modify: `docs/每日狀態格式.md`, `docs/指令說明.md`
- Test: `tests/test_main_desk.py`

**Interfaces:**
- Consumes: Task 1–11 的全部。
- Produces（指令，全部印 JSON 到 stdout，問題印到 stderr、一行一個）：
  - `python -m twsig daily --home DIR --anchor PATH [--no-update]`：印 `run.run` 的狀態；`ok` 為真結束碼 0，否則 1。
  - `python -m twsig view --home DIR`：印 `view.build(現在那一份清單, ledger.book(全部事件), calendar.next_session(清單日, 休市日))`；沒有清單時印 `null`、結束碼 1。
  - `python -m twsig ledger add --home DIR --event JSON`：`at` 用現在的台北時間。`pick` 事件先用 `view.can_pick` 檢查（對現在那一份清單），而且 `amount` 必須等於清單檔的 `slots.amount`；不合格拒絕。成功印寫入的那一行。
  - `python -m twsig ledger book --home DIR [--asof D]`：印帳。
  - `python -m twsig ledger draw --home DIR --kind entry|rebuy`：對現在那一份清單裡該類、還沒勾的候選，依代號排序後用 `numpy.random.default_rng()`（不給種子）`choice(n, k, replace=False)` 抽出剩下的名額，各寫一筆 `pick`（`by: "draw"`），印寫入的行。沒有名額或沒有候選：拒絕。
  - `python -m twsig anchor check --home DIR --anchor PATH [--count N --hash H]`：印 `{"problems": [...], "last": anchor.last(...)}`；有問題結束碼 1。
- `__main__.py` 開頭的 `from . import config, db, update` 改成只匯入 `config`；`db`、`update` 在用到的函式裡匯入。`view`、`ledger add`、`ledger book`、`anchor check` 四個指令執行後 `pandas`、`numpy` 都不在 `sys.modules`（`ledger draw` 例外，它用 numpy 抽籤）。

文件：

- **`docs/操作清單格式.md`**（新，白話繁體中文，比照 `docs/每日狀態格式.md` 的寫法：每個檔一節、每個欄位一列表格）：使用者資料夾的結構；帳本的事件（Task 1 的表）；清單檔（Task 6）；畫面用的清單（Task 7）；狀態檔（Task 11）；每一項的依據與等級（設計第六節「每一項的依據」那張表，並照抄「新候選要特別照實寫」那一段的意思）；暫定與正式、07:00 的規則；和回測不一樣的地方（設計第六節那幾點）；已知的限制：晚補記的買進可能沒有對應的 `exit` 通知、換過市場的股票走勢圖只有現在市場那一段、`px_extra` 只從這次改動之後才有資料。
- **`docs/每日狀態格式.md`**：`stocks[]` 加 `joined_from`；`moved_market` 那一列改寫成「兩段接不起來時才出現」並說明接合的條件；第六節加 `day` 行（欄位、`verify` 的兩條新檢查、「準時」的定義、已結束的日子不能再寫）；第六節開頭的指令說明改成 `notify` 每次都寫 `day` 行；第 3.2 節「某一天沒有執行」改寫：現在看得出來，補跑由 `daily` 依那一天的帳處理；**第五節照設計第十三節改寫**：「這不是投資建議」與「主要判定沒有通過」不放在畫面上（寫明是使用者 2026-11-28 的決定，事實仍寫在 `reports/回測報告.md` 與設計文件），其餘但書放在哪裡照那張表。
- **`docs/指令說明.md`**：「每天要做的事」改成一個指令 `daily`；新增 `daily`、`view`、`ledger`、`anchor` 的說明與執行時間；`notify` 的說明補上 `day` 行。

- [ ] **Step 1: 寫 `tests/test_main_desk.py`**

```python
def test_daily_command_prints_the_status_and_exit_code(desk, tmp_path, monkeypatch, capsys):
def test_view_command_prints_the_current_view(desk, tmp_path, capsys):
def test_view_without_any_plan_prints_null_and_fails(tmp_path, capsys):
def test_ledger_add_and_book_roundtrip(tmp_path, capsys):
def test_ledger_add_refuses_a_bad_event_and_prints_each_problem(tmp_path, capsys):
def test_pick_is_checked_against_the_current_plan(desk, tmp_path, capsys):
    # 不在候選裡的代號、amount 不等於 slots.amount：都拒絕，帳本位元組不變
def test_draw_picks_exactly_the_remaining_slots(desk, tmp_path, capsys):
def test_anchor_check_command_with_expected_values(desk, tmp_path, capsys):
def test_fast_commands_do_not_import_pandas(desk, tmp_path):
    for argv in (["view", "--home", H], ["ledger", "book", "--home", H], ["anchor", "check", "--home", H, "--anchor", A]):
        code = "import sys; from twsig.__main__ import main; main(%r); print('PANDAS' if 'pandas' in sys.modules or 'numpy' in sys.modules else 'CLEAN', file=sys.stderr)" % argv
        assert "CLEAN" in subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=PYTHONPATH_SRC).stderr
def test_existing_commands_still_work_after_the_lazy_imports(monkeypatch):     # update / check 的既有測試照跑即可；這裡只測 main(["update", "--market", "twse"]) 走到假的 update.run
def test_docs_mention_every_new_command_and_field():
    text = Path("docs/指令說明.md").read_text(encoding="utf-8")
    assert all(w in text for w in ("twsig daily", "twsig view", "twsig ledger", "twsig anchor"))
    fmt = Path("docs/操作清單格式.md").read_text(encoding="utf-8")
    assert all(w in fmt for w in ("ledger.jsonl", "plan.json", "status.json", "回測替代品", "out_next_month", "provisional"))
    st = Path("docs/每日狀態格式.md").read_text(encoding="utf-8")
    assert "joined_from" in st and "written_at" in st
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `.venv/bin/pytest tests/test_main_desk.py -q`
Expected: FAIL。

- [ ] **Step 3: 實作指令，寫三份文件**

- [ ] **Step 4: 跑測試確認通過，再跑全部**

Run: `.venv/bin/pytest tests/test_main_desk.py -q && .venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add src/twsig/__main__.py docs/操作清單格式.md docs/每日狀態格式.md docs/指令說明.md tests/test_main_desk.py
git commit -m "Commands daily, view, ledger, anchor; format and command documents"
```

---

### Task 13: 用真實資料驗收

**Files:**
- Test: `tests/test_desk_seed.py`
- Modify: `docs/2026-11-28-Mac桌面軟體-design.md`（只在最後加一節「第一份實作計畫執行時的裁定」，列出執行中做的決定與代價；沒有就寫「沒有」）

**Interfaces:**
- Consumes: 全部；`data/tw.db`、`data/tpex.db`（只讀）。
- Produces: 驗收紀錄（寫在這個 Task 的報告裡）。

這個 Task 不改任何產品程式。發現問題時回到負責的 Task 修（先補一個會失敗的測試），再回來重跑。

- [ ] **Step 1: 寫 `tests/test_desk_seed.py`**（全部標 `@pytest.mark.seed`，資料庫不存在時略過，寫法照 `tests/test_daily_state.py` 第 376–385 行）

```python
@pytest.fixture(scope="module")
def real_market():
    P = panel.load_panel(config.TWSE_DB, asof=spec.ASOF)
    return market.build(P, report.full_index(config.TWSE_DB, spec.ASOF))      # 和 `backtest` 指令建 Market 的方式相同

@pytest.mark.parametrize("cfg", [
    engine.Config(share=0.2, exit_rule="MA60", rebuy=True, trend=True, seed=0),     # 主要判定的組合
    engine.Config(share=0.4, exit_rule="MA60", rebuy=True, trend=False, seed=0),
])
def test_following_the_list_reproduces_the_registered_backtest(real_market, cfg):
    a, b = engine.simulate(real_market, cfg), replay.follow(real_market, cfg)
    np.testing.assert_allclose(b["value"], a.value, rtol=1e-9, atol=0)
    assert b["counts"] == {k: a.counts[k] for k in ("buys", "sells", "halts")}

def test_first_plan_for_the_users_holdings(tmp_path):
    """Design section 四: holdings as of the close of 2026-11-27."""
    # 帳本：date 2026-11-27 的 open 六筆（一個範例帳戶：2327 100 股 cost 344、2313 100 @184.5、2330 10 @2180、2449 100 @184、2348 5 @52.4、1432 2 @13.55，
    # buy_date 都是 null）、cash +30000、other key "00646" shares null value 10000；settings 預設
    st = state.build("2026-11-27", inputs, config.RULES_DIR / "rules.json")
    p = plan.build(st, bk, cands, {}, rules)
    assert sorted(s["code"] for s in p["sells"]) == ["1432", "2313", "2327", "2330", "2348", "2449"]
    assert all(s["breached_at_entry"] for s in p["sells"])
    assert {s["code"] for s in p["sells"] if not s["tested"]} == {"1432", "2348"}
    assert p["slots"]["cap_reached"] and p["candidates"] == []
    assert p["totals"]["total"] == pytest.approx(133339, abs=5)
    v = view.build(p, bk, "2026-11-30")
    core = [i for i in v["items"] if i["id"] == "core"][0]
    assert core["action"] == "buy" and 120000 < core["amount"] < 124000
    assert v["allocation"]["after"]["stocks"] == 0 and v["allocation"]["after"]["other"] == pytest.approx(10000 / 133339, abs=0.01)

def test_candidates_and_ranking_come_from_the_listed_database_only():
    c = candidates.build(P_twse, "2026-11-27", names)
    assert c["entry"] == [] and len(c["ranking"]) == 496          # 2026-11-27 沒有新候選；範圍內有比值的是 496 檔
```

（最後兩個數字是設計階段用同一份資料算出來的：2026-11-27 範圍內 496 檔、其中營收不低於前 12 個月最高的 123 檔、當天沒有新候選。如果資料庫之後更新過使數字不同，先確認原因再改預期，並寫進報告。）

- [ ] **Step 2: 跑真實資料的測試**

Run: `.venv/bin/pytest tests/test_desk_seed.py -q -m seed`
Expected: 全部 PASS。對不上時照 Task 3 Step 3 的原則找原因。

- [ ] **Step 3: 確認研究沒有被動到**

Run: `.venv/bin/python -m twsig research; git status --short registrations reports rules`
Expected: `research` 最後一行回報全部一致、結束碼 0；`git status` 對這三個資料夾沒有任何輸出（`reports/資料驗收.md` 不會被 `research` 改寫；如果有任何一個檔被改，停下來回報）。

- [ ] **Step 4: 實際跑一次每日執行（暫存資料夾，不下載）**

```bash
H=$(mktemp -d); A=$(mktemp -d)/anchor.jsonl
# 用 `python -m twsig ledger add` 逐筆寫入 Step 1 那一組帳本事件
time .venv/bin/python -m twsig daily --home "$H" --anchor "$A" --no-update
time .venv/bin/python -m twsig view --home "$H"
.venv/bin/python -m twsig anchor check --home "$H" --anchor "$A"
```

Expected: `daily` 在 3 分鐘內結束、`ok` 為真、`final.dates` 包含資料完整到的每一個 2026-11-28 以後的交易日（目前資料完整到 2026-11-27、規則檔決定日是 2026-11-28，所以這裡預期是空的清單加上 2026-11-27 的暫定清單；照實記下看到的）；`view` 在 1 秒內結束；`anchor check` 沒有問題。把三個指令的輸出與時間寫進報告。做完刪掉兩個暫存資料夾。

- [ ] **Step 5: 全部測試、凍結檔案、上櫃資料的最後檢查**

Run: `.venv/bin/pytest -q && git status --short registrations reports/回測結果.json reports/上櫃檢驗結果.json rules && grep -rn "TPEX_DB\|tpex" src/twsig/daily/candidates.py src/twsig/daily/replay.py src/twsig/daily/plan.py src/twsig/daily/rules_core.py`
Expected: 測試全部 PASS；`git status` 沒有輸出；`grep` 除了 `candidates.build` 拒絕上櫃面板的那一行與 `actions_on` 讀 `actions` 表之外沒有其他結果。

- [ ] **Step 6: 在設計文件最後加「第一份實作計畫執行時的裁定」，Commit**

```bash
git add tests/test_desk_seed.py docs/2026-11-28-Mac桌面軟體-design.md
git commit -m "Acceptance on real data: list-following equals the registered backtest; first plan for the user's holdings"
```

---

## 專案一延後項目的處理（設計第九節第 5 點）

- 重複的 `_publish`／`_fsync_dir`：Task 1 合併到 `fsutil.py`。
- 「紀錄分不出安靜的一天和沒跑的一天」：Task 8。
- 換市場接合：Task 5。
- 直接讀已提交的結果檔與規則檔的測試：不改。它們的作用正是看住那幾個凍結的檔案。
- `progress.md` 裡其餘標 `minor (deferred)` 的項目：這份計畫不處理，因為都不影響清單的正確性；清單留在 `.superpowers/sdd/2026-11-27-twsig-backtest-and-daily-state/progress.md`，等兩份計畫都做完再決定要不要另開一輪。兩個計畫工作區在那之前不刪。
