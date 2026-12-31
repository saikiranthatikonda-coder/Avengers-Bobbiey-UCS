import XCTest
@testable import BUCS

/// The code of ONE SCAN decides which PC this phone obeys later: every way to slip another address in must fail. The same cases as PairTest.java.
final class PairTests: XCTestCase {
    let t = "abcdefghij_-ABCDEFGH12"
    var ok: String { "bucs://pair?pc=my-pc.tail1234.ts.net&t=" + t }

    func testLinks() throws {
        let p = try XCTUnwrap(Pair.read(ok))
        XCTAssertEqual([p.pc, p.token, p.name, p.base, p.host], ["my-pc.tail1234.ts.net", t, "MY-PC", "https://my-pc.tail1234.ts.net", "my-pc.tail1234.ts.net"])
        XCTAssertEqual(Pair.read("bucs://pair?pc=My-PC.tail1234.ts.net%3A8443&t=" + t)?.base, "https://my-pc.tail1234.ts.net:8443")
        XCTAssertEqual(Pair.read("bucs://pair?pc=a.b.ts.net:8443&t=" + t)?.host, "a.b.ts.net")
        XCTAssertEqual(Pair.read("bucs://pair?pc=a.b.ts.net:443&t=" + t)?.pc, "a.b.ts.net")
        func r(_ a: String, _ b: String) -> String { ok.replacingOccurrences(of: a, with: b) }
        for s in [nil, "", "bucs://pair", "bucs://connect?url=https://a.b.ts.net", ok + "x", ok + "&t=" + t, ok + "#x", r("ts.net", "ts.net.evil.com"), r("ts.net", "evil.com"), r("my-pc", "me@evil.com/"), r("my-pc", "evil.com%2F"), r("my-pc", "evil.com%23"),
                  r("ts.net", "ts.net:80"), r("ts.net", "ts.net/x"), r("my-pc", "m\u{443}-pc"), r("bucs:", "https:"), r("my-pc.tail1234.", ""), "bucs://pair?t=" + t + "&pc=my-pc.tail1234.ts.net", String(ok.dropLast()), r("my-pc", " my-pc"), ok + "\n", "\n" + ok] { XCTAssertNil(Pair.read(s), s ?? "nil") }
    }
    func testTheCodeItself() {
        XCTAssertEqual(Pair.scan("https://my-pc.tail1234.ts.net/pair#" + t), Pair.read(ok))
        XCTAssertEqual(Pair.scan("https://my-pc.tail1234.ts.net:8443/pair#" + t)?.pc, "my-pc.tail1234.ts.net:8443")
        XCTAssertEqual(Pair.scan(ok), Pair.read(ok))
        for s in ["http://my-pc.tail1234.ts.net/pair#" + t, "https://my-pc.tail1234.ts.net/m#" + t, "https://my-pc.tail1234.ts.net.evil.com/pair#" + t, "https://a@b.c.ts.net/pair#" + t, "https://my-pc.tail1234.ts.net:80/pair#" + t, "https://my-pc.tail1234.ts.net/pair#" + t + "\n", "WIFI:S:x;;", ""] { XCTAssertNil(Pair.scan(s), s) }
    }
    func testInsideTailscale() {
        func v6(_ last: UInt8) -> [UInt8] { [0xfd, 0x7a, 0x11, 0x5c, 0xa1, last] + [UInt8](repeating: 0, count: 9) + [1] }
        for a: [UInt8] in [[100, 64, 0, 0], [100, 127, 255, 255], v6(0xe0)] { XCTAssertTrue(Pair.inside(a)) }
        for a: [UInt8] in [[100, 63, 255, 255], [100, 128, 0, 0], [127, 0, 0, 1], [192, 168, 1, 5], v6(0xe1), []] { XCTAssertFalse(Pair.inside(a)) }
    }
    func testAddresses() {
        let good = ["pc.tail1234.ts.net/m": "https://pc.tail1234.ts.net", " https://PC.example.com:8443/x ": "https://pc.example.com:8443", "192.168.1.5:8765": "http://192.168.1.5:8765", "http://10.0.0.2": "http://10.0.0.2", "127.0.0.1:8000": "http://127.0.0.1:8000", "172.31.0.9": "http://172.31.0.9"]
        for (a, b) in good { XCTAssertEqual(Address.clean(a), b, a) }
        for a in ["", "http://example.com", "http://8.8.8.8", "http://172.32.0.1", "https://me@evil.com", "javascript:alert(1)", "file:///etc/passwd", "https://пк.рф", "ftp://10.0.0.1", "http://192.168.1.5.evil.com", "https://"] { XCTAssertNil(Address.clean(a), a) }
        XCTAssertTrue(Address.safe("https://pc.ts.net")); XCTAssertTrue(Address.safe("http://127.0.0.1:80")); XCTAssertFalse(Address.safe("http://192.168.1.5")); XCTAssertFalse(Address.safe("http://127.0.0.1.evil.com"))
        XCTAssertTrue(Address.tail("https://pc.tail1234.ts.net:8443")); XCTAssertFalse(Address.tail("https://ts.net.evil.com"))
    }
    func testOnlyEncryptedPagesGoToTheBrowser() {
        XCTAssertNotNil(Address.web("https://example.com/a?b=c"))
        for s in ["http://example.com", "javascript:alert(1)", "tel:112", "bucs://pair", "file:///x", "https://", ""] { XCTAssertNil(Address.web(s), s) }
    }
    func testKeys() { let a = Pair.key(), b = Pair.key(); XCTAssertTrue(a.full("[0-9a-f]{48}")); XCTAssertNotEqual(a, b) }
}
