/* v9.19 · SIDEKICK (sidekick.py): opens the always-on-top window that listens, talks and drives this PC. */
(() => {
  "use strict";
  let open = false;
  const btns = [];
  const paint = () => btns.forEach(b => { b.setAttribute("aria-pressed", String(open)); b.querySelector(".sk-w").textContent = "SIDEKICK" + (open ? " · ON" : ""); });
  async function call(path, body) {
    const r = await fetch("/api/sidekick" + path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    return r.json();
  }
  async function refresh() { try { open = !!(await call("")).open; paint(); } catch (e) { /* offline */ } }
  async function toggle() {
    try {
      const r = await call(open ? "/close" : "/open", {});
      if (!r.ok && window.AlertSystem) window.AlertSystem.raise({ severity: "warning", title: "SIDEKICK could not open", detail: r.error || "", source: "sidekick" });
    } catch (e) { /* offline */ }
    setTimeout(refresh, 1800);
  }
  function add(where, before) {
    if (!where) return;
    const b = document.createElement("button");
    b.type = "button"; b.className = "conv-btn sk-btn"; b.setAttribute("aria-label", "SIDEKICK window");
    b.title = "SIDEKICK: a small window over all your apps. Talk to it and it uses the mouse and keyboard while you watch.";
    b.innerHTML = `<canvas class="sk-orb" width="114" height="114" aria-hidden="true"></canvas><span class="sk-w">SIDEKICK</span>`;
    if (window.BucsOrb) window.BucsOrb.mount(b.firstChild, window.BucsOrb.live);
    b.addEventListener("click", toggle);
    where.insertBefore(b, before || null); btns.push(b);
  }
  function init() {
    const vol = document.getElementById("audio-ctl");
    if (vol) add(vol.parentNode, vol);
    add(document.querySelector(".hd-card .ft-actions"), document.querySelector(".hd-card .hd-stop"));
    paint(); refresh(); setInterval(() => { if (!document.hidden) refresh(); }, 5000);
  }
  document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", () => setTimeout(init, 0)) : init();
})();
