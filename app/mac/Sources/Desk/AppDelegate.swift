import AppKit
@preconcurrency import DeskCore

/// One line per state the app enters, appended to a file (dry mode only; TWSIG_DESK_PROBE).
struct Probe {
    let file: URL?

    func note(_ line: String) {
        guard let file = file else { return }
        let data = Data((line.replacingOccurrences(of: "\n", with: " ") + "\n").utf8)
        if let handle = try? FileHandle(forWritingTo: file) {
            handle.seekToEndOfFile()
            handle.write(data)
            try? handle.close()
        } else {
            try? data.write(to: file)
        }
    }
}

/// What `main.swift` resolved before the app starts.
struct Setup {
    var config: Config?
    var prefs: Prefs?
    var dry: Bool
    var hidden: Bool
    var probe: Probe
}

enum TaipeiClock {
    static func minute(_ date: Date) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = Taipei.zone
        formatter.dateFormat = "yyyy-MM-dd'T'HH:mm"
        return formatter.string(from: date) + "+08:00"
    }
}

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate {
    nonisolated static let askedKey = "notifications.asked"

    private let setup: Setup
    private var window: NSWindow?
    private let stateView = StateView(frame: NSRect(x: 0, y: 0, width: 1200, height: 800))
    private let web = WebController()
    private var server: Server?
    private var started = false
    private var restartedAt: Date?
    private var running = false
    private var pageSeen = false
    private var synced = false
    private var observers: [NSObjectProtocol] = []
    private let work = DispatchQueue(label: "local.twsig.desk.work")
    private let serverQueue = DispatchQueue(label: "local.twsig.desk.server")

    init(setup: Setup) {
        self.setup = setup
        super.init()
    }

    private var processRunner: ProcessRunner { SystemProcessRunner() }

    // MARK: - Launch

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.mainMenu = Menus.make(reloadTarget: self)
        makeWindow()
        web.onFinish = { [weak self] in self?.pageFinished() }
        web.onFail = { [weak self] line in self?.pageFailed(line) }

        let workspace = NSWorkspace.shared.notificationCenter
        observers.append(workspace.addObserver(forName: NSWorkspace.didWakeNotification, object: nil,
                                               queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.runNow() }
        })
        observers.append(DistributedNotificationCenter.default().addObserver(
            forName: DistributedSignal.name, object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.ranElsewhere() }
        })

        guard let config = setup.config, let prefs = setup.prefs else {
            setup.probe.note("config-failed")
            showState(Texts.noProject)
            return
        }
        beginEnvironment(config, prefs)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) {
        server?.stop()
    }

    private func makeWindow() {
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1200, height: 800),
                              styleMask: [.titled, .closable, .miniaturizable, .resizable],
                              backing: .buffered, defer: false)
        window.title = Texts.appName
        window.contentMinSize = NSSize(width: 800, height: 600)
        window.backgroundColor = .black
        window.appearance = NSAppearance(named: .darkAqua)
        window.isRestorable = false
        window.isReleasedWhenClosed = false
        stateView.show(title: Texts.preparing)
        window.contentView = stateView
        window.center()
        if !setup.dry {                     // the autosaved frame lives in UserDefaults
            _ = window.setFrameUsingName("main")
            window.setFrameAutosaveName("main")
        }
        self.window = window
        if !setup.hidden {
            window.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps: true)
        }
    }

    // MARK: - States

    private func showState(_ title: String, lines: [String] = [], actions: [StateView.Action] = []) {
        stateView.show(title: title, lines: lines, actions: actions)
        if window?.contentView !== stateView { window?.contentView = stateView }
    }

    private func showPage() {
        if window?.contentView !== web.webView { window?.contentView = web.webView }
        window?.makeFirstResponder(web.webView)
    }

    /// The server runs and its page is on screen.
    private var pageShown: Bool { window?.contentView === web.webView }

    // 2. The Python environment.
    private func beginEnvironment(_ config: Config, _ prefs: Prefs) {
        showState(Texts.preparing)
        let environment = Environment(config: config, runner: processRunner)
        work.async {
            let ready = environment.ready()
            DispatchQueue.main.async {
                if ready { self.beginGuard(config, prefs) } else { self.prepare(environment, config, prefs) }
            }
        }
    }

    private func prepare(_ environment: Environment, _ config: Config, _ prefs: Prefs) {
        showState(Texts.preparing)
        work.async {
            let lines = environment.prepare { step in
                DispatchQueue.main.async {
                    self.setup.probe.note("preparing \(step.rawValue)")
                    self.showState(Texts.preparing, lines: [Texts.step(step)])
                }
            }
            DispatchQueue.main.async {
                if lines.isEmpty {
                    self.beginGuard(config, prefs)
                    return
                }
                self.setup.probe.note("prepare-failed")
                self.showState(Texts.prepareFailed, lines: lines, actions: [
                    StateView.Action(title: Texts.retry) { self.beginEnvironment(config, prefs) },
                ])
            }
        }
    }

    // 3. The fingerprint copy.
    private func beginGuard(_ config: Config, _ prefs: Prefs) {
        let guardian = Guard(engine: Engine(config: config, runner: processRunner), prefs: prefs)
        work.async {
            let result = guardian.check()
            DispatchQueue.main.async { self.afterGuard(result, guardian, config, prefs) }
        }
    }

    private func afterGuard(_ result: GuardResult, _ guardian: Guard, _ config: Config, _ prefs: Prefs) {
        switch ShellFlow.afterGuard(result, pageShown: false) {
        case .proceed:
            beginServer(config, prefs)
        case .stop(let lines):
            showMismatch(lines, guardian, config, prefs)
        case .fail(let lines):
            setup.probe.note("guard-failed")
            showState(Texts.serverFailed, lines: lines, actions: [
                StateView.Action(title: Texts.retry) { [weak self] in self?.beginGuard(config, prefs) },
            ])
        }
    }

    /// The mismatch state (ruling S6), at start-up or after a run stopped the shown page.
    private func showMismatch(_ lines: [String], _ guardian: Guard, _ config: Config, _ prefs: Prefs) {
        setup.probe.note("mismatch")
        showState(Texts.mismatch, lines: lines, actions: [
            StateView.Action(title: Texts.recheck) { [weak self] in self?.beginGuard(config, prefs) },
            StateView.Action(title: Texts.acceptCurrent) { [weak self] in
                guard let self = self else { return }
                let at = TaipeiClock.minute(Date())
                self.work.async {
                    let accepted = guardian.accept(at: at)
                    DispatchQueue.main.async { self.afterGuard(accepted, guardian, config, prefs) }
                }
            },
        ])
    }

    // 4. and 5. The schedule, then the server.
    private func beginServer(_ config: Config, _ prefs: Prefs) {
        if web.bridge.service == nil {
            web.bridge.service = Bridge.service(config: config, prefs: prefs, runner: setup.dry ? nil : processRunner)
        }
        if web.bridge.guardian == nil {
            web.bridge.guardian = Guard(engine: Engine(config: config, runner: processRunner), prefs: prefs)
        }
        // once per app start, also when a mismatch accepted later starts the server again
        if !setup.dry && !synced {
            synced = true
            web.bridge.sync()
        }
        startServer(config, prefs)
    }

    /// A run stopped by a mismatch while the page is shown: the server stops, the mismatch state is shown;
    /// accepting continues as at start-up (the server starts again).
    private func stopPage(_ lines: [String], _ config: Config, _ prefs: Prefs) {
        guard pageShown else { return }
        setup.probe.note("stopped")
        if let server = server { serverQueue.async { server.stop() } }
        let guardian = Guard(engine: Engine(config: config, runner: processRunner), prefs: prefs)
        showMismatch(lines, guardian, config, prefs)
    }

    /// `Desk --run` (launchd) announced a run: the copy is checked again before the page is told.
    private func ranElsewhere() {
        guard started, pageShown, let config = setup.config, let prefs = setup.prefs else { return }
        let guardian = Guard(engine: Engine(config: config, runner: processRunner), prefs: prefs)
        work.async {
            let result = guardian.check()
            DispatchQueue.main.async {
                guard self.pageShown else { return }
                switch ShellFlow.afterGuard(result, pageShown: true) {
                case .stop(let lines): self.stopPage(lines, config, prefs)
                case .proceed, .fail: self.web.signalRan()
                }
            }
        }
    }

    private func startServer(_ config: Config, _ prefs: Prefs) {
        if !pageShown { showState(Texts.preparing) }
        let server: Server
        if let existing = self.server {
            server = existing
        } else {
            server = Server(config: config)
            server.onExit = { [weak self] code in
                DispatchQueue.main.async { self?.serverExited(code, config, prefs) }
            }
            self.server = server
        }
        serverQueue.async {
            let result = Result { try server.start() }
            DispatchQueue.main.async {
                switch result {
                case .success(let url):
                    self.web.load(url)
                    self.showPage()
                    if !self.started {
                        self.started = true
                        self.firstStart(prefs)
                        self.runNow()
                    }
                case .failure(let error):
                    self.serverFailed(Self.lines(error), config, prefs)
                }
            }
        }
    }

    private static func lines(_ error: Error) -> [String] {
        switch error as? ServerError {
        case .notStarted(let lines)?: return lines
        case .noAddress?: return ["serve: no address"]
        case nil: return ["\(error)"]
        }
    }

    private func serverExited(_ code: Int32, _ config: Config, _ prefs: Prefs) {
        if let at = restartedAt, Date().timeIntervalSince(at) < 10 {
            serverFailed(["serve: exit \(code)"], config, prefs)
            return
        }
        restartedAt = Date()
        startServer(config, prefs)
    }

    private func serverFailed(_ lines: [String], _ config: Config, _ prefs: Prefs) {
        setup.probe.note("server-failed")
        showState(Texts.serverFailed, lines: lines, actions: [
            StateView.Action(title: Texts.retry) { [weak self] in
                self?.restartedAt = nil
                self?.startServer(config, prefs)
            },
        ])
    }

    /// A main-frame load that failed (WebController drops cancelled and refused loads).
    private func pageFailed(_ line: String) {
        guard pageShown, let config = setup.config, let prefs = setup.prefs else { return }
        setup.probe.note("page-failed")
        showState(Texts.serverFailed, lines: [line], actions: [
            StateView.Action(title: Texts.retry) { [weak self] in
                self?.restartedAt = nil
                self?.startServer(config, prefs)
            },
        ])
    }

    private func pageFinished() {
        guard !pageSeen else { return }
        pageSeen = true
        web.webView.evaluateJavaScript("document.title") { [weak self] value, _ in
            MainActor.assumeIsolated { self?.setup.probe.note("page \(value as? String ?? "")") }
        }
    }

    // 6. Notification permission, first time only.
    private func firstStart(_ prefs: Prefs) {
        guard Notifiers.canUseCentre(dry: setup.dry), prefs.get(AppDelegate.askedKey, Bool.self) != true else { return }
        prefs.put(true, AppDelegate.askedKey)
        SystemNotifier.requestPermission()
    }

    // 7. A run, unless TWSIG_DESK_NO_RUN.
    private func runNow() {
        guard started, !running, let config = setup.config, let prefs = setup.prefs, !config.noRun else { return }
        running = true
        let runner = Runner(engine: Engine(config: config, runner: processRunner), prefs: prefs,
                            notifier: Notifiers.make(dry: setup.dry),
                            signal: MainQueueSignal { [weak self] in self?.web.signalRan() },
                            lockFile: config.runLock)
        work.async {
            let report = runner.run(now: Date())
            DispatchQueue.main.async {
                self.running = false
                self.setup.probe.note("ran \(report.outcome)")
                if case .stop(let lines)? = ShellFlow.afterRun(report) { self.stopPage(lines, config, prefs) }
            }
        }
    }

    @objc func reloadPage(_ sender: Any?) {
        web.reload()
    }
}

@MainActor
enum Menus {
    static func make(reloadTarget: AnyObject) -> NSMenu {
        let main = NSMenu()

        let app = NSMenu(title: Texts.appName)
        app.addItem(withTitle: Texts.about,
                    action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        app.addItem(.separator())
        app.addItem(withTitle: Texts.hide, action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        app.addItem(.separator())
        app.addItem(withTitle: Texts.quit, action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        add(app, to: main)

        let edit = NSMenu(title: Texts.editMenu)
        edit.addItem(withTitle: Texts.undo, action: Selector(("undo:")), keyEquivalent: "z")
        let redo = edit.addItem(withTitle: Texts.redo, action: Selector(("redo:")), keyEquivalent: "z")
        redo.keyEquivalentModifierMask = [.command, .shift]
        edit.addItem(.separator())
        edit.addItem(withTitle: Texts.cut, action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: Texts.copy, action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: Texts.paste, action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: Texts.selectAll, action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        add(edit, to: main)

        let view = NSMenu(title: Texts.viewMenu)
        let reload = view.addItem(withTitle: Texts.reload, action: #selector(AppDelegate.reloadPage(_:)),
                                  keyEquivalent: "r")
        reload.target = reloadTarget
        add(view, to: main)

        let window = NSMenu(title: Texts.windowMenu)
        window.addItem(withTitle: Texts.closeWindow, action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        window.addItem(withTitle: Texts.minimize, action: #selector(NSWindow.performMiniaturize(_:)),
                       keyEquivalent: "m")
        window.addItem(withTitle: Texts.zoom, action: #selector(NSWindow.performZoom(_:)), keyEquivalent: "")
        add(window, to: main)
        NSApp.windowsMenu = window
        return main
    }

    private static func add(_ menu: NSMenu, to main: NSMenu) {
        let item = NSMenuItem(title: menu.title, action: nil, keyEquivalent: "")
        item.submenu = menu
        main.addItem(item)
    }
}
