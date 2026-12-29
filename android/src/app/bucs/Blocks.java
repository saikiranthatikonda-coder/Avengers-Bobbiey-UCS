package app.bucs;

import android.content.Context;
import android.graphics.*;
import android.view.*;
import android.widget.*;
import org.json.*;

/** Draws what a section is made of (mobilesections.py on the PC, Here.java on the phone): figures, bars, lists, maps, sentences, agents. */
final class Blocks {
    interface Does { void order(String sentence);
        /** A small button inside a row. The app knows a few fixed words; anything else does nothing (Main.act). */
        default void act(String word, String arg, TextView button) { } }

    static void draw(LinearLayout to, JSONArray blocks, int color, Does does) {
        Context c = to.getContext();
        for (int i = 0; i < blocks.length(); i++) {
            JSONObject b = blocks.optJSONObject(i); if (b == null) continue; String t = b.optString("t"), title = b.optString("title"); JSONArray items = b.optJSONArray("items");
            if (!title.isEmpty()) { TextView k = Ui.kicker(c, title, color); to.addView(k, Ui.wide(18)); }
            LinearLayout.LayoutParams p = Ui.wide(title.isEmpty() ? 12 : 8);
            if (t.equals("text")) { LinearLayout k = Ui.card(c); TextView x = Ui.text(c, b.optString("text"), 16, Ui.INK, Ui.body); x.setTextIsSelectable(true); k.addView(x); to.addView(k, p); }
            else if (items == null) continue;
            else if (t.equals("figures")) to.addView(figures(c, items, color), p);
            else if (t.equals("bars")) to.addView(bars(c, items, color), p);
            else if (t.equals("rows")) to.addView(rows(c, items, b.optInt("n", items.length()), does), p);
            else if (t.equals("agents")) to.addView(agents(c, items, does), p);
            else if (t.equals("map")) {
                TextView say = Ui.text(c, "Two fingers zoom. Tap a point to read it.", 14, Ui.DIM, Ui.body); say.setPadding(Ui.dp(4), Ui.dp(8), Ui.dp(4), 0);
                to.addView(new WorldMap(c, items, o -> { String s = o.optString("title") + (o.optString("sub").isEmpty() ? "" : "\n" + o.optString("sub")); say.setText(s); say.setTextColor(Ui.INK); }), p); to.addView(say, Ui.wide(0));
            }
        }
    }
    static View figures(Context c, JSONArray a, int color) {
        Ui.Grid g = new Ui.Grid(c, 104, 8);
        for (int i = 0; i < a.length(); i++) {
            JSONObject f = a.optJSONObject(i); LinearLayout k = Ui.card(c); k.setPadding(Ui.dp(11), Ui.dp(11), Ui.dp(11), Ui.dp(11)); String v = f.optString("v");
            if (f.has("pct")) { Ring r = new Ring(c, (float) f.optDouble("pct"), v, color); k.addView(r, Ui.size(-1, 62)); k.setContentDescription(f.optString("k") + " " + v); }
            else k.addView(Ui.text(c, v, v.length() > 16 ? 14 : v.length() > 9 ? 17 : 23, Ui.INK, Ui.bold), Ui.wide(0));
            TextView n = Ui.text(c, f.optString("k"), 13, Ui.DIM, Ui.body); if (f.has("pct")) n.setGravity(Gravity.CENTER); k.addView(n, Ui.wide(5)); g.addView(k);
        }
        return g;
    }
    static View bars(Context c, JSONArray a, int color) {
        LinearLayout k = Ui.card(c);
        for (int i = 0; i < a.length(); i++) {
            JSONObject f = a.optJSONObject(i); LinearLayout r = Ui.row(c); r.addView(Ui.text(c, f.optString("k"), 15, Ui.INK, Ui.body), Ui.part(1, 0)); r.addView(Ui.text(c, f.optString("v"), 15, color, Ui.bold)); k.addView(r, Ui.wide(i == 0 ? 0 : 10));
            final float of = (float) f.optDouble("of", 0); final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
            k.addView(new View(c) { @Override protected void onDraw(Canvas g) { float h = getHeight(), w = getWidth(); p.setColor(0x1F00D9FF); g.drawRoundRect(0, 0, w, h, h, h, p); p.setColor(color); if (of > 0) g.drawRoundRect(0, 0, Math.max(h, w * of), h, h, h, p); } }, bar());
        }
        return k;
    }
    private static LinearLayout.LayoutParams bar() { LinearLayout.LayoutParams p = Ui.size(-1, 6); p.topMargin = Ui.dp(5); return p; }

    static View rows(Context c, JSONArray a, int n, Does does) {
        LinearLayout k = Ui.card(c); k.setPadding(Ui.dp(14), Ui.dp(4), Ui.dp(14), Ui.dp(6));
        for (int i = 0; i < a.length(); i++) {
            JSONObject f = a.optJSONObject(i); LinearLayout r = Ui.row(c); r.setGravity(Gravity.TOP); r.setPadding(0, Ui.dp(10), 0, Ui.dp(10)); int tone = Ui.tone(f.optString("tone"));
            if (!f.optString("tone").isEmpty()) { View d = new View(c); d.setBackground(Ui.glass(tone, 0, 4)); LinearLayout.LayoutParams p = Ui.size(8, 8); p.setMargins(0, Ui.dp(6), Ui.dp(10), 0); r.addView(d, p); }
            LinearLayout m = Ui.col(c); m.addView(Ui.text(c, f.optString("title"), 16, Ui.INK, Ui.body)); if (!f.optString("sub").isEmpty()) m.addView(Ui.text(c, f.optString("sub"), 13.5f, Ui.DIM, Ui.body), Ui.wide(3)); r.addView(m, Ui.part(1, 0));
            if (!f.optString("tag").isEmpty()) { TextView g = Ui.text(c, f.optString("tag"), 12.5f, tone, Ui.bold); g.setPadding(Ui.dp(8), Ui.dp(2), 0, 0); g.setMaxWidth(Ui.dp(120)); r.addView(g); }
            String url = f.optString("url"); if (url.startsWith("https://")) { r.setBackground(Ui.press(Ui.glass(0, 0, 8))); r.setOnClickListener(v -> Ui.web(c, url)); r.setMinimumHeight(Ui.dp(48)); m.addView(Ui.text(c, "OPEN THE SOURCE", 9.5f, Ui.CYAN, Ui.disp), Ui.wide(5)); }
            if (i > 0) { View l = new View(c); l.setBackgroundColor(0x1A00D9FF); k.addView(l, Ui.size(-1, 1)); } k.addView(r, Ui.wide(0)); JSONArray d = f.optJSONArray("do"); if (d == null || d.length() == 0 || does == null) continue;
            LinearLayout x = Ui.row(c); for (int j = 0; j < Math.min(3, d.length()); j++) { JSONArray w = d.optJSONArray(j); if (w == null) continue; String word = w.optString(1), arg = w.optString(2); TextView[] b = new TextView[1]; b[0] = Ui.button(c, w.optString(0), word.matches("stop|no|drop") ? Ui.DIM : word.equals("yes") ? Ui.GREEN : Ui.CYAN, () -> does.act(word, arg, b[0])); b[0].setTextSize(10); b[0].setPadding(Ui.dp(5), Ui.dp(6), Ui.dp(5), Ui.dp(6)); x.addView(b[0], Ui.part(1, j > 0 ? 8 : 0)); } x.setPadding(0, 0, 0, Ui.dp(12)); k.addView(x, Ui.wide(0));
        }
        if (n > a.length()) k.addView(Ui.text(c, "and " + (n - a.length()) + " more in the full section", 13.5f, Ui.DIM, Ui.body), Ui.wide(4));
        return k;
    }
    static View agents(Context c, JSONArray a, Does does) {
        Ui.Grid g = new Ui.Grid(c, 150, 10);
        for (int i = 0; i < a.length(); i++) {
            JSONObject f = a.optJSONObject(i); int col = Ui.agent(f.optString("key")); String name = f.optString("name"), st = f.optString("status"), task = f.optString("task"); boolean busy = !st.isEmpty() && !st.equals("idle");
            LinearLayout k = Ui.card(c); k.setBackground(Ui.press(Ui.glass(0xD907121F, Ui.mix(col, busy ? .9f : .4f), 16))); LinearLayout h = Ui.row(c); View d = new View(c); d.setBackground(Ui.glass(Ui.mix(col, .25f), col, 8)); h.addView(d, Ui.size(16, 16));
            TextView n = Ui.text(c, name, 11.5f, col, Ui.disp); h.addView(n, Ui.part(1, 9)); k.addView(h); k.addView(Ui.text(c, f.optString("role"), 14.5f, Ui.INK, Ui.body), Ui.wide(7)); k.addView(Ui.text(c, busy ? task.isEmpty() ? st : task : "ready", 13, busy ? Ui.ORANGE : Ui.DIM, Ui.body), Ui.wide(4));
            k.setClickable(true); k.setFocusable(true); k.setContentDescription("Talk to " + name); k.setOnClickListener(v -> does.order("@" + f.optString("key"))); g.addView(k);
        }
        return g;
    }
    static final class Ring extends View {
        final float v; final String s; final int col; final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG); final RectF b = new RectF();
        Ring(Context c, float v, String s, int col) { super(c); this.v = v; this.s = s; this.col = col; }
        @Override protected void onDraw(Canvas c) {
            float d = Math.min(getWidth(), getHeight()) - Ui.dp(6), x = getWidth() / 2f, y = getHeight() / 2f; b.set(x - d / 2, y - d / 2, x + d / 2, y + d / 2); p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(Ui.dp(5)); p.setStrokeCap(Paint.Cap.ROUND); p.setColor(0x2400D9FF); c.drawArc(b, 135, 270, false, p);
            p.setColor(col); if (v > 0) c.drawArc(b, 135, 2.7f * Math.min(100, v), false, p); p.setStyle(Paint.Style.FILL); p.setColor(Ui.INK); p.setTypeface(Ui.bold); p.setTextAlign(Paint.Align.CENTER); p.setTextSize(Ui.dp(s.length() > 5 ? 13 : 17)); c.drawText(s, x, y + p.getTextSize() * .34f, p);
        }
    }
}
