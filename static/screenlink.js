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
  let data = null, visible = false, pollT = 0, screens = null, cast = null, lastWin = null;
  const winAlive = () => !!(lastWin && !lastWin.closed);
  const padButtons = () => {
    const c = mount.querySelector('[data-sl="pad-cast"]'), w = mount.querySelector('[data-sl="pad-win"]');
    if (c) c.hidden = !(cast && cast.state === "connected");
    if (w) w.hidden = !winAlive();
  };
  // v9.12: new screens show the live dashboard unless you pick another view (new key: the old
  // default "command" saved by v9.8 must not keep screens on the summary wall)
  const viewPref = () => { try { return localStorage.getItem("screens.view.v2") || "dashboard"; } catch (e) { return "dashboard"; } };

  mount.innerHTML = `
  <div class="bs-card ft-card sl-card">
    <div class="ft-head">
      <div class="ft-head-txt">
        <div class="ft-kicker">SCREEN LINK · DIGITAL DISPLAYS · LIVE CONTENT</div>
        <div class="bs-title" data-section="SCREEN LINK">CONNECT A SCREEN</div>
        <div class="bs-sub" id="sl-sub">reading screens…</div>
      </div>
      <div class="ft-actions"><label class="sl-viewpick">SHOW <select id="sl-view" aria-label="What a newly connected screen shows"></select></label></div>
    </div>
    <div class="sl-methods">
      <div class="sl-m"><div class="sl-mh"><i>▭</i><b>MONITOR ON THIS PC</b></div>
        <p>A second monitor, a projector or a TV on HDMI. SHOW HERE opens the full live dashboard on it, usable with your mouse and keyboard.</p>
        <div class="sl-row"><button class="cmd-btn" type="button" data-sl="detect">DETECT SCREENS</button><button class="cmd-btn" type="button" data-sl="window">OPEN DISPLAY WINDOW</button><button class="cmd-btn" type="button" data-sl="pad-win" hidden title="Use this laptop's touchpad and keyboard on that screen">🖱 CONTROL WITH TOUCHPAD</button></div>
        <div class="sl-screens" id="sl-screens"></div></div>
      <div class="sl-m"><div class="sl-mh"><i>⌁</i><b>CAST TO TV</b></div>
        <p>Chromecast, Android / Google TV and other cast screens on your Wi-Fi. The TV shows the live dashboard: press 🖱 CONTROL WITH TOUCHPAD to work it from this laptop's touchpad and keyboard.</p>
        <div class="sl-row"><button class="cmd-btn" type="button" data-sl="cast">CAST…</button><button class="cmd-btn" type="button" data-sl="cast-stop" hidden>STOP CASTING</button><button class="cmd-btn" type="button" data-sl="pad-cast" hidden title="Use this laptop's touchpad and keyboard on the TV">🖱 CONTROL WITH TOUCHPAD</button></div>
        <div class="sl-note" id="sl-cast-note"></div></div>
      <div class="sl-m"><div class="sl-mh"><i>⧉</i><b>WIRELESS DISPLAY</b></div>
        <p>Miracast TVs and wireless display adapters, through Windows. DUPLICATE mirrors this screen exactly; EXTEND makes the TV a second screen, then DETECT SCREENS → SHOW HERE puts a live dashboard on it.</p>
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

  /* 🖱 touchpad control (v9.12): pointer lock captures the touchpad while this overlay is up;
     relative moves, clicks, two-finger scrolling and keys go to the screen (screenremote.js
     draws the cursor there and replays them on its live dashboard). Esc releases the touchpad. */
  const Pad = {
    el: null, send: null, h: null, acc: { x: 0, y: 0 }, raf: 0, speed: 1.6,
    open(label, send) {
      this.close(); this.send = send;
      try { this.speed = +localStorage.getItem("screens.padSpeed") || 1.6; } catch (e) {}
      const el = this.el = document.createElement("div");
      el.className = "sl-pad"; el.setAttribute("role", "dialog"); el.setAttribute("aria-label", "Touchpad control");
      el.innerHTML = `<div class="sl-pad-box">
        <div class="sl-pad-k">🖱 TOUCHPAD CONTROL · ${esc(label.toUpperCase())}</div>
        <div class="sl-pad-st" id="sl-pad-st">Click anywhere here to start, then look at ${esc(label)}.</div>
        <ul class="sl-pad-help"><li><b>Move</b> the cursor with the touchpad</li><li><b>Tap / click</b> to click · right-click for the menu</li>
          <li><b>Two fingers</b> to scroll · press and drag to pan maps</li><li><b>Type</b> into the box you clicked</li><li><b>Esc</b> gives the touchpad back to this laptop</li></ul>
        <div class="sl-pad-row"><label>SPEED <input type="range" min="0.6" max="4" step="0.1" value="${this.speed}" id="sl-pad-speed"></label>
          <button type="button" class="cmd-btn" id="sl-pad-esc" title="Send the Esc key to the screen">SEND ESC</button>
          <button type="button" class="cmd-btn" id="sl-pad-close">✕ DONE</button></div></div>`;
      document.body.appendChild(el);
      const locked = () => document.pointerLockElement === el;
      el.addEventListener("click", e => {
        if (locked() || e.target.closest("button, input, label")) return;
        try { const r = el.requestPointerLock({ unadjustedMovement: true }); if (r && r.catch) r.catch(() => el.requestPointerLock()); } catch (x) { el.requestPointerLock(); }
      });
      el.querySelector("#sl-pad-close").addEventListener("click", () => this.close());
      el.querySelector("#sl-pad-esc").addEventListener("click", () => this.tx({ t: "key", key: "Escape", code: "Escape" }));
      el.querySelector("#sl-pad-speed").addEventListener("input", e => { this.speed = +e.target.value; try { localStorage.setItem("screens.padSpeed", String(this.speed)); } catch (x) {} });
      this.h = {
        lock: () => {
          el.classList.toggle("live", locked());
          const st = el.querySelector("#sl-pad-st");
          if (st) st.textContent = locked() ? `Controlling ${label}. Esc to stop.` : `Paused. Click here to control ${label} again.`;
          if (locked()) this.tx({ t: "hello" });
        },
        move: e => {
          if (!locked()) return;
          this.acc.x += e.movementX * this.speed; this.acc.y += e.movementY * this.speed;
          if (!this.raf) this.raf = requestAnimationFrame(() => {
            this.raf = 0; const dx = Math.round(this.acc.x), dy = Math.round(this.acc.y);
            this.acc.x -= dx; this.acc.y -= dy; if (dx || dy) this.tx({ t: "move", dx, dy });
          });
        },
        down: e => { if (!locked()) return; e.preventDefault(); this.tx({ t: "down", button: e.button }); },
        up: e => { if (!locked()) return; e.preventDefault(); this.tx({ t: "up", button: e.button }); },
        dbl: () => { if (locked()) this.tx({ t: "dbl" }); },
        wheel: e => {
          if (!locked()) return; e.preventDefault();
          const k = e.deltaMode === 1 ? 40 : e.deltaMode === 2 ? 800 : 1;
          this.tx({ t: "wheel", dx: Math.round(e.deltaX * k), dy: Math.round(e.deltaY * k) });
        },
        key: e => {
          if (!locked()) return; e.preventDefault(); e.stopImmediatePropagation();
          if (["Shift", "Control", "Alt", "Meta"].includes(e.key)) return;
          this.tx({ t: "key", key: e.key, code: e.code, ctrl: e.ctrlKey, shift: e.shiftKey, alt: e.altKey, meta: e.metaKey });
        },
        ctx: e => { if (locked()) e.preventDefault(); },
      };
      document.addEventListener("pointerlockchange", this.h.lock);
      document.addEventListener("mousemove", this.h.move);
      document.addEventListener("mousedown", this.h.down);
      document.addEventListener("mouseup", this.h.up);
      document.addEventListener("dblclick", this.h.dbl);
      document.addEventListener("wheel", this.h.wheel, { passive: false });
      window.addEventListener("keydown", this.h.key, true);
      document.addEventListener("contextmenu", this.h.ctx);
    },
    tx(m) { try { if (this.send) this.send(Object.assign({ bucsRemote: 1 }, m)); } catch (e) {} },
    close() {
      if (!this.el) return;
      if (document.pointerLockElement === this.el) { try { document.exitPointerLock(); } catch (e) {} }
      const h = this.h;
      document.removeEventListener("pointerlockchange", h.lock); document.removeEventListener("mousemove", h.move);
      document.removeEventListener("mousedown", h.down); document.removeEventListener("mouseup", h.up);
      document.removeEventListener("dblclick", h.dbl); document.removeEventListener("wheel", h.wheel, { passive: false });
      window.removeEventListener("keydown", h.key, true); document.removeEventListener("contextmenu", h.ctx);
      this.el.remove(); this.el = null; this.h = null;
    },
  };
  window.addEventListener("keydown", e => { if (e.key === "Escape" && !e.defaultPrevented && Pad.el && document.pointerLockElement !== Pad.el) { e.preventDefault(); Pad.close(); } });
  const say = (t, cls) => { const r = $("#sl-result"); r.className = "sl-result " + (cls || ""); r.textContent = t || ""; };

  function viewOptions(cur, remote) {
    return Object.entries((data && data.views) || { dashboard: "Live dashboard", command: "Command centre" })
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
      ? `On the TV's browser open <b>${n.urls.map(esc).join("</b> or <b>")}</b>, then type the code it shows. That pairs a display-only wall. For the full dashboard on a TV, open <b>${esc(String(n.urls[0] || "").replace(/\/display$/, "/"))}</b> there and sign in with your BUCS password.`
      : `<span class="sl-warn">Screens on your network can't reach BUCS yet.</span><span data-net></span>`; if (window.NetPower) window.NetPower.paint();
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
    padButtons();
    const d = await j("/api/screens");
    if (d && d.ok) { data = d; render(); }
    else $("#sl-sub").textContent = d.error || "screens unavailable";
  }

  const displayUrl = (kind, extra) => `/display?kind=${kind}&view=${encodeURIComponent($("#sl-view").value || "dashboard")}${extra || ""}`;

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
    lastWin = w; setTimeout(padButtons, 500);
    say(`Live dashboard opened on ${s.label || "that screen"}: click it and press ⛶ for full screen, or use 🖱 CONTROL WITH TOUCHPAD.`, "ok");
    setTimeout(load, 2500);
  }

  async function startCast() {
    const note = $("#sl-cast-note");
    if (!("PresentationRequest" in window)) { note.innerHTML = "This browser can't cast. Use Chrome or Edge, or use WIRELESS DISPLAY."; return; }
    try {
      const req = new PresentationRequest([displayUrl("cast")]);
      cast = await req.start();
      note.textContent = "Casting…";
      cast.addEventListener("connect", () => { note.textContent = "Casting: the TV shows the live dashboard. Press 🖱 CONTROL WITH TOUCHPAD to use it from this laptop."; padButtons(); setTimeout(load, 2500); });
      cast.addEventListener("terminate", () => { note.textContent = "Casting stopped."; $('[data-sl="cast-stop"]').hidden = true; cast = null; padButtons(); Pad.close(); });
      cast.addEventListener("close", () => { $('[data-sl="cast-stop"]').hidden = true; padButtons(); Pad.close(); });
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
    if (act === "window") { const w = window.open(displayUrl("window"), "_blank", "popup,width=1280,height=720"); if (!w) say("Pop-up blocked: allow pop-ups for this dashboard.", "bad"); else { lastWin = w; setTimeout(padButtons, 500); say("Display window opened: drag it to the other screen and press ⛶, or use 🖱 CONTROL WITH TOUCHPAD.", "ok"); setTimeout(load, 2500); } return; }
    if (act === "pad-cast") return Pad.open("the TV", m => cast && cast.state === "connected" && cast.send(JSON.stringify(m)));
    if (act === "pad-win") return Pad.open("the display window", m => winAlive() && lastWin.postMessage(m, location.origin));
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
    if (e.target.id === "sl-view") { try { localStorage.setItem("screens.view.v2", e.target.value); } catch (x) {} return; }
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
  window.ScreenLink = { pad: Pad, load, setAll: async view => { if (!data) await load(); const out = []; for (const x of (data.displays || []).filter(d => d.online)) out.push(await post(`/api/screens/${encodeURIComponent(x.id)}`, { view })); load(); return out; } };
})();
