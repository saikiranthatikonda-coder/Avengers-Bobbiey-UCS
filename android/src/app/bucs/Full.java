package app.bucs;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.provider.Settings;
import android.view.*;
import android.webkit.*;
import android.widget.*;
import java.util.*;

/** The full section of the dashboard, with everything that can be pressed there, inside the app. Only the PC's own pages open here; every other address goes to the browser. */
public final class Full extends Activity {
    private WebView w; private boolean gone; private static long ended = -60001;
    @Override protected void onCreate(Bundle b) {
        super.onCreate(b); Ui.load(this); String base = Net.base(), go = String.valueOf(getIntent().getStringExtra("go")).replaceAll("[^a-z]", ""); Uri home = Uri.parse(base);
        LinearLayout l = Ui.col(this); l.setBackgroundColor(Ui.GROUND); LinearLayout h = Ui.row(this); h.setPadding(Ui.dp(12), Ui.dp(8), Ui.dp(12), Ui.dp(8)); h.addView(Ui.button(this, "‹ APP", Ui.CYAN, this::finish)); TextView t = Ui.kicker(this, getIntent().getStringExtra("title"), Ui.INK); t.setGravity(Gravity.CENTER); h.addView(t, Ui.part(1, 8)); h.addView(Ui.button(this, "↻", Ui.CYAN, () -> w.reload())); l.addView(h);
        w = new WebView(this); w.setBackgroundColor(Ui.GROUND); WebSettings s = w.getSettings(); s.setJavaScriptEnabled(true); s.setDomStorageEnabled(true); s.setAllowFileAccess(false); s.setAllowContentAccess(false); s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW); s.setMediaPlaybackRequiresUserGesture(false);
        CookieManager m = CookieManager.getInstance(); m.setAcceptCookie(true); m.setAcceptThirdPartyCookies(w, false); for (String k : new String[]{"bucs_phone", "bucs_session"}) { String v = Net.P.getString(k, ""); if (!v.isEmpty()) m.setCookie(base, k + "=" + v + "; Path=/; HttpOnly; SameSite=Lax" + (base.startsWith("https") ? "; Secure" : "")); }
        w.setWebChromeClient(new WebChromeClient() {                                   // confirm() and prompt() of the page, its file choosers, and its wish for camera, microphone and place
            @Override public void onPermissionRequest(PermissionRequest r) { runOnUiThread(() -> wish(r, mine(r.getOrigin(), home))); }
            @Override public void onPermissionRequestCanceled(PermissionRequest r) { if (wish == r) wish = null; }
            @Override public void onGeolocationPermissionsShowPrompt(String from, GeolocationPermissions.Callback c) { if (!mine(Uri.parse(from), home)) { c.invoke(from, false, false); return; } if (Here.may(Manifest.permission.ACCESS_COARSE_LOCATION)) { c.invoke(from, true, false); return; } where(null); place = c; placeOf = from; requestPermissions(new String[]{Manifest.permission.ACCESS_COARSE_LOCATION}, 9); }
            @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> back, FileChooserParams p) { answer(null); files = back; try { startActivityForResult(new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*"), 7); } catch (ActivityNotFoundException e) { answer(null); Toast.makeText(Full.this, "This phone has no app to choose files.", Toast.LENGTH_LONG).show(); } return true; }
        });
        w.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) { Uri u = r.getUrl(); if (String.valueOf(u.getAuthority()).equals(home.getAuthority()) && String.valueOf(u.getScheme()).equals(home.getScheme())) return false; if (r.isForMainFrame()) Ui.web(Full.this, u.toString()); return true; }
            /** Android ended the page's own process, mostly because the phone's memory was full. Without this the whole app would go with it. */
            @Override public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail d) {
                gone = true; long now = android.os.SystemClock.elapsedRealtime(); boolean again = now - ended > 60000; ended = now; wish = null; place = null; answer(null); if (v.getParent() instanceof ViewGroup) ((ViewGroup) v.getParent()).removeView(v); v.destroy(); if (isFinishing() || isDestroyed()) return true;
                Toast.makeText(Full.this, again ? "The phone ran out of memory for this page. It opens again." : "This page needs more memory than the phone has free now. Close other apps and try again.", Toast.LENGTH_LONG).show(); if (again) recreate(); else finish(); return true;
            }
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) { if (r.isForMainFrame()) Toast.makeText(Full.this, "Your PC does not answer.", Toast.LENGTH_LONG).show(); }
        });
        l.addView(w, Ui.size(-1, 0)); ((LinearLayout.LayoutParams) w.getLayoutParams()).weight = 1; setContentView(l); Main.insets(l); w.loadUrl(base + "/?go=" + go);
    }
    private static boolean mine(Uri u, Uri home) { return u != null && String.valueOf(u.getScheme()).equals(home.getScheme()) && String.valueOf(u.getHost()).equals(home.getHost()) && port(u) == port(home); }
    private static int port(Uri u) { return u.getPort() > 0 ? u.getPort() : "https".equals(u.getScheme()) ? 443 : 80; }
    // ── camera, microphone and place for the PC's own pages: Android asks the person, once ──
    private PermissionRequest wish; private GeolocationPermissions.Callback place; private String placeOf = "";
    private static String need(String r) { return r.equals(PermissionRequest.RESOURCE_VIDEO_CAPTURE) ? Manifest.permission.CAMERA : r.equals(PermissionRequest.RESOURCE_AUDIO_CAPTURE) ? Manifest.permission.RECORD_AUDIO : null; }
    private void wish(PermissionRequest r, boolean own) {
        if (!own || isDestroyed()) { r.deny(); return; } List<String> ask = new ArrayList<>(); for (String x : r.getResources()) { String p = need(x); if (p != null && !Here.may(p)) ask.add(p); }
        if (ask.isEmpty()) { grant(r); return; } if (wish != null) wish.deny(); wish = r; requestPermissions(ask.toArray(new String[0]), 8);
    }
    private void grant(PermissionRequest r) { List<String> ok = new ArrayList<>(); for (String x : r.getResources()) { String p = need(x); if (p != null && Here.may(p)) ok.add(x); } if (ok.isEmpty()) r.deny(); else r.grant(ok.toArray(new String[0])); }
    private void where(Boolean ok) { GeolocationPermissions.Callback c = place; place = null; if (c != null) c.invoke(placeOf, ok != null && ok, false); }
    @Override public void onRequestPermissionsResult(int n, String[] p, int[] r) {
        super.onRequestPermissionsResult(n, p, r); if (n == 9) { where(r.length > 0 && r[0] == PackageManager.PERMISSION_GRANTED); return; } if (n != 8) return; PermissionRequest q = wish; wish = null; if (q != null) grant(q);
        for (int i = 0; i < r.length; i++) if (r[i] != PackageManager.PERMISSION_GRANTED && !shouldShowRequestPermissionRationale(p[i]) && !isFinishing()) {      // Android does not ask a third time: only its settings help
            String what = p[i].equals(Manifest.permission.CAMERA) ? "camera" : "microphone"; new AlertDialog.Builder(this).setMessage("Android does not let BUCS use the " + what + ". You can allow it in the phone's settings: Permissions, then " + (what.equals("camera") ? "Camera" : "Microphone") + ".").setPositiveButton("OPEN SETTINGS", (d, k) -> startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName())))).setNegativeButton("NOT NOW", null).show(); return;
        }
    }
    private ValueCallback<Uri[]> files;
    private void answer(Uri[] u) { ValueCallback<Uri[]> f = files; files = null; if (f != null) f.onReceiveValue(u); }
    @Override protected void onActivityResult(int n, int r, Intent d) { super.onActivityResult(n, r, d); if (n == 7) answer(WebChromeClient.FileChooserParams.parseResult(r, d)); }
    /** Nothing of the PC's pages and passes stays in the phone's web view. */
    static void wipe() { try { CookieManager.getInstance().removeAllCookies(null); CookieManager.getInstance().flush(); WebStorage.getInstance().deleteAllData(); } catch (RuntimeException e) { /* no web view on this phone, so nothing in it */ } }
    @SuppressWarnings("deprecation") @Override public void onBackPressed() { if (!gone && w.canGoBack()) w.goBack(); else super.onBackPressed(); }
    @Override protected void onStart() { super.onStart(); App.seen++; Side.seen(); if (!gone) w.onResume(); }
    @Override protected void onStop() { App.seen--; if (!App.wanted()) Net.cut(); Side.seen(); if (!gone) w.onPause(); super.onStop(); }
    @Override protected void onDestroy() { if (!gone) w.destroy(); super.onDestroy(); }
}
