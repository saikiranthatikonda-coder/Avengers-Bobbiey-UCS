/* SCREEN LINK · v9.8 — connect digital screens and choose what each one shows.
   Backend: screens.py. Ways to connect:
     · MONITOR ON THIS PC  Window Management API (Chrome / Edge) places a display window on the
                           chosen screen; without it a display window opens for you to drag.
     · CAST TO TV          the browser's cast dialog (Presentation API: Chromecast, Android TV…)
     · WIRELESS DISPLAY    Windows Cast panel (Miracast TVs, wireless adapters) + project modes
     · SMART TV / BROWSER  any browser on your network opens /display and shows a code to approve here
   Every screen then follows the view you pick for it, and you can message / identify / remove it. */
(function () {
  "use strict";
  const mount = document.getElementById("screens-mount");
  if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const j = async (url, opt) => { const r = await fetch(url, opt); let d = {}; try { d = await r.json(); } catch (e) {} if (!r.ok && !d.error) d.error = `HTTP ${r.status}`; return d; };
  const post = (url, body) => j(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  const ago = t => { if (!t) return "never"; const s = Math.max(0, Date.now() / 1000 - t); return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : `${(s / 3600).toFixed(1)} h ago`; };
  const KIND = { monitor: "▭ MONITOR", window: "▢ WINDOW", cast: "⌁ CAST", remote: "📺 TV / BROWSER" };
  let data = null, visible = false, pollT = 0, screens = null, cast = null;
  const viewPref = () => { try { return localStorage.getItem("screens.view") || "command"; } catch (e) { return "command"; } };

  mount.innerHTML = `
  <div class="bs-card ft-card sl-card">
    <div class="ft-head">
      <div class="ft-head-txt">
        <div class="ft-kicker">SCREEN LINK · DIGITAL DISPLAYS · LIVE CONTENT</div>
        <div class="bs-title">CONNECT A SCREEN</div>
        <div class="bs-sub" id="sl-sub">reading screens…</div>
      </div>
      <div class="ft-actions"><label class="sl-viewpick">SHOW <select id="sl-view" aria-label="What a newly connected screen shows"></select></label></div>
    </div>
    <div class="sl-methods">
      <div class="sl-m"><div class="sl-mh"><i>▭</i><b>MONITOR ON THIS PC</b></div>
        <p>A second monitor, a projector or a TV on HDMI.</p>
        <div class="sl-row"><button class="cmd-btn" type="button" data-sl="detect">DETECT SCREENS</button><button class="cmd-btn" type="button" data-sl="window">OPEN DISPLAY WINDOW</button></div>
        <div class="sl-screens" id="sl-screens"></div></div>
      <div class="sl-m"><div class="sl-mh"><i>⌁</i><b>CAST TO TV</b></div>
        <p>Chromecast, Android / Google TV and other cast screens on your Wi-Fi.</p>
        <div class="sl-row"><button class="cmd-btn" type="button" data-sl="cast">CAST…</button><button class="cmd-btn" type="button" data-sl="cast-stop" hidden>STOP CASTING</button></div>
        <div class="sl-note" id="sl-cast-note"></div></div>
      <div class="sl-m"><div class="sl-mh"><i>⧉</i><b>WIRELESS DISPLAY</b></div>
        <p>Miracast TVs and wireless display adapters, through Windows.</p>
        <div class="sl-row"><button class="cmd-btn" type="button" data-sl="wireless">OPEN CAST PANEL</button></div>
        <div class="sl-row sl-proj" role="group" aria-label="Windows project mode">
          <button type="button" data-proj="clone">DUPLICATE</button><button type="button" data-proj="extend">EXTEND</button>
          <button type="button" data-proj="external">2ND ONLY</button><button type="button" data-proj="internal">PC ONLY</button></div></div>
      <div class="sl-m"><div class="sl-mh"><i>📺</i><b>SMART TV / ANY BROWSER</b></div>
        <div id="sl-net" class="sl-note"></div>
        <form class="sl-pair" id="sl-pair" autocomplete="off">
          <input id="sl-code" maxlength="7" placeholder="CODE" aria-label="Code shown on the TV" spellcheck="false" />
          <input id="sl-name" maxlength="40" placeholder="Name (e.g. Living room TV)" aria-label="Screen name" />
          <button class="cmd-btn" type="submit">PAIR</button></form></div>
    </div>
    <div class="sl-h">CONNECTED SCREENS</div>
    <div class="sl-list" id="sl-list"></div>
    <div class="sl-result" id="sl-result" role="status"></div>
  </div>`;

  const $ = s => mount.querySelector(s);
  const say = (t, cls) => { const r = $("#sl-result"); r.className = "sl-result " + (cls || ""); r.textContent = t || ""; };

  function viewOptions(cur, remote) {
    return Object.entries((data && data.views) || { command: "Command centre" })
      .filter(([k]) => !(remote && (data.local_only || []).includes(k)))
      .map(([k, v]) => `<option value="${esc(k)}"${k === cur ? " selected" : ""}>${esc(v.split(" · ")[0])}</option>`).join("");
  }

  function render() {
    const d = data; if (!d) return;
    const on = d.displays.filter(x => x.online).length;
    $("#sl-sub").textContent = d.displays.length ? `${on} of ${d.displays.length} screen${d.displays.length === 1 ? "" : "s"} online` : "no screens connected yet · pick a way below";
    const vs = $("#sl-view"); if (document.activeElement !== vs) vs.innerHTML = viewOptions(viewPref(), false);
    const n = d.network || {};
    $("#sl-net").innerHTML = n.reachable
      ? `On the TV's browser open <b>${n.urls.map(esc).join("</b> or <b>")}</b>, then type the code it shows:`
      : `<span class="sl-warn">Screens on your network can't reach BUCS yet.</span> ${(n.steps || []).map(esc).join(" ")}`;
    const list = $("#sl-list");
    if (list.contains(document.activeElement)) return;              // don't rebuild under the cursor
    list.innerHTML = d.displays.length ? d.displays.map(x => `
      <div class="sl-d ${x.online ? "on" : ""}" data-id="${esc(x.id)}">
        <i class="sl-dot" title="${x.online ? "online" : "offline"}"></i>
        <div class="sl-dn"><b>${esc(x.name)}</b><small>${esc(KIND[x.kind] || x.kind)} · ${x.online ? "online" : "last seen " + ago(x.last_seen)}${x.ip ? " · " + esc(x.ip) : ""}</small></div>
        <select data-act="view" aria-label="What ${esc(x.name)} shows">${viewOptions(x.view, x.kind === "remote")}</select>
        <input data-act="msg" maxlength="280" placeholder="Message to show…" aria-label="Message for ${esc(x.name)}" value="" />
        <button type="button" class="sl-ib" data-act="send" title="Show the message on this screen for 20 s">SEND</button>
        <button type="button" class="sl-ib" data-act="identify" title="Flash this screen's name on it">IDENTIFY</button>
        <button type="button" class="sl-ib bad" data-act="remove" title="Disconnect this screen${x.kind === "remote" ? " and revoke its pass" : ""}">✕</button>
      </div>`).join("") : `<div class="sl-empty">Connected screens appear here. Each one follows the view you choose and can show your messages.</div>`;
  }

  async function load() {
    const d = await j("/api/screens");
    if (d && d.ok) { data = d; render(); }
    else $("#sl-sub").textContent = d.error || "screens unavailable";
  }

  const displayUrl = (kind, extra) => `/display?kind=${kind}&view=${encodeURIComponent($("#sl-view").value || "command")}${extra || ""}`;

  async function detect() {
    const box = $("#sl-screens");
    if (!("getScreenDetails" in window)) {
      box.innerHTML = `<div class="sl-note">This browser can't list screens. Use <b>OPEN DISPLAY WINDOW</b>, drag it to the other screen and press <b>F</b> for full screen (or use Chrome / Edge).</div>`;
      return;
    }
    try { screens = await window.getScreenDetails(); }
    catch (e) { box.innerHTML = `<div class="sl-note">Permission to see your screens was not given. Allow "Window management" for this site, or use OPEN DISPLAY WINDOW.</div>`; return; }
    const draw = () => {
      box.innerHTML = screens.screens.map((s, i) => `<div class="sl-scr${s === screens.currentScreen ? " cur" : ""}">
        <span><b>${esc(s.label || `Screen ${i + 1}`)}</b><small>${s.width}×${s.height}${s.isPrimary ? " · primary" : ""}${s.isInternal ? " · built-in" : ""}${s === screens.currentScreen ? " · this window" : ""}</small></span>
        <button class="cmd-btn" type="button" data-scr="${i}">SHOW HERE</button></div>`).join("")
        + (screens.screens.length < 2 ? `<div class="sl-note">Only one screen is connected. Plug in a monitor / TV (or use WIRELESS DISPLAY → EXTEND) and detect again.</div>` : "");
    };
    draw();
    screens.addEventListener("screenschange", draw);
  }

  function openOn(i) {
    const s = screens && screens.screens[i];
    if (!s) return;
    const w = window.open(displayUrl("monitor", `&screen=${encodeURIComponent(s.label || "Screen " + (i + 1))}`), `bucs-display-${i}`,
      `popup,left=${s.availLeft},top=${s.availTop},width=${s.availWidth},height=${s.availHeight}`);
    if (!w) return say("The browser blocked the window: allow pop-ups for this dashboard and try again.", "bad");
    say(`Display opened on ${s.label || "that screen"}: click it and press F (or ⛶) for full screen.`, "ok");
    setTimeout(load, 2500);
  }

  async function startCast() {
    const note = $("#sl-cast-note");
    if (!("PresentationRequest" in window)) { note.innerHTML = "This browser can't cast. Use Chrome or Edge, or use WIRELESS DISPLAY."; return; }
    try {
      const req = new PresentationRequest([displayUrl("cast")]);
      cast = await req.start();
      note.textContent = "Casting…";
      cast.addEventListener("connect", () => { note.textContent = "Casting: the TV shows the display. Change its view in CONNECTED SCREENS."; setTimeout(load, 2500); });
      cast.addEventListener("terminate", () => { note.textContent = "Casting stopped."; $('[data-sl="cast-stop"]').hidden = true; cast = null; });
      cast.addEventListener("close", () => { $('[data-sl="cast-stop"]').hidden = true; });
      $('[data-sl="cast-stop"]').hidden = false;
    } catch (e) {
      note.textContent = e && e.name === "NotFoundError" ? "No cast screen found on this network. Is the TV on the same Wi-Fi and switched on?"
        : e && e.name === "NotAllowedError" ? "Casting was cancelled." : `Cast failed (${(e && e.name) || "error"}).`;
    }
  }

  mount.addEventListener("click", async e => {
    const b = e.target.closest("button"); if (!b) return;
    const act = b.dataset.sl;
    if (act === "detect") return detect();
    if (act === "window") { const w = window.open(displayUrl("window"), "_blank", "popup,width=1280,height=720"); if (!w) say("Pop-up blocked: allow pop-ups for this dashboard.", "bad"); else { say("Display window opened: drag it to the other screen and press F.", "ok"); setTimeout(load, 2500); } return; }
    if (b.dataset.scr) return openOn(+b.dataset.scr);
    if (act === "cast") return startCast();
    if (act === "cast-stop") { try { cast && cast.terminate(); } catch (x) {} return; }
    if (act === "wireless") { const r = await post("/api/screens/wireless"); return say(r.ok ? "Windows Cast panel opened: pick your TV or wireless display there. Then choose EXTEND and use DETECT SCREENS." : r.error, r.ok ? "ok" : "bad"); }
    if (b.dataset.proj) {
      const m = b.dataset.proj;
      if (m === "external" && !confirm("Show Windows ONLY on the second screen? This PC's own screen turns off. Press Win+P to undo.")) return;
      const r = await post("/api/screens/project", { mode: m });
      return say(r.ok ? `Windows project mode: ${b.textContent}. (Win+P changes it back.)` : r.error, r.ok ? "ok" : "bad");
    }
    const row = b.closest(".sl-d"); if (!row) return;
    const id = row.dataset.id, a = b.dataset.act;
    if (a === "send") {
      const inp = row.querySelector('[data-act="msg"]'); const text = inp.value.trim();
      if (!text) return inp.focus();
      const r = await post(`/api/screens/${encodeURIComponent(id)}`, { message: text, seconds: 20 });
      if (r.ok) inp.value = "";
      return say(r.ok ? `Shown on ${r.display.name} for 20 s.` : r.error, r.ok ? "ok" : "bad");
    }
    if (a === "identify") { const r = await post(`/api/screens/${encodeURIComponent(id)}`, { identify: true }); return say(r.ok ? `${r.display.name} is flashing its name.` : r.error, r.ok ? "ok" : "bad"); }
    if (a === "remove") {
      const r = await j(`/api/screens/${encodeURIComponent(id)}`, { method: "DELETE" });
      say(r.ok ? "Screen disconnected." : r.error || "not found", r.ok ? "ok" : "bad"); return load();
    }
  });

  mount.addEventListener("change", async e => {
    if (e.target.id === "sl-view") { try { localStorage.setItem("screens.view", e.target.value); } catch (x) {} return; }
    if (e.target.dataset.act === "view") {
      const id = e.target.closest(".sl-d").dataset.id;
      const r = await post(`/api/screens/${encodeURIComponent(id)}`, { view: e.target.value });
      say(r.ok ? `${r.display.name} now shows ${e.target.selectedOptions[0].textContent}.` : r.error, r.ok ? "ok" : "bad");
      e.target.blur(); load();
    }
  });
  mount.addEventListener("keydown", e => { if (e.key === "Enter" && e.target.dataset.act === "msg") { e.preventDefault(); e.target.closest(".sl-d").querySelector('[data-act="send"]').click(); } });

  $("#sl-pair").addEventListener("submit", async e => {
    e.preventDefault();
    const code = $("#sl-code").value.trim().toUpperCase(), name = $("#sl-name").value.trim();
    if (code.length < 6) return say("Type the 6-letter code shown on the TV.", "bad");
    const r = await post("/api/screens/approve", { code, name });
    if (r.ok) { $("#sl-code").value = ""; $("#sl-name").value = ""; }
    say(r.ok ? `${r.display.name} paired: it can show only what you send to it.` : r.error, r.ok ? "ok" : "bad");
    load();
  });

  const io = "IntersectionObserver" in window ? new IntersectionObserver(es => {
    visible = es.some(x => x.isIntersecting); clearInterval(pollT);
    if (visible) { load(); pollT = setInterval(load, 5000); }
  }) : null;
  if (io) io.observe(mount); else { load(); pollT = setInterval(load, 5000); }
  load();
  window.ScreenLink = { load, setAll: async view => { if (!data) await load(); const out = []; for (const x of (data.displays || []).filter(d => d.online)) out.push(await post(`/api/screens/${encodeURIComponent(x.id)}`, { view })); load(); return out; } };
})();
