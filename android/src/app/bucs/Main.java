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
import android.view.inputmethod.InputMethodManager;
import android.widget.*;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.*;
import org.json.*;

/** BUCS on the phone: talk, every section, the army, this phone, and the link to your PC. All screens are drawn by the phone itself. */
public final class Main extends Activity implements Net.Hears, Voice.Heard {
    private static final String[] TABS = {"TALK", "SECTIONS", "ARMY", "PHONE", "LINK"};
    private LinearLayout root, page, chat, needBox; private ScrollView scroll; private Orb orb, small; private TextView who, say, pill, stop; private EditText ask; private final TextView[] nav = new TextView[5];
    private int tab; private String section = "", agent = ""; private Voice voice; private JSONObject me = new JSONObject(), need, sections; private boolean byVoice, inside, today; private Runnable again; private String find = "", code = "", waitId = "", waitKey = ""; private long shown;
    /** One order and where its answer goes. */
    private static final class Turn { TextView el; LinearLayout box; boolean aloud, told; double last = -1; final StringBuilder buf = new StringBuilder(); }
    private final Map<String, Turn> turns = new HashMap<>(); private final Map<String, List<JSONObject>> early = new HashMap<>(); private LinearLayout answers;
    private static final String SHARED = "Sum this up: "; private boolean listed, fromLink, askedHere; private int posting; private long until;

    static void insets(View v) { v.setOnApplyWindowInsetsListener((x, i) -> { if (Build.VERSION.SDK_INT >= 30) { Insets s = i.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime()); x.setPadding(s.left, s.top, s.right, s.bottom); } else x.setPadding(i.getSystemWindowInsetLeft(), i.getSystemWindowInsetTop(), i.getSystemWindowInsetRight(), i.getSystemWindowInsetBottom()); return i; }); }

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b); Ui.load(this); if (Build.VERSION.SDK_INT >= 30) getWindow().setDecorFitsSystemWindows(false);
        root = Ui.col(this); root.setBackgroundColor(Ui.GROUND); setContentView(root); insets(root); voice = new Voice(this, this);
        LinearLayout top = Ui.row(this); top.setPadding(Ui.dp(14), Ui.dp(8), Ui.dp(12), Ui.dp(8)); small = new Orb(this); small.setOnClickListener(v -> press(0)); top.addView(small, Ui.size(38, 38));
        LinearLayout name = Ui.col(this); TextView h = Ui.text(this, "BUCS", 19, Ui.INK, Ui.disp); h.getPaint().setShader(new LinearGradient(0, 0, Ui.dp(74), 0, new int[]{0xFFA78BFA, 0xFF00D9FF, 0xFF50FA7B}, null, Shader.TileMode.CLAMP)); h.setLetterSpacing(.12f); name.addView(h); TextView u = Ui.kicker(this, "Unified Command System", Ui.DIM); u.setTextSize(8); name.addView(u, Ui.wide(2)); top.addView(name, Ui.part(1, 9));
        pill = Ui.text(this, "", 10, Ui.DIM, Ui.disp); pill.setPadding(Ui.dp(10), Ui.dp(7), Ui.dp(10), Ui.dp(7)); pill.setOnClickListener(v -> press(4)); top.addView(pill); stop = Ui.button(this, "■ STOP", Ui.RED, this::stopAll); stop.setPadding(Ui.dp(11), 0, Ui.dp(11), 0); LinearLayout.LayoutParams sp = Ui.size(-2, 40); sp.leftMargin = Ui.dp(8); stop.setMinHeight(Ui.dp(40)); top.addView(stop, sp); root.addView(top);
        scroll = new ScrollView(this); scroll.setFillViewport(true); scroll.setVerticalScrollBarEnabled(false); page = Ui.col(this); page.setPadding(Ui.dp(14), Ui.dp(4), Ui.dp(14), Ui.dp(18)); FrameLayout mid = new FrameLayout(this); FrameLayout.LayoutParams wide = new FrameLayout.LayoutParams(-1, -2, Gravity.CENTER_HORIZONTAL); mid.addView(page, wide); scroll.addView(mid); root.addView(scroll, Ui.size(-1, 0)); ((LinearLayout.LayoutParams) scroll.getLayoutParams()).weight = 1;
        LinearLayout bar = Ui.row(this); bar.setPadding(Ui.dp(12), Ui.dp(6), Ui.dp(12), Ui.dp(6)); ask = Ui.field(this, "Ask or order anything…", s -> { ask.setText(""); order(s, false, false); }); bar.addView(ask, Ui.part(1, 0)); TextView mic = Ui.button(this, "TALK", Ui.CYAN, this::talk); mic.setContentDescription("Talk"); LinearLayout.LayoutParams mp = Ui.size(-2, 48); mp.leftMargin = Ui.dp(8); bar.addView(mic, mp); root.addView(bar);
        LinearLayout foot = Ui.row(this); foot.setBackgroundColor(0xFF040D17); for (int i = 0; i < 5; i++) { int k = i; TextView t = Ui.text(this, TABS[i], 9.5f, Ui.DIM, Ui.disp); t.setGravity(Gravity.CENTER); t.setMinHeight(Ui.dp(52)); t.setOnClickListener(v -> press(k)); t.setBackground(Ui.press(null)); nav[i] = t; foot.addView(t, Ui.part(1, 0)); } root.addView(foot);
        try { sections = new JSONObject(Net.P.getString("sections", new String(Net.drain(getAssets().open("sections.json")), StandardCharsets.UTF_8))); } catch (IOException | JSONException e) { sections = new JSONObject(); }
        if (!good(sections)) try { sections = new JSONObject(new String(Net.drain(getAssets().open("sections.json")), StandardCharsets.UTF_8)); } catch (IOException | JSONException e) { sections = new JSONObject(); }
        talkViews(); if (b != null) { section = b.getString("section", ""); tab = b.getInt("tab"); tab(tab); } else { tab(0); came(getIntent()); }                    // after a rotation or a restore the old wish must not run again
    }
    @Override protected void onSaveInstanceState(Bundle b) { super.onSaveInstanceState(b); b.putInt("tab", tab); b.putString("section", section); }
    @Override protected void onStart() { super.onStart(); App.seen++; Net.EARS.add(this); Net.link(); Stay.wake(this); status(); if (Net.known()) mine(); missed(); }
    @Override protected void onStop() { App.seen--; Net.EARS.remove(this); Net.UI.removeCallbacks(tick); voice.drop(); if (!App.wanted()) Net.cut(); super.onStop(); }
    @Override protected void onResume() { super.onResume(); Net.UI.removeCallbacks(tick); Net.UI.postDelayed(tick, 10000); }
    @Override protected void onDestroy() { voice.close(); super.onDestroy(); }
    @Override protected void onNewIntent(Intent i) { super.onNewIntent(i); setIntent(i); came(i); }
    /** From outside comes at most a text for the input box or an address for the LINK page. Nothing runs by itself, except listening after your own press. */
    private void came(Intent i) {
        String a = String.valueOf(i.getAction()); if ((i.getFlags() & Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) != 0) return; boolean own = i.getComponent() != null && "app.bucs.Press".equals(i.getComponent().getClassName());      // our widget, tile and shortcuts; no other app can come through that door
        if (own && a.equals("app.bucs.TALK")) { press(0); Net.UI.postDelayed(this::talk, 350); } else if (own && a.equals("app.bucs.TODAY")) { press(0); order("what's on my agenda today?", false, false); }
        else if (a.equals("app.bucs.SECTION")) { String k = String.valueOf(i.getStringExtra("key")).replaceAll("[^a-z_]", ""); if (!k.isEmpty()) { tab(1); one(k, true); } }
        else if (a.equals(Intent.ACTION_SEND)) { String s = i.getStringExtra(Intent.EXTRA_TEXT); if (s != null) { press(0); ask.setText(SHARED + s.trim().substring(0, Math.min(1800, s.trim().length()))); ask.requestFocus(); } }
        else if (a.equals(Intent.ACTION_VIEW) && i.getData() != null && "connect".equals(i.getData().getHost())) { String q = i.getData().getQueryParameter("url"); if (q != null && !Net.known()) { typed = Net.clean(q); fromLink = typed != null; } press(4); }
        i.setAction(Intent.ACTION_MAIN);
    }
    private String typed;
    @SuppressWarnings("deprecation") @Override public void onBackPressed() { if (!section.isEmpty()) { section = ""; tab(tab); } else if (tab != 0) tab(0); else super.onBackPressed(); }

    /** A press on a tab leaves the open section; tab() alone keeps it (after a restore). */
    private void press(int t) { section = ""; tab(t); }
    private void tab(int t) {
        if (t != tab) section = ""; tab = t; for (int i = 0; i < 5; i++) { nav[i].setTextColor(i == t ? Ui.CYAN : Ui.DIM); nav[i].setSelected(i == t); } hide(); page.removeAllViews(); again = null; answers = null; quick = null;
        if (!section.isEmpty()) one(section, true); else if (t == 0) talkPage(); else if (t == 1) list(); else if (t == 2) { section = "roster"; one("roster", true); section = ""; } else if (t == 3) phone(); else link();
        scroll.scrollTo(0, 0); scroll.post(() -> { if (tab == 0 && chat.getChildCount() > 0) scroll.fullScroll(View.FOCUS_DOWN); });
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
        LinearLayout.LayoutParams o = Ui.size(230, 230); o.gravity = Gravity.CENTER_HORIZONTAL; page.addView(orb, o); page.addView(who, Ui.wide(0)); page.addView(say, Ui.wide(6)); page.addView(needBox, Ui.wide(6)); page.addView(chat, Ui.wide(6)); answers = chat;
        if (chat.getChildCount() == 0) { Ui.Grid g = new Ui.Grid(this, 150, 8); for (String q : Net.known() ? new String[]{"What's on today?", "Any threats?", "How is my PC?", "Top headlines", "What needs my decision?", "Weather tomorrow"} : new String[]{"Weather today", "Top headlines", "Torch on", "What's on my agenda?", "Any earthquakes?", "Battery of my phone"}) { TextView t = Ui.text(this, q, 16, Ui.INK, Ui.body); t.setGravity(Gravity.CENTER); t.setPadding(Ui.dp(10), Ui.dp(12), Ui.dp(10), Ui.dp(12)); t.setMinHeight(Ui.dp(48)); t.setBackground(Ui.press(Ui.glass(0xD907121F, Ui.EDGE, 14))); t.setOnClickListener(v -> order(q, false, false)); g.addView(t); } quick = g; page.addView(g, Ui.wide(14)); }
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
        else if (n == 2) { if (!ok) note("That needs the permission. You can allow it in the phone's settings."); else if (!askedFor.isEmpty()) order(askedFor, false, askedHere); else if (!section.isEmpty()) one(section, true); askedFor = ""; }
        else if (n == 3) { Stay.set(this, ok); if (!ok) note("Without notifications BUCS can't tell you about alerts, so it does not stay connected."); tab(4); }
    }
    @Override public void text(String s, boolean last) { if (isFinishing()) return; if (last) { say.setText(""); order(s, true, false); } else { say.setText("“" + s + "”"); say.setTextColor(Ui.INK); } }
    @Override public void state(String s) { for (Orb o : new Orb[]{orb, small}) { o.voice = s; o.invalidate(); } if (s.equals("listen")) { say.setText("Listening…"); say.setTextColor(Ui.CYAN); orb.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY); } else if (s.isEmpty() && "Listening…".contentEquals(say.getText())) say.setText(""); }
    @Override public void level(float v) { orb.level = small.level = v; }
    @Override public void sorry(String s) { say.setText(s); say.setTextColor(Ui.DIM); if (tab != 0) note(s); }

    private void bubble(LinearLayout to, String name, String text, int color, boolean right, java.util.function.Consumer<TextView> keep) {
        LinearLayout k = Ui.card(this); k.setBackground(Ui.glass(right ? 0x2600D9FF : 0xD907121F, Ui.mix(color, .4f), 16)); if (!name.isEmpty()) k.addView(Ui.kicker(this, name, color)); TextView t = Ui.text(this, text, 17, Ui.INK, Ui.body); t.setTextIsSelectable(true); k.addView(t, Ui.wide(name.isEmpty() ? 0 : 5)); LinearLayout.LayoutParams p = Ui.wide(9); if (right) p.leftMargin = Ui.dp(48); else p.rightMargin = Ui.dp(22); to.addView(k, p);
        while (to.getChildCount() > 60) to.removeViewAt(0); if (keep != null) keep.accept(t); if (to == chat && tab == 0) scroll.post(() -> scroll.fullScroll(View.FOCUS_DOWN));
    }
    private void busy(boolean on) { orb.busy = small.busy = on; orb.invalidate(); small.invalidate(); }
    private void colour(String a) { int c = Ui.agent(a); orb.color = small.color = c; who.setTextColor(c); who.setText(a.equalsIgnoreCase("widow") ? "BLACK WIDOW" : a.toUpperCase(Locale.ROOT)); }

    /** Where an answer may still be seen: on the page it was asked on, or else under TALK. */
    private LinearLayout at(LinearLayout to) { return to == chat || to.isAttachedToWindow() ? to : chat; }

    /** Every order goes through here: the phone first, then the PC. here = it comes from a button or box of THIS PHONE, so the phone is meant. */
    private void order(String s, boolean aloud, boolean here) {
        if (s.startsWith("@")) { agent = s.substring(1); colour(agent); section = ""; tab(0); note("You talk to " + who.getText() + "."); return; }
        if (quick != null) { if (quick.getParent() != null) ((ViewGroup) quick.getParent()).removeView(quick); quick = null; } if (answers == null) { if (section.isEmpty()) tab(0); else answers = chat; } LinearLayout to = answers; byVoice = aloud; bubble(to, "", s, Ui.CYAN, true, null); busy(true); hide();
        boolean pc = Net.known(), shared = s.startsWith(SHARED); Net.BG.execute(() -> {                    // a shared text is somebody else's words: never an order to the phone
            Orders.Did d; try { d = shared ? null : Orders.run(this, s, pc && !here); } catch (RuntimeException e) { d = new Orders.Did("That did not work on this phone."); } Orders.Did did = d;
            Net.UI.post(() -> {
                if (isDestroyed()) return;
                if (did != null) did(did, s, to, aloud, here); else if (!pc) { rest(); bubble(at(to), "SIDEKICK", "That needs your PC, where your agents live. Connect it once under LINK. On its own this phone can do weather, news, earthquakes, calendar, notes, timers, alarms, calls, maps, torch and apps.", Ui.CYAN, false, null); }
                else { posting++; Net.post("/api/command", Net.obj("text", s, "source", "ui", "speak", false, "agent", agent.isEmpty() ? JSONObject.NULL : agent), r -> {
                    posting--; if (isDestroyed()) return; if (r.optBoolean("away") && !shared && App.seen > 0) { alone(r, s, to, aloud); return; }
                    if (!r.optBoolean("ok")) { rest(); bubble(at(to), "BUCS", r.optString("error", "That did not work."), Ui.RED, false, null); return; }
                    Turn t = new Turn(); t.box = to; t.aloud = aloud || loud(); String id = r.optString("id"); turns.put(id, t); List<JSONObject> l = early.remove(id); if (l != null) for (JSONObject m : l) heard(m); if (posting == 0) early.clear();
                    if (!Net.live) { Net.link(); Net.UI.postDelayed(() -> { if (turns.containsKey(id) && t.el == null && !Net.live && !t.told && !isDestroyed()) { t.told = true; bubble(at(to), "BUCS", "Your PC took the order, but the line to it is broken: " + Net.why + " The answer comes when it is back.", Ui.ORANGE, false, null); } }, 9000); }
                }); }
            });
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
    private void alone(JSONObject r, String s, LinearLayout to, boolean aloud) {
        Net.BG.execute(() -> {
            Orders.Did d; try { d = Orders.run(this, s, false); } catch (RuntimeException e) { d = null; } Orders.Did did = d == null || d.none ? null : d;
            Net.UI.post(() -> { if (isDestroyed()) return; if (did != null) did(did, s, to, aloud, true); else { rest(); bubble(at(to), "BUCS", r.optString("error"), Ui.RED, false, null); } });
        });
    }
    private void rest() { if (posting == 0) early.clear(); busy(posting > 0 || !turns.isEmpty()); }
    /** After a pause: what became of the orders that were still open? */
    private void missed() {
        if (turns.isEmpty() || !Net.known()) return; Set<String> open = new HashSet<>(turns.keySet());
        Net.get("/api/engine", d -> {
            if (!d.optBoolean("ok") || isDestroyed()) return; for (String k : new String[]{"recent", "active"}) { JSONArray a = d.optJSONArray(k); for (int i = 0; a != null && i < a.length(); i++) { JSONObject c = a.optJSONObject(i); if (c != null && open.remove(c.optString("id")) && c.optString("stage").matches("done|failed|error|cancelled")) heard(c); } }
            for (String id : open) { Turn t = turns.remove(id); if (t != null) bubble(at(t.box), "BUCS", "The answer is no longer available. Please ask again.", Ui.ORANGE, false, null); } rest();
        });
    }
    private static boolean loud() { return Net.P.getBoolean("loud", false); }
    private void next() { if (byVoice && Net.P.getBoolean("talkon", true) && !isFinishing() && App.seen > 0) voice.listen(); }
    private void heard(JSONObject m) {
        String id = m.optString("id"); Turn t = turns.get(id); if (t == null) { if (posting > 0) { if (!early.containsKey(id)) early.put(id, new ArrayList<>()); early.get(id).add(m); if (early.size() > 40) early.clear(); } return; }
        String a = m.optString("agent", "jarvis"), stage = m.optString("stage"), txt = ""; if (at(t.box) != t.box) { t.box = chat; t.el = null; }
        if (!a.isEmpty() && !a.equals("null")) colour(a);
        if (stage.equals("progress") && !m.optString("detail").isEmpty()) { say.setText(m.optString("detail")); say.setTextColor(Ui.DIM); }
        if (stage.equals("delta")) { double ms = m.optDouble("t_ms", 0); if (ms <= t.last) return; t.last = ms; t.buf.append(m.optString("text")); txt = t.buf.toString().trim(); }      // pieces; a new line repeats old ones
        else if (!m.isNull("reply")) { txt = m.optString("reply").trim(); String all = t.buf.toString().trim(); if (all.length() > txt.length() && all.startsWith(txt)) txt = all; }      // the last message holds only the first 600 letters
        if (!txt.isEmpty()) { if (t.el == null) bubble(t.box, who.getText().toString(), txt, orb.color, false, e -> t.el = e); else t.el.setText(txt); }
        if (stage.matches("done|failed|error|cancelled")) { turns.remove(id); rest(); say.setText(""); boolean done = stage.equals("done"); if (!done && txt.isEmpty()) bubble(t.box, "BUCS", m.optString("error").isEmpty() || m.isNull("error") ? "Stopped." : m.optString("error"), Ui.ORANGE, false, null); if (done && m.optString("reply").length() >= 600) whole(id, t, txt); else if (done) aloud(t, txt); needs(); }
    }
    private void aloud(Turn t, String txt) { if (t.aloud && App.seen > 0) voice.say(txt, byVoice ? this::next : null); }
    /** The line carries only the first 600 letters of a long answer, and pieces may have been missed: the whole one is asked for once. */
    private void whole(String id, Turn t, String have) {
        Net.get("/api/mobile/reply/" + id, d -> {
            if (isDestroyed()) return; String all = d.optString("reply").trim(), txt = d.optBoolean("ok") && all.length() >= 590 ? all : have + "\n… (shortened)";
            if (t.el != null) t.el.setText(txt); aloud(t, txt);
        });
    }
    @Override public void hear(JSONObject m) {
        String t = m.optString("type"); if (t.equals("out")) { me = new JSONObject(); need = null; needDraw(); status(); note("Your sign-in has ended. Write the password again: LINK."); if (tab == 4 && section.isEmpty()) tab(4); return; }
        if (t.equals("line")) { status(); if (m.optBoolean("on")) { mine(); missed(); if (again != null) again.run(); } return; }
        if (t.equals("cmd")) heard(m);
        if (t.matches("talk|computeruse|hyperdrive|mobile|agentos")) { Net.UI.removeCallbacks(looking); Net.UI.postDelayed(looking, 300); }
    }
    private final Runnable looking = this::needs;
    private void status() { boolean k = Net.known(); int c = !k ? Ui.DIM : Net.live ? Ui.GREEN : Ui.ORANGE; pill.setText(!k ? "THIS PHONE" : Net.live ? "● LIVE" : "○ NO PC"); pill.setTextColor(c); pill.setBackground(Ui.glass(Ui.mix(c, .10f), Ui.mix(c, .4f), 14)); stop.setVisibility(k ? View.VISIBLE : View.GONE); }
    private static boolean good(JSONObject s) { JSONArray g = s.optJSONArray("groups"); if (g == null || g.length() == 0) return false; for (int i = 0; i < g.length(); i++) if (g.optJSONObject(i) == null || g.optJSONObject(i).optJSONArray("items") == null) return false; else { JSONArray l = g.optJSONObject(i).optJSONArray("items"); for (int j = 0; j < l.length(); j++) if (l.optJSONObject(j) == null || l.optJSONObject(j).optString("key").isEmpty()) return false; } return true; }
    private void mine() {
        Net.get("/api/mobile", d -> { if (isDestroyed()) return; if (d.optBoolean("ok")) { me = d; needs(); if (!listed) Net.get("/api/mobile/sections", s -> { if (!s.optBoolean("ok") || !good(s)) return; listed = true; if (s.toString().equals(Net.P.getString("sections", ""))) return; sections = s; Net.P.edit().putString("sections", s.toString()).apply(); if (tab == 1 && section.isEmpty() && find.isEmpty() && !isDestroyed()) tab(1); }); } if (tab == 4 && section.isEmpty() && !inside) tab(4); });      // the PC may have learned new sections since
    }
    private void stopAll() { voice.hush(); Net.post("/api/connection/stop", Net.obj(), r -> { JSONArray s = r.optJSONArray("stopped"); note(!r.optBoolean("ok") ? "NOT stopped: " + r.optString("error") : s == null || s.length() == 0 ? "Nothing was running." : "Stopped."); rest(); }); }

    // ── what waits for a yes ──
    private void needs() {
        if (!me.optBoolean("hands")) { need = null; needDraw(); return; }
        Net.get("/api/connection", d -> { JSONObject n = d.optJSONObject("waiting"); if (n != null && need != null && n.optString("id").equals(need.optString("id")) && n.optString("text").equals(need.optString("text"))) return; need = n; needDraw(); });
    }
    private void needDraw() {
        needBox.removeAllViews(); orb.ask = small.ask = need != null; nav[0].setText(need != null ? "TALK ●" : "TALK"); if (need == null) return; boolean q = need.optString("kind").equals("question"); String id = need.optString("id");
        LinearLayout k = Ui.card(this); k.setBackground(Ui.glass(0x26FF8A1F, Ui.ORANGE, 16)); k.addView(Ui.kicker(this, "Needs your yes", Ui.ORANGE)); k.addView(Ui.text(this, need.optString("text"), 17, Ui.INK, Ui.body), Ui.wide(6)); EditText e = q ? Ui.field(this, "Your answer", null) : null; if (q) k.addView(e, Ui.wide(8));
        LinearLayout r = Ui.row(this); r.addView(Ui.button(this, q ? "SEND ANSWER" : "YES", Ui.GREEN, () -> decide(id, true, q ? e.getText().toString().trim() : "")), Ui.part(1, 0)); r.addView(Ui.button(this, "NO", Ui.RED, () -> decide(id, false, "")), Ui.part(1, 8)); k.addView(r, Ui.wide(10)); needBox.addView(k);
    }
    private void decide(String id, boolean yes, String text) { need = null; needDraw(); Net.post("/api/sidekick/decide", Net.obj("id", id, "yes", yes, "text", text), r -> { if (!r.optBoolean("ok")) note("NOT DONE: " + r.optString("error", "it was not waiting any more")); needs(); }); }

    // ── sections ──
    private View tile(String key, String title, String a) {
        int c = Ui.agent(a); LinearLayout k = Ui.row(this); k.setPadding(Ui.dp(12), Ui.dp(8), Ui.dp(10), Ui.dp(8)); k.setMinimumHeight(Ui.dp(56)); k.setBackground(Ui.press(Ui.glass(0xD907121F, Ui.mix(c, .38f), 14))); View d = new View(this); GradientDrawable g = new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, new int[]{c, Ui.mix(c, .25f)}); g.setCornerRadius(Ui.dp(3)); d.setBackground(g); k.addView(d, Ui.size(5, 26)); k.addView(Ui.text(this, title, 16, Ui.INK, Ui.body), Ui.part(1, 10));
        k.setClickable(true); k.setFocusable(true); k.setContentDescription(title); k.setOnClickListener(v -> { section = key; one(key, true); }); return k;
    }
    private void list() {
        EditText f = Ui.field(this, "Find a section", null); f.setText(find); page.addView(f, Ui.wide(4)); LinearLayout in = Ui.col(this); page.addView(in); Runnable draw = () -> {
            in.removeAllViews(); String q = find.toLowerCase(Locale.ROOT); int n = 0; JSONArray gs = sections.optJSONArray("groups"); if (gs == null) gs = new JSONArray();
            for (int i = -1; i < gs.length(); i++) { Ui.Grid g = new Ui.Grid(this, 156, 8); String name; if (i < 0) { name = "This phone · works without the PC"; for (String[] a : Here.ALL) if (a[1].toLowerCase(Locale.ROOT).contains(q)) g.addView(tile(a[0], a[1], a[2])); } else { JSONObject o = gs.optJSONObject(i); name = o.optString("name"); JSONArray it = o.optJSONArray("items"); for (int j = 0; j < it.length(); j++) { JSONObject x = it.optJSONObject(j); if ((x.optString("title") + " " + x.optString("key")).toLowerCase(Locale.ROOT).contains(q)) g.addView(tile(x.optString("key"), x.optString("title"), x.optString("agent"))); } } n += g.getChildCount(); if (g.getChildCount() > 0) { in.addView(Ui.kicker(this, name, Ui.CYAN), Ui.wide(20)); in.addView(g, Ui.wide(9)); } }
            if (n == 0) in.addView(Ui.text(this, "No section of that name.", 16, Ui.DIM, Ui.body), Ui.wide(20));
        }; draw.run(); f.addTextChangedListener(new android.text.TextWatcher() { @Override public void beforeTextChanged(CharSequence s, int a, int b, int c) {} @Override public void onTextChanged(CharSequence s, int a, int b, int c) {} @Override public void afterTextChanged(android.text.Editable e) { find = e.toString().trim(); draw.run(); } });
    }
    private void phone() { page.addView(Ui.kicker(this, "This phone · works without the PC", Ui.CYAN), Ui.wide(6)); Ui.Grid g = new Ui.Grid(this, 156, 8); for (String[] a : Here.ALL) g.addView(tile(a[0], a[1], a[2])); page.addView(g, Ui.wide(9)); LinearLayout now = Ui.col(this); page.addView(now, Ui.wide(4)); answers = Ui.col(this); fill("p_phone", now, null, null, null); again = () -> fill("p_phone", now, null, null, null); try { buttons(Here.read("p_tools").getJSONArray("actions"), Ui.CYAN, true); } catch (Here.Missing | IOException | JSONException e) { /* the buttons need nothing */ } page.addView(answers, Ui.wide(4)); }
    private void buttons(JSONArray a, int c, boolean here) { if (a == null || a.length() == 0) return; Ui.Grid g = new Ui.Grid(this, 104, 8); for (int i = 0; i < a.length(); i++) { JSONArray x = a.optJSONArray(i); if (x == null) continue; TextView b = Ui.button(this, x.optString(0), c, () -> order(x.optString(1), false, here)); b.setTextSize(10.5f); b.setPadding(Ui.dp(6), Ui.dp(6), Ui.dp(6), Ui.dp(6)); g.addView(b); } page.addView(g, Ui.wide(14)); }

    private void one(String key, boolean fresh) {
        section = key; again = null; quick = null; page.removeAllViews(); hide(); scroll.scrollTo(0, 0); String title = key, a = "jarvis"; for (String[] x : Here.ALL) if (x[0].equals(key)) { title = x[1]; a = x[2]; } JSONArray gs = sections.optJSONArray("groups"); for (int i = 0; gs != null && i < gs.length(); i++) for (int j = 0; j < gs.optJSONObject(i).optJSONArray("items").length(); j++) { JSONObject x = gs.optJSONObject(i).optJSONArray("items").optJSONObject(j); if (x.optString("key").equals(key)) { title = x.optString("title"); a = x.optString("agent"); } }
        int c = Ui.agent(a); boolean pc = !key.startsWith("p_"); LinearLayout h = Ui.row(this); if (tab != 2 || !key.equals("roster")) { TextView back = Ui.button(this, "‹", c, () -> { section = ""; tab(tab); }); back.setContentDescription("Back"); h.addView(back, Ui.size(46, 46)); } LinearLayout n = Ui.col(this); n.addView(Ui.text(this, title, 17, Ui.INK, Ui.disp)); TextView sub = Ui.text(this, "reading…", 13.5f, Ui.DIM, Ui.body); n.addView(sub, Ui.wide(4)); h.addView(n, Ui.part(1, 12)); page.addView(h, Ui.wide(4));
        LinearLayout body = Ui.col(this), acts = Ui.col(this); page.addView(body); page.addView(acts); LinearLayout out = Ui.col(this); answers = out; page.addView(out, Ui.wide(4)); String t = title;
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
                if (bl != null) Blocks.draw(body, bl, c, s -> order(s, false, false)); WorldMap now = map(body); if (old != null && now != null) now.view(old.view());
                if (acts != null && ok && !kept.acts) { kept.acts = true; acts.removeAllViews(); LinearLayout was = page; page = acts; JSONObject q = d.optJSONObject("ask"); if (q != null) { EditText f = Ui.field(this, q.optString("hint"), null); f.setOnEditorActionListener((v, x, e) -> { String s = f.getText().toString().trim(); if (!s.isEmpty() && (e == null || e.getAction() == KeyEvent.ACTION_DOWN)) { f.setText(""); if (key.equals("p_notes")) Net.BG.execute(() -> { String said = Orders.noted(s); Net.UI.post(() -> { if (isDestroyed()) return; note(said); fill(key, body, sub, null, null); }); }); else order(q.optString("say").replace("{x}", s), false, key.startsWith("p_")); } return true; }); page.addView(f, Ui.wide(16)); } buttons(d.optJSONArray("actions"), c, key.startsWith("p_")); page = was; }
            });
        });
    }

    // ── the link to the PC ──
    private void link() {
        inside = false; boolean k = Net.known(); LinearLayout a = Ui.card(this); page.addView(a, Ui.wide(4));
        if (!k) {
            a.addView(Ui.kicker(this, "Connect your PC", Ui.CYAN)); a.addView(Ui.text(this, "On your PC open MOBILE COMMAND. It shows an address and helps you to set a password. Type both here, once.", 16, Ui.INK, Ui.body), Ui.wide(8)); inside = true;
            EditText u = Ui.field(this, "Address, like pc.tail1234.ts.net", null), w = Ui.field(this, "Password", null); u.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI); w.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD); w.setTypeface(Ui.body); u.setText(typed != null ? typed : Net.base()); boolean ended = typed == null && Net.P.getBoolean("ended", false); a.addView(u, Ui.wide(12)); a.addView(w, Ui.wide(8)); TextView m = Ui.text(this, "", 15, Ui.ORANGE, Ui.body); String[] sure = {""}; if (ended) m.setText("Your sign-in has ended. Write the password once more."); else if (fromLink) m.setText("This address came from a link: " + Uri.parse(typed).getAuthority() + ". Connect only if your PC shows the same one.");
            TextView b = Ui.button(this, "CONNECT", Ui.CYAN, () -> {
                String base = Net.clean(u.getText().toString()); if (base == null) { m.setText("That is not an address BUCS can use. Outside your own Wi-Fi it must start with https://."); return; }
                if (base.startsWith("http:") && !base.contains("127.0.0.1") && !sure[0].equals(base)) { sure[0] = base; m.setText("This address is not encrypted: others in the same Wi-Fi could read along, and this phone can't control the PC over it. In any other Wi-Fi a stranger's machine with this number would get your sign-in. Press CONNECT again if that is all right, or use the Tailscale address."); return; }
                m.setText("Asking your PC…"); hide(); Full.wipe(); Net.P.edit().putString("base", base).remove("bucs_phone").remove("bucs_session").putBoolean("open", false).apply(); String pass = w.getText().toString();
                Net.BG.execute(() -> { JSONObject r = Net.ask("POST", "/api/auth/login", Net.obj("password", pass).toString().getBytes(StandardCharsets.UTF_8), "application/json"); JSONObject s = Net.ask("GET", "/api/mobile", null, null); Net.UI.post(() -> { boolean ok = s.optBoolean("ok"); if (!ok) { m.setText(r.optBoolean("ok") ? s.optString("error") : r.optString("error")); return; } if (Net.cookies().isEmpty()) Net.P.edit().putBoolean("open", true).apply(); Net.P.edit().remove("ended").apply(); me = s; typed = null; fromLink = false; listed = false; Net.link(); Stay.wake(this); status(); mine(); tab(4); }); });
            }); a.addView(b, Ui.wide(12)); a.addView(m, Ui.wide(8)); page.addView(info("WITHOUT A PC", "This phone's own sections, notes, timers, calls, maps, headlines, weather and earthquakes work at once: SECTIONS, first group."), Ui.wide(10));
        } else {
            boolean hands = me.optBoolean("hands"), kept = me.optJSONObject("phone") != null; String host = String.valueOf(Uri.parse(Net.base()).getAuthority()); a.addView(Ui.kicker(this, Net.live ? "Connected" : "Not connected right now", Net.live ? Ui.GREEN : Ui.ORANGE)); a.addView(Ui.text(this, host, 17, Ui.INK, Ui.body), Ui.wide(6)); if (!Net.live && !Net.why.isEmpty()) a.addView(Ui.text(this, Net.why, 15, Ui.DIM, Ui.body), Ui.wide(4));
            LinearLayout p = Ui.card(this); p.addView(Ui.kicker(this, "This phone may", Ui.CYAN)); p.addView(Ui.text(this, hands ? "FULL CONTROL" : kept ? "SEE AND ASK" : "SEE AND ASK, FOR 12 HOURS", 16, hands ? Ui.GREEN : Ui.INK, Ui.disp), Ui.wide(8)); p.addView(Ui.text(this, hands ? "Your orders work on the PC, and you can answer its questions here." : "It reads every section and asks every agent. To steer the PC and to answer its questions, the PC must allow this phone.", 15.5f, Ui.DIM, Ui.body), Ui.wide(6));
            if (!hands && code.isEmpty() && !me.optBoolean("host")) p.addView(Ui.button(this, "ASK FOR MORE POWER", Ui.CYAN, this::more), Ui.wide(12)); else if (!code.isEmpty()) { p.addView(Ui.text(this, "Press ALLOW on the PC, in MOBILE COMMAND. The number there must be", 15.5f, Ui.INK, Ui.body), Ui.wide(12)); p.addView(Ui.text(this, code, 34, Ui.CYAN, Ui.disp), Ui.wide(6)); } page.addView(p, Ui.wide(10));
        }
        LinearLayout s = Ui.card(this); s.addView(Ui.kicker(this, "How it behaves", Ui.CYAN)); s.addView(toggle("Read every answer aloud", "loud", false, null)); s.addView(toggle("Keep listening after a spoken answer", "talkon", true, null)); if (k && !Net.base().startsWith("https:") && !Net.base().startsWith("http://127.0.0.1")) s.addView(Ui.text(this, "Alerts and approvals while the app is closed need the encrypted address (Tailscale).", 15, Ui.DIM, Ui.body), Ui.wide(8)); else if (k) s.addView(toggle("Stay connected: alerts and approvals while the app is closed", "stay", false, on -> { if (on && Build.VERSION.SDK_INT >= 33 && !Here.may(Manifest.permission.POST_NOTIFICATIONS)) requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 3); else Stay.set(this, on); })); page.addView(s, Ui.wide(10));
        if (k) page.addView(Ui.button(this, "FORGET THIS PC", Ui.RED, () -> { if (System.currentTimeMillis() - shown > 5000) { shown = System.currentTimeMillis(); note("Press again to forget it. The phone's pass is deleted here; remove it on the PC as well."); return; } Stay.set(this, false); Net.cut(); Full.wipe(); Net.P.edit().remove("base").remove("bucs_phone").remove("bucs_session").remove("open").remove("ended").remove("sections").apply(); me = new JSONObject(); need = null; code = ""; turns.clear(); busy(false); needDraw(); status(); tab(4); }), Ui.wide(12));
        page.addView(info("PRIVATE", "Orders, answers and keys go between this phone and your own PC. There is no BUCS server in between. Weather, headlines and earthquakes come straight from their open sources, with your place rounded to about a kilometre. Speech is recognised by your phone's own service."), Ui.wide(12));
        try { page.addView(Ui.text(this, "BUCS for Android " + getPackageManager().getPackageInfo(getPackageName(), 0).versionName + " · Stark Industries × Bobbiey", 13, Ui.DIM, Ui.body), Ui.wide(14)); } catch (PackageManager.NameNotFoundException e) { /* it is this app */ }
    }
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
