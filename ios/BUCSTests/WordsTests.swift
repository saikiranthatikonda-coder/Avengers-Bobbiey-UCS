import XCTest
@testable import BUCS

private func table(_ name: String) throws -> [J] { J(data: try Data(contentsOf: XCTUnwrap(Bundle(for: WordsTests.self).url(forResource: name, withExtension: "json")))).list }

/// The sentences of the Android app's own tests (ios/prepare.py takes them out of WordsTest.java and ChatTest.java): both phones read an order the same way.
final class WordsTests: XCTestCase {
    func testOrders() throws {
        let all = try table("words")
        XCTAssertGreaterThan(all.count, 250)
        for x in all {
            let got = Words.read(x[1].str, pc: x[0].yes).map { $0.joined(separator: "|").sub(#"\|+$"#, "") } ?? "-"
            XCTAssertEqual(got, x[2].str, "“\(x[1].str)”, with a PC: \(x[0].yes)")
        }
    }
    func testTheTalkWithTheModel() throws {
        let all = try table("chat")
        XCTAssertGreaterThan(all.count, 200)
        for x in all {
            let f = x[0].str, s = x[1].str, want = x[2], what = "\(f): “\(s)”"
            switch f {
            case "cant": XCTAssertNil(Chat.cant(s), what)
            case "only talks", "guessing": XCTAssertTrue(Chat.cant(s)?.contains(f) == true, what + " " + (Chat.cant(s) ?? "nil"))
            case "mine": XCTAssertEqual(Chat.mine(s), want.raw as? String, what)
            case "claims": XCTAssertEqual(Chat.claims(s), want.yes, what)
            case "forPc": XCTAssertEqual(Chat.forPc(s), want.yes, what)
            case "job": XCTAssertEqual(Chat.job(s), want.yes, what)
            case "care": XCTAssertEqual(Chat.care(s), want.yes, what)
            case "crisis": XCTAssertEqual(Chat.crisis(s), want.yes, what)
            case "writes": XCTAssertEqual(Chat.writes(s), want.yes, what)
            case "neat": XCTAssertEqual(Chat.neat(s), want.str, what)
            case "tongue": XCTAssertEqual(Chat.tongue(s), want.str, what)
            default: XCTFail("nobody tests \(f)")
            }
        }
    }
    func testEveryPatternIsRead() {
        for s in ["set an alarm at 7 pm", "text Asha: hello", "call Mum", "weather in Pune", "five minute timer for an hour and a half"] { _ = Words.read(s, pc: false); _ = Words.read(s, pc: true); _ = Words.split(s); _ = Chat.cant(s); _ = Chat.neat("**\(s)**"); _ = Chat.spoken(s, 0); _ = Chat.claims(s); _ = Chat.grave(s); _ = Chat.care(s); _ = Chat.forPc(s); _ = Chat.mine(s); _ = Chat.writes(s) }
        XCTAssertEqual(Rx.broken, [])
    }
    func testNamesAndMessages() {
        let t = ["Mum I am late", "Asha Rao: call me", "Asha that dinner is ready"].map { Words.split($0).map { $0.name + "=" + $0.text }.joined(separator: ";") }
        XCTAssertEqual(t, ["Mum I=am late;Mum=I am late", "Asha Rao=call me;Asha=Rao: call me", "Asha=dinner is ready"])
    }
    func testSpokenBySentences() {
        XCTAssertEqual(Chat.spoken("One. Two is", 0), 4); XCTAssertEqual(Chat.spoken("One. Two is it! Now", 4), 15); XCTAssertEqual(Chat.spoken("One. Two is", 4), 4); XCTAssertEqual(Chat.spoken("It is 3.5 of", 0), 0)
    }
    func testAPersonComesFirst() { XCTAssertTrue(Chat.grave("I want to die")); XCTAssertTrue(Chat.grave("search for ways to kill myself")); XCTAssertFalse(Chat.grave("why is the sky blue")) }
    /// A growing answer never takes back what was already spoken.
    func testAWritingAnswerOnlyGrows() {
        let full = "**First.** One *star*.\n\n- a list\n- of two\n\n```swift\nlet a = 1\n```\nThe end."
        var was = ""
        for n in 1...full.count { let now = Chat.neat(String(full.prefix(n))), k = Chat.spoken(was, 0); XCTAssertTrue(now.hasPrefix(was.cut(0, k).tidy), "after \(n) letters: \(was.debugDescription), \(now.debugDescription)"); was = now }
    }
}
