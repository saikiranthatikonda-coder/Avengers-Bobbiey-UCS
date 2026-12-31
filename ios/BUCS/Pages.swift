import PhotosUI
import SwiftUI

/// The bubbles of one place: TALK, or the section where something was asked.
struct Talk: View {
    let place: String
    private let b = Bucs.me
    var body: some View {
        VStack(spacing: 9) {
            ForEach(b.chat.filter { $0.place == place }) { x in
                VStack(alignment: .leading, spacing: 6) {
                    VStack(alignment: .leading, spacing: 5) { if !x.name.isEmpty { Kicker(x.name, x.color) }; Say(x.text, 17).textSelection(.enabled) }.card(x.color.opacity(0.4), x.right ? Ui.cyan.opacity(0.15) : Ui.panel)
                    if !x.presses.isEmpty { Even(min: 120) { ForEach(x.presses) { p in Button(p.label) { p.act() }.buttonStyle(Key(c: p.color)) } } }
                }.padding(.leading, x.right ? 48 : 0).padding(.trailing, x.right ? 0 : 22).id(x.id)
            }
        }
    }
    /// The page follows a growing answer.
    static func follow(_ place: String) -> String { let l = Bucs.me.chat.last { $0.place == place }; return (l?.id.uuidString ?? "") + "\((l?.text.count ?? 0) / 60)" }
}
/// A page that scrolls, with its answers at the end.
struct Roll<C: View>: View {
    let place: String
    @ViewBuilder let content: () -> C
    private let b = Bucs.me
    var body: some View {
        ScrollViewReader { r in
            ScrollView { VStack(alignment: .leading, spacing: 14) { content(); Talk(place: place) }.padding(.horizontal, 14).padding(.top, 4).padding(.bottom, 18) }
                .scrollDismissesKeyboard(.interactively).scrollIndicators(.hidden)
                .onChange(of: Talk.follow(place)) { if let l = b.chat.last(where: { $0.place == place }) { withAnimation(.easeOut(duration: 0.2)) { r.scrollTo(l.id, anchor: l.text.count > 700 ? nil : .bottom) } } }
                .onAppear { if place.isEmpty, let l = b.chat.last(where: { $0.place.isEmpty }) { r.scrollTo(l.id, anchor: .bottom) } }
        }
    }
}

struct TalkPage: View {
    private let b = Bucs.me
    @State private var tongue = Keep.tongue
    var body: some View {
        Roll(place: "") {
            VStack(spacing: 6) {
                Orb { b.talk() }
                Text(b.who).font(Ui.disp(13)).tracking(2.6).foregroundStyle(b.color).multilineTextAlignment(.center)
                Say(b.say, 17, b.sayColor).multilineTextAlignment(.center).frame(minHeight: 24).accessibilityIdentifier("say")
                Menu { Picker("The language you speak", selection: $tongue) { ForEach(Voice.TONGUES, id: \.0) { Text($0.1).tag($0.0) } } } label: { Text(Voice.TONGUES.first { $0.0 == tongue }?.1 ?? "English").font(Ui.body(14)).foregroundStyle(Ui.dim).padding(.horizontal, 14).frame(minHeight: 34).glass(.clear, Ui.edge, 16) }
                    .onChange(of: tongue) { Keep.tongue = tongue }.accessibilityLabel("The language you speak: \(Voice.called)")
            }.frame(maxWidth: .infinity)
            if let n = b.need { Asks(n: n).id(n.id + n.text) }
            if !b.chat.contains(where: { $0.place.isEmpty }) {
                Even(min: 150) { ForEach(b.known ? ["What's on today?", "Any threats?", "How is my PC?", "Top headlines", "What needs my decision?", "Weather tomorrow"] : ["Weather today", "Top headlines", "What's on my agenda?", "Any earthquakes?", "Set a timer for 5 minutes", Mind.ready ? "Explain black holes simply" : "Battery of my phone"], id: \.self) { q in Button(q) { b.order(q) }.buttonStyle(Key(quiet: true)) } }
            }
        }
    }
}
/// What waits for a yes. YES works 0.6 seconds after the question came up at the earliest (Bucs.decide holds to it, too).
struct Asks: View {
    let n: Need
    @State private var text = ""
    @State private var ready = false
    var body: some View {
        let q = n.kind == "question"
        VStack(alignment: .leading, spacing: 10) {
            Kicker("Needs your yes", Ui.orange)
            Say(n.text, 17)
            if q { Field(hint: "Your answer", text: $text) { if !text.tidy.isEmpty { Bucs.me.decide(true, text.tidy) } } }
            HStack(spacing: 8) { Button(q ? "SEND ANSWER" : "YES") { Bucs.me.decide(true, q ? text.tidy : "") }.buttonStyle(Key(c: Ui.green)).disabled(!ready); Button("NO") { Bucs.me.decide(false) }.buttonStyle(Key(c: Ui.red)) }.fixedSize(horizontal: false, vertical: true)
        }.card(Ui.orange, Ui.orange.opacity(0.15)).task { try? await Task.sleep(nanoseconds: 620_000_000); ready = true }
    }
}

struct Tile: View {
    let key: String, title: String, c: Color
    var body: some View {
        Button { Bucs.me.open(key) } label: {
            HStack(spacing: 10) { RoundedRectangle(cornerRadius: 3).fill(LinearGradient(colors: [c, c.opacity(0.25)], startPoint: .top, endPoint: .bottom)).frame(width: 5, height: 26); Text(title).font(Ui.body(16)).foregroundStyle(Ui.ink).multilineTextAlignment(.leading).lineLimit(2).minimumScaleFactor(0.8); Spacer(minLength: 0) }
                .padding(.horizontal, 11).padding(.vertical, 8).frame(maxWidth: .infinity, minHeight: 56, maxHeight: .infinity, alignment: .leading).glass(Ui.panel, c.opacity(0.38), 14).contentShape(Rectangle())
        }.buttonStyle(.plain).accessibilityLabel(title).accessibilityIdentifier("s:" + key)
    }
}
struct Own: View {      // the sections of this phone
    var q = ""
    var body: some View { let a = Here.ALL.filter { q.isEmpty || $0.1.lowercased().contains(q) }; if !a.isEmpty { Kicker("This phone · works without the PC").padding(.top, 6); Even(min: 156) { ForEach(a, id: \.0) { Tile(key: $0.0, title: $0.1, c: Ui.agent($0.2)) } } } }
}
struct SectionsPage: View {
    private let b = Bucs.me
    @State private var find = ""
    var body: some View {
        let q = find.tidy.lowercased()
        Roll(place: "sections") {
            Field(hint: "Find a section", text: $find, send: .search) { Ui.hide() }
            Own(q: q)
            ForEach(b.sections["groups"].list.indices, id: \.self) { i in
                let g = b.sections["groups"][i], a = g["items"].list.filter { q.isEmpty || ($0["title"].str + " " + $0["key"].str).lowercased().contains(q) }
                if !a.isEmpty { Kicker(g["name"].str).padding(.top, 6); Even(min: 156) { ForEach(a.indices, id: \.self) { Tile(key: a[$0]["key"].str, title: a[$0]["title"].str, c: Ui.agent(a[$0]["agent"].str)) } } }
            }
        }
    }
}

/// One section, from the PC or from this phone, drawn by the phone.
struct SectionPage: View {
    let key: String
    var root = false
    private let b = Bucs.me
    @State private var write = ""
    private var mine: Bool { key.hasPrefix("p_") }
    var body: some View {
        let (title, c) = b.title(key), p = b.pages[key] ?? Page(), d = p.d, ok = d["ok"].yes
        Roll(place: key) {
            HStack(spacing: 12) {
                if !root { Button { b.back() } label: { Image(systemName: "chevron.left").font(.system(size: 17, weight: .bold)) }.buttonStyle(Key(c: c)).frame(width: 46, height: 46).accessibilityLabel("Back") }
                VStack(alignment: .leading, spacing: 4) { Text(title).font(Ui.disp(17)).foregroundStyle(Ui.ink).fixedSize(horizontal: false, vertical: true).accessibilityAddTraits(.isHeader); Say(line(p), 13.5, d["silent"].has ? Ui.orange : Ui.dim).accessibilityIdentifier("asof") }
                Spacer(minLength: 0)
            }
            if key == "p_brain" { BrainPage() } else if key == "p_text" { TextPage() } else {
                if p.read && (!ok || d["blocks"].list.isEmpty) { why(d) }
                Blocks(d["blocks"].list, c)
                if d["ask"].has { Field(hint: d["ask"]["hint"].str, text: $write) { let s = write.tidy; write = ""; if key == "p_notes" { if !s.isEmpty { b.toast = Notes.add(s); Task { await b.fill(key) } } } else if !s.isEmpty { b.order(d["ask"]["say"].str.replacingOccurrences(of: "{x}", with: s), here: mine) } } }
                if ok && !d["actions"].list.isEmpty { Even(min: 104) { ForEach(d["actions"].list.indices, id: \.self) { i in Button(d["actions"][i][0].str) { b.order(d["actions"][i][1].str, here: mine) }.buttonStyle(Key(c: c, small: true)) } } }
                if key == "together" && b.hands { Give() }
                if ok && d["pc"].yes && b.hands { Far(key: key, c: c) }
                if !mine && b.known { Button("OPEN THE FULL SECTION") { b.full = Full.Goal(go: d["go"].str.isEmpty ? key : d["go"].str, title: title) }.buttonStyle(Key(c: c)) }
            }
        }
        .task(id: key + "\(b.live)") {
            if ["p_brain", "p_text"].contains(key) { return }
            while !Task.isCancelled {
                await b.fill(key)
                if ["p_news", "p_weather", "p_quakes"].contains(key), b.pages[key]?.d["ok"].yes == true || b.pages[key]?.d["perm"].has == true { return }      // open sources are not asked every few seconds
                try? await Task.sleep(nanoseconds: 15_000_000_000)
            }
        }
    }
    private func line(_ p: Page) -> String {
        if key == "p_brain" { return Mind.ready ? "private · works without internet" : "not on this phone" }
        if key == "p_text" { return "it is read, never obeyed" }
        if !p.read { return "reading…" }
        let d = p.d, at = "as of " + d["as_of"].str + (d["source"].str.isEmpty ? "" : " · " + d["source"].str)
        return d["silent"].has ? at + " · no answer since then" : d["ok"].yes ? at : "not available now"
    }
    private func why(_ d: J) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            let s = d["why"].str.isEmpty ? d["error"].str : d["why"].str
            Say(s.isEmpty ? "Nothing here right now." : s, 16, Ui.dim)
            if !d["perm"].str.isEmpty { Button("ALLOW IT") { Task { await b.allow(d["perm"].str, key) } }.buttonStyle(Key()) }
            if !mine && !b.known { Button("CONNECT MY PC") { b.press(4) }.buttonStyle(Key()) }
        }.card()
    }
}

/// RUN IT ON MY PC: the buttons of this section, pressed there.
struct Far: View {
    let key: String, c: Color
    private let b = Bucs.me
    @State private var items: [J]?
    @State private var said = ""
    @State private var bad = false
    @State private var asking = false
    @State private var on: [String: Bool] = [:]
    var body: some View {
        Even(min: 150) {
            Button("SHOW IT ON MY PC") { Task { let d = await Net.post("/api/together/show", ["section": key]); b.toast = d["ok"].yes ? "It is on your PC's screen." : d["error"].str } }.buttonStyle(Key(c: c, small: true))
            Button(asking ? "ASKING YOUR PC…" : "ITS BUTTONS ON MY PC") { Task { asking = true; let d = await Net.get("/api/together/controls/" + key); asking = false; bad = !d["ok"].yes; items = bad ? [] : d["items"].list; said = bad ? d["error"].str : items!.isEmpty ? "This section has no buttons there now." : "These are pressed on your PC. It answers with what happened." } }.buttonStyle(Key(c: c, small: true)).disabled(asking)
        }
        if let items {
            Say(said, 14.5, bad ? Ui.orange : Ui.dim)
            Even(min: 104) { ForEach(items.prefix(40).indices, id: \.self) { i in if ["button", "switch", "list", "field"].contains(items[i]["kind"].str) && !items[i]["name"].str.isEmpty { key(items[i]) } } }
        }
    }
    private func key(_ x: J) -> some View {
        let name = x["name"].str, kind = x["kind"].str, now = on[name] ?? x["on"].yes, label = x["label"].str.isEmpty ? name : x["label"].str
        return Button(label + (kind == "switch" ? now ? " · ON" : " · OFF" : kind == "field" ? " …" : kind == "list" ? " ▾" : "")) {
            switch kind {
            case "switch": press(now ? "off" : "on", name) { on[name] = !now }
            case "field": b.box = Box(title: name, hint: "", kind: .write) { s in press("type", name, s) }
            case "list": b.box = Box(title: name, hint: "", kind: .choose(x["options"].list.map(\.str))) { s in press("choose", name, s) }
            default: press("press", name)
            }
        }.buttonStyle(Key(c: c, small: true))
    }
    private func press(_ what: String, _ name: String, _ text: String = "", sure: Bool = false, then: @escaping () -> Void = {}) {
        said = "Your PC does it…"; bad = false
        Task {
            let d = await Net.post("/api/together/press", ["section": key, "do": what, "name": name, "text": text, "sure": sure]), need = d["needs"].str
            if !d["ok"].yes && !need.isEmpty && need != "control" && need != "https" { said = "It waits for your yes."; b.box = Box(title: "Press “\(need)” on your PC?", hint: "", kind: .sure("YES")) { _ in press(what, name, text, sure: true, then: then) }; return }
            bad = !d["ok"].yes
            said = !bad ? d["say"].str.isEmpty ? "Done." : d["say"].str : d["error"].str.isEmpty ? "That did not work." : d["error"].str
            if !bad { then() }
        }
    }
}

/// CONTINUE THERE: a file or a picture for the PC. It is named first; nothing leaves the phone before SEND IT.
struct Give: View {
    @State private var pick = false
    @State private var photo: PhotosPickerItem?
    @State private var file: (url: URL, name: String, size: Int64)?
    @State private var said = ""
    @State private var busy = false
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Kicker("Send to my PC")
            if let f = file {
                Say(f.name + " · " + Tray.size(f.size), 16)
                HStack(spacing: 8) { Button(busy ? "SENDING…" : "SEND IT") { Task { busy = true; let r = await Tray.send(f.url, f.name); busy = false; said = r.1; if r.0 { clear() } } }.buttonStyle(Key(c: Ui.green)).disabled(busy); Button("NOT NOW") { clear(); said = "" }.buttonStyle(Key(c: Ui.dim)).disabled(busy) }.fixedSize(horizontal: false, vertical: true)
            } else {
                Even(min: 104) {
                    PhotosPicker("PICTURE", selection: $photo, matching: .any(of: [.images, .videos])).buttonStyle(Key(small: true))
                    Button("FILE") { pick = true }.buttonStyle(Key(small: true))
                    Button("TEXT OR LINK") { Bucs.me.act("send", "pc") }.buttonStyle(Key(small: true))
                }
            }
            if !said.isEmpty { Say(said, 15, Ui.dim) }
        }.card()
        .fileImporter(isPresented: $pick, allowedContentTypes: [.item]) { r in if case .success(let u) = r { let may = u.startAccessingSecurityScopedResource(); defer { if may { u.stopAccessingSecurityScopedResource() } }; hold(u, u.lastPathComponent) } }
        .onChange(of: photo) { if let p = photo { photo = nil; Task { if let d = try? await p.loadTransferable(type: Data.self) { let e = p.supportedContentTypes.first?.preferredFilenameExtension ?? "jpg", t = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString); try? d.write(to: t); hold(t, "from-phone-" + Here.stamp("yyyyMMdd-HHmmss", Date()) + "." + e); try? FileManager.default.removeItem(at: t) } else { said = "That picture can't be read." } } } }
    }
    private func hold(_ u: URL, _ name: String) {
        clear()
        let to = FileManager.default.temporaryDirectory.appending(path: "send-" + UUID().uuidString)
        guard (try? FileManager.default.copyItem(at: u, to: to)) != nil, let n = try? to.resourceValues(forKeys: [.fileSizeKey]).fileSize else { said = "That file can't be read."; return }
        said = ""; file = (to, name, Int64(n))
    }
    private func clear() { if let f = file { try? FileManager.default.removeItem(at: f.url) }; file = nil }
}

struct PhonePage: View {
    private let b = Bucs.me
    var body: some View {
        Roll(place: "phone") {
            Own()
            if let p = b.pages["p_phone"] { Blocks(p.d["blocks"].list, Ui.agent("hulk")) }
            Even(min: 104) { ForEach([["TORCH ON", "torch on"], ["TORCH OFF", "torch off"], ["TIMER 5 MIN", "set a timer for 5 minutes"], ["RING MY PHONE", "ring my phone"], ["MY PLACE", "where am I"], ["TIME", "what is the time"]], id: \.self) { x in Button(x[0]) { b.order(x[1], here: true) }.buttonStyle(Key(small: true)) } }
            Card2("What iOS keeps to itself", "No iPhone app may float over other apps, stay connected while it is closed, change the volume or open the Camera app. On an Android phone BUCS can; here it doesn't pretend to.")
        }.task { while !Task.isCancelled { await b.fill("p_phone"); try? await Task.sleep(nanoseconds: 15_000_000_000) } }
    }
}

/// Somebody else's text: it goes to /api/quote, past every order and to a model without hands.
struct TextPage: View {
    private let b = Bucs.me
    static let WISHES = [("scam", "IS IT A SCAM?"), ("explain", "EXPLAIN IT"), ("sum", "SUM IT UP"), ("translate", "IN ENGLISH"), ("reply", "WRITE A REPLY"), ("better", "WRITE IT BETTER")]
    @State private var text = ""
    @State private var said = ""
    @State private var head = ""
    @State private var c = Ui.cyan
    @State private var signs: [J] = []
    @State private var busy = false
    @FocusState private var here: Bool
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Kicker("Somebody else's text")
            ZStack(alignment: .topLeading) { if text.isEmpty { Say("Paste a message, a mail or a page here.", 16, Ui.hex(0x7F9FB2)).padding(.horizontal, 5).padding(.vertical, 8) }; TextEditor(text: $text).font(Ui.body(16)).foregroundStyle(Ui.ink).scrollContentBackground(.hidden).frame(minHeight: 110, maxHeight: 220).focused($here).accessibilityLabel("Somebody else's text") }.padding(8).glass(Ui.ground.opacity(0.7), Ui.edge, 12)
            HStack(spacing: 8) { PasteButton(payloadType: String.self) { s in Task { @MainActor in text = s.first ?? "" } }.tint(Ui.hex(0x0B4A66)); if here { Button("DONE") { here = false }.buttonStyle(Key(small: true)) } }
            Even(min: 100) { ForEach(Self.WISHES, id: \.0) { w in Button(w.1) { here = false; ask(w.0) }.buttonStyle(Key(c: w.0 == "scam" ? Ui.orange : Ui.cyan, small: true)) } }.disabled(busy || text.tidy.isEmpty)
            Say(b.known ? "The text goes to the AI on your own PC." : "The text stays on this phone.", 13, Ui.dim)
        }.card().onChange(of: here) { b.writing = here }
        if !head.isEmpty {
            VStack(alignment: .leading, spacing: 8) {
                Kicker(head, c)
                ForEach(signs.indices, id: \.self) { i in VStack(alignment: .leading, spacing: 2) { Say(signs[i]["sign"].str, 16); if !signs[i]["words"].str.isEmpty { Say("“\(signs[i]["words"].str)”", 14.5, Ui.orange) }; Say(signs[i]["why"].str, 14.5, Ui.dim) } }
                if !said.isEmpty { Say(said, 17).textSelection(.enabled); Button("COPY") { UIPasteboard.general.string = said; b.toast = "Copied." }.buttonStyle(Key(small: true)).frame(width: 100) }
            }.card(c, c.opacity(0.08))
        }
    }
    private func ask(_ wish: String) {
        signs = []
        if !b.known { head = wish == "scam" ? "Without your PC" : "That needs your PC"; c = Ui.orange; said = wish == "scam" ? "The check runs on your PC. Until then: never share a code or a password, press no link in it, and ask the bank or person through a number you already know. In India you can call 1930." : "Connect it once under LINK, then its AI does this."; return }
        busy = true; head = "One moment…"; c = Ui.cyan; said = ""
        Task {
            let d = await Net.post("/api/quote", ["text": text, "do": wish, "lang": "en"])
            busy = false
            if !d["ok"].yes { head = "BUCS"; c = Ui.orange; said = d["error"].str; return }
            signs = d["signs"].list
            let l = d["level"].str
            if wish == "scam" { head = l == "danger" ? "Very likely a scam" : l == "care" ? "Be careful" : "No known sign"; c = l == "danger" ? Ui.red : l == "care" ? Ui.orange : Ui.dim; said = [d["answer"].str, l == "danger" ? "Don't pay, press or answer anything. In India you can report it at 1930." : ""].filter { !$0.isEmpty }.joined(separator: " ") } else { head = d["by"].str.isEmpty ? "The AI on your PC" : "The AI on your PC · \(d["by"].str)"; c = Ui.green; said = d["answer"].str }
        }
    }
}

/// The AI on this phone: Apple's own model, if iOS offers it.
struct BrainPage: View {
    private let b = Bucs.me
    @State private var q = ""
    var body: some View {
        let c = Ui.agent("vision")
        if let no = Mind.cant { Say(no, 16).card() } else {
            Field(hint: "Ask the AI on this phone", text: $q) { let s = q.tidy; q = ""; go(s) }
            Even(min: 150) { ForEach(["Explain black holes simply", "What to pack for two rainy days", "Three quick dinner ideas", "Write a birthday wish for a friend"], id: \.self) { s in Button(s) { go(s) }.buttonStyle(Key(c: c, quiet: true)) } }
            Button("NEW TOPIC") { Mind.forget(); b.toast = "It has forgotten what was said." }.buttonStyle(Key(c: Ui.dim))
            VStack { Turn2("Let it answer under TALK even when the PC is connected", "ai_always", false) }.card()
        }
        Card2("What it is", "The model that Apple puts into iOS for Apple Intelligence. BUCS adds no model and downloads none. What you write to it here stays on this phone and is not saved.")
        Card2("What it can't do", "It is a small model: it makes mistakes, also when it sounds sure. It knows nothing of today. It only talks: timers, notes, calls, weather and headlines are done by the app itself; your ten agents live on your PC.")
        DisclosureGroup { Say(Self.notices, 12.5, Ui.dim).textSelection(.enabled).padding(.top, 8) } label: { Kicker("Licences", Ui.dim) }.tint(Ui.dim).card()
    }
    private func go(_ s: String) { if !s.isEmpty { b.think(s, "p_brain", false) } }
    static let notices = ["notices", "Orbitron-OFL", "Rajdhani-OFL"].compactMap { Bundle.main.url(forResource: $0, withExtension: "txt").flatMap { try? String(contentsOf: $0, encoding: .utf8) } }.joined(separator: "\n\n")
}
