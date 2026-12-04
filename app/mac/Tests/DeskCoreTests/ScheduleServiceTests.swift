import XCTest
@testable import DeskCore

final class ScheduleServiceTests: XCTestCase {
    var prefs: FilePrefs!
    var agents: URL!
    let taipei = TimeZone(identifier: "Asia/Taipei")!

    override func setUpWithError() throws {
        let dir = try makeTempDir()
        prefs = FilePrefs(file: dir.appendingPathComponent("prefs.json"))
        agents = dir.appendingPathComponent("agents")
    }

    var file: URL { agents.appendingPathComponent("local.twsig.desk.daily.plist") }

    func service(zone: TimeZone? = nil, runner: ProcessRunner? = nil) -> ScheduleService {
        ScheduleService(prefs: prefs, installer: ScheduleInstaller(agentsDir: agents, uid: 501, runner: runner, wait: { _ in }),
                        program: "/x/Desk", logFile: agents.deletingLastPathComponent().appendingPathComponent("logs/run.log").path,
                        zone: { zone ?? self.taipei })
    }

    func slots(_ data: Data) throws -> [[String: Int]] {
        let object = try PropertyListSerialization.propertyList(from: data, format: nil) as? [String: Any]
        return object?["StartCalendarInterval"] as? [[String: Int]] ?? []
    }

    func testGetOnEmptyPrefsIsTheStandardTimesNotInstalled() {
        XCTAssertEqual(service().get(),
                       ScheduleReply(evening: "15:30", morning: "07:00", enabled: true, state: "absent", problems: []))
    }

    func testUndecodableStoredTimesAreTheStandardOnes() {
        prefs.set(Data("{\"evening\": 3}".utf8), "times")
        let reply = service().get()
        XCTAssertEqual([reply.evening, reply.morning], ["15:30", "07:00"])
        XCTAssertTrue(reply.enabled)
    }

    func testSetStoresAndWritesTheFiveSlots() throws {
        let reply = service().set(evening: "20:00", morning: "07:30", enabled: true)
        XCTAssertEqual(reply, ScheduleReply(evening: "20:00", morning: "07:30", enabled: true, state: "current", problems: []))
        XCTAssertEqual(prefs.get("times", Times.self),
                       Times(evening: HM("20:00")!, morning: HM("07:30")!, enabled: true))
        XCTAssertEqual(try slots(Data(contentsOf: file)), [
            ["Hour": 7, "Minute": 30], ["Hour": 20, "Minute": 0], ["Hour": 20, "Minute": 30],
            ["Hour": 21, "Minute": 0], ["Hour": 21, "Minute": 30],
        ])
        XCTAssertEqual(service().get().state, "current")
    }

    func testOutOfRangeIsRefusedAndNothingWritten() throws {
        _ = service().set(evening: "20:00", morning: "07:30", enabled: true)
        let before = try Data(contentsOf: file)
        let reply = service().set(evening: "23:00", morning: "07:30", enabled: true)
        XCTAssertEqual(reply, ScheduleReply(evening: "20:00", morning: "07:30", enabled: true, state: "current",
                                            problems: ["evening"]))
        XCTAssertEqual(prefs.get("times", Times.self)?.evening, HM("20:00"))
        XCTAssertEqual(try Data(contentsOf: file), before)
    }

    func testUnreadableTimesAreRefused() {
        let reply = service().set(evening: "9pm", morning: "6:00", enabled: true)
        XCTAssertEqual(reply.problems, ["evening", "morning"])
        XCTAssertEqual([reply.evening, reply.morning], ["15:30", "07:00"])
        XCTAssertNil(prefs.data("times"))
        XCTAssertFalse(FileManager.default.fileExists(atPath: file.path))
    }

    func testDisablingRemovesTheFile() {
        _ = service().set(evening: "20:00", morning: "07:30", enabled: true)
        let reply = service().set(evening: "20:00", morning: "07:30", enabled: false)
        XCTAssertEqual(reply, ScheduleReply(evening: "20:00", morning: "07:30", enabled: false, state: "off", problems: []))
        XCTAssertFalse(FileManager.default.fileExists(atPath: file.path))
        XCTAssertEqual(prefs.get("times", Times.self)?.enabled, false)
    }

    func testAChangedZoneIsStale() {
        _ = service().set(evening: "21:30", morning: "07:00", enabled: true)
        XCTAssertEqual(service(zone: TimeZone(identifier: "UTC")!).get().state, "stale")
    }

    func testInstallProblemsComeBackWithTheNewValuesKept() {
        let runner = FakeRunner()
        runner.enqueue(status: 0)
        runner.enqueue(status: 5, stderr: "Bootstrap failed: 5\n")
        runner.enqueue(status: 5, stderr: "Bootstrap failed: 5\n")
        let reply = service(runner: runner).set(evening: "20:00", morning: "07:00", enabled: true)
        XCTAssertEqual(reply.problems, ["install: Bootstrap failed: 5"])
        XCTAssertEqual(reply.evening, "20:00")
        XCTAssertEqual(prefs.get("times", Times.self)?.evening, HM("20:00"))
    }

    func testTheZoneIsReadOnEachCall() {
        var zone = taipei
        let s = ScheduleService(prefs: prefs, installer: ScheduleInstaller(agentsDir: agents, uid: 501, runner: nil),
                                program: "/x/Desk", logFile: "/x/run.log", zone: { zone })
        _ = s.set(evening: "21:30", morning: "07:00", enabled: true)
        XCTAssertEqual(s.get().state, "current")
        zone = TimeZone(identifier: "UTC")!
        XCTAssertEqual(s.get().state, "stale")
    }

    func testTheTimesKeyIsDefinedOnce() {
        XCTAssertEqual(Times.prefsKey, "times")
    }

    // ---- sync (the app's start) and the remembered install problems

    func testSyncOnEmptyPrefsInstallsTheStandardAgent() throws {
        let runner = FakeRunner()
        let s = service(runner: runner)
        XCTAssertEqual(s.sync(), [])
        XCTAssertEqual(try slots(Data(contentsOf: file)), [
            ["Hour": 7, "Minute": 0], ["Hour": 15, "Minute": 30], ["Hour": 16, "Minute": 0],
            ["Hour": 16, "Minute": 30], ["Hour": 17, "Minute": 0],
        ])
        XCTAssertEqual(runner.calls.map { $0.arguments.first }, ["bootout", "bootstrap"])
        XCTAssertEqual(s.get().state, "current")
    }

    func testSyncWhenCurrentInstallsNothing() {
        _ = service().set(evening: "21:30", morning: "07:00", enabled: true)
        let runner = FakeRunner()
        XCTAssertEqual(service(runner: runner).sync(), [])
        // only the read-only loaded check (round 2): no bootout, no bootstrap
        XCTAssertEqual(runner.calls.map { $0.arguments.first }, ["print"])
    }

    func testAFailedBootstrapIsRememberedUntilASetSucceeds() {
        let runner = FakeRunner()
        runner.enqueue(status: 0)
        runner.enqueue(status: 5, stderr: "Bootstrap failed: 5\n")
        runner.enqueue(status: 5, stderr: "Bootstrap failed: 5\n")
        let s = service(runner: runner)
        XCTAssertEqual(s.sync(), ["Bootstrap failed: 5"])
        let reply = s.get()
        XCTAssertEqual(reply.problems, ["install: Bootstrap failed: 5"])
        XCTAssertEqual(reply.state, "stale")
        // the file is in place, but the agent is not loaded: the same times are installed again
        let again = s.set(evening: "21:30", morning: "07:00", enabled: true)
        XCTAssertEqual(again.problems, [])
        XCTAssertEqual(again.state, "current")
        XCTAssertEqual(s.get().problems, [])
        XCTAssertEqual(runner.calls.map { $0.arguments.first }, ["bootout", "bootstrap", "bootstrap", "bootout", "bootstrap"])
    }

    func testSyncWhenDisabledRemovesThePresentFile() {
        _ = service().set(evening: "21:30", morning: "07:00", enabled: true)
        prefs.put(Times(evening: HM("21:30")!, morning: HM("07:00")!, enabled: false), "times")
        let runner = FakeRunner()
        XCTAssertEqual(service(runner: runner).sync(), [])
        XCTAssertFalse(FileManager.default.fileExists(atPath: file.path))
        XCTAssertEqual(runner.calls.map { $0.arguments.first }, ["bootout"])
    }

    func testASetThatChangesNothingStartsNoProcess() {
        _ = service().set(evening: "20:00", morning: "07:30", enabled: true)
        let runner = FakeRunner()
        let reply = service(runner: runner).set(evening: "20:00", morning: "07:30", enabled: true)
        XCTAssertEqual(reply.state, "current")
        XCTAssertEqual(runner.calls, [])
    }

    // ---- the loaded check of sync (a file in place that launchctl refused, across a restart)

    func testSyncReinstallsWhenTheFileIsCurrentButNotLoaded() {
        _ = service().set(evening: "21:30", morning: "07:00", enabled: true)
        let runner = FakeRunner()
        runner.enqueue(status: 113, stderr: "Could not find service")
        XCTAssertEqual(service(runner: runner).sync(), [])
        XCTAssertEqual(runner.calls.map { $0.arguments.first }, ["print", "bootout", "bootstrap"])
        XCTAssertEqual(runner.calls.first?.arguments, ["print", "gui/501/local.twsig.desk.daily"])
    }

    func testSyncWhenCurrentAndLoadedOnlyAsks() {
        _ = service().set(evening: "21:30", morning: "07:00", enabled: true)
        let runner = FakeRunner()
        runner.enqueue(status: 0)
        XCTAssertEqual(service(runner: runner).sync(), [])
        XCTAssertEqual(runner.calls.map { $0.arguments.first }, ["print"])
    }

    func testAFailingReinstallAfterARestartIsShown() {
        _ = service().set(evening: "21:30", morning: "07:00", enabled: true)
        let runner = FakeRunner()
        runner.enqueue(status: 113)
        runner.enqueue(status: 0)
        runner.enqueue(status: 5, stderr: "Bootstrap failed: 5\n")
        runner.enqueue(status: 5, stderr: "Bootstrap failed: 5\n")
        let s = service(runner: runner)
        XCTAssertEqual(s.sync(), ["Bootstrap failed: 5"])
        let reply = s.get()
        XCTAssertEqual(reply.problems, ["install: Bootstrap failed: 5"])
        XCTAssertEqual(reply.state, "stale")
    }

    func testDryModeNeverAsksNorReinstalls() throws {
        _ = service().set(evening: "21:30", morning: "07:00", enabled: true)
        let before = try FileManager.default.attributesOfItem(atPath: file.path)[.modificationDate] as? Date
        XCTAssertEqual(service().sync(), [])
        let after = try FileManager.default.attributesOfItem(atPath: file.path)[.modificationDate] as? Date
        XCTAssertEqual(before, after)
    }

    func testGetStartsNoProcessInAnyState() {
        let runner = FakeRunner()
        let s = service(runner: runner)
        _ = s.get()                                                       // absent
        prefs.put(Times(evening: HM("21:30")!, morning: HM("07:00")!, enabled: false), "times")
        _ = s.get()                                                       // off
        prefs.put(Times.standard, "times")
        _ = service().set(evening: "21:30", morning: "07:00", enabled: true)
        _ = s.get()                                                       // current
        _ = service(zone: TimeZone(identifier: "UTC")!).get()
        _ = service(zone: TimeZone(identifier: "UTC")!, runner: runner).get() // stale
        XCTAssertEqual(runner.calls, [])
    }

    func testAFailedRemoveIsMarkedRemove() throws {
        _ = service().set(evening: "21:30", morning: "07:00", enabled: true)
        // a file that cannot be removed: its folder is read-only
        try FileManager.default.setAttributes([.posixPermissions: 0o555], ofItemAtPath: agents.path)
        defer { try? FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: agents.path) }
        let reply = service().set(evening: "21:30", morning: "07:00", enabled: false)
        XCTAssertEqual(reply.problems.count, 1)
        XCTAssertTrue(reply.problems[0].hasPrefix("remove: "), reply.problems[0])
    }
}
