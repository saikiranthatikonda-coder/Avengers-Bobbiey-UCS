package app.bucs;

import android.app.Activity;
import android.content.*;
import android.graphics.drawable.ColorDrawable;
import android.os.Bundle;
import android.view.*;
import android.widget.*;

/** ASK BUCS: a text that was marked or shared in any app. Nothing happens before a press, and the text itself is never an order. Where the text can be changed, a better one goes straight back. */
public final class Pick extends Activity implements Talk.Out {
    private Talk talk; private Voice voice; private TextView who, text; private LinearLayout offers; private Orb orb; private String wish = "", got = ""; private boolean fixed;
    @Override protected void onCreate(Bundle b) {
        super.onCreate(b); Ui.load(this); getWindow().setBackgroundDrawable(new ColorDrawable(0)); getWindow().setLayout(-1, -2); getWindow().setGravity(Gravity.BOTTOM); Intent i = getIntent(); boolean marked = Intent.ACTION_PROCESS_TEXT.equals(i.getAction()); CharSequence t = i.getCharSequenceExtra(marked ? Intent.EXTRA_PROCESS_TEXT : Intent.EXTRA_TEXT); String s = t == null ? "" : t.toString().trim(); if (s.isEmpty()) { finish(); return; }
        fixed = !marked || i.getBooleanExtra(Intent.EXTRA_PROCESS_TEXT_READONLY, false); talk = new Talk(this, this); voice = new Voice(this, new Voice.Heard() { @Override public void text(String x, boolean l) { } @Override public void state(String x) { orb.voice = x; orb.invalidate(); } @Override public void level(float v) { } @Override public void sorry(String w) { } });
        LinearLayout k = Ui.card(this); k.setBackground(Ui.glass(0xFA040C16, Ui.mix(Ui.CYAN, .55f), 24)); LinearLayout h = Ui.row(this); orb = new Orb(this); h.addView(orb, Ui.size(54, 54)); LinearLayout n = Ui.col(this); who = Ui.kicker(this, "Ask BUCS about this", Ui.CYAN); n.addView(who); TextView q = Ui.text(this, "“" + (s.length() > 150 ? s.substring(0, 150) + "…" : s) + "”", 14.5f, Ui.DIM, Ui.body); q.setMaxLines(3); n.addView(q, Ui.wide(5)); h.addView(n, Ui.part(1, 10)); k.addView(h);
        text = Ui.text(this, "", 17, Ui.INK, Ui.body); text.setTextIsSelectable(true); ScrollView sc = new ScrollView(this) { @Override protected void onMeasure(int a, int c) { super.onMeasure(a, MeasureSpec.makeMeasureSpec(getResources().getDisplayMetrics().heightPixels * 45 / 100, MeasureSpec.AT_MOST)); } }; sc.addView(text); k.addView(sc, Ui.wide(6)); offers = Ui.row(this); k.addView(offers, Ui.wide(6));
        Ui.Grid g = new Ui.Grid(this, 100, 8); for (String[] x : Talk.WISHES) { TextView p = Ui.button(this, x[1], x[0].equals("scam") ? Ui.ORANGE : Ui.CYAN, () -> { wish = x[0]; voice.hush(); offers.removeAllViews(); talk.quote(s, x[0]); }); p.setTextSize(10); p.setPadding(Ui.dp(4), Ui.dp(6), Ui.dp(4), Ui.dp(6)); g.addView(p); } k.addView(g, Ui.wide(8));
        if (Net.known()) {      // CONTINUE THERE: the text itself is never an order, not on the PC either
            java.util.regex.Matcher m = java.util.regex.Pattern.compile("https://[^\\s<>\"]+").matcher(s); String url = m.find() ? m.group() : null; boolean only = url != null && !m.find(); LinearLayout r = Ui.row(this); String host = only ? String.valueOf(android.net.Uri.parse(url).getHost()) : "";
            if (only) r.addView(small("OPEN " + (host.length() > 22 ? "THE PAGE" : host.toUpperCase(java.util.Locale.ROOT)) + " ON MY PC", () -> there("/api/tray", Net.obj("to", "pc", "kind", "page", "url", url, "open", true), "It is open on your PC.")), Ui.part(1, 0)); else r.addView(small("SEND TO MY PC", () -> there("/api/tray", Net.obj("to", "pc", "kind", "text", "text", s.length() > 20000 ? s.substring(0, 20000) : s), "It is on your PC: ALL DEVICES.")), Ui.part(1, 0));
            r.addView(small("KEEP AS A NOTE", () -> there("/api/notes", Net.obj("text", s.length() > 200 ? s.substring(0, 199) + "…" : s), s.length() > 200 ? "Kept. A note holds only the first 200 letters." : "It is in your notes.")), Ui.part(1, 8)); k.addView(r, Ui.wide(8));
        }
        k.addView(Ui.text(this, Net.known() ? "The text goes to the AI on your own PC." : "The text stays on this phone.", 13, Ui.DIM, Ui.body), Ui.wide(9));
        FrameLayout f = new FrameLayout(this); f.setPadding(Ui.dp(10), Ui.dp(10), Ui.dp(10), Ui.dp(14)); f.addView(k); setContentView(f);
    }
    private TextView small(String l, Runnable r) { TextView b = Ui.button(this, l, Ui.GREEN, r); b.setTextSize(10); b.setPadding(Ui.dp(4), Ui.dp(6), Ui.dp(4), Ui.dp(6)); return b; }
    private void there(String path, org.json.JSONObject o, String ok) { voice.hush(); talk.drop(); offers.removeAllViews(); busy(true, "Sending…"); Net.post(path, o, d -> { if (isDestroyed()) return; busy(false, ""); boolean good = d.optBoolean("ok"); who.setText(good ? "SENT" : "NOT SENT"); who.setTextColor(good ? Ui.GREEN : Ui.ORANGE); text.setText(good ? ok : d.optString("error")); }); }
    @Override public void busy(boolean on, String what) { orb.busy = on; orb.invalidate(); if (on && !what.equals("…")) { who.setText(what.toUpperCase(java.util.Locale.ROOT)); who.setTextColor(Ui.CYAN); text.setText(""); } }
    @Override public void says(String n, String t, int c, boolean end) {
        who.setText(n.toUpperCase(java.util.Locale.ROOT)); who.setTextColor(c); orb.color = c; text.setText(t); if (!end) return; got = t; offers.removeAllViews(); boolean ok = c != Ui.ORANGE && c != Ui.RED; if (ok && !fixed && wish.matches("translate|better|reply")) offer("PUT IT IN", Ui.GREEN, () -> { setResult(RESULT_OK, new Intent().putExtra(Intent.EXTRA_PROCESS_TEXT, got)); finish(); });
        offer("COPY", Ui.CYAN, () -> { getSystemService(ClipboardManager.class).setPrimaryClip(ClipData.newPlainText("BUCS", got)); Toast.makeText(this, "Copied.", Toast.LENGTH_SHORT).show(); }); offer("READ ALOUD", Ui.CYAN, () -> { if (voice.speaking) voice.hush(); else voice.say(got, null); });
    }
    @Override public void offer(String label, int c, Runnable r) { TextView b = Ui.button(this, label, c, r); b.setTextSize(10); b.setPadding(Ui.dp(4), Ui.dp(6), Ui.dp(4), Ui.dp(6)); offers.addView(b, Ui.part(1, offers.getChildCount() > 0 ? 8 : 0)); }
    @Override public void inApp(String why) { says("SIDEKICK", why, Ui.ORANGE, true); }
    @Override protected void onStart() { super.onStart(); App.seen++; Side.seen(); }
    @Override protected void onStop() { App.seen--; if (voice != null) voice.hush(); if (!App.wanted()) Net.cut(); Side.seen(); super.onStop(); }
    @Override protected void onDestroy() { if (talk != null) talk.drop(); if (voice != null) voice.close(); super.onDestroy(); }
}
