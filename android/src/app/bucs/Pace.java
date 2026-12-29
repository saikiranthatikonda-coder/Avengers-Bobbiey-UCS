package app.bucs;

/** How many threads write fastest right now. The engine's threads wait for each other, so when other apps keep a core busy, four can be three times slower than two (measured).
    Nobody can tell from outside, so it tries: eight pieces with one thread less or more, and stays with what was faster. */
final class Pace {
    static final int PIECES = 8;
    private final int most; private int base, now, dir = -1, wait = 1, pause = 4; private final double[] speed;
    Pace(int most) { this.most = Math.max(1, most); base = now = this.most; speed = new double[this.most + 2]; }
    int threads() { return now; }
    /** The last eight pieces took this long. → the threads for the next ones. */
    int took(double seconds) {
        if (seconds <= 0) return now; speed[now] = PIECES / seconds;
        if (now != base) {
            if (speed[now] > speed[base] * 1.06) { base = now; pause = 4; if (step()) return now; }
            else { now = base; dir = -dir; pause = Math.min(32, pause * 2); }
            wait = pause; return now;
        }
        if (--wait <= 0 && !step()) { dir = -dir; if (!step()) wait = pause; }
        return now;
    }
    private boolean step() { int n = base + dir; if (n < 1 || n > most) return false; now = n; return true; }
}
