package app.bucs;

import android.Manifest;
import android.app.ActivityManager;
import android.content.*;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.location.*;
import android.net.*;
import android.os.*;
import android.provider.CalendarContract;
import java.io.*;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.*;
import org.json.*;
import org.xmlpull.v1.XmlPullParser;

/** THIS PHONE: sections the phone fills by itself, also when the PC is off. The same building blocks as the PC's sections.
    The open sources need no key. They get a place rounded to about a kilometre and nothing else about you. */
final class Here {
    static final String[][] ALL = {{"p_phone", "Phone Status", "hulk"}, {"p_weather", "Weather Here", "thor"}, {"p_news", "Headlines", "widow"}, {"p_quakes", "Earthquakes", "hawkeye"}, {"p_agenda", "Phone Calendar", "captain"}, {"p_notes", "Notes", "captain"}, {"p_tools", "Phone Tools", "stark"}, {"p_brain", "AI On This Phone", "vision"}};
    static class Missing extends Exception { final String perm; Missing(String perm, String why) { super(why); this.perm = perm; } }

    static JSONObject read(String key) throws Missing, IOException, JSONException {
        JSONArray b = new JSONArray(); JSONObject out = Net.obj("ok", true, "key", key, "blocks", b, "actions", new JSONArray(), "as_of", new SimpleDateFormat("HH:mm:ss", Locale.ROOT).format(new Date()), "source", "");
        for (String[] a : ALL) if (a[0].equals(key)) out.put("title", a[1]).put("agent", a[2]);
        switch (key) {
            case "p_phone": out.put("source", "this phone"); b.put(phone()); break;
            case "p_weather": weather(out, b); break;
            case "p_news": out.put("source", "Google News"); b.put(Net.obj("t", "rows", "title", "", "items", news("https://news.google.com/rss?" + local()))); break;
            case "p_quakes": quakes(out, b); break;
            case "p_agenda": out.put("source", "this phone's calendar"); agenda(b); break;
            case "p_notes": out.put("source", "this phone"); notes(b); out.put("ask", Net.obj("hint", "A new note", "say", "note {x}")); break;
            case "p_tools": out.put("source", "this phone"); out.put("actions", new JSONArray("[[\"TORCH ON\",\"torch on\"],[\"TORCH OFF\",\"torch off\"],[\"TIMER 5 MIN\",\"set a timer for 5 minutes\"],[\"CAMERA\",\"open the camera\"],[\"RING MY PHONE\",\"ring my phone\"],[\"QUIET\",\"mute my phone\"],[\"LOUDER\",\"volume up\"],[\"SOFTER\",\"volume down\"],[\"WI-FI\",\"open wi-fi settings\"],[\"BLUETOOTH\",\"open bluetooth settings\"],[\"MY PLACE\",\"where am I\"]]"));
                b.put(Net.obj("t", "text", "title", "", "text", "Works without the PC, by a press or by voice. You can also say: “call Mum”, “navigate to the airport”, “wake me at 6:30”, “open WhatsApp on my phone”, “note buy oat milk”.")); break;
            default: throw new IOException("no such section");
        }
        return out;
    }
    static JSONObject fig(String k, Object v) { return Net.obj("k", k, "v", String.valueOf(v)); }
    static JSONObject fig(String k, int pct) { return Net.obj("k", k, "v", pct + "%", "pct", pct); }

    static int battery() { Intent i = App.me.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED)); return i == null ? -1 : Math.round(100f * i.getIntExtra(BatteryManager.EXTRA_LEVEL, 0) / Math.max(1, i.getIntExtra(BatteryManager.EXTRA_SCALE, 100))); }
    static boolean charging() { Intent i = App.me.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED)); return i != null && i.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) != 0; }
    /** Is a VPN such as Tailscale on? */
    @SuppressWarnings("deprecation") static boolean vpn() { ConnectivityManager m = App.me.getSystemService(ConnectivityManager.class); for (Network w : m.getAllNetworks()) { NetworkCapabilities n = m.getNetworkCapabilities(w); if (n != null && n.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) return true; } return false; }
    static String net() {
        ConnectivityManager m = App.me.getSystemService(ConnectivityManager.class); NetworkCapabilities n = m.getNetworkCapabilities(m.getActiveNetwork());
        return n == null ? "none" : n.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) ? "Wi-Fi" : n.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) ? "mobile" : n.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET) ? "cable" : "other";
    }
    private static JSONObject phone() {
        ActivityManager.MemoryInfo m = new ActivityManager.MemoryInfo(); App.me.getSystemService(ActivityManager.class).getMemoryInfo(m); StatFs s = new StatFs(Environment.getDataDirectory().getPath()); JSONArray a = new JSONArray();
        a.put(fig("battery", battery())); a.put(fig("memory", (int) (100 - 100 * m.availMem / Math.max(1, m.totalMem)))); a.put(fig("storage", (int) (100 - 100 * s.getAvailableBytes() / Math.max(1, s.getTotalBytes()))));
        Intent i = App.me.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED)); if (i != null) a.put(fig("battery heat", String.format(Locale.ROOT, "%.1f °C", i.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0) / 10f)));
        long h = SystemClock.elapsedRealtime() / 3600000; a.put(fig("charging", charging() ? "yes" : "no")); a.put(fig("network", net())); a.put(fig("free space", String.format(Locale.ROOT, "%.1f GB", s.getAvailableBytes() / 1e9))); a.put(fig("memory in all", String.format(Locale.ROOT, "%.1f GB", m.totalMem / 1e9))); a.put(fig("processor cores", String.valueOf(Runtime.getRuntime().availableProcessors()))); a.put(fig("running for", h < 48 ? h + " h" : h / 24 + " days")); a.put(fig("Android", Build.VERSION.RELEASE));
        return Net.obj("t", "figures", "title", "", "items", a);
    }
    /** Percent in use: storage, or memory. */
    static int used(boolean disk) {
        if (disk) { StatFs s = new StatFs(Environment.getDataDirectory().getPath()); return (int) (100 - 100 * s.getAvailableBytes() / Math.max(1, s.getTotalBytes())); }
        ActivityManager.MemoryInfo m = new ActivityManager.MemoryInfo(); App.me.getSystemService(ActivityManager.class).getMemoryInfo(m); return (int) (100 - 100 * m.availMem / Math.max(1, m.totalMem));
    }
    static boolean may(String p) { return App.me.checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED; }

    /** How old the place is that place() gave last, in ms: 0 = it was looked up now. */
    private static volatile long old;
    static String aged() { long h = old / 3600000; return h < 3 ? "" : h < 36 ? " That is for where you were " + h + " hours ago; open BUCS to look again." : " That is for where you were " + (h + 12) / 24 + " days ago; open BUCS to look again."; }
    /** Where the phone is, about a kilometre exact. The newest place the phone already knows; if there is none, it looks once. */
    static double[] place() throws Missing, IOException {
        if (!may(Manifest.permission.ACCESS_COARSE_LOCATION)) throw new Missing(Manifest.permission.ACCESS_COARSE_LOCATION, "BUCS needs your rough location for this. It is rounded to about a kilometre.");
        long kept = Net.P.getLong("place_ts", 0); old = 0; if (App.seen == 0 && android.os.Build.VERSION.SDK_INT >= 29) {      // from the popup Android tells no place: the last rounded one, with its age
            if (kept == 0) throw new Missing(null, "Open BUCS once and look at the weather there, so that it knows your place."); old = System.currentTimeMillis() - kept; return new double[]{Net.P.getFloat("place_lat", 0), Net.P.getFloat("place_lon", 0)};
        }
        LocationManager m = App.me.getSystemService(LocationManager.class); Location best = null;
        try {
            for (String p : m.getProviders(true)) { Location l = m.getLastKnownLocation(p); if (l != null && (best == null || l.getTime() > best.getTime())) best = l; }
            List<String> by = new ArrayList<>(); for (String x : android.os.Build.VERSION.SDK_INT < 31 ? new String[]{LocationManager.NETWORK_PROVIDER} : new String[]{LocationManager.FUSED_PROVIDER, LocationManager.NETWORK_PROVIDER, LocationManager.GPS_PROVIDER}) if (m.getAllProviders().contains(x) && m.isProviderEnabled(x)) by.add(x);      // since Android 12 every one gives the rough place; the first answer counts
            if ((best == null || System.currentTimeMillis() - best.getTime() > 7200000) && !by.isEmpty()) {
                Location[] got = {null}; java.util.concurrent.CountDownLatch w = new java.util.concurrent.CountDownLatch(1); LocationListener l = new LocationListener() {      // all four: before Android 11 none of them has a default
                    @Override public void onLocationChanged(Location x) { got[0] = x; w.countDown(); } @Override public void onProviderEnabled(String p) {} @Override public void onProviderDisabled(String p) {} @SuppressWarnings("deprecation") @Override public void onStatusChanged(String p, int s, android.os.Bundle b) {}
                };
                for (String x : by) m.requestLocationUpdates(x, 0, 0, l, Looper.getMainLooper()); try { w.await(12, java.util.concurrent.TimeUnit.SECONDS); } catch (InterruptedException e) { Thread.currentThread().interrupt(); } m.removeUpdates(l); if (got[0] != null) best = got[0];
            }
        } catch (SecurityException e) { throw new Missing(Manifest.permission.ACCESS_COARSE_LOCATION, "The location is not allowed."); }
        if (best == null) throw new Missing(null, "The phone does not know where it is yet. Is its location switched on?");
        double la = Math.round(best.getLatitude() * 100) / 100.0, lo = Math.round(best.getLongitude() * 100) / 100.0; Net.P.edit().putFloat("place_lat", (float) la).putFloat("place_lon", (float) lo).putLong("place_ts", best.getTime()).apply(); return new double[]{la, lo};
    }
    private static String sky(int c) { return c == 0 ? "clear" : c <= 2 ? "partly cloudy" : c == 3 ? "cloudy" : c <= 48 ? "fog" : c <= 57 ? "drizzle" : c <= 67 ? "rain" : c <= 77 ? "snow" : c <= 82 ? "showers" : c <= 86 ? "snow showers" : "thunderstorm"; }
    static JSONObject forecast() throws Missing, IOException, JSONException {
        double[] p = place(); long now = System.currentTimeMillis() / 1000, at = Net.P.getLong("sky_at", 0); TimeZone z = TimeZone.getDefault(); Sky s = null;
        String box = Math.round(p[0] * 2) + "," + Math.round(p[1] * 2), kept = box.equals(Net.P.getString("sky_box", "")) && at <= now && now - at < 86400 ? Net.P.getString("sky", "") : "";      // a forecast covers seven days: when the source is silent, the last one still says what it is like now
        for (int i = 0; s == null && i < 2 && now - at >= (kept.isEmpty() ? Long.MIN_VALUE : i == 0 ? 1800 : 10800); i++) try {      // the second source, for a station nearby, only when there is nothing or something old
            String t = new String(i == 0 ? Net.open(Sky.url(p[0], p[1], now, z), 4000) : Net.open(Sky.secondUrl(p[0], p[1], now, z)), StandardCharsets.UTF_8); s = Sky.any(t, p[0], p[1], now, z); at = now; Net.P.edit().putString("sky", t).putString("sky_box", box).putLong("sky_at", now).apply();
        } catch (IOException | IllegalArgumentException e) { if (i == 1 && kept.isEmpty()) throw new IOException(e.getMessage()); }
        try { if (s == null) s = Sky.any(kept, p[0], p[1], now, z); } catch (IllegalArgumentException e) { throw new IOException(e.getMessage()); }
        JSONArray t = new JSONArray(), c = new JSONArray(), hi = new JSONArray(), lo = new JSONArray(), r = new JSONArray(), up = new JSONArray(), down = new JSONArray();
        for (int i = 0; i < s.date.length; i++) { t.put(s.date[i]); c.put(s.codes[i]); hi.put(s.high[i]); lo.put(s.low[i]); r.put(s.chance[i]); up.put(s.up[i]); down.put(s.down[i]); }
        long h = (now - at) / 3600; return Net.obj("lat", p[0], "lon", p[1], "rest", s.rest, "source", s.from.isEmpty() ? "NOAA GFS" : "Deutscher Wetterdienst (CC BY 4.0) via Bright Sky, for " + s.from, "age", h < 1 ? "" : h == 1 ? "1 hour ago" : h + " hours ago", "current", Net.obj("temperature_2m", s.temp, "apparent_temperature", s.feels, "relative_humidity_2m", (int) Math.round(s.humidity), "wind_speed_10m", s.wind, "weather_code", s.code),
                "daily", Net.obj("time", t, "weather_code", c, "temperature_2m_max", hi, "temperature_2m_min", lo, "precipitation_probability_max", r, "sunrise", up, "sunset", down));
    }
    private static void weather(JSONObject out, JSONArray b) throws Missing, IOException, JSONException {
        JSONObject d = forecast(), n = d.getJSONObject("current"), y = d.getJSONObject("daily"); out.put("source", d.getString("source") + (d.getString("age").isEmpty() ? "" : ", read " + d.getString("age"))); JSONArray f = new JSONArray(), r = new JSONArray();
        f.put(fig("now", Math.round(n.getDouble("temperature_2m")) + " °C")); f.put(fig("sky", sky(n.getInt("weather_code")))); f.put(fig("feels like", Math.round(n.getDouble("apparent_temperature")) + " °C")); f.put(fig("humidity", n.getInt("relative_humidity_2m"))); int wet = y.getJSONArray("precipitation_probability_max").optInt(0, -1); f.put(wet < 0 ? fig("rain today", "not told") : fig("rain today", wet)); f.put(fig("wind", Math.round(n.getDouble("wind_speed_10m")) + " km/h"));
        if (!y.getJSONArray("sunrise").getString(0).isEmpty()) f.put(fig("sunrise", y.getJSONArray("sunrise").getString(0))); if (!y.getJSONArray("sunset").getString(0).isEmpty()) f.put(fig("sunset", y.getJSONArray("sunset").getString(0)));
        try { int q = Sky.index(new String(Net.open(Sky.air(d.getDouble("lat"), d.getDouble("lon"))), StandardCharsets.UTF_8), System.currentTimeMillis() / 1000); if (q >= 0) { f.put(fig("air quality (US)", q)); f.getJSONObject(f.length() - 1).put("v", String.valueOf(q)).remove("pct"); } } catch (IOException e) { /* the weather is worth showing without it */ }
        b.put(Net.obj("t", "figures", "title", "", "items", f)); SimpleDateFormat in = new SimpleDateFormat("yyyy-MM-dd", Locale.ROOT), day = new SimpleDateFormat("EEEE", Locale.ENGLISH);
        for (int i = 0; i < y.getJSONArray("time").length(); i++) { String name; try { name = i == 0 ? d.getBoolean("rest") ? "Rest of today" : "Today" : day.format(in.parse(y.getJSONArray("time").getString(i))); } catch (java.text.ParseException e) { name = ""; } int rain = y.getJSONArray("precipitation_probability_max").optInt(i); r.put(Net.obj("title", name, "sub", sky(y.getJSONArray("weather_code").getInt(i)) + (rain < 0 ? "" : " · rain " + rain + "%"), "tag", Math.round(y.getJSONArray("temperature_2m_max").getDouble(i)) + "° / " + Math.round(y.getJSONArray("temperature_2m_min").getDouble(i)) + "°", "tone", rain > 60 ? "warn" : "", "url", "")); }
        b.put(Net.obj("t", "rows", "title", "seven days", "items", r));
    }
    private static String local() { String c = Locale.getDefault().getCountry(); if (c.isEmpty()) c = "IN"; return "hl=en-" + c + "&gl=" + c + "&ceid=" + c + ":en"; }
    static JSONArray news(String url) throws IOException, JSONException {
        JSONArray a = new JSONArray();
        try {
            XmlPullParser x = android.util.Xml.newPullParser(); x.setInput(new ByteArrayInputStream(Net.open(url)), null); JSONObject o = null; String tag = "";
            for (int e; (e = x.next()) != XmlPullParser.END_DOCUMENT && a.length() < 25; ) {
                if (e == XmlPullParser.START_TAG) { tag = x.getName(); if (tag.equals("item")) o = Net.obj("title", "", "sub", "", "tag", "", "tone", "", "url", ""); }
                else if (e == XmlPullParser.END_TAG) { if (x.getName().equals("item") && o != null) { String t = o.getString("title"), s = o.getString("sub"); if (!s.isEmpty() && t.endsWith(" - " + s)) o.put("title", t.substring(0, t.length() - s.length() - 3)); a.put(o); o = null; } tag = ""; }
                else if (e == XmlPullParser.TEXT && o != null) { String v = x.getText(); if (tag.equals("title")) o.put("title", o.getString("title") + v); else if (tag.equals("source")) o.put("sub", v); else if (tag.equals("link")) o.put("url", v); else if (tag.equals("pubDate") && v.length() > 22) { try { o.put("tag", new SimpleDateFormat("HH:mm", Locale.ROOT).format(new SimpleDateFormat("EEE, dd MMM yyyy HH:mm:ss zzz", Locale.ENGLISH).parse(v))); } catch (java.text.ParseException none) { /* no time is better than a wrong one */ } } }
            }
        } catch (org.xmlpull.v1.XmlPullParserException e) { throw new IOException("the headlines came in a form BUCS can't read"); }
        return a;
    }
    static JSONArray about(String topic) throws IOException, JSONException { return news("https://news.google.com/rss/search?q=" + URLEncoder.encode(topic, "UTF-8") + "&" + local()); }
    private static void quakes(JSONObject out, JSONArray b) throws IOException, JSONException {
        out.put("source", "USGS"); JSONArray q = new JSONObject(new String(Net.open("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson"), StandardCharsets.UTF_8)).getJSONArray("features"), pts = new JSONArray(), rows = new JSONArray(); List<JSONObject> l = new ArrayList<>(); for (int i = 0; i < q.length(); i++) l.add(q.getJSONObject(i));
        l.sort((x, y) -> Double.compare(y.optJSONObject("properties").optDouble("mag"), x.optJSONObject("properties").optDouble("mag"))); SimpleDateFormat f = new SimpleDateFormat("EEE HH:mm", Locale.ENGLISH);
        for (JSONObject o : l) { JSONObject p = o.getJSONObject("properties"); JSONArray g = o.getJSONObject("geometry").getJSONArray("coordinates"); double m = p.optDouble("mag"); String tone = m >= 6 ? "bad" : m >= 4.5 ? "warn" : "", t = String.format(Locale.ROOT, "M %.1f · %s", m, p.optString("place")); pts.put(Net.obj("lat", g.getDouble(1), "lon", g.getDouble(0), "title", t, "sub", f.format(new Date(p.getLong("time"))), "tone", tone, "layer", "quake")); if (rows.length() < 25) rows.put(Net.obj("title", t, "sub", f.format(new Date(p.getLong("time"))) + " · " + Math.round(g.optDouble(2)) + " km deep", "tag", "", "tone", tone, "url", p.optString("url"))); }
        b.put(Net.obj("t", "map", "title", "", "items", pts)); b.put(Net.obj("t", "rows", "title", "strongest of the last 24 hours", "items", rows, "n", l.size()));
    }
    static JSONArray events(int days) throws Missing {
        if (!may(Manifest.permission.READ_CALENDAR)) throw new Missing(Manifest.permission.READ_CALENDAR, "BUCS needs to read this phone's calendar for this. Nothing leaves the phone.");
        JSONArray a = new JSONArray(); long n = System.currentTimeMillis(); Uri.Builder u = CalendarContract.Instances.CONTENT_URI.buildUpon(); ContentUris.appendId(u, n); ContentUris.appendId(u, n + days * 86400000L); SimpleDateFormat f = new SimpleDateFormat("EEE HH:mm", Locale.ENGLISH), d = new SimpleDateFormat("EEE", Locale.ENGLISH); d.setTimeZone(TimeZone.getTimeZone("UTC"));      // whole days are kept in UTC
        try (Cursor c = App.me.getContentResolver().query(u.build(), new String[]{CalendarContract.Instances.TITLE, CalendarContract.Instances.BEGIN, CalendarContract.Instances.ALL_DAY, CalendarContract.Instances.EVENT_LOCATION}, null, null, CalendarContract.Instances.BEGIN + " ASC")) { while (c != null && c.moveToNext() && a.length() < 40) { boolean all = c.getInt(2) == 1; a.put(Net.obj("title", c.getString(0) == null ? "(no title)" : c.getString(0), "sub", c.getString(3) == null ? "" : c.getString(3), "tag", all ? d.format(new Date(c.getLong(1))) : f.format(new Date(c.getLong(1))), "tone", "", "url", "")); } }
        return a;
    }
    private static void agenda(JSONArray b) throws Missing { JSONArray a = events(7); b.put(a.length() == 0 ? Net.obj("t", "text", "title", "", "text", "Nothing in the next seven days.") : Net.obj("t", "rows", "title", "next seven days", "items", a)); }

    // ── notes: a file of the app, on this phone only ──
    static synchronized JSONArray noteList() { try (FileInputStream in = App.me.openFileInput("notes.json")) { return new JSONArray(new String(Net.drain(in), StandardCharsets.UTF_8)); } catch (IOException | JSONException e) { return new JSONArray(); } }
    static final int FULL = 500;                                                      // a full list says so; no old note goes silently
    static synchronized boolean note(String s) { JSONArray a = noteList(), n = new JSONArray(); if (a.length() >= FULL) return false; n.put(Net.obj("text", s, "ts", System.currentTimeMillis())); for (int i = 0; i < a.length(); i++) n.put(a.opt(i)); return keep(n); }
    static synchronized boolean unnote(int at) { JSONArray a = noteList(); if (at < 0 || at >= a.length()) return false; a.remove(at); return keep(a); }
    private static boolean keep(JSONArray a) { android.util.AtomicFile f = new android.util.AtomicFile(App.me.getFileStreamPath("notes.json")); FileOutputStream o = null; try { o = f.startWrite(); o.write(a.toString().getBytes(StandardCharsets.UTF_8)); f.finishWrite(o); return true; } catch (IOException e) { if (o != null) f.failWrite(o); return false; } }
    private static void notes(JSONArray b) throws JSONException { JSONArray a = noteList(), r = new JSONArray(); SimpleDateFormat f = new SimpleDateFormat("d MMM HH:mm", Locale.ENGLISH); for (int i = 0; i < a.length(); i++) r.put(Net.obj("title", a.getJSONObject(i).getString("text"), "sub", f.format(new Date(a.getJSONObject(i).getLong("ts"))), "tag", "", "tone", "", "url", "")); b.put(a.length() == 0 ? Net.obj("t", "text", "title", "", "text", "No notes yet. Write one below, or say “note …”.") : Net.obj("t", "rows", "title", "", "items", r)); }
}
