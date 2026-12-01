import Foundation
@preconcurrency import DeskCore

struct NetError: Error, LocalizedError {
    let line: String
    init(_ line: String) { self.line = line }
    var errorDescription: String? { line }
}

/// One request's delegate: every redirect must stay on the allowed hosts (UpdateFeed.hosts), and a download ends in
/// its destination file or in one line.
private final class Transfer: NSObject, URLSessionDownloadDelegate {
    let destination: URL?
    let limit: Int
    let done = DispatchSemaphore(value: 0)
    private(set) var failure: String?
    private var status = 0
    private var tooLarge = false

    init(destination: URL? = nil, limit: Int = 0) {
        self.destination = destination
        self.limit = limit
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        // nil: the redirect itself becomes the answer, which is then not a 200
        guard let url = request.url, UpdateFeed.allowed(url) else { return completionHandler(nil) }
        completionHandler(request)
    }

    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didWriteData bytesWritten: Int64,
                    totalBytesWritten: Int64, totalBytesExpectedToWrite: Int64) {
        guard totalBytesWritten > Int64(limit) else { return }
        tooLarge = true
        downloadTask.cancel()
    }

    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didFinishDownloadingTo location: URL) {
        status = (downloadTask.response as? HTTPURLResponse)?.statusCode ?? 0
        guard status == 200, let destination = destination else { return }
        do {
            try FileManager.default.moveItem(at: location, to: destination)
        } catch {
            failure = error.localizedDescription
        }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        if failure == nil {
            if tooLarge {
                failure = "too large"
            } else if let error = error {
                failure = error.localizedDescription
            } else if status != 200 {
                failure = "HTTP \(status)"
            }
        }
        done.signal()
    }
}

/// The feed and the asset over https, from the allowed hosts only. Each request has its own short-lived session:
/// no cookies, no cache, no stored credentials; the User-Agent is `twsig-desk/<version>` and the language header is
/// fixed, so nothing about the user or this Mac is sent.
struct NetFetcher: UpdateFetcher {
    static let feedTimeout: TimeInterval = 30
    static let assetTimeout: TimeInterval = 600
    static let feedLimit = 1 << 20

    let version: String

    private func session(timeout: TimeInterval, delegate: Transfer) -> URLSession {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.httpCookieStorage = nil
        configuration.httpShouldSetCookies = false
        configuration.httpCookieAcceptPolicy = .never
        configuration.urlCredentialStorage = nil
        configuration.urlCache = nil
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        configuration.timeoutIntervalForRequest = min(timeout, 60)
        configuration.timeoutIntervalForResource = timeout
        configuration.httpAdditionalHeaders = ["User-Agent": "twsig-desk/\(version)", "Accept-Language": "en"]
        return URLSession(configuration: configuration, delegate: delegate, delegateQueue: nil)
    }

    func feed(_ url: URL) throws -> Data {
        guard UpdateFeed.allowed(url) else { throw NetError("refused: \(url.host ?? "")") }
        var request = URLRequest(url: url)
        request.setValue("application/vnd.github+json", forHTTPHeaderField: "Accept")
        let session = self.session(timeout: NetFetcher.feedTimeout, delegate: Transfer())
        defer { session.finishTasksAndInvalidate() }
        let done = DispatchSemaphore(value: 0)
        var outcome: Result<Data, Error> = .failure(NetError("no answer"))
        session.dataTask(with: request) { data, response, error in
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            if let error = error {
                outcome = .failure(error)
            } else if status == 200, let data = data, data.count <= NetFetcher.feedLimit {
                outcome = .success(data)
            } else {
                outcome = .failure(NetError("HTTP \(status)"))
            }
            done.signal()
        }.resume()
        done.wait()
        return try outcome.get()
    }

    func download(_ url: URL, to file: URL, limit: Int) throws {
        guard UpdateFeed.allowed(url) else { throw NetError("refused: \(url.host ?? "")") }
        let transfer = Transfer(destination: file, limit: limit)
        let session = self.session(timeout: NetFetcher.assetTimeout, delegate: transfer)
        defer { session.finishTasksAndInvalidate() }
        session.downloadTask(with: URLRequest(url: url)).resume()
        transfer.done.wait()
        if let line = transfer.failure { throw NetError(line) }
    }
}
