import XCTest
@testable import DeskCore

final class ServerTests: XCTestCase {
    static let fake = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        .appendingPathComponent("Support/fake_twsig.py")

    var dir: URL!
    var pidFile: URL!
    var servers: [Server] = []

    override func setUpWithError() throws {
        dir = try makeTempDir()
        pidFile = dir.appendingPathComponent("pid")
    }

    override func tearDown() {
        for server in servers { server.stop() }
    }

    /// A project root whose `.venv/bin/python` runs the fake engine with `FAKE=<mode>`.
    func makeServer(mode: String = "") throws -> Server {
        let root = dir.appendingPathComponent("root", isDirectory: true)
        let bin = root.appendingPathComponent(".venv/bin", isDirectory: true)
        try FileManager.default.createDirectory(at: bin, withIntermediateDirectories: true)
        let python = bin.appendingPathComponent("python")
        let script = "#!/bin/sh\nFAKE='\(mode)' FAKE_PID='\(pidFile.path)' exec /usr/bin/python3 '\(Self.fake.path)' \"$@\"\n"
        try script.write(to: python, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: python.path)
        let home = dir.appendingPathComponent("home", isDirectory: true)
        try FileManager.default.createDirectory(at: home, withIntermediateDirectories: true)
        let server = Server(config: testConfig(root: root, home: home))
        servers.append(server)
        return server
    }

    func pid() throws -> pid_t {
        let text = try String(contentsOf: pidFile, encoding: .utf8)
        return try XCTUnwrap(pid_t(text.trimmingCharacters(in: .whitespacesAndNewlines)))
    }

    func alive(_ pid: pid_t) -> Bool { kill(pid, 0) == 0 }

    func waitGone(_ pid: pid_t, within seconds: TimeInterval) -> Bool {
        let end = Date().addingTimeInterval(seconds)
        while Date() < end {
            if !alive(pid) { return true }
            Thread.sleep(forTimeInterval: 0.05)
        }
        return !alive(pid)
    }

    func testStartReturnsTheURL() throws {
        let server = try makeServer()
        let url = try server.start(timeout: 10)
        XCTAssertEqual(url.absoluteString, "http://127.0.0.1:8123/?key=k")
        XCTAssertTrue(alive(try pid()))
    }

    func testStopEndsTheProcessAndIsSafeTwice() throws {
        let server = try makeServer()
        _ = try server.start(timeout: 10)
        let id = try pid()
        server.stop()
        XCTAssertTrue(waitGone(id, within: 5))
        server.stop()
    }

    func testSilentGivesNoAddressAndIsKilled() throws {
        let server = try makeServer(mode: "silent")
        let started = Date()
        XCTAssertThrowsError(try server.start(timeout: 2)) { error in
            XCTAssertEqual(error as? ServerError, .noAddress)
        }
        XCTAssertGreaterThanOrEqual(Date().timeIntervalSince(started), 2)
        XCTAssertTrue(waitGone(try pid(), within: 5))
    }

    func testDieGivesTheStderrLines() throws {
        let server = try makeServer(mode: "die")
        XCTAssertThrowsError(try server.start(timeout: 10)) { error in
            XCTAssertEqual(error as? ServerError,
                           .notStarted(["serve: cannot listen on 127.0.0.1:8123 ([Errno 48] Address already in use)"]))
        }
    }

    func testMissingPythonIsNotStarted() throws {
        let home = try makeTempDir()
        let server = Server(config: testConfig(root: dir.appendingPathComponent("nothing"), home: home))
        XCTAssertThrowsError(try server.start(timeout: 2)) { error in
            guard case .notStarted(let lines)? = error as? ServerError else {
                return XCTFail("\(error)")
            }
            XCTAssertFalse(lines.isEmpty)
        }
    }

    func testOnExitFiresWhenKilledFromOutside() throws {
        let server = try makeServer()
        let fired = expectation(description: "onExit")
        server.onExit = { _ in fired.fulfill() }
        _ = try server.start(timeout: 10)
        kill(try pid(), SIGKILL)
        wait(for: [fired], timeout: 5)
    }

    func testOnExitDoesNotFireAfterStop() throws {
        let server = try makeServer()
        let fired = expectation(description: "onExit")
        fired.isInverted = true
        server.onExit = { _ in fired.fulfill() }
        _ = try server.start(timeout: 10)
        server.stop()
        wait(for: [fired], timeout: 1.5)
    }

    func testStartsAgainAfterAnExit() throws {
        let server = try makeServer()
        _ = try server.start(timeout: 10)
        let first = try pid()
        kill(first, SIGKILL)
        XCTAssertTrue(waitGone(first, within: 5))
        let url = try server.start(timeout: 10)
        XCTAssertEqual(url.port, 8123)
        XCTAssertNotEqual(try pid(), first)
    }

    func testStopDuringSpawnEndsTheNewChild() throws {
        let server = try makeServer()
        let fired = expectation(description: "onExit")
        fired.isInverted = true
        server.onExit = { _ in fired.fulfill() }
        server.afterSpawn = { server.stop() }
        XCTAssertThrowsError(try server.start(timeout: 10)) { error in
            XCTAssertEqual(error as? ServerError, .notStarted([]))
        }
        // The child was spawned (the wrapper may not have written its pid yet); either way it must be gone.
        let end = Date().addingTimeInterval(3)
        while !FileManager.default.fileExists(atPath: pidFile.path) && Date() < end {
            Thread.sleep(forTimeInterval: 0.05)
        }
        if FileManager.default.fileExists(atPath: pidFile.path) {
            XCTAssertTrue(waitGone(try pid(), within: 5))
        }
        wait(for: [fired], timeout: 1)
        server.afterSpawn = nil
        XCTAssertEqual(try server.start(timeout: 10).port, 8123)
    }

    func testAllowed() throws {
        let base = try XCTUnwrap(URL(string: "http://127.0.0.1:8123/"))
        func check(_ text: String) throws -> Bool { Server.allowed(try XCTUnwrap(URL(string: text)), base: base) }
        XCTAssertTrue(try check("http://127.0.0.1:8123/x"))
        XCTAssertTrue(try check("http://127.0.0.1:8123/?key=k#/today"))
        XCTAssertFalse(try check("http://127.0.0.1:8124/x"))
        XCTAssertFalse(try check("http://localhost:8123/x"))
        XCTAssertFalse(try check("https://127.0.0.1:8123/x"))
        XCTAssertFalse(try check("file:///etc/passwd"))
        XCTAssertFalse(try check("about:blank"))
    }
}
