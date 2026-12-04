import XCTest
@testable import DeskCore

final class RunRuleTests: XCTestCase {
    // the rule's cases are written for an evening at 21:30, whatever the standard time is
    let times = Times(evening: HM("21:30")!, morning: HM("07:00")!, enabled: true)

    func at(_ day: String, _ hm: String) -> Date { Taipei.date(day: day, HM(hm)!)! }

    func ran(_ day: String, _ hm: String, next: String? = nil, failed: Bool = false) -> Status {
        Status(ok: true, ran_at: "\(day)T\(hm)+08:00",
               update: failed ? ["twse": "failed"] : ["twse": "ok"], next_session: next)
    }

    func decide(_ now: Date, _ status: Status?, ledger: Bool = true) -> RunDecision {
        RunRule.decide(now: now, status: status, ledgerExists: ledger, times: times)
    }

    func testNoLedger() {
        XCTAssertEqual(decide(at("2026-12-01", "21:31"), nil, ledger: false), .skip("no ledger"))
        XCTAssertEqual(decide(at("2026-12-01", "21:31"), ran("2026-12-01", "07:02"), ledger: false), .skip("no ledger"))
    }

    func testFirst() {
        XCTAssertEqual(decide(at("2026-12-01", "21:31"), nil), .run("first"))
        XCTAssertEqual(decide(at("2026-12-01", "21:31"), Status()), .run("first"))
    }

    func testDueAfterEvening() {
        XCTAssertEqual(decide(at("2026-12-01", "21:31"), ran("2026-12-01", "07:02")), .run("due"))
    }

    func testWaitThenRetry() {
        let s = ran("2026-12-01", "21:32", next: "2026-12-01")
        XCTAssertEqual(decide(at("2026-12-01", "21:45"), s), .skip("wait"))
        XCTAssertEqual(decide(at("2026-12-01", "22:01"), s), .run("retry"))
    }

    func testDoneWhenNextSessionIsLater() {
        XCTAssertEqual(decide(at("2026-12-01", "22:01"), ran("2026-12-01", "21:32", next: "2026-12-02")), .skip("done"))
    }

    func testTheNewestPricesDecideNotTheCurrentList() {
        // in the evening the current list is still the morning's final one (its open is today), but the newest
        // prices are in: nothing to retry
        var s = ran("2026-12-01", "21:32", next: "2026-12-01")
        s.latest = Status.Latest(date: "2026-12-01", kind: "provisional", next_session: "2026-12-02")
        XCTAssertEqual(decide(at("2026-12-01", "22:01"), s), .skip("done"))
        // the newest prices are still yesterday's: retried
        s.latest = Status.Latest(date: "2026-11-30", kind: "final", next_session: "2026-12-01")
        XCTAssertEqual(decide(at("2026-12-01", "22:01"), s), .run("retry"))
    }

    func testBeforeEveningIsNotStale() {
        let s = ran("2026-12-01", "21:32", next: "2026-12-01")
        XCTAssertEqual(decide(at("2026-12-02", "06:59"), s), .skip("done"))
        XCTAssertEqual(decide(at("2026-12-02", "07:00"), s), .run("due"))
    }

    func testWeekend() {
        let s = ran("2026-12-05", "21:31", next: "2026-12-07")
        XCTAssertEqual(decide(at("2026-12-05", "22:01"), s), .skip("done"))
    }

    func testUpdateFailedRetry() {
        XCTAssertEqual(decide(at("2026-12-01", "10:30"), ran("2026-12-01", "10:00", failed: true)), .run("retry"))
        XCTAssertEqual(decide(at("2026-12-01", "10:10"), ran("2026-12-01", "10:00", failed: true)), .skip("wait"))
    }

    func testMacOffForDays() {
        XCTAssertEqual(decide(at("2026-12-01", "10:00"), ran("2026-11-27", "21:31")), .run("due"))
    }

    func testDueUsesYesterdayAcrossMidnight() {
        // 00:30 on the 2nd: the latest slot is yesterday's evening 21:30.
        XCTAssertEqual(decide(at("2026-12-02", "00:30"), ran("2026-12-01", "21:00")), .run("due"))
        XCTAssertEqual(decide(at("2026-12-02", "00:30"), ran("2026-12-01", "21:35")), .skip("done"))
    }

    func testDisabledScheduleStillCatchesUp() {
        var t = times
        t.enabled = false
        XCTAssertEqual(RunRule.decide(now: at("2026-12-01", "21:31"), status: ran("2026-12-01", "07:02"),
                                      ledgerExists: true, times: t), .run("due"))
    }

    func testClockSetBack() {
        let now = at("2026-12-01", "22:01")
        XCTAssertEqual(decide(now, ran("2026-12-05", "10:00", next: "2026-12-07")), .run("first"))
        var s = ran("2026-12-01", "21:35", next: "2026-12-02")
        s.ran_at = "2026-12-01T22:01+08:00"
        XCTAssertEqual(decide(now.addingTimeInterval(-30), s), .skip("done"))
    }
}
