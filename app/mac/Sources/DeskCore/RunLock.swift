import Foundation

public extension Config {
    /// The file whose `flock` makes runs exclusive across processes (`--run` and the app): next to the home folder.
    var runLock: URL {
        home.deletingLastPathComponent().appendingPathComponent("run.lock")
    }
}
