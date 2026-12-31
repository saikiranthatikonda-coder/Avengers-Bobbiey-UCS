package app.bucs;

import java.util.*;
import java.util.regex.*;

/** What a sentence wants from the phone. Words only: nothing of Android in here, so android/test/WordsTest.java can try every sentence.
    Two rules keep it honest: when in doubt it answers null, and the PC's agents get the sentence; and an alarm or a timer is set silently
    only when every word was understood, else the clock opens and the person chooses. */
final class Words {
    private static final int I = Pattern.CASE_INSENSITIVE;
    private static final Pattern MINE = Pattern.compile("\\b(?:on|of|from|with) (?:my|this|the) (?:phone|mobile)\\b|\\b(?:my|this) (?:phone|mobile)(?:'s)?\\b", I);
    private static final Pattern ON = Pattern.compile("\\b(?:on|from|with|using) (?:my|this) (?:phone|mobile)\\b", I);
    private static final String UNIT = "(?:seconds?|secs?|minutes?|mins?|hours?|hrs?)\\b", N = "(\\d+(?:\\.\\d+)?(?: and a half)?|half(?: an?)?|an?|(?:a |1 |3 )?quarters? of an|a quarter)";
    private static final Pattern PIECE = Pattern.compile("\\b" + N + "[- ]?(" + UNIT + ")(?: and a (half|quarter)\\b)?");
    private static final String BARE = PIECE.pattern().replace("(\\d", "(?:\\d").replace("[- ]?((?:", "[- ]?(?:(?:").replace("a (half|", "a (?:half|");
    private static final Pattern CHUNK = Pattern.compile(BARE + "(?:(?:,? and|,)? " + BARE.substring(2) + ")*");
    private static final String NOT = "(?! ?(?:min|sec|hour|hr|people|kids|days?\\b|weeks?|months?\\b|years?|times\\b|percent|%|st\\b|nd\\b|rd\\b|th\\b|jan|feb|mar(?:ch)?\\b|apr|may\\b|jun|jul|aug|sep|oct|nov|dec))";
    private static final String TIME = "(?<![\\d:.])(?:((?:a )?(?:half|quarter)|\\d{1,2}(?: minutes?)?) (past|to|after|before) (\\d{1,2})(?![\\d:.])|(\\d{1,2})[.:](\\d{2})(?!\\d)|([01]\\d|2[0-3])([0-5]\\d)(?!\\d)|(\\d{1,2}) ([0-5]\\d)(?![\\d:])" + NOT + "|(\\d{1,2})(?![\\d:.])" + NOT + ")(?: ?o'?clock)?(?: ?([ap])\\.?m\\b\\.?)?(?: ?o'?clock)?";
    private static final List<String> COUNT = Arrays.asList("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"), TENS = Arrays.asList("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety");
    private static final String PLACE = "\\b(?:section|panel|page|tab|screen)$", NOTE = "(?:(?:take|make|add|write|save)(?: me)? an? (?:quick |new )?note|note)";

    private static Matcher m(String re, String s) { Matcher x = Pattern.compile(re, I).matcher(s); return x.find() ? x : null; }
    private static String[] is(String... a) { return a; }
    private static String tidy(String s) { return s.replaceAll("\\s+", " ").replaceAll(" (?=[,:])", "").replaceAll("^[ ,]+|[ ,]+$", ""); }
    /** Only these words are in it. */
    private static boolean only(String s, String words) { return s.toLowerCase(Locale.ROOT).replaceAll("\\b(?:" + words + ")\\b", " ").replaceAll("'s\\b|[ ,?!.'-]", "").isEmpty(); }

    /** pc = a PC is connected: then only what clearly means this phone is an order for it. → {kind, …} or null. */
    static String[] read(String text, boolean pc) {
        String said = text.trim().replaceAll("\\s+", " ").replaceAll("(?i)^(?:(?:hey |ok |okay )?(?:jarvis|bucs|sidekick)[, ]+|please |can you |could you |kindly )+", "").replaceAll("[.]+$", "");              // the words of notes and messages come from here
        String s = said.replace('’', '\'').replaceAll("[.!?]+$", "").replaceAll("(?i)(?:[, ]+(?:please|right now|now|thanks|thank you))+$", ""), t = tidy(MINE.matcher(s).replaceAll(" ")), p = tidy(ON.matcher(s).replaceAll(" ")); Matcher x;
        if (m("^(?:ring|find|locate) (?:my|this|the) (?:phone|mobile)$|^where is my (?:phone|mobile)$", s) != null) return is("ring");
        if ((x = m("^(?:turn |switch |put )?(?:(on|off|out) )?(?:the |my )?(?:torch|flash ?light)(?: (on|off|out))?$", t)) != null) return is("torch", (x.group(1) + " " + x.group(2)).matches("(?i).*o(?:ff|ut).*") ? "off" : "on");
        boolean named = MINE.matcher(s).find(), power = m("^(?:(?:what(?:'s| is)|how(?:'s| is| much| full)?|show(?: me)?|tell me|check|is|the|my|phone) )*battery(?: (?:level|percentage|status|is|left|do I have|doing|full|low|empty|charged))*$", t) != null, quiet = m("^(?:mute|unmute|silence)$", t) != null;
        if (pc && !(ON.matcher(s).find() || named && (power || quiet))) return null;

        // notes come before everything else: their words may name alarms, calls and the weather
        String c = said.replaceAll("(?i)^(" + NOTE + "(?: down)?|text|message|sms|send an? (?:text|message|sms)|search|google|look up) (?:on|from|with) (?:my|this) (?:phone|mobile)\\b", "$1"); if (pc) c = tidy(c.replaceAll("(?i) (?:on|from|with) (?:my|this) (?:phone|mobile)[.!?]*$", ""));
        if (m("^(?:delete|remove|cancel|clear|erase)\\b.*\\bnotes?\\b", s) != null) return m("^(?:delete|remove|erase) (?:my |the )?(?:last|newest) note$", p) != null ? is("unnote") : null;
        if ((x = m("^(?:(?:take|make|add|write|save)(?: me)? an? (?:quick |new )?note(?::| that| saying)|note(?: down)?:|note down that|note to self[:,]?) (.+)$|^(?:(?:take|make|add)(?: me)? an? (?:quick |new )?note|note(?: down)?) (?!(?:to|about|on|of|in|for|from|as|with|and|then|this|that|these)\\b|the (?:main|key))(.+)$", c)) != null) return is("note", x.group(1) != null ? x.group(1) : x.group(2));
        if (m("^" + NOTE + "\\b", s) != null) return null;

        String n = digits(p); boolean made = m("\\b(?:apps?|code|website|web ?page|program|script|widget)\\b|\\S+ .*\\blist\\b", n) != null; int sec = seconds(n);      // "make a timer app" is work for the agents
        if (!made && (x = m("^(?:cancel|delete|remove|stop|clear|end|turn off|switch off|disable|show(?: me)?|list)\\b(?: \\S+){0,6} (alarm|timer)s?\\b", n)) != null) return is(x.group(1).equalsIgnoreCase("alarm") ? "alarms" : "timers");
        String mid = "(?: (?:an?|the|my|another|new|quick|up|egg|kitchen|early|morning|evening|and|half|quarters?|of|[\\d:.]+(?:[- ]?(?:am|pm))?|[ap]\\.?m\\.?|o'?clock|(?:[\\d.]+-?)?" + UNIT + "))*";
        if (!made && m("^(?:set|start|make|begin|put|give me)" + mid + " (?:timer|count ?down)\\b|^(?:timer|count ?down)\\b", n) != null) return sec > 0 ? is("timer", "" + sec) : is("timers");
        if (!made && sec > 0 && m("^" + CHUNK.pattern().substring(2) + " (?:timer|count ?down)$|^an? [\\d.]+[- ]?" + UNIT + " (?:timer|count ?down)$", n) != null) return is("timer", "" + sec);
        if (!made && m("^(?:set|make|add|put|create)" + mid + " alarm\\b|^(?:an )?alarm (?:at|for|in|by)\\b|^wake me\\b", n) != null) return alarm(n);

        if ((x = m("^(?:navigate|drive me|take me|(?:show me |give me )?(?:the )?(?:directions|way|route))(?: me)? to (.+)$", p)) != null) return m(PLACE, x.group(1)) != null ? null : is("go", x.group(1));
        if ((x = m("^(?:call|ring|phone|dial) (?!back\\b|it\\b|me\\b|(?:my|this|the) (?:phone|mobile)\\b|(?:battery|status|settings?|storage|memory|volume|sound)\\b)(.+)$", p)) != null) return is("call", x.group(1));
        if ((x = m("^(?:text|message|sms|send an? (?:text|message|sms) to) (?!me\\b)(.+)$", c)) != null) return is("text", x.group(1));
        if (m("^(?:take an? (?:photo|picture|selfie)|(?:open|start|launch) (?:the |my )?camera(?: app)?)$", p) != null) return is("camera");
        if ((x = m("^(?:open|show(?: me)?|go to) (?:the |my )?(wi-?fi|bluetooth)(?: settings?)?$|^(?:open|show(?: me)?|go to) (?:the |my )?(battery |display |sound |location |phone )?settings$", t)) != null) return is("settings", x.group(1) != null ? x.group(1).toLowerCase(Locale.ROOT).replace("-", "") : x.group(2) == null ? "" : x.group(2).trim().toLowerCase(Locale.ROOT));
        if ((x = m("^(mute|unmute|silence|louder|softer|quieter)(?: it| the sound| the volume)?$|^(?:turn (?:it |the volume |the sound )?|volume )(up|down)$|^turn (up|down) the (?:volume|sound)$", t)) != null) { String w = (x.group(1) != null ? x.group(1) : x.group(2) != null ? x.group(2) : x.group(3)).toLowerCase(Locale.ROOT); return is("volume", w.equals("louder") ? "up" : w.equals("softer") || w.equals("quieter") ? "down" : w.equals("silence") ? "mute" : w); }
        if (power) return is("battery");
        if ((x = m("^(?:open|launch|start) (?:the |my )?(\\S+(?: \\S+){0,3}?)(?: app)?$", p)) != null) return m(PLACE, x.group(1)) != null ? null : is("app", x.group(1));
        if (m("^(?:what(?:'s| is)(?: the)? time|what time is it|the time|time)$", p) != null) return is("time");
        if (m("^(?:what(?:'s| is) (?:the date|today's date)(?: today)?|what day is it(?: today)?|what day is today|the date|date)$", p) != null) return is("date");
        if ((x = m("^(?:search|google|look up)(?: for)? (.+)$", c)) != null && m("\\bmy (?:agenda|calendar|next|appointments?)\\b", c) == null) return is("search", x.group(1));
        if ((x = m("^(?:(?:what(?:'s| is| are)?|show(?: me)?|tell me|give me|read(?: me)?|any|get|the|top|latest|today's|current|new|world|some|breaking) )*(?:news|headlines)(?: (?:about|on|from|in) (.+)| today)?$", p)) != null) return is("news", x.group(1) == null ? "" : x.group(1));
        if (m("\\b(?:weather|forecast|rain|raining|umbrella)\\b|\\btemperature outside\\b", t) != null) return only(t, "what|whats|is|the|how|hows|will|it|be|rain|raining|rainy|weather|forecast|temperature|outside|umbrella|do|i|need|an?|today|tomorrow|tonight|now|here|in|for|this|morning|afternoon|evening|night|show|tell|give|me|like|going|to|any|right|my|get|take|should|and|of|current|there|chance|later|check") ? is("weather", m("\\btomorrow\\b", t) != null ? "1" : "0") : null;
        if (m("\\b(?:my day|agenda|calendar|next meeting|appointments?)\\b", t) != null) return only(t, "what|whats|is|on|my|the|show|tell|read|me|next|meetings?|appointments?|agenda|calendar|day|today|tomorrow|do|i|have|any|when|how|does|look|like|up|for|in|now|check|events?|there|first|are") ? is("agenda") : null;
        if (m("\\b(?:earth)?quakes?\\b", t) != null) return only(t, "any|are|there|what|whats|is|the|show|list|tell|give|me|recent|latest|new|strongest|biggest|last|earthquakes?|quakes?|today|now|near|here|my|location|in|world|around|where|was|were|did|have|has|happened|24|hours") ? is("quakes") : null;
        if (m("^where am i(?: exactly)?$|^(?:show(?: me)? )?my (?:place|location)$", p) != null) return is("where");
        return null;
    }

    /** "twenty five" → 25, "noon" → 12 pm: from here on only digits. */
    static String digits(String s) {
        String t = s.toLowerCase(Locale.ROOT).replace('’', '\''); StringBuffer b = new StringBuffer(); Matcher x = Pattern.compile("\\b(" + String.join("|", TENS) + ")(?:[- ](" + String.join("|", COUNT.subList(1, 10)) + "))?\\b").matcher(t);
        while (x.find()) x.appendReplacement(b, "" + ((TENS.indexOf(x.group(1)) + 2) * 10 + (x.group(2) == null ? 0 : COUNT.indexOf(x.group(2))))); x.appendTail(b);
        t = b.toString().replaceAll("(?<=\\w )(?:oh|o) (?=(?:" + String.join("|", COUNT.subList(1, 10)) + "|[1-9])\\b)", "0"); for (int i = COUNT.size() - 1; i >= 0; i--) t = t.replaceAll("(?<![a-z])" + COUNT.get(i) + "\\b", "" + i);
        return t.replaceAll("\\b(?:12 )?(?:noon|midday)\\b", "12 pm").replaceAll("\\b(?:12 )?midnight\\b", "12 am");
    }

    /** "1 hour and 30 minutes" → 5400. 0 when there is no length, or a number is left that was not understood. Takes what digits() gives. */
    static int seconds(String s) {
        Matcher k = CHUNK.matcher(s); if (!k.find()) return 0; String left = s.substring(0, k.start()) + " " + s.substring(k.end());
        if (m("\\d|\\b(?:half|quarters?|hundred|" + UNIT + ")\\b", left) != null) return 0;
        double n = 0; Matcher x = PIECE.matcher(k.group());
        while (x.find()) n += (many(x.group(1)) + (x.group(3) == null ? 0 : x.group(3).equals("half") ? .5 : .25)) * (x.group(2).startsWith("s") ? 1 : x.group(2).startsWith("m") ? 60 : 3600);
        return n > 1e7 ? 0 : (int) Math.round(n);
    }
    private static double many(String w) {
        if (w.contains("quarter")) return w.startsWith("3") ? .75 : .25; if (w.startsWith("half")) return .5; if (w.startsWith("a")) return 1;
        String d = w.split(" ")[0]; return (d.length() > 7 ? 1e9 : Double.parseDouble(d)) + (w.endsWith("half") ? .5 : 0);
    }

    /** → {"alarm", hour, minute, day}: day is "" (set it), "today" or "tomorrow" (Orders compares with the clock), or "check" (show it, the person decides). */
    private static String[] alarm(String n) {
        String r = " " + n.replaceFirst("^(?:set|make|add|put|create|wake me)\\b", "").replaceFirst("\\balarm\\b", "") + " "; Matcher x = m(" (?:in|for) (" + CHUNK.pattern() + ")(?: from now)? ", r);
        if (x != null) { String left = r.replace(x.group().trim(), " "); int sec = m("\\d|\\b(?:before|after|past|to)\\b", left) != null ? 0 : seconds(x.group(1)); return sec > 0 ? is("alarm in", "" + sec) : is("alarms"); }
        r = r.replaceAll("\\b((?:jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)[a-z]*|may) \\d{1,2}(?:st|nd|rd|th)?\\b", "$1"); x = m("(?<=\\b(?:at|by) )" + TIME, r); if (x == null) x = m(TIME, r); if (x == null) return is("alarms");
        int h, min = 0, off = 0;
        if (x.group(1) != null) { h = Integer.parseInt(x.group(3)); int part = x.group(1).endsWith("half") ? 30 : x.group(1).endsWith("quarter") ? 15 : Integer.parseInt(x.group(1).split(" ")[0]); off = x.group(2).matches("to|before") ? -part : part; if (part > 59) return is("alarms"); }
        else if (x.group(4) != null) { h = Integer.parseInt(x.group(4)); min = Integer.parseInt(x.group(5)); } else if (x.group(6) != null) { h = Integer.parseInt(x.group(6)); min = Integer.parseInt(x.group(7)); }
        else if (x.group(8) != null) { h = Integer.parseInt(x.group(8)); min = Integer.parseInt(x.group(9)); } else h = Integer.parseInt(x.group(10));
        if (h > 23 || min > 59) return is("alarms");
        String left = " " + r.substring(0, x.start()) + " " + r.substring(x.end()) + " ", ap = x.group(11) == null ? "" : x.group(11), part = "", day = left.contains(" tomorrow ") ? "tomorrow" : left.matches(".* (?:today|this (?:morning|afternoon|evening)) .*") ? "today" : ""; boolean full = x.group(6) != null || x.group(4) != null && x.group(4).startsWith("0"), sure = true;
        Matcher d = m(" (?:in the|this|tomorrow|today|at|on) (morning|afternoon|evening|night) | (tonight) ", left);
        if (d != null) part = d.group(1) == null ? "night" : d.group(1); else if ((d = m("^ (?:(?:for|at|by|the|an?|early|on) )*(morning|afternoon|evening|night) +(?:(?:tomorrow|today) )?$", left.replaceAll(" +", " "))) != null) part = d.group(1);      // "evening 6 o'clock", and nothing else around it
        if (d != null) left = left.replaceAll("\\b(?:morning|afternoon|evening|night|tonight)\\b", " ");
        if (!only(left, "for|at|by|to|on|in|the|an?|my|new|another|up|me|early|tomorrow|today|this|around|about|clock|it|is")) { sure = false; }

        if (!ap.isEmpty()) {
            if (h > 12 || h == 0) sure = false; else { h = h % 12 + (ap.equals("p") ? 12 : 0); if (part.equals("morning") && h >= 12 || part.matches("afternoon|evening") && h < 12) sure = false; }
        } else if (h <= 12 && !part.isEmpty()) {
            if (part.equals("morning")) { if (h == 12) sure = false; } else if (part.equals("afternoon")) { if (h > 6 && h < 12) sure = false; h = h % 12 + 12; }
            else if (part.equals("evening")) { if (h < 4 || h == 12) sure = false; h = h == 12 ? 0 : h + 12; } else { h = h == 12 ? 0 : h < 5 ? h : h + 12; }
        } else if (h == 12 && x.group(4) == null || h > 0 && h < 5 && !full && !(h > 2 && n.startsWith("wake"))) { sure = false; if (off < 0 && h == 1) h = 13; }      // "an alarm for 3": day or night?
        int at = ((h * 60 + min + off) % 1440 + 1440) % 1440; if (part.equals("night") && at < 720) { if (!day.isEmpty()) sure = false; day = ""; }      // tonight at one is the next one o'clock; tomorrow night at one is not
        return is("alarm", "" + at / 60, "" + at % 60, sure ? day : "check");
    }

    /** "Mum I am late" → the ways to split name and message, the longer name first. */
    static List<String[]> split(String rest) {
        List<String[]> l = new ArrayList<>(); String[] w = rest.trim().split("[ ]+", 3); String cut = "(?i)^(?:that|saying)\\b[:,]? *";
        for (int n = 2; n >= 1; n--) {
            if (w.length <= n || n == 2 && w[1].matches("(?i)(?:that|saying)[:,]?") || n == 2 && w[0].matches(".*[:,]")) continue;
            String name = String.join(" ", Arrays.copyOf(w, n)).replaceAll("[:,]+$", ""), msg = String.join(" ", Arrays.copyOfRange(w, n, w.length)).replaceAll(cut, "").trim(); if (!msg.isEmpty() && !name.matches("(?i)to|my|the|an?")) l.add(new String[]{name, msg});
        }
        return l;
    }
}
