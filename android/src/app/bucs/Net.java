package app.bucs;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Handler;
import android.os.Looper;
import android.util.Base64;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.*;
import java.util.concurrent.*;
import javax.net.ssl.*;
import org.json.*;

/** The line to the PC: requests with the phone's own pass, and the live line (WebSocket). Passes go to the PC's address only, never anywhere else. */
final class Net {
    interface Got { void got(JSONObject d); }
    interface Hears { void hear(JSONObject m); }
    static SharedPreferences P;
    static final Handler UI = new Handler(Looper.getMainLooper());
    static final ExecutorService BG = Executors.newFixedThreadPool(4);
    static final List<Hears> EARS = new CopyOnWriteArrayList<>();
    static volatile boolean live;
    static volatile String why = "";
    private static volatile Socket ws;
    private static volatile Thread line; private static final Object NAP = new Object();
    private static final int MAX = 12_000_000; private static final String AWAY = "Your PC does not answer. Is BUCS running, and is this phone in the same network?";
    static volatile boolean tail;                                 // the reason is Tailscale on this phone: a button opens it

    static void start(Context c) { P = c.getSharedPreferences("bucs", Context.MODE_PRIVATE); }
    static String base() { return P.getString("base", ""); }
    static boolean known() { return !base().isEmpty() && (!P.getString("bucs_phone", "").isEmpty() || !P.getString("bucs_session", "").isEmpty() || P.getBoolean("open", false)); }

    /** "pc.tail1234.ts.net/m" → "https://pc.tail1234.ts.net"; null when it is no address, or an unencrypted one outside the home network. */
    static String clean(String said) {
        String s = said.trim(); if (s.isEmpty()) return null;
        if (!s.contains("://")) s = (home(s.split("[:/]", 2)[0]) ? "http://" : "https://") + s;
        try {
            URL u = new URL(s);
            if (u.getHost().isEmpty() || u.getUserInfo() != null || !(u.getProtocol().equals("https") || u.getProtocol().equals("http") && home(u.getHost()))) return null;
            return u.getProtocol() + "://" + u.getHost().toLowerCase(Locale.ROOT) + (u.getPort() > 0 ? ":" + u.getPort() : "");
        } catch (MalformedURLException e) { return null; }
    }
    static boolean home(String h) { return h.equals("localhost") || h.matches("(127|10)(\\.\\d{1,3}){3}|192\\.168(\\.\\d{1,3}){2}|172\\.(1[6-9]|2\\d|3[01])(\\.\\d{1,3}){2}"); }

    static String cookies() {
        StringBuilder b = new StringBuilder();
        for (String k : new String[]{"bucs_phone", "bucs_session"}) { String v = P.getString(k, ""); if (!v.isEmpty()) b.append(b.length() > 0 ? "; " : "").append(k).append('=').append(v); }
        return b.toString();
    }
    static byte[] drain(InputStream in) throws IOException {
        if (in == null) return new byte[0];
        ByteArrayOutputStream o = new ByteArrayOutputStream(); byte[] b = new byte[16384];
        for (int n; (n = in.read(b)) > 0; ) { o.write(b, 0, n); if (o.size() > MAX) throw new IOException("too large"); }
        in.close(); return o.toByteArray();
    }
    static JSONObject no(String e) { try { return new JSONObject().put("ok", false).put("error", e); } catch (JSONException x) { throw new IllegalStateException(x); } }

    /** Why the PC can't be reached, in words that say what to do. */
    private static JSONObject away(String base, Exception e, int code) {
        boolean ts = base.matches("https://[^/]*\\.ts\\.net(?::\\d+)?"); String s; tail = false;
        if (Here.net().equals("none") && !base.contains("127.0.0.1")) s = "The phone is not online.";
        else if (ts && !Here.vpn()) { s = "Tailscale is off on this phone. Open it and switch it on."; tail = true; }
        else if (ts && code == 502) s = "Your PC is on, but BUCS is not running there. Start it on the PC.";
        else if (ts && e instanceof UnknownHostException) s = "This PC is not in your Tailscale. Are both signed in with the same account?";
        else s = ts ? "Your PC does not answer. It is asleep or switched off, or Tailscale is off there." : AWAY;
        JSONObject d = no(s); try { if (tail) d.put("fix", "tailscale"); return d.put("away", true); } catch (JSONException x) { return d; }
    }
    /** One request to the PC. Always an answer: {"ok": false, "error": …} when something is wrong. Not on the UI thread. */
    static JSONObject ask(String method, String path, byte[] body, String type) { return base().isEmpty() ? no("No PC is connected yet.") : go(base(), cookies(), null, path.equals("/api/quote") ? 90000 : 30000, method, path, body, type); }      // a long text takes the PC's AI a while

    /** ONE SCAN: hands the code in, and only when the PC took it, this phone belongs to it. What was connected before stays until then. */
    static JSONObject join(Pair p, String key, String name) {
        try { for (InetAddress a : InetAddress.getAllByName(p.host())) if (!Pair.inside(a.getAddress())) return no("That address does not lead into your Tailscale, so nothing was sent there."); }
        catch (UnknownHostException e) { return away(p.base(), e, 0); }
        String[] pass = {""}; JSONObject d = go(p.base(), p.base().equals(base()) ? cookies() : "", pass, 60000, "POST", "/api/pair", obj("token", p.token, "key", key, "name", name).toString().getBytes(StandardCharsets.UTF_8), "application/json");      // the PC's first certificate takes a while
        if (d.optBoolean("ok") && pass[0].isEmpty()) return no("The PC answered without a pass. Is BUCS there older than 10.7?");
        if (d.optBoolean("ok")) P.edit().putString("base", p.base()).putString("bucs_phone", pass[0]).remove("bucs_session").remove("ended").putBoolean("open", false).apply();
        return d;
    }
    /** pass = null: the connected PC. Otherwise a PC that is asked for the first time: its pass is handed back, not kept. */
    private static JSONObject go(String base, String k, String[] pass, int patience, String method, String path, byte[] body, String type) {
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(base + path).openConnection();
            c.setInstanceFollowRedirects(false); c.setConnectTimeout(7000); c.setReadTimeout(patience); c.setRequestMethod(method);
            c.setRequestProperty("Accept", "application/json"); if (!k.isEmpty()) c.setRequestProperty("Cookie", k);
            c.setRequestProperty("User-Agent", "BUCS Android");
            if (body != null) { c.setDoOutput(true); c.setFixedLengthStreamingMode(body.length); c.setRequestProperty("Content-Type", type); }
            try { c.connect(); } catch (SSLException e) { throw e; } catch (IOException e) { return away(base, e, 0); }                          // the PC was not reached at all, so nothing of this was taken there
            if (body != null) { try (OutputStream o = c.getOutputStream()) { o.write(body); } }
            int code = c.getResponseCode(); if (code == 502) { c.disconnect(); return away(base, null, 502); }      // Tailscale answers for a PC on which BUCS is not running: nobody took this
            tail = false; if (pass == null) keep(c.getHeaderFields()); else pass[0] = pass(c.getHeaderFields());
            byte[] b = drain(code < 400 ? c.getInputStream() : c.getErrorStream()); c.disconnect();
            JSONObject d; String t = new String(b, StandardCharsets.UTF_8).trim();
            if (code == 401) {                                                        // BUCS itself says so: its pass is over. A Wi-Fi login page must not cost the pass; nor an answer that came late
                if (pass == null && known() && t.contains("authentication required") && k.equals(cookies())) { P.edit().remove("bucs_phone").remove("bucs_session").putBoolean("open", false).putBoolean("ended", true).apply(); tell(obj("type", "out")); }
                return no("This phone's sign-in has ended. Scan the code on your PC again: LINK.").put("http", 401);
            }
            try { d = t.startsWith("[") ? new JSONObject().put("list", new JSONArray(t)) : new JSONObject(t); } catch (JSONException e) { return no(code >= 300 && code < 400 ? "Sign in first: LINK." : "The PC answered, but not as BUCS does.").put("http", code); }
            if (code >= 400) { if (!d.has("error")) d.put("error", "The PC refused it."); d.put("ok", false); }
            else if (!d.has("ok")) d.put("ok", true);
            return d.put("http", code);
        } catch (SSLException e) { return no("The PC is still getting its certificate, or the address is wrong. Try again in a minute."); }
        catch (IOException e) { JSONObject d = away(base, e, 0); d.remove("away"); return d; }                              // it broke off on the way: the PC may have taken it
        catch (JSONException e) { return no(AWAY); }
    }
    private static void keep(Map<String, List<String>> h) {
        for (Map.Entry<String, List<String>> e : h.entrySet()) if ("set-cookie".equalsIgnoreCase(e.getKey())) for (String v : e.getValue()) for (String k : new String[]{"bucs_phone", "bucs_session"})
            if (v.startsWith(k + "=")) P.edit().putString(k, v.substring(k.length() + 1).split(";", 2)[0]).apply();
    }
    private static String pass(Map<String, List<String>> h) { for (Map.Entry<String, List<String>> e : h.entrySet()) if ("set-cookie".equalsIgnoreCase(e.getKey())) for (String v : e.getValue()) if (v.startsWith("bucs_phone=")) return v.substring(11).split(";", 2)[0]; return ""; }
    static void get(String path, Got g) { BG.execute(() -> { JSONObject d = ask("GET", path, null, null); UI.post(() -> g.got(d)); }); }
    static void post(String path, JSONObject b, Got g) { BG.execute(() -> { JSONObject d = ask("POST", path, b.toString().getBytes(StandardCharsets.UTF_8), "application/json"); UI.post(() -> g.got(d)); }); }
    static JSONObject obj(Object... kv) { JSONObject o = new JSONObject(); try { for (int i = 0; i < kv.length; i += 2) o.put((String) kv[i], kv[i + 1]); } catch (JSONException e) { throw new IllegalStateException(e); } return o; }

    /** A public source on the open internet: no pass, no name, nothing about the operator. */
    static byte[] open(String url) throws IOException {
        return open(url, 8000);
    }
    static byte[] open(String url, int connect) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection(); c.setConnectTimeout(connect); c.setReadTimeout(12000); c.setRequestProperty("User-Agent", "Mozilla/5.0");
        try { if (c.getResponseCode() != 200) throw new IOException("answered " + c.getResponseCode()); return drain(c.getInputStream()); } finally { c.disconnect(); }
    }

    // ── the live line ──
    /** Notifications while the app is closed only over an encrypted address: elsewhere a stranger's machine could have the PC's number in its own Wi-Fi. */
    static boolean stay() { return P.getBoolean("stay", false) && safe(); }
    static boolean safe() { return known() && (base().startsWith("https:") || base().startsWith("http://127.0.0.1")); }
    static synchronized void link() {
        if (!known()) return;
        if (line != null && line.isAlive()) { synchronized (NAP) { NAP.notifyAll(); } return; }      // it may be resting between two tries: try now
        line = new Thread(() -> {
            Thread my = Thread.currentThread(); int rest = 1500;
            while (line == my && known()) {
                long t = System.currentTimeMillis(); why = ""; boolean refused = false;
                try { refused = listen(my); } catch (IOException | RuntimeException e) { if (line == my && why.isEmpty()) why = e instanceof SSLException ? "The PC's certificate is not valid." : away(base(), e instanceof IOException ? e : null, 0).optString("error"); }
                if (line != my) return;
                set(false); if (refused) ask("GET", "/api/mobile", null, null);              // it says whether the pass is over
                rest = System.currentTimeMillis() - t > 20000 ? 1500 : Math.min(rest * 2, 60000);
                synchronized (Net.class) { if (!App.wanted()) { if (line == my) line = null; return; } }
                synchronized (NAP) { long a = System.currentTimeMillis(); try { NAP.wait(rest); } catch (InterruptedException e) { return; } if (System.currentTimeMillis() - a < rest - 50) rest = 1500; }
            }
        }, "bucs-line");
        line.setDaemon(true); line.start();
    }
    static synchronized void cut() { line = null; synchronized (NAP) { NAP.notifyAll(); } Socket s = ws; ws = null; if (s != null) BG.execute(() -> { try { s.close(); } catch (IOException e) { /* it is closed */ } }); set(false); }
    private static void set(boolean on) { if (live == on) return; live = on; tell(obj("type", "line", "on", on)); }
    static void tell(JSONObject m) { UI.post(() -> { for (Hears h : EARS) h.hear(m); }); }

    /** Until the line breaks. true = the PC refused it. */
    private static boolean listen(Thread my) throws IOException {
        URL u = new URL(base()); boolean tls = u.getProtocol().equals("https"); int port = u.getPort() > 0 ? u.getPort() : tls ? 443 : 80;
        Socket raw = new Socket(), s = raw; ws = raw;
        try {
            raw.connect(new InetSocketAddress(u.getHost(), port), 8000); raw.setSoTimeout(15000);
            if (tls) {
                SSLSocket x = (SSLSocket) ((SSLSocketFactory) SSLSocketFactory.getDefault()).createSocket(raw, u.getHost(), port, true); s = x; x.setSoTimeout(15000);
                SSLParameters p = x.getSSLParameters(); p.setEndpointIdentificationAlgorithm("HTTPS"); x.setSSLParameters(p); x.startHandshake();      // the name must match, as in a browser
            }
            if (line != my) return false;
            byte[] key = new byte[16]; new SecureRandom().nextBytes(key);
            OutputStream out = s.getOutputStream(); String host = u.getHost() + (u.getPort() > 0 ? ":" + u.getPort() : ""), k = cookies();
            out.write(("GET /ws HTTP/1.1\r\nHost: " + host + "\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: " + Base64.encodeToString(key, Base64.NO_WRAP) + "\r\n" + (k.isEmpty() ? "" : "Cookie: " + k + "\r\n") + "\r\n").getBytes(StandardCharsets.US_ASCII)); out.flush();
            DataInputStream in = new DataInputStream(new BufferedInputStream(s.getInputStream())); StringBuilder head = new StringBuilder();
            while (head.indexOf("\r\n\r\n") < 0) { head.append((char) in.readUnsignedByte()); if (head.length() > 8192) throw new IOException("no answer"); }
            if (!head.toString().startsWith("HTTP/1.1 101")) { why = head.indexOf(" 502") > 0 ? away(base(), null, 502).optString("error") : "The PC refused the live line."; return head.indexOf(" 403") > 0 || head.indexOf(" 401") > 0; }
            s.setSoTimeout(75000); if (line != my) return false; set(true); ByteArrayOutputStream msg = new ByteArrayOutputStream();
            while (true) {
                int a = in.readUnsignedByte(), b = in.readUnsignedByte(), op = a & 15; long n = b & 127; if (n == 126) n = in.readUnsignedShort(); else if (n == 127) n = in.readLong();
                if (n < 0 || n > MAX || msg.size() + n > MAX || (b & 128) != 0) throw new IOException("bad frame");
                byte[] d = new byte[(int) n]; in.readFully(d);
                if (op == 8) throw new IOException("closed");
                if (op == 9) { frame(out, 10, d); continue; }
                if (op == 10) continue;
                msg.write(d); if ((a & 128) == 0) continue;
                String t = msg.toString("UTF-8"); msg.reset();
                try { tell(new JSONObject(t)); } catch (JSONException e) { /* not for us */ }
            }
        } finally { try { s.close(); } finally { raw.close(); if (ws == raw) ws = null; } }
    }
    private static void frame(OutputStream out, int op, byte[] d) throws IOException {
        byte[] m = new byte[4]; new SecureRandom().nextBytes(m); byte[] f = new byte[6 + d.length]; f[0] = (byte) (128 | op); f[1] = (byte) (128 | d.length); System.arraycopy(m, 0, f, 2, 4);
        for (int i = 0; i < d.length; i++) f[6 + i] = (byte) (d[i] ^ m[i & 3]); out.write(f); out.flush();
    }
}
