import SwiftUI

/// LINK: this phone and the PC, how the app behaves, and what stays private.
struct LinkPage: View {
    private let b = Bucs.me
    @State private var other = false
    @State private var address = ""
    @State private var password = ""
    @State private var says = ""
    @State private var sure = ""
    @State private var asking = false
    @State private var next = false
    @State private var tongue = Keep.tongue
    @State private var vpn = Phone.tailscale
    var body: some View {
        Roll(place: "link") {
            if let p = b.pair { joining(p) } else {
                if b.known { mine } else { steps }
                behaves; tongues
                if b.known { Button("FORGET THIS PC") { b.forgetPc() }.buttonStyle(Key(c: Ui.red)) }
                Card2("Private", "Orders, answers and keys go between this phone and your own PC. What you write to the AI on this phone stays on the phone. There is no BUCS server in between. Weather, headlines and earthquakes come straight from their open sources, with your place rounded to about a kilometre. Speech is written down by Apple's recognition, on the phone itself where your language allows it and otherwise at Apple, or by your PC.")
                Say("BUCS for iPhone \(Phone.version) · Stark Industries × Bobbiey", 13, Ui.dim)
            }
        }
        .onAppear { if other || b.fromLink { address = b.typed } else if address.isEmpty { address = b.base } }
        .onChange(of: b.typed) { address = b.typed }
        .task { while !Task.isCancelled { vpn = Phone.tailscale; try? await Task.sleep(nanoseconds: 3_000_000_000) } }
    }

    // ── not connected ──
    @ViewBuilder private var byHand: some View {
        Button(other ? "ADDRESS AND PASSWORD" : "OTHER WAY: ADDRESS AND PASSWORD") { other.toggle() }.buttonStyle(Key(c: Ui.dim))
        if other || b.fromLink {
            VStack(alignment: .leading, spacing: 9) {
                Field(hint: "Address, like pc.tail1234.ts.net", text: $address, address: true, label: "Address", send: .next) { next.toggle() }
                Field(hint: "Password", text: $password, secret: true, send: .go, wake: next) { connect() }
                Button(asking ? "ASKING…" : "CONNECT") { connect() }.buttonStyle(Key()).disabled(asking).accessibilityIdentifier("connect")
                if !says.isEmpty || b.fromLink { Say(says.isEmpty ? "This address came from a link: \(Address.short(b.typed)). Connect only if your PC shows the same one." : says, 15, Ui.orange).accessibilityIdentifier("says") }
            }.card()
        }
    }
    @ViewBuilder private var steps: some View {
        if b.fromLink { byHand }                                       // that is what the link was about
        VStack(alignment: .leading, spacing: 12) {
            Kicker(Keep.ended ? "Connect it again" : "Connect your PC")
            if Keep.ended { Say("This phone's sign-in has ended, or it was removed on the PC. Your notes and settings here are still there.", 16, Ui.orange) }
            ForEach(Array(["On your PC, open BUCS and go to MOBILE COMMAND.", "Press CONNECT A PHONE. A code appears.", "Press SCAN THE CODE here and hold the phone in front of it."].enumerated()), id: \.offset) { i, s in
                HStack(alignment: .top, spacing: 12) { Text("\(i + 1)").font(Ui.disp(12)).foregroundStyle(Ui.cyan).frame(width: 30, height: 30).overlay(Circle().strokeBorder(Ui.cyan.opacity(0.5))); Say(s, 16.5).padding(.top, 4) }.accessibilityElement(children: .combine)
            }
            Button("SCAN THE CODE") { b.scan = true }.buttonStyle(Key())
        }.card()
        if !vpn { VStack(alignment: .leading, spacing: 10) { Kicker("Tailscale is off on this phone", Ui.orange); Say("It is the encrypted way between this phone and your PC. Switch it on first, with the same account as on the PC.", 16); Button("OPEN TAILSCALE") { Ui.tailscale() }.buttonStyle(Key(c: Ui.orange)) }.card(Ui.orange, Ui.orange.opacity(0.13)) }
        if !b.fromLink { byHand }
        Card2("Without a PC", "This phone's own sections, notes, timers, calls, maps, headlines, weather and earthquakes work at once: SECTIONS, first group.")
    }
    private func connect() {
        Ui.hide(); b.writing = false
        guard let a = Address.clean(address) else { says = "That is not an address BUCS can use. Outside your own Wi-Fi it must start with https://."; return }
        if !Address.safe(a) && sure != a { sure = a; says = "This address is not encrypted: others in the same Wi-Fi could read along, and this phone can't control the PC over it. In any other Wi-Fi a stranger's machine with this number would get your sign-in. Press CONNECT again if that is all right, or use the Tailscale address."; return }
        says = "Asking your PC…"; asking = true
        Task { let e = await b.connect(a, password); asking = false; password = ""; says = e ?? "" }
    }

    /// After the scan: which PC, and one press. Nothing was sent anywhere before it.
    private func joining(_ p: Pair) -> some View {
        let theirs = b.known && b.base != p.base
        return VStack(spacing: 10) {
            Orb(size: 150) {}
            Kicker("Connect this phone to")
            Text(p.name).font(Ui.disp(24)).foregroundStyle(Ui.ink).minimumScaleFactor(0.5).lineLimit(1)
            Say(p.pc, 14, Ui.dim)
            Say(theirs ? "This phone belongs to another PC: \(Address.short(b.base)). To move it, press FORGET THIS PC under LINK first, then scan again." : b.joinSays.isEmpty ? "Press only if you have just scanned this on your own PC." : b.joinSays, 16, theirs || b.joinBad ? Ui.orange : Ui.ink).accessibilityIdentifier("says")
            if !theirs {
                Button("CONNECT") { Task { await b.join() } }.buttonStyle(Key()).disabled(b.joining).accessibilityIdentifier("join")
                if b.tailFix { Button("OPEN TAILSCALE") { Ui.tailscale() }.buttonStyle(Key(c: Ui.orange)) }
                Say("Your PC may then ring this phone when you look for it, while BUCS is open. You can switch that off.", 14.5, Ui.dim)
            }
            Button("NOT NOW") { b.pair = nil }.buttonStyle(Key(c: Ui.dim))
        }.multilineTextAlignment(.center).frame(maxWidth: .infinity).card()
    }

    // ── connected ──
    @ViewBuilder private var mine: some View {
        if b.welcome { VStack(alignment: .leading, spacing: 6) { Kicker("Connected", Ui.green); Say("Your PC and this phone are together now. Every section is under SECTIONS, and you can talk to all ten agents. Below you choose how it behaves.", 16) }.card(Ui.green, Ui.green.opacity(0.13)) }
        VStack(alignment: .leading, spacing: 6) {
            Kicker(b.live ? "Connected" : "Not connected right now", b.live ? Ui.green : Ui.orange)
            Say(Address.short(b.base), 17)
            if !b.live && !Net.why.isEmpty { Say(Net.why, 16) }
            if !b.live && Net.tail { Button("OPEN TAILSCALE") { Ui.tailscale() }.buttonStyle(Key(c: Ui.orange)) }
            if Keep.refused { Say("The phone did not take the pass into its Keychain, so this sign-in ends when the app does.", 15, Ui.orange) }
        }.card()
        VStack(alignment: .leading, spacing: 8) {
            Kicker("This phone may")
            // before the PC has answered nobody knows what it allows: then no right is named
            if !b.phone["hands"].has { Text("NOT KNOWN YET").font(Ui.disp(15)).foregroundStyle(Ui.dim); Say("Your PC tells it with its next answer.", 15.5, Ui.dim) }
            else {
            Text(b.hands ? "FULL CONTROL" : b.phone["phone"].has ? "SEE AND ASK" : "SEE AND ASK, FOR 12 HOURS").font(Ui.disp(15)).foregroundStyle(b.hands ? Ui.green : Ui.ink).accessibilityIdentifier("rights")
            Say(b.hands ? "Your orders work on the PC, and you can answer its questions here." : "It reads every section and asks every agent. To steer the PC and to answer its questions, the PC must allow this phone.", 15.5, Ui.dim)
            }
            if !b.code.isEmpty { Say("Press ALLOW on the PC, in MOBILE COMMAND. The number there must be", 15.5); Text(b.code).font(Ui.disp(34)).foregroundStyle(Ui.cyan) }
            else if b.phone["hands"].has && !b.hands && !b.phone["host"].yes { Button("ASK FOR MORE POWER") { Task { await b.more() } }.buttonStyle(Key()) }
        }.card()
    }
    private var behaves: some View {
        VStack(alignment: .leading, spacing: 2) {
            Kicker("How it behaves")
            Turn2("Read every answer aloud", "loud", false)
            Turn2("Keep listening after a spoken answer", "talkon", true)
            if b.known { Turn2("My PC may ring this phone while BUCS is open, to find it", "ringme", true) { _ in Card.tell() } }
            Turn2("My PC may see how full this phone is in ALL DEVICES (battery and network it sees anyway)", "tellmem", true) { _ in Card.tell() }
            Say("While BUCS is closed, iOS ends its line to the PC. Alerts and approvals wait here until you open it.", 14.5, Ui.dim).padding(.top, 6)
        }.card()
    }
    private var tongues: some View {
        VStack(alignment: .leading, spacing: 10) {
            Kicker("The language you speak")
            Even(min: 92) { ForEach(Voice.TONGUES, id: \.0) { x in Button(x.1) { tongue = x.0; Keep.tongue = x.0 }.buttonStyle(Key(c: Ui.cyan, quiet: tongue != x.0)).accessibilityAddTraits(tongue == x.0 ? .isSelected : []) } }
            Say("Ask anything in this language. Orders like “torch on” are understood in English.", 15, Ui.dim)
        }.card()
    }
}
