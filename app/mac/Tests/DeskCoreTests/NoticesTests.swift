import XCTest
@testable import DeskCore

final class NoticesTests: XCTestCase {
    func status(date: String = "2026-12-01", kind: String, open: Int, choose: Int,
                changed: Bool? = nil, failed: Bool = false, next: String = "2026-12-02") -> Status {
        Status(update: failed ? ["twse": "failed"] : ["twse": "ok"],
               data_through: ["twse": "2026-11-27"],
               current: .init(date: date, kind: kind), changed_from_provisional: changed,
               open_items: open, awaiting_choice: choose, next_session: next)
    }

    func testListDayAnnouncedOnce() {
        let s = status(kind: "provisional", open: 3, choose: 2)
        var (n, m) = Notices.afterRun(status: s, today: "2026-12-01", memory: NoticeMemory())
        XCTAssertEqual(n, [.items(day: "2026-12-02", open: 3, choose: 2, final: false)])
        (n, m) = Notices.afterRun(status: s, today: "2026-12-01", memory: m)
        XCTAssertEqual(n, [])
        let f = status(kind: "final", open: 3, choose: 2, changed: false)
        (n, m) = Notices.afterRun(status: f, today: "2026-12-02", memory: m)
        XCTAssertEqual(n, [])
        let c = status(kind: "final", open: 3, choose: 2, changed: true)
        (n, m) = Notices.afterRun(status: c, today: "2026-12-02", memory: m)
        XCTAssertEqual(n, [.changed(day: "2026-12-02", open: 3, choose: 2)])
        (n, m) = Notices.afterRun(status: c, today: "2026-12-02", memory: m)
        XCTAssertEqual(n, [])
    }

    func testFinalOnlyAndNothingToDo() {
        var (n, m) = Notices.afterRun(status: status(kind: "final", open: 1, choose: 0), today: "2026-12-02", memory: NoticeMemory())
        XCTAssertEqual(n, [.items(day: "2026-12-02", open: 1, choose: 0, final: true)])
        XCTAssertEqual(m.toldDay, "2026-12-01")
        (n, m) = Notices.afterRun(status: status(date: "2026-12-02", kind: "final", open: 0, choose: 0, next: "2026-12-03"),
                                  today: "2026-12-03", memory: m)
        XCTAssertEqual(n, [])
        XCTAssertEqual(m.toldDay, "2026-12-01")
    }

    func testEmptyThenLaterItemsAnnouncedOnce() {
        var (n, m) = Notices.afterRun(status: status(kind: "provisional", open: 0, choose: 0), today: "2026-12-01", memory: NoticeMemory())
        XCTAssertEqual(n, [])
        (n, m) = Notices.afterRun(status: status(kind: "provisional", open: 3, choose: 0), today: "2026-12-01", memory: m)
        XCTAssertEqual(n, [.items(day: "2026-12-02", open: 3, choose: 0, final: false)])
        (n, m) = Notices.afterRun(status: status(kind: "final", open: 3, choose: 0, changed: false), today: "2026-12-02", memory: m)
        XCTAssertEqual(n, [])
    }

    func testFallingCountsNeverReannounce() {
        let (_, m) = Notices.afterRun(status: status(kind: "provisional", open: 3, choose: 0), today: "2026-12-01", memory: NoticeMemory())
        let (n, _) = Notices.afterRun(status: status(kind: "provisional", open: 2, choose: 0), today: "2026-12-01", memory: m)
        XCTAssertEqual(n, [])
    }

    func testRisingCountOnFinalIsItems() {
        let (_, m) = Notices.afterRun(status: status(kind: "provisional", open: 3, choose: 0), today: "2026-12-01", memory: NoticeMemory())
        let final = status(kind: "final", open: 4, choose: 0, changed: true)
        let (n, m2) = Notices.afterRun(status: final, today: "2026-12-02", memory: m)
        XCTAssertEqual(n, [.items(day: "2026-12-02", open: 4, choose: 0, final: true)])
        let (again, _) = Notices.afterRun(status: final, today: "2026-12-02", memory: m2)
        XCTAssertEqual(again, [])
    }

    func testChangedToNothing() {
        let (_, m) = Notices.afterRun(status: status(kind: "provisional", open: 3, choose: 1), today: "2026-12-01", memory: NoticeMemory())
        let (n, m2) = Notices.afterRun(status: status(kind: "final", open: 0, choose: 0, changed: true), today: "2026-12-02", memory: m)
        XCTAssertEqual(n, [.changed(day: "2026-12-02", open: 0, choose: 0)])
        XCTAssertEqual(Notices.text(n[0], today: "2026-12-02").body, "12/2 開盤沒有操作")
        XCTAssertEqual(m2.toldOpen, 0)
    }

    func testNeverToldChangedFinalIsItems() {
        let final = status(kind: "final", open: 2, choose: 0, changed: true)
        let (n, m) = Notices.afterRun(status: final, today: "2026-12-02", memory: NoticeMemory())
        XCTAssertEqual(n, [.items(day: "2026-12-02", open: 2, choose: 0, final: true)])
        let (again, _) = Notices.afterRun(status: final, today: "2026-12-02", memory: m)
        XCTAssertEqual(again, [])
    }

    func testOldMemoryDecodes() throws {
        let json = "{\"listDay\":\"2026-12-01\",\"announcedFinal\":true,\"failedDays\":[\"2026-11-30\"],\"failingTold\":false}"
        let m = try JSONDecoder().decode(NoticeMemory.self, from: Data(json.utf8))
        XCTAssertNil(m.toldDay)
        XCTAssertEqual(m.failedDays, ["2026-11-30"])
        XCTAssertEqual(try JSONDecoder().decode(NoticeMemory.self, from: Data("{}".utf8)), NoticeMemory())
    }

    func testNoCurrentOrNoDay() {
        let (n, m) = Notices.afterRun(status: Status(), today: "2026-12-01", memory: NoticeMemory())
        XCTAssertEqual(n, [])
        XCTAssertEqual(m, NoticeMemory())
    }

    func testFailingAfterTwoDifferentDays() {
        var m = NoticeMemory()
        var n: [Notice] = []
        (n, m) = Notices.afterFailure(today: "2026-12-01", through: "2026-11-27", memory: m)
        XCTAssertEqual(n, [])
        (n, m) = Notices.afterFailure(today: "2026-12-01", through: "2026-11-27", memory: m)
        XCTAssertEqual(n, [])
        (n, m) = Notices.afterFailure(today: "2026-12-02", through: "2026-11-27", memory: m)
        XCTAssertEqual(n, [.failing(through: "2026-11-27")])
        (n, m) = Notices.afterFailure(today: "2026-12-03", through: "2026-11-27", memory: m)
        XCTAssertEqual(n, [])
        (n, m) = Notices.afterRun(status: status(kind: "provisional", open: 0, choose: 0), today: "2026-12-04", memory: m)
        XCTAssertEqual(m.failedDays, [])
        XCTAssertFalse(m.failingTold)
        (n, m) = Notices.afterFailure(today: "2026-12-05", through: nil, memory: m)
        (n, m) = Notices.afterFailure(today: "2026-12-06", through: nil, memory: m)
        XCTAssertEqual(n, [.failing(through: nil)])
    }

    func testFailedUpdateInRunContinuesToListRules() {
        var m = NoticeMemory()
        m.failedDays = ["2026-12-01"]
        let s = status(date: "2026-12-02", kind: "final", open: 1, choose: 0, failed: true, next: "2026-12-03")
        let (n, _) = Notices.afterRun(status: s, today: "2026-12-02", memory: m)
        XCTAssertEqual(n, [.failing(through: "2026-11-27"),
                           .items(day: "2026-12-03", open: 1, choose: 0, final: true)])
    }

    func testStopOncePerDay() {
        var (n, m) = Notices.afterStop(today: "2026-12-01", memory: NoticeMemory())
        XCTAssertEqual(n, [.stopped])
        (n, m) = Notices.afterStop(today: "2026-12-01", memory: m)
        XCTAssertEqual(n, [])
        (n, _) = Notices.afterStop(today: "2026-12-02", memory: m)
        XCTAssertEqual(n, [.stopped])
    }

    func testFailedRunSeenAgainAfterMidnightIsOneFailedDay() {
        // 2026-11-30 is a Monday.
        var s = status(date: "2026-11-27", kind: "provisional", open: 0, choose: 0, failed: true, next: "2026-12-01")
        s.ran_at = "2026-11-30T23:50+08:00"
        var (n, m) = Notices.afterRun(status: s, today: "2026-11-30", memory: NoticeMemory())
        XCTAssertEqual(n, [])
        (n, m) = Notices.afterRun(status: s, today: "2026-12-01", memory: m)
        XCTAssertEqual(n, [])
        XCTAssertEqual(m.failedDays, ["2026-11-30"])
        XCTAssertFalse(m.failingTold)
    }

    func testFailedStatusWithoutRanAtUsesToday() {
        let s = status(kind: "provisional", open: 0, choose: 0, failed: true)
        let (_, m) = Notices.afterRun(status: s, today: "2026-12-02", memory: NoticeMemory())
        XCTAssertEqual(m.failedDays, ["2026-12-02"])
    }

    func testTexts() {
        func t(_ n: Notice) -> [String] { let r = Notices.text(n, today: "2026-12-01"); return [r.title, r.body] }
        XCTAssertEqual(t(.items(day: "2026-12-02", open: 3, choose: 2, final: false)), ["12/2 開盤有 3 筆操作", "2 檔候選待選，暫定"])
        XCTAssertEqual(t(.items(day: "2026-12-02", open: 3, choose: 0, final: true)), ["12/2 開盤有 3 筆操作", "正式"])
        XCTAssertEqual(t(.items(day: "2026-12-02", open: 0, choose: 2, final: false)), ["12/2 開盤有 2 檔候選待選", "暫定"])
        XCTAssertEqual(t(.changed(day: "2026-12-02", open: 3, choose: 0)), ["正式清單和昨晚的暫定清單不同", "12/2 開盤有 3 筆操作"])
        XCTAssertEqual(t(.changed(day: "2026-12-02", open: 0, choose: 2)), ["正式清單和昨晚的暫定清單不同", "12/2 開盤有 2 檔候選待選"])
        XCTAssertEqual(t(.changed(day: "2026-12-02", open: 0, choose: 0)), ["正式清單和昨晚的暫定清單不同", "12/2 開盤沒有操作"])
        XCTAssertEqual(t(.failing(through: "2026-11-27")), ["資料連續兩天更新失敗", "上市資料到 11/27"])
        XCTAssertEqual(t(.failing(through: nil)), ["資料連續兩天更新失敗", ""])
        XCTAssertEqual(t(.stopped), ["紀錄核對不合，已停止更新", ""])
        XCTAssertEqual(t(.items(day: "garbage", open: 1, choose: 0, final: true))[0], "garbage 開盤有 1 筆操作")
        XCTAssertEqual(t(.items(day: "2026-01-09", open: 1, choose: 0, final: true))[0], "1/9 開盤有 1 筆操作")
    }
}
