/* SKY WINDOW (skywindow.py): what is above the operator, on the dashboard and in the phone's own page (static/mobile.js puts it there with SkyWindow.mount).
   The server computes the bodies and what is worth a look; this file turns the sky with the time and draws it. Satellites: satellite.js on the orbits of the GLOBAL MAP.
   Three ways to look: the whole sky (you lie on your back), a part of it (turned by hand), and the part behind the phone (its motion sensors, https only).
   It draws when something has changed: once a second for the satellites, on the page's beat while a hand, the phone or the clock moves it. */
(() => {
  "use strict";
  const RAD = Math.PI / 180, { sin, cos, hypot, min, max, abs, round } = Math, S = d => sin(d * RAD), C = d => cos(d * RAD), rev = x => (x % 360 + 360) % 360;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const hm = t => new Date(t * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }), cap = s => s.slice(0, 1).toUpperCase() + s.slice(1), num = n => round(n).toLocaleString("en-US");
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2], cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]], unit = a => { const l = hypot(...a) || 1; return a.map(x => x / l); };
  const sum = (a, b, k = 1) => a.map((x, i) => x + b[i] * k);

  /* ═══ the same sums as in skywindow.py; tests/test_skywindow.py compares both ═══ */
  const gmst = t => { const d = t / 86400 + 2440587.5 - 2451545; return rev(280.46061837 + 360.98564736629 * d + .000387933 * (d / 36525) ** 2); };
  function altaz(ra, dec, lat, lon, t) {
    const h = gmst(t) + lon - ra, up = S(lat) * S(dec) + C(lat) * C(dec) * C(h);
    return [Math.asin(max(-1, min(1, up))) / RAD, rev(Math.atan2(-C(dec) * S(h), S(dec) * C(lat) - C(dec) * C(h) * S(lat)) / RAD)];
  }
  const vec = (el, az) => [C(el) * S(az), C(el) * C(az), S(el)];                                      // east, north, up
  const back = v => [Math.asin(max(-1, min(1, v[2]))) / RAD, rev(Math.atan2(v[0], v[1]) / RAD)];
  const apart = (a, b) => Math.acos(max(-1, min(1, dot(a, b)))) / RAD;
  const DIRS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"], FISTS = ["", "one fist", "two fists", "three fists", "four fists", "five fists", "six fists", "seven fists", "eight fists"];
  const way = az => DIRS[Math.floor(rev(az + 22.5) / 45)];
  const spot = (el, az) => el >= 75 ? "almost straight above you" : `${el < 15 ? "low " : el >= 50 ? "high " : ""}in the ${way(az)}, about ${max(1, round(el))} ${round(el) <= 1 ? "degree" : "degrees"} up`;
  const find = (el, az) => el >= 75 ? "Look almost straight up." : el < 5 ? `Face ${way(az)}. It is just above the horizon, so you need a free view.` : `Face ${way(az)} and look ${FISTS[max(1, min(8, round(el / 10)))]} above the horizon. A fist at arm's length covers about 10 degrees.`;

  /** Where a view looks, and what is up on the screen: from direction and height, or from the angles a phone reports (W3C: Z, then X, then Y). */
  const aim = (az, alt) => ({ f: vec(alt, az), u: [-S(alt) * S(az), -S(alt) * C(az), C(alt)] });
  function phone(a, b, g, turned = 0, off = 0) {
    const x = [C(a) * C(g) - S(a) * S(b) * S(g), S(a) * C(g) + C(a) * S(b) * S(g), -C(b) * S(g)], y = [-S(a) * C(b), C(a) * C(b), S(b)], z = [C(a) * S(g) + S(a) * S(b) * C(g), S(a) * S(g) - C(a) * S(b) * C(g), C(b) * C(g)];
    const spin = v => [v[0] * C(off) + v[1] * S(off), v[1] * C(off) - v[0] * S(off), v[2]];             // off: degrees to add to the compass direction
    return { f: spin(z.map(v => -v)), u: spin(y.map((v, i) => v * C(turned) + x[i] * S(turned))), top: rev(Math.atan2(y[0], y[1]) / RAD) };
  }
  /** Stereographic: circles stay circles, shapes stay shapes. → [x to the right, y up, depth]; the horizon of the whole sky lies at 2. */
  function project(v, w) { const z = dot(v, w.f), k = 2 / max(1e-6, 1 + z); return [dot(v, w.r) * k, dot(v, w.u) * k, z]; }
  const view = w => { const f = unit(w.f), u = unit(sum(w.u, f, -dot(w.u, f))); return { f, u, r: cross(f, u) }; };

  const ago = s => s < 90 ? `${round(s)} s` : s < 5400 ? `${round(s / 60)} min` : s < 172800 ? `${round(s / 3600)} h` : `${round(s / 86400)} days`;
  const tint = bv => bv < -.1 ? "#a9c5ff" : bv < .2 ? "#dbe6ff" : bv < .6 ? "#fff8ec" : bv < 1.1 ? "#ffe3b0" : "#ffc08a";
  const PC = { mercury: "#c9c2b8", venus: "#fff6d6", mars: "#ff8a5c", jupiter: "#ffe2b8", saturn: "#f3d98b" }, WAIT = "BUCS does not answer at the moment.";
  let lib = null; const satlib = () => lib || (lib = typeof satellite !== "undefined" ? Promise.resolve() : new Promise((ok, no) => { const s = document.createElement("script"); s.src = "/static/vendor/satellite.min.js"; s.onload = ok; s.onerror = () => { lib = null; no(new Error("satellite.js")); }; document.head.append(s); }));

  function mount(host, o = {}) {
    if (!host || host.dataset.sky) return null; host.dataset.sky = "1";
    const phoneLike = matchMedia("(pointer: coarse)").matches && "ontouchstart" in window, still = matchMedia("(prefers-reduced-motion: reduce)");
    let d = null, sats = null, satSay = "", air = null, pick = "", at = null, play = 0, seen = false, mode = "all", az = 180, alt = 90, fov = 180, goal = null, hand = null, spots = [], W = 0, H = 0, queued = false, red = false, satAt = null, dead = false, lastSec = 0;
    const show = { lines: true, sats: true, air: true };
    host.innerHTML = `<div class="${o.phone ? "" : "bs-card ft-card "}sky" data-on="0">
      ${o.phone ? "" : `<div class="ft-head"><div class="ft-head-txt"><div class="ft-kicker">THE SKY OVER YOUR PLACE</div><div class="bs-title">SKY WINDOW</div><div class="bs-sub">Sun, Moon, planets, stars, satellites and aircraft: computed here, for your place, for tonight.</div></div></div>`}
      <div class="sky-bar" role="group" aria-label="How to look"><button type="button" class="sky-b" data-m="all" aria-pressed="true">WHOLE SKY</button><button type="button" class="sky-b" data-m="look" aria-pressed="false">LOOK AROUND</button>
        <button type="button" class="sky-b go" data-m="phone" aria-pressed="false" ${phoneLike ? "" : "hidden"}>POINT MY PHONE</button><span></span>
        <button type="button" class="sky-b" data-s="lines" aria-pressed="true">LINES</button><button type="button" class="sky-b" data-s="sats" aria-pressed="true">SATELLITES</button><button type="button" class="sky-b" data-s="air" aria-pressed="true">AIRCRAFT</button><button type="button" class="sky-b" data-s="red" aria-pressed="false" title="Red light keeps your eyes used to the dark">RED LIGHT</button></div>
      <p class="sky-say" role="status"></p>
      <div class="sky-main"><div class="sky-left"><div class="sky-cv"><canvas role="img" aria-label="The sky over your place. Everything in it is also in the lists."></canvas><div class="sky-zoom"><button type="button" class="sky-b" data-z="0.75" aria-label="Closer">+</button><button type="button" class="sky-b" data-z="1.333" aria-label="Wider">−</button></div><p class="sky-aim" aria-live="polite" hidden></p></div>
        <div class="sky-time"><button type="button" class="sky-b" data-t="now" aria-pressed="true">NOW</button><button type="button" class="sky-b" data-t="play" aria-pressed="false">PLAY THE NIGHT</button><b class="sky-clock">–</b><input type="range" step="60" aria-label="Time tonight"/><div class="sky-marks" aria-hidden="true"></div></div></div>
        <div class="sky-side"><div class="sky-card"></div><h4 class="sky-h">TONIGHT</h4><div class="sky-list"></div><h4 class="sky-h sky-uph">ABOVE YOU</h4><div class="sky-chips"></div></div></div>
      <p class="sky-foot" data-stays></p></div>`;
    const box = host.firstElementChild; box.dataset.mode = "all"; const $ = s => box.querySelector(s), cv = $("canvas"), sheet = document.createElement("canvas"), range = $("input[type=range]"), note = $(".sky-say");
    const put = (el, html) => { if (el._h !== html) { const f = document.activeElement, k = f && el.contains(f) ? f.dataset.k : null; el.innerHTML = el._h = html; if (k) { const b = [...el.querySelectorAll("[data-k]")].find(x => x.dataset.k === k); if (b) b.focus({ preventScroll: true }); } } };
    const now = () => Date.now() / 1000, time = () => at == null ? now() : at, tell = t => { note.textContent = t || ""; note.hidden = !t; };

    // ── what stands where, at one moment ──
    const ready = () => !!(d && d.mine && d.place);
    function radec(b, t) { const x = max(0, min(b.track.length - 1.001, (t - d.t0) / d.step)), i = Math.floor(x), p = b.track[i], q = b.track[i + 1], k = x - i; return [rev(p[0] + (rev(q[0] - p[0] + 180) - 180) * k), p[1] + (q[1] - p[1]) * k]; }
    const place = (ra, dec, t) => altaz(ra, dec, d.place.lat, d.place.lon, t), body = id => d.bodies.find(b => b.id === id), bodyAt = (id, t) => place(...radec(body(id), t), t);
    function edges(at_, h0) {                                                       // the next time it rises and sets, in a day
      const out = {}, t0 = time(); let a = at_(t0)[0] - h0;
      for (let t = t0; t < t0 + 86400 && !(out.rise && out.set); t += 600) { const b = at_(t + 600)[0] - h0; if (a > 0 !== b > 0) { let x = t, y = t + 600; while (y - x > 5) { const m = (x + y) / 2; if (at_(m)[0] - h0 > 0 === a > 0) x = m; else y = m; } out[b > 0 ? "rise" : "set"] = out[b > 0 ? "rise" : "set"] || y; } a = b; }
      return out;
    }
    function satLook(rec, t) {
      const D = new Date(t * 1000), v = satellite.propagate(rec, D); if (!v || !v.position || typeof v.position !== "object") return null;                                       // eslint-disable-line no-undef
      const g = { latitude: d.place.lat * RAD, longitude: d.place.lon * RAD, height: 0 }, l = satellite.ecfToLookAngles(g, satellite.eciToEcf(v.position, satellite.gstime(D)));      // eslint-disable-line no-undef
      const p = [v.position.x, v.position.y, v.position.z], [ra, dec] = radec(body("sun"), t), s = [C(dec) * C(ra), C(dec) * S(ra), S(dec)], along = dot(p, s);
      return { el: l.elevation / RAD, az: rev(l.azimuth / RAD), km: l.rangeSat, up: hypot(...p) - 6371, lit: along > 0 || Math.sqrt(max(0, dot(p, p) - along * along)) > 6378.137 };
    }
    function planes(t) {
      if (!air || !air.rows || at != null) return [];
      return air.rows.map(a => {                                                     // flown on in a straight line for the seconds since its last position
        const s = max(0, t - a.t), km = a.kt && a.track != null && s < 150 ? a.kt * 1.852 * s / 3600 : 0, y = (a.lat - d.place.lat) * 111.2 + km * C(a.track || 0), x = (a.lon - d.place.lon) * 111.2 * C(d.place.lat) + km * S(a.track || 0), far = hypot(x, y);
        return s < 150 ? { ...a, s, far, az: rev(Math.atan2(x, y) / RAD), el: Math.atan2(a.ft * .0003048 - far * far / 12742, max(far, .01)) / RAD } : null;
      }).filter(a => a && a.el > 3);
    }
    const stand = id => {                                                            // [height, direction] of anything that can be chosen, now on the clock of the slider
      const t = time(); if (!ready() || !id) return null; if (body(id)) return bodyAt(id, t); const s = d.stars.find(x => x[0] === id); if (s) return place(s[2], s[3], t);
      const l = d.lines.find(x => x.id === id); if (l) { let m = [0, 0, 0]; for (const i of new Set(l.pairs.flat())) m = sum(m, vec(...place(d.stars[i][2], d.stars[i][3], t))); return back(unit(m)); }
      const r = id.startsWith("sat:") && sats && sats.find(x => "sat:" + x.id === id), q = r && satLook(r.rec, t); if (q) return [q.el, q.az, q];
      const p = id.startsWith("air:") && planes(t).find(x => "air:" + x.id === id); return p ? [p.el, p.az, p] : null;
    };

    // ── drawing ──
    const kick = () => { if (queued || dead) return; queued = true; const go = () => { queued = false; frame(); }; if (typeof onBeat === "function") onBeat(go); else requestAnimationFrame(go); };      // eslint-disable-line no-undef
    let sensor = null, eye = view(aim(180, 90));
    function frame() {
      if (!host.isConnected) { stop(); return; }
      let more = false; const ms = performance.now();
      if (play) { at = min(d.night.to, at + (d.night.to - d.night.from) * min(.1, (ms - play) / 1000) / 24); play = ms; if (at >= d.night.to) playing(false); else more = true; clock(); }
      if (goal && mode !== "phone") {
        const k = still.matches ? 1 : .2, a = rev(goal.az - az + 180) - 180; az = rev(az + a * k); alt += (goal.alt - alt) * k; fov += (goal.fov - fov) * k;
        if (abs(a) + abs(goal.alt - alt) + abs(goal.fov - fov) < .4 || k === 1) { [az, alt, fov] = [goal.az, goal.alt, goal.fov]; goal = null; } else more = true;
      }
      if (mode === "phone" && sensor && sensor.w) { const k = eye.soft && !still.matches ? .28 : 1; eye = { ...view({ f: sum(eye.f.map(x => x * (1 - k)), sensor.w.f, k), u: sum(eye.u.map(x => x * (1 - k)), sensor.w.u, k) }), soft: true }; if (apart(eye.f, sensor.w.f) > .05 && k < 1) more = true; }
      else eye = view(aim(az, alt));
      paint(); if (more && seen) kick();
    }
    function sky(h) {                                                                // the colour of the air for the height of the Sun
      const a = [[-18, [4, 9, 25], [13, 27, 58]], [-9, [7, 18, 46], [26, 46, 84]], [-3, [18, 44, 92], [120, 84, 74]], [4, [34, 84, 142], [122, 156, 182]], [90, [36, 98, 168], [108, 164, 206]]];
      let i = 0; while (i < 3 && h > a[i + 1][0]) i++; const k = max(0, min(1, (h - a[i][0]) / (a[i + 1][0] - a[i][0]))), mix = n => `rgb(${a[i][n].map((x, j) => round(x + (a[i + 1][n][j] - x) * k)).join(",")})`; return [mix(1), mix(2)];
    }
    function paint() {
      W = cv.clientWidth; H = cv.clientHeight; if (!W || !H) return;
      const px = min(3, devicePixelRatio || 1), whole = mode === "all" && fov > 170; for (const c of [cv, sheet]) if (c.width !== round(W * px) || c.height !== round(H * px)) { c.width = round(W * px); c.height = round(H * px); }
      const g = sheet.getContext("2d"), css = getComputedStyle(box), acc = css.getPropertyValue("--accent").trim() || "#00d9ff", body_ = css.getPropertyValue("--font-body") || "sans-serif", disp = css.getPropertyValue("--font-display") || "sans-serif";
      g.setTransform(px, 0, 0, px, 0, 0); g.clearRect(0, 0, W, H); spots = [];
      const cx = W / 2, cy = H / 2, half = min(W, H) / 2, K = (half - 30) / (2 * Math.tan(fov * RAD / 4)), t = time(), P = v => { const p = project(v, eye); return [cx + p[0] * K, cy - p[1] * K, p[2]]; };
      const sun = ready() ? bodyAt("sun", t) : [-30, 0], [top, low] = sky(sun[0]), dark = sun[0] < -6, n = [eye.r[2], eye.u[2], eye.f[2]];
      // the sky is the inside (or, looking down, the outside) of the horizon's circle
      const f = abs(n[2]) < .002 ? .002 * (n[2] < 0 ? -1 : 1) : n[2], hx = cx + 2 * n[0] / f * K, hy = cy - 2 * n[1] / f * K, hr = 2 / abs(f) * K, ring = () => { g.beginPath(); if (f < 0) g.rect(-1, -1, W + 2, H + 2); g.arc(hx, hy, hr, 0, Math.PI * 2, f < 0); };
      if (!whole) { g.fillStyle = "#04080c"; g.fillRect(0, 0, W, H); }
      const zen = P([0, 0, 1]), shade = whole ? g.createRadialGradient(cx, cy, 0, cx, cy, 2 * K) : g.createLinearGradient(cx - n[0] * half * 1.6, cy - n[1] * half * 1.6, cx + n[0] * half * 1.6, cy + n[1] * half * 1.6);
      if (whole) { shade.addColorStop(0, top); shade.addColorStop(1, low); } else { shade.addColorStop(0, top); shade.addColorStop(1, top); }
      g.save(); ring(); g.clip("evenodd"); g.fillStyle = shade; g.fillRect(0, 0, W, H);
      if (!whole) { g.globalAlpha = .85; const w = g.createRadialGradient(hx, hy, max(0, hr * (f < 0 ? 1 : .55)), hx, hy, hr * (f < 0 ? 1.6 : 1)); w.addColorStop(f < 0 ? 0 : 1, low); w.addColorStop(f < 0 ? 1 : 0, "rgba(0,0,0,0)"); g.fillStyle = w; g.fillRect(0, 0, W, H); g.globalAlpha = 1; }
      g.restore();
      const path = (vs, from = -.35) => { let on = false; g.beginPath(); for (const v of vs) { const p = P(v); if (p[2] < from) { on = false; continue; } if (on) g.lineTo(p[0], p[1]); else g.moveTo(p[0], p[1]); on = true; } g.stroke(); };
      g.lineWidth = 1; g.strokeStyle = acc; g.setLineDash([2, 5]); g.globalAlpha = .3; for (const el of [30, 60]) path(Array.from({ length: 73 }, (_, i) => vec(el, i * 5))); g.globalAlpha = .16; for (let a = 0; a < 360; a += 45) path([0, 15, 30, 45, 60, 75, 90].map(e => vec(e, a))); g.setLineDash([]);
      g.globalAlpha = .9; g.lineWidth = 1.5; ring(); g.stroke(); g.globalAlpha = 1;
      g.textAlign = "center"; g.textBaseline = "middle";
      const LET = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]; LET.forEach((l, i) => { const p = P(vec(whole ? -3.6 : -2.4, i * 45)); if (p[2] < -.3 || !whole && (p[0] < 8 || p[0] > W - 8 || p[1] < 8 || p[1] > H - 8)) return; g.font = `${i % 2 ? 600 : 800} ${i % 2 ? 9 : 13}px ${disp}`; g.fillStyle = i % 2 ? "#7fa9c4" : acc; g.fillText(l, p[0], p[1] + (whole ? 0 : 8)); });
      if (!ready()) { blit(); return; }
      const names = [], inside = p => p[2] > -.25 && p[0] > -20 && p[0] < W + 20 && p[1] > -20 && p[1] < H + 20, near = whole ? 1 : min(2, 90 / max(30, fov));
      const spotOf = (p, id, name, r, rank, col) => { spots.push({ x: p[0], y: p[1], id, name, r }); if (rank) names.push({ x: p[0], y: p[1], name, r, rank: id === pick ? -1 : rank, col }); };
      // stars fade in with the dark, by their brightness
      const least = sun[0] > -1 ? -9 : sun[0] > -6 ? .6 : sun[0] > -12 ? 2.4 : 9, st = d.stars.map(s => { const a = place(s[2], s[3], t); return { s, a, p: P(vec(...a)) }; });
      if (show.lines && sun[0] < -4) { g.strokeStyle = "#7fb6e8"; g.lineWidth = 1; for (const l of d.lines) { const on = l.id === pick; g.globalAlpha = on ? .95 : .34; if (on) g.lineWidth = 1.8; let m = [0, 0, 0], up = 0; for (const [a, b] of l.pairs) { const A = st[a], B = st[b]; if (A.a[0] > 0 && B.a[0] > 0 && (inside(A.p) || inside(B.p))) { g.beginPath(); g.moveTo(A.p[0], A.p[1]); g.lineTo(B.p[0], B.p[1]); g.stroke(); up++; } m = sum(m, sum(vec(...A.a), vec(...B.a))); } g.lineWidth = 1; if (up) { const p = P(unit(m)); if (inside(p)) spotOf([p[0], p[1] + 14, p[2]], l.id, l.name.toUpperCase(), 0, 6, "#6f9fc9"); } } g.globalAlpha = 1; }
      for (const { s, a, p } of st) {
        if (a[0] < 0 && whole || !inside(p) || s[4] > least && s[0] !== pick) continue; const r = max(.7, 3.3 - s[4] * .72) * near; g.globalAlpha = a[0] < 0 ? .15 : a[0] < 8 ? .6 : 1; g.fillStyle = tint(s[5]);
        if (s[4] < 1.3) { const w = g.createRadialGradient(p[0], p[1], 0, p[0], p[1], r * 4); w.addColorStop(0, tint(s[5]) + "77"); w.addColorStop(1, tint(s[5]) + "00"); g.fillStyle = w; g.beginPath(); g.arc(p[0], p[1], r * 4, 0, 7); g.fill(); g.fillStyle = tint(s[5]); }
        g.beginPath(); g.arc(p[0], p[1], r, 0, 7); g.fill(); if (a[0] > 0) spotOf(p, s[0], s[1], r, s[4] < (whole ? 1.05 : 2.1) ? 4 + s[4] / 10 : 0, "#b9d3ea");
      }
      g.globalAlpha = 1;
      // the way of the chosen one through the night, with the hours on it
      const chosen = pick && !pick.startsWith("sat:") && !pick.startsWith("air:") && !d.lines.some(l => l.id === pick) ? (b => b ? x => bodyAt(pick, x) : (s => s && (x => place(s[2], s[3], x)))(d.stars.find(x => x[0] === pick)))(body(pick)) : null;
      if (chosen) {
        const a = d.night.from, b = d.night.to; g.strokeStyle = acc; g.globalAlpha = .75; g.setLineDash([4, 4]); path(Array.from({ length: 73 }, (_, i) => chosen(a + (b - a) * i / 72)).filter(x => x[0] > -1).map(x => vec(...x))); g.setLineDash([]);
        const h0 = new Date(a * 1000); h0.setMinutes(60, 0, 0); g.fillStyle = "#a8cbe4"; g.font = `600 10px ${body_}`; for (let x = h0 / 1000; x < b; x += 3600) { const q = chosen(x), p = P(vec(...q)); if (q[0] < 1 || !inside(p)) continue; g.beginPath(); g.arc(p[0], p[1], 1.8, 0, 7); g.fill(); if (new Date(x * 1000).getHours() % 2 === 0) g.fillText(hm(x).slice(0, 2), p[0] + 11, p[1] - 6); }
        g.globalAlpha = 1;
      }
      if (sats && show.sats) {
        if (!satAt || abs(satAt.t - t) > .9 || satAt.n !== sats.length) satAt = { t, n: sats.length, list: sats.map(r => ({ r, q: satLook(r.rec, t) })).filter(x => x.q && x.q.el > 0) };
        const sel = sats.find(x => "sat:" + x.id === pick); if (sel) { g.strokeStyle = "#ffb347"; g.globalAlpha = .8; g.setLineDash([4, 4]); path(Array.from({ length: 61 }, (_, i) => satLook(sel.rec, t + (i - 30) * 24)).filter(q => q && q.el > 0).map(q => vec(q.el, q.az))); g.setLineDash([]); g.globalAlpha = 1; }
        for (const { r, q } of satAt.list) {
          const p = P(vec(q.el, q.az)); if (!inside(p)) continue; const iss = r.id === "25544", eye_ = dark && q.lit, on = "sat:" + r.id === pick; if (r.group === "starlink" && !on && !eye_) continue;
          g.globalAlpha = eye_ || iss || on ? 1 : .38; g.strokeStyle = g.fillStyle = iss ? "#ffb347" : "#c8a6ff"; const z = iss ? 5 : r.group === "starlink" ? 1.4 : 2.6; g.lineWidth = 1.4; g.beginPath(); g.moveTo(p[0], p[1] - z); g.lineTo(p[0] + z, p[1]); g.lineTo(p[0], p[1] + z); g.lineTo(p[0] - z, p[1]); g.closePath(); if (eye_) g.fill(); else g.stroke();
          spotOf(p, "sat:" + r.id, iss ? "ISS" : r.name, z, iss ? 1.5 : on ? 1 : 0, iss ? "#ffcf8f" : "#d9c4ff"); g.globalAlpha = 1;
        }
      }
      if (show.air) for (const a of planes(t)) {
        const p = P(vec(a.el, a.az)), q = P(vec(...back(unit(sum(vec(a.el, a.az).map(x => x * hypot(a.far, a.ft * .0003048)), [S(a.track || 0), C(a.track || 0), 0], .6))))); if (!inside(p)) continue; const w = Math.atan2(q[1] - p[1], q[0] - p[0]);
        g.save(); g.translate(p[0], p[1]); g.rotate(w); g.fillStyle = red ? "#fff" : "#50fa7b"; g.beginPath(); g.moveTo(7, 0); g.lineTo(-5, 4.5); g.lineTo(-2.5, 0); g.lineTo(-5, -4.5); g.closePath(); g.fill(); g.restore(); spotOf(p, "air:" + a.id, a.name, 6, a.el > 25 ? 5 : 0, red ? "#fff" : "#9dfbb5");
      }
      for (const b of d.bodies) {
        const a = bodyAt(b.id, t), p = P(vec(...a)); if (a[0] < -.8 && whole || !inside(p)) continue; const down = a[0] < -.8; g.globalAlpha = down ? .25 : 1;
        if (b.kind === "sun") { const r = 11 * near, w = g.createRadialGradient(p[0], p[1], r * .4, p[0], p[1], r * 4.2); w.addColorStop(0, "rgba(255,238,170,.95)"); w.addColorStop(.25, "rgba(255,205,95,.5)"); w.addColorStop(1, "rgba(255,190,80,0)"); g.fillStyle = w; g.beginPath(); g.arc(p[0], p[1], r * 4.2, 0, 7); g.fill(); g.fillStyle = "#fff3c4"; g.beginPath(); g.arc(p[0], p[1], r, 0, 7); g.fill(); spotOf(p, b.id, "Sun", r, 1, "#ffe9a8"); }
        else if (b.kind === "moon") { const r = 11 * near; luna(g, p, r, b, a, t, P); spotOf(p, b.id, "Moon", r, 1, "#eef4ff"); }
        else {
          const r = max(2.6, 4.6 - b.mag * .55) * near, seen_ = sun[0] < (b.mag < -3 ? -1 : -5); if (!seen_) g.globalAlpha *= .45; const w = g.createRadialGradient(p[0], p[1], 0, p[0], p[1], r * 3.4); w.addColorStop(0, PC[b.id] + "88"); w.addColorStop(1, PC[b.id] + "00"); g.fillStyle = w; g.beginPath(); g.arc(p[0], p[1], r * 3.4, 0, 7); g.fill();
          g.fillStyle = PC[b.id]; g.beginPath(); g.arc(p[0], p[1], r, 0, 7); g.fill(); if (b.id === "saturn") { g.strokeStyle = PC.saturn; g.lineWidth = 1.2; g.beginPath(); g.ellipse(p[0], p[1], r * 2, r * .62, -.35, 0, 7); g.stroke(); } spotOf(p, b.id, b.name, r, 2, "#ffeccb");
        }
        g.globalAlpha = 1;
      }
      const s = pick && spots.find(x => x.id === pick), pic = d.lines.some(l => l.id === pick); if (s && !pic) { g.strokeStyle = "#fff"; g.lineWidth = 1.6; g.beginPath(); g.arc(s.x, s.y, max(9, s.r + 6), 0, 7); g.stroke(); }
      else if (pick && !s && !whole) arrow(g, P, half, acc);
      // names, the important ones first; none covers another one or leaves the picture
      const taken = spots.filter(x => body(x.id)).map(x => [x.x - x.r, x.y - x.r, x.x + x.r, x.y + x.r]); for (const m of names.sort((a, b) => a.rank - b.rank)) {
        g.font = `600 ${m.rank < 3 ? 13 : 11}px ${body_}`; const w = g.measureText(m.name).width; if (m.rank < 0) m.r += 4; let ok = null;
        for (const [x, y] of [[m.x, m.y + m.r + 11], [m.x, m.y - m.r - 9], [m.x + m.r + 7 + w / 2, m.y], [m.x - m.r - 7 - w / 2, m.y]]) { const q = [x - w / 2 - 2, y - 7, x + w / 2 + 2, y + 7]; if (q[0] < 2 || q[2] > W - 2 || q[1] < 2 || q[3] > H - 2 || taken.some(o_ => q[0] < o_[2] && q[2] > o_[0] && q[1] < o_[3] && q[3] > o_[1])) continue; ok = [x, y, q]; break; }
        if (!ok) continue; taken.push(ok[2]); g.lineWidth = 3; g.strokeStyle = "rgba(2,8,16,.75)"; g.strokeText(m.name, ok[0], ok[1]); g.fillStyle = m.col; g.fillText(m.name, ok[0], ok[1]);
      }
      if (mode === "phone") { g.strokeStyle = "#fff"; g.globalAlpha = .7; g.lineWidth = 1.2; g.beginPath(); g.arc(cx, cy, 24, 0, 7); g.moveTo(cx - 34, cy); g.lineTo(cx - 24, cy); g.moveTo(cx + 24, cy); g.lineTo(cx + 34, cy); g.moveTo(cx, cy - 34); g.lineTo(cx, cy - 24); g.moveTo(cx, cy + 24); g.lineTo(cx, cy + 34); g.stroke(); g.globalAlpha = 1; }
      if (whole && zen) { g.fillStyle = acc; g.globalAlpha = .6; g.fillRect(zen[0] - 3, zen[1] - .5, 6, 1); g.fillRect(zen[0] - .5, zen[1] - 3, 1, 6); g.globalAlpha = 1; }
      middle(cx, cy); blit();
    }
    /** The Moon as it looks from here: its bright side turned to the Sun, the shadow line half an ellipse. Larger than true. */
    function luna(g, p, r, b, a, t, P) {
      const m = vec(...a), s = vec(...bodyAt("sun", t)), q = P(unit(sum(m, unit(sum(s, m, -dot(s, m))), .02))), w = Math.atan2(q[1] - p[1], q[0] - p[0]), k = max(0, min(1, b.lit / 100));
      g.save(); g.translate(p[0], p[1]); g.rotate(w); g.fillStyle = "#26313f"; g.beginPath(); g.arc(0, 0, r, 0, 7); g.fill(); g.fillStyle = "#f4f1e4"; g.beginPath(); g.arc(0, 0, r, -Math.PI / 2, Math.PI / 2); g.ellipse(0, 0, r * abs(1 - 2 * k), r, 0, Math.PI / 2, -Math.PI / 2, k < .5); g.fill(); g.restore();
    }
    function arrow(g, P, half, col) {                                                // the chosen one is outside of the picture: this way
      const s = stand(pick); if (!s) return; const v = vec(s[0], s[1]), x = dot(v, eye.r), y = dot(v, eye.u), l = hypot(x, y) || 1, X = W / 2 + x / l * (half - 26), Y = H / 2 - y / l * (half - 26);
      g.save(); g.translate(X, Y); g.rotate(Math.atan2(-y, x)); g.fillStyle = col; g.beginPath(); g.moveTo(16, 0); g.lineTo(-8, 10); g.lineTo(-3, 0); g.lineTo(-8, -10); g.closePath(); g.fill(); g.restore();
    }
    function blit() { const c = cv.getContext("2d"); c.setTransform(1, 0, 0, 1, 0, 0); c.clearRect(0, 0, cv.width, cv.height); c.drawImage(sheet, 0, 0); if (red) { c.globalCompositeOperation = "multiply"; c.fillStyle = "#ff3b1f"; c.fillRect(0, 0, cv.width, cv.height); c.globalCompositeOperation = "destination-in"; c.drawImage(sheet, 0, 0); c.globalCompositeOperation = "source-over"; } }
    /** What the middle of the picture shows, in words, while the phone or a hand turns it. */
    function middle(cx, cy) {
      const el = $(".sky-aim"); if (mode === "all") { el.hidden = true; return; }
      const [e, a] = back(eye.f), s = spots.map(x => [hypot(x.x - cx, x.y - cy), x]).filter(x => x[0] < 46).sort((x, y) => x[0] - (y[1].r > 2.5 ? -8 : 0) - y[0] + (x[1].r > 2.5 ? -8 : 0))[0], lost = mode === "phone" && sensor && !sensor.hasNorth && !sensor.lined, text = lost ? `Direction not known, ${e < -2 ? "below the horizon" : max(0, round(e / 5) * 5) + " degrees up"}` : `${s ? s[1].name + " · " : ""}${cap(way(a))}, ${e < -2 ? "below the horizon" : max(0, round(e / 5) * 5) + " degrees up"}`;
      el.hidden = false; if (el.textContent !== text) el.textContent = text;
    }

    // ── the lists beside it ──
    function card() {
      const t = time(), s = stand(pick), el = $(".sky-card"); if (!ready()) return put(el, "");
      if (!pick) return put(el, `<h4 class="sky-h">PRESS ANYTHING IN THE SKY</h4><p>${mode === "all" ? "The middle is straight above you, the edge is the horizon. East is on the left, because you look up: hold the picture over your head with N to the north." : "Turn the sky with your finger or the mouse."}</p>`);
      const b = body(pick), st = d.stars.find(x => x[0] === pick), l = d.lines.find(x => x.id === pick), q = s && s[2], sun = bodyAt("sun", t)[0]; let name, what, text = [];
      if (!s) { put(el, `<h4 class="sky-h">${esc(pickName)}</h4><p>${pick.startsWith("air:") ? "It is no longer among the aircraft that BUCS holds." : "It is not known where it stands now."}</p>`); return; }
      if (b) { name = b.name; what = b.kind === "moon" ? `${b.phase}, ${round(b.lit)} percent lit` : b.kind === "sun" ? "our star" : `planet, brightness ${b.mag}`; }
      else if (st) { name = st[1]; what = `star${st[6] ? " of " + st[6] : ""}, brightness ${st[4]}`; } else if (l) { name = l.name; what = "constellation"; }
      else if (pick.startsWith("sat:")) { const r = sats.find(x => "sat:" + x.id === pick); name = r.id === "25544" ? "The space station ISS" : r.name; what = `satellite, ${num(q.up)} km high, ${num(q.km)} km from you`; }
      else { name = q.name; what = `${q.type ? q.type + ", " : ""}${num(q.ft)} ft high, ${num(hypot(q.far, q.ft * .0003048))} km from you`; }
      const h = s[0], up = h > (b ? b.h0 : 0), sat = pick.startsWith("sat:"), plane = pick.startsWith("air:"), late = at == null ? "now" : `at ${hm(t)}`;
      text.push(up ? `${cap(spot(max(0, h), s[1]))} ${late}.` : `Below the horizon ${late}.`);
      if (sat && up) text.push(q.lit ? sun < -6 ? "The Sun shines on it and your sky is dark: it can be seen without binoculars if it is large." : "Your sky is too bright to see it." : "It is in the shadow of the Earth, so it cannot be seen.");
      else if (plane) text.push(`Its last position is ${ago(q.s)} old, so this is an estimate. From ${q.from}.`);
      else if (pick === "sun") text.push(b.hint); else if (up && (pick === "moon" || sun < -6 || b && b.mag < -3 && sun < -2)) text.push(find(h, s[1]));
      else if (up) text.push("The sky is too bright to see it.");
      const hint = pick === "sun" ? "" : b ? b.hint : st ? d.hints[pick] : l ? l.hint : ""; if (hint) text.push(hint);
      if (pick === "sat:25544") { const n = d.iss; if (n.next) text.push(n.next); if (n.say) text.push(n.say); if (n.known && !n.next && !n.say) text.push("In the next five days it does not come by while your sky is dark and the Sun still shines on it."); }
      if (!sat && !plane && !l) { const x = edges(b ? y => bodyAt(pick, min(y, d.t0 + (b.track.length - 1) * d.step)) : y => place(st[2], st[3], y), b ? b.h0 : -.566), day = y => new Date(y * 1000).toDateString() === new Date(now() * 1000).toDateString() ? hm(y) : `${new Date(y * 1000).toLocaleDateString("en-GB", { weekday: "short" })} ${hm(y)}`; const e = up ? [["SETS", x.set], ["RISES", x.rise]] : [["RISES", x.rise], ["SETS", x.set]]; text.edges = e.filter(y => y[1]).map(y => `<span><i>${y[0]}</i>${day(y[1])}</span>`).join("") || `<span>${up ? "It does not set here." : "It does not rise here."}</span>`; }
      const fix = mode === "phone" && sensor && sensor.w && up && !plane && !sat ? `<button type="button" class="sky-b" data-a="there" data-k="there">I SEE IT IN THE MIDDLE: LINE UP</button>` : "";
      put(el, `<h4 class="sky-name">${esc(name)}</h4><small>${esc(what)}</small><p>${text.map(esc).join(" ")}</p>${text.edges ? `<div class="sky-edges">${text.edges}</div>` : ""}<div class="sky-row">${mode === "phone" ? "" : `<button type="button" class="sky-b" data-a="turn" data-k="turn">TURN TO IT</button>`}${fix}<button type="button" class="sky-b" data-a="none" data-k="none">CLOSE</button></div>`);
    }
    let pickName = "";
    function lists() {
      if (!ready()) { put($(".sky-list"), ""); put($(".sky-chips"), ""); return; }
      const cloud = x => x.clouds == null ? "" : `<em>${x.clouds} % cloud</em>`;
      put($(".sky-list"), d.tonight.map((x, i) => `<button type="button" class="sky-it ${x.kind}" data-i="${i}" data-k="i${i}"><b>${hm(x.best)}</b><span><strong>${esc(x.title)}</strong>${esc(x.text)}${cloud(x)}</span></button>`).join("") || `<p class="sky-dim">${d.night.kind === "light" ? "The Sun does not set here in the next 24 hours." : "Nothing bright is left to see before sunrise."}</p>`);
      const t = time(), sun = bodyAt("sun", t)[0], up = [...d.bodies.map(b => [b.id, b.name, bodyAt(b.id, t), b.mag]), ...(sun < -4 ? d.stars.filter(s => s[4] < 1.3).map(s => [s[0], s[1], place(s[2], s[3], t), s[4]]) : [])].filter(x => x[2][0] > 0).sort((a, b) => a[3] - b[3]);
      const iss = show.sats && sats && sats.find(x => x.id === "25544"), q = iss && satLook(iss.rec, t); if (q) up.push(["sat:25544", q.el > 0 ? "ISS" : "ISS, below the horizon", [q.el, q.az]]);
      $(".sky-uph").textContent = at == null ? "ABOVE YOU NOW" : `ABOVE YOU AT ${hm(t)}`; put($(".sky-chips"), up.map(x => `<button type="button" class="sky-chip${x[0] === pick ? " on" : ""}" data-p="${esc(x[0])}" data-k="p${esc(x[0])}">${esc(x[1])}${x[2][0] > 0 ? `<i>${round(x[2][0])}°</i>` : ""}</button>`).join(""));
    }
    function clock() { $(".sky-clock").textContent = hm(time()); range.value = String(at == null ? max(+range.min, min(+range.max, now())) : at); $("[data-t=now]").setAttribute("aria-pressed", String(at == null)); }
    function playing(on) { play = on ? performance.now() : 0; $("[data-t=play]").setAttribute("aria-pressed", String(!!on)); $("[data-t=play]").textContent = on ? "STOP" : "PLAY THE NIGHT"; if (!on) { lists(); card(); } }
    function all() {
      box.dataset.on = ready() ? "1" : "0"; if (!d) return;
      if (!d.mine) tell(d.say || WAIT); else if (!d.place) { note.hidden = false; put(note, `${esc(d.say)} ${o.phone ? "" : `<button type="button" class="sky-b" data-a="place" data-k="place">SET MY PLACE</button>`}`); }
      if (!ready()) { put($(".sky-foot"), ""); lists(); card(); kick(); return; }
      if (note._h) { note._h = undefined; tell(""); }
      const n = d.night, m = body("moon"); [range.min, range.max] = [String(round(n.from)), String(round(n.to))];
      const mark = (t, s) => { const k = (t - n.from) / (n.to - n.from) * 100; return `<span style="left:${k.toFixed(1)}%" class="${k < 8 ? "l" : k > 92 ? "r" : ""}">${s} ${hm(t)}</span>`; };
      put($(".sky-marks"), n.kind === "night" ? mark(n.from, "SUNSET") + mark(n.to, "SUNRISE") : mark(n.from, "NOW") + mark(n.to, ""));
      const basis = d.place.basis === "exact" ? "" : d.place.basis === "centre" ? ", centre of the place" : ", an estimate from your internet address";
      put($(".sky-foot"), `For ${esc(d.place.name)}${basis}. ${d.night.kind === "night" ? `Sunset ${hm(n.from)}, sunrise ${hm(n.to)}. ` : ""}The Moon is ${/quarter/.test(m.phase) ? "at " : ""}${esc(m.phase)}, ${round(m.lit)} percent lit. ${esc(d.clouds.say)} ${sats ? `Satellites: ${sats.length} orbits from ${esc(d.sats.provider)}, fetched ${ago(now() - (d.sats.from || now()))} ago. ` : esc(satSay || d.sats.why || "") + " "}${air && !air.known ? esc(air.say) : ""} Sun, Moon, planets and stars stand right to about a degree. Sizes are not to scale.${d.elsewhere ? " The hours are those of this device's clock, not of the place." : ""}`);
      clock(); lists(); card(); kick();
    }

    // ── what the operator does ──
    function choose(id, name) { pick = id; const b = ready() && (body(id) || d.lines.find(x => x.id === id)); pickName = name || (b && b.name) || id; lists(); card(); kick(); }
    function turnTo(id) { const s = stand(id); if (!s) return; if (mode === "phone") return; setMode("look", false); goal = { az: s[1], alt: max(8, min(88, s[0])), fov: 80 }; kick(); }
    function setMode(m, aim_ = true) {
      if (m !== "phone" && mode === "phone") sensorOff(); mode = m; for (const b of box.querySelectorAll("[data-m]")) b.setAttribute("aria-pressed", String(b.dataset.m === m)); box.dataset.mode = m;
      if (aim_ && m === "all") goal = { az: 180, alt: 90, fov: 180 }; if (aim_ && m === "look" && (fov > 120 || alt > 85)) goal = { az: alt > 85 ? 180 : az, alt: 32, fov: 90 }; card(); kick();
    }
    box.addEventListener("click", e => {
      const b = e.target.closest("button"); if (!b) return; const x = b.dataset;
      if (x.m === "phone") { if (mode === "phone") setMode("look"); else sensorOn(); } else if (x.m) setMode(x.m);
      else if (x.s === "red") { red = !red; box.classList.toggle("red", red); b.setAttribute("aria-pressed", String(red)); kick(); } else if (x.s) { show[x.s] = !show[x.s]; b.setAttribute("aria-pressed", String(show[x.s])); lists(); kick(); }
      else if (x.z) { if (mode === "all") setMode("look"); const f = goal ? goal.fov : fov; if (mode === "phone") { fov = max(25, min(120, fov * +x.z)); } else goal = { az, alt, ...goal, fov: max(25, min(140, f * +x.z)) }; kick(); }
      else if (x.t === "now") { playing(false); at = null; clock(); lists(); card(); kick(); } else if (x.t === "play") { if (!ready()) return; if (play) playing(false); else { if (at == null || at >= d.night.to - 60) at = d.night.from; playing(true); clock(); kick(); } }
      else if (x.p) choose(x.p, b.firstChild.textContent); else if (x.i) { const i = d.tonight[+x.i]; playing(false); at = i.best; clock(); choose(i.id === "iss" ? "sat:25544" : i.id, i.title); if (mode === "look") turnTo(pick); }
      else if (x.a === "none") { pick = ""; lists(); card(); kick(); } else if (x.a === "turn") turnTo(pick); else if (x.a === "place") { if (typeof execDashCmd === "function") execDashCmd("weather", "click"); }      // eslint-disable-line no-undef
      else if (x.a === "there") { const s = stand(pick); if (s && sensor && sensor.w) { sensor.fix = rev(sensor.fix + s[1] - back(sensor.w.f)[1]); sensor.lined = true; feel(sensor.last); said(); tell(`Lined up on ${pickName}. The other things now stand right to a few degrees, until the compass drifts.`); } }
    });
    range.addEventListener("input", () => { playing(false); at = +range.value; clock(); lists(); card(); kick(); });
    cv.addEventListener("pointerdown", e => { hand = { x: e.clientX, y: e.clientY, x0: e.clientX, y0: e.clientY, moved: false }; if (mode !== "all") { try { cv.setPointerCapture(e.pointerId); } catch (x) { /* an old browser */ } } });
    cv.addEventListener("pointermove", e => {
      if (!hand) { const p = under(e); cv.style.cursor = p ? "pointer" : mode === "look" ? "grab" : ""; cv.title = p ? p.name : ""; return; }
      if (hypot(e.clientX - hand.x0, e.clientY - hand.y0) > 7) hand.moved = true; if (mode === "look" && hand.moved) { goal = null; const k = fov / min(W, H); az = rev(az - (e.clientX - hand.x) * k / max(.35, C(alt))); alt = max(-20, min(89, alt + (e.clientY - hand.y) * k)); kick(); } hand.x = e.clientX; hand.y = e.clientY;
    });
    const under = e => { const r = cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top, most = e.pointerType === "touch" ? 30 : 17; return spots.map(p => [hypot(p.x - x, p.y - y) - min(8, p.r), p]).filter(p => p[0] < most).sort((a, b) => a[0] - b[0]).map(p => p[1])[0]; };
    cv.addEventListener("pointerup", e => { const h = hand; hand = null; if (!h || h.moved) return; const p = under(e); if (p) choose(p.id, p.name); else if (pick) { pick = ""; lists(); card(); kick(); } });
    cv.addEventListener("pointercancel", () => { hand = null; });

    // ── the phone's own sensors ──
    const HAND = "Turn the sky with your finger instead.";
    async function sensorOn() {
      const D = window.DeviceOrientationEvent; if (!window.isSecureContext) { setMode("look"); tell(`A phone opens its motion sensors only on an https address. Open BUCS over the Tailscale address (https://….ts.net). ${HAND}`); return; }
      if (!D) { setMode("look"); tell(`This browser has no motion sensors. ${HAND}`); return; }
      if (typeof D.requestPermission === "function") { let r = ""; try { r = await D.requestPermission(); } catch (e) { r = "no"; } if (r !== "granted") { setMode("look"); tell(`The iPhone did not allow the motion sensors. Close BUCS completely and open it again to be asked once more. ${HAND}`); return; } }
      sensorOff(); sensor = { w: null, abs: false, off: 0, fix: 0, hasNorth: false, acc: null, lined: false, got: 0, last: null }; fov = 75; setMode("phone", false); tell("Waiting for the motion sensors…");
      addEventListener("deviceorientationabsolute", feel); addEventListener("deviceorientation", feel); try { sensor.lock = navigator.wakeLock && await navigator.wakeLock.request("screen"); } catch (e) { /* the screen may go dark: no harm */ }
      const mine = sensor; setTimeout(() => { if (sensor === mine && !mine.got) { setMode("look"); tell(`This device tells no movement: it has no motion sensors, or the browser keeps them closed. ${HAND}`); } else if (sensor === mine) said(); }, 1800);
    }
    function sensorOff() { removeEventListener("deviceorientationabsolute", feel); removeEventListener("deviceorientation", feel); if (sensor) { if (sensor.lock) sensor.lock.release().catch(() => {}); if (sensor.w) { const [e, a] = back(eye.f); az = a; alt = max(-20, min(89, e)); } sensor = null; tell(""); } }
    function feel(e) {
      const s = sensor; if (!s || !e || e.beta == null || e.gamma == null) return; const abs_ = e.type === "deviceorientationabsolute" || e.absolute === true; if (s.abs && !abs_) return; if (abs_ && !s.abs) { s.abs = s.hasNorth = true; s.off = 0; }
      s.got++; s.last = e; const turned = (screen.orientation && screen.orientation.angle) || window.orientation || 0, a = e.alpha || 0;
      if (typeof e.webkitCompassHeading === "number" && e.webkitCompassHeading >= 0) {                // iPhone: the compass tells where the upper edge points, and that is only meant well while the phone lies rather flat
        s.acc = e.webkitCompassAccuracy; const flat = abs(e.beta) < 50 && abs(e.gamma) < 40; if (s.acc >= 0 && (flat || !s.hasNorth)) { const o_ = rev(e.webkitCompassHeading - phone(a, e.beta, e.gamma).top); s.off = s.hasNorth ? rev(s.off + (rev(o_ - s.off + 180) - 180) * .15) : o_; s.hasNorth = flat || s.hasNorth; }
      }
      s.w = phone(a, e.beta, e.gamma, turned, s.off + s.fix); if (s.got === 4) said(); kick();
    }
    function said() {
      const s = sensor; if (!s || s.lined) return;
      if (!s.hasNorth) tell(s.acc != null ? "The compass is not calibrated yet. Move the phone in the shape of an 8, and hold it flat for a moment. Up and down is right already, the direction is not." : "This phone tells no compass direction. Up and down is right, the direction is not: turn until something you know is in the middle, choose it, and press LINE UP.");
      else tell(`${s.acc != null ? `The phone says its compass is right to about ${max(1, round(s.acc))} degrees. ` : "The phone does not say how exact its compass is. "}It points to magnetic north, which is a few degrees off true north in many places and more in some. Metal near it turns it. If the picture is off, choose something you see, hold it in the middle, and press LINE UP.`);
    }

    // ── the data ──
    const stops = []; function stop() { dead = true; sensorOff(); stops.splice(0).forEach(f => f()); }
    function watch(u, s, got) {
      if (window.bucsLine) { stops.push(window.bucsLine.watch(u, s, got)); return; }
      const ask = () => { if (!document.hidden) fetch(u).then(r => r.json().then(j => got(j, r.status))).then(null, () => got(null)); }, i = setInterval(ask, s * 1000); ask(); stops.push(() => clearInterval(i));
    }
    async function orbits() {
      if (sats || !ready()) return; let j = null; try { j = await (await fetch("/api/globalmap/layer/satellites")).json(); await satlib(); } catch (e) { j = null; }
      if (!j || !j.sats || !j.sats.length) { satSay = d.sats.why || "Satellites are not known now."; if (!dead) setTimeout(() => { if (seen && !dead) orbits(); }, 20000); return; }
      sats = j.sats.map(s => { try { return { id: String(s.id), name: s.name, group: s.group, rec: satellite.twoline2satrec(s.l1, s.l2) }; } catch (e) { return null; } }).filter(Boolean); satAt = null; all();      // eslint-disable-line no-undef
    }
    function start() {
      if (stops.length || dead) return;
      watch("/api/skywindow", 60, (j, status) => { if (j && j.detail === "Not Found" || status === 404) { if (!d) tell("This part starts after BUCS itself has been restarted."); return; } if (!j || j.ok !== true) { if (!d) tell((j && j.error) || WAIT); return; } d = j; all(); if (ready()) orbits(); if (ready() && !airOn) { airOn = true; watch("/api/skywindow/air", 15, x => { if (x && x.ok) { air = x; kick(); } }); } });
      const i = setInterval(() => { if (!host.isConnected) { stop(); return; } if (!seen || document.hidden || !ready()) return; if (at == null) kick(); if (now() - lastSec > 10) { lastSec = now(); if (at == null) { clock(); lists(); card(); } } }, 1000); stops.push(() => clearInterval(i));
    }
    let airOn = false; const rest = () => { stops.splice(0).forEach(f => f()); airOn = false; };
    if ("IntersectionObserver" in window) new IntersectionObserver(es => { seen = es[es.length - 1].isIntersecting; if (dead) return; if (seen) { start(); kick(); } else rest(); }, { rootMargin: "80px" }).observe(host); else { seen = true; start(); }
    if ("ResizeObserver" in window) new ResizeObserver(kick).observe(cv); kick();
    return { stop, choose, turnTo, setMode, feel: e => { if (!sensor) sensor = { w: null, abs: false, off: 0, fix: 0, hasNorth: false, acc: null, lined: false, got: 0, last: null }; if (mode !== "phone") { fov = 75; setMode("phone", false); } feel(e); }, spots: () => spots, state: () => ({ mode, az, alt, fov, at, pick, look: back(eye.f), sensor: sensor && { off: sensor.off, fix: sensor.fix, hasNorth: sensor.hasNorth } }) };
  }
  window.SkyWindow = { mount, math: { gmst, altaz, vec, back, aim, phone, project, view, way, spot, find } };
  const here = document.getElementById("skywindow-mount"); if (here) window.SkyWindow.here = mount(here);
})();
