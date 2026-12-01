public enum Texts {
    public static let appName = "股票提醒"

    // Notices
    public static let provisional = "暫定"
    public static let final = "正式"
    public static let partSeparator = "，"
    public static let changedTitle = "正式清單和昨晚的暫定清單不同"
    public static let failingTitle = "資料連續兩天更新失敗"
    public static let stoppedTitle = "紀錄核對不合，已停止更新"

    public static func itemsTitle(day: String, open: Int) -> String { "\(day) 開盤有 \(open) 筆操作" }
    public static func candidatesTitle(day: String, choose: Int) -> String { "\(day) 開盤有 \(choose) 檔候選待選" }
    public static func candidatesPart(choose: Int) -> String { "\(choose) 檔候選待選" }
    public static func noOperations(day: String) -> String { "\(day) 開盤沒有操作" }
    public static func dataThrough(day: String) -> String { "上市資料到 \(day)" }

    // App states
    public static let noProject = "找不到專案資料夾"
    public static let preparing = "準備中"
    public static let prepareFailed = "準備失敗"
    public static let mismatch = "紀錄和另存的指紋不合"
    public static let serverFailed = "無法開啟畫面"
    public static let recheck = "再核對"
    public static let acceptCurrent = "以現在的紀錄為準"
    public static let retry = "再試一次"
    public static let translocated = "請先把 App 移到「應用程式」資料夾，再打開"

    public static func step(_ step: EnvStep) -> String {
        switch step {
        case .payload: return "安裝程式檔案"
        case .venv: return "建立 Python 環境"
        case .packages: return "安裝套件"
        case .path: return "設定程式路徑"
        case .check: return "檢查環境"
        }
    }

    // Menus
    public static let about = "關於"
    public static let quit = "結束"
    public static let hide = "隱藏"
    public static let closeWindow = "關閉視窗"
    public static let editMenu = "編輯"
    public static let undo = "復原"
    public static let redo = "重做"
    public static let cut = "剪下"
    public static let copy = "拷貝"
    public static let paste = "貼上"
    public static let selectAll = "全選"
    public static let viewMenu = "顯示方式"
    public static let reload = "重新載入"
    public static let updateData = "更新資料"
    public static let settingsItem = "設定…"
    public static let goMenu = "前往"
    public static let goToday = "今天"
    public static let goHoldings = "持股"
    public static let goCandidates = "候選"
    public static let goIdeas = "點子"
    public static let goScorecard = "成績單"
    public static let goSettings = "設定"
    public static let goHelp = "說明"
    public static let windowMenu = "視窗"
    public static let minimize = "縮到最小"
    public static let zoom = "縮放"
}
