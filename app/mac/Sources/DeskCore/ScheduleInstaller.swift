import Foundation

public enum AgentState: Equatable { case absent, current, stale }

public struct ScheduleInstaller {
    let agentsDir: URL
    let uid: UInt32
    let runner: ProcessRunner?
    /// The pause before the one retry of a failed `bootstrap` (tests pass one that does not sleep).
    let wait: (TimeInterval) -> Void

    static let launchctl = URL(fileURLWithPath: "/bin/launchctl")

    public init(agentsDir: URL, uid: UInt32, runner: ProcessRunner?,
                wait: @escaping (TimeInterval) -> Void = { Thread.sleep(forTimeInterval: $0) }) {
        self.agentsDir = agentsDir
        self.uid = uid
        self.runner = runner
        self.wait = wait
    }

    var file: URL { agentsDir.appendingPathComponent("\(LaunchAgent.label).plist") }

    public func state(expected: Data) -> AgentState {
        guard let found = try? Data(contentsOf: file) else { return .absent }
        return found == expected ? .current : .stale
    }

    public func install(_ plist: Data) -> [String] {
        let fm = FileManager.default
        guard !plist.isEmpty else { return ["empty plist"] }
        let temp = agentsDir.appendingPathComponent(".\(LaunchAgent.label).\(UUID().uuidString).tmp")
        do {
            try fm.createDirectory(at: agentsDir, withIntermediateDirectories: true)
            try plist.write(to: temp)
            if fm.fileExists(atPath: file.path) {
                _ = try fm.replaceItemAt(file, withItemAt: temp)
            } else {
                try fm.moveItem(at: temp, to: file)
            }
        } catch {
            try? fm.removeItem(at: temp)
            return ["\(error.localizedDescription)"]
        }
        guard let runner = runner else { return [] }
        _ = try? runner.run(Self.launchctl, ["bootout", "gui/\(uid)/\(LaunchAgent.label)"], cwd: nil, timeout: 30)
        // launchd can refuse a bootstrap right after a bootout (the old job still going away): one more try after 1 s.
        let first = bootstrap(runner)
        if first.isEmpty { return [] }
        wait(1)
        return bootstrap(runner)
    }

    private func bootstrap(_ runner: ProcessRunner) -> [String] {
        do {
            let result = try runner.run(Self.launchctl, ["bootstrap", "gui/\(uid)", file.path], cwd: nil, timeout: 30)
            if result.status != 0 {
                let lines = Engine.lines(result.stderr)
                return lines.isEmpty ? ["launchctl bootstrap \(result.status)"] : lines
            }
        } catch {
            return ["\(error.localizedDescription)"]
        }
        return []
    }

    /// Whether launchd has the agent loaded (`launchctl print`, read-only); nil without a runner (dry mode: unknown).
    public func loaded() -> Bool? {
        guard let runner = runner else { return nil }
        guard let result = try? runner.run(Self.launchctl, ["print", "gui/\(uid)/\(LaunchAgent.label)"], cwd: nil,
                                           timeout: 30) else { return false }
        return result.status == 0
    }

    public func remove() -> [String] {
        if let runner = runner {
            _ = try? runner.run(Self.launchctl, ["bootout", "gui/\(uid)/\(LaunchAgent.label)"], cwd: nil, timeout: 30)
        }
        guard FileManager.default.fileExists(atPath: file.path) else { return [] }
        do { try FileManager.default.removeItem(at: file) } catch { return ["\(error.localizedDescription)"] }
        return []
    }
}
