import XCTest
@testable import DeskCore

final class EnvironmentTests: XCTestCase {
    var root: URL!
    var runner: FakeRunner!
    var site: URL!

    override func setUpWithError() throws {
        root = try makeTempDir()
        site = try makeTempDir()
        runner = FakeRunner()
        try Data("[project]\ndependencies = [\"pandas==2.0.0\", \"numpy==1.24.2\"]\n".utf8)
            .write(to: root.appendingPathComponent("pyproject.toml"))
    }

    var config: Config { testConfig(root: root, home: root.appendingPathComponent("home")) }
    var python: String { config.python.path }

    func makePython() throws {
        try FileManager.default.createDirectory(at: config.python.deletingLastPathComponent(), withIntermediateDirectories: true)
        try Data().write(to: config.python)
    }

    func testDependenciesOfThisRepo() throws {
        let repo = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
        let text = try String(contentsOf: repo.appendingPathComponent("pyproject.toml"), encoding: .utf8)
        XCTAssertEqual(Environment.dependencies(pyproject: text), ["pandas==2.0.0", "numpy==1.24.2"])
    }

    func testReadyFalseWithoutPythonStartsNothing() {
        XCTAssertFalse(Environment(config: config, runner: runner).ready())
        XCTAssertTrue(runner.calls.isEmpty)
    }

    func testReadyChecksImports() throws {
        try makePython()
        runner.enqueue(status: 0)
        XCTAssertTrue(Environment(config: config, runner: runner).ready())
        XCTAssertEqual(runner.calls[0].arguments, ["-c", "import twsig, pandas, numpy"])
        runner.enqueue(status: 1)
        XCTAssertFalse(Environment(config: config, runner: runner).ready())
    }

    func testPrepareOrderSkipsVenvWhenPythonExists() throws {
        try makePython()
        runner.enqueue()
        runner.enqueue(stdout: site.path + "\n")
        runner.enqueue()
        var steps: [EnvStep] = []
        let lines = Environment(config: config, runner: runner).prepare { steps.append($0) }
        XCTAssertEqual(lines, [])
        XCTAssertEqual(steps, [.packages, .path, .check])
        XCTAssertEqual(runner.calls.map { $0.arguments }, [
            ["-m", "pip", "install", "pandas==2.0.0", "numpy==1.24.2"],
            ["-c", "import site; print(site.getsitepackages()[0])"],
            ["-c", "import twsig, pandas, numpy"]])
        let pth = try String(contentsOf: site.appendingPathComponent("twsig-src.pth"), encoding: .utf8)
        XCTAssertEqual(pth, root.appendingPathComponent("src").path + "\n")
    }

    func testPrepareMakesVenvFirst() throws {
        runner.onRun = { [self] call in
            if call.arguments.first == "-m", call.arguments.dropFirst().first == "venv" { try? makePython() }
        }
        runner.enqueue()
        runner.enqueue()
        runner.enqueue(stdout: site.path)
        runner.enqueue()
        var steps: [EnvStep] = []
        XCTAssertEqual(Environment(config: config, runner: runner).prepare { steps.append($0) }, [])
        XCTAssertEqual(steps, [.venv, .packages, .path, .check])
        XCTAssertEqual(runner.calls[0].executable, "/usr/bin/python3")
        XCTAssertEqual(runner.calls[0].arguments, ["-m", "venv", root.appendingPathComponent(".venv").path])
    }

    func testPrepareStopsAtFailingStep() throws {
        try makePython()
        runner.enqueue(status: 1, stderr: "ERROR: no network\nretry later\n")
        var steps: [EnvStep] = []
        let lines = Environment(config: config, runner: runner).prepare { steps.append($0) }
        XCTAssertEqual(lines, ["ERROR: no network", "retry later"])
        XCTAssertEqual(steps, [.packages])
        XCTAssertEqual(runner.calls.count, 1)
    }

    func testPrepareFailingCheck() throws {
        try makePython()
        runner.enqueue()
        runner.enqueue(stdout: site.path)
        runner.enqueue(status: 1, stderr: "ImportError")
        XCTAssertEqual(Environment(config: config, runner: runner).prepare { _ in }, ["ImportError"])
    }
}

final class StandaloneEnvironmentTests: XCTestCase {
    func testStandalonePrepareOnlyChecks() throws {
        let root = try makeTempDir()
        let bundled = try makeTempDir().appendingPathComponent("python/bin/python3")
        try FileManager.default.createDirectory(at: bundled.deletingLastPathComponent(), withIntermediateDirectories: true)
        try Data().write(to: bundled)
        var config = testConfig(root: root, home: root.appendingPathComponent("home"))
        config.standalone = true
        config.python = bundled
        let runner = FakeRunner()
        runner.enqueue(status: 1, stderr: "ModuleNotFoundError: pandas")
        var steps: [EnvStep] = []
        XCTAssertEqual(Environment(config: config, runner: runner).prepare { steps.append($0) },
                       ["ModuleNotFoundError: pandas"])
        XCTAssertEqual(steps, [.check])
        XCTAssertEqual(runner.calls.map { $0.executable }, [bundled.path])
        XCTAssertEqual(runner.calls.map { $0.arguments }, [["-c", "import twsig, pandas, numpy"]])
        runner.enqueue(status: 0)
        XCTAssertEqual(Environment(config: config, runner: runner).prepare { _ in }, [])
    }
}
