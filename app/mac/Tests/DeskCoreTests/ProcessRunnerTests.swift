import XCTest
@testable import DeskCore

final class ProcessRunnerTests: XCTestCase {
    func testCapturesOutputAndStatus() throws {
        let result = try SystemProcessRunner().run(URL(fileURLWithPath: "/bin/sh"),
                                                   ["-c", "echo out; echo err 1>&2; exit 3"], cwd: nil, timeout: 10)
        XCTAssertEqual(result.status, 3)
        XCTAssertEqual(String(decoding: result.stdout, as: UTF8.self), "out\n")
        XCTAssertEqual(String(decoding: result.stderr, as: UTF8.self), "err\n")
    }

    func testTimeoutGivesMinusOne() throws {
        let result = try SystemProcessRunner().run(URL(fileURLWithPath: "/bin/sleep"), ["30"], cwd: nil, timeout: 0.5)
        XCTAssertEqual(result.status, -1)
    }

    func testMissingExecutableThrows() {
        XCTAssertThrowsError(try SystemProcessRunner().run(URL(fileURLWithPath: "/nonexistent/x"), [], cwd: nil, timeout: 1))
    }

    func testLargeOutputOnBothPipes() throws {
        let script = "head -c 300000 /dev/zero; head -c 300000 /dev/zero 1>&2"
        let result = try SystemProcessRunner().run(URL(fileURLWithPath: "/bin/sh"), ["-c", script], cwd: nil, timeout: 30)
        XCTAssertEqual(result.status, 0)
        XCTAssertEqual(result.stdout.count, 300_000)
        XCTAssertEqual(result.stderr.count, 300_000)
    }

    func testDescendantHoldingPipeDoesNotHoldRun() throws {
        let started = Date()
        let result = try SystemProcessRunner(grace: 0.5, drainWait: 0.5).run(
            URL(fileURLWithPath: "/bin/sh"), ["-c", "trap '' TERM; sleep 8; echo y"], cwd: nil, timeout: 1)
        XCTAssertEqual(result.status, -1)
        XCTAssertLessThan(Date().timeIntervalSince(started), 5)
    }

    func testDaemonisedGrandchildDoesNotHoldRunAfterNormalExit() throws {
        let started = Date()
        let result = try SystemProcessRunner(grace: 0.5, drainWait: 0.5).run(
            URL(fileURLWithPath: "/bin/sh"), ["-c", "echo hi; sleep 8 & exit 4"], cwd: nil, timeout: 30)
        XCTAssertEqual(result.status, 4)
        XCTAssertEqual(String(decoding: result.stdout, as: UTF8.self), "hi\n")
        XCTAssertLessThan(Date().timeIntervalSince(started), 5)
    }
}
