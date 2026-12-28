package app.bucs;

import android.content.Context;
import android.graphics.*;
import android.view.MotionEvent;
import android.view.View;

/** SIDEKICK, the one face of BUCS: the same drawing as static/orb.js, in Android's own strokes. It takes the colour of the agent that works. */
final class Orb extends View {
    int color = Ui.CYAN; String voice = ""; boolean busy, ask; float level;
    private float gx, gy, wide, hot, tx, ty, cr = 0, cg = 217, cb = 255; private long touched = -9999, poke = -9999, last;
    private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG); private final long born = System.nanoTime();
    private final RectF box = new RectF(); private final Path clip = new Path(); private final Matrix turn = new Matrix();

    Orb(Context c) { super(c); setDefaultFocusHighlightEnabled(false); setContentDescription("SIDEKICK. Tap to talk."); setFocusable(true); }
    void look(float x, float y) { float d = (float) Math.hypot(x, y); if (d < 1) d = 1; float pull = d / (d + Math.max(46, getWidth() * .55f)); tx = x / d * pull; ty = y / d * pull; touched = now(); }
    void poke() { poke = now(); }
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
        c.translate(m + gx * S * .022f, m + gy * S * .022f); c.scale(1 + jelly, 1 - jelly); c.translate(-m, -m);
        SweepGradient ring = new SweepGradient(m, m, new int[]{clear, col, Color.WHITE}, new float[]{0, .55f, 1}); turn.setRotate((float) Math.toDegrees(t * (busy ? 4.5 : 1.1)) % 360, m, m); ring.setLocalMatrix(turn);
        p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(S * (.026f + .008f * hot)); p.setColor(Color.WHITE); p.setShader(ring); c.drawCircle(m, m, R, p); p.setShader(null);
        p.setStyle(Paint.Style.FILL); p.setColor(Ui.GROUND); c.drawCircle(m, m, r, p);
        c.save(); clip.reset(); clip.addCircle(m, m, r, Path.Direction.CW); c.clipPath(clip);
        float lx = m - gx * r * .3f, ly = m + r * .5f - gy * r * .2f; p.setShader(new RadialGradient(lx, ly, r * 1.2f, a(col, .36f), clear, Shader.TileMode.CLAMP)); c.drawRect(0, 0, S, S, p);
        float sx = m - r * .12f - gx * r * .16f, sy = m - r * .66f - gy * r * .1f; p.setShader(new LinearGradient(0, sy - r * .26f, 0, sy + r * .3f, 0x5CFFFFFF, 0x00FFFFFF, Shader.TileMode.CLAMP));
        c.save(); c.rotate(-11, sx, sy); box.set(sx - r * .5f, sy - r * .24f, sx + r * .5f, sy + r * .24f); c.drawOval(box, p); c.restore(); p.setShader(null); c.restore();
        boolean blink = t % 4.3 < .13, happy = q > .05 && q < .95; float w = r * (ask ? .19f : .155f) * (1 + .08f * hot), E = gy * .36f - (busy ? .1f : 0), h = r * (ask ? .36f : voice.equals("listen") ? .34f + .08f * lvl : busy ? .21f : .3f) * (1 + .1f * hot); if (blink) h = r * .03f;
        for (int side = -1; side <= 1; side += 2) {
            float ex0 = Math.max(-.86f, Math.min(.86f, gx * .46f + side * .34f)), tn = (float) Math.sqrt(1 - ex0 * ex0) / .94f, ex = m + ex0 * r, ey = m + E * r, ew = w * tn;
            float gw = ew + S * .062f; p.setShader(new RadialGradient(ex, ey, Math.max(gw, h + S * .062f), new int[]{a(col, .75f), a(col, .5f), clear}, new float[]{0, .35f, 1}, Shader.TileMode.CLAMP)); c.drawCircle(ex, ey, Math.max(gw, h + S * .062f), p); p.setShader(null); p.setColor(Color.WHITE);
            if (happy) { p.setStyle(Paint.Style.STROKE); p.setStrokeCap(Paint.Cap.ROUND); p.setStrokeWidth(r * .125f); float z = r * .17f * tn; box.set(ex - z, ey + r * .09f - z, ex + z, ey + r * .09f + z); c.drawArc(box, 200, 139, false, p); p.setStyle(Paint.Style.FILL); }
            else { box.set(ex - ew, ey - h, ex + ew, ey + h); c.drawRoundRect(box, Math.min(ew, h), Math.min(ew, h), p); }
        }
        if (voice.equals("speak")) { p.setColor(col); for (int i = 0; i < 5; i++) { float k = r * (.03f + .1f * (float) Math.abs(Math.sin(t * 11 + i * 1.3))), bx = m + gx * r * .4f + (i - 2) * r * .13f; c.drawRect(bx - r * .03f, m + (E + .54f) * r - k, bx + r * .03f, m + (E + .54f) * r + k, p); } }
        c.restore();
        if (isShown() && getWindowVisibility() == VISIBLE) postInvalidateDelayed(talk || busy || !away || q < 1 ? 8 : 33);
    }
    @Override protected void onWindowVisibilityChanged(int v) { super.onWindowVisibilityChanged(v); if (v == VISIBLE) invalidate(); }
}
