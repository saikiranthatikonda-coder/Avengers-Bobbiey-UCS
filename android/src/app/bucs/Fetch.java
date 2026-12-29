package app.bucs;

import android.app.*;
import android.app.job.*;
import android.content.*;
import android.content.pm.ServiceInfo;
import android.net.ConnectivityManager;
import android.os.*;
import java.util.*;

/** The download of a model, started by a press. It goes on when the app is closed: as a data transfer job on Android 14 and newer, else as a service with a notification.
    Phones by Xiaomi end such jobs after a few seconds, so they get the service too. The state is on the disk at every moment (Pull.java). */
final class Fetch {
    static Models.M now; static long done; static boolean checking; static String no = ""; private static volatile String rest = ""; private static volatile boolean halt; private static volatile int round; private static final Object ONE = new Object();      // UI thread, except halt
    private static final String WAY = "models"; private static final int NOTE = 11, JOB = 21;
    static boolean mobile() { return Net.P.getBoolean("ai_mobile", false); }
    static boolean metered() { return App.me.getSystemService(ConnectivityManager.class).isActiveNetworkMetered(); }

    static void start(Context c, Models.M m) {
        if (now != null) return; no = ""; long need = m.bytes - Brain.part(m) + 400_000_000L, free = App.me.getNoBackupFilesDir().getUsableSpace();
        if (free < need) { no = String.format(Locale.ROOT, "The phone has %.1f GB free, but %.1f GB are needed.", free / 1e9, need / 1e9); Brain.changed(); return; }
        App.me.getSystemService(NotificationManager.class).createNotificationChannel(new NotificationChannel(WAY, "AI model download", NotificationManager.IMPORTANCE_LOW)); halt = false; now = m; done = Brain.part(m); checking = false; Brain.changed();
        if (Build.VERSION.SDK_INT >= 34 && !"xiaomi".equalsIgnoreCase(Build.MANUFACTURER)) {
            PersistableBundle b = new PersistableBundle(); b.putString("id", m.id); JobInfo.Builder j = new JobInfo.Builder(JOB, new ComponentName(c, Job.class)).setUserInitiated(true).setRequiredNetworkType(mobile() ? JobInfo.NETWORK_TYPE_ANY : JobInfo.NETWORK_TYPE_UNMETERED).setEstimatedNetworkBytes(m.bytes - done, 1_000_000).setExtras(b);
            try { if (App.me.getSystemService(JobScheduler.class).schedule(j.build()) == JobScheduler.RESULT_SUCCESS) return; } catch (RuntimeException e) { android.util.Log.w("bucs-ai", e); }
        }
        try { c.startForegroundService(new Intent(c, Keep.class).putExtra("id", m.id)); } catch (IllegalStateException | SecurityException e) { over("Android does not allow the download right now. Open the app and try again."); }
    }
    static void stop() { halt = true; if (Build.VERSION.SDK_INT >= 34) App.me.getSystemService(JobScheduler.class).cancel(JOB); round++; over(""); }
    /** Its file is deleted: a job that waits to go on must not bring it back. */
    static void forget(Models.M m) { JobScheduler s = App.me.getSystemService(JobScheduler.class); JobInfo j = s.getPendingJob(JOB); if (j != null && m.id.equals(j.getExtras().getString("id"))) s.cancel(JOB); if (now == null) no = ""; }
    private static void over(String why) { now = null; checking = false; no = why.isEmpty() ? rest : why; rest = ""; App.me.getSystemService(NotificationManager.class).cancel(NOTE); Brain.changed(); }

    /** then gets true when it is worth trying again later. */
    private static void run(Models.M m, java.util.function.Consumer<Boolean> then) {
        now = m; halt = false; no = rest = ""; long[] told = {0}; boolean[] paid = {false}; int my = ++round;
        new Thread(() -> {
            String why = ""; boolean again = false, ok = false;
            try { synchronized (ONE) { ok = my == round && Pull.get(m.url, Brain.file(m), m.bytes, m.sha, (n, c) -> { if (!c && !mobile() && !Here.net().equals("none") && metered()) { paid[0] = true; rest = "Paused: only mobile data or a limited connection is there now."; return false; } long t = SystemClock.uptimeMillis(); if (t - told[0] > 1500) { told[0] = t; Net.UI.post(() -> { if (my == round && now == m) { done = n; checking = c; Brain.changed(); App.me.getSystemService(NotificationManager.class).notify(NOTE, note()); } }); } return !halt && my == round; }); } }
            catch (Pull.No e) { why = e.getMessage(); again = e.again; }
            String w = why; boolean a = again || paid[0], good = ok; Net.UI.post(() -> { if (my != round) { then.accept(false); return; } over(w); if (good) { if (Brain.mine() == m || Net.P.getString("ai_model", "").isEmpty()) Brain.use(m); done(m); } then.accept(a); });
        }, "model").start();
    }
    private static PendingIntent open() { return PendingIntent.getActivity(App.me, 12, new Intent(App.me, Main.class).setAction("app.bucs.SECTION").putExtra("key", "p_brain"), PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT); }
    static Notification note() { Models.M m = now; int p = m == null ? 0 : (int) (100 * done / m.bytes); return new Notification.Builder(App.me, WAY).setSmallIcon(R.drawable.mark).setColor(Ui.CYAN).setContentTitle("The AI for this phone" + (m == null ? "" : ": " + m.name)).setContentText(checking ? "Checking the file…" : p + "% of " + (m == null ? "" : m.size())).setProgress(100, p, false).setOngoing(true).setOnlyAlertOnce(true).setContentIntent(open()).build(); }
    private static void done(Models.M m) { if (App.seen == 0) App.me.getSystemService(NotificationManager.class).notify(NOTE + 1, new Notification.Builder(App.me, WAY).setSmallIcon(R.drawable.mark).setColor(Ui.CYAN).setContentTitle("The AI is on your phone").setContentText(Brain.mine() == m ? m.name + " answers now, also without internet." : m.name + " is ready. Press USE IT to switch to it.").setAutoCancel(true).setContentIntent(open()).build()); }

    /** Android 14 and newer. */
    public static final class Job extends JobService {
        @Override public boolean onStartJob(JobParameters p) {
            Models.M m = Models.of(String.valueOf(p.getExtras().getString("id"))); if (m == null || Build.VERSION.SDK_INT < 34 || Brain.has(m)) return false; now = m; done = Brain.part(m);
            setNotification(p, NOTE, note(), JOB_END_NOTIFICATION_POLICY_REMOVE); run(m, again -> { if (again) no = no + " It goes on by itself " + (mobile() ? "when the internet is back." : "in the next Wi-Fi."); Brain.changed(); jobFinished(p, again); }); return true;
        }
        @Override public boolean onStopJob(JobParameters p) { boolean person = halt; if (!person) rest = "Android paused the download. It goes on by itself."; halt = true; return !person; }      // Android needs the network or the power for something else: later again
    }
    /** Older Androids, and Xiaomi. */
    public static final class Keep extends Service {
        private PowerManager.WakeLock hold;                              // a service does not keep the processor awake, and with the screen off the check of the file would stand still
        @Override public IBinder onBind(Intent i) { return null; }
        @Override public void onDestroy() { if (hold != null && hold.isHeld()) hold.release(); super.onDestroy(); }
        @Override public int onStartCommand(Intent i, int f, int id) {
            Models.M m = i == null ? null : Models.of(String.valueOf(i.getStringExtra("id"))); getSystemService(NotificationManager.class).createNotificationChannel(new NotificationChannel(WAY, "AI model download", NotificationManager.IMPORTANCE_LOW)); if (m != null) now = m;
            try { if (Build.VERSION.SDK_INT >= 29) startForeground(NOTE, note(), ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC); else startForeground(NOTE, note()); } catch (IllegalStateException | SecurityException e) { over("Android does not allow the download right now. Open the app and try again."); stopSelf(); return START_NOT_STICKY; }
            if (m == null || Brain.has(m)) { now = null; stopSelf(id); return START_NOT_STICKY; }
            if (hold == null) { hold = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "bucs:model"); hold.setReferenceCounted(false); } hold.acquire(6 * 3600000L);
            run(m, again -> { if (again) { no = no + " Press GO ON to continue."; Brain.changed(); } stopSelf(id); }); return START_NOT_STICKY;
        }
        @Override public void onTimeout(int id, int type) { rest = "Android paused the download. Press GO ON to continue."; halt = true; stopSelf(); }                                      // Android 15: six hours a day are the limit
    }
    private Fetch() {}
}
