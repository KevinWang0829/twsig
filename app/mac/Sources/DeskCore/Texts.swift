public enum Texts {
    public static let appName = "股票提醒"

    // Notices
    public static let provisional = "暫定"
    public static let final = "正式"
    public static let partSeparator = "，"
    public static let changedTitle = "正式清單與昨晚的暫定清單不同"
    public static let failingTitle = "資料連續兩天更新失敗"
    public static let stoppedTitle = "紀錄核對不符，已停止更新"

    public static func itemsTitle(day: String, open: Int) -> String { "\(day) 開盤有 \(open) 筆操作" }
    public static func candidatesTitle(day: String, choose: Int) -> String { "\(day) 開盤有 \(choose) 檔候選待選" }
    public static func candidatesPart(choose: Int) -> String { "\(choose) 檔候選待選" }
    public static func noOperations(day: String) -> String { "\(day) 開盤無操作" }
    public static func dataThrough(day: String) -> String { "上市資料至 \(day)" }

    // App states
    public static let noProject = "找不到專案資料夾"
    public static let preparing = "準備中"
    public static let prepareFailed = "準備失敗"
    public static let mismatch = "紀錄與另存的指紋不符"
    public static let serverFailed = "無法開啟畫面"
    public static let recheck = "重新核對"
    public static let acceptCurrent = "以目前紀錄為準"
    public static let retry = "重試"
    public static let translocated = "請先將 App 移至「應用程式」資料夾後再開啟"

    // The line under the bar of the preparing state: what is happening now
    public static func step(_ step: EnvStep) -> String {
        switch step {
        case .payload: return "正在安裝程式檔案"
        case .venv: return "正在建立 Python 環境"
        case .packages: return "正在安裝套件"
        case .path: return "正在設定程式路徑"
        case .check: return "正在檢查環境"
        }
    }
    public static func payloadStep(copied: Int, of total: Int) -> String {
        "\(step(.payload))（\(grouped(copied))／\(grouped(total))）"
    }
    /// The check right after the payload was copied: it takes far longer than any later one.
    public static let firstCheck = "\(step(.check))（首次約需 20 秒）"
    public static let verifying = "正在核對紀錄"
    public static let starting = "正在啟動"

    /// A count with a comma between every three digits: 3199 is "3,199".
    public static func grouped(_ number: Int) -> String {
        let digits = Array(String(number.magnitude))
        var text = number < 0 ? "-" : ""
        for (index, digit) in digits.enumerated() {
            if index > 0 && (digits.count - index) % 3 == 0 { text.append(",") }
            text.append(digit)
        }
        return text
    }

    // The app's own update (Updater, UpdateService): the lines of a check or an install that stopped
    public static let updateFeedUnreadable = "無法解析新版資訊"
    public static let updateNotRelease = "最新版本仍為草稿或預覽版"
    public static func updateNoAsset(_ name: String) -> String { "新版未包含 \(name)" }
    public static let updateBadAddress = "新版下載位址不屬於 GitHub"
    public static let updateFetchFailed = "無法連線至 GitHub"
    public static let updateSizeMismatch = "下載檔案大小不符"
    public static let updateDigestMismatch = "下載檔案與 GitHub 公布的檢查碼不符"
    public static let updateUnpackFailed = "無法解開下載檔案"
    public static let updateBundleCount = "下載檔案內應僅有一個 App"
    public static let updateWrongApp = "下載內容並非本 App"
    public static let updateWrongVersion = "下載的 App 版本不符"
    public static let updateIncomplete = "下載的 App 檔案不完整"
    public static let updateBusy = "資料更新進行中，請於結束後重試"
    public static let updateSwapFailed = "無法取代為新版 App，原有 App 未變動"
    public static func updateStranded(_ path: String) -> String { "取代作業中斷，原有 App 目前位於 \(path)" }
    public static let updateNoTarget = "找不到要取代的 App"
    public static let updateNotWritable = "App 所在資料夾無法寫入，無法自行更新"
    public static let updateUnavailable = "此 App 不支援自行更新"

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
