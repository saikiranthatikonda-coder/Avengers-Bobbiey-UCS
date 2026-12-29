package app.bucs;

import android.app.*;
import android.content.*;
import android.content.pm.ServiceInfo;
import android.os.*;
import org.json.JSONObject;

/** STAY CONNECTED: keeps the line to the PC while the app is closed, tells you about alerts, and lets you answer what waits for your yes.
    Only when the operator switched it on; Android shows its notification all the time. */
public final class Stay extends Service implements Net.Hears {
    private static final String LINE = "line", NEWS = "news"; private String asked = "";
    static void set(Context c, boolean on) { Net.P.edit().putBoolean("stay", on).apply(); if (on) wake(c); else c.stopService(new Intent(c, Stay.class)); }
    /** Runs whenever the switch is on: after opening the app, a restart of the phone, an update of the app. */
    static void wake(Context c) { if (!Net.stay()) return; try { c.startForegroundService(new Intent(c, Stay.class)); } catch (IllegalStateException | SecurityException e) { /* Android does not allow it now; the app starts it when it is opened */ } }
    public static final class Boot extends BroadcastReceiver { @Override public void onReceive(Context c, Intent i) { String a = String.valueOf(i.getAction()); if (a.equals(Intent.ACTION_BOOT_COMPLETED) || a.equals(Intent.ACTION_MY_PACKAGE_REPLACED)) { wake(c); Side.wake(c); } } }
    @Override public IBinder onBind(Intent i) { return null; }
    @Override public void onCreate() {
        super.onCreate(); NotificationManager m = getSystemService(NotificationManager.class); m.createNotificationChannel(new NotificationChannel(LINE, "Connection", NotificationManager.IMPORTANCE_LOW)); m.createNotificationChannel(new NotificationChannel(NEWS, "Alerts and approvals", NotificationManager.IMPORTANCE_HIGH)); Net.EARS.add(this); me = this;
    }
    @Override public int onStartCommand(Intent i, int f, int id) {
        String a = i == null ? null : i.getAction();
        try { if (Build.VERSION.SDK_INT >= 34) startForeground(1, line(), ServiceInfo.FOREGROUND_SERVICE_TYPE_REMOTE_MESSAGING); else startForeground(1, line()); }
        catch (IllegalStateException | SecurityException e) { stopSelf(); return START_NOT_STICKY; }
        if ("found".equals(a)) Card.found();
        if (!Net.stay()) { stopSelf(); return START_NOT_STICKY; }
        if ("yes".equals(a) && getSystemService(KeyguardManager.class).isDeviceLocked()) news(3, "Unlock the phone first", "Then press YES again. The question is still open.", null);
        else if ("yes".equals(a) || "no".equals(a)) { getSystemService(NotificationManager.class).cancel(2); Net.post("/api/sidekick/decide", Net.obj("id", i.getStringExtra("id"), "yes", "yes".equals(a), "text", ""), d -> { asked = ""; if (!d.optBoolean("ok")) news(3, "Not done", d.optString("error", "It was not waiting any more."), null); }); }
        if ("stop".equals(a)) Net.post("/api/connection/stop", Net.obj(), d -> news(3, d.optBoolean("ok") ? "Stopped" : "Not stopped", d.optBoolean("ok") ? "Everything that ran on your PC has ended." : d.optString("error"), null));
        Net.link(); return START_STICKY;
    }
    private PendingIntent open() { return PendingIntent.getActivity(this, 5, new Intent(this, Main.class), PendingIntent.FLAG_IMMUTABLE); }
    private PendingIntent self(String a, String id, int n) { return PendingIntent.getService(this, n, new Intent(this, Stay.class).setAction(a).putExtra("id", id), PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT); }
    private Notification line() { return new Notification.Builder(this, LINE).setSmallIcon(R.drawable.mark).setContentTitle(Net.live ? "Connected to your PC" : "Your PC does not answer; BUCS keeps trying").setContentIntent(open()).setOngoing(true).setColor(Ui.CYAN).addAction(new Notification.Action.Builder(null, "STOP EVERYTHING", self("stop", "", 6)).build()).build(); }
    private void news(int n, String title, String text, JSONObject need) {
        Notification.Builder b = new Notification.Builder(this, NEWS).setSmallIcon(R.drawable.mark).setContentTitle(title).setContentText(text).setStyle(new Notification.BigTextStyle().bigText(text)).setContentIntent(open()).setAutoCancel(true).setColor(Ui.CYAN).setVisibility(Notification.VISIBILITY_PRIVATE);
        if (need != null && !need.optString("kind").equals("question")) { Notification.Action.Builder y = new Notification.Action.Builder(null, "YES", self("yes", need.optString("id"), 7)); if (Build.VERSION.SDK_INT >= 31) y.setAuthenticationRequired(true); b.addAction(y.build()).addAction(new Notification.Action.Builder(null, "NO", self("no", need.optString("id"), 8)).build()); }      // YES only on an unlocked phone
        getSystemService(NotificationManager.class).notify(n, b.build());
    }
    @Override public void hear(JSONObject m) {
        String t = m.optString("type");
        if (t.equals("out")) { news(3, "Connect again", "Your PC does not know this phone any more. Scan its code again: BUCS, LINK.", null); stopSelf(); return; }
        if (t.equals("line") && m.optBoolean("on")) { up = SystemClock.elapsedRealtime(); first = Net.P.getLong("alert_ts", 0) == 0; } if (t.equals("line")) getSystemService(NotificationManager.class).notify(1, line());
        if (t.equals("alert") && fresh(m) && m.optString("severity").matches("critical|high|warning") && App.seen == 0) news(3, m.optString("title"), m.optString("detail"), null);
        if (t.matches("talk|computeruse|hyperdrive|agentos") && App.seen == 0) { Net.UI.removeCallbacks(look); Net.UI.postDelayed(look, 400); }
    }
    /** Every new line begins with the PC's last thirty messages. What was told once is not told again: the PC's own clock decides. */
    private long up; private boolean first;
    private static Stay me;
    /** SIDEKICK is gone from the screen: what waits for a yes must be told by a notification again. */
    static void check() { if (me != null) { Net.UI.removeCallbacks(me.look); Net.UI.postDelayed(me.look, 400); } }
    private boolean fresh(JSONObject m) { long ts = (long) (m.optDouble("ts", 0) * 1000), had = Net.P.getLong("alert_ts", 0); if (ts <= had) return false; Net.P.edit().putLong("alert_ts", ts).apply(); return !first || SystemClock.elapsedRealtime() - up > 4000; }
    private final Runnable look = () -> Net.get("/api/mobile", me -> { if (me.optBoolean("hands")) Net.get("/api/connection", d -> { JSONObject w = d.optJSONObject("waiting"); if (w == null) { getSystemService(NotificationManager.class).cancel(2); asked = ""; } else if (!asked.equals(w.optString("id")) && !Side.visible()) { asked = w.optString("id"); news(2, "Needs your yes", w.optString("text"), w); } }); });
    @Override public void onDestroy() { me = null; Net.EARS.remove(this); Net.UI.removeCallbacks(look); getSystemService(NotificationManager.class).cancel(2); if (!App.wanted()) Net.cut(); super.onDestroy(); }
}
