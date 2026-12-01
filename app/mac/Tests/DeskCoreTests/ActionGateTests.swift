import XCTest
@testable import DeskCore

final class ActionGateTests: XCTestCase {
    func testOnePressUntilTheNextState() {
        var gate = ActionGate()
        XCTAssertFalse(gate.busy)
        XCTAssertTrue(gate.press())
        XCTAssertTrue(gate.busy)
        XCTAssertFalse(gate.press())
        XCTAssertFalse(gate.press())
        gate.shown()
        XCTAssertFalse(gate.busy)
        XCTAssertTrue(gate.press())
    }

    func testShowingAStateWithoutAPressKeepsItOpen() {
        var gate = ActionGate()
        gate.shown()
        XCTAssertTrue(gate.press())
    }
}

final class RunLockTests: XCTestCase {
    func testRunLockIsNextToTheHome() {
        let config = testConfig(root: URL(fileURLWithPath: "/proj"),
                                home: URL(fileURLWithPath: "/Users/x/Library/Application Support/twsig-desk/home",
                                          isDirectory: true))
        XCTAssertEqual(config.runLock.path, "/Users/x/Library/Application Support/twsig-desk/run.lock")
    }
}
