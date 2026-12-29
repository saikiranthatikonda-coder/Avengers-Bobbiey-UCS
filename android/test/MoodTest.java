package app.bucs;

/** SIDEKICK's moods without a phone. */
public final class MoodTest {
    private static int bad;
    private static void is(String what, Object got, Object want) { if (!String.valueOf(got).equals(String.valueOf(want))) { bad++; System.out.println("WRONG " + what + ": " + got + " instead of " + want); } }
    public static void main(String[] x) {
        Mood m = new Mood(0); is("awake", m.feel(1, false), ""); is("yawns", m.feel(91, false), "yawn"); is("sleepy", m.feel(93, false), "sleepy"); is("asleep", m.feel(151, false), "asleep"); is("still asleep", m.feel(9999, false), "asleep");
        is("work wakes it", m.feel(10000, true), "happy"); is("then the usual face", m.feel(10001, true), ""); is("and it stays awake", m.feel(10050, false), "");
        m = new Mood(0); m.make("asleep", 1, ""); m.click(2); is("a press wakes it", m.feel(2.1, false), "surprised"); is("with its sound", m.heard, "[wake]");
        m = new Mood(0); for (int i = 0; i < 5; i++) m.click(1 + i * .2); is("tickled", m.feel(2, false), "giggle"); is("over again", m.feel(4, false), "");
        m = new Mood(0); m.bounce(1); is("one bounce", m.feel(1, false), ""); m.bounce(2); is("two", m.feel(2, false), "dizzy");
        m = new Mood(0); for (int i = 0; i < 6; i++) m.stroke(1 + i * .1, i % 2 == 0 ? 5 : -5); is("stroked", m.feel(1.7, false), "love");
        m = new Mood(0); m.make("dance", 1, ""); is("dances", m.feel(2, false), "dance"); is("until there is work", m.feel(3, true), ""); m.make("nap", 4, "yawn"); is("naps for long", m.feel(4000, false), "nap"); is("until there is work", m.feel(4001, true), "");
        m = new Mood(0); m.event("ask", 1); is("a question", m.feel(1, false), "surprised"); m.event("done", 5); is("a task done", m.feel(5, false), "proud"); m.event("lost", 9); is("the line lost", m.feel(9, false), "sad"); is("every sound", m.heard, "[ask, tada, uhoh]");
        m = new Mood(0); is("rests for 90 s", Math.round(m.next(0)), 90L); m.make("asleep", 1, ""); is("asleep needs no drawing", m.next(1) > 1e6, true); m.make("wink", 5, ""); is("a wink is short", m.next(5) < 1, true);
        System.out.println(bad == 0 ? "MoodTest: every mood came and went" : bad + " wrong"); if (bad > 0) System.exit(1);
    }
}
