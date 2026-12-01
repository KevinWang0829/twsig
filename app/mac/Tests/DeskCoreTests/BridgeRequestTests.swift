import XCTest
@testable import DeskCore

final class BridgeRequestTests: XCTestCase {
    func testGetIsExactlyItsOp() {
        XCTAssertEqual(BridgeRequest.parse(["op": "schedule.get"]), .get)
        XCTAssertNil(BridgeRequest.parse(["op": "schedule.get", "x": 1]))
    }

    func testSetIsExactlyItsFourFields() {
        let body: [String: Any] = ["op": "schedule.set", "evening": "20:00", "morning": "07:30", "enabled": true]
        XCTAssertEqual(BridgeRequest.parse(body), .set(evening: "20:00", morning: "07:30", enabled: true))
        var extra = body
        extra["more"] = "x"
        XCTAssertNil(BridgeRequest.parse(extra))
        var missing = body
        missing.removeValue(forKey: "morning")
        XCTAssertNil(BridgeRequest.parse(missing))
    }

    func testCopyAcceptIsExactlyItsOp() {
        XCTAssertEqual(BridgeRequest.parse(["op": "copy.accept"]), .accept)
        XCTAssertNil(BridgeRequest.parse(["op": "copy.accept", "at": "2026-12-01T20:00+08:00"]))
        XCTAssertNil(BridgeRequest.parse(["op": "copy.accept", "x": 1]))
        XCTAssertNil(BridgeRequest.parse(["op": "copy.Accept"]))
    }

    func testWindowOpsAreExactlyTheirOp() {
        XCTAssertEqual(BridgeRequest.parse(["op": "window.drag"]), .drag)
        XCTAssertEqual(BridgeRequest.parse(["op": "window.zoom"]), .zoom)
        XCTAssertNil(BridgeRequest.parse(["op": "window.drag", "x": 1]))
        XCTAssertNil(BridgeRequest.parse(["op": "window.zoom", "y": 20]))
        XCTAssertNil(BridgeRequest.parse(["op": "window.drag", "op2": "window.zoom"]))
        for op in ["window.Drag", "window.close", "window.move", "window", "drag", "zoom", "window.zoom "] {
            XCTAssertNil(BridgeRequest.parse(["op": op]), op)
        }
        XCTAssertNil(BridgeRequest.parse("window.drag"))
    }

    func testUpdateOpsAreExactlyTheirOp() {
        XCTAssertEqual(BridgeRequest.parse(["op": "update.get"]), .updateGet)
        XCTAssertEqual(BridgeRequest.parse(["op": "update.check"]), .updateCheck)
        XCTAssertEqual(BridgeRequest.parse(["op": "update.install"]), .updateInstall)
        for op in ["update.get", "update.check", "update.install"] {
            XCTAssertNil(BridgeRequest.parse(["op": op, "version": "9.9.9"]), op)
            XCTAssertNil(BridgeRequest.parse(["op": op, "url": "https://example.com/x.zip"]), op)
        }
        for op in ["update", "update.Get", "update.set", "update.install ", "update.relaunch", "install"] {
            XCTAssertNil(BridgeRequest.parse(["op": op]), op)
        }
    }

    func testCopyAcceptReply() {
        func ok(_ object: [String: Any]) -> Bool? { object["ok"] as? Bool }
        func problems(_ object: [String: Any]) -> [String]? { object["problems"] as? [String] }
        let fine = BridgeRequest.acceptReply(.ok(Fingerprint(count: 1, last_hash: "h1")))
        XCTAssertEqual(ok(fine), true)
        XCTAssertEqual(fine.count, 1)
        XCTAssertEqual(ok(BridgeRequest.acceptReply(.ok(nil))), true)
        for (result, lines) in [(GuardResult.mismatch(["expected: a"]), ["expected: a"]),
                                (.other(["damaged"]), ["damaged"]),
                                (.unavailable(["anchor check: no answer"]), ["anchor check: no answer"])] {
            let reply = BridgeRequest.acceptReply(result)
            XCTAssertEqual(problems(reply), lines)
            XCTAssertEqual(reply.count, 1)
        }
        XCTAssertEqual(problems(BridgeRequest.acceptReply(.other([]))), ["unknown"])
    }

    func testWrongTypesAreRefused() {
        let base: [String: Any] = ["op": "schedule.set", "evening": "20:00", "morning": "07:30", "enabled": true]
        for (key, value) in [("enabled", 1 as Any), ("enabled", NSNumber(value: 0)), ("enabled", "true"),
                             ("evening", 2000 as Any), ("morning", NSNull())] {
            var body = base
            body[key] = value
            XCTAssertNil(BridgeRequest.parse(body), "\(key)=\(value)")
        }
    }

    func testOtherShapesAndOpsAreRefused() {
        XCTAssertNil(BridgeRequest.parse("schedule.get"))
        XCTAssertNil(BridgeRequest.parse(["schedule.get"] as [String]))
        XCTAssertNil(BridgeRequest.parse(["op": 3]))
        XCTAssertNil(BridgeRequest.parse(["op": "run"]))
        XCTAssertNil(BridgeRequest.parse([String: Any]()))
    }

    func testOnlyTheServersMainFrameIsAnswered() {
        let base = URL(string: "http://127.0.0.1:5000/?key=k")!
        XCTAssertTrue(BridgeRequest.fromServer(mainFrame: true, scheme: "http", host: "127.0.0.1", port: 5000, base: base))
        XCTAssertFalse(BridgeRequest.fromServer(mainFrame: false, scheme: "http", host: "127.0.0.1", port: 5000, base: base))
        XCTAssertFalse(BridgeRequest.fromServer(mainFrame: true, scheme: "http", host: "127.0.0.1", port: 5001, base: base))
        XCTAssertFalse(BridgeRequest.fromServer(mainFrame: true, scheme: "https", host: "127.0.0.1", port: 5000, base: base))
        XCTAssertFalse(BridgeRequest.fromServer(mainFrame: true, scheme: "http", host: "example.com", port: 5000, base: base))
        XCTAssertFalse(BridgeRequest.fromServer(mainFrame: true, scheme: "http", host: "127.0.0.1", port: 5000, base: nil))
    }

    func testTheBooleansWebKitDeliversAreAccepted() {
        func body(_ flag: Any) -> [String: Any] {
            ["op": "schedule.set", "evening": "20:00", "morning": "07:30", "enabled": flag]
        }
        XCTAssertEqual(BridgeRequest.parse(body(NSNumber(value: true))), .set(evening: "20:00", morning: "07:30", enabled: true))
        XCTAssertEqual(BridgeRequest.parse(body(kCFBooleanTrue as Any)), .set(evening: "20:00", morning: "07:30", enabled: true))
        XCTAssertEqual(BridgeRequest.parse(body(NSNumber(value: false))), .set(evening: "20:00", morning: "07:30", enabled: false))
        XCTAssertNil(BridgeRequest.parse(body(NSNumber(value: 1))))
        XCTAssertNil(BridgeRequest.parse(body(NSNumber(value: 0))))
    }
}
