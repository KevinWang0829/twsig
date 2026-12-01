import CryptoKit
import Foundation
@testable import DeskCore

/// Bundles, release files and feeds for the update tests: all in one temporary folder, all read through file URLs.
struct UpdateFixtures {
    static let bundleID = "local.twsig.desk"
    static let appName = "Desk Test.app"
    let base: URL
    let fm = FileManager.default

    init() throws { base = try makeTempDir() }

    func remove() { try? fm.removeItem(at: base) }

    func folder(_ name: String) throws -> URL {
        let url = base.appendingPathComponent(name, isDirectory: true)
        try fm.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    /// A bundle with an Info.plist, an executable `Desk`, a payload folder and a file `mark.txt` holding `mark`.
    @discardableResult
    func bundle(in folder: URL, name: String = UpdateFixtures.appName, id: String = UpdateFixtures.bundleID,
                version: String, mark: String, desk: Bool = true, payload: Bool = true, info: Bool = true) throws
        -> URL {
        let bundle = folder.appendingPathComponent(name, isDirectory: true)
        let contents = bundle.appendingPathComponent("Contents", isDirectory: true)
        try fm.createDirectory(at: contents.appendingPathComponent("MacOS"), withIntermediateDirectories: true)
        try fm.createDirectory(at: contents.appendingPathComponent("Resources"), withIntermediateDirectories: true)
        if info {
            let plist: [String: Any] = ["CFBundleIdentifier": id, "CFBundleShortVersionString": version,
                                        "CFBundleExecutable": "Desk"]
            try PropertyListSerialization.data(fromPropertyList: plist, format: .xml, options: 0)
                .write(to: contents.appendingPathComponent("Info.plist"))
        }
        if desk {
            let file = contents.appendingPathComponent("MacOS/Desk")
            try Data("#!/bin/sh\n".utf8).write(to: file)
            try fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: file.path)
        }
        if payload {
            let root = contents.appendingPathComponent("Resources/payload/root", isDirectory: true)
            try fm.createDirectory(at: root, withIntermediateDirectories: true)
            try Data("engine".utf8).write(to: root.appendingPathComponent("pyproject.toml"))
        }
        try Data(mark.utf8).write(to: bundle.appendingPathComponent("mark.txt"))
        return bundle
    }

    func mark(_ bundle: URL) -> String? {
        (try? Data(contentsOf: bundle.appendingPathComponent("mark.txt"))).map { String(decoding: $0, as: UTF8.self) }
    }

    /// The folder's contents as a zip made the way package.sh makes the release file (`ditto -c -k`).
    func zip(of folder: URL, named name: String) throws -> URL {
        let file = base.appendingPathComponent(name)
        try? fm.removeItem(at: file)
        let result = try SystemProcessRunner().run(
            URL(fileURLWithPath: "/usr/bin/ditto"), ["-c", "-k", "--norsrc", "--noextattr", "--noacl", folder.path, file.path],
            cwd: nil, timeout: 60)
        guard result.status == 0 else { throw StartFailure() }
        return file
    }

    /// The release file of a bundle in `version` (what is inside may be changed by the other arguments).
    func release(version: String, id: String = UpdateFixtures.bundleID, inside: String? = nil, mark: String = "new",
                 desk: Bool = true, payload: Bool = true, digest: Bool = true) throws -> ReleaseInfo {
        let staging = try folder("staging-\(UUID().uuidString)")
        try bundle(in: staging, id: id, version: inside ?? version, mark: mark, desk: desk, payload: payload)
        let file = try zip(of: staging, named: UpdateFeed.assetName(version))
        return try release(version: version, file: file, digest: digest)
    }

    func release(version: String, file: URL, digest: Bool = true) throws -> ReleaseInfo {
        let data = try Data(contentsOf: file)
        let hex = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        return ReleaseInfo(version: version, asset: file, size: data.count, sha256: digest ? hex : nil)
    }

    /// The feed's JSON for a release, as GitHub writes it.
    static func json(_ release: ReleaseInfo, tag: String? = nil, draft: Bool = false, prerelease: Bool = false) -> Data {
        var asset: [String: Any] = ["name": UpdateFeed.assetName(release.version),
                                    "browser_download_url": release.asset.absoluteString, "size": release.size]
        if let hex = release.sha256 { asset["digest"] = "sha256:" + hex }
        let other: [String: Any] = ["name": "notes.txt", "browser_download_url": "https://github.com/x/notes.txt",
                                    "size": 3]
        let object: [String: Any] = ["tag_name": tag ?? "v" + release.version, "draft": draft,
                                     "prerelease": prerelease, "assets": [other, asset]]
        return (try? JSONSerialization.data(withJSONObject: object)) ?? Data()
    }

    @discardableResult
    func feed(_ release: ReleaseInfo, named name: String = "latest.json") throws -> URL {
        let file = base.appendingPathComponent(name)
        try UpdateFixtures.json(release).write(to: file)
        return file
    }

    func updater(version: String = "0.2.0", fetcher: UpdateFetcher = FileFetcher(),
                 runner: ProcessRunner = SystemProcessRunner()) -> Updater {
        Updater(identity: AppIdentity(bundleID: UpdateFixtures.bundleID, version: version), fetcher: fetcher,
                runner: runner, lockFile: base.appendingPathComponent("run.lock"))
    }

    /// Holds the run lock as another process would, until the returned closure is called.
    func holdLock() -> () -> Void {
        let fd = open(base.appendingPathComponent("run.lock").path, O_CREAT | O_RDWR, 0o644)
        flock(fd, LOCK_EX)
        return {
            flock(fd, LOCK_UN)
            close(fd)
        }
    }

    /// The names in a folder, hidden ones too, sorted.
    func names(_ folder: URL) -> [String] {
        ((try? fm.contentsOfDirectory(atPath: folder.path)) ?? []).sorted()
    }
}

/// A file fetcher that counts what it is asked for and can look around before answering.
final class CountingFetcher: UpdateFetcher {
    var feeds = 0
    var downloads = 0
    var onFeed: (() -> Void)?
    var onDownload: (() -> Void)?
    let inner = FileFetcher()

    func feed(_ url: URL) throws -> Data {
        feeds += 1
        onFeed?()
        return try inner.feed(url)
    }

    func download(_ url: URL, to file: URL, limit: Int) throws {
        downloads += 1
        onDownload?()
        try inner.download(url, to: file, limit: limit)
    }
}
