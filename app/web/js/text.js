// Every fixed word shown on screen lives here (sentences with numbers are functions). Chinese appears nowhere else.
export const T = {
  app: "股票提醒",
  dash: "—",
  offline: "無法連線至本機伺服器",
  httpError: (status) => `伺服器回應錯誤（${status}）`,
  runTimeout: "每日更新已逾十分鐘仍未完成",
  weekdays: ["週日", "週一", "週二", "週三", "週四", "週五", "週六"],
  dayTitle: (month, day, weekday) => `${month}月${day}日 ${weekday}`,
  month: (month) => `${month} 月`,
  yearMonth: (year, month) => `${year} 年 ${month} 月`,
  navLabel: "頁面",
  // the heads of the columns that say what a row is: every table of stocks names its first columns
  col: { signal: "訊號", stock: "股票", kind: "種類", item: "項目", source: "來源" },
  forOpen: (day) => `${day} 開盤`,
  planSub: (day, kind) => `依 ${day} 收盤計算・${kind}`,
  kind: { provisional: "暫定", final: "正式" },
  market: { twse: "上市", tpex: "上櫃" },
  behindSub: (market, day) => `・${market}資料僅至 ${day}`,
  noList: "尚無清單",
  ledgerUnread: "無法讀取帳本",
  changed: "正式清單與前一晚的暫定清單不同",
  issue: {
    data_behind: (code) => `${code} 資料落後，本清單無法完整判斷`,
    changed_since_plan: (code) => `${code} 的帳目於清單產生後有異動`,
    no_price: (code) => `${code} 無報價，本次未列入買進`,
    // the stock-state statuses of docs/每日狀態格式.md section 2.2, in that document's words
    no_data: (code) => `${code} 不在上市或上櫃資料庫中，請確認代號`,
    locked: (code) => `${code} 為上櫃股票，上櫃資料尚未解鎖`,
    future_date: (code) => `${code} 的買進日晚於清單日`,
    moved_market: (code) => `${code} 曾轉換市場，兩段歷史無法銜接`,
    before_data: (code) => `${code} 的買進日早於該股票的第一筆股價`,
    not_trading: (code) => `${code} 近 60 個交易日無成交`,
  },
  update: "更新",
  dismiss: "關閉",
  dismissLine: (line) => `關閉：${line}`,
  // The engine writes its problem lines in English (docs/每日狀態格式.md); the ones a person meets in normal use are
  // said in the app's words here, any other is shown as received.
  problemText: (line) => {
    const market = { twse: "上市", tpex: "上櫃" };
    let m = /^update of (twse|tpex) failed$/.exec(line);
    if (m) return `${market[m[1]]}資料更新失敗，稍後的排程會再試一次`;
    if (line === "the update failed") return "資料更新失敗，稍後的排程會再試一次";
    m = /^backup failed: (.+): (\w+)$/.exec(line);
    if (m) return `備份失敗：${m[1]}（${m[2]}）`;
    m = /^the holiday table cannot be read/.exec(line);
    if (m) return "無法讀取休市日表";
    return line;
  },
  updating: "更新中",
  restart: "接續紀錄",
  restartConfirm: "建立新的紀錄，並自上次記錄處接續。",
  cancel: "取消",
  // the ledger is written but no list was made yet (the first list's run did not happen)
  noListYet: "帳本已建立，尚未產生清單",
  makeList: "產生清單",
  reopen: "請重新開啟股票提醒",
  nothingToday: "今日無操作",
  actionKinds: { exr: "除權息", red: "減資", par: "面額變更" },
  // In the caveat sentences "2019\u00a0年以後" is held together by a no-break space so a line never splits it.
  today: {
    section: { list: "今日操作", slots: "候選", market: "大盤", actions: "待確認" },
    // beside a heading: how many rows it has
    count: (n) => `${n} 筆`,
    // the account band: the total (its gap to 0050 is named by T.scorecard.gap, the same words on both pages)
    accountValue: "帳戶總值",
    verb: { buy: "買進", sell: "賣出" },
    head: { shares: "股數", amount: "金額（估）", reason: "原因" },
    reason: {
      exit: "跌破季線",
      trend: "趨勢規則空手",
      entry: "新候選",
      rebuy: "買回",
      idea: "點子",
      proceeds: "賣出款與現金轉入 0050",
      fund: "補足買進差額",
    },
    joiner: "・",
    untested: "未測",
    sessionsLeft: (n) => `剩餘 ${n} 天`,
    asOfClose: (day) => `依 ${day} 收盤`,
    // the breach day after 「跌破季線」, the day alone: a day with its year may break after the year (a zero-width
    // space), so 「2007/10/9」 fits a narrow cell
    breachOn: (day) => `自\u00a0${day.replace(/^(\d{4}\/)/, "$1\u200b")}`,
    done: "已記錄",
    skipped: "本次略過",
    // under the list: what the money looks like once the list is carried out, and what carrying it out costs
    summary: { after: "執行後配置", cost: "預估交易成本" },
    yuan: (amount) => `${amount} 元`,
    allocation: { stocks: "個股", core: "0050", cash: "現金", other: "其他" },
    // what a screen reader is told a bar of the money's parts is: which bar, then its parts
    mix: { now: "目前配置", after: "執行後配置" },
    shareBarLabel: (which, parts) => `${which}：${parts}`,
    listJoiner: "、",
    slotHead: { free: "空位", amount: "每檔金額" },
    slotsFree: (n) => `現在 ${n} 個`,
    perStock: (amount) => `約 ${amount} 元`,
    // beside the heading of the candidates on the Today page
    places: (n, amount) => `空位 ${n}・每檔 ${amount} 元`,
    allCandidates: "全部候選",
    candidateHead: { close: "收盤", rank: "營收百分位", distance: "距季線", level: "等級" },
    candidateKind: { rebuy: "買回", entry: "新候選" },
    picked: "已勾選",
    canPick: "可勾選",
    marketHead: { index: "加權報酬指數", dd20: "距 20 日高點", line: "200 日線", lastAlert: "最近一次急跌通知", trend: "趨勢規則" },
    // the charts of the Today page: what a screen reader is told each one is, and the names of their lines
    marketChartLabel: "加權報酬指數與 200 日線的走勢",
    legend: { index: "指數", price: "股價", line: "季線", exitLine: "賣出線（季線）" },
    // the index against its 200-day line, as a figure of the page
    lineAbove: "高於",
    lineBelow: "低於",
    // the same two sides inside the Help page's sentence (在 200 日線之上的 n 次)
    above: "之上",
    below: "之下",
    trendOff: "未啟用",
    trendOn: (core) => `啟用・${core}`,
    // the inspector (the column at the right of a wide window): its name, the way to a stock's detail view, a
    // stock's last close, the row being recorded, and the two distances among a stock's facts
    inspector: "詳細資訊",
    full: "完整資料",
    closeOn: (day) => `${day} 收盤`,
    sharesOf: (count) => `${count} 股`,
    estimate: (amount) => `估 ${amount} 元`,
    fact: { exitDistance: "距賣出線", lineDistance: "距季線" },
    coreOut: "空手",
    coreHeld: "持有",
    shockOn: (day) => `${day} 發出急跌通知`,
    shockHistory: (n, median, q1, q3) => `歷史上 ${n} 次急跌，到最低點的交易日數中位數 ${median} 天，中間一半 ${q1} 到 ${q3} 天`,
    shockSide: (side, n, median, q1, q3) => `；在 200 日線${side}的 ${n} 次，中位數 ${median} 天，中間一半 ${q1} 到 ${q3} 天`,
    sentenceEnd: "。",
    reboundOn: (day) => `${day} 是起漲日`,
    limitUp: (names) => `收漲停：${names}`,
    falseStart: (early, late) => `歷史上 ${early}（2007–2018）、${late}（2019\u00a0年以後）的起漲日，之後 20 個交易日內又破底。`,
    limitUpEvidence: (early, late, otc) =>
      `起漲日收漲停的個股之後 5 天平均較強：上市 ${early}（2007–2018）、${late}（2019\u00a0年以後），上櫃 ${otc}；扣掉成本後所剩不多，而且要買很多檔才拿得到平均。`,
  },
  // What the user types: one short phrase per kind of mistake, shown under the field.
  check: {
    required: "請輸入數字",
    whole: "須為整數",
    positiveWhole: "須為大於 0 的整數",
    positive: "須大於 0",
    negative: "不可為負數",
    date: "格式為 YYYY-MM-DD",
    after: (day) => `須晚於 ${day}`,
    future: "不可晚於今日",
    afterTakeover: "不可晚於接手日",
    code: "請輸入代號",
    codeForm: "代號僅限英文字母與數字",
    notHeld: "帳上無此股票",
    otherValue: "請輸入股數或金額",
    discount: "須大於 0 且不超過 1",
  },
  holdings: {
    section: { stocks: "個股", core: "0050", sold: "已賣出", others: "其他資產與現金", lots: "持股", lines: "帳本" },
    head: {
      shares: "股數", close: "收盤", line: "賣出線", distance: "距賣出線", since: "買進以來", core: "同期 0050",
      rank: "營收百分位", breach: "跌破日", sellDate: "賣出日", metOn: "買回成立", left: "剩餘天數", level: "等級",
      value: "金額（元）", buyDate: "買進日", cost: "成本", onPrice: "依成本", atEntry: "線下買進", date: "日期", kind: "種類", price: "價格",
    },
    noStocks: "未持有個股",
    noCore: "未持有 0050",
    cash: "現金",
    untested: "未測",
    managed: "自行管理",
    voided: "已作廢",
    back: "持股",
    chartLabel: (stock) => `${stock} 的股價與季線`,
    act: { chart: "走勢", rules: "恢復依規則", manage: "自行管理", setShares: "更正股數", voidLot: "作廢此筆", void: "作廢" },
    tools: { setCash: "對帳現金", cash: "存入／提領", other: "其他資產", trade: "記錄自行買賣", takeover: "更正接手帳目" },
    line: {
      cash: "現金", open: "接手時", buy: "買進", sell: "賣出", set_shares: "更正股數", set_cash: "對帳現金", manage: "自行管理",
      skip: "略過", pick: "勾選", unpick: "取消勾選", dividend: "股利", ack: "確認", other: "其他資產", idea: "點子",
      idea_end: "結束點子", settings: "設定", void: "作廢",
    },
    fact: {
      exit: "賣出線", revenue: "營收", notices: "注意股與處置股", crowd: "擁擠警示", rebuy: "買回",
      line: "賣出線", distance: "距賣出線", breach: "跌破日", level: "等級", month: "月份", rank: "營收百分位",
      atHigh: "創 12 個月新高", event: "事件日", score: "擁擠分數", topThird: "最擁擠的三分之一", metOn: "條件成立",
      left: "剩餘交易日", windowEnds: "窗口結束", yes: "是", no: "否", none: "無",
    },
    noticeKind: { attention: "注意股", disposition: "處置股" },
    span: (start, end) => `${start}–${end}`,
    // the caveats design section 13 lists, shown on the Help page (model/help.js); every figure comes from GET /api/rules
    exitHoldout: (late, min, early, met) =>
      `上市 2019 年以後的樣本，賣出線讓個股回檔縮小 ${late}，${met ? "達到" : "未達到"}登記的 ${min} 門檻；2007–2018 年是 ${early}。`,
    exitOtc: (level, otc) => `「${level}」是在上櫃資料上驗證的結果：回檔縮小 ${otc}。`,
    exitCost: "它是風險控制，不是獲利來源：代價是大贏家抱不完。",
    exitTested: "賣出線只在創 120 日新高那天之後買進的交易上檢驗過（上市與上櫃都是）；在別的時候買進、尤其是在線下買進的，沒有檢驗過，在線下買進的持股從第一天起就標成碰線。",
    exitBacktest: (share, full, coreFull, late, coreLate, deeper) =>
      `完整回測裡選賣出線的情境（個股 ${share}、跌破季線、不買回、趨勢規則關，多次模擬的中位數）：2007-01-02 起全期最大回檔 ${full}，0050 是 ${coreFull}；${deeper ? "但 " : ""}2019\u00a0年以後是 ${late}，0050 是 ${coreLate}${deeper ? "，比 0050 深" : ""}。`,
    exitProceeds: "賣出後的錢回到核心部位（0050）。",
    coreNone: "0050 沒有賣出線、買回條件和擁擠警示。",
    crowdNotSell: "擁擠警示不是賣出訊號；擁擠的股票之後漲更多的也變多。",
    crowdFigures: (top1, top2, all1, all2, bottom1, bottom2) =>
      `最擁擠的三分之一，之後 60 個交易日內再跌 30% 以上的比例：2007–2018 年 ${top1}、2019 年以後 ${top2}；全部事件是 ${all1} 與 ${all2}；最不擁擠的三分之一是 ${bottom1} 與 ${bottom2}。`,
    crowdReference: "上櫃股票用的是上市股票的參考資料。",
    noticesUntested: (level) => `只是把交易所公告顯示出來，${level}；處置規則在 2026 年 8 月改過，舊資料的結論不能直接套用。`,
  },
  // The reconciliation dialogs of the Holdings page.
  reconcile: {
    takeover: {
      title: "更正接手帳目", submit: "記錄", day: "接手日", kind: "接手項目", holding: "持股", cash: "現金", other: "其他資產",
      code: "接手時持有的代號", shares: "接手時的股數", cost: "接手時的每股成本", buyDate: "原買進日（選填）",
      direction: "接手時的現金", add: "補記", remove: "扣除", amount: "接手時漏記或多記的金額（元）", note: "備註",
      addNote: "補記接手時的現金", removeNote: "扣除接手時的現金",
      // a later entry decides the present figure: which one
      laterCash: (day) => `目前現金以 ${day} 的對帳為準`, laterOther: (name, day) => `目前${name}以 ${day} 的其他資產為準`,
      key: "接手時的其他資產（代號或名稱）", name: "名稱", otherShares: "接手時的股數", value: "接手時的金額（元）",
    },
    reconcileNote: "對帳",
    setCash: { title: "對帳現金", book: "帳上現金（元）", cash: "券商帳上的現金（元）", submit: "更新為此金額" },
    cash: { title: "存入／提領", amount: "金額（元）", direction: "方向", in: "存入", out: "提領", note: "備註", submit: "記錄" },
    other: {
      title: "其他資產", shares: "股數", value: "金額（元）", remove: "移除", add: "新增", key: "代號或名稱", name: "名稱",
      submit: "記錄",
    },
    trade: {
      title: "記錄自行買賣", side: "買賣別", buy: "買進", sell: "賣出", code: "代號", date: "成交日", buyDate: "買進日",
      shares: "股數", price: "成交價", cost: "每股成本", fee: "手續費", tax: "證交稅", submit: "記錄",
    },
    setShares: {
      title: (stock) => `${stock}・更正股數`, lot: (day, count) => `${day} 買進・帳上 ${count} 股`, shares: "目前股數", note: "備註",
      submit: "更正", stillShows: (count) => `帳上此筆仍為 ${count} 股`,
    },
    void: {
      title: (stock) => `${stock}・作廢`,
      line: (date, kind, count, price) => `${date}・${kind}・${count} 股・${price}`,
      confirm: "此筆紀錄將作廢，之後可重新記錄正確內容。",
      submit: "作廢",
    },
  },
  fill: {
    open: "記錄成交",
    openAll: "記錄全部成交",
    title: "記錄成交",
    submit: "記錄",
    field: { date: "成交日", shares: "股數", price: "成交價", fee: "手續費", tax: "證交稅" },
    problemOn: (stock, line) => `${stock}：${line}`,
    reread: (n) => `已重新讀取帳本：本次記錄 ${n} 筆`,
    unread: "無法重新讀取帳本，本次記錄結果尚未確認",
  },
  act: {
    on: (what, stock) => `${what} ${stock}`,
    more: "更多操作",
    skip: "本次略過",
    manage: "自行管理",
    pick: "勾選",
    unpick: "取消",
    cancel: "取消",
    draw: (kind) => `抽籤・${kind}`,
    drawn: (n) => `已抽中 ${n} 檔`,
    confirm: "確認",
    manageTitle: (stock) => `${stock}・自行管理`,
    manageConfirm: "此後清單不再列出這檔股票的賣出；可於持股頁恢復依規則。",
  },
  ack: {
    title: (stock, kind) => `${stock}・${kind}`,
    amount: "收到的現金股利（元）",
    newShares: "目前股數",
    lot: (day, count) => `${day} 買進・原 ${count} 股`,
    dividendNote: "現金股利",
    sharesNote: (kind) => `${kind}後的股數`,
  },
  // The Ideas page. The last three sentences below are facts said before buying from or ending an idea; the first
  // (design section 5.4) is on the Help page.
  ideaNotInBacktest: "此股票不在回測的買進條件內。",
  ideaBelowLine: "目前股價低於季線，依規則次日將列入賣出。",
  ideaNoPrice: "本清單無此股票報價：勾選仍會記錄，待清單取得報價後才列出買進。",
  ideaEndConfirm: "此點子將停止追蹤，紀錄保留。",
  ideas: {
    section: { open: "追蹤中", ended: "已結束" },
    register: "登記點子",
    head: { date: "登記日", source: "來源", since: "登記以來", core: "同期 0050", rank: "營收百分位" },
    state: { bought: "已買進", waiting: "待買進", belowLine: "低於季線", crowd: "擁擠", notice: "公告", untested: "未測" },
    boughtWord: { yes: "已買進", no: "未買進" },
    reason: "理由",
    wrongIf: "判斷錯誤的條件",
    act: { buy: "從點子買進", end: "結束", unpick: "取消勾選" },
    // why an idea cannot be bought from; the waiting one is the same word as its state, so it is shown once
    why: { held: "持有中", waiting: "待買進", noPlace: "無空位", cap: "個股已達上限", noList: "尚無清單", noPlan: "無法讀取清單" },
    field: { code: "代號", date: "日期", source: "來源", reason: "理由", wrongIf: "判斷錯誤的條件" },
    submit: "登記",
    check: {
      source: "請輸入來源",
      tooLong: (n) => `最多 ${n} 個字`,
      duplicate: (day) => `此股票已有 ${day} 登記的點子`,
    },
    buyTitle: (stock) => `${stock}・從點子買進`,
    amountLabel: "每檔金額",
    amount: (value) => `${value} 元`,
    endTitle: (stock) => `${stock}・結束點子`,
    endKeepsPick: (day) => `${day} 的勾選仍保留：結束點子不會取消勾選。`,
  },
  noCandidates: "本清單無候選",
  // The Candidates page. It ranks and never recommends: no word compares one row with another.
  candidates: {
    section: { candidates: "候選", mine: "排名內的持股", ranking: "營收排名" },
    left: (kind, n) => `${kind}名額 ${n} 個`,
    head: { place: "名次", ratio: "營收÷前12月最高", rank: "營收百分位", close: "收盤", distance: "距季線" },
    place: (n, total) => `第 ${n} 名／共 ${total} 檔`,
    marks: { held: "持有", candidate: "候選", idea: "點子" },
    addIdea: "加入點子",
    // what 加入點子 fills in for 來源 and 理由: the list the stock is on and the rule that put it there
    idea: {
      source: { entry: "新候選", rebuy: "買回候選", ranking: "營收排名" },
      entry: "股價創 120 日新高，營收創 12 個月新高",
      rebuy: "賣出後收盤站上季線、創 60 日新高",
      ranking: (place, ratio) => `營收排名${place}，營收÷前12月最高 ${ratio}`,
      withRank: (reason, rank) => `${reason}；營收百分位 ${rank}`,
    },
    back: "候選",
    // the labels of a candidate's own figures on its detail view that the row's head does not have
    summary: { kind: "種類", state: "勾選" },
    showAll: (n) => `顯示全部（${n} 檔）`,
    onlyTop: (n) => `僅顯示前 ${n} 名`,
    // the revenue caveat of design section 13, worded as docs/每日狀態格式.md section 5 words it: the at-high group's
    // two facts first, then the spread of the ranking with its figures (GET /api/rules revenue_evidence). The two
    // clauses without figures (組內中間那一檔仍輸大盤; the 緯創 2023 example) are fixed words: they cannot follow a
    // change of the rule file, and must be checked by hand if its revenue study is ever redone.
    revenueNote: (early, late, otc) =>
      "營收創高的這一組，歷史上提高的是勝算，不是保證；組內中間那一檔仍輸大盤；"
      + "也抓不到不靠營收創高而上漲的股票，例如緯創 2023\u00a0年漲三倍的期間，營收一直沒有創高。"
      + `營收排名最強 20% 減最弱 20%，之後 60\u00a0個交易日的超額報酬：上市 ${early}（2007–2018）、${late}（2019\u00a0年以後），上櫃 ${otc}。`,
    revenueNoteBare: "營收創高的這一組，歷史上提高的是勝算，不是保證；組內中間那一檔仍輸大盤；"
      + "也抓不到不靠營收創高而上漲的股票，例如緯創 2023\u00a0年漲三倍的期間，營收一直沒有創高。",
  },
  noScorecard: "尚無成績單",
  // The Scorecard page. It shows the engine's amounts and counts as given: no difference, ratio or share is made
  // here (ruling R24), but for the account's gap to 0050 (the one amendment of R24). The only sentences are the
  // limits that qualify a figure, one line under it.
  scorecard: {
    section: { account: "帳戶", sources: "來源統計", items: "逐筆明細", ideas: "點子", record: "紀錄" },
    sales: "賣出",
    buys: "買進",
    value: "帳戶",
    benchmark: "全數持有 0050",
    // the account less the same money all in 0050, as an amount and a share of the latter (ruling 16 of section 二十一)
    gap: "相較全數持有 0050",
    legend: { value: "帳戶", benchmark: "0050" },
    chartLabel: "帳戶與全數持有 0050 的走勢",
    from: (day) => `自 ${day} 起`,
    asOf: (day) => `計算至 ${day} 的更新`,
    provisional: (day) => `暫定資料，${day}`,
    flowHead: { date: "日期", kind: "種類", code: "代號", amount: "金額（元）" },
    flowKind: { in: "存入", out: "提領", open: "事後補記的持股" },
    source: { entry: "新候選", rebuy: "買回", idea: "點子" },
    ideaSource: (text) => `點子・${text}`,
    head: {
      bought: "已買進（次）", boughtBeat: "其中優於 0050（次）", notBought: "未買進（次）", notBoughtBeat: "其中優於 0050（次）",
      day: "清單日", close: "清單收盤", shares: "股數", fill: "成交", result: "結果", stock: "個股", core: "0050",
      source: "來源", vsOpen: "相較開盤", beat: "相較 0050",
    },
    higherHead: (day) => `至 ${day} 收盤`,
    sourcesNote: "同一股票連續列於清單計為一次；規則未給名額者不計",
    buysNote: "已買進者自成交日收盤起算，未買進者自清單日收盤起算",
    sale: { done: "已執行", self: "自行管理", open: "未執行" },
    late: (n) => `延後 ${n} 天`,
    skips: (n) => `略過 ${n} 次`,
    buy: { bought: "已買進", unpicked: "取消勾選", not_picked: "未勾選", no_slot: "規則未給名額", expired: "已過期", open: "等待中" },
    by: { auto: "自動勾選", draw: "抽籤" },
    higher: { yes: "其後走高", no: "其後未走高" },
    beat: { yes: "優於", no: "未優於" },
    lateList: "清單為事後補寫",
    fill: (day, value) => `${day}・${value}`,
    fillLate: (day, n) => `${day}（延後 ${n} 天）`,
    // a narrow cell may also break a text just before this mark (the day | （延後 n 天）・)
    breakBefore: "（",
    fillShares: (day, count, value) => `${day}・${count} 股・${value}`,
    sold: (counts) => `已賣出 ${counts} 股`,
    sinceList: "自清單日收盤起",
    showAll: (n) => `顯示全部（${n} 筆）`,
    onlyTop: (n) => `僅顯示最新 ${n} 筆`,
    ideas: { bought: "已買進", notBought: "未買進" },
    ideaHead: { date: "登記日", source: "來源", stock: "登記以來", core: "同期 0050" },
    ended: "已結束",
    counts: (days, lines) => `${days} 天・${lines} 行`,
    backfilled: (n) => `補寫 ${n} 天`,
    lateDays: (days) => `延後寫入的日期 ${days}`,
    missingDays: (days) => `缺漏的交易日 ${days}`,
    restarted: "曾接續的紀錄",
  },
  // The Settings page. The rule figures are the engine's as given (GET /api/rules): no row is ranked or preferred, and
  // the main combination's two thresholds are data words, never a verdict on the whole method.
  settingsConfirm: "自下一張清單起依此設定計算。",
  settings: {
    section: {
      rules: "規則", shares: "個股占比", trend: "長期趨勢規則", combos: "六個回測組合", version: "規則檔版本", fees: "費用",
      minOrder: "最低下單金額", update: "更新",
    },
    head: {
      share: "個股占比", trend: "趨勢規則", cagr: "年化報酬", cagrRange: "年化 較低到較高", mdd: "最大回檔",
      mddRange: "回檔 較深到較淺", switches: "進出次數", ddRatio: "回檔相對 0050", beats: "年化高於 0050",
    },
    under: (word) => `趨勢規則${word}時`,
    trendWord: { on: "啟用", off: "停用" },
    explored: "事後探索",
    current: "目前",
    main: "登記的主要組合",
    change: "套用",
    edit: "修改",
    thresholdName: { return: "報酬門檻", drawdown: "回檔門檻" },
    reached: { yes: "達到", no: "未達到" },
    threshold: (name, word) => `${name}：${word}`,
    shareTitle: (share) => `個股占比改為 ${share}`,
    trendTitle: (word) => `長期趨勢規則改為${word}`,
    // a range of two figures: words between them, never a dash beside a minus
    range: (low, high) => `${low} 到\u00a0${high}`,
    trendLevel: (level) => `等級：${level}；由使用者自行決定是否啟用。`,
    shakenOut: (early, late) => `歷史上大約一半的賣出，股票之後反而更高：2007–2018 年 ${early}、2019\u00a0年以後 ${late}。`,
    rebuyLevel: (level) => `證據等級是「${level}」，不是賣出線的等級。`,
    feeChange: (label, before, after) => `${label} ${before} → ${after}`,
    confirmEdit: "確認修改",
    rule: {
      exit: "賣出線", rebuy: "買回", revenue: "營收創高", crowd: "擁擠警示", shock: "急跌", rebound: "起漲日",
      limit_up: "漲停名單", trend: "長期趨勢", notices: "注意股與處置股",
    },
    // the trend rule's trade (docs/每日狀態格式.md section 5): its window is fixed words, its figures from GET /api/rules
    trendTrade: (offCagr, offMdd, onCagr, onMdd, switches) =>
      `回測（2007-01-02 起全期，100% 放在 0050）：關閉時年化 ${offCagr}、最大回檔 ${offMdd}；打開時年化 ${onCagr}、最大回檔 ${onMdd}，全期切換 ${switches} 次。`,
    trendTradeEnd: "回檔變小，報酬也少一些。",
    rebuyChosen: "買回是照登記的規則，在一次上市的完整回測（第 2 題）裡選出來的；上櫃檢驗只逐筆檢驗了賣出線，沒有檢驗買回。",
    rebuyFigures: (yes, no, gain, deepening, early, late) =>
      `第 2 題的數字：全期年化報酬中位數買回 ${yes}、不買回 ${no}，多 ${gain} 個百分點；最大回檔加深 ${deepening} 個百分點。`
      + `分兩段看，2007–2018 年化多 ${early} 個百分點、2019 年以後多 ${late} 個百分點；2019 年以後的上市資料已經用過好幾次，那一段偏樂觀。`,
    // docs/操作清單格式.md section 8, item by item, in its order and its words
    differences: [
      "買哪一檔：回測在候選多於空位時用抽的，報告的是 200 次的中位數。真實操作只走其中一條路（使用者勾選，或抽一次）。",
      "成交價：回測用開盤價；清單用清單日的收盤估計。使用者盤中下單的成交價會不同，成績單記下差距。",
      "整股與最低手續費：回測可以買任意金額、成本照比例。待辦清單一律用整股、手續費與稅捨去到元、手續費不低於最低手續費，小額單的成本比回測高；每檔只買金額內買得到的整股，所以實際買進的金額通常比每檔金額少一點，差額留在 0050 或現金。",
      "接手的持股：不是照規則買的，大小也不一樣。回測沒有模擬過這個起點。",
      "從點子買進的股票：不在回測的買進條件內。",
      "「本次略過」與「自行管理」：回測一跌破就賣，沒有這兩種做法。",
      "賣出線只在「創 120 日新高之後買進」的交易上檢驗過。",
      "回測本身的限制（2019 年以後的上市資料用過多次、0050 資料與投信公布數字有約 0.5 個百分點的差距等）照回測報告。",
    ],
    versionLabel: "版本",
    decidedOn: "決定日",
    fee: {
      fee_rate: "手續費率", fee_discount: "折數", fee_min: "最低手續費", tax_stock: "證交稅：個股", tax_etf: "證交稅：ETF",
      min_order: "最低下單金額",
    },
    // the one field of a fee's dialog: the unit the user types in
    feeField: {
      fee_rate: "手續費率（%）", fee_discount: "折數（0.6 是六折）", fee_min: "最低手續費（元）", tax_stock: "證交稅：個股（%）",
      tax_etf: "證交稅：ETF（%）", min_order: "最低下單金額（元）",
    },
    yuan: (amount) => `${amount} 元`,
    ranAt: "上次更新",
    marketUpdate: (market) => `${market}更新`,
    through: (market) => `${market}資料完整到`,
    result: { ok: "成功", failed: "失敗" },
  },
  // 每天幾點更新 on the Settings page (only inside the Mac app): the rows, the time dialog and what it says under its field
  schedule: {
    auto: "自動更新",
    evening: "晚上更新",
    morning: "早上確認",
    notInstalled: "未安裝",
    turnOff: "停用",
    turnOn: "啟用",
    change: "變更",
    field: "時間",
    save: "儲存",
    range: { evening: "須介於 15:00 至 22:00", morning: "須介於 07:00 至 08:30" },
    form: "時間格式如 21:30",
  },
  // The app's own version and its newer release on the Settings page (only inside the Mac app): the two rows, their
  // actions and what stands in for an action while the app works
  appUpdate: {
    version: "版本",
    latest: "新版",
    install: "更新",
    check: "檢查",
    checkNow: "檢查更新",
    checking: "檢查中",
    downloading: "下載中",
    installing: "安裝中",
  },
  // First-time setup: the user's starting account, written to the ledger once.
  downloading: "正在下載資料",
  setupConfirm: "以上內容將一次寫入帳本，且僅此一次；之後的更正請於持股頁進行。",
  setup: {
    title: "第一次設定",
    basis: (day) => `持股以 ${day} 收盤為準`,
    section: { holdings: "持股", cash: "現金", others: "其他資產" },
    head: {
      code: "代號", shares: "股數", cost: "每股成本", buyDate: "買進日（選填）", key: "代號或名稱", name: "名稱（選填）",
      value: "金額（元）",
    },
    cash: "現金（元）",
    rowLabel: (label, n) => `第 ${n} 列${label}`,
    addRow: "新增一列",
    addRowOf: (section) => `新增一列${section}`,
    choice: (group, option) => `${group} ${option}`,
    removeRow: "刪除此列",
    choose: "請選擇一項",
    submit: "產生第一張清單",
    confirmTitle: "寫入帳本",
    confirmSubmit: "寫入帳本",
    listDay: "接手日",
    rows: (n) => `${n} 筆`,
    bought: (day) => `${day} 買進`,
    holding: (code, count, cost, bought) => `${code}・${count} 股・每股 ${cost}${bought ? `・${bought}` : ""}`,
    otherValue: (label, amount) => `${label}・${amount} 元`,
    otherShares: (label, count) => `${label}・${count} 股`,
    otherBoth: (label, count, amount) => `${label}・${count} 股・${amount} 元`,
    noData: "尚無上市股價資料",
    retry: "重試",
    submitting: "正在寫入帳本",
    listing: "正在產生第一張清單",
    checking: "正在讀取帳本",
    written: (n) => `帳本目前有 ${n} 行：起始帳目已寫入，但可能僅寫入一部分；之後的更正請於持股頁進行。`,
    continue: "繼續",
    unread: "無法讀取帳本，尚未確認起始帳目是否已寫入",
    reread: "重新讀取",
  },
  // The Help page (說明): the topics whose titles no other key gives.
  help: {
    section: { market: "大盤急跌與漲停", after: "賣出之後", levels: "規則等級", differences: "和回測不一樣的地方", appUpdate: "App 的更新" },
    appUpdate: "下載版 App 每日至多檢查一次 GitHub 是否有新版。有新版時，設定頁「更新」區會出現「新版」一列；按下「更新」後，App 會下載新版、核對檔案、取代原有的 App 並重新開啟。帳本、紀錄與資料不受影響。App 所在資料夾無法寫入時無法自行更新，須手動下載新版取代。自原始碼建置的 App 不會自行更新。",
  },
  nav: {
    today: "今天",
    holdings: "持股",
    candidates: "候選",
    ideas: "點子",
    scorecard: "成績單",
    settings: "設定",
    help: "說明",
  },
};
