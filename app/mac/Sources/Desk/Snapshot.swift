import AppKit
import WebKit
@preconcurrency import DeskCore

/// `--snapshot URL OUTDIR [--width N] [--height N] [--eval NAME=FILE]… ROUTE…`
struct SnapshotOptions {
    struct Route {
        var name: String
        var width: Int
    }

    var url: URL
    var outDir: URL
    var width = 1200
    var height = 800
    var evals: [(name: String, source: String)] = []
    var routes: [Route] = []

    /// Parses the arguments after `--snapshot`; nil with one line on a mistake.
    static func parse(_ arguments: [String]) -> Result<SnapshotOptions, SnapshotFailure> {
        guard arguments.count >= 2, let url = URL(string: arguments[0]), url.scheme != nil else {
            return .failure(SnapshotFailure("snapshot: give URL OUTDIR ROUTE…"))
        }
        var options = SnapshotOptions(url: url, outDir: URL(fileURLWithPath: arguments[1], isDirectory: true))
        var names: [String] = []
        var index = 2
        func value() -> String? {
            index += 1
            return index < arguments.count ? arguments[index] : nil
        }
        while index < arguments.count {
            let argument = arguments[index]
            switch argument {
            case "--width", "--height":
                guard let text = value(), let number = Int(text), number >= 200, number <= 6000 else {
                    return .failure(SnapshotFailure("snapshot: \(argument) needs a number"))
                }
                if argument == "--width" { options.width = number } else { options.height = number }
            case "--eval":
                guard let text = value(), let equals = text.firstIndex(of: "="), equals != text.startIndex else {
                    return .failure(SnapshotFailure("snapshot: --eval NAME=FILE"))
                }
                let name = String(text[text.startIndex..<equals])
                let path = String(text[text.index(after: equals)...])
                guard let source = try? String(contentsOfFile: path, encoding: .utf8) else {
                    return .failure(SnapshotFailure("snapshot: cannot read \(path)"))
                }
                options.evals.append((name, source))
            default:
                names.append(argument)
            }
            index += 1
        }
        guard !names.isEmpty else { return .failure(SnapshotFailure("snapshot: give at least one ROUTE")) }
        for name in names {
            let parts = name.split(separator: "@", omittingEmptySubsequences: false).map(String.init)
            guard parts.count <= 2, !parts[0].isEmpty else {
                return .failure(SnapshotFailure("snapshot: bad route \(name)"))
            }
            var width = options.width
            if parts.count == 2 {
                guard let number = Int(parts[1]), number >= 200, number <= 6000 else {
                    return .failure(SnapshotFailure("snapshot: bad route \(name)"))
                }
                width = number
            }
            options.routes.append(Route(name: parts[0], width: width))
        }
        return .success(options)
    }
}

enum SnapshotValue {
    case json(Any)
    case error(String)
}

struct SnapshotFailure: Error {
    let line: String
    init(_ line: String) { self.line = line }
}

/// A window that never becomes key or main.
final class BackgroundWindow: NSWindow {
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }
}

@MainActor
final class Snapshot {
    static let maxHeight = 6000
    static let routeTimeout: TimeInterval = 20

    private let options: SnapshotOptions
    private let web = WebController()
    private var window: BackgroundWindow?
    private var report: [[String: Any]] = []
    private var loaded = false

    init(options: SnapshotOptions) { self.options = options }

    static func fail(_ line: String) -> Never {
        FileHandle.standardError.write(Data((line + "\n").utf8))
        exit(1)
    }

    func start() {
        DispatchQueue.main.asyncAfter(deadline: .now() + 120) { Snapshot.fail("snapshot: timeout") }
        web.bridge.service = Bridge.dryService()
        // the rows of what the preferences file holds; the snapshot tool never checks on its own
        let updates = Bridge.dryUpdates()
        updates?.onChange = { [weak self] in
            DispatchQueue.main.async { MainActor.assumeIsolated { self?.web.signalUpdate() } }
        }
        web.bridge.updates = updates
        do {
            try FileManager.default.createDirectory(at: options.outDir, withIntermediateDirectories: true)
        } catch {
            Snapshot.fail("snapshot: \(error.localizedDescription)")
        }
        let window = BackgroundWindow(contentRect: NSRect(x: 0, y: 0, width: options.width, height: options.height),
                                      styleMask: [.borderless], backing: .buffered, defer: false)
        window.backgroundColor = .black
        window.appearance = NSAppearance(named: .darkAqua)
        window.isRestorable = false
        window.isReleasedWhenClosed = false
        window.contentView = web.webView
        self.window = window

        web.onFail = { line in Snapshot.fail("snapshot: \(line)") }
        web.onFinish = { [weak self] in
            guard let self = self, !self.loaded else { return }
            self.loaded = true
            Task { @MainActor in await self.runRoutes() }
        }
        web.load(options.url)
    }

    // MARK: - JavaScript

    /// Evaluates `source`; the completion value as a JSON-ready object, its description when it is not JSON.
    private func evaluate(_ source: String) async -> SnapshotValue {
        await withCheckedContinuation { (continuation: CheckedContinuation<Data, Never>) in
            web.webView.evaluateJavaScript(source) { value, error in
                let wrapped: Any
                if let error = error {
                    let message = (error as NSError).userInfo["WKJavaScriptExceptionMessage"] as? String
                        ?? error.localizedDescription
                    wrapped = ["error": message]
                } else if let value = value, JSONSerialization.isValidJSONObject([value]) {
                    wrapped = ["value": value]
                } else if let value = value {
                    wrapped = ["value": String(describing: value)]
                } else {
                    wrapped = ["value": NSNull()]
                }
                let data = (try? JSONSerialization.data(withJSONObject: wrapped)) ?? Data("{}".utf8)
                continuation.resume(returning: data)
            }
        }
        .decoded
    }

    private func string(_ source: String) async -> String? {
        if case .json(let value) = await evaluate(source) { return value as? String }
        return nil
    }

    private func sleep(_ seconds: TimeInterval) async {
        try? await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
    }

    // MARK: - Routes

    private func resize(width: Int, height: Int) {
        window?.setContentSize(NSSize(width: width, height: height))
        web.webView.frame = NSRect(x: 0, y: 0, width: width, height: height)
    }

    private func waitForPage() async -> Bool {
        let check = "document.querySelector('#page') !== null && document.querySelector('#page').children.length > 0"
            + " && document.fonts.status === 'loaded'"
        let end = Date().addingTimeInterval(Snapshot.routeTimeout)
        while Date() < end {
            if case .json(let value) = await evaluate(check), value as? Bool == true {
                await sleep(0.8)
                return true
            }
            await sleep(0.1)
        }
        return false
    }

    private func runRoutes() async {
        for (index, route) in options.routes.enumerated() {
            resize(width: route.width, height: options.height)
            let hash = "#/" + route.name
            let literal = (try? JSONSerialization.data(withJSONObject: [hash])).map {
                String(decoding: $0, as: UTF8.self)
            } ?? "[\"#/today\"]"
            _ = await evaluate("location.hash = \(literal)[0]; true")
            guard await waitForPage() else { Snapshot.fail("snapshot: \(route.name) did not render") }

            var evals: [String: Any] = [:]
            for (name, source) in options.evals {
                switch await evaluate(source) {
                case .json(let value): evals[name] = value
                case .error(let message): evals[name] = ["error": message]
                }
            }
            let title = await string("document.title") ?? ""
            let h1 = await string("(document.querySelector('h1') || {}).textContent || null")

            var height = options.height
            // the window and the header never scroll, the page (#page) does: the whole page is the window's height
            // plus how far the page can scroll
            if case .json(let value) = await evaluate(
                "(function () { const p = document.getElementById('page'); return Math.max("
                + "document.documentElement.scrollHeight, innerHeight + (p ? Math.max(0, p.scrollHeight - p.clientHeight) : 0)); })()"),
               let number = value as? NSNumber {
                height = min(Snapshot.maxHeight, max(options.height, number.intValue))
            }
            resize(width: route.width, height: height)
            await sleep(0.3)

            let name = String(format: "%02d-%@-%d.png", index + 1, route.name, route.width)
            guard let png = await takePNG(width: route.width, height: height) else {
                Snapshot.fail("snapshot: \(route.name) gave no image")
            }
            do {
                try png.write(to: options.outDir.appendingPathComponent(name))
            } catch {
                Snapshot.fail("snapshot: \(error.localizedDescription)")
            }
            report.append(["route": route.name, "width": route.width, "title": title,
                           "h1": h1.map { $0 as Any } ?? NSNull(), "evals": evals, "png": name])
        }
        guard let data = try? JSONSerialization.data(withJSONObject: report,
                                                     options: [.prettyPrinted, .sortedKeys]) else {
            Snapshot.fail("snapshot: report is not JSON")
        }
        do {
            try data.write(to: options.outDir.appendingPathComponent("report.json"))
        } catch {
            Snapshot.fail("snapshot: \(error.localizedDescription)")
        }
        exit(0)
    }

    private func takePNG(width: Int, height: Int) async -> Data? {
        let configuration = WKSnapshotConfiguration()
        configuration.rect = NSRect(x: 0, y: 0, width: width, height: height)
        configuration.afterScreenUpdates = true
        return await withCheckedContinuation { (continuation: CheckedContinuation<Data?, Never>) in
            web.webView.takeSnapshot(with: configuration) { image, _ in
                guard let image = image, let tiff = image.tiffRepresentation,
                      let bitmap = NSBitmapImageRep(data: tiff) else {
                    continuation.resume(returning: nil)
                    return
                }
                continuation.resume(returning: bitmap.representation(using: .png, properties: [:]))
            }
        }
    }
}

private extension Data {
    /// The `{"value"}` / `{"error"}` wrapper made by `Snapshot.evaluate`.
    var decoded: SnapshotValue {
        guard let object = try? JSONSerialization.jsonObject(with: self) as? [String: Any] else {
            return .error("unreadable")
        }
        if let message = object["error"] as? String { return .error(message) }
        return .json(object["value"] ?? NSNull())
    }
}
