/* v10.7 · ONE SCAN (pairing.py). The secret stands behind the # of the address, which a browser never sends; it leaves the address at once.
   Nothing is handed in before a press. Android: the press opens the app, which hands it in itself. Elsewhere this page does it.
   v11 · BUCS on the Home Screen of an iPhone has a storage of its own. Its icon starts at /m#h…: with a pass it is simply open. Without one BUCS sends it here, and the
   one-time secret of its address, made for this same phone, gets it a pass by itself. Is that over, eight digits are typed. */
(() => {
  "use strict";
  const $ = i => document.getElementById(i), KEY = "bucs-pair", USED = "bucs-hand", APK = "https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/releases/bucs-android.apk";
  const ua = navigator.userAgent, droid = /Android/i.test(ua), apple = /iPhone|iPad|iPod/i.test(ua) || /Macintosh/.test(ua) && navigator.maxTouchPoints > 1, pad = /iPad|Macintosh/.test(ua);
  const icon = navigator.standalone === true || matchMedia("(display-mode: standalone)").matches;
  const say = (t, bad) => { $("say").textContent = t; $("say").className = bad ? "bad" : ""; };
  const put = (tag, text, cls, on) => { const e = document.createElement(tag); e.textContent = text; e.className = cls; if (tag === "button") e.type = "button"; if (on) e.addEventListener("click", on); $("go").append(e); return e; };
  const secret = () => [...crypto.getRandomValues(new Uint8Array(24))].map(b => b.toString(16).padStart(2, "0")).join("");
  const store = { get() { try { const s = JSON.parse(sessionStorage.getItem(KEY)); return s && Date.now() - s.at < 300000 ? s : null; } catch (e) { return null; } }, set(s) { try { s ? sessionStorage.setItem(KEY, JSON.stringify(s)) : sessionStorage.removeItem(KEY); } catch (e) { /* private window: it lives in this page only */ } } };
  const hash = location.hash.slice(1), how = new URLSearchParams(location.search).get("app"), old = how === "0";
  let live = store.get();
  if (/^[\w-]{22}$/.test(hash)) { live = { token: hash, at: Date.now(), key: secret() }; store.set(live); }
  history.replaceState(null, "", "/pair");
  $("pc").textContent = location.hostname.split(".")[0].toUpperCase();
  const NAME = apple ? pad ? "iPad" : "iPhone" : droid ? "Android browser" : "Browser", LOST = "Your PC did not answer. Is Tailscale still on here? Press again.";

  async function post(body) {
    try { return await (await fetch("/api/pair", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json(); }
    catch (e) { return { ok: false, lost: true, error: LOST }; }
  }

  // ── connected ──
  function done(r) {
    store.set(null); $("orb").classList.add("ok"); $("k").textContent = "CONNECTED TO"; $("type").hidden = true; $("go").replaceChildren(); $("small").textContent = "";
    if (icon) { location.replace("/m"); return; }
    say(r.control ? "This phone has FULL CONTROL now." : "This phone sees everything and can ask everything.");
    if (apple) {
      const m = document.createElement("link"); m.rel = "manifest"; m.crossOrigin = "use-credentials"; m.href = "/pair?manifest=1"; document.head.append(m);      // Safari reads it when the icon is made
      $("steps").hidden = false; document.body.classList.add("long"); if (how === "number") $("ask").click();
    }
    const a = put("a", apple ? "USE IT IN SAFARI FOR NOW" : "OPEN BUCS", apple ? "" : "main"); a.href = "/m";
  }
  async function join(b) {
    b.disabled = true; say("Connecting…");
    const r = await post({ token: live.token, key: live.key, name: NAME });
    if (!r.ok) { say(r.error || "The PC did not accept it.", true); b.disabled = false; return; }
    done(r);
  }

  // ── eight digits for the icon of this same phone ──
  let tick = 0;
  $("ask").addEventListener("click", async () => {
    $("ask").disabled = true; const r = await post({ want: "number" }); $("ask").disabled = false;
    if (!r.ok) { $("given").hidden = false; $("digits").textContent = "–"; $("left").textContent = r.error; return; }
    const end = Date.now() + r.left * 1000, clock = () => { const s = Math.max(0, Math.round((end - Date.now()) / 1000)); $("left").textContent = s ? `Works once, on this phone only, for ${s > 59 ? Math.ceil(s / 60) + " min" : s + " s"}.` : "It is over. Press again for a new one."; if (!s) { clearInterval(tick); $("digits").textContent = "–"; } };
    $("given").hidden = false; $("digits").textContent = r.number.slice(0, 4) + " " + r.number.slice(4); $("ask").textContent = "A NEW NUMBER"; clearInterval(tick); tick = setInterval(clock, 1000); clock(); $("given").scrollIntoView({ block: "center" });
  });

  // ── typed here ──
  let typed = { n: "", key: "" };
  $("num").addEventListener("input", () => { const d = $("num").value.replace(/\D/g, "").slice(0, 8); $("num").value = d.length > 4 ? d.slice(0, 4) + " " + d.slice(4) : d; });
  $("type").addEventListener("submit", async e => {
    e.preventDefault(); const n = $("num").value.replace(/\D/g, "");
    if (n.length !== 8) { say("The number has eight digits.", true); $("num").focus(); return; }
    if (typed.n !== n) typed = { n, key: secret() };                                   // the same number again, after a lost answer, is the same try
    $("join").disabled = true; say("Connecting…"); const r = await post({ token: n, key: typed.key, name: NAME }); $("join").disabled = false;
    if (r.ok) done(r); else { say(r.error || "The PC did not accept it.", true); if (!r.lost) { $("num").value = ""; $("num").focus(); } }
  });

  async function begin() {
    say("One moment…");
    let r = await post({ want: "me" });
    if (r.lost) { say(LOST, true); $("go").replaceChildren(); put("button", "TRY AGAIN", "main", () => location.reload()); return; }
    if (r.ok) { done(r); return; }
    if (/^h[\w-]{22}$/.test(hash)) {
      let had = ""; try { had = localStorage.getItem(USED) || ""; } catch (e) { /* then it is tried again */ }
      if (had !== hash) {                                                               // the address of an icon never changes, its secret works once: it is not handed in at every start
        r = await post({ token: hash, key: secret(), name: NAME }); if (!r.lost) try { localStorage.setItem(USED, hash); } catch (e) { /* as above */ }
        if (r.ok) { done(r); return; }
      }
    }
    if (droid) { $("k").textContent = "NO CODE HERE"; say("On your PC open MOBILE COMMAND, press CONNECT A PHONE and scan the code with this phone's camera, or type its number."); }
    else { $("k").textContent = icon ? "ONE STEP LEFT" : "CONNECT THIS " + (apple ? pad ? "IPAD" : "IPHONE" : "DEVICE") + " TO"; say(icon ? "This icon keeps its own sign-in. Type the number once, and it stays connected." : "Scan the code of your PC with the camera, or type its number here."); }
    $("type").hidden = false; const a = put("a", "I HAVE THE ACCESS PASSWORD", "plain"); a.href = "/login?next=/m";
  }

  if (!live && location.protocol !== "https:") { location.replace("/login?next=/m"); return; }      // over an open address neither a code nor a number works, only the password
  if (!live) { begin(); return; }
  if (old) say("The BUCS app is missing here, or older than 10.7. Get the newest one, install it over the old one, then come back and press OPEN IN THE APP.");
  else say("Go on only if you have just scanned this from your own PC.");
  if (droid) {
    if (old) { const g = put("a", "GET THE NEWEST APP", "main"); g.href = APK; }
    const a = put("a", "OPEN IN THE APP", old ? "" : "main");
    a.href = "intent://pair?pc=" + encodeURIComponent(location.host) + "&t=" + live.token + "#Intent;scheme=bucs;package=app.bucs;S.browser_fallback_url=" + encodeURIComponent(location.origin + "/pair?app=0") + ";end";
    put("button", "USE BUCS IN THIS BROWSER", "plain", e => join(e.currentTarget));
  } else put("button", apple ? "CONNECT THIS " + (pad ? "IPAD" : "IPHONE") : "CONNECT THIS DEVICE", "main", e => join(e.currentTarget));
  $("small").textContent = "The code works once and for five minutes.";
})();
