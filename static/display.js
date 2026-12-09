/* SCREEN LINK · display page (v9.8). Runs on a second monitor, a cast session or a TV browser.
   Local screens (this PC) register directly; a TV shows a 6-letter code that the owner approves
   on the dashboard, after which it holds a display-only pass. Every 3 s it reads its feed
   (/api/screens/display/feed) and renders the view chosen on the dashboard. Read-only: it never
   sends commands. Nothing here is simulated: missing data is shown as missing. */
(function () {
  "use strict";
  const root = document.getElementById("dp-root");
  const qs = new URLSearchParams(location.search);
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const j = async (url, opt) => { const r = await fetch(url, Object.assign({ credentials: "same-origin" }, opt)); let d = {}; try { d = await r.json(); } catch (e) {} d._status = r.status; return d; };
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let id = null, code = null, feed = null, view = null, pollT = 0, failures = 0, raf = 0;

  const boot = msg => { root.innerHTML = `<div class="dp-boot"><div class="dp-logo">BUCS · SCREEN LINK</div><div class="dp-boot-msg">${msg}</div></div>`; };

  async function start() {
    // a TV that was paired before: its pass (cookie) is enough
    if (!qs.get("kind")) {
      const f = await j("/api/screens/display/feed");
      if (f.ok) { id = f.id; return run(f); }
    }
    const h = await j("/api/screens/display/hello", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind: qs.get("kind") || "", name: qs.get("name") || "", screen: qs.get("screen") || "" }) });
    if (!h.ok) return boot(esc(h.error || "cannot reach BUCS"));
    if (h.paired) {
      id = h.id;
      const want = qs.get("view");
      if (want) await j(`/api/screens/${encodeURIComponent(id)}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ view: want }) });
      return run();
    }
    code = h.code;
    showCode();
    waitForApproval();
  }

  function showCode() {
    root.innerHTML = `<div class="dp-pair">
      <div class="dp-logo">BUCS · SCREEN LINK</div>
      <div class="dp-pair-lab">On the BUCS dashboard open <b>SCREEN LINK</b> → <b>SMART TV / ANY BROWSER</b> and enter</div>
      <div class="dp-code" aria-label="pairing code">${esc(code).split("").map(c => `<span>${c}</span>`).join("")}</div>
      <div class="dp-pair-sub">This screen will only be able to show what you send to it. The code expires in 10 minutes.</div>
    </div>`;
  }

  async function waitForApproval() {
    const p = await j(`/api/screens/display/poll?code=${encodeURIComponent(code)}`);
    if (p.paired) { id = p.id; return run(); }
    if (!p.ok) { boot(esc(p.error || "pairing failed")); setTimeout(() => location.reload(), 4000); return; }
    setTimeout(waitForApproval, 2000);
  }

  async function run(first) {
    if (first) render(first);
    clearInterval(pollT);
    const tick = async () => {
      const f = await j(`/api/screens/display/feed${id ? `?id=${encodeURIComponent(id)}` : ""}`);
      if (f.ok) { failures = 0; render(f); }
      else if (f.repair || f._status === 403) { clearInterval(pollT); boot("This screen was disconnected from BUCS."); setTimeout(() => location.replace("/display"), 5000); }
      else if (++failures >= 3) setStatus("link lost · retrying");
    };
    await tick();
    pollT = setInterval(tick, 3000);
    wake();
  }

  function setStatus(t) { const s = document.getElementById("dp-status"); if (s) s.textContent = t; }

  // ── rendering ──
  const fmt = (v, d = 0) => (typeof v === "number" && isFinite(v) ? v.toFixed(d) : "—");
  const kb = v => (typeof v !== "number" ? "—" : v >= 1024 ? `${(v / 1024).toFixed(1)} MB/s` : `${Math.round(v)} KB/s`);
  const SEV = { critical: "#ff3b5c", high: "#ff8c42", medium: "#ffd84d", low: "#4dd2ff", info: "#8fb3c4" };
  const hist = { cpu: [], mem: [], down: [], up: [] };

  function frame(title, body) {
    return `<div class="dp-frame">
      <header class="dp-top"><div class="dp-brand">BUCS <span>${esc(title)}</span></div>
        <div class="dp-clock"><b id="dp-time"></b><small id="dp-date"></small></div>
        <div class="dp-status" id="dp-status">● LIVE</div></header>
      <main class="dp-main">${body}</main>
      <footer class="dp-foot" id="dp-foot"></footer></div>`;
  }

  function gauge(label, v, sub) {
    const p = Math.max(0, Math.min(100, +v || 0)), c = p > 85 ? "#ff3b5c" : p > 65 ? "#ffd84d" : "var(--dp-accent)";
    return `<div class="dp-gauge"><svg viewBox="0 0 120 120" aria-hidden="true"><circle cx="60" cy="60" r="50" class="g-bg"/>
      <circle cx="60" cy="60" r="50" class="g-fg" style="stroke:${c};stroke-dasharray:${(p * 3.1416).toFixed(1)} 400"/></svg>
      <b>${typeof v === "number" ? Math.round(v) + "%" : "—"}</b><span>${esc(label)}</span>${sub ? `<em>${esc(sub)}</em>` : ""}</div>`;
  }

  function spark(arr, color) {
    if (arr.length < 2) return `<svg class="dp-spark" viewBox="0 0 100 30"></svg>`;
    const mx = Math.max(1, ...arr), pts = arr.map((v, i) => `${(i / (arr.length - 1) * 100).toFixed(1)},${(29 - v / mx * 27).toFixed(1)}`).join(" ");
    return `<svg class="dp-spark" viewBox="0 0 100 30" preserveAspectRatio="none"><polyline points="${pts}" style="stroke:${color}"/></svg>`;
  }

  function weatherBox(w) {
    if (!w || w.temp_c == null) return `<div class="dp-card dp-wx"><span class="dp-h">WEATHER</span><div class="dp-empty">no reading yet</div></div>`;
    return `<div class="dp-card dp-wx"><span class="dp-h">WEATHER · ${esc(w.city || "")}</span>
      <div class="dp-wx-main"><i>${esc(w.glyph || "")}</i><b>${fmt(w.temp_c)}°C</b></div>
      <div class="dp-wx-sub">${esc(w.label || "")} · feels ${fmt(w.feels_c)}° · humidity ${fmt(w.humidity)}% · wind ${fmt(w.wind_kmh)} km/h${w.stale ? " · last reading" : ""}</div></div>`;
  }

  function alertsBox(t, n) {
    if (!t) return `<div class="dp-card"><span class="dp-h">ALERTS</span><div class="dp-empty">threat monitor not running</div></div>`;
    const ev = (t.events || []).slice(0, n);
    return `<div class="dp-card dp-alerts"><span class="dp-h">ALERTS · RISK <b class="lv-${esc(t.level)}">${fmt(t.risk)} ${esc((t.level || "").toUpperCase())}</b></span>
      ${ev.length ? ev.map(e => `<div class="dp-ev"><i style="background:${SEV[e.severity] || "#8fb3c4"}"></i><span>${esc(e.title)}</span><small>${esc(e.severity)} · ${esc(e.stage || "")}</small></div>`).join("")
        : `<div class="dp-empty">no incidents · all clear</div>`}</div>`;
  }

  function agentsBox(a, big) {
    if (!a || !a.length) return `<div class="dp-card"><span class="dp-h">AGENTS</span><div class="dp-empty">no agents reported</div></div>`;
    return `<div class="dp-card dp-agents ${big ? "big" : ""}"><span class="dp-h">AGENTS · ${a.filter(x => x.status && x.status !== "offline").length} ON STATION</span>
      <div class="dp-ag-grid">${a.map(x => `<div class="dp-ag ${esc(x.status)}"><i style="background:${esc(x.color || "#00d9ff")}"></i><b>${esc(x.codename || x.name)}</b>
        <small>${esc(x.status || "—")}</small>${big ? `<em>${esc(x.last_activity || x.role || "")}</em>` : ""}</div>`).join("")}</div></div>`;
  }

  function newsBox(n, count) {
    if (!n || !n.length) return `<div class="dp-card"><span class="dp-h">HEADLINES</span><div class="dp-empty">no headlines yet</div></div>`;
    return `<div class="dp-card dp-news"><span class="dp-h">HEADLINES</span>${n.slice(0, count).map(x => `<div class="dp-nw"><span>${esc(x.title)}</span><small>${esc(x.source)}</small></div>`).join("")}</div>`;
  }

  function vitalsBox(v, big) {
    return `<div class="dp-card dp-vitals ${big ? "big" : ""}"><span class="dp-h">SYSTEM VITALS</span>
      <div class="dp-gauges">${gauge("CPU", v.cpu)}${gauge("MEMORY", v.mem)}${gauge("DISK", v.disk)}</div>
      <div class="dp-net"><div><span>DOWN</span><b>${kb(v.net_down)}</b>${spark(hist.down, "#39ff9f")}</div>
        <div><span>UP</span><b>${kb(v.net_up)}</b>${spark(hist.up, "#4dd2ff")}</div></div>
      ${big ? `<div class="dp-net"><div><span>CPU · 5 MIN</span>${spark(hist.cpu, "#00d9ff")}</div><div><span>MEMORY · 5 MIN</span>${spark(hist.mem, "#c084fc")}</div></div>` : ""}</div>`;
  }

  function render(f) {
    feed = f;
    const v = f.vitals || {};
    if (typeof v.cpu === "number") {
      [["cpu", v.cpu], ["mem", v.mem], ["down", v.net_down], ["up", v.net_up]].forEach(([k, x]) => { hist[k].push(+x || 0); if (hist[k].length > 100) hist[k].shift(); });
    }
    if (f.view === "dashboard") {
      if (view !== "dashboard") { view = "dashboard"; root.innerHTML = `<iframe class="dp-iframe" src="/?screen=1" title="BUCS dashboard" allow="fullscreen; camera; microphone; geolocation; clipboard-read; clipboard-write; screen-wake-lock; window-management"></iframe>`; }
      overlays(f); return;
    }
    const title = { command: "COMMAND CENTRE", radar: "SURROUNDINGS RADAR", alerts: "ALERTS BOARD", vitals: "SYSTEM VITALS", agents: "AGENT STATUS", news: "HEADLINES" }[f.view] || "DISPLAY";
    let body = "";
    if (f.view === "command") body = `<div class="dp-grid cmd">${weatherBox(f.weather)}${vitalsBox(v)}${alertsBox(f.threats, 6)}${agentsBox(f.agents)}${newsBox(f.news, 6)}</div>`;
    else if (f.view === "alerts") body = `<div class="dp-grid one">${alertsBox(f.threats, 10)}</div>`;
    else if (f.view === "vitals") body = `<div class="dp-grid one">${vitalsBox(v, true)}</div>`;
    else if (f.view === "agents") body = `<div class="dp-grid one">${agentsBox(f.agents, true)}</div>`;
    else if (f.view === "news") body = `<div class="dp-grid one">${newsBox(f.news, 12)}</div>`;
    else if (f.view === "radar") body = `<div class="dp-radar"><canvas id="dp-rcv" aria-label="Radar of live aircraft"></canvas><div class="dp-rside" id="dp-rside"></div></div>`;
    if (view !== f.view || f.view !== "radar") {
      root.innerHTML = frame(title, body);
      view = f.view;
    }
    if (f.view === "radar") radar(f.radar || {});
    else cancelAnimationFrame(raf);
    const foot = document.getElementById("dp-foot");
    if (foot) foot.textContent = `${f.name} · view chosen on the BUCS dashboard · updated ${new Date(f.t * 1000).toLocaleTimeString()}`;
    clock();
    overlays(f);
  }

  function overlays(f) {
    const m = document.getElementById("dp-msg");
    m.hidden = !f.message; if (f.message) m.textContent = f.message;
    const idn = document.getElementById("dp-ident");
    idn.hidden = !f.identify; if (f.identify) idn.textContent = f.name;
  }

  // ── radar view (data: the dashboard's radar feed; nothing invented) ──
  let rdata = null, sweep = 0, lastT = 0;
  function radar(r) {
    rdata = r;
    const side = document.getElementById("dp-rside");
    const rows = (r.aircraft || []).filter(a => !a.ground);
    if (side) {
      const s = r.summary || {};
      side.innerHTML = `<div class="dp-card"><span class="dp-h">AROUND ${esc((r.centre || {}).label || (r.centre || {}).city || "THIS LOCATION")}</span>
        <div class="dp-rstats"><div><b>${s.aircraft ?? rows.length}</b><span>AIRCRAFT</span></div><div><b>${s.inbound ?? "—"}</b><span>INBOUND</span></div>
        <div><b>${r.range_km || 150}</b><span>KM RANGE</span></div></div>
        ${r.status && r.status !== "ok" ? `<div class="dp-empty">radar source: ${esc(r.status)}</div>` : ""}
        ${rows.slice(0, 9).map(a => `<div class="dp-ev"><i style="background:${a.emergency ? "#ff3b5c" : a.inbound ? "#ffd84d" : "#39ff9f"}"></i>
          <span>${esc(a.label)} ${a.type ? `<small>${esc(a.type)}</small>` : ""}</span><small>${fmt(a.km, 0)} km ${esc(a.dir || "")} · ${typeof a.alt_ft === "number" ? Math.round(a.alt_ft).toLocaleString() + " ft" : "—"}</small></div>`).join("")}</div>`;
    }
    if (!raf) raf = requestAnimationFrame(drawRadar);
  }
  function drawRadar(t) {
    raf = 0;
    const cv = document.getElementById("dp-rcv");
    if (!cv || !rdata) return;
    const box = cv.getBoundingClientRect(), dpr = Math.min(2, devicePixelRatio || 1), S = Math.min(box.width, box.height);
    if (cv.width !== Math.round(S * dpr)) { cv.width = cv.height = Math.round(S * dpr); }
    const g = cv.getContext("2d"), R = S / 2 - 10;
    g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, S, S);
    const cx = S / 2, cy = S / 2, rng = rdata.range_km || 150;
    g.strokeStyle = "rgba(0,217,255,.25)"; g.lineWidth = 1; g.fillStyle = "rgba(143,212,239,.7)"; g.font = "11px monospace";
    for (let i = 1; i <= 4; i++) { g.beginPath(); g.arc(cx, cy, R * i / 4, 0, 7); g.stroke(); g.fillText(`${Math.round(rng * i / 4)} km`, cx + 4, cy - R * i / 4 + 12); }
    g.beginPath(); g.moveTo(cx - R, cy); g.lineTo(cx + R, cy); g.moveTo(cx, cy - R); g.lineTo(cx, cy + R); g.stroke();
    ["N", "E", "S", "W"].forEach((c, i) => { const a = i * Math.PI / 2; g.fillText(c, cx + Math.sin(a) * (R - 12) - 4, cy - Math.cos(a) * (R - 12) + 4); });
    if (!reduce) { const dt = lastT ? t - lastT : 16; sweep = (sweep + dt * 0.0012) % (Math.PI * 2); }
    lastT = t;
    const grd = g.createConicGradient ? g.createConicGradient(sweep - Math.PI / 2, cx, cy) : null;
    if (grd) { grd.addColorStop(0, "rgba(0,217,255,.28)"); grd.addColorStop(0.08, "rgba(0,217,255,0)"); grd.addColorStop(1, "rgba(0,217,255,0)");
      g.save(); g.scale(-1, 1); g.translate(-S, 0); g.fillStyle = grd; g.beginPath(); g.arc(S - cx, cy, R, 0, 7); g.fill(); g.restore(); }
    for (const a of rdata.aircraft || []) {
      if (a.ground || typeof a.km !== "number" || a.km > rng) continue;
      const ang = (a.brg || 0) * Math.PI / 180, rr = a.km / rng * R, x = cx + Math.sin(ang) * rr, y = cy - Math.cos(ang) * rr;
      const col = a.emergency ? "#ff3b5c" : a.inbound ? "#ffd84d" : "#39ff9f";
      g.fillStyle = col; g.shadowColor = col; g.shadowBlur = 10; g.beginPath(); g.arc(x, y, 4, 0, 7); g.fill(); g.shadowBlur = 0;
      if (typeof a.track === "number") { const h = a.track * Math.PI / 180; g.strokeStyle = col; g.beginPath(); g.moveTo(x, y); g.lineTo(x + Math.sin(h) * 16, y - Math.cos(h) * 16); g.stroke(); }
      g.fillStyle = "rgba(216,243,255,.85)"; g.fillText(a.label || "", x + 7, y - 6);
    }
    g.fillStyle = "#00d9ff"; g.beginPath(); g.arc(cx, cy, 3, 0, 7); g.fill();
    if (!document.hidden && view === "radar") raf = requestAnimationFrame(drawRadar);
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden && view === "radar" && !raf) raf = requestAnimationFrame(drawRadar); });

  function clock() {
    const n = new Date(), t = document.getElementById("dp-time"), d = document.getElementById("dp-date");
    if (t) t.textContent = n.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    if (d) d.textContent = n.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" });
  }
  setInterval(clock, 1000);

  // keep a TV awake and the screen clean
  let wl = null;
  async function wake() { try { if ("wakeLock" in navigator && !wl) { wl = await navigator.wakeLock.request("screen"); wl.addEventListener("release", () => { wl = null; }); } } catch (e) {} }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) wake(); });
  const fsb = document.getElementById("dp-fs");
  const goFs = () => { (document.documentElement.requestFullscreen ? document.documentElement.requestFullscreen() : Promise.reject()).catch(() => {}); };
  fsb.addEventListener("click", goFs);
  addEventListener("keydown", e => { if (e.key === "f" || e.key === "F") goFs(); });
  document.addEventListener("fullscreenchange", () => { fsb.hidden = !!document.fullscreenElement; });
  let idleT = 0;
  addEventListener("mousemove", () => { document.body.classList.remove("dp-idle"); clearTimeout(idleT); idleT = setTimeout(() => document.body.classList.add("dp-idle"), 3000); });

  start();
})();
