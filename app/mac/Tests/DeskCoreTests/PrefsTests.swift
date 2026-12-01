import XCTest
@testable import DeskCore

final class PrefsTests: XCTestCase {
    func testRoundTripAndNewInstance() throws {
        let file = try makeTempDir().appendingPathComponent("prefs.json")
        let prefs = FilePrefs(file: file)
        XCTAssertNil(prefs.get("times", Times.self))
        var times = Times.standard
        times.evening = HM("20:15")!
        times.enabled = false
        prefs.put(times, "times")
        XCTAssertEqual(prefs.get("times", Times.self), times)
        XCTAssertEqual(FilePrefs(file: file).get("times", Times.self), times)
    }

    func testMissingFileReadsNil() throws {
        let file = try makeTempDir().appendingPathComponent("none.json")
        XCTAssertNil(FilePrefs(file: file).data("x"))
        XCTAssertFalse(FileManager.default.fileExists(atPath: file.path))
    }

    func testPutNilRemoves() throws {
        let file = try makeTempDir().appendingPathComponent("prefs.json")
        let prefs = FilePrefs(file: file)
        prefs.put("a", "k1")
        prefs.put("b", "k2")
        prefs.put(nil as String?, "k1")
        XCTAssertNil(prefs.get("k1", String.self))
        XCTAssertEqual(FilePrefs(file: file).get("k2", String.self), "b")
    }

    func testFileIsValidJSON() throws {
        let file = try makeTempDir().appendingPathComponent("prefs.json")
        FilePrefs(file: file).put(Times.standard, "times")
        let object = try JSONSerialization.jsonObject(with: Data(contentsOf: file))
        let dict = try XCTUnwrap(object as? [String: String])
        XCTAssertEqual(Array(dict.keys), ["times"])
        XCTAssertNotNil(Data(base64Encoded: dict["times"] ?? ""))
    }

    func testCreatesMissingDirectory() throws {
        let file = try makeTempDir().appendingPathComponent("sub/dir/prefs.json")
        FilePrefs(file: file).put(1, "n")
        XCTAssertEqual(FilePrefs(file: file).get("n", Int.self), 1)
    }
}

final class PrefsDamageTests: XCTestCase {
    func testDamagedFileMovedAside() throws {
        for bad in ["{not json", "[1,2]", "{\"a\": 1}", ""] {
            let file = try makeTempDir().appendingPathComponent("prefs.json")
            try Data(bad.utf8).write(to: file)
            let prefs = FilePrefs(file: file)
            XCTAssertNil(prefs.data("a"))
            XCTAssertTrue(prefs.damaged)
            XCTAssertEqual(try Data(contentsOf: URL(fileURLWithPath: file.path + ".corrupt")), Data(bad.utf8))
            prefs.put("v", "new")
            let object = try JSONSerialization.jsonObject(with: Data(contentsOf: file)) as? [String: String]
            XCTAssertEqual(Array(object?.keys ?? [:].keys), ["new"])
        }
    }

    func testMissingIsNotDamagedAndOlderCorruptReplaced() throws {
        let dir = try makeTempDir()
        let file = dir.appendingPathComponent("prefs.json")
        let prefs = FilePrefs(file: file)
        XCTAssertNil(prefs.data("a"))
        XCTAssertFalse(prefs.damaged)
        try Data("old".utf8).write(to: URL(fileURLWithPath: file.path + ".corrupt"))
        try Data("[".utf8).write(to: file)
        XCTAssertNil(FilePrefs(file: file).data("a"))
        XCTAssertEqual(try Data(contentsOf: URL(fileURLWithPath: file.path + ".corrupt")), Data("[".utf8))
    }

    func testConcurrentWritersKeepAllKeys() throws {
        let file = try makeTempDir().appendingPathComponent("prefs.json")
        let a = FilePrefs(file: file), b = FilePrefs(file: file)
        let group = DispatchGroup()
        for (name, prefs) in [("a", a), ("b", b)] {
            DispatchQueue.global().async(group: group) {
                for i in 0..<200 { prefs.put(i, "\(name)\(i)") }
            }
        }
        group.wait()
        let fresh = FilePrefs(file: file)
        for name in ["a", "b"] { for i in 0..<200 { XCTAssertEqual(fresh.get("\(name)\(i)", Int.self), i) } }
        XCTAssertFalse(fresh.damaged)
    }

    func testDecodingValidatesTimes() throws {
        let bad = Data(#"{"hour":99,"minute":-5}"#.utf8)
        XCTAssertThrowsError(try JSONDecoder().decode(HM.self, from: bad))
        let times = Data(#"{"evening":{"hour":99,"minute":-5},"morning":{"hour":7,"minute":0},"enabled":true}"#.utf8)
        let file = try makeTempDir().appendingPathComponent("prefs.json")
        let prefs = FilePrefs(file: file)
        prefs.set(times, "times")
        XCTAssertNil(prefs.get("times", Times.self))
        let ok = try JSONDecoder().decode(HM.self, from: Data(#"{"hour":23,"minute":59}"#.utf8))
        XCTAssertEqual(ok.text, "23:59")
    }
}
