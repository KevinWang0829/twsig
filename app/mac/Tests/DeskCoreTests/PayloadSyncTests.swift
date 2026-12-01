import XCTest
@testable import DeskCore

final class PayloadSyncTests: XCTestCase {
    var source: URL!
    var root: URL!
    let fm = FileManager.default

    override func setUpWithError() throws {
        source = try makeTempDir()
        root = try makeTempDir().appendingPathComponent("root", isDirectory: true)
        try write("src/twsig/__init__.py", "v1", in: source)
        try write("src/twsig/old.py", "old", in: source)
        try write("rules/rules.json", "{}", in: source)
        try write("registrations/a.md", "a", in: source)
        try write("reports/r.json", "r", in: source)
        try write("seed/s.csv", "s", in: source)
        try write("app/web/index.html", "page", in: source)
        try write("pyproject.toml", "[project]", in: source)
    }

    func write(_ path: String, _ text: String, in folder: URL) throws {
        let url = folder.appendingPathComponent(path)
        try fm.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        try Data(text.utf8).write(to: url)
    }

    func read(_ path: String) -> String? {
        (try? Data(contentsOf: root.appendingPathComponent(path))).map { String(decoding: $0, as: UTF8.self) }
    }

    func sync(_ version: String) -> PayloadSync { PayloadSync(source: source, root: root, version: version) }

    func testFirstRunCopiesEverythingAndWritesTheVersion() throws {
        XCTAssertTrue(sync("1").needed)
        XCTAssertNil(sync("1").current)
        try sync("1").perform()
        XCTAssertEqual(read("src/twsig/__init__.py"), "v1")
        XCTAssertEqual(read("app/web/index.html"), "page")
        XCTAssertEqual(read("pyproject.toml"), "[project]")
        XCTAssertEqual(read(".payload"), "1\n")
        XCTAssertEqual(sync("1").current, "1")
        XCTAssertFalse(sync("1").needed)
        XCTAssertFalse(fm.fileExists(atPath: root.appendingPathComponent(".payload-incoming").path))
        XCTAssertFalse(fm.fileExists(atPath: root.appendingPathComponent(".payload-old").path))
    }

    func testSameVersionDoesNothing() throws {
        try sync("1").perform()
        try write("src/twsig/__init__.py", "v2", in: source)
        let lock = try makeTempDir().appendingPathComponent("run.lock")
        XCTAssertEqual(sync("1").ensure(lockFile: lock), [])
        XCTAssertEqual(read("src/twsig/__init__.py"), "v1")
    }

    func testNewVersionReplacesOwnedEntriesAndLeavesDataAndOthersAlone() throws {
        try sync("1").perform()
        try write("data/tw.db", "db", in: root)
        try write("data/derived/x.json", "x", in: root)
        try write("mine/notes.txt", "keep", in: root)
        try write("app/other/file", "keep", in: root)
        try write("src/twsig/local_stray.py", "stray", in: root)
        try fm.removeItem(at: source.appendingPathComponent("src/twsig/old.py"))
        try fm.removeItem(at: source.appendingPathComponent("seed"))
        try write("src/twsig/__init__.py", "v2", in: source)

        let lock = try makeTempDir().appendingPathComponent("run.lock")
        XCTAssertEqual(sync("2").ensure(lockFile: lock), [])
        XCTAssertEqual(read("src/twsig/__init__.py"), "v2")
        XCTAssertNil(read("src/twsig/old.py"))
        XCTAssertNil(read("src/twsig/local_stray.py"))
        XCTAssertFalse(fm.fileExists(atPath: root.appendingPathComponent("seed").path))
        XCTAssertEqual(read("data/tw.db"), "db")
        XCTAssertEqual(read("data/derived/x.json"), "x")
        XCTAssertEqual(read("mine/notes.txt"), "keep")
        XCTAssertEqual(read("app/other/file"), "keep")
        XCTAssertEqual(read(".payload"), "2\n")
    }

    func testAnInterruptedCopyIsCleanedUpAndRedone() throws {
        try sync("1").perform()
        try write("data/tw.db", "db", in: root)
        // what an interrupted run leaves: half a copy, half a swap, no marker
        try write(".payload-incoming/src/twsig/half.py", "half", in: root)
        try write(".payload-old/rules/rules.json", "old", in: root)
        try fm.removeItem(at: root.appendingPathComponent(".payload"))
        try fm.removeItem(at: root.appendingPathComponent("rules"))
        XCTAssertTrue(sync("1").needed)

        try sync("1").perform()
        XCTAssertEqual(read("rules/rules.json"), "{}")
        XCTAssertNil(read("src/twsig/half.py"))
        XCTAssertEqual(read("data/tw.db"), "db")
        XCTAssertFalse(fm.fileExists(atPath: root.appendingPathComponent(".payload-incoming").path))
        XCTAssertFalse(fm.fileExists(atPath: root.appendingPathComponent(".payload-old").path))
        XCTAssertEqual(read(".payload"), "1\n")
    }

    func testAFailedCopyLeavesTheOldTreeInPlace() throws {
        try sync("1").perform()
        // a source entry that cannot be read fails the copy before anything in the root is swapped
        try write("src/twsig/locked.py", "x", in: source)
        try fm.setAttributes([.posixPermissions: 0o000], ofItemAtPath: source.appendingPathComponent("src/twsig").path)
        defer {
            try? fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: source.appendingPathComponent("src/twsig").path)
        }
        XCTAssertThrowsError(try sync("2").perform())
        XCTAssertEqual(sync("2").current, "1")
        XCTAssertTrue(sync("2").needed)
        XCTAssertEqual(read("src/twsig/__init__.py"), "v1")
    }

    func testEnsureWaitsWhileTheLockIsHeldThenCopies() throws {
        let lock = try makeTempDir().appendingPathComponent("run.lock")
        let fd = open(lock.path, O_CREAT | O_RDWR, 0o644)
        XCTAssertEqual(flock(fd, LOCK_EX | LOCK_NB), 0)
        DispatchQueue.global().asyncAfter(deadline: .now() + 0.3) {
            flock(fd, LOCK_UN)
            close(fd)
        }
        XCTAssertEqual(sync("1").ensure(lockFile: lock, poll: 0.05), [])
        XCTAssertEqual(read(".payload"), "1\n")
    }

    /// Every file, folder and symlink under the owned entries of a folder.
    func items(in folder: URL) -> Int {
        var total = 0
        for entry in PayloadSync.owned {
            let url = folder.appendingPathComponent(entry)
            guard PayloadSync.exists(url) else { continue }
            total += 1
            if let below = fm.enumerator(atPath: url.path) { total += below.allObjects.count }
        }
        return total
    }

    func testProgressReportsEveryItemCopiedOutOfTheCountMadeFirst() throws {
        var calls: [[Int]] = []
        XCTAssertEqual(try sync("1").itemCount(), 15)
        try sync("1").perform { calls.append([$0, $1]) }
        XCTAssertEqual(calls, (0...15).map { [$0, 15] })
        XCTAssertEqual(items(in: root), 15)
        XCTAssertEqual(read(".payload"), "1\n")
    }

    func testCountingCopiesNothing() throws {
        XCTAssertEqual(try sync("1").itemCount(), items(in: source))
        XCTAssertFalse(PayloadSync.exists(root))
        try sync("1").perform()
        try write("src/twsig/new.py", "new", in: source)
        let before = try fm.subpathsOfDirectory(atPath: root.path).sorted()
        XCTAssertEqual(try sync("2").itemCount(), 16)
        XCTAssertEqual(try fm.subpathsOfDirectory(atPath: root.path).sorted(), before)
        XCTAssertEqual(read(".payload"), "1\n")
    }

    func testNothingIsReportedWhenThePayloadIsCurrent() throws {
        try sync("1").perform()
        let lock = try makeTempDir().appendingPathComponent("run.lock")
        var calls = 0
        XCTAssertEqual(sync("1").ensure(lockFile: lock, progress: { _, _ in calls += 1 }), [])
        XCTAssertEqual(calls, 0)
    }

    func testEnsureReportsTheCopyItMakes() throws {
        try sync("1").perform()
        try fm.removeItem(at: source.appendingPathComponent("seed"))
        let lock = try makeTempDir().appendingPathComponent("run.lock")
        var calls: [[Int]] = []
        XCTAssertEqual(sync("2").ensure(lockFile: lock, progress: { calls.append([$0, $1]) }), [])
        XCTAssertEqual(calls, (0...13).map { [$0, 13] })
        XCTAssertEqual(items(in: root), 13)
        XCTAssertEqual(read(".payload"), "2\n")
    }

    func testACountThatFailsReportsNothingAndLeavesTheOldTreeInPlace() throws {
        try sync("1").perform()
        // the count reads the whole source first: a folder that cannot be read stops it before anything is reported
        try fm.setAttributes([.posixPermissions: 0o000], ofItemAtPath: source.appendingPathComponent("rules").path)
        defer {
            try? fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: source.appendingPathComponent("rules").path)
        }
        var calls: [[Int]] = []
        XCTAssertThrowsError(try sync("2").perform { calls.append([$0, $1]) })
        XCTAssertEqual(calls, [])
        XCTAssertEqual(sync("2").current, "1")
        XCTAssertEqual(read("rules/rules.json"), "{}")
        XCTAssertFalse(fm.fileExists(atPath: root.appendingPathComponent(".payload-incoming").path))
    }

    func testOnlyStandaloneConfigsSync() throws {
        let home = try makeTempDir()
        XCTAssertNil(PayloadSync(config: testConfig(root: root, home: home)))
        var config = testConfig(root: root, home: home)
        config.standalone = true
        config.payload = Payload(version: "9", source: source)
        let sync = try XCTUnwrap(PayloadSync(config: config))
        XCTAssertEqual(sync.version, "9")
        XCTAssertEqual(sync.root, root)
    }
}

final class PayloadPythonTests: XCTestCase {
    let fm = FileManager.default
    var source: URL!
    var python: URL!
    var support: URL!

    override func setUpWithError() throws {
        source = try makeTempDir()
        try fm.createDirectory(at: source.appendingPathComponent("src/twsig"), withIntermediateDirectories: true)
        try Data("v1".utf8).write(to: source.appendingPathComponent("src/twsig/__init__.py"))
        python = try makeTempDir().appendingPathComponent("python")
        try fm.createDirectory(at: python.appendingPathComponent("bin"), withIntermediateDirectories: true)
        try fm.createDirectory(at: python.appendingPathComponent("lib"), withIntermediateDirectories: true)
        try Data("interp1".utf8).write(to: python.appendingPathComponent("bin/python3.9"))
        try fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: python.appendingPathComponent("bin/python3.9").path)
        try fm.createSymbolicLink(atPath: python.appendingPathComponent("bin/python3").path,
                                  withDestinationPath: "python3.9")
        try Data("lib1".utf8).write(to: python.appendingPathComponent("lib/old.so"))
        support = try makeTempDir()
    }

    func sync(_ version: String) -> PayloadSync {
        PayloadSync(source: source, root: support.appendingPathComponent("root"), version: version,
                    pythonSource: python, pythonTarget: support.appendingPathComponent("python"))
    }

    func testPythonIsUnpackedNextToTheRootAndReplacedAsAWhole() throws {
        try sync("1").perform()
        let target = support.appendingPathComponent("python")
        XCTAssertEqual(try fm.destinationOfSymbolicLink(atPath: target.appendingPathComponent("bin/python3").path),
                       "python3.9")
        XCTAssertEqual(try String(contentsOf: target.appendingPathComponent("bin/python3"), encoding: .utf8), "interp1")
        XCTAssertFalse(sync("1").needed)

        // a missing part redoes the step even with a current marker
        try fm.removeItem(at: target)
        XCTAssertTrue(sync("1").needed)
        try sync("1").perform()
        XCTAssertFalse(sync("1").needed)

        // a new version replaces the whole folder: stale files go, extras put there go too
        try fm.removeItem(at: python.appendingPathComponent("lib/old.so"))
        try Data("interp2".utf8).write(to: python.appendingPathComponent("bin/python3.9"))
        try Data("x".utf8).write(to: target.appendingPathComponent("extra"))
        try sync("2").perform()
        XCTAssertEqual(try String(contentsOf: target.appendingPathComponent("bin/python3.9"), encoding: .utf8), "interp2")
        XCTAssertFalse(fm.fileExists(atPath: target.appendingPathComponent("lib/old.so").path))
        XCTAssertFalse(fm.fileExists(atPath: target.appendingPathComponent("extra").path))
        for left in [".python-incoming", ".python-old"] {
            XCTAssertFalse(fm.fileExists(atPath: support.appendingPathComponent(left).path))
        }
    }

    func testProgressCountsThePythonTooSymlinksIncluded() throws {
        // src, src/twsig, __init__.py; python, bin, bin/python3 (a symlink), bin/python3.9, lib, lib/old.so
        var calls: [[Int]] = []
        XCTAssertEqual(try sync("1").itemCount(), 9)
        try sync("1").perform { calls.append([$0, $1]) }
        XCTAssertEqual(calls, (0...9).map { [$0, 9] })
        // without a place to put it the Python is neither copied nor counted
        let rootOnly = PayloadSync(source: source, root: support.appendingPathComponent("other"), version: "1",
                                   pythonSource: python)
        XCTAssertEqual(try rootOnly.itemCount(), 3)
    }

    func testCopyTreeCallsOnceForEachItemItMakes() throws {
        var made = 0
        let to = try makeTempDir().appendingPathComponent("copy")
        try PayloadSync.copyTree(python, to) { made += 1 }
        XCTAssertEqual(made, 6)
        XCTAssertEqual(try PayloadSync.countTree(python), 6)
        XCTAssertEqual(try fm.subpathsOfDirectory(atPath: to.path).count, 5)
    }

    func testAnInterruptedPythonSwapIsCleanedUp() throws {
        try sync("1").perform()
        try fm.createDirectory(at: support.appendingPathComponent(".python-incoming/bin"), withIntermediateDirectories: true)
        try fm.createDirectory(at: support.appendingPathComponent(".python-old"), withIntermediateDirectories: true)
        try fm.removeItem(at: support.appendingPathComponent("python"))
        try fm.removeItem(at: support.appendingPathComponent("root/.payload"))
        XCTAssertTrue(sync("1").needed)
        try sync("1").perform()
        XCTAssertTrue(fm.fileExists(atPath: support.appendingPathComponent("python/bin/python3.9").path))
        XCTAssertFalse(fm.fileExists(atPath: support.appendingPathComponent(".python-incoming").path))
        XCTAssertFalse(fm.fileExists(atPath: support.appendingPathComponent(".python-old").path))
    }

    func testCopiesCarryNoExtendedAttributesButKeepModesAndSymlinks() throws {
        let from = try makeTempDir()
        let file = from.appendingPathComponent("tool")
        try Data("#!/bin/sh\n".utf8).write(to: file)
        try fm.setAttributes([.posixPermissions: 0o750], ofItemAtPath: file.path)
        let value = Array("yes".utf8)
        XCTAssertEqual(setxattr(file.path, "user.twsig.test", value, value.count, 0, 0), 0)
        XCTAssertEqual(setxattr(from.path, "user.twsig.test", value, value.count, 0, 0), 0)
        try fm.createSymbolicLink(atPath: from.appendingPathComponent("link").path, withDestinationPath: "tool")
        XCTAssertGreaterThan(getxattr(file.path, "user.twsig.test", nil, 0, 0, 0), 0)

        let to = try makeTempDir().appendingPathComponent("copy")
        try PayloadSync.copyTree(from, to)
        let copied = to.appendingPathComponent("tool")
        XCTAssertEqual(try String(contentsOf: copied, encoding: .utf8), "#!/bin/sh\n")
        XCTAssertEqual(getxattr(copied.path, "user.twsig.test", nil, 0, 0, 0), -1)
        XCTAssertEqual(getxattr(to.path, "user.twsig.test", nil, 0, 0, 0), -1)
        let mode = try fm.attributesOfItem(atPath: copied.path)[.posixPermissions] as? Int
        XCTAssertEqual(mode, 0o750)
        XCTAssertEqual(try fm.destinationOfSymbolicLink(atPath: to.appendingPathComponent("link").path), "tool")
        let type = try fm.attributesOfItem(atPath: to.appendingPathComponent("link").path)[.type] as? FileAttributeType
        XCTAssertEqual(type, .typeSymbolicLink)
    }
}
