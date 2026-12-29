package app.bucs;

import android.app.Activity;
import android.content.*;
import android.graphics.drawable.ColorDrawable;
import android.net.Uri;
import android.os.*;
import android.view.*;
import android.widget.*;
import java.util.*;
import org.json.JSONObject;

/** SEND TO MY PC: photos and files that were shared in any app. Nothing leaves the phone before the press. */
public final class Give extends Activity {
    private volatile boolean stop, runs; private TextView say, send; private final List<Uri> files = new ArrayList<>(); private final Set<Uri> sent = new HashSet<>(); private int left;
    @SuppressWarnings("deprecation") @Override protected void onCreate(Bundle b) {
        super.onCreate(b); Ui.load(this); getWindow().setBackgroundDrawable(new ColorDrawable(0)); getWindow().setLayout(-1, -2); getWindow().setGravity(Gravity.BOTTOM); Intent i = getIntent();
        try { if (Intent.ACTION_SEND_MULTIPLE.equals(i.getAction())) { ArrayList<Uri> l = i.getParcelableArrayListExtra(Intent.EXTRA_STREAM); if (l != null) for (Uri u : l) if (ok(u) && !files.contains(u)) { if (files.size() < 10) files.add(u); else left++; } } else { Uri u = i.getParcelableExtra(Intent.EXTRA_STREAM); if (ok(u)) files.add(u); } }
        catch (RuntimeException e) { files.clear(); }      // another app may put anything into its request
        if (files.isEmpty()) { Toast.makeText(this, "There is no file in it that BUCS can read.", Toast.LENGTH_LONG).show(); finish(); return; }
        LinearLayout k = Ui.card(this); k.setBackground(Ui.glass(0xFA040C16, Ui.mix(Ui.CYAN, .55f), 24)); LinearLayout h = Ui.row(this); h.addView(new Orb(this), Ui.size(54, 54)); LinearLayout n = Ui.col(this); n.addView(Ui.kicker(this, "Send to my PC", Ui.CYAN)); StringBuilder t = new StringBuilder(); for (int x = 0; x < Math.min(3, files.size()); x++) { String[] a = Tray.about(this, files.get(x)); t.append(x > 0 ? "\n" : "").append(a[0]).append(a[1].isEmpty() ? "" : " · " + Tray.size(a[1])); } if (files.size() > 3) t.append("\nand ").append(files.size() - 3).append(" more"); n.addView(Ui.text(this, t.toString(), 15.5f, Ui.INK, Ui.body), Ui.wide(5)); h.addView(n, Ui.part(1, 10)); k.addView(h);
        say = Ui.text(this, !Net.known() ? "Connect your PC once: open BUCS, LINK." : (left > 0 ? "Ten files go at once. Share the other " + left + " again afterwards. " : "") + "They go to your own PC, into Downloads, folder BUCS. A photo keeps the place where it was taken.", 14, Ui.DIM, Ui.body); k.addView(say, Ui.wide(10)); LinearLayout r = Ui.row(this); send = Ui.button(this, Net.known() ? "SEND IT" : "OPEN BUCS", Ui.GREEN, this::go); r.addView(send, Ui.part(1, 0)); r.addView(Ui.button(this, "CLOSE", Ui.DIM, this::finish), Ui.part(1, 8)); k.addView(r, Ui.wide(12));
        FrameLayout f = new FrameLayout(this); f.setPadding(Ui.dp(10), Ui.dp(10), Ui.dp(10), Ui.dp(14)); f.addView(k); setContentView(f);
    }
    /** Only what another app hands over (content:). A path into this app's own files is no gift. */
    private boolean ok(Uri u) { return u != null && "content".equals(u.getScheme()) && !String.valueOf(u.getAuthority()).startsWith(getPackageName()); }
    private void go() {
        if (!Net.known()) { startActivity(new Intent(this, Main.class)); finish(); return; } if (runs) { stop = true; return; } runs = true; stop = false; send.setText("STOP"); send.setTextColor(Ui.RED); getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON); setFinishOnTouchOutside(false);
        Tray.FILES.execute(() -> { int done = 0; String bad = ""; for (int i = 0; i < files.size() && !stop; i++) { Uri u = files.get(i); if (sent.contains(u)) { done++; continue; } String name = Tray.about(this, u)[0], at = files.size() > 1 ? (i + 1) + " of " + files.size() + ": " : ""; tell(at + name, Ui.CYAN); JSONObject d = Tray.send(this, u, name, p -> { if (p >= 0 && p % 3 == 0) tell(at + name + " · " + p + " %. Leave this open until it is there.", Ui.CYAN); return !stop; }); if (d.optBoolean("ok")) { done++; sent.add(u); } else bad = d.optString("error"); }
            int n = done; String why = bad; runOnUiThread(() -> { runs = false; if (isDestroyed()) return; getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON); setFinishOnTouchOutside(true); boolean all = n == files.size(); say.setText(all ? (n == 1 ? "It is on your PC: " : n + " files are on your PC: ") + "Downloads, folder BUCS." + (left > 0 ? " Share the other " + left + " again now." : "") : (n > 0 ? n + " arrived. " : "") + why); say.setTextColor(all ? Ui.GREEN : Ui.ORANGE); send.setText(all ? "SENT" : "TRY AGAIN"); send.setTextColor(Ui.GREEN); send.setEnabled(!all); }); });
    }
    private void tell(String s, int c) { runOnUiThread(() -> { say.setText(s); say.setTextColor(c); }); }
    @Override protected void onStart() { super.onStart(); App.seen++; Side.seen(); }
    @Override protected void onStop() { App.seen--; if (!App.wanted()) Net.cut(); Side.seen(); super.onStop(); }
    @Override protected void onDestroy() { stop = true; super.onDestroy(); }
}
