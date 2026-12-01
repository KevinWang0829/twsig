# 資料來源

兩個市場各用一個資料庫：上市 `data/tw.db`（`twsig.sources.twse`），上櫃 `data/tpex.db`（`twsig.sources.tpex`）。
兩者的表格與欄位意義相同（見 `twsig.db.SCHEMA`）；上櫃沒有 `idx`（指數）與 `margin_mkt`（全市場融資）資料列。
交易日清單 `tdays` 兩邊都由 FinMind `TaiwanStockPrice`（2330）更新；月營收兩邊都是 FinMind 逐檔歷史加交易所開放資料最新月份。

## 上市（臺灣證券交易所）

端點見 `twse.URLS`，全部在 `https://www.twse.com.tw/rwd/zh` 底下：

| 階段 | 報表 | 起點 |
|---|---|---|
| prices | `afterTrading/MI_INDEX?date=YYYYMMDD&type=ALLBUT0999&response=json` | 2006-01-02 |
| margin | `marginTrading/MI_MARGN?date=YYYYMMDD&selectType=ALL&response=json` | 2006-01-02 |
| daytrade | `dayTrading/TWTB4U?date=YYYYMMDD&selectType=All&response=json` | 2014-01-06 |
| 除權息 exr | `exRight/TWT49U?startDate=YYYYMMDD&endDate=YYYYMMDD&response=json`（每月一次） | 2006-01 |
| 減資 red | `reducation/TWTAUU?startDate=…&endDate=…&response=json`（每年一次） | 2006（實際資料自 2011-01） |
| 面額變更 par | `change/TWTB8U?startDate=…&endDate=…&response=json`（每年一次） | 2006（實際資料自 2020-08） |
| 月營收最新月 | `https://openapi.twse.com.tw/v1/opendata/t187ap05_L` | — |

「沒有資料」的回應：`stat` 含「沒有符合」「查詢日期」「No Data」「請重新查詢」等字樣（`twse.is_no_data`）；正常回應 `stat == "OK"`。

**已查證、必須記住的事：** `MI_INDEX` 在 2009-01-05 以前不帶任何指數表。現用 `data/tw.db` 裡
「發行量加權股價報酬指數」2005-01-03～2008 年的資料列，來自研究階段（spike）一次性的下載，沒有任何程式保留那段做法；
更新流程無法重建這些列。所以 **`data/tw.db` 必須保留，不可刪掉重抓。**
`seed/twse_tr_index_before_2009.csv`（欄位 `date,close`，991 列）是這些 2009-01-05 以前報酬指數列的備份，從 `data/tw.db` 原樣匯出、放進版本控制。它就是更新流程無法重建的那一段；`tests/test_seed_backup.py` 檢查它和資料庫裡的列完全相同。

## 上櫃（證券櫃檯買賣中心，TPEx）

2026-11-26 對實際回應逐一確認。網站的 API 規則是 `https://www.tpex.org.tw/www/zh-tw/{action}`，
每個報表頁面的 `tables.init({action: …})` 寫著它呼叫的 action，表單的 `data-start` 寫著該頁宣稱的起始日。
參數一律加 `response=json`。

### 共通規則

- **日期格式必須是 `YYYY/MM/DD`。** 格式不對（例如 `96/01/02` 或 `20070102`）時，伺服器不報錯，而是回傳「今天」的資料。
  所以每個逐日解析函式都檢查回應的 `date` 欄（`YYYYMMDD`）等於所問的日期，不等就視為尚未公布（`NotPublished`）。
- 正常回應：`stat == "ok"`（小寫），資料在 `tables` 陣列，每張表有 `fields` 與 `data`（數字是含千分位逗號的字串）。
- **「沒有資料」不是錯誤訊息，而是 `stat == "ok"` 加上所有表格的 `data` 都是空陣列**（假日、報表尚未涵蓋的日期都一樣）。
  `dailyQuotesHis` 的沒有資料是只有 `{"date": …, "stat": "ok"}`、沒有 `html`。見 `tpex.is_no_data`。
- `stat` 不是 `ok` 的回應依共用流程重試最多 5 次後報錯。
- 舊網址（`/web/stock/aftertrading/daily_close_quotes/stk_quote_result.php?d=96/01/02` 等）現在會被轉到新版，但日期被忽略、回傳今天的資料，不可使用。
- 代號只留四位數字（`^\d{4}$`），去掉權證、ETF/ETN、債券、特別股等。興櫃股票在另一組報表（`/zh-tw/esb/…`），這裡的報表不含興櫃。

### 每日收盤行情（prices → `px`）

| 期間 | action | 格式 |
|---|---|---|
| 2007-04-23 起 | `afterTrading/dailyQuotes?date=YYYY/MM/DD` | `tables[0]`「上櫃股票行情」、`tables[1]`「管理股票」，兩張表欄位相同，都收 |
| 2007-01-02～2007-04-20 | `afterTrading/dailyQuotesHis?date=YYYY/MM/DD` | 回應的 `html` 欄是舊系統的整頁 HTML 表格；表頭一列、資料列、「管理股票」分段列、頁尾合計列 |

- 頁面 `pricing.html` 的說明：「本資訊自民國96年1月起開始提供；96年1月2日至96年4月20日資訊另頁（`pricing_hist96.html`）查詢；92年8月至95年12月資訊在 `hist.tpex.org.tw`」。
  實測 `dailyQuotes` 最早有資料的日子是 2007-04-23（2007-04-20 以前是空表），`dailyQuotesHis` 有 2007-01-02 起的資料。
  2006 年的行情只在 `https://hist.tpex.org.tw/Hist/STOCK/AFTERTRADING/DAILY_CLOSE_QUOTES/param_3104.html`
  （big5 編碼、frame 版面的靜態舊站），**本專案沒有使用**，所以上櫃 `px` 從 2007-01-02 開始（上市從 2006-01-02）。
- 2007-04-23 兩個端點都有資料；逐列比對解析結果完全相同（529 檔）。
- `type` 參數（簡報中的 `type=EW`）不影響結果（`EW`、`AL`、不給都回同樣的 13,830 列），頁面本身也不送，所以不帶。
- 讀取的欄位（兩種格式欄位位置相同）：`0 代號`、`2 收盤`、`3 漲跌`、`4 開盤`、`5 最高`、`6 最低`、`8 成交股數`、`9 成交金額(元)`。
  2010 年以前的表少了「最後買量/最後賣量」兩欄，但這幾欄位置不變；解析時檢查這幾個位置的表頭名稱。
- 單位：`成交股數` 是**股**、`成交金額(元)` 是**元**，不需換算（`均價 × 成交股數 ≈ 成交金額` 已驗算）。
  回應的 `flagField`（「千股」或「張數」）指的是「最後買量/賣量」欄，與成交股數無關。
- 價格欄的特殊寫法：`dailyQuotesHis` 在漲停價前加「♁」、跌停價前加「☉」，漲跌寫成 `+ 0.80`（符號後有空格），平盤寫 `+ 0.00`；
  `dailyQuotes` 漲跌欄尾端常有空格（`-29.00 `）。沒有成交時：2011 年以前價格欄是 `0.00`、漲跌是 `---`；近年價格是 `---`。
  解析後價格 0 或 `---` 一律存成 NULL。
- 漲跌欄是單一文字欄，由 `tpex.split_change` 轉成與上市相同的 `sign`/`chg`：
  `+x` → (`+`, x)；`-x` → (`-`, x)；零 → (`""`, 0.0)；`除息`、`除權`、`除權息`、`---`、空白（以及沒有正負號的非零數）→ (`X`, NULL)。
  上市 `data/tw.db` 的 `sign` 只有 `""`、`+`、`-`、`X` 四種；差別是上市的 `X` 列 `chg` 存 0.0，上櫃存 NULL。

### 融資融券餘額（margin → `margin`）

- `margin/balance?date=YYYY/MM/DD`，表「上櫃股票融資融券餘額」。實測最早 2007-01-02（2006 年全是空表；頁面說 92年8月～95年12月在 `hist.tpex.org.tw` 舊站，未使用）。
- 欄位（2007 與 2026 相同，共 20 欄）：`代號, 名稱, 前資餘額(張), 資買, 資賣, 現償, 資餘額, 資屬證金, 資使用率(%), 資限額, 前券餘額(張), 券賣, 券買, 券償, 券餘額, 券屬證金, 券使用率(%), 券限額, 資券相抵(張), 備註`。
- 對應：`mbuy=資買(3)`、`msell=資賣(4)`、`mrepay=現償(5)`、`mbal=資餘額(6)`、`sbal=券餘額(14)`，單位都是**張**，與上市 `MI_MARGN` 相同。
- 沒有全市場合計表，所以上櫃沒有 `margin_mkt` 資料。

### 現股當沖交易統計（daytrade → `dt`）

- `intraday/stat?type=Daily&date=YYYY/MM/DD`（頁面 `day-trading/statistics/day.html`，`data-start=20140106`）。實測 2014-01-06 有資料、2014-01-03 是空表。
- `tables[0]` 是全市場合計，`tables[1]` 是個股（第一欄 `證券代號`）。個股表欄位隨時間改變：2014 年是
  `證券代號, 證券名稱, 當日沖銷交易成交股數, …買進成交金額, …賣出成交金額`；近年在名稱後多一欄
  `暫停現股賣出後現款買進當沖註記`。所以依欄名 `當日沖銷交易成交股數` 找欄位，單位是**股**。

### 除權除息（actions，kind `exr`，每月一段 `exr-YYYYMM`）

| 期間 | action | 欄位 |
|---|---|---|
| 2008-01 起 | `bulletin/exDailyQ?startDate=YYYY/MM/DD&endDate=YYYY/MM/DD` | `0 除權息日期`（`115/07/16`）、`1 代號`、`3 除權息前收盤價`、`4 除權息參考價`… |
| 2007 年（舊資料 2000-09～2007-12） | `bulletin/exDailyQHis?startDate=…&endDate=…&code=` | `0 除權除息交易日`、`1 股票代號`、`3 漲停價格`、`4 除權參考價`、`5 跌停價格`、`6 開市交易基準價`、`7 資訊查詢連結` |

- 頁面 `announce/market/ex/cal.html`：「本資訊自民國97年1月2日起開始提供」，`exDailyQ` 查 2007 年回空表；更早的在 `ex/cal/historical.html`（`exDailyQHis`）。
- **`exDailyQHis` 沒有「除權息前收盤價」欄。** 這段期間的 `before`（事件前最後收盤價）由 `tpex.fill_before` 從已下載的 `px` 取該檔在除權息日之前最近一個有收盤價的日子；
  找不到就不存這筆。只要有找不到的列，該月要等 `prices` 階段做完該月最後一個交易日才標記完成，否則下次重抓。
  `prices` 在 `update.run` 中比 actions 先跑，所以一般情況下同一次執行就會完成。2007-01-02 當天的除權息事件因為沒有前一日行情而不會存。
- 實測 2026-07 有 318 列（含 ETF、債券 ETF，只留四位代號）。

### 減資恢復買賣參考價（kind `red`，每年一段 `red-YYYY`）

- `bulletin/revivt?startDate=YYYY/MM/DD&endDate=YYYY/MM/DD`（頁面 `announce/market/reduction/reference.html`，「本資訊自民國102年1月起開始提供」）。
  實測 2012 年是空表、2013 年有 19 筆。**上櫃 2007～2012 年的減資參考價拿不到**（上市的 `TWTAUU` 從 2011 年起有資料），這段期間的減資事件沒有 `actions` 列。
- 欄位：`0 恢復買賣日期`（`1140113`，民國年月日不分隔）、`1 股票代號`、`3 最後交易日之收盤價格`（= `before`）、`4 減資恢復買賣開始日參考價格`（= `ref`）、…、`詳細資料`（HTML）。

### 面額變更恢復買賣參考價（kind `par`，每年一段 `par-YYYY`）

- `bulletin/pvChgRslt?startDate=…&endDate=…`（頁面 `announce/market/change/reference.html`，`data-start=20190909`）。實測第一筆是 2019-09-09（6548 長科*）。
- 欄位：`0 恢復買賣日期`（`1080909`）、`1 證券代號`、`3 最後交易日之收盤價格`、`4 恢復買賣開始參考價`、…

減資與面額變更的區段從 2007 年開始逐年查詢，報表涵蓋以前的年份回空表、標記為 0 筆。區段的完成規則與上市相同：期間最後一天過了 7 天以上才標記。

### 月營收

- 逐檔歷史：FinMind `TaiwanStockMonthRevenue`，對 `px` 中出現過的代號逐檔下載（所以必須在 prices 有資料之後）。
- 最新月份：`https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O`，回傳 JSON 陣列（實測 898 筆）。欄位名稱與上市
  `t187ap05_L` 相同：`出表日期, 資料年月`（`11510` = 2026-10）`, 公司代號, 公司名稱, 產業別, 營業收入-當月營收`（千元）`, …, 備註`，
  所以沿用 `revenue.parse_openapi`。

### 起點總表（`tpex.FIRST`、`tpex.ACTIONS_FIRST`）

| 階段 | 起點 | 原因 |
|---|---|---|
| prices | 2007-01-02 | 新版 API 最早的行情；2006 年只在舊站 |
| margin | 2007-01-02 | 同上 |
| daytrade | 2014-01-06 | 報表起始日 |
| actions | 2007-01（exr 月、red/par 年） | 與行情起點一致 |

## 注意股與處置股公告（`notice` 表，`sources/notices.py`）

2026-11-27 對四個候選網址逐一實測，**四個都是交易所自己的 JSON 報表，已確認**。公告只用來顯示目前狀態，不做研究，所以只從 2026-01 起存（`notices.FIRST`），
各存進自己市場的資料庫（`data/tw.db`、`data/tpex.db`）。報表也帶「收盤價」「本益比」欄；程式不讀、不存，固定檔也已去掉這兩欄。

| 市場 | 種類 | 網址（每月查一次） | 日期格式 |
|---|---|---|---|
| 上市 | 注意 `attention` | `https://www.twse.com.tw/rwd/zh/announcement/notice?response=json&startDate=YYYYMMDD&endDate=YYYYMMDD` | 參數 `YYYYMMDD`；列內 `日期` 是 `115.06.03`（民國、點分隔） |
| 上市 | 處置 `disposition` | `https://www.twse.com.tw/rwd/zh/announcement/punish?response=json&startDate=…&endDate=…` | 列內 `公布日期` `115/05/27`；`處置起迄時間` `115/05/28～115/06/10`（全形波浪號） |
| 上櫃 | 注意 | `https://www.tpex.org.tw/www/zh-tw/bulletin/attention?startDate=YYYY/MM/DD&endDate=YYYY/MM/DD&response=json` | 參數 `YYYY/MM/DD`；列內 `公告日期` `115/06/30` |
| 上櫃 | 處置 | `https://www.tpex.org.tw/www/zh-tw/bulletin/disposal?startDate=…&endDate=…&response=json` | `公布日期` `115/06/29`；`處置起訖時間` `115/06/30~115/07/13`（半形 `~`） |

- 上市：`stat == "OK"`，`fields` 與 `data` 在最上層。使用欄位：注意 `證券代號`、`日期`、`注意交易資訊`；處置 `證券代號`、`公布日期`、`處置起迄時間`、`處置條件`、`處置措施`
  （`處置內容`、`備註` 不存）。注意回應的 `params.startDate/endDate` 會回傳所問的範圍；處置回應的 `title` 含民國日期範圍（`115/06/01 至 115/06/30`）。`count` 是證券檔數，`total` 才是列數。
- 上櫃：`stat == "ok"`，資料在 `tables[0]`（`fields`、`data`）；回應的 `date` 是 `YYYYMMDD~YYYYMMDD`。使用欄位：注意 `證券代號`、`公告日期`、`注意交易資訊`；
  處置 `證券代號`、`公布日期`、`處置起訖時間`、`處置原因`、`處置措施`。
- **「沒有資料」**：上市是 `stat == "OK"` 加上 `data: []`（`count`、`total` 為 0）；上櫃是 `stat == "ok"` 加上 `tables[0].data == []`。兩者都不是錯誤訊息。
- **日期格式錯誤**：上櫃收到 `20260601`（沒有斜線）時不報錯，而是回傳最近幾天的資料，`date` 欄會是別的範圍，所以每次都比對回應的 `date` 等於所問的 `起~迄`，不符就報錯。
  上市收到 `2026-06-01` 時回傳空內容（不是 JSON），所以一律送 `YYYYMMDD`。
- **處置查詢是依處置期間與查詢月份重疊來篩**，不是依公布日期：查 2026-06 會得到 5 月中旬公布、期間延到 6 月的列。所以解析時，處置列的期間必須和所問的月份重疊，注意列的日期必須落在所問的月份內，否則報錯（回應範圍不對）。
- 上櫃處置表在沒有處置時會放一列佔位（`證券代號` 空白、處置內容寫「本日無處置資料」），這種列略過。
- 代號全部照存（權證 `050328`、可轉債 `22331`、ETF 等）；篩到使用者持股是之後的事。
- 儲存：`notice(date, code, kind, start, end, detail)`，`date` 是公告日；注意股 `start = end = date`；處置股 `start/end` 是處置期間；`detail` 只留原因文字裡的條款標籤（`第…款`，處置另有 `第…次處置`），不重複、依出現順序以「、」連接，沒有就是空字串；原因文字其餘部分含漲跌幅等價格數字，不存、不記錄、不顯示（`notices.labels`）。`meta('notice_format')` 為 `2`；缺少或不同時，更新階段先清掉全部 `notice` 列與期間完成記號再重抓。
  同一公告日、同一檔、同一種類出現兩次時只留期間較長的一列。
- 更新：每月一段 `ntc-YYYYMM`（兩種公告同一個交易寫入，完成記號 `('notice', 'ntc-YYYYMM')`），期間最後一天過了 7 天以上才標記，未結束的月份每次重抓；起點 2026-01。
  固定檔（裁剪，欄位只留上面列出的）：`tests/fixtures/{twse_notice,twse_punish,tpex_attention,tpex_disposal}_202606.json`。

## 股票名單（`info` 表）與月營收補缺

### FinMind 股票名單

兩個資料集都不帶代號參數，一次回傳全部；2026-11-27 各抓一次，固定檔是 `tests/fixtures/finmind_stock_info.json`、`finmind_delisting.json`（裁剪）。

- `TaiwanStockInfo`（實測 4,400 列）：欄位 `industry_category, stock_id, stock_name, type, date`。`type` 是 `twse`（上市，2,419）、`tpex`（上櫃，1,401）或 `emerging`（興櫃，580，不收）。
  **一檔股票每個產業一列，同一檔會重複**（實測 1,082 檔重複，例如 2327 有「電子工業」與「電子零組件業」兩列；3629 兩列的 `date` 也不同），所以每個代號只留第一列。ETF 也在裡面（產業 `ETF`），代號規則濾掉。
- `TaiwanStockDelisting`（實測 728 列）：欄位 `date`（終止上市日）、`stock_id`、`stock_name`。

`info` 表的寫法（`sources.info.store`，每月第一次更新時，完成記號 `('info', 'YYYY-MM')`）：
- 每個資料庫只收自己市場（`market` 等於 FinMind 的 `type`）的普通股代號（`^[1-9]\d{3}$`、不含 91 開頭），加上已下市而且在自己的 `px` 出現過的代號。已下市但名單上沒有的代號 `market` 寫 `delisted`（沿用試作的寫法）。
- 既有的列只更新、不刪除；既有的 `delisted` 日期不會被清掉或改掉。舊的 `('info','all')` 完成記號是試作留下的，不再使用。

### 月營收補缺

`FinMind` 逐檔歷史偶有缺月，交易所公開資料又只補最新一個月，所以每次更新在公開資料寫入之後找出「有歷史記號、但月份有缺」的代號，重抓一次全部歷史（`revenue.gap_marks`）：
- 第一個與最後一個已存月份之間有缺月：一輩子只試一次，記號 `('revgap', '代號-hole')`。
- 最後一個已存月份早於最新已公布的月份（`signals.revenue.published_k`，每月 11 日起前一個月算已公布），而且最近 20 個交易日有成交：每個目標月份試一次，記號 `('revgap', '代號-k')`，`k = 年*12 + 月 - 1`。
- 剛抓完歷史的代號不再重抓，直接寫記號。

## 美股與總體（pick）

程式：`twsig.pick.sources_us`，資料庫 `data/pick/us.db`（`us_px`、`macro` 兩表，不進版本控制）。
全部序列都從 FRED 的 `https://fred.stlouisfed.org/graph/fredgraph.csv?id=<序列>` 取得：免金鑰、回 CSV（`observation_date,<序列>`）、整段重抓後 `INSERT OR REPLACE`。
請求間隔 1.5 秒，重試與退避同 `twsig.fetch.Fetcher`。**不要加自訂 User-Agent**：帶專案的 `fetch.UA` 時 FRED 會讓連線卡住（逾時），用 urllib 預設值就正常。
缺值寫成空字串或 `.`，兩種都略過。FRED 不認得的序列代號回 HTML（或 400/404），視為「不存在」，記在 `run()` 回傳的 `"missing"`，不重試。

**已放棄的價格來源（2026-12-01 各只試一次）：** Stooq（`stooq.com/q/d/l/?s=soxx.us&i=d`）回 HTTP 200 與一頁 JavaScript 瀏覽器驗證（「This site requires JavaScript to verify your browser」），不是 CSV；Yahoo Finance chart 端點回 HTTP 429（`Edge: Too Many Requests`）。兩者都沒有再試，也沒有繞過驗證，所以不使用。因此研究不用個別 ETF，改用 FRED 上的 Nasdaq 指數。

**`us_px`（ticker = FRED 序列代號，close = 指數水準；價格指數 `NASDAQCOM`、`NASDAQ100`、`NASDAQSOX`，其餘為報酬指數 TR）：**

| 序列 | 內容 | 首筆 |
|---|---|---|
| `NASDAQCOM` | Nasdaq Composite | 1971-02-05 |
| `NASDAQ100` | Nasdaq-100 | 1986-01-02 |
| `NASDAQSOX` | PHLX 半導體 | 2004-09-02 |
| `NASDAQNQUSB<碼>T`，碼 10、15、20、30、35、50、55、60、65 | Nasdaq US Benchmark ICB 產業總報酬 | 2011-05-24 |
| 碼 40、45 | 同上 | 2020-09-22 |
| `…10101010T`、`10101015T`、`10101020T`、`10102010T`、`10102015T`、`10102030T` | 科技次產業總報酬 | 2011-06-07 |
| `…10102020T` | 科技次產業總報酬 | 2020-09-22 |
| `…10101012T`、`10102005T`、`10102035T` | FRED 不存在（回 HTML） | — |

選取規則固定、不看後來的表現：三個大盤指數、全部 ICB 產業（兩位碼）、全部以 1010 開頭的科技次產業（八位碼，逐一請求確認）。
**多數產業指數 2011 年才開始**，所以「美股→台股」研究的可用期間是 2011-2018，不是 2007-2018。

**`macro`：** `VIXCLS`（1990-01-02）、`DFF`（1954-07-01）、`DFEDTARU` 與 `DFEDTARL`（2008-12-16，聯邦資金利率目標上下限）、`DGS10`（1962-01-02）、`DGS2`（1976-06-01）。
各序列的最後一筆是下載當天（2026-12-01）FRED 上最新的交易日（`DFEDTARU/L` 為 2026-12-01，其餘 2026-11-27 或 11-30）。
測試用 fixture：`tests/fixtures/fred_VIXCLS.csv`（前 30 列，真實回應前 30 列沒有 `.`，第 11 列的值手動改成 `.` 以測試略過缺值）、`tests/fixtures/fred_NASDAQSOX.csv`（前 30 列，含一列真實的空值）。

**`tw_idx`（櫃買指數與櫃買報酬指數，2026-12-01 查證）：** 程式 `twsig.pick.sources_tpex_index`，寫進同一個 `us.db`。
來源是櫃買中心「櫃買指數與報酬指數(月查詢)」頁（`/zh-tw/indices/stock-index/industrial/roe.html`）用的端點 `https://www.tpex.org.tw/www/zh-tw/indexInfo/ROE?date=YYYY/MM/01&response=json`：免金鑰、一個月一次請求、日期要用斜線（同 `sources/tpex.py`）。
回應 `tables[0].fields` 為 `日期`、`櫃買指數`、`櫃買報酬指數(基期:94/12/30)`；日期是民國緊湊式（`1151102`），轉成 ISO 後存；`name` 為 `櫃買指數`、`櫃買報酬指數`。頁面說明起點是民國 95 年 1 月（2006-01），報酬指數與價格指數同時開始，沒有比 2007 晚；本次只抓 2007-01 起。沒有資料的月份回 `data: []`（`stat` 為 ok）。
另有「櫃買指數(月查詢)」（`indexInfo/inx`，1999-09 起，含開高低收）但沒有報酬指數，不用。
請求間隔 `update.EXCHANGE_PAUSE`（1.7 秒）。進度記在 `done(stage="tpex_idx", key="YYYY-MM")`，過去的月份完成即標記，當月只寫入不標記。測試用 fixture：`tests/fixtures/tpex_index_200701.json`（2007-01 的真實回應）。
實際下載（2026-12-01，240 個月份請求）：兩個指數各 4891 筆，2007-01-02 至 2026-12-01；過去 239 個月已標記完成，2026-12 未標記。
