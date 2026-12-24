/* DEVICE MESH · v9.2 — everything connected, grouped by what it does, watched live.
   Server: GET /api/mesh (devicemesh.py) every 10 s while visible — IP cameras (snapshots through BUCS),
   smart devices (devices.py), fleet nodes, phone line, LAN discoveries, this PC's hardware, and a live PULSE.
   Browser-linked hardware uses the browser's own device picker (you choose each device):
     Bluetooth LE heart-rate + battery (standard GATT services), Web Serial line monitor (Arduino/ESP/sensors),
     gamepads/joysticks, and this computer's cameras + microphones (preview only on your click).
   Only names + latest readings of browser-linked devices are shared with BUCS (memory only). */
(function () {
  "use strict";
  const mount = document.getElementById("mesh-mount");
  if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const ago = t => { if (!t) return ""; const s = Math.max(0, Date.now() / 1000 - t); return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : `${(s / 3600).toFixed(1)} h ago`; };
  const ICON = { see: "◉", sense: "∿", control: "⏻", compute: "▣", mobile: "☎", network: "⌬", thispc: "⌂" };
  let data = null, camT = 0;
  const linked = new Map();          // browser-linked devices: name → {kind, function, reading, online, stop}
  mount.innerHTML = `
  <div class="bs-card ft-card mx-card" id="mx-card">
    <div class="ft-head">
      <div class="ft-head-txt">
        <div class="ft-kicker">EVERYTHING CONNECTED · GROUPED BY FUNCTION · WATCHED EVERY 15 S</div>
        <div class="bs-title">DEVICE MESH</div>
        <div class="bs-sub" id="mx-sub">scanning…</div>
      </div>
      <div class="ft-actions"><button class="cmd-btn" id="mx-ask" type="button" title="Ask JARVIS what the mesh sees">MESH STATUS</button></div>
    </div>
    <div class="mx-connect" role="toolbar" aria-label="Connect a device">
      <span class="dim-lab">CONNECT</span>
      <button type="button" class="cmd-btn" data-mx="cam">◉ IP CAMERA</button>
      <button type="button" class="cmd-btn" data-mx="onvif">⌕ FIND CAMERAS (ONVIF)</button>
      <button type="button" class="cmd-btn" data-mx="local">▣ THIS PC'S CAMERAS &amp; MICS</button>
      <button type="button" class="cmd-btn" data-mx="ble">ᛒ BLUETOOTH SENSOR</button>
      <button type="button" class="cmd-btn" data-mx="serial">⎍ SERIAL / USB BOARD</button>
      <button type="button" class="cmd-btn" data-mx="pad">✜ GAMEPAD</button>
      <button type="button" class="cmd-btn" data-mx="smart">⏻ SMART DEVICE</button>
      <button type="button" class="cmd-btn" data-mx="node">▣ COMPUTE NODE</button>
    </div>
    <div class="mx-form" id="mx-form" hidden></div>
    <div class="mx-lanes" id="mx-lanes"></div>
    <div class="mx-bottom">
      <div class="mx-wall-wrap"><div class="pv-h">LIVE CAMERA WALL</div><div class="mx-wall" id="mx-wall"><div class="tf-empty">add an IP camera or show this PC's cameras</div></div></div>
      <div class="mx-pulse-wrap"><div class="pv-h">MESH PULSE · TOLD TO THE AGENTS</div><div class="mx-pulse" id="mx-pulse"><div class="tf-empty">quiet: no device has changed state</div></div>
        <div class="pv-h">BROWSER-LINKED</div><div class="mx-linked" id="mx-linked"><div class="tf-empty">nothing linked in this browser</div></div></div>
    </div>
    <div class="ft-note" id="mx-note"></div>
  </div>`;
  const $ = id => document.getElementById(id);
  async function post(path, body) {
    const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
    let j = {}; try { j = await r.json(); } catch (e) { /* empty */ }
    if (!r.ok && !j.error) j.error = "HTTP " + r.status;
    return j;
  }
  function lanes(d) {
    $("mx-lanes").innerHTML = d.groups.map(g => `<div class="mx-lane ${g.total ? "" : "empty"}">
      <div class="mx-lh"><span class="mx-ic">${ICON[g.key] || "◆"}</span><b>${esc(g.label)}</b><em>${g.online}/${g.total}</em></div>
      <div class="mx-ls">${esc(g.sub)}</div>
      ${g.items.slice(0, 8).map(i => `<div class="mx-item ${i.online ? "on" : i.online === false ? "off" : "unk"}" title="${esc(i.kind)}">
        <span class="mx-dot"></span><div><b>${esc(i.name)}</b><small>${esc(i.detail)}</small></div>
        ${i.cam ? `<button type="button" class="mx-x" data-rmcam="${esc(i.cam)}" title="Remove camera" aria-label="Remove ${esc(i.name)}">✕</button>` : ""}
        ${i.onvif ? `<button type="button" class="mx-add" data-onvif="${esc(i.onvif.host)}">ADD</button>` : ""}</div>`).join("")}
      ${g.items.length > 8 ? `<div class="mx-more">+${g.items.length - 8} more</div>` : ""}
      ${g.total ? "" : `<div class="mx-none">nothing here yet</div>`}</div>`).join("");
  }
  function pulse(d) {
    $("mx-pulse").innerHTML = d.pulse.length ? d.pulse.slice(0, 14).map(p => `<div class="mx-p ${esc(p.kind)}"><em>${esc(p.kind.toUpperCase())}</em><span>${esc(p.text)}</span><small>${ago(p.ts)}</small></div>`).join("")
      : `<div class="tf-empty">quiet: no device has changed state since start-up</div>`;
  }
  function wall(d) {
    const host = $("mx-wall");
    const local = host.querySelectorAll("video[data-local]");
    const cams = d.cameras || [];
    if (!cams.length && !local.length) { if (!host.querySelector(".tf-empty")) host.innerHTML = `<div class="tf-empty">add an IP camera or show this PC's cameras</div>`; return; }
    host.querySelector(".tf-empty")?.remove();
    for (const c of cams) {
      if (host.querySelector(`[data-cam="${c.id}"]`)) continue;
      const fig = document.createElement("figure"); fig.dataset.cam = c.id;
      fig.innerHTML = `<img alt="${esc(c.name)} live snapshot"><figcaption>${esc(c.name)} <small>${esc(c.host)}</small>
        <span class="mx-arm"><button type="button" data-arm="${esc(c.id)}"></button><select data-sens="${esc(c.id)}" title="Motion sensitivity (1 = big movement only … 10 = small movement)">${[1,2,3,4,5,6,7,8,9,10].map(n => `<option value="${n}">${n}</option>`).join("")}</select></span></figcaption>`;
      host.prepend(fig);
    }
    for (const c of cams) {                                // keep arm state in sync with the server
      const f = host.querySelector(`[data-cam="${c.id}"]`); if (!f) continue;
      const b = f.querySelector("[data-arm]"), sel = f.querySelector("[data-sens]");
      b.textContent = c.motion.armed ? "● MOTION WATCH ON" : "○ MOTION WATCH"; b.classList.toggle("on", c.motion.armed);
      if (document.activeElement !== sel) sel.value = c.motion.sensitivity;
      f.classList.toggle("armed", c.motion.armed);
    }
    const mo = d.motion || [];
    let strip = $("mx-motion");
    if (!strip) { strip = document.createElement("div"); strip.id = "mx-motion"; strip.className = "mx-motion"; host.after(strip); }
    strip.innerHTML = mo.length ? `<div class="pv-h">MOTION EVENTS · FRAMES SAVED ON THIS PC</div><div class="mx-mo">${mo.slice(0, 10).map(m =>
      `<figure class="${m.away ? "away" : ""}"><img loading="lazy" src="/api/mesh/motion/${encodeURIComponent(m.cam)}/${encodeURIComponent(m.file)}" alt="motion on ${esc(m.camera)}"><figcaption>${esc(m.camera)} · ${Math.round(m.score * 100)}% · ${ago(m.ts)}${m.away ? " · AWAY" : ""}</figcaption></figure>`).join("")}</div>` : "";
    host.querySelectorAll("figure[data-cam]").forEach(f => { if (!cams.some(c => c.id === f.dataset.cam)) f.remove(); });
  }
  function refreshSnaps() {
    if (document.hidden) return;
    $("mx-wall").querySelectorAll("figure[data-cam] img").forEach(img => {
      const id = img.parentElement.dataset.cam;
      const n = new Image();
      n.onload = () => { img.src = n.src; img.parentElement.classList.remove("down"); };
      n.onerror = () => img.parentElement.classList.add("down");
      n.src = `/api/mesh/camera/${encodeURIComponent(id)}/snapshot?t=${Date.now()}`;
    });
  }
  async function load() {
    try {
      const d = await (await fetch("/api/mesh", { cache: "no-store" })).json(); data = d;
      const t = d.totals;
      $("mx-sub").textContent = `${t.devices} connected things · ${t.online} online${t.offline ? ` · ${t.offline} OFFLINE` : ""} · ${t.functions} of 7 functions covered`;
      $("mx-note").textContent = d.browser_note;
      lanes(d); pulse(d); wall(d);
    } catch (e) { $("mx-sub").textContent = "mesh unavailable · " + e.message; }
  }
  // ── browser-linked devices ──
  function report() {
    renderLinked();
    post("/api/mesh/browser", { items: [...linked.entries()].map(([name, v]) => ({ name, kind: v.kind, function: v.function, reading: v.reading, online: v.online })) }).catch(() => {});
  }
  let repT = 0;
  const reportSoon = () => { clearTimeout(repT); repT = setTimeout(report, 1500); };
  function renderLinked() {
    $("mx-linked").innerHTML = linked.size ? [...linked.entries()].map(([n, v]) => `<div class="mx-item ${v.online ? "on" : "off"}"><span class="mx-dot"></span><div><b>${esc(n)}</b><small>${esc(v.kind)} · ${esc(v.reading || "connected")}</small></div>
      <button type="button" class="mx-x" data-unlink="${esc(n)}" aria-label="Disconnect ${esc(n)}">✕</button></div>`).join("") : `<div class="tf-empty">nothing linked in this browser</div>`;
  }
  function form(html) { const f = $("mx-form"); f.innerHTML = html + `<div class="mx-msg" id="mx-msg"></div>`; f.hidden = false; f.querySelector("input")?.focus(); }
  const msg = (t, bad) => { const m = $("mx-msg"); if (m) { m.textContent = t; m.classList.toggle("bad", !!bad); } };
  async function bluetooth() {
    if (!navigator.bluetooth) { form(`<p>This browser has no Web Bluetooth. Use Chrome or Edge on a desktop or Android.</p>`); return; }
    try {
      const dev = await navigator.bluetooth.requestDevice({ filters: [{ services: ["heart_rate"] }, { services: ["battery_service"] }, { services: ["environmental_sensing"] }],
        optionalServices: ["battery_service", "heart_rate", "environmental_sensing", "device_information"] });
      const name = dev.name || "Bluetooth device";
      const entry = { kind: "Bluetooth LE", function: "sense", reading: "connecting…", online: true };
      linked.set(name, entry); report();
      const gatt = await dev.gatt.connect();
      dev.addEventListener("gattserverdisconnected", () => { entry.online = false; entry.reading = "disconnected"; report(); });
      const parts = {};
      const show = () => { entry.reading = Object.values(parts).join(" · ") || "connected"; renderLinked(); reportSoon(); };
      try {
        const hr = await (await gatt.getPrimaryService("heart_rate")).getCharacteristic("heart_rate_measurement");
        hr.addEventListener("characteristicvaluechanged", e => { const v = e.target.value; const f = v.getUint8(0); parts.hr = `♥ ${f & 1 ? v.getUint16(1, true) : v.getUint8(1)} bpm`; show(); });
        await hr.startNotifications();
      } catch (e) { /* no heart-rate service */ }
      try {
        const bat = await (await gatt.getPrimaryService("battery_service")).getCharacteristic("battery_level");
        parts.bat = `🔋 ${(await bat.readValue()).getUint8(0)}%`; show();
        bat.addEventListener("characteristicvaluechanged", e => { parts.bat = `🔋 ${e.target.value.getUint8(0)}%`; show(); });
        await bat.startNotifications().catch(() => {});
      } catch (e) { /* no battery service */ }
      try {
        const es = await gatt.getPrimaryService("environmental_sensing");
        const t = await es.getCharacteristic("temperature");
        const read = async () => { parts.t = `🌡 ${((await t.readValue()).getInt16(0, true) / 100).toFixed(1)}°C`; show(); };
        await read(); entry.stop = setInterval(() => read().catch(() => {}), 10000);
      } catch (e) { /* no environmental sensing */ }
      show();
    } catch (e) { if (e.name !== "NotFoundError") form(`<p class="bad">Bluetooth: ${esc(e.message)}</p>`); }
  }
  async function serial() {
    if (!navigator.serial) { form(`<p>This browser has no Web Serial. Use Chrome or Edge on a desktop.</p>`); return; }
    try {
      const port = await navigator.serial.requestPort();
      const baud = +(prompt("Baud rate for this board?", "115200") || 115200);
      await port.open({ baudRate: baud });
      const info = port.getInfo ? port.getInfo() : {};
      const name = `Serial ${info.usbVendorId ? "VID " + info.usbVendorId.toString(16) + ":" + (info.usbProductId || 0).toString(16) : "port"} @${baud}`;
      const entry = { kind: "USB serial", function: "sense", reading: "waiting for a line…", online: true };
      linked.set(name, entry); report();
      const dec = new TextDecoderStream(); port.readable.pipeTo(dec.writable).catch(() => {});
      const reader = dec.readable.getReader(); let buf = "";
      entry.stop = () => { reader.cancel().catch(() => {}); port.close().catch(() => {}); };
      (async () => {
        try {
          while (true) {
            const { value, done } = await reader.read(); if (done) break;
            buf += value; const lines = buf.split(/\r?\n/); buf = lines.pop();
            if (lines.length) { entry.reading = lines[lines.length - 1].slice(0, 80); renderLinked(); reportSoon(); }
          }
        } catch (e) { /* closed */ }
        entry.online = false; entry.reading = "port closed"; report();
      })();
    } catch (e) { if (e.name !== "NotFoundError") form(`<p class="bad">Serial: ${esc(e.message)}</p>`); }
  }
  function gamepads() {
    const pads = [...(navigator.getGamepads ? navigator.getGamepads() : [])].filter(Boolean);
    if (!pads.length) { form(`<p>Connect a gamepad or joystick and press any button on it. The browser only reveals it after a button press.</p>`); }
    for (const p of pads) linked.set(p.id.slice(0, 50), { kind: "gamepad / HID", function: "control", reading: `${p.buttons.length} buttons · ${p.axes.length} axes`, online: p.connected });
    report();
  }
  addEventListener("gamepadconnected", e => { linked.set(e.gamepad.id.slice(0, 50), { kind: "gamepad / HID", function: "control", reading: `${e.gamepad.buttons.length} buttons · ${e.gamepad.axes.length} axes`, online: true }); report(); });
  addEventListener("gamepaddisconnected", e => { const v = linked.get(e.gamepad.id.slice(0, 50)); if (v) { v.online = false; v.reading = "disconnected"; report(); } });
  async function localDevices() {
    if (!navigator.mediaDevices) { form(`<p>This browser can't list cameras or microphones.</p>`); return; }
    let list = await navigator.mediaDevices.enumerateDevices();
    const named = list.some(d => d.label);
    form(`<p>${many(list.filter(d => d.kind === "videoinput").length, "camera")} and ${many(list.filter(d => d.kind === "audioinput").length, "microphone")} on this computer.${named ? "" : " Names appear after you allow camera access once."}</p>
      <div class="mx-row-btns"><button type="button" class="cmd-btn cx-on" data-mx="localgo">SHOW CAMERAS ON THE WALL</button></div>`);
    for (const d of list) if (d.label) linked.set(d.label.slice(0, 50), { kind: d.kind === "videoinput" ? "camera" : d.kind === "audioinput" ? "microphone" : "audio output", function: d.kind === "videoinput" ? "see" : "sense", reading: "available", online: true });
    report();
  }
  async function localGo() {
    try {
      const probe = await navigator.mediaDevices.getUserMedia({ video: true });
      probe.getTracks().forEach(t => t.stop());
      const cams = (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === "videoinput");
      const host = $("mx-wall"); host.querySelector(".tf-empty")?.remove();
      for (const c of cams.slice(0, 4)) {
        if (host.querySelector(`video[data-local="${CSS.escape(c.deviceId)}"]`)) continue;
        const s = await navigator.mediaDevices.getUserMedia({ video: { deviceId: { exact: c.deviceId } } }).catch(() => null);
        if (!s) continue;
        const fig = document.createElement("figure"); fig.className = "local";
        fig.innerHTML = `<video data-local="${esc(c.deviceId)}" autoplay muted playsinline></video><figcaption>${esc(c.label || "camera")} <small>this PC · live <button type="button" data-stopcam>STOP</button></small></figcaption>`;
        fig.querySelector("video").srcObject = s; host.prepend(fig);
        linked.set((c.label || "camera").slice(0, 50), { kind: "camera", function: "see", reading: "live on the wall", online: true });
      }
      $("mx-form").hidden = true; report();
    } catch (e) { msg("camera access was not allowed: " + e.message, true); }
  }
  mount.addEventListener("click", async e => {
    const b = e.target.closest("[data-mx]");
    if (b) {
      const k = b.dataset.mx;
      if (k === "cam") form(`<p>Paste the camera's <b>snapshot</b> (JPEG) or <b>MJPEG</b> URL from its manual or web page, e.g. <code>http://192.168.1.64/ISAPI/Streaming/channels/101/picture</code>. Cameras must be on your own network. The password stays in BUCS on this PC.</p>
          <input id="mx-cn" placeholder="name, e.g. Front door" maxlength="40"><input id="mx-cu" placeholder="http://192.168.x.x/…">
          <div class="mx-2"><input id="mx-cus" placeholder="username (optional)" autocomplete="off"><input id="mx-cpw" type="password" placeholder="password (optional)" autocomplete="off"></div>
          <label class="mx-chk"><input type="checkbox" id="mx-mj"> it's an MJPEG stream</label>
          <div class="mx-row-btns"><button type="button" class="cmd-btn cx-on" data-mx="camgo">CONNECT CAMERA</button></div>`);
      else if (k === "camgo") {
        b.disabled = true; msg("fetching a frame…");
        const r = await post("/api/mesh/camera", { name: $("mx-cn").value, url: $("mx-cu").value, user: $("mx-cus").value, password: $("mx-cpw").value, kind: $("mx-mj").checked ? "mjpeg" : "snapshot" });
        b.disabled = false;
        if (r.ok) { $("mx-form").hidden = true; await load(); refreshSnaps(); } else msg(r.error, true);
      } else if (k === "onvif") {
        form(`<p>Searching your network for ONVIF cameras (3 s)…</p>`);
        const r = await post("/api/mesh/discover");
        msg(r.error ? r.error : r.items && r.items.length ? `${many(r.items.length, "camera")} found; they appear under NETWORK with an ADD button.` : "No ONVIF camera answered. Many consumer cameras need ONVIF switched on in their app.", !!r.error);
        await load();
      } else if (k === "local") localDevices();
      else if (k === "localgo") localGo();
      else if (k === "ble") bluetooth();
      else if (k === "serial") serial();
      else if (k === "pad") gamepads();
      else if (k === "smart") document.getElementById("devices-mount")?.scrollIntoView({ behavior: "smooth", block: "start" });
      else if (k === "node") (document.querySelector(".fleet-panel, #fleet-panel, [id*='fleet']") || document.getElementById("devices-mount"))?.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    const rc = e.target.closest("[data-rmcam]");
    if (rc) { if (!confirm("Remove this camera from BUCS? Its stored login is deleted.")) return; await post(`/api/mesh/camera/${encodeURIComponent(rc.dataset.rmcam)}/remove`); load(); return; }
    const ov = e.target.closest("[data-onvif]");
    if (ov) { const i = data.onvif.items.find(x => x.host === ov.dataset.onvif) || {};
      form(`<p><b>${esc(i.name || ov.dataset.onvif)}</b> ${esc(i.hardware || "")} · ${esc(ov.dataset.onvif)}<br>Enter the camera's login. BUCS asks the camera for its own snapshot address over ONVIF (signed digest: the password is never sent in plain text).</p>
        <input id="mx-on" placeholder="name" maxlength="40" value="${esc(i.name || "")}">
        <div class="mx-2"><input id="mx-ou" placeholder="username" autocomplete="off"><input id="mx-op" type="password" placeholder="password" autocomplete="off"></div>
        <div class="mx-row-btns"><button type="button" class="cmd-btn cx-on" data-onvifgo="${esc(ov.dataset.onvif)}">CONNECT CAMERA</button></div>`); return; }
    const og = e.target.closest("[data-onvifgo]");
    if (og) { og.disabled = true; msg("asking the camera for its snapshot address…");
      const r = await post("/api/mesh/onvif/add", { host: og.dataset.onvifgo, name: $("mx-on").value, user: $("mx-ou").value, password: $("mx-op").value });
      og.disabled = false;
      if (r.ok) { $("mx-form").hidden = true; await load(); refreshSnaps(); } else msg(r.error, true); return; }
    const ul = e.target.closest("[data-unlink]");
    if (ul) { const v = linked.get(ul.dataset.unlink); if (v && v.stop) { typeof v.stop === "function" ? v.stop() : clearInterval(v.stop); } linked.delete(ul.dataset.unlink); report(); return; }
    const arm = e.target.closest("[data-arm]");
    if (arm) { const c = data.cameras.find(x => x.id === arm.dataset.arm); if (!c) return;
      await post(`/api/mesh/camera/${encodeURIComponent(c.id)}/motion`, { armed: !c.motion.armed, sensitivity: c.motion.sensitivity }); load(); return; }
    const sc = e.target.closest("[data-stopcam]");
    if (sc) { const f = sc.closest("figure"); const v = f.querySelector("video"); v.srcObject && v.srcObject.getTracks().forEach(t => t.stop()); f.remove(); }
  });
  mount.addEventListener("change", async e => {
    const sel = e.target.closest("[data-sens]"); if (!sel) return;
    const c = data.cameras.find(x => x.id === sel.dataset.sens); if (!c) return;
    await post(`/api/mesh/camera/${encodeURIComponent(c.id)}/motion`, { armed: c.motion.armed, sensitivity: +sel.value }); load();
  });
  $("mx-ask").addEventListener("click", () => {
    const inp = document.getElementById("ask-input"); if (!inp) return;
    inp.value = "What does the device mesh see right now? Anything offline or changed?";
    inp.dispatchEvent(new Event("input", { bubbles: true }));
    document.getElementById("ask-form")?.scrollIntoView({ behavior: "smooth", block: "center" }); inp.focus();
  });
  let vis = false;
  if ("IntersectionObserver" in window) new IntersectionObserver(es => { vis = es[0].isIntersecting; if (vis) { load(); refreshSnaps(); } }, { rootMargin: "200px" }).observe(mount);
  else vis = true;
  setInterval(() => { if (vis && !document.hidden) load(); }, 10000);
  camT = setInterval(() => { if (vis) refreshSnaps(); }, 3000);
  load();
  window.DeviceMesh = { reload: load };
})();
