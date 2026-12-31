import Contacts
import EventKit
import Foundation

/// THIS PHONE: sections the phone fills by itself, also when the PC is off, in the same building blocks as the PC's sections.
/// The open sources need no key. They get a place rounded to about a kilometre and nothing else about you.
@MainActor enum Here {
    static let ALL = [("p_phone", "Phone Status", "hulk"), ("p_weather", "Weather Here", "thor"), ("p_news", "Headlines", "widow"), ("p_quakes", "Earthquakes", "hawkeye"), ("p_agenda", "Phone Calendar", "captain"),
                      ("p_notes", "Notes", "captain"), ("p_clock", "Alarms & Timers", "captain"), ("p_tools", "Phone Tools", "stark"), ("p_text", "Check a Text", "widow"), ("p_brain", "AI On This Phone", "vision")]

    static func read(_ key: String) async throws -> J {
        var out: [String: Any] = ["ok": true, "key": key, "as_of": stamp("HH:mm:ss", Date()), "source": "this phone"]
        switch key {
        case "p_phone": out["blocks"] = [Phone.figures().raw!]
        case "p_weather": let (b, from) = try await weather(); out["source"] = from; out["blocks"] = b
        case "p_news": out["source"] = "Google News"; out["blocks"] = [rows("", try await news("https://news.google.com/rss?" + local()))]
        case "p_quakes": out["source"] = "USGS"; out["blocks"] = try await quakes()
        case "p_agenda": out["source"] = "this phone's calendar"; let a = try await events(7); out["blocks"] = a.isEmpty ? [text("Nothing in the next seven days.")] : [rows("next seven days", a)]
        case "p_notes":
            let n = Notes.all
            out["blocks"] = n.isEmpty ? [text("No notes yet. Write one below, or say “note …”.")] : [rows("", n.map { row($0.text, stamp("d MMM HH:mm", Date(timeIntervalSince1970: $0.ts))) })]
            out["ask"] = ["hint": "A new note", "say": "note {x}"]
        case "p_clock":
            let a = Clock.all
            out["blocks"] = a.isEmpty ? [text("No alarm and no timer of BUCS runs. Say “wake me at 6:30” or “set a timer for 5 minutes”.")] : [rows("what will ring", a.map { row($0.name, stamp("EEE HH:mm:ss", $0.at), tag: $0.loud ? "" : "quiet", tone: $0.loud ? "" : "warn", acts: [["STOP IT", "unset", $0.id]]) })]
            out["actions"] = [["TIMER 5 MIN", "set a timer for 5 minutes"], ["TIMER 25 MIN", "set a timer for 25 minutes"]]
        case "p_tools":
            out["blocks"] = [text("Works without the PC, by a press or by voice. You can also say: “call Mum”, “navigate to the airport”, “wake me at 6:30”, “note buy oat milk”, “open WhatsApp on my phone”.")]
            out["actions"] = [["TORCH ON", "torch on"], ["TORCH OFF", "torch off"], ["TIMER 5 MIN", "set a timer for 5 minutes"], ["RING MY PHONE", "ring my phone"], ["MY PLACE", "where am I"], ["BATTERY", "battery of my phone"]]
        default: throw URLError(.badURL)
        }
        return J(out)
    }
    static func text(_ s: String) -> [String: Any] { ["t": "text", "title": "", "text": s] }
    static func rows(_ title: String, _ a: [[String: Any]], n: Int? = nil) -> [String: Any] { ["t": "rows", "title": title, "items": a, "n": n ?? a.count] }
    static func row(_ title: String, _ sub: String = "", tag: String = "", tone: String = "", url: String = "", acts: [[String]] = []) -> [String: Any] { ["title": title, "sub": sub, "tag": tag, "tone": tone, "url": url, "do": acts] }
    static func fig(_ k: String, _ v: String, _ pct: Int? = nil) -> [String: Any] { pct.map { ["k": k, "v": v, "pct": $0] } ?? ["k": k, "v": v] }
    static func stamp(_ f: String, _ d: Date, zone: TimeZone? = nil) -> String { let x = DateFormatter(); x.locale = Locale(identifier: "en_GB"); x.dateFormat = f; if let zone { x.timeZone = zone }; return x.string(from: d) }

    // ── weather ──
    nonisolated static func sky(_ c: Int) -> String { c == 0 ? "clear" : c <= 2 ? "partly cloudy" : c == 3 ? "cloudy" : c <= 48 ? "fog" : c <= 57 ? "drizzle" : c <= 67 ? "rain" : c <= 77 ? "snow" : c <= 82 ? "showers" : c <= 86 ? "snow showers" : "thunderstorm" }      // WMO codes
    /// What the source left out is not told: never "clear", never 0%.
    nonisolated static func sky(_ c: J) -> String { c.has ? sky(c.int) : "not told" }
    nonisolated static func share(_ k: String, _ v: J) -> [String: Any] { v.has ? ["k": k, "v": "\(v.int)%", "pct": v.int] : ["k": k, "v": "not told"] }
    static func forecast() async throws -> (J, Double, Double) {
        let p = try await Place.me.now()
        let now = Int(Date().timeIntervalSince1970), off = TimeZone.current.secondsFromGMT()
        // a forecast covers seven days: when the source is silent, the last one still says what it is like now
        let my = UserDefaults.standard, box = "\(Int((p.lat * 2).rounded())),\(Int((p.lon * 2).rounded()))"; var at = my.integer(forKey: "sky_at"), got: Sky?
        let kept = my.string(forKey: "sky_box") == box && at <= now && now - at < 86400 ? my.string(forKey: "sky") ?? "" : ""
        for i in 0..<2 where got == nil && (kept.isEmpty || now - at >= (i == 0 ? 1800 : 10800)) {      // the second source, for a station nearby, only when there is nothing or something old
            do {
                let t = String(decoding: try await i == 0 ? Net.open(Sky.url(p.lat, p.lon, now, off), 6) : Net.open(Sky.secondUrl(p.lat, p.lon, now, off)), as: UTF8.self)
                got = Sky.any(t, p.lat, p.lon, now, off)
                if got != nil { at = now; my.set(t, forKey: "sky"); my.set(box, forKey: "sky_box"); my.set(now, forKey: "sky_at") }
            } catch { if i == 1 && kept.isEmpty { throw error } }
        }
        if got == nil { got = Sky.any(kept, p.lat, p.lon, now, off) }
        guard let s = got else { throw URLError(.cannotParseResponse) }
        let h = (now - at) / 3600
        let d: [String: Any] = ["rest": s.rest, "source": s.from.isEmpty ? "NOAA GFS" : "Deutscher Wetterdienst (CC BY 4.0) via Bright Sky, for " + s.from, "age": h < 1 ? "" : h == 1 ? "1 hour ago" : "\(h) hours ago", "current": ["temperature_2m": s.temp, "apparent_temperature": s.feels, "relative_humidity_2m": s.humidity.rounded(), "wind_speed_10m": s.wind, "weather_code": s.code],
            "daily": ["time": s.days.map(\.date), "weather_code": s.days.map(\.code), "temperature_2m_max": s.days.map(\.high), "temperature_2m_min": s.days.map(\.low), "precipitation_probability_max": s.days.map { $0.chance < 0 ? NSNull() as Any : $0.chance as Any }, "sunrise": s.days.map(\.up), "sunset": s.days.map(\.down)]]
        return (J(d), p.lat, p.lon)
    }
    static func deg(_ j: J) -> String { j.num.map { "\(Int($0.rounded()))" } ?? "?" }
    private static func weather() async throws -> ([[String: Any]], String) {
        let (d, lat, lon) = try await forecast(), n = d["current"], y = d["daily"], rain = y["precipitation_probability_max"]
        var f = [fig("now", deg(n["temperature_2m"]) + " °C"), fig("sky", sky(n["weather_code"])), fig("feels like", deg(n["apparent_temperature"]) + " °C"), share("humidity", n["relative_humidity_2m"]), share("rain today", rain[0]), fig("wind", deg(n["wind_speed_10m"]) + " km/h"), fig("sunrise", String(y["sunrise"][0].str.suffix(5))), fig("sunset", String(y["sunset"][0].str.suffix(5)))]
        if let b = try? await Net.open(Sky.air(lat, lon)), let q = Sky.index(String(decoding: b, as: UTF8.self), Int(Date().timeIntervalSince1970)) { f.append(fig("air quality (US)", "\(q)")) }
        let zone = TimeZone(identifier: "UTC")!, iso = DateFormatter(); iso.locale = Locale(identifier: "en_US_POSIX"); iso.timeZone = zone; iso.dateFormat = "yyyy-MM-dd"
        let days = y["time"].list.enumerated().map { i, t -> [String: Any] in
            let r = rain[i]
            return row(i == 0 ? (d["rest"].yes ? "Rest of today" : "Today") : iso.date(from: t.str).map { stamp("EEEE", $0, zone: zone) } ?? t.str, sky(y["weather_code"][i]) + (r.has ? " · rain \(r.int)%" : ""), tag: "\(deg(y["temperature_2m_max"][i]))° / \(deg(y["temperature_2m_min"][i]))°", tone: r.int > 60 ? "warn" : "")
        }
        return ([["t": "figures", "title": "", "items": f], rows("seven days", days)], d["source"].str + (d["age"].str.isEmpty ? "" : ", read " + d["age"].str))
    }

    // ── headlines and earthquakes ──
    private static func local() -> String { let c = Locale.current.region?.identifier ?? "IN"; return "hl=en-\(c)&gl=\(c)&ceid=\(c):en" }
    static func news(_ url: String) async throws -> [[String: Any]] { try Feed.read(try await Net.open(url)) }
    static func about(_ topic: String) async throws -> [[String: Any]] { try await news("https://news.google.com/rss/search?q=" + (topic.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? "") + "&" + local()) }
    private static func quakes() async throws -> [[String: Any]] {
        let d = J(data: try await Net.open("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson"))
        if !d["features"].has { throw URLError(.cannotParseResponse) }
        let q = d["features"].list.filter { $0["geometry"]["coordinates"][1].has && $0["properties"]["time"].has }.sorted { $0["properties"]["mag"].num ?? 0 > $1["properties"]["mag"].num ?? 0 }
        let all = q.map { o -> ([String: Any], [String: Any]) in
            let p = o["properties"], g = o["geometry"]["coordinates"], m = p["mag"].num ?? 0, tone = m >= 6 ? "bad" : m >= 4.5 ? "warn" : ""
            let t = (p["mag"].has ? String(format: "M %.1f · ", m) : "strength not told · ") + p["place"].str, at = stamp("EEE HH:mm", Date(timeIntervalSince1970: (p["time"].num ?? 0) / 1000))
            return (["lat": g[1].num ?? 0, "lon": g[0].num ?? 0, "title": t, "sub": at, "tone": tone, "layer": "quake"], row(t, at + (g[2].num.map { " · \(Int($0.rounded())) km deep" } ?? ""), tone: tone, url: p["url"].str))
        }
        return [["t": "map", "title": "", "items": all.map(\.0)], rows("strongest of the last 24 hours", all.prefix(25).map(\.1), n: all.count)]
    }

    // ── calendar and contacts: read on the phone, they never leave it ──
    private static let cal = EKEventStore()
    static func events(_ days: Int) async throws -> [[String: Any]] {
        if EKEventStore.authorizationStatus(for: .event) != .fullAccess { throw Missing("calendar", "BUCS needs to read this phone's calendar for this. Nothing leaves the phone.") }
        let n = Date(), p = cal.predicateForEvents(withStart: n, end: n.addingTimeInterval(Double(days) * 86400), calendars: nil)
        return cal.events(matching: p).sorted { $0.startDate < $1.startDate }.prefix(40).map { row($0.title?.isEmpty == false ? $0.title! : "(no title)", $0.location ?? "", tag: stamp($0.isAllDay ? "EEE" : "EEE HH:mm", $0.startDate)) }
    }
    static func allow(_ perm: String) async -> Bool {
        switch perm {
        case "place": return await Place.me.allow()
        case "calendar": return (try? await cal.requestFullAccessToEvents()) ?? false
        case "contacts": return (try? await CNContactStore().requestAccess(for: .contacts)) ?? false
        default: return false
        }
    }
    /// A name in the contacts → name and number: the whole name, then one of its names, then the beginning of one. "my" alone is nobody.
    static func person(_ who: String) async throws -> (name: String, number: String)? {
        let s = CNContactStore.authorizationStatus(for: .contacts)
        var may = s == .authorized
        if #available(iOS 18.0, *), s == .limited { may = true }
        if !may { throw Missing("contacts", "To find \(who) BUCS needs to read this phone's contacts. They stay on the phone.") }
        let w = who.tidy.lowercased()
        if w.isEmpty || w.full("to|my|the|an?") { return nil }
        return await Task.detached {
            let keys = [CNContactFormatter.descriptorForRequiredKeys(for: .fullName), CNContactPhoneNumbersKey as CNKeyDescriptor, CNContactNicknameKey as CNKeyDescriptor]
            guard let l = try? CNContactStore().unifiedContacts(matching: CNContact.predicateForContacts(matchingName: who.tidy), keysToFetch: keys) else { return nil }
            var best: (String, String)?, score = 0
            for c in l {
                guard let t = c.phoneNumbers.first?.value.stringValue, let n = CNContactFormatter.string(from: c, style: .fullName) else { continue }
                let k = fits(n.lowercased(), w)
                if k > score { score = k; best = (n, t) }
            }
            return best.map { (name: $0.0, number: $0.1) }
        }.value
    }
    nonisolated static func fits(_ name: String, _ w: String) -> Int { name == w ? 3 : " \(name) ".contains(" \(w) ") ? 2 : w.count > 2 && " \(name)".contains(" \(w)") ? 1 : 0 }
}

/// The headlines of an RSS feed.
final class Feed: NSObject, XMLParserDelegate {
    private var out: [[String: Any]] = [], tag = "", one: [String: String]?
    static func read(_ d: Data) throws -> [[String: Any]] {
        let f = Feed(), p = XMLParser(data: d)
        p.shouldResolveExternalEntities = false; p.delegate = f
        if !p.parse() && f.out.isEmpty { throw URLError(.cannotParseResponse) }
        return f.out
    }
    func parser(_ p: XMLParser, didStartElement n: String, namespaceURI: String?, qualifiedName: String?, attributes: [String: String]) { tag = n; if n == "item" { one = [:] } }
    func parser(_ p: XMLParser, foundCharacters s: String) { if one != nil, !tag.isEmpty { one![tag, default: ""] += s } }
    func parser(_ p: XMLParser, didEndElement n: String, namespaceURI: String?, qualifiedName: String?) {
        tag = ""
        guard n == "item", let o = one else { return }
        one = nil
        if out.count >= 25 { p.abortParsing(); return }
        var t = (o["title"] ?? "").tidy
        let by = (o["source"] ?? "").tidy
        if !by.isEmpty && t.hasSuffix(" - " + by) { t = String(t.dropLast(by.count + 3)) }
        let f = DateFormatter(); f.locale = Locale(identifier: "en_US_POSIX"); f.dateFormat = "EEE, dd MMM yyyy HH:mm:ss zzz"
        let at = f.date(from: (o["pubDate"] ?? "").tidy).map { d -> String in f.dateFormat = "HH:mm"; f.timeZone = .current; return f.string(from: d) } ?? ""      // no time is better than a wrong one
        if !t.isEmpty { out.append(["title": t, "sub": by, "tag": at, "tone": "", "url": (o["link"] ?? "").tidy]) }
    }
}

/// Notes: a file of the app, on this phone only, sealed while the phone is locked.
@MainActor enum Notes {
    struct Note: Codable { let text: String, ts: Double }
    static let full = 500                                         // a full list says so; no old note goes silently
    static var file: URL = { let d = URL.applicationSupportDirectory; try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true); return d.appending(path: "notes.json") }()
    static var all: [Note] { (try? Data(contentsOf: file)).flatMap { try? JSONDecoder().decode([Note].self, from: $0) } ?? [] }
    static func add(_ s: String) -> String {
        let a = all
        if a.isEmpty, let d = try? Data(contentsOf: file), d.count > 2 { try? d.write(to: file.deletingPathExtension().appendingPathExtension("unread.json")) }      // a file nobody could read is set aside, not written over
        if a.count >= full { return "Not saved: \(full) notes are the limit. Delete one first." }
        return keep([Note(text: s, ts: Date().timeIntervalSince1970)] + a) ? "Noted on this phone." : "The note was not saved."
    }
    static func drop(_ at: Int) -> Bool { var a = all; guard a.indices.contains(at) else { return false }; a.remove(at: at); return keep(a) }
    private static func keep(_ a: [Note]) -> Bool { (try? JSONEncoder().encode(a).write(to: file, options: [.atomic, .completeFileProtection])) != nil }
}
