import AppKit
@preconcurrency import DeskCore

let arguments = Array(CommandLine.arguments.dropFirst())
let environment = ProcessInfo.processInfo.environment
let dry = environment["TWSIG_DESK_DRY"] == "1"

func failUsage(_ line: String) -> Never {
    FileHandle.standardError.write(Data((line + "\n").utf8))
    exit(2)
}

func resolveConfig() -> Config? {
    try? Config.resolve(env: environment, bundleResources: Bundle.main.resourceURL,
                        userHome: FileManager.default.homeDirectoryForCurrentUser)
}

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
    print("{\"version\":\"0.1.0\"}")
    exit(0)

case "--run":
    let force: Bool
    switch Array(arguments.dropFirst()) {
    case []: force = false
    case ["--force"]: force = true
    default: failUsage("usage: Desk --run [--force]")
    }
    requireDryPaths()
    guard let config = resolveConfig() else {
        print(RunReport(decision: "no project", outcome: "skipped").jsonLine())
        exit(0)
    }
    let runner = Runner(engine: Engine(config: config, runner: SystemProcessRunner()), prefs: makePrefs(config),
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

case nil:
    requireDryPaths()
    let config = resolveConfig()
    let hidden = dry && environment["TWSIG_DESK_HIDDEN"] == "1"
    let probeFile = dry ? environment["TWSIG_DESK_PROBE"].flatMap { $0.isEmpty ? nil : URL(fileURLWithPath: $0) } : nil
    let setup = Setup(config: config, prefs: config.map(makePrefs), dry: dry, hidden: hidden,
                      probe: Probe(file: probeFile))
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
    failUsage("usage: Desk [--version | --run [--force] | --snapshot URL OUTDIR [--width N] [--height N] "
              + "[--eval NAME=FILE]… ROUTE…]")
}
