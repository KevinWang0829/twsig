import AppKit
import WebKit
@preconcurrency import DeskCore

/// The page's `window.webkit.messageHandlers.shell`: only the main frame of the server's own origin is answered.
///   {op: "schedule.get"} -> ScheduleReply
///   {op: "schedule.set", evening, morning, enabled} -> ScheduleReply
///   {op: "copy.accept"} -> {ok: true} or {problems: [lines]} (the page's log restart succeeded; ruling S25)
///   {op: "window.drag"} -> {ok: true}: the window follows the pointer of the current left-mouse-down (nothing when
///     the current event is not one); {op: "window.zoom"} -> {ok: true}: the window zooms. Only when `movesWindow`
///     (the app, never the snapshot tool); else unknown.
///   {op: "update.get"} -> UpdateReply at once ({version, standalone, canUpdate, latest, state, problems});
///   {op: "update.check"} -> the same after the feed was read; {op: "update.install"} -> {installed: "x.y.z"} once
///     the new bundle is in place (the app then reopens itself; never in dry mode), else UpdateReply. No `updates`
///     -> unknown.
///   anything else, another origin or no service -> {problems: ["unknown"]} (BridgeRequest decides)
final class Bridge: NSObject, WKScriptMessageHandlerWithReply {
    /// The server's address (WebController.load); messages from any other origin are refused.
    var base: URL?
    var service: ScheduleService?
    /// The fingerprint copy the page's `copy.accept` moves; nil (snapshot mode) answers it as unknown.
    var guardian: Guard?
    /// The page may move and zoom its window (the app sets it; the snapshot tool never does).
    var movesWindow = false
    /// The app's own update; nil answers its three ops as unknown.
    var updates: UpdateService?
    /// The app (never the snapshot tool): reading the rows also starts a check when the last one is a day old.
    var autoChecks = false
    /// The new bundle is in place (main thread): the app reopens itself.
    var onInstalled: (() -> Void)?
    private let work = DispatchQueue(label: "local.twsig.desk.bridge")
    /// A check or an install may take minutes: never on the queue of the schedule's and the copy's answers.
    private let updateWork = DispatchQueue(label: "local.twsig.desk.update", attributes: .concurrent)

    static let unknown: [String: Any] = ["problems": ["unknown"]]

    /// The running executable: what the launchd agent starts.
    static var program: String {
        if let path = Bundle.main.executablePath { return path }
        let first = CommandLine.arguments.first ?? "Desk"
        return URL(fileURLWithPath: first).standardizedFileURL.resolvingSymlinksInPath().path
    }

    static func service(config: Config, prefs: Prefs, runner: ProcessRunner?) -> ScheduleService {
        ScheduleService(prefs: prefs,
                        installer: ScheduleInstaller(agentsDir: config.agentsDir, uid: getuid(), runner: runner),
                        program: program, logFile: config.logFile.path)
    }

    /// The snapshot mode's service: only in dry mode with a preferences file (never launchctl, never UserDefaults).
    static func dryService() -> ScheduleService? {
        let env = ProcessInfo.processInfo.environment
        guard env["TWSIG_DESK_DRY"] == "1",
              let config = try? Config.resolve(env: env, bundleResources: Bundle.main.resourceURL,
                                               userHome: FileManager.default.homeDirectoryForCurrentUser),
              let file = config.prefsFile else { return nil }
        return service(config: config, prefs: FilePrefs(file: file), runner: nil)
    }

    /// The update service of this process: the network only for the real feed, files for a dry mode's feed file.
    static func updateService(config: Config, prefs: Prefs, dry: Bool, translocated: Bool = false,
                              tool: Bool = false) -> UpdateService {
        let plan = UpdatePlan.resolve(env: ProcessInfo.processInfo.environment, dry: dry,
                                      standalone: config.standalone, translocated: translocated,
                                      bundle: Bundle.main.bundleURL, version: AppVersion.string, tool: tool)
        let fetcher: UpdateFetcher = plan.local ? FileFetcher() : NetFetcher(version: AppVersion.string)
        let identity = AppIdentity(bundleID: Bundle.main.bundleIdentifier ?? AppVersion.identifier,
                                   version: plan.version)
        return UpdateService(plan: plan, prefs: prefs,
                             updater: Updater(identity: identity, fetcher: fetcher, runner: SystemProcessRunner(),
                                              lockFile: config.runLock))
    }

    /// The snapshot mode's update service: only in dry mode with a preferences file.
    static func dryUpdates() -> UpdateService? {
        let env = ProcessInfo.processInfo.environment
        guard env["TWSIG_DESK_DRY"] == "1",
              let config = try? Config.resolve(env: env, bundleResources: Bundle.main.resourceURL,
                                               userHome: FileManager.default.homeDirectoryForCurrentUser),
              let file = config.prefsFile else { return nil }
        return updateService(config: config, prefs: FilePrefs(file: file), dry: true)
    }

    /// The app's start and each wake: a check when the last one is a day old (the window never waits).
    func checkUpdateIfDue() {
        guard autoChecks, let updates = updates else { return }
        updateWork.async { updates.checkIfDue() }
    }

    private func update(_ request: BridgeRequest, replyHandler: @escaping (Any?, String?) -> Void) {
        guard let updates = updates else {
            replyHandler(Bridge.unknown, nil)
            return
        }
        switch request {
        case .updateCheck:
            updateWork.async {
                let object = updates.check().object
                DispatchQueue.main.async { replyHandler(object, nil) }
            }
        case .updateInstall:
            updateWork.async {
                let outcome = updates.install()
                DispatchQueue.main.async {
                    replyHandler(outcome.object, nil)
                    if case .installed = outcome { self.onInstalled?() }
                }
            }
        default:
            replyHandler(updates.get().object, nil)
            checkUpdateIfDue()
        }
    }

    /// The app's start: the agent brought in step on the same queue as the page's changes (the window never waits).
    func sync() {
        guard let service = service else { return }
        work.async { _ = service.sync() }
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?, String?) -> Void) {
        let origin = message.frameInfo.securityOrigin
        guard BridgeRequest.fromServer(mainFrame: message.frameInfo.isMainFrame, scheme: origin.protocol,
                                       host: origin.host, port: origin.port, base: base),
              let request = BridgeRequest.parse(message.body) else {
            replyHandler(Bridge.unknown, nil)
            return
        }
        if request == .drag || request == .zoom {
            guard movesWindow else {
                replyHandler(Bridge.unknown, nil)
                return
            }
            // on the main thread, while the press that sent it is still the current event
            MainActor.assumeIsolated {
                guard let window = message.webView?.window else { return }
                if request == .zoom {
                    window.performZoom(nil)
                } else if let event = NSApp.currentEvent, event.type == .leftMouseDown {
                    window.performDrag(with: event)
                }
            }
            replyHandler(["ok": true], nil)
            return
        }
        if request == .updateGet || request == .updateCheck || request == .updateInstall {
            update(request, replyHandler: replyHandler)
            return
        }
        let service = self.service
        let guardian = self.guardian
        let at = TaipeiClock.minute(Date())
        // the installer may wait on launchctl and the check on the engine: off the main thread, on the one queue of
        // the bridge, answered on main
        work.async {
            let object: [String: Any]
            switch request {
            case .get:
                object = service?.get().object ?? Bridge.unknown
            case .set(let evening, let morning, let enabled):
                object = service?.set(evening: evening, morning: morning, enabled: enabled).object ?? Bridge.unknown
            case .accept:
                object = guardian.map { BridgeRequest.acceptReply($0.accept(at: at)) } ?? Bridge.unknown
            case .drag, .zoom, .updateGet, .updateCheck, .updateInstall:
                object = Bridge.unknown
            }
            DispatchQueue.main.async { replyHandler(object, nil) }
        }
    }
}
