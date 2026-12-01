import Foundation

public struct ProcessResult: Equatable {
    public var status: Int32
    public var stdout, stderr: Data
    public init(status: Int32, stdout: Data = Data(), stderr: Data = Data()) {
        self.status = status
        self.stdout = stdout
        self.stderr = stderr
    }
}

public protocol ProcessRunner {
    func run(_ executable: URL, _ arguments: [String], cwd: URL?, timeout: TimeInterval) throws -> ProcessResult
}

private final class Collector {
    private let lock = NSLock()
    private var buffer = Data()

    func append(_ chunk: Data) {
        lock.lock()
        buffer.append(chunk)
        lock.unlock()
    }

    var data: Data {
        lock.lock()
        defer { lock.unlock() }
        return buffer
    }
}

public struct SystemProcessRunner: ProcessRunner {
    /// Seconds between SIGTERM and SIGKILL after a timeout.
    public var grace: TimeInterval
    /// Seconds to keep waiting for the pipes once the child has ended (a descendant may still hold them).
    public var drainWait: TimeInterval
    /// The child's whole environment; nil inherits this process's (Config.engineEnvironment).
    public var environment: [String: String]?

    public init(grace: TimeInterval = 5, drainWait: TimeInterval = 1, environment: [String: String]? = nil) {
        self.grace = grace
        self.drainWait = drainWait
        self.environment = environment
    }

    public func run(_ executable: URL, _ arguments: [String], cwd: URL?, timeout: TimeInterval) throws -> ProcessResult {
        let process = Process()
        process.executableURL = executable
        process.arguments = arguments
        process.currentDirectoryURL = cwd
        if let environment = environment { process.environment = environment }
        let outPipe = Pipe()
        let errPipe = Pipe()
        process.standardOutput = outPipe
        process.standardError = errPipe
        process.standardInput = FileHandle.nullDevice

        let finished = DispatchSemaphore(value: 0)
        process.terminationHandler = { _ in finished.signal() }
        try process.run()

        // Both pipes are drained while the process runs, so a full pipe never blocks it.
        // The readers are never joined for good: a descendant that keeps a pipe open cannot hold `run`.
        let group = DispatchGroup()
        let out = Collector()
        let err = Collector()
        for (pipe, collector) in [(outPipe, out), (errPipe, err)] {
            group.enter()
            let handle = pipe.fileHandleForReading
            DispatchQueue.global().async {
                while true {
                    let chunk = handle.availableData
                    if chunk.isEmpty { break }
                    collector.append(chunk)
                }
                group.leave()
            }
        }

        var timedOut = false
        if finished.wait(timeout: .now() + timeout) == .timedOut {
            timedOut = true
            process.terminate()
            if finished.wait(timeout: .now() + grace) == .timedOut {
                kill(process.processIdentifier, SIGKILL)
                _ = finished.wait(timeout: .now() + 1)
            }
        }
        _ = group.wait(timeout: .now() + drainWait)
        let status: Int32 = timedOut ? -1 : process.terminationStatus
        return ProcessResult(status: status, stdout: out.data, stderr: err.data)
    }
}
