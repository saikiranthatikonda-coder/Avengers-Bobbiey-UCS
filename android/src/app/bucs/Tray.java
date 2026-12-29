package app.bucs;

import android.app.*;
import android.content.*;
import android.database.Cursor;
import android.net.Uri;
import android.os.*;
import android.provider.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import org.json.*;

/** CONTINUE THERE: files from this phone to the PC, and what the PC sent to this phone. The bytes go to the connected PC only, a piece at a time, so a long video needs no memory. */
final class Tray {
    interface See { /** percent, or -1 while the size is not known; false = stop */ boolean at(int pct); }
    static final long MOST = 100L * 1024 * 1024; private static final int NOTE = 6;
    /** Its own threads: a long video must never hold up STOP, YES or NO (Net.BG). */
    static final java.util.concurrent.ExecutorService FILES = java.util.concurrent.Executors.newFixedThreadPool(2);
    /** What is being saved now: the list is redrawn meanwhile, and its new button must not begin again. */
    static final java.util.Set<String> NOW = java.util.concurrent.ConcurrentHashMap.newKeySet();

    /** Name and size as the app that holds the file says: {name, size}. */
    static String[] about(Context c, Uri u) {
        String n = null, s = null; try (Cursor q = c.getContentResolver().query(u, new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE}, null, null, null)) { if (q != null && q.moveToFirst()) { n = q.getString(0); s = q.isNull(1) ? null : q.getString(1); } } catch (RuntimeException e) { /* that app tells nothing */ }
        if (n == null || n.trim().isEmpty()) { String t = android.webkit.MimeTypeMap.getSingleton().getExtensionFromMimeType(c.getContentResolver().getType(u)); n = "from-phone" + (t == null ? "" : "." + t); } return new String[]{n, s == null || !s.matches("\\d+") || s.equals("0") ? "" : s};
    }
    static String size(String s) { if (s.isEmpty()) return ""; double b = Double.parseDouble(s); return b < 1048576 ? Math.max(1, Math.round(b / 1024)) + " KB" : String.format(java.util.Locale.ROOT, "%.1f MB", b / 1048576); }

    /** Not on the UI thread. The PC's answer, or why it did not work. */
    static JSONObject send(Context c, Uri u, String name, See see) {
        if (!Net.known()) return Net.no("Connect your PC first: LINK."); if (!Net.safe()) return Net.no("Files go over the encrypted address only. Connect this phone with the code on your PC.");
        JSONObject may = Net.ask("GET", "/api/mobile", null, null); if (!may.optBoolean("ok")) return may; if (!may.optBoolean("hands")) return Net.no("This phone may see and ask. To send files it needs FULL CONTROL: ask for it under LINK."); File tmp = null; JSONObject early = null;
        try {
            long size = -1; try (android.content.res.AssetFileDescriptor f = c.getContentResolver().openAssetFileDescriptor(u, "r")) { if (f != null) size = f.getLength(); } catch (IOException | RuntimeException e) { /* it only gives a stream */ }
            InputStream in; if (size < 0) {                                       // length unknown: a copy first, so that the PC knows when it is complete
                tmp = File.createTempFile("send", ".tmp", c.getCacheDir()); try (InputStream a = c.getContentResolver().openInputStream(u); OutputStream o = new FileOutputStream(tmp)) { if (a == null) return Net.no("That file can't be read."); byte[] b = new byte[65536]; long n = 0; for (int k; (k = a.read(b)) > 0; ) { o.write(b, 0, k); n += k; if (n > MOST) return Net.no("A file may have at most 100 MB."); if (!see.at(-1)) return Net.no("Stopped."); } }
                size = tmp.length(); in = new FileInputStream(tmp);
            } else in = c.getContentResolver().openInputStream(u);
            if (in == null) return Net.no("That file can't be read."); if (size == 0) { in.close(); return Net.no("That file is empty."); } if (size > MOST) { in.close(); return Net.no("A file may have at most 100 MB."); }
            HttpURLConnection h = (HttpURLConnection) new URL(Net.base() + "/api/tray/file").openConnection();
            try {
                h.setInstanceFollowRedirects(false); h.setConnectTimeout(8000); h.setReadTimeout(60000); h.setRequestMethod("POST"); h.setDoOutput(true); h.setFixedLengthStreamingMode(size); h.setRequestProperty("Cookie", Net.cookies()); h.setRequestProperty("User-Agent", "BUCS Android"); h.setRequestProperty("Content-Type", "application/octet-stream"); h.setRequestProperty("X-To", "pc"); h.setRequestProperty("X-Name", URLEncoder.encode(name, "UTF-8").replace("+", "%20"));
                try (InputStream a = in; OutputStream o = h.getOutputStream()) { byte[] b = new byte[65536]; long n = 0; int last = -1; for (int k; n < size && (k = a.read(b, 0, (int) Math.min(b.length, size - n))) > 0; ) { o.write(b, 0, k); n += k; int p = (int) (100 * n / size); if (p != last) { last = p; if (!see.at(p)) return early = Net.no("Stopped."); } } if (n < size) return early = Net.no("The file ended too early. Try again."); }      // closing the unfinished stream throws: what was said here counts
                int code = h.getResponseCode(); if (code == 404) return Net.no("BUCS on your PC is older than 10.8. Update it there first."); String t = new String(Net.drain(code < 400 ? h.getInputStream() : h.getErrorStream()), StandardCharsets.UTF_8); JSONObject d = new JSONObject(t); if (code >= 400) d.put("ok", false); return d;
            } finally { h.disconnect(); }
        } catch (JSONException e) { return Net.no("The PC answered, but not as BUCS does."); } catch (RuntimeException e) { return Net.no(e instanceof SecurityException ? "The other app does not let BUCS read that file." : "That file can't be read."); } catch (IOException e) { return early != null ? early : Net.no("The connection to your PC broke off. Nothing is left there; try again."); } finally { if (tmp != null && !tmp.delete()) tmp.deleteOnExit(); }
    }

    /** One file from the PC into this phone's Downloads. A sentence for the person. Not on the UI thread. */
    static String take(Context c, String id) {
        if (Build.VERSION.SDK_INT < 29) return "Saving files from the PC needs Android 10 or newer."; if (!id.matches("[0-9a-f]{16}")) return "That is not a file."; JSONObject l = Net.ask("GET", "/api/tray", null, null), x = null; JSONArray a = l.optJSONArray("items"); for (int i = 0; a != null && i < a.length(); i++) if (id.equals(a.optJSONObject(i).optString("id"))) x = a.optJSONObject(i);
        if (x == null) return l.optBoolean("ok") ? "It is no longer there." : l.optString("error"); ContentResolver r = c.getContentResolver(); ContentValues v = new ContentValues(); v.put(MediaStore.MediaColumns.DISPLAY_NAME, x.optString("name")); v.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/BUCS"); v.put(MediaStore.MediaColumns.IS_PENDING, 1); Uri u = null; boolean good = false; HttpURLConnection h = null;
        try {
            u = r.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v); if (u == null) return "The phone gave no place for it."; h = (HttpURLConnection) new URL(Net.base() + "/api/tray/" + id + "/file").openConnection(); h.setInstanceFollowRedirects(false); h.setConnectTimeout(8000); h.setReadTimeout(60000); h.setRequestProperty("Cookie", Net.cookies()); h.setRequestProperty("Accept-Encoding", "identity"); if (h.getResponseCode() != 200) return "It is no longer there.";
            MessageDigest m = MessageDigest.getInstance("SHA-256"); long n = 0, size = x.optLong("size"); try (InputStream in = h.getInputStream(); OutputStream o = r.openOutputStream(u)) { if (o == null) return "The phone gave no place for it."; byte[] b = new byte[65536]; for (int k; (k = in.read(b)) > 0; ) { n += k; if (n > size) break; m.update(b, 0, k); o.write(b, 0, k); } }
            StringBuilder s = new StringBuilder(); for (byte b : m.digest()) s.append(String.format("%02x", b)); if (n != size || !s.toString().equals(x.optString("sha256"))) return "What came was not complete, so it was deleted. Try again.";
            v.clear(); v.put(MediaStore.MediaColumns.IS_PENDING, 0); r.update(u, v, null, null); good = true; Net.ask("POST", "/api/tray/" + id + "/drop", "{}".getBytes(StandardCharsets.UTF_8), "application/json"); return "It is in this phone's Downloads, folder BUCS.";
        } catch (IOException | NoSuchAlgorithmException | RuntimeException e) { return "The connection broke off. Try again."; } finally { if (h != null) h.disconnect(); if (u != null && !good) r.delete(u, null, null); }
    }

    /** The PC sent something: a notification, without its content. The line says it again for the same thing, for example after a reconnect: told once. */
    static void look(Context c) {
        Net.get("/api/tray", d -> { JSONArray a = d.optJSONArray("items"); if (a == null || a.length() == 0) { c.getSystemService(NotificationManager.class).cancel(NOTE); return; } JSONObject x = a.optJSONObject(0); long ts = (long) (x.optDouble("ts", 0) * 1000); if (ts <= Net.P.getLong("tray_ts", 0)) return; Net.P.edit().putLong("tray_ts", ts).apply();
            NotificationManager m = c.getSystemService(NotificationManager.class); m.createNotificationChannel(new NotificationChannel("tray", "Sent from your PC", NotificationManager.IMPORTANCE_HIGH)); String k = x.optString("kind");
            PendingIntent f = PendingIntent.getActivity(c, 13, new Intent(c, Main.class).setAction("app.bucs.SECTION").putExtra("key", "together").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP), PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
            m.notify(NOTE, new Notification.Builder(c, "tray").setSmallIcon(R.drawable.mark).setColor(Ui.CYAN).setContentTitle(x.optString("from") + " sent you " + (k.equals("page") ? "a page" : k.equals("file") ? "a file" : k.equals("section") ? "a section" : "a text")).setContentText("Tap to see it.").setVisibility(Notification.VISIBILITY_PRIVATE).setContentIntent(f).setAutoCancel(true).build()); });
    }
}
