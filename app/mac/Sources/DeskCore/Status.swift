import Foundation

public struct Status: Codable, Equatable {
    public struct Current: Codable, Equatable {
        public var date: String?
        public var kind: String?
        public init(date: String? = nil, kind: String? = nil) {
            self.date = date
            self.kind = kind
        }
    }

    /// The newest list, whose prices the pages show: its day and the open after it.
    public struct Latest: Codable, Equatable {
        public var date: String?
        public var kind: String?
        public var next_session: String?
        public init(date: String? = nil, kind: String? = nil, next_session: String? = nil) {
            self.date = date
            self.kind = kind
            self.next_session = next_session
        }
    }

    public struct DayRef: Codable, Equatable {
        public var date: String?
        public init(date: String? = nil) { self.date = date }
    }

    public var ok: Bool?
    public var ran_at: String?
    public var update: [String: String]?
    public var ledger: String?
    public var data_through: [String: String?]?
    public var current: Current?
    public var provisional: DayRef?
    public var changed_from_provisional: Bool?
    public var open_items: Int?
    public var awaiting_choice: Int?
    public var next_session: String?
    public var latest: Latest?
    public var problems: [String]

    public init(ok: Bool? = nil, ran_at: String? = nil, update: [String: String]? = nil,
                ledger: String? = nil, data_through: [String: String?]? = nil,
                current: Current? = nil, provisional: DayRef? = nil,
                changed_from_provisional: Bool? = nil, open_items: Int? = nil,
                awaiting_choice: Int? = nil, next_session: String? = nil, latest: Latest? = nil,
                problems: [String] = []) {
        self.ok = ok
        self.ran_at = ran_at
        self.update = update
        self.ledger = ledger
        self.data_through = data_through
        self.current = current
        self.provisional = provisional
        self.changed_from_provisional = changed_from_provisional
        self.open_items = open_items
        self.awaiting_choice = awaiting_choice
        self.next_session = next_session
        self.latest = latest
        self.problems = problems
    }

    private enum CodingKeys: String, CodingKey {
        case ok, ran_at, update, ledger, data_through, current, provisional
        case changed_from_provisional, open_items, awaiting_choice, next_session, latest, problems
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        ok = try c.decodeIfPresent(Bool.self, forKey: .ok)
        ran_at = try c.decodeIfPresent(String.self, forKey: .ran_at)
        update = try c.decodeIfPresent([String: String].self, forKey: .update)
        ledger = try c.decodeIfPresent(String.self, forKey: .ledger)
        data_through = try c.decodeIfPresent([String: String?].self, forKey: .data_through)
        current = try c.decodeIfPresent(Current.self, forKey: .current)
        provisional = try c.decodeIfPresent(DayRef.self, forKey: .provisional)
        changed_from_provisional = try c.decodeIfPresent(Bool.self, forKey: .changed_from_provisional)
        open_items = try c.decodeIfPresent(Int.self, forKey: .open_items)
        awaiting_choice = try c.decodeIfPresent(Int.self, forKey: .awaiting_choice)
        next_session = try c.decodeIfPresent(String.self, forKey: .next_session)
        latest = try c.decodeIfPresent(Latest.self, forKey: .latest)
        problems = try c.decodeIfPresent([String].self, forKey: .problems) ?? []
    }

    public var ranAt: Date? {
        guard let text = ran_at else { return nil }
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "yyyy-MM-dd'T'HH:mmXXXXX"
        return formatter.date(from: text)
    }

    public var updateFailed: Bool {
        update?.values.contains("failed") ?? false
    }
}
