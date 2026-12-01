import Foundation

public enum ConfigError: Error, Equatable {
    case noRoot
    /// Dry mode with a standalone bundle needs this variable set (the process refuses to start without it).
    case dryNeeds(String)
}

/// The standalone bundle's payload: the engine tree `source` (copied into the root) and the Python `pythonSource`
/// (copied as a whole to `pythonTarget`), both inside the signed bundle, both unpacked into the support folder.
public struct Payload: Equatable {
    public var version: String
    public var source: URL
    public var pythonSource: URL?
    public var pythonTarget: URL?
    public init(version: String, source: URL, pythonSource: URL? = nil, pythonTarget: URL? = nil) {
        self.version = version
        self.source = source
        self.pythonSource = pythonSource
        self.pythonTarget = pythonTarget
    }
}

public struct Config: Equatable {
    public var root, python, web, home, anchor, logFile: URL
    public var agentsDir: URL
    public var prefsFile: URL?
    public var dry, noRun, noUpdate: Bool
    /// The downloadable app: the engine runs with the bundled Python from a root in the support folder.
    public var standalone = false
    /// Standalone only: what to copy into the root before the engine runs.
    public var payload: Payload? = nil
    /// Standalone only: where Python writes its compiled files (never into the signed bundle).
    public var pycache: URL? = nil

    /// The folder that stands in for `~/Library/Application Support/twsig-desk`.
    public static func supportFolder(env: [String: String], userHome: URL) -> URL {
        if let value = env["TWSIG_DESK_SUPPORT"], !value.isEmpty {
            return URL(fileURLWithPath: value, isDirectory: true)
        }
        return userHome.appendingPathComponent("Library/Application Support/twsig-desk", isDirectory: true)
    }

    public static func resolve(env: [String: String], bundleResources: URL?, userHome: URL) throws -> Config {
        let dry = env["TWSIG_DESK_DRY"] == "1"
        var desk: [String: Any] = [:]
        if let resources = bundleResources,
           let data = try? Data(contentsOf: resources.appendingPathComponent("desk.json")),
           let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
            desk = object
        }
        let envRoot = env["TWSIG_DESK_ROOT"].flatMap { $0.isEmpty ? nil : $0 }
        let payloadVersion = (desk["payload"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        // A standalone bundle runs from the support folder; TWSIG_DESK_ROOT (a demo root) only replaces it in dry mode,
        // and such a root is then run like a development root (its own .venv, no payload copied into it).
        let standalone = desk["standalone"] as? Bool == true && payloadVersion != nil && bundleResources != nil
            && !(dry && envRoot != nil)

        func override(_ key: String) -> URL? {
            guard let value = env[key], !value.isEmpty else { return nil }
            return URL(fileURLWithPath: value)
        }
        let library = userHome.appendingPathComponent("Library", isDirectory: true)
        let appSupport = library.appendingPathComponent("Application Support", isDirectory: true)

        let root: URL
        if standalone {
            if dry {
                for name in ["TWSIG_DESK_SUPPORT", "TWSIG_DESK_CACHES"] where (env[name] ?? "").isEmpty {
                    throw ConfigError.dryNeeds(name)
                }
            }
            root = supportFolder(env: env, userHome: userHome).appendingPathComponent("root", isDirectory: true)
        } else if let path = envRoot ?? (desk["root"] as? String).flatMap({ $0.isEmpty ? nil : $0 }) {
            root = URL(fileURLWithPath: path, isDirectory: true)
        } else {
            throw ConfigError.noRoot
        }

        var config = Config(
            root: root,
            python: root.appendingPathComponent(".venv/bin/python"),
            web: root.appendingPathComponent("app/web", isDirectory: true),
            home: override("TWSIG_DESK_HOME")
                ?? supportFolder(env: env, userHome: userHome).appendingPathComponent("home", isDirectory: true),
            anchor: override("TWSIG_DESK_ANCHOR")
                ?? appSupport.appendingPathComponent("twsig-desk-anchor/anchor.jsonl"),
            logFile: library.appendingPathComponent("Logs/twsig-desk/run.log"),
            agentsDir: override("TWSIG_DESK_AGENTS_DIR")
                ?? library.appendingPathComponent("LaunchAgents", isDirectory: true),
            prefsFile: override("TWSIG_DESK_PREFS_FILE"),
            dry: dry,
            noRun: env["TWSIG_DESK_NO_RUN"] == "1",
            noUpdate: env["TWSIG_DESK_NO_UPDATE"] == "1")
        if standalone, let resources = bundleResources, let version = payloadVersion {
            let payload = resources.appendingPathComponent("payload", isDirectory: true)
            let caches = override("TWSIG_DESK_CACHES")
                ?? library.appendingPathComponent("Caches/twsig-desk", isDirectory: true)
            config.standalone = true
            // the interpreter runs from its unpacked copy, never from inside the (possibly quarantined) bundle
            let python = supportFolder(env: env, userHome: userHome).appendingPathComponent("python", isDirectory: true)
            config.python = python.appendingPathComponent("bin/python3")
            config.payload = Payload(version: version,
                                     source: payload.appendingPathComponent("root", isDirectory: true),
                                     pythonSource: payload.appendingPathComponent("python", isDirectory: true),
                                     pythonTarget: python)
            config.pycache = caches.appendingPathComponent("pycache", isDirectory: true)
        }
        return config
    }

    static let droppedVariables = ["PYTHONHOME", "PYTHONSTARTUP", "VIRTUAL_ENV"]

    /// The environment the engine runs with: nil in development (the process's own is inherited); standalone, the
    /// given one with the bundled Python pointed at the root's sources and kept out of the user's and the bundle's
    /// folders.
    public func engineEnvironment(_ base: [String: String]) -> [String: String]? {
        guard standalone else { return nil }
        var env = base
        for name in Config.droppedVariables { env.removeValue(forKey: name) }
        env["PYTHONPATH"] = root.appendingPathComponent("src").path
        env["PYTHONNOUSERSITE"] = "1"
        if let pycache = pycache { env["PYTHONPYCACHEPREFIX"] = pycache.path }
        return env
    }
}
