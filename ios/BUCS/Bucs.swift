import SwiftUI

struct Press: Identifiable { let id = UUID(); let label: String, color: Color, act: @MainActor () -> Void }
struct Bubble: Identifiable { let id = UUID(); var name: String, text: String, color: Color, right = false, place = "", presses: [Press] = [] }
/// A question of the PC. since: when it came up on this screen.
struct Need: Equatable { let id: String, kind: String, text: String, since = Date(); static func == (a: Need, b: Need) -> Bool { a.id == b.id && a.text == b.text } }
struct Page { var d = J(nil), read = false, since = Date() }
/// One small question of the app itself: a text to write, a choice, or a yes.
struct Box: Identifiable { enum Kind { case write, choose([String]), sure(String) }; let id = UUID(); let title: String, hint: String, kind: Kind, then: @MainActor (String) -> Void }

/// What the app knows and does. The screens only draw it.
@MainActor @Observable final class Bucs {
    static let me = Bucs()
    static let TABS = ["TALK", "SECTIONS", "ARMY", "PHONE", "LINK"]
    // @Observable takes one name for each `var`
    private(set) var tab = 0
    private(set) var section = ""
    private(set) var chat: [Bubble] = []
    private(set) var say = "Tap me and speak."
    private(set) var sayColor = Ui.dim
    private(set) var who = "JARVIS"
    private(set) var color = Ui.cyan
    private(set) var agent = ""
    private(set) var live = false
    private(set) var listening = false
    private(set) var speaking = false
    private(set) var thinking = false
    private(set) var stops = 0
    private(set) var moodAt = Date.distantPast
    private(set) var mood = ""
    var level = 0.0
    private(set) var phone = J(nil)
    private(set) var need: Need?
    private(set) var sections = J(nil)
    private(set) var pages: [String: Page] = [:]
    var toast: String?
    var box: Box?
    var full: Full.Goal?
    var message: Message?
    var sought = false
    var scan = false
    // the link to the PC
    private(set) var known = false
    private(set) var base = ""
    var pair: Pair?
    var typed = ""
    var fromLink = false
    var joining = false
    var joinSays = ""
    var joinBad = false
    var tailFix = false
    var welcome = false
    var code = ""
    /// A box of a page is written in: the order bar and the tabs make room.
    var writing = false

    struct Message: Identifiable { let id = UUID(); let to: String, text: String }
    private struct Turn { var place: String, bubble: UUID? = nil, aloud: Bool, told = false, last = -1.0, stops: Int, buf = "" }
    private var turns: [String: Turn] = [:]
    private var jobs = 0
    @ObservationIgnored private var early: [String: [J]] = [:]
    @ObservationIgnored private var posting = 0
    @ObservationIgnored private var byVoice = false
    @ObservationIgnored private var pairKey = ""
    @ObservationIgnored private var listed = false
    @ObservationIgnored private var forget = Date.distantPast
    @ObservationIgnored private var looking: Task<Void, Never>?
    @ObservationIgnored private(set) lazy var voice = Voice(self)

    var busy: Bool { jobs > 0 || thinking || !turns.isEmpty }
    var hands: Bool { phone["hands"].yes }
    private var loud: Bool { Keep.on("loud", false) }

    private init() {
        let kept = J(data: Keep.d.data(forKey: "sections") ?? Data()), own = J(data: (Bundle.main.url(forResource: "sections", withExtension: "json").flatMap { try? Data(contentsOf: $0) }) ?? Data())
        sections = Self.good(kept) ? kept : own
        look()
    }
    func start() { Net.ears.append { [weak self] in self?.hear($0) }; Card.start() }
    /// In front again: the line comes back, and what was missed is asked for.
    func woke() { look(); Net.link(); if Net.known { Task { await mine(); await missed() } } }
    func slept() { voice.drop(); Mind.stop(); Net.cut() }
    private func look() { known = Net.known; base = Keep.base; live = Net.live }
    static func good(_ s: J) -> Bool { let g = s["groups"].list; return !g.isEmpty && g.allSatisfy { !$0["items"].list.isEmpty && $0["items"].list.allSatisfy { !$0["key"].str.isEmpty } } }

    // ── pages ──
    /// A press on a tab leaves the open section.
    func press(_ t: Int) { leave(); if t != 4 { welcome = false }; tab = t }
    func open(_ key: String) { leave(); section = key; if pages[key] == nil { pages[key] = Page() } }
    func back() { leave() }
    private func leave() { section = ""; writing = false; for i in chat.indices where !chat[i].place.isEmpty { chat[i].place = "" } }      // answers that were asked for there go on under TALK
    func title(_ key: String) -> (String, Color) {
        if let x = Here.ALL.first(where: { $0.0 == key }) { return (x.1, Ui.agent(x.2)) }
        for g in sections["groups"].list { for i in g["items"].list where i["key"].str == key { return (i["title"].str, Ui.agent(i["agent"].str)) } }
        return (key.replacingOccurrences(of: "_", with: " ").capitalized, Ui.cyan)
    }
    /// Reads a section. The page keeps what it has when the source falls silent; the line under the title says how old it is.
    func fill(_ key: String) async {
        var d: J
        if key.hasPrefix("p_") {
            do { d = try await Here.read(key) } catch let m as Missing { d = Net.no(m.why, ["perm": m.perm]) } catch { d = Net.no(Phone.net == "none" ? "The phone is not online." : "The source does not answer right now.") }
        } else { d = Net.known ? await Net.get("/api/mobile/section/" + key) : Net.no("This section lives on your PC. Connect it once under LINK.") }
        if d["cancelled"].yes || Task.isCancelled { return }
        var p = pages[key] ?? Page()
        if !p.d["blocks"].same(d["blocks"]) { p.since = Date() }
        if !d["ok"].yes, p.d["blocks"].has { p.d = J(p.d.map.merging(["silent": d["error"].str.isEmpty ? d["why"].str : d["error"].str]) { _, b in b }) } else { p.d = d }
        p.read = true
        pages[key] = p
    }
    func allow(_ perm: String, _ key: String) async { if await !Here.allow(perm) { toast = "That needs the permission. You can allow it in the phone's settings, under BUCS." }; await fill(key) }

    // ── the talk ──
    @discardableResult private func put(_ name: String, _ text: String, _ c: Color, at: String, right: Bool = false, _ p: [Press] = []) -> UUID {
        let b = Bubble(name: name, text: text, color: c, right: right, place: at, presses: p)
        chat.append(b)
        if chat.count > 60 { chat.removeFirst(chat.count - 60) }
        return b.id
    }
    /// Where an answer may still be seen: on the page it was asked on, or else under TALK.
    private func at(_ p: String) -> String { p == section || p == "phone" && tab == 3 && section.isEmpty ? p : "" }
    private func colour(_ a: String) { color = Ui.agent(a); who = Ui.name(a); if color == Ui.cyan && a.lowercased() != "jarvis" { who = "JARVIS" } }
    private func feel(_ m: String) { mood = m; moodAt = Date() }
    func talkTo(_ a: String) { agent = a; colour(a); press(0); toast = "You talk to \(who)." }

    /// Every order goes through here: the phone first, then the PC. here = it comes from a button or box of THIS PHONE, so the phone is meant.
    func order(_ said: String, aloud: Bool = false, here: Bool = false) {
        let s = said.tidy
        if s.isEmpty { return }
        if s.hasPrefix("@") { talkTo(String(s.dropFirst())); return }
        let to = !section.isEmpty ? section : tab == 3 ? "phone" : ""
        if to.isEmpty && tab != 0 { press(0) }
        byVoice = aloud
        put("", s, Ui.cyan, at: to, right: true)
        Task { jobs += 1; await answer(s, to, aloud, here); jobs -= 1 }
    }
    private func answer(_ s: String, _ to: String, _ aloud: Bool, _ here: Bool) async {
        let pc = Net.known, my = stops, own = Chat.mine(s), always = Keep.on("ai_always", false) && to.isEmpty && agent.isEmpty
        if (!pc || own != nil || always), Chat.grave(own ?? s) { think(own ?? s, to, aloud); return }
        if let own, Mind.ready || !pc {                                // "ask my phone …": first what the app does itself, then its AI
            if let d = await Orders.run(own, pc: false), !d.none { if my == stops { did(d, own, to, aloud, true) }; return }
            if my != stops { return }
            if Mind.ready { think(own, to, aloud) } else { put("THIS PHONE", Mind.cant ?? "", Ui.green, at: at(to)); tell(Mind.cant ?? "", aloud) }
            return
        }
        let d = await Orders.run(s, pc: pc && !here)
        if my != stops { return }
        let ai = Mind.ready && Chat.cant(s) == nil
        if let d, !(d.none && !pc && ai && s.split(separator: " ").count > 2) { did(d, s, to, aloud, here) }      // "start a story about dragons" is no app
        else if !pc && Mind.ready || always && ai && !Chat.forPc(s) && !Chat.job(s) { think(s, to, aloud) }
        else if !pc {
            put("SIDEKICK", "That needs your PC, where your agents live. Connect it once under LINK. On its own this phone can do weather, news, earthquakes, calendar, notes, timers, alarms, calls, maps and the torch.", Ui.cyan, at: at(to), [Press(label: "CONNECT MY PC", color: Ui.cyan) { self.press(4) }])
            tell("That needs your PC.", aloud)
        } else { await toPc(s, to, aloud) }
    }
    private func toPc(_ s: String, _ to: String, _ aloud: Bool) async {
        let my = stops
        posting += 1
        let r = await Net.post("/api/command", ["text": s, "source": "ui", "speak": false, "agent": agent.isEmpty ? NSNull() : agent as Any])
        posting -= 1
        if r["away"].yes { if my == stops { await alone(r, s, to, aloud) }; return }
        if !r["ok"].yes { let e = r["error"].str.isEmpty ? "That did not work." : r["error"].str; put("BUCS", e, Ui.red, at: at(to)); tell(e, aloud); return }
        let id = r["id"].str
        turns[id] = Turn(place: to, aloud: aloud || loud, stops: my)
        for m in early.removeValue(forKey: id) ?? [] { heard(m) }      // the live line can be faster than the answer to the order
        if posting == 0 { early = [:] }
        if !Net.live {
            Net.link()
            Task { try? await Task.sleep(nanoseconds: 9_000_000_000); if let t = turns[id], t.bubble == nil, !t.told, !Net.live { turns[id]?.told = true; put("BUCS", "Your PC took the order, but the line to it is broken: \(Net.why) The answer comes when it is back.", Ui.orange, at: at(to)) } }
        }
    }
    /// The phone did it.
    private func did(_ d: Orders.Did, _ s: String, _ to: String, _ aloud: Bool, _ here: Bool) {
        var p: [Press] = []
        if !d.perm.isEmpty { p.append(Press(label: "ALLOW IT", color: Ui.cyan) { Task { if await Here.allow(d.perm) { self.order(s, here: here) } else { self.toast = "You can allow it in the phone's settings, under BUCS." } } }) }
        if !d.open.isEmpty { p.append(Press(label: "OPEN IT", color: Ui.cyan) { self.open(d.open) }) }
        if let (l, t) = d.button { p.append(Press(label: l, color: Ui.green) { switch t { case .url(let u): UIApplication.shared.open(u); case .message(let n, let x): self.message = Message(to: n, text: x) } }) }
        put("THIS PHONE", d.say, Ui.green, at: at(to), p)
        if aloud || loud { voice.say(d.say, then: on(aloud)) }
    }
    /// The PC is off or out of reach, so it never got the order: what this phone can do itself, it does.
    private func alone(_ r: J, _ s: String, _ to: String, _ aloud: Bool) async {
        if Chat.grave(s) { think(s, to, aloud); return }
        let my = stops
        if let d = await Orders.run(s, pc: false), !d.none { if my == stops { did(d, s, to, aloud, true) }; return }
        if my != stops { return }
        if Mind.ready && !Chat.forPc(s) { put("BUCS", "Your PC does not answer, so the AI on this phone does.", Ui.orange, at: at(to)); think(s, to, aloud) }
        else { put("BUCS", r["error"].str, Ui.red, at: at(to), r["fix"].str == "tailscale" ? [Press(label: "OPEN TAILSCALE", color: Ui.orange) { Ui.tailscale() }] : []); tell(r["error"].str, aloud) }
    }
    private func tell(_ s: String, _ aloud: Bool) { if aloud || loud { voice.say(s, then: on(aloud)) } }
    private func on(_ goOn: Bool) -> (() -> Void)? { if !goOn { return nil }; return { [weak self] in self?.next() } }
    private func next() { if byVoice && Keep.on("talkon", true) { Task { await voice.listen() } } }

    /// The phone's own AI answers. sure = the person wants its answer although it can only guess.
    func think(_ q: String, _ to: String, _ aloud: Bool, sure: Bool = false) {
        let help = !sure && Chat.crisis(q), job = !sure && !help && Chat.job(q), c = Ui.agent("vision"), read = aloud || loud
        var not: String?
        if help { not = Chat.HELP } else if job { not = "The phone can do that itself, without the AI." } else if !sure { not = Chat.cant(q) }
        if let no = not {
            if help { Mind.stop() }                                    // a story that was asked for before must not talk over this
            var p: [Press] = []
            if help { p.append(Press(label: "CALL 14416", color: Ui.green) { UIApplication.shared.open(URL(string: "tel:14416")!) }) }
            if job { p.append(Press(label: "DO IT", color: Ui.green) { self.order(q, here: true) }) }
            if !help && Mind.ready { p.append(Press(label: "ASK ANYWAY", color: c) { self.think(q, to, false, sure: true) }) }
            if Net.known && Net.live && !job { p.append(Press(label: "ASK THE PC", color: Ui.cyan) { Task { self.jobs += 1; await self.toPc(q, to, false); self.jobs -= 1 } }) }
            put("AI on this phone", no, Ui.orange, at: at(to), p)
            if read { voice.say(no, then: on(aloud)) }
            return
        }
        colour("vision"); who = "AI ON THIS PHONE"
        var id: UUID?, spoken = 0, begun = false
        thinking = true
        Mind.ask(q, more: { [self] all in
            if let id { write(id, all) } else { id = put("AI on this phone · can be wrong", all, c, at: at(to)) }
            let n = Chat.spoken(all, spoken)
            if read && !listening && n > spoken { voice.part(all.cut(spoken, n), first: !begun, last: false); begun = true; spoken = n }
        }, end: { [self] all, w in
            thinking = false
            var why = w
            if let id { write(id, all) } else if !all.isEmpty { put("AI on this phone · can be wrong", all, c, at: at(to)) }
            let claims = !Chat.writes(q) && Chat.claims(all)
            if claims { why = (why + " Nothing was done: the AI on this phone only talks.").tidy }
            if !all.isEmpty && Chat.care(q) { why = (why + " " + Chat.DOCTOR).tidy }
            if !why.isEmpty { put("AI on this phone", why, Ui.orange, at: at(to)) }
            if read && !listening && w != "Stopped." { voice.part((all.len > spoken ? all.cut(spoken) : "") + " " + why, first: !begun, last: true, then: on(aloud)) } else if begun { voice.hush() }
        })
    }
    private func write(_ id: UUID, _ s: String) { if let i = chat.lastIndex(where: { $0.id == id }) { chat[i].text = s } }

    /// A word of the PC about an order.
    private func heard(_ m: J) {
        let id = m["id"].str
        guard var t = turns[id] else {
            if posting > 0 { early[id, default: []].append(m); if early.count > 40 { early = [:] } }
            return
        }
        let a = m["agent"].str, stage = m["stage"].str
        t.place = at(t.place)
        if !a.isEmpty { colour(a) }
        if stage == "progress", !m["detail"].str.isEmpty { say = m["detail"].str; sayColor = Ui.dim }
        var txt = ""
        if stage == "delta" {                                          // pieces; a new line repeats old ones
            let ms = m["t_ms"].num ?? 0
            if ms <= t.last { return }
            t.last = ms; t.buf += m["text"].str; txt = t.buf.tidy
        } else if m["reply"].has {                                     // the last message holds only the first 600 letters
            txt = m["reply"].str.tidy
            let all = t.buf.tidy
            if all.count > txt.count && all.hasPrefix(txt) { txt = all }
        }
        if !txt.isEmpty { if let b = t.bubble { write(b, txt) } else { t.bubble = put(who, txt, color, at: t.place) } }
        turns[id] = t
        guard ["done", "failed", "error", "cancelled"].contains(stage) else { return }
        turns[id] = nil
        if !listening { say = "" }
        let why = m["error"].str
        if stage == "done" {
            feel("happy")
            if m["reply"].str.count >= 600 { Task { let d = await Net.get("/api/mobile/reply/" + id), all = d["reply"].str.tidy; if let b = t.bubble { write(b, d["ok"].yes && all.count >= 590 ? all : txt + "\n… (shortened)") }; read(t, d["ok"].yes && !all.isEmpty ? all : txt) } }      // the whole one is asked for once
            else { read(t, txt) }
        } else {
            if txt.isEmpty { put("BUCS", why.isEmpty ? "Stopped." : why, Ui.orange, at: t.place) }
            if stage != "cancelled" { feel("sad"); read(t, !txt.isEmpty ? txt : why.isEmpty ? "That did not work." : why) }
        }
        Task { await needs() }
    }
    private func read(_ t: Turn, _ s: String) { if t.aloud && t.stops == stops { voice.say(s, then: on(byVoice)) } }

    /// After a pause: what became of the orders that were still open?
    private func missed() async {
        if turns.isEmpty || !Net.known { return }
        var open = Set(turns.keys)
        let d = await Net.get("/api/engine")
        if !d["ok"].yes { return }
        for c in d["recent"].list + d["active"].list where open.remove(c["id"].str) != nil && ["done", "failed", "error", "cancelled"].contains(c["stage"].str) { heard(c) }
        for id in open { if let t = turns.removeValue(forKey: id) { put("BUCS", "The answer is no longer available. Please ask again.", Ui.orange, at: at(t.place)) } }
    }

    // ── what the PC says by itself ──
    private func hear(_ m: J) {
        let t = m["type"].str
        switch t {
        case "out": phone = J(nil); need = nil; look(); toast = "This phone's sign-in has ended. Scan the code on your PC again: LINK."
        case "line": look(); if m["on"].yes { Task { await mine(); await missed() } } else { feel("sad") }
        case "cmd": heard(m)
        case "alert" where ["critical", "high"].contains(m["severity"].str.lowercased()): toast = m["title"].str
        default: break
        }
        if section == "shared" && ["computeruse", "swarm", "hyperdrive", "talk"].contains(t) || section == "together" && ["tray", "mobile"].contains(t) { let k = section; Task { try? await Task.sleep(nanoseconds: 700_000_000); if section == k { await fill(k) } } }
        if ["talk", "computeruse", "hyperdrive", "mobile", "agentos"].contains(t) { looking?.cancel(); looking = Task { try? await Task.sleep(nanoseconds: 300_000_000); if !Task.isCancelled { await needs() } } }
    }
    func mine() async {
        let d = await Net.get("/api/mobile")
        look()
        if !d["ok"].yes { return }
        phone = d
        await needs()
        if listed { return }
        let s = await Net.get("/api/mobile/sections")                  // the PC may have learned new sections since
        if s["ok"].yes && Self.good(s) { listed = true; if !s["groups"].same(sections["groups"]) { sections = s; Keep.d.set(Net.json(["ok": true, "groups": s["groups"].raw!]), forKey: "sections") } }
    }
    func stopAll() {
        stops += 1; voice.drop(); say = ""
        let here = thinking
        Mind.stop()
        if !Net.known { return }
        Task {
            let r = await Net.post("/api/connection/stop")
            toast = !r["ok"].yes ? here ? "The AI on this phone is stopped. Your PC does not answer, so nothing could be stopped there." : "NOT stopped: " + r["error"].str : r["stopped"].list.isEmpty && !here ? "Nothing was running." : "Stopped."
        }
    }

    // ── what waits for a yes ──
    private func needs() async {
        if !hands { need = nil; return }
        let w = await Net.get("/api/connection")["waiting"], n = w["id"].str.isEmpty ? nil : Need(id: w["id"].str, kind: w["kind"].str, text: w["text"].str)
        if n != need { need = n }                                      // the same question keeps the time it came up
    }
    /// A finger that was on its way to something else must not say yes: that counts 0.6 seconds after the question came up at the earliest.
    static func early(_ since: Date, _ now: Date = Date()) -> Bool { now.timeIntervalSince(since) < 0.6 }
    func decide(_ yes: Bool, _ text: String = "") {
        guard let n = need, !(yes && Self.early(n.since)) else { return }
        need = nil
        Task { await decide(n.id, yes, text) }
    }
    private func decide(_ id: String, _ yes: Bool, _ text: String) async {
        let r = await Net.post("/api/sidekick/decide", ["id": id, "yes": yes, "text": text])
        if !r["ok"].yes { toast = "NOT DONE: " + (r["error"].str.isEmpty ? "it was not waiting any more" : r["error"].str) }
        await needs()
    }

    /// What a small button in a list may do. The PC names the button and its thing; what a word means is decided here. An unknown word does nothing.
    func act(_ w: String, _ x: String) {
        let key = section
        func then(_ d: J) async { if !d["ok"].yes { toast = d["error"].str.isEmpty ? "That did not work." : d["error"].str }; if !key.isEmpty { await fill(key) } }
        switch w {
        case "ring": Task { await then(await Net.post("/api/mobile/ring", ["id": x])) }
        case "hush": Task { await then(await Net.post("/api/mobile/ring/stop", ["id": x])) }
        case "send": box = Box(title: "Send it a text or a link", hint: "It appears there, and nothing opens by itself.", kind: .write) { s in let u = s.full(#"https://\S+"#); Task { let d = await Net.post("/api/tray", ["to": x, "kind": u ? "page" : "text", u ? "url" : "text": s]); self.toast = d["ok"].yes ? "Sent." : d["error"].str } }
        case "say": order(x)
        case "stop": Task { await then(await Net.post("/api/together/tasks/stop", ["id": x])) }
        case "yes" where Self.early(pages[key]?.since ?? Date()): break
        case "yes", "no": Task { await decide(x, w == "yes", ""); await fill(key) }
        case "answer": box = Box(title: "Your answer", hint: "", kind: .write) { s in Task { await self.decide(x, true, s); await self.fill(key) } }
        case "take": if Tray.now.insert(x).inserted { toast = "Saving…"; Task { let s = await Tray.take(x); Tray.now.remove(x); toast = s; await fill(key) } } else { toast = "It is being saved already." }
        case "open": Ui.web(x)
        case "copy": UIPasteboard.general.string = x; toast = "Copied."
        case "go": if x.full("[a-z_]{2,20}") { open(x) }
        case "drop": if x.full("[0-9a-f]{16}") { Task { await then(await Net.post("/api/tray/\(x)/drop")) } }
        case "unset": Clock.drop(x); Task { await fill(key) }
        default: break
        }
    }

    // ── the link ──
    /// From outside comes at most a code or an address for the LINK page. Nothing runs before a press.
    func came(_ u: URL) {
        if u.scheme?.lowercased() != "bucs" { return }
        if u.host == "connect" { if let q = URLComponents(url: u, resolvingAgainstBaseURL: false)?.queryItems?.first(where: { $0.name == "url" })?.value, !Net.known, let a = Address.clean(q) { typed = a; fromLink = true; pair = nil }; press(4) }
        else if u.host == "pair" { take(Pair.read(u.absoluteString)) }
    }
    func take(_ p: Pair?) {
        guard let p else { toast = "That is not a code of BUCS."; return }
        if p != pair { pairKey = Pair.key() }                          // the same code read twice keeps its key: the PC then answers again
        pair = p; joinSays = ""; joinBad = false; tailFix = false
        press(4)
    }
    func join() async {
        guard let p = pair, !joining else { return }
        joining = true; joinBad = false; joinSays = "Asking your PC…"; tailFix = false
        let r = await Net.join(p, pairKey, Phone.model)
        joining = false
        if pair != p { return }
        if !r["ok"].yes { joinSays = r["error"].str; joinBad = true; tailFix = r["fix"].str == "tailscale"; return }
        pair = nil; pairKey = ""; joinSays = ""
        entered()
    }
    private func entered() { typed = ""; fromLink = false; listed = false; phone = J(nil); pages = [:]; welcome = true; Net.cut(); look(); Net.link(); Task { await mine() } }
    /// Address and password. → what went wrong, or nil.
    func connect(_ base: String, _ password: String) async -> String? {
        Net.cut()
        Keep.base = base; Keep.forget("bucs_phone"); Keep.forget("bucs_session"); Keep.open = false
        let r = await Net.post("/api/auth/login", ["password": password]), s = await Net.get("/api/mobile")
        if !s["ok"].yes { look(); return r["ok"].yes ? s["error"].str : r["error"].str }
        if Net.cookies().isEmpty { Keep.open = true }
        Keep.ended = false
        entered()
        return nil
    }
    func forgetPc() {
        if Date().timeIntervalSince(forget) > 5 { forget = Date(); toast = "Press again to forget it. The phone's pass is deleted here; remove it on the PC as well."; return }
        Net.cut(); Keep.forget("bucs_phone"); Keep.forget("bucs_session"); Keep.base = ""; Keep.open = false; Keep.ended = false; Keep.d.removeObject(forKey: "sections")
        phone = J(nil); need = nil; code = ""; turns = [:]; welcome = false; pages = pages.filter { $0.key.hasPrefix("p_") }
        look()
    }
    /// The same four digits show here and at the PC; there somebody presses ALLOW.
    func more() async {
        let r = await Net.post("/api/mobile/ask", ["name": Phone.model])
        if !r["ok"].yes { toast = "Not asked: " + r["error"].str; return }
        code = r["code"].str
        let end = Date().addingTimeInterval(300), mine4 = code
        while code == mine4 {
            try? await Task.sleep(nanoseconds: 1_500_000_000)
            let c = await Net.post("/api/mobile/claim", ["id": r["id"].str, "key": r["key"].str])
            if c["waiting"].yes || !c["http"].has && Date() < end { continue }      // a phone that changes its network on the way to the PC only asks again
            if code == mine4 { code = ""; toast = c["ok"].yes ? c["control"].yes ? "This phone may now control your PC." : "This phone is remembered." : c["error"].str; await mine() }
        }
    }

    // ── the voice ──
    func talk() {
        if speaking { voice.hush(); return }
        if tab != 0 && section.isEmpty { press(0) }
        Task { await voice.listen() }
    }
    func voiceChanged() { listening = voice.state == .listen; speaking = voice.state == .speak; if listening { say = "Listening…"; sayColor = Ui.cyan } else if say == "Listening…" { say = "" } }
    func hearing(_ s: String) { say = "“\(s)”"; sayColor = Ui.ink }
    func spoken(_ s: String) { say = ""; order(s, aloud: true) }
    func sorry(_ s: String) { say = s; sayColor = Ui.dim; if tab != 0 { toast = s } }
    func mark(_ m: String) { feel(m) }
}
