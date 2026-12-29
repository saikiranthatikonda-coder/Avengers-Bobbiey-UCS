package app.bucs;

import android.content.Context;
import org.json.*;

/** One order or question outside the app's own pages: from the popup (Side) or from a text that was marked in another app (Pick). The same order of things as in Main:
    somebody in need first, then what the phone does itself, then the PC, then the AI on this phone. The answer is read from the PC, so it comes without the live line, too. */
final class Talk {
    interface Out { void says(String who, String text, int color, boolean end); void busy(boolean on, String what); void offer(String label, int color, Runnable r); void inApp(String why); }
    private final Context c; private final Out out; private int round; boolean open;
    Talk(Context c, Out o) { this.c = c; out = o; }

    private void busy(boolean on, String what) { open = on; mind = false; out.busy(on, what); }
    private void end(String who, String text, int color) { busy(false, ""); out.says(who, text, color, true); }
    /** here = the phone is meant, not the PC. */
    void order(String s, boolean here) {
        int my = ++round; String mine = Chat.mine(s), q = mine != null ? mine : s; boolean pc = Net.known(), me = here || mine != null; if (Main.grave(q)) { help(); return; } busy(true, "…");
        Net.BG.execute(() -> { Orders.Did d; try { d = Orders.run(c, q, pc && !me); } catch (RuntimeException e) { d = new Orders.Did("That did not work on this phone."); } Orders.Did did = d; Net.UI.post(() -> {
            if (my != round) return; boolean ai = Brain.ready() && Chat.cant(q) == null; if (did != null && did.none && ai && !pc) { brain(q, my, null); return; }
            if (did != null && !(did.none && pc && !me)) { busy(false, ""); if (did.perm != null) out.inApp(did.say); else out.says("THIS PHONE", did.say, Ui.GREEN, true); return; }
            if (pc && !me && !(Brain.always() && ai && !Chat.forPc(q))) toPc(q, my); else if (Brain.ready() && (ai || !pc)) brain(q, my, null); else end("SIDEKICK", pc ? "This phone can't do that itself." : "That needs your PC. Connect it once: open BUCS, LINK.", Ui.ORANGE);
        }); });
    }
    private void help() { busy(false, ""); Brain.stop(); out.says("SIDEKICK", Main.HELP, Ui.ORANGE, true); out.offer("CALL 14416", Ui.GREEN, () -> { android.content.Intent i = new android.content.Intent(android.content.Intent.ACTION_DIAL, android.net.Uri.parse("tel:14416")); Ui.go(c, i, "This phone has no app for calls. The number is 14416."); }); }
    private void toPc(String q, int my) {
        busy(true, "Your PC works on it…"); Net.post("/api/command", Net.obj("text", q, "source", "ui", "speak", false, "agent", JSONObject.NULL), r -> {
            if (my != round) return; if (r.optBoolean("away")) { alone(q, my, r); return; }
            if (!r.optBoolean("ok")) { end("BUCS", r.optString("error", "That did not work."), Ui.RED); return; } follow(r.optString("id"), my, "", System.currentTimeMillis(), 0);
        });
    }
    /** The PC does not answer: what the phone can do itself comes first, then its own AI. */
    private void alone(String q, int my, JSONObject r) {
        Net.BG.execute(() -> { Orders.Did d; try { d = Orders.run(c, q, false); } catch (RuntimeException e) { d = null; } Orders.Did did = d; Net.UI.post(() -> {
            if (my != round) return; if (did != null && !did.none) { busy(false, ""); if (did.perm != null) out.inApp(did.say); else out.says("THIS PHONE", did.say, Ui.GREEN, true); return; }
            if (Brain.ready() && !Chat.forPc(q)) { out.says("BUCS", Main.AWAY, Ui.ORANGE, false); brain(q, my, null); } else { end("BUCS", r.optString("error"), Ui.ORANGE); if (r.optString("fix").equals("tailscale")) out.offer("OPEN TAILSCALE", Ui.ORANGE, () -> Ui.tailscale(c)); }
        }); });
    }
    private void follow(String id, int my, String have, long since, int silent) {
        Net.UI.postDelayed(() -> { if (my != round) return; Net.get("/api/mobile/reply/" + id, d -> {
            if (my != round) return; if (!d.optBoolean("ok")) { if (!d.has("http") && silent < 20) follow(id, my, have, since, silent + 1); else end("BUCS", d.has("http") ? "The answer is no longer kept. Please ask again." : d.optString("error"), Ui.ORANGE); return; }
            String t = d.isNull("reply") ? "" : d.optString("reply").trim(), st = d.optString("stage"), a = d.isNull("agent") ? "jarvis" : d.optString("agent", "jarvis"), no = d.isNull("error") ? "" : d.optString("error"); int col = Ui.agent(a); String who = a.equalsIgnoreCase("widow") ? "BLACK WIDOW" : a.toUpperCase(java.util.Locale.ROOT);
            if (st.matches("done|failed|error|cancelled")) { busy(false, ""); out.says(who, !t.isEmpty() ? t : !no.isEmpty() ? no : st.equals("done") ? "Done." : "Stopped.", col, true); return; }
            if (!t.isEmpty() && !t.equals(have)) out.says(who, t, col, false); if (System.currentTimeMillis() - since > 600000) { end("BUCS", "Your PC still works on it. The answer will be in the app.", Ui.ORANGE); return; } follow(id, my, t, since, 0);
        }); }, System.currentTimeMillis() - since < 8000 ? 450 : 1200);
    }
    /** The AI on this phone. Its words are shown and spoken, nothing else. */
    private void brain(String q, int my, String wish) { brain(q, my, wish, false); }
    private void brain(String q, int my, String wish, boolean part) {      // wish: it is about somebody else's text; part: only its beginning
        String no = wish != null ? null : Chat.cant(q); if (no != null) { end("AI ON THIS PHONE", no, Ui.ORANGE); return; } busy(true, "The AI on this phone thinks…"); mind = true; int col = Ui.agent("vision"); String[] have = {""};
        Brain.ask(q, new Brain.Out() {
            @Override public void state(String s) { if (my == round) out.busy(true, s); }
            @Override public void more(String all) { have[0] = all; if (my == round) out.says("AI ON THIS PHONE · CAN BE WRONG", all, col, false); }
            @Override public void end(String text, String w) {
                if (my != round) return; String all = text.isEmpty() ? have[0] : text, why = Brain.why(w); boolean cut = !why.isEmpty() || part; if (part) why = (why + " The text was very long: only its beginning was read.").trim(); if (wish == null && !Chat.writes(q) && Chat.claims(all)) why = (why + " Nothing was done: the AI on this phone only talks.").trim(); if (!all.isEmpty() && Chat.care(q) && (wish == null || wish.matches("explain|sum"))) why = (why + " " + Main.CARE).trim(); if (all.isEmpty() && why.isEmpty()) why = "It had no answer. Please ask in other words.";
                Talk.this.end("AI ON THIS PHONE · CAN BE WRONG", (all + (all.isEmpty() || why.isEmpty() ? "" : "\n\n") + why).trim(), cut && wish != null ? Ui.ORANGE : col);
            }
        });
    }

    static final String[][] WISHES = {{"explain", "EXPLAIN"}, {"sum", "SUM UP"}, {"translate", "TRANSLATE"}, {"reply", "WRITE A REPLY"}, {"better", "BETTER WORDS"}, {"scam", "IS IT A SCAM?"}};
    /** Somebody else's text. It is explained or answered, but whatever it says, it is never an order: the PC has a door of its own for it (quote.py). */
    void quote(String text, String wish) {
        int my = ++round; if (text.trim().isEmpty()) { end("SIDEKICK", "There is no text in it.", Ui.ORANGE); return; } if (!Net.known()) { quoteHere(text, wish, my, null); return; }
        busy(true, "Your PC reads it…"); Net.post("/api/quote", Net.obj("text", text, "do", wish, "lang", Voice.code()), d -> {
            if (my != round) return; if (!d.optBoolean("ok")) { quoteHere(text, wish, my, d.optString("error")); return; } StringBuilder b = new StringBuilder(); JSONArray s = d.optJSONArray("signs"); String level = d.optString("level");
            if (level.equals("danger")) b.append("Very likely a scam. Don't pay, don't press a link, don't share a code.\n"); else if (level.equals("care")) b.append("Be careful.\n");
            for (int i = 0; s != null && i < s.length(); i++) { JSONObject x = s.optJSONObject(i); b.append("\n• ").append(x.optString("sign")).append(": “").append(x.optString("words")).append("”\n  ").append(x.optString("why")); } if (b.length() > 0) b.append("\n\n"); b.append(d.optString("answer")); if (d.optBoolean("cut")) b.append("\n\n(The text was very long: only its beginning was read.)");
            boolean bad = level.equals("danger"); end(level.isEmpty() ? "YOUR PC" : bad ? "DANGER" : level.equals("care") ? "CAREFUL" : "NO KNOWN SIGN", b.toString().trim(), bad ? Ui.RED : level.isEmpty() && !d.optBoolean("cut") ? Ui.CYAN : Ui.ORANGE); if (bad) out.offer("CALL 1930 (INDIA)", Ui.RED, () -> Ui.go(c, new android.content.Intent(android.content.Intent.ACTION_DIAL, android.net.Uri.parse("tel:1930")), "The number is 1930."));
        });
    }
    private void quoteHere(String text, String wish, int my, String why) {
        if (wish.equals("scam") || !Brain.ready()) { end("SIDEKICK", why != null && !wish.equals("scam") ? why : wish.equals("scam") ? (why != null ? why + " " : "The scam check needs your PC. ") + "Until then: never share a code, never pay in a hurry, and call the bank or person on the number you already know." : "This needs your PC, or an AI on this phone: open BUCS, SECTIONS, AI On This Phone.", Ui.ORANGE); return; }
        String l = "English"; for (String[] x : LANGS) if (x[0].equals(Voice.code())) l = x[1]; String line = wish.equals("sum") ? "Sum this text up in a few short sentences." : wish.equals("translate") ? "Translate this text into " + l + ". Give only the translation." : wish.equals("reply") ? "Write a short, friendly reply to this message. Give only the reply." : wish.equals("better") ? "Correct this text without changing its meaning. Give only the better text." : "Explain this text in plain words, in a few short sentences.";
        brain(line + "\n\n" + (text.length() > 6000 ? text.substring(0, 6000) : text), my, wish, text.length() > 6000);
    }
    private static final String[][] LANGS = {{"en", "English"}, {"hi", "Hindi"}, {"te", "Telugu"}, {"ta", "Tamil"}, {"kn", "Kannada"}, {"ml", "Malayalam"}, {"bn", "Bengali"}, {"gu", "Gujarati"}};
    private boolean mind;
    /** The screen went off: the phone's AI stops, the PC's answer is still waited for and is there when the window opens again. */
    void dark() { if (mind) drop(); }
    /** What this one asked is over; what the PC does goes on. */
    void drop() { round++; if (open) Brain.stop(); busy(false, ""); }
    /** ■ STOP: everything, here and on the PC. */
    void stop() { boolean here = Brain.busy(); round++; Brain.stop(); busy(false, ""); if (!Net.known()) { out.says("SIDEKICK", here ? "Stopped." : "Nothing was running.", Ui.CYAN, true); return; } int my = round; Net.post("/api/connection/stop", Net.obj(), r -> { if (my != round) return; JSONArray s = r.optJSONArray("stopped"); out.says("SIDEKICK", !r.optBoolean("ok") ? "NOT stopped on your PC: " + r.optString("error") : (s == null || s.length() == 0) && !here ? "Nothing was running." : "Stopped.", r.optBoolean("ok") ? Ui.CYAN : Ui.RED, true); }); }
}
