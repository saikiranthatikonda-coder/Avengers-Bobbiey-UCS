import Foundation

/// What the PC and the open sources say, without a fixed form: what is missing is empty, never a crash.
struct J {
    let raw: Any?
    init(_ raw: Any?) { self.raw = raw is NSNull ? nil : raw }
    init(data: Data) { self.init(try? JSONSerialization.jsonObject(with: data, options: [.fragmentsAllowed])) }

    subscript(_ k: String) -> J { J((raw as? [String: Any])?[k]) }
    subscript(_ i: Int) -> J { let a = raw as? [Any] ?? []; return J(i >= 0 && i < a.count ? a[i] : nil) }
    var has: Bool { raw != nil }
    var str: String {
        if let s = raw as? String { return s }
        guard let n = raw as? NSNumber else { return "" }
        return CFGetTypeID(n) == CFBooleanGetTypeID() ? (n.boolValue ? "true" : "false") : n.stringValue
    }
    var num: Double? { (raw as? NSNumber)?.doubleValue }
    var int: Int { let n = num ?? 0; return n.isFinite && abs(n) < 1e15 ? Int(n) : 0 }
    var yes: Bool { (raw as? NSNumber)?.boolValue ?? false }
    var list: [J] { (raw as? [Any] ?? []).map { J($0) } }
    var map: [String: Any] { raw as? [String: Any] ?? [:] }
    func same(_ o: J) -> Bool { NSArray(array: [raw ?? NSNull()]).isEqual(to: [o.raw ?? NSNull()]) }
}

/// Patterns the way Java and Android read them (ICU does, Swift's own Regex has no look-behind), so that both apps can share one table of sentences.
struct Hit {
    let parts: [String?], start: Int, end: Int, all: String
    subscript(_ i: Int) -> String? { i < parts.count ? parts[i] : nil }
}

enum Rx {
    private static let lock = NSLock()
    private static var kept: [String: NSRegularExpression] = [:]
    static private(set) var broken: [String] = []
    static func re(_ p: String, _ i: Bool) -> NSRegularExpression {
        lock.lock(); defer { lock.unlock() }
        let k = (i ? "i" : "-") + p
        if let r = kept[k] { return r }
        do { kept[k] = try NSRegularExpression(pattern: p, options: i ? [.caseInsensitive] : []) } catch { broken.append("\(p.prefix(60)) \((error as NSError).userInfo)"); kept[k] = try! NSRegularExpression(pattern: "(?!)") }      // fits nowhere; the tests look that there is none
        return kept[k]!
    }
}

extension String {
    private var whole: NSRange { NSRange(location: 0, length: (self as NSString).length) }
    private func hit(_ m: NSTextCheckingResult) -> Hit {
        let s = self as NSString
        return Hit(parts: (0..<m.numberOfRanges).map { m.range(at: $0).location == NSNotFound ? nil : s.substring(with: m.range(at: $0)) }, start: m.range.location, end: m.range.location + m.range.length, all: s.substring(with: m.range))
    }
    /// The first place where the pattern fits.
    func find(_ p: String, i: Bool = true) -> Hit? { Rx.re(p, i).firstMatch(in: self, range: whole).map(hit) }
    func finds(_ p: String, i: Bool = true) -> [Hit] { Rx.re(p, i).matches(in: self, range: whole).map(hit) }
    func has(_ p: String, i: Bool = true) -> Bool { Rx.re(p, i).firstMatch(in: self, range: whole) != nil }
    /// The whole text fits, not only a part of it.
    func full(_ p: String, i: Bool = false) -> Bool { Rx.re(#"\A(?:"# + p + #")\z"#, i).firstMatch(in: self, range: whole) != nil }
    func sub(_ p: String, _ with: String, i: Bool = false) -> String { Rx.re(p, i).stringByReplacingMatches(in: self, range: whole, withTemplate: with) }
    func sub1(_ p: String, _ with: String, i: Bool = false) -> String {
        guard let m = Rx.re(p, i).firstMatch(in: self, range: whole) else { return self }
        return (self as NSString).replacingCharacters(in: m.range, with: Rx.re(p, i).replacementString(for: m, in: self, offset: 0, template: with))
    }
    /// By UTF-16 places, as the patterns count.
    func cut(_ a: Int, _ b: Int? = nil) -> String { let s = self as NSString, e = min(b ?? s.length, s.length); return a < e ? s.substring(with: NSRange(location: a, length: e - a)) : "" }
    var len: Int { (self as NSString).length }
    var tidy: String { trimmingCharacters(in: .whitespacesAndNewlines) }
    func first(_ n: Int) -> String { count > n ? String(prefix(n)) : self }
}
