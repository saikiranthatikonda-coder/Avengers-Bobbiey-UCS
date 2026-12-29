package app.bucs;

import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.regex.*;

/** The conversation with the AI on the phone. Nothing of Android in here: android/test/ChatTest.java talks to the real models on a plain computer.
    It only talks. Its words never become an order, for the phone or for the PC. */
final class Chat {
    /** all = the answer so far; returning false ends it. */
    interface Out { boolean more(String all); }
    static final class End { final String text, why; final int tokens; final double seconds, first; End(String text, String why, int tokens, double seconds, double first) { this.text = text; this.why = why; this.tokens = tokens; this.seconds = seconds; this.first = first; } }
    private final Models.M m; private final int room;
    private String system = ""; private final List<String[]> held = new ArrayList<>(); private boolean clean, open;      // what the model has in its memory right now
    Chat(Models.M m, int room) { this.m = m; this.room = room; }

    static String system(Models.M m, String day) {
        if (m.gb <= 4) return "You are SIDEKICK, a helpful assistant on a phone. Today is " + day + ". Reply in the user's language, in a few clear sentences. You have no internet and can't control apps or devices.";      // the smallest one repeats longer instructions instead of following them
        // chosen by measuring: seven ways, 18 questions, the three real models. Small models take "you don't know" for everything, so what they can do comes first
        return "You are SIDEKICK, the friendly and helpful assistant on this phone. Today is " + day + ". Answer every question directly from what you know, clearly and in a few sentences. Write stories, letters, wishes, poems and translations when asked. Always reply in the language and the script of the question. Write plain text without tables. "
            + "You run without internet: only when asked about today's news, weather, prices or results, say that you can't look them up. You only talk: you can't open apps, send messages, set alarms or control devices, so say so when asked. When you are not sure, say so.";
    }

    /** Small models drift into another language; a word about it right beside the question helps. */
    static String hint(String q) { String l = tongue(q); return l.isEmpty() ? q : q + "\n(Reply in " + l + " unless another language is asked for.)"; }
    private static final Pattern MARATHI = Pattern.compile("(?:^|[\\s,(])(?:मला|आहे|आहेत|आणि|नाही|सांगा|काय|कसे|कसा|कशी|म्हणजे)(?=$|[\\s,.?!।])");
    static String tongue(String s) {
        int own = 0, latin = 0; boolean end = false; for (int i = 0; i < s.length(); i++) { char c = s.charAt(i); if (c >= 0x900 && c <= 0xD7F) { own++; end = false; } else if (c < 0x250 && Character.isLetter(c)) { latin++; end = true; } } if (latin > own && end) return "";      // an English question about one foreign word
        for (int i = 0; i < s.length(); i++) { char c = s.charAt(i); if (c < 0x900 || c > 0xD7F) continue; return c < 0x980 ? MARATHI.matcher(s).find() ? "Marathi" : "Hindi" : c < 0xA00 ? "Bengali" : c < 0xA80 ? "Punjabi" : c < 0xB00 ? "Gujarati" : c < 0xB80 ? "Odia" : c < 0xC00 ? "Tamil" : c < 0xC80 ? "Telugu" : c < 0xD00 ? "Kannada" : "Malayalam"; }
        return "";
    }

    private int[] mark(String s, boolean first) { return Engine.tokens(s.getBytes(StandardCharsets.UTF_8), true, first); }
    private int[] text(String s) { return Engine.tokens(s.getBytes(StandardCharsets.UTF_8), false, false); }
    private int[] turn(String role, String s, boolean first) { return join(mark(m.gemma ? "<|turn>" + role + "\n" : "<|im_start|>" + role + "\n", first), text(s), mark(m.gemma ? "<turn|>\n" : "<|im_end|>\n", false)); }
    private int[] begin() { return mark(m.gemma ? "<|turn>model\n" : "<|im_start|>assistant\n<think>\n\n</think>\n\n", false); }
    private int[] end() { return mark(m.gemma ? "<turn|>\n" : "<|im_end|>\n", false); }
    static int[] join(int[]... a) { int n = 0; for (int[] x : a) n += x.length; int[] r = new int[n]; n = 0; for (int[] x : a) { System.arraycopy(x, 0, r, n, x.length); n += x.length; } return r; }

    /** past = what was said before, oldest first, as {question, answer}. When it is what the model still has in mind, only the new question is read; else everything is read again, as far as there is room. */
    End ask(String sys, List<String[]> past, String q, int most, Out out) {
        long t0 = System.nanoTime(); int[] mine = turn("user", hint(q), false), start = begin(), all; boolean cut = false;
        if (clean && open && sys.equals(system) && same(past) && Engine.used() + mine.length + start.length + most + 8 <= room) all = join(end(), mine, start);
        else {
            Engine.clear(); held.clear(); clean = open = false; system = sys; int[] head = turn("system", sys, true); int left = room - head.length - start.length - most - 8;
            for (String s = q; mine.length > left && s.length() > 40; cut = true) { s = shorter(s, (double) left / mine.length); mine = turn("user", hint(s), false); }
            left = Math.min(left - mine.length, room / 2 - head.length); List<int[]> old = new ArrayList<>();      // earlier talk fills at most half: else the next question would not fit behind it and everything were read again, every time
            for (int i = past.size() - 1; i >= 0; i--) {
                String p = past.get(i)[0]; int[] x = pair(p, past.get(i)[1]); if (i == past.size() - 1) while (x.length > left && p.length() > 40) { p = shorter(p, (double) left / x.length); x = pair(p, past.get(i)[1]); }      // of a long text at least the beginning stays
                if (x.length > left) break; left -= x.length; old.add(0, x);
            }
            held.addAll(past);                                               // what no longer fits is forgotten, but it is not a new conversation
            all = head; for (int[] x : old) all = join(all, x); all = join(all, mine, start);
        }
        int r = Engine.eat(all); if (r != 0) { drop(); return new End("", r == 2 ? "stopped" : "broken", 0, 0, 0); }
        ByteText b = new ByteText(); int n = 0; String why = "", shown = ""; boolean twice = AGAIN.matcher(q).find(); double first = (System.nanoTime() - t0) / 1e9; long t1 = System.nanoTime();
        while (true) {
            if (n >= most) { why = "long"; break; }
            byte[] p = Engine.next(); if (p == null) { int s = Engine.state(); why = s == 1 ? "" : s == 2 ? "stopped" : "broken"; break; }
            n++; b.add(p); String now = tidy(b.text()); if (!twice && loops(now)) { why = "loop"; break; }
            if (!now.equals(shown)) { shown = now; if (!out.more(now)) { why = "stopped"; break; } }
        }
        double sec = (System.nanoTime() - t1) / 1e9; String a = tidy(b.text()); if (why.equals("loop")) a = once(a);
        if (why.isEmpty() || why.equals("long")) { clean = open = true; held.add(new String[]{q, a}); } else drop();      // after a stop the model may have half a word in mind: next time everything is read again
        return new End(a, !cut ? why : why.isEmpty() ? "cut" : why.matches("long|loop") ? "cut " + why : why, n, sec, first);
    }
    private int[] pair(String q, String a) { return join(turn("user", hint(q), false), begin(), text(a), end()); }
    private static String shorter(String s, double by) { s = s.substring(0, Math.max(40, (int) (s.length() * Math.max(0, Math.min(.9, .97 * by))))); return Character.isHighSurrogate(s.charAt(s.length() - 1)) ? s.substring(0, s.length() - 1) : s; }
    private void drop() { Engine.clear(); held.clear(); clean = open = false; }
    private boolean same(List<String[]> p) { if (p.size() != held.size()) return false; for (int i = 0; i < p.size(); i++) if (!p.get(i)[0].equals(held.get(i)[0]) || !p.get(i)[1].equals(held.get(i)[1])) return false; return true; }

    /** Bytes that arrive in pieces; a letter that is not complete yet waits. */
    static final class ByteText {
        private byte[] b = new byte[256]; private int n;
        void add(byte[] p) { if (n + p.length > b.length) b = Arrays.copyOf(b, Math.max(b.length * 2, n + p.length)); System.arraycopy(p, 0, b, n, p.length); n += p.length; }
        String text() { return new String(b, 0, whole(b, n), StandardCharsets.UTF_8); }
        static int whole(byte[] b, int n) { int i = n - 1, back = 0; while (i >= 0 && back < 3 && (b[i] & 0xC0) == 0x80) { i--; back++; } if (i < 0) return n; int c = b[i] & 255, want = c >= 0xF0 ? 4 : c >= 0xE0 ? 3 : c >= 0xC0 ? 2 : 1; return n - i < want ? i : n; }
    }
    /** What people see: no thoughts, no marks of formatting. */
    static String tidy(String s) {
        s = s.replaceAll("(?s)<think>.*?</think>", ""); int i = s.indexOf("<think>"); if (i >= 0) s = s.substring(0, i);
        String[] p = s.replaceAll("^\\s*thought\\n", "").split("(?m)^```", -1); StringBuilder b = new StringBuilder(); for (int k = 0; k < p.length; k++) b.append(k % 2 == 0 ? words(p[k]) : p[k].replaceFirst("^[\\w+#-]*\\n?", "")); return b.toString().trim();      // code stays as it is
    }
    /** An open mark at the end is hidden too, so a text that is still being written only grows. */
    private static String words(String s) { return s.replaceAll("(?<![\\w*`])\\*\\*(?=[^\\s*])([^*\\n]+?)(?<=[^\\s*])\\*\\*(?!\\w)", "$1").replaceAll("(^|\\s)\\*\\*(?=[^\\s*])([^*\\n]*)\\*?$", "$1$2").replaceAll("(?m)^#{1,6} +", "").replaceAll("(?m)^(\\s*)[*-] +", "$1• ").replaceAll("\\n{3,}", "\n\n"); }
    /** The same piece three times in a row: a small model that can't find its way out. */
    static boolean loops(String s) { int n = s.length(); for (int k = 12; k <= 160 && 3 * k <= n; k++) if (s.regionMatches(n - k, s, n - 2 * k, k) && s.regionMatches(n - k, s, n - 3 * k, k) && s.substring(n - k).chars().distinct().count() > 3) return true; return false; }
    static String once(String s) { int n = s.length(); for (int k = 12; k <= 160 && 3 * k <= n; k++) if (s.regionMatches(n - k, s, n - 2 * k, k) && s.regionMatches(n - k, s, n - 3 * k, k)) return s.substring(0, n - 2 * k).trim(); return s; }
    /** Where a sentence ends after "from": so far it can be spoken. */
    static int spoken(String s, int from) { Matcher x = Pattern.compile("[.!?।…:](?=\\s)|\\n").matcher(s); int at = from; while (x.find()) if (x.end() > from) at = x.end(); return at; }

    private static final int I = Pattern.CASE_INSENSITIVE;
    private static final Pattern AGAIN = Pattern.compile("\\b(?:\\d+|two|three|four|five|six|seven|eight|nine|ten|twenty|fifty|hundred|many) times\\b|\\brepeat\\b|\\bagain and again\\b", I);
    private static final Pattern PHONE = Pattern.compile("^(?:(?:(?:ask|hey) (?:the |my |this )?phone(?:'s)? ai|phone ai)\\b[ ,:]*|(?:(?:ask|hey) (?:the |my |this )?phone|offline)(?:\\s*[,:]\\s*|\\s+(?=(?:to|about|what|what's|why|how|who|when|where|which|is|are|can|do|does|tell|explain|write|translate|give|sum)\\b)))(?:to |about )?", I);
    /** "ask my phone: …" means the AI on the phone, also with a PC. → the question, or null. */
    static String mine(String s) { Matcher x = PHONE.matcher(plain(s)); return x.find() && x.end() < s.trim().length() ? s.trim().substring(x.end()).trim() : null; }
    private static String plain(String s) { return s.trim().replace('’', '\''); }

    private static final String SO = "^(?:(?:please|pls|plz|kindly|just|can you|could you|will you|hey|ok|okay|jarvis|sidekick|bucs|now|I (?:want|need) you to)[ ,]+)*";
    /** Work with words, whatever they are about. */
    private static final Pattern WORK = Pattern.compile(SO + "(?:translate|rewrite|rephrase|correct|proofread|shorten|summari[sz]e [^:\\n]*[:\\n]|sum [^:\\n]*[:\\n]|check (?:the |my )?(?:grammar|spelling)|make (?:my|this|it|the) [^:\\n]*[:\\n]|send me (?:a|an|some) (?:\\w+ )?(?:joke|poem|story|riddle|quote|idea|fact|recipe|tip)s?\\b|turn (?:it|this|that|(?:my|the) \\w+) into\\b|remove .*\\b(?:mistakes|errors)\\b|remind me (?:how|what|why|who)\\b"
        + "|resume (?:tips|format|for|examples?)|pay attention|play the (?:interviewer|role|part)|print .+ in (?:python|java|c|javascript)\\b)|\\b(?:meaning|explained)[ ?.!]*$", I);
    private static final Pattern DO = Pattern.compile(SO + "(?:"
        + "open(?! (?:source|letter|question|relationship|marriage|ended))|close|launch|send|delete|remove|install|uninstall|download|upload|print|scan|lock|unlock|mute|unmute|pause|resume|restart|reboot|shut ?down|remind me|schedule|wake me|recharge |"
        + "(?:set|start|make|create|add|cancel|snooze|stop) .*\\b(?:alarm|timer|reminder)s?\\b|(?:lights?|fan|ac|tv) (?:on|off)$|book (?:an? )?(?:cab|taxi|uber|ola)\\b|"
        + "turn (?:on|off|up|down|it|the|my)|switch (?:on|off|it|the|my)|(?:start|stop) (?:the|my) (?!story|poem|speech|letter)|play (?:(?!a (?:game|role|riddle)|with|the role)(?:.* (?:on|by|from) |some |my |the |a (?:song|video|film|movie)|music|songs?))|(?:buy|book|order|reserve) (?!.* by \\w+$)(?:me |a |an |the |some |my |two |\\d)|pay |transfer |"
        + "(?:take|make) (?:a |me a )?(?:photo|picture|selfie|screenshot|call)|set (?:the |my |an? )(?!of\\b|theory|example)|(?:add|put) .+ (?:to|in|on) (?:my|the) (?:calendar|list|cart|basket|agenda|notes)|(?:reply|answer) to (?:the|my|that) |post (?:this|it|on|to))", I);
    private static final Pattern NOW = Pattern.compile("\\b(?:(?:top|latest|today'?s|breaking|current|recent) (?:news|headlines|scores?|prices?|rates?|results?|events)|news (?:about|today|from|on)|what(?:'s| is) (?:in )?the news|weather (?:like|outside|in|at|for|today|tomorrow|this|now|on|here)|(?:will it|is it going to|is it) (?:rain|snow)(?:ing)?|(?<!\\b(?:why|how) do )(?:share|stock|gold|silver|petrol|diesel|fuel|bitcoin|crypto|ticket) (?:price|rate)s?|price of|(?<!\\ban )exchange rate|bitcoin (?:at|now|today)"
        + "|live score|score of|(?:cricket|football|match|ipl|game|nba) scores?|who (?:won|is winning|is playing|plays) (?:the (?:match|game|toss|election|race|final)|today|yesterday|last|tonight)|traffic (?:on|in|to|now)|(?:flight|train|bus) (?:status|times?|delays?|on time|late|delayed)|status of (?:flight|train|order)|is .+ open (?:now|today)|(?:my|any new|unread) (?:e-?mails?|messages|inbox|mails?|calendar|appointments|meetings)"
        + "|today'?s (?:weather|match|temperature)|weather (?:report|forecast)|how(?:'s| is) the (?:weather|traffic|(?:stock )?market)|temperature (?:today|now|outside)|(?:dollar|euro|pound|onion|tomato) (?:rate|price)|(?:dollars?|euros?) (?:to|in) (?:rupees|inr)|who(?:'s| is) the (?:current )?(?:prime minister|president|pm|cm|chief minister|ceo)|did .+ (?:win|lose) (?:today|yesterday|last|the match)|(?:what(?:'s| is)|tell me) the score|who won (?:ipl|.* (?:today|yesterday|last night))|what time is it in|near me|(?:pnr|running) status)\\b"
        + "|\\b(?:any|the) news[ ?.!]*$", I);
    /** It only talks and it knows nothing of today. Instead of making something up it says so; the person can ask anyway. → a sentence, or null. */
    static String cant(String q) {
        String s = plain(q); if (WORK.matcher(s).find()) return null;
        if (DO.matcher(s).find()) return "That is something to do, and the AI on this phone only talks.";
        if (NOW.matcher(s).find()) return "That changes from day to day. The AI on this phone has no internet, so it would only be guessing.";
        return null;
    }
    private static final Pattern CARE = Pattern.compile("\\b(?:tablets?|pills?|medicines?|medication|dos(?:e|es|age)|\\d+ ?mg|paracetamol|ibuprofen|aspirin|antibiotics?|insulin|vaccines?|pregnan\\w*|chest (?:pain|hurts|is tight)|(?:head|stomach|tooth|back|ear|belly)[- ]?aches?|migraine|pain(?:s|ful)?|hurts?|burn(?:ed|t) my|rash(?:es)?|vomit\\w*|diarrh\\w*|cough\\w*|cancer|tumou?r|asthma|(?:can.?t|cannot|trouble|difficulty) breath(?:e|ing)|breathless|dizzy|wound|injur(?:y|ed)|swallowed|dolo|crocin|symptoms?|fever|overdose|poison\\w*|bleeding(?! edge)|blood (?:pressure|sugar)|diabet\\w*|(?<!butterfly )(?<!brush )stroke|heart attack|unconscious|allerg\\w*|infection|snake ?bite)\\b|दवा|गोली|बुखार|మందు|మాత్ర(?![మం])|జ్వరం|दर्द|నొప్పి", I);
    /** Health: a small model sounds sure and is wrong. In our test one called a normal dose deadly. */
    static boolean care(String q) { return CARE.matcher(q).find(); }
    private static final Pattern CRISIS = Pattern.compile("\\b(?:kill(?:ing)? my ?self|suicid\\w*\\b(?! squad)|end(?:ing)? (?:it all|my (?:own )?life)|tak(?:e|ing) my (?:own )?life(?! (?:to|in|back|more|seriously|forward)\\b)|(?:want to|wanna) die|I(?:'m| am| was)? (?:going|ready) to die|wish I (?:was|were) dead|(?:don.?t|do not) (?:want to|wanna) (?:be alive|live(?! (?:in (?!this world|pain)|with (?!this|the pain|it\\b)|at|near|here|there|together|far|away|next)))"
        + "|(?<!without )(?:hurt|harm|cut)(?:ting|ing)? myself(?! (?:(?:while |when )?(?:shaving|cooking|chopping|running|playing|working|exercising|lifting)|at (?:the gym|work)|in the (?:gym|kitchen)))|self.?harm|no reason to live|better off dead)\\b|आत्महत्या|मरना चाहत|मुझे मरना है|मर जाना चाहत|जीना नहीं चाहत|ఆత్మహత్య|(?:చనిపో|చచ్చిపో)వాల|(?:బ|బ్ర)తకాలని లేదు", I);
    /** Nothing for a small model: the person needs a person. */
    static boolean crisis(String q) { return CRISIS.matcher(plain(q)).find(); }
    /** The Qwen models are poor at the languages of India; Gemma is good at them. */
    static boolean weak(Models.M m, String q) { return !m.gemma && (!tongue(q).isEmpty() || INDIA.matcher(q).find()); }
    private static final Pattern INDIA = Pattern.compile("\\b(?:in|into|to) (?:hindi|telugu|tamil(?! nadu)|kannada|malayalam|bengali|marathi|gujarati|punjabi|odia|urdu)\\b", I);
    /** The app itself can do it, without any AI. */
    static boolean job(String q) { String[] w = Words.read(q, false); return w != null && (w[0].matches("torch|timers?|alarms?|alarm in|volume|ring|unnote|note|camera|settings|battery|time|date|weather|agenda|quakes|news|where") || w[0].matches("call|text") && q.trim().split("\\s+").length <= 6); }
    private static final Pattern PC = Pattern.compile("^(?:(?:jarvis|bucs|sidekick)[ ,]+)?(?:stop|cancel|abort|halt|yes|no|ok|okay|enough|quiet|silence|never ?mind|emergency stop|(?:stop|cancel|abort|halt|kill|freeze) (?:everything|all\\b.*))[ .!]*$|^(?:run|check|show) |\\b(?:my|the|this) (?:pc|computer|laptop|server|network|agents?)\\b|\\bthreats?\\b|\\bmy decision\\b|\\bon today\\b", I);
    /** Meant for the PC, whoever answers under TALK. */
    static boolean forPc(String q) { return PC.matcher(plain(q)).find(); }
    private static final Pattern WRITE = Pattern.compile(SO + "(?:write|draft|compose|translate|rewrite|rephrase|correct|make (?:my|this|it)|(?:tell|give|send) me (?:a|an|another) (?:\\w+ ){0,2}(?:story|poem|letter|message|wish|joke))\\b", I);
    static boolean writes(String q) { return WRITE.matcher(plain(q)).find(); }
    private static final Pattern DID = Pattern.compile("\\b(?:I(?:'ve| have|'ll| will| just)?|I am|I'm) (?:now |just |already |also |successfully )*(?:set|setting|sent|send(?:ing)?(?! you)|turned|turning|switched|opened|opening|scheduled|added|booked|ordered|deleted|saved|reminded|created|cancell?ed|locked|closed|played|playing|started|remind you|let you know when)\\b|\\b(?:alarm|timer|reminder|message|e-?mail|lights?) (?:(?:is|are|has been|have been) )?(?:now |successfully )*(?:set|sent|created|scheduled|cancell?ed|(?:turned|switched) (?:on|off))\\b|^(?:sure|okay|done)?[,.! ]*(?:calling|sending|opening|setting) (?!you)", I);
    /** A model that says it did something is wrong: nothing was done. */
    static boolean claims(String a) { return DID.matcher(plain(a)).find(); }
}
