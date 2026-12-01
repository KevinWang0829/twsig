import XCTest
@testable import DeskCore

final class StatusTests: XCTestCase {
    func testDecodesEngineFixture() throws {
        let repo = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
        let data = try Data(contentsOf: repo.appendingPathComponent("app/tests/fixtures/week.json"))
        let object = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        let statusObject = try XCTUnwrap(object["/api/status"])
        let status = try JSONDecoder().decode(Status.self, from: JSONSerialization.data(withJSONObject: statusObject))
        XCTAssertEqual(status.ok, true)
        XCTAssertEqual(status.ran_at, "2008-01-02T07:30+08:00")
        XCTAssertEqual(status.update, ["twse": "ok", "tpex": "ok"])
        XCTAssertEqual(status.ledger, "ok")
        XCTAssertEqual(status.data_through?["twse"], "2008-01-01")
        XCTAssertEqual(status.current, Status.Current(date: "2008-01-01", kind: "final"))
        XCTAssertNil(status.provisional)
        XCTAssertEqual(status.changed_from_provisional, false)
        XCTAssertEqual(status.open_items, 3)
        XCTAssertEqual(status.awaiting_choice, 2)
        XCTAssertEqual(status.next_session, "2008-01-02")
        XCTAssertEqual(status.problems, [])
        XCTAssertFalse(status.updateFailed)
    }

    func testReducedStatus() throws {
        let status = try JSONDecoder().decode(Status.self, from: Data("{\"problems\": []}".utf8))
        XCTAssertEqual(status, Status())
        let none = try JSONDecoder().decode(Status.self, from: Data("{\"extra\": 1, \"data_through\": {\"twse\": null}}".utf8))
        XCTAssertEqual(none.problems, [])
        XCTAssertNotNil(none.data_through)
        XCTAssertNil(none.data_through?["twse"] ?? nil)
    }

    func testRanAt() {
        let status = Status(ran_at: "2026-12-01T21:31+08:00")
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        let parts = calendar.dateComponents([.year, .month, .day, .hour, .minute], from: status.ranAt ?? .distantPast)
        XCTAssertEqual([parts.year, parts.month, parts.day, parts.hour, parts.minute], [2026, 12, 1, 13, 31])
        XCTAssertNil(Status().ranAt)
    }

    func testUpdateFailed() {
        XCTAssertTrue(Status(update: ["twse": "ok", "tpex": "failed"]).updateFailed)
        XCTAssertFalse(Status(update: nil).updateFailed)
    }
}
