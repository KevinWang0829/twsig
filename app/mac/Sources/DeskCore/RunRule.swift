import Foundation

public enum RunDecision: Equatable { case run(String), skip(String) }

public enum RunRule {
    static let retryGap: TimeInterval = 25 * 60

    public static func decide(now: Date, status: Status?, ledgerExists: Bool, times: Times) -> RunDecision {
        guard ledgerExists else { return .skip("no ledger") }
        guard let status = status, let ranAt = status.ranAt,
              ranAt.timeIntervalSince(now) <= 60 else { return .run("first") }

        let today = Taipei.day(now)
        let yesterday = Taipei.day(now.addingTimeInterval(-24 * 3600))
        let slots = [today, yesterday].flatMap { day in
            [Taipei.date(day: day, times.evening), Taipei.date(day: day, times.morning)]
        }.compactMap { $0 }.filter { $0 <= now }
        if let due = slots.max(), ranAt < due { return .run("due") }

        let eveningPassed = Taipei.date(day: today, times.evening).map { now >= $0 } ?? false
        // the newest prices are behind when the open after the newest list is due (the current list, what is to
        // be done, stays a day behind until the morning)
        let expected = (status.latest?.next_session ?? status.next_session).map { $0 <= today } ?? false
        let stale = status.updateFailed || (expected && eveningPassed)
        if stale {
            return now.timeIntervalSince(ranAt) >= retryGap ? .run("retry") : .skip("wait")
        }
        return .skip("done")
    }
}
