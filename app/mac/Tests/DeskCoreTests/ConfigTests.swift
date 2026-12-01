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

final class StandaloneConfigTests: XCTestCase {
    let userHome = URL(fileURLWithPath: "/Users/someone", isDirectory: true)
    var resources: URL!

    override func setUpWithError() throws {
        resources = try makeTempDir()
        try Data("{\"standalone\": true, \"payload\": \"0.2.0-abc\"}".utf8)
            .write(to: resources.appendingPathComponent("desk.json"))
    }

    func testDevelopmentDeskJsonIsNotStandalone() throws {
        let dev = try makeTempDir()
        try Data("{\"root\": \"/repo\"}".utf8).write(to: dev.appendingPathComponent("desk.json"))
        let config = try Config.resolve(env: [:], bundleResources: dev, userHome: userHome)
        XCTAssertFalse(config.standalone)
        XCTAssertNil(config.payload)
        XCTAssertNil(config.pycache)
        XCTAssertEqual(config.python.path, "/repo/.venv/bin/python")
        XCTAssertNil(config.engineEnvironment(["PATH": "/bin"]))
    }

    func testStandaloneRunsFromTheSupportFolderWithTheBundledPython() throws {
        let config = try Config.resolve(env: [:], bundleResources: resources, userHome: userHome)
        XCTAssertTrue(config.standalone)
        let support = "/Users/someone/Library/Application Support/twsig-desk"
        XCTAssertEqual(config.root.path, support + "/root")
        XCTAssertEqual(config.web.path, support + "/root/app/web")
        XCTAssertEqual(config.home.path, support + "/home")
        XCTAssertEqual(config.anchor.path, "/Users/someone/Library/Application Support/twsig-desk-anchor/anchor.jsonl")
        XCTAssertEqual(config.runLock.path, support + "/run.lock")
        XCTAssertEqual(config.python.path, support + "/python/bin/python3")
        XCTAssertEqual(config.payload?.pythonSource?.path, resources.appendingPathComponent("payload/python").path)
        XCTAssertEqual(config.payload?.pythonTarget?.path, support + "/python")
        XCTAssertEqual(config.payload?.version, "0.2.0-abc")
        XCTAssertEqual(config.payload?.source.path, resources.appendingPathComponent("payload/root").path)
        XCTAssertEqual(config.pycache?.path, "/Users/someone/Library/Caches/twsig-desk/pycache")
    }

    func testStandaloneIgnoresTheRootOverrideOutsideDryMode() throws {
        let config = try Config.resolve(env: ["TWSIG_DESK_ROOT": "/elsewhere"], bundleResources: resources,
                                        userHome: userHome)
        XCTAssertTrue(config.standalone)
        XCTAssertEqual(config.root.path, "/Users/someone/Library/Application Support/twsig-desk/root")
    }

    func testDryRootOverrideRunsADemoRootLikeDevelopment() throws {
        let config = try Config.resolve(env: ["TWSIG_DESK_DRY": "1", "TWSIG_DESK_ROOT": "/demo"],
                                        bundleResources: resources, userHome: userHome)
        XCTAssertFalse(config.standalone)
        XCTAssertEqual(config.root.path, "/demo")
        XCTAssertEqual(config.python.path, "/demo/.venv/bin/python")
        XCTAssertNil(PayloadSync(config: config))
    }

    func testDryStandaloneNeedsSupportAndCaches() throws {
        XCTAssertThrowsError(try Config.resolve(env: ["TWSIG_DESK_DRY": "1"], bundleResources: resources,
                                                userHome: userHome)) {
            XCTAssertEqual($0 as? ConfigError, .dryNeeds("TWSIG_DESK_SUPPORT"))
        }
        XCTAssertThrowsError(try Config.resolve(env: ["TWSIG_DESK_DRY": "1", "TWSIG_DESK_SUPPORT": "/s"],
                                                bundleResources: resources, userHome: userHome)) {
            XCTAssertEqual($0 as? ConfigError, .dryNeeds("TWSIG_DESK_CACHES"))
        }
        let config = try Config.resolve(env: ["TWSIG_DESK_DRY": "1", "TWSIG_DESK_SUPPORT": "/s",
                                              "TWSIG_DESK_CACHES": "/c"],
                                        bundleResources: resources, userHome: userHome)
        XCTAssertEqual(config.root.path, "/s/root")
        XCTAssertEqual(config.home.path, "/s/home")
        XCTAssertEqual(config.pycache?.path, "/c/pycache")
        XCTAssertEqual(config.python.path, "/s/python/bin/python3")
        // development bundles never need them
        XCTAssertNoThrow(try Config.resolve(env: ["TWSIG_DESK_DRY": "1", "TWSIG_DESK_ROOT": "/p"],
                                            bundleResources: nil, userHome: userHome))
    }

    func testEngineEnvironment() throws {
        let config = try Config.resolve(env: ["TWSIG_DESK_DRY": "1", "TWSIG_DESK_SUPPORT": "/s",
                                              "TWSIG_DESK_CACHES": "/c"],
                                        bundleResources: resources, userHome: userHome)
        let env = config.engineEnvironment(["PATH": "/bin", "PYTHONHOME": "/x", "PYTHONSTARTUP": "/y",
                                            "VIRTUAL_ENV": "/v", "PYTHONPATH": "/old", "HOME": "/Users/someone"])
        XCTAssertEqual(env, ["PATH": "/bin", "HOME": "/Users/someone", "PYTHONPATH": "/s/root/src",
                             "PYTHONNOUSERSITE": "1", "PYTHONPYCACHEPREFIX": "/c/pycache"])
    }

    func testStandaloneNeedsAPayloadVersion() throws {
        let broken = try makeTempDir()
        try Data("{\"standalone\": true}".utf8).write(to: broken.appendingPathComponent("desk.json"))
        XCTAssertThrowsError(try Config.resolve(env: [:], bundleResources: broken, userHome: userHome)) {
            XCTAssertEqual($0 as? ConfigError, .noRoot)
        }
    }

    func testTranslocationRule() {
        XCTAssertTrue(Translocation.applies(
            bundlePath: "/private/var/folders/x/T/AppTranslocation/1A2B/d/股票提醒.app"))
        XCTAssertFalse(Translocation.applies(bundlePath: "/Applications/股票提醒.app"))
        XCTAssertFalse(Translocation.applies(bundlePath: "/Users/someone/Downloads/股票提醒.app"))
    }
}
