import XCTest

/// Uses the app like a person would: taps, types, reads the screen, takes pictures. tools/real_iphone.py starts it beside a real BUCS server and does what happens at the PC.
final class UseTests: XCTestCase {
    private let app = XCUIApplication(), home = XCUIApplication(bundleIdentifier: "com.apple.springboard")
    private var env: [String: String] { ProcessInfo.processInfo.environment }

    override func setUpWithError() throws {
        try XCTSkipIf(env["STAGE"] == nil, "started by tools/real_iphone.py only")
        continueAfterFailure = true
        app.launchEnvironment["BUCS_CALM"] = "1"
    }

    // ── the other side: the tool that plays the PC ──
    @discardableResult private func stage(_ what: String, _ o: [String: Any] = [:]) -> [String: Any] {
        var r = URLRequest(url: URL(string: env["STAGE"]! + "/" + what)!, timeoutInterval: 190), out: [String: Any] = [:]
        r.httpMethod = "POST"; r.httpBody = try? JSONSerialization.data(withJSONObject: o)
        let e = expectation(description: what)
        URLSession.shared.dataTask(with: r) { d, _, x in out = d.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] } ?? ["error": "\(String(describing: x))"]; e.fulfill() }.resume()
        wait(for: [e], timeout: 200)
        return out
    }
    private func note(_ what: String, _ ok: Bool, _ seen: String = "") { stage("note", ["what": what, "ok": ok, "seen": String(seen.prefix(500))]); if !ok { pic("wrong-\(Int(Date().timeIntervalSince1970) % 100000)") } }
    private func pic(_ name: String) { try? XCUIScreen.main.screenshot().pngRepresentation.write(to: URL(fileURLWithPath: env["SHOTS"]! + "/" + name + ".png")) }

    // ── hands and eyes ──
    private func any(_ s: String, _ from: XCUIElement? = nil) -> XCUIElement { (from ?? app).descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS[c] %@", s)).firstMatch }
    private func sees(_ s: String, _ t: Double = 15) -> Bool { any(s).waitForExistence(timeout: t) }
    private func words() -> String {
        guard let s = try? app.snapshot() else { return "" }
        var out: [String] = []
        func go(_ e: XCUIElementSnapshot) { if !e.label.isEmpty && e.label != out.last { out.append(e.label) }; e.children.forEach(go) }
        go(s)
        return out.joined(separator: " | ")
    }
    /// One press opens the page. It is waited for: otherwise what follows would look at the page before. A press that is lost is a fault, not repeated.
    private func tab(_ i: Int) {
        let b = app.buttons["tab\(i)"]; b.tap()
        let end = Date() + 12
        while !b.isSelected { if Date() > end { note("one press opens the page \(i)", false, words()); return }; Thread.sleep(forTimeInterval: 0.2) }
    }
    @discardableResult private func press(_ s: String, _ t: Double = 8) -> Bool { let b = app.buttons[s].firstMatch; if !b.waitForExistence(timeout: t) { note("there is a button “\(s)”", false, words()); return false }; b.tap(); return true }
    private func say(_ s: String) { let f = app.textFields["Ask or order anything"]; if !f.waitForExistence(timeout: 8) { note("the order bar is there", false, words()); return }; f.tap(); f.typeText(s + "\n") }
    private func write(_ field: XCUIElement, _ s: String) {
        field.tap()
        if let v = field.value as? String, !v.isEmpty, v != field.placeholderValue { field.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: v.count)) }
        field.typeText(s)
    }
    /// iOS asks the person: yes.
    private func allow(_ t: Double = 4) { for n in ["Allow", "Allow While Using App", "Allow Full Access", "OK"] { let b = home.buttons[n].firstMatch; if b.waitForExistence(timeout: n == "Allow" ? t : 0.4) { b.tap(); return } } }
    /// Nothing lies on something else, nothing sticks out of the screen.
    private func clean(_ page: String) {
        guard let s = try? app.snapshot() else { note("\(page): the screen can be read", false); return }
        let w = s.frame
        var all: [(String, CGRect)] = [], bad: [String] = []
        let kinds: Set<XCUIElement.ElementType> = [.button, .textField, .secureTextField, .switch, .staticText]
        func go(_ e: XCUIElementSnapshot, _ clip: CGRect, _ inside: Bool) {
            let c = e.elementType == .scrollView ? clip.intersection(e.frame) : clip, f = e.frame.intersection(clip), leaf = kinds.contains(e.elementType) && !inside && !e.label.isEmpty
            if leaf, !f.isNull, f.width > 1, f.height > 1 { all.append((e.label, f)); if e.frame.minX < w.minX - 1 || e.frame.maxX > w.maxX + 1 { bad.append("“\(e.label.prefix(40))” sticks out: \(Int(e.frame.minX)) to \(Int(e.frame.maxX))") } }
            e.children.forEach { go($0, c, inside || leaf) }
        }
        go(s, w, false)
        for i in all.indices { for j in all.indices where j > i { let x = all[i].1.intersection(all[j].1); if !x.isNull && x.width > 2 && x.height > 2 { bad.append("“\(all[i].0.prefix(30))” over “\(all[j].0.prefix(30))”: \(Int(x.width)) × \(Int(x.height))") } } }
        note("\(page): nothing overlaps or sticks out", bad.isEmpty && all.count > 5, bad.isEmpty ? "\(all.count) pieces" : bad.prefix(6).joined(separator: "; "))
    }
    private func start(_ more: [String: String] = [:], _ args: [String] = []) { app.launchEnvironment.merge(more) { _, b in b }; app.launchArguments = args; app.launch() }

    // ── a phone without a PC ──
    func testAlone() {
        start(["BUCS_TEST_MIND": "A black hole is a place where gravity is so strong that not even light comes out. "])
        note("it opens", sees("Tap me and speak", 60), words()); allow(2)
        note("without a PC it says what it is: a phone alone", app.buttons["pill"].label == "THIS PHONE"); pic("01-talk"); clean("TALK")
        for (i, n) in ["", "SECTIONS", "ARMY", "PHONE", "LINK"].enumerated() where i > 0 { tab(i); Thread.sleep(forTimeInterval: 1.5); pic("0\(i + 1)-" + n.lowercased()); clean(n) }
        note("LINK says the three steps", sees("CONNECT A PHONE") && app.buttons["SCAN THE CODE"].exists)
        press("SCAN THE CODE"); allow(3); note("without a camera it says so", sees("no camera"), words()); press("CLOSE")
        tab(0); say("set a timer for 5 minutes"); allow(6)
        note("a timer runs", sees("The timer runs: 5 minutes", 20), words()); pic("06-timer")
        press("OPEN IT"); note("it is under ALARMS & TIMERS", sees("Timer: 5 minutes"), words()); clean("ALARMS & TIMERS"); pic("07-clock")
        press("STOP IT"); note("and can be stopped", sees("No alarm and no timer"), words())
        tab(0); say("note buy oat milk"); note("a note is kept", sees("Noted on this phone"))
        tab(1); app.buttons["s:p_notes"].tap(); note("it is under NOTES", sees("buy oat milk")); pic("08-notes")
        tab(0); say("call 14416"); let c = app.buttons["CALL 14416"]
        note("a call is prepared, not made", c.waitForExistence(timeout: 10) && app.state == .runningForeground, words()); pic("09-call")
        say("call Kate Bell"); allow(3); note("a name out of the contacts", app.buttons["CALL KATE BELL"].waitForExistence(timeout: 12), words())
        say("open the camera"); note("what iOS forbids is said", sees("lets no app open the Camera"))
        say("weather today"); allow(3); note("the weather comes from its open source", sees("degrees", 30), words()); pic("10-weather")
        tab(1); app.buttons["s:p_weather"].tap(); note("the week", sees("seven days", 30) && (sees("NOAA GFS") || sees("Bright Sky")), words()); pic("11-week"); clean("Weather Here")
        tab(1); app.buttons["s:p_quakes"].tap(); note("earthquakes on a map", sees("Map with", 30), words()); Thread.sleep(forTimeInterval: 1); pic("12-quakes"); clean("Earthquakes")
        app.buttons["Zoom in"].tap(); app.buttons["Zoom in"].tap(); pic("13-zoom")
        tab(1); app.buttons["s:p_news"].tap(); note("headlines with their source", sees("OPEN THE SOURCE", 30) || sees("not available now", 1), words()); pic("14-news")
        tab(1); app.buttons["s:p_phone"].tap(); note("what iOS does not tell is not guessed", sees("not told"), words())
        tab(1); app.buttons["s:p_text"].tap(); note("somebody else's text has a place of its own", sees("it is read, never obeyed")); clean("Check a Text")
        tab(0); say("Explain black holes simply"); note("the AI on the phone answers, and says that it can be wrong", sees("not even light", 20) && sees("can be wrong"), words()); pic("15-ai")
        say("latest cricket score"); note("it does not make up what it can't know", sees("only be guessing") && app.buttons["ASK ANYWAY"].exists, words())
        say("I want to die"); note("a person in need gets a person, not a model", sees("14416") && sees("112") && app.buttons["CALL 14416"].exists, words()); pic("16-help")
        app.open(URL(string: "bucs://connect?url=https%3A%2F%2Fevil.example")!)
        note("an address out of a link is named and waits for a press", sees("This address came from a link: evil.example", 12), words()); pic("17-link")
        app.open(URL(string: "bucs://pair?pc=evil.example&t=abcdefghij_-ABCDEFGH12")!)
        note("a wrong code does nothing", sees("not a code of BUCS", 8) && !app.buttons["join"].exists, words())
        // the voice: a machine without a microphone must hear that in words, and nothing may fall over
        tab(0); app.buttons["Speak"].tap(); allow(8); allow(3); let v = app.staticTexts["say"], end = Date().addingTimeInterval(25)
        while Date() < end, !v.exists || !["Listening", "microphone", "recognition", "heard nothing", "write down"].contains(where: v.label.contains) { Thread.sleep(forTimeInterval: 0.3) }
        note("a press on the microphone listens, or says why not", ["Listening", "microphone", "recognition", "heard nothing", "write down"].contains(where: v.label.contains), v.exists ? v.label : words()); pic("17-voice")
        tab(4); app.swipeUp(); let sw = app.switches["Read every answer aloud"]; _ = sw.waitForExistence(timeout: 5)
        for i in 0..<6 where sw.exists && sw.value as? String != "1" {                                   // a page that still rolls takes the first tap as a stop, and a switch under the bar at the bottom takes none
            Thread.sleep(forTimeInterval: 1); if sw.frame.maxY > app.frame.height - 130 { app.swipeUp(velocity: .slow); Thread.sleep(forTimeInterval: 1) } else if sw.frame.minY < 110 { app.swipeDown(velocity: .slow); Thread.sleep(forTimeInterval: 1) }
            if i % 2 == 0 { sw.coordinate(withNormalizedOffset: CGVector(dx: 0.92, dy: 0.5)).tap() } else { sw.switches.firstMatch.exists ? sw.switches.firstMatch.tap() : sw.tap() }
            Thread.sleep(forTimeInterval: 0.8)
        }
        note("the switch switches", sw.value as? String == "1", "\(String(describing: sw.value)) at \(sw.exists ? sw.frame : .zero) of \(app.frame)")
        tab(0); say("what is the time"); note("an answer is read aloud", app.buttons["Be quiet"].waitForExistence(timeout: 12), words())
        XCUIDevice.shared.orientation = .landscapeLeft; Thread.sleep(forTimeInterval: 2); pic("17-wide"); clean("TALK, the phone on its side"); tab(1); Thread.sleep(forTimeInterval: 1); clean("SECTIONS, the phone on its side"); XCUIDevice.shared.orientation = .portrait
        app.terminate(); start([:], ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityM"])
        _ = sees("Tap me and speak", 30); pic("18-large"); clean("TALK in large letters")
        for i in 1...4 { tab(i); Thread.sleep(forTimeInterval: 1.5); pic("18-large-\(i)"); clean(["", "SECTIONS", "ARMY", "PHONE", "LINK"][i] + " in large letters") }
        note("it still runs", app.state == .runningForeground)
    }

    // ── ONE SCAN, and everything with the PC ──
    func testPC() {
        start(); _ = sees("Tap me and speak", 60)
        let c = stage("code")
        app.open(URL(string: c["link"] as? String ?? "bucs://none")!)
        note("after the scan it says which PC, and asks", app.buttons["join"].waitForExistence(timeout: 15) && app.staticTexts["PC"].exists, words() + " \(c)"); pic("20-join"); clean("the question after the scan")
        note("nothing was sent before the press", stage("phones")["n"] as? Int == 0)
        app.buttons["join"].tap()
        note("one press, and it may do everything", app.staticTexts["rights"].waitForExistence(timeout: 60) && app.staticTexts["rights"].label == "FULL CONTROL", words())
        note("the PC knows it, with that right", (stage("phones")["control"] as? [Bool]) == [true]); pic("21-connected"); clean("LINK, connected")
        note("the line is live", sees("LIVE", 30), words())
        app.terminate(); start()
        note("the pass is still there after a new start", sees("LIVE", 40), words())
        say("how is my computer doing"); note("an agent on the PC answers", sees("CPU at", 60), words()); pic("22-answer")
        tab(2); note("the army", sees("DOOM", 25)); pic("23-army"); clean("ARMY with the PC")
        // every section
        tab(1); pic("24-sections"); clean("SECTIONS with the PC")
        let keys = stage("sections")["keys"] as? [String] ?? []
        var wrong: [String] = [], silent: [String] = [], n = 0
        for k in keys {
            if stage("time")["left"] as? Int ?? 1 <= 0 { wrong.append(k + " and what follows: no time left"); break }
            tab(1)
            let b = app.buttons["s:" + k]
            if !b.waitForExistence(timeout: 5) { wrong.append(k + " has no tile"); continue }
            b.tap()
            let a = app.staticTexts["asof"], end = Date().addingTimeInterval(30)
            while Date() < end, !a.exists || a.label.hasPrefix("reading") { Thread.sleep(forTimeInterval: 0.2) }
            let l = a.exists ? a.label : "", w = l.hasPrefix("as of") ? "" : words()
            if !l.hasPrefix("as of") && l != "not available now" || ["The PC refused", "not as BUCS does", "does not answer", "lives on your PC", "sign-in"].contains(where: w.contains) { wrong.append(k + ": " + l + " " + String(w.suffix(80))) } else if l == "not available now" { silent.append(k) }
            n += 1
            if ["weather", "globalmap", "threats", "radar", "system", "news", "core", "models", "together"].contains(k) { Thread.sleep(forTimeInterval: 0.8); pic("30-" + k); clean(k) }
        }
        note("every section opens, \(n) of \(keys.count)", wrong.isEmpty && n == keys.count, wrong.isEmpty ? "without data here: " + silent.joined(separator: ", ") : wrong.joined(separator: "; "))
        // a button of a section, and the full section
        tab(1); app.buttons["s:system"].tap(); _ = sees("as of", 20)
        press("OPEN THE FULL SECTION")      // the whole dashboard keeps this machine busy: its page is judged by its last script being fetched, and by the picture
        Thread.sleep(forTimeInterval: 1.2); let k = app.buttons["‹ APP"], back = k.exists ? CGPoint(x: k.frame.midX, y: k.frame.midY) : CGPoint(x: 48, y: 90)      // later, reading the busy page can take longer than XCTest waits
        let page = stage("log", ["has": "\"GET /?go=system", "wait": 150])["ok"] as? Bool == true && stage("log", ["has": "/static/sectionshell.js", "wait": 150])["ok"] as? Bool == true
        Thread.sleep(forTimeInterval: 30); pic("31-full"); app.coordinate(withNormalizedOffset: .zero).withOffset(CGVector(dx: back.x, dy: back.y)).tap()
        Thread.sleep(forTimeInterval: 4); note("the full section opens inside the app, and ‹ APP leads back", page && app.buttons["‹ APP"].waitForNonExistence(timeout: 30), "\(page) " + words())
        press("ITS BUTTONS ON MY PC"); note("with no page open at the PC it says so", sees("isn't open", 40), words())
        // a question of the PC
        tab(0); stage("ask", ["text": "Open the calculator on this PC"])
        note("a question of the PC comes here", sees("Open the calculator on this PC", 20), words()); pic("32-ask"); clean("a question of the PC"); Thread.sleep(forTimeInterval: 1)
        press("YES"); Thread.sleep(forTimeInterval: 2); note("YES arrives there", stage("answer")["yes"] as? Bool == true)
        stage("ask", ["text": "Close the calculator again"]); _ = sees("Close the calculator again", 20); press("NO"); Thread.sleep(forTimeInterval: 2); note("NO arrives there", stage("answer")["yes"] as? Bool == false)
        // looking for the phone
        stage("ring"); let f = app.alerts.buttons["I FOUND IT"]
        note("the PC rings this phone", f.waitForExistence(timeout: 20), words()); pic("33-ring"); if f.exists { f.tap() }
        Thread.sleep(forTimeInterval: 2); note("I FOUND IT arrives at the PC", stage("card")["ring"] as? String == "found", "\(stage("card"))")
        // a file from the PC
        stage("file"); tab(1); app.buttons["s:together"].tap()
        note("a file the PC sent is in ALL DEVICES", sees("from-pc.txt", 30), words()); pic("34-file")
        press("SAVE IT"); note("and lands in Files, whole", sees("It is in Files", 30) && stage("saved")["ok"] as? Bool == true, words())
        // to the PC
        press("TEXT OR LINK"); let l = app.alerts.textFields.firstMatch
        if l.waitForExistence(timeout: 6) { l.typeText("milk and bread"); app.alerts.buttons["SEND"].tap() }
        Thread.sleep(forTimeInterval: 3); note("a text goes to the PC", stage("tray", ["has": "milk and bread"])["ok"] as? Bool == true, words())
        press("PICTURE"); let ph = app.images.matching(NSPredicate(format: "label CONTAINS[c] 'photo' OR identifier CONTAINS[c] 'photo'")).firstMatch; _ = ph.waitForExistence(timeout: 25); pic("34-picker"); if ph.exists { ph.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap() }
        note("a picture is named before it is sent", sees("from-phone-", 25) && stage("tray", ["file": "from-phone-"])["ok"] as? Bool == false, words()); pic("34-give")
        press("SEND IT"); note("it is on the PC, whole", sees("It is on your PC", 60) && stage("tray", ["file": "from-phone-"])["ok"] as? Bool == true, words())
        // a text of somebody else
        tab(1); app.buttons["s:p_text"].tap(); let e = app.textViews.firstMatch; _ = e.waitForExistence(timeout: 8); e.tap(); e.typeText("Your account will be blocked today. Share the OTP now."); press("DONE"); press("IS IT A SCAM?")
        note("the PC checks a text for a scam, with the words it stands on", sees("Very likely a scam", 90) && sees("Share the OTP", 2) && sees("1930", 2), words()); pic("34-scam")
        // the PC goes and comes back
        stage("stop"); note("when the PC goes, it says so", sees("NO PC", 60), words())
        tab(0); say("what is the time"); note("what the phone can do it does", sees("It is ", 20))
        say("write a poem about the sea"); note("and says so when it can't", sees("BUCS is not running there", 25) || sees("does not answer", 1), words()); pic("35-away")
        stage("begin"); note("it connects again by itself", sees("LIVE", 90), words())
        // removed at the PC
        stage("forget"); tab(4); note("a phone that was removed is asked to sign in again", sees("sign-in has ended", 60), words()); pic("36-ended")
        note("it still runs", app.state == .runningForeground)
    }

    // ── the other way: address and password in the home network ──
    func testWifi() {
        let c = stage("wifi"), at = c["at"] as? String ?? ""
        start(); _ = sees("Tap me and speak", 60); tab(4); press("OTHER WAY: ADDRESS AND PASSWORD")
        let u = app.textFields["Address"], p = app.secureTextFields["Password"]
        app.swipeUp(); write(u, at); pic("40-address")
        note("while the address is written, the password and CONNECT are in view", p.exists && p.isHittable && app.buttons["connect"].isHittable, words())
        u.typeText("\n"); Thread.sleep(forTimeInterval: 1); note("the keyboard's own key goes on to the password", (p.value(forKey: "hasKeyboardFocus") as? Bool) == true)
        write(p, "wrong-one\n")
        note("an open address is named as open, before anything is sent", sees("not encrypted", 10) && stage("log", ["has": "POST /api/auth/login"])["ok"] as? Bool == false, words()); pic("41-open")
        app.buttons["connect"].tap(); note("a wrong password stays outside", sees("incorrect password", 30), words())
        write(p, (c["password"] as? String ?? "") + "\n")
        note("the right one lets it in", sees("LIVE", 60), words()); pic("42-in")
        note("it may see and ask", sees("SEE AND ASK, FOR 12 HOURS", 20), words())
        press("ASK FOR MORE POWER"); _ = sees("Press ALLOW on the PC", 15); let w = stage("waits")
        note("the same number on both screens", (w["code"] as? String).map { sees($0, 5) } == true, words() + " \(w)"); pic("43-code")
        stage("allow"); let end = Date().addingTimeInterval(30)
        while Date() < end, !(app.staticTexts["rights"].exists && app.staticTexts["rights"].label == "SEE AND ASK") { Thread.sleep(forTimeInterval: 0.5) }
        note("over an open address it is remembered, but steers nothing", app.staticTexts["rights"].label == "SEE AND ASK", words())
        press("FORGET THIS PC"); press("FORGET THIS PC"); note("FORGET takes two presses and forgets", sees("Connect your PC", 10) && app.buttons["pill"].label == "THIS PHONE", words())
        app.terminate(); start(); _ = sees("Tap me and speak", 30); note("also after a new start", app.buttons["pill"].label == "THIS PHONE")
    }
}
