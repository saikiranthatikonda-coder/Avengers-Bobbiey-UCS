package app.bucs;

import android.app.KeyguardManager;
import android.content.*;
import android.graphics.*;
import android.os.SystemClock;
import android.text.method.ScrollingMovementMethod;
import android.view.*;
import android.view.inputmethod.InputMethodManager;
import android.widget.*;
import org.json.JSONObject;

/** The small window beside SIDEKICK (Side): the answer, what waits for a yes, and one-press orders. It folds by itself, and every tile says an ordinary sentence through Talk, so nothing skips a question. */
final class Pop implements Talk.Out {
    private static final int CALM = WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE, BASE = WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL | WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN | WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED;
    private static final String[] PAGES = {"ASK", "PHONE", "MY PC", "GO", "PLAY"};
    private static final String[][][] TILES = {
        {{"MY DAY", "brief me"}, {"WEATHER", "weather today"}, {"HEADLINES", "top headlines"}, {"AGENDA", "what's on my agenda?"}, {"QUAKES", "any earthquakes?"}, {"DECISIONS", "what needs my decision?"}, {"THREATS", "any threats?"}, {"BATTERY", "battery of my phone"}},
        {{"TORCH ON", "torch on"}, {"TORCH OFF", "torch off"}, {"5 MINUTES", "set a timer for 5 minutes"}, {"CAMERA", "open the camera"}, {"LOUDER", "volume up"}, {"SOFTER", "volume down"}, {"MY PLACE", "where am I"}, {"TIMERS", "show my timers"}},
        {{"HOW IS IT", "how is my computer doing?"}, {"LOCK IT", "lock the computer"}, {"PLAY · PAUSE", "play music"}, {"NEXT SONG", "next song"}, {"MUTE", "mute the computer"}, {"DESKTOP", "show the desktop"}, {"DISK", "how much disk space is left?"}, {"NETWORK", "how is my network?"}},
        {{"ARMY", "roster"}, {"MAP", "globalmap"}, {"NEWS", "news"}, {"WEATHER", "weather"}, {"THREATS", "threats"}, {"SWARM", "swarm"}, {"DEVICES", "together"}, {"TASKS", "shared"}},
        {{"DANCE", "*dance"}, {"HUG", "*love"}, {"SPIN", "*dizzy"}, {"NAP", "*nap"}, {"WINK", "*wink"}, {"SIZE", "*size"}, {"SOUNDS", "*sounds"}, {"HIDE 10 MIN", "*hide"}}};
    final Talk talk; private final Side s; private final WindowManager w; private final WindowManager.LayoutParams p; private FrameLayout box; private TextView who, text; private LinearLayout needBox, offers, tiles, foot, typing; private EditText ask; private final TextView[] tabs = new TextView[5];
    private int page; private String name = "SIDEKICK", said = "Tap a tile, or hold me and speak."; private int col = Ui.CYAN; private JSONObject need; private long needAt; long closed; private boolean working;
    Pop(Side s, WindowManager w) { this.s = s; this.w = w; talk = new Talk(s, this); p = new WindowManager.LayoutParams(-2, -2, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY, BASE | CALM, PixelFormat.TRANSLUCENT); p.gravity = Gravity.TOP | Gravity.LEFT; p.setTitle("SIDEKICK window"); if (android.os.Build.VERSION.SDK_INT >= 30) p.setFitInsetsTypes(0); }

    private final Runnable fold = this::close;
    private boolean writing() { return (p.flags & CALM) == 0; }
    private void stay() { Net.UI.removeCallbacks(fold); if (!writing() && !working && !s.voice.speaking && !s.voice.listening) Net.UI.postDelayed(fold, 15000 + Math.min(30000, said.length() * 45L)); }
    void toggle(WindowManager.LayoutParams o, Rect r) { if (box != null) close(); else { open(o, r); s.needs(); } }
    private void open(WindowManager.LayoutParams o, Rect r) {
        if (box != null || !Side.visible()) return; box = new FrameLayout(s.c) {
            @Override public boolean dispatchTouchEvent(MotionEvent e) { if (e.getActionMasked() == MotionEvent.ACTION_OUTSIDE) { if (!writing() && !working && !s.voice.listening) close(); return true; } stay(); return super.dispatchTouchEvent(e); }
            @Override public boolean dispatchKeyEvent(KeyEvent e) { if (e.getKeyCode() == KeyEvent.KEYCODE_BACK) { if (e.getAction() == KeyEvent.ACTION_UP) close(); return true; } return super.dispatchKeyEvent(e); }
        };
        fill(); p.flags = BASE | CALM; p.width = Math.min(Ui.dp(348), r.width() - Ui.dp(20)); boolean right = o.x + o.width / 2 > r.centerX(); p.x = right ? r.right - p.width - Ui.dp(10) : r.left + Ui.dp(10); place(o, r);
        try { w.addView(box, p); } catch (WindowManager.BadTokenException | IllegalStateException e) { box = null; return; } needAt = SystemClock.elapsedRealtime(); box.setPivotX(right ? p.width : 0); box.setPivotY(0); box.setAlpha(0); box.setScaleX(.9f); box.setScaleY(.9f); box.animate().alpha(1).scaleX(1).scaleY(1).setDuration(150); stay();
    }
    private void place(WindowManager.LayoutParams o, Rect r) { box.measure(View.MeasureSpec.makeMeasureSpec(p.width, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(r.height(), View.MeasureSpec.AT_MOST)); int h = box.getMeasuredHeight(), under = o.y + o.height + Ui.dp(6); p.y = under + h <= r.bottom ? under : o.y - h - Ui.dp(6) >= r.top ? o.y - h - Ui.dp(6) : Math.max(r.top, r.bottom - h); }
    /** Its height changed: it must not cover the orb or leave the screen. */
    private void again() { if (box == null || writing()) return; int y = p.y, top = needBox.getTop(); place(s.at(), s.box()); if (need != null && Math.abs(p.y + needBox.getTop() - y - top) > Ui.dp(20)) needAt = SystemClock.elapsedRealtime(); w.updateViewLayout(box, p); }
    void close() { Net.UI.removeCallbacks(fold); if (box == null) return; FrameLayout b = box; box = null; closed = SystemClock.elapsedRealtime(); p.flags = BASE | CALM; s.getSystemService(InputMethodManager.class).hideSoftInputFromWindow(b.getWindowToken(), 0); w.removeViewImmediate(b); }

    private void fill() {
        LinearLayout k = Ui.card(s.c); k.setBackground(Ui.glass(0xF5040C16, Ui.mix(Ui.CYAN, .55f), 22)); box.addView(k); LinearLayout h = Ui.row(s.c); who = Ui.kicker(s.c, name, col); h.addView(who, Ui.part(1, 0)); TextView app = Ui.text(s.c, "OPEN BUCS", 9.5f, Ui.DIM, Ui.disp); app.setPadding(Ui.dp(10), Ui.dp(6), Ui.dp(4), Ui.dp(6)); app.setOnClickListener(v -> { close(); Ui.go(s, new Intent(s, Main.class), null); }); h.addView(app); k.addView(h);
        text = Ui.text(s.c, said, 16.5f, Ui.INK, Ui.body); text.setMaxHeight(Ui.dp(210)); text.setVerticalScrollBarEnabled(true); text.setMovementMethod(new ScrollingMovementMethod()); k.addView(text, Ui.wide(7)); offers = Ui.row(s.c); k.addView(offers, Ui.wide(0)); needBox = Ui.col(s.c); k.addView(needBox, Ui.wide(0)); needDraw();
        LinearLayout t = Ui.row(s.c); for (int i = 0; i < PAGES.length; i++) { int n = i; TextView b = Ui.text(s.c, PAGES[i], 9.5f, Ui.DIM, Ui.disp); b.setGravity(Gravity.CENTER); b.setMinHeight(Ui.dp(38)); b.setOnClickListener(v -> { page = n; tiles(); again(); }); tabs[i] = b; t.addView(b, Ui.part(1, 0)); } k.addView(t, Ui.wide(8)); tiles = Ui.col(s.c); k.addView(tiles); tiles();
        typing = Ui.col(s.c); typing.setVisibility(View.GONE); k.addView(typing, Ui.wide(8)); foot = Ui.row(s.c); foot.addView(small("TYPE", Ui.CYAN, this::type), Ui.part(1, 0)); foot.addView(small("TALK", Ui.CYAN, () -> { calm(); s.talk(); stay(); }), Ui.part(1, 6)); foot.addView(small("HUSH", Ui.ORANGE, () -> s.voice.hush()), Ui.part(1, 6)); foot.addView(small("■ STOP", Ui.RED, () -> { s.voice.drop(); talk.stop(); }), Ui.part(1, 6)); k.addView(foot, Ui.wide(9));
    }
    private TextView small(String t, int c, Runnable r) { TextView b = Ui.button(s.c, t, c, r); b.setTextSize(10); b.setPadding(Ui.dp(4), Ui.dp(4), Ui.dp(4), Ui.dp(4)); b.setMinHeight(Ui.dp(44)); return b; }
    private void tiles() {
        for (int i = 0; i < 5; i++) tabs[i].setTextColor(i == page ? Ui.CYAN : Ui.DIM); tiles.removeAllViews(); Ui.Grid g = new Ui.Grid(s.c, 74, 6);
        for (String[] x : TILES[page]) { boolean pc = page == 2 && !Net.known(); TextView b = small(x[0], pc ? Ui.DIM : page == 4 ? Ui.agent("vision") : page == 2 ? Ui.agent("stark") : page == 1 ? Ui.GREEN : Ui.CYAN, () -> press(x[1])); b.setTextSize(8.8f); b.setLetterSpacing(.02f); g.addView(b); } tiles.addView(g, Ui.wide(4));
    }
    private void press(String x) {
        s.typed(); if (page == 3) { close(); Ui.go(s, new Intent(s, Main.class).setAction("app.bucs.SECTION").putExtra("key", x), null); return; }
        if (!x.startsWith("*")) { talk.order(x, page == 1 || x.equals("battery of my phone")); return; } String m = x.substring(1);
        if (m.equals("size")) { s.bigger(); again(); } else if (m.equals("hide")) { close(); s.hide(600000); } else if (m.equals("sounds")) { boolean on = !Net.P.getBoolean("side_sound", true); Net.P.edit().putBoolean("side_sound", on).apply(); says("SIDEKICK", on ? "My little sounds are on." : "I am quiet now, except when I answer.", Ui.CYAN, true); if (on) Chirp.play("hello"); }
        else { s.mood.make(m, Side.now(), m.equals("love") ? "purr" : m.equals("nap") ? "yawn" : m.equals("dance") ? "tada" : ""); s.feel(); close(); }
    }
    /** Now this window may have the keyboard; it goes to the top, because the keyboard lies over it. */
    private void type() {
        if (writing() && ask != null && ask.isAttachedToWindow()) return; typing.removeAllViews(); typing.setVisibility(View.VISIBLE); tiles.setVisibility(View.GONE); ask = Ui.field(s.c, "Ask or order anything…", q -> { ask.setText(""); s.typed(); calm(); talk.order(q, false); }); typing.addView(ask);
        Ui.Grid g = new Ui.Grid(s.c, 96, 6); g.addView(small("PASTE", Ui.GREEN, this::paste)); typing.addView(g, Ui.wide(6)); p.flags = BASE; p.y = s.box().top + Ui.dp(6); p.softInputMode = WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE; w.updateViewLayout(box, p); Net.UI.removeCallbacks(fold); ask.requestFocus(); ask.postDelayed(() -> { if (ask != null) s.getSystemService(InputMethodManager.class).showSoftInput(ask, InputMethodManager.SHOW_IMPLICIT); }, 150);
    }
    private void calm() { if (box == null || !writing()) return; s.getSystemService(InputMethodManager.class).hideSoftInputFromWindow(box.getWindowToken(), 0); typing.setVisibility(View.GONE); tiles.setVisibility(View.VISIBLE); ask = null; p.flags = BASE | CALM; place(s.at(), s.box()); w.updateViewLayout(box, p); stay(); }
    /** The clipboard is read on this press only, and what is in it is somebody's text, never an order. */
    private void paste() {
        ClipData d = s.getSystemService(ClipboardManager.class).getPrimaryClip(); CharSequence t = d == null || d.getItemCount() == 0 ? null : d.getItemAt(0).coerceToText(s); if (t == null || t.toString().trim().isEmpty()) { says("SIDEKICK", "Nothing is copied yet. Mark a text in any app and press Copy.", Ui.ORANGE, true); return; }
        String q = t.toString(); typing.removeAllViews(); typing.addView(Ui.text(s.c, "“" + (q.length() > 140 ? q.substring(0, 140) + "…" : q) + "”", 14.5f, Ui.DIM, Ui.body)); Ui.Grid g = new Ui.Grid(s.c, 96, 6); for (String[] x : Talk.WISHES) { TextView b = small(x[1], x[0].equals("scam") ? Ui.ORANGE : Ui.CYAN, () -> { s.typed(); calm(); talk.quote(q, x[0]); }); b.setTextSize(9); g.addView(b); } typing.addView(g, Ui.wide(8));
    }

    // ── what waits for a yes ──
    void need(JSONObject n) { boolean same = n == null ? need == null : need != null && need.optString("id").equals(n.optString("id")) && need.optString("text").equals(n.optString("text")); if (same) return; need = n; needAt = SystemClock.elapsedRealtime(); if (box != null) { needDraw(); again(); } }
    private void needDraw() {
        needBox.removeAllViews(); if (need == null) return; String id = need.optString("id"); LinearLayout k = Ui.card(s.c); k.setBackground(Ui.glass(0x33FF8A1F, Ui.ORANGE, 16)); k.addView(Ui.kicker(s.c, "Needs your yes", Ui.ORANGE)); TextView t = Ui.text(s.c, need.optString("text"), 16, Ui.INK, Ui.body); t.setMaxHeight(Ui.dp(130)); t.setMovementMethod(new ScrollingMovementMethod()); k.addView(t, Ui.wide(5)); LinearLayout r = Ui.row(s.c);
        if (need.optString("kind").equals("question")) r.addView(small("ANSWER IN BUCS", Ui.CYAN, () -> { close(); Ui.go(s, new Intent(s, Main.class), null); }), Ui.part(1, 0));
        else { TextView y = small("YES", Ui.GREEN, () -> decide(id, true)); y.setFilterTouchesWhenObscured(true); y.setOnTouchListener((v, e) -> { if (android.os.Build.VERSION.SDK_INT < 29 || (e.getFlags() & MotionEvent.FLAG_WINDOW_IS_PARTIALLY_OBSCURED) == 0) return false; if (e.getActionMasked() == MotionEvent.ACTION_UP) says("SIDEKICK", "Another app's window lies over this one. Close it, or answer in BUCS.", Ui.ORANGE, true); return true; }); r.addView(y, Ui.part(1, 0)); r.addView(small("NO", Ui.RED, () -> decide(id, false)), Ui.part(1, 8)); } k.addView(r, Ui.wide(9)); needBox.addView(k, Ui.wide(9));
    }
    private void decide(String id, boolean yes) {
        if (SystemClock.elapsedRealtime() - needAt < 600) return;                              // a press that was meant for something else a moment ago
        if (yes && s.getSystemService(KeyguardManager.class).isDeviceLocked()) { says("SIDEKICK", "Unlock the phone first.", Ui.ORANGE, true); return; } need = null; needDraw(); again(); Net.post("/api/sidekick/decide", Net.obj("id", id, "yes", yes, "text", ""), r -> { if (!r.optBoolean("ok")) says("BUCS", "NOT DONE: " + r.optString("error", "it was not waiting any more"), Ui.RED, true); s.needs(); });
    }

    // ── what is said ──
    void voice(String v) { if (v.equals("listen")) { WindowManager.LayoutParams o = s.at(); name = "I AM LISTENING"; col = Ui.CYAN; said = "Speak now…"; clear(); open(o, s.box()); put(); } else if (v.isEmpty() && said.equals("Speak now…")) { name = "SIDEKICK"; said = "Tap a tile, or hold me and speak."; put(); } stay(); }
    void heard(String t, boolean last) { name = last ? "YOU SAID" : "I AM LISTENING"; col = Ui.CYAN; said = "“" + t + "”"; put(); }
    void says(String n, String t, int c, boolean end, WindowManager.LayoutParams o, Rect r) { if (box == null) open(o, r); says(n, t, c, end); }
    @Override public void says(String n, String t, int c, boolean end) { name = n; said = t; col = c; if (box == null && end && s.at() != null) open(s.at(), s.box()); s.colour(c); put(); if (end) s.told(t); stay(); }
    @Override public void busy(boolean on, String what) { working = on; if (on) { clear(); if (!what.isEmpty() && !what.equals("…")) { name = "SIDEKICK"; said = what; col = Ui.CYAN; put(); } } s.busy(on); stay(); }
    @Override public void offer(String label, int c, Runnable r) { if (box == null) return; offers.addView(small(label, c, r), Ui.part(1, offers.getChildCount() > 0 ? 6 : 0)); ((LinearLayout.LayoutParams) offers.getLayoutParams()).topMargin = Ui.dp(8); again(); }
    @Override public void inApp(String why) { says("SIDEKICK", why, Ui.ORANGE, true); offer("OPEN BUCS", Ui.CYAN, () -> { close(); Ui.go(s, new Intent(s, Main.class), null); }); }
    private void clear() { if (box != null) offers.removeAllViews(); }
    private void put() { if (box == null) return; who.setText(name.toUpperCase(java.util.Locale.ROOT)); who.setTextColor(col); text.setText(said); text.scrollTo(0, 0); again(); }
}
