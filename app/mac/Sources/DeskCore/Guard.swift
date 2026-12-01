import Foundation

public enum GuardResult: Equatable {
    case ok(Fingerprint?)
    case mismatch([String])
    case other([String])
    case unavailable([String])
}

public struct Accepted: Codable, Equatable {
    public var at: String
    public var old: Fingerprint?
    public var new: Fingerprint?
    public init(at: String, old: Fingerprint?, new: Fingerprint?) {
        self.at = at
        self.old = old
        self.new = new
    }
}

/// The second copy of the notification log's fingerprint, kept in the app's preferences.
public struct Guard {
    static let copyKey = "anchor.copy"
    static let acceptedKey = "anchor.accepted"
    static let expectedPrefix = "expected: "

    let engine: Engine
    let prefs: Prefs

    public init(engine: Engine, prefs: Prefs) {
        self.engine = engine
        self.prefs = prefs
    }

    static func unavailableLines(_ error: Error) -> [String] {
        let head = "anchor check: no answer"
        if case EngineError.unreadable(let lines) = error { return [head] + lines }
        if let message = (error as? LocalizedError)?.errorDescription, !message.isEmpty { return [head, message] }
        return [head]
    }

    private var stored: Fingerprint? { prefs.get(Guard.copyKey, Fingerprint.self) }

    private func classify(_ report: AnchorReport) -> GuardResult {
        let expected = report.problems.filter { $0.hasPrefix(Guard.expectedPrefix) }
        if !expected.isEmpty { return .mismatch(expected) }
        if !report.problems.isEmpty { return .other(report.problems) }
        return .ok(report.last)
    }

    public func check() -> GuardResult {
        let report: AnchorReport
        do {
            report = try engine.anchorCheck(expect: stored)
        } catch {
            return .unavailable(Guard.unavailableLines(error))
        }
        let result = classify(report)
        // A plain check only moves the copy forward; `accept` is the only way down.
        if case .ok(let last) = result, let last = last, last.count >= (stored?.count ?? 0) {
            prefs.put(last, Guard.copyKey)
        }
        return result
    }

    public func accept(at: String) -> GuardResult {
        let report: AnchorReport
        do {
            report = try engine.anchorCheck(expect: nil)
        } catch {
            return .unavailable(Guard.unavailableLines(error))
        }
        var history = prefs.get(Guard.acceptedKey, [Accepted].self) ?? []
        history.append(Accepted(at: at, old: stored, new: report.last))
        prefs.put(history, Guard.acceptedKey)
        prefs.put(report.last, Guard.copyKey)
        return classify(report)
    }
}
