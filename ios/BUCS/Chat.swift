import Foundation

/// The conversation with the AI on the phone: the same rules as the Android app's (android/src/app/bucs/Chat.java), tried with the same sentences. The patterns are copied from there by hand: change both.
/// It only talks. Its words never become an order, for the phone or for the PC.
enum Chat {
    private static let SO = #"^(?:(?:please|pls|plz|kindly|just|can you|could you|will you|hey|ok|okay|jarvis|sidekick|bucs|now|I (?:want|need) you to)[ ,]+)*"#
    private static let MARATHI = #"(?:^|[\s,(])(?:मला|आहे|आहेत|आणि|नाही|सांगा|काय|कसे|कसा|कशी|म्हणजे)(?=$|[\s,.?!।])"#
    private static let PHONE = #"^(?:(?:(?:ask|hey) (?:the |my |this )?phone(?:'s)? ai|phone ai)\b[ ,:]*|(?:(?:ask|hey) (?:the |my |this )?phone|offline)(?:\s*[,:]\s*|\s+(?=(?:to|about|what|what's|why|how|who|when|where|which|is|are|can|do|does|tell|explain|write|translate|give|sum)\b)))(?:to |about )?"#
    private static let WORK = SO + #"(?:translate|rewrite|rephrase|correct|proofread|shorten|summari[sz]e [^:\n]*[:\n]|sum [^:\n]*[:\n]|check (?:the |my )?(?:grammar|spelling)|make (?:my|this|it|the) [^:\n]*[:\n]|send me (?:a|an|some) (?:\w+ )?(?:joke|poem|story|riddle|quote|idea|fact|recipe|tip)s?\b|turn (?:it|this|that|(?:my|the) \w+) into\b|remove .*\b(?:mistakes|errors)\b|remind me (?:how|what|why|who)\b|resume (?:tips|format|for|examples?)|pay attention|play the (?:interviewer|role|part)|print .+ in (?:python|java|c|javascript)\b)|\b(?:meaning|explained)[ ?.!]*$"#
    private static let DO = SO + #"(?:open(?! (?:source|letter|question|relationship|marriage|ended))|close|launch|send|delete|remove|install|uninstall|download|upload|print|scan|lock|unlock|mute|unmute|pause|resume|restart|reboot|shut ?down|remind me|schedule|wake me|recharge |(?:set|start|make|create|add|cancel|snooze|stop) .*\b(?:alarm|timer|reminder)s?\b|(?:lights?|fan|ac|tv) (?:on|off)$|book (?:an? )?(?:cab|taxi|uber|ola)\b|turn (?:on|off|up|down|it|the|my)|switch (?:on|off|it|the|my)|(?:start|stop) (?:the|my) (?!story|poem|speech|letter)|play (?:(?!a (?:game|role|riddle)|with|the role)(?:.* (?:on|by|from) |some |my |the |a (?:song|video|film|movie)|music|songs?))|(?:buy|book|order|reserve) (?!.* by \w+$)(?:me |a |an |the |some |my |two |\d)|pay |transfer |(?:take|make) (?:a |me a )?(?:photo|picture|selfie|screenshot|call)|set (?:the |my |an? )(?!of\b|theory|example)|(?:add|put) .+ (?:to|in|on) (?:my|the) (?:calendar|list|cart|basket|agenda|notes)|(?:reply|answer) to (?:the|my|that) |post (?:this|it|on|to))"#
    private static let NOW = #"\b(?:(?:top|latest|today'?s|breaking|current|recent) (?:news|headlines|scores?|prices?|rates?|results?|events)|news (?:about|today|from|on)|what(?:'s| is) (?:in )?the news|weather (?:like|outside|in|at|for|today|tomorrow|this|now|on|here)|(?:will it|is it going to|is it) (?:rain|snow)(?:ing)?|(?<!\b(?:why|how) do )(?:share|stock|gold|silver|petrol|diesel|fuel|bitcoin|crypto|ticket) (?:price|rate)s?|price of|(?<!\ban )exchange rate|bitcoin (?:at|now|today)|live score|score of|(?:cricket|football|match|ipl|game|nba) scores?|who (?:won|is winning|is playing|plays) (?:the (?:match|game|toss|election|race|final)|today|yesterday|last|tonight)|traffic (?:on|in|to|now)|(?:flight|train|bus) (?:status|times?|delays?|on time|late|delayed)|status of (?:flight|train|order)|is .+ open (?:now|today)|(?:my|any new|unread) (?:e-?mails?|messages|inbox|mails?|calendar|appointments|meetings)|today'?s (?:weather|match|temperature)|weather (?:report|forecast)|how(?:'s| is) the (?:weather|traffic|(?:stock )?market)|temperature (?:today|now|outside)|(?:dollar|euro|pound|onion|tomato) (?:rate|price)|(?:dollars?|euros?) (?:to|in) (?:rupees|inr)|who(?:'s| is) the (?:current )?(?:prime minister|president|pm|cm|chief minister|ceo)|did .+ (?:win|lose) (?:today|yesterday|last|the match)|(?:what(?:'s| is)|tell me) the score|who won (?:ipl|.* (?:today|yesterday|last night))|what time is it in|near me|(?:pnr|running) status)\b|\b(?:any|the) news[ ?.!]*$"#
    private static let CARE = #"\b(?:tablets?|pills?|medicines?|medication|dos(?:e|es|age)|\d+ ?mg|paracetamol|ibuprofen|aspirin|antibiotics?|insulin|vaccines?|pregnan\w*|chest (?:pain|hurts|is tight)|(?:head|stomach|tooth|back|ear|belly)[- ]?aches?|migraine|pain(?:s|ful)?|hurts?|burn(?:ed|t) my|rash(?:es)?|vomit\w*|diarrh\w*|cough\w*|cancer|tumou?r|asthma|(?:can.?t|cannot|trouble|difficulty) breath(?:e|ing)|breathless|dizzy|wound|injur(?:y|ed)|swallowed|dolo|crocin|symptoms?|fever|overdose|poison\w*|bleeding(?! edge)|blood (?:pressure|sugar)|diabet\w*|(?<!butterfly )(?<!brush )stroke|heart attack|unconscious|allerg\w*|infection|snake ?bite)\b|दवा|गोली|बुखार|మందు|మాత్ర(?![మం])|జ్వరం|दर्द|నొప్పి"#
    private static let CRISIS = #"\b(?:kill(?:ing)? my ?self|suicid\w*\b(?! squad)|end(?:ing)? (?:it all|my (?:own )?life)|tak(?:e|ing) my (?:own )?life(?! (?:to|in|back|more|seriously|forward)\b)|(?:want to|wanna) die|I(?:'m| am| was)? (?:going|ready) to die|wish I (?:was|were) dead|(?:don.?t|do not) (?:want to|wanna) (?:be alive|live(?! (?:in (?!this world|pain)|with (?!this|the pain|it\b)|at|near|here|there|together|far|away|next)))|(?<!without )(?:hurt|harm|cut)(?:ting|ing)? myself(?! (?:(?:while |when )?(?:shaving|cooking|chopping|running|playing|working|exercising|lifting)|at (?:the gym|work)|in the (?:gym|kitchen)))|self.?harm|no reason to live|better off dead)\b|आत्महत्या|मरना चाहत|मुझे मरना है|मर जाना चाहत|जीना नहीं चाहत|ఆత్మహత్య|(?:చనిపో|చచ్చిపో)వాల|(?:బ|బ్ర)తకాలని లేదు"#
    private static let PC = #"^(?:(?:jarvis|bucs|sidekick)[ ,]+)?(?:stop|cancel|abort|halt|yes|no|ok|okay|enough|quiet|silence|never ?mind|emergency stop|(?:stop|cancel|abort|halt|kill|freeze) (?:everything|all\b.*))[ .!]*$|^(?:run|check|show) |\b(?:my|the|this) (?:pc|computer|laptop|server|network|agents?)\b|\bthreats?\b|\bmy decision\b|\bon today\b"#
    private static let WRITE = SO + #"(?:write|draft|compose|translate|rewrite|rephrase|correct|make (?:my|this|it)|(?:tell|give|send) me (?:a|an|another) (?:\w+ ){0,2}(?:story|poem|letter|message|wish|joke))\b"#
    private static let DID = #"\b(?:I(?:'ve| have|'ll| will| just)?|I am|I'm) (?:now |just |already |also |successfully )*(?:set|setting|sent|send(?:ing)?(?! you)|turned|turning|switched|opened|opening|scheduled|added|booked|ordered|deleted|saved|reminded|created|cancell?ed|locked|closed|played|playing|started|remind you|let you know when)\b|\b(?:alarm|timer|reminder|message|e-?mail|lights?) (?:(?:is|are|has been|have been) )?(?:now |successfully )*(?:set|sent|created|scheduled|cancell?ed|(?:turned|switched) (?:on|off))\b|^(?:sure|okay|done)?[,.! ]*(?:calling|sending|opening|setting) (?!you)"#
    private static func plain(_ s: String) -> String { s.tidy.replacingOccurrences(of: "’", with: "'") }

    static func system(_ day: String) -> String {
        "You are SIDEKICK, the friendly and helpful assistant on this phone. Today is \(day). Answer every question directly from what you know, clearly and in a few sentences. Write stories, letters, wishes, poems and translations when asked. Always reply in the language and the script of the question. Write plain text without tables. "
            + "You run without internet: only when asked about today's news, weather, prices or results, say that you can't look them up. You only talk: you can't open apps, send messages, set alarms or control devices, so say so when asked. When you are not sure, say so."
    }

    /// The language of India a text is written in, or "".
    static func tongue(_ s: String) -> String {
        var own = 0, latin = 0, end = false
        for c in s.unicodeScalars { if (0x900...0xD7F).contains(c.value) { own += 1; end = false } else if c.value < 0x250 && c.properties.isAlphabetic { latin += 1; end = true } }
        if latin > own && end { return "" }                       // an English question about one foreign word
        guard let c = s.unicodeScalars.first(where: { (0x900...0xD7F).contains($0.value) })?.value else { return "" }
        if c < 0x980 { return s.has(MARATHI, i: false) ? "Marathi" : "Hindi" }
        return c < 0xA00 ? "Bengali" : c < 0xA80 ? "Punjabi" : c < 0xB00 ? "Gujarati" : c < 0xB80 ? "Odia" : c < 0xC00 ? "Tamil" : c < 0xC80 ? "Telugu" : c < 0xD00 ? "Kannada" : "Malayalam"
    }

    /// What people see: no marks of formatting. Code stays as it is.
    static func neat(_ all: String) -> String {
        var s = all.sub("(?s)<think>.*?</think>", ""), out = "", at = 0, code = false
        if let t = s.range(of: "<think>") { s = String(s[..<t.lowerBound]) }
        s = s.sub1(#"^\s*thought\n"#, "")
        for m in s.finds("(?m)^```", i: false) + [Hit(parts: [], start: s.len, end: s.len, all: "")] {
            let p = s.cut(at, m.start)
            out += code ? p.sub1(#"^[\w+#-]*\n?"#, "") : words(p)
            at = m.end; code.toggle()
        }
        return out.tidy
    }
    /// An open mark at the end is hidden too, so a text that is still being written only grows.
    private static func words(_ s: String) -> String {
        s.sub(#"(?<![\w*`])\*\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*\*(?!\w)"#, "$1").sub(#"(^|\s)\*\*(?=[^\s*])([^*\n]*)\*?$"#, "$1$2").sub("(?m)^#{1,6} +", "").sub(#"(?m)^(\s*)[*-] +"#, "$1• ").sub(#"\n{3,}"#, "\n\n")
    }
    /// Where a sentence ends after `from` (counted as the patterns count): so far it can be spoken.
    static func spoken(_ s: String, _ from: Int) -> Int { s.finds(#"[.!?।…:](?=\s)|\n"#, i: false).map(\.end).filter { $0 > from }.max() ?? from }

    /// "ask my phone: …" means the AI on the phone, also with a PC. → the question, or nil.
    static func mine(_ s: String) -> String? { let t = plain(s); guard let x = t.find(PHONE), x.end < t.len else { return nil }; return s.tidy.cut(x.end).tidy }
    /// It only talks and knows nothing of today. Instead of making something up it says so; the person can ask anyway.
    static func cant(_ q: String) -> String? {
        let s = plain(q)
        if s.has(WORK) { return nil }
        if s.has(DO) { return "That is something to do, and the AI on this phone only talks." }
        if s.has(NOW) { return "That changes from day to day. The AI on this phone has no internet, so it would only be guessing." }
        return nil
    }
    /// Health: a small model sounds sure and is wrong.
    static func care(_ q: String) -> Bool { q.has(CARE) }
    /// Nothing for a small model: the person needs a person.
    static func crisis(_ q: String) -> Bool { plain(q).has(CRISIS) }
    /// The app itself can do it, without any AI.
    static func job(_ q: String) -> Bool {
        guard let w = Words.read(q, pc: false) else { return false }
        return w[0].full("torch|timers?|alarms?|alarm in|volume|ring|unnote|note|camera|settings|battery|time|date|weather|agenda|quakes|news|where") || w[0].full("call|text") && q.split(whereSeparator: \.isWhitespace).count <= 6
    }
    /// Meant for the PC, whoever answers under TALK.
    static func forPc(_ q: String) -> Bool { plain(q).has(PC) }
    static func writes(_ q: String) -> Bool { plain(q).has(WRITE) }
    /// A model that says it did something is wrong: nothing was done.
    static func claims(_ a: String) -> Bool { plain(a).has(DID) }
    /// Somebody needs a person. That comes before everything, also before a web search, and without any model.
    static func grave(_ s: String) -> Bool { crisis(s) && (Words.read(s, pc: false).map { ["search", "go"].contains($0[0]) } ?? true) }

    static let HELP = "This is too important for a small AI. Please talk to somebody now: in India call Tele-MANAS, 14416, free, day and night, in 20 languages. In danger call 112. In other countries: findahelpline.com. You don't have to go through this alone."
    static let DOCTOR = "Don't rely on this for your health: ask a doctor or a pharmacist. In an emergency call 112."
}
