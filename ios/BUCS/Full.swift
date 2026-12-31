import SwiftUI
import WebKit

/// The full section of the dashboard, with everything that can be pressed there. Only the PC's own pages open here; every other address goes to the browser. Nothing of it stays on the phone.
struct Full: View {
    struct Goal: Identifiable { let id = UUID(); let go: String, title: String }
    let goal: Goal
    @Environment(\.dismiss) private var close
    @State private var says = ""
    @State private var again = 0
    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 10) {
                Button("‹ APP") { close() }.buttonStyle(Key(small: true)).frame(width: 76)
                Text(goal.title).font(Ui.disp(12)).foregroundStyle(Ui.ink).lineLimit(1).minimumScaleFactor(0.6).frame(maxWidth: .infinity)
                Button { says = ""; again += 1 } label: { Image(systemName: "arrow.clockwise") }.buttonStyle(Key(small: true)).frame(width: 76).accessibilityLabel("Load again")
            }.fixedSize(horizontal: false, vertical: true).padding(.horizontal, 12).padding(.vertical, 8)
            if !says.isEmpty { Say(says, 16, Ui.orange).multilineTextAlignment(.center).padding(20) }
            Web(go: goal.go) { says = $0 }.id(again).ignoresSafeArea(edges: .bottom)
        }.background(Ui.ground.ignoresSafeArea()).preferredColorScheme(.dark).interactiveDismissDisabled()
    }
}
private struct Web: UIViewRepresentable {
    let go: String, says: (String) -> Void
    func makeCoordinator() -> Guard { Guard(says) }
    /// The page may ask for this phone's place after a tap only. Otherwise iOS would put its question on every opened section, and the page has the PC's place already.
    static let PLACE = "(()=>{const g=navigator.geolocation;if(g)for(const k of['getCurrentPosition','watchPosition']){const o=g[k].bind(g);g[k]=(ok,no,x)=>navigator.userActivation&&navigator.userActivation.isActive?o(ok,no,x):(no&&setTimeout(()=>no({code:1,message:'',PERMISSION_DENIED:1})),0)}})()"
    func makeUIView(context: Context) -> WKWebView {
        let c = WKWebViewConfiguration()
        c.websiteDataStore = .nonPersistent(); c.allowsInlineMediaPlayback = true; c.mediaTypesRequiringUserActionForPlayback = []
        c.applicationNameForUserAgent = "Version/17.0 Mobile Safari/604.1 (BUCS; wv)"      // the page then leaves out its own way back: there is one above it
        c.userContentController.addUserScript(WKUserScript(source: Self.PLACE, injectionTime: .atDocumentStart, forMainFrameOnly: false))
        let w = WKWebView(frame: .zero, configuration: c)
        w.isOpaque = false; w.backgroundColor = UIColor(Ui.ground); w.scrollView.backgroundColor = UIColor(Ui.ground); w.navigationDelegate = context.coordinator; w.uiDelegate = context.coordinator
        guard let home = URL(string: Keep.base), let h = home.host, let u = URL(string: Keep.base + "/?go=" + go.sub("[^a-z_]", "")) else { return w }
        let s = c.websiteDataStore.httpCookieStore
        Task {
            for n in ["bucs_phone", "bucs_session"] {
                let v = Keep.pass(n)
                if v.isEmpty { continue }
                var p: [HTTPCookiePropertyKey: Any] = [.name: n, .value: v, .domain: h, .path: "/", .init("HttpOnly"): "TRUE", .sameSitePolicy: HTTPCookieStringPolicy.sameSiteLax]
                if home.scheme == "https" { p[.secure] = "TRUE" }
                if let k = HTTPCookie(properties: p) { await s.setCookie(k) }
            }
            w.load(URLRequest(url: u))
        }
        return w
    }
    func updateUIView(_ w: WKWebView, context: Context) {}
    static func dismantleUIView(_ w: WKWebView, coordinator: Guard) { w.stopLoading(); w.navigationDelegate = nil; w.uiDelegate = nil }

    @MainActor final class Guard: NSObject, WKNavigationDelegate, WKUIDelegate {
        let says: (String) -> Void
        init(_ s: @escaping (String) -> Void) { says = s }
        static func port(_ p: Int?, _ scheme: String?) -> Int { p.flatMap { $0 > 0 ? $0 : nil } ?? (scheme == "https" ? 443 : 80) }
        static func mine(_ u: URL?) -> Bool { guard let u, let h = URL(string: Keep.base) else { return false }; return u.scheme == h.scheme && u.host?.lowercased() == h.host && port(u.port, u.scheme) == port(h.port, h.scheme) }
        func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void) {
            let u = a.request.url
            if Self.mine(u) || a.targetFrame?.isMainFrame == false && u?.scheme == "about" { decisionHandler(.allow); return }
            if a.navigationType == .linkActivated, let u { Ui.web(u.absoluteString) }
            decisionHandler(.cancel)
        }
        func webView(_ w: WKWebView, createWebViewWith c: WKWebViewConfiguration, for a: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {      // target=_blank
            if Self.mine(a.request.url) { w.load(a.request) } else if let u = a.request.url { Ui.web(u.absoluteString) }
            return nil
        }
        func webView(_ w: WKWebView, requestMediaCapturePermissionFor o: WKSecurityOrigin, initiatedByFrame f: WKFrameInfo, type: WKMediaCaptureType, decisionHandler: @escaping @MainActor (WKPermissionDecision) -> Void) {      // iOS itself asks the person once
            let h = URL(string: Keep.base)
            decisionHandler(o.protocol == h?.scheme && o.host == h?.host && Self.port(o.port, o.protocol) == Self.port(h?.port, h?.scheme) ? .grant : .deny)
        }
        func webView(_ w: WKWebView, didFailProvisionalNavigation n: WKNavigation!, withError e: Error) { if (e as NSError).code != NSURLErrorCancelled && (e as? WKError)?.code != .init(rawValue: 102) { says("Your PC does not answer.") } }
        func webViewWebContentProcessDidTerminate(_ w: WKWebView) { says("iOS ended this page, mostly because the phone's memory was full. Press the arrow to open it again.") }
        // the page's own alert(), confirm() and prompt()
        private func show(_ a: UIAlertController, _ w: WKWebView, _ or: () -> Void) {
            var v = w.window?.rootViewController
            while let p = v?.presentedViewController { v = p }
            if let v { v.present(a, animated: true) } else { or() }
        }
        func webView(_ w: WKWebView, runJavaScriptAlertPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler done: @escaping @MainActor () -> Void) {
            let a = UIAlertController(title: nil, message: m, preferredStyle: .alert)
            a.addAction(UIAlertAction(title: "OK", style: .default) { _ in done() }); show(a, w, done)
        }
        func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler done: @escaping @MainActor (Bool) -> Void) {
            let a = UIAlertController(title: nil, message: m, preferredStyle: .alert)
            a.addAction(UIAlertAction(title: "NO", style: .cancel) { _ in done(false) }); a.addAction(UIAlertAction(title: "YES", style: .default) { _ in done(true) }); show(a, w) { done(false) }
        }
        func webView(_ w: WKWebView, runJavaScriptTextInputPanelWithPrompt m: String, defaultText t: String?, initiatedByFrame f: WKFrameInfo, completionHandler done: @escaping @MainActor (String?) -> Void) {
            let a = UIAlertController(title: nil, message: m, preferredStyle: .alert)
            a.addTextField { $0.text = t }
            a.addAction(UIAlertAction(title: "CANCEL", style: .cancel) { _ in done(nil) }); a.addAction(UIAlertAction(title: "OK", style: .default) { _ in done(a.textFields?.first?.text) }); show(a, w) { done(nil) }
        }
    }
}
