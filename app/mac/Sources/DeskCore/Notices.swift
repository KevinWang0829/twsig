import Foundation

public enum Notice: Equatable {
    case items(day: String, open: Int, choose: Int, final: Bool)
    case changed(day: String, open: Int, choose: Int)
    case failing(through: String?)
    case stopped
}

public struct NoticeMemory: Codable, Equatable {
    public var toldDay: String?
    public var toldOpen = 0
    public var toldChoose = 0
    public var changedDay: String?
    public var failedDays: [String] = []
    public var failingTold = false
    public var stoppedDay: String?
    public init() {}

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        toldDay = try? c.decodeIfPresent(String.self, forKey: .toldDay)
        toldOpen = (try? c.decodeIfPresent(Int.self, forKey: .toldOpen)) ?? 0
        toldChoose = (try? c.decodeIfPresent(Int.self, forKey: .toldChoose)) ?? 0
        changedDay = try? c.decodeIfPresent(String.self, forKey: .changedDay)
        failedDays = (try? c.decodeIfPresent([String].self, forKey: .failedDays)) ?? []
        failingTold = (try? c.decodeIfPresent(Bool.self, forKey: .failingTold)) ?? false
        stoppedDay = try? c.decodeIfPresent(String.self, forKey: .stoppedDay)
    }
}

public enum Notices {
    public static func afterRun(status: Status, today: String, memory: NoticeMemory) -> ([Notice], NoticeMemory) {
        var memory = memory
        var notices: [Notice] = []
        if status.updateFailed {
            let through = status.data_through?["twse"] ?? nil
            // The failed day is the day of the run itself, so the same status read again later is not a new day.
            let failedOn = status.ranAt.map(Taipei.day) ?? today
            let (failure, updated) = afterFailure(today: failedOn, through: through, memory: memory)
            notices += failure
            memory = updated
        } else {
            memory.failedDays = []
            memory.failingTold = false
        }
        guard let current = status.current, let currentDate = current.date, let day = status.next_session else {
            return (notices, memory)
        }
        let open = status.open_items ?? 0
        let choose = status.awaiting_choice ?? 0
        let isFinal = current.kind == "final"
        let todo = open + choose > 0
        if todo && (memory.toldDay != currentDate || open > memory.toldOpen || choose > memory.toldChoose) {
            if memory.toldDay != currentDate { memory.changedDay = nil }
            memory.toldDay = currentDate
            memory.toldOpen = open
            memory.toldChoose = choose
            // A final list told in full already carries the change: no second "changed" notice for it.
            if isFinal && status.changed_from_provisional == true { memory.changedDay = currentDate }
            notices.append(.items(day: day, open: open, choose: choose, final: isFinal))
        } else if memory.toldDay == currentDate, isFinal, status.changed_from_provisional == true,
                  memory.changedDay != currentDate {
            memory.changedDay = currentDate
            memory.toldOpen = open
            memory.toldChoose = choose
            notices.append(.changed(day: day, open: open, choose: choose))
        }
        return (notices, memory)
    }

    public static func afterFailure(today: String, through: String?, memory: NoticeMemory) -> ([Notice], NoticeMemory) {
        var memory = memory
        if !memory.failedDays.contains(today) { memory.failedDays.append(today) }
        if memory.failedDays.count >= 2 && !memory.failingTold {
            memory.failingTold = true
            return ([.failing(through: through)], memory)
        }
        return ([], memory)
    }

    public static func afterStop(today: String, memory: NoticeMemory) -> ([Notice], NoticeMemory) {
        var memory = memory
        guard memory.stoppedDay != today else { return ([], memory) }
        memory.stoppedDay = today
        return ([.stopped], memory)
    }

    /// `today` is kept so a later change can add the year for a day in another year.
    public static func text(_ n: Notice, today: String) -> (title: String, body: String) {
        switch n {
        case let .items(day, open, choose, final):
            let shown = monthDay(day)
            let title = open > 0 ? Texts.itemsTitle(day: shown, open: open)
                                 : Texts.candidatesTitle(day: shown, choose: choose)
            var parts: [String] = []
            if open > 0 && choose > 0 { parts.append(Texts.candidatesPart(choose: choose)) }
            parts.append(final ? Texts.final : Texts.provisional)
            return (title, parts.joined(separator: Texts.partSeparator))
        case let .changed(day, open, choose):
            let shown = monthDay(day)
            let body: String
            if open > 0 { body = Texts.itemsTitle(day: shown, open: open) }
            else if choose > 0 { body = Texts.candidatesTitle(day: shown, choose: choose) }
            else { body = Texts.noOperations(day: shown) }
            return (Texts.changedTitle, body)
        case let .failing(through):
            return (Texts.failingTitle, through.map { Texts.dataThrough(day: monthDay($0)) } ?? "")
        case .stopped:
            return (Texts.stoppedTitle, "")
        }
    }

    static func monthDay(_ day: String) -> String {
        let parts = day.split(separator: "-", omittingEmptySubsequences: false)
        guard parts.count == 3, parts[0].count == 4, let y = Int(parts[0]), y > 0,
              let m = Int(parts[1]), let d = Int(parts[2]),
              (1...12).contains(m), (1...31).contains(d) else { return day }
        return "\(m)/\(d)"
    }
}
