package app.bucs;

import android.Manifest;
import android.animation.ValueAnimator;
import android.app.*;
import android.content.*;
import android.content.res.Configuration;
import android.graphics.*;
import android.hardware.display.DisplayManager;
import android.os.*;
import android.provider.Settings;
import android.view.*;
import android.view.animation.OvershootInterpolator;
import org.json.*;

/** SIDEKICK over every app: a small living orb the person switched on. Tap: its window. Hold: talk. Drag it anywhere, throw it to an edge, drop it on the ✕ to close it.
    It is gone on the lock screen, in full screen videos and while BUCS itself is open. It sees nothing of other apps: only that they are touched is known to Android, and not even that is asked for. */
public final class Side extends Service implements Net.Hears, Voice.Heard {
    static Side me; private static final int NOTE = 10, SPECIAL = 1 << 30, MIC = 1 << 7; private static final int[] SIZES = {60, 74, 48};      // the two types of ServiceInfo, by number: the names are newer than Android 8
    Context c; private WindowManager w; private Orb orb; private WindowManager.LayoutParams at; private Pop pop; Voice voice; Mood mood; private boolean dark, veil, spoken, lost; private long hidden; private String asked = "";

    static boolean may() { return Settings.canDrawOverlays(App.me); }
    static boolean on() { return Net.P.getBoolean("side", false) && may(); }
    static void set(Context x, boolean on) { Net.P.edit().putBoolean("side", on).apply(); if (on) wake(x); else x.stopService(new Intent(x, Side.class)); }
    static void wake(Context x) { if (me != null || !on()) return; try { x.startForegroundService(new Intent(x, Side.class)); } catch (IllegalStateException | SecurityException e) { /* not now: opening the app starts it */ } }
    static boolean visible() { return me != null && me.there() && !me.veil && may(); }
    private boolean there() { return orb.getParent() != null; }      // from addView on, also before its first picture
    /** BUCS itself was opened or left. */
    static void seen() { if (me == null) return; if (!may()) { me.stopSelf(); return; } me.show(); }
    static double now() { return SystemClock.elapsedRealtime() / 1000.0; }
    @Override public IBinder onBind(Intent i) { return null; }

    @SuppressWarnings("deprecation") @Override public void onCreate() {
        super.onCreate(); me = this; Ui.load(this); mood = new Mood(now()); getSystemService(NotificationManager.class).createNotificationChannel(new NotificationChannel("side", "SIDEKICK over every app", NotificationManager.IMPORTANCE_MIN));
        Context x = this; if (Build.VERSION.SDK_INT >= 30) x = createDisplayContext(getSystemService(DisplayManager.class).getDisplay(Display.DEFAULT_DISPLAY)).createWindowContext(WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY, null);
        own = x; if (Build.VERSION.SDK_INT >= 31) x.registerComponentCallbacks(turned); w = x.getSystemService(WindowManager.class); c = new ContextThemeWrapper(x, R.style.Bucs); voice = new Voice(this, this); pop = new Pop(this, w); orb = new Orb(c); orb.floating = true; orb.setOnTouchListener(this::touch); orb.setContentDescription("SIDEKICK. Tap to open, hold to talk.");
        int s = size(); at = new WindowManager.LayoutParams(s, s, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY, WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS | WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED, PixelFormat.TRANSLUCENT);
        at.gravity = Gravity.TOP | Gravity.LEFT; at.setTitle("SIDEKICK"); if (Build.VERSION.SDK_INT >= 30) at.setFitInsetsTypes(0); if (Build.VERSION.SDK_INT >= 28) at.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
        if (Build.VERSION.SDK_INT >= 30) orb.setOnApplyWindowInsetsListener((v, i) -> { full(!i.isVisible(WindowInsets.Type.statusBars())); return i; }); else orb.setOnSystemUiVisibilityChangeListener(f -> full((f & View.SYSTEM_UI_FLAG_FULLSCREEN) != 0));
        home(); IntentFilter f = new IntentFilter(Intent.ACTION_SCREEN_OFF); f.addAction(Intent.ACTION_SCREEN_ON); f.addAction(Intent.ACTION_USER_PRESENT); registerReceiver(screen, f); dark = getSystemService(KeyguardManager.class).isKeyguardLocked(); Net.EARS.add(this); Net.UI.post(beat);
    }
    /** The phone was turned. The window's own context hears of it last, and only then the new size is right (Android 12 and newer). */
    private Context own; private final ComponentCallbacks turned = new ComponentCallbacks() { @Override public void onConfigurationChanged(Configuration n) { pop.close(); home(); move(); } @Override public void onLowMemory() { } };
    @Override public int onStartCommand(Intent i, int f, int id) {
        String a = i == null ? "" : String.valueOf(i.getAction()); if (a.equals("off")) { front(false); set(this, false); return START_NOT_STICKY; }
        show(); if (!front(a.equals("ear")) || !on()) { stopSelf(); return START_NOT_STICKY; }                 // Android 15: the window first, then the service
        if (App.wanted()) Net.link(); if (a.equals("ear")) { voice.listen(); if (!voice.listening) { Net.UI.removeCallbacks(rest); Net.UI.postDelayed(rest, 1500); } } return START_STICKY;
    }
    private boolean front(boolean mic) { try { if (Build.VERSION.SDK_INT >= 30) startForeground(NOTE, line(), (Build.VERSION.SDK_INT >= 34 ? SPECIAL : 0) | (mic ? MIC : 0)); else startForeground(NOTE, line()); return true; } catch (IllegalStateException | SecurityException | IllegalArgumentException e) { return false; } }
    private Notification line() { PendingIntent off = PendingIntent.getService(this, 11, new Intent(this, Side.class).setAction("off"), PendingIntent.FLAG_IMMUTABLE); return new Notification.Builder(this, "side").setSmallIcon(R.drawable.mark).setContentTitle("SIDEKICK is with you").setContentText("Tap the orb to open it, hold it to talk.").setOngoing(true).setColor(Ui.CYAN).addAction(new Notification.Action.Builder(null, "CLOSE IT", off).build()).build(); }

    void show() {
        boolean want = App.seen == 0 && !dark && may() && SystemClock.elapsedRealtime() >= hidden, is = there(); if (App.seen > 0) voice.drop();      // BUCS itself is open: one voice at a time
        try {
            if (want && !is) { home(); at.alpha = 1; at.flags &= ~WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE; veil = false; w.addView(orb, at); orb.wake(); Net.UI.removeCallbacks(beat); Net.UI.post(beat); if (App.wanted()) Net.link(); }
            else if (!want && is) { orb.removeCallbacks(one); orb.removeCallbacks(hold); if (slide != null) slide.cancel(); pop.close(); bin(false); w.removeViewImmediate(orb); if (App.seen == 0) Stay.check(); }
        }
        catch (WindowManager.BadTokenException | IllegalStateException | IllegalArgumentException e) { stopSelf(); }      // the permission was taken back
    }
    private final BroadcastReceiver screen = new BroadcastReceiver() { @Override public void onReceive(Context x, Intent i) { boolean off = Intent.ACTION_SCREEN_OFF.equals(i.getAction()); if (off) { voice.drop(); spoken = false; pop.talk.dark(); } dark = off || getSystemService(KeyguardManager.class).isKeyguardLocked(); if (!may()) { stopSelf(); return; } show(); } };
    @Override public void onConfigurationChanged(Configuration n) { super.onConfigurationChanged(n); if (Build.VERSION.SDK_INT < 31) { pop.close(); home(); move(); } }
    @Override public void onDestroy() { if (Build.VERSION.SDK_INT >= 31) own.unregisterComponentCallbacks(turned); orb.removeCallbacks(one); orb.removeCallbacks(hold); if (slide != null) slide.cancel(); Net.UI.removeCallbacks(beat); Net.UI.removeCallbacks(rest); Net.UI.removeCallbacks(calm); Net.UI.removeCallbacks(veilIt); Net.UI.removeCallbacks(wakeUp); unregisterReceiver(screen); Net.EARS.remove(this); voice.close(); pop.talk.drop(); pop.close(); bin(false); if (there()) w.removeViewImmediate(orb); me = null; if (!App.wanted()) Net.cut(); super.onDestroy(); }

    // ── its face: looked at only as often as it can change ──
    private final Runnable beat = new Runnable() { @Override public void run() {
        if (there() && !may()) { stopSelf(); return; } double t = now(); boolean act = voice.listening || voice.speaking || orb.busy; orb.mood(mood.feel(t, act)); for (String s : mood.heard) if (orb.isAttachedToWindow() && !voice.listening && !voice.speaking) Chirp.play(s); mood.heard.clear();
        Net.UI.removeCallbacks(this); if (orb.isAttachedToWindow()) Net.UI.postDelayed(this, (long) (1000 * Math.min(act ? 1 : 60, mood.next(t))));
    } };
    void feel() { Net.UI.removeCallbacks(beat); orb.wake(); beat.run(); }
    void busy(boolean on) { orb.busy = on; if (!on) orb.color = Ui.CYAN; feel(); }
    private final Runnable calm = () -> { orb.color = Ui.CYAN; orb.wake(); };
    /** The colour of who speaks. A while later it is itself again, also after a warning. */
    void colour(int col) { orb.color = col; Net.UI.removeCallbacks(calm); if (col != Ui.CYAN) Net.UI.postDelayed(calm, 20000); }

    // ── the hand ──
    private float x0, y0; private int sx, sy; private boolean moved, held, due, cut; private VelocityTracker vt; private ValueAnimator slide; private Orb.Bin bin; private long tapped, down; private float lastX;
    private final Runnable hold = () -> { held = true; orb.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS); pop.close(); talk(); }, one = () -> pop.toggle(at, box());
    private boolean touch(View v, MotionEvent e) {
        if (vt != null) { MotionEvent r = MotionEvent.obtain(e); r.offsetLocation(e.getRawX() - e.getX(), e.getRawY() - e.getY()); vt.addMovement(r); r.recycle(); }
        switch (e.getActionMasked()) {
            case MotionEvent.ACTION_DOWN: cut = slide != null && slide.isRunning(); if (slide != null) slide.cancel(); if (vt != null) vt.recycle(); vt = VelocityTracker.obtain(); x0 = lastX = e.getRawX(); y0 = e.getRawY(); sx = at.x; sy = at.y; moved = held = false; down = SystemClock.elapsedRealtime(); orb.wake(); orb.poke(); v.postDelayed(hold, ViewConfiguration.getLongPressTimeout()); return true;
            case MotionEvent.ACTION_MOVE: {
                float dx = e.getRawX() - x0, dy = e.getRawY() - y0; if (held || !moved && Math.hypot(dx, dy) < ViewConfiguration.get(c).getScaledTouchSlop()) return true; if (!moved) { moved = true; v.removeCallbacks(hold); v.removeCallbacks(one); pop.close(); bin(true); }
                if (Math.abs(e.getRawX() - lastX) > Ui.dp(14)) { mood.stroke(now(), e.getRawX() - lastX); lastX = e.getRawX(); if (mood.name.equals("love")) feel(); } at.x = sx + Math.round(dx); at.y = sy + Math.round(dy); boolean over = over(); if (bin != null) bin.hot(over); move(); return true; }
            case MotionEvent.ACTION_UP: case MotionEvent.ACTION_CANCEL: {
                v.removeCallbacks(hold); if (vt == null) return true; vt.computeCurrentVelocity(1000, Ui.dp(3600)); float vx = vt.getXVelocity(), vy = vt.getYVelocity(); vt.recycle(); vt = null; boolean up = e.getActionMasked() == MotionEvent.ACTION_UP;
                if (cut && !moved) settle(0, 0); if (held) { voice.done(); return true; } if (moved) { boolean gone = up && over(); bin(false); if (gone) { Chirp.play("bye"); set(this, false); android.widget.Toast.makeText(this, "SIDEKICK is closed. Open BUCS, PHONE, to bring it back.", android.widget.Toast.LENGTH_LONG).show(); } else settle(vx, vy); return true; } if (!up) return true;
                mood.click(now()); feel(); long t = SystemClock.elapsedRealtime(); if (t - tapped < ViewConfiguration.getDoubleTapTimeout()) { tapped = 0; v.removeCallbacks(one); pop.close(); talk(); } else { tapped = t; if (pop.closed < down - 50 || pop.closed == 0) v.postDelayed(one, ViewConfiguration.getDoubleTapTimeout()); } return true; }      // the same touch that closed the window must not open it again
        }
        return false;
    }
    private int size() { return Ui.dp(SIZES[Math.max(0, Math.min(2, Net.P.getInt("side_size", 0)))]); }
    void bigger() { Net.P.edit().putInt("side_size", (Net.P.getInt("side_size", 0) + 1) % 3).apply(); at.width = at.height = size(); home(); move(); orb.wake(); }
    private void move() { if (due) return; due = true; Net.UI.postDelayed(() -> { due = false; if (orb.isAttachedToWindow()) w.updateViewLayout(orb, at); }, 8); }
    @SuppressWarnings("deprecation") Rect box() {
        if (Build.VERSION.SDK_INT >= 30) { WindowMetrics m = w.getMaximumWindowMetrics(); Rect r = new Rect(m.getBounds()); Insets i = m.getWindowInsets().getInsetsIgnoringVisibility(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout()); r.set(r.left + i.left, r.top + i.top, r.right - i.right, r.bottom - i.bottom); return r; }
        Point p = new Point(); w.getDefaultDisplay().getSize(p); return new Rect(0, Ui.dp(26), p.x, p.y);
    }
    private int edge(Rect r, boolean right) { return right ? r.right - Math.round(at.width * .82f) : r.left - Math.round(at.width * .18f); }
    private void home() { Rect r = box(); at.x = edge(r, Net.P.getBoolean("side_right", true)); at.y = Math.max(r.top, Math.min(r.bottom - at.height, r.top + Math.round(Net.P.getFloat("side_y", .32f) * r.height()))); }
    private void settle(float vx, float vy) {
        Rect r = box(); boolean right = at.x + at.width / 2f + vx * .12f > r.centerX(); int fx = at.x, fy = at.y, tx = edge(r, right), ty = Math.max(r.top, Math.min(r.bottom - at.height, fy + Math.round(vy * .12f))); Net.P.edit().putBoolean("side_right", right).putFloat("side_y", (ty - r.top) / (float) Math.max(1, r.height())).apply(); if (Math.hypot(vx, vy) > Ui.dp(520)) mood.bounce(now()); feel();
        slide = ValueAnimator.ofFloat(0, 1); slide.setDuration(320); slide.setInterpolator(new OvershootInterpolator(1.1f)); slide.addUpdateListener(a -> { float k = (float) a.getAnimatedValue(); at.x = Math.round(fx + (tx - fx) * k); at.y = Math.round(fy + (ty - fy) * k); if (orb.isAttachedToWindow()) w.updateViewLayout(orb, at); }); slide.start();
    }
    private void bin(boolean on) {
        if (on == (bin != null)) return; if (!on) { View b = bin; bin = null; try { w.removeViewImmediate(b); } catch (IllegalArgumentException e) { /* it never came up */ } return; } Rect r = box(); int s = Ui.dp(72); bin = new Orb.Bin(c); WindowManager.LayoutParams p = new WindowManager.LayoutParams(s, s, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY, at.flags | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE, PixelFormat.TRANSLUCENT);
        p.gravity = Gravity.TOP | Gravity.LEFT; p.alpha = .8f; p.x = r.centerX() - s / 2; p.y = r.bottom - s - Ui.dp(26); if (Build.VERSION.SDK_INT >= 30) p.setFitInsetsTypes(0); try { w.addView(bin, p); } catch (WindowManager.BadTokenException | IllegalStateException e) { bin = null; }
    }
    private boolean over() { if (bin == null) return false; Rect r = box(); float bx = r.centerX(), by = r.bottom - Ui.dp(62); return Math.hypot(at.x + at.width / 2f - bx, at.y + at.height / 2f - by) < Ui.dp(62); }

    // ── full screen: a video keeps its picture ──
    private final Runnable veilIt = () -> veil(true); private void full(boolean on) { Net.UI.removeCallbacks(veilIt); if (Net.P.getBoolean("side_video", false)) on = false; if (on) Net.UI.postDelayed(veilIt, 700); else veil(false); }
    private void veil(boolean on) { if (veil == on || !there()) return; veil = on; if (on) { pop.close(); Stay.check(); } at.alpha = on ? 0 : 1; if (on) at.flags |= WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE; else at.flags &= ~WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE; w.updateViewLayout(orb, at); if (!on) orb.wake(); }
    private final Runnable wakeUp = this::show; void hide(long ms) { hidden = SystemClock.elapsedRealtime() + ms; show(); Net.UI.postDelayed(wakeUp, ms + 100); }

    // ── the voice ──
    /** From a hold, a double tap or TALK. Android lets a visible window listen; if this phone does not, the app itself does. */
    void talk() { if (voice.speaking) { voice.hush(); return; } if (voice.listening) { voice.done(); return; } if (!Here.may(Manifest.permission.RECORD_AUDIO)) { inApp(); return; } Net.UI.removeCallbacks(rest); try { startService(new Intent(this, Side.class).setAction("ear")); } catch (IllegalStateException e) { inApp(); } }
    void inApp() { Intent i = new Intent().setClassName(this, "app.bucs.Press").setAction("app.bucs.TALK").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK); Ui.go(this, i, null); }
    private final Runnable rest = () -> { if (!voice.listening) front(false); };
    @Override public void state(String s) { orb.voice = s; Net.UI.removeCallbacks(rest); if (s.isEmpty()) Net.UI.postDelayed(rest, 1500); pop.voice(s); feel(); }      // the microphone's right is given back when nothing more is said
    @Override public void level(float v) { orb.level = v; }
    @Override public void text(String s, boolean last) { pop.heard(s, last); if (last) { spoken = true; pop.talk.order(s, false); } }
    @Override public void sorry(String why) { mood.event("lost", now()); feel(); if (why.equals(Voice.NO_MIC)) inApp(); else pop.says("SIDEKICK", why, Ui.ORANGE, true, at, box()); }
    /** An answer that is complete. Spoken when it was asked by voice, or always when the person chose that. */
    void told(String text) { if (visible() && (spoken || Net.P.getBoolean("loud", false))) voice.say(text, null); spoken = false; }
    void typed() { spoken = false; }
    void answer(String who, String text, int col, boolean end) { pop.says(who, text, col, end, at, box()); }

    // ── the PC ──
    @Override public void hear(JSONObject m) {
        String t = m.optString("type"); if (t.equals("line")) { boolean on = m.optBoolean("on"); if (!on && !lost && Net.known() && !Net.why.isEmpty()) { lost = true; mood.event("lost", now()); feel(); } if (on) { lost = false; needs(); } }
        if (t.equals("computeruse") && m.optString("status").equals("done")) { mood.event("done", now()); feel(); } if (t.matches("talk|computeruse|hyperdrive|agentos")) { Net.UI.removeCallbacks(ask); Net.UI.postDelayed(ask, 350); }
    }
    private final Runnable ask = this::needs;
    void needs() { if (!Net.known()) return; Net.get("/api/mobile", me2 -> { if (!me2.optBoolean("hands") || me == null) return; Net.get("/api/connection", d -> { if (me == null || !d.optBoolean("ok", true)) return; JSONObject n = d.optJSONObject("waiting"); String id = n == null ? "" : n.optString("id"); boolean fresh = !id.isEmpty() && !id.equals(asked); asked = id; orb.ask = n != null; pop.need(n); if (fresh) { mood.event("ask", now()); feel(); } else orb.wake(); }); }); }
    WindowManager.LayoutParams at() { return at; }
}
