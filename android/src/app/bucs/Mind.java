package app.bucs;

import android.app.*;
import android.content.Intent;
import android.os.*;
import android.os.Process;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;

/** The process ":mind", in which the model lives. When Android takes the memory back or the native code fails, only this process ends; the app goes on and says what happened.
    It knows no settings, no passes and no PC: it gets one question at a time and answers it. */
public final class Mind extends Service {
    static final int ASK = 1, STOP = 2, LOADING = 3, MORE = 4, END = 5;
    private final ExecutorService one = Executors.newSingleThreadExecutor(r -> new Thread(() -> { Process.setThreadPriority(Process.THREAD_PRIORITY_DISPLAY); r.run(); }, "mind"));
    private Messenger in; private Chat chat; private Pace pace; private String is = ""; private volatile int stopped; private static volatile boolean loaded;
    @Override public IBinder onBind(Intent i) {
        in = new Messenger(new Handler(Looper.getMainLooper(), m -> {
            if (m.what == STOP) { stopped = Math.max(stopped, m.arg1); if (loaded) Engine.stop(true); }
            else if (m.what == ASK) { Bundle b = m.getData(); Messenger to = m.replyTo; int id = m.arg1; one.execute(() -> { try { run(id, b, to); } catch (RemoteException e) { /* the app is gone */ } }); }
            return true;
        })); return in.getBinder();
    }
    @Override public void onDestroy() { super.onDestroy(); Process.killProcess(Process.myPid()); }                    // gives all the memory back at once

    private static void tell(Messenger to, int what, int id, Bundle b) throws RemoteException { Message m = Message.obtain(null, what, id, 0); m.setData(b); to.send(m); }
    private static void end(Messenger to, int id, String text, String why, int tokens, double sec) throws RemoteException { Bundle b = new Bundle(); b.putString("text", text); b.putString("why", why); b.putInt("tokens", tokens); b.putDouble("sec", sec); tell(to, END, id, b); }
    private void run(int id, Bundle b, Messenger to) throws RemoteException {
        Models.M m = Models.of(b.getString("model", "")); if (m == null) { end(to, id, "", "broken", 0, 0); return; }
        if (stopped >= id) { end(to, id, "", "stopped", 0, 0); return; }
        try { if (!loaded) { Engine.load(); loaded = true; } } catch (UnsatisfiedLinkError e) { end(to, id, "", "chip", 0, 0); return; }
        if (!is.equals(m.id)) {
            is = ""; chat = null; ActivityManager.MemoryInfo i = new ActivityManager.MemoryInfo(); getSystemService(ActivityManager.class).getMemoryInfo(i); if (i.lowMemory) { end(to, id, "", "memory", 0, 0); return; }
            int safe = b.getInt("safe") > 0 ? 1 : i.availMem < m.bytes * 1.15 ? 2 : 0;                  // the fastest code keeps a second copy of the weights
            Thread see = new Thread(() -> { try { while (true) { Thread.sleep(400); Bundle p = new Bundle(); p.putFloat("part", Engine.progress()); tell(to, LOADING, id, p); } } catch (InterruptedException | RemoteException e) { /* loaded */ } }); see.start();
            String no = Engine.open(getApplicationInfo().nativeLibraryDir, b.getString("file"), m.room, (pace = new Pace(big())).threads(), safe, m.gemma, m.temp, m.topk, m.topp, m.presence, -1); see.interrupt();
            if (no != null) { android.util.Log.w("bucs-ai", no); end(to, id, "", stopped >= id ? "stopped" : no.startsWith("no memory") ? "memory" : no.startsWith("no code") ? "chip" : "file", 0, 0); return; }
            is = m.id; chat = new Chat(m, m.room);
        }
        Engine.stop(false); if (stopped >= id) { end(to, id, "", "stopped", 0, 0); return; }
        String q = b.getString("q", ""); if (q.isEmpty()) { end(to, id, "", "", 0, 0); return; }              // only wake up
        String[] p = b.getStringArray("past"); List<String[]> past = new ArrayList<>(); for (int i = 0; p != null && i + 1 < p.length; i += 2) past.add(new String[]{p[i], p[i + 1]});
        long[] told = {0}, since = {0}; int[] n = {0}, max = {8}; Engine.threads(pace.threads()); boolean[] hot = {false}; PowerManager power = getSystemService(PowerManager.class);
        Chat.End e = chat.ask(b.getString("system", ""), past, q, b.getInt("most", 400), all -> {
            if (n[0]++ % Pace.PIECES == 0) { long t0 = System.nanoTime(); if (since[0] > 0 && pace.threads() <= max[0]) pace.took((t0 - since[0]) / 1e9); since[0] = t0; Engine.threads(Math.min(max[0], pace.threads())); }      // Chat calls only when letters came: nearly always
            if (n[0] % 16 == 1 && Build.VERSION.SDK_INT >= 29) { int t = power.getCurrentThermalStatus(); if (t >= PowerManager.THERMAL_STATUS_SEVERE) { hot[0] = true; return false; } max[0] = t >= PowerManager.THERMAL_STATUS_MODERATE ? 2 : 8; }
            long now = SystemClock.uptimeMillis(); if (now - told[0] > 90) { told[0] = now; Bundle x = new Bundle(); x.putString("text", all); try { tell(to, MORE, id, x); } catch (RemoteException z) { return false; } }
            return stopped < id;
        });
        end(to, id, e.text, hot[0] ? "hot" : e.why, e.tokens, e.seconds);
    }

    /** The strong cores: with the weak ones the strong ones only wait. 2 to 4. */
    private static int big() {
        int n = Runtime.getRuntime().availableProcessors(), strong = 0; long top = 0; long[] f = new long[n];
        for (int i = 0; i < n; i++) try (BufferedReader r = new BufferedReader(new FileReader("/sys/devices/system/cpu/cpu" + i + "/cpufreq/cpuinfo_max_freq"))) { f[i] = Long.parseLong(r.readLine().trim()); top = Math.max(top, f[i]); } catch (IOException | RuntimeException e) { /* not told */ }
        for (long x : f) if (x > 0 && x >= top * .72) strong++;
        return Math.max(2, Math.min(4, strong > 0 ? strong : n / 2));
    }
}
