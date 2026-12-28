package app.bucs;

import android.content.*;
import android.media.*;
import android.os.Bundle;
import android.speech.*;
import android.speech.tts.*;
import java.nio.*;
import java.util.*;
import org.json.JSONObject;

/** The phone's own ears and mouth: Android's recognition (on the phone itself where it can) and Android's voices. Without a recognition service the PC writes
    down what you say (/api/dictate). Sound is never stored. */
final class Voice {
    interface Heard { void text(String s, boolean last); void state(String s); void level(float v); void sorry(String why); }
    private final Context c; private final Heard out; private SpeechRecognizer ear; private TextToSpeech mouth; private boolean ready; private volatile boolean recording; private volatile int round; private Runnable after;
    boolean listening, speaking;
    Voice(Context c, Heard h) {
        this.c = c; out = h;
        mouth = new TextToSpeech(c, s -> { ready = s == TextToSpeech.SUCCESS; if (ready) { mouth.setLanguage(new Locale("en", "IN")); mouth.setOnUtteranceProgressListener(new UtteranceProgressListener() {
            @Override public void onStart(String id) { Net.UI.post(() -> { speaking = true; out.state("speak"); }); }
            @Override public void onDone(String id) { Net.UI.post(() -> { speaking = false; out.state(""); Runnable r = after; after = null; if (r != null) r.run(); }); }
            @Override public void onError(String id) { Net.UI.post(() -> { speaking = false; after = null; out.state(""); }); }
        }); } });
    }
    void say(String s, Runnable then) { if (!ready || s == null || s.trim().isEmpty()) return; after = then; String t = s.replaceAll("\\[S\\d+\\]|[*_#`]|https?://\\S+", ""); mouth.speak(t.substring(0, Math.min(t.length(), 900)), TextToSpeech.QUEUE_FLUSH, null, "b"); }
    void hush() { after = null; if (mouth != null) mouth.stop(); if (speaking) { speaking = false; out.state(""); } }

    void listen() {
        hush(); if (listening) { done(); return; }
        boolean here = android.os.Build.VERSION.SDK_INT >= 31 && SpeechRecognizer.isOnDeviceRecognitionAvailable(c);
        if (!here && !SpeechRecognizer.isRecognitionAvailable(c)) { if (Net.live) record(); else out.sorry("This phone has no speech recognition. Connect your PC, or write below."); return; }
        if (ear != null) ear.destroy(); ear = here ? SpeechRecognizer.createOnDeviceSpeechRecognizer(c) : SpeechRecognizer.createSpeechRecognizer(c); boolean onPhone = here;
        ear.setRecognitionListener(new RecognitionListener() {
            @Override public void onReadyForSpeech(Bundle b) { listening = true; out.state("listen"); }
            @Override public void onRmsChanged(float v) { out.level(Math.max(.05f, Math.min(1, (v + 2) / 12))); }
            @Override public void onPartialResults(Bundle b) { String s = best(b); if (!s.isEmpty()) out.text(s, false); }
            @Override public void onResults(Bundle b) { end(); String s = best(b); if (s.isEmpty()) out.sorry("I heard nothing. Tap and speak."); else out.text(s, true); }
            @Override public void onError(int e) { end(); if (onPhone && (e == 12 || e == 13)) { online(); return; } out.sorry(e == SpeechRecognizer.ERROR_NO_MATCH || e == SpeechRecognizer.ERROR_SPEECH_TIMEOUT ? "I heard nothing. Tap and speak." : e == SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS ? "The microphone is not allowed." : e == SpeechRecognizer.ERROR_NETWORK || e == SpeechRecognizer.ERROR_NETWORK_TIMEOUT ? "The phone's recognition needs the internet right now." : "The phone's recognition did not work. Try again."); }
            @Override public void onBeginningOfSpeech() {} @Override public void onBufferReceived(byte[] b) {} @Override public void onEndOfSpeech() { out.level(0); } @Override public void onEvent(int t, Bundle b) {}
        });
        ear.startListening(wish()); listening = true; out.state("listen");
    }
    private void online() { if (!SpeechRecognizer.isRecognitionAvailable(c)) { out.sorry("The language pack for speech is not on this phone yet."); return; } SpeechRecognizer old = ear; ear = SpeechRecognizer.createSpeechRecognizer(c); if (old != null) old.destroy();
        ear.setRecognitionListener(new RecognitionListener() {
            @Override public void onReadyForSpeech(Bundle b) { listening = true; out.state("listen"); } @Override public void onRmsChanged(float v) { out.level(Math.max(.05f, Math.min(1, (v + 2) / 12))); } @Override public void onPartialResults(Bundle b) { String s = best(b); if (!s.isEmpty()) out.text(s, false); }
            @Override public void onResults(Bundle b) { end(); String s = best(b); if (s.isEmpty()) out.sorry("I heard nothing. Tap and speak."); else out.text(s, true); } @Override public void onError(int e) { end(); out.sorry("I heard nothing. Tap and speak."); }
            @Override public void onBeginningOfSpeech() {} @Override public void onBufferReceived(byte[] b) {} @Override public void onEndOfSpeech() { out.level(0); } @Override public void onEvent(int t, Bundle b) {}
        }); ear.startListening(wish()); }
    private static Intent wish() { return new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM).putExtra(RecognizerIntent.EXTRA_LANGUAGE, "en-IN").putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true).putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1); }
    private static String best(Bundle b) { ArrayList<String> l = b == null ? null : b.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION); return l == null || l.isEmpty() ? "" : l.get(0).trim(); }
    private void end() { listening = false; out.level(0); out.state(""); }
    void done() { if (recording) recording = false; else if (ear != null) ear.stopListening(); listening = false; out.state(""); }
    /** The app is left: what was being said is thrown away, not sent. */
    void drop() { round++; recording = false; hush(); if (ear != null) ear.cancel(); if (listening) end(); }
    void close() { round++; recording = false; hush(); if (ear != null) ear.destroy(); if (mouth != null) mouth.shutdown(); }

    /** 16 kHz sound to the PC, where Whisper writes it down. Ends by a second tap, by silence, or after 30 seconds. */
    private void record() {
        listening = recording = true; out.state("listen"); int my = ++round;
        Net.BG.execute(() -> {
            int rate = 16000, most = rate * 30, n = 0, quiet = 0; short[] all = new short[most], b = new short[1600]; boolean spoke = false; AudioRecord r;
            try { r = new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, Math.max(6400, AudioRecord.getMinBufferSize(rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT))); } catch (SecurityException | IllegalArgumentException e) { fail("The microphone is not allowed."); return; }
            if (r.getState() != AudioRecord.STATE_INITIALIZED) { r.release(); fail("The microphone did not open."); return; }
            r.startRecording();
            while (recording && round == my && n + b.length <= most) { int k = r.read(b, 0, b.length); if (k <= 0) break; System.arraycopy(b, 0, all, n, k); n += k; double s = 0; for (int i = 0; i < k; i++) s += (double) b[i] * b[i]; float v = (float) Math.min(1, Math.sqrt(s / k) / 4000); Net.UI.post(() -> out.level(v)); if (v > .08) { spoke = true; quiet = 0; } else quiet += k; if (spoke && quiet > rate * 1.4) break; }
            r.stop(); r.release(); if (round != my) return; recording = false; int len = n; Net.UI.post(this::end); if (len < rate / 3) { fail("I heard nothing. Tap and speak."); return; }
            ByteBuffer w = ByteBuffer.allocate(44 + len * 2).order(ByteOrder.LITTLE_ENDIAN); w.put("RIFF".getBytes()).putInt(36 + len * 2).put("WAVEfmt ".getBytes()).putInt(16).putShort((short) 1).putShort((short) 1).putInt(rate).putInt(rate * 2).putShort((short) 2).putShort((short) 16).put("data".getBytes()).putInt(len * 2); for (int i = 0; i < len; i++) w.putShort(all[i]);
            JSONObject d = Net.ask("POST", "/api/dictate?lang=auto", w.array(), "audio/wav"); String t = d.optString("text").trim(); Net.UI.post(() -> { if (round != my) return; if (!d.optBoolean("ok")) out.sorry(d.optString("error")); else if (t.isEmpty()) out.sorry("I heard nothing. Tap and speak."); else out.text(t, true); });
        });
    }
    private void fail(String s) { recording = false; Net.UI.post(() -> { end(); out.sorry(s); }); }
}
