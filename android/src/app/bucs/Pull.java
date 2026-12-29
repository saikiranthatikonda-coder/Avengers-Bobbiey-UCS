package app.bucs;

import java.io.*;
import java.net.*;
import java.security.*;
import java.util.*;

/** Fetches one big file, over days if it must be: what is there already is kept, and only a file with the right size and checksum gets its name. Nothing of Android in here (android/test/PullTest.java). */
final class Pull {
    interface See { /** false = stop */ boolean at(long done, boolean checking); }
    static final class No extends IOException { final boolean again; No(String s, boolean again) { super(s); this.again = again; } }
    private static final int[] REST = {2, 4, 8, 15, 30};
    static int unit = 1000;                                          // the test does not want to wait

    /** true = the file is complete and right; false = stopped by the person. No = it did not work, in words for the person. */
    static boolean get(String url, File to, long bytes, String sha, See see) throws No {
        File part = new File(to.getPath() + ".part"); int bad = 0; boolean fresh = part.length() == 0;
        while (true) {
            if (part.length() > bytes) delete(part);
            long had = part.length();
            if (had == bytes) {
                String is; try { is = hash(part, see); } catch (IOException e) { throw new No("The file can't be read back. Is the storage full?", false); }
                if (is == null) return false;
                if (is.equals(sha)) { if (!part.renameTo(to)) throw new No("The file could not be kept. Is the storage full?", false); return true; }
                delete(part); if (fresh) throw new No("What came was not the right file, so it was deleted. Try again later or in another Wi-Fi.", false); fresh = true; continue;      // the leftover of an earlier day may be damaged: once from the start
            }
            if (!see.at(had, false)) return false;
            No why; try { if (!some(url, part, had, bytes, see)) return false; if (part.length() == bytes) continue; why = new No("The connection broke off.", true); } catch (No e) { why = e; } catch (IOException e) { why = new No(room(part, bytes - had) ? "The internet connection broke off." : "The phone's storage is full.", room(part, bytes - had)); }
            if (!why.again) throw why;
            if (part.length() > had + 1_000_000) bad = 0;                  // it moves
            if (bad >= REST.length) throw why;
            for (int i = 0; i < REST[bad] * 10; i++) { if (!see.at(part.length(), false)) return false; try { Thread.sleep(unit / 10); } catch (InterruptedException e) { return false; } }
            bad++;
        }
    }
    private static boolean room(File f, long need) { File d = f.getParentFile(); return d == null || d.getUsableSpace() > Math.min(need, 20_000_000); }
    private static void delete(File f) throws No { if (f.exists() && !f.delete()) throw new No("An old piece of the file can't be deleted.", false); }

    /** One connection. false = stopped by the person. */
    private static boolean some(String url, File part, long had, long bytes, See see) throws IOException {
        HttpURLConnection c = null; String at = url;
        try {
            for (int hop = 0; ; hop++) {
                URL u = new URL(at); if (!u.getProtocol().equals("https") && !u.getHost().equals("127.0.0.1")) throw new No("The source sent us to an unprotected address.", false);
                c = (HttpURLConnection) u.openConnection(); c.setInstanceFollowRedirects(false); c.setConnectTimeout(15000); c.setReadTimeout(30000); c.setRequestProperty("User-Agent", "Mozilla/5.0"); c.setRequestProperty("Accept-Encoding", "identity"); if (had > 0) c.setRequestProperty("Range", "bytes=" + had + "-");
                int code = c.getResponseCode();
                if (code >= 300 && code < 400 && c.getHeaderField("Location") != null) { at = new URL(u, c.getHeaderField("Location")).toString(); c.disconnect(); if (hop > 6) throw new No("The source sends us in circles.", true); continue; }
                if (code == 429 || code >= 500) throw new No("The source is busy (" + code + ").", true);
                if (code == 404 || code == 410) throw new No("This model is no longer there. A newer BUCS app will know where it is.", false);
                if (code != 200 && code != 206) throw new No("The source refused it (" + code + ").", false);
                String type = String.valueOf(c.getContentType()).toLowerCase(Locale.ROOT); if (type.startsWith("text/html")) throw new No("Instead of the file a web page came. Does this Wi-Fi want you to sign in?", false);
                boolean on = code == 206; String range = c.getHeaderField("Content-Range"); long all = on ? total(range) : c.getContentLengthLong();
                if (on && (range == null || !range.startsWith("bytes " + had + "-"))) throw new No("The source did not go on where we stopped.", true);
                if (all >= 0 && all != bytes) throw new No("The file at the source has another size than expected.", false);
                if (!on && had > 0) had = 0;                              // it starts from the beginning, so do we
                if (!see.at(had, false)) return false;                    // it may have been stopped, even deleted, while we waited
                try (InputStream in = c.getInputStream(); RandomAccessFile f = new RandomAccessFile(part, "rw")) {
                    f.setLength(had); f.seek(had); byte[] b = new byte[131072]; long n = had, told = 0; int k;
                    while ((k = in.read(b)) > 0) { if (n + k > bytes) throw new No("More came than expected.", true); f.write(b, 0, k); n += k; if (n - told > 1_500_000) { told = n; if (!see.at(n, false)) { f.getFD().sync(); return false; } } }
                    f.getFD().sync();
                }
                return true;
            }
        } finally { if (c != null) c.disconnect(); }
    }
    static long total(String range) { try { return range == null ? -1 : Long.parseLong(range.substring(range.lastIndexOf('/') + 1).trim()); } catch (NumberFormatException e) { return -1; } }
    /** null = stopped */
    private static String hash(File f, See see) throws IOException {
        MessageDigest d; try { d = MessageDigest.getInstance("SHA-256"); } catch (NoSuchAlgorithmException e) { throw new IOException(e); }
        try (InputStream in = new FileInputStream(f)) { byte[] b = new byte[1 << 20]; long n = 0; int k, i = 0; while ((k = in.read(b)) > 0) { d.update(b, 0, k); n += k; if (++i % 8 == 0 && !see.at(n, true)) return null; } }
        StringBuilder s = new StringBuilder(); for (byte x : d.digest()) s.append(Character.forDigit(x >> 4 & 15, 16)).append(Character.forDigit(x & 15, 16)); return s.toString();
    }
    private Pull() {}
}
