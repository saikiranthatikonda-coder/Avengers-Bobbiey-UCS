package app.bucs;

/** llama.cpp (android/native/brain.cpp). One model and one conversation; one thread calls, only stop() and progress() may come from another. */
final class Engine {
    private Engine() {}
    static void load() { System.loadLibrary("brain"); }
    static native String open(String libs, String file, int room, int threads, int safe, boolean lazy, float temp, int topk, float topp, float presence, int seed);
    static native float progress();
    static native void stop(boolean on);
    static native void close();
    static native void threads(int n);
    static native int used();
    static native int state();
    static native void clear();
    static native int[] tokens(byte[] text, boolean special, boolean first);
    static native int eat(int[] tokens);
    static native byte[] next();
    static native String info();
}
