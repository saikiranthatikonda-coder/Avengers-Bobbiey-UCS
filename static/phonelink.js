/* v10.3 · MOBILE COMMAND on the dashboard (mobile.py): the address and QR code for the phone, the phones that ask, and the ones that may.
   Also: /?go=<section> opens the dashboard at that section (the phone app's EVERY SECTION), with a way back to the app. */
(() => {
  "use strict";
  const go = new URLSearchParams(location.search).get("go");
  if (go) {
    history.replaceState(null, "", "/");
    if (typeof DASH_TARGETS === "object" && DASH_TARGETS[go]) for (const t of [1200, 3200]) setTimeout(() => { if (t < 2000 || scrollY < 40) execDashCmd(go, "phone"); }, t);
  }
  if ((go || matchMedia("(display-mode: standalone)").matches && innerWidth < 900) && !/; wv\)/.test(navigator.userAgent)) {              // inside the Android app its own ‹ APP is there already
     const a = document.createElement("a"); a.className = "ph-back"; a.href = "/m"; a.textContent = "‹ BUCS APP"; document.body.append(a); }
  const mount = document.getElementById("mobile-mount");
  if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  let d = null, sure = "", mode = "", code = null, busy = false, tick = 0, said = "";
  mount.innerHTML = `<div class="bs-card ft-card ph-card"><div class="ft-head"><div class="ft-head-txt"><div class="ft-kicker">YOUR ARMY IN YOUR POCKET</div>
    <div class="bs-title">MOBILE COMMAND</div><div class="bs-sub">The whole of BUCS on your phone. Scan one code, press one button: no address and no password to type.</div></div>
    <div class="ft-actions"><button class="cmd-btn" type="button" data-ph="refresh">↻ REFRESH</button></div></div><div class="ph" id="ph"></div></div>`;
  const box = mount.querySelector("#ph");
  const copy = c => `<div class="ph-cmd"><code>${esc(c)}</code><button type="button" class="hd-chip" data-copy="${esc(c)}">COPY</button></div>`;
  const line = (ok, t, more = "") => `<li class="${ok ? "ok" : "no"}"><i></i><div><b>${t}</b>${more ? `<span>${more}</span>` : ""}</div></li>`;
  const ago = p => p.live ? "listening now" : p.seen_min < 2 ? "heard a moment ago" : p.seen_min < 120 ? `last heard ${p.seen_min} min ago` : `last heard ${Math.round(p.seen_min / 60)} h ago`;
  const RINGS = { asked: "ASKED IT TO RING…", ringing: "IT RINGS NOW", found: "FOUND", silent: "NO ANSWER FROM IT", stopped: "STOPPED", blocked: "THE PHONE DOES NOT ALLOW THE SOUND NOW" };
  function ready() {
    const t = d.tailscale, on = t.phones.filter(p => p.online && !p.expired), off = t.phones.filter(p => !p.online), best = d.links.find(l => l.kind === "tailscale");
    return { best, html: `<ul class="ph-ready">
      ${line(t.running, t.running ? "This PC is in your Tailscale" : t.installed ? t.state === "NeedsLogin" ? "Tailscale on this PC is signed out" : "Tailscale on this PC is not connected" : "Tailscale is not on this PC yet", t.running ? "" : t.installed ? "Open Tailscale here and connect." : `It is free and encrypts the way between your devices. <a href="https://tailscale.com/download" target="_blank" rel="noopener">tailscale.com/download</a>`)}
      ${line(t.served && !t.funnel, t.funnel ? "This PC is open to the whole internet (Funnel)" : t.served ? "BUCS is offered to your own devices only" : "BUCS is not offered to your devices yet", t.funnel ? `Switch that off first:${copy("tailscale funnel reset")}` : t.served || !t.running ? "" : `Run this once, in a terminal on this PC:${copy(d.serve)}`)}
      ${line(on.length > 0, on.length ? `${on.map(p => esc(p.name)).join(", ")} ${on.length > 1 ? "are" : "is"} ready` : off.length ? `${esc(off[0].name)} is in your Tailscale, but switched off there` : "No phone is in your Tailscale yet", on.length ? "" : off.length ? "Open the Tailscale app on the phone and switch it on. This line changes by itself." : "Install Tailscale on the phone and sign in with the same account.")}</ul>` };
  }
  function stage(best) {
    if (d.joined && mode !== "choose" && !code) return `<div class="ph-done"><b>✓</b><strong>${esc(d.joined.name)}</strong><span>${d.joined.control ? "FULL CONTROL" : "SEES AND ASKS"}</span></div><p class="ph-dim">Connected. Not your phone? Remove it now.</p><div class="ph-row"><button type="button" class="hd-chip" data-ph="choose" data-own>CONNECT ANOTHER</button></div>`;
    if (code) return `<div class="ph-code">${code.qr}</div><div class="ph-left"><i id="ph-left"></i></div><p class="ph-dim"><b>Scan this with the phone's camera</b>, then press the button there. <span id="ph-sec"></span></p>${code.number ? `<p class="ph-dim ph-num">An iPhone icon that asks for a number gets <strong>${esc(code.number.replace(/(\d{4})(?=\d)/, "$1 "))}</strong></p>` : ""}<div class="ph-row"><span class="ph-right">${code.right === "control" ? "FULL CONTROL" : "SEE AND ASK"}</span><button type="button" class="hd-chip bad" data-ph="cancel" data-own>CANCEL</button></div>`;
    if (mode === "choose") return `<p class="ph-q">What may this phone do?</p><button type="button" class="ph-pick" data-right="control" data-own><b>FULL CONTROL</b><span>Everything, also orders to this PC and answers to its approvals. For your own phone.</span></button>
      <button type="button" class="ph-pick" data-right="view" data-own><b>SEE AND ASK ONLY</b><span>Reads every section and asks every agent. It can't touch this PC.</span></button><button type="button" class="hd-chip" data-ph="back" data-own>BACK</button>`;
    return `<div class="ph-idle" aria-hidden="true"><i></i><b></b><b></b></div><button type="button" class="ph-big" data-ph="choose" data-own ${best ? "" : "disabled"}>CONNECT A PHONE</button><p class="ph-dim">${best ? "One code, one press. It takes a few seconds." : "First the steps on the right."}</p>`;
  }
  const cell = p => { const v = p.battery == null ? 0 : p.battery, on = ["asked", "ringing"].includes(p.ring); return `<article class="ph-p ${p.live ? "live" : ""} ${on ? "rings" : ""}">
      <div ${p.battery == null && p.app === "web" ? 'title="This browser does not tell the battery of its phone."' : ""} class="ph-bat ${v && v <= 15 && !p.charging ? "low" : ""}"><svg viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="27"/>${v ? `<circle cx="32" cy="32" r="27" pathLength="100" stroke-dasharray="${v} 100"/>` : ""}</svg><em>${p.battery == null ? p.app === "web" ? "–" : "…" : p.battery}</em><small>${p.charging ? "⚡" : p.battery == null ? "" : "%"}</small></div>
      <div class="ph-txt"><b>${esc(p.name)}</b><span>${p.control ? "FULL CONTROL" : "SEES AND ASKS"}${p.net && p.live ? " · " + esc(p.net) : ""}</span><span class="${p.live ? "ph-on" : ""}">${ago(p)}${p.push ? " · notifications on" : ""}</span>${p.ring ? `<strong>${RINGS[p.ring] || ""}</strong>` : ""}</div>
      <div class="ph-act"><button type="button" class="hd-chip go" data-ring="${p.id}" data-stop="${on ? 1 : ""}" ${p.live || p.push ? "" : "disabled"} title="${p.live ? "" : p.push ? "BUCS is closed on it. It gets a notification, with its usual sound." : "This phone is not listening now. Open BUCS on it."}">${on ? "STOP RINGING" : "RING IT"}</button><button type="button" class="hd-chip ${sure === p.id ? "bad" : ""}" data-forget="${p.id}">${sure === p.id ? "SURE? REMOVE" : "REMOVE"}</button></div></article>`; };
  function draw() {
    if (!d) return;
    if (!d.host) { box.innerHTML = `<p class="ph-dim">Phones are managed at the PC. <a href="/m">Open the BUCS app</a></p>`; return; }
    if (!d.tailscale || !d.tailscale.phones || !d.links) { box.innerHTML = `<p class="ph-dim">BUCS was updated and still runs its older version. Restart it once, then you can connect a phone here.</p>`; return; }
    const r = ready(), open = box.querySelector(".ph-other[open]") ? " open" : "", old = d.links[0];
    box.innerHTML = `<div class="ph-stage">${stage(r.best)}</div><div class="ph-side">${r.html}
      ${d.waiting.map(w => `<div class="ph-ask"><b>${esc(w.name)}</b> asks for more power. Its number must be <strong>${esc(w.code)}</strong>${w.secure ? "" : `<i>not encrypted: control will not work over this address</i>`}
        <div><button type="button" class="hd-chip go" data-allow="control" data-id="${w.id}" data-own>ALLOW FULL CONTROL</button><button type="button" class="hd-chip" data-allow="view" data-id="${w.id}" data-own>SEE AND ASK ONLY</button><button type="button" class="hd-chip bad" data-allow="no" data-id="${w.id}">REFUSE</button></div></div>`).join("")}
      <div class="ph-list">${d.phones.map(cell).join("") || (d.waiting.length ? "" : `<p class="ph-dim">No phone is connected yet.</p>`)}</div>${said ? `<p class="ph-said" role="status">${esc(said)}</p>` : ""}</div>
      <details class="ph-other"${open}><summary>ANDROID APP · IPHONE · OTHER WAY</summary><div><div class="ph-qr">${d.app.qr}<b>THE ANDROID APP</b><span><a href="${esc(d.app.url)}" rel="noopener">or download it here</a></span></div>
      <div><p class="ph-dim"><b>On an iPhone:</b> scan the code of CONNECT A PHONE and press the button. Then, in Safari: Share, Add to Home Screen, leave Open as Web App on, Add. No Share button? Press ••• first. Open BUCS from its new icon.</p><p class="ph-dim"><b>Without the code:</b> ${d.password_set ? "open this address on the phone and sign in with your access password." : `set an access password first. <button type="button" class="hd-chip" data-ph="password">REMOTE ACCESS</button>`}</p>${old && d.password_set ? copy(old.url) : ""}${old && !old.secure ? `<p class="ph-dim">This Wi-Fi address is not encrypted: no microphone and no control of the PC over it.</p>` : ""}</div></div></details>`;
    clock();
  }
  function clock() {
    if (!code) return;
    const left = Math.max(0, Math.round((code.until - performance.now()) / 1000)), i = box.querySelector("#ph-left"), t = box.querySelector("#ph-sec");
    if (i) i.style.width = left / 3 + "%"; if (t) t.textContent = left > 59 ? `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")} left` : `${left} s left`;
    if (!left) { shut(); said = "The code is over. Make a new one."; draw(); }
  }
  function shut() { code = null; mode = ""; clearInterval(tick); tick = 0; }
  function watch() { clearInterval(tick); let n = 0; tick = setInterval(() => { clock(); if (code && ++n % 5 === 0) load(); }, 1000); }
  async function load() {
    try { const r = await fetch("/api/mobile"); if (r.ok) d = await r.json(); } catch (e) { /* the last picture stays */ }
    if (code && d && !d.pair) { const j = d.joined; shut(); if (!j) said = "The code is over. Make a new one."; }          // the PC says it is used, ended or replaced
    draw();
  }
  mount.addEventListener("click", async e => {
    const b = e.target.closest("button"); if (!b) return; const w = b.dataset.ph; said = "";
    if (w === "refresh") load();
    else if (w === "choose") { mode = "choose"; code = null; draw(); }
    else if (w === "back") { mode = ""; draw(); }
    else if (w === "cancel") { shut(); draw(); await bucsOrder("/api/mobile/pair/end", {}); load(); }
    else if (w === "password") { const h = [...document.querySelectorAll(".bs-title")].find(x => /REMOTE ACCESS/.test(x.textContent)); if (h) goSee(h.closest(".bs-card") || h); }
    else if (b.dataset.right) { if (busy) return; busy = true; b.disabled = true; const r = await bucsOrder("/api/mobile/pair", { right: b.dataset.right }); busy = false; if (r.ok) { code = { qr: r.qr, right: r.right, until: performance.now() + r.left * 1000 }; mode = ""; if (d) d.joined = null; watch(); const n = await bucsOrder("/api/mobile/pair/number", {}); if (n.ok && code) code.number = n.number; } else { mode = ""; said = r.error; } await load(); }
    else if (b.dataset.ring) { b.disabled = true; const r = await bucsOrder(b.dataset.stop ? "/api/mobile/ring/stop" : "/api/mobile/ring", { id: b.dataset.ring }); said = r.ok ? r.say || "" : r.error; load(); }
    else if (b.dataset.copy) { try { await navigator.clipboard.writeText(b.dataset.copy); b.textContent = "COPIED"; } catch (x) { orderNote("", "The browser did not allow copying."); } }
    else if (b.dataset.allow) { b.disabled = true; const r = await bucsOrder("/api/mobile/decide", { id: b.dataset.id, allow: b.dataset.allow }); if (!r.ok) orderNote("PHONE", r.error); load(); }
    else if (b.dataset.forget) { const i = b.dataset.forget; if (sure !== i) { sure = i; draw(); setTimeout(() => { if (sure === i) { sure = ""; draw(); } }, 5000); return; } sure = ""; const r = await bucsOrder("/api/mobile/forget", { id: i }); if (!r.ok) orderNote("PHONE", r.error); load(); }
  });
  addEventListener("pagehide", () => { if (code) { shut(); box.replaceChildren(); } });
  addEventListener("bucs-msg", e => { if (e.detail && e.detail.type === "mobile") load().then(() => { if (d && d.host && d.waiting.length) orderNote("A PHONE ASKS", "Answer it in MOBILE COMMAND."); }); });
  addEventListener("bucs-reboot", load);
  new IntersectionObserver((x, o) => { if (x.some(i => i.isIntersecting)) { o.disconnect(); load(); } }, { rootMargin: "500px" }).observe(mount);
})();
