package app.bucs;

import android.content.Context;
import android.graphics.*;
import android.view.MotionEvent;
import android.view.View;

/** SIDEKICK, the one face of BUCS: the same drawing as static/orb.js, in Android's own strokes. It takes the colour of the agent that works. */
final class Orb extends View {
    int color = Ui.CYAN; String voice = ""; boolean busy, ask, floating; float level; private String mood = ""; private long moodAt, awake, blinkAt; private final Path shape = new Path();
    private float gx, gy, wide, hot, tx, ty, cr = 0, cg = 217, cb = 255; private long touched = -9999, poke = -9999, last;
    private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG); private final long born = System.nanoTime();
    private final RectF box = new RectF(); private final Path clip = new Path(); private final Matrix turn = new Matrix();

    Orb(Context c) { super(c); setDefaultFocusHighlightEnabled(false); setContentDescription("SIDEKICK. Tap to talk."); setFocusable(true); }
    void look(float x, float y) { float d = (float) Math.hypot(x, y); if (d < 1) d = 1; float pull = d / (d + Math.max(46, getWidth() * .55f)); tx = x / d * pull; ty = y / d * pull; touched = now(); }
    void poke() { poke = now(); }
    /** A face of its own for a while (Mood). */
    void mood(String m) { if (m.equals(mood)) return; mood = m; moodAt = now(); invalidate(); }
    /** At the edge of the screen a swipe on it moves it. Without this Android takes it for its own "back". */
    @Override protected void onSizeChanged(int a, int b, int x, int y) { super.onSizeChanged(a, b, x, y); mine(); }
    /** At the edge of the screen Android's own "back" would take the drag. The place must be claimed for every new window: the orb goes away when BUCS opens and comes back with the same size. */
    private void mine() { if (floating && getWidth() > 0 && android.os.Build.VERSION.SDK_INT >= 29) setSystemGestureExclusionRects(java.util.Collections.singletonList(new Rect(0, 0, getWidth(), getHeight()))); }
    @Override protected void onAttachedToWindow() { super.onAttachedToWindow(); post(this::mine); }
    /** Over other apps it rests: something happened, so it draws again for a few seconds. */
    void wake() { awake = now(); invalidate(); }
    private static long now() { return System.nanoTime() / 1_000_000; }
    @Override public boolean onTouchEvent(MotionEvent e) { look(e.getX() - getWidth() / 2f, e.getY() - getHeight() / 2f); hot = e.getAction() == MotionEvent.ACTION_UP ? 0 : 1; return super.onTouchEvent(e); }
    private static int a(int c, float a) { return c & 0xffffff | Math.round(Math.max(0, Math.min(1, a)) * 255) << 24; }
    private static float out3(double x) { return (float) (1 - Math.pow(1 - Math.max(0, Math.min(1, x)), 3)); }

    @Override protected void onDraw(Canvas c) {
        float S = Math.min(getWidth(), getHeight()); if (S < 4) return;
        c.save(); c.translate((getWidth() - S) / 2, (getHeight() - S) / 2);
        long n = now(); float dt = last == 0 ? .016f : Math.min(.1f, (n - last) / 1000f); last = n; double t = (System.nanoTime() - born) / 1e9;
        float m = S / 2, r = S * .31f, R = S * .38f, quick = 1 - (float) Math.exp(-dt * 15), slow = 1 - (float) Math.exp(-dt * 6);
        cr += (Color.red(color) - cr) * slow; cg += (Color.green(color) - cg) * slow; cb += (Color.blue(color) - cb) * slow; int col = Color.rgb(Math.round(cr), Math.round(cg), Math.round(cb)), clear = a(col, 0);
        boolean away = n - touched > 4000; float X = away ? (float) (.62 * Math.sin(t * .8) * Math.sin(t * .33 + 1)) : tx, Y = away ? (float) (.3 * Math.sin(t * .51)) : ty;
        gx += (X - gx) * quick; gy += (Y - gy) * quick; if (away) hot *= 1 - quick;
        boolean talk = !voice.isEmpty(); float lvl = !talk ? 0 : level > 0 ? level : (float) (.4 + .35 * Math.sin(t * 9) * Math.sin(t * 3.7)); double q = (n - poke) / 1000.0;
        float jelly = q < 1.1 ? (float) (Math.exp(-q * 4.5) * Math.cos(q * 21) * .13) : 0;
        p.setStyle(Paint.Style.FILL); p.setShader(new RadialGradient(m, m, S / 2, new int[]{a(col, .34f + .3f * lvl + .2f * hot), a(col, .34f + .3f * lvl + .2f * hot), clear}, new float[]{0, .5f, 1}, Shader.TileMode.CLAMP)); c.drawRect(0, 0, S, S, p); p.setShader(null);
        if (q < 1) for (int i = 0; i < 10; i++) { double g = i * .628 + .3; float k = out3(q / .75), d = R + (S * .47f - R) * k; p.setColor(a(Ui.ARMY[i], 1 - k)); c.drawCircle(m + (float) Math.cos(g) * d, m + (float) Math.sin(g) * d, S * .017f * (1.2f - k), p); }
        double mt = (n - moodAt) / 1000.0; if (mood.equals("dance")) { c.translate((float) Math.sin(mt * 7) * S * .05f, -(float) Math.abs(Math.sin(mt * 7)) * S * .05f); c.rotate((float) Math.sin(mt * 7) * 9, m, m); }
        c.translate(m + gx * S * .022f, m + gy * S * .022f); c.scale(1 + jelly, 1 - jelly); c.translate(-m, -m);
        SweepGradient ring = new SweepGradient(m, m, new int[]{clear, col, Color.WHITE}, new float[]{0, .55f, 1}); turn.setRotate((float) Math.toDegrees(t * (busy ? 4.5 : 1.1)) % 360, m, m); ring.setLocalMatrix(turn);
        p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(S * (.026f + .008f * hot)); p.setColor(Color.WHITE); p.setShader(ring); c.drawCircle(m, m, R, p); p.setShader(null);
        p.setStyle(Paint.Style.FILL); p.setColor(Ui.GROUND); c.drawCircle(m, m, r, p);
        c.save(); clip.reset(); clip.addCircle(m, m, r, Path.Direction.CW); c.clipPath(clip);
        float lx = m - gx * r * .3f, ly = m + r * .5f - gy * r * .2f; p.setShader(new RadialGradient(lx, ly, r * 1.2f, a(col, .36f), clear, Shader.TileMode.CLAMP)); c.drawRect(0, 0, S, S, p);
        float sx = m - r * .12f - gx * r * .16f, sy = m - r * .66f - gy * r * .1f; p.setShader(new LinearGradient(0, sy - r * .26f, 0, sy + r * .3f, 0x5CFFFFFF, 0x00FFFFFF, Shader.TileMode.CLAMP));
        c.save(); c.rotate(-11, sx, sy); box.set(sx - r * .5f, sy - r * .24f, sx + r * .5f, sy + r * .24f); c.drawOval(box, p); c.restore(); p.setShader(null); c.restore();
        boolean blink = floating ? n >= blinkAt && n < blinkAt + 130 : t % 4.3 < .13, happy = q > .05 && q < .95; float w = r * (ask ? .19f : .155f) * (1 + .08f * hot), E = gy * .36f - (busy ? .1f : 0), h = r * (ask ? .36f : voice.equals("listen") ? .34f + .08f * lvl : busy ? .21f : .3f) * (1 + .1f * hot); if (blink) h = r * .03f;
        boolean own = !mood.isEmpty() && !ask && !happy && face(c, m, r, gx, E, t, mt); if (!own) for (int side = -1; side <= 1; side += 2) {
            float ex0 = Math.max(-.86f, Math.min(.86f, gx * .46f + side * .34f)), tn = (float) Math.sqrt(1 - ex0 * ex0) / .94f, ex = m + ex0 * r, ey = m + E * r, ew = w * tn;
            float gw = ew + S * .062f; p.setShader(new RadialGradient(ex, ey, Math.max(gw, h + S * .062f), new int[]{a(col, .75f), a(col, .5f), clear}, new float[]{0, .35f, 1}, Shader.TileMode.CLAMP)); c.drawCircle(ex, ey, Math.max(gw, h + S * .062f), p); p.setShader(null); p.setColor(Color.WHITE);
            if (happy) { p.setStyle(Paint.Style.STROKE); p.setStrokeCap(Paint.Cap.ROUND); p.setStrokeWidth(r * .125f); float z = r * .17f * tn; box.set(ex - z, ey + r * .09f - z, ex + z, ey + r * .09f + z); c.drawArc(box, 200, 139, false, p); p.setStyle(Paint.Style.FILL); }
            else { box.set(ex - ew, ey - h, ex + ew, ey + h); c.drawRoundRect(box, Math.min(ew, h), Math.min(ew, h), p); }
        }
        if (voice.equals("speak")) { p.setColor(col); for (int i = 0; i < 5; i++) { float k = r * (.03f + .1f * (float) Math.abs(Math.sin(t * 11 + i * 1.3))), bx = m + gx * r * .4f + (i - 2) * r * .13f; c.drawRect(bx - r * .03f, m + (E + .54f) * r - k, bx + r * .03f, m + (E + .54f) * r + k, p); } }
        c.restore();
        if (!isShown() || getWindowVisibility() != VISIBLE) return; if (!floating) { postInvalidateDelayed(!talk && Brain.busy() ? 50 : talk || busy || !away || q < 1 ? 8 : 33); return; }
        // over other apps all day: it moves while something happens, then it only blinks now and then, and asleep it draws nothing
        boolean calm = android.animation.ValueAnimator.areAnimatorsEnabled() && !getContext().getSystemService(android.os.PowerManager.class).isPowerSaveMode();
        if (talk || busy || q < 1.1 || !mood.isEmpty() && !mood.matches("asleep|nap|sleepy")) postInvalidateDelayed(!talk && Brain.busy() ? 50 : 16); else if (n - awake < 5000) postInvalidateDelayed(50);
        else if (calm && mood.isEmpty()) { if (n >= blinkAt && n < blinkAt + 200) postInvalidateDelayed(40); else { if (n >= blinkAt) blinkAt = n + 5000 + n % 4000; postInvalidateDelayed(blinkAt - n); } }
    }
    private void eyes(float m, float r, float gx, float y, java.util.function.BiConsumer<float[], Integer> one) { for (int q = -1; q <= 1; q += 2) { float e = Math.max(-.86f, Math.min(.86f, gx * .46f + q * .34f)); one.accept(new float[]{m + e * r, m + y * r}, q); } }
    private void pen(float w) { p.setStyle(Paint.Style.STROKE); p.setStrokeCap(Paint.Cap.ROUND); p.setStrokeJoin(Paint.Join.ROUND); p.setStrokeWidth(w); }
    private void smile(Canvas c, float m, float r, float gx, float y, float a, boolean up) { pen(r * .075f); float x = m + gx * .4f * r, yy = m + (y + .42f) * r, k = a * r; box.set(x - k, yy - k * .8f, x + k, yy + k * .8f); if (!up) box.offset(0, k * .9f); c.drawArc(box, up ? 25 : 205, 130, false, p); p.setStyle(Paint.Style.FILL); }
    /** The faces of the popup on the PC (sidekick_app.py), in Android's strokes. false = this mood has the usual eyes. */
    private boolean face(Canvas c, float m, float r, float gx, float y, double t, double mt) {
        p.setShader(null); p.setColor(Color.WHITE); p.setStyle(Paint.Style.FILL);
        switch (mood) {
            case "love": { float a = r * (.21f + .03f * (float) Math.sin(mt * 9)); eyes(m, r, gx, y, (e, q) -> { shape.reset(); for (int i = 0; i <= 30; i++) { double g = i * Math.PI / 15; float hx = e[0] + a * (float) Math.pow(Math.sin(g), 3) * 1.05f, hy = e[1] - a * (float) (13 * Math.cos(g) - 5 * Math.cos(2 * g) - 2 * Math.cos(3 * g) - Math.cos(4 * g)) / 15; if (i == 0) shape.moveTo(hx, hy); else shape.lineTo(hx, hy); } shape.close(); p.setColor(0xFFFF6B9D); c.drawPath(shape, p); p.setColor(Color.WHITE); }); smile(c, m, r, gx, y, .15f, true); return true; }
            case "proud": eyes(m, r, gx, y, (e, q) -> { float a = r * (.25f + .03f * (float) Math.sin(mt * 8)); double u = .22 * Math.sin(mt * 5) * q; shape.reset(); for (int i = 0; i < 10; i++) { float k = i % 2 == 0 ? a : a * .46f, sx = e[0] + (float) Math.sin(u + i * Math.PI / 5) * k, sy = e[1] - (float) Math.cos(u + i * Math.PI / 5) * k; if (i == 0) shape.moveTo(sx, sy); else shape.lineTo(sx, sy); } shape.close(); p.setColor(0xFFFFE27A); c.drawPath(shape, p); p.setColor(Color.WHITE); }); smile(c, m, r, gx, y, .22f, true); return true;
            case "happy": case "dance": pen(r * .11f); eyes(m, r, gx, y, (e, q) -> { float a = .19f * r; box.set(e[0] - a, e[1] - a * .7f, e[0] + a, e[1] + a * 1.3f); c.drawArc(box, 200, 140, false, p); }); smile(c, m, r, gx, y, .16f, true); return true;
            case "giggle": pen(r * .095f); eyes(m, r, gx, y, (e, q) -> { float a = .15f * r; shape.reset(); shape.moveTo(e[0] + q * a, e[1] - a); shape.lineTo(e[0] - q * a, e[1]); shape.lineTo(e[0] + q * a, e[1] + a); c.drawPath(shape, p); }); p.setStyle(Paint.Style.FILL); { float x = m + gx * .4f * r, yy = m + (y + .5f) * r, k = r * (.09f + .04f * (float) Math.abs(Math.sin(mt * 22))); box.set(x - .17f * r, yy - k, x + .17f * r, yy + k * 1.5f); c.drawArc(box, 0, 180, true, p); } return true;
            case "wink": eyes(m, r, gx, y, (e, q) -> { if (q < 0) { p.setStyle(Paint.Style.FILL); box.set(e[0] - .155f * r, e[1] - .3f * r, e[0] + .155f * r, e[1] + .3f * r); c.drawRoundRect(box, .155f * r, .155f * r, p); } else { pen(r * .11f); float a = .19f * r; box.set(e[0] - a, e[1] - a * .5f, e[0] + a, e[1] + a * 1.3f); c.drawArc(box, 200, 140, false, p); } }); smile(c, m, r, gx + .12f, y, .15f, true); return true;
            case "dizzy": pen(r * .055f); eyes(m, r, gx * .3f, y, (e, q) -> { shape.reset(); for (int i = 0; i < 24; i++) { double g = q * (i * .42 + mt * 9); float sx = e[0] + (float) Math.cos(g) * r * .0105f * i, sy = e[1] + (float) Math.sin(g) * r * .0105f * i; if (i == 0) shape.moveTo(sx, sy); else shape.lineTo(sx, sy); } c.drawPath(shape, p); }); shape.reset(); for (int i = 0; i < 9; i++) { float sx = m + (i - 4) * .05f * r, sy = m + (y + .52f) * r + (float) Math.sin(i * 1.6 + mt * 8) * .035f * r; if (i == 0) shape.moveTo(sx, sy); else shape.lineTo(sx, sy); } c.drawPath(shape, p); p.setStyle(Paint.Style.FILL); return true;
            case "surprised": { float a = r * (.2f + .06f * (float) Math.exp(-mt * 5)); eyes(m, r, gx, y - .06f, (e, q) -> { box.set(e[0] - a, e[1] - a * 1.15f, e[0] + a, e[1] + a * 1.15f); c.drawOval(box, p); }); pen(r * .05f); float x = m + gx * .4f * r, yy = m + (y + .46f) * r; box.set(x - .075f * r, yy - .09f * r, x + .075f * r, yy + .09f * r); c.drawOval(box, p); p.setStyle(Paint.Style.FILL); return true; }
            case "sad": eyes(m, r, gx, y + .08f, (e, q) -> { box.set(e[0] - .15f * r, e[1] - .2f * r, e[0] + .15f * r, e[1] + .24f * r); c.drawRoundRect(box, .13f * r, .13f * r, p); shape.reset(); shape.moveTo(e[0] - q * .17f * r, e[1] - .22f * r); shape.lineTo(e[0] + q * .17f * r, e[1] - .22f * r); shape.lineTo(e[0] + q * .17f * r, e[1] + .02f * r); shape.close(); p.setColor(Ui.GROUND); c.drawPath(shape, p); p.setColor(Color.WHITE); }); smile(c, m, r, gx, y, .14f, false); return true;
            case "sleepy": { float k = r * (.1f + .05f * (float) Math.sin(t * 1.1)); eyes(m, r, gx * .4f, .12f, (e, q) -> { box.set(e[0] - .17f * r, e[1] - k, e[0] + .17f * r, e[1] + k); c.drawRoundRect(box, k, k, p); }); return true; }
            case "yawn": { float o = r * (float) Math.sin(Math.min(1, mt / 1.3) * Math.PI); pen(r * .09f); eyes(m, r, 0, -.08f, (e, q) -> { float a = .17f * r; box.set(e[0] - a, e[1] - a * .9f, e[0] + a, e[1] + a * .7f); c.drawArc(box, 25, 130, false, p); }); p.setStyle(Paint.Style.FILL); box.set(m - .13f * r, m + .36f * r - .2f * o - .02f * r, m + .13f * r, m + .36f * r + .2f * o + .02f * r); c.drawOval(box, p); return true; }
            case "asleep": case "nap": pen(r * .085f); eyes(m, r, 0, .1f, (e, q) -> { float a = .18f * r; box.set(e[0] - a, e[1] - a, e[0] + a, e[1] + a * .5f); c.drawArc(box, 25, 130, false, p); }); p.setStyle(Paint.Style.FILL); return true;
            default: return false;
        }
    }
    /** Where it is dropped to be closed. */
    static final class Bin extends View {
        private boolean hot; private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG); Bin(Context c) { super(c); }
        void hot(boolean on) { if (on == hot) return; hot = on; if (on) performHapticFeedback(android.view.HapticFeedbackConstants.VIRTUAL_KEY); invalidate(); }
        @Override protected void onDraw(Canvas c) { float m = getWidth() / 2f, r = m * (hot ? .92f : .74f), a = r * .3f; p.setStyle(Paint.Style.FILL); p.setColor(hot ? 0xE0FF4D6A : 0xD007121F); c.drawCircle(m, m, r, p); p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(Ui.dp(2.5f)); p.setStrokeCap(Paint.Cap.ROUND); p.setColor(hot ? Color.WHITE : Ui.RED); c.drawCircle(m, m, r, p); c.drawLine(m - a, m - a, m + a, m + a, p); c.drawLine(m + a, m - a, m - a, m + a, p); }
    }
    @Override protected void onWindowVisibilityChanged(int v) { super.onWindowVisibilityChanged(v); if (v == VISIBLE) invalidate(); }
}
