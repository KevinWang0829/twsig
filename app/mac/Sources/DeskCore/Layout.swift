/// The window's layout shared with the pages (app/web/css/app.css): the sidebar's width, in points, is the
/// navigation column's width in the page (`.app { grid-template-columns: 184px … }`).
public enum Layout {
    public static let sidebarWidth = 184.0
    /// The smallest content size of the window.
    public static let minWidth = 880.0
    public static let minHeight = 560.0
}

/// One item of the app's menus that acts in the page: the page receives `detail` in a `twsig:menu` event
/// (app/web/js/route.js MENU decides what it does).
public struct MenuCommand: Equatable {
    public let title: String
    public let detail: String
    public let key: String

    /// The 前往 menu: the seven pages in the order of the navigation, ⌘1 to ⌘7.
    public static let pages: [MenuCommand] = [
        MenuCommand(title: Texts.goToday, detail: "go:today", key: "1"),
        MenuCommand(title: Texts.goHoldings, detail: "go:holdings", key: "2"),
        MenuCommand(title: Texts.goCandidates, detail: "go:candidates", key: "3"),
        MenuCommand(title: Texts.goIdeas, detail: "go:ideas", key: "4"),
        MenuCommand(title: Texts.goScorecard, detail: "go:scorecard", key: "5"),
        MenuCommand(title: Texts.goSettings, detail: "go:settings", key: "6"),
        MenuCommand(title: Texts.goHelp, detail: "go:help", key: "7"),
    ]
    /// 設定… ⌘, in the app menu: the 設定 page.
    public static let settings = MenuCommand(title: Texts.settingsItem, detail: "go:settings", key: ",")
    /// 更新資料 ⌘R: the header's update button.
    public static let update = MenuCommand(title: Texts.updateData, detail: "update", key: "r")

    /// The script that hands `detail` to the page; nil for a detail that is not one of the commands.
    public static func script(_ detail: String) -> String? {
        guard (pages + [settings, update]).contains(where: { $0.detail == detail }) else { return nil }
        return "window.dispatchEvent(new CustomEvent(\"twsig:menu\", {detail: \"\(detail)\"}))"
    }
}
