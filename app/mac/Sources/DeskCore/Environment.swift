import Foundation

public enum EnvStep: String { case payload, venv, packages, path, check }

public struct Environment {
    public let config: Config
    public let runner: ProcessRunner

    public init(config: Config, runner: ProcessRunner) {
        self.config = config
        self.runner = runner
    }

    private var pythonExists: Bool {
        FileManager.default.fileExists(atPath: config.python.path)
    }

    private func importCheck() -> ProcessResult? {
        guard pythonExists else { return nil }
        return try? runner.run(config.python, ["-c", "import twsig, pandas, numpy"],
                               cwd: config.root, timeout: 120)
    }

    public func ready() -> Bool {
        importCheck()?.status == 0
    }

    public func prepare(progress: (EnvStep) -> Void) -> [String] {
        func fail(_ result: ProcessResult) -> [String] {
            let lines = Engine.lines(result.stderr)
            return lines.isEmpty ? Engine.lines(result.stdout) + ["exit \(result.status)"] : lines
        }

        // The standalone app carries its Python and packages: there is nothing to make, only the check.
        if config.standalone {
            progress(.check)
            guard let result = importCheck() else { return ["import twsig, pandas, numpy"] }
            return result.status == 0 ? [] : fail(result)
        }

        if !pythonExists {
            progress(.venv)
            do {
                let result = try runner.run(URL(fileURLWithPath: "/usr/bin/python3"),
                                            ["-m", "venv", config.root.appendingPathComponent(".venv").path],
                                            cwd: config.root, timeout: 600)
                if result.status != 0 { return fail(result) }
            } catch { return ["\(error)"] }
        }

        progress(.packages)
        guard let text = try? String(contentsOf: config.root.appendingPathComponent("pyproject.toml"),
                                     encoding: .utf8) else {
            return ["pyproject.toml"]
        }
        do {
            let result = try runner.run(config.python,
                                        ["-m", "pip", "install"] + Environment.dependencies(pyproject: text),
                                        cwd: config.root, timeout: 1800)
            if result.status != 0 { return fail(result) }
        } catch { return ["\(error)"] }

        progress(.path)
        do {
            let result = try runner.run(config.python,
                                        ["-c", "import site; print(site.getsitepackages()[0])"],
                                        cwd: config.root, timeout: 120)
            if result.status != 0 { return fail(result) }
            let site = String(decoding: result.stdout, as: UTF8.self)
                .trimmingCharacters(in: .whitespacesAndNewlines)
            if site.isEmpty { return ["site-packages"] }
            let pth = URL(fileURLWithPath: site, isDirectory: true).appendingPathComponent("twsig-src.pth")
            try (config.root.appendingPathComponent("src").path + "\n")
                .write(to: pth, atomically: true, encoding: .utf8)
        } catch { return ["\(error)"] }

        progress(.check)
        guard let result = importCheck() else { return ["import twsig, pandas, numpy"] }
        return result.status == 0 ? [] : fail(result)
    }

    public static func dependencies(pyproject: String) -> [String] {
        guard let key = pyproject.range(of: "dependencies"),
              let open = pyproject.range(of: "[", range: key.upperBound..<pyproject.endIndex),
              let close = pyproject.range(of: "]", range: open.upperBound..<pyproject.endIndex) else {
            return []
        }
        let body = pyproject[open.upperBound..<close.lowerBound]
        var result: [String] = []
        var current: String?
        for ch in body {
            if ch == "\"" {
                if let value = current {
                    result.append(value)
                    current = nil
                } else {
                    current = ""
                }
            } else if current != nil {
                current?.append(ch)
            }
        }
        return result
    }
}
