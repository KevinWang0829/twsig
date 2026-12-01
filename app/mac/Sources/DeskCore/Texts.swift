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

    // The app's own update (Updater, UpdateService): the lines of a check or an install that stopped
    public static let updateFeedUnreadable = "讀不懂新版的資料"
    public static let updateNotRelease = "最新的版本還是草稿或預覽版"
    public static func updateNoAsset(_ name: String) -> String { "新版裡沒有 \(name)" }
    public static let updateBadAddress = "新版的下載位址不在 GitHub"
    public static let updateFetchFailed = "連不上 GitHub"
    public static let updateSizeMismatch = "下載的檔案大小不對"
    public static let updateDigestMismatch = "下載的檔案和 GitHub 公布的檢查碼不合"
    public static let updateUnpackFailed = "解不開下載的檔案"
    public static let updateBundleCount = "下載的檔案裡不是剛好一個 App"
    public static let updateWrongApp = "下載的不是這個 App"
    public static let updateWrongVersion = "下載的 App 版本不對"
    public static let updateIncomplete = "下載的 App 少了檔案"
    public static let updateBusy = "資料更新正在執行，等它結束再試一次"
    public static let updateSwapFailed = "換不上新的 App，原本的 App 沒有動"
    public static func updateStranded(_ path: String) -> String { "換到一半停了，原本的 App 現在在 \(path)" }
    public static let updateNoTarget = "找不到要換掉的 App"
    public static let updateNotWritable = "App 所在的資料夾不能寫入，沒辦法自己更新"
    public static let updateUnavailable = "這個 App 不會自己更新"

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
