package app.bucs;

import android.app.Activity;
import android.content.*;
import android.content.res.ColorStateList;
import android.graphics.*;
import android.graphics.drawable.*;
import android.net.Uri;
import android.text.InputType;
import android.view.*;
import android.view.inputmethod.EditorInfo;
import android.widget.*;
import java.util.*;

/** Colours, letters and the few building pieces every screen uses. Same palette as the dashboard. */
final class Ui {
    static final int GROUND = 0xFF02060D, PANEL = 0xFF07121F, EDGE = 0x3D00D9FF, CYAN = 0xFF00D9FF, INK = 0xFFE8F7FF, DIM = 0xFF8FB4C8, ORANGE = 0xFFFF8A1F, RED = 0xFFFF4D6A, GREEN = 0xFF50FA7B, GOLD = 0xFFF2C14E;
    static final String[] NAMES = {"jarvis", "captain", "stark", "widow", "hawkeye", "hulk", "thor", "vision", "doom", "bob"};
    static final int[] ARMY = {CYAN, 0xFF3B82F6, 0xFFFF6B00, 0xFFC74545, 0xFFA78BFA, 0xFF22C55E, 0xFFFACC15, 0xFFE879F9, 0xFF2BD46F, GOLD};
    static Typeface disp, body, bold;

    static void load(Context c) {
        if (disp != null) return;
        disp = font(c, "orbitron.ttf", Typeface.DEFAULT_BOLD); body = font(c, "rajdhani-medium.ttf", Typeface.create("sans-serif-condensed", Typeface.NORMAL)); bold = font(c, "rajdhani-bold.ttf", Typeface.create("sans-serif-condensed", Typeface.BOLD));
    }
    private static Typeface font(Context c, String f, Typeface or) { try { return Typeface.createFromAsset(c.getAssets(), f); } catch (RuntimeException e) { return or; } }
    static int agent(String a) { for (int i = 0; i < NAMES.length; i++) if (NAMES[i].equalsIgnoreCase(a)) return ARMY[i]; return CYAN; }
    static int tone(String t) { return "bad".equals(t) ? RED : "warn".equals(t) ? ORANGE : "good".equals(t) ? GREEN : DIM; }
    static int dp(float v) { return Math.round(v * App.me.getResources().getDisplayMetrics().density); }
    static int mix(int c, float a) { return c & 0xffffff | Math.round(a * 255) << 24; }

    static TextView text(Context c, String s, float size, int color, Typeface f) {
        TextView t = new TextView(c); t.setText(s); t.setTextSize(size); t.setTextColor(color); t.setTypeface(f); t.setIncludeFontPadding(false); t.setLineSpacing(dp(2), 1); return t;
    }
    static TextView kicker(Context c, String s, int color) { TextView t = text(c, s.toUpperCase(Locale.ROOT), 10.5f, color, disp); t.setLetterSpacing(.14f); return t; }
    static Drawable glass(int fill, int edge, float radius) { GradientDrawable g = new GradientDrawable(); g.setColor(fill); g.setCornerRadius(dp(radius)); if (edge != 0) g.setStroke(Math.max(1, dp(1)), edge); return g; }
    static Drawable press(Drawable d) { return new RippleDrawable(ColorStateList.valueOf(0x4400D9FF), d, null); }
    static LinearLayout col(Context c) { LinearLayout l = new LinearLayout(c); l.setOrientation(LinearLayout.VERTICAL); return l; }
    static LinearLayout row(Context c) { LinearLayout l = new LinearLayout(c); l.setGravity(Gravity.CENTER_VERTICAL); return l; }
    static LinearLayout card(Context c) { LinearLayout l = col(c); l.setBackground(glass(0xD907121F, EDGE, 16)); l.setPadding(dp(14), dp(13), dp(14), dp(13)); return l; }
    static LinearLayout.LayoutParams wide(float top) { LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2); p.topMargin = dp(top); return p; }
    static LinearLayout.LayoutParams part(float weight, float left) { LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, -2, weight); p.leftMargin = dp(left); return p; }
    static LinearLayout.LayoutParams size(float w, float h) { return new LinearLayout.LayoutParams(w < 0 ? (int) w : dp(w), h < 0 ? (int) h : dp(h)); }

    static TextView button(Context c, String s, int color, Runnable r) {
        TextView t = text(c, s, 12, color, disp); t.setGravity(Gravity.CENTER); t.setLetterSpacing(.06f); t.setMinHeight(dp(46)); t.setPadding(dp(16), dp(8), dp(16), dp(8));
        t.setBackground(press(glass(mix(color, .10f), mix(color, .55f), 12))); t.setClickable(true); t.setFocusable(true); t.setOnClickListener(v -> r.run());
        t.setAccessibilityDelegate(new View.AccessibilityDelegate() { @Override public void onInitializeAccessibilityNodeInfo(View h, android.view.accessibility.AccessibilityNodeInfo i) { super.onInitializeAccessibilityNodeInfo(h, i); i.setClassName("android.widget.Button"); } });
        return t;
    }
    static EditText field(Context c, String hint, java.util.function.Consumer<String> go) {
        EditText e = new EditText(c); e.setHint(hint); e.setTextSize(17); e.setTypeface(body); e.setTextColor(INK); e.setHintTextColor(0xFF7F9FB2); e.setSingleLine(true); e.setBackground(glass(0xB302060D, EDGE, 12)); e.setPadding(dp(14), dp(12), dp(14), dp(12)); e.setMinHeight(dp(48));
        e.setImeOptions(EditorInfo.IME_ACTION_SEND | EditorInfo.IME_FLAG_NO_EXTRACT_UI); e.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        if (go != null) enter(e, () -> { String s = e.getText().toString().trim(); if (!s.isEmpty()) go.accept(s); });
        return e;
    }
    /** The keyboard's own key, and Enter on a real keyboard: one press is one press, also when it is held down. */
    static void enter(EditText e, Runnable go) { e.setOnEditorActionListener((v, a, k) -> { if (k == null || k.getAction() == KeyEvent.ACTION_DOWN && k.getRepeatCount() == 0) go.run(); return true; }); }
    /** Children side by side, as many as fit, all of one width. */
    static final class Grid extends ViewGroup {
        final int min, gap;
        Grid(Context c, float minDp, float gapDp) { super(c); min = dp(minDp); gap = dp(gapDp); }
        private int cols(int w) { return Math.max(1, (w + gap) / (min + gap)); }
        @Override protected void onMeasure(int ws, int hs) {
            int w = MeasureSpec.getSize(ws), n = cols(w), cw = (w - gap * (n - 1)) / n, y = 0;
            for (int i = 0; i < getChildCount(); i += n) {
                int h = 0; for (int j = i; j < Math.min(i + n, getChildCount()); j++) { View v = getChildAt(j); v.measure(MeasureSpec.makeMeasureSpec(cw, MeasureSpec.EXACTLY), MeasureSpec.UNSPECIFIED); h = Math.max(h, v.getMeasuredHeight()); }
                for (int j = i; j < Math.min(i + n, getChildCount()); j++) getChildAt(j).measure(MeasureSpec.makeMeasureSpec(cw, MeasureSpec.EXACTLY), MeasureSpec.makeMeasureSpec(h, MeasureSpec.EXACTLY));
                y += h + gap;
            }
            setMeasuredDimension(w, Math.max(0, y - gap));
        }
        @Override protected void onLayout(boolean ch, int l, int t, int r, int b) {
            int n = cols(r - l), y = 0; for (int i = 0; i < getChildCount(); i += n) { int h = 0; for (int j = i; j < Math.min(i + n, getChildCount()); j++) { View v = getChildAt(j); int x = (j - i) * (v.getMeasuredWidth() + gap); v.layout(x, y, x + v.getMeasuredWidth(), y + v.getMeasuredHeight()); h = v.getMeasuredHeight(); } y += h + gap; }
        }
    }
    static void tailscale(Context c) { Intent i = c.getPackageManager().getLaunchIntentForPackage("com.tailscale.ipn"); if (i == null || !go(c, i, null)) web(c, "https://play.google.com/store/apps/details?id=com.tailscale.ipn"); }
    static void web(Context c, String url) { if (url == null || !url.startsWith("https://")) return; go(c, new Intent(Intent.ACTION_VIEW, Uri.parse(url)), "No browser is installed."); }
    static boolean go(Context c, Intent i, String or) { try { if (!(c instanceof Activity)) i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK); c.startActivity(i); return true; } catch (ActivityNotFoundException | SecurityException e) { if (or != null) Toast.makeText(c, or, Toast.LENGTH_LONG).show(); return false; } }
}
