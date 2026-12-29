package app.bucs;

import android.app.*;
import android.content.*;
import android.os.*;
import org.json.JSONObject;

/** This phone as the PC sees it: battery and network while the line is up, and ringing when the PC asks for it.
    The live line only says that a ring is wanted; whether it still is, this phone asks itself. So an old message never makes a sound. */
final class Card implements Net.Hears {
    private static final Card ME = new Card(); private static final String RING = "ring"; private String id = ""; private int level = -1, now, done; private boolean plugged, listening; private long told;
    static void start() { Net.EARS.add(ME); }
    static boolean may() { return Net.P.getBoolean("ringme", true); }
    static void tell() { if (Net.live) ME.beat(); }
    static boolean rings() { return ME.now > 0; }

    private final BroadcastReceiver power = new BroadcastReceiver() { @Override public void onReceive(Context c, Intent i) { int b = Here.battery(); boolean on = Here.charging(); if (Net.live && (on != plugged || Math.abs(b - level) >= 3 && SystemClock.elapsedRealtime() - told > 60000)) beat(); } };
    private void beat() {
        level = Here.battery(); plugged = Here.charging(); told = SystemClock.elapsedRealtime(); if (Net.P.getString("bucs_phone", "").isEmpty()) return;      // signed in with the password only: the PC has no card for it
        String v; try { v = App.me.getPackageManager().getPackageInfo(App.me.getPackageName(), 0).versionName; } catch (android.content.pm.PackageManager.NameNotFoundException e) { v = ""; }
        boolean figures = Net.P.getBoolean("tellmem", true); Net.post("/api/mobile/beat", Net.obj("battery", Math.max(0, level), "charging", plugged, "net", Here.net(), "ring", may(), "app", v, "storage", figures ? Here.used(true) : JSONObject.NULL, "mem", figures ? Here.used(false) : JSONObject.NULL), d -> { if (d.optBoolean("ok")) { boolean first = id.isEmpty(); id = d.optString("id"); if (first) Tray.look(App.me); } });
    }
    @Override public void hear(JSONObject m) {
        String t = m.optString("type");
        if (t.equals("line")) { boolean on = m.optBoolean("on"); if (on) beat(); if (on != listening) { listening = on; if (on) App.me.registerReceiver(power, new IntentFilter(Intent.ACTION_BATTERY_CHANGED)); else App.me.unregisterReceiver(power); } }
        if (t.equals("tray") && !id.isEmpty() && id.equals(m.optString("to"))) Tray.look(App.me);
        if (t.equals("ring") && !id.isEmpty() && id.equals(m.optString("to"))) { int n = m.optInt("n"); if (n == 0) { quiet(); return; } if (n <= done || !may()) return; Net.get("/api/mobile", d -> { JSONObject p = d.optJSONObject("phone"); if (p != null && p.optInt("ring") == n && n > done) ring(n); }); }
    }
    private void ring(int n) {
        done = n; String no = Orders.bell(30000); say(n, no == null ? "ringing" : "blocked"); if (no != null) return; now = n; Net.UI.postDelayed(over, 30000); Net.tell(Net.obj("type", "ringing", "on", true));
        NotificationManager m = App.me.getSystemService(NotificationManager.class); m.createNotificationChannel(new NotificationChannel(RING, "Find my phone", NotificationManager.IMPORTANCE_HIGH));
        PendingIntent f = PendingIntent.getService(App.me, 9, new Intent(App.me, Stay.class).setAction("found"), PendingIntent.FLAG_IMMUTABLE);
        m.notify(4, new Notification.Builder(App.me, RING).setSmallIcon(R.drawable.mark).setContentTitle("Your PC is looking for this phone").setContentText("Press I FOUND IT and it is quiet.").setColor(Ui.CYAN).setVisibility(Notification.VISIBILITY_PUBLIC).setTimeoutAfter(32000).setContentIntent(f).setAutoCancel(true).addAction(new Notification.Action.Builder(null, "I FOUND IT", f).build()).build());
        Vibrator v = App.me.getSystemService(Vibrator.class); if (v != null && v.hasVibrator()) v.vibrate(VibrationEffect.createWaveform(new long[]{0, 600, 400}, 0), new android.media.AudioAttributes.Builder().setUsage(android.media.AudioAttributes.USAGE_ALARM).build());
    }
    private final Runnable over = this::quiet;
    private void quiet() { if (now == 0) return; now = 0; Net.UI.removeCallbacks(over); Orders.quiet(); Vibrator v = App.me.getSystemService(Vibrator.class); if (v != null) v.cancel(); App.me.getSystemService(NotificationManager.class).cancel(4); Net.tell(Net.obj("type", "ringing", "on", false)); }
    static void found() { int n = ME.now; if (n == 0) return; ME.quiet(); ME.say(n, "found"); }
    private void say(int n, String s) { Net.post("/api/mobile/ringing", Net.obj("n", n, "state", s), d -> { }); }
}
