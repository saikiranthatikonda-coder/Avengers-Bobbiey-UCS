package app.bucs;

import java.util.*;

/** SIDEKICK's moods, the same as in the popup on the PC (sidekick_mood.py). No Android in here, so that the build can try it (MoodTest). Times in seconds. */
final class Mood {
    private static final Map<String, Double> LAST = Map.of("love", 2.6, "giggle", 1.1, "wink", .8, "surprised", .9, "dizzy", 2.4, "proud", 2.6, "sad", 2.6, "happy", 1.0, "dance", 6.0, "yawn", 1.3);
    static final double DROWSY = 90, ASLEEP = 150; static final double EVER = 1e9;
    String name = ""; private double until, quiet; final List<String> heard = new ArrayList<>(); private final List<Double> clicks = new ArrayList<>(), bounces = new ArrayList<>(), strokes = new ArrayList<>(); private int way;
    Mood(double t) { quiet = t; }
    void make(String n, double t, String sound) { make(n, t, sound, LAST.getOrDefault(n, EVER)); }
    void make(String n, double t, String sound, double last) { name = n; until = t + last; if (!sound.isEmpty()) heard.add(sound); }
    /** A press on the orb. Five in a row tickle it. */
    void click(double t) { boolean slept = name.matches("nap|asleep|sleepy|yawn"); quiet = t; clicks.removeIf(c -> t - c > 1.6); clicks.add(t); if (slept) make("surprised", t, "wake"); else if (clicks.size() >= 5) { clicks.clear(); make("giggle", t, "giggle"); } else heard.add("chirp"); }
    /** Thrown against the edge. Twice makes it dizzy. */
    void bounce(double t) { quiet = t; bounces.removeIf(b -> t - b > 3); bounces.add(t); heard.add("boing"); if (bounces.size() >= 2) { bounces.clear(); make("dizzy", t, ""); } }
    /** Its edge was changed while it was dragged: back and forth is stroking. */
    void stroke(double t, float dx) { int w = dx > 0 ? 1 : dx < 0 ? -1 : way; if (way != 0 && w != way) { strokes.removeIf(s -> t - s > 1.4); strokes.add(t); if (strokes.size() >= 3) { strokes.clear(); make("love", t, "purr"); } } way = w; quiet = t; }
    /** What BUCS does: a question that waits, a task that is done, a line that is lost. */
    void event(String e, double t) { quiet = t; if (e.equals("ask")) make("surprised", t, "ask"); else if (e.equals("done")) make("proud", t, "tada"); else if (e.equals("lost")) make("sad", t, "uhoh"); }
    /** The face to make now. active = it listens, speaks or works. */
    String feel(double t, boolean active) {
        if (active) { if (name.matches("sleepy|asleep|yawn")) make("happy", t, "", .7); else if (name.matches("dance|nap")) name = ""; quiet = t; }
        double idle = t - quiet; if (idle > ASLEEP && name.matches("|sleepy")) make("asleep", t, ""); else if (idle > DROWSY && idle < ASLEEP && name.isEmpty()) make("yawn", t, "yawn");
        if (!name.isEmpty() && t > until) { if (name.equals("yawn")) make("sleepy", t, ""); else name = ""; }
        return name;
    }
    /** When the face changes next by itself, in seconds from now: until then nothing has to be drawn. */
    double next(double t) { double n = name.isEmpty() || until - t > 1e6 ? EVER : until - t; if (name.isEmpty()) n = Math.min(n, DROWSY - (t - quiet)); else if (name.equals("sleepy")) n = Math.min(n, ASLEEP - (t - quiet)); return Math.max(.05, n + .02); }
}
