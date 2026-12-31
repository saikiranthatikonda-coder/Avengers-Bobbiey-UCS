import SwiftUI

/// Draws what a section is made of (mobilesections.py on the PC, Here.swift on the phone): figures, bars, lists, maps, sentences, agents. A block it does not know is left out.
struct Blocks: View {
    let blocks: [J], color: Color
    private let b = Bucs.me
    init(_ j: [J], _ c: Color) { blocks = j; color = c }
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            ForEach(Array(blocks.enumerated()), id: \.offset) { _, x in
                let t = x["t"].str, a = x["items"].list
                if ["text", "figures", "bars", "rows", "map", "agents"].contains(t) {
                    if !x["title"].str.isEmpty { Kicker(x["title"].str, color).padding(.top, 8).accessibilityAddTraits(.isHeader) }
                    switch t {
                    case "text": Say(x["text"].str, 16).textSelection(.enabled).card()
                    case "figures": Even(min: 104) { ForEach(a.indices, id: \.self) { figure(a[$0]) } }
                    case "bars": VStack(spacing: 11) { ForEach(a.indices, id: \.self) { bar(a[$0]) } }.card()
                    case "rows": rows(a, max(a.count, x["n"].int))
                    case "map": WorldMap(points: a)
                    default: Even(min: 150, gap: 10) { ForEach(a.indices, id: \.self) { agent(a[$0]) } }
                    }
                }
            }
        }
    }
    @ViewBuilder private func figure(_ f: J) -> some View {
        let v = f["v"].str
        VStack(alignment: f["pct"].has ? .center : .leading, spacing: 5) {
            if let p = f["pct"].num { Ring(v: p, s: v, c: color).frame(height: 62) } else { Text(v).font(Ui.bold(v.count > 16 ? 14 : v.count > 9 ? 17 : 23)).foregroundStyle(Ui.ink).lineLimit(3).minimumScaleFactor(0.7) }
            Say(f["k"].str, 13, Ui.dim)
        }.padding(11).frame(maxWidth: .infinity, maxHeight: .infinity, alignment: f["pct"].has ? .top : .topLeading).glass().accessibilityElement(children: .ignore).accessibilityLabel(f["k"].str + " " + v)
    }
    private func bar(_ f: J) -> some View {
        VStack(spacing: 5) {
            HStack { Say(f["k"].str, 15); Spacer(minLength: 8); Text(f["v"].str).font(Ui.bold(15)).foregroundStyle(color) }
            GeometryReader { g in ZStack(alignment: .leading) { Capsule().fill(Ui.cyan.opacity(0.12)); Capsule().fill(color).frame(width: max(0, min(1, f["of"].num ?? 0)) * g.size.width) } }.frame(height: 6)
        }.accessibilityElement(children: .combine)
    }
    private func rows(_ a: [J], _ n: Int) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(a.indices, id: \.self) { i in
                if i > 0 { Rectangle().fill(Ui.cyan.opacity(0.1)).frame(height: 1) }
                row(a[i])
            }
            if n > a.count { Say("and \(n - a.count) more in the full section", 13.5, Ui.dim).padding(.vertical, 8) }
        }.padding(.horizontal, 14).padding(.vertical, 4).frame(maxWidth: .infinity, alignment: .leading).glass()
    }
    @ViewBuilder private func row(_ f: J) -> some View {
        let tone = Ui.tone(f["tone"].str), url = f["url"].str.hasPrefix("https://") ? f["url"].str : ""
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top, spacing: 10) {
                if !f["tone"].str.isEmpty { Circle().fill(tone).frame(width: 8, height: 8).padding(.top, 6) }
                VStack(alignment: .leading, spacing: 3) {
                    Say(f["title"].str, 16)
                    if !f["sub"].str.isEmpty { Say(f["sub"].str, 13.5, Ui.dim) }
                    if !url.isEmpty { Text("OPEN THE SOURCE").font(Ui.disp(9.5)).foregroundStyle(Ui.cyan).padding(.top, 2) }
                }.frame(maxWidth: .infinity, alignment: .leading)
                if !f["tag"].str.isEmpty { Text(f["tag"].str).font(Ui.bold(12.5)).foregroundStyle(tone).multilineTextAlignment(.trailing).frame(maxWidth: 120, alignment: .trailing).fixedSize(horizontal: true, vertical: false) }
            }.contentShape(Rectangle()).onTapGesture { if !url.isEmpty { Ui.web(url) } }.accessibilityElement(children: .combine).accessibilityAddTraits(url.isEmpty ? [] : .isLink)
            let d = f["do"].list.prefix(3)
            if !d.isEmpty { HStack(spacing: 8) { ForEach(d.indices, id: \.self) { i in let w = d[i][1].str; Button(d[i][0].str) { b.act(w, d[i][2].str) }.buttonStyle(Key(c: ["stop", "no", "drop"].contains(w) ? Ui.dim : w == "yes" ? Ui.green : Ui.cyan, small: true)) } }.fixedSize(horizontal: false, vertical: true) }
        }.padding(.vertical, 10)
    }
    private func agent(_ f: J) -> some View {
        let c = Ui.agent(f["key"].str), s = f["status"].str, busy = !s.isEmpty && s != "idle"
        return Button { b.talkTo(f["key"].str) } label: {
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 9) { Circle().fill(c.opacity(0.25)).overlay(Circle().strokeBorder(c)).frame(width: 16, height: 16); Text(f["name"].str).font(Ui.disp(11.5)).foregroundStyle(c).minimumScaleFactor(0.7).lineLimit(1) }
                Say(f["role"].str, 14.5).multilineTextAlignment(.leading)
                Say(busy ? f["task"].str.isEmpty ? s : f["task"].str : "ready", 13, busy ? Ui.orange : Ui.dim).multilineTextAlignment(.leading).lineLimit(3)
            }.padding(13).frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading).glass(Ui.panel, c.opacity(busy ? 0.9 : 0.4)).contentShape(Rectangle())
        }.buttonStyle(.plain).accessibilityLabel("Talk to " + f["name"].str)
    }
}
struct Ring: View {
    let v: Double, s: String, c: Color
    var body: some View {
        ZStack {
            Circle().trim(from: 0, to: 0.75).stroke(Ui.cyan.opacity(0.14), style: StrokeStyle(lineWidth: 5, lineCap: .round)).rotationEffect(.degrees(135))
            Circle().trim(from: 0, to: 0.75 * max(0, min(100, v)) / 100).stroke(c, style: StrokeStyle(lineWidth: 5, lineCap: .round)).rotationEffect(.degrees(135)).opacity(v > 0 ? 1 : 0)
            Text(s).font(Ui.bold(s.count > 5 ? 13 : 17)).foregroundStyle(Ui.ink)
        }.padding(3).aspectRatio(1, contentMode: .fit)
    }
}
