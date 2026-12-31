import CoreText
import SwiftUI

/// Colours, letters and the few building pieces every screen uses. Same palette as the dashboard.
enum Ui {
    static func hex(_ n: UInt32, _ a: Double = 1) -> Color { Color(.sRGB, red: Double(n >> 16 & 255) / 255, green: Double(n >> 8 & 255) / 255, blue: Double(n & 255) / 255, opacity: a) }
    static let ground = hex(0x02060D), panel = hex(0x07121F, 0.85), edge = hex(0x00D9FF, 0.24), cyan = hex(0x00D9FF), ink = hex(0xE8F7FF), dim = hex(0x8FB4C8), orange = hex(0xFF8A1F), red = hex(0xFF4D6A), green = hex(0x50FA7B)
    static let names = ["jarvis", "captain", "stark", "widow", "hawkeye", "hulk", "thor", "vision", "doom", "bob"]
    static let army = [cyan, hex(0x3B82F6), hex(0xFF6B00), hex(0xC74545), hex(0xA78BFA), hex(0x22C55E), hex(0xFACC15), hex(0xE879F9), hex(0x2BD46F), hex(0xF2C14E)]
    static func agent(_ a: String) -> Color { names.firstIndex(of: a.lowercased()).map { army[$0] } ?? cyan }
    static func name(_ a: String) -> String { a.lowercased() == "widow" ? "BLACK WIDOW" : a.uppercased() }
    static func tone(_ t: String) -> Color { t == "bad" ? red : t == "warn" ? orange : t == "good" ? green : dim }

    /// The letters of BUCS travel in the app (Open Font License). Without them the phone's own stand in.
    static func load() {
        for f in ["Orbitron", "Rajdhani-Medium", "Rajdhani-Bold"] { if let u = Bundle.main.url(forResource: f, withExtension: "ttf") { CTFontManagerRegisterFontsForURL(u as CFURL, .process, nil) } }
    }
    static func disp(_ s: CGFloat) -> Font { .custom("Orbitron-Bold", size: s, relativeTo: .body) }
    static func body(_ s: CGFloat) -> Font { .custom("Rajdhani-Medium", size: s, relativeTo: .body) }
    static func bold(_ s: CGFloat) -> Font { .custom("Rajdhani-Bold", size: s, relativeTo: .body) }

    @MainActor static func web(_ s: String) { if let u = Address.web(s) { UIApplication.shared.open(u) } }
    @MainActor static func hide() { UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil) }
    @MainActor static func tailscale() { Task { if await !UIApplication.shared.open(URL(string: "tailscale://")!) { web("https://apps.apple.com/app/tailscale/id1470499037") } } }
}

extension View {
    func glass(_ fill: Color = Ui.panel, _ edge: Color = Ui.edge, _ r: CGFloat = 16) -> some View { background(RoundedRectangle(cornerRadius: r, style: .continuous).fill(fill).overlay(RoundedRectangle(cornerRadius: r, style: .continuous).strokeBorder(edge, lineWidth: 1))) }
    func card(_ edge: Color = Ui.edge, _ fill: Color = Ui.panel) -> some View { padding(14).frame(maxWidth: .infinity, alignment: .leading).glass(fill, edge) }
}
struct Kicker: View {
    let s: String, c: Color
    init(_ s: String, _ c: Color = Ui.cyan) { self.s = s; self.c = c }
    var body: some View { Text(s.uppercased()).font(Ui.disp(10.5)).tracking(1.4).foregroundStyle(c).fixedSize(horizontal: false, vertical: true) }
}
struct Say: View {
    let s: String, size: CGFloat, c: Color
    init(_ s: String, _ size: CGFloat = 16, _ c: Color = Ui.ink) { self.s = s; self.size = size; self.c = c }
    var body: some View { Text(s).font(Ui.body(size)).foregroundStyle(c).fixedSize(horizontal: false, vertical: true) }
}
struct Key: ButtonStyle {
    var c = Ui.cyan, small = false, quiet = false
    @Environment(\.isEnabled) private var on
    func makeBody(configuration k: Configuration) -> some View {
        k.label.font(quiet ? Ui.body(16) : Ui.disp(small ? 10 : 11.5)).tracking(quiet ? 0 : 0.7).multilineTextAlignment(.center).minimumScaleFactor(0.8)
            .foregroundStyle(quiet ? Ui.ink : c).padding(.horizontal, small ? 6 : 14).padding(.vertical, 8).frame(maxWidth: .infinity, minHeight: small ? 40 : 46, maxHeight: .infinity)
            .glass(c.opacity(k.isPressed ? 0.3 : quiet ? 0.05 : 0.1), c.opacity(k.isPressed ? 1 : quiet ? 0.3 : 0.55), 12).opacity(on ? 1 : 0.45).contentShape(Rectangle())
    }
}
/// Children side by side, as many as fit, all of one width, and each row of one height.
struct Even: Layout {
    var min: CGFloat = 150, gap: CGFloat = 8
    private func plan(_ w: CGFloat, _ s: Subviews) -> (Int, CGFloat, [CGFloat]) {
        let n = Swift.max(1, Swift.min(Int((w + gap) / (min + gap)), Swift.max(1, s.count))), one = (w - gap * CGFloat(n - 1)) / CGFloat(n)
        let rows = stride(from: 0, to: s.count, by: n).map { i in s[i..<Swift.min(i + n, s.count)].map { $0.sizeThatFits(ProposedViewSize(width: one, height: nil)).height }.max() ?? 0 }
        return (n, one, rows)
    }
    func sizeThatFits(proposal p: ProposedViewSize, subviews s: Subviews, cache: inout ()) -> CGSize {
        let w = p.width ?? 320, (_, _, r) = plan(w, s)
        return CGSize(width: w, height: r.reduce(0, +) + gap * CGFloat(Swift.max(0, r.count - 1)))
    }
    func placeSubviews(in b: CGRect, proposal: ProposedViewSize, subviews s: Subviews, cache: inout ()) {
        let (n, one, r) = plan(b.width, s)
        var y = b.minY
        for (k, h) in r.enumerated() { for i in k * n..<Swift.min(k * n + n, s.count) { s[i].place(at: CGPoint(x: b.minX + CGFloat(i - k * n) * (one + gap), y: y), proposal: ProposedViewSize(width: one, height: h)) }; y += h + gap }
    }
}
/// One line to write in. go: the keyboard's own key.
struct Field: View {
    let hint: String
    @Binding var text: String
    var secret = false, address = false, label = "", focus: ((Bool) -> Void)?
    var send: SubmitLabel = .send
    /// Every change puts the cursor here.
    var wake = false
    let go: () -> Void
    @FocusState private var here: Bool
    var body: some View {
        Group { if secret { SecureField("", text: $text, prompt: prompt).textContentType(.password) } else { TextField("", text: $text, prompt: prompt) } }
            .font(Ui.body(17)).foregroundStyle(Ui.ink).tint(Ui.cyan).submitLabel(send).focused($here).onSubmit(go)
            .textInputAutocapitalization(secret || address ? .never : .sentences).autocorrectionDisabled(secret || address).keyboardType(address ? .URL : .default)
            .padding(.horizontal, 14).frame(minHeight: 48).glass(Ui.ground.opacity(0.7), here ? Ui.cyan : Ui.edge, 12).contentShape(Rectangle()).onTapGesture { here = true }
            .accessibilityLabel(label.isEmpty ? hint : label)
            .onChange(of: wake) { here = true }
            .onChange(of: here) { if let focus { focus(here) } else { Bucs.me.writing = here } }
    }
    private var prompt: Text { Text(hint).foregroundStyle(Ui.hex(0x7F9FB2)) }
}
struct Turn2: View {      // a switch with its sentence
    let s: String, key: String
    @State private var on: Bool
    let then: (Bool) -> Void
    init(_ s: String, _ key: String, _ or: Bool, _ then: @escaping (Bool) -> Void = { _ in }) { self.s = s; self.key = key; self.then = then; _on = State(initialValue: Keep.on(key, or)) }
    var body: some View { Toggle(isOn: $on) { Say(s, 16) }.tint(Ui.cyan).frame(minHeight: 48).onChange(of: on) { Keep.d.set(on, forKey: key); then(on) } }
}
struct Card2: View {      // a heading and a sentence
    let h: String, s: String
    init(_ h: String, _ s: String) { self.h = h; self.s = s }
    var body: some View { VStack(alignment: .leading, spacing: 6) { Kicker(h, Ui.dim); Say(s, 15.5) }.card() }
}
