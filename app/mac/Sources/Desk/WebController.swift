import AppKit
import WebKit
@preconcurrency import DeskCore

/// The web view of the local server's pages: only the server's own origin is ever loaded. It draws no background:
/// the page paints its content column black and leaves the navigation transparent over the window's sidebar
/// material. Before any of the page's code runs, `<html>` gets the class `in-app` (the page's toolbar band).
@MainActor
final class WebController: NSObject, WKNavigationDelegate {
    let webView: WKWebView
    let bridge = Bridge()
    private(set) var base: URL?
    /// Called after each finished main-frame navigation.
    var onFinish: (() -> Void)?
    /// Called when a main-frame navigation really fails (not cancelled, not refused by the policy), with one line.
    var onFail: ((String) -> Void)?

    override init() {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        configuration.userContentController.addScriptMessageHandler(bridge, contentWorld: .page, name: "shell")
        configuration.userContentController.addUserScript(WKUserScript(
            source: "document.documentElement.classList.add('in-app')",
            injectionTime: .atDocumentStart, forMainFrameOnly: true))
        webView = WKWebView(frame: NSRect(x: 0, y: 0, width: 1200, height: 800), configuration: configuration)
        super.init()
        webView.navigationDelegate = self
        webView.allowsBackForwardNavigationGestures = false
        webView.allowsMagnification = false
        webView.setValue(false, forKey: "drawsBackground")
        webView.underPageBackgroundColor = .clear
        if #available(macOS 13.3, *) { webView.isInspectable = false }
    }

    func load(_ url: URL) {
        base = url
        bridge.base = url
        webView.load(URLRequest(url: url))
    }

    func reload() {
        guard base != nil else { return }
        webView.reload()
    }

    func signalRan() {
        guard base != nil else { return }
        webView.evaluateJavaScript("window.dispatchEvent(new Event('twsig:ran'))", completionHandler: nil)
    }

    /// The app's own update changed (a newer version is known, an install moved on or stopped): the page reads
    /// the rows again.
    func signalUpdate() {
        guard base != nil else { return }
        webView.evaluateJavaScript("window.dispatchEvent(new Event('twsig:update'))", completionHandler: nil)
    }

    /// A menu item of the app: one `twsig:menu` event with its detail (the page applies its own guards).
    func menu(_ detail: String) {
        guard base != nil, let script = MenuCommand.script(detail) else { return }
        webView.evaluateJavaScript(script, completionHandler: nil)
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let base = base, let url = navigationAction.request.url, Server.allowed(url, base: base) else {
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        onFinish?()
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        failed(error)
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        failed(error)
    }

    private func failed(_ error: Error) {
        let ns = error as NSError
        guard ShellFlow.pageLoadFailed(domain: ns.domain, code: ns.code) else { return }
        onFail?(error.localizedDescription)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        reload()
    }
}
