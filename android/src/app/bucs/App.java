package app.bucs;

import android.app.Application;

/** One place that is alive as long as the app: settings, the line to the PC, the voice. */
public final class App extends Application {
    static App me;
    static int seen;                                              // how many of our screens are visible
    static boolean wanted() { return seen > 0 || Net.stay(); }
    @Override public void onCreate() { super.onCreate(); me = this; Net.start(this); }
}
