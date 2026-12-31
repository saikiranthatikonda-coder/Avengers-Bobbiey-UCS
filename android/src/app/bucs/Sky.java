package app.bucs;

import java.util.Arrays;
import java.util.Locale;
import java.util.TimeZone;
import java.util.TreeMap;

/** The weather without the PC: NOAA's world model GFS, one request, served by PacIOOS (University of Hawaii) and free for any use. The same calculation as skydata.py on the PC,
 *  held against the same saved answer by android/test/SkyTest.java. No Android class in here. What the model does not say is an estimate: cloud from the radiation on the ground,
 *  the chance of rain from how much of the area around gets rain. Thunderstorms are not in it.
 *  That server ignores some internet addresses completely (seen on 31 Dec 2026), so there is a second source: the station forecasts of Germany's weather service, for places all over the world. */
final class Sky {
    double temp, feels, humidity, wind; int code;
    String[] date = new String[0], up, down; double[] high, low; int[] codes, chance;      // chance -1: the source does not say
    String from = ""; boolean rest;                                       // the station that speaks, and whether today is only the rest of it
    static final String[] VARS = {"tmp2m", "rh2m", "ugrd10m", "vgrd10m", "pratesfc", "dswrfsfc", "dlwrfsfc"};

    private static String iso(long t) { java.text.SimpleDateFormat f = new java.text.SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.ROOT); f.setTimeZone(TimeZone.getTimeZone("UTC")); return f.format(new java.util.Date(t * 1000)); }
    static long begin(long now, TimeZone z) { long off = z.getOffset(now * 1000) / 1000, day = Math.floorDiv(now + off, 86400L) * 86400 - off; return Math.floorDiv(Math.min(day, now - 3600), 21600L) * 21600 - 10800; }
    /** A box of one degree on the model's own grid: the question does not tell the place. */
    static String url(double la, double lo, long now, TimeZone z) {
        double y = Math.max(-89.5, Math.min(89.5, Math.round(la * 2) / 2.0)), x = Math.round(lo * 2) / 2.0, w = ((x - .5) % 360 + 360) % 360, e = ((x + .5) % 360 + 360) % 360; if (w > e) { if (e == 0) { w = 358.5; e = 359.5; } else { w = 0; e = 1; } }      // at Greenwich the grid ends: the box beside it
        StringBuilder q = new StringBuilder(); for (String v : VARS) q.append(q.length() == 0 ? "" : ",").append(String.format(Locale.ROOT, "%s%%5B(%s):1:last%%5D%%5B(%.1f):1:(%.1f)%%5D%%5B(%.1f):1:(%.1f)%%5D", v, iso(begin(now, z)), y - .5, y + .5, w, e));
        return "https://pae-paha.pacioos.hawaii.edu/erddap/griddap/ncep_global.csvp?" + q;
    }

    /** Sine of the height of the sun. */
    static double sun(double t, double la, double lo) {
        double n = (t - 946728000) / 86400, g = Math.toRadians((357.529 + .98560028 * n) % 360), q = 280.459 + .98564736 * n, el = Math.toRadians(q + 1.915 * Math.sin(g) + .02 * Math.sin(2 * g)), e = Math.toRadians(23.439 - 3.6e-7 * n);
        double dec = Math.asin(Math.sin(e) * Math.sin(el)), ra = Math.atan2(Math.cos(e) * Math.sin(el), Math.cos(el)), h = Math.toRadians((18.697374558 + 24.06570982441908 * n) % 24 * 15 + lo) - ra, p = Math.toRadians(la);
        return Math.sin(p) * Math.sin(dec) + Math.cos(p) * Math.cos(dec) * Math.cos(h);
    }
    static final double EDGE = Math.sin(Math.toRadians(-.833));
    static double clear(double a, double b, double la, double lo) { double s = 0; for (int i = 0; i < 18; i++) { double c = sun(a + (b - a) * (i + .5) / 18, la, lo); if (c > .01) s += 1098 * c * Math.exp(-.057 / c); } return s / 18; }
    static double vapour(double t, double rh) { return Math.max(0, rh) / 100 * 6.105 * Math.exp(17.27 * t / (237.7 + t)); }
    static double cloud(double t, double rh, double down, double light, double clear) {
        if (clear > 120) { double k = Math.min(1, light / clear); return k < .93 ? 100 * Math.min(1, Math.pow((1 - k) / .75, 1 / 3.4)) : 0; }
        double k = 273.15 + t, eps = 1.24 * Math.pow(vapour(t, rh) / k, 1 / 7.0); return 100 * Math.max(0, Math.min(1, (down / (5.670374e-8 * k * k * k * k) - eps) / Math.max(.05, 1 - eps)));
    }
    static int word(double mm, double cloud, double t) { if (mm >= .1) { int i = mm < 2.5 ? 0 : mm < 7.6 ? 1 : 2; return (t <= .5 ? 71 : 61) + 2 * i; } return Double.isNaN(cloud) ? 2 : cloud < 15 ? 0 : cloud < 35 ? 1 : cloud < 75 ? 2 : 3; }

    /** The table of the answer to the weather of a place. Throws IllegalArgumentException when it is none. */
    static Sky read(String csv, double la, double lo, long now, TimeZone z) {
        String[] lines = csv.split("\r?\n"); if (lines.length < 20 || !lines[0].startsWith("time (UTC),latitude")) throw new IllegalArgumentException("no forecast");
        java.text.SimpleDateFormat f = new java.text.SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.ROOT); f.setTimeZone(TimeZone.getTimeZone("UTC"));
        TreeMap<Long, TreeMap<String, double[]>> by = new TreeMap<>();
        try {
            for (int i = 1; i < lines.length; i++) { String[] c = lines[i].split(",", -1); if (c.length != 3 + VARS.length) continue; double[] v = new double[2 + VARS.length]; for (int k = 0; k < v.length; k++) v[k] = c[k + 1].equals("NaN") || c[k + 1].isEmpty() ? Double.NaN : Double.parseDouble(c[k + 1]); by.computeIfAbsent(f.parse(c[0]).getTime() / 1000, x -> new TreeMap<>()).put(c[1] + "," + c[2], v); }
        } catch (java.text.ParseException | NumberFormatException e) { throw new IllegalArgumentException("no forecast"); }
        long[] ts = new long[by.size()]; double[][] m = new double[by.size()][]; double[] share = new double[by.size()]; int s = 0; TreeMap<String, double[]> before = null; long last = 0;
        for (java.util.Map.Entry<Long, TreeMap<String, double[]>> e : by.entrySet()) {
            long t = e.getKey(); double[][] near = new double[e.getValue().size()][]; int n = 0, wet = 0, said = 0;
            for (java.util.Map.Entry<String, double[]> x : e.getValue().entrySet()) {
                double[] v = x.getValue(), o = before == null || last != t - 10800 ? null : before.get(x.getKey()), r = v.clone();
                for (int k = 6; k < 9; k++) if (t % 21600 == 0) r[k] = o == null ? Double.NaN : Math.max(0, 2 * v[k] - o[k]);      // the mean of six hours without the first three
                double dx = ((v[1] - lo + 180) % 360 + 360) % 360 - 180, d = Math.max(.02, Math.hypot(v[0] - la, dx * Math.cos(Math.toRadians(la)))); double[] w = new double[8]; w[0] = d; System.arraycopy(r, 2, w, 1, 7); near[n++] = w; if (!Double.isNaN(r[6])) { said++; if (r[6] * 10800 >= .2) wet++; }
            }
            before = e.getValue(); last = t; Arrays.sort(near, (a, b) -> Double.compare(a[0], b[0])); double[] mix = new double[7];
            for (int k = 0; k < 7; k++) { double sum = 0, all = 0; for (int i = 0; i < Math.min(4, n); i++) if (!Double.isNaN(near[i][k + 1])) { double g = 1 / (near[i][0] * near[i][0]); sum += g * near[i][k + 1]; all += g; } mix[k] = all == 0 ? Double.NaN : sum / all; }
            ts[s] = t; m[s] = mix; share[s++] = said >= 9 ? 100.0 * wet / said : Double.NaN;
        }
        Days all = new Days(la, lo, now, z);
        for (int i = 1; i < s; i++) {
            double[] a = m[i - 1], b = m[i]; if (ts[i] - ts[i - 1] != 10800 || Double.isNaN(a[0] + b[0] + a[1] + b[1] + a[2] + b[2] + a[3] + b[3])) continue;
            double mm = Double.isNaN(b[4]) ? Double.NaN : b[4] * 3600, cl = Double.isNaN(b[5] + b[6]) ? Double.NaN : cloud((a[0] + b[0]) / 2 - 273.15, (a[1] + b[1]) / 2, b[6], b[5], clear(ts[i - 1], ts[i], la, lo));
            for (int h = 1; h <= 3; h++) {
                long t = ts[i - 1] + h * 3600L; double g = h / 3.0, tc = a[0] * (1 - g) + b[0] * g - 273.15, rh = Math.max(1, Math.min(100, a[1] * (1 - g) + b[1] * g)), w = 3.6 * Math.hypot(a[2] * (1 - g) + b[2] * g, a[3] * (1 - g) + b[3] * g); all.hour(t, tc, rh, w, word(Double.isNaN(mm) ? 0 : mm, cl, tc), mm, Double.isNaN(share[i]) ? share[i] : 5 * Math.round(Math.max(share[i], mm >= .5 ? 60 : 0) / 5));
            }
        }
        return all.done();
    }

    /** Hours to days: the same for both sources. */
    private static final class Days {
        final Sky out = new Sky(); final double la, lo; final long now, off, day0; long best = Long.MAX_VALUE;
        final double[] hi = new double[7], low = new double[7], sum = new double[7]; final int[] ch = new int[7], n = new int[7], wet = new int[7], rain = new int[7], said = new int[7]; final int[][] light = new int[7][4], every = new int[7][4];
        Days(double la, double lo, long now, TimeZone z) { this.la = la; this.lo = lo; this.now = now; off = z.getOffset(now * 1000) / 1000; day0 = Math.floorDiv(now + off, 86400L) * 86400 - off; Arrays.fill(hi, -999); Arrays.fill(low, 999); Arrays.fill(ch, -1); }
        void hour(long t, double tc, double rh, double w, int c, double mm, double chance) {
            if (Math.abs(t - now) < best) { best = Math.abs(t - now); out.temp = tc; out.humidity = rh; out.wind = w; out.feels = tc + .33 * vapour(tc, rh) - .7 * w / 3.6 - 4; out.code = c; }
            int d = (int) Math.floorDiv(t - 1 - day0, 86400L); if (t <= day0 || d < 0 || d >= 7) return;
            hi[d] = Math.max(hi[d], tc); low[d] = Math.min(low[d], tc); n[d]++; if (!Double.isNaN(mm)) { sum[d] += mm; said[d]++; } if (c > 50) { wet[d] = Math.max(wet[d], c); rain[d]++; } every[d][Math.min(3, c)]++; if (sun(t, la, lo) > EDGE) light[d][Math.min(3, c)]++;
            if (!Double.isNaN(chance)) ch[d] = Math.max(ch[d], (int) Math.round(chance));
        }
        Sky done() {
            if (best > 7200) throw new IllegalArgumentException("the forecast does not reach today");
            int k = 0; while (k < 7 && n[k] >= (k == 0 ? 1 : 20)) k++;
            out.rest = n[0] < 18; out.date = new String[k]; out.up = new String[k]; out.down = new String[k]; out.high = Arrays.copyOf(hi, k); out.low = Arrays.copyOf(low, k); out.codes = new int[k]; out.chance = Arrays.copyOf(ch, k);
            for (int d = 0; d < k; d++) {
                long a = day0 + d * 86400L; out.date[d] = iso(a + off).substring(0, 10); out.up[d] = out.down[d] = ""; double old = sun(a, la, lo) - EDGE;
                for (int i = 1; i <= 288; i++) { double x = sun(a + i * 300, la, lo) - EDGE; if (old * x < 0) { String hm = iso(a + off + (i - 1) * 300 + Math.round(300 * old / (old - x))).substring(11, 16); if (x > 0) out.up[d] = hm; else out.down[d] = hm; } old = x; }
                int[] l = light[d][0] + light[d][1] + light[d][2] + light[d][3] > 0 ? light[d] : every[d]; int all = l[0] + l[1] + l[2] + l[3], c = 0, seen = 0; while (c < 3 && (seen += l[c]) <= all / 2) c++; out.codes[d] = wet[d] > 0 && (said[d] > 0 ? sum[d] >= .5 : rain[d] >= 2) ? wet[d] : c;
            }
            return out;
        }
    }

    // the second source: DWD's forecast for the nearest of some 5,600 stations (CC BY 4.0), through Bright Sky, which is free for all purposes
    static String secondUrl(double la, double lo, long now, TimeZone z) {
        long off = z.getOffset(now * 1000) / 1000, day = Math.floorDiv(now + off, 86400L) * 86400 - off;
        return String.format(Locale.ROOT, "https://api.brightsky.dev/weather?lat=%.1f&lon=%.1f&date=%s&last_date=%s&max_dist=100000&tz=Etc/UTC", la, lo, iso(day), iso(day + 7 * 86400));
    }
    private static String text(String o, String k) { java.util.regex.Matcher m = java.util.regex.Pattern.compile("\"" + k + "\":\\s*(?:\"([^\"]*)\"|(-?[0-9.eE+-]+))").matcher(o); return !m.find() ? "" : m.group(1) != null ? m.group(1) : m.group(2); }
    private static double num(String o, String k) { String s = text(o, k); return s.isEmpty() ? Double.NaN : Double.parseDouble(s); }
    static Sky second(String s, double la, double lo, long now, TimeZone z) {
        int end = s.indexOf("\"sources\""); String[] o = (end < 0 ? s : s.substring(0, end)).split("\\{\"timestamp\":"); if (end < 0 || o.length < 13) throw new IllegalArgumentException("no forecast");
        java.text.SimpleDateFormat f = new java.text.SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.ROOT); f.setTimeZone(TimeZone.getTimeZone("UTC")); Days all = new Days(la, lo, now, z); String who = ""; long best = Long.MAX_VALUE;
        try {
            for (int i = 1; i < o.length; i++) {
                String x = "\"timestamp\":" + o[i], c = text(x, "condition"); long t = f.parse(text(x, "timestamp")).getTime() / 1000; double tc = num(x, "temperature"), w = num(x, "wind_speed"), rh = num(x, "relative_humidity"), mm = num(x, "precipitation"), p = num(x, "precipitation_probability"), six = num(x, "precipitation_probability_6h");
                if (Double.isNaN(rh)) rh = Math.min(100, 100 * vapour(num(x, "dew_point"), 100) / vapour(tc, 100)); if (Double.isNaN(tc + w + rh)) continue;
                int code = c.equals("thunderstorm") ? 95 : c.equals("fog") ? 45 : c.equals("snow") || c.equals("sleet") || c.equals("hail") ? word(Math.max(.1, Double.isNaN(mm) ? 0 : mm), 0, 0) : c.equals("rain") ? word(Math.max(.1, Double.isNaN(mm) ? 0 : mm), 0, 9) : word(0, num(x, "cloud_cover"), tc);
                all.hour(t, tc, rh, w, code, mm, Double.isNaN(p) ? six : Double.isNaN(six) ? p : Math.max(p, six)); if (Math.abs(t - now) < best) { best = Math.abs(t - now); who = text(x, "source_id"); }
            }
        } catch (java.text.ParseException | NumberFormatException e) { throw new IllegalArgumentException("no forecast"); }
        Sky out = all.done();
        for (String x : s.substring(end).split("\\{\"id\":")) if (x.trim().startsWith(who + ",")) { StringBuilder b = new StringBuilder(); for (String w : text(x, "station_name").toLowerCase(Locale.ROOT).split("(?<=[ /-])")) if (!w.isEmpty()) b.append(Character.toUpperCase(w.charAt(0))).append(w.substring(1)); out.from = b + ", " + Math.round(num(x, "distance") / 1000) + " km away"; }
        return out;
    }
    /** What was kept may come from either source. */
    static Sky any(String s, double la, double lo, long now, TimeZone z) { return s.startsWith("{") ? second(s, la, lo, now, z) : read(s, la, lo, now, z); }

    // the air
    /** NASA GEOS-CF, fine dust of the last day at the nearest grid point: free for any use. */
    static String air(double la, double lo) { return "https://opendap.nccs.nasa.gov/dods/gmao/geos-cf/v2/fcst/aqc_tavg_1hr_glo_L1440x721_slv.latest.ascii?pm25_rh35%5B0:2:46%5D%5B0%5D%5B" + Math.round((la + 90) * 4) + "%5D%5B" + Math.round((lo + 180) * 4) % 1440 + "%5D"; }
    /** The US index out of that table: the mean of the 24 hours before now, or -1. Single hours of the archive carry a wrong date and are left out. */
    static int index(String s, long now) {
        java.util.List<Double> v = new java.util.ArrayList<>(); String[] t = {}; boolean time = false;
        try {
            for (String l : s.split("\r?\n")) { l = l.trim(); if (l.startsWith("time,")) time = true; else if (l.startsWith("lev,")) break; else if (time && !l.isEmpty()) t = l.split(","); else if (l.startsWith("[")) v.add(Double.parseDouble(l.substring(l.lastIndexOf(',') + 1).trim())); }
            double sum = 0; int n = 0; for (int i = 0; i < Math.min(t.length, v.size()); i++) { double u = (Double.parseDouble(t[i].trim()) - 719164) * 86400 - now; if (u <= 3600 && u > -86400 && v.get(i) >= 0 && v.get(i) < 5000) { sum += v.get(i); n++; } }
            return n < 4 ? -1 : us(sum / n);
        } catch (NumberFormatException e) { return -1; }
    }
    static int us(double v) { double[] p = {0, 9.0, 35.4, 55.4, 125.4, 225.4, 325.4}, a = {0, 50, 100, 150, 200, 300, 500}; for (int i = 1; i < 7; i++) if (v <= p[i]) return (int) Math.round(a[i - 1] + (a[i] - a[i - 1]) * (v - p[i - 1]) / (p[i] - p[i - 1])); return 500; }
}
