package app.bucs;

import android.app.Application;

/** One place that is alive as long as the app: settings, the line to the PC, the voice. */
public final class App extends Application {
    static App me;
    static int seen;                                              // how many of our screens are visible
    static boolean wanted() { return seen > 0 || Net.stay() || Side.me != null && Net.safe(); }
    @Override public void onCreate() { super.onCreate(); me = this; if (!mind()) { Net.start(this); Card.start(); } }
    /** The process of the AI knows no settings and no passes (Mind.java). */
    private static boolean mind() {
        if (android.os.Build.VERSION.SDK_INT >= 28) return getProcessName().endsWith(":mind");
        try (java.io.FileInputStream f = new java.io.FileInputStream("/proc/self/cmdline")) { byte[] b = new byte[128]; int n = f.read(b); return n > 0 && new String(b, 0, n, java.nio.charset.StandardCharsets.US_ASCII).trim().endsWith(":mind"); } catch (java.io.IOException e) { return false; }
    }
    /** Android freezes an app that is not seen soon after this: the last moment to give the AI's memory back. */
    @Override public void onTrimMemory(int level) { super.onTrimMemory(level); if (seen == 0 && level >= TRIM_MEMORY_BACKGROUND) Brain.sleep(); }
}
