package app.bucs;

import android.app.Activity;
import android.content.*;
import android.net.Uri;
import android.os.Bundle;
import android.view.*;
import android.webkit.*;
import android.widget.*;

/** The full section of the dashboard, with everything that can be pressed there, inside the app. Only the PC's own pages open here; every other address goes to the browser. */
public final class Full extends Activity {
    private WebView w;
    @Override protected void onCreate(Bundle b) {
        super.onCreate(b); Ui.load(this); String base = Net.base(), go = String.valueOf(getIntent().getStringExtra("go")).replaceAll("[^a-z]", ""); Uri home = Uri.parse(base);
        LinearLayout l = Ui.col(this); l.setBackgroundColor(Ui.GROUND); LinearLayout h = Ui.row(this); h.setPadding(Ui.dp(12), Ui.dp(8), Ui.dp(12), Ui.dp(8)); h.addView(Ui.button(this, "‹ APP", Ui.CYAN, this::finish)); TextView t = Ui.kicker(this, getIntent().getStringExtra("title"), Ui.INK); t.setGravity(Gravity.CENTER); h.addView(t, Ui.part(1, 8)); h.addView(Ui.button(this, "↻", Ui.CYAN, () -> w.reload())); l.addView(h);
        w = new WebView(this); w.setBackgroundColor(Ui.GROUND); WebSettings s = w.getSettings(); s.setJavaScriptEnabled(true); s.setDomStorageEnabled(true); s.setAllowFileAccess(false); s.setAllowContentAccess(false); s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW); s.setMediaPlaybackRequiresUserGesture(false);
        CookieManager m = CookieManager.getInstance(); m.setAcceptCookie(true); m.setAcceptThirdPartyCookies(w, false); for (String k : new String[]{"bucs_phone", "bucs_session"}) { String v = Net.P.getString(k, ""); if (!v.isEmpty()) m.setCookie(base, k + "=" + v + "; Path=/; HttpOnly; SameSite=Lax" + (base.startsWith("https") ? "; Secure" : "")); }
        w.setWebChromeClient(new WebChromeClient() {                                   // confirm() and prompt() of the page, and its file choosers
            @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> back, FileChooserParams p) { answer(null); files = back; try { startActivityForResult(new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*"), 7); } catch (ActivityNotFoundException e) { answer(null); Toast.makeText(Full.this, "This phone has no app to choose files.", Toast.LENGTH_LONG).show(); } return true; }
        });
        w.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) { Uri u = r.getUrl(); if (String.valueOf(u.getAuthority()).equals(home.getAuthority()) && String.valueOf(u.getScheme()).equals(home.getScheme())) return false; if (r.isForMainFrame()) Ui.web(Full.this, u.toString()); return true; }
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) { if (r.isForMainFrame()) Toast.makeText(Full.this, "Your PC does not answer.", Toast.LENGTH_LONG).show(); }
        });
        l.addView(w, Ui.size(-1, 0)); ((LinearLayout.LayoutParams) w.getLayoutParams()).weight = 1; setContentView(l); Main.insets(l); w.loadUrl(base + "/?go=" + go);
    }
    private ValueCallback<Uri[]> files;
    private void answer(Uri[] u) { ValueCallback<Uri[]> f = files; files = null; if (f != null) f.onReceiveValue(u); }
    @Override protected void onActivityResult(int n, int r, Intent d) { super.onActivityResult(n, r, d); if (n == 7) answer(WebChromeClient.FileChooserParams.parseResult(r, d)); }
    /** Nothing of the PC's pages and passes stays in the phone's web view. */
    static void wipe() { try { CookieManager.getInstance().removeAllCookies(null); CookieManager.getInstance().flush(); WebStorage.getInstance().deleteAllData(); } catch (RuntimeException e) { /* no web view on this phone, so nothing in it */ } }
    @SuppressWarnings("deprecation") @Override public void onBackPressed() { if (w.canGoBack()) w.goBack(); else super.onBackPressed(); }
    @Override protected void onStart() { super.onStart(); App.seen++; w.onResume(); }
    @Override protected void onStop() { App.seen--; if (!App.wanted()) Net.cut(); w.onPause(); super.onStop(); }
    @Override protected void onDestroy() { w.destroy(); super.onDestroy(); }
}
