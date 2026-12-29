package app.bucs;

/** The link of ONE SCAN decides which PC this phone obeys later: every way to slip another address in must fail. */
public final class PairTest {
    private static int bad;
    private static void is(String what, Object got, Object want) { if (!String.valueOf(got).equals(String.valueOf(want))) { bad++; System.out.println("WRONG " + what + ": " + got + " instead of " + want); } }
    private static byte[] ip(int... n) { byte[] b = new byte[n.length]; for (int i = 0; i < n.length; i++) b[i] = (byte) n[i]; return b; }
    public static void main(String[] x) {
        String t = "abcdefghij_-ABCDEFGH12", ok = "bucs://pair?pc=my-pc.tail1234.ts.net&t=" + t; Pair p = Pair.read(ok);
        is("the PC", p.pc, "my-pc.tail1234.ts.net"); is("the code", p.token, t); is("its name", p.name(), "MY-PC"); is("its address", p.base(), "https://my-pc.tail1234.ts.net");
        is("port", Pair.read("bucs://pair?pc=My-PC.tail1234.ts.net%3A8443&t=" + t).base(), "https://my-pc.tail1234.ts.net:8443"); is("host", Pair.read("bucs://pair?pc=a.b.ts.net:8443&t=" + t).host(), "a.b.ts.net"); is("443", Pair.read("bucs://pair?pc=a.b.ts.net:443&t=" + t).pc, "a.b.ts.net");
        for (String s : new String[]{null, "", "bucs://pair", "bucs://connect?url=https://a.b.ts.net", ok + "x", ok + "&t=" + t, ok + "#x", ok.replace("ts.net", "ts.net.evil.com"), ok.replace("ts.net", "evil.com"), ok.replace("my-pc", "me@evil.com/"), ok.replace("my-pc", "evil.com%2F"), ok.replace("my-pc", "evil.com%23"),
            ok.replace("ts.net", "ts.net:80"), ok.replace("ts.net", "ts.net/x"), ok.replace("my-pc", "m\u0443-pc"), ok.replace("bucs:", "https:"), ok.replace("my-pc.tail1234.", ""), "bucs://pair?t=" + t + "&pc=my-pc.tail1234.ts.net", ok.substring(0, ok.length() - 1), ok.replace("my-pc", " my-pc"), ok + "\n", "\n" + ok}) is("refused " + s, Pair.read(s) == null, true);
        is("100.64", Pair.inside(ip(100, 64, 0, 0)), true); is("100.127", Pair.inside(ip(100, 127, 255, 255)), true); is("100.63", Pair.inside(ip(100, 63, 255, 255)), false); is("100.128", Pair.inside(ip(100, 128, 0, 0)), false); is("127", Pair.inside(ip(127, 0, 0, 1)), false); is("192.168", Pair.inside(ip(192, 168, 1, 5)), false);
        is("tailnet v6", Pair.inside(ip(0xfd, 0x7a, 0x11, 0x5c, 0xa1, 0xe0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1)), true); is("other v6", Pair.inside(ip(0xfd, 0x7a, 0x11, 0x5c, 0xa1, 0xe1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1)), false); is("nothing", Pair.inside(new byte[0]), false);
        System.out.println(bad == 0 ? "PairTest: every link was read or refused as it should" : bad + " wrong"); if (bad > 0) System.exit(1);
    }
}
