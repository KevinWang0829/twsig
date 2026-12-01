import XCTest
@testable import DeskCore

final class LayoutTests: XCTestCase {
    func testSidebarAndMinimumSize() {
        XCTAssertEqual(Layout.sidebarWidth, 184)
        XCTAssertEqual(Layout.minWidth, 880)
        XCTAssertEqual(Layout.minHeight, 560)
        XCTAssertGreaterThan(Layout.minWidth, Layout.sidebarWidth * 4)
    }

    func testThePageItemsAreTheSevenPagesInOrder() {
        XCTAssertEqual(MenuCommand.pages.map(\.detail),
                       ["go:today", "go:holdings", "go:candidates", "go:ideas", "go:scorecard", "go:settings", "go:help"])
        XCTAssertEqual(MenuCommand.pages.map(\.key), ["1", "2", "3", "4", "5", "6", "7"])
        XCTAssertEqual(MenuCommand.pages.map(\.title),
                       [Texts.goToday, Texts.goHoldings, Texts.goCandidates, Texts.goIdeas, Texts.goScorecard,
                        Texts.goSettings, Texts.goHelp])
        XCTAssertEqual(MenuCommand.settings.detail, "go:settings")
        XCTAssertEqual(MenuCommand.settings.key, ",")
        XCTAssertEqual(MenuCommand.update.detail, "update")
        XCTAssertEqual(MenuCommand.update.key, "r")
    }

    func testTheScriptDispatchesOneMenuEvent() {
        XCTAssertEqual(MenuCommand.script("go:help"),
                       "window.dispatchEvent(new CustomEvent(\"twsig:menu\", {detail: \"go:help\"}))")
        XCTAssertEqual(MenuCommand.script("update"),
                       "window.dispatchEvent(new CustomEvent(\"twsig:menu\", {detail: \"update\"}))")
        for detail in ["", "go:", "go:nope", "reload", "update\"", "go:today\"}));alert(1);//"] {
            XCTAssertNil(MenuCommand.script(detail), detail)
        }
    }
}
