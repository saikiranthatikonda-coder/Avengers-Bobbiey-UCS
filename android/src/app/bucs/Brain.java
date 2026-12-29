package app.bucs;

import android.app.*;
import android.content.*;
import android.os.*;
import java.io.File;
import java.text.SimpleDateFormat;
import java.util.*;

/** The app's side of the AI on this phone: which model, when it wakes and sleeps, and one question at a time. What was said stays in memory only, is never written down, and never leaves the phone.
    Everything here runs on the UI thread. */
final class Brain {
    interface Out { void more(String all); void end(String text, String why); void state(String s); }
    private static final class Q { int id; String text; Out out; boolean again; String have = ""; }
    private static Messenger to; private static boolean bound; private static Q now; private static int ids; private static long last;
    private static final List<String[]> PAST = new ArrayList<>(); private static final Runnable SLEEP = Brain::sleep;
    static final List<Runnable> EARS = new ArrayList<>(); static void changed() { for (Runnable r : new ArrayList<>(EARS)) r.run(); }

    static long memory() { ActivityManager.MemoryInfo m = new ActivityManager.MemoryInfo(); App.me.getSystemService(ActivityManager.class).getMemoryInfo(m); return m.totalMem; }
    /** null = this phone can run one; else why not */
    static String cant() {
        boolean ok = false; for (String a : Build.SUPPORTED_64_BIT_ABIS) if (a.equals("arm64-v8a") || a.equals("x86_64")) ok = true;
        if (!ok || !android.os.Process.is64Bit()) return "The Android on this phone is a 32 bit one. An AI of its own needs 64 bit.";
        return App.me.getSystemService(ActivityManager.class).isLowRamDevice() || Models.best(memory()) == null ? String.format(Locale.ROOT, "An AI of its own needs a phone with at least 4 GB of memory. This one has %.1f GB.", memory() / 1e9) : null;
    }
    static File file(Models.M m) { File d = new File(App.me.getNoBackupFilesDir(), "models"); if (!d.isDirectory() && !d.mkdirs()) android.util.Log.w("bucs-ai", "no folder for models"); return new File(d, m.file); }
    static boolean has(Models.M m) { return file(m).length() == m.bytes; }
    static long part(Models.M m) { return new File(file(m).getPath() + ".part").length(); }
    /** The model in use, or null. */
    static Models.M mine() { Models.M m = Models.of(Net.P.getString("ai_model", "")); if (m != null && has(m)) return m; for (Models.M x : Models.ALL) if (has(x)) return x; return null; }
    static boolean ready() { return mine() != null && cant() == null; }
    static boolean always() { return ready() && Net.P.getBoolean("ai_always", false); }
    static boolean busy() { return now != null; }
    static void use(Models.M m) { if (!m.id.equals(Net.P.getString("ai_model", ""))) { Net.P.edit().putString("ai_model", m.id).apply(); sleep(); } changed(); }
    static boolean delete(Models.M m) { Fetch.forget(m); sleep(); File f = file(m), p = new File(f.getPath() + ".part"); boolean ok = (!f.exists() || f.delete()) & (!p.exists() || p.delete()); Net.P.edit().remove("ai_safe_" + m.id).remove("ai_speed_" + m.id).apply(); changed(); return ok; }
    static float speed(Models.M m) { return Net.P.getFloat("ai_speed_" + m.id, 0); }
    /** After a crash it runs the slow and careful way, until the person or a new version of the app tries again. */
    static boolean safe(Models.M m) { return Net.P.getLong("ai_safe_" + m.id, 0) == version(); }
    static void fast(Models.M m) { Net.P.edit().remove("ai_safe_" + m.id).apply(); sleep(); changed(); }
    private static long version() { try { return App.me.getPackageManager().getPackageInfo(App.me.getPackageName(), 0).lastUpdateTime; } catch (android.content.pm.PackageManager.NameNotFoundException e) { return 1; } }
    static void forget() { PAST.clear(); }

    static void ask(String q, Out out) {
        stop(); Q x = new Q(); x.id = ++ids; x.text = q.length() > 24000 ? q.substring(0, 24000) : q; x.out = out; now = x; Net.UI.removeCallbacks(SLEEP); if (SystemClock.elapsedRealtime() - last > 30 * 60000) PAST.clear(); send(); changed();
    }
    private static void send() {
        Q x = now; if (x == null) return; Models.M m = mine(); if (m == null) { finish(x, "", "file", 0, 0); return; }
        if (to == null) { x.out.state("The AI on this phone wakes up…"); if (!bound) { bound = App.me.bindService(new Intent(App.me, Mind.class), LINE, Context.BIND_AUTO_CREATE | Context.BIND_IMPORTANT); if (!bound) { App.me.unbindService(LINE); finish(x, "", "broken", 0, 0); } } return; }
        Bundle b = new Bundle(); b.putString("model", m.id); b.putString("file", file(m).getPath()); b.putInt("safe", safe(m) ? 1 : 0); b.putString("system", Chat.system(m, new SimpleDateFormat("EEEE, d MMMM yyyy", Locale.ENGLISH).format(new Date()))); b.putString("q", x.text); b.putInt("most", 400);
        String[] p = new String[PAST.size() * 2]; for (int i = 0; i < PAST.size(); i++) { p[2 * i] = PAST.get(i)[0]; p[2 * i + 1] = PAST.get(i)[1]; } b.putStringArray("past", p);
        Message g = Message.obtain(null, Mind.ASK, x.id, 0); g.setData(b); g.replyTo = BACK; try { to.send(g); x.out.state("The AI on this phone reads…"); } catch (RemoteException e) { died(); }
    }
    private static final Messenger BACK = new Messenger(new Handler(Looper.getMainLooper(), g -> {
        Q x = now; if (x == null || g.arg1 != x.id) return true; Bundle b = g.getData();
        if (g.what == Mind.LOADING) x.out.state("The AI on this phone wakes up… " + Math.round(100 * b.getFloat("part")) + "%"); else if (g.what == Mind.MORE) { x.have = b.getString("text", ""); x.out.more(x.have); } else if (g.what == Mind.END) finish(x, b.getString("text", ""), b.getString("why", ""), b.getInt("tokens"), b.getDouble("sec"));
        return true;
    }));
    private static void finish(Q x, String text, String why, int tokens, double sec) {
        now = null; last = SystemClock.elapsedRealtime(); Models.M m = mine(); if (m != null && tokens >= 12 && sec > 0) Net.P.edit().putFloat("ai_speed_" + m.id, (float) (tokens / sec)).apply();
        String all = text.isEmpty() ? x.have : text;                      // also a stopped answer: the person sees it and may say "shorter"
        if (why.matches("|long|loop|cut|cut long|cut loop|stopped|hot") && !all.isEmpty()) { PAST.add(new String[]{x.text, all}); if (PAST.size() > 24) PAST.subList(0, 12).clear(); int n = 0; for (String[] p : PAST) n += p[0].length() + p[1].length(); while (n > 100000 && PAST.size() > 1) { String[] p = PAST.remove(0); n -= p[0].length() + p[1].length(); } }
        Net.UI.removeCallbacks(SLEEP); Net.UI.postDelayed(SLEEP, App.seen > 0 ? 300000 : 30000); x.out.end(text, why); changed();
    }
    /** Ends the answer; what was written stays on the screen. */
    static void stop() { Q x = now; if (x == null) return; if (to != null) try { to.send(Message.obtain(null, Mind.STOP, x.id, 0)); } catch (RemoteException e) { /* it is gone */ } finish(x, "", "stopped", 0, 0); }
    static void sleep() { Net.UI.removeCallbacks(SLEEP); if (now != null) stop(); Net.UI.removeCallbacks(SLEEP); if (bound) { bound = false; to = null; App.me.unbindService(LINE); } }
    static void left() { if (bound) { Net.UI.removeCallbacks(SLEEP); Net.UI.postDelayed(SLEEP, 60000); } }              // the app is no longer seen: soon it gives the memory back
    static void back() { if (bound && now == null) { Net.UI.removeCallbacks(SLEEP); Net.UI.postDelayed(SLEEP, 300000); } else if (now != null) Net.UI.removeCallbacks(SLEEP); }

    private static final ServiceConnection LINE = new ServiceConnection() {
        @Override public void onServiceConnected(ComponentName n, IBinder b) { to = new Messenger(b); send(); }
        @Override public void onServiceDisconnected(ComponentName n) { died(); }
        @Override public void onBindingDied(ComponentName n) { died(); }
    };
    /** Its process ended by itself. Once it tries again, slower and with less memory. */
    private static void died() {
        to = null; if (bound) { bound = false; App.me.unbindService(LINE); } Q x = now; Models.M m = mine(); if (x == null || m == null) return;
        if (!x.again) { x.again = true; Net.P.edit().putLong("ai_safe_" + m.id, version()).apply(); x.out.state("It was interrupted and tries again…"); Net.UI.postDelayed(() -> { if (now == x) send(); }, 700); }
        else finish(x, "", "died", 0, 0);
    }
    /** For the person: what an ending means. Empty = all is well. */
    static String why(String w) {
        if (w.startsWith("cut ")) return why("cut") + " " + why(w.substring(4));
        switch (w) {
            case "long": return "The answer was long, so it ends here. " + (Net.known() && !always() ? "Say “ask my phone to go on” for more." : "Say “go on” for more.");
            case "cut": return "Your text was too long for the AI on this phone: it read only the beginning.";
            case "loop": return "It began to repeat itself, so it was stopped.";
            case "stopped": return "Stopped.";
            case "hot": return "The phone is getting too hot, so the AI rests. Try again in a few minutes.";
            case "memory": return "Not enough free memory right now. Close other apps, or use a smaller model.";
            case "died": return "Android ended the AI, probably because memory ran out. Close other apps, or use a smaller model.";
            case "chip": return "The AI does not run on the processor of this phone.";
            case "file": return "The model can't be read. Delete it and get it again: SECTIONS, AI On This Phone.";
            case "broken": return "The AI on this phone lost its thread. Please ask again.";
            default: return "";
        }
    }
    private Brain() {}
}
