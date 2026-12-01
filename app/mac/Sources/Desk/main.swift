import AppKit
@preconcurrency import DeskCore

let arguments = Array(CommandLine.arguments.dropFirst())
let environment = ProcessInfo.processInfo.environment
let dry = environment["TWSIG_DESK_DRY"] == "1"

func failUsage(_ line: String) -> Never {
    FileHandle.standardError.write(Data((line + "\n").utf8))
    exit(2)
}

/// nil when no root is known; a dry run of a standalone bundle without its temporary support and caches folders
/// ends here (exit 2), before anything is copied or started.
func resolveConfig() -> Config? {
    do {
        return try Config.resolve(env: environment, bundleResources: Bundle.main.resourceURL,
                                  userHome: FileManager.default.homeDirectoryForCurrentUser)
    } catch ConfigError.dryNeeds(let name) {
        failUsage("dry mode needs \(name)")
    } catch {
        return nil
    }
}

/// The bundle runs from a translocated copy (opened straight from the download folder).
let translocated = Translocation.applies(bundlePath: Bundle.main.bundlePath)

/// Dry mode never falls back to the real home, fingerprint file, preferences or LaunchAgents:
/// each of these must be set, or the process ends here before it starts or touches anything.
func requireDryPaths() {
    guard dry else { return }
    for name in ["TWSIG_DESK_HOME", "TWSIG_DESK_ANCHOR", "TWSIG_DESK_PREFS_FILE", "TWSIG_DESK_AGENTS_DIR"] {
        if (environment[name] ?? "").isEmpty { failUsage("dry mode needs \(name)") }
    }
}

/// FilePrefs when TWSIG_DESK_PREFS_FILE is set; UserDefaults only outside dry mode.
func makePrefs(_ config: Config) -> Prefs {
    if let file = config.prefsFile { return FilePrefs(file: file) }
    if dry { failUsage("dry mode needs TWSIG_DESK_PREFS_FILE") }
    return DefaultsPrefs()
}

/// The mode: an option word, or nil for the app. Finder and `open` may pass arguments of their own (such as
/// `-psn_…`): anything whose first argument does not start with `--` starts the app.
let mode = arguments.first.flatMap { $0.hasPrefix("--") ? $0 : nil }

switch mode {
case "--version":
    guard arguments.count == 1 else { failUsage("usage: Desk --version") }
    print("{\"version\":\"\(AppVersion.string)\"}")
    exit(0)

case "--run":
    let force: Bool
    switch Array(arguments.dropFirst()) {
    case []: force = false
    case ["--force"]: force = true
    default: failUsage("usage: Desk --run [--force]")
    }
    requireDryPaths()
    if translocated {
        print(RunReport(decision: "translocated", outcome: "skipped").jsonLine())
        exit(0)
    }
    guard let config = resolveConfig() else {
        print(RunReport(decision: "no project", outcome: "skipped").jsonLine())
        exit(0)
    }
    // The standalone app's engine tree is brought up to the bundle's first, under the same lock as the run.
    if let sync = PayloadSync(config: config) {
        let lines = sync.ensure(lockFile: config.runLock)
        if !lines.isEmpty {
            for line in lines { FileHandle.standardError.write(Data((line + "\n").utf8)) }
            print(RunReport(decision: "payload", outcome: "failed").jsonLine())
            exit(0)
        }
    }
    let engineRunner = SystemProcessRunner(environment: config.engineEnvironment(environment))
    let runner = Runner(engine: Engine(config: config, runner: engineRunner), prefs: makePrefs(config),
                        notifier: Notifiers.make(dry: dry),
                        signal: dry ? NoSignal() : DistributedSignal(), lockFile: config.runLock)
    let report = runner.run(now: Date(), force: force)
    print(report.jsonLine())
    if !dry {
        // A run stopped by a mismatch is announced to an open app too, which then checks the copy itself.
        if case .stop? = ShellFlow.afterRun(report) { DistributedSignal().ran() }
        UserDefaults.standard.synchronize()
    }
    exit(0)

case "--snapshot":
    // A development tool (ruling S20): never outside dry mode.
    guard dry else { failUsage("--snapshot needs TWSIG_DESK_DRY=1") }
    requireDryPaths()
    switch SnapshotOptions.parse(Array(arguments.dropFirst())) {
    case .failure(let failure):
        failUsage(failure.line)
    case .success(let options):
        MainActor.assumeIsolated {
            let app = NSApplication.shared
            app.setActivationPolicy(.accessory)
            let snapshot = Snapshot(options: options)
            snapshot.start()
            app.run()
        }
    }

case "--update-check":
    // A development tool like --snapshot: never outside dry mode, so it never replaces a real app. The feed is the
    // file TWSIG_DESK_UPDATE_FEED names; the real one only with TWSIG_DESK_UPDATE_REAL=1. --install replaces the
    // bundle TWSIG_DESK_UPDATE_BUNDLE names and never reopens anything.
    let install: Bool
    switch Array(arguments.dropFirst()) {
    case []: install = false
    case ["--install"]: install = true
    default: failUsage("usage: Desk --update-check [--install]")
    }
    guard dry else { failUsage("--update-check needs TWSIG_DESK_DRY=1") }
    requireDryPaths()
    guard let config = resolveConfig() else { failUsage("--update-check needs TWSIG_DESK_ROOT") }
    let updates = Bridge.updateService(config: config, prefs: makePrefs(config), dry: true, tool: true)
    guard updates.plan.feed != nil else {
        failUsage("--update-check needs TWSIG_DESK_UPDATE_FEED (or TWSIG_DESK_UPDATE_REAL=1)")
    }
    print(UpdateReply.jsonLine(install ? updates.install().object : updates.check().object))
    exit(0)

case nil:
    requireDryPaths()
    let config = translocated ? nil : resolveConfig()
    let hidden = dry && environment["TWSIG_DESK_HIDDEN"] == "1"
    let probeFile = dry ? environment["TWSIG_DESK_PROBE"].flatMap { $0.isEmpty ? nil : URL(fileURLWithPath: $0) } : nil
    let setup = Setup(config: config, prefs: config.map(makePrefs), dry: dry, hidden: hidden,
                      probe: Probe(file: probeFile), translocated: translocated)
    MainActor.assumeIsolated {
        let app = NSApplication.shared
        app.setActivationPolicy(hidden ? .accessory : .regular)
        let delegate = AppDelegate(setup: setup)
        app.delegate = delegate

        // SIGTERM, SIGINT and SIGHUP quit like the quit item: the server is stopped first.
        let sources = [SIGTERM, SIGINT, SIGHUP].map { number -> DispatchSourceSignal in
            signal(number, SIG_IGN)
            let source = DispatchSource.makeSignalSource(signal: number, queue: .main)
            source.setEventHandler { MainActor.assumeIsolated { NSApp.terminate(nil) } }
            source.resume()
            return source
        }
        app.run()
        withExtendedLifetime((delegate, sources)) {}
    }

default:
    failUsage("usage: Desk [--version | --run [--force] | --update-check [--install] | "
              + "--snapshot URL OUTDIR [--width N] [--height N] [--eval NAME=FILE]… ROUTE…]")
}
