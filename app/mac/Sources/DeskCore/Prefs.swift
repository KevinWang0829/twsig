import Foundation

public protocol Prefs: AnyObject {
    func data(_ key: String) -> Data?
    func set(_ data: Data?, _ key: String)
}

public extension Prefs {
    func get<T: Decodable>(_ key: String, _ type: T.Type) -> T? {
        guard let raw = data(key) else { return nil }
        return try? JSONDecoder().decode(T.self, from: raw)
    }

    func put<T: Encodable>(_ value: T?, _ key: String) {
        guard let value = value else { set(nil, key); return }
        set(try? JSONEncoder().encode(value), key)
    }
}

/// One JSON object file {key: base64}, written atomically; a missing file is empty.
/// A file that exists but is not a JSON object of strings is moved aside to `<file>.corrupt`.
/// Reads and writes take an flock on `<file>.lock`, so two processes never drop each other's keys.
public final class FilePrefs: Prefs {
    private let file: URL
    private let lock = NSLock()
    public private(set) var damaged = false

    public init(file: URL) { self.file = file }

    private var lockPath: String { file.path + ".lock" }

    private func withFileLock<T>(_ body: () -> T) -> T {
        lock.lock(); defer { lock.unlock() }
        try? FileManager.default.createDirectory(at: file.deletingLastPathComponent(),
                                                 withIntermediateDirectories: true)
        let fd = open(lockPath, O_CREAT | O_RDWR, 0o644)
        if fd >= 0 { flock(fd, LOCK_EX) }
        defer { if fd >= 0 { flock(fd, LOCK_UN); close(fd) } }
        return body()
    }

    // Caller holds the locks.
    private func load() -> [String: String] {
        guard FileManager.default.fileExists(atPath: file.path) else { return [:] }
        if let raw = try? Data(contentsOf: file),
           let object = try? JSONSerialization.jsonObject(with: raw) as? [String: String] {
            return object
        }
        let aside = URL(fileURLWithPath: file.path + ".corrupt")
        try? FileManager.default.removeItem(at: aside)
        try? FileManager.default.moveItem(at: file, to: aside)
        damaged = true
        return [:]
    }

    public func data(_ key: String) -> Data? {
        withFileLock {
            guard let text = load()[key] else { return nil }
            return Data(base64Encoded: text)
        }
    }

    public func set(_ data: Data?, _ key: String) {
        withFileLock {
            var all = load()
            if let data = data { all[key] = data.base64EncodedString() } else { all.removeValue(forKey: key) }
            guard let raw = try? JSONSerialization.data(withJSONObject: all, options: [.sortedKeys]) else { return }
            try? raw.write(to: file, options: .atomic)
        }
    }
}

/// The app's real preferences. Never used by tests.
public final class DefaultsPrefs: Prefs {
    private let defaults = UserDefaults.standard

    public init() {}

    public func data(_ key: String) -> Data? { defaults.data(forKey: key) }

    public func set(_ data: Data?, _ key: String) {
        if let data = data { defaults.set(data, forKey: key) } else { defaults.removeObject(forKey: key) }
    }
}
