import SwiftUI

@main struct BucsApp: App {
    @Environment(\.scenePhase) private var phase
    init() { Keep.start(); Ui.load(); Phone.start(); Bucs.me.start() }
    var body: some Scene {
        WindowGroup {
            Main().preferredColorScheme(.dark).tint(Ui.cyan).onOpenURL { Bucs.me.came($0) }
        }.onChange(of: phase, initial: true) { was, now in if now == .active { Bucs.me.woke() } else if now == .background { Bucs.me.slept() } }
    }
}

struct Main: View {
    @Bindable private var b = Bucs.me
    @State private var ask = ""
    @State private var answer = ""
    @State private var typing = false

    var body: some View {
        VStack(spacing: 0) {
            head
            ZStack(alignment: .top) {
                page.frame(maxWidth: 700).frame(maxWidth: .infinity, maxHeight: .infinity)
                if let t = b.toast { Say(t, 15.5).multilineTextAlignment(.center).padding(.horizontal, 16).padding(.vertical, 11).glass(Ui.hex(0x0A1C2C, 0.98), Ui.cyan.opacity(0.6), 14).padding(.horizontal, 18).padding(.top, 6).onTapGesture { b.toast = nil }.transition(.opacity).task(id: t) { try? await Task.sleep(nanoseconds: UInt64(2.5e9 + Double(t.count) * 5e7)); if !Task.isCancelled { b.toast = nil } } }
            }.animation(.easeOut(duration: 0.2), value: b.toast)
            if !b.writing { bar; if !typing { foot } }
        }
        .background { ZStack { Ui.ground; RadialGradient(colors: [b.color.opacity(0.13), .clear], center: .init(x: 0.5, y: 0.1), startRadius: 0, endRadius: 420) }.ignoresSafeArea() }
        .dynamicTypeSize(...DynamicTypeSize.accessibility1)
        .sheet(item: $b.full) { Full(goal: $0) }
        .sheet(item: $b.message) { MessageSheet(m: $0).ignoresSafeArea() }
        .sheet(isPresented: $b.scan) { Scan() }
        .alert(b.box?.title ?? "", isPresented: Binding(get: { if case .choose = b.box?.kind { return false }; return b.box != nil }, set: { if !$0 { b.box = nil } }), presenting: b.box) { x in
            switch x.kind {
            case .write: TextField("", text: $answer); Button("SEND") { let s = answer.tidy; answer = ""; if !s.isEmpty { x.then(s) } }; Button("CANCEL", role: .cancel) { answer = "" }
            case .sure(let yes): Button(yes) { x.then("") }; Button("NO", role: .cancel) {}
            case .choose: EmptyView()
            }
        } message: { Text($0.hint) }
        .confirmationDialog(b.box?.title ?? "", isPresented: Binding(get: { if case .choose = b.box?.kind { return true }; return false }, set: { if !$0 { b.box = nil } }), titleVisibility: .visible, presenting: b.box) { x in if case .choose(let l) = x.kind { ForEach(l, id: \.self) { o in Button(o) { x.then(o) } } } }
        .alert("Your PC is looking for this phone", isPresented: Binding(get: { b.sought }, set: { _ in })) { Button("I FOUND IT") { Card.found() } }
    }
    private var head: some View {
        HStack(spacing: 9) {
            Orb(size: 38) { b.press(0) }.accessibilityLabel("BUCS")
            VStack(alignment: .leading, spacing: 2) { Text("BUCS").font(Ui.disp(19)).tracking(2).foregroundStyle(LinearGradient(colors: [Ui.hex(0xA78BFA), Ui.cyan, Ui.green], startPoint: .leading, endPoint: .trailing)); Text("UNIFIED COMMAND SYSTEM").font(Ui.disp(7.5)).tracking(1).foregroundStyle(Ui.dim).lineLimit(1).minimumScaleFactor(0.6) }.accessibilityElement(children: .combine)
            Spacer(minLength: 4)
            let c = !b.known ? Ui.dim : b.live ? Ui.green : Ui.orange
            Button { b.press(4) } label: { Text(!b.known ? "THIS PHONE" : b.live ? "● LIVE" : "○ NO PC").font(Ui.disp(10)).foregroundStyle(c).padding(.horizontal, 10).frame(minHeight: 34).glass(c.opacity(0.1), c.opacity(0.4), 14) }.accessibilityIdentifier("pill")
            if b.known || b.thinking || b.speaking || b.listening { Button("■ STOP") { b.stopAll() }.font(Ui.disp(10.5)).foregroundStyle(Ui.red).padding(.horizontal, 11).frame(minHeight: 40).glass(Ui.red.opacity(0.1), Ui.red.opacity(0.55), 12).accessibilityLabel("STOP everything").accessibilityIdentifier("stop") }
        }.lineLimit(1).padding(.horizontal, 14).padding(.vertical, 7)
    }
    @ViewBuilder private var page: some View {
        if !b.section.isEmpty { SectionPage(key: b.section).id(b.section) } else {
            switch b.tab { case 0: TalkPage(); case 1: SectionsPage(); case 2: SectionPage(key: "roster", root: true); case 3: PhonePage(); default: LinkPage() }
        }
    }
    private var bar: some View {
        HStack(spacing: 8) {
            Field(hint: "Ask or order anything…", text: $ask, label: "Ask or order anything", focus: { typing = $0 }) { let s = ask; ask = ""; b.order(s) }
            Button { Ui.hide(); b.talk() } label: { Image(systemName: b.listening ? "waveform" : b.speaking ? "speaker.slash.fill" : "mic.fill").font(.system(size: 18, weight: .semibold)) }.buttonStyle(Key(c: b.listening ? Ui.green : Ui.cyan)).frame(width: 58).fixedSize(horizontal: false, vertical: true).accessibilityLabel(b.listening ? "Done" : b.speaking ? "Be quiet" : "Speak")
        }.padding(.horizontal, 12).padding(.vertical, 6)
    }
    private var foot: some View {
        HStack(spacing: 0) {
            ForEach(Bucs.TABS.indices, id: \.self) { i in
                Button { b.press(i) } label: {
                    VStack(spacing: 5) { Image(systemName: ["bubble.left.and.text.bubble.right", "square.grid.2x2", "person.3", "iphone", "link"][i]).font(.system(size: 15)); Text(Bucs.TABS[i]).font(Ui.disp(8.5)).lineLimit(1).minimumScaleFactor(0.6) }
                        .foregroundStyle(b.tab == i ? Ui.cyan : Ui.dim).frame(maxWidth: .infinity, minHeight: 50).contentShape(Rectangle())
                        .overlay(alignment: .topTrailing) { if i == 0 && b.need != nil { Circle().fill(Ui.orange).frame(width: 9, height: 9).padding(.trailing, 18).padding(.top, 5) } }
                }.buttonStyle(.plain).accessibilityLabel(Bucs.TABS[i] + (i == 0 && b.need != nil ? ", needs your yes" : "")).accessibilityIdentifier("tab\(i)").accessibilityAddTraits(b.tab == i ? .isSelected : [])
            }
        }.padding(.horizontal, 6).background(Ui.hex(0x040D17).ignoresSafeArea(edges: .bottom)).overlay(alignment: .top) { Rectangle().fill(Ui.edge.opacity(0.5)).frame(height: 1) }
    }
}
