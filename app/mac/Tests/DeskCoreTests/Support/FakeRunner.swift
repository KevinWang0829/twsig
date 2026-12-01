import Foundation
@testable import DeskCore

final class FakeRunner: ProcessRunner {
    struct Call: Equatable {
        var executable: String
        var arguments: [String]
        var cwd: String?
    }

    var calls: [Call] = []
    var queue: [Result<ProcessResult, Error>] = []
    var onRun: ((Call) -> Void)?

    func enqueue(status: Int32 = 0, stdout: String = "", stderr: String = "") {
        queue.append(.success(ProcessResult(status: status, stdout: Data(stdout.utf8), stderr: Data(stderr.utf8))))
    }

    func enqueueFailure(_ error: Error) { queue.append(.failure(error)) }

    func run(_ executable: URL, _ arguments: [String], cwd: URL?, timeout: TimeInterval) throws -> ProcessResult {
        let call = Call(executable: executable.path, arguments: arguments, cwd: cwd?.path)
        calls.append(call)
        onRun?(call)
        if queue.isEmpty { return ProcessResult(status: 0) }
        return try queue.removeFirst().get()
    }
}

struct StartFailure: Error {}

func makeTempDir() throws -> URL {
    let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
    try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    return dir
}

func testConfig(root: URL, home: URL, noUpdate: Bool = false) -> Config {
    Config(root: root, python: root.appendingPathComponent(".venv/bin/python"),
           web: root.appendingPathComponent("app/web"), home: home,
           anchor: home.appendingPathComponent("anchor.jsonl"),
           logFile: home.appendingPathComponent("run.log"), agentsDir: home,
           prefsFile: nil, dry: true, noRun: false, noUpdate: noUpdate)
}
