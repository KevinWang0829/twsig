import Foundation

public struct Fingerprint: Codable, Equatable {
    public var count: Int
    public var last_hash: String
    public var last_date: String?
    public var at: String?
    public init(count: Int, last_hash: String, last_date: String? = nil, at: String? = nil) {
        self.count = count
        self.last_hash = last_hash
        self.last_date = last_date
        self.at = at
    }
}

public struct AnchorReport: Equatable {
    public var problems: [String]
    public var last: Fingerprint?
    public init(problems: [String], last: Fingerprint?) {
        self.problems = problems
        self.last = last
    }
}

public enum DailyOutcome: Equatable {
    case status(Status)
    case busy
    case failed([String])
}

public enum EngineError: Error, Equatable { case unreadable([String]) }

public struct Engine {
    public let config: Config
    public let runner: ProcessRunner

    public init(config: Config, runner: ProcessRunner) {
        self.config = config
        self.runner = runner
    }

    private func twsig(_ arguments: [String], timeout: TimeInterval) throws -> ProcessResult {
        try runner.run(config.python, ["-m", "twsig"] + arguments, cwd: config.root, timeout: timeout)
    }

    static func lines(_ data: Data) -> [String] {
        String(decoding: data, as: UTF8.self)
            .split(whereSeparator: { $0 == "\n" || $0 == "\r" })
            .map(String.init)
            .filter { !$0.isEmpty }
    }

    private struct AnchorWire: Decodable {
        var last: Fingerprint?
        var problems: [String]
    }

    public func anchorCheck(expect: Fingerprint?) throws -> AnchorReport {
        var arguments = ["anchor", "check", "--home", config.home.path, "--anchor", config.anchor.path]
        if let expect = expect {
            arguments += ["--count", String(expect.count), "--hash", expect.last_hash]
        }
        let result = try twsig(arguments, timeout: 120)
        do {
            let wire = try JSONDecoder().decode(AnchorWire.self, from: result.stdout)
            return AnchorReport(problems: wire.problems, last: wire.last)
        } catch {
            throw EngineError.unreadable(Engine.lines(result.stderr))
        }
    }

    public func daily() -> DailyOutcome {
        var arguments = ["daily", "--home", config.home.path, "--anchor", config.anchor.path]
        if config.noUpdate { arguments.append("--no-update") }
        let result: ProcessResult
        do {
            result = try twsig(arguments, timeout: 3600)
        } catch {
            return .failed(["\(error)"])
        }
        guard result.status == 0 || result.status == 1,
              let status = try? JSONDecoder().decode(Status.self, from: result.stdout) else {
            let lines = Engine.lines(result.stderr)
            return .failed(lines.isEmpty ? ["daily: no answer (exit \(result.status))"] : lines)
        }
        if status.problems == ["another run is in progress"] { return .busy }
        return .status(status)
    }

    public func readStatus() -> Status? {
        let url = config.home.appendingPathComponent("status.json")
        guard let data = try? Data(contentsOf: url) else { return nil }
        return try? JSONDecoder().decode(Status.self, from: data)
    }

    public var ledgerExists: Bool {
        FileManager.default.fileExists(atPath: config.home.appendingPathComponent("ledger.jsonl").path)
    }
}
