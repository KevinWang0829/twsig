import XCTest
@testable import DeskCore

final class UpdateServiceTests: XCTestCase {
    var fx: UpdateFixtures!
    var prefs: FilePrefs!
    var fetcher: CountingFetcher!
    var clock = Date(timeIntervalSince1970: 1_800_000_000)
    let bundle = URL(fileURLWithPath: "/Applications/Desk Test.app", isDirectory: true)

    override func setUpWithError() throws {
        fx = try UpdateFixtures()
        prefs = FilePrefs(file: fx.base.appendingPathComponent("prefs.json"))
        fetcher = CountingFetcher()
    }

    override func tearDown() { fx.remove() }

    var feedFile: URL { fx.base.appendingPathComponent("latest.json") }

    func plan(version: String = "0.2.0", target: URL? = nil, feed: Bool = true, blocked: String? = nil) -> UpdatePlan {
        UpdatePlan(version: version, standalone: true, feed: feed ? feedFile : nil, local: true, target: target,
                   blocked: blocked)
    }

    func service(_ plan: UpdatePlan) -> UpdateService {
        UpdateService(plan: plan, prefs: prefs, updater: fx.updater(version: plan.version, fetcher: fetcher),
                      now: { self.clock })
    }

    var record: UpdateRecord? { prefs.get(UpdateService.prefsKey, UpdateRecord.self) }

    func reply(latest: String? = nil, state: String = "idle", problems: [String] = [], canUpdate: Bool = false,
               version: String = "0.2.0") -> UpdateReply {
        UpdateReply(version: version, standalone: true, canUpdate: canUpdate, latest: latest, state: state,
                    problems: problems)
    }

    // MARK: - Where a process may check and what it may replace

    func resolve(_ env: [String: String], dry: Bool, standalone: Bool = true, translocated: Bool = false,
                 tool: Bool = false, writable: Bool = true) -> UpdatePlan {
        UpdatePlan.resolve(env: env, dry: dry, standalone: standalone, translocated: translocated, bundle: bundle,
                           version: "0.2.0", tool: tool, writable: { _ in writable })
    }

    func testTheDownloadedAppChecksTheRealFeedAndReplacesItself() {
        var asked: [String] = []
        let plan = UpdatePlan.resolve(env: [:], dry: false, standalone: true, translocated: false, bundle: bundle,
                                      version: "0.2.0", writable: { asked.append($0.path); return true })
        XCTAssertEqual(plan, UpdatePlan(version: "0.2.0", standalone: true, feed: UpdateFeed.url, local: false,
                                        target: bundle))
        XCTAssertEqual(asked, ["/Applications"])
    }

    func testAnAppInAFolderThatCannotBeWrittenChecksButCannotInstall() {
        XCTAssertEqual(resolve([:], dry: false, writable: false),
                       UpdatePlan(version: "0.2.0", standalone: true, feed: UpdateFeed.url, local: false, target: nil,
                                  blocked: Texts.updateNotWritable))
    }

    func testTheDevelopmentBuildAndATranslocatedCopyNeverCheck() {
        XCTAssertEqual(resolve([:], dry: false, standalone: false), UpdatePlan(version: "0.2.0", standalone: false))
        XCTAssertEqual(resolve([:], dry: false, translocated: true), UpdatePlan(version: "0.2.0", standalone: true))
    }

    func testOutsideDryModeTheVariablesAreIgnored() {
        let env = ["TWSIG_DESK_UPDATE_FEED": "/tmp/latest.json", "TWSIG_DESK_UPDATE_BUNDLE": "/tmp/Other.app",
                   "TWSIG_DESK_UPDATE_REAL": "1", "TWSIG_DESK_UPDATE_VERSION": "0.0.1"]
        XCTAssertEqual(resolve(env, dry: false), resolve([:], dry: false))
        XCTAssertEqual(resolve(env, dry: false, tool: true), resolve([:], dry: false))
        XCTAssertEqual(resolve(env, dry: false, standalone: false), UpdatePlan(version: "0.2.0", standalone: false))
    }

    func testDryModeNeverChecksWithoutAFeedFile() {
        XCTAssertEqual(resolve([:], dry: true), UpdatePlan(version: "0.2.0", standalone: true))
        XCTAssertEqual(resolve(["TWSIG_DESK_UPDATE_FEED": ""], dry: true), UpdatePlan(version: "0.2.0", standalone: true))
        // the real feed is for the tool only
        XCTAssertNil(resolve(["TWSIG_DESK_UPDATE_REAL": "1"], dry: true).feed)
        XCTAssertEqual(resolve(["TWSIG_DESK_UPDATE_REAL": "1"], dry: true, tool: true).feed, UpdateFeed.url)
        XCTAssertFalse(resolve(["TWSIG_DESK_UPDATE_REAL": "1"], dry: true, tool: true).local)
        XCTAssertNil(resolve(["TWSIG_DESK_UPDATE_REAL": "yes"], dry: true, tool: true).feed)
    }

    func testDryModeReadsItsFeedFileItsBundleAndItsVersion() {
        let path = resolve(["TWSIG_DESK_UPDATE_FEED": "/tmp/u/latest.json"], dry: true, standalone: false)
        XCTAssertEqual(path.feed, URL(fileURLWithPath: "/tmp/u/latest.json"))
        XCTAssertTrue(path.local)
        XCTAssertNil(path.target)
        let url = resolve(["TWSIG_DESK_UPDATE_FEED": "file:///tmp/u/latest.json", "TWSIG_DESK_UPDATE_REAL": "1",
                           "TWSIG_DESK_UPDATE_BUNDLE": "/tmp/u/Old.app", "TWSIG_DESK_UPDATE_VERSION": "0.1.0"],
                          dry: true, tool: true)
        XCTAssertEqual(url.feed?.path, "/tmp/u/latest.json")
        XCTAssertTrue(url.local)
        XCTAssertEqual(url.target?.path, "/tmp/u/Old.app")
        XCTAssertEqual(url.version, "0.1.0")
        XCTAssertNil(url.blocked)
        // the running bundle is never the target in dry mode, writable or not
        XCTAssertNil(resolve(["TWSIG_DESK_UPDATE_FEED": "/tmp/u/latest.json"], dry: true).target)
        XCTAssertEqual(resolve(["TWSIG_DESK_UPDATE_VERSION": "new"], dry: true).version, "0.2.0")
    }

    // MARK: - The check

    func testNothingKnownIsIdleWithoutAVersion() {
        let reply = service(plan()).get()
        XCTAssertEqual(reply, self.reply())
        XCTAssertTrue(reply.object["latest"] is NSNull)
        XCTAssertEqual(reply.jsonLine(), "{\"canUpdate\":false,\"latest\":null,\"problems\":[],\"standalone\":true,"
            + "\"state\":\"idle\",\"version\":\"0.2.0\"}")
        XCTAssertEqual(fetcher.feeds, 0)
    }

    func testACheckFindsTheNewerVersionAndRemembersIt() throws {
        try fx.feed(ReleaseInfo(version: "0.3.0", asset: URL(fileURLWithPath: "/tmp/a.zip"), size: 9))
        let service = self.service(plan())
        var states: [String] = []
        service.onChange = { states.append(service.get().state) }
        XCTAssertEqual(service.check(), reply(latest: "0.3.0"))
        XCTAssertEqual(states, ["checking", "idle"])
        XCTAssertEqual(record, UpdateRecord(at: 1_800_000_000, latest: "0.3.0", problems: []))
        XCTAssertEqual(service.get().object["latest"] as? String, "0.3.0")
        // another instance (the next start) knows it without asking
        XCTAssertEqual(self.service(plan()).get(), reply(latest: "0.3.0"))
        XCTAssertEqual(fetcher.feeds, 1)
        // once the running app is that version, it is not a newer one
        XCTAssertEqual(self.service(plan(version: "0.3.0")).get(), reply(version: "0.3.0"))
    }

    func testAFeedThatIsNotNewerLeavesNothingToShow() throws {
        try fx.feed(ReleaseInfo(version: "0.2.0", asset: URL(fileURLWithPath: "/tmp/a.zip"), size: 9))
        XCTAssertEqual(service(plan()).check(), reply())
        XCTAssertEqual(record, UpdateRecord(at: 1_800_000_000, latest: nil, problems: []))
        XCTAssertEqual(service(plan(version: "0.10.0")).check(), reply(version: "0.10.0"))
    }

    func testAFailedCheckIsOnlyAProblemLineAndKeepsWhatWasKnown() throws {
        try fx.feed(ReleaseInfo(version: "0.3.0", asset: URL(fileURLWithPath: "/tmp/a.zip"), size: 9))
        let service = self.service(plan())
        service.check()
        try Data("not json".utf8).write(to: feedFile)
        clock += 100
        XCTAssertEqual(service.check(), reply(latest: "0.3.0", problems: ["check: " + Texts.updateFeedUnreadable]))
        XCTAssertEqual(record?.at, 1_800_000_100)
        try FileManager.default.removeItem(at: feedFile)
        let gone = service.check()
        XCTAssertEqual(gone.state, "idle")
        XCTAssertEqual(gone.latest, "0.3.0")
        XCTAssertEqual(gone.problems.first, "check: " + Texts.updateFetchFailed)
        XCTAssertTrue(gone.problems.allSatisfy { $0.hasPrefix("check: ") })
        // an answer clears the lines
        try fx.feed(ReleaseInfo(version: "0.3.0", asset: URL(fileURLWithPath: "/tmp/a.zip"), size: 9))
        XCTAssertEqual(service.check(), reply(latest: "0.3.0"))
    }

    func testTheAppsOwnCheckIsAtMostOnceADay() throws {
        try fx.feed(ReleaseInfo(version: "0.3.0", asset: URL(fileURLWithPath: "/tmp/a.zip"), size: 9))
        let service = self.service(plan())
        service.checkIfDue()
        XCTAssertEqual(fetcher.feeds, 1)
        clock += 23 * 3600 + 3599
        service.checkIfDue()
        self.service(plan()).checkIfDue()
        XCTAssertEqual(fetcher.feeds, 1)
        clock += 1
        service.checkIfDue()
        XCTAssertEqual(fetcher.feeds, 2)
        XCTAssertEqual(record?.at, 1_800_000_000 + 24 * 3600)
        // a check that got no answer counts too
        try FileManager.default.removeItem(at: feedFile)
        clock += 24 * 3600
        service.checkIfDue()
        service.checkIfDue()
        XCTAssertEqual(fetcher.feeds, 3)
        // the page's own check is not held back
        service.check()
        XCTAssertEqual(fetcher.feeds, 4)
        // a stored time in the future (the clock was set back) does not stop the checks for good
        clock -= 30 * 24 * 3600
        service.checkIfDue()
        XCTAssertEqual(fetcher.feeds, 5)
    }

    func testChecksStayADayApartEvenWhenTheAnswerCannotBeStored() throws {
        final class NoPrefs: Prefs {
            func data(_ key: String) -> Data? { nil }
            func set(_ data: Data?, _ key: String) {}
        }
        try fx.feed(ReleaseInfo(version: "0.3.0", asset: URL(fileURLWithPath: "/tmp/a.zip"), size: 9))
        let service = UpdateService(plan: plan(), prefs: NoPrefs(), updater: fx.updater(fetcher: fetcher),
                                    now: { self.clock })
        // each change makes the page ask again, and each asking may start a check: never a loop
        service.onChange = { service.checkIfDue() }
        service.checkIfDue()
        service.checkIfDue()
        XCTAssertEqual(fetcher.feeds, 1)
        clock += 24 * 3600
        service.checkIfDue()
        XCTAssertEqual(fetcher.feeds, 2)
    }

    func testAProcessWithoutAFeedNeverChecksAndShowsNothingStored() throws {
        try fx.feed(ReleaseInfo(version: "0.3.0", asset: URL(fileURLWithPath: "/tmp/a.zip"), size: 9))
        prefs.put(UpdateRecord(at: 1, latest: "0.9.0", problems: ["x"]), UpdateService.prefsKey)
        let service = self.service(plan(feed: false))
        var changes = 0
        service.onChange = { changes += 1 }
        service.checkIfDue()
        XCTAssertEqual(service.check(), reply())
        XCTAssertEqual(service.install(), .reply(reply(problems: ["install: " + Texts.updateUnavailable])))
        XCTAssertEqual(service.get(), reply())
        XCTAssertEqual(fetcher.feeds, 0)
        XCTAssertEqual(changes, 0)
        XCTAssertEqual(record, UpdateRecord(at: 1, latest: "0.9.0", problems: ["x"]))
    }

    func testOnlyOneCheckWorksAtATime() throws {
        try fx.feed(ReleaseInfo(version: "0.3.0", asset: URL(fileURLWithPath: "/tmp/a.zip"), size: 9))
        let service = self.service(plan())
        var inside: [UpdateReply] = []
        fetcher.onFeed = {
            // while the feed is being read: the state is said, and a second check or an install answers at once
            inside.append(service.get())
            inside.append(service.check())
            if case .reply(let reply) = service.install() { inside.append(reply) }
        }
        XCTAssertEqual(service.check(), reply(latest: "0.3.0"))
        XCTAssertEqual(inside, [reply(state: "checking"), reply(state: "checking"),
                                reply(state: "checking", problems: ["install: " + Texts.updateUnavailable])])
        XCTAssertEqual(fetcher.feeds, 1)
    }

    // MARK: - The install

    func testInstallIsNotAvailableWithoutATarget() throws {
        try fx.feed(ReleaseInfo(version: "0.3.0", asset: URL(fileURLWithPath: "/tmp/a.zip"), size: 9))
        let service = self.service(plan())
        service.check()
        XCTAssertEqual(service.install(), .reply(reply(latest: "0.3.0", problems: ["install: " + Texts.updateUnavailable])))
        // nothing failed: the line is this answer's only
        XCTAssertEqual(service.get(), reply(latest: "0.3.0"))
        XCTAssertEqual(fetcher.downloads, 0)
    }

    func testANewerVersionThatCannotBeInstalledSaysWhy() throws {
        try fx.feed(ReleaseInfo(version: "0.3.0", asset: URL(fileURLWithPath: "/tmp/a.zip"), size: 9))
        let service = self.service(plan(blocked: Texts.updateNotWritable))
        // nothing newer known: nothing to say
        XCTAssertEqual(service.get(), reply())
        let line = "install: " + Texts.updateNotWritable
        XCTAssertEqual(service.check(), reply(latest: "0.3.0", problems: [line]))
        XCTAssertEqual(service.install(), .reply(reply(latest: "0.3.0", problems: [line])))
        XCTAssertEqual(fetcher.downloads, 0)
    }

    func testInstallPutsTheReleaseInPlaceAndAnswersItsVersion() throws {
        let apps = try fx.folder("Applications")
        let target = try fx.bundle(in: apps, version: "0.2.0", mark: "old")
        try fx.feed(try fx.release(version: "0.3.0"))
        let service = self.service(plan(target: target))
        XCTAssertEqual(service.check(), reply(latest: "0.3.0", canUpdate: true))
        var states: [String] = []
        service.onChange = { states.append(service.get().state) }
        clock += 60
        XCTAssertEqual(service.install(), .installed("0.3.0"))
        XCTAssertEqual(InstallOutcome.installed("0.3.0").object as? [String: String], ["installed": "0.3.0"])
        XCTAssertEqual(states, ["downloading", "downloading", "installing", "idle"])
        XCTAssertEqual(fx.mark(target), "new")
        XCTAssertEqual(fx.names(apps), [UpdateFixtures.appName])
        // the feed was read again for the install; nothing newer is left to show
        XCTAssertEqual(fetcher.feeds, 2)
        XCTAssertEqual(fetcher.downloads, 1)
        XCTAssertEqual(record, UpdateRecord(at: 1_800_000_060, latest: nil, problems: []))
        XCTAssertEqual(service.get(), reply(canUpdate: true))
    }

    func testAnInstallThatStopsIsFailedWithItsLinesUntilTheNextOne() throws {
        let apps = try fx.folder("Applications")
        let target = try fx.bundle(in: apps, version: "0.2.0", mark: "old")
        var release = try fx.release(version: "0.3.0")
        let good = release
        release.sha256 = String(repeating: "0", count: 64)
        try fx.feed(release)
        let service = self.service(plan(target: target))
        let failed = reply(latest: "0.3.0", state: "failed", problems: ["install: " + Texts.updateDigestMismatch],
                           canUpdate: true)
        XCTAssertEqual(service.install(), .reply(failed))
        XCTAssertEqual(service.get(), failed)
        XCTAssertEqual(fx.mark(target), "old")
        XCTAssertEqual(fx.names(apps), [UpdateFixtures.appName])
        // a check in between leaves the lines where they are
        XCTAssertEqual(service.check(), failed)
        // the feed itself unreadable at the install: both kinds of line
        try Data("{".utf8).write(to: feedFile)
        let unread = service.install()
        XCTAssertEqual(unread, .reply(reply(latest: "0.3.0", state: "failed",
                                            problems: ["check: " + Texts.updateFeedUnreadable,
                                                       "install: " + Texts.updateFeedUnreadable], canUpdate: true)))
        try fx.feed(good)
        var states: [String] = []
        service.onChange = { states.append(service.get().state) }
        XCTAssertEqual(service.install(), .installed("0.3.0"))
        XCTAssertEqual(states.first, "downloading")
        XCTAssertEqual(service.get(), reply(canUpdate: true))
        XCTAssertEqual(fx.mark(target), "new")
    }

    func testAHeldRunLockFailsTheInstallAndLeavesTheApp() throws {
        let apps = try fx.folder("Applications")
        let target = try fx.bundle(in: apps, version: "0.2.0", mark: "old")
        try fx.feed(try fx.release(version: "0.3.0"))
        let service = self.service(plan(target: target))
        let unlock = fx.holdLock()
        XCTAssertEqual(service.install(), .reply(reply(latest: "0.3.0", state: "failed",
                                                       problems: ["install: " + Texts.updateBusy], canUpdate: true)))
        XCTAssertEqual(fx.mark(target), "old")
        unlock()
        XCTAssertEqual(service.install(), .installed("0.3.0"))
    }

    func testAFeedThatIsNoLongerNewerInstallsNothingAndFailsNothing() throws {
        let apps = try fx.folder("Applications")
        let target = try fx.bundle(in: apps, version: "0.2.0", mark: "old")
        prefs.put(UpdateRecord(at: 1, latest: "0.3.0", problems: []), UpdateService.prefsKey)
        try fx.feed(try fx.release(version: "0.2.0"))
        let service = self.service(plan(target: target))
        XCTAssertEqual(service.get(), reply(latest: "0.3.0", canUpdate: true))
        XCTAssertEqual(service.install(), .reply(reply(canUpdate: true)))
        XCTAssertEqual(fetcher.downloads, 0)
        XCTAssertEqual(fx.mark(target), "old")
    }

    func testTheRunningVersionStandsInForTheIdentity() throws {
        // dry mode's TWSIG_DESK_UPDATE_VERSION: a build that is already the feed's version can still be tried
        let apps = try fx.folder("Applications")
        let target = try fx.bundle(in: apps, version: "0.3.0", mark: "old")
        try fx.feed(try fx.release(version: "0.3.0"))
        XCTAssertEqual(service(plan(version: "0.3.0", target: target)).install(),
                       .reply(reply(canUpdate: true, version: "0.3.0")))
        XCTAssertEqual(service(plan(version: "0.2.9", target: target)).install(), .installed("0.3.0"))
        XCTAssertEqual(fx.mark(target), "new")
    }
}
