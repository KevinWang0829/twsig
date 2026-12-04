import XCTest
@testable import DeskCore

final class TimesTests: XCTestCase {
    func testHMParsing() {
        XCTAssertEqual(HM("07:00")?.text, "07:00")
        XCTAssertNil(HM("7:00"))
        XCTAssertNil(HM("24:00"))
        XCTAssertNil(HM("12:60"))
        XCTAssertNil(HM("12:3"))
        XCTAssertNil(HM("12-30"))
        XCTAssertNil(HM("ab:cd"))
        XCTAssertNil(HM(" 7:00"))
        XCTAssertEqual(HM("23:59")?.text, "23:59")
    }

    func testAddingMinutes() {
        XCTAssertEqual(HM("21:30")!.adding(minutes: 90).text, "23:00")
        XCTAssertEqual(HM("23:30")!.adding(minutes: 60).text, "00:30")
        XCTAssertEqual(HM("00:10")!.adding(minutes: -20).text, "23:50")
    }

    func testOrdering() {
        XCTAssertTrue(HM("07:00")! < HM("07:01")!)
        XCTAssertTrue(HM("08:00")! < HM("21:00")!)
    }

    func testProblems() {
        XCTAssertEqual(Times.standard.problems(), [])
        var t = Times.standard
        t.evening = HM("14:59")!
        XCTAssertEqual(t.problems(), ["evening"])
        t.evening = HM("22:01")!
        XCTAssertEqual(t.problems(), ["evening"])
        t.evening = HM("15:00")!
        XCTAssertEqual(t.problems(), [])
        t.evening = HM("22:00")!
        XCTAssertEqual(t.problems(), [])
        t.morning = HM("06:59")!
        XCTAssertEqual(t.problems(), ["morning"])
        t.morning = HM("08:31")!
        XCTAssertEqual(t.problems(), ["morning"])
        t.morning = HM("08:30")!
        XCTAssertEqual(t.problems(), [])
        t.evening = HM("23:00")!
        t.morning = HM("06:00")!
        XCTAssertEqual(t.problems(), ["evening", "morning"])
    }

    func testSlots() {
        XCTAssertEqual(Schedule.slots(.standard).map { $0.text }, ["15:30", "16:00", "16:30", "17:00", "07:00"])
    }

    func testLocalTaipeiAndTokyo() {
        let on = Taipei.date(day: "2026-12-01", HM("12:00")!)!
        let slots = Schedule.slots(.standard)
        XCTAssertEqual(Schedule.local(slots, zone: Taipei.zone, on: on).map { $0.text },
                       ["07:00", "15:30", "16:00", "16:30", "17:00"])
        let tokyo = TimeZone(identifier: "Asia/Tokyo")!
        XCTAssertEqual(Schedule.local(slots, zone: tokyo, on: on).map { $0.text },
                       ["08:00", "16:30", "17:00", "17:30", "18:00"])
    }

    func testLocalUsesOffsetOnThatDateAndRemovesDuplicates() {
        let la = TimeZone(identifier: "America/Los_Angeles")!
        let winter = Taipei.date(day: "2026-12-01", HM("12:00")!)!
        let summer = Taipei.date(day: "2026-07-01", HM("12:00")!)!
        // Taipei 07:00 is 15:00 the day before in PST (-8 is 15h behind), 16:00 in PDT.
        XCTAssertTrue(Schedule.local([HM("07:00")!], zone: la, on: winter).map { $0.text } == ["15:00"])
        XCTAssertTrue(Schedule.local([HM("07:00")!], zone: la, on: summer).map { $0.text } == ["16:00"])
        XCTAssertEqual(Schedule.local([HM("07:00")!, HM("07:00")!], zone: Taipei.zone, on: winter).count, 1)
    }

    func testTaipeiDay() {
        let d = Taipei.date(day: "2026-12-01", HM("00:30")!)!
        XCTAssertEqual(Taipei.day(d), "2026-12-01")
        XCTAssertEqual(Taipei.day(d.addingTimeInterval(-3600)), "2026-11-30")
        XCTAssertEqual(d.timeIntervalSince1970,
                       ISO8601DateFormatter().date(from: "2026-12-01T00:30:00+08:00")!.timeIntervalSince1970)
        XCTAssertNil(Taipei.date(day: "not a day", HM("00:30")!))
    }
}
