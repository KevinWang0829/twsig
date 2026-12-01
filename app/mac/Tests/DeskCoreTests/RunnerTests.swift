import XCTest
@testable import DeskCore

final class RecordingNotifier: Notifier {
    var posts: [[String]] = []
    func post(title: String, body: String) { posts.append([title, body]) }
}

final class RecordingSignal: PageSignal {
    var count = 0
    func ran() { count += 1 }
}

final class RunnerTests: XCTestCase {
    var home: URL!
    var runner: FakeRunner!
    var prefs: FilePrefs!
    var notifier: RecordingNotifier!
    var signal: RecordingSignal!
    var sut: Runner!
    // 2026-12-01 22:00 Taipei
    let now = Taipei.date(day: "2026-12-01", HM("22:00")!)!

    override func setUpWithError() throws {
        home = try makeTempDir()
        runner = FakeRunner()
        prefs = FilePrefs(file: home.appendingPathComponent("prefs.json"))
        notifier = RecordingNotifier()
        signal = RecordingSignal()
        let engine = Engine(config: testConfig(root: URL(fileURLWithPath: "/proj"), home: home), runner: runner)
        sut = Runner(engine: engine, prefs: prefs, notifier: notifier, signal: signal)
    }

    func makeLedger() throws {
        try Data().write(to: home.appendingPathComponent("ledger.jsonl"))
    }

    let anchorOK = "{\"last\": {\"count\": 3, \"last_hash\": \"h3\"}, \"problems\": []}"
    let list = "{\"ok\": true, \"update\": {\"twse\": \"ok\"}, \"current\": {\"date\": \"2026-12-01\", \"kind\": \"provisional\"}, \"open_items\": 3, \"awaiting_choice\": 2, \"next_session\": \"2026-12-02\", \"problems\": []}"

    func subcommands() -> [String] { runner.calls.map { $0.arguments[2] } }

    func testDueRun() throws {
        try makeLedger()
        runner.enqueue(stdout: anchorOK)
        runner.enqueue(stdout: list)
        runner.enqueue(stdout: anchorOK)
        let report = sut.run(now: now)
        XCTAssertEqual(subcommands(), ["anchor", "daily", "anchor"])
        XCTAssertEqual(report.outcome, "ran")
        XCTAssertEqual(report.decision, "first")
        XCTAssertEqual(report.notices, [["12/2 開盤有 3 筆操作", "2 檔候選待選，暫定"]])
        XCTAssertEqual(notifier.posts, report.notices)
        XCTAssertEqual(signal.count, 1)
        XCTAssertEqual(prefs.get("anchor.copy", Fingerprint.self), Fingerprint(count: 3, last_hash: "h3"))
        XCTAssertEqual(prefs.get("notice.memory", NoticeMemory.self)?.toldDay, "2026-12-01")
    }

    func testNotDueRunsNothing() {
        let report = sut.run(now: now)
        XCTAssertEqual(report.outcome, "skipped")
        XCTAssertEqual(report.decision, "no ledger")
        XCTAssertTrue(runner.calls.isEmpty)
        XCTAssertEqual(signal.count, 0)
    }

    func testForceRunsAnyway() throws {
        runner.enqueue(stdout: anchorOK)
        runner.enqueue(stdout: list)
        runner.enqueue(stdout: anchorOK)
        let report = sut.run(now: now, force: true)
        XCTAssertEqual(report.outcome, "ran")
        XCTAssertEqual(subcommands(), ["anchor", "daily", "anchor"])
    }

    func testMismatchStopsWithoutDaily() throws {
        try makeLedger()
        runner.enqueue(status: 1, stdout: "{\"last\": null, \"problems\": [\"expected: the log has 2 lines, fewer than 3\"]}")
        let report = sut.run(now: now)
        XCTAssertEqual(subcommands(), ["anchor"])
        XCTAssertEqual(report.outcome, "stopped")
        XCTAssertEqual(report.guardLines, ["expected: the log has 2 lines, fewer than 3"])
        XCTAssertEqual(notifier.posts, [["紀錄核對不符，已停止更新", ""]])
        XCTAssertEqual(signal.count, 0)
    }

    func testMismatchAfterDailyStops() throws {
        try makeLedger()
        runner.enqueue(stdout: anchorOK)
        runner.enqueue(stdout: list)
        runner.enqueue(status: 1, stdout: "{\"last\": null, \"problems\": [\"expected: changed\"]}")
        let report = sut.run(now: now)
        XCTAssertEqual(report.outcome, "stopped")
        XCTAssertEqual(report.guardLines, ["expected: changed"])
        XCTAssertEqual(notifier.posts.count, 1)
    }

    func testBusyRecordsNothing() throws {
        try makeLedger()
        runner.enqueue(stdout: anchorOK)
        runner.enqueue(status: 1, stdout: "{\"ok\": false, \"problems\": [\"another run is in progress\"]}")
        let report = sut.run(now: now)
        XCTAssertEqual(report.outcome, "busy")
        XCTAssertTrue(notifier.posts.isEmpty)
        XCTAssertEqual(signal.count, 0)
        XCTAssertNil(prefs.data("notice.memory"))
    }

    func testDailyFailureCountsAndSignals() throws {
        try makeLedger()
        runner.enqueue(stdout: anchorOK)
        runner.enqueue(status: 2, stderr: "boom\n")
        let report = sut.run(now: now)
        XCTAssertEqual(report.outcome, "failed")
        XCTAssertEqual(subcommands(), ["anchor", "daily"])
        XCTAssertEqual(prefs.get("notice.memory", NoticeMemory.self)?.failedDays, ["2026-12-01"])
        XCTAssertEqual(signal.count, 1)
    }

    func testUnavailableGuardIsFailure() throws {
        try makeLedger()
        runner.enqueue(status: 1, stdout: "oops", stderr: "boom\n")
        let report = sut.run(now: now)
        XCTAssertEqual(report.outcome, "failed")
        XCTAssertEqual(report.guardLines, ["anchor check: no answer", "boom"])
        XCTAssertEqual(subcommands(), ["anchor"])
        XCTAssertEqual(signal.count, 1)
    }

    func testBackupProblemIsStillARun() throws {
        try makeLedger()
        let withProblem = list.replacingOccurrences(of: "\"problems\": []", with: "\"problems\": [\"backup failed: disk full\"]")
        runner.enqueue(stdout: anchorOK)
        runner.enqueue(status: 1, stdout: withProblem)
        runner.enqueue(stdout: anchorOK)
        let report = sut.run(now: now)
        XCTAssertEqual(report.outcome, "ran")
        XCTAssertEqual(report.notices.count, 1)
    }

    func testReportIsOneJsonLine() throws {
        let report = RunReport(decision: "due", outcome: "ran", notices: [["a", "b"]], guardLines: ["x"])
        let r = RunReport(decision: "due", outcome: "ran", notices: [["12/2 開盤有 3 筆操作", "b"]], guardLines: ["x"])
        let text = r.jsonLine()
        XCTAssertFalse(text.contains("\n"))
        XCTAssertTrue(text.contains("12/2"))
        XCTAssertFalse(text.contains("\\/"))
        XCTAssertEqual(try JSONDecoder().decode(RunReport.self, from: Data(text.utf8)), r)
        _ = report
    }

    func writeStatus(_ json: String) throws {
        try json.write(to: home.appendingPathComponent("status.json"), atomically: true, encoding: .utf8)
    }

    func testSkipWithUntoldListPostsOnce() throws {
        try makeLedger()
        let recent = ISO8601DateFormatter().string(from: now)
        _ = recent
        // ran_at after the last slot -> rule says skip
        let ranAt = "2026-12-01T21:45+08:00"
        try writeStatus(list.replacingOccurrences(of: "{\"ok\": true,", with: "{\"ok\": true, \"ran_at\": \"\(ranAt)\","))
        let first = sut.run(now: now)
        XCTAssertEqual(first.outcome, "skipped")
        XCTAssertEqual(first.notices.count, 1)
        XCTAssertEqual(notifier.posts.count, 1)
        XCTAssertTrue(runner.calls.isEmpty)
        XCTAssertEqual(signal.count, 0)
        let second = sut.run(now: now)
        XCTAssertEqual(second.outcome, "skipped")
        XCTAssertEqual(notifier.posts.count, 1)
    }

    func testNoLedgerSkipPostsNothing() throws {
        try writeStatus(list)
        let report = sut.run(now: now)
        XCTAssertEqual(report.decision, "no ledger")
        XCTAssertTrue(notifier.posts.isEmpty)
        XCTAssertTrue(runner.calls.isEmpty)
    }

    func testFirstCheckOtherStillRunsDaily() throws {
        try makeLedger()
        runner.enqueue(status: 1, stdout: "{\"last\": null, \"problems\": [\"the anchor file is damaged\"]}")
        runner.enqueue(stdout: list)
        runner.enqueue(stdout: anchorOK)
        let report = sut.run(now: now)
        XCTAssertEqual(subcommands(), ["anchor", "daily", "anchor"])
        XCTAssertEqual(report.outcome, "ran")
        XCTAssertEqual(report.guardLines, ["the anchor file is damaged"])
    }

    func testFirstCheckOtherLinesReported() throws {
        try makeLedger()
        runner.enqueue(status: 1, stdout: "{\"last\": null, \"problems\": [\"the anchor file is damaged\"]}")
        runner.enqueue(stdout: list)
        runner.enqueue(status: 1, stdout: "{\"last\": null, \"problems\": [\"the anchor file is damaged\"]}")
        let report = sut.run(now: now)
        XCTAssertEqual(report.guardLines, ["the anchor file is damaged"])
    }

    func testSecondCheckOtherAndUnavailableKeepRan() throws {
        for second in [("{\"last\": {\"count\": 9, \"last_hash\": \"h9\"}, \"problems\": [\"odd\"]}", "odd"), ("garbage", "anchor check: no answer")] {
            try setUpWithError()
            try makeLedger()
            prefs.put(Fingerprint(count: 3, last_hash: "h3"), "anchor.copy")
            runner.enqueue(stdout: anchorOK)
            runner.enqueue(stdout: list)
            runner.enqueue(status: 1, stdout: second.0)
            let report = sut.run(now: now)
            XCTAssertEqual(report.outcome, "ran")
            XCTAssertEqual(report.guardLines.first, second.1)
            XCTAssertEqual(prefs.get("anchor.copy", Fingerprint.self), Fingerprint(count: 3, last_hash: "h3"))
        }
    }

    func testFailedDaysCarryThroughInFailingNotice() throws {
        try makeLedger()
        try writeStatus("{\"data_through\": {\"twse\": \"2026-11-27\"}, \"problems\": []}")
        var memory = NoticeMemory()
        memory.failedDays = ["2026-11-30"]
        prefs.put(memory, "notice.memory")
        runner.enqueue(stdout: anchorOK)
        runner.enqueue(status: 2, stderr: "boom\n")
        let report = sut.run(now: now)
        XCTAssertEqual(report.outcome, "failed")
        XCTAssertEqual(report.notices, [["資料連續兩天更新失敗", "上市資料至 11/27"]])
    }

    func testForceWithSkipRuleRunsDaily() throws {
        try makeLedger()
        let ranAt = "2026-12-01T21:45+08:00"
        try writeStatus(list.replacingOccurrences(of: "{\"ok\": true,", with: "{\"ok\": true, \"ran_at\": \"\(ranAt)\","))
        runner.enqueue(stdout: anchorOK)
        runner.enqueue(stdout: list)
        runner.enqueue(stdout: anchorOK)
        let report = sut.run(now: now, force: true)
        XCTAssertEqual(report.decision, "done")
        XCTAssertEqual(subcommands(), ["anchor", "daily", "anchor"])
    }

    // MARK: - One run at a time across processes

    func lockedRunner(_ fake: FakeRunner, lock: URL) -> Runner {
        let engine = Engine(config: testConfig(root: URL(fileURLWithPath: "/proj"), home: home), runner: fake)
        return Runner(engine: engine, prefs: prefs, notifier: notifier, signal: signal, lockFile: lock)
    }

    func testSecondRunnerOnTheSameLockIsBusyWhileTheFirstRuns() throws {
        try makeLedger()
        let lock = home.appendingPathComponent("sub/dir/run.lock")
        let first = FakeRunner()
        first.enqueue(stdout: anchorOK)
        first.enqueue(stdout: list)
        first.enqueue(stdout: anchorOK)
        let inDaily = DispatchSemaphore(value: 0)
        let release = DispatchSemaphore(value: 0)
        first.onRun = { call in
            if call.arguments.count > 2, call.arguments[2] == "daily" {
                inDaily.signal()
                release.wait()
            }
        }
        let done = DispatchSemaphore(value: 0)
        var firstReport: RunReport?
        let firstRunner = lockedRunner(first, lock: lock)
        DispatchQueue.global().async {
            firstReport = firstRunner.run(now: self.now)
            done.signal()
        }
        XCTAssertEqual(inDaily.wait(timeout: .now() + 10), .success)

        let second = FakeRunner()
        let blocked = lockedRunner(second, lock: lock).run(now: now)
        XCTAssertEqual(blocked, RunReport(decision: "locked", outcome: "busy"))
        XCTAssertTrue(second.calls.isEmpty)

        release.signal()
        XCTAssertEqual(done.wait(timeout: .now() + 10), .success)
        XCTAssertEqual(firstReport?.outcome, "ran")

        second.enqueue(stdout: anchorOK)
        second.enqueue(stdout: list)
        second.enqueue(stdout: anchorOK)
        let after = lockedRunner(second, lock: lock).run(now: now)
        XCTAssertEqual(after.outcome, "ran")
        XCTAssertEqual(second.calls.count, 3)
    }

    func testLockIsReleasedOnEveryPath() throws {
        let lock = home.appendingPathComponent("run.lock")
        // no ledger: the early skip
        XCTAssertEqual(lockedRunner(FakeRunner(), lock: lock).run(now: now).outcome, "skipped")
        try makeLedger()
        // guard mismatch: stopped
        let mismatch = FakeRunner()
        mismatch.enqueue(stdout: "{\"last\": null, \"problems\": [\"expected: 3 lines\"]}")
        XCTAssertEqual(lockedRunner(mismatch, lock: lock).run(now: now).outcome, "stopped")
        // daily failure
        let failing = FakeRunner()
        failing.enqueue(stdout: anchorOK)
        failing.enqueue(status: 2, stderr: "boom\n")
        XCTAssertEqual(lockedRunner(failing, lock: lock).run(now: now).outcome, "failed")
        // after all of them the lock is free
        let fd = open(lock.path, O_RDWR)
        XCTAssertGreaterThanOrEqual(fd, 0)
        XCTAssertEqual(flock(fd, LOCK_EX | LOCK_NB), 0)
        flock(fd, LOCK_UN)
        close(fd)
    }

    func testUnopenableLockDoesNothing() throws {
        try makeLedger()
        // The lock's folder would sit under a file: it can be neither made nor opened.
        let lock = home.appendingPathComponent("ledger.jsonl/run.lock")
        let fake = FakeRunner()
        let report = lockedRunner(fake, lock: lock).run(now: now)
        XCTAssertEqual(report, RunReport(decision: "no lock", outcome: "failed"))
        XCTAssertTrue(fake.calls.isEmpty)
        XCTAssertTrue(notifier.posts.isEmpty)
        XCTAssertEqual(signal.count, 0)
        XCTAssertNil(prefs.data("notice.memory"))
    }
}
