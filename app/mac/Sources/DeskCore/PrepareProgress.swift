import Foundation

/// Which app is getting ready: the downloadable one (its engine and Python are copied out of the bundle) or the
/// one built from the sources (its Python environment is made in the project folder, the first time only).
public enum AppKind: Equatable {
    case standalone, development

    public init(standalone: Bool) { self = standalone ? .standalone : .development }
}

/// What the app reports while its preparing screen is shown, in the order it happens.
public enum PrepareEvent: Equatable {
    /// The import check that decides whether anything has to be made (`Environment.ready`).
    case checking
    /// A step of the payload copy or of `Environment.prepare` began.
    case step(EnvStep)
    /// The payload copy: items copied so far, items to copy.
    case copied(Int, of: Int)
    /// The fingerprint check began.
    case verifying
    /// The local server is being started.
    case starting
    /// The server answered and its page takes the screen's place.
    case ready
    /// Time went by: the seconds since the last event or tick. The model has no clock of its own.
    case tick(Double)
}

/// The bar and the line of the preparing screen, for one preparation (a retry starts a new one).
///
/// Each step owns a fixed share of the bar. A step that begins puts the bar at the start of its share, so the
/// shares of the steps before it that did not run are passed at once; `ready` puts it at 1. Inside a share the
/// bar moves in two cases only:
///   - the payload copy counts: items copied over items to copy;
///   - a step with an expected duration (`expected`) is estimated from the time it has taken so far. The estimate
///     comes from a measurement, not from the step itself: it slows down as it goes and never reaches the end of
///     the share, which only the next step's beginning passes.
/// Any other step cannot say how far it is and is short or of unknown length: the bar stays where it is until
/// the next one begins. The fraction never goes backward.
public struct PrepareProgress: Equatable {
    /// The steps in the order they run. `probe` is the development build's first import check: when it passes,
    /// none of venv, packages, path and check runs.
    enum Phase: Int, CaseIterable { case payload, probe, venv, packages, path, check, verify, start }

    /// The shares, in `Phase` order; each row adds up to 1.
    ///
    /// Standalone: the shares of a start that copies the payload, the only one long enough to be watched.
    /// Measured on one Mac with the 0.3.0 payload (3,188 items, 100 MB): the copy takes about a second; the
    /// import check right after a fresh copy took 16 seconds the first time and 3.2 seconds after another fresh
    /// copy of the same files (so most of the 16 seconds is probably macOS meeting the libraries for the first
    /// time, the rest Python compiling its files); a later import check 0.2 seconds; the fingerprint check of an
    /// empty home 0.04 to 0.07 seconds; the server's first line on an empty home 0.06 to 0.09 seconds.
    /// Development (not measured, it needs the network): installing the packages is taken to be most of the
    /// first start.
    static func shares(_ kind: AppKind) -> [Double] {
        switch kind {
        case .standalone: return [0.08, 0, 0, 0, 0, 0.72, 0.03, 0.17]
        case .development: return [0, 0.03, 0.08, 0.57, 0.02, 0.15, 0.03, 0.12]
        }
    }

    /// The standalone app's import check right after its payload was copied: the 16 seconds measured, and a
    /// margin.
    static let firstCheckSeconds = 18.0
    /// An estimate reaches this part of its step's share at the expected duration,
    static let partAtExpected = 0.8
    /// and comes ever closer to this part, however long the step takes.
    static let partAtMost = 0.95

    /// The time constant of the estimate `partAtMost * (1 - exp(-elapsed / tau))` that is at `partAtExpected`
    /// when `elapsed` is the expected duration: the duration over ln(0.95 / 0.15), about 0.54 of it.
    static func tau(expected: Double) -> Double {
        expected / log(partAtMost / (partAtMost - partAtExpected))
    }

    public let kind: AppKind
    /// 0...1, or nil while nothing has been reported.
    public private(set) var fraction: Double?
    /// What is happening now; empty while nothing has been reported.
    public private(set) var label = ""

    /// The step that runs now, and for how long it has (by the ticks taken).
    private var phase: Phase?
    private var elapsed = 0.0
    /// This preparation copied the payload: its import check is a first one.
    private var copied = false

    public init(kind: AppKind) { self.kind = kind }

    /// How many seconds the running step is expected to take; nil when that is not known (installing packages
    /// needs the network) or is a fraction of a second (every other step as measured above). Only while this is
    /// not nil does a tick move the bar.
    public var expected: Double? {
        phase == .check && firstCheck ? PrepareProgress.firstCheckSeconds : nil
    }

    private var firstCheck: Bool { kind == .standalone && copied }

    private func begin(_ phase: Phase) -> Double {
        PrepareProgress.shares(kind).prefix(phase.rawValue).reduce(0, +)
    }

    private func share(_ phase: Phase) -> Double { PrepareProgress.shares(kind)[phase.rawValue] }

    private mutating func reach(_ value: Double) {
        fraction = min(1, max(fraction ?? 0, value))
    }

    /// The step runs now. A step that is reported again goes on: its time is not counted from the start again.
    private mutating func enter(_ next: Phase) {
        if phase != next {
            phase = next
            elapsed = 0
        }
        reach(begin(next))
    }

    private static func phase(_ step: EnvStep) -> Phase {
        switch step {
        case .payload: return .payload
        case .venv: return .venv
        case .packages: return .packages
        case .path: return .path
        case .check: return .check
        }
    }

    private var checkLabel: String { firstCheck ? Texts.firstCheck : Texts.step(.check) }

    public mutating func take(_ event: PrepareEvent) {
        switch event {
        case .checking:
            // the standalone app makes nothing: its first check is the check itself
            enter(kind == .standalone ? .check : .probe)
            label = checkLabel
        case .step(let step):
            if step == .payload { copied = true }
            enter(PrepareProgress.phase(step))
            label = step == .check ? checkLabel : Texts.step(step)
        case .copied(let done, let total):
            copied = true
            enter(.payload)
            guard total > 0 else {
                label = Texts.step(.payload)
                return
            }
            let done = min(max(done, 0), total)
            reach(begin(.payload) + share(.payload) * Double(done) / Double(total))
            label = Texts.payloadStep(copied: done, of: total)
        case .verifying:
            enter(.verify)
            label = Texts.verifying
        case .starting:
            enter(.start)
            label = Texts.starting
        case .ready:
            phase = nil
            reach(1)
        case .tick(let seconds):
            guard seconds > 0, seconds.isFinite, let phase = phase, let expected = expected else { return }
            elapsed += seconds
            let part = PrepareProgress.partAtMost * (1 - exp(-elapsed / PrepareProgress.tau(expected: expected)))
            reach(begin(phase) + share(phase) * part)
        }
    }
}
