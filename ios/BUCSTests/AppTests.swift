import SwiftUI
import XCTest
@testable import BUCS

@MainActor final class AppTests: XCTestCase {
    /// What comes from outside is never an order and never sends anything: it fills LINK, and a person presses.
    func testLinksFromOutsideOnlyFill() throws {
        let b = Bucs.me
        try XCTSkipIf(b.known, "this simulator is connected")
        let n = b.chat.count
        for s in ["bucs://order?text=torch%20on", "bucs://say/torch%20on", "https://example.com", "bucs://pair?pc=evil.com&t=abcdefghij_-ABCDEFGH12", "bucs://connect?url=http://evil.com", "bucs://"] { b.came(URL(string: s)!) }
        XCTAssertEqual(b.chat.count, n); XCTAssertNil(b.pair); XCTAssertEqual(b.typed, "")
        b.came(URL(string: "bucs://connect?url=https%3A%2F%2Fpc.tail1234.ts.net")!)
        XCTAssertEqual(b.typed, "https://pc.tail1234.ts.net"); XCTAssertTrue(b.fromLink); XCTAssertEqual(b.tab, 4); XCTAssertEqual(Keep.base, "")
        b.came(URL(string: "bucs://pair?pc=my-pc.tail1234.ts.net&t=abcdefghij_-ABCDEFGH12")!)
        XCTAssertEqual(b.pair?.pc, "my-pc.tail1234.ts.net"); XCTAssertFalse(b.joining); XCTAssertEqual(Keep.base, "")
        b.pair = nil
    }
    func testAnEarlyYesDoesNotCount() {
        let t = Date()
        XCTAssertTrue(Bucs.early(t, t.addingTimeInterval(0.59))); XCTAssertFalse(Bucs.early(t, t.addingTimeInterval(0.61)))
        XCTAssertTrue(Bucs.early(t, t.addingTimeInterval(-5)), "a clock that went back is no yes")
    }
    /// The words of the small buttons are a fixed table; one it does not know does nothing.
    func testUnknownWordsDoNothing() {
        let b = Bucs.me, n = b.chat.count, tab = b.tab, was = UIPasteboard.general.changeCount
        b.act("run", "rm -rf /"); b.act("", ""); b.act("go", "../etc"); b.act("go", "p_x' or 1"); b.act("open", "javascript:alert(1)"); b.act("open", "tel:112")
        XCTAssertEqual(b.chat.count, n); XCTAssertEqual(b.tab, tab); XCTAssertEqual(b.section, ""); XCTAssertNil(b.box); XCTAssertEqual(UIPasteboard.general.changeCount, was)
    }
    func testTheListOfSections() {
        XCTAssertGreaterThan(Bucs.me.sections["groups"].list.flatMap { $0["items"].list }.count, 50)
        XCTAssertFalse(Bucs.good(J(["groups": []]))); XCTAssertFalse(Bucs.good(J(["groups": [["name": "X", "items": []]]]))); XCTAssertFalse(Bucs.good(J(["groups": [["name": "X", "items": [["title": "no key"]]]]])))
        XCTAssertTrue(Bucs.good(J(["groups": [["name": "X", "items": [["key": "a", "title": "A"]]]]])))
    }

    // ── the pass ──
    func testThePassIsInTheKeychainOnly() throws {
        let was = Keep.pass("bucs_session")
        defer { Keep.set("bucs_session", was) }
        Keep.set("bucs_session", "a-made-up-pass-4711")
        XCTAssertFalse(Keep.refused, "the Keychain refused it")
        var q = Keep.query("bucs_session"), out: AnyObject?
        q[kSecReturnAttributes as String] = true; q[kSecReturnData as String] = true
        XCTAssertEqual(SecItemCopyMatching(q as CFDictionary, &out), errSecSuccess)
        let a = try XCTUnwrap(out as? [String: Any])
        XCTAssertEqual(String(decoding: try XCTUnwrap(a[kSecValueData as String] as? Data), as: UTF8.self), "a-made-up-pass-4711")
        XCTAssertEqual(a[kSecAttrAccessible as String] as? String, kSecAttrAccessibleWhenUnlockedThisDeviceOnly as String)
        XCTAssertFalse("\(UserDefaults.standard.dictionaryRepresentation())".contains("4711"))
        XCTAssertTrue(Net.cookies().contains("bucs_session=a-made-up-pass-4711"))
        XCTAssertNil(Net.request(URL(string: "https://example.com")!, "", 5).value(forHTTPHeaderField: "Cookie"))
        Keep.forget("bucs_session")
        XCTAssertEqual(SecItemCopyMatching(Keep.query("bucs_session") as CFDictionary, nil), errSecItemNotFound)
    }
    /// The code goes into Tailscale or nowhere: "localhost.…" style names that lead elsewhere are refused before anything is sent.
    func testTheCodeGoesNowhereElse() async {
        let p = Pair(pc: "no-such-pc.tail0000.ts.net", token: "abcdefghij_-ABCDEFGH12"), d = await Net.join(p, Pair.key(), "test")
        XCTAssertFalse(d["ok"].yes); XCTAssertFalse(d["error"].str.isEmpty); XCTAssertEqual(Keep.pass("bucs_phone"), "")
    }

    // ── orders ──
    func testTheNextTime() {
        var c = Calendar(identifier: .gregorian); c.timeZone = TimeZone(identifier: "Asia/Kolkata")!
        let now = c.date(from: DateComponents(year: 2026, month: 12, day: 30, hour: 7, minute: 0))!
        func at(_ h: Int, _ m: Int, _ d: String) -> [Int] { let x = c.dateComponents([.day, .hour, .minute], from: Orders.next(h, m, d, from: now, c)); return [x.day!, x.hour!, x.minute!] }
        XCTAssertEqual(at(6, 30, ""), [31, 6, 30]); XCTAssertEqual(at(8, 0, ""), [30, 8, 0]); XCTAssertEqual(at(8, 0, "tomorrow"), [31, 8, 0]); XCTAssertEqual(at(6, 0, "tomorrow"), [31, 6, 0]); XCTAssertEqual(at(7, 0, ""), [31, 7, 0])
        XCTAssertEqual(Orders.span(125), "2 minutes 5 seconds"); XCTAssertEqual(Orders.span(3600), "1 hour")
    }
    func testACallIsOnlyPrepared() async {
        let d = await Orders.run("call 14416", pc: false)
        XCTAssertEqual(d?.button?.0, "CALL 14416")
        guard case .url(let u)? = d?.button?.1 else { return XCTFail("no button") }
        XCTAssertEqual(u.absoluteString, "tel:14416")
    }
    func testWhatIOSDoesNotAllowIsSaid() async {
        for (s, w) in ["louder": "Only you can change the volume", "open the camera": "lets no app open the Camera", "open wifi": "only the page of BUCS"] { let d = await Orders.run(s, pc: false); XCTAssertTrue(d?.say.contains(w) == true, "\(s): \(d?.say ?? "nil")") }
        let t = await Orders.run("torch on", pc: false)
        XCTAssertEqual(t?.say, "This phone has no torch.")                 // true on a simulator
    }
    func testWithAPcOnlyWhatMeansThePhoneIsDoneHere() async { let d = await Orders.run("volume up", pc: true); XCTAssertNil(d) }

    // ── what is kept and read ──
    func testNotes() throws {
        let was = Notes.file; defer { Notes.file = was }
        Notes.file = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString + ".json")
        XCTAssertEqual(Notes.add("oat milk"), "Noted on this phone."); XCTAssertEqual(Notes.add("rent"), "Noted on this phone."); XCTAssertEqual(Notes.all.map(\.text), ["rent", "oat milk"])
        XCTAssertTrue(Notes.drop(0)); XCTAssertEqual(Notes.all.map(\.text), ["oat milk"]); XCTAssertTrue(Notes.drop(0)); XCTAssertFalse(Notes.drop(0))
        try Data("broken".utf8).write(to: Notes.file)
        _ = Notes.add("new")
        XCTAssertEqual(try String(contentsOf: Notes.file.deletingPathExtension().appendingPathExtension("unread.json"), encoding: .utf8), "broken", "a file nobody can read is set aside")
        for i in 1..<Notes.full { _ = Notes.add("\(i)") }
        XCTAssertTrue(Notes.add("one too many").hasPrefix("Not saved")); XCTAssertEqual(Notes.all.count, Notes.full)
    }
    func testHeadlines() throws {
        let x = #"<?xml version="1.0"?><rss><channel><title>Feed</title><item><title>Rain &amp; wind in Pune - Test Post</title><source url="x">Test Post</source><link>https://example.com/1</link><pubDate>Tue, 29 Dec 2026 10:00:00 GMT</pubDate></item><item><title>No time</title><link>javascript:alert(1)</link><pubDate>yesterday</pubDate></item></channel></rss>"#
        let a = try Feed.read(Data(x.utf8))
        XCTAssertEqual(a.map { $0["title"] as? String }, ["Rain & wind in Pune", "No time"]); XCTAssertEqual(a[0]["sub"] as? String, "Test Post"); XCTAssertEqual(a[1]["tag"] as? String, "", "no time is better than a wrong one")
        XCTAssertThrowsError(try Feed.read(Data("<html".utf8)))
    }
    func testWhatASourceLeftOutIsNotTold() {
        let d = J(data: Data(#"{"code":null,"wet":null,"sun":0,"dry":0}"#.utf8))
        XCTAssertEqual(Here.sky(d["code"]), "not told"); XCTAssertEqual(Here.sky(d["sun"]), "clear")
        XCTAssertEqual(Here.share("humidity", d["wet"])["v"] as? String, "not told"); XCTAssertNil(Here.share("humidity", d["wet"])["pct"]); XCTAssertEqual(Here.share("rain", d["dry"])["v"] as? String, "0%")
    }
    func testNamesFit() { XCTAssertEqual(Here.fits("asha rao", "asha rao"), 3); XCTAssertEqual(Here.fits("asha rao", "rao"), 2); XCTAssertEqual(Here.fits("asha rao", "ash"), 1); XCTAssertEqual(Here.fits("asha rao", "as"), 0); XCTAssertEqual(Here.fits("tasha", "asha"), 0) }
    func testFilesFromThePc() async throws {
        let d = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        try FileManager.default.createDirectory(at: d, withIntermediateDirectories: true)
        for (n, w) in ["../../evil.txt": "_.._evil.txt", "a.txt": "a.txt", ".hidden": "hidden", "": "file", "/etc/passwd": "_etc_passwd"] { let u = Tray.place(n, in: d); XCTAssertEqual(u.lastPathComponent, w); XCTAssertEqual(u.deletingLastPathComponent().standardizedFileURL.path, d.standardizedFileURL.path) }
        try Data("abc".utf8).write(to: d.appending(path: "a.txt"))
        XCTAssertEqual(Tray.place("a.txt", in: d).lastPathComponent, "a 2.txt")
        let h = await Tray.hash(d.appending(path: "a.txt"))
        XCTAssertEqual(h, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
    }
    func testAnythingFromOutsideIsReadWithoutACrash() {
        for s in ["", "null", "[1,2", "[]", "{\"a\":{\"b\":[1,null,\"x\",true]}}"] { let j = J(data: Data(s.utf8)); XCTAssertEqual(j["a"]["b"][9]["c"].str, ""); XCTAssertEqual(j[-1].int, 0) }
        let j = J(data: Data("{\"n\":1e300,\"t\":true,\"i\":3,\"z\":null}".utf8))
        XCTAssertEqual(j["n"].int, 0); XCTAssertEqual(j["t"].str, "true"); XCTAssertEqual(j["i"].str, "3"); XCTAssertFalse(j["z"].has)
        XCTAssertTrue(J(["a": [1, 2]]).same(J(["a": [1, 2]]))); XCTAssertFalse(J(["a": [1, 2]]).same(J(["a": [1, 3]]))); XCTAssertFalse(J(nil).same(J([])))
    }

    // ── sound and pictures ──
    func testTheSoundAndTheWav() {
        let d = Bell.tone()
        XCTAssertEqual(d.count, 44 + 2 * 22050); XCTAssertEqual(String(decoding: d[0..<4], as: UTF8.self), "RIFF"); XCTAssertEqual(String(decoding: d[8..<16], as: UTF8.self), "WAVEfmt ")
        XCTAssertNoThrow(try AVFoundationPlayer.opens(d))
        XCTAssertTrue(d[44...].contains { $0 != 0 })
    }
    func testTheLettersAndTheLandAreInTheApp() async {
        for f in ["Orbitron-Bold", "Rajdhani-Medium", "Rajdhani-Bold"] { XCTAssertNotNil(UIFont(name: f, size: 12), f) }
        let p = await Land.shared.path
        XCTAssertTrue(p.contains(CGPoint(x: 78, y: -20), eoFill: true), "India is land"); XCTAssertFalse(p.contains(CGPoint(x: 75, y: 20), eoFill: true), "the Indian Ocean is not"); XCTAssertTrue(p.contains(CGPoint(x: -100, y: -45), eoFill: true)); XCTAssertFalse(p.contains(CGPoint(x: -30, y: -40), eoFill: true))
        XCTAssertTrue(BrainPage.notices.contains("SIL Open Font License") && BrainPage.notices.contains("Natural Earth"))
    }
    /// The face in every mood is really drawn, and no two moods look the same.
    func testTheFaceInEveryMood() throws {
        var seen: [Data: String] = [:]
        let all: [(String, Face)] = [("rest", Face(t: 1, still: true)), ("happy", Face(t: 1, mood: "happy", still: true)), ("sad", Face(t: 1, mood: "sad", still: true)), ("giggle", Face(t: 1, mood: "giggle", still: true)), ("asks", Face(t: 1, ask: true, still: true)), ("works", Face(t: 1, busy: true, still: true)), ("listens", Face(t: 1, voice: "listen", level: 0.8, still: true)), ("speaks", Face(t: 1, voice: "speak", level: 0.8, still: true)), ("blinks", Face(t: 4.35)), ("looks", Face(t: 1, look: CGPoint(x: 0.8, y: 0.4), away: false)), ("doom", Face(t: 1, color: Ui.agent("doom"), still: true))]
        for (n, f) in all {
            let r = ImageRenderer(content: Canvas { c, s in f.draw(&c, s) }.frame(width: 200, height: 200).background(Ui.ground))
            let i = try XCTUnwrap(r.uiImage, n), d = try XCTUnwrap(i.pngData())
            XCTAssertNil(seen[d], "\(n) looks like \(seen[d] ?? "")"); seen[d] = n
            let a = XCTAttachment(image: i); a.name = "face-" + n; a.lifetime = .keepAlways; add(a)
        }
    }
}
import AVFoundation
enum AVFoundationPlayer { static func opens(_ d: Data) throws { let p = try AVAudioPlayer(data: d); if abs(p.duration - 1) > 0.01 { throw URLError(.cannotDecodeContentData) } } }
