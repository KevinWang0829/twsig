import XCTest
@testable import DeskCore

final class UpdaterTests: XCTestCase {
    var fx: UpdateFixtures!
    let fm = FileManager.default

    override func setUpWithError() throws { fx = try UpdateFixtures() }
    override func tearDown() { fx.remove() }

    func lines<T>(_ result: Result<T, UpdateFailure>) -> [String]? {
        if case .failure(let failure) = result { return failure.lines }
        return nil
    }

    // MARK: - Versions

    func testVersionsAreComparedAsNumbers() {
        XCTAssertEqual(VersionOrder.parts("0.10.0") ?? [], [0, 10, 0])
        XCTAssertTrue(VersionOrder.newer("0.10.0", than: "0.9.9"))
        XCTAssertFalse(VersionOrder.newer("0.9.9", than: "0.10.0"))
        XCTAssertTrue(VersionOrder.newer("0.3.0", than: "0.2.0"))
        XCTAssertTrue(VersionOrder.newer("1.0", than: "0.99.99"))
        XCTAssertTrue(VersionOrder.newer("0.3.0.1", than: "0.3.0"))
        XCTAssertFalse(VersionOrder.newer("0.3.0", than: "0.3.0"))
        XCTAssertFalse(VersionOrder.newer("0.3", than: "0.3.0"))
        XCTAssertFalse(VersionOrder.newer("0.3.0", than: "0.3"))
    }

    func testWhatDoesNotParseIsNeverNewer() {
        for bad in ["", "v0.3.0", "0.3.0-beta", "0..1", ".1", "1.", "1.2.3.4.5", "1,2", "9999999.0", "１.0", " 1.0",
                    "latest", "-1.0"] {
            XCTAssertNil(VersionOrder.parts(bad), bad)
            XCTAssertFalse(VersionOrder.newer(bad, than: "0.0.1"), bad)
            XCTAssertFalse(VersionOrder.newer("9.9.9", than: bad), bad)
        }
    }

    // MARK: - Hosts

    func testOnlyTheFourHostsOverHttpsAreAllowed() {
        for good in ["https://github.com/KevinWang0829/twsig/releases/download/v0.3.0/twsig-desk-0.3.0-arm64.zip",
                     "https://api.github.com/repos/KevinWang0829/twsig/releases/latest",
                     "https://objects.githubusercontent.com/x", "https://release-assets.githubusercontent.com/x?a=b",
                     "https://GitHub.com/x", "https://github.com:443/x"] {
            XCTAssertTrue(UpdateFeed.allowed(URL(string: good)!), good)
        }
        for bad in ["http://github.com/x", "https://github.com.evil.example/x", "https://evil.example/github.com",
                    "https://raw.githubusercontent.com/x", "https://codeload.github.com/x",
                    "https://user@github.com/x", "https://user:pass@github.com/x", "https://github.com:8443/x",
                    "ftp://github.com/x", "https://githubusercontent.com/x", "file:///tmp/x.zip", "x.zip",
                    "https://127.0.0.1/x"] {
            XCTAssertFalse(UpdateFeed.allowed(URL(string: bad)!), bad)
        }
        XCTAssertEqual(UpdateFeed.url.absoluteString, "https://api.github.com/repos/KevinWang0829/twsig/releases/latest")
        XCTAssertTrue(UpdateFeed.allowed(UpdateFeed.url))
        XCTAssertEqual(UpdateFeed.hosts.count, 4)
    }

    func testFileAddressesOnlyForALocalFeed() {
        let file = URL(fileURLWithPath: "/tmp/x.zip")
        XCTAssertFalse(UpdateFeed.allowed(file))
        XCTAssertTrue(UpdateFeed.allowed(file, local: true))
        XCTAssertFalse(UpdateFeed.allowed(URL(string: "http://github.com/x")!, local: true))
        XCTAssertTrue(UpdateFeed.allowed(URL(string: "https://github.com/x")!, local: true))
    }

    // MARK: - The feed

    let hex = String(repeating: "ab", count: 32)
    var address: String { "https://github.com/KevinWang0829/twsig/releases/download/v0.3.0/twsig-desk-0.3.0-arm64.zip" }

    func feed(tag: Any = "v0.3.0", draft: Any = false, prerelease: Any = false, name: String = "twsig-desk-0.3.0-arm64.zip",
              url: Any? = nil, size: Any = 1234, digest: Any? = nil) -> Data {
        var asset: [String: Any] = ["name": name, "browser_download_url": url ?? address, "size": size]
        if let digest = digest { asset["digest"] = digest }
        let object: [String: Any] = ["tag_name": tag, "draft": draft, "prerelease": prerelease,
                                     "assets": [["name": "Source code.zip", "size": 9], asset]]
        return try! JSONSerialization.data(withJSONObject: object)
    }

    func testTheFeedGivesTheVersionTheFileItsSizeAndItsDigest() throws {
        let release = try UpdateFeed.parse(feed(digest: "sha256:" + hex.uppercased())).get()
        XCTAssertEqual(release, ReleaseInfo(version: "0.3.0", asset: URL(string: address)!, size: 1234, sha256: hex))
        XCTAssertEqual(try UpdateFeed.parse(feed(tag: "0.3.0")).get().version, "0.3.0")
        XCTAssertNil(try UpdateFeed.parse(feed()).get().sha256)
        XCTAssertNil(try UpdateFeed.parse(feed(digest: NSNull())).get().sha256)
        XCTAssertEqual(UpdateFeed.assetName("0.3.0"), "twsig-desk-0.3.0-arm64.zip")
    }

    func testADraftOrAPrereleaseIsNoUpdate() {
        XCTAssertEqual(lines(UpdateFeed.parse(feed(draft: true))), [Texts.updateNotRelease])
        XCTAssertEqual(lines(UpdateFeed.parse(feed(prerelease: true))), [Texts.updateNotRelease])
    }

    func testAReleaseWithoutThisAppsFileIsNoUpdate() {
        let wanted = "twsig-desk-0.3.0-arm64.zip"
        for name in ["twsig-desk-0.3.0-x86_64.zip", "twsig-desk-0.2.0-arm64.zip", "TWSIG-desk-0.3.0-arm64.zip",
                     "twsig-desk-0.3.0-arm64.zip.sha256"] {
            XCTAssertEqual(lines(UpdateFeed.parse(feed(name: name))), [Texts.updateNoAsset(wanted)], name)
        }
        let none = try! JSONSerialization.data(withJSONObject: ["tag_name": "v0.3.0", "assets": []])
        XCTAssertEqual(lines(UpdateFeed.parse(none)), [Texts.updateNoAsset(wanted)])
        let missing = try! JSONSerialization.data(withJSONObject: ["tag_name": "v0.3.0"])
        XCTAssertEqual(lines(UpdateFeed.parse(missing)), [Texts.updateNoAsset(wanted)])
    }

    func testWhatCannotBeReadIsNoUpdateAndNeverACrash() {
        for raw in ["", "not json", "[]", "\"v0.3.0\"", "{}", "{\"tag_name\": 3}", "{\"message\": \"Not Found\"}",
                    "{\"tag_name\": \"v0.3.0\", \"assets\": \"none\"", "null"] {
            XCTAssertEqual(lines(UpdateFeed.parse(Data(raw.utf8))), [Texts.updateFeedUnreadable], raw)
        }
        for tag in ["latest", "v", "release-0.3.0", "v0.3.0-rc1", "../../x"] {
            XCTAssertEqual(lines(UpdateFeed.parse(feed(tag: tag))), [Texts.updateFeedUnreadable], tag)
        }
        for size in [0, -5, 1.5, true, "1234", UpdateFeed.maxSize + 1, NSNull()] as [Any] {
            XCTAssertEqual(lines(UpdateFeed.parse(feed(size: size))), [Texts.updateFeedUnreadable], "\(size)")
        }
        XCTAssertEqual(lines(UpdateFeed.parse(feed(url: 3))), [Texts.updateFeedUnreadable])
    }

    func testADigestThatCannotBeReadIsNotAMissingOne() {
        for digest in ["sha512:" + hex, "sha256:" + hex.dropLast(), "sha256:" + String(repeating: "zz", count: 32),
                       hex, "", 7] as [Any] {
            XCTAssertEqual(lines(UpdateFeed.parse(feed(digest: digest))), [Texts.updateFeedUnreadable], "\(digest)")
        }
    }

    func testAnAddressOutsideTheHostsIsRefused() {
        for url in ["https://evil.example/twsig-desk-0.3.0-arm64.zip", "http://github.com/x.zip",
                    "file:///tmp/twsig-desk-0.3.0-arm64.zip"] {
            XCTAssertEqual(lines(UpdateFeed.parse(feed(url: url))), [Texts.updateBadAddress], url)
        }
        let local = try? UpdateFeed.parse(feed(url: "file:///tmp/twsig-desk-0.3.0-arm64.zip"), local: true).get()
        XCTAssertEqual(local?.asset, URL(string: "file:///tmp/twsig-desk-0.3.0-arm64.zip"))
        XCTAssertEqual(lines(UpdateFeed.parse(feed(url: "https://evil.example/x.zip"), local: true)),
                       [Texts.updateBadAddress])
    }

    func testTheFeedIsReadFromAFile() throws {
        let release = ReleaseInfo(version: "0.3.0", asset: URL(fileURLWithPath: "/tmp/a.zip"), size: 5, sha256: hex)
        let file = try fx.feed(release)
        let updater = fx.updater()
        XCTAssertEqual(try updater.latest(feed: file, local: true).get(), release)
        // the same file is not a feed outside dry mode, and its file address is not an asset
        XCTAssertEqual(lines(updater.latest(feed: file, local: false)), [Texts.updateBadAddress])
        let missing = fx.base.appendingPathComponent("none.json")
        XCTAssertEqual(lines(updater.latest(feed: missing, local: true))?.first, Texts.updateFetchFailed)
        XCTAssertEqual(lines(updater.latest(feed: URL(string: "https://evil.example/latest")!, local: true)),
                       [Texts.updateBadAddress])
    }

    func testTheFileFetcherReadsOnlyFiles() throws {
        let from = fx.base.appendingPathComponent("a.bin")
        try Data("12345".utf8).write(to: from)
        let fetcher = FileFetcher()
        XCTAssertEqual(try fetcher.feed(from), Data("12345".utf8))
        let to = fx.base.appendingPathComponent("b.bin")
        try fetcher.download(from, to: to, limit: 5)
        XCTAssertEqual(try Data(contentsOf: to), Data("12345".utf8))
        let over = fx.base.appendingPathComponent("c.bin")
        XCTAssertThrowsError(try fetcher.download(from, to: over, limit: 4))
        XCTAssertFalse(fm.fileExists(atPath: over.path))
        XCTAssertThrowsError(try fetcher.feed(URL(string: "https://github.com/x")!))
        XCTAssertThrowsError(try fetcher.download(URL(string: "https://github.com/x")!, to: over, limit: 9))
        XCTAssertThrowsError(try fetcher.download(fx.base.appendingPathComponent("none"), to: over, limit: 9))
    }

    // MARK: - The downloaded file

    func testTheFileMustHaveTheFeedsSizeAndDigest() throws {
        let file = fx.base.appendingPathComponent("a.zip")
        try Data("release".utf8).write(to: file)
        let good = try fx.release(version: "0.3.0", file: file)
        let updater = fx.updater()
        XCTAssertEqual(good.sha256?.count, 64)
        XCTAssertEqual(updater.verify(file, good), [])
        var noDigest = good
        noDigest.sha256 = nil
        XCTAssertEqual(updater.verify(file, noDigest), [])
        var size = good
        size.size += 1
        XCTAssertEqual(updater.verify(file, size), [Texts.updateSizeMismatch])
        var digest = good
        digest.sha256 = String(repeating: "0", count: 64)
        XCTAssertEqual(updater.verify(file, digest), [Texts.updateDigestMismatch])
        // the same size with other bytes
        try Data("RELEASE".utf8).write(to: file)
        XCTAssertEqual(updater.verify(file, good), [Texts.updateDigestMismatch])
        XCTAssertEqual(updater.verify(fx.base.appendingPathComponent("none.zip"), good), [Texts.updateSizeMismatch])
        XCTAssertEqual(updater.verify(fx.base, good), [Texts.updateSizeMismatch])
    }

    func testUnpackingIsDittoAndItsFailureIsSaid() throws {
        let runner = FakeRunner()
        let updater = fx.updater(runner: runner)
        let zip = fx.base.appendingPathComponent("a.zip"), out = fx.base.appendingPathComponent("out")
        XCTAssertEqual(updater.unpack(zip, into: out), [])
        XCTAssertEqual(runner.calls, [FakeRunner.Call(executable: "/usr/bin/ditto",
                                                      arguments: ["-x", "-k", zip.path, out.path], cwd: nil)])
        runner.enqueue(status: 1, stderr: "ditto: not a zip\nmore\n")
        XCTAssertEqual(updater.unpack(zip, into: out), [Texts.updateUnpackFailed, "ditto: not a zip", "more"])
        runner.enqueueFailure(StartFailure())
        XCTAssertEqual(updater.unpack(zip, into: out).first, Texts.updateUnpackFailed)
    }

    // MARK: - The unpacked bundle

    func release(_ version: String = "0.3.0") -> ReleaseInfo {
        ReleaseInfo(version: version, asset: URL(fileURLWithPath: "/tmp/a.zip"), size: 1)
    }

    func testTheUnpackedBundleIsAccepted() throws {
        let folder = try fx.folder("unpacked")
        let bundle = try fx.bundle(in: folder, version: "0.3.0", mark: "new")
        XCTAssertEqual(try fx.updater().validate(folder, release()).get().path, bundle.path)
    }

    func testNotExactlyOneAppAtTheTopIsRefused() throws {
        let updater = fx.updater()
        let empty = try fx.folder("empty")
        XCTAssertEqual(lines(updater.validate(empty, release())), [Texts.updateBundleCount])
        let two = try fx.folder("two")
        try fx.bundle(in: two, name: "A.app", version: "0.3.0", mark: "a")
        try fx.bundle(in: two, name: "B.app", version: "0.3.0", mark: "b")
        XCTAssertEqual(lines(updater.validate(two, release())), [Texts.updateBundleCount])
        let extra = try fx.folder("extra")
        try fx.bundle(in: extra, version: "0.3.0", mark: "a")
        try Data("x".utf8).write(to: extra.appendingPathComponent("install.sh"))
        XCTAssertEqual(lines(updater.validate(extra, release())), [Texts.updateBundleCount])
        let other = try fx.folder("other")
        try fx.bundle(in: other, name: "Desk.bundle", version: "0.3.0", mark: "a")
        XCTAssertEqual(lines(updater.validate(other, release())), [Texts.updateBundleCount])
        // a link named like an app is not a bundle
        let real = try fx.bundle(in: try fx.folder("elsewhere"), version: "0.3.0", mark: "a")
        let linked = try fx.folder("linked")
        try fm.createSymbolicLink(at: linked.appendingPathComponent("Desk Test.app"), withDestinationURL: real)
        XCTAssertEqual(lines(updater.validate(linked, release())), [Texts.updateBundleCount])
        let file = try fx.folder("file")
        try Data("x".utf8).write(to: file.appendingPathComponent("Desk Test.app"))
        XCTAssertEqual(lines(updater.validate(file, release())), [Texts.updateBundleCount])
    }

    func testAnotherAppIsRefused() throws {
        let folder = try fx.folder("unpacked")
        try fx.bundle(in: folder, id: "com.example.other", version: "0.3.0", mark: "new")
        XCTAssertEqual(lines(fx.updater().validate(folder, release())), [Texts.updateWrongApp])
    }

    func testAVersionThatIsNotTheFeedsOrNotNewerIsRefused() throws {
        let folder = try fx.folder("unpacked")
        try fx.bundle(in: folder, version: "0.3.0", mark: "new")
        // the feed said 0.4.0
        XCTAssertEqual(lines(fx.updater().validate(folder, release("0.4.0"))), [Texts.updateWrongVersion])
        // the running app is already that version, or a later one
        XCTAssertEqual(lines(fx.updater(version: "0.3.0").validate(folder, release())), [Texts.updateWrongVersion])
        XCTAssertEqual(lines(fx.updater(version: "0.10.0").validate(folder, release())), [Texts.updateWrongVersion])
        XCTAssertNotNil(try? fx.updater(version: "0.2.9").validate(folder, release()).get())
    }

    func testABundleWithoutItsExecutableOrItsPayloadIsRefused() throws {
        let updater = fx.updater()
        let noDesk = try fx.folder("no-desk")
        try fx.bundle(in: noDesk, version: "0.3.0", mark: "new", desk: false)
        XCTAssertEqual(lines(updater.validate(noDesk, release())), [Texts.updateIncomplete])
        let noPayload = try fx.folder("no-payload")
        try fx.bundle(in: noPayload, version: "0.3.0", mark: "new", payload: false)
        XCTAssertEqual(lines(updater.validate(noPayload, release())), [Texts.updateIncomplete])
        let noInfo = try fx.folder("no-info")
        try fx.bundle(in: noInfo, version: "0.3.0", mark: "new", info: false)
        XCTAssertEqual(lines(updater.validate(noInfo, release())), [Texts.updateIncomplete])
        let plain = try fx.folder("plain")
        let bundle = try fx.bundle(in: plain, version: "0.3.0", mark: "new")
        try fm.setAttributes([.posixPermissions: 0o644], ofItemAtPath: bundle.appendingPathComponent("Contents/MacOS/Desk").path)
        XCTAssertEqual(lines(updater.validate(plain, release())), [Texts.updateIncomplete])
    }

    // MARK: - The swap

    func testTheSwapPutsTheNewBundleInPlaceAndDeletesTheOldOne() throws {
        let apps = try fx.folder("Applications")
        let target = try fx.bundle(in: apps, version: "0.2.0", mark: "old")
        let new = try fx.bundle(in: try fx.folder("unpacked"), name: "Other Name.app", version: "0.3.0", mark: "new")
        XCTAssertEqual(fx.updater().swap(new: new, target: target), [])
        XCTAssertEqual(fx.mark(target), "new")
        XCTAssertEqual(fx.names(apps), [UpdateFixtures.appName])
        XCTAssertFalse(fm.fileExists(atPath: new.path))
    }

    func testWhatAnEarlierInstallLeftIsRemoved() throws {
        let apps = try fx.folder("Applications")
        let target = try fx.bundle(in: apps, version: "0.2.0", mark: "old")
        try fx.bundle(in: apps, name: ".Desk Test.app.incoming", version: "0.2.5", mark: "stale")
        try fx.bundle(in: apps, name: ".Desk Test.app.outgoing", version: "0.1.0", mark: "older")
        let new = try fx.bundle(in: try fx.folder("unpacked"), version: "0.3.0", mark: "new")
        XCTAssertEqual(fx.updater().swap(new: new, target: target), [])
        XCTAssertEqual(fx.mark(target), "new")
        XCTAssertEqual(fx.names(apps), [UpdateFixtures.appName])
    }

    func testAHeldRunLockStopsTheSwap() throws {
        let apps = try fx.folder("Applications")
        let target = try fx.bundle(in: apps, version: "0.2.0", mark: "old")
        let new = try fx.bundle(in: try fx.folder("unpacked"), version: "0.3.0", mark: "new")
        let release = fx.holdLock()
        XCTAssertEqual(fx.updater().swap(new: new, target: target), [Texts.updateBusy])
        XCTAssertEqual(fx.mark(target), "old")
        XCTAssertEqual(fx.mark(new), "new")
        XCTAssertEqual(fx.names(apps), [UpdateFixtures.appName])
        release()
        XCTAssertEqual(fx.updater().swap(new: new, target: target), [])
        XCTAssertEqual(fx.mark(target), "new")
    }

    func testAnUnopenableLockStopsTheSwap() throws {
        let apps = try fx.folder("Applications")
        let target = try fx.bundle(in: apps, version: "0.2.0", mark: "old")
        let new = try fx.bundle(in: try fx.folder("unpacked"), version: "0.3.0", mark: "new")
        // the lock's path is a folder
        try fm.createDirectory(at: fx.base.appendingPathComponent("run.lock"), withIntermediateDirectories: true)
        XCTAssertEqual(fx.updater().swap(new: new, target: target), ["run.lock"])
        XCTAssertEqual(fx.mark(target), "old")
    }

    /// An updater whose n-th rename (1: new -> incoming, 2: old aside, 3: new in place, 4: old back) fails.
    func failing(_ failed: Set<Int>, code: Int32 = EACCES) -> Updater {
        var updater = fx.updater()
        let real = UpdateFiles()
        var count = 0
        updater.files.rename = { from, to in
            count += 1
            if failed.contains(count) { throw UpdateFileError(from.path, code) }
            try real.rename(from, to)
        }
        return updater
    }

    func testAFailedMoveIntoPlacePutsTheOldBundleBack() throws {
        let apps = try fx.folder("Applications")
        let target = try fx.bundle(in: apps, version: "0.2.0", mark: "old")
        let new = try fx.bundle(in: try fx.folder("unpacked"), version: "0.3.0", mark: "new")
        let said = failing([3]).swap(new: new, target: target)
        XCTAssertEqual(said.first, Texts.updateSwapFailed)
        XCTAssertEqual(said.count, 2)
        XCTAssertEqual(fx.mark(target), "old")
        XCTAssertEqual(fx.names(apps), [UpdateFixtures.appName])
    }

    func testAFailedMoveAsideLeavesTheOldBundleWhereItIs() throws {
        let apps = try fx.folder("Applications")
        let target = try fx.bundle(in: apps, version: "0.2.0", mark: "old")
        let new = try fx.bundle(in: try fx.folder("unpacked"), version: "0.3.0", mark: "new")
        XCTAssertEqual(failing([2]).swap(new: new, target: target).first, Texts.updateSwapFailed)
        XCTAssertEqual(fx.mark(target), "old")
        XCTAssertEqual(fx.names(apps), [UpdateFixtures.appName])
        XCTAssertEqual(failing([1]).swap(new: new, target: target).first, Texts.updateSwapFailed)
        XCTAssertEqual(fx.mark(target), "old")
        XCTAssertEqual(fx.names(apps), [UpdateFixtures.appName])
    }

    func testAnOldBundleThatCannotBePutBackIsSaidWithItsPlace() throws {
        let apps = try fx.folder("Applications")
        let target = try fx.bundle(in: apps, version: "0.2.0", mark: "old")
        let new = try fx.bundle(in: try fx.folder("unpacked"), version: "0.3.0", mark: "new")
        let aside = apps.appendingPathComponent(".Desk Test.app.outgoing")
        XCTAssertEqual(failing([3, 4]).swap(new: new, target: target),
                       [Texts.updateStranded(aside.path)])
        XCTAssertEqual(fx.mark(aside), "old")
        XCTAssertFalse(fm.fileExists(atPath: target.path))
    }

    func testFromAnotherVolumeTheNewBundleIsCopiedNextToTheOldOneFirst() throws {
        let apps = try fx.folder("Applications")
        let target = try fx.bundle(in: apps, version: "0.2.0", mark: "old")
        let new = try fx.bundle(in: try fx.folder("unpacked"), version: "0.3.0", mark: "new")
        var updater = fx.updater()
        let real = UpdateFiles()
        var renames: [[String]] = [], copies: [[String]] = []
        updater.files.rename = { from, to in
            renames.append([from.lastPathComponent, to.lastPathComponent])
            if renames.count == 1 { throw UpdateFileError(from.path, EXDEV) }
            try real.rename(from, to)
        }
        updater.files.copy = { from, to in
            copies.append([from.lastPathComponent, to.lastPathComponent])
            try real.copy(from, to)
        }
        XCTAssertEqual(updater.swap(new: new, target: target), [])
        XCTAssertEqual(copies, [[UpdateFixtures.appName, ".Desk Test.app.incoming"]])
        XCTAssertEqual(renames.dropFirst().map { $0 }, [[UpdateFixtures.appName, ".Desk Test.app.outgoing"],
                                                       [".Desk Test.app.incoming", UpdateFixtures.appName]])
        XCTAssertEqual(fx.mark(target), "new")
        XCTAssertEqual(fx.names(apps), [UpdateFixtures.appName])
        // the copy that fails leaves the old bundle alone
        let again = try fx.bundle(in: try fx.folder("unpacked-2"), version: "0.4.0", mark: "newer")
        renames = []
        updater.files.copy = { from, _ in throw UpdateFileError(from.path, ENOSPC) }
        XCTAssertEqual(updater.swap(new: again, target: target).first, Texts.updateSwapFailed)
        XCTAssertEqual(fx.mark(target), "new")
        XCTAssertEqual(fx.names(apps), [UpdateFixtures.appName])
    }

    // MARK: - The whole install

    func testInstallDownloadsChecksUnpacksAndSwaps() throws {
        let apps = try fx.folder("Applications")
        let target = try fx.bundle(in: apps, version: "0.2.0", mark: "old")
        try Data("keep".utf8).write(to: apps.appendingPathComponent("other.txt"))
        let release = try fx.release(version: "0.3.0")
        var phases: [UpdatePhase] = []
        XCTAssertEqual(fx.updater().install(release, target: target) { phases.append($0) }, [])
        XCTAssertEqual(phases, [.downloading, .installing])
        XCTAssertEqual(fx.mark(target), "new")
        let info = try PropertyListSerialization.propertyList(
            from: Data(contentsOf: target.appendingPathComponent("Contents/Info.plist")), format: nil) as? [String: Any]
        XCTAssertEqual(info?["CFBundleShortVersionString"] as? String, "0.3.0")
        XCTAssertEqual(access(target.appendingPathComponent("Contents/MacOS/Desk").path, X_OK), 0)
        // nothing is left next to the bundle, and the release file itself is still where it was
        XCTAssertEqual(fx.names(apps), [UpdateFixtures.appName, "other.txt"])
        XCTAssertTrue(fm.fileExists(atPath: release.asset.path))
    }

    func testInstallWithoutADigestChecksTheSizeOnly() throws {
        let apps = try fx.folder("Applications")
        let target = try fx.bundle(in: apps, version: "0.2.0", mark: "old")
        let release = try fx.release(version: "0.3.0", digest: false)
        XCTAssertNil(release.sha256)
        XCTAssertEqual(fx.updater().install(release, target: target), [])
        XCTAssertEqual(fx.mark(target), "new")
    }

    /// The install stops with `line`, the old bundle is as it was and nothing is left next to it.
    func assertStops(_ release: ReleaseInfo, _ line: String, updater: Updater? = nil, file: StaticString = #filePath,
                     line number: UInt = #line) throws {
        let apps = try fx.folder("Applications-\(UUID().uuidString)")
        let target = try fx.bundle(in: apps, version: "0.2.0", mark: "old")
        let said = (updater ?? fx.updater()).install(release, target: target)
        XCTAssertEqual(said.first, line, file: file, line: number)
        XCTAssertEqual(fx.mark(target), "old", file: file, line: number)
        XCTAssertEqual(fx.names(apps), [UpdateFixtures.appName], file: file, line: number)
    }

    func testAWrongSizeOrDigestStopsAndDeletesTheDownload() throws {
        var size = try fx.release(version: "0.3.0")
        size.size -= 1
        // the file fetcher itself refuses a file larger than the feed says
        try assertStops(size, Texts.updateFetchFailed)
        size.size += 2
        try assertStops(size, Texts.updateSizeMismatch)
        var digest = try fx.release(version: "0.3.0")
        digest.sha256 = String(repeating: "1", count: 64)
        try assertStops(digest, Texts.updateDigestMismatch)
    }

    func testAFileThatCannotBeFetchedOrUnpackedStops() throws {
        var gone = try fx.release(version: "0.3.0")
        gone.asset = fx.base.appendingPathComponent("gone.zip")
        try assertStops(gone, Texts.updateFetchFailed)
        let junk = fx.base.appendingPathComponent(UpdateFeed.assetName("0.3.0"))
        try Data("this is not a zip file".utf8).write(to: junk)
        try assertStops(try fx.release(version: "0.3.0", file: junk), Texts.updateUnpackFailed)
    }

    func testABundleWithTheWrongIdVersionOrContentsStops() throws {
        try assertStops(try fx.release(version: "0.3.0", id: "com.example.other"), Texts.updateWrongApp)
        try assertStops(try fx.release(version: "0.3.0", inside: "0.2.5"), Texts.updateWrongVersion)
        try assertStops(try fx.release(version: "0.3.0", inside: "0.4.0"), Texts.updateWrongVersion)
        try assertStops(try fx.release(version: "0.3.0", payload: false), Texts.updateIncomplete)
        try assertStops(try fx.release(version: "0.3.0", desk: false), Texts.updateIncomplete)
    }

    func testAReleaseThatIsNotNewerIsNeverDownloaded() throws {
        let fetcher = CountingFetcher()
        try assertStops(try fx.release(version: "0.2.0"), Texts.updateWrongVersion, updater: fx.updater(fetcher: fetcher))
        try assertStops(try fx.release(version: "0.1.9"), Texts.updateWrongVersion, updater: fx.updater(fetcher: fetcher))
        XCTAssertEqual(fetcher.downloads, 0)
    }

    func testAHeldRunLockStopsTheInstall() throws {
        let unlock = fx.holdLock()
        defer { unlock() }
        try assertStops(try fx.release(version: "0.3.0"), Texts.updateBusy)
    }

    func testATargetThatIsNotThereStops() throws {
        let apps = try fx.folder("Applications")
        let release = try fx.release(version: "0.3.0")
        XCTAssertEqual(fx.updater().install(release, target: apps.appendingPathComponent("None.app")),
                       [Texts.updateNoTarget])
        XCTAssertEqual(fx.names(apps), [])
    }

    func testWorkInAnotherFolderIsRemovedToo() throws {
        let apps = try fx.folder("Applications")
        let target = try fx.bundle(in: apps, version: "0.2.0", mark: "old")
        let work = fx.base.appendingPathComponent("work/deep", isDirectory: true)
        XCTAssertEqual(fx.updater().install(try fx.release(version: "0.3.0"), target: target, work: work), [])
        XCTAssertEqual(fx.mark(target), "new")
        XCTAssertFalse(fm.fileExists(atPath: work.path))
    }

    func testNoSigningToolIsEverStarted() throws {
        final class Recorder: ProcessRunner {
            var started: [String] = []
            func run(_ executable: URL, _ arguments: [String], cwd: URL?, timeout: TimeInterval) throws -> ProcessResult {
                started.append(executable.path)
                return try SystemProcessRunner().run(executable, arguments, cwd: cwd, timeout: timeout)
            }
        }
        let recorder = Recorder()
        let apps = try fx.folder("Applications")
        let target = try fx.bundle(in: apps, version: "0.2.0", mark: "old")
        XCTAssertEqual(fx.updater(runner: recorder).install(try fx.release(version: "0.3.0"), target: target), [])
        XCTAssertEqual(recorder.started, ["/usr/bin/ditto"])
        let source = try String(contentsOf: URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../Sources/DeskCore/Updater.swift"), encoding: .utf8)
        for word in ["xattr", "spctl", "codesign"] { XCTAssertFalse(source.contains(word), word) }
    }

    func testTheIdentifierAndTheVersionAreInfoPlists() throws {
        let plist = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../Info.plist")
        let info = try PropertyListSerialization.propertyList(from: Data(contentsOf: plist), format: nil) as? [String: Any]
        XCTAssertEqual(info?["CFBundleIdentifier"] as? String, AppVersion.identifier)
        XCTAssertEqual(info?["CFBundleShortVersionString"] as? String, AppVersion.string)
    }
}
