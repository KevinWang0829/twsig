# twsig 桌面軟體：六個頁面 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 做出軟體的六個頁面（今天、持股、候選、點子、成績單、設定）與第一次設定的流程，由 `twsig serve --web app/web` 提供；使用者在瀏覽器裡就能看清單、記成交、勾選候選、對帳。

**Architecture:** 純靜態檔，放在 `app/web/`：HTML、CSS、瀏覽器原生的 JavaScript 模組，不用框架、不用打包步驟、執行時不連任何外部網址。每一頁分兩層：`model/<頁>.js` 是純函式，把端點的回傳變成「畫面要顯示的東西」（文字、數字都已排好）；`pages/<頁>.js` 只把它畫成 DOM、接按鈕。規則與帳務一行都不在頁面裡：頁面只呼叫 `docs/本機介面.md` 的端點。

**Tech Stack:** HTML／CSS／ES modules（瀏覽器原生）；Node 22 內建的測試工具（`node --test`，不裝任何套件）測純函式；pytest 測靜態檔、事件與示範資料；Geist 字體與 Reicon 圖示放進專案（下載需使用者同意，見 Task 1）。

**Spec:** `docs/2026-11-28-Mac桌面軟體-design.md`（第四、五、十二、十三、十四、十五節）與 `docs/本機介面.md`（頁面唯一的資料來源；它指到 `docs/操作清單格式.md`、`docs/每日狀態格式.md` 的章節）。

## Global Constraints

- 頁面只透過 `docs/本機介面.md` 列的端點讀寫；不讀檔、不開資料庫、不算任何規則、不自己估價或補價格。端點回傳的 `problems` 照原文顯示，不用它判斷流程。
- **這個工具不下單。** 任何文字都不能寫得像軟體會替使用者下單或已經下單。
- **「回測未通過」「不是投資建議」這兩句話不出現在 `app/web/` 的任何檔案裡**（使用者的決定，設計第十三、十四節）。規則的數字（包括 `main.passed` 對應的那兩欄門檻有沒有達到）當成資料顯示。
- 但書只放在設計第十三節那張表指定的位置，文字的數字一律從端點來（`GET /api/rules`、`view.shaken_out_share`），不寫死。其餘地方不放任何說明文字、副標、標語。
- 外觀（設計第五節，`clean-frontend`）：背景 `#000000`；主要文字 `#EDEDED`、次要文字 `#8C8C8C`、滑過的列 `#141414`；買進 `#FF453A`、賣出 `#32D74B`，沒有其他顏色；主要按鈕白底（`#EDEDED`）黑字。字體 Geist（中文退到 `PingFang TC`）；字級只有 18／16／14；所有間距是 4px 的倍數；圓角 8 到 40px；不做盒中盒、不加分隔線、不用漸層與陰影（浮在上面的對話框可以有一層柔和的陰影）；圖示 18px、線寬 1.5、放在 24×24 的透明框裡；次要操作在滑過或鍵盤聚焦那一列時才出現（`:hover` 與 `:focus-within`，包在 `@media (hover: hover)` 裡）。
- 紅色只用在「買進」、綠色只用在「賣出」（含持股表裡今天跌破的那一格、走勢圖的買賣點）。報酬的正負不上色，用正負號；負號用 `−`（U+2212）。
- 沒有值（`null`）一律顯示 `—`，不能顯示成 0、`NaN`、`null`、`undefined`，也不算進任何平均或次數。
- 安全：資料一律用 `textContent`／DOM 節點放進頁面；`innerHTML`、`insertAdjacentHTML`、`document.write`、`eval`、`new Function` 不得出現在 `app/web/js/`（唯一例外是 `js/ui/icon.js` 放專案內建的圖示字串）。`index.html` 帶 `<meta http-equiv="Content-Security-Policy" content="default-src 'self'; base-uri 'none'; form-action 'none'">`；沒有行內的 `<script>`、`style=""` 屬性。
- 執行時不連外：`app/web/` 的任何檔案裡不得有 `http://`、`https://`、`//` 開頭的資源網址。
- 不改：`registrations/`、`rules/`、`reports/`、`src/twsig/backtest/{spec,engine,market}.py`、`src/twsig/signals`、`src/twsig/studies`、`src/twsig/panel.py`、`tests/test_plan_parity.py`、`daily/plan.py` 的 `decide`／`settle`／`free_slots`。不執行 `python -m twsig update`、`otc-verify`、`finalize-rules`、`backtest`；`research` 只在 Task 12 執行一次。`data/*.db` 只讀。
- 這份計畫只改 `src/` 一個地方：Task 2 在 `GET /api/setup` 的回傳加 `today`（伺服器的台北日期）。頁面的「今天」一律用它，不用瀏覽器的時鐘（時區或時鐘不準時，事件的日期才不會被伺服器當成未來而拒絕）。其他頁面需要而端點沒有的東西：停下來回報 NEEDS_CONTEXT，由控制者裁定（補端點要先有會失敗的測試，並同步 `docs/本機介面.md`）。
- 畫面上的中文（包括帶數字的句子）只寫在 `app/web/js/text.js`：固定的字是字串，帶數字的是函式（例如 `T.costLine(成本)`）。`model/`、`pages/`、`ui/` 裡不寫中文字。下面各 Task 寫出的句子是「畫面上要出現的樣子」，實作時放進 `text.js`。
- 每個 Task 結束時 `.venv/bin/pytest -q` 全過（它會順便跑 Node 的測試）。
- 不合併、不推送；安裝排程、通知、視窗外殼是下一份計畫的事。

## 執行時的畫面檢查（控制者做）

子代理人寫程式、跑測試；**實際開啟畫面**由控制者做，因為要用瀏覽器工具。每個有畫面的 Task（4 到 11）審查之前：

1. `.venv/bin/python tests/web_demo.py --scenario <情境>` 起示範伺服器（Task 2），在瀏覽器面板打開它印的網址。
2. 桌面寬度與 800px 寬各截一張圖；執行 `~/.claude/skills/clean-frontend/scripts/audit.js`；滑過一列、用 Tab 走到它、打開每個對話框各再跑一次。
3. 把截圖看到的問題與檢查腳本的候選清單寫進 `<workspace>/task-N-render.md`，連同差異檔一起交給審查者；要修的進修正回合。

## Review Focus

1. **寫入做到一半失敗**（`500`，或網路斷）：頁面不能假設成功或失敗，要重新讀帳本再顯示。→ Task 3 `test_a_500_makes_the_caller_reload`，Task 6 `test_a_failed_row_stops_the_batch_and_reloads`。
2. **連按兩次送出**：同一筆成交不能記兩次。→ Task 4 `a second call while the first is pending runs once`（`guard`），Task 6 `submit is ignored while a post is pending`。
3. **對話框開著的時候清單換了**（每日執行剛跑完、清單日變了）：送出被拒絕時顯示原因並重新載入，不留著舊清單。→ Task 6 `test_a_refused_fill_shows_the_problem_and_reloads_the_list`。
4. **`null` 被畫成 0 或 `NaN%`**：→ Task 3 的格式測試，Task 4 起每一頁的 `test_no_model_text_is_nan_or_null`（對每個示範情境）。
5. **使用者輸入的數字**：千分位逗號、全形數字、空白、負數、多個小數點。→ Task 3 `test_parse_number`；不合的欄位不送出、在那一格標出。

## 檔案結構

```
DESIGN.md                      clean-frontend 的規格加上本專案的深色調整
app/package.json               {"private": true, "type": "module"}（沒有任何相依套件）
app/web/index.html             外框：左側導覽、主區、對話框的位置
app/web/css/tokens.css         顏色、間距、圓角、字級的變數與 @font-face
app/web/css/app.css            版面與元件
app/web/vendor/geist/          字體檔與授權
app/web/js/app.js              啟動、路由（#/today 等）、重新載入
app/web/js/api.js              get／post、每日執行的輪詢
app/web/js/format.js           數字、日期、輸入的解析
app/web/js/text.js             畫面上所有固定的中文字
app/web/js/model/events.js     每一種帳本事件怎麼組
app/web/js/model/{header,today,fills,holdings,candidates,ideas,scorecard,settings,setup}.js
app/web/js/pages/{today,holdings,candidates,ideas,scorecard,settings,setup}.js
app/web/js/ui/{dom,icon,dialog,chart}.js
app/tools/vendor.mjs           把字體與用到的圖示放進專案（只在更新時執行）
app/tests/*.test.js            Node 測試（純函式）
app/tests/fixtures/<情境>.json  每個示範情境各端點的回傳（由引擎產生，不手寫）
tests/web_demo.py              示範情境與示範伺服器
tests/test_web_static.py       靜態檔、樣式規則、禁用字句、端點名稱
tests/test_web_demo.py         每個情境確實有它該有的狀況；fixtures 沒有走樣
tests/test_web_unit.py         跑 Node 測試
tests/test_web_events.py       頁面組出來的每一種事件，真的伺服器都接受
```

共同的介面（各 Task 都照這個）：

- 每一頁的 model：`export const endpoints: string[]`、`export function build(data, ctx) -> vm`。`data` 是 `{端點路徑: 回傳值}`（`400` 的端點值是 `null`，問題放在 `data.problems[路徑]`）；`ctx` 是 `{today: "YYYY-MM-DD"}`（`GET /api/setup` 的 `today`）。`vm` 是普通物件，裡面要顯示的文字都已經是字串。model 不碰 DOM，Node 可以直接 `import`。
- 每一頁的 page：`export function render(root, vm, app)`。`app` 是 `{act(event) -> Promise<Result>, post(path, body), reload(), go(hash), dialog(spec)}`。
- `Result`：`{ok, status, data, problems: string[], written: object[]}`。

---

### Task 1: 地基：設計規格、字體與圖示、樣式變數、外框、靜態檔測試

**Files:**
- Create: `DESIGN.md`、`app/package.json`、`app/tools/vendor.mjs`、`app/web/index.html`、`app/web/css/tokens.css`、`app/web/css/app.css`、`app/web/vendor/geist/*`、`app/web/js/ui/dom.js`、`app/web/js/ui/icon.js`、`app/web/js/text.js`、`app/web/js/app.js`（先只畫外框）
- Test: `tests/test_web_static.py`、`tests/test_web_unit.py`、`app/tests/dom.test.js`

**Interfaces:**
- Produces:
  - `dom.js`：`h(tag, attrs, ...children) -> Element`（`attrs` 的 `class`、`aria-*`、`data-*`、`on<事件>`；children 是節點或字串，字串一律變成文字節點）、`clear(el)`、`text(value) -> string`（`null`／`undefined` 給 `"—"`）。
  - `icon.js`：`icon(name) -> Element`（`<span class="icon">` 包一個 18px 的 SVG；名字不在內建清單裡就丟錯）、`ICONS: string[]`。內建：`close`、`refresh`、`plus`、`check`、`more`、`chevron-right`、`alert`（Reicon 裡實際的名字由實作者在套件裡查證，查不到的換成最接近的並寫在報告）。
  - `text.js`：`export const T = {...}`，畫面上每一個固定的中文字都從這裡拿。
  - `tokens.css` 的變數：`--bg #000000`、`--text #EDEDED`、`--text-secondary #8C8C8C`、`--hover #141414`、`--buy #FF453A`、`--sell #32D74B`、`--space-1` 4px、`-2` 8、`-3` 12、`-4` 16、`-6` 24、`-8` 32、`-12` 48、`-16` 64、`-24` 96、`--radius-s` 8、`-m` 16、`-l` 24、`-xl` 40。
  - 外框：`<nav>` 六個連結（今天、持股、候選、點子、成績單、設定，`href="#/today"` 等，現在那一頁 `aria-current="page"`）、`<header id="top">`、`<main id="page">`、`<div id="dialog-root">`。版面照 `.superpowers/brainstorm/73757-1795853614/content/list-v3.html`（使用者看過並同意的示意圖；資料夾不在版本控制裡，以設計第五節的文字為準）：左欄 152px、內容最寬 1200px、主區上邊距 48px。視窗 800px 寬時不能出現橫向捲軸。

**下載（需要使用者同意；控制者在開工前確認）：** `app/tools/vendor.mjs` 在暫存資料夾執行 `npm pack @fontsource-variable/geist` 與 `npm pack reicon@1.2.5`，只把 Geist 的 latin 可變字重 woff2 與它的授權檔複製到 `app/web/vendor/geist/`，並把上面那七個圖示各自的 SVG 字串寫進 `app/web/js/ui/icon.js`（檔頭註明 Reicon 的版本與授權）。專案裡不留 `node_modules`、不留壓縮檔。使用者不同意下載時：字體用系統的 `-apple-system`、`PingFang TC`，圖示手畫七個簡單的 SVG，並在 `DESIGN.md` 與報告寫明這和 `clean-frontend` 不同。

- [ ] **Step 1: 寫失敗的測試**

`tests/test_web_static.py`（起一個 `serve.make_server(home, anchor, "k", web_dir=Path("app/web"))`，先拿 cookie）：

```python
WEB = Path("app/web")

def test_index_and_every_file_it_references_is_served(cli):
    # index.html 裡每一個 href／src，以及每個 js 檔裡每一個相對 import，都是 200，
    # .js 是 text/javascript、.css 是 text/css、.woff2 是 font/woff2
def test_no_file_reaches_outside_this_machine():
    for f in WEB.rglob("*"):
        if f.suffix in {".html", ".css", ".js"}:
            t = strip_comments(f.read_text()).replace("http://www.w3.org/2000/svg", "")   # SVG 的命名空間，不是網址
            assert not re.search(r"""(https?:)?//[a-z0-9.-]+\.[a-z]{2,}""", t)
def test_the_two_sentences_are_nowhere():
    for f in WEB.rglob("*"):
        if f.is_file() and f.suffix != ".woff2":
            t = f.read_text(encoding="utf-8")
            assert "回測未通過" not in t and "不是投資建議" not in t
def test_css_spacing_is_on_the_4px_grid_and_sizes_are_the_three_allowed():
    # 所有 css 檔：padding*／margin*／gap／row-gap／column-gap／top／right／bottom／left／inset 的每個 px 值是 4 的倍數；
    # border-radius 在 8 到 40；font-size 只有 14px／16px／18px；沒有 gradient、沒有 text-shadow
def test_colours_come_only_from_the_tokens():
    # tokens.css 以外的 css 檔沒有任何 #十六進位色或 rgb()／hsl()
def test_scripts_never_write_markup_from_data():
    # app/web/js 底下除了 ui/icon.js，沒有 innerHTML、insertAdjacentHTML、document.write、eval(、new Function
def test_chinese_text_lives_only_in_text_js():
    # app/web/js 底下除了 text.js（和 ui/icon.js 的註解），任何檔的程式碼（去掉註解後）沒有中日韓文字
def test_index_has_the_content_security_policy_and_no_inline_script_or_style():
def test_every_api_path_in_the_scripts_is_a_real_route():
    # js 檔裡每一個 "/api/…" 字串（去掉 ? 之後）都在 {p for _, p in serve.ROUTES}
```

`tests/test_web_unit.py`：

```python
def test_node_unit_tests_pass():
    node = shutil.which("node")
    if node is None: pytest.skip("node is not installed")
    r = subprocess.run([node, "--test", "app/tests/"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
```

`app/tests/dom.test.js`：`text(null) === "—"`、`text(0) === "0"`；`ICONS` 有那七個名字（`icon.js` 不碰 DOM 的部分）。

- [ ] **Step 2: 跑測試確認失敗**　Run: `.venv/bin/pytest tests/test_web_static.py tests/test_web_unit.py -q`　Expected: FAIL（`app/web` 不存在）。
- [ ] **Step 3: 實作**（`DESIGN.md` = `~/.claude/skills/clean-frontend/assets/DESIGN.md` 的內容，刪掉第 4 節的多層選單那一條（這個軟體沒有多層選單），再加一節「本專案的調整」：上面 Global Constraints 的外觀那幾條）
- [ ] **Step 4: 跑測試確認通過，再跑全部**　Run: `.venv/bin/pytest tests/test_web_static.py tests/test_web_unit.py -q && .venv/bin/pytest -q`
- [ ] **Step 5: Commit**　`git add DESIGN.md app tests/test_web_static.py tests/test_web_unit.py && git commit -m "Web foundation: design spec, vendored font and icons, tokens, shell, static checks"`

---

### Task 2: 示範情境與 fixtures

頁面要有真的資料才畫得出來、測得了。情境一律**由引擎算出來**（用 `tests/desk_helpers.py` 的合成世界、`desk.setup`／`desk.add_event`／`run.run`），不手寫端點的回傳。

**Files:**
- Create: `tests/web_demo.py`、`tests/test_web_demo.py`、`app/tests/fixtures/*.json`
- Modify: `src/twsig/serve.py`（`GET /api/setup` 多一個 `today`）、`docs/本機介面.md`（第四節 `GET /api/setup`、第七節開頭「`date` 不能晚於今天」那一句指到它）、`docs/指令說明.md`（`serve` 的端點表）、`tests/test_serve.py` 與 `tests/test_desk_seed.py`（斷言 `GET /api/setup` 整個回傳的那幾處，加上 `today`；其他斷言不動）

**Interfaces:**
- Produces:
  - `GET /api/setup` → `{"needed", "list_day", "today"}`：`today` 是伺服器 `now()` 的台北日期（`YYYY-MM-DD`），和 `desk.add_event` 判斷「晚於今天」用的是同一個日子。
  - `web_demo.build(scenario: str, root: Path) -> tuple[Path, Path, datetime]`：（使用者資料夾, 指紋檔, 那個情境的「現在」）。
  - `web_demo.snapshot(scenario, root) -> dict`：`{"now": …, "today": "YYYY-MM-DD", "/api/setup": …, "/api/status": …, "/api/view": …, "/api/day": …, "/api/book": …, "/api/events": …, "/api/actions": …, "/api/scorecard": …, "/api/rules": …, "/api/anchor": …, "/api/run": …, "series": {代號: GET /api/series 的回傳}}`，從一個真的 `serve.make_server` 讀出來；`at`、`ran_at` 這類時間戳在情境裡是固定的。
  - 指令：`.venv/bin/python tests/web_demo.py --scenario week [--port 0]`：在暫存資料夾建好情境、用 `web_dir=app/web` 起伺服器、印 `{"url": …}` 一行，一直服務到被中斷（`now` 用情境的時間）。`--write-fixtures` 把每個情境的 `snapshot` 寫到 `app/tests/fixtures/<情境>.json`（鍵排序、縮排 1）。
  - `web_demo.SCENARIOS`：下表的名字。

| 情境 | 一定要有（`tests/test_web_demo.py` 逐項斷言） |
|---|---|
| `setup` | 帳本是空的：`/api/setup.needed` 為真、`list_day` 有值；`/api/view` 是 `null` |
| `first` | 剛做完第一次設定：六檔持股全部在賣出線下、有現金、有一筆其他資產；`view.items` 是六筆賣出加一筆 `core` 買進；`has_sells` 為真 |
| `week` | 用了一週：有一檔今天跌破（賣出）、一檔沒事的持股、持有 0050、一檔已賣出而且在買回期間、新候選多於名額（至少一檔 `can_pick` 為真而且 `auto` 為假）、一個沒買的點子（`since` 有值）、一筆前一天勾選的待買（`sessions_left` 有值）、`/api/actions` 至少一筆、成績單 `items` 有 `done`（`sessions_late` 是 1）、有 `skips` 是 1 的、有 `self`，`sources` 不是空的，`account.dates` 至少 5 天 |
| `behind` | 上櫃資料落後：`view.issues` 有 `data_behind`、`view.items` 有一筆賣出在清單檔帶 `as_of`、`status.data_through` 兩個市場不同 |
| `trouble` | `status.ok` 為假、`problems` 有 `update of twse failed`；`/api/anchor.problems` 不是空的（紀錄和指紋檔不合）；`view` 仍然不是 `null` |
| `quiet` | 有清單、`view.items` 是空的 |
| `changed` | `status.changed_from_provisional` 為真、`view.kind` 是 `"final"` |

某個狀況用引擎做不出來時：回報 NEEDS_CONTEXT，寫明卡在哪一步；不要手改 JSON。

- [ ] **Step 1: 寫失敗的測試**

```python
# tests/test_serve.py
def test_setup_says_what_day_the_server_calls_today(cli):
    assert cli.get("/api/setup")["today"] == NOW.astimezone(TAIPEI).strftime("%Y-%m-%d")
def test_an_event_dated_on_that_today_is_accepted_and_the_day_after_is_refused(cli):

# tests/test_web_demo.py
@pytest.mark.parametrize("name", web_demo.SCENARIOS)
def test_scenario_has_what_the_pages_need(name, tmp_path):      # 上表每一格各一個 assert
def test_fixtures_are_what_the_engine_gives(tmp_path):
    for name in web_demo.SCENARIOS:
        assert json.loads(Path(f"app/tests/fixtures/{name}.json").read_text()) == web_demo.snapshot(name, tmp_path / name)
def test_demo_command_prints_a_url_and_serves_the_page(tmp_path):   # 子行程；GET url → 302 → / 是 200 的 index.html；然後結束它
```

- [ ] **Step 2: 跑測試確認失敗**　Run: `.venv/bin/pytest tests/test_web_demo.py -q`
- [ ] **Step 3: 實作並寫出 fixtures**（`.venv/bin/python tests/web_demo.py --write-fixtures`）
- [ ] **Step 4: 跑測試確認通過，再跑全部**
- [ ] **Step 5: Commit**　`git commit -m "Demo scenarios built by the engine; fixtures for the page tests"`

---

### Task 3: 端點呼叫、格式、事件

**Files:**
- Create: `app/web/js/api.js`、`app/web/js/format.js`、`app/web/js/model/events.js`、`app/tests/{api,format,events}.test.js`、`app/tests/print_events.mjs`、`tests/test_web_events.py`

**Interfaces:**
- Consumes: `docs/本機介面.md` 第三、七、八節；fixtures（Task 2）。
- Produces:
  - `api.js`：`configure({fetch, wait})`（測試用）；`get(path) -> Promise<Result>`；`post(path, body) -> Promise<Result>`（`Content-Type: application/json`）；`load(paths) -> Promise<{[path]: any, problems: {[path]: string[]}}>`（平行讀，`400` 的值是 `null`）；`runAndWait(update: boolean) -> Promise<Result>`（`POST /api/run`；`202` 或 `409` 之後每 1.5 秒 `GET /api/run` 到 `running` 為假，回最後那個 `GET /api/run` 的結果）；`recalc() -> Promise<Result>`（`runAndWait(false)`；第一個回答是 `409` 時，等到 `running` 為假之後**再送一次**並等它跑完）。連不上伺服器時 `Result` 是 `{ok: false, status: 0, problems: [T.offline], …}`。`ok` = 狀態碼是 200 或 202。`written` 沒有時是 `[]`。
  - `format.js`：`DASH = "—"`；`money(n)`（四捨五入到元、千分位，`55040 → "55,040"`、`-719 → "−719"`）；`shares(n)`；`price(n)`（最多兩位小數，去掉尾端的 0）；`pct(x, digits = 0)`（`0.7712 → "77%"`）；`signed(x, digits = 1)`（`-0.1253 → "−12.5%"`、`0.05 → "+5.0%"`）；`dayTitle("2026-11-30") → "11月30日 週一"`；`md("2026-11-27") → "11/27"`（兩個都只拆字串算，不經過時區）；`parseNumber(text) -> number | null`。每一個顯示函式遇到 `null`、`undefined`、`NaN`、`Infinity` 都回 `DASH`。
  - `events.js`（每個函式回一個可以直接 `POST /api/event` 的物件；欄位照 `docs/本機介面.md` 第七節的例子）：
    `buy({item, fill, book, events, view, today})`、`sell({item, fill, view, today})`、`manualBuy({code, fill, events, today})`、`manualSell({code, fill, today})`、`pick({candidate, view, today})`、`pickIdea({idea, view, today})`、`unpick({code, view, today})`、`skip({item, view, today})`、`manage({code, mode, today})`、`ack({action, today})`、`dividend({code, amount, note, today})`、`setShares({lot, shares, note, today})`、`cash({amount, note, date})`、`setCash({cash, note, date})`、`other({key, name, shares, value, date})`、`settings({changes, today})`、`idea({code, source, reason, wrongIf, events, today})`、`ideaEnd({id, today})`、`voidEvent({seq, today})`、`open({code, shares, cost, buyDate, date, events})`。
    `fill` 是 `{date, shares, price, fee, tax}`（數字）。`buy` 的 `source`：`item.id === "core"` 時 `{kind: "core", plan_date: view.plan_date, idea: null}`；否則 `{kind: item.reason, plan_date: item.signal_date, idea}`，`idea` 取 `book.picks` 裡 `code` 相同、`plan_date` 等於 `item.signal_date` 的那一筆的 `idea`（沒有是 `null`）。
    `newLot(events, date, code) -> string`：`b-<date>-<code>`，帳本裡用過就加 `-2`、`-3`…；`open` 用 `open-<code>` 同樣的規則。`newIdeaId(events, date, code)`：`idea-<date>-<code>`，同樣的規則。
    `needsRecalc(type) -> boolean`：`settings`、`cash`、`set_cash`、`set_shares`、`open`、`other`、`dividend`、`idea`、`idea_end`、`void` 為真；其餘為假。

- [ ] **Step 1: 寫失敗的測試**

`app/tests/format.test.js`：上面每個例子各一個斷言，另外

```js
test("null never becomes a number", () => {
  for (const f of [money, shares, price, pct, signed, md, dayTitle])
    for (const v of [null, undefined, NaN, Infinity]) assert.equal(f(v), "—");
});
test("parse number", () => {                                   // Review Focus 5
  assert.equal(parseNumber("1,234.5"), 1234.5); assert.equal(parseNumber(" ３４４ "), 344);
  for (const bad of ["", "abc", "1.2.3", "-5", "1e3", "NaN"]) assert.equal(parseNumber(bad), null);
});
test("day titles do not depend on the machine's time zone", …);   // 在 TZ=America/Los_Angeles 與 TZ=Asia/Taipei 各跑一次，結果相同
```

`app/tests/api.test.js`（假的 `fetch`，記下每次呼叫）：

```js
test("a 400 gives its problems and ok false");
test("a 500 makes the caller reload", …);                     // Review Focus 1：Result.ok 為假、status 500、problems 原文、written 是陣列
test("a network failure is status 0 with one line");
test("runAndWait polls until running is false");
test("recalc posts again after a 409 once the earlier run ends", …);   // 呼叫順序：POST(409) GET(true) GET(false) POST(202) GET(true) GET(false)
test("load reads in parallel and keeps the problems of a refused endpoint apart");
```

`app/tests/events.test.js`：用 `fixtures/week.json` 組每一種事件，逐一和 `docs/本機介面.md` 第七節的例子比對鍵的集合；`newLot` 避開用過的名字；`needsRecalc` 的十個真與其餘的假；`buy` 對 `core`、候選、點子三種 `source` 各一個斷言。

`tests/test_web_events.py`：`app/tests/print_events.mjs` 用 `week` 的 fixture 把二十種事件各組一筆、印成一行 JSON。測試用 `web_demo.build("week", …)` 建同一個情境，**每一筆事件用這個資料夾的一份副本**（互不影響）起伺服器、`POST /api/event`：每一筆都要 `200`，寫進去的那一行除了 `seq`、`at` 和送出的一樣。Node 不在時 `pytest.skip`。

- [ ] **Step 2: 跑測試確認失敗**　Run: `node --test app/tests/ ; .venv/bin/pytest tests/test_web_events.py -q`
- [ ] **Step 3: 實作**
- [ ] **Step 4: 跑測試確認通過，再跑全部**
- [ ] **Step 5: Commit**　`git commit -m "Web: API calls with run polling, number and date formats, every ledger event"`

---

### Task 4: 啟動、路由、頁首

**Files:**
- Create: `app/web/js/model/header.js`、`app/tests/header.test.js`；Modify: `app/web/js/app.js`、`app/web/js/ui/dialog.js`（新）、`app/web/css/app.css`、`app/web/js/text.js`

**Interfaces:**
- Consumes: `api.js`、`format.js`、fixtures。
- Produces:
  - `header.build(data, ctx) -> {title, sub, problems: string[], notes: string[], canRestart: boolean, running: boolean}`，`endpoints = ["/api/status", "/api/view", "/api/anchor", "/api/run"]`。
    - `title`：`dayTitle(view.for_open) + " 開盤"`；沒有清單時是 `T.noList`。
    - `sub`：`用 <md(plan_date)> 收盤算的・暫定`（或 `正式`，看 `view.kind`）；兩個市場的 `data_through` 不同、或早於 `plan_date` 時，後面加 `・上櫃資料只到 <md>`（或上市）。
    - `notes`：`status.changed_from_provisional` 為真時一行 `T.changed`；`view.issues` 每一筆一行（`data_behind`：`<代號> 的資料只到 <日期>，今天無法完整判斷`；`changed_since_plan`：`<代號> 的帳在清單之後改過`；`no_price`：`<代號> 沒有價格，這次沒有列進買進`）。
    - `problems`：`status.problems` 與 `anchor.problems` 合起來去掉重複，原文。`canRestart` = `anchor.problems` 不是空的。
  - `app.js`：啟動時 `GET /api/setup`；`needed` 為真時顯示第一次設定（Task 11 之前先顯示 `T.setupNeeded` 一行）；否則依 `location.hash` 載入那一頁（預設 `#/today`）：`load(頁的 endpoints ∪ header 的 endpoints)` → `build` → `render`。`app.act(event)`：`post("/api/event", event)`；成功而且 `needsRecalc(event.type)` 時 `recalc()`；不論成功失敗都 `reload()`；回 `Result`。頁首右邊一顆「更新」（圖示 `refresh`，`aria-label`）：`runAndWait(true)` 後 `reload()`；跑的時候按鈕停用並顯示 `T.updating`。`canRestart` 時問題行下面一顆「接續紀錄」：按下先開確認對話框（`T.restartConfirm`），確認才 `post("/api/log/restart", {confirm: true})`，再 `recalc()`。
  - `dialog.js`：`dialog({title, body: Element, submit: {label, run: () => Promise<string[] | null>}, cancel}) `：`run` 回問題行的陣列時留在對話框並顯示那些行，回 `null` 時關閉；執行中送出鈕停用（連按無效）；Esc 與取消關閉；開啟時焦點進對話框、關閉時回到原本的按鈕。圓角 24px，可以有一層柔和的陰影。另外匯出純函式 `guard(fn) -> fn'`：前一次呼叫還沒結束時，再呼叫只拿到同一個 Promise、`fn` 不會再跑；對話框的送出、頁首的「更新」、每一顆會寫入的按鈕都包它。`dialog.js` 在 `import` 時不碰 DOM。

- [ ] **Step 1: 寫失敗的測試**（`app/tests/header.test.js`）

```js
test("first: title is the next open day and the list is marked", …);
test("behind: the sub line says which market is behind and the notes name the stock", …);
test("trouble: every problem line is shown as written and restart is offered", …);
test("changed: the note that the final list differs from last night", …);
test("setup and no list: a plain title, no notes", …);
test("a second call while the first is pending runs once", async () => {      // Review Focus 2（app/tests/dialog.test.js）
  let n = 0, release; const g = guard(() => new Promise(r => { n++; release = r; }));
  const a = g(), b = g(); assert.equal(a, b); release(); await a; assert.equal(n, 1); g(); assert.equal(n, 2);
});
test("no model text is NaN or null", () => { for (const s of SCENARIOS) scan(build(fixture(s), ctx)); });   // Review Focus 4；scan 遞迴檢查每個字串不含 NaN／null／undefined
```

- [ ] **Step 2–4:** 跑失敗 → 實作 → 跑通過與全部
- [ ] **Step 5: Commit**　`git commit -m "Web: boot, routing, the header with list status, problems and update"`

---

### Task 5: 「今天」：清單、做完之後、空位、大盤（只讀）

**Files:**
- Create: `app/web/js/model/today.js`、`app/web/js/pages/today.js`、`app/tests/today.test.js`；Modify: `app/web/css/app.css`、`app/web/js/text.js`

**Interfaces:**
- Produces: `today.endpoints = ["/api/view", "/api/day", "/api/actions", "/api/book", "/api/events", "/api/rules"]`；`today.build(data, ctx) -> vm`：
  - `rows`：`view.items` 每一列 `{id, verb: "買進" | "賣出", side: "buy" | "sell", name, code, shares, amount, reason, state: "open" | "done" | "skipped", canSkip, canManage}`。`reason` 的文字：`exit` 跌破季線、`trend` 趨勢規則空手、`entry` 新候選、`rebuy` 買回、`idea` 點子（有 `source` 時 `點子・<source>`）、`proceeds` 賣出的錢和現金放回 0050、`fund` 補買進的差額；`tested === false` 時後面加 `・未測`；待買的加 `・還有 <sessions_left> 天`；清單檔那一列有 `as_of` 的賣出加 `・<md(as_of)> 的收盤`。`done`、`skipped` 裡的項目也列出來（分別標「已記錄」「今天略過」），排在還沒做的後面。
  - `note`：`view.has_sells` 為真時一行：`歷史上 <pct(shaken_out_share[1])> 的賣出，之後股價反而更高。這張清單預估成本 <money(est_cost)> 元。`；沒有賣出但有項目時只有成本那一句；沒有項目時 `rows` 是空的、頁面只寫 `T.nothingToday`。
  - `allocation`：個股、0050、現金、其他四列 `{label, now, after, extra}`；個股那一列 `extra` 是 `上限 <pct(settings.stock_share)>`；其他那一列是其他資產的名稱加 `，清單不動它`（沒有其他資產時是空的）。
  - `slots`：`{free, amount, candidates: [{code, name, kind, picked, canPick, auto}], entryLeft, rebuyLeft, canDraw: {entry, rebuy}}`（`canDraw.<類>`：那一類 `can_pick` 為真的候選多於剩下的名額）。
  - `market`：加權報酬指數、離 20 日高點、200 日線之上／之下、上次急跌（`md` 或 `—`）、趨勢規則開／關；`alerts`：今天有急跌通知或起漲日時的那幾行（起漲日附 `limit_up` 的名單，數字與但書取自 `GET /api/rules` 的 `facts.shock_history`、`facts.false_start_share`、`facts.limit_up_evidence`）。
  - `actions`：`/api/actions` 每一筆 `{code, kind, date, label}`（`T.actionKinds` 對照；沒見過的 `kind` 照原文）。
- `pages/today.js` 這個 Task 只畫，不接按鈕（按鈕在 Task 6）。欄位照示意圖：動作 48px、股票 152px、股數、約（元）、原因。

- [ ] **Step 1: 寫失敗的測試**

```js
test("first: six sells in code order then the core buy, with the cost line", () => {
  const vm = build(fixture("first"), ctx);
  assert.deepEqual(vm.rows.map(r => r.verb), ["賣出","賣出","賣出","賣出","賣出","賣出","買進"]);
  assert.match(vm.note, /之後股價反而更高。這張清單預估成本 [\d,]+ 元。$/);
});
test("the share of shaken-out sales comes from the list, never a literal", …);   // 把 fixture 的 shaken_out_share 改成 [0.4, 0.42] → 文字是 42%
test("week: untested stocks, pending buys and as-of sales say so in the reason", …);
test("week: a candidate that can still be picked, and draw offered only when candidates exceed the places", …);
test("quiet: no rows and the one line", …);
test("done and skipped rows stay on the page after the open ones", …);
test("behind: the stale sale names the day of its price", …);
test("no model text is NaN or null", …);
```

- [ ] **Step 2–4:** 跑失敗 → 實作 → 跑通過與全部
- [ ] **Step 5: Commit**　`git commit -m "Web: the Today page — list, allocation after, places, market"`

---

### Task 6: 「今天」的操作：記錄成交、略過、自己管、勾選、抽籤、確認除權息

**Files:**
- Create: `app/web/js/model/fills.js`、`app/tests/fills.test.js`；Modify: `app/web/js/pages/today.js`、`app/web/js/text.js`、`app/web/css/app.css`

**Interfaces:**
- Consumes: `events.js`、`dialog.js`、`app.act`。
- Produces:
  - `fills.rows(data, ctx) -> [{id, item, verb, name, code, side, fields: {date, shares, price, fee, tax}}]`：`view.items` 裡還沒做的每一列一行（`item` 是那一列原本的物件）；`shares` 預先填清單的股數，`date` 預先填今天，`price`、`fee`、`tax` 留空（**不預填估計價**：估計價不是成交價）；買進沒有 `tax` 這一格。
  - `fills.read(inputs, row, ctx) -> null | {fill} | {errors: {欄位: 文字}}`：價格、手續費、稅都沒填 → `null`（這一列不送）；`date` 晚於今天、`shares` 不是正整數、`price` 不是正數、`fee`／`tax` 不是非負整數 → `errors`。
  - `fills.submit(rows, inputs, env) -> Promise<{posted: number, failed: {id, problems} | null}>`：`env` 是 `{data, ctx, post, reload}`。任何一列有 `errors` 就一筆都不送；否則依清單的順序逐筆 `env.post("/api/event", events.buy／sell(…))`；第一筆被拒絕或出錯就停下（後面的不送）；只要送過任何一筆，最後一定 `env.reload()`。
  - 「記錄成交」按鈕（清單右上，主要按鈕，這一頁唯一的白色按鈕）開對話框；每一列的次要操作（滑過或聚焦才出現）：賣出列是「略過這次」「自己管」；候選列是勾選／取消勾選；空位區在 `canDraw` 時有「抽籤」。除權息每一筆一顆「確認」：開對話框，依種類讓使用者填收到的股利（`dividend`）或現在的股數（`set_shares`，列出這個代號的每一筆持股），送出時先記那一筆、再記 `ack`，然後 `recalc()`；兩個都不填只記 `ack`。
  - 抽籤：`post("/api/draw", {kind})`；不論成功失敗都 `reload()`；失敗時顯示 `problems`，`written` 有幾筆就寫 `已抽中 <n> 檔`。
  - 「自己管」按下先開確認對話框（`T.manageConfirm`：之後清單不再列這一檔的賣出，持股頁可以改回來）。

- [ ] **Step 1: 寫失敗的測試**（`app/tests/fills.test.js`，假的 `post`）

```js
test("price is never prefilled with the estimate", …);
test("an empty row is not sent; a half-filled row is an error on its fields", …);
test("a future date, zero shares, a negative fee are errors", …);
test("rows are posted in list order with the events the document describes", …);          // 對照 events.buy／sell
test("a failed row stops the batch and reloads", async () => {                            // Review Focus 1
  const r = await submit(rows, inputs, {post: failOn(2, 500), reload});
  assert.equal(r.posted, 1); assert.equal(r.failed.id, rows[1].id); assert.equal(reloads, 1); assert.equal(posts, 2);
});
test("a refused fill shows the problem and reloads the list", …);                         // Review Focus 3：400 與 problems 原文
test("submit is ignored while a post is pending", …);                                     // Review Focus 2：同一個對話框連按兩次，post 只被呼叫一輪
test("acknowledging a dividend posts the dividend, then the ack, then recalculates", …);
test("a draw error still reloads and reports what was written", …);
```

- [ ] **Step 2–4:** 跑失敗 → 實作 → 跑通過與全部
- [ ] **Step 5: Commit**　`git commit -m "Web: recording fills, skip, self-manage, picks, draw, acknowledging corporate actions"`

---

### Task 7: 「持股」

**Files:**
- Create: `app/web/js/model/holdings.js`、`app/web/js/pages/holdings.js`、`app/web/js/ui/chart.js`、`app/tests/{holdings,chart}.test.js`

**Interfaces:**
- Consumes: `GET /api/day`（`state.stocks[]`，`docs/每日狀態格式.md` 第二節之 2）、`/api/book`、`/api/events`、`/api/view`、`/api/series?code=`、`/api/rules`（詳細頁的但書數字）。
- Produces: `holdings.endpoints`、`holdings.build(data, ctx) -> vm`：
  - `stocks`：每個持有的個股一列（同代號的幾筆持股合成一列，股數相加）：名稱、代號、股數、收盤、賣出線、離賣出線（`signed`）、買進以來、同期 0050、營收排名（百分位）、跌破日（今天跌破的 `breachedToday: true` → 用賣出的顏色）、`managed`（自己管的標出，並有「改回照規則」）、`tested === false` 標「未測」、資料落後的標出 `as_of`。
  - `core`：0050 的股數、收盤、買進以來。
  - `sold`：賣出日、買回條件哪一天成立、買回期間還剩幾個交易日、等級（`/api/rules` 的 `levels.rebuy`）。
  - `others` 與 `cash`。
  - `detail(code, series, data) -> {chart, facts}`：`chart = {points: [{date, price, line}], marks: [{date, side}]}`（買賣點取自帳本的 `buy`／`sell`／`open`，不含作廢的）；`facts`：這一檔的營收、注意股與處置股公告、擁擠警示，以及設計第十三節指定放在個股詳細頁的但書（數字取自 `/api/rules` 的 `facts`、`levels`）。
  - `chart.js`：`paths(points, width, height) -> {price: "M…", line: "M…", marks: [{x, y, side}]}`（純函式；`null` 的點斷開線）、`draw(root, chartVm)` 用 DOM 建 SVG（股價線用主要文字色、季線用次要文字色、買賣點紅綠）。
  - 對帳（這一頁的次要操作，都走 `app.act`）：把現金改成券商帳上的數字（`setCash`）、存入／提出（`cash`）、更正某一筆的股數（`setShares`）、其他資產的新增／改值／移除（`other`）、記一筆自己買的或自己賣的（`manualBuy`／`manualSell`）、作廢一行再重記（列出這個代號的帳本行，`voidEvent`）。日期欄預設今天；「這是接手時就有的」勾起來時日期用帳本第一筆帶著錢的事件的日期（成績單 `account.dates[0]`；`docs/本機介面.md` 第七節第 9 步的規則），並在那一格旁邊寫出那個日期。

- [ ] **Step 1: 寫失敗的測試**

```js
test("week: one row per stock, lots of one code added up", …);
test("the stock that broke its line today is marked for the sell colour", …);
test("a self-managed stock says so and offers the way back", …);
test("sold: sessions left in the 120-session window and the level from the rule file", …);
test("behind: the lagging stock shows the day its data end", …);
test("chart: a null point breaks the line; marks land on their dates", …);
test("a correction of the starting position uses the first value day, not today", …);
test("no model text is NaN or null", …);
```

- [ ] **Step 2–4:** 跑失敗 → 實作 → 跑通過與全部
- [ ] **Step 5: Commit**　`git commit -m "Web: the Holdings page with chart, detail and reconciliation"`

---

### Task 8: 「候選」

**Files:** Create: `app/web/js/model/candidates.js`、`app/web/js/pages/candidates.js`、`app/tests/candidates.test.js`

**Interfaces:**
- Produces: `candidates.endpoints = ["/api/view", "/api/day", "/api/book", "/api/events", "/api/rules"]`；`build(data, ctx) -> vm`：
  - `candidates`：和「今天」同一份（`view.candidates`），多 `close`、`rank`（營收百分位）、`level`（買回是規則檔的等級；新候選是「回測替代品」）、`tested`；勾選／取消勾選／抽籤和 Task 6 用同一組函式（從 `pages/today.js` 抽出共用的部分，不複製）。
  - `mine`：使用者每一檔持股在營收排名裡的名次（`第 <n> 名／共 <N> 檔`；不在排名裡的 `—`），放在排名表上面一排。
  - `ranking`：`day.ranking` 前 50 名（名次、名稱、代號、比值、收盤、離季線），一顆「看全部」展開。每一列的次要操作「加到點子」開登記點子的對話框（Task 9 的同一個對話框，代號已填）。
  - `note`：排名表下面一行，營收創高提高的是勝算與它抓不到的類型（設計第十三節），數字取自 `/api/rules` 的 `facts.revenue_evidence`。
- 這一頁不寫「換成這檔」之類的字，只排名。

- [ ] **Step 1: 寫失敗的測試**：`week` 的候選和 `today.build` 的 `slots.candidates` 同一份；自己持股的名次；不在排名裡的是 `—`；`note` 的數字跟著 fixture 改；`no model text is NaN or null`。
- [ ] **Step 2–4:** 跑失敗 → 實作 → 跑通過與全部
- [ ] **Step 5: Commit**　`git commit -m "Web: the Candidates page with the revenue ranking"`

---

### Task 9: 「點子」

**Files:** Create: `app/web/js/model/ideas.js`、`app/web/js/pages/ideas.js`、`app/tests/ideas.test.js`

**Interfaces:**
- Produces: `ideas.endpoints = ["/api/book", "/api/day", "/api/view", "/api/events", "/api/scorecard"]`；`build(data, ctx) -> vm`：
  - `open`：還沒結束的點子，每個 `{id, code, name, date, source, reason, wrongIf, since: {stock, core}, rank, crowd, notices, bought, canBuy, cannotBuyWhy, belowLine}`（`since` 等取自 `day.state.stocks[]` 裡那個點子的那一筆；沒有就是 `—`）。
  - `ended`：已結束的，只列代號、日期、來源、有沒有買。
  - 登記：對話框五個欄位（代號、日期（預設今天）、來源、理由、什麼情況算看錯）→ `events.idea` → `app.act`（會重算）。
  - 從點子買進：`canBuy` 照 `docs/操作清單格式.md` 第四節「能不能勾選」的點子那一條，由 `view` 判斷（還有空位、個股沒到上限、帳上沒有持有也沒有待買）；不能時 `cannotBuyWhy` 是哪一條。按下先開確認對話框，裡面兩行事實（設計第五節之 4）：`T.ideaNotInBacktest`；`belowLine` 為真時加 `T.ideaBelowLine`。確認才送 `events.pickIdea`。
  - 結束：`events.ideaEnd`（先確認）。

- [ ] **Step 1: 寫失敗的測試**：`week` 的點子有 `since` 與名次；沒有空位時 `canBuy` 為假並說出原因；在季線下的點子確認對話框多一行；已結束的點子 `since` 是 `—`；`pickIdea` 的事件帶正確的 `idea` 與 `slots.amount`；`no model text is NaN or null`。
- [ ] **Step 2–4:** 跑失敗 → 實作 → 跑通過與全部
- [ ] **Step 5: Commit**　`git commit -m "Web: the Ideas page — register, follow, buy from an idea, end"`

---

### Task 10: 「成績單」

**Files:** Create: `app/web/js/model/scorecard.js`、`app/web/js/pages/scorecard.js`、`app/tests/scorecard.test.js`

**Interfaces:**
- Consumes: `GET /api/scorecard`（`docs/本機介面.md` 第五節、第八節第 1 點）、`chart.js`。
- Produces: `scorecard.endpoints = ["/api/scorecard", "/api/anchor"]`；`build(data, ctx) -> vm`：
  - `account`：`{value, benchmark, diff, since, chart}`：最新一天的帳戶總值、同一筆錢全放 0050 的金額、差多少（元與 `signed`）、從哪一天起（`md(dates[0])`）；`chart` 兩條線（帳戶用主要文字色、0050 用次要文字色）；`flows` 列在圖下面（日期、金額、存入／提出／之後才記的持股）。
  - `items`：新的在前。賣出：清單日、股票、清單當時的收盤、成交（日期與價格，沒有是 `—`）、結果（`done` 照做（`sessions_late` 大於 0 時加 `晚 <n> 天`）、`self` 自己管、`open` 還沒做；`skips` 大於 0 加 `略過 <n> 次`）、之後這一檔與 0050 的報酬、之後有沒有更高。買進：清單日、股票、來源、結果（`bought` 買了、`unpicked` 取消、`not_picked` 沒勾、`no_slot` **規則沒有給名額**、`expired` 過期、`open` 還在等）、成交價與比開盤價（`signed(vs_open)`）、之後的報酬與 0050。清單日在 `record.late` 裡的那幾筆標 `清單是事後才寫的`。
  - `sources`：每個來源一列：名稱（`entry` 新候選、`rebuy` 買回、`idea:<文字>` 點子・<文字>）、買了幾次／其中幾次贏 0050、沒買幾次／其中幾次贏 0050。欄名寫「次」，不寫「檔」。
  - `ideas`：有買／沒買分開的兩組，各自列點子與 `since`。
  - `record`：沒問題時一行 `<days> 天、<lines> 行，到 <日期>`（有 `late`、`missing` 時各加一句並列出日子）；`problems` 不是空的時列出每一行原文。
  - 成績單還沒有（`null`）時整頁只有 `T.noScorecard`。
- 這一頁的任何比例只用非 `null` 的項目算；`since` 是 `null` 的顯示 `—`。

- [ ] **Step 1: 寫失敗的測試**

```js
test("week: the account against 0050, with the flows listed", …);
test("a sale done one session late, a skipped one and a self-managed one read as such", …);
test("no_slot is worded as the rules giving no place, never as a missed buy", …);
test("sources are counted in times, with idea sources named by their text", …);
test("an item whose list day is in record.late is marked", …);
test("null since is a dash and is left out of every ratio", …);
test("trouble: the record's problems are listed as written", …);
test("no scorecard yet: one line", …);
test("no model text is NaN or null", …);
```

- [ ] **Step 2–4:** 跑失敗 → 實作 → 跑通過與全部
- [ ] **Step 5: Commit**　`git commit -m "Web: the Scorecard page"`

---

### Task 11: 「設定」與第一次設定

**Files:** Create: `app/web/js/model/{settings,setup}.js`、`app/web/js/pages/{settings,setup}.js`、`app/tests/{settings,setup}.test.js`；Modify: `app/web/js/app.js`

**Interfaces:**
- Consumes: `GET /api/rules`（`docs/本機介面.md` 第六節、第八節第 2 點）、`/api/book`（`settings`）、`/api/status`、`/api/setup`、`POST /api/setup`、`api.runAndWait`。
- Produces:
  - `settings.build(data, ctx) -> vm`：
    - `shares`：六個選項（0／20／40% 登記、60／80／100% 標「事後探索」），每個帶年化報酬與最大回檔（照現在的趨勢規則開關取那一組），旁邊是 0050 的；探索的另外帶範圍（`cagr_low`–`cagr_high`；回檔的範圍把 `mdd_low` 當**比較深**的那一端）。現在選的那一個標出。
    - `trend`：開／關，各自的年化報酬、最大回檔、進出次數（`rules.trend`），旁邊一行趨勢規則的等級與代價（設計第十三節）。
    - `combos`：登記的六個組合和 0050 並排（年化、回檔、回檔是 0050 的幾成 `dd_ratio`、年化有沒有高於 0050）；主要組合那一列另外列出登記的兩個門檻各自有沒有達到（`return_ok`、`drawdown_ok`，寫成「達到」「沒有達到」，是資料，不加評語）。
    - `levels`：每一條規則的等級與它的但書（設計第十三節那張表「規則頁」的每一列），數字取自 `rules.facts`。
    - `differences`：和回測不一樣的地方（`docs/操作清單格式.md` 第八節的每一項，文字放在 `text.js`；審查時逐項對照那一節）。
    - `fees`：手續費率、折數、最低手續費、兩種證交稅、最低下單金額（`book.settings` 的現值）；改任何一個 → `events.settings({changes})` → `app.act`。
    - `update`：上次更新的時間（`status.ran_at`）、兩個市場各自的結果、資料完整到哪一天。每天幾點更新是外殼的事（下一份計畫），這一頁不放那個欄位。
    - `version`：`rules_version` 與 `decided_on`。
    - 改個股占比或趨勢規則 → `events.settings` → `app.act`（先確認：`T.settingsConfirm`，寫明從下一張清單起算）。
  - `setup.build(data, ctx) -> vm` 與 `pages/setup.js`：照 `docs/本機介面.md` 第七節第 2 步的四步：(1) 一進來就 `runAndWait(true)`，顯示 `T.downloading`；(2) 再讀 `/api/setup`，標題寫 `持股以 <dayTitle(list_day)> 收盤為準`；選個股占比與趨勢規則（用 `settings.build` 的同一份選項與數字）；持股一列一檔（代號、股數、成本、買進日可不填）、可以加列刪列；現金；其他資產（代號或名稱、股數或金額）；(3) 送出 `POST /api/setup`：`400` 的每一個問題依它的位置（`holdings[1].cost: …`）標在那一格，其餘列在表單下面；`500` 時照文件重新讀 `/api/setup` 與 `/api/events`，不再送一次；(4) 成功後 `runAndWait(false)`，然後到 `#/today`。`list_day` 是 `null`（下載失敗、沒有資料）時不顯示表單，只顯示問題行與「再試一次」。
  - `setup.payload(form) -> {payload} | {errors}`：把表單變成 `POST /api/setup` 的本文（數字用 `parseNumber`；空的列不送；`cash` 必填）。

- [ ] **Step 1: 寫失敗的測試**

```js
test("six share options, the explored three labelled, numbers from the rules data", …);
test("mdd_low is the deeper end of the range", …);
test("the main combination lists its two thresholds as reached or not, and nothing else", …);
test("changing a fee builds one settings event with only that key", …);
test("setup payload: blank rows dropped, bad numbers named by field, cash required", …);
test("a refusal at holdings[1].cost lands on that row's cost field", …);
test("no list day: no form, the problem lines and a retry", …);
test("no model text is NaN or null", …);
```

另外 `tests/test_web_events.py` 加一個：`app/tests/print_setup.mjs` 把一份有六檔持股的表單變成本文，`POST /api/setup` 到 `setup` 情境的伺服器要 `200`。

- [ ] **Step 2–4:** 跑失敗 → 實作 → 跑通過與全部
- [ ] **Step 5: Commit**　`git commit -m "Web: the Settings page and first-time setup"`

---

### Task 12: 整體驗收與文件

**Files:** Modify: `docs/指令說明.md`（`serve` 那一節加一句：頁面在 `app/web`，用 `--web app/web`）、`docs/2026-11-28-Mac桌面軟體-design.md`（只在最後加一節「第三份實作計畫執行時的裁定」）；Test: `tests/test_web_static.py`（加）、`tests/test_desk_seed.py`（加）

- [ ] **Step 1: 補測試**

```python
def test_every_page_module_is_reachable_from_the_shell():          # index.html → app.js → 七個 pages 與七個 model 都被 import 到
def test_every_fixed_string_is_used():
    # text.js 的 T 每一個鍵至少被另一個 js 檔用到（沒有留下用不到的字）
@seed
def test_the_page_files_are_served_with_the_real_first_day(tmp_path):
    # 用範例帳戶的持股 setup → run（--no-update）→ make_server(web_dir=app/web)：/ 是 200，/api/view 的六筆賣出與 1487 股和之前的驗收相同；
    # 資料庫已經不是 2026-11-27 時 skip（和既有的那一個測試同樣的寫法）
```

- [ ] **Step 2: 控制者的整體畫面驗收**（設計第十五節第 6、8 點）：七個情境 × 用得到的頁面，每一個都實際開啟、截圖、跑檢查腳本、用鍵盤走一遍；再用真實資料的那一個資料夾（上面測試的做法，放在暫存資料夾）開一次，把「今天」和設計第四節的試算對一遍。結果寫進 `<workspace>/acceptance.md`：每一頁每個情境看到什麼、檢查腳本列出的候選各自怎麼判斷、決定不改的項目與原因。
- [ ] **Step 3: 確認研究沒有被動到**　Run: `.venv/bin/python -m twsig research; git status --short registrations rules reports`　Expected: 全部一致、結束碼 0；沒有輸出。
- [ ] **Step 4: 全部測試與凍結檔的檢查**　Run: `.venv/bin/pytest -q && git diff --stat main HEAD -- registrations rules reports src/twsig/backtest src/twsig/signals src/twsig/studies src/twsig/panel.py tests/test_plan_parity.py`　Expected: 全過；沒有輸出。再跑 `git diff --stat main HEAD -- src`，有輸出時每一個檔在裁定裡都要有交代。
- [ ] **Step 5: 寫裁定那一節並 Commit**　`git commit -m "Web: whole-app acceptance, command reference, rulings"`

---

## 這份計畫做完之後

- 下一份計畫（Mac 外殼）：啟動伺服器並打開視窗、每天 21:30 與 07:00 的排程（設定頁的「每天幾點更新」在那時補上）、Mac 通知、把指紋另存一份、Python 環境的準備。安裝排程需要使用者同意。
- 這份計畫不做：手機版面、淺色模式、多國語言、把英文的問題行翻成中文（照原文顯示）。
