import Foundation

/// What the page's 「每天幾點更新」 rows are drawn from (the bridge's `schedule.get` / `schedule.set`).
public struct ScheduleReply: Codable, Equatable {
    public var evening, morning: String
    public var enabled: Bool
    /// "current" | "absent" | "stale" | "off"
    public var state: String
    /// "evening", "morning", "install: <line>" or "remove: <line>"
    public var problems: [String]

    public init(evening: String, morning: String, enabled: Bool, state: String, problems: [String]) {
        self.evening = evening
        self.morning = morning
        self.enabled = enabled
        self.state = state
        self.problems = problems
    }

    /// The reply as the page receives it.
    public var object: [String: Any] {
        ["evening": evening, "morning": morning, "enabled": enabled, "state": state, "problems": problems]
    }
}

/// The stored times (prefs key `Times.prefsKey`) and the launchd agent written from them. One instance serves the app's
/// start-up sync and the page's bridge; it remembers the problems of its last install or remove, so an agent whose
/// file is in place but which launchctl refused counts as stale until an install succeeds.
public final class ScheduleService {
    let prefs: Prefs
    let installer: ScheduleInstaller
    let program: String
    let logFile: String
    let zone: () -> TimeZone
    private let lock = NSLock()
    private var lastProblems: [String] = []

    /// zone: read on each call (the Mac's zone can change while the app is open).
    public init(prefs: Prefs, installer: ScheduleInstaller, program: String, logFile: String,
                zone: @escaping () -> TimeZone = { TimeZone.current }) {
        self.prefs = prefs
        self.installer = installer
        self.program = program
        self.logFile = logFile
        self.zone = zone
    }

    var times: Times { prefs.get(Times.prefsKey, Times.self) ?? Times.standard }

    func plist(_ times: Times) -> Data {
        LaunchAgent.plist(program: program,
                          slots: Schedule.local(Schedule.slots(times), zone: zone(), on: Date()),
                          logFile: logFile)
    }

    // Caller holds the lock.
    private func state(_ times: Times) -> String {
        guard times.enabled else { return "off" }
        switch installer.state(expected: plist(times)) {
        case .current: return lastProblems.isEmpty ? "current" : "stale"
        case .absent: return "absent"
        case .stale: return "stale"
        }
    }

    // Caller holds the lock.
    private func reply(_ times: Times, problems: [String]) -> ScheduleReply {
        ScheduleReply(evening: times.evening.text, morning: times.morning.text, enabled: times.enabled,
                      state: state(times), problems: problems + lastProblems)
    }

    // Caller holds the lock. Installs when enabled and not current (or, at the app's start, current but not loaded:
    // a file launchctl refused before a restart), removes when disabled and a file is present. Returns the raw lines;
    // remembers them as "install: <line>" or "remove: <line>".
    @discardableResult
    private func bringInStep(_ times: Times, checkLoaded: Bool = false) -> [String] {
        var lines: [String] = []
        var prefix = "install: "
        if times.enabled {
            if state(times) != "current" || (checkLoaded && installer.loaded() == false) {
                // launchd does not make the log's folder; a dry installer (no runner) touches nothing outside its folder
                if installer.runner != nil {
                    try? FileManager.default.createDirectory(
                        at: URL(fileURLWithPath: logFile).deletingLastPathComponent(), withIntermediateDirectories: true)
                }
                lines = installer.install(plist(times))
            }
        } else if FileManager.default.fileExists(atPath: installer.file.path) {
            prefix = "remove: "
            lines = installer.remove()
        }
        lastProblems = lines.map { prefix + $0 }
        return lines
    }

    public func get() -> ScheduleReply {
        lock.lock(); defer { lock.unlock() }
        return reply(times, problems: [])
    }

    /// The app's start (once): the agent brought in step with the stored times, a current file checked to be loaded;
    /// the problem lines. get() never starts a process.
    public func sync() -> [String] {
        lock.lock(); defer { lock.unlock() }
        return bringInStep(times, checkLoaded: true)
    }

    public func set(evening: String, morning: String, enabled: Bool) -> ScheduleReply {
        lock.lock(); defer { lock.unlock() }
        let e = HM(evening), m = HM(morning)
        guard let e = e, let m = m else {
            return reply(times, problems: (e == nil ? ["evening"] : []) + (m == nil ? ["morning"] : []))
        }
        let next = Times(evening: e, morning: m, enabled: enabled)
        let wrong = next.problems()
        guard wrong.isEmpty else { return reply(times, problems: wrong) }
        prefs.put(next, Times.prefsKey)
        bringInStep(next)
        return reply(next, problems: [])
    }
}

/// A message of the page's bridge, accepted only in exactly its shape.
public enum BridgeRequest: Equatable {
    case get
    case set(evening: String, morning: String, enabled: Bool)
    /// The page's own log restart succeeded: the stored fingerprint copy follows the log (ruling S25).
    case accept
    /// A press on the toolbar band or the navigation's empty part: the window follows the pointer.
    case drag
    /// A double click there: the window zooms.
    case zoom
    /// The page's 版本 and 新版 rows: what is known, a check now, and the install (UpdateService).
    case updateGet
    case updateCheck
    case updateInstall

    /// {op: "schedule.get"}, {op: "schedule.set", evening, morning, enabled} with string times and a real boolean,
    /// {op: "copy.accept"}, {op: "window.drag"}, {op: "window.zoom"}, {op: "update.get"}, {op: "update.check"} or
    /// {op: "update.install"}; any other shape, an extra field or another op -> nil.
    public static func parse(_ body: Any) -> BridgeRequest? {
        guard let dict = body as? [String: Any], let op = dict["op"] as? String else { return nil }
        switch op {
        case "schedule.get":
            return dict.count == 1 ? .get : nil
        case "copy.accept":
            return dict.count == 1 ? .accept : nil
        case "window.drag":
            return dict.count == 1 ? .drag : nil
        case "window.zoom":
            return dict.count == 1 ? .zoom : nil
        case "update.get":
            return dict.count == 1 ? .updateGet : nil
        case "update.check":
            return dict.count == 1 ? .updateCheck : nil
        case "update.install":
            return dict.count == 1 ? .updateInstall : nil
        case "schedule.set":
            guard dict.count == 4, let evening = dict["evening"] as? String, let morning = dict["morning"] as? String,
                  let flag = dict["enabled"] as? NSNumber, CFGetTypeID(flag) == CFBooleanGetTypeID() else { return nil }
            return .set(evening: evening, morning: morning, enabled: flag.boolValue)
        default:
            return nil
        }
    }

    /// The page's answer to `copy.accept`: {ok: true} when the accepted log checks clean, else {problems: [lines]}.
    public static func acceptReply(_ result: GuardResult) -> [String: Any] {
        switch result {
        case .ok:
            return ["ok": true]
        case .mismatch(let lines), .other(let lines), .unavailable(let lines):
            return ["problems": lines.isEmpty ? ["unknown"] : lines]
        }
    }

    /// Only the main frame of the server's own origin (scheme, host, port; port 0 means the scheme's default).
    public static func fromServer(mainFrame: Bool, scheme: String, host: String, port: Int, base: URL?) -> Bool {
        guard mainFrame, let base = base else { return false }
        var parts = URLComponents()
        parts.scheme = scheme
        parts.host = host
        if port != 0 { parts.port = port }
        guard let url = parts.url else { return false }
        return Server.allowed(url, base: base)
    }
}
