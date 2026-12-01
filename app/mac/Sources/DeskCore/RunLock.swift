import Foundation

public extension Config {
    /// The file whose `flock` makes runs exclusive across processes (`--run` and the app): next to the home folder.
    var runLock: URL {
        home.deletingLastPathComponent().appendingPathComponent("run.lock")
    }
}

public enum LockOutcome<T> {
    case done(T)
    /// Another process holds the lock.
    case busy
    /// The lock file could not be opened.
    case unavailable
}

public enum RunLock {
    /// Runs `body` holding an exclusive `flock` on `file` (made with its folder when missing); never waits.
    public static func withExclusive<T>(_ file: URL, _ body: () -> T) -> LockOutcome<T> {
        try? FileManager.default.createDirectory(at: file.deletingLastPathComponent(),
                                                 withIntermediateDirectories: true)
        let fd = open(file.path, O_CREAT | O_RDWR, 0o644)
        guard fd >= 0 else { return .unavailable }
        defer { close(fd) }
        guard flock(fd, LOCK_EX | LOCK_NB) == 0 else { return .busy }
        defer { flock(fd, LOCK_UN) }
        return .done(body())
    }
}
