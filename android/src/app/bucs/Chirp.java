package app.bucs;

import android.media.*;
import android.os.SystemClock;
import java.util.*;

/** SIDEKICK's little sounds, made from sines like those on the PC (sidekick_mood.py): no sound file, and silent when the phone is. */
final class Chirp {
    private static final int RATE = 22050; private static final Map<String, float[][]> ALL = new HashMap<>();
    static {      // start Hz, end Hz, seconds, loudness, wobble Hz
        ALL.put("hello", new float[][]{{523, 659, .08f, .8f, 0}, {784, 988, .13f, 1, 0}}); ALL.put("bye", new float[][]{{784, 659, .08f, .8f, 0}, {523, 440, .14f, .8f, 0}}); ALL.put("chirp", new float[][]{{880, 1320, .05f, .8f, 0}, {1175, 1760, .07f, .9f, 0}});
        ALL.put("purr", new float[][]{{118, 132, .95f, 1, 24}}); ALL.put("giggle", new float[][]{{1050, 1400, .05f, .8f, 0}, {1000, 1320, .05f, .8f, 0}, {1100, 1500, .05f, .9f, 0}, {1040, 1380, .05f, .7f, 0}, {1180, 1600, .07f, .8f, 0}}); ALL.put("boing", new float[][]{{190, 430, .2f, 1, 19}});
        ALL.put("tada", new float[][]{{523, 523, .08f, .8f, 0}, {659, 659, .08f, .8f, 0}, {784, 784, .08f, .9f, 0}, {1047, 1055, .24f, 1, 0}}); ALL.put("uhoh", new float[][]{{440, 415, .13f, .9f, 0}, {330, 294, .2f, .9f, 0}}); ALL.put("yawn", new float[][]{{420, 700, .25f, .6f, 0}, {700, 230, .5f, .6f, 0}});
        ALL.put("wake", new float[][]{{392, 784, .1f, .8f, 0}, {988, 1175, .09f, .8f, 0}}); ALL.put("ask", new float[][]{{660, 660, .08f, .9f, 0}, {990, 1000, .13f, .9f, 0}});
    }
    static void play(String name) {
        float[][] s = ALL.get(name); if (s == null || !Net.P.getBoolean("side_sound", true)) return; AudioManager a = App.me.getSystemService(AudioManager.class); if (a.getRingerMode() != AudioManager.RINGER_MODE_NORMAL || a.getMode() != AudioManager.MODE_NORMAL) return;
        Net.BG.execute(() -> {
            int n = 0; for (float[] p : s) n += (int) (RATE * p[2]); short[] out = new short[n]; int at = 0; double w = 0;
            for (float[] p : s) { int k = (int) (RATE * p[2]); for (int i = 0; i < k; i++) { double t = i / (double) k; w += 2 * Math.PI * (p[0] + (p[1] - p[0]) * t) / RATE; double b = Math.sin(w) + .28 * Math.sin(2 * w) + .1 * Math.sin(3 * w), e = Math.min(1, Math.min(i / (RATE * .006), (k - i) / (RATE * .02))) * (1 - .45 * t); if (p[4] > 0) e *= .62 + .38 * Math.sin(2 * Math.PI * p[4] * i / RATE); out[at++] = (short) (32767 * .16 * p[3] * e * b / 1.38); } }
            AudioTrack t = null; try {
                t = new AudioTrack.Builder().setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANCE_SONIFICATION).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build()).setAudioFormat(new AudioFormat.Builder().setSampleRate(RATE).setEncoding(AudioFormat.ENCODING_PCM_16BIT).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build()).setTransferMode(AudioTrack.MODE_STATIC).setBufferSizeInBytes(out.length * 2).build();
                t.write(out, 0, out.length); t.play(); SystemClock.sleep(1000L * out.length / RATE + 60);
            } catch (IllegalStateException | IllegalArgumentException | UnsupportedOperationException e) { /* no sound card, or it is taken: a face without a sound */ } finally { if (t != null) t.release(); }
        });
    }
    private Chirp() {}
}
