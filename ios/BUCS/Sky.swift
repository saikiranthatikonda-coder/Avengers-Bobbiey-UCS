import Foundation

/// The weather without the PC: NOAA's world model GFS, one request, served by PacIOOS (University of Hawaii) and free for any use. The same calculation as skydata.py on the PC and
/// Sky.java on Android, held against the same saved answer by the tests. What the model does not say is an estimate: cloud from the radiation on the ground, the chance of rain from
/// how much of the area around gets rain. Thunderstorms are not in it. That server ignores some internet addresses completely (seen on 31 Dec 2026), so there is a second source:
/// the station forecasts of Germany's weather service, for places all over the world.
struct Sky {
    struct Day { var date = "", high = -999.0, low = 999.0, code = 0, chance = -1, up = "", down = "" }      // chance -1: the source does not say
    var temp = 0.0, feels = 0.0, humidity = 0.0, wind = 0.0, code = 0, days: [Day] = [], from = "", rest = false      // the station that speaks, and whether today is only the rest of it
    static let vars = ["tmp2m", "rh2m", "ugrd10m", "vgrd10m", "pratesfc", "dswrfsfc", "dlwrfsfc"], edge = sin(-0.833 * Double.pi / 180)

    static func text(_ t: Int, _ f: String) -> String { let x = DateFormatter(); x.locale = Locale(identifier: "en_US_POSIX"); x.timeZone = TimeZone(identifier: "UTC"); x.dateFormat = f; return x.string(from: Date(timeIntervalSince1970: Double(t))) }
    static func floorDiv(_ a: Int, _ b: Int) -> Int { Int((Double(a) / Double(b)).rounded(.down)) }
    static func midnight(_ now: Int, _ off: Int) -> Int { floorDiv(now + off, 86400) * 86400 - off }
    /// A box of one degree on the model's own grid: the question does not tell the place.
    static func url(_ la: Double, _ lo: Double, _ now: Int, _ off: Int) -> String {
        let y = max(-89.5, min(89.5, (la * 2).rounded() / 2)), x = (lo * 2).rounded() / 2, a = floorDiv(min(midnight(now, off), now - 3600), 21600) * 21600 - 10800
        func ring(_ v: Double) -> Double { let r = v.truncatingRemainder(dividingBy: 360); return r < 0 ? r + 360 : r }
        var w = ring(x - 0.5), e = ring(x + 0.5); if w > e { if e == 0 { w = 358.5; e = 359.5 } else { w = 0; e = 1 } }                      // at Greenwich the grid ends: the box beside it
        let t = text(a, "yyyy-MM-dd'T'HH:mm:ss'Z'"), box = String(format: "%%5B(%.1f):1:(%.1f)%%5D%%5B(%.1f):1:(%.1f)%%5D", locale: Locale(identifier: "en_US_POSIX"), y - 0.5, y + 0.5, w, e)
        return "https://pae-paha.pacioos.hawaii.edu/erddap/griddap/ncep_global.csvp?" + vars.map { "\($0)%5B(\(t)):1:last%5D\(box)" }.joined(separator: ",")
    }
    /// Sine of the height of the sun.
    static func sun(_ t: Double, _ la: Double, _ lo: Double) -> Double {
        let d = Double.pi / 180, n = (t - 946728000) / 86400, g = (357.529 + 0.98560028 * n).truncatingRemainder(dividingBy: 360) * d, q = 280.459 + 0.98564736 * n
        let el = (q + 1.915 * sin(g) + 0.02 * sin(2 * g)) * d, e = (23.439 - 3.6e-7 * n) * d, dec = asin(sin(e) * sin(el)), ra = atan2(cos(e) * sin(el), cos(el))
        let h = ((18.697374558 + 24.06570982441908 * n).truncatingRemainder(dividingBy: 24) * 15 + lo) * d - ra, p = la * d
        return sin(p) * sin(dec) + cos(p) * cos(dec) * cos(h)
    }
    static func clear(_ a: Double, _ b: Double, _ la: Double, _ lo: Double) -> Double {
        var s = 0.0
        for i in 0..<18 { let c = sun(a + (b - a) * (Double(i) + 0.5) / 18, la, lo); if c > 0.01 { s += 1098 * c * exp(-0.057 / c) } }
        return s / 18
    }
    static func vapour(_ t: Double, _ rh: Double) -> Double { max(0, rh) / 100 * 6.105 * exp(17.27 * t / (237.7 + t)) }
    static func cloud(_ t: Double, _ rh: Double, _ down: Double, _ light: Double, _ clear: Double) -> Double {
        if clear > 120 { let k = min(1, light / clear); return k < 0.93 ? 100 * min(1, pow((1 - k) / 0.75, 1 / 3.4)) : 0 }
        let k = 273.15 + t, eps = 1.24 * pow(vapour(t, rh) / k, 1.0 / 7)
        return 100 * max(0, min(1, (down / (5.670374e-8 * k * k * k * k) - eps) / max(0.05, 1 - eps)))
    }
    static func word(_ mm: Double, _ cloud: Double, _ t: Double) -> Int {
        if mm >= 0.1 { return (t <= 0.5 ? 71 : 61) + 2 * (mm < 2.5 ? 0 : mm < 7.6 ? 1 : 2) }
        return cloud.isNaN ? 2 : cloud < 15 ? 0 : cloud < 35 ? 1 : cloud < 75 ? 2 : 3
    }

    /// The table of the answer → the weather of a place, or nil when it is none. `off`: this phone's seconds ahead of UTC.
    static func read(_ csv: String, _ la: Double, _ lo: Double, _ now: Int, _ off: Int) -> Sky? {
        let lines = csv.split(whereSeparator: \.isNewline)
        guard lines.count >= 20, lines[0].hasPrefix("time (UTC),latitude") else { return nil }
        let iso = DateFormatter(); iso.locale = Locale(identifier: "en_US_POSIX"); iso.timeZone = TimeZone(identifier: "UTC"); iso.dateFormat = "yyyy-MM-dd'T'HH:mm:ss'Z'"
        var by: [Int: [String: [Double]]] = [:], clock: [Substring: Int] = [:]
        for l in lines.dropFirst() {
            let c = l.split(separator: ",", omittingEmptySubsequences: false); guard c.count == 3 + vars.count else { continue }
            if clock[c[0]] == nil { guard let t = iso.date(from: String(c[0])) else { return nil }; clock[c[0]] = Int(t.timeIntervalSince1970) }
            by[clock[c[0]]!, default: [:]]["\(c[1]),\(c[2])"] = c[1...].map { Double($0) ?? .nan }
        }
        let ts = by.keys.sorted(); var mix: [[Double]] = [], share: [Double] = []
        for t in ts {
            var near: [(Double, [Double])] = [], wet = 0, said = 0
            for (k, v) in by[t]! {
                var r = v; let o = by[t - 10800]?[k]
                if t % 21600 == 0 { for i in 6..<9 { r[i] = o == nil ? .nan : Swift.max(0, 2 * v[i] - o![i]) } }                              // the mean of six hours without the first three
                var dx = (v[1] - lo + 180).truncatingRemainder(dividingBy: 360); dx = (dx < 0 ? dx + 360 : dx) - 180
                near.append((Swift.max(0.02, hypot(v[0] - la, dx * cos(la * Double.pi / 180))), Array(r[2...]))); if !r[6].isNaN { said += 1; if r[6] * 10800 >= 0.2 { wet += 1 } }
            }
            near.sort { $0.0 < $1.0 }
            mix.append((0..<7).map { k in let ok = near.prefix(4).filter { !$0.1[k].isNaN }, w = ok.reduce(0.0) { $0 + 1 / ($1.0 * $1.0) }; return ok.isEmpty ? .nan : ok.reduce(0.0) { $0 + $1.1[k] / ($1.0 * $1.0) } / w })
            share.append(said >= 9 ? 100 * Double(wet) / Double(said) : .nan)
        }
        var all = Days(la: la, lo: lo, now: now, off: off)
        for i in stride(from: 1, to: ts.count, by: 1) {
            let a = mix[i - 1], b = mix[i]; guard ts[i] - ts[i - 1] == 10800, !(a[0] + b[0] + a[1] + b[1] + a[2] + b[2] + a[3] + b[3]).isNaN else { continue }
            let mm = b[4] * 3600, cl = (b[5] + b[6]).isNaN ? Double.nan : cloud((a[0] + b[0]) / 2 - 273.15, (a[1] + b[1]) / 2, b[6], b[5], clear(Double(ts[i - 1]), Double(ts[i]), la, lo))
            for h in 1...3 {
                let t = ts[i - 1] + h * 3600, g = Double(h) / 3; func m(_ k: Int) -> Double { a[k] * (1 - g) + b[k] * g }
                let tc = m(0) - 273.15, rh = Swift.max(1, Swift.min(100, m(1))), w = 3.6 * hypot(m(2), m(3)), c = word(mm.isNaN ? 0 : mm, cl, tc)
                all.hour(t, tc, rh, w, c, mm, share[i].isNaN ? .nan : 5 * (Swift.max(share[i], mm >= 0.5 ? 60 : 0) / 5).rounded())
            }
        }
        return all.done()
    }

    /// Hours to days: the same for both sources.
    private struct Days {
        let la: Double, lo: Double, now: Int, off: Int
        var out = Sky(), best = Int.max, days = [Day](repeating: Day(), count: 7), n = [Int](repeating: 0, count: 7), sum = [Double](repeating: 0, count: 7), wet = [Int](repeating: 0, count: 7), rain = [Int](repeating: 0, count: 7), said = [Int](repeating: 0, count: 7), light = [[Int]](repeating: [0, 0, 0, 0], count: 7), every = [[Int]](repeating: [0, 0, 0, 0], count: 7)
        init(la: Double, lo: Double, now: Int, off: Int) { self.la = la; self.lo = lo; self.now = now; self.off = off }
        mutating func hour(_ t: Int, _ tc: Double, _ rh: Double, _ w: Double, _ c: Int, _ mm: Double, _ chance: Double) {
            if abs(t - now) < best { best = abs(t - now); out.temp = tc; out.humidity = rh; out.wind = w; out.feels = tc + 0.33 * Sky.vapour(tc, rh) - 0.7 * w / 3.6 - 4; out.code = c }
            let d = Sky.floorDiv(t - 1 - Sky.midnight(now, off), 86400); guard d >= 0, d < 7 else { return }
            days[d].high = Swift.max(days[d].high, tc); days[d].low = Swift.min(days[d].low, tc); n[d] += 1; if !mm.isNaN { sum[d] += mm; said[d] += 1 }; if c > 50 { wet[d] = Swift.max(wet[d], c); rain[d] += 1 }
            every[d][Swift.min(3, c)] += 1; if Sky.sun(Double(t), la, lo) > Sky.edge { light[d][Swift.min(3, c)] += 1 }; if !chance.isNaN { days[d].chance = Swift.max(days[d].chance, Int(chance.rounded())) }
        }
        func done() -> Sky? {
            if best > 7200 { return nil }
            var o = out; o.rest = n[0] < 18; let day0 = Sky.midnight(now, off)
            for d in 0..<7 {
                if n[d] < (d == 0 ? 1 : 20) { break }
                var x = days[d]; let a = day0 + d * 86400; x.date = Sky.text(a + off, "yyyy-MM-dd"); var old = Sky.sun(Double(a), la, lo) - Sky.edge
                for i in 1...288 { let v = Sky.sun(Double(a + i * 300), la, lo) - Sky.edge; if old * v < 0 { let hm = Sky.text(a + off + (i - 1) * 300 + Int((300 * old / (old - v)).rounded()), "HH:mm"); if v > 0 { x.up = hm } else { x.down = hm } }; old = v }
                let l = light[d].reduce(0, +) > 0 ? light[d] : every[d], all = l.reduce(0, +); var c = 0, seen = l[0]; while c < 3 && seen <= all / 2 { c += 1; seen += l[c] }
                x.code = wet[d] > 0 && (said[d] > 0 ? sum[d] >= 0.5 : rain[d] >= 2) ? wet[d] : c; o.days.append(x)
            }
            return o
        }
    }

    // ── the second source: DWD's forecast for the nearest of some 5,600 stations (CC BY 4.0), through Bright Sky, which is free for all purposes ──
    static func secondUrl(_ la: Double, _ lo: Double, _ now: Int, _ off: Int) -> String {
        let day = midnight(now, off), f = "yyyy-MM-dd'T'HH:mm:ss'Z'", p = String(format: "lat=%.1f&lon=%.1f", locale: Locale(identifier: "en_US_POSIX"), la, lo)
        return "https://api.brightsky.dev/weather?\(p)&date=\(text(day, f))&last_date=\(text(day + 7 * 86400, f))&max_dist=100000&tz=Etc/UTC"
    }
    static func second(_ s: String, _ la: Double, _ lo: Double, _ now: Int, _ off: Int) -> Sky? {
        let j = J(data: Data(s.utf8)), rows = j["weather"].list; guard rows.count >= 12 else { return nil }
        let f = DateFormatter(); f.locale = Locale(identifier: "en_US_POSIX"); f.timeZone = TimeZone(identifier: "UTC"); f.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
        var all = Days(la: la, lo: lo, now: now, off: off), who = "", best = Int.max
        for x in rows {
            guard let at = f.date(from: String(x["timestamp"].str.prefix(19))), let tc = x["temperature"].num, let w = x["wind_speed"].num else { continue }
            let t = Int(at.timeIntervalSince1970), mm = x["precipitation"].num ?? .nan, c = x["condition"].str, p = [x["precipitation_probability"].num, x["precipitation_probability_6h"].num].compactMap { $0 }.max() ?? .nan
            guard let rh = x["relative_humidity"].num ?? x["dew_point"].num.map({ Swift.min(100, 100 * vapour($0, 100) / vapour(tc, 100)) }) else { continue }
            let some = Swift.max(0.1, mm.isNaN ? 0 : mm)
            let code = c == "thunderstorm" ? 95 : c == "fog" ? 45 : ["snow", "sleet", "hail"].contains(c) ? word(some, 0, 0) : c == "rain" ? word(some, 0, 9) : word(0, x["cloud_cover"].num ?? .nan, tc)
            all.hour(t, tc, rh, w, code, mm, p); if abs(t - now) < best { best = abs(t - now); who = x["source_id"].str }
        }
        guard var out = all.done() else { return nil }
        if let q = j["sources"].list.first(where: { $0["id"].str == who }) { out.from = "\(q["station_name"].str.capitalized), \(Int(((q["distance"].num ?? 0) / 1000).rounded())) km away" }
        return out
    }
    /// What was kept may come from either source.
    static func any(_ s: String, _ la: Double, _ lo: Double, _ now: Int, _ off: Int) -> Sky? { s.hasPrefix("{") ? second(s, la, lo, now, off) : read(s, la, lo, now, off) }

    // ── the air ──
    /// NASA GEOS-CF, fine dust of the last day at the nearest grid point: free for any use.
    static func air(_ la: Double, _ lo: Double) -> String { "https://opendap.nccs.nasa.gov/dods/gmao/geos-cf/v2/fcst/aqc_tavg_1hr_glo_L1440x721_slv.latest.ascii?pm25_rh35%5B0:2:46%5D%5B0%5D%5B\(Int(((la + 90) * 4).rounded()))%5D%5B\(Int(((lo + 180) * 4).rounded()) % 1440)%5D" }
    /// The US index out of that table: the mean of the 24 hours before now. Single hours of the archive carry a wrong date and are left out.
    static func index(_ s: String, _ now: Int) -> Int? {
        var v: [Double] = [], t: [Double] = [], time = false
        for l in s.split(whereSeparator: \.isNewline) { if l.hasPrefix("time,") { time = true } else if l.hasPrefix("lev,") { break } else if time { t = l.split(separator: ",").map { Double($0.trimmingCharacters(in: .whitespaces)) ?? 0 } } else if l.hasPrefix("["), let x = l.split(separator: ",").last { v.append(Double(x.trimmingCharacters(in: .whitespaces)) ?? .nan) } }
        let got = zip(t, v).filter { let u = ($0.0 - 719164) * 86400 - Double(now); return u <= 3600 && u > -86400 && $0.1 >= 0 && $0.1 < 5000 }.map(\.1); guard got.count >= 4 else { return nil }
        return Sky.us(got.reduce(0, +) / Double(got.count))
    }
    static func us(_ v: Double) -> Int { let p = [0, 9.0, 35.4, 55.4, 125.4, 225.4, 325.4], a = [0.0, 50, 100, 150, 200, 300, 500]; for i in 1..<7 where v <= p[i] { return Int((a[i - 1] + (a[i] - a[i - 1]) * (v - p[i - 1]) / (p[i] - p[i - 1])).rounded()) }; return 500 }
}
