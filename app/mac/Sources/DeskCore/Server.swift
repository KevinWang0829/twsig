import Foundation

public enum ServerError: Error, Equatable {
    case notStarted([String])
    case noAddress
}

/// What one `twsig serve` process has told us so far. Written by the reader threads and the termination
/// handler, read by `start`; every access holds `lock`.
private final class Launch {
    private let lock = NSLock()
    private var buffer = Data()
    private var firstLine: String?
    private var errors = Data()
    private var status: Int32?
    let ready = DispatchSemaphore(value: 0)
    let exited = DispatchSemaphore(value: 0)
    let errDrained = DispatchGroup()

    func stdout(_ chunk: Data) {
        lock.lock(); defer { lock.unlock() }
        guard firstLine == nil else { return }
        buffer.append(chunk)
        if let newline = buffer.firstIndex(of: UInt8(ascii: "\n")) {
            firstLine = String(decoding: buffer[buffer.startIndex..<newline], as: UTF8.self)
            buffer = Data()
            ready.signal()
        }
    }

    func stderr(_ chunk: Data) {
        lock.lock(); defer { lock.unlock() }
        if errors.count < 65_536 { errors.append(chunk) }
    }

    func ended(_ code: Int32) {
        lock.lock()
        status = code
        lock.unlock()
        ready.signal()
        exited.signal()
    }

    var line: String? { lock.lock(); defer { lock.unlock() }; return firstLine }
    var exitStatus: Int32? { lock.lock(); defer { lock.unlock() }; return status }
    var errorLines: [String] { lock.lock(); defer { lock.unlock() }; return Engine.lines(errors) }
}

/// The local web server: `python -m twsig serve --home --anchor --web`, one at a time.
/// Thread-safe: `start`, `stop` and `onExit` may be used from any queue.
public final class Server {
    private let config: Config
    private let lock = NSLock()
    private var process: Process?
    private var launch: Launch?
    private var live = false          // started and not being stopped: an end now is reported to onExit
    private var exitHandler: ((Int32) -> Void)?
    private var stops = 0             // counts stop() calls: a start that sees it move quits its own child
    /// Tests only: runs right after the child is spawned, before it is registered.
    var afterSpawn: (() -> Void)?

    /// Called once, on a background queue, when a started process ends without `stop()`.
    public var onExit: ((Int32) -> Void)? {
        get { lock.lock(); defer { lock.unlock() }; return exitHandler }
        set { lock.lock(); exitHandler = newValue; lock.unlock() }
    }

    public init(config: Config) { self.config = config }

    public static func allowed(_ url: URL, base: URL) -> Bool {
        guard let scheme = url.scheme?.lowercased(), scheme == base.scheme?.lowercased(),
              let host = url.host?.lowercased(), host == base.host?.lowercased(),
              url.port == base.port else { return false }
        return true
    }

    private static func drain(_ handle: FileHandle, _ sink: @escaping (Data) -> Void, group: DispatchGroup? = nil) {
        group?.enter()
        DispatchQueue.global().async {
            while true {
                let chunk = handle.availableData
                if chunk.isEmpty { break }
                sink(chunk)
            }
            group?.leave()
        }
    }

    public func start(timeout: TimeInterval = 20) throws -> URL {
        stop()
        lock.lock()
        let generation = stops
        lock.unlock()
        let process = Process()
        process.executableURL = config.python
        process.arguments = ["-m", "twsig", "serve", "--home", config.home.path,
                             "--anchor", config.anchor.path, "--web", config.web.path]
        process.currentDirectoryURL = config.root
        if let environment = config.engineEnvironment(ProcessInfo.processInfo.environment) {
            process.environment = environment
        }
        process.standardInput = FileHandle.nullDevice
        let outPipe = Pipe()
        let errPipe = Pipe()
        process.standardOutput = outPipe
        process.standardError = errPipe

        let launch = Launch()
        process.terminationHandler = { [weak self] ended in
            launch.ended(ended.terminationStatus)
            guard let self = self else { return }
            self.lock.lock()
            let report = self.live && self.launch === launch
            if report { self.live = false }
            let handler = self.exitHandler
            self.lock.unlock()
            if report { handler?(ended.terminationStatus) }
        }
        do {
            try process.run()
        } catch {
            throw ServerError.notStarted(["\(error.localizedDescription)"])
        }
        afterSpawn?()
        lock.lock()
        let stopped = stops != generation
        if !stopped {
            self.process = process
            self.launch = launch
        }
        lock.unlock()
        if stopped {
            // stop() came while the child was being spawned and could not see it: end it here.
            Server.end(process, launch)
            throw ServerError.notStarted([])
        }
        Server.drain(outPipe.fileHandleForReading, launch.stdout)
        Server.drain(errPipe.fileHandleForReading, launch.stderr, group: launch.errDrained)

        if launch.ready.wait(timeout: .now() + timeout) == .timedOut {
            stop()
            throw ServerError.noAddress
        }
        if let code = launch.exitStatus {
            _ = launch.errDrained.wait(timeout: .now() + 1)
            let lines = launch.errorLines
            stop()
            throw ServerError.notStarted(lines.isEmpty ? ["serve: exit \(code)"] : lines)
        }
        guard let line = launch.line,
              let object = try? JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String: Any],
              let text = object["url"] as? String,
              let url = URL(string: text), url.scheme != nil, url.host != nil, url.port != nil else {
            stop()
            throw ServerError.noAddress
        }
        lock.lock()
        let current = self.launch === launch && launch.exitStatus == nil
        if current { live = true }
        lock.unlock()
        guard current else {
            _ = launch.errDrained.wait(timeout: .now() + 1)
            let lines = launch.errorLines
            throw ServerError.notStarted(lines.isEmpty ? ["serve: exit \(launch.exitStatus ?? -1)"] : lines)
        }
        return url
    }

    /// SIGTERM, up to 3 s, then SIGKILL. Safe to call twice and when nothing runs.
    public func stop() {
        lock.lock()
        let process = self.process
        let launch = self.launch
        live = false
        stops += 1
        self.process = nil
        lock.unlock()
        guard let process = process, let launch = launch else { return }
        Server.end(process, launch)
    }

    private static func end(_ process: Process, _ launch: Launch) {
        guard launch.exitStatus == nil else { return }
        process.terminate()
        if launch.exited.wait(timeout: .now() + 3) == .timedOut {
            kill(process.processIdentifier, SIGKILL)
            _ = launch.exited.wait(timeout: .now() + 2)
        }
    }
}
