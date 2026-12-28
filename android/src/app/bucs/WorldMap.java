package app.bucs;

import android.content.Context;
import android.graphics.*;
import android.view.*;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.*;
import org.json.*;

/** A world map of its own: land from Natural Earth (public domain), points on it, two fingers to zoom, a tap to read. No map service is asked. */
final class WorldMap extends View {
    private static Path land;
    private final JSONArray pts; private final java.util.function.Consumer<JSONObject> tap; private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG); private final Matrix m = new Matrix(); private final Path shown = new Path();
    private float cx = 10, cy = 15, z = 0, fit = 1; private int sel = -1; private final GestureDetector move; private final ScaleGestureDetector pinch;

    WorldMap(Context c, JSONArray points, java.util.function.Consumer<JSONObject> onTap) {
        super(c); setDefaultFocusHighlightEnabled(false); pts = points; tap = onTap; setBackground(Ui.glass(0xFF03101C, Ui.EDGE, 16)); setClipToOutline(true); setContentDescription("Map with " + points.length() + " places");
        pinch = new ScaleGestureDetector(c, new ScaleGestureDetector.SimpleOnScaleGestureListener() { @Override public boolean onScale(ScaleGestureDetector d) { zoom(d.getScaleFactor(), d.getFocusX(), d.getFocusY()); return true; } });
        move = new GestureDetector(c, new GestureDetector.SimpleOnGestureListener() {
            @Override public boolean onDown(MotionEvent e) { return true; }
            @Override public boolean onScroll(MotionEvent a, MotionEvent b, float dx, float dy) { if (z <= fit * 1.02f && Math.abs(dy) > Math.abs(dx)) return false; getParent().requestDisallowInterceptTouchEvent(true); cx += dx / z; cy -= dy / z; hold(); return true; }
            @Override public boolean onDoubleTap(MotionEvent e) { zoom(2.2f, e.getX(), e.getY()); return true; }
            @Override public boolean onSingleTapConfirmed(MotionEvent e) { pick(e.getX(), e.getY()); performClick(); return true; }
        });
        Net.BG.execute(() -> { land(c); postInvalidate(); });
    }
    private static synchronized void land(Context c) {
        if (land != null) return; Path out = new Path(); out.setFillType(Path.FillType.EVEN_ODD);
        try {
            JSONObject t = new JSONObject(new String(Net.drain(c.getAssets().open("land.json")), StandardCharsets.UTF_8)); JSONArray sc = t.getJSONObject("transform").getJSONArray("scale"), tr = t.getJSONObject("transform").getJSONArray("translate"), arcs = t.getJSONArray("arcs");
            float[][] a = new float[arcs.length()][];
            for (int i = 0; i < a.length; i++) { JSONArray r = arcs.getJSONArray(i); a[i] = new float[r.length() * 2]; double x = 0, y = 0; for (int j = 0; j < r.length(); j++) { x += r.getJSONArray(j).getDouble(0); y += r.getJSONArray(j).getDouble(1); a[i][j * 2] = (float) (x * sc.getDouble(0) + tr.getDouble(0)); a[i][j * 2 + 1] = (float) (y * sc.getDouble(1) + tr.getDouble(1)); } }
            JSONArray geo = t.getJSONObject("objects").getJSONObject("land").getJSONArray("geometries");
            for (int g = 0; g < geo.length(); g++) { JSONArray poly = geo.getJSONObject(g).getJSONArray("arcs"); boolean multi = geo.getJSONObject(g).getString("type").equals("MultiPolygon"); for (int i = 0; i < poly.length(); i++) { if (multi) for (int k = 0; k < poly.getJSONArray(i).length(); k++) ring(out, poly.getJSONArray(i).getJSONArray(k), a); else ring(out, poly.getJSONArray(i), a); } }
        } catch (IOException | JSONException e) { return; }                                  // then the points stand on an empty sea
        land = out;
    }
    private static void ring(Path out, JSONArray r, float[][] a) throws JSONException {
        Path one = new Path(); float turn = 0, was = 0; boolean over = false;                    // Russia and Fiji cross the date line: go on past 180° and draw the rest on the other side, no line across the world
        boolean first = true; for (int i = 0; i < r.length(); i++) { int k = r.getInt(i); float[] s = a[k < 0 ? ~k : k]; int n = s.length / 2; for (int j = first ? 0 : 1; j < n; j++) { int q = k < 0 ? n - 1 - j : j; float x = s[q * 2], y = s[q * 2 + 1]; if (!first && y > -60 && Math.abs(x - was) > 180) { turn += x < was ? 360 : -360; over = true; } was = x; if (first) { one.moveTo(x, -y); first = false; } else one.lineTo(x + turn, -y); } } one.close();
        out.addPath(one); if (over) { out.addPath(one, 360, 0); out.addPath(one, -360, 0); }
    }
    @Override protected void onMeasure(int ws, int hs) { int w = MeasureSpec.getSize(ws); setMeasuredDimension(w, Math.min(Math.round(w * .62f), Ui.dp(420))); }
    @Override protected void onSizeChanged(int w, int h, int ow, int oh) {
        float old = fit; fit = Math.max(w / 360f, h / 172f); z = z == 0 || z <= old * 1.02f ? fit : Math.max(fit, z);      // turned: the whole world stays the whole world
        if (ow == 0 && pts.length() > 1) {                                                    // a small area (radar) starts filled with it
            double a = 90, b = -90, c = 180, d = -180; for (int i = 0; i < pts.length(); i++) { JSONObject o = pts.optJSONObject(i); a = Math.min(a, o.optDouble("lat")); b = Math.max(b, o.optDouble("lat")); c = Math.min(c, o.optDouble("lon")); d = Math.max(d, o.optDouble("lon")); }
            if (b - a < 30 && d - c < 60) { z = (float) Math.min(w / Math.max(1, (d - c) * 1.3), h / Math.max(.6, (b - a) * 1.4)); cx = (float) (c + d) / 2; cy = (float) (a + b) / 2; }
        }
        if (ow == 0 && was != null) { cx = was[0]; cy = was[1]; z = Math.max(fit, was[2]); }
        hold();
    }
    private float[] was; float[] view() { return z == 0 ? null : new float[]{cx, cy, z}; } void view(float[] v) { was = v; }      // new points, the same view
    private void zoom(float k, float fx, float fy) { float w = getWidth() / 2f, h = getHeight() / 2f, lon = cx + (fx - w) / z, lat = cy - (fy - h) / z; z = Math.max(fit, Math.min(fit * 60, z * k)); cx = lon - (fx - w) / z; cy = lat + (fy - h) / z; getParent().requestDisallowInterceptTouchEvent(true); hold(); }
    private void hold() { float w = getWidth() / 2f / z, h = getHeight() / 2f / z; cx = Math.max(-180 + w, Math.min(180 - w, cx)); cy = Math.max(Math.min(-88 + h, 0), Math.min(Math.max(84 - h, 0), cy)); invalidate(); }
    private float x(JSONObject o) { return getWidth() / 2f + ((float) o.optDouble("lon") - cx) * z; }
    private float y(JSONObject o) { return getHeight() / 2f - ((float) o.optDouble("lat") - cy) * z; }
    private void pick(float x, float y) { double best = Ui.dp(28); sel = -1; for (int i = 0; i < pts.length(); i++) { double d = Math.hypot(x(pts.optJSONObject(i)) - x, y(pts.optJSONObject(i)) - y); if (d < best) { best = d; sel = i; } } if (sel >= 0) tap.accept(pts.optJSONObject(sel)); invalidate(); }
    @Override public boolean performClick() { return super.performClick(); }
    @Override public boolean onTouchEvent(MotionEvent e) { pinch.onTouchEvent(e); if (!pinch.isInProgress()) move.onTouchEvent(e); return true; }
    @Override protected void onDraw(Canvas c) {
        float w = getWidth() / 2f, h = getHeight() / 2f; p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(1); p.setColor(0x1A00D9FF);
        
        if (land != null) { m.setScale(z, z); m.postTranslate(w - cx * z, h + cy * z); land.transform(m, shown); p.setStyle(Paint.Style.FILL); p.setColor(0xFF0B2A3F); c.drawPath(shown, p); p.setStyle(Paint.Style.STROKE); p.setColor(0x7A00D9FF); p.setStrokeWidth(Ui.dp(.7f)); c.drawPath(shown, p); }
        float see = getWidth() / z, step = see > 120 ? 30 : see > 40 ? 10 : see > 12 ? 5 : see > 5 ? 2 : see > 2 ? 1 : .5f; p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(1); p.setColor(see > 120 ? 0x1A00D9FF : 0x3300D9FF);      // the grid gets finer with the zoom
        for (float g = (float) Math.ceil((cx - see / 2) / step) * step; g <= cx + see / 2; g += step) { float x = w + (g - cx) * z; c.drawLine(x, 0, x, getHeight(), p); } float up = getHeight() / z / 2; for (float g = (float) Math.ceil((cy - up) / step) * step; g <= cy + up; g += step) { float y = h - (g - cy) * z; c.drawLine(0, y, getWidth(), y, p); }
        if (see < 40) for (int i = 0; i < pts.length(); i++) { JSONObject o = pts.optJSONObject(i); if (!o.optString("layer").equals("me")) continue; float km = z / 111f, squash = (float) Math.cos(Math.toRadians(o.optDouble("lat"))); p.setColor(0x6634D399); for (int r : new int[]{50, 100, 150}) c.drawOval(x(o) - r * km / squash, y(o) - r * km, x(o) + r * km / squash, y(o) + r * km, p); }      // around you: 50, 100, 150 km
        p.setStyle(Paint.Style.FILL);
        for (int i = pts.length() - 1; i >= 0; i--) { JSONObject o = pts.optJSONObject(i); float x = x(o), y = y(o); if (x < -20 || y < -20 || x > getWidth() + 20 || y > getHeight() + 20) continue; boolean me = o.optString("layer").equals("me"); int k = me ? Ui.GREEN : o.optString("tone").isEmpty() ? Ui.CYAN : Ui.tone(o.optString("tone")); float r = Ui.dp(me ? 5 : o.optString("tone").equals("bad") ? 4.2f : 2.8f); p.setColor(Ui.mix(k, .22f)); c.drawCircle(x, y, r * 2.4f, p); p.setColor(k); c.drawCircle(x, y, r, p); if (i == sel) { p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(Ui.dp(1.6f)); p.setColor(Color.WHITE); c.drawCircle(x, y, r * 2.6f, p); p.setStyle(Paint.Style.FILL); } }
    }
}
