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
    /// Opened from a translocated copy: only the move-it-first state, nothing installed or started.
    var translocated = false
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
final class AppDelegate: NSObject, NSApplicationDelegate, NSMenuItemValidation {
    nonisolated static let askedKey = "notifications.asked"

    private let setup: Setup
    private var window: NSWindow?
    private let stateView = StateView(frame: NSRect(x: 0, y: 0, width: 1200, height: 800))
    /// The window's content: the sidebar material at the left edge, the web view over it, the state view over both.
    private let root = NSView(frame: NSRect(x: 0, y: 0, width: 1200, height: 800))
    private let sidebar = NSVisualEffectView()
    private let web = WebController()
    private var server: Server?
    /// What the preparing state shows; nil while another state or the page is on screen.
    private var preparation: PrepareProgress?
    /// Runs only while the preparing state shows a step with an expected duration: it tells the preparation how
    /// much time went by, ten times a second.
    private var ticker: Timer?
    /// While the app is open: every `Schedule.openCheck` a run, which `RunRule` lets through only when one is due
    /// (the evening run for the newest prices is made only this way).
    private var openTimer: Timer?
    /// When the preparation last took an event or a tick (the system's uptime).
    private var tickedAt: TimeInterval = 0
    private var started = false
    private var restartedAt: Date?
    private var running = false
    private var pageSeen = false
    private var synced = false
    private var updateChecked = false
    private var observers: [NSObjectProtocol] = []
    private let work = DispatchQueue(label: "local.twsig.desk.work")
    private let serverQueue = DispatchQueue(label: "local.twsig.desk.server")

    init(setup: Setup) {
        self.setup = setup
        super.init()
    }

    /// Runs the engine: in the standalone app with the bundled Python's environment (Config.engineEnvironment).
    private var processRunner: ProcessRunner {
        SystemProcessRunner(environment: setup.config?.engineEnvironment(ProcessInfo.processInfo.environment))
    }

    // MARK: - Launch

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.mainMenu = Menus.make(target: self)
        web.bridge.movesWindow = true
        makeWindow()
        web.onFinish = { [weak self] in self?.pageFinished() }
        web.onFail = { [weak self] line in self?.pageFailed(line) }

        let workspace = NSWorkspace.shared.notificationCenter
        observers.append(workspace.addObserver(forName: NSWorkspace.didWakeNotification, object: nil,
                                               queue: .main) { [weak self] _ in
            MainActor.assumeIsolated {
                self?.runNow()
                // an app left open for days still learns of a newer version (at most one check a day)
                self?.web.bridge.checkUpdateIfDue()
            }
        })
        observers.append(DistributedNotificationCenter.default().addObserver(
            forName: DistributedSignal.name, object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.ranElsewhere() }
        })

        if setup.translocated {
            setup.probe.note("translocated")
            showState(Texts.translocated, actions: [
                StateView.Action(title: Texts.quit) { NSApp.terminate(nil) },
            ])
            return
        }
        guard let config = setup.config, let prefs = setup.prefs else {
            setup.probe.note("config-failed")
            showState(Texts.noProject)
            return
        }
        beginPayload(config, prefs)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) {
        openTimer?.invalidate()
        server?.stop()
    }

    /// A desktop window: the content reaches under the transparent title bar (the page's 52px toolbar band), the title
    /// is not drawn, and the navigation sits on the system's sidebar material.
    private func makeWindow() {
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1200, height: 800),
                              styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
                              backing: .buffered, defer: false)
        window.title = Texts.appName
        window.titlebarAppearsTransparent = true
        window.titleVisibility = .hidden
        window.contentMinSize = NSSize(width: Layout.minWidth, height: Layout.minHeight)
        window.backgroundColor = .black
        window.appearance = NSAppearance(named: .darkAqua)
        window.isRestorable = false
        window.isReleasedWhenClosed = false

        sidebar.material = .sidebar
        sidebar.blendingMode = .behindWindow
        sidebar.state = .followsWindowActiveState
        sidebar.frame = NSRect(x: 0, y: 0, width: Layout.sidebarWidth, height: root.bounds.height)
        sidebar.autoresizingMask = [.height, .maxXMargin]
        web.webView.frame = root.bounds
        web.webView.autoresizingMask = [.width, .height]
        stateView.frame = root.bounds
        stateView.autoresizingMask = [.width, .height]
        for view in [sidebar, web.webView, stateView] { root.addSubview(view) }
        showPreparing()
        window.contentView = root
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
        endPreparation()
        stateView.show(title: title, lines: lines, actions: actions)
        stateView.isHidden = false
    }

    /// The preparing state: its bar and its line follow what the steps report. One preparation lasts until
    /// another state or the page takes the screen, so a retry starts the bar again.
    private func showPreparing(_ event: PrepareEvent? = nil) {
        var progress = preparation ?? PrepareProgress(kind: AppKind(standalone: setup.config?.standalone ?? false))
        if let event = event {
            progress.take(event)
            // every report but the items of the copy in between (thousands of them)
            if case .copied(let copied, let total) = event, copied != total {} else {
                setup.probe.note(String(format: "progress %.2f ", progress.fraction ?? 0) + progress.label)
            }
        }
        preparation = progress
        stateView.showProgress(title: Texts.preparing, fraction: progress.fraction, label: progress.label)
        stateView.isHidden = false
        pace()
    }

    /// Starts or stops the timer for what the preparation shows now.
    private func pace() {
        guard preparation?.expected != nil else {
            ticker?.invalidate()
            ticker = nil
            return
        }
        tickedAt = ProcessInfo.processInfo.systemUptime
        guard ticker == nil else { return }
        let timer = Timer(timeInterval: 0.1, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated { self?.tick() }
        }
        RunLoop.main.add(timer, forMode: .common)
        ticker = timer
    }

    /// The bar's estimate inside a step with an expected duration: only the bar moves, nothing is noted.
    private func tick() {
        guard var progress = preparation, progress.expected != nil else { return pace() }
        let now = ProcessInfo.processInfo.systemUptime
        progress.take(.tick(now - tickedAt))
        tickedAt = now
        preparation = progress
        stateView.showProgress(title: Texts.preparing, fraction: progress.fraction, label: progress.label)
    }

    /// Another state or the page takes the screen: the preparation is over, and its timer with it.
    private func endPreparation() {
        preparation = nil
        pace()
    }

    /// A step's report: taken only while the preparing state is on screen (a check started from the button of
    /// another state leaves that state as it is).
    private func prepared(_ event: PrepareEvent) {
        guard preparation != nil else { return }
        showPreparing(event)
    }

    private func showPage() {
        prepared(.ready)
        endPreparation()
        stateView.isHidden = true
        window?.makeFirstResponder(web.webView)
    }

    /// The server runs and its page is on screen.
    private var pageShown: Bool { window != nil && stateView.isHidden }

    // 2a. The standalone app's engine tree, copied from the bundle when the root does not hold this version.
    private func beginPayload(_ config: Config, _ prefs: Prefs) {
        guard let sync = PayloadSync(config: config) else {
            beginEnvironment(config, prefs)
            return
        }
        showPreparing()
        work.async {
            var lines: [String] = []
            if sync.needed {
                DispatchQueue.main.async {
                    self.setup.probe.note("preparing \(EnvStep.payload.rawValue)")
                    self.prepared(.step(.payload))
                }
                // called on the work queue, once for each item copied
                lines = sync.ensure(lockFile: config.runLock) { copied, total in
                    DispatchQueue.main.async { self.prepared(.copied(copied, of: total)) }
                }
            }
            DispatchQueue.main.async {
                if lines.isEmpty {
                    self.beginEnvironment(config, prefs)
                    return
                }
                self.setup.probe.note("prepare-failed")
                self.showState(Texts.prepareFailed, lines: lines, actions: [
                    StateView.Action(title: Texts.retry) { self.beginPayload(config, prefs) },
                ])
            }
        }
    }

    // 2b. The Python environment.
    private func beginEnvironment(_ config: Config, _ prefs: Prefs) {
        showPreparing(.checking)
        let environment = Environment(config: config, runner: processRunner)
        work.async {
            let ready = environment.ready()
            DispatchQueue.main.async {
                if ready { self.beginGuard(config, prefs) } else { self.prepare(environment, config, prefs) }
            }
        }
    }

    private func prepare(_ environment: Environment, _ config: Config, _ prefs: Prefs) {
        showPreparing()
        work.async {
            let lines = environment.prepare { step in
                DispatchQueue.main.async {
                    self.setup.probe.note("preparing \(step.rawValue)")
                    self.prepared(.step(step))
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
        prepared(.verifying)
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
            web.bridge.service = Bridge.service(config: config, prefs: prefs,
                                                runner: setup.dry ? nil : SystemProcessRunner())
        }
        if web.bridge.guardian == nil {
            web.bridge.guardian = Guard(engine: Engine(config: config, runner: processRunner), prefs: prefs)
        }
        // once per app start, also when a mismatch accepted later starts the server again
        if !setup.dry && !synced {
            synced = true
            web.bridge.sync()
        }
        if web.bridge.updates == nil {
            let updates = Bridge.updateService(config: config, prefs: prefs, dry: setup.dry)
            updates.onChange = { [weak self] in
                DispatchQueue.main.async { MainActor.assumeIsolated { self?.web.signalUpdate() } }
            }
            web.bridge.updates = updates
            web.bridge.autoChecks = true
            web.bridge.onInstalled = { [weak self] in MainActor.assumeIsolated { self?.reopen() } }
        }
        // the app's own update: one check per app start, unless the last one is less than a day old (in dry mode
        // only with a feed file)
        if !updateChecked {
            updateChecked = true
            web.bridge.checkUpdateIfDue()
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
        if !pageShown { showPreparing(.starting) }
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
                        self.startOpenTimer()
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

    private func startOpenTimer() {
        guard openTimer == nil else { return }
        let timer = Timer(timeInterval: Schedule.openCheck, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated { self?.runNow() }
        }
        timer.tolerance = 30
        RunLoop.main.add(timer, forMode: .common)
        openTimer = timer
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

    /// After an update put the new bundle where this one was: the new one is opened, then this one quits. Never in
    /// dry mode.
    private func reopen() {
        guard !setup.dry else { return }
        setup.probe.note("updated")
        _ = try? SystemProcessRunner().run(URL(fileURLWithPath: "/usr/bin/open"), ["-n", Bundle.main.bundlePath],
                                           cwd: nil, timeout: 30)
        NSApp.terminate(nil)
    }

    @objc func reloadPage(_ sender: Any?) {
        web.reload()
    }

    /// A menu item that acts in the page (前往, 設定…, 更新資料): its detail, as one `twsig:menu` event.
    @objc func menuCommand(_ sender: NSMenuItem) {
        guard pageShown, let detail = sender.representedObject as? String else { return }
        web.menu(detail)
    }

    /// The page's menu items are off while a native state screen is showing.
    func validateMenuItem(_ menuItem: NSMenuItem) -> Bool {
        menuItem.action == #selector(menuCommand(_:)) ? pageShown : true
    }
}

@MainActor
enum Menus {
    static func make(target: AnyObject) -> NSMenu {
        let main = NSMenu()

        let app = NSMenu(title: Texts.appName)
        app.addItem(withTitle: Texts.about,
                    action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        app.addItem(.separator())
        app.addItem(command(MenuCommand.settings, target: target))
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
        view.addItem(command(MenuCommand.update, target: target))
        let reload = view.addItem(withTitle: Texts.reload, action: #selector(AppDelegate.reloadPage(_:)),
                                  keyEquivalent: "r")
        reload.keyEquivalentModifierMask = [.command, .option]
        reload.target = target
        add(view, to: main)

        let go = NSMenu(title: Texts.goMenu)
        for page in MenuCommand.pages { go.addItem(command(page, target: target)) }
        add(go, to: main)

        let window = NSMenu(title: Texts.windowMenu)
        window.addItem(withTitle: Texts.closeWindow, action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        window.addItem(withTitle: Texts.minimize, action: #selector(NSWindow.performMiniaturize(_:)),
                       keyEquivalent: "m")
        window.addItem(withTitle: Texts.zoom, action: #selector(NSWindow.performZoom(_:)), keyEquivalent: "")
        add(window, to: main)
        NSApp.windowsMenu = window
        return main
    }

    private static func command(_ command: MenuCommand, target: AnyObject) -> NSMenuItem {
        let item = NSMenuItem(title: command.title, action: #selector(AppDelegate.menuCommand(_:)),
                              keyEquivalent: command.key)
        item.target = target
        item.representedObject = command.detail
        return item
    }

    private static func add(_ menu: NSMenu, to main: NSMenu) {
        let item = NSMenuItem(title: menu.title, action: nil, keyEquivalent: "")
        item.submenu = menu
        main.addItem(item)
    }
}
