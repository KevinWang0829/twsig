import Foundation

public protocol Notifier { func post(title: String, body: String) }
public protocol PageSignal { func ran() }

public struct RunReport: Codable, Equatable {
    public var decision: String
    public var outcome: String
    public var notices: [[String]]
    public var guardLines: [String]
    /// One line of JSON, slashes unescaped, keys sorted.
    public func jsonLine() -> String {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.withoutEscapingSlashes, .sortedKeys]
        guard let data = try? encoder.encode(self) else { return "{}" }
        return String(decoding: data, as: UTF8.self)
    }

    public init(decision: String, outcome: String, notices: [[String]] = [], guardLines: [String] = []) {
        self.decision = decision
        self.outcome = outcome
        self.notices = notices
        self.guardLines = guardLines
    }
}

/// One scheduled run. Owns no global state; safe to call from a background queue.
public struct Runner {
    static let memoryKey = "notice.memory"

    let engine: Engine
    let prefs: Prefs
    let notifier: Notifier
    let signal: PageSignal
    let lockFile: URL?

    /// `lockFile`: when given, one run at a time across processes (an exclusive `flock` held for the whole run).
    public init(engine: Engine, prefs: Prefs, notifier: Notifier, signal: PageSignal, lockFile: URL? = nil) {
        self.engine = engine
        self.prefs = prefs
        self.notifier = notifier
        self.signal = signal
        self.lockFile = lockFile
    }

    private func twseThrough() -> String? {
        (engine.readStatus()?.data_through?["twse"]) ?? nil
    }

    /// A run this runner did not make (the page's own run, a held lock) still reaches the notice memory.
    private func skipped(_ reason: String, now: Date) -> RunReport {
        guard reason != "no ledger", let status = engine.readStatus() else {
            return RunReport(decision: reason, outcome: "skipped")
        }
        let today = Taipei.day(now)
        let memory = prefs.get(Runner.memoryKey, NoticeMemory.self) ?? NoticeMemory()
        let (notices, updated) = Notices.afterRun(status: status, today: today, memory: memory)
        prefs.put(updated, Runner.memoryKey)
        let texts = notices.map { Notices.text($0, today: today) }
        for text in texts { notifier.post(title: text.title, body: text.body) }
        return RunReport(decision: reason, outcome: "skipped", notices: texts.map { [$0.title, $0.body] })
    }

    public func run(now: Date, force: Bool = false) -> RunReport {
        guard let lockFile = lockFile else { return unlockedRun(now: now, force: force) }
        try? FileManager.default.createDirectory(at: lockFile.deletingLastPathComponent(),
                                                 withIntermediateDirectories: true)
        let fd = open(lockFile.path, O_CREAT | O_RDWR, 0o644)
        guard fd >= 0 else { return RunReport(decision: "no lock", outcome: "failed") }
        defer { close(fd) }
        guard flock(fd, LOCK_EX | LOCK_NB) == 0 else { return RunReport(decision: "locked", outcome: "busy") }
        defer { flock(fd, LOCK_UN) }
        return unlockedRun(now: now, force: force)
    }

    private func unlockedRun(now: Date, force: Bool) -> RunReport {
        let times = prefs.get(Times.prefsKey, Times.self) ?? Times.standard
        let decision = RunRule.decide(now: now, status: engine.readStatus(),
                                      ledgerExists: engine.ledgerExists, times: times)
        let reason: String
        switch decision {
        case .run(let r): reason = r
        case .skip(let r):
            if !force { return skipped(r, now: now) }
            reason = r
        }

        let today = Taipei.day(now)
        let memory = prefs.get(Runner.memoryKey, NoticeMemory.self) ?? NoticeMemory()
        let guardian = Guard(engine: engine, prefs: prefs)
        var guardLines: [String] = []

        func finish(_ outcome: String, _ notices: [Notice], _ memory: NoticeMemory, signal wanted: Bool) -> RunReport {
            prefs.put(memory, Runner.memoryKey)
            let texts = notices.map { Notices.text($0, today: today) }
            for text in texts { notifier.post(title: text.title, body: text.body) }
            if wanted { signal.ran() }
            return RunReport(decision: reason, outcome: outcome,
                             notices: texts.map { [$0.title, $0.body] }, guardLines: guardLines)
        }

        func failure() -> RunReport {
            let (notices, updated) = Notices.afterFailure(today: today, through: twseThrough(), memory: memory)
            return finish("failed", notices, updated, signal: true)
        }

        switch guardian.check() {
        case .mismatch(let lines):
            guardLines = lines
            let (notices, updated) = Notices.afterStop(today: today, memory: memory)
            return finish("stopped", notices, updated, signal: false)
        case .unavailable(let lines):
            guardLines = lines
            return failure()
        case .other(let lines):
            guardLines = lines
        case .ok:
            break
        }

        switch engine.daily() {
        case .busy:
            return RunReport(decision: reason, outcome: "busy", guardLines: guardLines)
        case .failed:
            return failure()
        case .status(let status):
            switch guardian.check() {
            case .mismatch(let lines):
                guardLines = lines
                let (notices, updated) = Notices.afterStop(today: today, memory: memory)
                return finish("stopped", notices, updated, signal: false)
            case .other(let lines), .unavailable(let lines):
                guardLines = lines
            case .ok:
                break
            }
            let (notices, updated) = Notices.afterRun(status: status, today: today, memory: memory)
            return finish("ran", notices, updated, signal: true)
        }
    }
}
