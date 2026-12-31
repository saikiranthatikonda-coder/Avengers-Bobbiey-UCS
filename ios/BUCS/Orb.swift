import SwiftUI

/// SIDEKICK, the one face of BUCS: the same drawing as static/orb.js, in SwiftUI's own strokes. It takes the colour of the agent that works.
struct Orb: View {
    let b = Bucs.me
    var size: CGFloat = 230
    @State private var look = CGPoint.zero
    @State private var touched = Date.distantPast
    @State private var poke = Date.distantPast
    @State private var pokes: [Date] = []
    @State private var giggle = Date.distantPast
    @Environment(\.accessibilityReduceMotion) private var still
    let press: () -> Void
    /// The simulator's tests wait until nothing moves; a person who asked iOS for less motion gets the same calm face.
    static let calm = ProcessInfo.processInfo.environment["BUCS_CALM"] == "1"

    private var lively: Bool { b.listening || b.speaking || b.busy || touched.timeIntervalSinceNow > -4 || poke.timeIntervalSinceNow > -1.2 }
    var body: some View {
        TimelineView(.animation(minimumInterval: still || Self.calm ? 1.5 : lively ? 1 / 60 : 1 / 30, paused: false)) { t in
            Canvas(rendersAsynchronously: false) { c, s in Face(t: t.date.timeIntervalSinceReferenceDate, look: look, away: t.date.timeIntervalSince(touched) > 4, poke: t.date.timeIntervalSince(poke), mood: t.date.timeIntervalSince(giggle) < 1.1 ? "giggle" : t.date.timeIntervalSince(b.moodAt) < 2 ? b.mood : "", color: b.color, voice: b.listening ? "listen" : b.speaking ? "speak" : "", level: b.level, busy: b.busy, ask: b.need != nil, still: still || Self.calm).draw(&c, s) }
        }
        .frame(width: size, height: size).contentShape(Circle())
        .onTapGesture { p in
            let x = p.x - size / 2, y = p.y - size / 2, d = max(1, hypot(x, y)), pull = d / (d + max(46, size * 0.55)), n = Date()
            look = CGPoint(x: x / d * pull, y: y / d * pull); touched = n; poke = n
            pokes = pokes.filter { n.timeIntervalSince($0) < 1.6 } + [n]
            if pokes.count >= 5 { pokes = []; giggle = n }                                       // five in a row tickle it
            press()
        }
        .accessibilityElement().accessibilityLabel("SIDEKICK. Tap to talk.").accessibilityAddTraits(.isButton).accessibilityAction { press() }
        .sensoryFeedback(.impact, trigger: poke)
    }
}

/// One picture of the face.
struct Face {
    var t: Double, look = CGPoint.zero, away = true, poke = 99.0, mood = "", color = Ui.cyan, voice = "", level = 0.0, busy = false, ask = false, still = false

    private func out3(_ x: Double) -> Double { 1 - pow(1 - min(1, max(0, x)), 3) }
    func draw(_ c: inout GraphicsContext, _ s: CGSize) {
        let S = Double(min(s.width, s.height)), m = S / 2, r = S * 0.31, R = S * 0.38, white = Color.white
        let gx: Double = still ? 0 : away ? 0.62 * sin(t * 0.8) * sin(t * 0.33 + 1) : Double(look.x), gy: Double = still ? 0 : away ? 0.3 * sin(t * 0.51) : Double(look.y), hot = away ? 0.0 : 1.0
        let lvl: Double = voice.isEmpty ? 0 : level > 0 ? level : 0.4 + 0.35 * sin(t * 9) * sin(t * 3.7), jelly: Double = poke < 1.1 && !still ? exp(-poke * 4.5) * cos(poke * 21) * 0.13 : 0
        func disc(_ x: Double, _ y: Double, _ k: Double) -> Path { Path(ellipseIn: CGRect(x: x - k, y: y - k, width: 2 * k, height: 2 * k)) }
        func glow(_ x: Double, _ y: Double, _ a: Double, _ e: Double, _ k: Double, _ g: inout GraphicsContext) { g.fill(disc(x, y, e), with: .radialGradient(Gradient(stops: [.init(color: color.opacity(k), location: 0), .init(color: color.opacity(0), location: 1)]), center: CGPoint(x: x, y: y), startRadius: a, endRadius: e)) }
        glow(m, m, r * 0.7, S / 2, 0.34 + 0.3 * lvl + 0.2 * hot, &c)
        if poke < 1 { for (i, k) in Ui.army.enumerated() { let g = Double(i) * 0.628 + 0.3, q = out3(poke / 0.75), d = R + (S * 0.47 - R) * q; c.fill(disc(m + cos(g) * d, m + sin(g) * d, S * 0.017 * (1.2 - q)), with: .color(k.opacity(1 - q))) } }      // a press: ten sparks, one per agent
        var g = c
        g.translateBy(x: m + gx * S * 0.022, y: m + gy * S * 0.022); g.scaleBy(x: 1 + jelly, y: 1 - jelly); g.translateBy(x: -m, y: -m)      // it leans towards you
        g.stroke(disc(m, m, R), with: .conicGradient(Gradient(stops: [.init(color: color.opacity(0), location: 0), .init(color: color, location: 0.55), .init(color: white, location: 1)]), center: CGPoint(x: m, y: m), angle: .radians(still ? -1.6 : (t * (busy ? 4.5 : 1.1)).truncatingRemainder(dividingBy: 2 * .pi))), lineWidth: S * (0.026 + 0.008 * hot))
        g.fill(disc(m, m, r), with: .color(Ui.ground))
        var i = g
        i.clip(to: disc(m, m, r))
        glow(m - gx * r * 0.3, m + r * 0.5 - gy * r * 0.2, 0, r * 1.2, 0.36, &i)
        let sx = m - r * 0.12 - gx * r * 0.16, sy = m - r * 0.66 - gy * r * 0.1                      // the reflection slides the other way
        var h = i
        h.translateBy(x: sx, y: sy); h.rotate(by: .radians(-0.2))
        h.fill(Path(ellipseIn: CGRect(x: -r * 0.5, y: -r * 0.24, width: r, height: r * 0.48)), with: .linearGradient(Gradient(colors: [white.opacity(0.36), white.opacity(0)]), startPoint: CGPoint(x: 0, y: -r * 0.26), endPoint: CGPoint(x: 0, y: r * 0.3)))
        // eyes sit on a ball: they slide around it and the far one narrows as the head turns
        let blink = !still && t.truncatingRemainder(dividingBy: 4.3) < 0.13, happy = poke > 0.05 && poke < 0.95 || mood == "happy", Y = gy * 0.36 - (busy ? 0.1 : 0), w = r * (ask ? 0.19 : 0.155) * (1 + 0.08 * hot)
        let tall: Double = blink ? r * 0.03 : r * (ask ? 0.36 : voice == "listen" ? 0.34 + 0.08 * lvl : busy ? 0.21 : 0.3) * (1 + 0.1 * hot), pen = StrokeStyle(lineWidth: r * 0.125, lineCap: .round, lineJoin: .round)
        for q in [-1.0, 1.0] {
            let X = min(0.86, max(-0.86, gx * 0.46 + q * 0.34)), turn = sqrt(1 - X * X) / 0.94, ex = m + X * r, ey = m + Y * r, ew = w * turn
            if mood == "giggle" {
                let a = r * 0.15
                g.stroke(Path { p in p.move(to: CGPoint(x: ex + q * a, y: ey - a)); p.addLine(to: CGPoint(x: ex - q * a, y: ey)); p.addLine(to: CGPoint(x: ex + q * a, y: ey + a)) }, with: .color(white), style: pen)
            } else if happy {
                g.stroke(Path { p in p.addArc(center: CGPoint(x: ex, y: ey + r * 0.09), radius: r * 0.17 * turn, startAngle: .degrees(200), endAngle: .degrees(340), clockwise: false) }, with: .color(white), style: pen)
            } else {
                glow(ex, ey, min(ew, tall) * 0.6, max(ew, tall) + S * 0.062, 0.6, &g)
                g.fill(Path(roundedRect: CGRect(x: ex - ew, y: ey - tall, width: 2 * ew, height: 2 * tall), cornerRadius: min(ew, tall)), with: .color(white))
                if mood == "sad" { g.fill(Path { p in p.move(to: CGPoint(x: ex - q * r * 0.2, y: ey - tall - 2)); p.addLine(to: CGPoint(x: ex + q * r * 0.2, y: ey - tall - 2)); p.addLine(to: CGPoint(x: ex + q * r * 0.2, y: ey + r * 0.02)); p.closeSubpath() }, with: .color(Ui.ground)) }
            }
        }
        if ["happy", "giggle", "sad"].contains(mood), voice != "speak" { let up = mood != "sad"; g.stroke(Path { p in p.addArc(center: CGPoint(x: m + gx * 0.4 * r, y: m + (Y + (up ? 0.42 : 0.6)) * r), radius: r * 0.15, startAngle: .degrees(up ? 25 : 205), endAngle: .degrees(up ? 155 : 335), clockwise: false) }, with: .color(white), style: StrokeStyle(lineWidth: r * 0.075, lineCap: .round)) }
        if voice == "speak" { for k in 0..<5 { let a = r * (0.03 + 0.1 * abs(sin(t * 11 + Double(k) * 1.3))), x = m + gx * r * 0.4 + Double(k - 2) * r * 0.13; g.fill(Path(CGRect(x: x - r * 0.03, y: m + (Y + 0.54) * r - a, width: r * 0.06, height: 2 * a)), with: .color(color)) } }
    }
}
