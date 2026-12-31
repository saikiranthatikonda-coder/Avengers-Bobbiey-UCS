import Foundation
import Network

/// The line to the PC: requests with the phone's own pass, and the live line (WebSocket). Passes go to the PC's address only, never anywhere else.
@MainActor enum Net {
    static private(set) var live = false
    static private(set) var why = ""
    /// The reason is Tailscale on this phone: a button opens it.
    static private(set) var tail = false
    /// Everybody who wants to hear what the PC says.
    static var ears: [(J) -> Void] = []
    private static var ws: URLSessionWebSocketTask?, turn: UUID?, nap: Task<Void, Never>?, running: UUID?
    private static let most = 12_000_000
    static let AWAY = "Your PC does not answer. Is BUCS running, and is this phone in the same network?"

    /// No cookies, no cache, no detours: URLSession keeps nothing of what the PC says.
    private static let pc: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.httpCookieStorage = nil; c.httpShouldSetCookies = false; c.httpCookieAcceptPolicy = .never; c.urlCache = nil; c.urlCredentialStorage = nil
        c.requestCachePolicy = .reloadIgnoringLocalCacheData; c.timeoutIntervalForRequest = 90; c.waitsForConnectivity = false
        return URLSession(configuration: c, delegate: Straight(), delegateQueue: nil)
    }()
    private static let world: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.httpShouldSetCookies = false; c.httpCookieAcceptPolicy = .never; c.timeoutIntervalForRequest = 12; c.waitsForConnectivity = false
        return URLSession(configuration: c, delegate: Straight(https: true), delegateQueue: nil)
    }()

    static var known: Bool { !Keep.base.isEmpty && (!Keep.pass("bucs_phone").isEmpty || !Keep.pass("bucs_session").isEmpty || Keep.open) }
    static func cookies() -> String { ["bucs_phone", "bucs_session"].compactMap { let v = Keep.pass($0); return v.isEmpty ? nil : "\($0)=\(v)" }.joined(separator: "; ") }
    nonisolated static func no(_ e: String, _ more: [String: Any] = [:]) -> J { J(["ok": false, "error": e].merging(more) { _, b in b }) }

    /// Why the PC can't be reached, in words that say what to do.
    private static func away(_ base: String, _ e: Error?, _ code: Int) -> J {
        let ts = Address.tail(base), url = (e as? URLError)?.code
        tail = false
        let s: String
        if Phone.net == "none" && !base.contains("127.0.0.1") { s = "The phone is not online." }
        else if ts && !Phone.tailscale { s = "Tailscale is off on this phone. Open it and switch it on."; tail = true }
        else if code == 502 { s = "Your PC is on, but BUCS is not running there. Start it on the PC." }
        else if ts && (url == .cannotFindHost || url == .dnsLookupFailed) { s = "This PC is not in your Tailscale. Are both signed in with the same account?" }
        else { s = ts ? "Your PC does not answer. It is asleep or switched off, or Tailscale is off there." : AWAY }
        return no(s, tail ? ["away": true, "fix": "tailscale"] : ["away": true])
    }
    private static let CERT: Set<URLError.Code> = [.secureConnectionFailed, .serverCertificateHasBadDate, .serverCertificateUntrusted, .serverCertificateHasUnknownRoot, .serverCertificateNotYetValid]
    private static let UNREACHED: Set<URLError.Code> = [.cannotConnectToHost, .cannotFindHost, .dnsLookupFailed, .notConnectedToInternet]

    /// Does anything listen there? URLSession would wait half a minute for a PC that is off.
    private nonisolated static func reaches(_ u: URL) async -> Bool {
        guard let h = u.host, let p = NWEndpoint.Port(rawValue: UInt16(u.port ?? (u.scheme == "https" ? 443 : 80))) else { return false }
        let n = NWConnection(host: NWEndpoint.Host(h), port: p, using: .tcp), once = Once()
        return await withCheckedContinuation { c in
            let end = { (ok: Bool) in if once.first() { n.stateUpdateHandler = nil; n.cancel(); c.resume(returning: ok) } }
            n.stateUpdateHandler = { s in
                switch s {
                case .ready: end(true)
                case .failed, .cancelled, .waiting(.posix(.ECONNREFUSED)), .waiting(.dns): end(false)
                default: break                                                                               // iOS may be asking the person about the local network: wait
                }
            }
            n.start(queue: .global())
            DispatchQueue.global().asyncAfter(deadline: .now() + 7) { end(false) }
        }
    }
    nonisolated static func parse(_ d: Data) async -> J { J(data: d) }
    nonisolated static func json(_ o: [String: Any]) -> Data { (try? JSONSerialization.data(withJSONObject: o)) ?? Data("{}".utf8) }

    static func get(_ path: String) async -> J { await ask("GET", path) }
    static func post(_ path: String, _ o: [String: Any] = [:]) async -> J { await ask("POST", path, json(o)) }
    /// One request to the PC. Always an answer: {"ok": false, "error": …} when something is wrong.
    static func ask(_ method: String, _ path: String, _ body: Data? = nil, type: String = "application/json") async -> J {
        if Keep.base.isEmpty { return no("No PC is connected yet.") }
        return await go(Keep.base, cookies(), kept: true, path == "/api/quote" ? 90 : 30, method, path, body, type).0      // a long text takes the PC's AI a while
    }
    private static func go(_ base: String, _ k: String, kept: Bool, _ wait: Double, _ method: String, _ path: String, _ body: Data?, _ type: String) async -> (J, String) {
        guard let u = URL(string: base + path) else { return (no("That is not an address BUCS can use."), "") }
        if Address.tail(base) && !Phone.tailscale { return (away(base, nil, 0), "") }
        if !(live && kept), await !reaches(u) { return (away(base, nil, 0), "") }                            // the PC was not reached at all, so nothing of this was taken there
        var r = request(u, k, wait)
        r.httpMethod = method; r.httpBody = body
        if body != nil { r.setValue(type, forHTTPHeaderField: "Content-Type") }
        do {
            let (b, a) = try await pc.data(for: r)
            guard let h = a as? HTTPURLResponse, b.count <= most else { return (no("The PC answered, but not as BUCS does."), "") }
            let code = h.statusCode
            if code == 502 { return (away(base, nil, 502), "") }                                             // Tailscale answers for a PC on which BUCS is not running: nobody took this
            tail = false
            let fresh = given(h, u)
            if kept { for (n, v) in fresh { Keep.set(n, v) } }
            if code == 401 {                                                                                 // BUCS itself says so: its pass is over. A Wi-Fi login page must not cost the pass; nor an answer that came late
                if kept, known, String(decoding: b.prefix(4000), as: UTF8.self).contains("authentication required"), k == cookies() {
                    Keep.forget("bucs_phone"); Keep.forget("bucs_session"); Keep.open = false; Keep.ended = true
                    tell(J(["type": "out"]))
                }
                return (no("This phone's sign-in has ended. Scan the code on your PC again: LINK.", ["http": 401]), "")
            }
            let d = await parse(b)
            var o: [String: Any]
            if let l = d.raw as? [Any] { o = ["list": l] } else if let m = d.raw as? [String: Any] { o = m } else { return (no((300..<400).contains(code) ? "Sign in first: LINK." : "The PC answered, but not as BUCS does.", ["http": code]), "") }
            if code >= 400 { if o["error"] as? String == nil { o["error"] = "The PC refused it." }; o["ok"] = false } else if o["ok"] == nil { o["ok"] = true }
            o["http"] = code
            return (J(o), fresh["bucs_phone"] ?? "")
        } catch {
            let c = (error as? URLError)?.code
            if let c, CERT.contains(c) { return (no("The PC is still getting its certificate, or the address is wrong. Try again in a minute."), "") }
            let d = away(base, error, 0)
            if let c, UNREACHED.contains(c) { return (d, "") }
            return (J(d.map.filter { $0.key != "away" }), "")                                                // it broke off on the way: the PC may have taken it
        }
    }
    static func request(_ u: URL, _ k: String, _ wait: Double) -> URLRequest {
        var r = URLRequest(url: u, timeoutInterval: wait)
        r.httpShouldHandleCookies = false
        r.setValue("application/json", forHTTPHeaderField: "Accept")
        r.setValue("BUCS iPhone", forHTTPHeaderField: "User-Agent")
        if !k.isEmpty { r.setValue(k, forHTTPHeaderField: "Cookie") }
        return r
    }
    private static func given(_ h: HTTPURLResponse, _ u: URL) -> [String: String] {
        guard let s = h.value(forHTTPHeaderField: "Set-Cookie") else { return [:] }
        var out: [String: String] = [:]
        for c in HTTPCookie.cookies(withResponseHeaderFields: ["Set-Cookie": s], for: u) where ["bucs_phone", "bucs_session"].contains(c.name) { out[c.name] = c.value }
        return out
    }

    /// ONE SCAN: hands the code in, and only when the PC took it, this phone belongs to it. What was connected before stays until then.
    static func join(_ p: Pair, _ key: String, _ name: String) async -> J {
        let at = await Pair.resolve(p.host)
        if at.isEmpty { return away(p.base, URLError(.cannotFindHost), 0) }
        if !at.allSatisfy(Pair.inside) { return no("That address does not lead into your Tailscale, so nothing was sent there.") }
        let (d, pass) = await go(p.base, p.base == Keep.base ? cookies() : "", kept: false, 60, "POST", "/api/pair", json(["token": p.token, "key": key, "name": name]), "application/json")      // the PC's first certificate takes a while
        if d["ok"].yes && pass.isEmpty { return no("The PC answered without a pass. Is BUCS there older than 10.7?") }
        if d["ok"].yes { Keep.base = p.base; Keep.set("bucs_phone", pass); Keep.forget("bucs_session"); Keep.ended = false; Keep.open = false }
        return d
    }

    /// A file to the PC, or one from it: a piece at a time, so a long video needs no memory.
    static func upload(_ file: URL, name: String, size: Int64) async -> J {
        guard let u = URL(string: Keep.base + "/api/tray/file") else { return no("No PC is connected yet.") }
        var r = request(u, cookies(), 60)
        r.httpMethod = "POST"
        r.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type"); r.setValue("pc", forHTTPHeaderField: "X-To")
        r.setValue(name.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? "file", forHTTPHeaderField: "X-Name")
        do {
            let (b, a) = try await pc.upload(for: r, fromFile: file)
            let code = (a as? HTTPURLResponse)?.statusCode ?? 0, d = await parse(b)
            if code == 404 { return no("BUCS on your PC is older than 10.8. Update it there first.") }
            return code < 400 && d.has ? d : no(d["error"].str.isEmpty ? "The PC refused it." : d["error"].str)
        } catch { return no("The connection to your PC broke off. Nothing is left there; try again.") }
    }
    static func download(_ path: String) async -> URL? {
        guard let u = URL(string: Keep.base + path), let (f, a) = try? await pc.download(for: request(u, cookies(), 60)), (a as? HTTPURLResponse)?.statusCode == 200 else { return nil }
        return f
    }
    /// A public source on the open internet: no pass, no name, nothing about the operator.
    static func open(_ url: String, _ wait: Double = 12) async throws -> Data {
        guard let u = Address.web(url) else { throw URLError(.badURL) }
        var r = URLRequest(url: u, timeoutInterval: wait)
        r.setValue("Mozilla/5.0", forHTTPHeaderField: "User-Agent")
        let (b, a) = try await world.data(for: r)
        guard (a as? HTTPURLResponse)?.statusCode == 200, b.count <= most else { throw URLError(.badServerResponse) }
        return b
    }

    // ── the live line ──
    static func link() {
        guard known else { return }
        if running != nil { nap?.cancel(); return }                                                          // it may be resting between two tries: try now
        let my = UUID()
        turn = my; running = my
        Task {
            var rest = 1.5
            while turn == my, known {
                let t = Date(), refused = await listen(my)
                if turn != my { return }
                set(false)
                if refused { _ = await get("/api/mobile") }                                                  // it says whether the pass is over
                rest = Date().timeIntervalSince(t) > 20 ? 1.5 : min(rest * 2, 60)
                let ns = UInt64(rest * 1e9), n = Task { try? await Task.sleep(nanoseconds: ns); return }, a = Date()
                nap = n
                await n.value
                if Date().timeIntervalSince(a) < rest - 0.1 { rest = 1.5 }
            }
            if turn == my { turn = nil; running = nil }
        }
    }
    static func cut() { turn = nil; running = nil; nap?.cancel(); ws?.cancel(with: .goingAway, reason: nil); ws = nil; set(false) }
    private static func set(_ on: Bool) { if live != on { live = on; tell(J(["type": "line", "on": on])) } }
    static func tell(_ m: J) { for e in ears { e(m) } }

    /// Until the line breaks. true = the PC refused it.
    private static func listen(_ my: UUID) async -> Bool {
        let base = Keep.base
        guard let u = URL(string: base + "/ws"), var c = URLComponents(url: u, resolvingAgainstBaseURL: false) else { return false }
        if await !reaches(u) { if turn == my { why = away(base, nil, 0)["error"].str }; return false }
        if turn != my { return false }
        c.scheme = c.scheme == "https" ? "wss" : "ws"
        let t = pc.webSocketTask(with: request(c.url!, cookies(), 75))                                       // BUCS says something every five seconds
        t.maximumMessageSize = most
        ws = t; t.resume()
        var said = false
        do {
            while turn == my {
                let m = try await t.receive()
                if turn != my { break }
                if !said { said = true; why = ""; set(true) }
                switch m { case .string(let s): tell(J(data: Data(s.utf8))); case .data(let d): tell(J(data: d)); @unknown default: break }
            }
        } catch {
            if turn != my { return false }
            let code = (t.response as? HTTPURLResponse)?.statusCode ?? 0
            if !said, code == 401 || code == 403 { why = "The PC refused the live line."; return true }
            if let e = (error as? URLError)?.code, CERT.contains(e) { why = "The PC's certificate is not valid."; return false }
            why = away(base, error, code)["error"].str
            return said                                                                                      // a phone that was removed is cut off in the middle: ask why
        }
        t.cancel(with: .goingAway, reason: nil)
        return false
    }
}

/// Redirects are never followed to the PC (a login page is no answer), and elsewhere only to an encrypted address.
private final class Straight: NSObject, URLSessionTaskDelegate {
    let https: Bool
    init(https: Bool = false) { self.https = https }
    func urlSession(_ s: URLSession, task: URLSessionTask, willPerformHTTPRedirection r: HTTPURLResponse, newRequest n: URLRequest, completionHandler done: @escaping (URLRequest?) -> Void) { done(https && n.url?.scheme == "https" ? n : nil) }
}
final class Once: @unchecked Sendable {
    private let lock = NSLock()
    private var done = false
    func first() -> Bool { lock.lock(); defer { lock.unlock(); done = true }; return !done }
}
