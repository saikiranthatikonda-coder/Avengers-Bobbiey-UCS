import SwiftUI

/// A world map of its own: land from Natural Earth (public domain), points on it, two fingers to zoom, a tap to read. No map service is asked.
struct WorldMap: View {
    let points: [J]
    private struct Spot { var x: Double, y: Double }
    @State private var c = Spot(x: 10, y: 15)           // longitude, latitude in the middle
    @State private var z = 0.0                          // points of the screen for one degree
    @State private var from: (Spot, Double)?
    @State private var chosen: Int?
    @State private var land: Path?
    @State private var w = 340.0
    private var h: Double { w * 0.62 }
    private var fit: Double { max(w / 360, h / 172) }
    private var zoom: Double { max(z, fit) }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Canvas { g, _ in draw(&g) }
                .frame(maxWidth: .infinity).frame(height: h).background(Ui.hex(0x03101C)).clipShape(RoundedRectangle(cornerRadius: 16)).overlay(RoundedRectangle(cornerRadius: 16).strokeBorder(Ui.edge))
                .background(GeometryReader { p in Color.clear.onAppear { w = Double(p.size.width); begin() }.onChange(of: p.size.width) { w = Double(p.size.width) } })
                .contentShape(Rectangle())
                .gesture(MagnifyGesture().onChanged { m in if from == nil { from = (c, zoom) }; z = min(fit * 60, max(fit, from!.1 * Double(m.magnification))); hold() }.onEnded { _ in from = nil })
                .simultaneousGesture(DragGesture(minimumDistance: 8).onChanged { d in if from == nil { from = (c, zoom) }; c = Spot(x: from!.0.x - Double(d.translation.width) / zoom, y: from!.0.y + Double(d.translation.height) / zoom); hold() }.onEnded { _ in from = nil }, including: zoom > fit * 1.02 ? .all : .none)      // the whole world stays still, so that the page can scroll
                .onTapGesture(count: 2) { p in to(2.2, p) }
                .onTapGesture { p in pick(p) }
                .accessibilityElement().accessibilityLabel("Map with \(points.count) places")
            HStack(spacing: 8) {
                Say(chosen.flatMap { $0 < points.count ? [points[$0]["title"].str, points[$0]["sub"].str].filter { !$0.isEmpty }.joined(separator: "\n") : nil } ?? "Two fingers zoom. Tap a point to read it.", 14, chosen == nil ? Ui.dim : Ui.ink).frame(maxWidth: .infinity, alignment: .leading)
                Button { to(0.45, CGPoint(x: w / 2, y: h / 2)) } label: { Image(systemName: "minus") }.buttonStyle(Key(small: true)).frame(width: 44).accessibilityLabel("Zoom out")
                Button { to(2.2, CGPoint(x: w / 2, y: h / 2)) } label: { Image(systemName: "plus") }.buttonStyle(Key(small: true)).frame(width: 44).accessibilityLabel("Zoom in")
            }
        }.task { land = await Land.shared.path }
    }
    /// A small area, like the radar's, starts filled with it.
    private func begin() {
        guard z == 0, points.count > 1 else { return }
        let la = points.map { $0["lat"].num ?? 0 }, lo = points.map { $0["lon"].num ?? 0 }, a = la.min()!, b = la.max()!, d = lo.min()!, e = lo.max()!
        if b - a < 30 && e - d < 60 { z = max(fit, min(w / max(1, (e - d) * 1.3), h / max(0.6, (b - a) * 1.4))); c = Spot(x: (d + e) / 2, y: (a + b) / 2) }
        hold()
    }
    private func hold() { let x = w / 2 / zoom, y = h / 2 / zoom; c.x = max(-180 + x, min(180 - x, c.x)); c.y = max(min(-88 + y, 0), min(max(84 - y, 0), c.y)) }
    private func to(_ k: Double, _ p: CGPoint) { let x = Double(p.x) - w / 2, y = Double(p.y) - h / 2, lon = c.x + x / zoom, lat = c.y - y / zoom; z = min(fit * 60, max(fit, zoom * k)); c = Spot(x: lon - x / zoom, y: lat + y / zoom); hold() }
    private func at(_ o: J) -> Spot { Spot(x: w / 2 + ((o["lon"].num ?? 0) - c.x) * zoom, y: h / 2 - ((o["lat"].num ?? 0) - c.y) * zoom) }
    private func pick(_ p: CGPoint) { chosen = points.indices.map { ($0, hypot(at(points[$0]).x - Double(p.x), at(points[$0]).y - Double(p.y))) }.filter { $0.1 < 28 }.min { $0.1 < $1.1 }?.0 }
    private func draw(_ g: inout GraphicsContext) {
        let k = zoom
        if let land { let p = land.applying(CGAffineTransform(a: k, b: 0, c: 0, d: k, tx: w / 2 - c.x * k, ty: h / 2 + c.y * k)); g.fill(p, with: .color(Ui.hex(0x0B2A3F)), style: FillStyle(eoFill: true)); g.stroke(p, with: .color(Ui.cyan.opacity(0.48)), lineWidth: 0.7) }
        let see = w / k, step = see > 120 ? 30.0 : see > 40 ? 10 : see > 12 ? 5 : see > 5 ? 2 : see > 2 ? 1 : 0.5, up = h / k / 2      // the grid gets finer with the zoom
        var net = Path()
        for x in stride(from: ((c.x - see / 2) / step).rounded(.up) * step, through: c.x + see / 2, by: step) { let v = w / 2 + (x - c.x) * k; net.move(to: CGPoint(x: v, y: 0)); net.addLine(to: CGPoint(x: v, y: h)) }
        for y in stride(from: ((c.y - up) / step).rounded(.up) * step, through: c.y + up, by: step) { let v = h / 2 - (y - c.y) * k; net.move(to: CGPoint(x: 0, y: v)); net.addLine(to: CGPoint(x: w, y: v)) }
        g.stroke(net, with: .color(Ui.cyan.opacity(see > 120 ? 0.1 : 0.2)), lineWidth: 0.5)
        for (i, o) in points.enumerated().reversed() {
            let p = at(o), me = o["layer"].str == "me", t = o["tone"].str, col = me ? Ui.green : t.isEmpty ? Ui.cyan : Ui.tone(t), r = me ? 5 : t == "bad" ? 4.2 : 2.8
            if p.x < -20 || p.y < -20 || p.x > w + 20 || p.y > h + 20 { continue }
            func disc(_ k: Double) -> Path { Path(ellipseIn: CGRect(x: p.x - k, y: p.y - k, width: 2 * k, height: 2 * k)) }
            if me && see < 40 { for km in [50.0, 100, 150] { let e = km * k / 111, q = e / max(0.2, cos((o["lat"].num ?? 0) * .pi / 180)); g.stroke(Path(ellipseIn: CGRect(x: p.x - q, y: p.y - e, width: 2 * q, height: 2 * e)), with: .color(Ui.green.opacity(0.4)), lineWidth: 0.7) } }      // around you: 50, 100, 150 km
            g.fill(disc(r * 2.4), with: .color(col.opacity(0.22))); g.fill(disc(r), with: .color(col))
            if i == chosen { g.stroke(disc(r * 2.6), with: .color(.white), lineWidth: 1.6) }
        }
    }
}

/// The shapes of the continents out of the TopoJSON file the dashboard uses, read once.
actor Land {
    static let shared = Land()
    private var kept: Path?
    var path: Path { if let kept { return kept }; let p = Land.read(Bundle.main.url(forResource: "land", withExtension: "json").flatMap { try? Data(contentsOf: $0) } ?? Data()); kept = p; return p }
    static func read(_ d: Data) -> Path {
        let t = J(data: d), s = t["transform"]["scale"], o = t["transform"]["translate"], sx = s[0].num ?? 1, sy = s[1].num ?? 1, ox = o[0].num ?? 0, oy = o[1].num ?? 0
        let arcs = t["arcs"].list.map { a -> [CGPoint] in var x = 0.0, y = 0.0; return a.list.map { p in x += p[0].num ?? 0; y += p[1].num ?? 0; return CGPoint(x: x * sx + ox, y: y * sy + oy) } }
        var out = Path()
        func ring(_ r: J) {
            var one = Path(), turn = 0.0, was = 0.0, over = false, first = true      // Russia and Fiji cross the date line: go on past 180° and draw the rest on the other side, no line across the world
            for n in r.list {
                let k = n.int, i = k < 0 ? ~k : k
                if i >= arcs.count { continue }
                for p in (k < 0 ? arcs[i].reversed() : arcs[i]).dropFirst(first ? 0 : 1) {
                    if !first && p.y > -60 && abs(p.x - was) > 180 { turn += p.x < was ? 360 : -360; over = true }
                    was = p.x
                    if first { one.move(to: CGPoint(x: p.x, y: -p.y)); first = false } else { one.addLine(to: CGPoint(x: p.x + turn, y: -p.y)) }
                }
            }
            one.closeSubpath(); out.addPath(one)
            if over { out.addPath(one, transform: .init(translationX: 360, y: 0)); out.addPath(one, transform: .init(translationX: -360, y: 0)) }
        }
        for g in t["objects"]["land"]["geometries"].list { for a in g["arcs"].list { if g["type"].str == "MultiPolygon" { a.list.forEach(ring) } else { ring(a) } } }
        return out
    }
}
