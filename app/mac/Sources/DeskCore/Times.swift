import Foundation

public struct HM: Equatable, Comparable, Codable {
    public var hour, minute: Int

    public init?(_ text: String) {
        let chars = Array(text.utf8)
        guard chars.count == 5, chars[2] == UInt8(ascii: ":") else { return nil }
        func digit(_ c: UInt8) -> Int? { (48...57).contains(c) ? Int(c) - 48 : nil }
        guard let h1 = digit(chars[0]), let h2 = digit(chars[1]),
              let m1 = digit(chars[3]), let m2 = digit(chars[4]) else { return nil }
        let h = h1 * 10 + h2, m = m1 * 10 + m2
        guard h <= 23, m <= 59 else { return nil }
        hour = h
        minute = m
    }

    private enum CodingKeys: String, CodingKey { case hour, minute }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let h = try c.decode(Int.self, forKey: .hour)
        let m = try c.decode(Int.self, forKey: .minute)
        guard (0...23).contains(h), (0...59).contains(m) else {
            throw DecodingError.dataCorruptedError(forKey: .hour, in: c, debugDescription: "time out of range")
        }
        hour = h
        minute = m
    }

    private init(minutesOfDay: Int) {
        hour = minutesOfDay / 60
        minute = minutesOfDay % 60
    }

    var minutesOfDay: Int { hour * 60 + minute }

    public var text: String { String(format: "%02d:%02d", hour, minute) }

    public func adding(minutes: Int) -> HM {
        let day = 24 * 60
        return HM(minutesOfDay: ((minutesOfDay + minutes) % day + day) % day)
    }

    public static func < (a: HM, b: HM) -> Bool { a.minutesOfDay < b.minutesOfDay }
}

public struct Times: Equatable, Codable {
    public var evening, morning: HM
    public var enabled: Bool

    /// The preferences key the times are stored under (the app, the bridge and the scheduled run read the same one).
    public static let prefsKey = "times"

    public init(evening: HM, morning: HM, enabled: Bool) {
        self.evening = evening
        self.morning = morning
        self.enabled = enabled
    }

    public static let standard = Times(evening: HM("15:30")!, morning: HM("07:00")!, enabled: true)

    public func problems() -> [String] {
        var out: [String] = []
        if evening < HM("15:00")! || HM("22:00")! < evening { out.append("evening") }
        if morning < HM("07:00")! || HM("08:30")! < morning { out.append("morning") }
        return out
    }
}

public enum Taipei {
    public static let zone = TimeZone(identifier: "Asia/Taipei") ?? TimeZone(secondsFromGMT: 8 * 3600)!

    static var calendar: Calendar {
        var c = Calendar(identifier: .gregorian)
        c.timeZone = zone
        return c
    }

    public static func day(_ d: Date) -> String {
        let p = calendar.dateComponents([.year, .month, .day], from: d)
        return String(format: "%04d-%02d-%02d", p.year ?? 0, p.month ?? 0, p.day ?? 0)
    }

    public static func date(day: String, _ hm: HM) -> Date? {
        let parts = day.split(separator: "-", omittingEmptySubsequences: false)
        guard parts.count == 3, parts[0].count == 4, parts[1].count == 2, parts[2].count == 2,
              let y = Int(parts[0]), let m = Int(parts[1]), let d = Int(parts[2]) else { return nil }
        let comps = DateComponents(calendar: calendar, timeZone: zone, year: y, month: m, day: d,
                                   hour: hm.hour, minute: hm.minute)
        guard let result = calendar.date(from: comps) else { return nil }
        let back = calendar.dateComponents([.year, .month, .day, .hour, .minute], from: result)
        guard back.year == y, back.month == m, back.day == d, back.hour == hm.hour, back.minute == hm.minute
        else { return nil }
        return result
    }
}

public enum Schedule {
    /// The times of the scheduled run (the LaunchAgent): the morning only, with two retries. The evening run, for
    /// the newest prices, is made only while the app is open (`Schedule.openCheck`).
    public static func slots(_ t: Times) -> [HM] {
        [t.morning, t.morning.adding(minutes: 30), t.morning.adding(minutes: 60)]
    }

    /// How often the open app asks `RunRule` whether a run is due.
    public static let openCheck: TimeInterval = 5 * 60

    public static func local(_ slots: [HM], zone: TimeZone, on: Date) -> [HM] {
        let taipeiDay = Taipei.day(on)
        var out: [HM] = []
        for slot in slots {
            guard let instant = Taipei.date(day: taipeiDay, slot) else { continue }
            let offset = zone.secondsFromGMT(for: instant) - Taipei.zone.secondsFromGMT(for: instant)
            let moved = slot.adding(minutes: offset / 60)
            if !out.contains(moved) { out.append(moved) }
        }
        return out.sorted()
    }
}
