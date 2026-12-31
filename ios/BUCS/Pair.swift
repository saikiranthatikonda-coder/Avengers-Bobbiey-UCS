import Foundation

/// Addresses: which ones BUCS uses at all.
enum Address {
    /// "pc.tail1234.ts.net/m" → "https://pc.tail1234.ts.net"; nil when it is no address, or an unencrypted one outside the home network.
    static func clean(_ said: String) -> String? {
        var s = said.tidy
        if s.isEmpty { return nil }
        if !s.contains("://") { s = (home(String(s.prefix { $0 != ":" && $0 != "/" })) ? "http://" : "https://") + s }
        guard let u = URLComponents(string: s, encodingInvalidCharacters: false), let k = u.scheme?.lowercased(), let h = u.host?.lowercased(), u.user == nil, u.password == nil, h.full("[a-z0-9.-]+"), k == "https" || k == "http" && home(h) else { return nil }
        return "\(k)://\(h)" + (u.port.map { ":\($0)" } ?? "")
    }
    static func home(_ h: String) -> Bool { h == "localhost" || h.full(#"(127|10)(\.\d{1,3}){3}|192\.168(\.\d{1,3}){2}|172\.(1[6-9]|2\d|3[01])(\.\d{1,3}){2}"#) }
    static func tail(_ base: String) -> Bool { base.full(#"https://[^/]*\.ts\.net(?::\d+)?"#) }
    /// Nobody on the way can read along.
    static func safe(_ base: String) -> Bool { base.hasPrefix("https:") || base.full(#"http://127\.0\.0\.1(?::\d+)?"#) }
    /// Without the "https://".
    static func short(_ base: String) -> String { base.sub("^https?://", "") }
    /// The only pages the app hands to the browser.
    static func web(_ s: String) -> URL? { s.hasPrefix("https://") ? URL(string: s).flatMap { $0.host?.isEmpty == false ? $0 : nil } : nil }
}

/// ONE SCAN: what the PC's code may say, and nothing else.
struct Pair: Equatable {
    let pc: String, token: String
    private static let NAME = #"([A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){1,3}\.ts\.net)"#

    /// The link of the PC's page: bucs://pair?pc=…&t=…
    static func read(_ link: String?) -> Pair? { make(link, "bucs://pair\\?pc=" + NAME + "(?:(?::|%3A)(443|8443))?&t=([A-Za-z0-9_-]{22})") }
    /// The square code itself, seen by the camera inside the app: https://<pc>.ts.net/pair#…
    static func scan(_ code: String?) -> Pair? { make(code, "https://" + NAME + "(?::(443|8443))?/pair#([A-Za-z0-9_-]{22})") ?? read(code) }
    private static func make(_ s: String?, _ p: String) -> Pair? {
        guard let s, s.full(p), let m = s.find(p, i: false) else { return nil }
        return Pair(pc: m[1]!.lowercased() + (m[2] == "8443" ? ":8443" : ""), token: m[3]!)
    }
    var base: String { "https://" + pc }
    var host: String { String(pc.prefix { $0 != ":" }) }
    var name: String { String(pc.prefix { $0 != "." }).uppercased() }

    /// Is this an address inside Tailscale (100.64.0.0/10 or fd7a:115c:a1e0::/48, tailscale.com/kb/1015)? The code goes nowhere else.
    static func inside(_ a: [UInt8]) -> Bool { a.count == 4 ? a[0] == 100 && a[1] & 192 == 64 : a.count == 16 && a[0..<6] == [0xfd, 0x7a, 0x11, 0x5c, 0xa1, 0xe0] }
    /// 48 letters that this phone keeps for a second try when the PC's answer was lost.
    static func key() -> String { var g = SystemRandomNumberGenerator(); return (0..<24).map { _ in String(format: "%02x", UInt8.random(in: 0...255, using: &g)) }.joined() }
    /// Every address behind this name. Empty: the name is not known.
    static func resolve(_ host: String) async -> [[UInt8]] {
        await Task.detached {
            var hint = addrinfo(), first: UnsafeMutablePointer<addrinfo>?, out: [[UInt8]] = []
            hint.ai_socktype = SOCK_STREAM
            guard getaddrinfo(host, "443", &hint, &first) == 0 else { return [] }
            defer { freeaddrinfo(first) }
            var p = first
            while let a = p?.pointee { if let b = bytes(a.ai_addr) { out.append(b) }; p = a.ai_next }
            return out
        }.value
    }
    static func bytes(_ s: UnsafeMutablePointer<sockaddr>?) -> [UInt8]? {
        guard let s else { return nil }
        if Int32(s.pointee.sa_family) == AF_INET { return s.withMemoryRebound(to: sockaddr_in.self, capacity: 1) { withUnsafeBytes(of: $0.pointee.sin_addr) { Array($0) } } }
        if Int32(s.pointee.sa_family) == AF_INET6 { return s.withMemoryRebound(to: sockaddr_in6.self, capacity: 1) { withUnsafeBytes(of: $0.pointee.sin6_addr) { Array($0) } } }
        return nil
    }
}
