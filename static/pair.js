/* v10.7 · ONE SCAN (pairing.py). The secret stands behind the # of the address, which a browser never sends; it leaves the address at once.
   Nothing is handed in before a press. Android: the press opens the app, which hands it in itself. Elsewhere this page does it. */
(() => {
  "use strict";
  const $ = i => document.getElementById(i), KEY = "bucs-pair", APK = "https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/releases/bucs-android.apk";
  const ua = navigator.userAgent, droid = /Android/i.test(ua), apple = /iPhone|iPad|iPod/i.test(ua) || /Macintosh/.test(ua) && navigator.maxTouchPoints > 1;
  const say = (t, bad) => { $("say").textContent = t; $("say").className = bad ? "bad" : ""; };
  const put = (tag, text, cls, on) => { const e = document.createElement(tag); e.textContent = text; e.className = cls; if (tag === "button") e.type = "button"; if (on) e.addEventListener("click", on); $("go").append(e); return e; };
  const store = { get() { try { const s = JSON.parse(sessionStorage.getItem(KEY)); return s && Date.now() - s.at < 300000 ? s : null; } catch (e) { return null; } }, set(s) { try { s ? sessionStorage.setItem(KEY, JSON.stringify(s)) : sessionStorage.removeItem(KEY); } catch (e) { /* private window: it lives in this page only */ } } };
  const hash = location.hash.slice(1), old = new URLSearchParams(location.search).get("app") === "0";
  let live = store.get();
  if (/^[\w-]{22}$/.test(hash)) { live = { token: hash, at: Date.now(), key: [...crypto.getRandomValues(new Uint8Array(24))].map(b => b.toString(16).padStart(2, "0")).join("") }; store.set(live); }
  history.replaceState(null, "", "/pair");
  $("pc").textContent = location.hostname.split(".")[0].toUpperCase();

  async function join(b) {
    b.disabled = true; say("Connecting…");
    let r;
    try { r = await (await fetch("/api/pair", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token: live.token, key: live.key, name: apple ? /iPad|Macintosh/.test(ua) ? "iPad" : "iPhone" : droid ? "Android browser" : "Browser" }) })).json(); }
    catch (e) { say("Your PC did not answer. Is Tailscale still on here? Press again.", true); b.disabled = false; return; }
    if (!r.ok) { say(r.error || "The PC did not accept it.", true); b.disabled = false; return; }
    store.set(null); $("orb").classList.add("ok"); $("k").textContent = "CONNECTED TO"; say(r.control ? "This phone has FULL CONTROL now." : "This phone sees everything and can ask everything.");
    $("go").replaceChildren(); const a = put("a", "OPEN BUCS", "main"); a.href = "/m"; $("small").textContent = apple ? "Tip: in Safari press Share, then “Add to Home Screen”." : "";
  }
  if (!live) { $("k").textContent = "NO CODE HERE"; say("On your PC open MOBILE COMMAND, press CONNECT A PHONE and scan the code with this phone's camera."); const a = put("a", "I AM CONNECTED ALREADY", "plain"); a.href = "/m"; return; }
  if (old) say("The BUCS app is missing here, or older than 10.7. Get the newest one, install it over the old one, then come back and press OPEN IN THE APP.");
  else say("Go on only if you have just scanned this from your own PC.");
  if (droid) {
    if (old) { const g = put("a", "GET THE NEWEST APP", "main"); g.href = APK; }
    const a = put("a", "OPEN IN THE APP", old ? "" : "main");
    a.href = "intent://pair?pc=" + encodeURIComponent(location.host) + "&t=" + live.token + "#Intent;scheme=bucs;package=app.bucs;S.browser_fallback_url=" + encodeURIComponent(location.origin + "/pair?app=0") + ";end";
    put("button", "USE BUCS IN THIS BROWSER", "plain", e => join(e.currentTarget));
  } else put("button", apple ? "CONNECT THIS " + (/iPad|Macintosh/.test(ua) ? "IPAD" : "IPHONE") : "CONNECT THIS DEVICE", "main", e => join(e.currentTarget));
  $("small").textContent = "The code works once and for five minutes.";
})();
