import CryptoKit
import Foundation

/// The downloadable app replacing itself with a newer release (docs/Mac外殼.md, section 十二). Everything here works
/// on parameters: the feed's bytes, a downloaded file, an unpacked folder, the bundle to replace. Nothing is added to
/// or stripped from the new bundle: no extended attribute is touched and no signing tool is ever started.

// MARK: - Versions

/// Dotted numeric versions ("0.10.0" is newer than "0.9.9").
public enum VersionOrder {
    /// "0.10.0" -> [0, 10, 0]; nil for anything that is not one to four runs of digits joined by dots.
    public static func parts(_ text: String) -> [Int]? {
        let pieces = text.split(separator: ".", omittingEmptySubsequences: false)
        guard (1...4).contains(pieces.count) else { return nil }
        var numbers: [Int] = []
        for piece in pieces {
            guard (1...6).contains(piece.count), piece.allSatisfy({ ("0"..."9").contains($0) }),
                  let number = Int(piece) else { return nil }
            numbers.append(number)
        }
        return numbers
    }

    /// Whether `a` is a later version than `b`; false when either does not parse.
    public static func newer(_ a: String, than b: String) -> Bool {
        guard let x = parts(a), let y = parts(b) else { return false }
        for index in 0..<max(x.count, y.count) {
            let left = index < x.count ? x[index] : 0
            let right = index < y.count ? y[index] : 0
            if left != right { return left > right }
        }
        return false
    }
}

// MARK: - The feed

/// A step that stopped, with the lines to show.
public struct UpdateFailure: Error, Equatable {
    public var lines: [String]
    public init(_ lines: [String]) { self.lines = lines }
}

/// What the feed says about the latest release: its version and the one file this app can install.
public struct ReleaseInfo: Equatable {
    public var version: String
    public var asset: URL
    /// The asset's size in bytes.
    public var size: Int
    /// The asset's SHA-256 as lowercase hex, when the feed gives one.
    public var sha256: String?

    public init(version: String, asset: URL, size: Int, sha256: String? = nil) {
        self.version = version
        self.asset = asset
        self.size = size
        self.sha256 = sha256
    }
}

public enum UpdateFeed {
    /// The public repository's latest release.
    public static let url = URL(string: "https://api.github.com/repos/KevinWang0829/twsig/releases/latest")!
    /// The only hosts the feed and the asset (and every redirect on the way to it) may be read from.
    public static let hosts: Set<String> = ["github.com", "api.github.com", "objects.githubusercontent.com",
                                            "release-assets.githubusercontent.com"]
    /// No asset larger than this is ever downloaded.
    public static let maxSize = 1 << 30

    /// The release file this app installs (package.sh names it).
    public static func assetName(_ version: String) -> String { "twsig-desk-\(version)-arm64.zip" }

    /// https on one of the hosts, without a user, a password or a port of its own. `local` (dry mode with a feed
    /// file): a file URL too.
    public static func allowed(_ url: URL, local: Bool = false) -> Bool {
        if url.isFileURL { return local }
        guard url.scheme?.lowercased() == "https", let host = url.host?.lowercased(), hosts.contains(host),
              url.user == nil, url.password == nil, url.port == nil || url.port == 443 else { return false }
        return true
    }

    private static func boolean(_ value: Any?) -> Bool? {
        guard let number = value as? NSNumber, CFGetTypeID(number) == CFBooleanGetTypeID() else { return nil }
        return number.boolValue
    }

    private static func whole(_ value: Any?) -> Int? {
        guard let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID(),
              number.doubleValue == Double(number.intValue) else { return nil }
        return number.intValue
    }

    /// "sha256:<64 hex>" -> the hex in lowercase.
    static func digest(_ text: String) -> String? {
        let prefix = "sha256:"
        guard text.hasPrefix(prefix) else { return nil }
        let hex = text.dropFirst(prefix.count).lowercased()
        guard hex.count == 64, hex.allSatisfy({ ("0"..."9").contains($0) || ("a"..."f").contains($0) }) else {
            return nil
        }
        return hex
    }

    /// The JSON of `GET …/releases/latest`. A draft, a prerelease, a release without this app's file, an address
    /// outside the hosts or anything unreadable is a failure with its line, never a crash.
    public static func parse(_ data: Data, local: Bool = false) -> Result<ReleaseInfo, UpdateFailure> {
        func fail(_ line: String) -> Result<ReleaseInfo, UpdateFailure> { .failure(UpdateFailure([line])) }
        guard let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let tag = object["tag_name"] as? String else { return fail(Texts.updateFeedUnreadable) }
        let version = tag.hasPrefix("v") ? String(tag.dropFirst()) : tag
        guard VersionOrder.parts(version) != nil else { return fail(Texts.updateFeedUnreadable) }
        if boolean(object["draft"]) == true || boolean(object["prerelease"]) == true {
            return fail(Texts.updateNotRelease)
        }
        let name = assetName(version)
        let assets = (object["assets"] as? [Any] ?? []).compactMap { $0 as? [String: Any] }
        guard let asset = assets.first(where: { $0["name"] as? String == name }) else {
            return fail(Texts.updateNoAsset(name))
        }
        guard let address = asset["browser_download_url"] as? String, let url = URL(string: address),
              let size = whole(asset["size"]), size > 0, size <= maxSize else {
            return fail(Texts.updateFeedUnreadable)
        }
        guard allowed(url, local: local) else { return fail(Texts.updateBadAddress) }
        var sha256: String?
        if let value = asset["digest"], !(value is NSNull) {
            // a digest that cannot be read is not a missing one: the file would go unchecked
            guard let text = value as? String, let hex = digest(text) else { return fail(Texts.updateFeedUnreadable) }
            sha256 = hex
        }
        return .success(ReleaseInfo(version: version, asset: url, size: size, sha256: sha256))
    }
}

// MARK: - Reading the feed and the asset

public protocol UpdateFetcher {
    /// The feed's bytes.
    func feed(_ url: URL) throws -> Data
    /// The asset written to `file` (which does not exist yet); never more than `limit` bytes.
    func download(_ url: URL, to file: URL, limit: Int) throws
}

public struct UpdateFileError: Error, LocalizedError, Equatable {
    public var path: String
    public var code: Int32
    public init(_ path: String, _ code: Int32) {
        self.path = path
        self.code = code
    }

    public var errorDescription: String? { "\(path): \(String(cString: strerror(code)))" }
}

/// The swap stopped half way and the old bundle could not be moved back: it is at `path`.
public struct UpdateStranded: Error, Equatable {
    public var path: String
}

/// Dry mode's feed and assets: files on this Mac, never the network.
public struct FileFetcher: UpdateFetcher {
    public init() {}

    public func feed(_ url: URL) throws -> Data {
        guard url.isFileURL else { throw UpdateFileError(url.absoluteString, EINVAL) }
        return try Data(contentsOf: url)
    }

    public func download(_ url: URL, to file: URL, limit: Int) throws {
        guard url.isFileURL else { throw UpdateFileError(url.absoluteString, EINVAL) }
        guard let size = UpdateFiles.size(of: url) else { throw UpdateFileError(url.path, ENOENT) }
        guard size <= limit else { throw UpdateFileError(url.path, EFBIG) }
        try FileManager.default.copyItem(at: url, to: file)
    }
}

// MARK: - Files

/// The file operations of the swap; a test replaces one to make it fail.
public struct UpdateFiles {
    /// A rename on one volume (never a copy): throws `UpdateFileError` with the errno.
    public var rename: (URL, URL) throws -> Void = { from, to in
        guard Darwin.rename(from.path, to.path) == 0 else { throw UpdateFileError(from.path, errno) }
    }
    /// A whole copy, with everything the files carry.
    public var copy: (URL, URL) throws -> Void = { from, to in
        try FileManager.default.copyItem(at: from, to: to)
    }
    public var remove: (URL) throws -> Void = { url in
        try FileManager.default.removeItem(at: url)
    }

    public init() {}

    /// A path that exists, a dangling symlink included.
    static func exists(_ url: URL) -> Bool {
        var info = stat()
        return lstat(url.path, &info) == 0
    }

    /// S_IFDIR, S_IFREG, …; nil when the path is not there. A symlink is a symlink, never what it points to.
    static func kind(_ url: URL) -> mode_t? {
        var info = stat()
        guard lstat(url.path, &info) == 0 else { return nil }
        return info.st_mode & S_IFMT
    }

    static func size(of file: URL) -> Int? {
        var info = stat()
        guard lstat(file.path, &info) == 0, info.st_mode & S_IFMT == S_IFREG else { return nil }
        return Int(info.st_size)
    }

    /// The file's SHA-256 as lowercase hex, read a piece at a time.
    static func sha256(of file: URL) -> String? {
        guard let handle = try? FileHandle(forReadingFrom: file) else { return nil }
        defer { try? handle.close() }
        var hasher = SHA256()
        while true {
            do {
                // nil or nothing at the end of the file
                guard let chunk = try handle.read(upToCount: 1 << 20), !chunk.isEmpty else { break }
                hasher.update(data: chunk)
            } catch {
                return nil
            }
        }
        return hasher.finalize().map { String(format: "%02x", $0) }.joined()
    }
}

// MARK: - The install

public struct AppIdentity: Equatable {
    public var bundleID: String
    public var version: String
    public init(bundleID: String, version: String) {
        self.bundleID = bundleID
        self.version = version
    }
}

public enum UpdatePhase: String {
    case downloading, installing
}

public struct Updater {
    /// The folder the download and the unpacked bundle live in while an install works: next to the bundle it
    /// replaces, so the swap's moves are renames.
    public static let workName = ".twsig-desk-update"
    static let ditto = URL(fileURLWithPath: "/usr/bin/ditto")
    static let unpackTimeout: TimeInterval = 300

    public let identity: AppIdentity
    public let fetcher: UpdateFetcher
    public let runner: ProcessRunner
    /// The run lock (Config.runLock): a scheduled `--run` is never replaced while it runs.
    public let lockFile: URL
    public var files = UpdateFiles()

    public init(identity: AppIdentity, fetcher: UpdateFetcher, runner: ProcessRunner, lockFile: URL) {
        self.identity = identity
        self.fetcher = fetcher
        self.runner = runner
        self.lockFile = lockFile
    }

    /// The release the feed names, or the lines of why there is none.
    public func latest(feed: URL, local: Bool) -> Result<ReleaseInfo, UpdateFailure> {
        guard UpdateFeed.allowed(feed, local: local) else { return .failure(UpdateFailure([Texts.updateBadAddress])) }
        let data: Data
        do {
            data = try fetcher.feed(feed)
        } catch {
            return .failure(UpdateFailure([Texts.updateFetchFailed, error.localizedDescription]))
        }
        return UpdateFeed.parse(data, local: local)
    }

    /// The downloaded file is the feed's: its size, and its SHA-256 when the feed gives one. [] when it is.
    public func verify(_ file: URL, _ release: ReleaseInfo) -> [String] {
        guard let size = UpdateFiles.size(of: file), size == release.size else { return [Texts.updateSizeMismatch] }
        if let expected = release.sha256 {
            guard let found = UpdateFiles.sha256(of: file), found == expected else {
                return [Texts.updateDigestMismatch]
            }
        }
        return []
    }

    /// `ditto -x -k <zip> <folder>`; [] when it unpacked.
    public func unpack(_ zip: URL, into folder: URL) -> [String] {
        do {
            let result = try runner.run(Updater.ditto, ["-x", "-k", zip.path, folder.path], cwd: nil,
                                        timeout: Updater.unpackTimeout)
            guard result.status == 0 else {
                let said = String(decoding: result.stderr, as: UTF8.self)
                    .split(separator: "\n").map(String.init).prefix(3)
                return [Texts.updateUnpackFailed] + said
            }
            return []
        } catch {
            return [Texts.updateUnpackFailed, error.localizedDescription]
        }
    }

    /// The unpacked folder holds exactly one thing, this app in the release's version, with its executable and its
    /// payload: that bundle. Anything else is a failure.
    public func validate(_ folder: URL, _ release: ReleaseInfo) -> Result<URL, UpdateFailure> {
        func fail(_ line: String) -> Result<URL, UpdateFailure> { .failure(UpdateFailure([line])) }
        let names = (try? FileManager.default.contentsOfDirectory(atPath: folder.path)) ?? []
        guard names.count == 1, names[0].hasSuffix(".app") else { return fail(Texts.updateBundleCount) }
        let bundle = folder.appendingPathComponent(names[0], isDirectory: true)
        guard UpdateFiles.kind(bundle) == S_IFDIR else { return fail(Texts.updateBundleCount) }
        let contents = bundle.appendingPathComponent("Contents", isDirectory: true)
        guard let data = try? Data(contentsOf: contents.appendingPathComponent("Info.plist")),
              let info = try? PropertyListSerialization.propertyList(from: data, format: nil) as? [String: Any] else {
            return fail(Texts.updateIncomplete)
        }
        guard info["CFBundleIdentifier"] as? String == identity.bundleID else { return fail(Texts.updateWrongApp) }
        guard let version = info["CFBundleShortVersionString"] as? String, version == release.version,
              VersionOrder.newer(version, than: identity.version) else { return fail(Texts.updateWrongVersion) }
        let desk = contents.appendingPathComponent("MacOS/Desk")
        guard UpdateFiles.kind(desk) == S_IFREG, access(desk.path, X_OK) == 0,
              UpdateFiles.kind(contents.appendingPathComponent("Resources/payload")) == S_IFDIR else {
            return fail(Texts.updateIncomplete)
        }
        return .success(bundle)
    }

    /// Puts `new` where `target` is, under the run lock; [] when it is there. The old bundle is deleted only after
    /// the new one is in place, and moved back when the new one cannot be put there.
    public func swap(new: URL, target: URL) -> [String] {
        switch RunLock.withExclusive(lockFile, { () -> [String] in
            do {
                try replace(new: new, target: target)
                return []
            } catch let error as UpdateStranded {
                return [Texts.updateStranded(error.path)]
            } catch {
                return [Texts.updateSwapFailed, error.localizedDescription]
            }
        }) {
        case .done(let lines): return lines
        case .busy: return [Texts.updateBusy]
        case .unavailable: return ["run.lock"]
        }
    }

    static func incoming(_ target: URL) -> URL {
        target.deletingLastPathComponent().appendingPathComponent(".\(target.lastPathComponent).incoming")
    }

    static func outgoing(_ target: URL) -> URL {
        target.deletingLastPathComponent().appendingPathComponent(".\(target.lastPathComponent).outgoing")
    }

    // Caller holds the run lock.
    func replace(new: URL, target: URL) throws {
        let incoming = Updater.incoming(target), outgoing = Updater.outgoing(target)
        // what an interrupted earlier install left next to the bundle
        for leftover in [incoming, outgoing] where UpdateFiles.exists(leftover) { try files.remove(leftover) }
        // 1. The new bundle next to the old one: a rename on the same volume, a copy from another.
        do {
            try files.rename(new, incoming)
        } catch let error as UpdateFileError where error.code == EXDEV {
            do {
                try files.copy(new, incoming)
            } catch {
                try? files.remove(incoming)
                throw error
            }
        }
        // 2. The old one aside, the new one in its place; the old one back when that fails.
        do {
            try files.rename(target, outgoing)
        } catch {
            try? files.remove(incoming)
            throw error
        }
        do {
            try files.rename(incoming, target)
        } catch {
            let moved = error
            do {
                try files.rename(outgoing, target)
            } catch {
                // the old bundle could not be put back: where it is now is said
                throw UpdateStranded(path: outgoing.path)
            }
            try? files.remove(incoming)
            throw moved
        }
        // 3. Only now the old one goes.
        try? files.remove(outgoing)
    }

    /// Downloads the release's file, checks it, unpacks it, checks the bundle and puts it where `target` is. [] when
    /// the new bundle is in place; otherwise the lines, and the old bundle is as it was. The download and what was
    /// unpacked from it are deleted either way. `work`: nil is a folder next to the target.
    public func install(_ release: ReleaseInfo, target: URL, work: URL? = nil,
                        phase: (UpdatePhase) -> Void = { _ in }) -> [String] {
        guard VersionOrder.newer(release.version, than: identity.version) else { return [Texts.updateWrongVersion] }
        guard UpdateFiles.kind(target) == S_IFDIR else { return [Texts.updateNoTarget] }
        let fm = FileManager.default
        let work = work ?? target.deletingLastPathComponent().appendingPathComponent(Updater.workName,
                                                                                    isDirectory: true)
        do {
            if UpdateFiles.exists(work) { try fm.removeItem(at: work) }
            try fm.createDirectory(at: work, withIntermediateDirectories: true)
        } catch {
            return [Texts.updateNotWritable, error.localizedDescription]
        }
        defer { try? fm.removeItem(at: work) }

        phase(.downloading)
        let zip = work.appendingPathComponent(UpdateFeed.assetName(release.version))
        do {
            try fetcher.download(release.asset, to: zip, limit: release.size)
        } catch {
            return [Texts.updateFetchFailed, error.localizedDescription]
        }
        let wrong = verify(zip, release)
        guard wrong.isEmpty else { return wrong }

        phase(.installing)
        let unpacked = work.appendingPathComponent("unpacked", isDirectory: true)
        do {
            try fm.createDirectory(at: unpacked, withIntermediateDirectories: true)
        } catch {
            return [Texts.updateUnpackFailed, error.localizedDescription]
        }
        let said = unpack(zip, into: unpacked)
        guard said.isEmpty else { return said }
        switch validate(unpacked, release) {
        case .failure(let failure): return failure.lines
        case .success(let bundle): return swap(new: bundle, target: target)
        }
    }
}
