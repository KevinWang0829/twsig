import XCTest
@testable import DeskCore

final class GuardTests: XCTestCase {
    var runner: FakeRunner!
    var prefs: FilePrefs!
    var guardian: Guard!

    override func setUpWithError() throws {
        let dir = try makeTempDir()
        runner = FakeRunner()
        prefs = FilePrefs(file: dir.appendingPathComponent("prefs.json"))
        let engine = Engine(config: testConfig(root: URL(fileURLWithPath: "/proj"), home: dir), runner: runner)
        guardian = Guard(engine: engine, prefs: prefs)
    }

    func reply(last: String, problems: [String] = []) -> String {
        let p = problems.map { "\"\($0)\"" }.joined(separator: ",")
        return "{\"last\": \(last), \"problems\": [\(p)]}"
    }

    let h3 = "{\"count\": 3, \"last_hash\": \"h3\"}"
    let h2 = "{\"count\": 2, \"last_hash\": \"h2\"}"

    func testFirstCheckStoresCopyAndNextPassesIt() {
        runner.enqueue(stdout: reply(last: h3))
        XCTAssertEqual(guardian.check(), .ok(Fingerprint(count: 3, last_hash: "h3")))
        XCTAssertFalse(runner.calls[0].arguments.contains("--count"))
        XCTAssertEqual(prefs.get("anchor.copy", Fingerprint.self), Fingerprint(count: 3, last_hash: "h3"))
        runner.enqueue(stdout: reply(last: h3))
        _ = guardian.check()
        XCTAssertEqual(Array(runner.calls[1].arguments.suffix(4)), ["--count", "3", "--hash", "h3"])
    }

    func testMismatchLeavesCopy() {
        prefs.put(Fingerprint(count: 3, last_hash: "h3"), "anchor.copy")
        runner.enqueue(status: 1, stdout: reply(last: h2, problems: ["expected: the log has 2 lines, fewer than 3", "another"]))
        XCTAssertEqual(guardian.check(), .mismatch(["expected: the log has 2 lines, fewer than 3"]))
        XCTAssertEqual(prefs.get("anchor.copy", Fingerprint.self), Fingerprint(count: 3, last_hash: "h3"))
    }

    func testOtherProblemLeavesCopy() {
        prefs.put(Fingerprint(count: 3, last_hash: "h3"), "anchor.copy")
        runner.enqueue(status: 1, stdout: reply(last: h2, problems: ["the anchor file is damaged"]))
        XCTAssertEqual(guardian.check(), .other(["the anchor file is damaged"]))
        XCTAssertEqual(prefs.get("anchor.copy", Fingerprint.self), Fingerprint(count: 3, last_hash: "h3"))
    }

    func testNullLastKeepsCopy() {
        prefs.put(Fingerprint(count: 3, last_hash: "h3"), "anchor.copy")
        runner.enqueue(stdout: reply(last: "null"))
        XCTAssertEqual(guardian.check(), .ok(nil))
        XCTAssertEqual(prefs.get("anchor.copy", Fingerprint.self), Fingerprint(count: 3, last_hash: "h3"))
    }

    func testPlainCheckNeverMovesCopyBackwards() {
        prefs.put(Fingerprint(count: 3, last_hash: "h3"), "anchor.copy")
        runner.enqueue(stdout: reply(last: h2))
        XCTAssertEqual(guardian.check(), .ok(Fingerprint(count: 2, last_hash: "h2")))
        XCTAssertEqual(prefs.get("anchor.copy", Fingerprint.self), Fingerprint(count: 3, last_hash: "h3"))
        runner.enqueue(stdout: reply(last: "{\"count\": 3, \"last_hash\": \"h3b\"}"))
        _ = guardian.check()
        XCTAssertEqual(prefs.get("anchor.copy", Fingerprint.self), Fingerprint(count: 3, last_hash: "h3b"))
    }

    func testGarbageIsUnavailable() {
        runner.enqueue(status: 1, stdout: "oops", stderr: "boom\n")
        XCTAssertEqual(guardian.check(), .unavailable(["anchor check: no answer", "boom"]))
        XCTAssertNil(prefs.data("anchor.copy"))
    }

    func testStartFailureHasNoTypeDump() {
        runner.enqueueFailure(StartFailure())
        XCTAssertEqual(guardian.check(), .unavailable(["anchor check: no answer"]))
    }

    func testAcceptAppendsAndMovesCopy() {
        let old = Fingerprint(count: 3, last_hash: "h3")
        prefs.put(old, "anchor.copy")
        runner.enqueue(stdout: reply(last: h2))
        XCTAssertEqual(guardian.accept(at: "t1"), .ok(Fingerprint(count: 2, last_hash: "h2")))
        XCTAssertFalse(runner.calls[0].arguments.contains("--count"))
        XCTAssertEqual(prefs.get("anchor.accepted", [Accepted].self),
                       [Accepted(at: "t1", old: old, new: Fingerprint(count: 2, last_hash: "h2"))])
        XCTAssertEqual(prefs.get("anchor.copy", Fingerprint.self), Fingerprint(count: 2, last_hash: "h2"))
        runner.enqueue(stdout: reply(last: "null"))
        _ = guardian.accept(at: "t2")
        XCTAssertEqual(prefs.get("anchor.accepted", [Accepted].self)?.count, 2)
        XCTAssertNil(prefs.data("anchor.copy"))
    }
}
