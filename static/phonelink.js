/* v10.3 · MOBILE COMMAND on the dashboard (mobile.py): the address and QR code for the phone, the phones that ask, and the ones that may.
   Also: /?go=<section> opens the dashboard at that section (the phone app's EVERY SECTION), with a way back to the app. */
(() => {
  "use strict";
  const go = new URLSearchParams(location.search).get("go");
  if (go) {
    history.replaceState(null, "", "/");
    if (typeof DASH_TARGETS === "object" && DASH_TARGETS[go]) for (const t of [1200, 3200]) setTimeout(() => { if (t < 2000 || scrollY < 40) execDashCmd(go, "phone"); }, t);
  }
  if (go || matchMedia("(display-mode: standalone)").matches && innerWidth < 900) { const a = document.createElement("a"); a.className = "ph-back"; a.href = "/m"; a.textContent = "‹ BUCS APP"; document.body.append(a); }
  const mount = document.getElementById("mobile-mount");
  if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  let d = null, sure = "";
  mount.innerHTML = `<div class="bs-card ft-card ph-card"><div class="ft-head"><div class="ft-head-txt"><div class="ft-kicker">YOUR ARMY IN YOUR POCKET</div>
    <div class="bs-title">MOBILE COMMAND</div><div class="bs-sub">The whole of BUCS on your phone: a real Android app, or the web app on an iPhone. Speak, open every section, answer approvals, stop everything.</div></div>
    <div class="ft-actions"><button class="cmd-btn" type="button" data-ph="refresh">↻ REFRESH</button></div></div><div class="ph" id="ph"></div></div>`;
  const box = mount.querySelector("#ph");
  const step = (n, done, t, extra = "") => `<li class="${done ? "ok" : ""}"><b>${done ? "✓" : n}</b><div>${t}${done ? "" : extra}</div></li>`;
  const copy = c => `<div class="ph-cmd"><code>${esc(c)}</code><button type="button" class="hd-chip" data-copy="${esc(c)}">COPY</button></div>`;
  function draw() {
    if (!d) return;
    if (!d.host) { box.innerHTML = `<p class="ph-dim">Phones are managed at the PC. <a href="/m">Open the BUCS app</a></p>`; return; }
    const t = d.tailscale, best = d.links[0];
    box.innerHTML = `${d.app ? `<div class="ph-qr">${d.app.qr}<b>GET THE ANDROID APP</b><span><a href="${esc(d.app.url)}" rel="noopener">or download it here</a>. On an iPhone, the second code opens the web app.</span></div>` : ""}
      <div class="ph-qr">${d.qr && d.password_set ? `${d.qr}<b>CONNECT YOUR PHONE</b><span>${esc(best.url)}</span>` : `<div class="ph-none">The code that connects your phone appears here when the steps are done.</div>`}</div>
      <ol class="ph-steps">${step(1, d.password_set, "An access password for your phone.", ` <button type="button" class="hd-chip" data-ph="password">SET IT IN REMOTE ACCESS</button>`)}
        ${step(2, t.running, "Tailscale on this PC and on the phone, with the same account.", t.installed ? " It is installed here but not connected." : ` It is free and encrypts the way between them. <a href="https://tailscale.com/download" target="_blank" rel="noopener">tailscale.com/download</a>`)}
        ${step(3, t.served, "Offer BUCS to your own devices.", ` Run this once, in a terminal on this PC:${copy(d.serve)}`)}
        ${best && !best.secure ? `<li class="warn"><b>!</b><div>This Wi-Fi address is not encrypted: no microphone and no control of the PC over it.</div></li>` : ""}</ol>
      <div class="ph-list">${d.waiting.map(w => `<div class="ph-ask"><b>${esc(w.name)}</b> asks for more power. Its number must be <strong>${esc(w.code)}</strong>${w.secure ? "" : `<i>not encrypted: control will not work over this address</i>`}
        <div><button type="button" class="hd-chip go" data-allow="control" data-id="${w.id}">ALLOW FULL CONTROL</button><button type="button" class="hd-chip" data-allow="view" data-id="${w.id}">SEE AND ASK ONLY</button><button type="button" class="hd-chip bad" data-allow="no" data-id="${w.id}">REFUSE</button></div></div>`).join("")}
        ${d.phones.map(p => `<div class="ph-p"><b>${esc(p.name)}</b><span>${p.control ? "FULL CONTROL" : "SEES AND ASKS"} · last seen ${p.seen_min < 2 ? "now" : p.seen_min < 120 ? p.seen_min + " min ago" : Math.round(p.seen_min / 60) + " h ago"}</span><button type="button" class="hd-chip ${sure === p.id ? "bad" : ""}" data-forget="${p.id}">${sure === p.id ? "SURE? REMOVE" : "REMOVE"}</button></div>`).join("") || (d.waiting.length ? "" : `<p class="ph-dim">No phone is remembered yet.</p>`)}</div>`;
  }
  async function load() { try { const r = await fetch("/api/mobile"); if (r.ok) d = await r.json(); } catch (e) {} draw(); }
  mount.addEventListener("click", async e => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.ph === "refresh") load();
    else if (b.dataset.ph === "password") { const h = [...document.querySelectorAll(".bs-title")].find(x => /REMOTE ACCESS/.test(x.textContent)); if (h) goSee(h.closest(".bs-card") || h); }
    else if (b.dataset.copy) { try { await navigator.clipboard.writeText(b.dataset.copy); b.textContent = "COPIED"; } catch (x) { orderNote("", "The browser did not allow copying."); } }
    else if (b.dataset.allow) { b.disabled = true; const r = await bucsOrder("/api/mobile/decide", { id: b.dataset.id, allow: b.dataset.allow }); if (!r.ok) orderNote("PHONE", r.error); load(); }
    else if (b.dataset.forget) { const i = b.dataset.forget; if (sure !== i) { sure = i; draw(); setTimeout(() => { if (sure === i) { sure = ""; draw(); } }, 5000); return; } sure = ""; const r = await bucsOrder("/api/mobile/forget", { id: i }); if (!r.ok) orderNote("PHONE", r.error); load(); }
  });
  addEventListener("bucs-msg", e => { if (e.detail && e.detail.type === "mobile") load().then(() => { if (d && d.host && d.waiting.length) orderNote("A PHONE ASKS", "Answer it in MOBILE COMMAND."); }); });
  addEventListener("bucs-reboot", load);
  new IntersectionObserver((x, o) => { if (x.some(i => i.isIntersecting)) { o.disconnect(); load(); } }, { rootMargin: "500px" }).observe(mount);
})();
