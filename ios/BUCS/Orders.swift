import AVFoundation
import MessageUI
import UIKit

/// Orders to the phone itself: small, quick, without the PC and without an AI. The text of an order comes from the person holding the phone only.
/// A call or a message is prepared, never sent: the person presses the last button.
@MainActor enum Orders {
    enum Then { case url(URL), message(String, String) }
    /// What an order became. perm: what has to be allowed first. open: a section that shows more. button: the one press that is left to the person.
    struct Did { var say: String; var perm = "", open = "", none = false; var button: (String, Then)? }

    /// pc = a PC is connected: then only what clearly means the phone is done here. nil: it is no order for the phone.
    static func run(_ s: String, pc: Bool) async -> Did? {
        guard let w = Words.read(s, pc: pc) else { return nil }
        do { return try await act(w, pc) } catch let e as Missing { return Did(say: e.why, perm: e.perm) } catch { return Did(say: Phone.net == "none" ? "That needs the internet, and this phone is not online." : "That needs the internet, and the source does not answer right now.") }
    }
    private static func act(_ w: [String], _ pc: Bool) async throws -> Did? {
        let n = w.count > 1 ? Int(w[1]) ?? 0 : 0
        switch w[0] {
        case "torch": return Did(say: torch(w[1] == "on"))
        case "ring": return Did(say: Bell.ring(12) ?? "Ringing for 12 seconds.")
        case "timers", "alarms": return Did(say: Clock.all.isEmpty ? "No alarm and no timer of BUCS runs. Those of the Clock app are not visible to other apps." : "Here is what will ring.", open: "p_clock")
        case "timer":
            if n > 86400 { return Did(say: "A timer runs for at most 24 hours.") }
            return set("Timer: " + span(n), Date().addingTimeInterval(Double(n)), await Clock.set("Timer: " + span(n), at: Date().addingTimeInterval(Double(n))), "The timer runs: " + span(n) + ".")
        case "alarm in":
            if n < 60 || n > 86000 { return Did(say: "An alarm can be set for the next 24 hours. For seconds, use a timer.") }
            let t = Date().addingTimeInterval(Double(n))
            return set("Alarm", t, await Clock.set("Alarm", at: t), "The alarm is set for \(Here.stamp("H:mm", t)).")
        case "alarm":
            let t = next(n, Int(w[2]) ?? 0, w[3])
            if w[3] == "check" { return Did(say: "I am not sure which day or half of the day you mean. Say it like: wake me tomorrow at 6:30 am.") }
            return set("Alarm", t, await Clock.set("Alarm", at: t), "The alarm is set for \(Here.stamp("EEEE, H:mm", t)).")
        case "go": return await open("https://maps.apple.com/?daddr=" + esc(w[1]), "Here is the way to \(w[1]).", "Maps did not open.")
        case "call": return try await call(w[1])
        case "text": return try await text(w[1])
        case "camera": return Did(say: "iOS lets no app open the Camera app. Swipe to the left on the lock screen, or use its icon.")
        case "settings":
            let r = await open(UIApplication.openSettingsURLString, "Here are the settings of BUCS.", "The settings did not open.")
            return w[1].isEmpty ? r : Did(say: "iOS shows other apps only the page of BUCS itself. For \(w[1] == "wifi" ? "Wi-Fi" : w[1] == "bluetooth" ? "Bluetooth" : w[1]) swipe down from the top right corner, or open Settings.")
        case "volume": return Did(say: "Only you can change the volume of an iPhone: use the buttons on its side. BUCS itself is quiet when “Read every answer aloud” is off.")
        case "app": return await app(w[1], pc)
        case "note": return Did(say: Notes.add(w[1]))
        case "unnote": return Did(say: Notes.drop(0) ? "The newest note is gone." : "There is no note.")
        case "battery": return Did(say: Phone.battery.map { "The phone's battery is at \($0) percent" + (Phone.charging == true ? " and charging." : ".") } ?? "This device does not tell the state of its battery.")
        case "time": return Did(say: "It is " + Date().formatted(date: .omitted, time: .shortened) + ".")
        case "date": return Did(say: "Today is " + Here.stamp("EEEE, d MMMM", Date()) + ".")
        case "weather":
            let (d, _, _) = try await Here.forecast(), y = d["daily"], r = y["precipitation_probability_max"][n]
            let rest = "up to \(Here.deg(y["temperature_2m_max"][n])) degrees" + (r.has ? ", with a rain chance of \(r.int) percent." : ".") + (d["age"].str.isEmpty ? "" : " I read that forecast \(d["age"].str).")
            return Did(say: n == 1 ? "Tomorrow here: " + rest : "It is \(Here.deg(d["current"]["temperature_2m"])) degrees. " + (d["rest"].yes ? "The rest of today " : "Today ") + rest, open: "p_weather")
        case "agenda":
            let a = try await Here.events(2).map { "\($0["title"] ?? ""), \($0["tag"] ?? "")" }
            return Did(say: a.isEmpty ? "Nothing in this phone's calendar for the next two days." : "Next: " + a.prefix(2).joined(separator: ". Then ") + ".", open: "p_agenda")
        case "news":
            let a = w[1].isEmpty ? try await Here.read("p_news")["blocks"][0]["items"].list.map { $0["title"].str } : try await Here.about(w[1]).map { "\($0["title"] ?? "")" }
            return Did(say: a.isEmpty ? "No headlines came in." : a.prefix(3).enumerated().map { "\($0 + 1). \($1)." }.joined(separator: "\n"), open: w[1].isEmpty ? "p_news" : "")
        case "quakes":
            let r = try await Here.read("p_quakes")["blocks"][1]["items"].list
            return r.isEmpty ? Did(say: "No earthquake above magnitude 2.5 in the last 24 hours.") : Did(say: "The strongest of the last 24 hours: " + r[0]["title"].str.replacingOccurrences(of: " · ", with: ", ") + ".", open: "p_quakes")
        case "where":
            let p = try await Place.me.now()
            return await open(String(format: "https://maps.apple.com/?ll=%.2f,%.2f&z=13", p.lat, p.lon), "You are about here.", "Maps did not open.")
        case "search": return await open("https://www.google.com/search?q=" + esc(w[1]), "Searching for \(w[1]).", "The browser did not open.")
        default: return nil
        }
    }
    private static func set(_ name: String, _ at: Date, _ o: Clock.One?, _ ok: String) -> Did {
        guard let o else { return Did(say: "Not set: BUCS may neither ring nor notify. You can allow it in the phone's settings, under BUCS.", button: ("OPEN SETTINGS", .url(URL(string: UIApplication.openSettingsURLString)!))) }
        return Did(say: ok + (o.loud ? "" : " It comes as a notification, so in silent mode it is quiet."), open: "p_clock")
    }
    static func span(_ n: Int) -> String { [(n / 3600, "hour"), (n % 3600 / 60, "minute"), (n % 60, "second")].filter { $0.0 > 0 }.map { "\($0.0) \($0.1)" + ($0.0 == 1 ? "" : "s") }.joined(separator: " ") }
    /// The next time it is h:min; "tomorrow" is never today.
    static func next(_ h: Int, _ min: Int, _ day: String, from now: Date = Date(), _ c: Calendar = .current) -> Date {
        let t = c.nextDate(after: now, matching: DateComponents(hour: h, minute: min, second: 0), matchingPolicy: .nextTime) ?? now.addingTimeInterval(86400)
        return day == "tomorrow" && c.isDate(t, inSameDayAs: now) ? c.date(byAdding: .day, value: 1, to: t) ?? t : t
    }
    static func esc(_ s: String) -> String { s.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? "" }
    private static func open(_ s: String, _ ok: String, _ no: String) async -> Did { guard let u = URL(string: s), await UIApplication.shared.open(u) else { return Did(say: no) }; return Did(say: ok) }

    private static func torch(_ on: Bool) -> String {
        guard let c = AVCaptureDevice.default(for: .video), c.hasTorch else { return "This phone has no torch." }
        do { try c.lockForConfiguration(); defer { c.unlockForConfiguration() }; if on { try c.setTorchModeOn(level: AVCaptureDevice.maxAvailableTorchLevel) } else { c.torchMode = .off }; return on ? "The torch is on." : "The torch is off." }
        catch { return "The torch is in use by another app." }
    }
    /// iOS opens another app only by its own address, so there are a few well-known ones and an honest no for the rest.
    static let APPS = ["whatsapp": "whatsapp://", "youtube": "youtube://", "spotify": "spotify://", "instagram": "instagram://", "telegram": "tg://", "gmail": "googlegmail://", "chrome": "googlechrome://", "google maps": "comgooglemaps://", "maps": "https://maps.apple.com/", "facebook": "fb://", "linkedin": "linkedin://", "netflix": "nflx://", "zoom": "zoomus://", "slack": "slack://", "teams": "msteams://", "shortcuts": "shortcuts://", "facetime": "facetime://", "music": "music://", "tailscale": "tailscale://", "messages": "sms:", "mail": "mailto:"]
    private static func app(_ name: String, _ pc: Bool) async -> Did? {
        guard let a = APPS[name.lowercased()] else { return pc ? nil : Did(say: "iOS does not let BUCS open \(name). It works for apps with an address of their own, like WhatsApp, YouTube, Spotify or Maps.", none: true) }
        return await open(a, "Here is \(name).", "\(name) is not on this phone.")
    }
    private static func call(_ who: String) async throws -> Did {
        var name = "", num = who
        if !who.sub(#"[ ()+\-]"#, "").full(#"\d{3,15}"#) {
            var p = try await Here.person(who)
            if p == nil { p = try await Here.person(who.sub1("^(?:my|the) ", "", i: true)) }
            guard let p else { return Did(say: "I don't find \(who) in this phone's contacts.") }
            name = p.name; num = p.number
        }
        guard let u = URL(string: "tel:" + num.sub("[^0-9+]", "")) else { return Did(say: "That is no phone number.") }
        return Did(say: (name.isEmpty ? "The number is" : name + " is") + " ready. You press call.", button: ("CALL " + (name.isEmpty ? num : name.uppercased()), .url(u)))
    }
    private static func text(_ rest: String) async throws -> Did {
        if let m = rest.find(#"^(?:to )?(\+?\d[\d ()-]*\d)[:,]?(?: +(?:(?:that|saying)[:,]? +)?(\D.*))?$"#) {
            let d = m[1]!.sub("[ ()-]", "")
            if d.replacingOccurrences(of: "+", with: "").count < 3 || d.count > 16 { return Did(say: "That is no phone number.") }
            return m[2].map { ready("", d, $0) } ?? Did(say: "What shall the message say?")
        }
        var last = "", t = rest
        for _ in 0..<3 {                                          // "my wife I am late": first as said, then without the little word
            for x in Words.split(t) { if let p = try await Here.person(x.name) { return ready(p.name, p.number, x.text) }; last = x.name }
            let u = t.sub1("^(?:to|my|the) ", "", i: true)
            if u == t { break }
            t = u
        }
        return Did(say: last.isEmpty ? "What shall the message say? Try: text Mum I am late." : "I don't find \(last) in this phone's contacts.")
    }
    private static func ready(_ name: String, _ num: String, _ text: String) -> Did {
        MFMessageComposeViewController.canSendText() ? Did(say: "The message\(name.isEmpty ? "" : " to " + name) is ready. You press send.", button: ("SHOW THE MESSAGE", .message(num, text))) : Did(say: "This device can't send messages.")
    }
}
