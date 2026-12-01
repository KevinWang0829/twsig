import Foundation

/// What the app does next after a fingerprint check or one of its own runs.
public enum ShellStep: Equatable {
    /// At start-up: go on to the server. While the page is shown: tell the page a run happened.
    case proceed
    /// A mismatch (ruling S6): stop the server, show the lines with the recheck and accept buttons.
    case stop([String])
    /// The check gave no answer: show the lines with a retry button; the server is not started.
    case fail([String])
}

public enum ShellFlow {
    /// `pageShown`: the server runs and the page is on screen (a run by `--run` was announced to the app). Only a
    /// mismatch stops a shown page; an unanswered check there leaves the page alone.
    public static func afterGuard(_ result: GuardResult, pageShown: Bool) -> ShellStep {
        switch result {
        case .ok, .other: return .proceed
        case .mismatch(let lines): return .stop(lines)
        case .unavailable(let lines): return pageShown ? .proceed : .fail(lines)
        }
    }

    /// The app's own runner: a run stopped by a mismatch stops the shown page too; nothing else changes the screen
    /// (the runner itself signals the page after a run).
    public static func afterRun(_ report: RunReport) -> ShellStep? {
        report.outcome == "stopped" ? .stop(report.guardLines) : nil
    }

    /// A failed main-frame load that is a real failure: a cancelled load (a newer load replaced it) and a load the
    /// navigation policy refused (WebKit's "frame load interrupted", 102) are not.
    public static func pageLoadFailed(domain: String, code: Int) -> Bool {
        if domain == NSURLErrorDomain && code == NSURLErrorCancelled { return false }
        if domain == "WebKitErrorDomain" && code == 102 { return false }
        return true
    }
}
