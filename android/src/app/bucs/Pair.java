package app.bucs;

import java.util.Locale;
import java.util.regex.*;

/** ONE SCAN: what a link from the PC's code may say, and nothing else. No Android in here, so that the build can try it (PairTest). */
final class Pair {
    final String pc, token;
    private Pair(String pc, String token) { this.pc = pc; this.token = token; }
    private static final Pattern LINK = Pattern.compile("^bucs://pair\\?pc=([A-Za-z0-9-]{1,63}(?:\\.[A-Za-z0-9-]{1,63}){1,3}\\.ts\\.net)(?:(?::|%3A)(443|8443))?&t=([A-Za-z0-9_-]{22})$");
    /** The PC and the one-time code, or null when the link is anything else than that. */
    static Pair read(String link) { Matcher m = LINK.matcher(link == null ? "" : link); return m.matches() ? new Pair(m.group(1).toLowerCase(Locale.ROOT) + ("8443".equals(m.group(2)) ? ":8443" : ""), m.group(3)) : null; }
    String base() { return "https://" + pc; }
    String host() { return pc.split(":")[0]; }
    String name() { return pc.split("\\.")[0].toUpperCase(Locale.ROOT); }
    /** Is this an address inside Tailscale (100.64.0.0/10 or fd7a:115c:a1e0::/48)? The code goes nowhere else. */
    static boolean inside(byte[] a) {
        if (a.length == 4) return (a[0] & 255) == 100 && (a[1] & 192) == 64;
        return a.length == 16 && (a[0] & 255) == 0xfd && (a[1] & 255) == 0x7a && (a[2] & 255) == 0x11 && (a[3] & 255) == 0x5c && (a[4] & 255) == 0xa1 && (a[5] & 255) == 0xe0;
    }
}
