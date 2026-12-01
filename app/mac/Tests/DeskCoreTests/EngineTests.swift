import XCTest
@testable import DeskCore

final class EngineTests: XCTestCase {
    var root: URL!
    var home: URL!
    var runner: FakeRunner!

    override func setUpWithError() throws {
        root = URL(fileURLWithPath: "/proj", isDirectory: true)
        home = try makeTempDir()
        runner = FakeRunner()
    }

    func engine(noUpdate: Bool = false) -> Engine {
        Engine(config: testConfig(root: root, home: home, noUpdate: noUpdate), runner: runner)
    }

    func testAnchorCheckArguments() throws {
        runner.enqueue(stdout: "{\"last\": null, \"problems\": []}\n")
        let report = try engine().anchorCheck(expect: nil)
        XCTAssertEqual(report, AnchorReport(problems: [], last: nil))
        XCTAssertEqual(runner.calls, [FakeRunner.Call(
            executable: "/proj/.venv/bin/python",
            arguments: ["-m", "twsig", "anchor", "check", "--home", home.path, "--anchor", home.appendingPathComponent("anchor.jsonl").path],
            cwd: "/proj")])
    }

    func testAnchorCheckWithExpectAndLast() throws {
        runner.enqueue(stdout: "{\"last\": {\"at\": \"t\", \"count\": 12, \"last_hash\": \"abc\", \"last_date\": \"2026-11-30\"}, \"problems\": []}")
        let report = try engine().anchorCheck(expect: Fingerprint(count: 12, last_hash: "abc"))
        XCTAssertEqual(report.last, Fingerprint(count: 12, last_hash: "abc", last_date: "2026-11-30", at: "t"))
        XCTAssertEqual(Array(runner.calls[0].arguments.suffix(4)), ["--count", "12", "--hash", "abc"])
    }

    func testAnchorCheckExitOneStillParses() throws {
        runner.enqueue(status: 1, stdout: "{\"last\": null, \"problems\": [\"expected: count 3\"]}\n")
        XCTAssertEqual(try engine().anchorCheck(expect: nil).problems, ["expected: count 3"])
    }

    func testAnchorCheckGarbageThrows() {
        runner.enqueue(status: 1, stdout: "oops", stderr: "Traceback\nboom\n")
        XCTAssertThrowsError(try engine().anchorCheck(expect: nil)) {
            XCTAssertEqual($0 as? EngineError, .unreadable(["Traceback", "boom"]))
        }
    }

    func testDailyArguments() {
        runner.enqueue(stdout: "{\"problems\": []}")
        _ = engine().daily()
        let base = ["-m", "twsig", "daily", "--home", home.path, "--anchor", home.appendingPathComponent("anchor.jsonl").path]
        XCTAssertEqual(runner.calls[0].arguments, base)
        runner.enqueue(stdout: "{\"problems\": []}")
        _ = engine(noUpdate: true).daily()
        XCTAssertEqual(runner.calls[1].arguments, base + ["--no-update"])
        XCTAssertEqual(runner.calls[1].cwd, "/proj")
    }

    func testDailyOutcomes() {
        runner.enqueue(status: 1, stdout: "{\"ok\": false, \"problems\": [\"update of twse failed\"]}\n")
        XCTAssertEqual(engine().daily(), .status(Status(ok: false, problems: ["update of twse failed"])))
        runner.enqueue(status: 1, stdout: "{\"ok\": false, \"problems\": [\"another run is in progress\"]}")
        XCTAssertEqual(engine().daily(), .busy)
        runner.enqueue(status: 1, stdout: "{\"problems\": [\"another run is in progress\", \"x\"]}")
        XCTAssertEqual(engine().daily(), .status(Status(problems: ["another run is in progress", "x"])))
        runner.enqueue(status: 1, stdout: "", stderr: "Traceback\nboom")
        XCTAssertEqual(engine().daily(), .failed(["Traceback", "boom"]))
        runner.enqueue(status: 0, stdout: "not json", stderr: "bad")
        XCTAssertEqual(engine().daily(), .failed(["bad"]))
        runner.enqueue(status: -1)
        XCTAssertEqual(engine().daily(), .failed(["daily: no answer (exit -1)"]))
        runner.enqueueFailure(StartFailure())
        guard case .failed(let lines) = engine().daily() else { return XCTFail("expected failed") }
        XCTAssertFalse(lines.isEmpty)
    }

    func testReadStatus() throws {
        XCTAssertNil(engine().readStatus())
        let file = home.appendingPathComponent("status.json")
        try Data("{\"ok\": true, \"open_items\": 2, \"problems\": []}".utf8).write(to: file)
        XCTAssertEqual(engine().readStatus(), Status(ok: true, open_items: 2))
        try Data("{".utf8).write(to: file)
        XCTAssertNil(engine().readStatus())
    }

    func testLedgerExists() throws {
        XCTAssertFalse(engine().ledgerExists)
        try Data().write(to: home.appendingPathComponent("ledger.jsonl"))
        XCTAssertTrue(engine().ledgerExists)
    }
}
