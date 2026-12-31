package app.bucs;

import android.Manifest;
import android.app.SearchManager;
import android.content.*;
import android.content.pm.*;
import android.database.Cursor;
import android.hardware.camera2.*;
import android.media.*;
import android.net.Uri;
import android.os.Build;
import android.provider.*;
import android.text.format.DateFormat;
import java.io.IOException;
import java.util.*;
import org.json.*;

/** Orders to the phone itself: small, quick, without the PC and without an AI. The text of an order comes from the person holding the phone only.
    A call or a message is prepared, never sent: the person presses the last button. */
final class Orders {
    /** What an order became: a sentence to say, or null when it is not an order for the phone. */
    static final class Did { final String say; String perm, open; boolean none; Did(String say) { this.say = say; } Did perm(String p) { perm = p; return this; } Did open(String s) { open = s; return this; } }
    /** pc = a PC is connected: then only what clearly means the phone is done here. Runs off the UI thread. */
    static Did run(Context c, String text, boolean pc) {
        String[] w = Words.read(text, pc); if (w == null) return null;
        try {
            switch (w[0]) {
                case "torch": return torch(w[1].equals("on"));
                case "ring": return ring();
                case "timers": return start(c, new Intent(AlarmClock.ACTION_SHOW_TIMERS), "Here are your timers.", "This phone has no clock app that shows timers.");
                case "alarms": return start(c, new Intent(AlarmClock.ACTION_SHOW_ALARMS), "Here are your alarms.", "This phone has no clock app that shows alarms.");
                case "timer": { int n = Integer.parseInt(w[1]); if (n > 86400) return new Did("A timer runs for at most 24 hours."); return start(c, new Intent(AlarmClock.ACTION_SET_TIMER).putExtra(AlarmClock.EXTRA_LENGTH, n).putExtra(AlarmClock.EXTRA_SKIP_UI, true), "The timer runs: " + span(n) + ".", "This phone has no clock app that takes timers."); }
                case "alarm in": { int n = Integer.parseInt(w[1]); if (n < 60 || n > 86000) return new Did("An alarm can be set for the next 24 hours. For seconds, use a timer."); Calendar t = Calendar.getInstance(); t.add(Calendar.SECOND, n + 30); return alarm(c, t.get(Calendar.HOUR_OF_DAY), t.get(Calendar.MINUTE), true); }
                case "alarm": { int h = Integer.parseInt(w[1]), min = Integer.parseInt(w[2]); Calendar t = Calendar.getInstance(); boolean ahead = h * 60 + min > t.get(Calendar.HOUR_OF_DAY) * 60 + t.get(Calendar.MINUTE); return alarm(c, h, min, w[3].isEmpty() || w[3].equals("tomorrow") && !ahead || w[3].equals("today") && ahead); }      // the clock app takes no date: it rings at the next h:min
                case "go": return start(c, new Intent(Intent.ACTION_VIEW, Uri.parse("geo:0,0?q=" + Uri.encode(w[1]))), "Here is the way to " + w[1] + ".", "No map app is installed.");
                case "call": return call(c, w[1]);
                case "text": return text(c, w[1]);
                case "camera": return start(c, new Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA), "The camera is open.", "No camera app is installed.");
                case "settings": { String k = w[1], a = k.equals("wifi") ? Settings.ACTION_WIFI_SETTINGS : k.equals("bluetooth") ? Settings.ACTION_BLUETOOTH_SETTINGS : k.equals("battery") ? Intent.ACTION_POWER_USAGE_SUMMARY : k.equals("display") ? Settings.ACTION_DISPLAY_SETTINGS : k.equals("sound") ? Settings.ACTION_SOUND_SETTINGS : k.equals("location") ? Settings.ACTION_LOCATION_SOURCE_SETTINGS : Settings.ACTION_SETTINGS; return start(c, new Intent(a), "Here are the settings.", "This phone does not show them."); }
                case "volume": return volume(w[1]);
                case "app": return app(c, w[1], pc);
                case "note": return new Did(noted(w[1]));
                case "unnote": return new Did(Here.unnote(0) ? "The newest note is gone." : "There is no note.");
                case "battery": return new Did("The phone's battery is at " + Here.battery() + " percent" + (Here.charging() ? " and charging." : "."));
                case "time": return new Did("It is " + DateFormat.getTimeFormat(c).format(new Date()) + ".");
                case "date": return new Did("Today is " + new java.text.SimpleDateFormat("EEEE, d MMMM", Locale.ENGLISH).format(new Date()) + ".");
                case "weather": { JSONObject d = Here.forecast(), n = d.getJSONObject("current"), y = d.getJSONObject("daily"); int k = Integer.parseInt(w[1]); String rest = "up to " + Math.round(y.getJSONArray("temperature_2m_max").getDouble(k)) + " degrees" + (y.getJSONArray("precipitation_probability_max").optInt(k, -1) < 0 ? "." : ", with a rain chance of " + y.getJSONArray("precipitation_probability_max").optInt(k) + " percent.") + (d.getString("age").isEmpty() ? "" : " I read that forecast " + d.getString("age") + ".") + Here.aged(); return new Did(k == 1 ? "Tomorrow here: " + rest : "It is " + Math.round(n.getDouble("temperature_2m")) + " degrees. " + (d.getBoolean("rest") ? "The rest of today " : "Today ") + rest).open("p_weather"); }
                case "agenda": { JSONArray a = Here.events(2); return new Did(a.length() == 0 ? "Nothing in this phone's calendar for the next two days." : "Next: " + a.getJSONObject(0).getString("title") + ", " + a.getJSONObject(0).getString("tag") + (a.length() > 1 ? ". Then " + a.getJSONObject(1).getString("title") + ", " + a.getJSONObject(1).getString("tag") : "") + ".").open("p_agenda"); }
                case "news": { JSONArray a = w[1].isEmpty() ? Here.read("p_news").getJSONArray("blocks").getJSONObject(0).getJSONArray("items") : Here.about(w[1]); StringBuilder b = new StringBuilder(); for (int i = 0; i < Math.min(3, a.length()); i++) b.append(i + 1).append(". ").append(a.getJSONObject(i).getString("title")).append(".\n"); Did d = new Did(b.length() == 0 ? "No headlines came in." : b.toString().trim()); return w[1].isEmpty() ? d.open("p_news") : d; }
                case "quakes": { JSONArray r = Here.read("p_quakes").getJSONArray("blocks").getJSONObject(1).getJSONArray("items"); return r.length() == 0 ? new Did("No earthquake above magnitude 2.5 in the last 24 hours.") : new Did("The strongest of the last 24 hours: " + r.getJSONObject(0).getString("title").replace(" · ", ", ") + ".").open("p_quakes"); }
                case "where": { double[] p = Here.place(); return start(c, new Intent(Intent.ACTION_VIEW, Uri.parse(String.format(Locale.ROOT, "geo:%.2f,%.2f?z=14", p[0], p[1]))), Here.aged().isEmpty() ? "You are about here." : "Your last known place." + Here.aged(), "No map app is installed."); }
                case "search": return start(c, new Intent(Intent.ACTION_WEB_SEARCH).putExtra(SearchManager.QUERY, w[1]), "Searching for " + w[1] + ".", "No browser is installed.");
                default: return null;
            }
        } catch (Here.Missing e) { return new Did(e.getMessage()).perm(e.perm); } catch (IOException | JSONException e) { return new Did("That needs the internet, and the source does not answer right now."); }
    }
    private static Did none(String s) { Did d = new Did(s); d.none = true; return d; }
    static String noted(String s) { return Here.note(s) ? "Noted on this phone." : Here.noteList().length() >= Here.FULL ? "Not saved: " + Here.FULL + " notes are the limit. Delete one first." : "The note was not saved."; }
    private static String span(int n) { int h = n / 3600, m = n % 3600 / 60, s = n % 60; List<String> l = new ArrayList<>(); if (h > 0) l.add(h + (h == 1 ? " hour" : " hours")); if (m > 0) l.add(m + (m == 1 ? " minute" : " minutes")); if (s > 0) l.add(s + (s == 1 ? " second" : " seconds")); return String.join(" ", l); }
    private static Did alarm(Context c, int h, int min, boolean sure) {
        return start(c, new Intent(AlarmClock.ACTION_SET_ALARM).putExtra(AlarmClock.EXTRA_HOUR, h).putExtra(AlarmClock.EXTRA_MINUTES, min).putExtra(AlarmClock.EXTRA_SKIP_UI, sure), String.format(Locale.ROOT, sure ? "The alarm is set for %d:%02d." : "Here is %d:%02d. Choose the day in the clock.", h, min), "This phone has no clock app that takes alarms.");
    }
    private static Did text(Context c, String rest) {
        java.util.regex.Matcher num = java.util.regex.Pattern.compile("^(?:to )?(\\+?\\d[\\d ()-]*\\d)[:,]?(?: +(?:(?:that|saying)[:,]? +)?(\\D.*))?$", java.util.regex.Pattern.CASE_INSENSITIVE).matcher(rest);
        if (num.matches()) { String d = num.group(1).replaceAll("[ ()-]", ""); if (d.replace("+", "").length() < 3 || d.length() > 16) return new Did("That is no phone number."); return num.group(2) == null ? new Did("What shall the message say?") : start(c, new Intent(Intent.ACTION_SENDTO, Uri.fromParts("smsto", d, null)).putExtra("sms_body", num.group(2)), "The message is ready. You press send.", "No message app is installed."); }
        if (!Here.may(Manifest.permission.READ_CONTACTS)) return new Did("To find a name BUCS needs to read this phone's contacts. They stay on the phone.").perm(Manifest.permission.READ_CONTACTS);
        String last = "", t = rest; for (int k = 0; k < 3; k++) {                                          // "my wife I am late": first as said, then without the little word
            for (String[] x : Words.split(t)) { if (last.isEmpty()) last = x[0]; String[] n = find(x[0]); if (n != null) return start(c, new Intent(Intent.ACTION_SENDTO, Uri.fromParts("smsto", n[1], null)).putExtra("sms_body", x[1]), "The message to " + n[0] + " is ready. You press send.", "No message app is installed."); else last = x[0]; }
            String u = t.replaceFirst("(?i)^(?:to|my|the) ", ""); if (u.equals(t)) break; t = u;
        }
        return new Did(last.isEmpty() ? "What shall the message say? Try: text Mum I am late." : "I don't find " + last + " in this phone's contacts.");
    }
    private static Did start(Context c, Intent i, String ok, String no) { i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK); try { c.startActivity(i); return new Did(ok); } catch (ActivityNotFoundException | SecurityException e) { return new Did(no); } }

    private static Did torch(boolean on) {
        CameraManager m = App.me.getSystemService(CameraManager.class);
        try { for (String id : m.getCameraIdList()) if (Boolean.TRUE.equals(m.getCameraCharacteristics(id).get(CameraCharacteristics.FLASH_INFO_AVAILABLE))) { m.setTorchMode(id, on); return new Did(on ? "The torch is on." : "The torch is off."); } return new Did("This phone has no torch."); }
        catch (CameraAccessException | IllegalArgumentException e) { return new Did("The torch is in use by another app."); }
    }
    private static Ringtone bell; private static int was; private static final Runnable still = Orders::quiet;
    static synchronized void quiet() { Net.UI.removeCallbacks(still); if (bell == null) return; bell.stop(); bell = null; try { App.me.getSystemService(AudioManager.class).setStreamVolume(AudioManager.STREAM_ALARM, was, 0); } catch (SecurityException e) { /* Do Not Disturb came on meanwhile: the volume stays */ } }
    /** The alarm sound at full volume. null = it rings; otherwise why not. */
    static synchronized String bell(int ms) {
        AudioManager a = App.me.getSystemService(AudioManager.class); Net.UI.removeCallbacks(still);
        try {
            if (bell == null) {                                                                    // pressed twice: the volume of before is known already
                Ringtone r = RingtoneManager.getRingtone(App.me, RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM)); if (r == null) return "This phone has no alarm sound.";
                was = a.getStreamVolume(AudioManager.STREAM_ALARM); r.setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).build()); if (Build.VERSION.SDK_INT >= 28) r.setLooping(true); a.setStreamVolume(AudioManager.STREAM_ALARM, a.getStreamMaxVolume(AudioManager.STREAM_ALARM), 0); r.play(); bell = r;
            }
        } catch (SecurityException e) { return "The phone is in Do Not Disturb, so it stays quiet."; }
        Net.UI.postDelayed(still, ms); return null;
    }
    private static Did ring() { String no = bell(12000); return new Did(no == null ? "Ringing for 12 seconds." : no); }
    private static Did volume(String w) {
        AudioManager a = App.me.getSystemService(AudioManager.class); int s = AudioManager.STREAM_MUSIC;
        try { int how = w.equals("mute") ? AudioManager.ADJUST_MUTE : w.equals("unmute") ? AudioManager.ADJUST_UNMUTE : w.equals("up") ? AudioManager.ADJUST_RAISE : AudioManager.ADJUST_LOWER; a.adjustStreamVolume(s, how, AudioManager.FLAG_SHOW_UI); if (!w.endsWith("mute")) a.adjustStreamVolume(s, how, 0); }
        catch (SecurityException e) { return new Did("The phone is in Do Not Disturb, so its sound stays as it is."); }
        return new Did(w.equals("mute") ? "Music and videos are muted. Calls still ring." : "The volume is at " + Math.round(100f * a.getStreamVolume(s) / a.getStreamMaxVolume(s)) + " percent.");
    }
    private static Did app(Context c, String name, boolean pc) {
        PackageManager p = App.me.getPackageManager(); String w = name.toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9]", ""); if (w.length() < 2) return null; ResolveInfo best = null; int score = 0;
        for (ResolveInfo r : p.queryIntentActivities(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)) { String l = r.loadLabel(p).toString().toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9]", ""); int k = l.equals(w) ? 3 : l.startsWith(w) || w.startsWith(l) && l.length() > 3 ? 2 : l.contains(w) && w.length() > 3 ? 1 : 0; if (k > score) { score = k; best = r; } }
        if (best == null) return pc ? null : none("I don't find an app called " + name + " on this phone.");
        return start(c, new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER).setClassName(best.activityInfo.packageName, best.activityInfo.name), "Here is " + best.loadLabel(p) + ".", "That app does not open.");
    }
    private static Did call(Context c, String who) {
        if (who.replaceAll("[ ()+\\-]", "").matches("\\d{3,15}")) return start(c, new Intent(Intent.ACTION_DIAL, Uri.fromParts("tel", who, null)), "The number is ready. You press call.", "This device can't make calls.");
        if (!Here.may(Manifest.permission.READ_CONTACTS)) return new Did("To find " + who + " BUCS needs to read this phone's contacts. They stay on the phone.").perm(Manifest.permission.READ_CONTACTS);
        String[] n = find(who); if (n == null) n = find(who.replaceFirst("(?i)^(?:my|the) ", "")); return n == null ? new Did("I don't find " + who + " in this phone's contacts.") : start(c, new Intent(Intent.ACTION_DIAL, Uri.fromParts("tel", n[1], null)), n[0] + " is ready. You press call.", "This device can't make calls.");
    }
    /** A name in the contacts → {name, number}: the whole name, then one of its names, then the beginning of one. "my" alone is nobody. */
    private static String[] find(String who) {
        String w = who.trim().toLowerCase(Locale.ROOT); if (w.isEmpty() || w.matches("to|my|the|an?") || !Here.may(Manifest.permission.READ_CONTACTS)) return null; String[] best = null; int score = 0;
        try (Cursor q = App.me.getContentResolver().query(Uri.withAppendedPath(ContactsContract.CommonDataKinds.Phone.CONTENT_FILTER_URI, Uri.encode(who.trim())), new String[]{ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME, ContactsContract.CommonDataKinds.Phone.NUMBER}, null, null, null)) {
            while (q != null && q.moveToNext()) {
                String n = String.valueOf(q.getString(0)), l = n.toLowerCase(Locale.ROOT); if (q.getString(1) == null) continue; int k = l.equals(w) ? 3 : (" " + l + " ").contains(" " + w + " ") ? 2 : w.length() > 2 && (" " + l).contains(" " + w) ? 1 : 0;
                if (k > score) { score = k; best = new String[]{n, q.getString(1)}; }
            }
        }
        return best;
    }
}
