/* SURROUNDINGS RADAR · v9.6, tracking v9.8 — what is around this dashboard's location, live.
   Data: GET /api/radar (radar.py) every 10 s while the panel is on screen: live ADS-B aircraft
   (adsb.lol), Disaster Response events in range, your watch zones. The centre is the same location
   the Disaster panel uses; this browser's location (if you allowed it) is sent only to this BUCS
   server, which rounds it to 0.1° before querying adsb.lol. Nothing is simulated.

   What is measured and what is estimated (the UI says which):
     measured   the position fix (small solid dot), its age (adsb.lol seen_pos), altitude, speed,
                track, vertical rate, squawk, and the track history (trail) kept by the server.
     estimated  the projected position between polls (hollow ring, dead reckoning from ground speed and
                track, from the fix time, never more than 60 s), the 1-minute heading vector, and the
                closest point of approach (CPA) to the centre if the aircraft holds track and speed.
   One requestAnimationFrame loop draws the scope (~30 fps), the altitude profile (4 fps) and the live
   text (1 Hz); it stops when the panel is off screen or the tab is hidden. */
(function () {
  "use strict";
  const mount = document.getElementById("radar-mount");
  if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safe = u => (typeof u === "string" && /^https?:\/\/[^\s"'<>]+$/.test(u) ? u : null);
  const TAU = Math.PI * 2, RAD = Math.PI / 180, KMH_PER_KT = 1.852, DR_CAP = 60, POLL_MS = 10000, ALT_TOP = 45000, NSEC = 16;
  const RANGES = [25, 50, 100, 150, 250, 400];
  const SEV_C = ["#4dd2ff", "#ffd84d", "#ff8c42", "#ff3b5c"];
  const COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"];
  const SRC = { adsb_icao: "ADS-B", adsb_icao_nt: "ADS-B (non-transponder)", adsr_icao: "ADS-R (rebroadcast)", adsb_other: "ADS-B (anonymous)",
    adsr_other: "ADS-R", tisb_icao: "TIS-B (ground radar)", tisb_other: "TIS-B (ground radar)", tisb_trackfile: "TIS-B (ground radar)",
    mlat: "MLAT (multilateration)", mode_s: "Mode S", other: "other" };
  const reduce = () => !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const dur = s => (s == null ? "—" : s < 90 ? `${Math.round(s)} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1)} h`);
  const ft = v => (typeof v === "number" ? `${Math.round(v).toLocaleString()} ft` : v === null ? "ground" : "—");
  const rateTxt = v => (typeof v === "number" ? `${v > 0 ? "+" : ""}${Math.round(v).toLocaleString()} fpm` : "—");
  const trendIcon = t => (t === "climb" ? "▲" : t === "descend" ? "▼" : t === "level" ? "▬" : "");
  const compass16 = b => COMPASS[Math.round((((b % 360) + 360) % 360) / 22.5) % 16];
  const secOf = b => Math.floor(((((b || 0) % 360) + 360) % 360 + 360 / NSEC / 2) / (360 / NSEC)) % NSEC;
  const hexOk = h => typeof h === "string" && /^[0-9a-f]{6}$/i.test(h);
  const flightUrl = h => (hexOk(h) ? `https://globe.adsb.lol/?icao=${h.toLowerCase()}` : null);   // built from the hex only

  // altitude colour scale (also drawn as the legend bar in radar.css)
  const STOPS = [[0, [255, 140, 66]], [5000, [255, 216, 77]], [15000, [57, 255, 159]], [25000, [0, 217, 255]], [35000, [96, 140, 255]], [45000, [200, 132, 252]]];
  function altRGB(a) {
    if (typeof a !== "number") return [150, 170, 182];
    const v = Math.max(0, Math.min(ALT_TOP, a));
    for (let i = 1; i < STOPS.length; i++) {
      if (v <= STOPS[i][0]) {
        const [a0, c0] = STOPS[i - 1], [a1, c1] = STOPS[i], f = (v - a0) / (a1 - a0);
        return c0.map((c, k) => Math.round(c + (c1[k] - c) * f));
      }
    }
    return STOPS[STOPS.length - 1][1];
  }
  const rgba = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;

  let range = (() => { try { return +localStorage.getItem("radar.range") || 150; } catch (e) { return 150; } })();
  let data = null, visible = false, pollT = 0, seq = 0, filter = "all", sector = null, skew = 0, polledAt = 0;
  let sel = null, follow = false, selLast = null, hoverK = null, order = [], nearSet = new Set();
  let C = [];                                    // contacts of the latest report
  const nowS = () => Date.now() / 1000 - skew;   // the BUCS server's clock (fix times come from it)

  mount.innerHTML = `
  <div class="bs-card ft-card rd-card">
    <div class="ft-head rd-head">
      <div class="ft-head-txt">
        <div class="ft-kicker">SITUATIONAL AWARENESS · LIVE ADS-B · AROUND THIS DASHBOARD</div>
        <div class="bs-title">SURROUNDINGS RADAR</div>
        <div class="bs-sub" id="rd-sub">acquiring position…</div>
      </div>
      <div class="rd-tools">
        <div class="dim-bar rd-ranges" role="group" aria-label="Radar range"><span class="dim-lab">RANGE</span>
          ${RANGES.map(r => `<button type="button" data-rr="${r}" aria-pressed="false">${r}</button>`).join("")}<span class="dim-lab">KM</span></div>
        <button class="cmd-btn" id="rd-ask" type="button" title="Ask JARVIS what is around you">WHAT'S AROUND ME</button>
      </div>
    </div>
    <div class="rd-main">
      <div class="rd-scope-col">
        <div class="rd-scope">
          <canvas id="rd-canvas" tabindex="0" aria-label="Radar scope of live aircraft and hazards around the dashboard location. Click a contact for details; arrow keys cycle contacts, Escape clears."></canvas>
          <div class="rd-hud tl" id="rd-hud-tl"></div><div class="rd-hud tr" id="rd-hud-tr"></div>
          <div class="rd-hud bl"><span><i class="k-fix"></i>measured fix</span><span><i class="k-dr"></i>projected (est.)</span></div>
          <div class="rd-hud br"><span><i class="k-vec"></i>1-min vector (est.)</span><span><i class="k-trail"></i>track history</span></div>
          <div class="rd-tip" id="rd-tip" hidden></div>
        </div>
      </div>
      <div class="rd-ana">
        <div class="rd-stats" id="rd-stats"></div>
        <div class="rd-prof-box">
          <div class="rd-mini-h"><span>ALTITUDE × DISTANCE</span><em>live · click a dot</em></div>
          <div class="rd-prof-wrap"><canvas id="rd-prof" aria-label="Altitude against distance of airborne aircraft. Click a dot to select it."></canvas></div>
        </div>
        <div class="rd-ana-foot">
          <div class="rd-sec-box"><canvas id="rd-sec" aria-label="Aircraft per bearing sector. Click a sector to filter."></canvas></div>
          <div class="rd-keys">
            <div class="rd-mini-h"><span>ALTITUDE</span></div>
            <div class="rd-altbar" aria-hidden="true"></div>
            <div class="rd-altlab"><span>0</span><span>10k</span><span>20k</span><span>30k</span><span>45k ft</span></div>
            <div class="rd-sym"><span><i class="s-in"></i>heading this way</span><span><i class="s-mil"></i>military</span>
              <span><i class="s-em"></i>emergency squawk</span><span><i class="s-ev"></i>hazard</span><span><i class="s-zone"></i>watch zone</span>
              <span><i class="s-gnd"></i>on ground</span></div>
            <div class="rd-sec-note" id="rd-sec-note">sector density · click a wedge to filter</div>
          </div>
        </div>
      </div>
      <div class="rd-side">
        <div class="rd-alerts" id="rd-alerts" aria-live="polite"></div>
        <div class="rd-detail" id="rd-detail" hidden></div>
        <div class="dim-bar rd-filter"><span class="dim-lab">SHOW</span>
          <button type="button" data-rf="all" class="on">ALL</button><button type="button" data-rf="aircraft">AIRCRAFT</button>
          <button type="button" data-rf="inbound">INBOUND</button><button type="button" data-rf="event">HAZARDS</button>
          <button type="button" class="rd-secchip" id="rd-secchip" hidden></button></div>
        <div class="rd-list" id="rd-list"><div class="rd-empty">waiting for the first sweep…</div></div>
      </div>
    </div>
    <div class="rd-src" id="rd-src"></div>
  </div>`;

  const $ = s => mount.querySelector(s);
  const cv = $("#rd-canvas"), ctx = cv.getContext("2d");
  const pcv = $("#rd-prof"), pctx = pcv.getContext("2d");
  const scv = $("#rd-sec"), sctx = scv.getContext("2d");
  const tip = $("#rd-tip");
  const bg = document.createElement("canvas"), trailCv = document.createElement("canvas");
  let W = 0, H = 0, R = 0, PW = 0, PH = 0, SW = 0, dpr = 1, sweep = 0, lastT = 0, raf = 0, lastF = 0, lastP = 0;
  let hits = [], phits = [];

  const fit = (c, w, h) => { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); };
  function size() {
    dpr = Math.min(2, window.devicePixelRatio || 1);
    const box = cv.parentElement.getBoundingClientRect();
    W = H = Math.max(220, Math.floor(box.width));
    fit(cv, W, H); cv.style.height = H + "px"; R = W / 2 - 20;
    mount.style.setProperty("--rd-h", H + "px");
    const pb = pcv.parentElement.getBoundingClientRect();
    PW = Math.max(140, Math.floor(pb.width)); PH = Math.max(70, Math.floor(pb.height)); fit(pcv, PW, PH);
    SW = Math.max(90, Math.floor(scv.parentElement.getBoundingClientRect().width)); fit(scv, SW, SW);
    buildBg(); buildTrails(); drawSector(); drawProfile();
  }

  /* ---------- contacts ---------- */
  function build() {
    C = [];
    if (!data || data.status !== "ok") return;
    const xy = c => { const t = (c.brg || 0) * RAD; return [c.km * Math.sin(t), c.km * Math.cos(t)]; };
    for (const z of data.zones || []) { const [x, y] = xy(z); C.push({ ...z, kid: "z:" + z.id, x0: x, y0: y }); }
    for (const e of data.events || []) { const [x, y] = xy(e); C.push({ ...e, kid: "e:" + e.id, x0: x, y0: y }); }
    for (const a of (data.aircraft && data.aircraft.rows) || []) {
      const [x, y] = typeof a.x_km === "number" && typeof a.y_km === "number" ? [a.x_km, a.y_km] : xy(a);
      const sp = typeof a.gs_kt === "number" ? a.gs_kt * KMH_PER_KT / 3600 : 0;          // km per second
      const tr = typeof a.track === "number" ? a.track * RAD : null;
      C.push({ ...a, kid: "a:" + a.id, x0: x, y0: y, vx: tr == null ? 0 : sp * Math.sin(tr), vy: tr == null ? 0 : sp * Math.cos(tr),
        dr: !a.ground && tr != null && typeof a.gs_kt === "number" && a.gs_kt >= 30 && typeof a.fix_t === "number",
        rgb: a.ground ? [120, 140, 150] : altRGB(a.alt_ft) });
    }
    nearSet = new Set(C.filter(c => c.kind === "aircraft" && !c.ground).sort((a, b) => a.km - b.km).slice(0, 8).map(c => c.kid));
    const s = C.find(c => c.kid === sel);
    if (s) selLast = s;
    else if (sel && selLast) follow = false;
  }
  // where a contact is now: its measured fix, or (aircraft, < 60 s after the fix) the dead-reckoned estimate
  function place(c, t) {
    if (c.kind !== "aircraft") return { x: c.x0, y: c.y0, age: null, dt: 0 };
    const age = typeof c.fix_t === "number" ? Math.max(0, t - c.fix_t) : null;
    if (!c.dr || age == null || age > DR_CAP) return { x: c.x0, y: c.y0, age, dt: 0, stale: age != null && age > DR_CAP };
    return { x: c.x0 + c.vx * age, y: c.y0 + c.vy * age, age, dt: age };
  }
  // closest point of approach to the centre from position (x, y) km and velocity (vx, vy) km/s — estimate
  function cpaOf(x, y, vx, vy) {
    const v2 = vx * vx + vy * vy;
    if (v2 < 1e-6) return null;
    const t = -(x * vx + y * vy) / v2;
    if (t <= 0 || t > 3600) return null;
    return { t, x: x + vx * t, y: y + vy * t, d: Math.hypot(x + vx * t, y + vy * t) };
  }
  function shown(c, ignoreSector) {
    if (filter === "aircraft" && c.kind !== "aircraft") return false;
    if (filter === "inbound" && !c.inbound) return false;
    if (filter === "event" && c.kind !== "event") return false;
    if (!ignoreSector && sector != null && c.kind !== "zone" && secOf(c.brg) !== sector) return false;
    return true;
  }

  /* ---------- scope ---------- */
  function buildBg() {
    fit(bg, W, H);
    const g = bg.getContext("2d"), cx = W / 2, cy = H / 2;
    g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
    const bez = g.createRadialGradient(cx, cy, R, cx, cy, R + 16);
    bez.addColorStop(0, "rgba(0,217,255,.18)"); bez.addColorStop(1, "rgba(0,217,255,0)");
    g.fillStyle = bez; g.beginPath(); g.arc(cx, cy, R + 16, 0, TAU); g.fill();
    const disc = g.createRadialGradient(cx, cy, 0, cx, cy, R);
    disc.addColorStop(0, "rgba(0,70,92,.62)"); disc.addColorStop(.7, "rgba(0,28,44,.86)"); disc.addColorStop(1, "rgba(0,10,20,.95)");
    g.fillStyle = disc; g.beginPath(); g.arc(cx, cy, R, 0, TAU); g.fill();
    g.lineWidth = 1;
    for (let a = 0; a < 360; a += 30) {                       // faint spokes
      const r = (a - 90) * RAD; g.strokeStyle = "rgba(0,217,255,.07)";
      g.beginPath(); g.moveTo(cx + 10 * Math.cos(r), cy + 10 * Math.sin(r)); g.lineTo(cx + R * Math.cos(r), cy + R * Math.sin(r)); g.stroke();
    }
    const rk = data && data.range_km ? data.range_km : range;
    g.font = "600 9px Consolas, monospace"; g.textAlign = "left";
    for (let i = 1; i <= 4; i++) {
      g.strokeStyle = i === 4 ? "rgba(0,217,255,.55)" : "rgba(0,217,255,.2)";
      g.lineWidth = i === 4 ? 1.4 : 1;
      g.beginPath(); g.arc(cx, cy, R * i / 4, 0, TAU); g.stroke();
      const lr = R * i / 4 - (i === 4 ? 22 : 0), la = (-90 + 38) * RAD, lab = `${Math.round(rk * i / 4)} km`;
      const lx = cx + lr * Math.cos(la) + 3, ly = cy + lr * Math.sin(la) - 3;
      g.fillStyle = "rgba(0,12,22,.75)"; g.fillRect(lx - 2, ly - 9, g.measureText(lab).width + 4, 11);
      g.fillStyle = "rgba(143,212,239,.85)"; g.fillText(lab, lx, ly);
    }
    for (let a = 0; a < 360; a += 5) {                        // bezel ticks
      const r = (a - 90) * RAD, len = a % 30 === 0 ? 7 : a % 10 === 0 ? 4 : 2;
      g.strokeStyle = a % 30 === 0 ? "rgba(191,243,255,.8)" : "rgba(0,217,255,.45)";
      g.beginPath(); g.moveTo(cx + R * Math.cos(r), cy + R * Math.sin(r)); g.lineTo(cx + (R - len) * Math.cos(r), cy + (R - len) * Math.sin(r)); g.stroke();
    }
    g.textAlign = "center"; g.textBaseline = "middle";
    g.font = "8px Consolas, monospace"; g.fillStyle = "rgba(143,212,239,.55)";
    for (let a = 30; a < 360; a += 30) {
      if (a % 90 === 0) continue;
      const r = (a - 90) * RAD; g.fillText(String(a).padStart(3, "0"), cx + (R - 14) * Math.cos(r), cy + (R - 14) * Math.sin(r));
    }
    g.font = "bold 11px Consolas, monospace";
    [["N", 0], ["E", 90], ["S", 180], ["W", 270]].forEach(([l, a]) => {
      const r = (a - 90) * RAD; g.fillStyle = l === "N" ? "#00d9ff" : "rgba(191,243,255,.9)";
      g.fillText(l, cx + (R + 10) * Math.cos(r), cy + (R + 10) * Math.sin(r));
    });
    g.textAlign = "left"; g.textBaseline = "alphabetic";
  }
  // track history: drawn once per report (it only changes when a new report arrives)
  function buildTrails() {
    fit(trailCv, W, H);
    const g = trailCv.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
    if (!data || data.status !== "ok") return;
    const rk = data.range_km, k = R / rk, cx = W / 2, cy = H / 2, ts = nowS(), span = (data.aircraft && data.aircraft.trail_s) || 240;
    g.lineWidth = 1.4; g.lineCap = "round";
    for (const c of C) {
      if (c.kind !== "aircraft" || !c.trail || c.trail.length < 2 || !shown(c)) continue;
      for (let i = 1; i < c.trail.length; i++) {
        const p0 = c.trail[i - 1], p1 = c.trail[i];
        const fresh = Math.max(0, 1 - (ts - p1[2]) / span);
        g.strokeStyle = rgba(altRGB(p1[3]), (0.06 + 0.5 * fresh * (i / c.trail.length)).toFixed(3));
        g.beginPath(); g.moveTo(cx + p0[0] * k, cy - p0[1] * k); g.lineTo(cx + p1[0] * k, cy - p1[1] * k); g.stroke();
      }
    }
  }
  const glowOf = brg => { if (reduce()) return 0.5; const d = ((sweep - brg) % 360 + 360) % 360; return d < 140 ? 1 - d / 140 : 0; };

  function drawScope(t) {
    const ts = nowS(), cx = W / 2, cy = H / 2, rm = reduce();
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
    ctx.drawImage(bg, 0, 0, W, H);
    ctx.save(); ctx.beginPath(); ctx.arc(cx, cy, R, 0, TAU); ctx.clip();
    if (!rm) {                                                 // sweep beam with a phosphor tail
      const a = (sweep - 90) * RAD;
      if (ctx.createConicGradient) {
        const cg = ctx.createConicGradient(a, cx, cy);
        cg.addColorStop(0, "rgba(57,255,159,0)"); cg.addColorStop(0.72, "rgba(57,255,159,0)");
        cg.addColorStop(0.96, "rgba(57,255,159,.13)"); cg.addColorStop(1, "rgba(57,255,159,.3)");
        ctx.fillStyle = cg; ctx.beginPath(); ctx.arc(cx, cy, R, 0, TAU); ctx.fill();
      } else {
        for (let i = 0; i < 20; i++) { ctx.fillStyle = `rgba(57,255,159,${0.12 * (1 - i / 20)})`; ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, R, a - (i + 1) * 0.03, a - i * 0.03); ctx.closePath(); ctx.fill(); }
      }
      ctx.strokeStyle = "rgba(120,255,190,.85)"; ctx.lineWidth = 1.5; ctx.shadowColor = "rgba(57,255,159,.8)"; ctx.shadowBlur = 8;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + R * Math.cos(a), cy + R * Math.sin(a)); ctx.stroke(); ctx.shadowBlur = 0;
    }
    hits = [];
    if (!data || data.status !== "ok") { ctx.restore(); centre(t, rm); return; }
    ctx.drawImage(trailCv, 0, 0, W, H);
    const rk = data.range_km, k = R / rk, S = (x, y) => [cx + x * k, cy - y * k];
    const dashes = [], labels = [];
    let selP = null, selC = null;
    for (const c of C) {
      if (!shown(c)) continue;
      const [sx, sy] = S(c.x0, c.y0);
      if (c.kind === "zone") {
        const rr = Math.max(6, (c.radius_km || 5) * k);
        ctx.strokeStyle = "rgba(192,132,252,.7)"; ctx.lineWidth = 1; ctx.setLineDash([4, 4]);
        ctx.beginPath(); ctx.arc(sx, sy, rr, 0, TAU); ctx.stroke(); ctx.setLineDash([]);
        continue;
      }
      if (c.kind === "event") {
        const col = SEV_C[Math.max(0, Math.min(3, c.severity || 0))];
        ctx.globalAlpha = 0.6 + 0.4 * glowOf(c.brg); ctx.fillStyle = col;
        ctx.beginPath(); ctx.moveTo(sx, sy - 7); ctx.lineTo(sx + 6, sy + 5); ctx.lineTo(sx - 6, sy + 5); ctx.closePath(); ctx.fill();
        ctx.globalAlpha = 1; hits.push({ c, x: sx, y: sy });
        if (c.kid === sel) { selP = { x: c.x0, y: c.y0 }; selC = c; }
        continue;
      }
      const p = place(c, ts), [px, py] = S(p.x, p.y);
      if (Math.hypot(px - cx, py - cy) > R + 4) continue;
      const isSel = c.kid === sel, glow = glowOf(c.brg);
      const col = c.emergency ? [255, 59, 92] : c.rgb;
      ctx.globalAlpha = c.ground ? 0.5 : p.stale ? 0.45 : 0.66 + 0.34 * glow;
      if (c.dr && !p.stale) {                                    // 1-minute heading vector (estimate)
        ctx.strokeStyle = rgba(col, isSel ? 0.95 : 0.7); ctx.lineWidth = isSel ? 1.6 : 1.1;
        ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(px + c.vx * 60 * k, py - c.vy * 60 * k); ctx.stroke();
      }
      if (p.dt >= 1) {                                           // measured fix: small solid dot; projected: hollow ring
        dashes.push(sx, sy, px, py);
        ctx.fillStyle = rgba(col, 0.9); ctx.beginPath(); ctx.arc(sx, sy, 1.4, 0, TAU); ctx.fill();
      }
      ctx.lineWidth = 1.6;
      if (c.military) {
        const r = isSel ? 5.5 : 4.2;
        ctx.beginPath(); ctx.moveTo(px, py - r); ctx.lineTo(px + r, py); ctx.lineTo(px, py + r); ctx.lineTo(px - r, py); ctx.closePath();
      } else if (c.ground) {
        ctx.beginPath(); ctx.rect(px - 2, py - 2, 4, 4);
      } else {
        ctx.beginPath(); ctx.arc(px, py, isSel ? 4.6 : 3.3, 0, TAU);
      }
      if (p.dt >= 1) { ctx.strokeStyle = rgba(col, 1); ctx.stroke(); } else { ctx.fillStyle = rgba(col, 1); ctx.fill(); }
      if (c.inbound && !c.ground) { ctx.strokeStyle = "rgba(255,216,77,.85)"; ctx.lineWidth = 1; ctx.beginPath(); ctx.arc(px, py, 7, 0, TAU); ctx.stroke(); }
      if (c.emergency) {
        const pr = rm ? 10 : 9 + 4 * (0.5 + 0.5 * Math.sin(t / 180));
        ctx.strokeStyle = "rgba(255,59,92,.95)"; ctx.lineWidth = 1.6; ctx.beginPath(); ctx.arc(px, py, pr, 0, TAU); ctx.stroke();
      }
      ctx.globalAlpha = 1;
      hits.push({ c, x: px, y: py });
      if (isSel) { selP = p; selC = c; }
      if (isSel || c.kid === hoverK || c.emergency || (nearSet.has(c.kid) && glow > 0.25) || (rm && nearSet.has(c.kid)))
        labels.push([c, px, py, isSel]);
    }
    if (dashes.length) {                                         // fix -> projected connectors, one stroke
      ctx.strokeStyle = "rgba(216,243,255,.35)"; ctx.lineWidth = 1; ctx.setLineDash([2, 2]); ctx.beginPath();
      for (let i = 0; i < dashes.length; i += 4) { ctx.moveTo(dashes[i], dashes[i + 1]); ctx.lineTo(dashes[i + 2], dashes[i + 3]); }
      ctx.stroke(); ctx.setLineDash([]);
    }
    if (selC && selP) overlaySel(selC, selP, S, k, t, rm);
    ctx.font = "10px Consolas, monospace";
    for (const [c, x, y, isSel] of labels) {
      const txt = (c.label || "") + (isSel && typeof c.alt_ft === "number" ? `  ${Math.round(c.alt_ft / 100) * 100 >= 18000 ? "FL" + Math.round(c.alt_ft / 100) : Math.round(c.alt_ft).toLocaleString() + " ft"}` : "");
      const w = ctx.measureText(txt).width;
      ctx.fillStyle = "rgba(0,10,20,.7)"; ctx.fillRect(x + 6, y - 15, w + 6, 13);
      ctx.fillStyle = c.emergency ? "#ff8095" : isSel ? "#ffffff" : "rgba(216,243,255,.9)";
      ctx.fillText(txt, x + 9, y - 5);
    }
    ctx.restore();
    centre(t, rm);
  }
  function overlaySel(c, p, S, k, t, rm) {
    const [px, py] = S(p.x, p.y), cx = W / 2, cy = H / 2;
    if (c.kind === "aircraft") {
      if (c.trail && c.trail.length > 1) {                     // its own history, brighter
        ctx.strokeStyle = "rgba(255,255,255,.55)"; ctx.lineWidth = 1.6; ctx.beginPath();
        c.trail.forEach((q, i) => { const [x, y] = S(q[0], q[1]); if (i) ctx.lineTo(x, y); else ctx.moveTo(x, y); });
        ctx.stroke();
      }
      if (c.dr && !p.stale) {
        ctx.setLineDash([5, 4]); ctx.strokeStyle = "rgba(255,255,255,.55)"; ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(px + c.vx * 60 * k, py - c.vy * 60 * k); ctx.lineTo(px + c.vx * 120 * k, py - c.vy * 120 * k); ctx.stroke();
        const q = cpaOf(p.x, p.y, c.vx, c.vy);
        if (q && Math.hypot(q.x, q.y) * k < R) {
          const [qx, qy] = S(q.x, q.y);
          ctx.strokeStyle = "rgba(255,216,77,.7)"; ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(qx, qy); ctx.stroke();
          ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(qx, qy); ctx.stroke();
          ctx.setLineDash([]);
          ctx.strokeStyle = "#ffd84d"; ctx.lineWidth = 1.5; ctx.beginPath();
          ctx.moveTo(qx - 4, qy - 4); ctx.lineTo(qx + 4, qy + 4); ctx.moveTo(qx + 4, qy - 4); ctx.lineTo(qx - 4, qy + 4); ctx.stroke();
          const txt = `CPA ${q.d.toFixed(1)} km · ${(q.t / 60).toFixed(1)} min (est.)`;
          ctx.font = "9px Consolas, monospace"; const w = ctx.measureText(txt).width;
          const lx = Math.min(W - w - 8, Math.max(4, qx + 7)), ly = Math.max(12, qy + 14);
          ctx.fillStyle = "rgba(0,10,20,.8)"; ctx.fillRect(lx - 3, ly - 9, w + 6, 12);
          ctx.fillStyle = "#ffd84d"; ctx.fillText(txt, lx, ly);
        }
        ctx.setLineDash([]);
      }
    }
    const s = 9 + (rm ? 0 : Math.sin(t / 260));                // reticle brackets
    ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 1.4; ctx.beginPath();
    for (const [dx, dy] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) {
      ctx.moveTo(px + dx * s, py + dy * (s - 4)); ctx.lineTo(px + dx * s, py + dy * s); ctx.lineTo(px + dx * (s - 4), py + dy * s);
    }
    ctx.stroke();
  }
  function centre(t, rm) {
    const cx = W / 2, cy = H / 2;
    ctx.fillStyle = "#00d9ff"; ctx.beginPath(); ctx.arc(cx, cy, 3.2, 0, TAU); ctx.fill();
    ctx.strokeStyle = "rgba(0,217,255,.55)"; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.arc(cx, cy, rm ? 8 : 7 + 3 * (0.5 + 0.5 * Math.sin(t / 320)), 0, TAU); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(cx - 12, cy); ctx.lineTo(cx - 6, cy); ctx.moveTo(cx + 6, cy); ctx.lineTo(cx + 12, cy);
    ctx.moveTo(cx, cy - 12); ctx.lineTo(cx, cy - 6); ctx.moveTo(cx, cy + 6); ctx.lineTo(cx, cy + 12); ctx.stroke();
  }

  /* ---------- altitude × distance profile ---------- */
  function drawProfile() {
    const g = pctx; g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, PW, PH);
    const L = 30, Rt = 8, T = 6, B = 15, w = PW - L - Rt, h = PH - T - B;
    const rk = data && data.range_km ? data.range_km : range;
    g.font = "8px Consolas, monospace"; g.lineWidth = 1;
    for (let a = 0; a <= 40000; a += 10000) {
      const y = T + h * (1 - a / ALT_TOP);
      g.strokeStyle = a ? "rgba(0,217,255,.09)" : "rgba(0,217,255,.35)"; g.beginPath(); g.moveTo(L, y); g.lineTo(L + w, y); g.stroke();
      g.fillStyle = "rgba(143,179,196,.8)"; g.textAlign = "right"; g.fillText(a ? `${a / 1000}k` : "0", L - 4, y + 3);
    }
    g.textAlign = "center";
    for (let i = 0; i <= 4; i++) {
      const x = L + w * i / 4;
      g.strokeStyle = "rgba(0,217,255,.09)"; g.beginPath(); g.moveTo(x, T); g.lineTo(x, T + h); g.stroke();
      g.fillStyle = "rgba(143,179,196,.8)"; g.fillText(i === 4 ? `${rk} km` : String(Math.round(rk * i / 4)), Math.min(x, PW - 18), PH - 3);
    }
    g.textAlign = "left";
    phits = [];
    if (!data || data.status !== "ok") return;
    const ts = nowS();
    let selPt = null;
    for (const c of C) {
      if (c.kind !== "aircraft" || c.ground || typeof c.alt_ft !== "number" || !shown(c)) continue;
      const p = place(c, ts), d = Math.hypot(p.x, p.y);
      if (d > rk) continue;
      const x = L + w * d / rk, y = T + h * (1 - Math.min(ALT_TOP, Math.max(0, c.alt_ft)) / ALT_TOP);
      const col = c.emergency ? [255, 59, 92] : c.rgb;
      if (typeof c.vrate_fpm === "number" && Math.abs(c.vrate_fpm) >= 300) {     // vertical-rate stalk
        const len = Math.max(-12, Math.min(12, c.vrate_fpm / 300));
        g.strokeStyle = rgba(col, .75); g.beginPath(); g.moveTo(x, y); g.lineTo(x, y - len); g.stroke();
      }
      g.fillStyle = rgba(col, c.inbound ? 1 : .85);
      g.beginPath(); g.arc(x, y, c.inbound ? 2.8 : 2.2, 0, TAU); g.fill();
      phits.push({ c, x, y });
      if (c.kid === sel) selPt = [c, x, y];
    }
    if (selPt) {
      const [c, x, y] = selPt;
      g.strokeStyle = "#fff"; g.lineWidth = 1.4; g.beginPath(); g.arc(x, y, 5.5, 0, TAU); g.stroke();
      g.setLineDash([2, 3]); g.strokeStyle = "rgba(255,255,255,.35)"; g.beginPath(); g.moveTo(x, y); g.lineTo(x, T + h); g.moveTo(x, y); g.lineTo(L, y); g.stroke(); g.setLineDash([]);
      g.font = "9px Consolas, monospace"; g.fillStyle = "#fff";
      const txt = c.label || ""; const tw = g.measureText(txt).width;
      g.fillText(txt, x + 8 + tw > PW ? x - 8 - tw : x + 8, Math.max(10, y - 6));
    }
  }

  /* ---------- bearing sector density ring ---------- */
  function drawSector() {
    const g = sctx; g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, SW, SW);
    const cx = SW / 2, cy = SW / 2, r0 = SW * 0.2, r1 = SW / 2 - 9;
    if (!data || data.status !== "ok") { const n = $("#rd-sec-note"); if (n) n.textContent = "sector density"; return; }
    const counts = new Array(NSEC).fill(0);
    let total = 0;
    for (const c of C) if (c.kind === "aircraft" && !c.ground && shown(c, true)) { counts[secOf(c.brg)]++; total++; }
    const max = Math.max(1, ...counts), step = TAU / NSEC;
    g.strokeStyle = "rgba(0,217,255,.18)"; g.lineWidth = 1;
    g.beginPath(); g.arc(cx, cy, r1, 0, TAU); g.stroke(); g.beginPath(); g.arc(cx, cy, r0, 0, TAU); g.stroke();
    for (let i = 0; i < NSEC; i++) {
      const a0 = -Math.PI / 2 + i * step - step / 2 + 0.03, a1 = a0 + step - 0.06, f = counts[i] / max;
      const rr = r0 + (r1 - r0) * (counts[i] ? 0.12 + 0.88 * f : 0.04);
      g.fillStyle = sector === i ? "rgba(255,255,255,.85)" : `rgba(0,217,255,${(0.18 + 0.7 * f).toFixed(2)})`;
      g.beginPath(); g.arc(cx, cy, rr, a0, a1); g.arc(cx, cy, r0, a1, a0, true); g.closePath(); g.fill();
    }
    const s = sel && C.find(c => c.kid === sel);
    if (s) { const a = (s.brg - 90) * RAD; g.strokeStyle = "#ffd84d"; g.lineWidth = 2; g.beginPath(); g.moveTo(cx + (r1 + 1) * Math.cos(a), cy + (r1 + 1) * Math.sin(a)); g.lineTo(cx + (r1 + 7) * Math.cos(a), cy + (r1 + 7) * Math.sin(a)); g.stroke(); }
    g.textAlign = "center"; g.textBaseline = "middle";
    g.fillStyle = "#00d9ff"; g.font = "bold 9px Consolas, monospace"; g.fillText("N", cx, 5);
    g.fillStyle = "#d8f3ff"; g.font = "bold 13px Consolas, monospace"; g.fillText(airDown() && !total ? "—" : String(total), cx, cy - 3);
    g.fillStyle = "rgba(143,179,196,.9)"; g.font = "7px Consolas, monospace"; g.fillText(sector == null ? "AIRBORNE" : COMPASS[sector], cx, cy + 8);
    g.textAlign = "left"; g.textBaseline = "alphabetic";
    const note = $("#rd-sec-note");
    if (note) {
      const best = counts.indexOf(max);
      note.textContent = total ? `busiest sector ${COMPASS[best]} (${counts[best]}) · click a wedge to filter` : airDown() ? "sector density · unknown, the aircraft feed gives no answer" : "sector density · no airborne contacts";
    }
  }

  /* ---------- text panels ---------- */
  // v10.1: a feed that gives no answer is not an empty sky, and silent hazard feeds are no "all clear"
  const airDown = () => !!(data && data.aircraft && data.aircraft.status !== "ok");
  const hazNote = s => data.hazards_known === false ? "unknown · no feed answers" : data.events[0] ? `${data.events[0].type} · ${Math.round(data.events[0].km)} km ${data.events[0].dir}`
    : data.hazards_gap ? "none listed · some feeds silent" : `all clear · ${s.zones} zone${s.zones === 1 ? "" : "s"}`;
  function stats() {
    const el = $("#rd-stats");
    if (!data || data.status !== "ok") { el.innerHTML = ""; return; }
    const s = data.summary, nc = s.next_cpa;
    const card = (n, l, sub, cls = "", k = "") => `<div class="rd-stat ${cls}"${k ? ` data-sel="${esc(k)}" role="button" tabindex="0"` : ""}><b data-count="${typeof n === "number" ? n : ""}">${esc(n)}</b><span>${esc(l)}</span><em>${esc(sub || "")}</em></div>`;
    const haz = card(s.emergency ? s.emergency : data.hazards_known === false ? "—" : s.events, s.emergency ? "EMERGENCY" : "HAZARDS", s.emergency ? "squawk / transponder alert" : hazNote(s), s.emergency ? "em" : s.events ? "hot" : "");
    if (airDown() && !s.aircraft) {
      const u = data.aircraft.error || "no answer";
      el.innerHTML = card("—", "AIRBORNE", "unknown: " + u, "warn") + card("—", "INBOUND", "unknown") + card("—", "NEAREST", "unknown") + card("—", "NEXT CPA (EST.)", "unknown") + card("—", "CLIMB ▲ / DESC ▼", "unknown") + haz;
      return;
    }
    el.innerHTML = card(s.aircraft, "AIRBORNE", `${s.on_ground} ground · ${s.military} military`)
      + card(s.inbound, "INBOUND", s.closing[0] ? `${s.closing[0].label} · ${Math.round(s.closing[0].km)} km${s.closing[0].eta_min != null ? ` · ~${s.closing[0].eta_min} min` : ""}` : "none passing ≤ 15 km", s.inbound ? "warn" : "")
      + card(s.nearest ? `${Math.round(s.nearest.km)} km` : "—", "NEAREST", s.nearest ? `${s.nearest.label} · ${s.nearest.dir} · ${ft(s.nearest.alt_ft)}` : "none in range")
      + card(nc ? `${nc.cpa_km} km` : "—", "NEXT CPA (EST.)", nc ? `${nc.label} in ${nc.cpa_min} min` : "nothing passing ≤ 15 km", nc && nc.cpa_km < 5 ? "warn" : "", nc ? "a:" + nc.id : "")
      + card(`${s.climbing || 0}/${s.descending || 0}`, "CLIMB ▲ / DESC ▼", "vertical rate ≥ 300 fpm")
      + haz;
    if (window.BUCSFX && window.BUCSFX.countUp) el.querySelectorAll("b[data-count]").forEach(b => { if (b.dataset.count !== "") window.BUCSFX.countUp(b, +b.dataset.count); });
  }

  function alerts() {
    const el = $("#rd-alerts");
    if (!data || data.status !== "ok") { el.innerHTML = ""; return; }
    const em = C.filter(c => c.kind === "aircraft" && c.emergency);
    el.innerHTML = em.map(c => `<button type="button" class="rd-alert em" data-sel="${esc(c.kid)}"><b>${esc(c.alert || "EMERGENCY · SQUAWK " + (c.squawk || "?"))}</b> · ${esc(c.label)} · ${Math.round(c.km)} km ${esc(c.dir)} · ${ft(c.alt_ft)}</button>`).join("")
      + (data.alerts || []).slice(em.length).map(t => `<div class="rd-alert">⚠ ${esc(t)}</div>`).join("");
  }

  function list() {
    const el = $("#rd-list");
    if (!data || data.status !== "ok") { el.innerHTML = `<div class="rd-empty">${esc((data && data.note) || "no data yet")}</div>`; order = []; return; }
    const rows = C.filter(c => c.kind !== "zone" && shown(c));
    rows.sort((a, b) => (b.emergency === true) - (a.emergency === true) || (b.inbound === true) - (a.inbound === true) || a.km - b.km);
    const top = rows.slice(0, 80);
    order = top.map(c => c.kid);
    el.innerHTML = top.map(c => c.kind === "event"
      ? `<button type="button" class="rd-row ev${c.kid === sel ? " sel" : ""}" data-k="${esc(c.kid)}"><i style="background:${SEV_C[Math.max(0, Math.min(3, c.severity || 0))]}"></i>
          <span class="rd-l">${esc(c.label)}</span><span class="rd-m">${esc(c.type || "")} · ${esc(c.source || "")}</span><span class="rd-d">${Math.round(c.km)} km ${esc(c.dir)}</span></button>`
      : `<button type="button" class="rd-row${c.inbound ? " in" : ""}${c.emergency ? " em" : ""}${c.kid === sel ? " sel" : ""}" data-k="${esc(c.kid)}"><i style="background:${rgba(c.emergency ? [255, 59, 92] : c.rgb, 1)}"></i>
          <span class="rd-l">${esc(c.label)}${c.military ? " <small>MIL</small>" : ""}${c.emergency ? ` <small class="em">${esc(c.squawk || "EMRG")}</small>` : ""}</span>
          <span class="rd-m">${esc(c.type || "?")} · ${ft(c.alt_ft)}${c.vtrend && c.vtrend !== "level" ? ` <span class="v-${c.vtrend}">${trendIcon(c.vtrend)}</span>` : ""} · ${c.gs_kt != null ? Math.round(c.gs_kt) + " kt" : "—"}${c.inbound ? ` · <b>${c.cpa_km != null ? `passes ${c.cpa_km} km from ${data.centre && data.centre.basis && data.centre.basis !== "exact" ? "the centre" : "you"} in ~${c.cpa_min} min` : "inbound"}</b>` : c.cpa_km != null ? ` · closest ${c.cpa_km} km in ~${c.cpa_min} min` : ""}</span>
          <span class="rd-d">${Math.round(c.km)} km ${esc(c.dir)}</span></button>`).join("")
      || `<div class="rd-empty">${filter === "inbound" ? "nothing heading this way" : sector != null ? `nothing in sector ${COMPASS[sector]}` : airDown() ? "the aircraft feed gives no answer right now, so the sky around you is unknown" : "nothing in this range right now"}</div>`;
    if (follow) centreRow();
  }
  function centreRow() {
    const el = $("#rd-list"), row = sel && el.querySelector(`.rd-row[data-k="${CSS.escape(sel)}"]`);
    if (!row) return;
    const target = row.offsetTop - el.offsetTop - el.clientHeight / 2 + row.offsetHeight / 2;
    el.scrollTo({ top: Math.max(0, target), behavior: reduce() ? "auto" : "smooth" });
  }

  function card() {
    const el = $("#rd-detail");
    const c = sel ? (C.find(x => x.kid === sel) || selLast) : null;
    if (!c) { el.hidden = true; el.innerHTML = ""; return; }
    const lost = !C.some(x => x.kid === sel);
    el.hidden = false;
    el.classList.toggle("em", !!c.emergency); el.classList.toggle("lost", lost);
    if (c.kind === "event") {
      const u = safe(c.url);
      el.innerHTML = `<div class="rd-dh"><i style="background:${SEV_C[Math.max(0, Math.min(3, c.severity || 0))]}"></i><b>${esc(c.label)}</b>
          <button type="button" class="rd-x" data-act="close" aria-label="Close details">×</button></div>
        <div class="rd-dsub">${esc(c.type || "")} · ${esc(c.sev_label || "")} · ${esc(c.source || "")}${lost ? " · <span class='rd-bad'>no longer in range</span>" : ""}</div>
        <div class="rd-dg"><div><span>DISTANCE</span><b>${Math.round(c.km)} km ${esc(c.dir)}</b></div><div><span>BEARING</span><b>${Math.round(c.brg)}°</b></div>
        <div><span>REPORTED</span><b>${c.time ? esc(new Date(typeof c.time === "number" ? c.time * (c.time < 1e12 ? 1000 : 1) : c.time).toLocaleString()) : "—"}</b></div></div>
        ${u ? `<div class="rd-dact"><a class="cmd-btn" href="${u}" target="_blank" rel="noopener noreferrer">SOURCE ↗</a></div>` : ""}`;
      return;
    }
    const url = flightUrl(c.id), mil = c.military ? `<small class="mil">MIL</small>` : "";
    el.innerHTML = `<div class="rd-dh"><i style="background:${rgba(c.emergency ? [255, 59, 92] : c.rgb, 1)}"></i><b>${esc(c.label)}</b>${mil}
        ${c.alert ? `<small class="em">${esc(c.alert)}</small>` : ""}${c.inbound ? `<small class="in">INBOUND</small>` : ""}
        <button type="button" class="rd-x" data-act="close" aria-label="Close details">×</button></div>
      <div class="rd-dsub">${esc(c.reg || "no reg")} · ${esc(c.type || "type ?")} · ICAO ${esc(String(c.id || "").toUpperCase())} · squawk ${esc(c.squawk || "—")}${lost ? " · <span class='rd-bad'>NOT IN THE LATEST REPORT (out of range or signal lost)</span>" : ""}</div>
      <div class="rd-dg">
        <div><span>ALTITUDE</span><b>${ft(c.alt_ft)}</b></div>
        <div><span>VERTICAL</span><b class="v-${esc(c.vtrend || "x")}">${trendIcon(c.vtrend)} ${rateTxt(c.vrate_fpm)}</b></div>
        <div><span>GROUND SPEED</span><b>${c.gs_kt != null ? `${Math.round(c.gs_kt)} kt · ${Math.round(c.gs_kt * KMH_PER_KT)} km/h` : "—"}</b></div>
        <div><span>TRACK</span><b>${typeof c.track === "number" ? `${Math.round(c.track)}° ${compass16(c.track)}` : "—"}</b></div>
        <div><span>DIST / BRG</span><b data-live="pos">—</b></div>
        <div><span>CPA (EST.)</span><b data-live="cpa">—</b></div>
        <div><span>POSITION FIX</span><b data-live="age">—</b></div>
        <div><span>SOURCE</span><b>${esc(SRC[c.src] || c.src || "—")}</b></div>
      </div>
      <div class="rd-dact"><button type="button" class="cmd-btn rd-follow${follow ? " on" : ""}" data-act="follow" aria-pressed="${follow}">${follow ? "FOLLOWING" : "FOLLOW"}</button>
        ${url ? `<a class="cmd-btn" href="${url}" target="_blank" rel="noopener noreferrer" title="Open this aircraft on the adsb.lol live map">FLIGHT PAGE ↗</a>` : ""}
        <button type="button" class="cmd-btn" data-act="close">CLOSE</button></div>`;
    live();
  }
  // 1 Hz: the parts of the card and header that change with time
  function live() {
    const el = $("#rd-detail"), ts = nowS();
    const c = sel && C.find(x => x.kid === sel);
    if (c && c.kind === "aircraft" && !el.hidden) {
      const p = place(c, ts), d = Math.hypot(p.x, p.y), b = (Math.atan2(p.x, p.y) / RAD + 360) % 360;
      const set = (k, h) => { const n = el.querySelector(`[data-live="${k}"]`); if (n) n.innerHTML = h; };
      set("pos", `${d.toFixed(1)} km · ${Math.round(b)}° ${compass16(b)}${p.dt >= 1 ? ` <em>est.</em>` : ""}`);
      const q = c.dr && !p.stale ? cpaOf(p.x, p.y, c.vx, c.vy) : null;
      set("cpa", q ? `${q.d.toFixed(1)} km in ${(q.t / 60).toFixed(1)} min` : c.ground ? "on ground" : c.dr ? "moving away" : "no track / speed");
      set("age", p.age == null ? "age unknown" : p.stale ? `<span class="rd-bad">${dur(p.age)} old · stale, shown at last fix</span>`
        : `${dur(p.age)} old${p.dt >= 1 ? ` · <em>projected +${Math.round(p.dt)} s</em>` : ""}`);
    }
    const sub = $("#rd-sub");
    if (data && data.status === "ok") {
      const c0 = data.centre, a = data.aircraft, age = a.fetched_at ? Math.max(0, nowS() - a.fetched_at) : null;
      const next = polledAt ? Math.max(0, Math.round((polledAt + POLL_MS - Date.now()) / 1000)) : null;
      sub.innerHTML = `centre <b>${esc(c0.label || "your location")}</b> (${esc(placeFrom(c0.source))}) · ${data.range_km} km · ADS-B ${a.status === "ok"
        ? `report ${dur(age)} old${next != null ? ` · next in ${next} s` : ""}` : `<span class="rd-bad">feed unavailable (${esc(a.error)})</span>`}`;
    }
  }

  function hud() {
    if (!data || data.status !== "ok") return;
    const n = C.filter(c => c.kind === "aircraft").length;
    $("#rd-hud-tl").innerHTML = `<b>◉ ${esc((data.centre.label || "YOUR LOCATION").toUpperCase())}</b><span>RANGE ${data.range_km} KM</span>`;
    $("#rd-hud-tr").innerHTML = `<b class="${data.aircraft.status === "ok" ? "ok" : "bad"}">${data.aircraft.status === "ok" ? "● LIVE ADS-B" : "● FEED DOWN"}</b><span>${airDown() && !n ? "aircraft unknown" : n + " aircraft"} · ${data.hazards_known === false ? "hazards unknown" : (data.events || []).length + " hazards"}</span>`;
  }

  function render() {
    if (!data) return;
    if (data.status !== "ok") { $("#rd-sub").textContent = data.note || "no location"; list(); stats(); card(); return; }
    mount.querySelectorAll("[data-rr]").forEach(b => { const on = +b.dataset.rr === data.range_km; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
    $("#rd-src").innerHTML = "Sources: " + data.sources.map(s => `${safe(s.url) ? `<a href="${safe(s.url)}" target="_blank" rel="noopener">${esc(s.name)}</a>` : esc(s.name)} (${esc(s.what)}${s.status !== "ok" ? `, ${esc(s.status)}${s.error ? " " + esc(s.error) : ""}` : ""}${s.privacy ? `; ${esc(s.privacy)}` : ""})`).join(" · ")
      + `. Polled every ${POLL_MS / 1000} s only while this panel is on screen. Solid dot = measured fix; hollow ring, vectors and CPA = estimates (dead reckoning ≤ ${DR_CAP} s).`;
    buildBg(); buildTrails(); stats(); alerts(); list(); card(); hud(); drawSector(); drawProfile(); live();
  }

  let near = false;                                            // on the way to the radar: the first sweep is fetched before anybody arrives
  async function poll() {
    clearTimeout(pollT);
    if (document.hidden || !(visible || (near && Date.now() - polledAt > 60000))) return;
    const my = ++seq;
    try {
      const q = new URLSearchParams({ range_km: range });
      if (userFix) { q.set("lat", userLat.toFixed(3)); q.set("lon", userLon.toFixed(3)); }   // eslint-disable-line no-undef
      const r = await fetch("/api/radar?" + q);
      if (my !== seq) return;
      if (r.ok) {
        const d = await r.json();
        if (my !== seq) return;
        if (typeof d.generated === "number") skew = Date.now() / 1000 - d.generated;
        data = d; polledAt = Date.now(); build(); render();
      } else $("#rd-sub").textContent = `radar: BUCS server answered HTTP ${r.status}`;
    } catch (e) { if (my === seq) $("#rd-sub").textContent = "radar: BUCS server unreachable"; }
    if (my === seq) pollT = setTimeout(poll, POLL_MS);
  }

  /* ---------- interaction ---------- */
  function select(kid, opts) {
    sel = kid || null;
    if (!sel) follow = false;
    selLast = sel ? C.find(c => c.kid === sel) || null : null;
    mount.querySelectorAll(".rd-row").forEach(b => b.classList.toggle("sel", b.dataset.k === sel));
    card(); drawSector(); drawProfile();
    if (sel && ((opts && opts.reveal) || follow)) centreRow();
  }
  function hit(list, mx, my, r) {
    let best = null, bd = r;
    for (const h of list) { const d = Math.hypot(h.x - mx, h.y - my); if (d < bd) { bd = d; best = h.c; } }
    return best;
  }
  const local = (el, e, w, h) => { const b = el.getBoundingClientRect(); return [(e.clientX - b.left) * (w / b.width), (e.clientY - b.top) * (h / b.height), b]; };

  mount.addEventListener("click", e => {
    const rr = e.target.closest("[data-rr]");
    if (rr) { range = +rr.dataset.rr; try { localStorage.setItem("radar.range", range); } catch (x) { /* private mode */ } poll(); return; }
    const rf = e.target.closest("[data-rf]");
    if (rf) { filter = rf.dataset.rf; mount.querySelectorAll("[data-rf]").forEach(b => b.classList.toggle("on", b === rf)); buildTrails(); list(); drawSector(); drawProfile(); return; }
    if (e.target.closest("#rd-secchip")) { setSector(null); return; }
    const act = e.target.closest("[data-act]");
    if (act) {
      if (act.dataset.act === "close") { select(null); cv.focus({ preventScroll: true }); }
      else if (act.dataset.act === "follow") { follow = !follow; card(); if (follow) centreRow(); const f = $("[data-act=follow]"); if (f) f.focus({ preventScroll: true }); }
      return;
    }
    const s = e.target.closest("[data-sel]");
    if (s) { select(s.dataset.sel, { reveal: true }); return; }
    const row = e.target.closest(".rd-row");
    if (row) { select(sel === row.dataset.k ? null : row.dataset.k); return; }
    if (e.target.closest("#rd-ask")) {
      const inp = document.getElementById("ask-input"); if (!inp) return;
      inp.value = "what's around me";
      inp.dispatchEvent(new Event("input", { bubbles: true }));
      const f = document.getElementById("ask-form");
      if (f) { f.scrollIntoView({ behavior: "smooth", block: "center" }); if (f.requestSubmit) f.requestSubmit(); else inp.focus(); }
    }
  });
  mount.addEventListener("keydown", e => {
    const s = e.target.closest && e.target.closest(".rd-stat[data-sel]");
    if (s && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); select(s.dataset.sel, { reveal: true }); }
  });
  function setSector(i) {
    sector = i;
    const chip = $("#rd-secchip");
    chip.hidden = sector == null; chip.textContent = sector == null ? "" : `SECTOR ${COMPASS[sector]} ×`;
    chip.setAttribute("aria-label", sector == null ? "" : `Clear the ${COMPASS[sector]} sector filter`);
    buildTrails(); list(); drawSector(); drawProfile();
  }

  cv.addEventListener("click", e => {
    if (!data || data.status !== "ok") return;
    const [mx, my] = local(cv, e, W, H), c = hit(hits, mx, my, 14);
    if (c) select(c.kid, { reveal: true });
  });
  cv.addEventListener("keydown", e => {
    if (e.key === "Escape") { if (sel) { e.preventDefault(); select(null); } return; }
    if (!["ArrowRight", "ArrowDown", "ArrowLeft", "ArrowUp"].includes(e.key) || !order.length) return;
    e.preventDefault();
    const i = order.indexOf(sel), dir = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : -1;
    select(order[i < 0 ? (dir > 0 ? 0 : order.length - 1) : (i + dir + order.length) % order.length], { reveal: true });
  });
  mount.addEventListener("keydown", e => { if (e.key === "Escape" && sel && e.target !== cv && e.target.closest(".rd-detail")) { select(null); cv.focus({ preventScroll: true }); } });
  cv.addEventListener("mousemove", e => {
    if (!data || data.status !== "ok") return;
    const [mx, my, b] = local(cv, e, W, H), c = hit(hits, mx, my, 12);
    cv.style.cursor = c ? "pointer" : "crosshair";
    hoverK = c ? c.kid : null;
    if (!c) { tip.hidden = true; return; }
    tip.hidden = false;
    const tx = mx / (W / b.width) + 12, ty = my / (H / b.height) + 8;
    tip.style.left = Math.min(tx, b.width - 200) + "px"; tip.style.top = ty + "px";
    if (c.kind === "event") {
      tip.innerHTML = `<b>${esc(c.label)}</b><br>${esc(c.type)} · ${esc(c.sev_label || "")} · ${esc(c.source || "")}<br>${Math.round(c.km)} km ${esc(c.dir)}`;
      return;
    }
    const p = place(c, nowS());
    tip.innerHTML = `<b>${esc(c.label)}</b> ${esc(c.type || "")}${c.reg ? " · " + esc(c.reg) : ""}${c.alert ? `<br><span class="rd-bad">${esc(c.alert)}</span>` : ""}<br>${ft(c.alt_ft)} ${trendIcon(c.vtrend)} · ${c.gs_kt != null ? Math.round(c.gs_kt) + " kt" : "—"} · hdg ${c.track != null ? Math.round(c.track) + "°" : "—"}<br>${Math.round(c.km)} km ${esc(c.dir)}${c.inbound ? " · heading this way" : ""}<br><em>fix ${p.age == null ? "age unknown" : dur(p.age) + " old"}${p.dt >= 1 ? ` · projected +${Math.round(p.dt)} s` : p.stale ? " · stale" : ""}</em>`;
  });
  cv.addEventListener("mouseleave", () => { tip.hidden = true; hoverK = null; });
  pcv.addEventListener("click", e => { const [mx, my] = local(pcv, e, PW, PH), c = hit(phits, mx, my, 10); if (c) select(c.kid, { reveal: true }); });
  pcv.addEventListener("mousemove", e => { const [mx, my] = local(pcv, e, PW, PH); pcv.style.cursor = hit(phits, mx, my, 10) ? "pointer" : "default"; });
  scv.addEventListener("click", e => {
    const [mx, my] = local(scv, e, SW, SW), dx = mx - SW / 2, dy = my - SW / 2, d = Math.hypot(dx, dy);
    if (d < SW * 0.16) { setSector(null); return; }
    if (d > SW / 2) return;
    const i = secOf(Math.atan2(dx, -dy) / RAD);
    setSector(sector === i ? null : i);
  });

  /* ---------- one animation loop ---------- */
  function loop(t) {
    raf = 0;
    if (!visible || document.hidden) return;
    const rm = reduce();
    if (t - lastF >= (rm ? 500 : 20)) {
      const dt = lastT ? Math.min(0.1, (t - lastT) / 1000) : 0; lastT = t; lastF = t;
      if (!rm) sweep = (sweep + dt * 90) % 360;               // one turn every 4 s
      drawScope(t);
      if (t - lastP >= 250) { lastP = t; drawProfile(); }
    }
    raf = onBeat(loop);                                        // 30 frames a second, together with the page's other drawings
  }
  let liveT = 0;                                               // 1 Hz text (fix age, projected range, next poll)
  function tick() { clearTimeout(liveT); liveT = 0; if (!visible || document.hidden) return; live(); liveT = setTimeout(tick, 1000); }
  function start() {
    if (!raf && visible && !document.hidden) { lastT = 0; raf = requestAnimationFrame(loop); }
    if (!liveT) tick();
  }

  let lastWidth = 0;
  new ResizeObserver(() => {
    const w = Math.round(mount.getBoundingClientRect().width);
    if (w && w !== lastWidth) { lastWidth = w; if (visible) size(); }
  }).observe(mount);
  new IntersectionObserver(es => {
    const v = es.some(x => x.isIntersecting);
    if (v === visible) return;
    visible = v;
    if (v) { size(); start(); poll(); } else { clearTimeout(pollT); }
  }, { rootMargin: "100px" }).observe(mount);
  new IntersectionObserver(es => { near = es[es.length - 1].isIntersecting; if (near && !visible) { if (!lastWidth) size(); poll(); } }, { rootMargin: "1600px" }).observe(mount);
  document.addEventListener("visibilitychange", () => { if (!document.hidden && visible) { start(); poll(); } });

  window.Radar = { refresh: poll, get data() { return data; }, range: r => { range = +r || range; poll(); }, select: k => select(k, { reveal: true }) };
})();
