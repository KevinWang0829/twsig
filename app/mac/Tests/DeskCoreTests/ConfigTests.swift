import XCTest
@testable import DeskCore

final class ConfigTests: XCTestCase {
    let userHome = URL(fileURLWithPath: "/Users/someone", isDirectory: true)

    func testEnvRootWinsOverDeskJson() throws {
        let resources = try makeTempDir()
        try Data("{\"root\": \"/from/json\"}".utf8).write(to: resources.appendingPathComponent("desk.json"))
        let config = try Config.resolve(env: ["TWSIG_DESK_ROOT": "/from/env"], bundleResources: resources, userHome: userHome)
        XCTAssertEqual(config.root.path, "/from/env")
        let fromJson = try Config.resolve(env: [:], bundleResources: resources, userHome: userHome)
        XCTAssertEqual(fromJson.root.path, "/from/json")
    }

    func testDefaultsUnderUserHome() throws {
        let config = try Config.resolve(env: ["TWSIG_DESK_ROOT": "/proj"], bundleResources: nil, userHome: userHome)
        XCTAssertEqual(config.python.path, "/proj/.venv/bin/python")
        XCTAssertEqual(config.web.path, "/proj/app/web")
        XCTAssertEqual(config.home.path, "/Users/someone/Library/Application Support/twsig-desk/home")
        XCTAssertEqual(config.anchor.path, "/Users/someone/Library/Application Support/twsig-desk-anchor/anchor.jsonl")
        XCTAssertEqual(config.logFile.path, "/Users/someone/Library/Logs/twsig-desk/run.log")
        XCTAssertEqual(config.agentsDir.path, "/Users/someone/Library/LaunchAgents")
        XCTAssertNil(config.prefsFile)
        XCTAssertFalse(config.dry)
        XCTAssertFalse(config.noRun)
        XCTAssertFalse(config.noUpdate)
    }

    func testEachOverride() throws {
        let env = ["TWSIG_DESK_ROOT": "/proj", "TWSIG_DESK_HOME": "/h", "TWSIG_DESK_ANCHOR": "/a/anchor.jsonl",
                   "TWSIG_DESK_AGENTS_DIR": "/agents", "TWSIG_DESK_PREFS_FILE": "/p/prefs.json"]
        let config = try Config.resolve(env: env, bundleResources: nil, userHome: userHome)
        XCTAssertEqual(config.home.path, "/h")
        XCTAssertEqual(config.anchor.path, "/a/anchor.jsonl")
        XCTAssertEqual(config.agentsDir.path, "/agents")
        XCTAssertEqual(config.prefsFile?.path, "/p/prefs.json")
    }

    func testFlagsOnlyForOne() throws {
        let on = try Config.resolve(env: ["TWSIG_DESK_ROOT": "/p", "TWSIG_DESK_DRY": "1",
                                          "TWSIG_DESK_NO_RUN": "1", "TWSIG_DESK_NO_UPDATE": "1"],
                                    bundleResources: nil, userHome: userHome)
        XCTAssertTrue(on.dry && on.noRun && on.noUpdate)
        let off = try Config.resolve(env: ["TWSIG_DESK_ROOT": "/p", "TWSIG_DESK_DRY": "true",
                                           "TWSIG_DESK_NO_RUN": "0", "TWSIG_DESK_NO_UPDATE": ""],
                                     bundleResources: nil, userHome: userHome)
        XCTAssertFalse(off.dry || off.noRun || off.noUpdate)
    }

    func testNoRoot() throws {
        XCTAssertThrowsError(try Config.resolve(env: [:], bundleResources: nil, userHome: userHome)) {
            XCTAssertEqual($0 as? ConfigError, .noRoot)
        }
        let empty = try makeTempDir()
        XCTAssertThrowsError(try Config.resolve(env: [:], bundleResources: empty, userHome: userHome)) {
            XCTAssertEqual($0 as? ConfigError, .noRoot)
        }
    }
}
