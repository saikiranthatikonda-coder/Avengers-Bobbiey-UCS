package app.bucs;

import com.sun.net.httpserver.*;
import java.io.*;
import java.net.InetSocketAddress;
import java.nio.file.*;
import java.security.MessageDigest;
import java.util.*;

/** The download of a model against a server that behaves badly in every way we know. Runs in android/build.sh. */
public final class PullTest {
    static final byte[] GOOD = new byte[5_000_000]; static String how = "", sha; static int asked, bad; static final List<String> ranges = new ArrayList<>(); static File dir; static String base;
    static void serve(HttpExchange x) throws IOException {
        asked++; String range = x.getRequestHeaders().getFirst("Range"); ranges.add(String.valueOf(range)); int from = range == null ? 0 : Integer.parseInt(range.replaceAll("\\D+", "")); byte[] d = GOOD; String path = x.getRequestURI().getPath();
        if (path.equals("/start")) { x.getResponseHeaders().set("Location", how.equals("http") ? "http://example.invalid/f" : how.equals("circle") ? "/start" : "/file"); x.sendResponseHeaders(302, -1); x.close(); return; }
        if (how.equals("html")) { x.getResponseHeaders().set("Content-Type", "text/html"); x.sendResponseHeaders(200, 0); x.getResponseBody().write("<html>Sign in".getBytes()); x.close(); return; }
        if (how.equals("404") || how.equals("403")) { x.getResponseHeaders().set("Content-Type", "text/html"); x.sendResponseHeaders(Integer.parseInt(how), -1); x.close(); return; }
        if (how.equals("503") || how.equals("503 twice") && asked <= 3) { x.sendResponseHeaders(503, -1); x.close(); return; }
        if (how.equals("wrong")) { d = GOOD.clone(); d[4_000_000] ^= 1; }
        if (how.equals("size")) d = new byte[4_000_000];
        if (how.equals("no range")) from = 0; if (how.equals("other place") && from > 0) from -= 10;
        if (from > 0) { x.getResponseHeaders().set("Content-Range", "bytes " + from + "-" + (d.length - 1) + "/" + d.length); }
        int n = d.length - from; x.sendResponseHeaders(from > 0 ? 206 : 200, n);
        try (OutputStream o = x.getResponseBody()) { if (how.equals("cut") && n > 1_200_000) { o.write(d, from, 1_200_000); o.flush(); throw new IOException("cut"); } o.write(d, from, n); } catch (IOException e) { x.close(); }
    }
    static void want(String what, boolean ok, String saw) { if (!ok) { bad++; System.out.println("error: download, " + what + ": " + saw); } }
    /** → "ok", "stopped", or the sentence for the person */
    static String get(String h, long stopAt, byte[] there) throws IOException {
        how = h; asked = 0; ranges.clear(); File f = new File(dir, "m.gguf"), p = new File(dir, "m.gguf.part"); f.delete(); p.delete(); if (there != null) Files.write(p.toPath(), there);
        try { return Pull.get(base + "/start", f, GOOD.length, sha, (n, c) -> stopAt < 0 || n < stopAt) ? "ok" : "stopped"; } catch (Pull.No e) { return e.getMessage(); }
    }
    static boolean right() throws IOException { File f = new File(dir, "m.gguf"); return f.exists() && Arrays.equals(Files.readAllBytes(f.toPath()), GOOD) && !new File(dir, "m.gguf.part").exists(); }
    static boolean none() { return !new File(dir, "m.gguf").exists(); }
    public static void main(String[] a) throws Exception {
        new Random(7).nextBytes(GOOD); StringBuilder s = new StringBuilder(); for (byte b : MessageDigest.getInstance("SHA-256").digest(GOOD)) s.append(String.format("%02x", b)); sha = s.toString(); dir = Files.createTempDirectory("pull").toFile(); Pull.unit = 10;
        HttpServer srv = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0); srv.createContext("/", PullTest::serve); srv.start(); base = "http://127.0.0.1:" + srv.getAddress().getPort(); String r;
        r = get("", -1, null); want("a good one", r.equals("ok") && right(), r);
        r = get("cut", -1, null); want("the line breaks again and again", r.equals("ok") && right() && ranges.contains("bytes=1200000-"), r + " " + ranges);
        r = get("", 2_000_000, null); long half = new File(dir, "m.gguf.part").length(); want("stopped", r.equals("stopped") && none() && half >= 2_000_000 && half < GOOD.length, r + " " + half);
        how = ""; ranges.clear(); r = Pull.get(base + "/start", new File(dir, "m.gguf"), GOOD.length, sha, (n, c) -> true) ? "ok" : "stopped"; want("goes on where it stopped", r.equals("ok") && right() && ranges.contains("bytes=" + half + "-"), r + " " + ranges);
        r = get("", -1, new byte[3_000_000]); want("a damaged piece from before", r.equals("ok") && right(), r);
        r = get("", -1, new byte[6_000_000]); want("a piece that is too long", r.equals("ok") && right(), r);
        r = get("no range", -1, Arrays.copyOf(GOOD, 1_000_000)); want("a server that always starts at the beginning", r.equals("ok") && right(), r);
        r = get("other place", -1, Arrays.copyOf(GOOD, 1_000_000)); want("a server that goes on elsewhere", r.contains("did not go on") && none(), r);
        r = get("wrong", -1, null); want("a wrong byte", r.contains("not the right file") && none() && !new File(dir, "m.gguf.part").exists() && asked == 2, r + " " + asked);
        r = get("size", -1, null); want("another size", r.contains("another size") && none(), r);
        r = get("html", -1, null); want("a sign-in page", r.contains("sign in") && none(), r);
        r = get("404", -1, null); want("gone", r.contains("no longer there"), r); r = get("403", -1, null); want("refused", r.contains("refused it (403)"), r);
        r = get("503", -1, null); want("busy for good", r.contains("busy") && asked >= 10, r + " " + asked); r = get("503 twice", -1, null); want("busy for a moment", r.equals("ok") && right(), r);
        r = get("http", -1, null); want("an unprotected address", r.contains("unprotected"), r); r = get("circle", -1, null); want("in circles", r.contains("circles"), r);
        srv.stop(0); r = get("", -1, null); want("no internet", r.contains("internet connection"), r);
        System.out.println(bad == 0 ? "ok: the download, 18 ways" : "error: " + bad + " wrong in the download"); System.exit(bad == 0 ? 0 : 1);
    }
}
