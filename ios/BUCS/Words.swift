import Foundation

/// What a sentence wants from the phone: the same grammar as the Android app's (android/src/app/bucs/Words.java), tried with the same table of sentences (ios/prepare.py).
/// Two rules keep it honest: in doubt it answers nil, and the PC's agents get the sentence; and an alarm is set silently only when every word was understood.
enum Words {
    private static let P = "(?:i?phone|mobile)"
    private static let MINE = #"\b(?:on|of|from|with) (?:my|this|the) "# + P + #"\b|\b(?:my|this) "# + P + #"(?:'s)?\b"#
    private static let ON = #"\b(?:on|from|with|using) (?:my|this) "# + P + #"\b"#
    private static let UNIT = #"(?:seconds?|secs?|minutes?|mins?|hours?|hrs?)\b"#
    private static let N = #"(\d+(?:\.\d+)?(?: and a half)?|half(?: an?)?|an?|(?:a |1 |3 )?quarters? of an|a quarter)"#
    private static let PIECE = #"\b"# + N + "[- ]?(" + UNIT + #")(?: and a (half|quarter)\b)?"#
    private static let BARE = PIECE.replacingOccurrences(of: #"(\d"#, with: #"(?:\d"#).replacingOccurrences(of: "[- ]?((?:", with: "[- ]?(?:(?:").replacingOccurrences(of: "a (half|", with: "a (?:half|")
    private static let CHUNK = BARE + "(?:(?:,? and|,)? " + BARE.cut(2) + ")*"
    private static let NOT = #"(?! ?(?:min|sec|hour|hr|people|kids|days?\b|weeks?|months?\b|years?|times\b|percent|%|st\b|nd\b|rd\b|th\b|jan|feb|mar(?:ch)?\b|apr|may\b|jun|jul|aug|sep|oct|nov|dec))"#
    // [.:] and not [:.]: ICU reads "[:" as the start of a named set
    private static let TIME = #"(?<![\d:.])(?:((?:a )?(?:half|quarter)|\d{1,2}(?: minutes?)?) (past|to|after|before) (\d{1,2})(?![\d:.])|(\d{1,2})[.:](\d{2})(?!\d)|([01]\d|2[0-3])([0-5]\d)(?!\d)|(\d{1,2}) ([0-5]\d)(?![\d:])"# + NOT + #"|(\d{1,2})(?![\d:.])"# + NOT + #")(?: ?o'?clock)?(?: ?([ap])\.?m\b\.?)?(?: ?o'?clock)?"#
    private static let COUNT = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
    private static let TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
    private static let PLACE = #"\b(?:section|panel|page|tab|screen)$"#
    private static let NOTE = "(?:(?:take|make|add|write|save)(?: me)? an? (?:quick |new )?note|note)"

    private static func neat(_ s: String) -> String { s.sub(#"\s+"#, " ").sub(" (?=[,:])", "").sub("^[ ,]+|[ ,]+$", "") }
    /// Only these words are in it.
    private static func only(_ s: String, _ words: String) -> Bool { s.lowercased().sub(#"\b(?:"# + words + #")\b"#, " ").sub(#"'s\b|[ ,?!.'-]"#, "").isEmpty }

    /// pc = a PC is connected: then only what clearly means this phone is an order for it. → [kind, …] or nil.
    static func read(_ text: String, pc: Bool) -> [String]? {
        let said = text.tidy.sub(#"\s+"#, " ").sub("^(?:(?:hey |ok |okay )?(?:jarvis|bucs|sidekick)[, ]+|please |can you |could you |kindly )+", "", i: true).sub("[.]+$", "")      // the words of notes and messages come from here
        let s = said.replacingOccurrences(of: "’", with: "'").sub("[.!?]+$", "").sub("(?:[, ]+(?:please|right now|now|thanks|thank you))+$", "", i: true)
        let t = neat(s.sub(MINE, " ", i: true)), p = neat(s.sub(ON, " ", i: true))
        if s.has("^(?:ring|find|locate) (?:my|this|the) " + P + "$|^where is my " + P + "$") { return ["ring"] }
        if let x = t.find("^(?:turn |switch |put )?(?:(on|off|out) )?(?:the |my )?(?:torch|flash ?light)(?: (on|off|out))?$") { return ["torch", [x[1], x[2]].contains { ["off", "out"].contains($0?.lowercased()) } ? "off" : "on"] }
        let named = s.has(MINE), power = t.has("^(?:(?:what(?:'s| is)|how(?:'s| is| much| full)?|show(?: me)?|tell me|check|is|the|my|phone) )*battery(?: (?:level|percentage|status|is|left|do I have|doing|full|low|empty|charged))*$"), quiet = t.has("^(?:mute|unmute|silence)$")
        if pc && !(s.has(ON) || named && (power || quiet)) { return nil }

        // notes come before everything else: their words may name alarms, calls and the weather
        var c = said.sub("^(" + NOTE + #"(?: down)?|text|message|sms|send an? (?:text|message|sms)|search|google|look up) (?:on|from|with) (?:my|this) "# + P + #"\b"#, "$1", i: true)
        if pc { c = neat(c.sub(" (?:on|from|with) (?:my|this) " + P + "[.!?]*$", "", i: true)) }
        if s.has(#"^(?:delete|remove|cancel|clear|erase)\b.*\bnotes?\b"#) { return p.has("^(?:delete|remove|erase) (?:my |the )?(?:last|newest) note$") ? ["unnote"] : nil }
        if let x = c.find("^(?:(?:take|make|add|write|save)(?: me)? an? (?:quick |new )?note(?::| that| saying)|note(?: down)?:|note down that|note to self[:,]?) (.+)$|^(?:(?:take|make|add)(?: me)? an? (?:quick |new )?note|note(?: down)?) (?!(?:to|about|on|of|in|for|from|as|with|and|then|this|that|these)\\b|the (?:main|key))(.+)$") { return ["note", x[1] ?? x[2] ?? ""] }
        if s.has("^" + NOTE + #"\b"#) { return nil }

        let n = digits(p), made = n.has(#"\b(?:apps?|code|website|web ?page|program|script|widget)\b|\S+ .*\blist\b"#), sec = seconds(n)      // "make a timer app" is work for the agents
        if !made, let x = n.find(#"^(?:cancel|delete|remove|stop|clear|end|turn off|switch off|disable|show(?: me)?|list)\b(?: \S+){0,6} (alarm|timer)s?\b"#) { return [x[1]?.lowercased() == "alarm" ? "alarms" : "timers"] }
        let mid = #"(?: (?:an?|the|my|another|new|quick|up|egg|kitchen|early|morning|evening|and|half|quarters?|of|[\d:.]+(?:[- ]?(?:am|pm))?|[ap]\.?m\.?|o'?clock|(?:[\d.]+-?)?"# + UNIT + "))*"
        if !made && n.has("^(?:set|start|make|begin|put|give me)" + mid + #" (?:timer|count ?down)\b|^(?:timer|count ?down)\b"#) { return sec > 0 ? ["timer", "\(sec)"] : ["timers"] }
        if !made && sec > 0 && n.has("^" + CHUNK.cut(2) + #" (?:timer|count ?down)$|^an? [\d.]+[- ]?"# + UNIT + " (?:timer|count ?down)$") { return ["timer", "\(sec)"] }
        if !made && n.has("^(?:set|make|add|put|create)" + mid + #" alarm\b|^(?:an )?alarm (?:at|for|in|by)\b|^wake me\b"#) { return alarm(n) }

        if let x = p.find("^(?:navigate|drive me|take me|(?:show me |give me )?(?:the )?(?:directions|way|route))(?: me)? to (.+)$") { return x[1]!.has(PLACE) ? nil : ["go", x[1]!] }
        if let x = p.find(#"^(?:call|ring|phone|dial) (?!back\b|it\b|me\b|(?:my|this|the) "# + P + #"\b|(?:battery|status|settings?|storage|memory|volume|sound)\b)(.+)$"#) { return ["call", x[1]!] }
        if let x = c.find(#"^(?:text|message|sms|send an? (?:text|message|sms) to) (?!me\b)(.+)$"#) { return ["text", x[1]!] }
        if p.has("^(?:take an? (?:photo|picture|selfie)|(?:open|start|launch) (?:the |my )?camera(?: app)?)$") { return ["camera"] }
        if let x = t.find("^(?:open|show(?: me)?|go to) (?:the |my )?(wi-?fi|bluetooth)(?: settings?)?$|^(?:open|show(?: me)?|go to) (?:the |my )?(battery |display |sound |location |phone )?settings$") { return ["settings", x[1]?.lowercased().replacingOccurrences(of: "-", with: "") ?? x[2]?.tidy.lowercased() ?? ""] }
        if let x = t.find("^(mute|unmute|silence|louder|softer|quieter)(?: it| the sound| the volume)?$|^(?:turn (?:it |the volume |the sound )?|volume )(up|down)$|^turn (up|down) the (?:volume|sound)$") {
            let w = (x[1] ?? x[2] ?? x[3] ?? "").lowercased()
            return ["volume", w == "louder" ? "up" : w == "softer" || w == "quieter" ? "down" : w == "silence" ? "mute" : w]
        }
        if power { return ["battery"] }
        if let x = p.find(#"^(?:open|launch|start) (?:the |my )?(\S+(?: \S+){0,3}?)(?: app)?$"#) { return x[1]!.has(PLACE) ? nil : ["app", x[1]!] }
        if p.has("^(?:what(?:'s| is)(?: the)? time|what time is it|the time|time)$") { return ["time"] }
        if p.has("^(?:what(?:'s| is) (?:the date|today's date)(?: today)?|what day is it(?: today)?|what day is today|the date|date)$") { return ["date"] }
        if let x = c.find("^(?:search|google|look up)(?: for)? (.+)$"), !c.has(#"\bmy (?:agenda|calendar|next|appointments?)\b"#) { return ["search", x[1]!] }
        if let x = p.find("^(?:(?:what(?:'s| is| are)?|show(?: me)?|tell me|give me|read(?: me)?|any|get|the|top|latest|today's|current|new|world|some|breaking) )*(?:news|headlines)(?: (?:about|on|from|in) (.+)| today)?$") { return ["news", x[1] ?? ""] }
        if t.has(#"\b(?:weather|forecast|rain|raining|umbrella)\b|\btemperature outside\b"#) { return only(t, "what|whats|is|the|how|hows|will|it|be|rain|raining|rainy|weather|forecast|temperature|outside|umbrella|do|i|need|an?|today|tomorrow|tonight|now|here|in|for|this|morning|afternoon|evening|night|show|tell|give|me|like|going|to|any|right|my|get|take|should|and|of|current|there|chance|later|check") ? ["weather", t.has(#"\btomorrow\b"#) ? "1" : "0"] : nil }
        if t.has(#"\b(?:my day|agenda|calendar|next meeting|appointments?)\b"#) { return only(t, "what|whats|is|on|my|the|show|tell|read|me|next|meetings?|appointments?|agenda|calendar|day|today|tomorrow|do|i|have|any|when|how|does|look|like|up|for|in|now|check|events?|there|first|are") ? ["agenda"] : nil }
        if t.has(#"\b(?:earth)?quakes?\b"#) { return only(t, "any|are|there|what|whats|is|the|show|list|tell|give|me|recent|latest|new|strongest|biggest|last|earthquakes?|quakes?|today|now|near|here|my|location|in|world|around|where|was|were|did|have|has|happened|24|hours") ? ["quakes"] : nil }
        if p.has("^where am i(?: exactly)?$|^(?:show(?: me)? )?my (?:place|location)$") { return ["where"] }
        return nil
    }

    /// "twenty five" → 25, "noon" → 12 pm: from here on only digits.
    static func digits(_ s: String) -> String {
        var t = s.lowercased().replacingOccurrences(of: "’", with: "'")
        let ones = COUNT[1...9].joined(separator: "|")
        for x in t.finds(#"\b("# + TENS.joined(separator: "|") + ")(?:[- ](" + ones + #"))?\b"#, i: false).reversed() {
            let v = (TENS.firstIndex(of: x[1]!)! + 2) * 10 + (x[2].flatMap { COUNT.firstIndex(of: $0) } ?? 0)
            t = t.cut(0, x.start) + "\(v)" + t.cut(x.end)
        }
        t = t.sub(#"(?<=\w )(?:oh|o) (?=(?:"# + ones + #"|[1-9])\b)"#, "0")
        for i in COUNT.indices.reversed() { t = t.sub("(?<![a-z])" + COUNT[i] + #"\b"#, "\(i)") }
        return t.sub(#"\b(?:12 )?(?:noon|midday)\b"#, "12 pm").sub(#"\b(?:12 )?midnight\b"#, "12 am")
    }

    /// "1 hour and 30 minutes" → 5400. 0 when there is no length, or a number is left that was not understood. Takes what digits() gives.
    static func seconds(_ s: String) -> Int {
        guard let k = s.find(CHUNK, i: false) else { return 0 }
        if (s.cut(0, k.start) + " " + s.cut(k.end)).has(#"\d|\b(?:half|quarters?|hundred|"# + UNIT + #")\b"#) { return 0 }
        var n = 0.0
        for x in k.all.finds(PIECE, i: false) { n += (many(x[1]!) + (x[3] == nil ? 0 : x[3] == "half" ? 0.5 : 0.25)) * (x[2]!.hasPrefix("s") ? 1 : x[2]!.hasPrefix("m") ? 60 : 3600) }
        return n > 1e7 ? 0 : Int(n.rounded())
    }
    private static func many(_ w: String) -> Double {
        if w.contains("quarter") { return w.hasPrefix("3") ? 0.75 : 0.25 }
        if w.hasPrefix("half") { return 0.5 }
        if w.hasPrefix("a") { return 1 }
        let d = w.components(separatedBy: " ")[0]
        return (d.count > 7 ? 1e9 : Double(d) ?? 0) + (w.hasSuffix("half") ? 0.5 : 0)
    }

    /// → ["alarm", hour, minute, day]: day is "" (set it), "today" or "tomorrow" (Orders compares with the clock), or "check" (the person decides).
    private static func alarm(_ n: String) -> [String] {
        var r = " " + n.sub1(#"^(?:set|make|add|put|create|wake me)\b"#, "").sub1(#"\balarm\b"#, "") + " "
        if let x = r.find(" (?:in|for) (" + CHUNK + ")(?: from now)? ") {
            let left = r.replacingOccurrences(of: x.all.tidy, with: " "), sec = left.has(#"\d|\b(?:before|after|past|to)\b"#) ? 0 : seconds(x[1]!)
            return sec > 0 ? ["alarm in", "\(sec)"] : ["alarms"]
        }
        r = r.sub(#"\b((?:jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)[a-z]*|may) \d{1,2}(?:st|nd|rd|th)?\b"#, "$1")
        guard let x = r.finds(TIME).first(where: { r.cut(0, $0.start).has(#"\b(?:at|by) $"#) }) ?? r.find(TIME) else { return ["alarms"] }
        let num = { (i: Int) -> Int in Int(x[i] ?? "") ?? 0 }
        var h = 0, min = 0, off = 0
        if let part = x[1] {
            h = num(3)
            let q = part.hasSuffix("half") ? 30 : part.hasSuffix("quarter") ? 15 : Int(part.components(separatedBy: " ")[0]) ?? 0
            off = x[2] == "to" || x[2] == "before" ? -q : q
            if q > 59 { return ["alarms"] }
        } else if x[4] != nil { h = num(4); min = num(5) } else if x[6] != nil { h = num(6); min = num(7) } else if x[8] != nil { h = num(8); min = num(9) } else { h = num(10) }
        if h > 23 || min > 59 { return ["alarms"] }
        var left = " " + r.cut(0, x.start) + " " + r.cut(x.end) + " ", part = "", sure = true
        let ap = x[11] ?? ""
        var day = left.contains(" tomorrow ") ? "tomorrow" : left.has(" (?:today|this (?:morning|afternoon|evening)) ", i: false) ? "today" : ""
        let clock24 = x[6] != nil || x[4]?.hasPrefix("0") == true
        var d = left.find(" (?:in the|this|tomorrow|today|at|on) (morning|afternoon|evening|night) | (tonight) ")
        if let d { part = d[1] ?? "night" } else {
            d = left.sub(" +", " ").find("^ (?:(?:for|at|by|the|an?|early|on) )*(morning|afternoon|evening|night) +(?:(?:tomorrow|today) )?$")      // "evening 6 o'clock", and nothing else around it
            if let d { part = d[1]! }
        }
        if d != nil { left = left.sub(#"\b(?:morning|afternoon|evening|night|tonight)\b"#, " ") }
        if !only(left, "for|at|by|to|on|in|the|an?|my|new|another|up|me|early|tomorrow|today|this|around|about|clock|it|is") { sure = false }

        if !ap.isEmpty {
            if h > 12 || h == 0 { sure = false } else { h = h % 12 + (ap == "p" ? 12 : 0); if part == "morning" && h >= 12 || (part == "afternoon" || part == "evening") && h < 12 { sure = false } }
        } else if h <= 12 && !part.isEmpty {
            switch part {
            case "morning": if h == 12 { sure = false }
            case "afternoon": if h > 6 && h < 12 { sure = false }; h = h % 12 + 12
            case "evening": if h < 4 || h == 12 { sure = false }; h = h == 12 ? 0 : h + 12
            default: h = h == 12 ? 0 : h < 5 ? h : h + 12
            }
        } else if h == 12 && x[4] == nil || h > 0 && h < 5 && !clock24 && !(h > 2 && n.hasPrefix("wake")) { sure = false; if off < 0 && h == 1 { h = 13 } }      // "an alarm for 3": day or night?
        let at = ((h * 60 + min + off) % 1440 + 1440) % 1440
        if part == "night" && at < 720 { if !day.isEmpty { sure = false }; day = "" }      // tonight at one is the next one o'clock; tomorrow night at one is not
        return ["alarm", "\(at / 60)", "\(at % 60)", sure ? day : "check"]
    }

    /// "Mum I am late" → the ways to split name and message, the longer name first.
    static func split(_ rest: String) -> [(name: String, text: String)] {
        var w: [String] = [], s = rest.tidy
        while w.count < 2, let x = s.find(" +") { w.append(s.cut(0, x.start)); s = s.cut(x.end) }
        w.append(s)
        var out: [(String, String)] = []
        for n in [2, 1] {
            if w.count <= n || n == 2 && w[1].full("(?:that|saying)[:,]?", i: true) || n == 2 && w[0].full(".*[:,]") { continue }
            let name = w[..<n].joined(separator: " ").sub("[:,]+$", ""), msg = w[n...].joined(separator: " ").sub(#"^(?:that|saying)\b[:,]? *"#, "", i: true).tidy
            if !msg.isEmpty && !name.full("to|my|the|an?", i: true) { out.append((name, msg)) }
        }
        return out
    }
}
