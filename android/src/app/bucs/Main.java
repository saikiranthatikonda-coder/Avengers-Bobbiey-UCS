package app.bucs;

import android.Manifest;
import android.app.Activity;
import android.content.*;
import android.content.pm.PackageManager;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.*;
import android.text.InputType;
import android.view.*;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.*;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.*;
import org.json.*;

/** BUCS on the phone: talk, every section, the army, this phone, and the link to your PC. All screens are drawn by the phone itself. */
public final class Main extends Activity implements Net.Hears, Voice.Heard {
    private static final String[] TABS = {"TALK", "SECTIONS", "ARMY", "PHONE", "LINK"};
    private LinearLayout root, page, chat, needBox; private ScrollView scroll; private Orb orb, small; private TextView who, say, pill, stop; private EditText ask; private View head, bar, foot; private int keyboard; private final TextView[] nav = new TextView[5];
    private int tab; private String section = "", agent = ""; private Voice voice; private JSONObject me = new JSONObject(), need, sections; private boolean byVoice, inside, today; private Runnable again; private String find = "", code = "", waitId = "", waitKey = ""; private long shown;
    /** One order and where its answer goes. */
    private static final class Turn { TextView el; LinearLayout box; boolean aloud, told; double last = -1; int stops; final StringBuilder buf = new StringBuilder(); }
    private final Map<String, Turn> turns = new HashMap<>(); private final Map<String, List<JSONObject>> early = new HashMap<>(); private LinearLayout answers;
    private boolean listed, fromLink, askedHere; private int posting; private long until; private boolean thinking; private int stops; private TextView aiSub; private LinearLayout aiBox; private TextView aiLine; private String aiState = ""; private final Runnable aiEar = this::aiHeard;

    static void insets(View v) { insets(v, k -> { }); }
    /** The page keeps free of the bars and of the keyboard; and how much room the keyboard takes is told each time it changes. Up to Android 10 the frame of the window uses it up and tells nobody inside: there the window itself is asked. */
    static void insets(View v, java.util.function.IntConsumer tall) { v.setOnApplyWindowInsetsListener((x, i) -> { if (Build.VERSION.SDK_INT >= 30) { Insets s = i.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime()); x.setPadding(s.left, s.top, s.right, s.bottom); tall.accept(i.getInsets(WindowInsets.Type.ime()).bottom); } else { x.setPadding(i.getSystemWindowInsetLeft(), i.getSystemWindowInsetTop(), i.getSystemWindowInsetRight(), i.getSystemWindowInsetBottom()); } return i; }); }

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b); Ui.load(this); if (Build.VERSION.SDK_INT >= 30) getWindow().setDecorFitsSystemWindows(false);
        root = Ui.col(this); root.setBackgroundColor(Ui.GROUND); setContentView(root); java.util.function.IntConsumer tall = k -> { if (k == keyboard) return; boolean more = k > keyboard; keyboard = k; bars(); root.post(() -> room(more)); }; insets(root, tall);
        if (Build.VERSION.SDK_INT < 30) getWindow().getDecorView().setOnApplyWindowInsetsListener((v, i) -> { tall.accept(i.getSystemWindowInsetBottom()); return v.onApplyWindowInsets(i); });
        voice = new Voice(this, this);
        LinearLayout top = Ui.row(this); head = top; top.setPadding(Ui.dp(14), Ui.dp(8), Ui.dp(12), Ui.dp(8)); small = new Orb(this); small.setOnClickListener(v -> press(0)); top.addView(small, Ui.size(38, 38));
        LinearLayout name = Ui.col(this); TextView h = Ui.text(this, "BUCS", 19, Ui.INK, Ui.disp); h.getPaint().setShader(new LinearGradient(0, 0, Ui.dp(74), 0, new int[]{0xFFA78BFA, 0xFF00D9FF, 0xFF50FA7B}, null, Shader.TileMode.CLAMP)); h.setLetterSpacing(.12f); name.addView(h); TextView u = Ui.kicker(this, "Unified Command System", Ui.DIM); u.setTextSize(8); name.addView(u, Ui.wide(2)); top.addView(name, Ui.part(1, 9));
        pill = Ui.text(this, "", 10, Ui.DIM, Ui.disp); pill.setPadding(Ui.dp(10), Ui.dp(7), Ui.dp(10), Ui.dp(7)); pill.setOnClickListener(v -> press(4)); top.addView(pill); stop = Ui.button(this, "■ STOP", Ui.RED, this::stopAll); stop.setPadding(Ui.dp(11), 0, Ui.dp(11), 0); LinearLayout.LayoutParams sp = Ui.size(-2, 40); sp.leftMargin = Ui.dp(8); stop.setMinHeight(Ui.dp(40)); top.addView(stop, sp); root.addView(top);
        scroll = new ScrollView(this); scroll.setFillViewport(true); scroll.setVerticalScrollBarEnabled(false); page = Ui.col(this); page.setPadding(Ui.dp(14), Ui.dp(4), Ui.dp(14), Ui.dp(18)); FrameLayout mid = new FrameLayout(this); FrameLayout.LayoutParams wide = new FrameLayout.LayoutParams(-1, -2, Gravity.CENTER_HORIZONTAL); mid.addView(page, wide); scroll.addView(mid); root.addView(scroll, Ui.size(-1, 0)); ((LinearLayout.LayoutParams) scroll.getLayoutParams()).weight = 1;
        scroll.setSmoothScrollingEnabled(false);                       // Android's own slow scroll to the cursor would end after room() and undo it
        scroll.addOnLayoutChangeListener((v, l, t, r, m, ol, ot, or, om) -> { int less = om - ot - (m - t); if (less != 0) scroll.post(() -> room(less > Ui.dp(40))); }); scroll.getViewTreeObserver().addOnGlobalFocusChangeListener((was, is) -> scroll.post(() -> room(true)));
        LinearLayout bar = Ui.row(this); this.bar = bar; bar.setPadding(Ui.dp(12), Ui.dp(6), Ui.dp(12), Ui.dp(6)); ask = Ui.field(this, "Ask or order anything…", s -> { ask.setText(""); order(s, false, false); }); bar.addView(ask, Ui.part(1, 0)); TextView mic = Ui.button(this, "TALK", Ui.CYAN, this::talk); mic.setContentDescription("Talk"); LinearLayout.LayoutParams mp = Ui.size(-2, 48); mp.leftMargin = Ui.dp(8); bar.addView(mic, mp); root.addView(bar);
        LinearLayout foot = Ui.row(this); this.foot = foot; foot.setBackgroundColor(0xFF040D17); for (int i = 0; i < 5; i++) { int k = i; TextView t = Ui.text(this, TABS[i], 9.5f, Ui.DIM, Ui.disp); t.setGravity(Gravity.CENTER); t.setMinHeight(Ui.dp(52)); t.setOnClickListener(v -> press(k)); t.setBackground(Ui.press(null)); nav[i] = t; foot.addView(t, Ui.part(1, 0)); } root.addView(foot);
        try { sections = new JSONObject(Net.P.getString("sections", new String(Net.drain(getAssets().open("sections.json")), StandardCharsets.UTF_8))); } catch (IOException | JSONException e) { sections = new JSONObject(); }
        if (!good(sections)) try { sections = new JSONObject(new String(Net.drain(getAssets().open("sections.json")), StandardCharsets.UTF_8)); } catch (IOException | JSONException e) { sections = new JSONObject(); }
        talkViews(); if (b != null) { section = b.getString("section", ""); tab = b.getInt("tab"); tab(tab); } else { tab(0); came(getIntent()); }                    // after a rotation or a restore the old wish must not run again
    }
    @Override protected void onSaveInstanceState(Bundle b) { super.onSaveInstanceState(b); b.putInt("tab", tab); b.putString("section", section); }
    @Override protected void onStart() { super.onStart(); App.seen++; Side.seen(); Side.wake(this); Net.EARS.add(this); Brain.EARS.add(aiEar); Brain.back(); aiHeard(); Net.link(); Stay.wake(this); status(); if (Net.known()) mine(); missed(); bell(Card.rings()); }
    private void bell(boolean on) { if (bell != null) { bell.dismiss(); bell = null; } if (on && !isFinishing()) bell = new android.app.AlertDialog.Builder(this).setTitle("Your PC is looking for this phone").setCancelable(false).setPositiveButton("I FOUND IT", (d, w) -> Card.found()).show(); }
    @Override protected void onStop() { App.seen--; Net.EARS.remove(this); Brain.EARS.remove(aiEar); Brain.left(); Net.UI.removeCallbacks(tick); voice.drop(); if (!App.wanted()) Net.cut(); Side.seen(); super.onStop(); }
    @Override protected void onResume() { super.onResume(); if (waits && Side.may()) sideOn(); else if (waits && tab == 3 && section.isEmpty()) tab(3); Net.UI.removeCallbacks(tick); Net.UI.postDelayed(tick, 10000); }
    @Override protected void onDestroy() { if (thinking) Brain.stop(); if (bell != null) bell.dismiss(); voice.close(); super.onDestroy(); }
    @Override protected void onNewIntent(Intent i) { super.onNewIntent(i); setIntent(i); came(i); }
    /** From outside comes at most a text for the input box or an address for the LINK page. Nothing runs by itself, except listening after your own press. */
    private void came(Intent i) {
        String a = String.valueOf(i.getAction()); if ((i.getFlags() & Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) != 0) return; boolean own = i.getComponent() != null && "app.bucs.Press".equals(i.getComponent().getClassName());      // our widget, tile and shortcuts; no other app can come through that door
        if (own && a.equals("app.bucs.TALK")) { press(0); Net.UI.postDelayed(this::talk, 350); } else if (own && a.equals("app.bucs.TODAY")) { press(0); order("what's on my agenda today?", false, false); }
        else if (a.equals("app.bucs.SECTION")) { String k = String.valueOf(i.getStringExtra("key")).replaceAll("[^a-z_]", ""); if (!k.isEmpty()) { tab(1); one(k, true); } }
        else if (a.equals(Intent.ACTION_VIEW) && i.getData() != null && "connect".equals(i.getData().getHost())) { String q = i.getData().getQueryParameter("url"); if (q != null && !Net.known()) { typed = Net.clean(q); fromLink = typed != null; pair = null; } press(4); }
        else if (a.equals(Intent.ACTION_VIEW) && i.getData() != null && "pair".equals(i.getData().getHost())) { Pair p = Pair.read(i.getDataString()); i.setData(null); if (p == null) { note("That link is not a code of BUCS."); return; } pair = p; pairKey = hex(); press(4); }
        i.setAction(Intent.ACTION_MAIN);
    }
    private String typed, pairKey = ""; private Pair pair; private boolean welcome, other;
    private static String hex() { byte[] b = new byte[24]; new java.security.SecureRandom().nextBytes(b); StringBuilder s = new StringBuilder(); for (byte x : b) s.append(String.format(Locale.ROOT, "%02x", x)); return s.toString(); }
    @SuppressWarnings("deprecation") @Override public void onBackPressed() { if (!section.isEmpty()) { section = ""; tab(tab); } else if (tab != 0) tab(0); else super.onBackPressed(); }

    /** A press on a tab leaves the open section; tab() alone keeps it (after a restore). */
    private void press(int t) { section = ""; tab(t); }
    private void tab(int t) {
        if (t != tab) section = ""; if (t != 4) welcome = false; tab = t; for (int i = 0; i < 5; i++) { nav[i].setTextColor(i == t ? Ui.CYAN : Ui.DIM); nav[i].setSelected(i == t); } hide(); page.removeAllViews(); again = null; answers = null; quick = null; aiSub = null;
        if (!section.isEmpty()) one(section, true); else if (t == 0) talkPage(); else if (t == 1) list(); else if (t == 2) { section = "roster"; one("roster", true); section = ""; } else if (t == 3) phone(); else link();
        scroll.scrollTo(0, 0); scroll.post(() -> { if (tab == 0 && chat.getChildCount() > 0) down(); });
    }
    private void hide() { View f = getCurrentFocus(); if (f != null) getSystemService(InputMethodManager.class).hideSoftInputFromWindow(f.getWindowToken(), 0); }
    private final Runnable tick = new Runnable() { @Override public void run() { if (again != null && !scroll.isPressed()) again.run(); Net.UI.postDelayed(this, 15000); } };
    private void note(String s) { Toast.makeText(this, s, Toast.LENGTH_LONG).show(); }

    // ── talk ──
    private void talkViews() {
        orb = new Orb(this); orb.setOnClickListener(v -> { orb.poke(); talk(); }); who = Ui.text(this, "JARVIS", 13, Ui.CYAN, Ui.disp); who.setGravity(Gravity.CENTER); who.setLetterSpacing(.2f); say = Ui.text(this, "Tap me and speak.", 17, Ui.DIM, Ui.body); say.setGravity(Gravity.CENTER); needBox = Ui.col(this); chat = Ui.col(this);
    }
    private void talkPage() {
        for (View v : new View[]{orb, who, say, needBox, chat}) if (v.getParent() != null) ((ViewGroup) v.getParent()).removeView(v);
        LinearLayout.LayoutParams o = Ui.size(230, 230); o.gravity = Gravity.CENTER_HORIZONTAL; page.addView(orb, o); page.addView(who, Ui.wide(0)); page.addView(say, Ui.wide(6)); lang = Ui.text(this, Voice.called(), 14, Ui.DIM, Ui.body); lang.setGravity(Gravity.CENTER); lang.setPadding(Ui.dp(14), Ui.dp(9), Ui.dp(14), Ui.dp(9)); lang.setContentDescription("The language you speak: " + Voice.called()); lang.setBackground(Ui.press(Ui.glass(0, Ui.EDGE, 16))); lang.setOnClickListener(v -> { String[] n = new String[Voice.TONGUES.length]; int at = 0; for (int i = 0; i < n.length; i++) { n[i] = Voice.TONGUES[i][1]; if (Voice.TONGUES[i][0].equals(Voice.code())) at = i; } new android.app.AlertDialog.Builder(this).setTitle("The language you speak").setSingleChoiceItems(n, at, (d, i) -> { Net.P.edit().putString("tongue", Voice.TONGUES[i][0]).apply(); lang.setText(n[i]); d.dismiss(); }).show(); }); LinearLayout.LayoutParams lp = Ui.size(-2, -2); lp.gravity = Gravity.CENTER_HORIZONTAL; lp.topMargin = Ui.dp(8); page.addView(lang, lp); page.addView(needBox, Ui.wide(6)); page.addView(chat, Ui.wide(6)); answers = chat;
        if (chat.getChildCount() == 0) { Ui.Grid g = new Ui.Grid(this, 150, 8); for (String q : Net.known() ? new String[]{"What's on today?", "Any threats?", "How is my PC?", "Top headlines", "What needs my decision?", "Weather tomorrow"} : new String[]{"Weather today", "Top headlines", "Torch on", "What's on my agenda?", "Any earthquakes?", Brain.ready() ? "Explain black holes simply" : "Battery of my phone"}) { TextView t = Ui.text(this, q, 16, Ui.INK, Ui.body); t.setGravity(Gravity.CENTER); t.setPadding(Ui.dp(10), Ui.dp(12), Ui.dp(10), Ui.dp(12)); t.setMinHeight(Ui.dp(48)); t.setBackground(Ui.press(Ui.glass(0xD907121F, Ui.EDGE, 14))); t.setOnClickListener(v -> order(q, false, false)); g.addView(t); } if (Brain.mine() == null && Brain.cant() == null) g.addView(Ui.button(this, "AN AI FOR THIS PHONE", Ui.agent("vision"), () -> one("p_brain", true))); quick = g; page.addView(g, Ui.wide(14)); }
    }
    private View quick;
    private void talk() {
        if (voice.speaking) { voice.hush(); return; } if (voice.listening) { voice.done(); return; }
        if (!Here.may(Manifest.permission.RECORD_AUDIO)) { requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 1); return; }
        if (tab != 0 && section.isEmpty()) tab(0); hide(); voice.listen();
    }
    private String askedFor = "";
    @Override public void onRequestPermissionsResult(int n, String[] p, int[] r) {
        super.onRequestPermissionsResult(n, p, r); boolean ok = r.length > 0 && r[0] == PackageManager.PERMISSION_GRANTED;
        if (n == 1) { if (ok) voice.listen(); else note("Without the microphone you can still write to me."); }
        else if (n == 2) { if (!ok) note("That needs the permission. You can allow it in the phone's settings."); else if (!askedFor.isEmpty()) order(askedFor, byVoice, askedHere); else if (!section.isEmpty()) one(section, true); askedFor = ""; }
        else if (n == 3) { Stay.set(this, ok); if (!ok) note("Without notifications BUCS can't tell you about alerts, so it does not stay connected."); tab(4); }
    }
    @Override public void text(String s, boolean last) { if (isFinishing()) return; if (last) { say.setText(""); order(s, true, false); } else { say.setText("“" + s + "”"); say.setTextColor(Ui.INK); } }
    @Override public void state(String s) { for (Orb o : new Orb[]{orb, small}) { o.voice = s; o.invalidate(); } if (s.equals("listen")) { say.setText("Listening…"); say.setTextColor(Ui.CYAN); orb.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY); } else if (s.isEmpty() && "Listening…".contentEquals(say.getText())) say.setText(""); status(); }
    @Override public void level(float v) { orb.level = small.level = v; }
    @Override public void sorry(String s) { say.setText(s); say.setTextColor(Ui.DIM); if (tab != 0) note(s); }

    private void bubble(LinearLayout to, String name, String text, int color, boolean right, java.util.function.Consumer<TextView> keep) {
        LinearLayout k = Ui.card(this); k.setBackground(Ui.glass(right ? 0x2600D9FF : 0xD907121F, Ui.mix(color, .4f), 16)); if (!name.isEmpty()) k.addView(Ui.kicker(this, name, color)); TextView t = Ui.text(this, text, 17, Ui.INK, Ui.body); t.setTextIsSelectable(true); k.addView(t, Ui.wide(name.isEmpty() ? 0 : 5)); LinearLayout.LayoutParams p = Ui.wide(9); if (right) p.leftMargin = Ui.dp(48); else p.rightMargin = Ui.dp(22); to.addView(k, p);
        while (to.getChildCount() > 60) to.removeViewAt(0); if (keep != null) keep.accept(t); if (to == chat && tab == 0) down(); else show(k);
    }
    /** An answer that grows: the page follows as long as its end is in view. Somebody who reads elsewhere stays there. */
    private void grow(TextView t, String s) {
        View k = (View) t.getParent(); int[] a = new int[2], b = new int[2]; k.getLocationOnScreen(a); scroll.getLocationOnScreen(b);
        boolean end = k.isAttachedToWindow() && a[1] + k.getHeight() <= b[1] + scroll.getHeight() + Ui.dp(40); t.setText(s); if (end) show(k);
    }
    /** On a page with more above it: what was asked for comes into view by itself. */
    private static void show(View v) { v.post(() -> { if (v.isAttachedToWindow()) v.requestRectangleOnScreen(new Rect(0, 0, v.getWidth(), v.getHeight()), true); }); }
    /** The keyboard takes half of the page, and Android keeps only the box with the cursor in view. What belongs to it comes too: its whole card, or as much below it as there is room for. The order bar and the tabs make room as long as a box of the page is written in. */
    private void room(boolean bring) {
        if (bars()) { scroll.post(() -> room(true)); return; }          // once more when the page has its new height
        if (!bring || !writing()) return; View f = getCurrentFocus(), all = scroll.getChildAt(0), p;
        int room = scroll.getHeight(); View c = f; for (p = (View) c.getParent(); p != all && p.getHeight() <= room; p = (View) p.getParent()) c = p;
        int h = p != all && (c == f || p != page) ? Math.min(room, p.getHeight() - c.getTop()) : c.getHeight(); c.requestRectangleOnScreen(new Rect(0, 0, c.getWidth(), Math.max(h, c.getHeight())), true);
    }
    /** A box of the page is written in, with a keyboard that takes room. */
    private boolean writing() { View f = getCurrentFocus(), p = f; while (p != null && p != scroll) p = p.getParent() instanceof View ? (View) p.getParent() : null; return p != null && f instanceof EditText && keys(); }
    /** The order bar and the tabs, and on a very low screen the head: there, or out of the way. This is decided before Android lays the page out: with no height left at all it would take the cursor out of the box. */
    private boolean bars() {
        if (foot == null) return false; boolean in = writing(), low = in && getResources().getDisplayMetrics().heightPixels - keyboard < Ui.dp(140); int see = in ? View.GONE : View.VISIBLE, up = low ? View.GONE : View.VISIBLE; if (bar.getVisibility() == see && head.getVisibility() == up) return false;
        bar.setVisibility(see); foot.setVisibility(see); head.setVisibility(up); return true;
    }
    /** The keyboard takes room. One that floats takes none: then nothing has to step aside, and nothing would tell when it closes. */
    private boolean keys() { return keyboard > Ui.dp(120); }
    private static void tell(TextView m, String s) { m.setText(s); show(m); }
    /** To the end, without taking the focus from the input box. */
    private void down() { scroll.post(() -> { if (chat.getParent() == page) scroll.scrollTo(0, scroll.getChildAt(0).getHeight()); }); }
    private void busy(boolean on) { orb.busy = small.busy = on; orb.invalidate(); small.invalidate(); }
    private void colour(String a) { int c = Ui.agent(a); orb.color = small.color = c; who.setTextColor(c); who.setText(a.equalsIgnoreCase("widow") ? "BLACK WIDOW" : a.toUpperCase(Locale.ROOT)); }

    /** Where an answer may still be seen: on the page it was asked on, or else under TALK. */
    private LinearLayout at(LinearLayout to) { return to == chat || to.isAttachedToWindow() ? to : chat; }

    /** Every order goes through here: the phone first, then the PC. here = it comes from a button or box of THIS PHONE, so the phone is meant. */
    private void order(String s, boolean aloud, boolean here) {
        if (s.startsWith("@")) { agent = s.substring(1); colour(agent); section = ""; tab(0); note("You talk to " + who.getText() + "."); return; }
        if (quick != null) { if (quick.getParent() != null) ((ViewGroup) quick.getParent()).removeView(quick); quick = null; } if (answers == null) { if (section.isEmpty()) tab(0); else answers = chat; } LinearLayout to = answers; byVoice = aloud; bubble(to, "", s, Ui.CYAN, true, null); busy(true); hide();
        boolean pc = Net.known(); String mine = Chat.mine(s); int my = stops; if (mine != null && (Brain.ready() || !pc) && !grave(mine)) { aim(mine, s, to, aloud); return; }
        if ((!pc || mine != null || Brain.always() && to == chat && agent.isEmpty()) && grave(mine != null ? mine : s)) { think(mine != null ? mine : s, to, aloud, false); return; }
        Net.BG.execute(() -> {
            Orders.Did d; try { d = Orders.run(this, s, pc && !here); } catch (RuntimeException e) { d = new Orders.Did("That did not work on this phone."); } Orders.Did did = d;
            Net.UI.post(() -> {
                if (isDestroyed()) return; if (my != stops) { rest(); return; }
                boolean ai = Brain.ready() && Chat.cant(s) == null, talk = did != null && did.none && !pc && ai && s.trim().split("\\s+").length > 2;      // "start a story about dragons" is no app
                if (did != null && !talk) did(did, s, to, aloud, here); else if (!pc && Brain.ready() || Brain.always() && to == chat && agent.isEmpty() && ai && !Chat.forPc(s) && !Chat.job(s)) think(s, to, aloud, false); else if (!pc) { rest(); bubble(at(to), "SIDEKICK", "That needs your PC, where your agents live. Connect it once under LINK. On its own this phone can do weather, news, earthquakes, calendar, notes, timers, alarms, calls, maps, torch and apps." + (Brain.cant() == null ? " Or give the phone an AI of its own." : ""), Ui.CYAN, false, null); if (Brain.cant() == null) getOne(at(to)); tellNo("That needs your PC.", aloud); }
                else toPc(s, to, aloud);
            });
        });
    }
    /** Somebody needs a person. That comes before everything, also before a web search, and without any model. */
    static boolean grave(String s) { if (!Chat.crisis(s)) return false; String[] w = Words.read(s, false); return w == null || w[0].matches("search|go"); }
    /** "Ask my phone …": first what the app does itself, then its AI. */
    private void aim(String mine, String s, LinearLayout to, boolean aloud) {
        int my = stops; Net.BG.execute(() -> {
            Orders.Did d; try { d = Orders.run(this, mine, false); } catch (RuntimeException e) { d = null; } Orders.Did did = d == null || d.none ? null : d;
            Net.UI.post(() -> { if (isDestroyed()) return; if (my != stops) { rest(); return; } if (did != null) did(did, mine, to, aloud, true); else if (Brain.ready()) think(mine, to, aloud, false); else { rest(); String no = Brain.cant(); bubble(at(to), "THIS PHONE", no != null ? no : "There is no AI on this phone yet. You can get one here, once.", Ui.GREEN, false, null); if (no == null) getOne(at(to)); tellNo(no != null ? no : "There is no AI on this phone yet.", aloud); } });
        });
    }
    private void toPc(String s, LinearLayout to, boolean aloud) {
        int my = stops; posting++; Net.post("/api/command", Net.obj("text", s, "source", "ui", "speak", false, "agent", agent.isEmpty() ? JSONObject.NULL : agent), r -> {
            posting--; if (isDestroyed()) return; if (r.optBoolean("away") && App.seen > 0) { if (my != stops) rest(); else alone(r, s, to, aloud); return; }
            if (!r.optBoolean("ok")) { rest(); bubble(at(to), "BUCS", r.optString("error", "That did not work."), Ui.RED, false, null); tellNo(r.optString("error", "That did not work."), aloud); return; }
            Turn t = new Turn(); t.box = to; t.aloud = aloud || loud(); t.stops = my; String id = r.optString("id"); turns.put(id, t); List<JSONObject> l = early.remove(id); if (l != null) for (JSONObject m : l) heard(m); if (posting == 0) early.clear();
            if (!Net.live) { Net.link(); Net.UI.postDelayed(() -> { if (turns.containsKey(id) && t.el == null && !Net.live && !t.told && !isDestroyed()) { t.told = true; bubble(at(to), "BUCS", "Your PC took the order, but the line to it is broken: " + Net.why + " The answer comes when it is back.", Ui.ORANGE, false, null); } }, 9000); }
        });
    }
    /** The phone did it. */
    private void did(Orders.Did did, String s, LinearLayout to, boolean aloud, boolean here) {
        rest(); LinearLayout box = at(to); bubble(box, "THIS PHONE", did.say, Ui.GREEN, false, null);
        if (did.perm != null) { askedFor = s; askedHere = here; requestPermissions(new String[]{did.perm}, 2); return; }
        if (did.open != null) { TextView o = Ui.button(this, "OPEN IT", Ui.CYAN, () -> one(did.open, true)); LinearLayout.LayoutParams p = Ui.size(-2, 46); p.topMargin = Ui.dp(6); box.addView(o, p); }
        if ((aloud || loud()) && App.seen > 0) voice.say(did.say, aloud ? this::next : null);
    }
    /** The PC is off or out of reach, so it never got the order: what this phone can do itself, it does. */
    static final String AWAY = "Your PC does not answer, so the AI on this phone does.";
    private void alone(JSONObject r, String s, LinearLayout to, boolean aloud) {
        if (grave(s)) { think(s, to, aloud, false); return; }
        int my = stops; Net.BG.execute(() -> {
            Orders.Did d; try { d = Orders.run(this, s, false); } catch (RuntimeException e) { d = null; } Orders.Did did = d == null || d.none ? null : d;
            Net.UI.post(() -> { if (isDestroyed()) return; if (my != stops) { rest(); return; } if (did != null) did(did, s, to, aloud, true); else if (Brain.ready() && !Chat.forPc(s)) { bubble(at(to), "BUCS", AWAY, Ui.ORANGE, false, null); think(s, to, aloud, false); } else { rest(); bubble(at(to), "BUCS", r.optString("error"), Ui.RED, false, null); tellNo(r.optString("error"), aloud); } });
        });
    }
    private void rest() { if (posting == 0) early.clear(); busy(posting > 0 || thinking || !turns.isEmpty()); }
    // ── the AI on this phone ──
    private void getOne(LinearLayout box) { TextView o = Ui.button(this, "AN AI FOR THIS PHONE", Ui.agent("vision"), () -> one("p_brain", true)); LinearLayout.LayoutParams p = Ui.size(-2, 46); p.topMargin = Ui.dp(6); box.addView(o, p); }
    /** The phone's own AI answers. sure = the person wants its answer although it can only guess. Its words are shown and spoken, nothing else: they never become an order. */
    private void think(String q, LinearLayout to, boolean aloud, boolean sure) {
        int c = Ui.agent("vision"); boolean help = !sure && Chat.crisis(q), job = !sure && !help && Chat.job(q), loud = aloud || loud(); String no = sure ? null : help ? HELP : job ? "The phone can do that itself, without the AI." : Chat.cant(q); LinearLayout box = at(to);
        if (no != null) {
            if (help) Brain.stop();                                          // a story that was asked for before must not talk over this
            rest(); bubble(box, "AI on this phone", no, Ui.ORANGE, false, null); Ui.Grid g = new Ui.Grid(this, 130, 8); if (help) g.addView(Ui.button(this, "CALL 14416", Ui.GREEN, () -> { try { startActivity(new Intent(Intent.ACTION_DIAL, Uri.parse("tel:14416"))); } catch (ActivityNotFoundException e) { note("This phone has no app for calls. The number is 14416."); } })); if (job) g.addView(Ui.button(this, "DO IT", Ui.GREEN, () -> order(q, false, true))); if (!help) g.addView(Ui.button(this, "ASK ANYWAY", c, () -> think(q, box, false, true))); if (Net.known() && Net.live && !job) g.addView(Ui.button(this, "ASK THE PC", Ui.CYAN, () -> { busy(true); toPc(q, box, false); }));
            box.addView(g, Ui.wide(6)); if (box == chat && tab == 0) down(); else show(g); if (loud && App.seen > 0) voice.say(no, aloud ? this::next : null); return;
        }
        colour("vision"); who.setText("AI ON THIS PHONE"); LinearLayout[] in = {box}; TextView[] el = {null}; int[] at = {0}; String[] have = {""}; boolean[] spoke = {false};
        Brain.ask(q, new Brain.Out() {
            private void here() { if (at(in[0]) != in[0]) { in[0] = chat; el[0] = null; } }                       // the page was left: the answer goes on under TALK
            @Override public void state(String s) { if (isDestroyed()) return; if (!have[0].isEmpty()) { have[0] = ""; at[0] = 0; spoke[0] = false; } say.setText(s); say.setTextColor(Ui.DIM); if (aiSub != null) aiSub.setText(s); }
            @Override public void more(String all) {
                if (isDestroyed()) return; here(); if (have[0].isEmpty()) { say.setText(""); if (aiSub != null) aiSub.setText(AISUB); } have[0] = all;
                if (el[0] == null) bubble(in[0], "AI on this phone · can be wrong", all, c, false, e -> el[0] = e); else { boolean low = in[0] == chat && tab == 0 && scroll.getChildAt(0).getHeight() - scroll.getHeight() - scroll.getScrollY() < Ui.dp(90); if (low) { el[0].setText(all); down(); } else grow(el[0], all); }
                int n = Chat.spoken(all, at[0]); if (loud && !voice.listening && n > at[0] && App.seen > 0) { voice.part(all.substring(at[0], n), !spoke[0], false, null); spoke[0] = true; at[0] = n; }
            }
            @Override public void end(String text, String w) {
                thinking = false; if (isDestroyed()) return; rest(); status(); here(); say.setText(""); if (aiSub != null) aiSub.setText(AISUB); String all = text.isEmpty() ? have[0] : text, why = Brain.why(w);
                if (!all.isEmpty() && !all.equals(have[0]) || el[0] == null && !all.isEmpty()) more(all); if (all.isEmpty() && why.isEmpty()) why = "It had no answer. Please ask in other words.";
                boolean claims = !Chat.writes(q) && Chat.claims(all); if (claims) why = (why + " Nothing was done: the AI on this phone only talks.").trim(); boolean care = !all.isEmpty() && Chat.care(q); if (care) why = (why + " " + CARE).trim(); Models.M m = Brain.mine(); if (!all.isEmpty() && !weakTold && m != null && Chat.weak(m, q)) { weakTold = true; why = (why + " " + m.name + " is weak in Indian languages, so check this." + (Models.fits(Models.of("best"), Brain.memory()) ? " BEST is much better in Hindi and Telugu." : "")).trim(); } if (!why.isEmpty()) bubble(in[0], "AI on this phone", why, Ui.ORANGE, false, null);
                if (w.endsWith("long")) { LinearLayout b = in[0]; String l = Chat.tongue(all), on = l.isEmpty() ? "go on" : "go on in " + l; TextView g = Ui.button(Main.this, "GO ON", c, () -> think(on, b, false, true)); LinearLayout.LayoutParams p = Ui.size(-2, 46); p.topMargin = Ui.dp(6); b.addView(g, p); }
                if (loud && spoke[0] && w.equals("stopped")) voice.hush();
                if (loud && !voice.listening && !w.equals("stopped") && App.seen > 0) voice.part((all.length() > at[0] ? all.substring(at[0]) : all.isEmpty() ? why : "") + (claims ? " But nothing was done: the AI on this phone only talks." : "") + (care ? " " + CARE : ""), !spoke[0], true, aloud ? Main.this::next : null);
            }
        });
        thinking = Brain.busy(); busy(thinking); status();
    }
    static final String HELP = "This is too important for a small AI. Please talk to somebody now: in India call Tele-MANAS, 14416, free, day and night, in 20 languages. In danger call 112. In other countries: findahelpline.com. You don't have to go through this alone.";
    static final String CARE = "Don't rely on this for your health: ask a doctor or a pharmacist. In an emergency call 112.";
    private boolean weakTold;
    private static final String AISUB = "private · works without internet";
    private void aiHeard() { if (aiBox == null || !aiBox.isAttachedToWindow()) return; String s = aiNow(); if (!s.equals(aiState)) aiDraw(); else if (aiLine != null) aiLine.setText(aiLoad()); }
    private String aiNow() { StringBuilder b = new StringBuilder(); for (Models.M m : Models.ALL) b.append(Brain.has(m)).append(Brain.part(m) > 0).append(Brain.safe(m)).append(Brain.speed(m)); return b.append(Fetch.now).append(Fetch.checking).append(Fetch.no).append(Brain.mine()).toString(); }
    private static String aiLoad() { Models.M m = Fetch.now; return m == null ? "" : Fetch.checking ? "Checking that every byte is right…" : String.format(Locale.ROOT, "%d%% · %.0f of %.0f MB. You can close the app.", 100 * Fetch.done / m.bytes, Fetch.done / 1e6, m.bytes / 1e6); }
    /** The page of the AI on this phone. */
    private void aiPage(TextView sub) {
        aiBox = Ui.col(this); page.addView(aiBox); aiDraw(); aiSub = sub; sub.setText(AISUB); LinearLayout out = Ui.col(this); answers = out; int c = Ui.agent("vision"); if (Brain.cant() != null) { sub.setText("not on this phone"); page.addView(out, Ui.wide(4)); return; }
        EditText f = Ui.field(this, "Ask the AI on this phone", null); Ui.enter(f, () -> { String s = f.getText().toString().trim(); if (!s.isEmpty()) { f.setText(""); aiAsk(s); } });
        page.addView(f, Ui.wide(16)); Ui.Grid g = new Ui.Grid(this, 150, 8); for (String q : new String[]{"Explain black holes simply", "What to pack for two rainy days", "Three quick dinner ideas", "Write a birthday wish for a friend"}) { TextView b = Ui.button(this, q, c, () -> aiAsk(q)); b.setTypeface(Ui.body); b.setTextSize(15); g.addView(b); } page.addView(g, Ui.wide(8));
        page.addView(Ui.button(this, "NEW TOPIC", Ui.DIM, () -> { Brain.stop(); Brain.forget(); out.removeAllViews(); note("It has forgotten what was said."); }), Ui.wide(8)); page.addView(out, Ui.wide(4));
        LinearLayout k = Ui.card(this); k.addView(Ui.kicker(this, "How it behaves", Ui.CYAN)); k.addView(toggle("Let it answer under TALK even when the PC is connected", "ai_always", false, null)); k.addView(toggle("Allow the download over mobile data and limited connections", "ai_mobile", false, null)); page.addView(k, Ui.wide(14));
        page.addView(info("What it can do", "Explain, write, translate, sum up and give ideas, without internet. What you write to it and its answers stay on this phone and are not saved. When you speak, the phone's speech service hears you first, and it may use the internet. It listens for English, so type your question in Hindi, Telugu or another language. The AI runs on the phone's processor, so it needs battery and warms the phone."), Ui.wide(10));
        page.addView(info("What it can't do", "It is a small model: it makes mistakes, also when it sounds sure. It knows nothing of today, and what it knows can be out of date. It only talks. Timers, notes, calls, weather and headlines are done by the app itself; your ten agents live on your PC."), Ui.wide(10));
        page.addView(Ui.button(this, "LICENCES", Ui.DIM, () -> { String s; try { s = new String(Net.drain(getAssets().open("notices.txt")), StandardCharsets.UTF_8); } catch (IOException e) { s = "The list is missing."; } new android.app.AlertDialog.Builder(this).setMessage(s).setPositiveButton("CLOSE", null).show(); }), Ui.wide(10));
    }
    private void aiAsk(String q) { if (!Brain.ready() && !Chat.crisis(q)) { note(Brain.cant() == null ? "Get a model first: one press above." : Brain.cant()); return; } hide(); if (answers == null) answers = chat; bubble(answers, "", q, Ui.CYAN, true, null); think(q, answers, false, false); }
    private void aiDraw() {
        LinearLayout to = aiBox; to.removeAllViews(); aiState = aiNow(); aiLine = null; int c = Ui.agent("vision"); String no = Brain.cant(); long mem = Brain.memory(); Models.M mine = Brain.mine(), best = Models.best(mem);
        if (no != null) { LinearLayout k = Ui.card(this); k.addView(Ui.text(this, no, 16, Ui.INK, Ui.body)); to.addView(k, Ui.wide(14)); return; }
        JSONArray a = new JSONArray(); a.put(Here.fig("in use", mine == null ? "none yet" : mine.name)); a.put(Here.fig("speed here", mine == null || Brain.speed(mine) <= 0 ? "not measured" : String.format(Locale.ROOT, "%.0f words/s", Math.max(1, Brain.speed(mine) * .75f)))); a.put(Here.fig("memory", String.format(Locale.ROOT, "%.1f GB", mem / 1e9))); to.addView(Blocks.figures(this, a, c), Ui.wide(14));
        if (!Fetch.no.isEmpty()) { LinearLayout k = Ui.card(this); k.setBackground(Ui.glass(0x26FF8A1F, Ui.ORANGE, 16)); k.addView(Ui.text(this, Fetch.no, 16, Ui.INK, Ui.body)); to.addView(k, Ui.wide(10)); }
        for (Models.M m : Models.ALL) {
            boolean has = Brain.has(m), fits = Models.fits(m, mem), loading = Fetch.now == m, use = m == mine; LinearLayout k = Ui.card(this); if (use) k.setBackground(Ui.glass(0xD907121F, c, 16));
            k.addView(Ui.kicker(this, m.name + " · " + m.size() + (use ? " · in use" : has ? " · on this phone" : m == best ? " · right for this phone" : ""), use ? Ui.GREEN : m == best ? c : Ui.DIM)); k.addView(Ui.text(this, m.by, 17, Ui.INK, Ui.bold), Ui.wide(7)); k.addView(Ui.text(this, fits ? m.what : "Needs a phone with " + m.gb + " GB of memory.", 15, Ui.DIM, Ui.body), Ui.wide(4));
            if (has && Brain.safe(m)) k.addView(Ui.text(this, "It was interrupted before, so it runs in the slow and careful way.", 14.5f, Ui.ORANGE, Ui.body), Ui.wide(6));
            if (loading) { aiLine = Ui.text(this, aiLoad(), 15.5f, Ui.CYAN, Ui.body); k.addView(aiLine, Ui.wide(9)); }
            LinearLayout r = Ui.row(this); if (loading) r.addView(Ui.button(this, "PAUSE", Ui.ORANGE, Fetch::stop), Ui.part(1, 0));
            else if (!has && fits) r.addView(Ui.button(this, (Brain.part(m) > 0 ? "GO ON: " + Math.round((m.bytes - Brain.part(m)) / 1e6) + " MB" : "GET IT: " + m.size()), m == best ? c : Ui.CYAN, () -> aiGet(m)), Ui.part(1, 0));
            else if (has && !use) r.addView(Ui.button(this, "USE IT", Ui.GREEN, () -> Brain.use(m)), Ui.part(1, 0)); else if (use && Brain.safe(m)) r.addView(Ui.button(this, "TRY FULL SPEED", Ui.CYAN, () -> Brain.fast(m)), Ui.part(1, 0));
            if (!loading && (has || Brain.part(m) > 0)) r.addView(Ui.button(this, "DELETE", Ui.RED, () -> { if (!sureOf.equals(m.id) || System.currentTimeMillis() - shown > 5000) { sureOf = m.id; shown = System.currentTimeMillis(); note("Press again to delete " + m.name + ". You can get it again later."); return; } sureOf = ""; if (!Brain.delete(m)) note("It could not be deleted."); }), Ui.part(1, r.getChildCount() > 0 ? 8 : 0));
            if (r.getChildCount() > 0) k.addView(r, Ui.wide(11)); to.addView(k, Ui.wide(10));
        }
    }
    private String sureOf = "";
    private void aiGet(Models.M m) {
        if (Fetch.now != null) { note("One download at a time."); return; } if (Here.net().equals("none")) { note("The phone is not online."); return; }
        if (Fetch.metered() && !Net.P.getBoolean("ai_mobile", false)) { note(Here.net().equals("mobile") ? "You are on mobile data. Use Wi-Fi, or allow mobile data below." : "Android counts this connection as limited, like a hotspot. Use another Wi-Fi, or allow it below."); return; }
        if (Build.VERSION.SDK_INT >= 33 && !Here.may(Manifest.permission.POST_NOTIFICATIONS)) requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 4); Fetch.start(this, m);
    }
    /** After a pause: what became of the orders that were still open? */
    private void missed() {
        if (turns.isEmpty() || !Net.known()) return; Set<String> open = new HashSet<>(turns.keySet());
        Net.get("/api/engine", d -> {
            if (!d.optBoolean("ok") || isDestroyed()) return; for (String k : new String[]{"recent", "active"}) { JSONArray a = d.optJSONArray(k); for (int i = 0; a != null && i < a.length(); i++) { JSONObject c = a.optJSONObject(i); if (c != null && open.remove(c.optString("id")) && c.optString("stage").matches("done|failed|error|cancelled")) heard(c); } }
            for (String id : open) { Turn t = turns.remove(id); if (t != null) bubble(at(t.box), "BUCS", "The answer is no longer available. Please ask again.", Ui.ORANGE, false, null); } rest();
        });
    }
    private static boolean loud() { return Net.P.getBoolean("loud", false); }
    /** Also a "no" is said, and the talk goes on. */
    private void tellNo(String why, boolean aloud) { if ((aloud || loud()) && App.seen > 0) voice.say(why, aloud ? this::next : null); }
    private void next() { if (byVoice && Net.P.getBoolean("talkon", true) && !isFinishing() && App.seen > 0) voice.listen(); }
    private void heard(JSONObject m) {
        String id = m.optString("id"); Turn t = turns.get(id); if (t == null) { if (posting > 0) { if (!early.containsKey(id)) early.put(id, new ArrayList<>()); early.get(id).add(m); if (early.size() > 40) early.clear(); } return; }
        String a = m.optString("agent", "jarvis"), stage = m.optString("stage"), txt = ""; if (at(t.box) != t.box) { t.box = chat; t.el = null; }
        if (!a.isEmpty() && !a.equals("null")) colour(a);
        if (stage.equals("progress") && !m.optString("detail").isEmpty()) { say.setText(m.optString("detail")); say.setTextColor(Ui.DIM); }
        if (stage.equals("delta")) { double ms = m.optDouble("t_ms", 0); if (ms <= t.last) return; t.last = ms; t.buf.append(m.optString("text")); txt = t.buf.toString().trim(); }      // pieces; a new line repeats old ones
        else if (!m.isNull("reply")) { txt = m.optString("reply").trim(); String all = t.buf.toString().trim(); if (all.length() > txt.length() && all.startsWith(txt)) txt = all; }      // the last message holds only the first 600 letters
        if (!txt.isEmpty()) { if (t.el == null) bubble(t.box, who.getText().toString(), txt, orb.color, false, e -> t.el = e); else grow(t.el, txt); }
        if (stage.matches("done|failed|error|cancelled")) { turns.remove(id); rest(); say.setText(""); boolean done = stage.equals("done"); if (!done && txt.isEmpty()) bubble(t.box, "BUCS", m.optString("error").isEmpty() || m.isNull("error") ? "Stopped." : m.optString("error"), Ui.ORANGE, false, null); if (done && m.optString("reply").length() >= 600) whole(id, t, txt); else if (done) aloud(t, txt); else if (!stage.equals("cancelled")) aloud(t, !txt.isEmpty() ? txt : m.isNull("error") || m.optString("error").isEmpty() ? "That did not work." : m.optString("error")); needs(); }
    }
    private void aloud(Turn t, String txt) { if (t.aloud && t.stops == stops && App.seen > 0) voice.say(txt, byVoice ? this::next : null); }
    /** The line carries only the first 600 letters of a long answer, and pieces may have been missed: the whole one is asked for once. */
    private void whole(String id, Turn t, String have) {
        Net.get("/api/mobile/reply/" + id, d -> {
            if (isDestroyed()) return; String all = d.optString("reply").trim(), txt = d.optBoolean("ok") && all.length() >= 590 ? all : have + "\n… (shortened)";
            if (t.el != null) grow(t.el, txt); aloud(t, txt);
        });
    }
    @Override public void hear(JSONObject m) {
        String t = m.optString("type"); if (t.equals("out")) { me = new JSONObject(); need = null; needDraw(); status(); note("This phone's sign-in has ended. Scan the code on your PC again: LINK."); if (tab == 4 && section.isEmpty()) tab(4); return; }
        if (t.equals("line")) { status(); if (m.optBoolean("on")) { mine(); missed(); if (again != null) again.run(); } return; }
        if (t.equals("cmd")) heard(m);
        if (again != null && (section.equals("shared") && (t.matches("computeruse|swarm|hyperdrive|talk") || t.equals("cmd") && m.optString("stage").matches("received|done|failed|cancelled")) || section.equals("together") && t.matches("tray|mobile"))) { Runnable r = again; Net.UI.removeCallbacks(fresh); fresh = r; Net.UI.postDelayed(r, 700); }
        if (t.equals("ringing")) { bell(m.optBoolean("on")); return; }
        if (t.matches("talk|computeruse|hyperdrive|mobile|agentos")) { Net.UI.removeCallbacks(looking); Net.UI.postDelayed(looking, 300); }
    }
    private android.app.AlertDialog bell; private Runnable fresh = () -> { };
    private final Runnable looking = this::needs;
    private void status() { boolean k = Net.known(); int c = !k ? Ui.DIM : Net.live ? Ui.GREEN : Ui.ORANGE; pill.setText(!k ? "THIS PHONE" : Net.live ? "● LIVE" : "○ NO PC"); pill.setTextColor(c); pill.setBackground(Ui.glass(Ui.mix(c, .10f), Ui.mix(c, .4f), 14)); stop.setVisibility(k || thinking || voice.speaking || voice.listening ? View.VISIBLE : View.GONE); }
    private static boolean good(JSONObject s) { JSONArray g = s.optJSONArray("groups"); if (g == null || g.length() == 0) return false; for (int i = 0; i < g.length(); i++) if (g.optJSONObject(i) == null || g.optJSONObject(i).optJSONArray("items") == null) return false; else { JSONArray l = g.optJSONObject(i).optJSONArray("items"); for (int j = 0; j < l.length(); j++) if (l.optJSONObject(j) == null || l.optJSONObject(j).optString("key").isEmpty()) return false; } return true; }
    private void mine() {
        Net.get("/api/mobile", d -> { if (isDestroyed()) return; if (d.optBoolean("ok")) { me = d; needs(); if (!listed) Net.get("/api/mobile/sections", s -> { if (!s.optBoolean("ok") || !good(s)) return; listed = true; if (s.toString().equals(Net.P.getString("sections", ""))) return; sections = s; Net.P.edit().putString("sections", s.toString()).apply(); if (tab == 1 && section.isEmpty() && find.isEmpty() && !isDestroyed()) tab(1); }); } if (tab == 4 && section.isEmpty() && !inside) tab(4); });      // the PC may have learned new sections since
    }
    private void stopAll() { stops++; voice.drop(); say.setText(""); boolean here = thinking; if (here) Brain.stop(); if (!Net.known()) { rest(); return; } Net.post("/api/connection/stop", Net.obj(), r -> { JSONArray s = r.optJSONArray("stopped"); note(!r.optBoolean("ok") ? here ? "The AI on this phone is stopped. Your PC does not answer, so nothing could be stopped there." : "NOT stopped: " + r.optString("error") : (s == null || s.length() == 0) && !here ? "Nothing was running." : "Stopped."); rest(); }); }

    // ── what waits for a yes ──
    private void needs() {
        if (!me.optBoolean("hands")) { need = null; needDraw(); return; }
        Net.get("/api/connection", d -> { JSONObject n = d.optJSONObject("waiting"); if (n != null && need != null && n.optString("id").equals(need.optString("id")) && n.optString("text").equals(need.optString("text"))) return; need = n; needDraw(); });
    }
    private void needDraw() {
        needBox.removeAllViews(); orb.ask = small.ask = need != null; nav[0].setText(need != null ? "TALK ●" : "TALK"); if (need == null) return; boolean q = need.optString("kind").equals("question"); String id = need.optString("id");
        LinearLayout k = Ui.card(this); k.setBackground(Ui.glass(0x26FF8A1F, Ui.ORANGE, 16)); k.addView(Ui.kicker(this, "Needs your yes", Ui.ORANGE)); k.addView(Ui.text(this, need.optString("text"), 17, Ui.INK, Ui.body), Ui.wide(6)); EditText e = q ? Ui.field(this, "Your answer", null) : null; if (q) { k.addView(e, Ui.wide(8)); Ui.enter(e, () -> { String s = e.getText().toString().trim(); if (!s.isEmpty()) { hide(); decide(id, true, s); } }); }
        LinearLayout r = Ui.row(this); r.addView(Ui.button(this, q ? "SEND ANSWER" : "YES", Ui.GREEN, () -> decide(id, true, q ? e.getText().toString().trim() : "")), Ui.part(1, 0)); r.addView(Ui.button(this, "NO", Ui.RED, () -> decide(id, false, "")), Ui.part(1, 8)); k.addView(r, Ui.wide(10)); needBox.addView(k);
    }
    private void decide(String id, boolean yes, String text) { need = null; needDraw(); Net.post("/api/sidekick/decide", Net.obj("id", id, "yes", yes, "text", text), r -> { if (!r.optBoolean("ok")) note("NOT DONE: " + r.optString("error", "it was not waiting any more")); needs(); }); }

    // ── sections ──
    private View tile(String key, String title, String a) {
        int c = Ui.agent(a); LinearLayout k = Ui.row(this); k.setPadding(Ui.dp(12), Ui.dp(8), Ui.dp(10), Ui.dp(8)); k.setMinimumHeight(Ui.dp(56)); k.setBackground(Ui.press(Ui.glass(0xD907121F, Ui.mix(c, .38f), 14))); View d = new View(this); GradientDrawable g = new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, new int[]{c, Ui.mix(c, .25f)}); g.setCornerRadius(Ui.dp(3)); d.setBackground(g); k.addView(d, Ui.size(5, 26)); k.addView(Ui.text(this, title, 16, Ui.INK, Ui.body), Ui.part(1, 10));
        k.setClickable(true); k.setFocusable(true); k.setContentDescription(title); k.setOnClickListener(v -> { section = key; one(key, true); }); return k;
    }
    private void list() {
        EditText f = Ui.field(this, "Find a section", null); f.setText(find); f.setImeOptions(EditorInfo.IME_ACTION_SEARCH | EditorInfo.IME_FLAG_NO_EXTRACT_UI); Ui.enter(f, this::hide); page.addView(f, Ui.wide(4)); LinearLayout in = Ui.col(this); page.addView(in); Runnable draw = () -> {
            in.removeAllViews(); String q = find.toLowerCase(Locale.ROOT); int n = 0; JSONArray gs = sections.optJSONArray("groups"); if (gs == null) gs = new JSONArray();
            for (int i = -1; i < gs.length(); i++) { Ui.Grid g = new Ui.Grid(this, 156, 8); String name; if (i < 0) { name = "This phone · works without the PC"; for (String[] a : Here.ALL) if (a[1].toLowerCase(Locale.ROOT).contains(q)) g.addView(tile(a[0], a[1], a[2])); } else { JSONObject o = gs.optJSONObject(i); name = o.optString("name"); JSONArray it = o.optJSONArray("items"); for (int j = 0; j < it.length(); j++) { JSONObject x = it.optJSONObject(j); if ((x.optString("title") + " " + x.optString("key")).toLowerCase(Locale.ROOT).contains(q)) g.addView(tile(x.optString("key"), x.optString("title"), x.optString("agent"))); } } n += g.getChildCount(); if (g.getChildCount() > 0) { in.addView(Ui.kicker(this, name, Ui.CYAN), Ui.wide(20)); in.addView(g, Ui.wide(9)); } }
            if (n == 0) in.addView(Ui.text(this, "No section of that name.", 16, Ui.DIM, Ui.body), Ui.wide(20));
        }; draw.run(); f.addTextChangedListener(new android.text.TextWatcher() { @Override public void beforeTextChanged(CharSequence s, int a, int b, int c) {} @Override public void onTextChanged(CharSequence s, int a, int b, int c) {} @Override public void afterTextChanged(android.text.Editable e) { find = e.toString().trim(); draw.run(); } });
    }
    private void phone() { popup(); page.addView(Ui.kicker(this, "This phone · works without the PC", Ui.CYAN), Ui.wide(18)); Ui.Grid g = new Ui.Grid(this, 156, 8); for (String[] a : Here.ALL) g.addView(tile(a[0], a[1], a[2])); page.addView(g, Ui.wide(9)); LinearLayout now = Ui.col(this); page.addView(now, Ui.wide(4)); answers = Ui.col(this); fill("p_phone", now, null, null, null); again = () -> fill("p_phone", now, null, null, null); try { buttons(Here.read("p_tools").getJSONArray("actions"), Ui.CYAN, true); } catch (Here.Missing | IOException | JSONException e) { /* the buttons need nothing */ } page.addView(answers, Ui.wide(4)); }
    private void buttons(JSONArray a, int c, boolean here) { if (a == null || a.length() == 0) return; Ui.Grid g = new Ui.Grid(this, 104, 8); for (int i = 0; i < a.length(); i++) { JSONArray x = a.optJSONArray(i); if (x == null) continue; TextView b = Ui.button(this, x.optString(0), c, () -> order(x.optString(1), false, here)); b.setTextSize(10.5f); b.setPadding(Ui.dp(6), Ui.dp(6), Ui.dp(6), Ui.dp(6)); g.addView(b); } page.addView(g, Ui.wide(14)); }

    private void one(String key, boolean fresh) {
        section = key; again = null; quick = null; aiSub = null; page.removeAllViews(); hide(); scroll.scrollTo(0, 0); String title = key, a = "jarvis"; for (String[] x : Here.ALL) if (x[0].equals(key)) { title = x[1]; a = x[2]; } JSONArray gs = sections.optJSONArray("groups"); for (int i = 0; gs != null && i < gs.length(); i++) for (int j = 0; j < gs.optJSONObject(i).optJSONArray("items").length(); j++) { JSONObject x = gs.optJSONObject(i).optJSONArray("items").optJSONObject(j); if (x.optString("key").equals(key)) { title = x.optString("title"); a = x.optString("agent"); } }
        int c = Ui.agent(a); boolean pc = !key.startsWith("p_"); LinearLayout h = Ui.row(this); if (tab != 2 || !key.equals("roster")) { TextView back = Ui.button(this, "‹", c, () -> { section = ""; tab(tab); }); back.setContentDescription("Back"); h.addView(back, Ui.size(46, 46)); } LinearLayout n = Ui.col(this); n.addView(Ui.text(this, title, 17, Ui.INK, Ui.disp)); TextView sub = Ui.text(this, "reading…", 13.5f, Ui.DIM, Ui.body); n.addView(sub, Ui.wide(4)); h.addView(n, Ui.part(1, 12)); page.addView(h, Ui.wide(4));
        LinearLayout body = Ui.col(this), acts = Ui.col(this); if (key.equals("p_brain")) { aiPage(sub); return; } page.addView(body); page.addView(acts); LinearLayout out = Ui.col(this); answers = out; page.addView(out, Ui.wide(4)); String t = title;
        if (pc) { TextView f = Ui.button(this, "OPEN THE FULL SECTION", c, () -> { if (!Net.known()) { note("Connect your PC first: LINK."); return; } startActivity(new Intent(this, Full.class).putExtra("go", go.getOrDefault(key, key)).putExtra("title", t)); }); page.addView(f, Ui.wide(16)); }
        fill(key, body, sub, acts, a); if (!key.matches("p_(?:news|weather|quakes|tools)")) again = () -> fill(key, body, sub, acts, null);      // open sources are not asked every few seconds
    }
    private static final class Kept { int color = Ui.CYAN; String is = ""; boolean acts; }
    private static WorldMap map(LinearLayout l) { for (int i = 0; i < l.getChildCount(); i++) if (l.getChildAt(i) instanceof WorldMap) return (WorldMap) l.getChildAt(i); return null; }
    private final Map<String, String> go = new HashMap<>();
    private void fill(String key, LinearLayout body, TextView sub, LinearLayout acts, String a) {
        Net.BG.execute(() -> {
            JSONObject r; String perm = null; if (!key.startsWith("p_")) r = Net.known() ? Net.ask("GET", "/api/mobile/section/" + key, null, null) : Net.no("This section lives on your PC. Connect it once under LINK."); else try { r = Here.read(key); } catch (Here.Missing e) { r = Net.no(e.getMessage()); perm = e.perm; } catch (IOException e) { r = Net.no("The source does not answer. Is the phone online?"); } catch (JSONException | RuntimeException e) { r = Net.no("The source answered in a form BUCS does not know."); }
            JSONObject d = r; String p = perm; Net.UI.post(() -> {
                if (isDestroyed() || body.getParent() == null) return; Kept kept = body.getTag() instanceof Kept ? (Kept) body.getTag() : new Kept(); body.setTag(kept); if (a != null) kept.color = Ui.agent(a); else if (sub == null) kept.color = Ui.agent("hulk"); int c = kept.color; boolean ok = d.optBoolean("ok"); JSONArray bl = d.optJSONArray("blocks"); if (d.has("go")) go.put(key, d.optString("go")); if (key.matches("p_(?:news|weather|quakes)")) again = ok || p != null ? null : () -> fill(key, body, sub, acts, null);      // a silent source is asked again until it speaks, then left alone
                if (sub != null) sub.setText(ok ? "as of " + d.optString("as_of") + (d.optString("source").isEmpty() ? "" : " · " + d.optString("source")) : "not available now");
                if (!ok && a == null && body.getChildCount() > 0) return;                                          // keep what was there; the line above says how old it is
                String is = ok && bl != null ? bl.toString() : ""; if (!is.isEmpty() && is.equals(kept.is) && a == null && (acts == null || kept.acts)) return; kept.is = is;      // nothing new: nothing jumps
                WorldMap old = map(body); body.removeAllViews(); String why = d.optString("why", d.optString("error")); if (!ok && !why.isEmpty() || ok && (bl == null || bl.length() == 0)) { LinearLayout k = Ui.card(this); k.addView(Ui.text(this, why.isEmpty() ? "Nothing here right now." : why, 16, Ui.DIM, Ui.body)); if (p != null) { TextView b = Ui.button(this, "ALLOW", Ui.CYAN, () -> { askedFor = ""; requestPermissions(new String[]{p}, 2); }); k.addView(b, Ui.wide(12)); } else if (!key.startsWith("p_") && !Net.known()) k.addView(Ui.button(this, "CONNECT MY PC", Ui.CYAN, () -> { section = ""; tab(4); }), Ui.wide(12)); body.addView(k, Ui.wide(14)); }
                if (bl != null) Blocks.draw(body, bl, c, doer()); WorldMap now = map(body); if (old != null && now != null) now.view(old.view());
                if (acts != null && ok && !kept.acts) { kept.acts = true; acts.removeAllViews(); LinearLayout was = page; page = acts; JSONObject q = d.optJSONObject("ask"); if (q != null) { EditText f = Ui.field(this, q.optString("hint"), null); Ui.enter(f, () -> { String s = f.getText().toString().trim(); if (!s.isEmpty()) { f.setText(""); if (key.equals("p_notes")) Net.BG.execute(() -> { String said = Orders.noted(s); Net.UI.post(() -> { if (isDestroyed()) return; note(said); fill(key, body, sub, null, null); }); }); else order(q.optString("say").replace("{x}", s), false, key.startsWith("p_")); } }); page.addView(f, Ui.wide(16)); } buttons(d.optJSONArray("actions"), c, key.startsWith("p_")); if (d.optBoolean("pc") && me.optBoolean("hands")) far(key, c); page = was; }
                if (key.equals("p_notes") && acts == null && a == null) scroll.post(() -> room(true));      // the new note stands above the box and pushed it down
            });
        });
    }

    private Blocks.Does doer() { return new Blocks.Does() { @Override public void order(String s) { Main.this.order(s, false, false); } @Override public void act(String w, String x, TextView b) { Main.this.act(w, x, b); } }; }
    /** What a small button in a list may do. The PC names the button and its thing; what a word means is decided here. */
    private void act(String w, String x, TextView b) {
        Net.Got then = d -> { if (isDestroyed()) return; if (!d.optBoolean("ok")) { b.setEnabled(true); note(d.optString("error", "That did not work.")); } if (again != null) again.run(); };
        if (w.equals("ring") || w.equals("hush")) { b.setEnabled(false); Net.post(w.equals("ring") ? "/api/mobile/ring" : "/api/mobile/ring/stop", Net.obj("id", x), then); }
        else if (w.equals("send")) box("Send it a text or a link", "It appears there, and nothing opens by itself.", s -> { boolean u = s.matches("https://\\S+"); Net.post("/api/tray", Net.obj("to", x, "kind", u ? "page" : "text", u ? "url" : "text", s), d -> { note(d.optBoolean("ok") ? "Sent." : d.optString("error")); }); });
        else if (w.equals("say")) order(x, false, false);
        else if (w.equals("stop")) { b.setEnabled(false); Net.post("/api/together/tasks/stop", Net.obj("id", x), then); }
        else if (w.equals("yes") || w.equals("no")) { b.setEnabled(false); Net.post("/api/sidekick/decide", Net.obj("id", x, "yes", w.equals("yes"), "text", ""), then); }
        else if (w.equals("answer")) box("Your answer", "", s -> Net.post("/api/sidekick/decide", Net.obj("id", x, "yes", true, "text", s), then));
        else if (w.equals("take")) { if (!Tray.NOW.add(x)) { note("It is being saved already."); return; } b.setEnabled(false); b.setText("SAVING…"); Tray.FILES.execute(() -> { String s = Tray.take(this, x); Net.UI.post(() -> { Tray.NOW.remove(x); note(s); if (isDestroyed()) return; b.setText("SAVE IT"); b.setEnabled(true); if (again != null) again.run(); }); }); }
        else if (w.equals("open")) Ui.web(this, x);
        else if (w.equals("copy")) { getSystemService(ClipboardManager.class).setPrimaryClip(ClipData.newPlainText("BUCS", x)); note("Copied."); }
        else if (w.equals("go") && x.matches("[a-z_]{2,20}")) one(x, true);
        else if (w.equals("drop") && x.matches("[0-9a-f]{16}")) Net.post("/api/tray/" + x + "/drop", Net.obj(), then);
    }
    private interface Said { void said(String s); }
    private void box(String title, String hint, Said then) {
        EditText e = new EditText(this); e.setHint(hint); e.setMinLines(2); FrameLayout f = new FrameLayout(this); f.setPadding(Ui.dp(20), Ui.dp(8), Ui.dp(20), 0); f.addView(e);
        new android.app.AlertDialog.Builder(this).setTitle(title).setView(f).setPositiveButton("SEND", (d, k) -> { String s = e.getText().toString().trim(); if (!s.isEmpty()) then.said(s); }).setNegativeButton("CANCEL", null).show();
    }

    // ── RUN IT ON MY PC: the buttons of this section, pressed there ──
    private void far(String key, int c) {
        Ui.Grid g = new Ui.Grid(this, 150, 8); TextView[] b = new TextView[2]; LinearLayout list = Ui.col(this); LinearLayout to = page;
        b[0] = Ui.button(this, "SHOW IT ON MY PC", c, () -> { b[0].setEnabled(false); Net.post("/api/together/show", Net.obj("section", key), d -> { b[0].setEnabled(true); note(d.optBoolean("ok") ? "It is on your PC's screen." : d.optString("error")); }); });
        b[1] = Ui.button(this, "ITS BUTTONS ON MY PC", c, () -> { b[1].setEnabled(false); b[1].setText("ASKING YOUR PC…"); Net.get("/api/together/controls/" + key, d -> { if (isDestroyed()) return; b[1].setEnabled(true); b[1].setText("ITS BUTTONS ON MY PC"); list.removeAllViews(); if (!d.optBoolean("ok")) list.addView(Ui.text(this, d.optString("error"), 15, Ui.ORANGE, Ui.body), Ui.wide(10)); else controls(key, d.optJSONArray("items"), list, c); show(list); }); });
        for (TextView x : b) { x.setTextSize(10.5f); g.addView(x); } to.addView(g, Ui.wide(14)); to.addView(list, Ui.wide(0));
    }
    private void controls(String key, JSONArray a, LinearLayout list, int c) {
        TextView said = Ui.text(this, a == null || a.length() == 0 ? "This section has no buttons there now." : "These are pressed on your PC. It answers with what happened.", 14, Ui.DIM, Ui.body); list.addView(said, Ui.wide(10)); Ui.Grid g = new Ui.Grid(this, 104, 8);
        for (int i = 0; a != null && i < Math.min(40, a.length()); i++) {
            JSONObject x = a.optJSONObject(i); if (x == null) continue; String name = x.optString("name"), kind = x.optString("kind"); if (name.isEmpty() || !kind.matches("button|switch|list|field")) continue; JSONArray o = x.optJSONArray("options");
            String label = x.optString("label", name); boolean[] on = {x.optBoolean("on")}; TextView[] b = new TextView[1]; Runnable turned = () -> { on[0] = !on[0]; b[0].setText(label + (on[0] ? " · ON" : " · OFF")); };
            b[0] = Ui.button(this, label + (kind.equals("switch") ? on[0] ? " · ON" : " · OFF" : kind.equals("field") ? " …" : kind.equals("list") ? " ▾" : ""), c, () -> {
                if (kind.equals("switch")) press(key, on[0] ? "off" : "on", name, "", false, said, turned);
                else if (kind.equals("field")) box(name, "", s -> press(key, "type", name, s, false, said, null));
                else if (kind.equals("list") && o != null && o.length() > 0) { String[] l = new String[o.length()]; for (int j = 0; j < l.length; j++) l[j] = o.optString(j); new android.app.AlertDialog.Builder(this).setTitle(name).setItems(l, (d, j) -> press(key, "choose", name, l[j], false, said, null)).show(); }
                else press(key, "press", name, "", false, said, null);
            }); b[0].setTextSize(10.5f); b[0].setPadding(Ui.dp(6), Ui.dp(6), Ui.dp(6), Ui.dp(6)); g.addView(b[0]);
        }
        list.addView(g, Ui.wide(8));
    }
    private void press(String key, String what, String name, String text, boolean sure, TextView said, Runnable then) {
        said.setText("Your PC does it…"); said.setTextColor(Ui.CYAN);
        Net.post("/api/together/press", Net.obj("section", key, "do", what, "name", name, "text", text, "sure", sure), d -> { if (isDestroyed()) return; String need = d.optString("needs"); if (!need.isEmpty() && !d.optBoolean("ok") && !need.matches("control|https")) { said.setText("It waits for your yes."); new android.app.AlertDialog.Builder(this).setTitle("Press “" + need + "” on your PC?").setPositiveButton("YES", (x, k) -> press(key, what, name, text, true, said, then)).setNegativeButton("NO", null).show(); return; }
            boolean ok = d.optBoolean("ok"); said.setText(ok ? d.optString("say", "Done.") : d.optString("error", "That did not work.")); said.setTextColor(ok ? Ui.GREEN : Ui.ORANGE); show(said); if (ok && then != null) then.run(); });
    }

    // ── the link to the PC ──
    private void link() {
        inside = false; boolean k = Net.known(); if (pair != null) { joining(); return; }
        LinearLayout a = Ui.card(this);
        if (k && welcome) { LinearLayout w = Ui.card(this); w.setBackground(Ui.glass(0x2650FA7B, Ui.GREEN, 16)); w.addView(Ui.kicker(this, "Connected", Ui.GREEN)); w.addView(Ui.text(this, "Your PC and this phone are together now. Every section is under SECTIONS, and you can talk to all ten agents. Below you choose how it behaves.", 16, Ui.INK, Ui.body), Ui.wide(6)); page.addView(w, Ui.wide(4)); }
        if (!k) {
            inside = true; boolean ended = typed == null && Net.P.getBoolean("ended", false); LinearLayout e = Ui.card(this); e.addView(Ui.kicker(this, ended ? "Connect it again" : "Connect your PC", Ui.CYAN)); if (ended) e.addView(Ui.text(this, "This phone's sign-in has ended, or it was removed on the PC. Your notes and settings here are still there.", 16, Ui.ORANGE, Ui.body), Ui.wide(6)); String[] how = {"On your PC, open BUCS and go to MOBILE COMMAND.", "Press CONNECT A PHONE. A code appears.", "Scan it with this phone's camera, then press OPEN IN THE APP."};
            for (int i = 0; i < 3; i++) { LinearLayout r = Ui.row(this); TextView n = Ui.text(this, String.valueOf(i + 1), 13, Ui.CYAN, Ui.disp); n.setGravity(Gravity.CENTER); n.setBackground(Ui.glass(0, Ui.CYAN, 15)); r.addView(n, Ui.size(30, 30)); r.addView(Ui.text(this, how[i], 16.5f, Ui.INK, Ui.body), Ui.part(1, 12)); e.addView(r, Ui.wide(12)); }
            e.addView(Ui.button(this, "OPEN THE CAMERA", Ui.CYAN, () -> Ui.go(this, new Intent(android.provider.MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA), "No camera app is installed.")), Ui.wide(14)); page.addView(e, Ui.wide(4));
            if (!Here.vpn()) { LinearLayout t = Ui.card(this); t.setBackground(Ui.glass(0x26FF8A1F, Ui.ORANGE, 16)); t.addView(Ui.kicker(this, "Tailscale is off on this phone", Ui.ORANGE)); t.addView(Ui.text(this, "It is the encrypted way between this phone and your PC. Switch it on first, with the same account as on the PC.", 16, Ui.INK, Ui.body), Ui.wide(6)); t.addView(Ui.button(this, "OPEN TAILSCALE", Ui.ORANGE, this::tailscale), Ui.wide(10)); page.addView(t, Ui.wide(10)); }
            page.addView(Ui.button(this, other ? "ADDRESS AND PASSWORD" : "OTHER WAY: ADDRESS AND PASSWORD", Ui.DIM, () -> { other = !other; tab(4); }), Ui.wide(10)); if (other || fromLink) { page.addView(a, Ui.wide(8)); show(a);
            EditText u = Ui.field(this, "Address, like pc.tail1234.ts.net", null), w = Ui.field(this, "Password", null); u.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI); w.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD); w.setTypeface(Ui.body); u.setImeOptions(EditorInfo.IME_ACTION_NEXT | EditorInfo.IME_FLAG_NO_EXTRACT_UI); w.setImeOptions(EditorInfo.IME_ACTION_GO | EditorInfo.IME_FLAG_NO_EXTRACT_UI); u.setText(typed != null ? typed : Net.base()); a.addView(u, Ui.wide(4)); a.addView(w, Ui.wide(8)); TextView m = Ui.text(this, "", 15, Ui.ORANGE, Ui.body); String[] sure = {""}; if (fromLink) m.setText("This address came from a link: " + Uri.parse(typed).getAuthority() + ". Connect only if your PC shows the same one.");
            TextView b = Ui.button(this, "CONNECT", Ui.CYAN, () -> {
                String base = Net.clean(u.getText().toString()); if (base == null) { tell(m, "That is not an address BUCS can use. Outside your own Wi-Fi it must start with https://."); return; }
                if (base.startsWith("http:") && !base.contains("127.0.0.1") && !sure[0].equals(base)) { sure[0] = base; tell(m, "This address is not encrypted: others in the same Wi-Fi could read along, and this phone can't control the PC over it. In any other Wi-Fi a stranger's machine with this number would get your sign-in. Press CONNECT again if that is all right, or use the Tailscale address."); return; }
                tell(m, "Asking your PC…"); hide(); Full.wipe(); Net.P.edit().putString("base", base).remove("bucs_phone").remove("bucs_session").putBoolean("open", false).apply(); String pass = w.getText().toString();
                Net.BG.execute(() -> { JSONObject r = Net.ask("POST", "/api/auth/login", Net.obj("password", pass).toString().getBytes(StandardCharsets.UTF_8), "application/json"); JSONObject s = Net.ask("GET", "/api/mobile", null, null); Net.UI.post(() -> { boolean ok = s.optBoolean("ok"); if (!ok) { tell(m, r.optBoolean("ok") ? s.optString("error") : r.optString("error")); return; } if (Net.cookies().isEmpty()) Net.P.edit().putBoolean("open", true).apply(); Net.P.edit().remove("ended").apply(); me = s; other = false; typed = null; fromLink = false; listed = false; Net.link(); Stay.wake(this); status(); mine(); tab(4); }); });
            }); Ui.enter(w, b::performClick); a.addView(b, Ui.wide(12)); a.addView(m, Ui.wide(8)); } page.addView(info("WITHOUT A PC", "This phone's own sections, notes, timers, calls, maps, headlines, weather and earthquakes work at once: SECTIONS, first group."), Ui.wide(10));
        } else {
            page.addView(a, Ui.wide(welcome ? 10 : 4)); boolean hands = me.optBoolean("hands"), kept = me.optJSONObject("phone") != null; String host = String.valueOf(Uri.parse(Net.base()).getAuthority()); a.addView(Ui.kicker(this, Net.live ? "Connected" : "Not connected right now", Net.live ? Ui.GREEN : Ui.ORANGE)); a.addView(Ui.text(this, host, 17, Ui.INK, Ui.body), Ui.wide(6)); if (!Net.live && !Net.why.isEmpty()) a.addView(Ui.text(this, Net.why, 16, Ui.INK, Ui.body), Ui.wide(6)); if (!Net.live && Net.tail) a.addView(Ui.button(this, "OPEN TAILSCALE", Ui.ORANGE, this::tailscale), Ui.wide(10));
            LinearLayout p = Ui.card(this); p.addView(Ui.kicker(this, "This phone may", Ui.CYAN)); p.addView(Ui.text(this, hands ? "FULL CONTROL" : kept ? "SEE AND ASK" : "SEE AND ASK, FOR 12 HOURS", 16, hands ? Ui.GREEN : Ui.INK, Ui.disp), Ui.wide(8)); p.addView(Ui.text(this, hands ? "Your orders work on the PC, and you can answer its questions here." : "It reads every section and asks every agent. To steer the PC and to answer its questions, the PC must allow this phone.", 15.5f, Ui.DIM, Ui.body), Ui.wide(6));
            if (!hands && code.isEmpty() && !me.optBoolean("host")) p.addView(Ui.button(this, "ASK FOR MORE POWER", Ui.CYAN, this::more), Ui.wide(12)); else if (!code.isEmpty()) { p.addView(Ui.text(this, "Press ALLOW on the PC, in MOBILE COMMAND. The number there must be", 15.5f, Ui.INK, Ui.body), Ui.wide(12)); p.addView(Ui.text(this, code, 34, Ui.CYAN, Ui.disp), Ui.wide(6)); } page.addView(p, Ui.wide(10));
        }
        LinearLayout s = Ui.card(this); s.addView(Ui.kicker(this, "How it behaves", Ui.CYAN)); s.addView(toggle("Read every answer aloud", "loud", false, null)); s.addView(toggle("Keep listening after a spoken answer", "talkon", true, null)); if (k && !Net.base().startsWith("https:") && !Net.base().startsWith("http://127.0.0.1")) s.addView(Ui.text(this, "Alerts and approvals while the app is closed need the encrypted address (Tailscale).", 15, Ui.DIM, Ui.body), Ui.wide(8)); else if (k) s.addView(toggle("Stay connected: alerts and approvals while the app is closed", "stay", false, on -> { if (on && Build.VERSION.SDK_INT >= 33 && !Here.may(Manifest.permission.POST_NOTIFICATIONS)) requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 3); else Stay.set(this, on); })); if (k) s.addView(toggle("My PC may ring this phone, to find it", "ringme", true, on -> Card.tell())); s.addView(toggle("My PC may see this phone's storage and memory in ALL DEVICES (battery and network it sees anyway)", "tellmem", true, on -> Card.tell())); page.addView(s, Ui.wide(10)); voiceCard();
        if (k) page.addView(Ui.button(this, "FORGET THIS PC", Ui.RED, () -> { if (System.currentTimeMillis() - shown > 5000) { shown = System.currentTimeMillis(); note("Press again to forget it. The phone's pass is deleted here; remove it on the PC as well."); return; } Stay.set(this, false); Net.cut(); Full.wipe(); Net.P.edit().remove("base").remove("bucs_phone").remove("bucs_session").remove("open").remove("ended").remove("sections").apply(); me = new JSONObject(); need = null; code = ""; turns.clear(); busy(false); needDraw(); status(); tab(4); }), Ui.wide(12));
        page.addView(info("PRIVATE", "Orders, answers and keys go between this phone and your own PC. What you write to the AI on this phone stays on the phone. Its model is downloaded from huggingface.co, which sees your internet address but nothing you write. There is no BUCS server in between. Weather, headlines and earthquakes come straight from their open sources, with your place rounded to about a kilometre. Speech is recognised by your phone's own service, which may use the internet, or by your PC."), Ui.wide(12));
        try { page.addView(Ui.text(this, "BUCS for Android " + getPackageManager().getPackageInfo(getPackageName(), 0).versionName + " · Stark Industries × Bobbiey", 13, Ui.DIM, Ui.body), Ui.wide(14)); } catch (PackageManager.NameNotFoundException e) { /* it is this app */ }
    }
    private void tailscale() { Ui.tailscale(this); }
    // ── SIDEKICK over every app ──
    private boolean waits;
    private void popup() {
        boolean may = Side.may(), on = Side.on(); LinearLayout k = Ui.card(this); k.setBackground(Ui.glass(0xD907121F, Ui.mix(Ui.CYAN, .6f), 18)); LinearLayout r = Ui.row(this); Orb o = new Orb(this); r.addView(o, Ui.size(72, 72)); LinearLayout t = Ui.col(this); t.addView(Ui.kicker(this, "SIDEKICK over every app", on ? Ui.GREEN : Ui.CYAN)); t.addView(Ui.text(this, on ? "It is with you when you leave BUCS. Tap it to open, hold it to talk, drop it on the ✕ to close." : "A small SIDEKICK that stays beside you in every app: ask, order, answer your PC, without leaving what you do.", 15.5f, Ui.INK, Ui.body), Ui.wide(5)); r.addView(t, Ui.part(1, 10)); k.addView(r); page.addView(k, Ui.wide(6));
        if (on) { k.addView(Ui.button(this, "SWITCH IT OFF", Ui.DIM, () -> { Side.set(this, false); tab(tab); }), Ui.wide(10)); k.addView(toggle("Stay over videos in full screen, too", "side_video", false, null)); maker(k); return; }
        if (may) { k.addView(Ui.button(this, "SWITCH IT ON", Ui.CYAN, this::sideOn), Ui.wide(10)); return; }
        k.addView(Ui.button(this, "SWITCH IT ON", Ui.CYAN, () -> { waits = true; Net.P.edit().putBoolean("side_tried", true).apply(); Ui.go(this, new Intent(android.provider.Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:" + getPackageName())), "This phone does not offer that."); }), Ui.wide(10)); k.addView(Ui.text(this, "Android asks you once: find BUCS in the list and allow “Display over other apps”. BUCS sees nothing of what the other apps show.", 14.5f, Ui.DIM, Ui.body), Ui.wide(8));
        if (Build.VERSION.SDK_INT >= 33 && Net.P.getBoolean("side_tried", false)) { k.addView(Ui.text(this, "Is the switch grey? Press it once and close the message. Then open APP INFO here, press ⋮ at the top right, choose “Allow restricted settings”, and try the switch again. Android does this with every app that does not come from its store.", 15, Ui.ORANGE, Ui.body), Ui.wide(10)); k.addView(Ui.button(this, "APP INFO", Ui.ORANGE, () -> { waits = true; info(); }), Ui.wide(8)); }
    }
    private void info() { Ui.go(this, new Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName())), "This phone does not show that page."); }
    private void sideOn() { waits = false; if (Build.VERSION.SDK_INT >= 33 && !Here.may(Manifest.permission.POST_NOTIFICATIONS)) requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 5); Side.set(this, true); note("SIDEKICK is with you now. Leave BUCS and look at the edge of the screen."); tab(tab); }
    /** Some makers have switches of their own. No app can read them, so this is only help, and only for this maker. */
    private void maker(LinearLayout k) {
        String m = String.valueOf(Build.MANUFACTURER).toLowerCase(Locale.ROOT), s = m.matches("xiaomi|redmi|poco") ? "Autostart: on. Battery saver for BUCS: no restrictions. If you see a switch for pop-up windows in the background, allow it." : m.matches("oppo|realme|oneplus") ? "Auto launch: on. Battery usage: allow in the background." : m.matches("vivo|iqoo") ? "Floating window: on. Autostart: on. Battery: high background use allowed." : m.equals("samsung") ? "Battery: never sleeping apps, add BUCS." : null; if (s == null) return;
        k.addView(Ui.text(this, "If SIDEKICK disappears after a while, this phone puts apps to sleep. Look here: " + s + " The names can differ a little.", 14.5f, Ui.DIM, Ui.body), Ui.wide(10)); k.addView(Ui.button(this, "OPEN APP INFO", Ui.DIM, this::info), Ui.wide(8));
    }
    private void voiceCard() {
        LinearLayout v = Ui.card(this); v.addView(Ui.kicker(this, "The language you speak", Ui.CYAN)); Ui.Grid g = new Ui.Grid(this, 92, 8); List<TextView> all = new ArrayList<>();
        for (String[] x : Voice.TONGUES) { TextView b = Ui.button(this, x[1], Ui.CYAN, () -> { Net.P.edit().putString("tongue", x[0]).apply(); for (int i = 0; i < all.size(); i++) chosen(all.get(i), Voice.TONGUES[i][0]); if (lang != null) lang.setText(Voice.called()); }); b.setTypeface(Ui.body); b.setTextSize(16); b.setPadding(Ui.dp(4), Ui.dp(6), Ui.dp(4), Ui.dp(6)); chosen(b, x[0]); all.add(b); g.addView(b); }
        v.addView(g, Ui.wide(10)); v.addView(Ui.text(this, "Ask anything in this language. Orders like “torch on” are understood in English.", 15, Ui.DIM, Ui.body), Ui.wide(10)); page.addView(v, Ui.wide(10));
    }
    private void chosen(TextView b, String t) { boolean on = t.equals(Voice.code()); b.setSelected(on); b.setTextColor(on ? Ui.GROUND : Ui.INK); b.setBackground(Ui.press(Ui.glass(on ? Ui.CYAN : Ui.mix(Ui.CYAN, .08f), Ui.mix(Ui.CYAN, .5f), 12))); }
    /** After the scan: which PC, and one press. Nothing was sent anywhere before it. */
    private void joining() {
        inside = true; Pair p = pair; LinearLayout a = Ui.card(this); page.addView(a, Ui.wide(4)); Orb o = new Orb(this); LinearLayout.LayoutParams s = Ui.size(150, 150); s.gravity = Gravity.CENTER_HORIZONTAL; a.addView(o, s); TextView h = Ui.kicker(this, "Connect this phone to", Ui.CYAN), n = Ui.text(this, p.name(), 25, Ui.INK, Ui.disp), w = Ui.text(this, p.pc, 14, Ui.DIM, Ui.body), m = Ui.text(this, "Press only if you have just scanned this on your own PC.", 16, Ui.INK, Ui.body); for (TextView t : new TextView[]{h, n, w, m}) { t.setGravity(Gravity.CENTER); a.addView(t, Ui.wide(8)); }
        boolean theirs = Net.known() && !Net.base().equals(p.base()); if (theirs) { m.setText("This phone belongs to another PC: " + Uri.parse(Net.base()).getAuthority() + ". To move it, press FORGET THIS PC under LINK first, then scan again."); m.setTextColor(Ui.ORANGE); }
        else { TextView[] b = {null}; LinearLayout fix = Ui.col(this); b[0] = Ui.button(this, "CONNECT", Ui.CYAN, () -> {
            b[0].setEnabled(false); m.setTextColor(Ui.INK); m.setText("Asking your PC…"); o.busy = true; fix.removeAllViews(); String key = pairKey;
            Net.BG.execute(() -> { JSONObject r = Net.join(p, key, Build.MODEL == null ? "Android" : Build.MODEL); Net.UI.post(() -> {
                if (isDestroyed()) return; o.busy = false; if (!r.optBoolean("ok")) { b[0].setEnabled(true); m.setText(r.optString("error", "That did not work.")); m.setTextColor(Ui.ORANGE); if (r.optString("fix").equals("tailscale")) fix.addView(Ui.button(this, "OPEN TAILSCALE", Ui.ORANGE, this::tailscale), Ui.wide(10)); return; }
                pair = null; pairKey = ""; typed = null; fromLink = false; other = false; welcome = true; listed = false; me = new JSONObject(); Full.wipe(); Net.cut(); Net.link(); Stay.wake(this); status(); mine(); if (tab == 4) tab(4);
            }); });
        }); a.addView(b[0], Ui.wide(14)); a.addView(fix); a.addView(Ui.text(this, "Your PC may then ring this phone when you look for it. You can switch that off.", 14.5f, Ui.DIM, Ui.body), Ui.wide(10)); }
        a.addView(Ui.button(this, "NOT NOW", Ui.DIM, () -> { pair = null; pairKey = ""; tab(4); }), Ui.wide(10));
    }
    private TextView lang;
    private View info(String h, String t) { LinearLayout k = Ui.card(this); k.addView(Ui.kicker(this, h, Ui.DIM)); k.addView(Ui.text(this, t, 15.5f, Ui.INK, Ui.body), Ui.wide(6)); return k; }
    private View toggle(String t, String key, boolean or, java.util.function.Consumer<Boolean> then) { Switch s = new Switch(this); s.setText(t); s.setTextSize(16); s.setTypeface(Ui.body); s.setTextColor(Ui.INK); s.setMinHeight(Ui.dp(52)); s.setChecked(Net.P.getBoolean(key, or)); s.setOnCheckedChangeListener((v, on) -> { Net.P.edit().putBoolean(key, on).apply(); if (then != null) then.accept(on); }); return s; }
    private void more() {
        Net.post("/api/mobile/ask", Net.obj("name", (Build.MODEL == null ? "Android" : Build.MODEL)), r -> { if (!r.optBoolean("ok")) { note("Not asked: " + r.optString("error")); return; } code = r.optString("code"); waitId = r.optString("id"); waitKey = r.optString("key"); until = System.currentTimeMillis() + 300000; tab(4); claim(); });
    }
    /** Asks until the PC has answered. A phone that sleeps or changes its network on the way to the PC only asks again. */
    private void claim() {
        Net.UI.postDelayed(() -> { if (code.isEmpty() || isDestroyed()) return; Net.post("/api/mobile/claim", Net.obj("id", waitId, "key", waitKey), r -> {
            if (code.isEmpty() || isDestroyed()) return; if (r.optBoolean("waiting") || !r.has("http") && System.currentTimeMillis() < until) { claim(); return; }
            code = ""; note(r.optBoolean("ok") ? r.optBoolean("control") ? "This phone may now control your PC." : "This phone is remembered." : r.optString("error")); mine(); if (tab == 4) tab(4);
        }); }, 1500);
    }
}
