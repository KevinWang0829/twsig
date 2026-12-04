import XCTest
@testable import DeskCore

final class LaunchAgentTests: XCTestCase {
    func testPlistContent() throws {
        let slots = Schedule.slots(.standard)
        let data = LaunchAgent.plist(program: "/x/Desk", slots: slots, logFile: "/l/run.log")
        let object = try PropertyListSerialization.propertyList(from: data, options: [], format: nil)
        let dict = try XCTUnwrap(object as? [String: Any])
        XCTAssertEqual(Set(dict.keys), ["Label", "ProgramArguments", "StartCalendarInterval", "RunAtLoad",
                                        "ProcessType", "StandardOutPath", "StandardErrorPath"])
        XCTAssertEqual(dict["Label"] as? String, "local.twsig.desk.daily")
        XCTAssertEqual(dict["ProgramArguments"] as? [String], ["/x/Desk", "--run"])
        XCTAssertEqual(dict["RunAtLoad"] as? Bool, true)
        XCTAssertEqual(dict["ProcessType"] as? String, "Background")
        XCTAssertEqual(dict["StandardOutPath"] as? String, "/l/run.log")
        XCTAssertEqual(dict["StandardErrorPath"] as? String, "/l/run.log")
        let intervals = try XCTUnwrap(dict["StartCalendarInterval"] as? [[String: Int]])
        XCTAssertEqual(intervals, [["Hour": 15, "Minute": 30], ["Hour": 16, "Minute": 0],
                                   ["Hour": 16, "Minute": 30], ["Hour": 17, "Minute": 0],
                                   ["Hour": 7, "Minute": 0]])
    }

    func testBytesAreStable() {
        let slots = Schedule.slots(.standard)
        XCTAssertEqual(LaunchAgent.plist(program: "/x/Desk", slots: slots, logFile: "/l/run.log"),
                       LaunchAgent.plist(program: "/x/Desk", slots: slots, logFile: "/l/run.log"))
    }

    func testIsXML() {
        let data = LaunchAgent.plist(program: "/x/Desk", slots: [], logFile: "/l")
        XCTAssertTrue(String(decoding: data, as: UTF8.self).hasPrefix("<?xml"))
    }
}
