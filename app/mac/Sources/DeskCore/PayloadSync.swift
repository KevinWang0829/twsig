import Foundation

/// The standalone app's payload, unpacked from the bundle into the support folder whenever the root's `.payload` does
/// not name the bundle's payload version (or a part is missing):
///   - the engine tree `payload/root` over the root: only the entries the payload owns are replaced; `data/` and
///     anything else in the root is never touched;
///   - the Python `payload/python` as a whole to `<support>/python`, so the interpreter never runs from the bundle.
///
/// Both are first copied to temporary siblings (`.payload-incoming` in the root, `.python-incoming` next to the
/// Python); `.payload` is removed before the first swap and written after the last, so an interrupted copy or swap is
/// never taken for a finished one: the next start redoes the whole step (and first removes what was left).
/// Copies carry file contents, permission bits and symlinks only, never extended attributes (no quarantine mark).
///
/// A copy can report how far it is: the items (files, folders, symlinks) are counted before anything is copied, then
/// `progress(copied, total)` is called once with 0 and once after each item, on the thread that copies.
public struct PayloadSync {
    public typealias Progress = (_ copied: Int, _ total: Int) -> Void

    /// What the payload owns in the root, as paths relative to it.
    public static let owned = ["src", "rules", "registrations", "reports", "seed", "app/web", "pyproject.toml"]
    public static let marker = ".payload"
    static let incoming = ".payload-incoming"
    static let outgoing = ".payload-old"
    static let pythonIncoming = ".python-incoming"
    static let pythonOutgoing = ".python-old"

    public let source: URL
    public let root: URL
    public let version: String
    public let pythonSource: URL?
    public let pythonTarget: URL?

    public init(source: URL, root: URL, version: String, pythonSource: URL? = nil, pythonTarget: URL? = nil) {
        self.source = source
        self.root = root
        self.version = version
        self.pythonSource = pythonSource
        self.pythonTarget = pythonTarget
    }

    public init?(config: Config) {
        guard config.standalone, let payload = config.payload else { return nil }
        self.init(source: payload.source, root: config.root, version: payload.version,
                  pythonSource: payload.pythonSource, pythonTarget: payload.pythonTarget)
    }

    /// The version the root holds, nil when it holds none (first start, or an interrupted copy).
    public var current: String? {
        guard let data = try? Data(contentsOf: root.appendingPathComponent(PayloadSync.marker)) else { return nil }
        let text = String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
        return text.isEmpty ? nil : text
    }

    public var needed: Bool {
        if current != version { return true }
        let fm = FileManager.default
        if !fm.fileExists(atPath: root.appendingPathComponent("src").path) { return true }
        if let target = pythonTarget, !fm.fileExists(atPath: target.appendingPathComponent("bin").path) { return true }
        return false
    }

    /// Unpacks the payload. Throws on any failure (the root then has no `.payload`, or still the old one when the
    /// failure came before the first swap).
    public func perform(progress: Progress? = nil) throws {
        let fm = FileManager.default
        try fm.createDirectory(at: root, withIntermediateDirectories: true)
        let incoming = root.appendingPathComponent(PayloadSync.incoming, isDirectory: true)
        let outgoing = root.appendingPathComponent(PayloadSync.outgoing, isDirectory: true)
        var leftovers = [incoming, outgoing]
        var pyIncoming: URL?, pyOutgoing: URL?
        if let target = pythonTarget {
            let parent = target.deletingLastPathComponent()
            try fm.createDirectory(at: parent, withIntermediateDirectories: true)
            pyIncoming = parent.appendingPathComponent(PayloadSync.pythonIncoming, isDirectory: true)
            pyOutgoing = parent.appendingPathComponent(PayloadSync.pythonOutgoing, isDirectory: true)
            leftovers += [pyIncoming!, pyOutgoing!]
        }
        for folder in leftovers where PayloadSync.exists(folder) { try fm.removeItem(at: folder) }

        // 1. Copy everything to the temporary siblings (with a progress: count first, which copies nothing).
        var copied = 0
        var item: (() -> Void)?
        if let progress = progress {
            let total = try itemCount()
            progress(0, total)
            item = {
                copied += 1
                progress(copied, total)
            }
        }
        try fm.createDirectory(at: incoming, withIntermediateDirectories: true)
        for entry in PayloadSync.owned {
            let from = source.appendingPathComponent(entry)
            guard PayloadSync.exists(from) else { continue }
            let to = incoming.appendingPathComponent(entry)
            try fm.createDirectory(at: to.deletingLastPathComponent(), withIntermediateDirectories: true)
            try PayloadSync.copyTree(from, to, item: item)
        }
        if let from = pythonSource, let to = pyIncoming { try PayloadSync.copyTree(from, to, item: item) }

        // 2. Swap, without a marker in between.
        let marker = root.appendingPathComponent(PayloadSync.marker)
        if PayloadSync.exists(marker) { try fm.removeItem(at: marker) }
        if let target = pythonTarget, let fresh = pyIncoming, let old = pyOutgoing {
            if PayloadSync.exists(target) { try fm.moveItem(at: target, to: old) }
            if PayloadSync.exists(fresh) { try fm.moveItem(at: fresh, to: target) }
        }
        try fm.createDirectory(at: outgoing, withIntermediateDirectories: true)
        for entry in PayloadSync.owned {
            let live = root.appendingPathComponent(entry)
            let fresh = incoming.appendingPathComponent(entry)
            if PayloadSync.exists(live) {
                let old = outgoing.appendingPathComponent(entry)
                try fm.createDirectory(at: old.deletingLastPathComponent(), withIntermediateDirectories: true)
                try fm.moveItem(at: live, to: old)
            }
            if PayloadSync.exists(fresh) {
                try fm.createDirectory(at: live.deletingLastPathComponent(), withIntermediateDirectories: true)
                try fm.moveItem(at: fresh, to: live)
            }
        }
        try Data((version + "\n").utf8).write(to: marker, options: .atomic)
        for folder in leftovers { try? fm.removeItem(at: folder) }
    }

    /// The step as the app and `Desk --run` take it: nothing when the root is current; otherwise the copy, under the
    /// cross-process run lock. While another process holds the lock (a run, or another copy), waits until either the
    /// root is current or the lock is free. Returns the lines of a failure, or [] when the root is current.
    /// `progress` is only called when this call copies.
    public func ensure(lockFile: URL, poll: TimeInterval = 0.5, progress: Progress? = nil) -> [String] {
        while true {
            if !needed { return [] }
            switch RunLock.withExclusive(lockFile, { () -> [String] in
                guard needed else { return [] }
                do {
                    try perform(progress: progress)
                    return []
                } catch {
                    return ["\(error.localizedDescription)"]
                }
            }) {
            case .done(let lines): return lines
            case .busy: Thread.sleep(forTimeInterval: poll)
            case .unavailable: return ["run.lock"]
            }
        }
    }

    // MARK: - Copying without extended attributes

    /// A path that exists, a dangling symlink included.
    static func exists(_ url: URL) -> Bool {
        var info = stat()
        return lstat(url.path, &info) == 0
    }

    public enum CopyError: Error, LocalizedError {
        case failed(String, Int32)
        public var errorDescription: String? {
            switch self {
            case .failed(let path, let code): return "\(path): \(String(cString: strerror(code)))"
            }
        }
    }

    /// The items `perform` copies: every file, folder and symlink of the owned entries and of the Python. Reads the
    /// source only.
    public func itemCount() throws -> Int {
        var total = 0
        for entry in PayloadSync.owned {
            let from = source.appendingPathComponent(entry)
            if PayloadSync.exists(from) { total += try PayloadSync.countTree(from) }
        }
        if let from = pythonSource, pythonTarget != nil { total += try PayloadSync.countTree(from) }
        return total
    }

    /// How many items `copyTree` makes of this path (itself included).
    static func countTree(_ from: URL) throws -> Int {
        var info = stat()
        guard lstat(from.path, &info) == 0 else { throw CopyError.failed(from.path, errno) }
        switch info.st_mode & S_IFMT {
        case S_IFLNK, S_IFREG:
            return 1
        case S_IFDIR:
            var total = 1
            for name in try FileManager.default.contentsOfDirectory(atPath: from.path) {
                total += try countTree(from.appendingPathComponent(name))
            }
            return total
        default:
            return 0
        }
    }

    /// Copies a file, a symlink or a folder tree: contents, permission bits and symlinks; no extended attributes,
    /// ACLs or flags. `item` is called once for each file, folder and symlink made.
    public static func copyTree(_ from: URL, _ to: URL, item: (() -> Void)? = nil) throws {
        var info = stat()
        guard lstat(from.path, &info) == 0 else { throw CopyError.failed(from.path, errno) }
        let mode = info.st_mode & S_IFMT
        let permissions = info.st_mode & 0o7777
        if mode == S_IFLNK {
            let target = try FileManager.default.destinationOfSymbolicLink(atPath: from.path)
            try FileManager.default.createSymbolicLink(atPath: to.path, withDestinationPath: target)
            item?()
        } else if mode == S_IFDIR {
            guard mkdir(to.path, 0o700) == 0 else { throw CopyError.failed(to.path, errno) }
            item?()
            let names = try FileManager.default.contentsOfDirectory(atPath: from.path)
            for name in names.sorted() {
                try copyTree(from.appendingPathComponent(name), to.appendingPathComponent(name), item: item)
            }
            guard chmod(to.path, permissions) == 0 else { throw CopyError.failed(to.path, errno) }
        } else if mode == S_IFREG {
            guard copyfile(from.path, to.path, nil, copyfile_flags_t(COPYFILE_DATA | COPYFILE_EXCL)) == 0 else {
                throw CopyError.failed(from.path, errno)
            }
            guard chmod(to.path, permissions) == 0 else { throw CopyError.failed(to.path, errno) }
            item?()
        }
        // anything else (sockets, devices) is not part of a payload and is left out
    }
}

/// A downloaded app opened straight from its download folder runs from a random read-only copy (App Translocation),
/// which disappears when it quits: nothing may be installed or started from there.
public enum Translocation {
    public static func applies(bundlePath: String) -> Bool {
        bundlePath.contains("/AppTranslocation/")
    }
}
