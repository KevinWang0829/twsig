import Foundation

/// Where this process may look for a newer release and which bundle an install may replace.
///   - Outside dry mode only the downloadable app (not translocated) checks, always the real feed; it installs only
///     when the folder its bundle is in can be written to. The TWSIG_DESK_UPDATE_* variables are ignored.
///   - In dry mode nothing is checked unless TWSIG_DESK_UPDATE_FEED (a file path or a file:// URL) names the feed;
///     file:// asset URLs are then accepted. The `--update-check` tool may read the real feed instead when
///     TWSIG_DESK_UPDATE_REAL=1. An install needs TWSIG_DESK_UPDATE_BUNDLE (the bundle it replaces; never the
///     running one). TWSIG_DESK_UPDATE_VERSION stands in for the running version.
public struct UpdatePlan: Equatable {
    /// The running version.
    public var version: String
    public var standalone: Bool
    /// nil: this process never checks.
    public var feed: URL?
    /// The feed is a file: file:// asset URLs are accepted.
    public var local: Bool
    /// nil: an install is not available.
    public var target: URL?
    /// The line said with a newer version that cannot be installed.
    public var blocked: String?

    public init(version: String, standalone: Bool, feed: URL? = nil, local: Bool = false, target: URL? = nil,
                blocked: String? = nil) {
        self.version = version
        self.standalone = standalone
        self.feed = feed
        self.local = local
        self.target = target
        self.blocked = blocked
    }

    public static func resolve(env: [String: String], dry: Bool, standalone: Bool, translocated: Bool, bundle: URL,
                               version: String, tool: Bool = false,
                               writable: (URL) -> Bool = { FileManager.default.isWritableFile(atPath: $0.path) })
        -> UpdatePlan {
        var plan = UpdatePlan(version: version, standalone: standalone)
        func value(_ name: String) -> String? { env[name].flatMap { $0.isEmpty ? nil : $0 } }
        if dry {
            if let feed = value("TWSIG_DESK_UPDATE_FEED") {
                let url: URL? = feed.hasPrefix("file://") ? URL(string: feed) : URL(fileURLWithPath: feed)
                plan.feed = url.flatMap { $0.isFileURL ? $0 : nil }
                plan.local = true
            } else if tool, env["TWSIG_DESK_UPDATE_REAL"] == "1" {
                plan.feed = UpdateFeed.url
            }
            plan.target = value("TWSIG_DESK_UPDATE_BUNDLE").map { URL(fileURLWithPath: $0, isDirectory: true) }
            if let stand = value("TWSIG_DESK_UPDATE_VERSION"), VersionOrder.parts(stand) != nil {
                plan.version = stand
            }
            return plan
        }
        guard standalone, !translocated else { return plan }
        plan.feed = UpdateFeed.url
        if writable(bundle.deletingLastPathComponent()) {
            plan.target = bundle
        } else {
            plan.blocked = Texts.updateNotWritable
        }
        return plan
    }
}

/// The last check, kept in the preferences (key `UpdateService.prefsKey`).
public struct UpdateRecord: Codable, Equatable {
    /// Seconds since 1970.
    public var at: Double
    /// The feed's version when it was newer than the running one.
    public var latest: String?
    public var problems: [String]

    public init(at: Double, latest: String?, problems: [String]) {
        self.at = at
        self.latest = latest
        self.problems = problems
    }
}

/// What the page's 版本 and 新版 rows are drawn from (the bridge's `update.get` and `update.check`).
public struct UpdateReply: Equatable {
    public var version: String
    public var standalone: Bool
    public var canUpdate: Bool
    /// A newer version, when one is known.
    public var latest: String?
    /// "idle" | "checking" | "downloading" | "installing" | "failed" (the last install stopped)
    public var state: String
    /// "check: <line>" (the last check; the page shows none of them) and "install: <line>" (shown under the rows)
    public var problems: [String]

    /// The reply as the page receives it (`latest` is null when no newer version is known).
    public var object: [String: Any] {
        ["version": version, "standalone": standalone, "canUpdate": canUpdate,
         "latest": latest.map { $0 as Any } ?? NSNull(), "state": state, "problems": problems]
    }

    /// One line of JSON, slashes unescaped, keys sorted.
    public func jsonLine() -> String { UpdateReply.jsonLine(object) }

    public static func jsonLine(_ object: [String: Any]) -> String {
        guard let data = try? JSONSerialization.data(withJSONObject: object,
                                                     options: [.sortedKeys, .withoutEscapingSlashes]) else {
            return "{}"
        }
        return String(decoding: data, as: UTF8.self)
    }
}

public enum InstallOutcome: Equatable {
    /// The new bundle is in place: the app reopens itself (dry mode answers `{installed}` and stays).
    case installed(String)
    case reply(UpdateReply)

    public var object: [String: Any] {
        switch self {
        case .installed(let version): return ["installed": version]
        case .reply(let reply): return reply.object
        }
    }
}

/// The check and the install as the app's start, the page's bridge and `Desk --update-check` take them. Safe from any
/// queue: `get` never waits, `check` and `install` return when they are done, and only one of them works at a time
/// (the other answers at once with the state on screen).
public final class UpdateService {
    public static let prefsKey = "update.check"
    /// The app's own checks (at its start, when the page reads the rows, on wake) are at most this far apart.
    public static let interval: TimeInterval = 24 * 60 * 60

    public let plan: UpdatePlan
    let prefs: Prefs
    let updater: Updater
    let now: () -> Date
    /// Called after the state or the known version changed, on the queue that changed it.
    public var onChange: (() -> Void)?
    private let lock = NSLock()
    private var phase: String?
    private var installProblems: [String] = []
    /// This process's last check: the app's own checks stay a day apart even when the answer could not be stored.
    private var checkedAt: Date?

    public init(plan: UpdatePlan, prefs: Prefs, updater: Updater, now: @escaping () -> Date = { Date() }) {
        self.plan = plan
        self.prefs = prefs
        self.updater = updater
        self.now = now
    }

    // Caller holds the lock.
    private func reply(extra: [String] = []) -> UpdateReply {
        // a process that never checks never shows what another build's check stored
        let record = plan.feed == nil ? nil : prefs.get(UpdateService.prefsKey, UpdateRecord.self)
        let latest = record?.latest.flatMap { VersionOrder.newer($0, than: plan.version) ? $0 : nil }
        var problems = (record?.problems ?? []).map { "check: " + $0 }
        problems += (installProblems + extra).map { "install: " + $0 }
        if latest != nil, plan.target == nil, let line = plan.blocked, !problems.contains("install: " + line) {
            problems.append("install: " + line)
        }
        return UpdateReply(version: plan.version, standalone: plan.standalone, canUpdate: plan.target != nil,
                           latest: latest, state: phase ?? (installProblems.isEmpty ? "idle" : "failed"),
                           problems: problems)
    }

    public func get() -> UpdateReply {
        lock.lock(); defer { lock.unlock() }
        return reply()
    }

    /// Takes the one working slot; false when a check or an install already has it.
    private func begin(_ name: String, clearing: Bool = false) -> Bool {
        lock.lock(); defer { lock.unlock() }
        guard phase == nil else { return false }
        phase = name
        if clearing { installProblems = [] }
        return true
    }

    private func store(_ result: Result<ReleaseInfo, UpdateFailure>) {
        let at = now().timeIntervalSince1970
        switch result {
        case .success(let release):
            let newer = VersionOrder.newer(release.version, than: plan.version)
            prefs.put(UpdateRecord(at: at, latest: newer ? release.version : nil, problems: []),
                      UpdateService.prefsKey)
        case .failure(let failure):
            // a check that got no answer keeps the version an earlier one found
            let known = prefs.get(UpdateService.prefsKey, UpdateRecord.self)?.latest
            prefs.put(UpdateRecord(at: at, latest: known, problems: failure.lines), UpdateService.prefsKey)
        }
    }

    /// Reads the feed now and remembers the answer. Nothing when this process never checks.
    @discardableResult
    public func check() -> UpdateReply {
        guard let feed = plan.feed, begin("checking") else { return get() }
        lock.lock()
        checkedAt = now()
        lock.unlock()
        onChange?()
        store(updater.latest(feed: feed, local: plan.local))
        lock.lock()
        phase = nil
        lock.unlock()
        onChange?()
        return get()
    }

    /// A check, unless the last one (answered or not) is less than `interval` old.
    public func checkIfDue() {
        guard plan.feed != nil else { return }
        let current = now().timeIntervalSince1970
        lock.lock()
        let mine = checkedAt?.timeIntervalSince1970
        lock.unlock()
        let stored = prefs.get(UpdateService.prefsKey, UpdateRecord.self)?.at
        for at in [mine, stored] {
            // a time in the future (the clock was set back) holds nothing back
            if let at = at, current - at >= 0, current - at < UpdateService.interval { return }
        }
        check()
    }

    /// Reads the feed again, then downloads, checks and swaps in its release when it is newer.
    public func install() -> InstallOutcome {
        guard let feed = plan.feed, let target = plan.target else {
            lock.lock(); defer { lock.unlock() }
            return .reply(reply(extra: [plan.blocked ?? Texts.updateUnavailable]))
        }
        guard begin(UpdatePhase.downloading.rawValue, clearing: true) else { return .reply(get()) }
        onChange?()
        var lines: [String] = []
        var installed: String?
        let result = updater.latest(feed: feed, local: plan.local)
        store(result)
        switch result {
        case .failure(let failure):
            lines = failure.lines
        case .success(let release):
            // a feed that no longer names a newer version: nothing to do, and nothing failed
            guard VersionOrder.newer(release.version, than: plan.version) else { break }
            lines = updater.install(release, target: target) { step in
                self.lock.lock()
                self.phase = step.rawValue
                self.lock.unlock()
                self.onChange?()
            }
            if lines.isEmpty { installed = release.version }
        }
        if installed != nil {
            // the bundle in place is that version now: the next start has nothing newer to show
            prefs.put(UpdateRecord(at: now().timeIntervalSince1970, latest: nil, problems: []),
                      UpdateService.prefsKey)
        }
        lock.lock()
        phase = nil
        installProblems = lines
        lock.unlock()
        onChange?()
        if let version = installed { return .installed(version) }
        return .reply(get())
    }
}
