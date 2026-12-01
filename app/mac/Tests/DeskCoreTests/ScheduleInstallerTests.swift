import XCTest
@testable import DeskCore

final class ScheduleInstallerTests: XCTestCase {
    let bytes = Data("plist-bytes".utf8)

    func testStateAbsentCurrentStale() throws {
        let dir = try makeTempDir()
        let installer = ScheduleInstaller(agentsDir: dir, uid: 501, runner: FakeRunner())
        XCTAssertEqual(installer.state(expected: bytes), .absent)
        try bytes.write(to: dir.appendingPathComponent("local.twsig.desk.daily.plist"))
        XCTAssertEqual(installer.state(expected: bytes), .current)
        XCTAssertEqual(installer.state(expected: Data("other".utf8)), .stale)
    }

    func testInstallWritesAndCallsLaunchctl() throws {
        let dir = try makeTempDir().appendingPathComponent("LaunchAgents")
        let runner = FakeRunner()
        let installer = ScheduleInstaller(agentsDir: dir, uid: 501, runner: runner)
        let problems = installer.install(bytes)
        XCTAssertEqual(problems, [])
        let path = dir.appendingPathComponent("local.twsig.desk.daily.plist").path
        XCTAssertEqual(try Data(contentsOf: URL(fileURLWithPath: path)), bytes)
        XCTAssertEqual(runner.calls.map { $0.executable }, ["/bin/launchctl", "/bin/launchctl"])
        XCTAssertEqual(runner.calls.map { $0.arguments },
                       [["bootout", "gui/501/local.twsig.desk.daily"], ["bootstrap", "gui/501", path]])
        let left = try FileManager.default.contentsOfDirectory(atPath: dir.path)
        XCTAssertEqual(left, ["local.twsig.desk.daily.plist"])
    }

    func testBootoutFailureIsIgnored() throws {
        let dir = try makeTempDir()
        let runner = FakeRunner()
        runner.enqueue(status: 3, stderr: "Boot-out failed: 3: No such process")
        runner.enqueue(status: 0)
        XCTAssertEqual(ScheduleInstaller(agentsDir: dir, uid: 501, runner: runner).install(bytes), [])
    }

    func testBootstrapFailureReturnsLinesAndKeepsFile() throws {
        let dir = try makeTempDir()
        let runner = FakeRunner()
        runner.enqueue(status: 0)
        runner.enqueue(status: 5, stderr: "Bootstrap failed: 5\n")
        runner.enqueue(status: 5, stderr: "Bootstrap failed: 5\nInput/output error\n")
        var waits: [TimeInterval] = []
        let installer = ScheduleInstaller(agentsDir: dir, uid: 501, runner: runner, wait: { waits.append($0) })
        let problems = installer.install(bytes)
        XCTAssertEqual(problems, ["Bootstrap failed: 5", "Input/output error"])
        XCTAssertEqual(waits, [1])
        XCTAssertEqual(runner.calls.map { $0.arguments.first }, ["bootout", "bootstrap", "bootstrap"])
        XCTAssertEqual(installer.state(expected: bytes), .current)
    }

    func testBootstrapIsTriedOnceMoreAfterAWait() throws {
        let dir = try makeTempDir()
        let runner = FakeRunner()
        runner.enqueue(status: 0)
        runner.enqueue(status: 5, stderr: "Bootstrap failed: 5\n")
        runner.enqueue(status: 0)
        var waits: [TimeInterval] = []
        let installer = ScheduleInstaller(agentsDir: dir, uid: 501, runner: runner, wait: { waits.append($0) })
        XCTAssertEqual(installer.install(bytes), [])
        XCTAssertEqual(waits, [1])
        let path = dir.appendingPathComponent("local.twsig.desk.daily.plist").path
        XCTAssertEqual(runner.calls.map { $0.arguments },
                       [["bootout", "gui/501/local.twsig.desk.daily"], ["bootstrap", "gui/501", path],
                        ["bootstrap", "gui/501", path]])
    }

    func testASucceedingBootstrapNeverWaits() throws {
        let dir = try makeTempDir()
        var waits: [TimeInterval] = []
        let installer = ScheduleInstaller(agentsDir: dir, uid: 501, runner: FakeRunner(), wait: { waits.append($0) })
        XCTAssertEqual(installer.install(bytes), [])
        XCTAssertEqual(waits, [])
    }

    func testBootstrapStartFailureReturnsALine() throws {
        let dir = try makeTempDir()
        let runner = FakeRunner()
        runner.enqueue(status: 0)
        runner.enqueueFailure(StartFailure())
        runner.enqueueFailure(StartFailure())
        let installer = ScheduleInstaller(agentsDir: dir, uid: 501, runner: runner, wait: { _ in })
        XCTAssertEqual(installer.install(bytes).count, 1)
        XCTAssertEqual(runner.calls.count, 3)
    }

    func testRemove() throws {
        let dir = try makeTempDir()
        let runner = FakeRunner()
        let installer = ScheduleInstaller(agentsDir: dir, uid: 501, runner: runner)
        _ = installer.install(bytes)
        runner.calls = []
        runner.enqueue(status: 3, stderr: "No such process")
        XCTAssertEqual(installer.remove(), [])
        XCTAssertEqual(runner.calls.map { $0.arguments }, [["bootout", "gui/501/local.twsig.desk.daily"]])
        XCTAssertEqual(installer.state(expected: bytes), .absent)
        XCTAssertEqual(installer.remove(), [])
    }

    func testNilRunnerWritesFilesOnly() throws {
        let dir = try makeTempDir()
        let installer = ScheduleInstaller(agentsDir: dir, uid: 501, runner: nil)
        XCTAssertEqual(installer.install(bytes), [])
        XCTAssertEqual(installer.state(expected: bytes), .current)
        XCTAssertEqual(installer.remove(), [])
        XCTAssertEqual(installer.state(expected: bytes), .absent)
    }

    func testEmptyPlistRefused() throws {
        let dir = try makeTempDir()
        let installer = ScheduleInstaller(agentsDir: dir, uid: 501, runner: nil)
        XCTAssertEqual(installer.install(Data()).count, 1)
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: dir.path), [])
    }

    func testFailedWriteReturnsLineAndLeavesNoTemp() throws {
        let dir = try makeTempDir()
        let target = dir.appendingPathComponent("local.twsig.desk.daily.plist")
        try Data("old".utf8).write(to: target)
        try FileManager.default.setAttributes([.posixPermissions: 0o500], ofItemAtPath: dir.path)
        defer { try? FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: dir.path) }
        let problems = ScheduleInstaller(agentsDir: dir, uid: 501, runner: nil).install(bytes)
        XCTAssertEqual(problems.count, 1)
        let names = try FileManager.default.contentsOfDirectory(atPath: dir.path)
        XCTAssertEqual(names, ["local.twsig.desk.daily.plist"])
        XCTAssertEqual(try Data(contentsOf: target), Data("old".utf8))
    }

    func testLoadedAsksLaunchctlPrintOnly() throws {
        let dir = try makeTempDir()
        let runner = FakeRunner()
        runner.enqueue(status: 0)
        runner.enqueue(status: 113)
        runner.enqueueFailure(StartFailure())
        let installer = ScheduleInstaller(agentsDir: dir, uid: 501, runner: runner)
        XCTAssertEqual(installer.loaded(), true)
        XCTAssertEqual(installer.loaded(), false)
        XCTAssertEqual(installer.loaded(), false)
        XCTAssertEqual(runner.calls.map { $0.executable }, Array(repeating: "/bin/launchctl", count: 3))
        XCTAssertEqual(runner.calls.map { $0.arguments }, Array(repeating: ["print", "gui/501/local.twsig.desk.daily"], count: 3))
        XCTAssertNil(ScheduleInstaller(agentsDir: dir, uid: 501, runner: nil).loaded())
    }
}
