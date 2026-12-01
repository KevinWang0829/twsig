import Foundation

public enum ConfigError: Error, Equatable { case noRoot }

public struct Config: Equatable {
    public var root, python, web, home, anchor, logFile: URL
    public var agentsDir: URL
    public var prefsFile: URL?
    public var dry, noRun, noUpdate: Bool

    public static func resolve(env: [String: String], bundleResources: URL?, userHome: URL) throws -> Config {
        var rootPath: String?
        if let value = env["TWSIG_DESK_ROOT"], !value.isEmpty {
            rootPath = value
        } else if let resources = bundleResources,
                  let data = try? Data(contentsOf: resources.appendingPathComponent("desk.json")),
                  let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let value = object["root"] as? String, !value.isEmpty {
            rootPath = value
        }
        guard let path = rootPath else { throw ConfigError.noRoot }
        let root = URL(fileURLWithPath: path, isDirectory: true)

        func override(_ key: String) -> URL? {
            guard let value = env[key], !value.isEmpty else { return nil }
            return URL(fileURLWithPath: value)
        }
        let support = userHome.appendingPathComponent("Library/Application Support", isDirectory: true)
        return Config(
            root: root,
            python: root.appendingPathComponent(".venv/bin/python"),
            web: root.appendingPathComponent("app/web", isDirectory: true),
            home: override("TWSIG_DESK_HOME")
                ?? support.appendingPathComponent("twsig-desk/home", isDirectory: true),
            anchor: override("TWSIG_DESK_ANCHOR")
                ?? support.appendingPathComponent("twsig-desk-anchor/anchor.jsonl"),
            logFile: userHome.appendingPathComponent("Library/Logs/twsig-desk/run.log"),
            agentsDir: override("TWSIG_DESK_AGENTS_DIR")
                ?? userHome.appendingPathComponent("Library/LaunchAgents", isDirectory: true),
            prefsFile: override("TWSIG_DESK_PREFS_FILE"),
            dry: env["TWSIG_DESK_DRY"] == "1",
            noRun: env["TWSIG_DESK_NO_RUN"] == "1",
            noUpdate: env["TWSIG_DESK_NO_UPDATE"] == "1")
    }
}
