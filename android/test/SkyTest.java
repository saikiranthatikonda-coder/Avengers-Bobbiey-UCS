package app.bucs;

import java.nio.file.*;
import java.util.TimeZone;

/** The phone's forecast against the PC's, from the same saved answer: java -cp c app.bucs.SkyTest <the saved table> <what skydata.py makes of it>. */
public class SkyTest {
    static int min(String hm) { return Integer.parseInt(hm.substring(0, 2)) * 60 + Integer.parseInt(hm.substring(3)); }
    public static void main(String[] a) throws Exception {
        Sky s = Sky.read(new String(Files.readAllBytes(Paths.get(a[0])), "UTF-8"), 18.52, 73.86, 1798699200L, TimeZone.getTimeZone("Asia/Kolkata")); String[] w = new String(Files.readAllBytes(Paths.get(a[1])), "UTF-8").trim().split("\\s+"); int bad = 0;
        String[] got = {String.valueOf(Math.round(s.temp * 10) / 10.0), String.valueOf(Math.round(s.feels * 10) / 10.0), String.valueOf(Math.round(s.humidity)), String.valueOf(Math.round(s.wind * 10) / 10.0), String.valueOf(s.code), s.date[0], String.valueOf(Math.round(s.high[0] * 10) / 10.0), String.valueOf(Math.round(s.low[0] * 10) / 10.0), String.valueOf(s.codes[0]), String.valueOf(s.chance[0]), s.up[0], s.down[0]};
        for (int i = 0; i < got.length; i++) if (!got[i].equals(w[i]) && !(i > 9 && Math.abs(min(got[i]) - min(w[i])) <= 1)) { bad++; System.out.println("DIFFERENT " + i + ": phone " + got[i] + ", PC " + w[i]); }
        for (String x : new String[]{"", "time (UTC),latitude", "<html>"}) try { Sky.read(x, 1, 1, 1, TimeZone.getDefault()); bad++; System.out.println("read nonsense"); } catch (IllegalArgumentException e) { /* right */ }
        if (!Sky.url(18.52, 73.86, 1798699200L, TimeZone.getTimeZone("Asia/Kolkata")).contains("(18.0):1:(19.0)%5D%5B(73.5):1:(74.5)")) { bad++; System.out.println(Sky.url(18.52, 73.86, 1798699200L, TimeZone.getTimeZone("Asia/Kolkata"))); }
        int q = Sky.index(new String(Files.readAllBytes(Paths.get(a[2])), "UTF-8"), 1798720200L); if (q < 150 || q > 200) { bad++; System.out.println("air " + q); } if (Sky.index("", 1) != -1 || Sky.us(9) != 50 || Sky.us(900) != 500) { bad++; System.out.println("index"); }
        System.out.println(bad == 0 ? "SKY ok " + String.join(" ", got) : "SKY " + bad + " wrong"); System.exit(bad == 0 ? 0 : 1);
    }
}
