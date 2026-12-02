/* SITUATIONAL AWARENESS RADAR · v9.6 — what is around this dashboard's location, live.
   Data: GET /api/radar (radar.py) every 15 s while the panel is on screen: live ADS-B aircraft
   (adsb.lol), Disaster Response events in range, your watch zones. The centre is the same location
   the Disaster panel uses; this browser's location (if you allowed it) is sent only to this BUCS
   server, which rounds it to 0.1° before querying adsb.lol. Nothing is simulated. */
(function () {
  "use strict";
  const mount = document.getElementById("radar-mount");
  if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safe = u => (typeof u === "string" && /^https?:\/\/[^\s"'<>]+$/.test(u) ? u : null);
  const ago = t => { if (!t) return "—"; const s = Math.max(0, Date.now() / 1000 - t); return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : `${(s / 3600).toFixed(1)} h ago`; };
  const ft = v => (typeof v === "number" ? `${Math.round(v).toLocaleString()} ft` : v === null ? "ground" : "—");
  const SEV_C = ["#4dd2ff", "#ffd84d", "#ff8c42", "#ff3b5c"];
  let range = (() => { try { return +localStorage.getItem("radar.range") || 150; } catch (e) { return 150; } })();
  let data = null, visible = false, pollT = 0, sel = null, filter = "all";

  mount.innerHTML = `
  <div class="bs-card ft-card rd-card">
    <div class="ft-head">
      <div class="ft-head-txt">
        <div class="ft-kicker">SITUATIONAL AWARENESS · LIVE · AROUND THIS DASHBOARD</div>
        <div class="bs-title">SURROUNDINGS RADAR</div>
        <div class="bs-sub" id="rd-sub">acquiring position…</div>
      </div>
      <div class="ft-actions"><button class="cmd-btn" id="rd-ask" type="button" title="Ask JARVIS what is around you">WHAT'S AROUND ME</button></div>
    </div>
    <div class="rd-stats" id="rd-stats"></div>
    <div class="rd-main">
      <div class="rd-scope-col">
        <div class="rd-scope"><canvas id="rd-canvas" aria-label="Radar display of live aircraft and hazards around the dashboard location"></canvas>
          <div class="rd-tip" id="rd-tip" hidden></div></div>
        <div class="dim-bar rd-ranges"><span class="dim-lab">RANGE</span>
          ${[25, 50, 100, 150, 250, 400].map(r => `<button type="button" data-rr="${r}">${r} KM</button>`).join("")}</div>
        <div class="rd-legend"><span><i class="lg-air"></i>aircraft</span><span><i class="lg-in"></i>heading toward you</span>
          <span><i class="lg-mil"></i>military</span><span><i class="lg-ev"></i>hazard event</span><span><i class="lg-zone"></i>your watch zone</span></div>
      </div>
      <div class="rd-side">
        <div class="rd-alerts" id="rd-alerts"></div>
        <div class="dim-bar rd-filter"><span class="dim-lab">SHOW</span>
          <button type="button" data-rf="all" class="on">ALL</button><button type="button" data-rf="aircraft">AIRCRAFT</button>
          <button type="button" data-rf="inbound">INBOUND</button><button type="button" data-rf="event">HAZARDS</button></div>
        <div class="rd-list" id="rd-list"><div class="rd-empty">waiting for the first sweep…</div></div>
      </div>
    </div>
    <div class="rd-src" id="rd-src"></div>
  </div>`;

  const cv = mount.querySelector("#rd-canvas"), ctx = cv.getContext("2d");
  const tip = mount.querySelector("#rd-tip");
  let W = 0, H = 0, R = 0, dpr = 1, sweep = 0, lastT = 0, raf = 0;
  const lit = new Map();                       // contact id -> time the sweep last passed it

  function size() {
    const box = cv.parentElement.getBoundingClientRect();
    dpr = Math.min(2, window.devicePixelRatio || 1);
    W = Math.max(200, box.width); H = W;
    cv.width = W * dpr; cv.height = H * dpr; cv.style.height = H + "px";
    R = W / 2 - 14;
  }
  const contacts = () => {
    if (!data || data.status !== "ok") return [];
    const a = (data.aircraft.rows || []).map(c => ({ ...c, kid: "a:" + c.id }));
    const e = (data.events || []).map(c => ({ ...c, kid: "e:" + c.id }));
    const z = (data.zones || []).map(c => ({ ...c, kid: "z:" + c.id }));
    return [...z, ...e, ...a];
  };
  const pos = c => { const r = Math.min(1, c.km / data.range_km) * R, t = (c.brg - 90) * Math.PI / 180; return [W / 2 + r * Math.cos(t), H / 2 + r * Math.sin(t)]; };

  function draw(t) {
    const dt = lastT ? Math.min(0.1, (t - lastT) / 1000) : 0; lastT = t;
    sweep = (sweep + dt * 90) % 360;                         // one turn every 4 s
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    const cx = W / 2, cy = H / 2;
    const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, R);
    g.addColorStop(0, "rgba(0,60,80,.55)"); g.addColorStop(1, "rgba(0,12,22,.9)");
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(cx, cy, R, 0, 7); ctx.fill();
    ctx.strokeStyle = "rgba(0,217,255,.22)"; ctx.lineWidth = 1;
    ctx.font = "10px Consolas, monospace"; ctx.fillStyle = "rgba(143,212,239,.7)";
    for (let i = 1; i <= 4; i++) {
      ctx.beginPath(); ctx.arc(cx, cy, R * i / 4, 0, 7); ctx.stroke();
      if (data && data.range_km) ctx.fillText(`${Math.round(data.range_km * i / 4)} km`, cx + 4, cy - R * i / 4 + 12);
    }
    for (let a = 0; a < 360; a += 30) {
      const r = (a - 90) * Math.PI / 180;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + R * Math.cos(r), cy + R * Math.sin(r)); ctx.stroke();
    }
    ctx.fillStyle = "rgba(191,243,255,.85)"; ctx.font = "bold 11px Consolas, monospace"; ctx.textAlign = "center";
    [["N", 0], ["E", 90], ["S", 180], ["W", 270]].forEach(([l, a]) => { const r = (a - 90) * Math.PI / 180; ctx.fillText(l, cx + (R + 9) * Math.cos(r), cy + (R + 9) * Math.sin(r) + 4); });
    ctx.textAlign = "left";
    // sweep wedge with a phosphor trail
    const sr = (sweep - 90) * Math.PI / 180;
    for (let i = 0; i < 24; i++) {
      ctx.fillStyle = `rgba(57,255,159,${0.11 * (1 - i / 24)})`;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, R, sr - (i + 1) * 0.026, sr - i * 0.026); ctx.closePath(); ctx.fill();
    }
    ctx.strokeStyle = "rgba(57,255,159,.9)"; ctx.lineWidth = 1.6;
    ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + R * Math.cos(sr), cy + R * Math.sin(sr)); ctx.stroke();
    // contacts
    const now = t;
    for (const c of contacts()) {
      if (filter === "aircraft" && c.kind !== "aircraft") continue;
      if (filter === "inbound" && !c.inbound) continue;
      if (filter === "event" && c.kind !== "event") continue;
      const [x, y] = pos(c);
      const d = ((sweep - c.brg) % 360 + 360) % 360;
      if (d < 6) lit.set(c.kid, now);
      const age = (now - (lit.get(c.kid) || now - 4000)) / 4000;            // 0 just swept … 1 a full turn ago
      const glow = Math.max(0.28, 1 - age * 0.75);
      if (c.kind === "zone") {
        const rr = Math.max(6, (c.radius_km || 5) / data.range_km * R);
        ctx.strokeStyle = `rgba(192,132,252,${0.4 + glow * 0.4})`; ctx.setLineDash([4, 4]);
        ctx.beginPath(); ctx.arc(x, y, rr, 0, 7); ctx.stroke(); ctx.setLineDash([]);
        continue;
      }
      if (c.kind === "event") {
        const col = SEV_C[Math.max(0, Math.min(3, c.severity || 0))];
        ctx.fillStyle = col; ctx.globalAlpha = glow;
        ctx.beginPath(); ctx.moveTo(x, y - 7); ctx.lineTo(x + 6, y + 5); ctx.lineTo(x - 6, y + 5); ctx.closePath(); ctx.fill();
        ctx.globalAlpha = 1; continue;
      }
      const col = c.emergency ? "#ff3b5c" : c.inbound ? "#ffd84d" : c.military ? "#ff8c42" : "#39ff9f";
      ctx.globalAlpha = c.ground ? glow * 0.45 : glow;
      ctx.fillStyle = col; ctx.beginPath(); ctx.arc(x, y, c.kid === sel ? 4.5 : 3, 0, 7); ctx.fill();
      if (typeof c.track === "number" && !c.ground) {                       // heading vector ~ 1 min of flight
        const len = Math.min(26, 6 + (c.gs_kt || 0) / 30), hr = (c.track - 90) * Math.PI / 180;
        ctx.strokeStyle = col; ctx.lineWidth = 1.2; ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + len * Math.cos(hr), y + len * Math.sin(hr)); ctx.stroke();
      }
      if (glow > 0.55 || c.kid === sel) {
        ctx.fillStyle = "rgba(216,243,255,.85)"; ctx.font = "10px Consolas, monospace";
        ctx.fillText(c.label || "", x + 6, y - 5);
      }
      ctx.globalAlpha = 1;
    }
    // centre: you
    ctx.fillStyle = "#00d9ff"; ctx.beginPath(); ctx.arc(cx, cy, 4, 0, 7); ctx.fill();
    ctx.strokeStyle = "rgba(0,217,255,.6)"; ctx.beginPath(); ctx.arc(cx, cy, 8 + 3 * Math.sin(t / 300), 0, 7); ctx.stroke();
    raf = visible && !document.hidden ? requestAnimationFrame(loop) : 0;
  }
  let lastFrame = 0;
  function loop(t) { if (t - lastFrame < 32) { raf = requestAnimationFrame(loop); return; } lastFrame = t; draw(t); }
  function start() { if (!raf && visible && !document.hidden) raf = requestAnimationFrame(loop); }

  function stats() {
    const el = mount.querySelector("#rd-stats");
    if (!data || data.status !== "ok") { el.innerHTML = ""; return; }
    const s = data.summary;
    const card = (n, l, sub, cls = "") => `<div class="rd-stat ${cls}"><b data-count="${typeof n === "number" ? n : ""}">${esc(n)}</b><span>${esc(l)}</span><em>${esc(sub || "")}</em></div>`;
    el.innerHTML = card(s.aircraft, "AIRCRAFT AIRBORNE", `${s.on_ground} on ground · ${s.military} military`)
      + card(s.inbound, "HEADING TOWARD YOU", s.closing[0] ? `${s.closing[0].label} · ${Math.round(s.closing[0].km)} km${s.closing[0].eta_min != null ? ` · ~${s.closing[0].eta_min} min` : ""}` : "none closing", s.inbound ? "warn" : "")
      + card(s.nearest ? `${Math.round(s.nearest.km)} km` : "—", "NEAREST AIRCRAFT", s.nearest ? `${s.nearest.label} · ${s.nearest.dir} · ${ft(s.nearest.alt_ft)}` : "none in range")
      + card(s.events, "HAZARDS IN RANGE", data.events[0] ? `${data.events[0].type} · ${Math.round(data.events[0].km)} km ${data.events[0].dir}` : "all clear", s.events ? "hot" : "")
      + card(s.zones, "WATCH ZONES", s.zones ? "inside this range" : "add one in Watch Zones");
    if (window.BUCSFX && window.BUCSFX.countUp) el.querySelectorAll("b[data-count]").forEach(b => { if (b.dataset.count !== "") window.BUCSFX.countUp(b, +b.dataset.count); });
  }

  function list() {
    const el = mount.querySelector("#rd-list");
    if (!data || data.status !== "ok") { el.innerHTML = `<div class="rd-empty">${esc((data && data.note) || "no data yet")}</div>`; return; }
    let rows = contacts().filter(c => c.kind !== "zone");
    if (filter === "aircraft") rows = rows.filter(c => c.kind === "aircraft");
    if (filter === "inbound") rows = rows.filter(c => c.inbound);
    if (filter === "event") rows = rows.filter(c => c.kind === "event");
    rows.sort((a, b) => (b.inbound - a.inbound) || a.km - b.km);
    el.innerHTML = rows.slice(0, 60).map(c => c.kind === "event"
      ? `<button type="button" class="rd-row ev" data-k="${esc(c.kid)}"><i style="background:${SEV_C[Math.max(0, Math.min(3, c.severity || 0))]}"></i>
          <span class="rd-l">${esc(c.label)}</span><span class="rd-m">${esc(c.type || "")} · ${esc(c.source || "")}</span><span class="rd-d">${Math.round(c.km)} km ${esc(c.dir)}</span></button>`
      : `<button type="button" class="rd-row${c.inbound ? " in" : ""}${c.emergency ? " em" : ""}" data-k="${esc(c.kid)}"><i></i>
          <span class="rd-l">${esc(c.label)}${c.military ? " <small>MIL</small>" : ""}</span>
          <span class="rd-m">${esc(c.type || "?")} · ${ft(c.alt_ft)} · ${c.gs_kt != null ? Math.round(c.gs_kt) + " kt" : "—"}${c.inbound ? ` · <b>inbound${c.eta_min != null ? ` ~${c.eta_min} min` : ""}</b>` : ""}</span>
          <span class="rd-d">${Math.round(c.km)} km ${esc(c.dir)}</span></button>`).join("")
      || `<div class="rd-empty">${filter === "inbound" ? "nothing heading toward you" : "nothing in this range right now"}</div>`;
  }

  function render() {
    const sub = mount.querySelector("#rd-sub");
    if (!data) return;
    if (data.status !== "ok") { sub.textContent = data.note || "no location"; list(); stats(); return; }
    const c = data.centre, a = data.aircraft;
    sub.innerHTML = `centre: <b>${esc(c.label || "your location")}</b> (${esc(c.source || "")}) · ${data.range_km} km range · aircraft ${a.status === "ok" ? `updated ${ago(a.fetched_at)}` : `<span class="rd-bad">feed unavailable (${esc(a.error)})</span>`}`;
    mount.querySelector("#rd-alerts").innerHTML = (data.alerts || []).map(t => `<div class="rd-alert">⚠ ${esc(t)}</div>`).join("");
    mount.querySelectorAll("[data-rr]").forEach(b => { const on = +b.dataset.rr === data.range_km; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
    mount.querySelector("#rd-src").innerHTML = "Sources: " + data.sources.map(s => `${safe(s.url) ? `<a href="${safe(s.url)}" target="_blank" rel="noopener">${esc(s.name)}</a>` : esc(s.name)} (${esc(s.what)}${s.status !== "ok" ? `, ${esc(s.status)}${s.error ? " " + esc(s.error) : ""}` : ""}${s.privacy ? `; ${esc(s.privacy)}` : ""})`).join(" · ") + ". Polled every 15 s only while this panel is on screen.";
    stats(); list();
  }

  async function poll() {
    clearTimeout(pollT);
    if (!visible || document.hidden) return;
    try {
      const q = new URLSearchParams({ range_km: range });
      if (typeof userLat === "number" && typeof userLon === "number") { q.set("lat", userLat.toFixed(3)); q.set("lon", userLon.toFixed(3)); }
      const r = await fetch("/api/radar?" + q);
      if (r.ok) { data = await r.json(); render(); }
    } catch (e) { mount.querySelector("#rd-sub").textContent = "radar: BUCS server unreachable"; }
    pollT = setTimeout(poll, 15000);
  }

  mount.addEventListener("click", e => {
    const rr = e.target.closest("[data-rr]");
    if (rr) { range = +rr.dataset.rr; try { localStorage.setItem("radar.range", range); } catch (x) {} lit.clear(); poll(); return; }
    const rf = e.target.closest("[data-rf]");
    if (rf) { filter = rf.dataset.rf; mount.querySelectorAll("[data-rf]").forEach(b => b.classList.toggle("on", b === rf)); list(); return; }
    const row = e.target.closest(".rd-row");
    if (row) { sel = sel === row.dataset.k ? null : row.dataset.k; mount.querySelectorAll(".rd-row").forEach(b => b.classList.toggle("sel", b.dataset.k === sel)); return; }
    if (e.target.closest("#rd-ask")) {
      const inp = document.getElementById("ask-input"); if (!inp) return;
      inp.value = "what's around me";
      inp.dispatchEvent(new Event("input", { bubbles: true }));
      const f = document.getElementById("ask-form");
      if (f) { f.scrollIntoView({ behavior: "smooth", block: "center" }); if (f.requestSubmit) f.requestSubmit(); else inp.focus(); }
    }
  });
  cv.addEventListener("mousemove", e => {
    if (!data || data.status !== "ok") return;
    const b = cv.getBoundingClientRect(), mx = (e.clientX - b.left) * (W / b.width), my = (e.clientY - b.top) * (H / b.height);
    let best = null, bd = 12;
    for (const c of contacts()) { if (c.kind === "zone") continue; const [x, y] = pos(c), d = Math.hypot(x - mx, y - my); if (d < bd) { bd = d; best = c; } }
    if (!best) { tip.hidden = true; return; }
    tip.hidden = false; tip.style.left = (mx / (W / b.width) + 12) + "px"; tip.style.top = (my / (H / b.height) + 8) + "px";
    tip.innerHTML = best.kind === "event"
      ? `<b>${esc(best.label)}</b><br>${esc(best.type)} · ${esc(best.sev_label || "")} · ${esc(best.source || "")}<br>${Math.round(best.km)} km ${esc(best.dir)}`
      : `<b>${esc(best.label)}</b> ${esc(best.type || "")}${best.reg ? " · " + esc(best.reg) : ""}<br>${ft(best.alt_ft)} · ${best.gs_kt != null ? Math.round(best.gs_kt) + " kt" : "—"} · hdg ${best.track != null ? Math.round(best.track) + "°" : "—"}<br>${Math.round(best.km)} km ${esc(best.dir)}${best.inbound ? " · heading toward you" : ""}`;
  });
  cv.addEventListener("mouseleave", () => { tip.hidden = true; });

  new IntersectionObserver(es => {
    const v = es.some(x => x.isIntersecting);
    if (v === visible) return;
    visible = v;
    if (v) { size(); start(); poll(); } else { clearTimeout(pollT); }
  }, { rootMargin: "100px" }).observe(mount);
  document.addEventListener("visibilitychange", () => { if (!document.hidden && visible) { start(); poll(); } });
  addEventListener("resize", () => { if (visible) size(); });

  window.Radar = { refresh: poll, get data() { return data; }, range: r => { range = +r || range; poll(); } };
})();
