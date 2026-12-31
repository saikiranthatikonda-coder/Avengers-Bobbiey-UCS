/* v11.2 · TWO SWITCHES that used to be lines in a settings file. Both work at once and are remembered.
   MICROPHONE (voicepower.py): every element with data-vp is filled here. The first press on a new computer says how much has to be fetched; the second one fetches it.
   OPEN TO MY NETWORK (netpower.py): every element with data-net. Screens, nodes and phones without Tailscale reach BUCS only then. */
(() => {
  "use strict";
  const esc = s => String(s == null ? "" : s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  let d = null, sure = false, sending = false, note = "";
  const html = () => {
    if (!d) return "";
    const busy = ["parts", "model", "start"].includes(d.state), pct = d.pct == null ? "" : `<i class="vp-bar"><u style="width:${d.pct}%"></u></i>`;
    const b = busy ? `<button type="button" class="cmd-btn" data-vp-do="off">STOP</button>`
      : d.on ? `<button type="button" class="cmd-btn" data-vp-do="off">SWITCH MICROPHONE OFF</button>`
        : sure ? `<button type="button" class="cmd-btn vp-go" data-vp-do="fetch">YES, FETCH ${d.need_mb} MB</button> <button type="button" class="ft-link" data-vp-do="no">NOT NOW</button>`
          : `<button type="button" class="cmd-btn vp-go" data-vp-do="on">SWITCH MICROPHONE ON</button>`;
    return `<div class="vp" data-state="${d.state}"><p>${esc(note || d.line)}</p>${pct}<div>${b}</div></div>`;
  };
  function paint() {
    const h = html();
    for (const e of document.querySelectorAll("[data-vp]")) if (e._vp !== h || !e.firstChild) { e._vp = h; e.innerHTML = h; }
    if (window.AgentLink && window.AgentLink.paintVoice) window.AgentLink.paintVoice();
  }
  async function load() { try { const r = await fetch("/api/voice/power"); if (r.ok) { d = await r.json(); paint(); } } catch (e) { /* an older BUCS, or offline */ } }
  async function press(what) {
    if (sending) return; note = "";
    if (what === "no") { sure = false; return paint(); }
    if (what === "on" && d && d.need_mb && !sure) { sure = true; return paint(); }
    sending = true;
    const r = await fetch("/api/voice/power", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on: what !== "off", fetch: what === "fetch" }) }).then(x => x.json()).catch(() => ({ ok: false, error: "BUCS did not answer." }));
    sending = sure = false;
    if (r.state) d = r; if (r.ok === false) note = r.error || "That did not work.";
    paint();
  }
  /* ── the network ── */
  let n = null, nSure = false, nSays = "";
  const nHtml = () => !n ? "" : `<div class="vp" data-state="${n.on ? "on" : "off"}"><p>${esc(nSays || (nSure ? "Devices in the same network can then open the sign-in page of BUCS. If Windows or macOS asks, allow BUCS in private networks." : n.line))}</p>${n.on && n.urls.length ? `<p class="vp-u">${n.urls.map(u => `<button type="button" class="ft-link" data-np-copy="${esc(u)}" title="Copy this address">${esc(u)}</button>`).join(" ")}</p>` : ""}<div>${n.fixed ? "" : n.on ? `<button type="button" class="cmd-btn" data-np-do="off">CLOSE IT TO THIS COMPUTER</button>`
    : nSure ? `<button type="button" class="cmd-btn vp-go" data-np-do="on">YES, OPEN IT</button> <button type="button" class="ft-link" data-np-do="no">NOT NOW</button>` : `<button type="button" class="cmd-btn vp-go" data-np-do="ask">OPEN BUCS TO MY NETWORK</button>`}</div></div>`;
  function nPaint() { const h = nHtml(); for (const e of document.querySelectorAll("[data-net]")) if (e._np !== h || !e.firstChild) { e._np = h; e.innerHTML = h; } }
  async function nLoad() { try { const r = await fetch("/api/network/open"); if (r.ok) { n = await r.json(); nPaint(); } } catch (e) { /* an older BUCS, or offline */ } }
  async function nPress(what) {
    nSays = ""; if (what === "ask" || what === "no") { nSure = what === "ask"; return nPaint(); }
    if (sending) return; sending = true;
    const r = await fetch("/api/network/open", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on: what === "on" }) }).then(x => x.json()).catch(() => ({ ok: false, error: "BUCS did not answer." }));
    sending = nSure = false; if (r.urls) n = r; if (r.ok === false) nSays = r.error || "That did not work."; nPaint();
    dispatchEvent(new CustomEvent("bucs-net", { detail: n }));
  }
  document.addEventListener("click", e => {
    const b = e.target.closest("[data-np-do]"), c = e.target.closest("[data-np-copy]");
    if (b) { e.preventDefault(); nPress(b.dataset.npDo); }
    if (c && navigator.clipboard) navigator.clipboard.writeText(c.dataset.npCopy).then(() => { nSays = "Copied."; nPaint(); setTimeout(() => { nSays = ""; nPaint(); }, 1500); }).catch(() => {});
  });
  window.NetPower = { get now() { return n; }, load: nLoad, paint: nPaint };
  setTimeout(nLoad, 1100);

  document.addEventListener("click", e => { const b = e.target.closest("[data-vp-do]"); if (b) { e.preventDefault(); press(b.dataset.vpDo); } });
  addEventListener("bucs-msg", e => { const m = e.detail || {}; if (m.type === "voice-power") { d = m; note = ""; paint(); } else if (m.type === "net-power") { n = m; nPaint(); } else if (m.type === "snapshot") { load(); nLoad(); } });
  window.VoicePower = { get now() { return d; }, press, load, paint };
  setTimeout(load, 900);
})();
