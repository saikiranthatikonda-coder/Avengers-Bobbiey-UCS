/* MOVEMENT PATTERNS · v11 (movement.py, tracks.py, adsbgate.py)
   SKY · STORMS · SATELLITES · SHIPS share one map (a canvas of its own: no tiles, no key, one drawing). MY CAMERA and MY RHYTHM are the owner's own and off at first.
     solid    a position as it was broadcast or published, and the line between two of them
     hollow   a straight line drawn on from the last position: an estimate, with the circle that held nine of ten positions so far
   Nothing is asked while the section is off the screen. The drawing runs on the page's own beat, 30 times a second only while a replay runs. */
(function () {
  "use strict";
  const mount = document.getElementById("movement-mount");
  if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const link = u => (typeof safeHttpUrl === "function" ? safeHttpUrl(u) : null);                                                        // eslint-disable-line no-undef
  const say = t => window.askBucs && window.askBucs(t);
  const RAD = Math.PI / 180, TAU = Math.PI * 2, still = matchMedia("(prefers-reduced-motion: reduce)");
  const two = n => String(n).padStart(2, "0"), clock = t => { const d = new Date(t * 1000); return `${two(d.getHours())}:${two(d.getMinutes())}`; };
  const stamp = t => new Date(t * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false });
  const ago = t => { if (!t) return "never"; const s = Math.max(0, now() - t); return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 172800 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} days ago`; };
  const span = s => s < 90 ? `${s} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${Math.round(s / 3600)} h`;
  const hm = m => m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${two(m % 60)}`;
  const num = (v, d = 0) => v == null ? "–" : (+v).toLocaleString([], { maximumFractionDigits: d });
  const kmh = kt => num(kt * 1.852) + " km/h", both = (kt, d = 0) => `${num(kt, d)} knots, ${kmh(kt)}`, sails = s => s.odd ? "not plausible" : s.kt == null ? "not said" : both(s.kt, 1);
  const dist = v => v < 0.05 ? "less than 0.1 km" : num(v, 1) + " km";
  const COMP = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"], comp = d => d == null ? "–" : COMP[Math.round(((d % 360) + 360) % 360 / 45) % 8];
  const keep = (k, v) => { try { if (v === undefined) return localStorage.getItem("mv." + k); localStorage.setItem("mv." + k, v); } catch (e) { return null; } };
  const C = { cyan: "#00d9ff", orange: "#ff8c2f", white: "#ffffff", dim: "#5d86a4", mild: "#39ffb0", yellow: "#ffd84d", red: "#ff3b5c", violet: "#c89bff" };
  const TABS = [["sky", "SKY"], ["storms", "STORMS"], ["sats", "SATELLITES"], ["ships", "SHIPS"], ["camera", "MY CAMERA"], ["rhythm", "MY RHYTHM"]];
  const SURE = { measured: "MEASURED", possible: "POSSIBLE", estimate: "ESTIMATE" };
  const S = { tab: TABS.some(t => t[0] === keep("tab")) ? keep("tab") : "sky", src: "mil", hours: +keep("hours") || 3, d: null, sky: null, storms: null, ships: null, sats: null, own: null,
    cur: null, play: false, speed: 60, sel: null, one: null, ways: false, hour: null, skew: 0, old: false, on: false };
  const now = () => Date.now() / 1000 - S.skew;

  mount.innerHTML = `
  <div class="bs-card ft-card mv-card">
    <div class="ft-head">
      <div class="ft-head-txt">
        <div class="ft-kicker">HOW THINGS MOVED · WHAT REPEATS · HOW WRONG A STRAIGHT LINE IS</div>
        <div class="bs-title">MOVEMENT PATTERNS</div>
        <div class="bs-sub" id="mv-sub">Reading the kept tracks…</div>
      </div>
      <div class="ft-actions"><button type="button" class="mv-gate" id="mv-gate" aria-expanded="false" title="The daily allowance of adsb.lol, shared by radar, military picture and trips"><i><b></b></i><span>–</span></button></div>
    </div>
    <form class="mv-key" id="mv-key" data-own hidden autocomplete="off"></form>
    <div class="ft-tabs mv-tabs" role="tablist" aria-label="What moves">${TABS.map(([k, n]) => `<button type="button" role="tab" data-tab="${k}">${n}</button>`).join("")}</div>
    <div class="mv-stage" id="mv-stage">
      <div class="mv-left">
        <div class="mv-tools" id="mv-tools"></div>
        <div class="mv-map" id="mv-map">
          <canvas class="mv-bg" aria-hidden="true"></canvas><canvas class="mv-fg" tabindex="0"></canvas>
          <div class="mv-zoom"><button type="button" data-z="1" aria-label="Closer">+</button><button type="button" data-z="-1" aria-label="Farther">−</button><button type="button" data-z="0" aria-label="The whole picture">⌂</button></div>
          <div class="mv-when" id="mv-when"></div><div class="mv-legend" id="mv-legend"></div><div class="mv-tip" id="mv-tip" hidden></div>
          <div class="mv-empty" id="mv-empty" hidden></div>
        </div>
        <div class="mv-bar" id="mv-bar">
          <button type="button" class="mv-play" id="mv-play" aria-label="Play the replay">▶</button>
          <input type="range" id="mv-slide" min="0" max="1000" value="1000" step="1" aria-label="Moment of the replay"/>
          <button type="button" class="cmd-btn" id="mv-live">LIVE</button>
          <div class="mv-seg" id="mv-speed" role="group" aria-label="Speed of the replay"></div>
          <div class="mv-seg" id="mv-span" role="group" aria-label="Length of the replay"></div>
        </div>
      </div>
      <div class="mv-side"><div class="mv-detail" id="mv-detail" hidden></div><div class="mv-h" id="mv-list-h"></div><div class="mv-list" id="mv-list"></div></div>
    </div>
    <div class="mv-duo" id="mv-duo"><div class="mv-box" id="mv-box-a"></div><div class="mv-box" id="mv-box-b"></div></div>
    <div class="mv-own" id="mv-own" data-stays hidden></div>
    <div class="ft-note" id="mv-src"></div>
  </div>`;
  const $ = s => mount.querySelector(s);
  const bg = $(".mv-bg"), fg = $(".mv-fg"), bx = bg.getContext("2d"), fx = fg.getContext("2d"), box = $("#mv-map");

  /* ── the map: degrees to pixels, the middle's own cosine across. One rule for a town and for the world. ── */
  let W = 0, H = 0, dpr = 1, dirty = true, bgDirty = true, land = null, fine = null, fineAsked = false, spots = [];
  const V = { lat: 18, lon: 20, k: 3 };                                 // k = pixels for one degree of latitude
  const cosV = () => Math.max(0.3, Math.cos(V.lat * RAD));
  const wrap = d => ((d + 540) % 360 + 360) % 360 - 180;
  const X = lon => W / 2 + wrap(lon - V.lon) * cosV() * V.k, Y = lat => H / 2 - (lat - V.lat) * V.k;
  const least = () => Math.max(W / (360 * cosV()), H / 180) * 0.98;
  function see(lat, lon, k) {
    V.k = Math.min(900, Math.max(k, least())); V.lon = wrap(lon);
    const room = 90 - H / 2 / V.k; V.lat = room <= 0 ? 0 : Math.max(-room, Math.min(room, lat));
    V.k = Math.max(V.k, least()); bgDirty = dirty = true;
    if (V.k > 12) finer();
  }
  function fit(pts, pad = 1.35, most = 260) {
    if (!pts.length) return home();
    const o0 = pts[0][1]; let a = 90, b = -90, c = 180, d = -180;
    for (const p of pts) { const o = wrap(p[1] - o0); a = Math.min(a, p[0]); b = Math.max(b, p[0]); c = Math.min(c, o); d = Math.max(d, o); }
    const lat = (a + b) / 2, cs = Math.max(0.3, Math.cos(lat * RAD));
    see(lat, o0 + (c + d) / 2, Math.min(most, H / Math.max(0.05, (b - a) * pad), W / Math.max(0.05, (d - c) * cs * pad)));
  }
  function home() {
    if (S.tab === "sky" && S.src === "air" && place()) return see(place().lat, place().lon, H / 4.2);
    if (S.tab === "ships") return fit([[59.0, 18.0], [65.9, 29.6]], 1.08);
    if (S.tab === "storms" && S.storms) { const a = S.storms.storms.filter(s => s.active); if (a.length) return fit(a.flatMap(s => s.pts.map(p => [p[1], p[2]])).concat(a.flatMap(s => s.ahead.map(p => [p.lat, p.lon]))), 1.5, 40); }
    if (S.tab === "sky" && W < 560) return see(42, 20, H / 95);                                   // the whole world would be a stripe there, most of it sea
    see(16, S.tab === "storms" ? 100 : 25, 0);
  }
  const place = () => S.d && S.d.place;
  function pathOf(geo) { const p = new Path2D(); for (const poly of geo) for (const ring of poly) { let q = null; const xs = ring.map(([x]) => q = q == null ? x : x + 360 * Math.round((q - x) / 360)), off = -360 * Math.round((Math.min(...xs) + Math.max(...xs)) / 720); ring.forEach(([, y], i) => i ? p.lineTo(xs[i] + off, y) : p.moveTo(xs[i] + off, y)); } return p; }      // Russia and Fiji go on beyond 180 degrees
  const polys = g => g.type === "Polygon" ? [g.coordinates] : g.type === "MultiPolygon" ? g.coordinates : g.type === "GeometryCollection" ? g.geometries.flatMap(polys) : [];
  async function world() {
    if (land || typeof topojson === "undefined") return;                                                                                // eslint-disable-line no-undef
    try { const t = await (await fetch("/static/vendor/land-110m.json")).json(), f = topojson.feature(t, t.objects.land); land = pathOf((f.features || [f]).flatMap(x => polys(x.geometry))); bgDirty = true; } catch (e) { /* the map stays a grid */ }      // eslint-disable-line no-undef
  }
  async function finer() {
    if (fineAsked || typeof topojson === "undefined") return; fineAsked = true;                                                          // eslint-disable-line no-undef
    try {
      const t = await (await fetch("/static/vendor/countries-50m.json")).json(), f = topojson.feature(t, t.objects.countries);            // eslint-disable-line no-undef
      const m = topojson.mesh(t, t.objects.countries, (a, b) => a !== b), b = new Path2D();                                               // eslint-disable-line no-undef
      for (const l of m.coordinates) l.forEach(([x, y], i) => i ? b.lineTo(x, y) : b.moveTo(x, y));
      fine = { land: pathOf(f.features.flatMap(x => polys(x.geometry))), lines: b }; bgDirty = true;
    } catch (e) { fineAsked = false; }
  }
  function size() {
    const r = box.getBoundingClientRect(); if (!r.width) return;
    dpr = Math.min(2, devicePixelRatio || 1); const w = Math.round(r.width), h = Math.round(r.height);
    if (w === W && h === H && bg.width === Math.round(w * dpr)) return;
    const first = !W; W = w; H = h;
    for (const c of [bg, fg]) { c.width = Math.round(W * dpr); c.height = Math.round(H * dpr); }
    if (first) home(); else see(V.lat, V.lon, V.k);
    charts();
  }
  function drawBg() {
    bgDirty = false; const c = bx, near = V.k > 12 && fine, cs = cosV();
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    const g = c.createRadialGradient(W / 2, H / 2, 40, W / 2, H / 2, Math.max(W, H) * 0.7); g.addColorStop(0, "#06182a"); g.addColorStop(1, "#02070f"); c.fillStyle = g; c.fillRect(0, 0, W, H);
    for (const o of [-360, 0, 360]) {
      const x0 = W / 2 + (o - V.lon) * cs * V.k; if (x0 + 361 * cs * V.k < 0 || x0 - 361 * cs * V.k > W) continue;      // a ring lies around the middle of its own map: Europe with Asia starts at 180 degrees and was left out on a phone
      c.setTransform(dpr * cs * V.k, 0, 0, -dpr * V.k, dpr * x0, dpr * (H / 2 + V.lat * V.k));
      const l = near ? fine.land : land; if (!l) continue;
      c.fillStyle = "#0b2438"; c.fill(l, "evenodd"); c.lineWidth = 1.1 / V.k; c.strokeStyle = "rgba(0,217,255,.42)"; c.stroke(l);
      if (near) { c.lineWidth = 0.8 / V.k; c.strokeStyle = "rgba(255,140,47,.34)"; c.stroke(fine.lines); }
    }
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    const step = [30, 20, 10, 5, 2, 1, 0.5, 0.2].find(s => s * V.k < 150) || 0.1, nd = step < 1 ? 1 : 0;
    c.strokeStyle = "rgba(0,217,255,.09)"; c.lineWidth = 1; c.fillStyle = "rgba(120,170,200,.6)"; c.font = "9px 'Share Tech Mono', monospace"; c.beginPath();
    for (let a = Math.ceil((V.lat - H / 2 / V.k) / step) * step; a < V.lat + H / 2 / V.k; a += step) { if (Math.abs(a) > 90) continue; const y = Math.round(Y(a)) + .5; c.moveTo(0, y); c.lineTo(W, y); if (y > 44 && y < H - 30) c.fillText(`${Math.abs(a).toFixed(nd)}°${a < 0 ? "S" : a > 0 ? "N" : ""}`, 5, y - 3); }
    const half = W / 2 / V.k / cs;
    for (let o = Math.ceil((V.lon - half) / step) * step; o < V.lon + half; o += step) { const x = Math.round(W / 2 + (o - V.lon) * cs * V.k) + .5; c.moveTo(x, 0); c.lineTo(x, H); }
    c.stroke();
  }

  /* ── drawing what moves ── */
  function line(pts, col, w, a) {                                       // pts: [lat, lon]; a line never runs across the whole map at the date line
    fx.beginPath(); let px = null;
    for (const p of pts) { const x = X(p[1]), y = Y(p[0]); if (px == null || Math.abs(x - px) > 180 * cosV() * V.k) fx.moveTo(x, y); else fx.lineTo(x, y); px = x; }
    fx.globalAlpha = a; fx.strokeStyle = col; fx.lineWidth = w; fx.stroke(); fx.globalAlpha = 1;
  }
  function arrow(x, y, dir, r, col, a = 1) {
    fx.save(); fx.translate(x, y); fx.globalAlpha = a; fx.fillStyle = col;
    if (dir == null) { fx.beginPath(); fx.arc(0, 0, r * .55, 0, TAU); fx.fill(); }
    else { fx.rotate(dir * RAD); fx.beginPath(); fx.moveTo(0, -r); fx.lineTo(r * .68, r * .8); fx.lineTo(0, r * .35); fx.lineTo(-r * .68, r * .8); fx.closePath(); fx.fill(); }
    fx.restore();
  }
  function ring(lat, lon, km, col, a, dash) {
    const x = X(lon), y = Y(lat), r = km / 111.2 * V.k; fx.globalAlpha = a; fx.strokeStyle = col; fx.lineWidth = 1.4; fx.setLineDash(dash || []); fx.beginPath(); fx.arc(x, y, Math.max(r, 9), 0, TAU); fx.stroke(); fx.setLineDash([]); fx.globalAlpha = 1; return [x, y, Math.max(r, 9)];
  }
  function word(t, x, y, col, big) {
    fx.font = `${big ? 700 : 500} ${big ? 11 : 10}px 'Share Tech Mono', monospace`; const w = fx.measureText(t).width; x = Math.max(4, Math.min(W - w - 6, x)); y = Math.max(46, Math.min(H - 30, y));
    fx.globalAlpha = .82; fx.fillStyle = "#020b14"; fx.fillRect(x - 3, y - 10, w + 6, 14); fx.globalAlpha = 1; fx.fillStyle = col; fx.fillText(t, x, y);
  }
  const mix = (a, b, f) => a + (b - a) * f, glide = (a, b, f) => a + wrap(b - a) * f;
  function onward(lat, lon, dir, km) {
    const d = km / 6371, b = dir * RAD, p = lat * RAD, q = Math.asin(Math.sin(p) * Math.cos(d) + Math.cos(p) * Math.sin(d) * Math.cos(b));
    return [q / RAD, wrap(lon + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(p), Math.cos(d) - Math.sin(p) * Math.sin(q)) / RAD)];
  }
  function km(a, b, c, d) { const p = a * RAD, q = c * RAD, h = Math.sin((q - p) / 2) ** 2 + Math.cos(p) * Math.cos(q) * Math.sin((d - b) * RAD / 2) ** 2; return 12742 * Math.asin(Math.min(1, Math.sqrt(h))); }
  /* where something was at t: between two positions on the line, after the last one still for `gap` seconds; otherwise nowhere */
  function at(segs, t, gap) {
    for (let i = segs.length - 1; i >= 0; i--) {
      const s = segs[i]; if (t < s[0][0]) continue;
      let a = 0, b = s.length - 1; if (t >= s[b][0]) return t - s[b][0] <= gap ? { p: s[b], q: null, lat: s[b][1], lon: s[b][2], s, i: b, age: t - s[b][0] } : null;
      while (b - a > 1) { const m = (a + b) >> 1; if (s[m][0] <= t) a = m; else b = m; }
      const p = s[a], q = s[b], f = (t - p[0]) / (q[0] - p[0] || 1); return { p, q, f, lat: mix(p[1], q[1], f), lon: glide(p[2], q[2], f), s, i: a, age: 0 };
    }
    return null;
  }
  const range = () => { const n = now(); if (S.tab === "sats") return [n - 3 * 3600, n + 24 * 3600]; if (S.tab === "storms") { const s = S.storms && S.storms.storms; return [s && s.length ? Math.min(...s.map(x => x.pts[0][0])) : n - 60 * 86400, n]; } return [n - S.hours * 3600, n]; };
  const start = () => S.tab === "sats" ? now() : S.tab === "sky" && S.sky && S.sky.objs.length ? Math.max(range()[0], Math.min(...S.sky.objs.map(o => o.p[0][0][0]))) : range()[0];      // a replay begins with the first look, not in the gap before it
  const when = () => S.cur == null ? now() : S.cur;
  const errOf = (src, alt) => { const b = src === "air" ? alt == null ? null : alt < 12000 ? "low" : alt <= 25000 ? "mid" : "high" : src === "mil" ? "mil" : "sea"; return ((S.d && S.d.errors) || []).filter(e => e.src === src && e.band === b && e.p90 != null); };
  const pats = v => ((S.d && S.d.patterns) || []).filter(p => p.view === v && (v !== "sky" || (p.src === S.src || p.kind === "more" || p.kind === "fewer")));
  let phase = 0;

  function drawSky(t) {
    const d = S.sky; if (!d) return; const tail = S.src === "mil" ? 2700 : 600, live = S.cur == null, marked = new Set(live ? pats("sky").map(p => p.k) : []);
    if (S.ways) for (const w of (S.d.ways || {})[S.src] || []) { const [a, o] = [w.lat, w.lon], q = onward(a, o, w.dir, (S.src === "mil" ? 55 : 14)), z = onward(a, o, w.dir + 180, (S.src === "mil" ? 55 : 14)), th = Math.min(9, 1.5 + w.n / 8); line([z, q], C.violet, th, .5); arrow(X(q[1]), Y(q[0]), w.dir, th + 4, C.violet, .85); spots.push({ x: X(o), y: Y(a), r: 12, tip: `${w.n} aircraft flew ${comp(w.dir)} here on ${w.days} days` }); }
    if (live) for (const p of pats("sky")) if (p.lat != null) { const r = ring(p.lat, p.lon, p.r_km || 0, C.orange, .55 + .3 * Math.sin(phase), [6, 5]); spots.push({ x: r[0], y: r[1], r: 12, pat: p.id, tip: p.title }); }
    let n = 0;
    for (const o of d.objs) {
      const h = at(o.p, t, live ? d.gap : 60); if (!h) continue; n++;
      const x = X(h.lon), y = Y(h.lat), me = S.sel === o.k, hot = marked.has(o.k), col = me ? C.white : hot ? C.orange : C.cyan;
      if (x > -60 && x < W + 60 && y > -60 && y < H + 60) {
        const pts = [[h.lat, h.lon]]; for (let i = h.i; i >= 0 && t - h.s[i][0] < tail; i--) pts.push([h.s[i][1], h.s[i][2]]);
        if (pts.length > 1) { line(pts, col, me ? 2.2 : 1.1, me ? .9 : .32); if (pts.length > 3) line(pts.slice(0, Math.ceil(pts.length / 2.5)), col, me ? 2.6 : 1.5, me ? 1 : .6); }
        const dir = h.q && h.q[5] != null && h.p[5] != null ? glide(h.p[5], h.q[5], h.f) : h.p[5];
        arrow(x, y, dir, me ? 9 : hot ? 7.5 : S.src === "mil" ? 5.5 : 6, col, h.age > 60 ? .6 : 1);
        spots.push({ x, y, r: 10, k: o.k, tip: `${o.l}${o.t ? " · " + o.t : ""}${h.p[3] != null ? " · " + num(h.p[3]) + " ft" : ""}` });
      }
      if (me) selected(o, h, t, live);
    }
    S.shown = n;
  }
  function selected(o, h, t, live) {
    const all = S.one && S.one.k === o.k ? S.one.p : o.p; for (const s of all) line(s.filter(p => p[0] <= t).map(p => [p[1], p[2]]), C.cyan, 1.2, .55);
    const p = h.p, err = errOf(S.src, p[3]);
    if (p[4] == null || p[5] == null || p[4] < 30) return;
    if (live) {                                                          // straight on from the last position, as far as an error is known
      let far = 0, lx = X(p[2]), ly = Y(p[1]); const cap = S.src === "air" ? (p[3] != null && p[3] < 12000 ? 60 : 180) : 600;
      for (const e of err) if (e.s <= cap) { const q = onward(p[1], p[2], p[5], p[4] * 1.852 * e.s / 3600); far = q; ring(q[0], q[1], e.p90, C.yellow, .55, [3, 4]); const x = X(q[1]), y = Y(q[0]); if (Math.hypot(x - lx, y - ly) > 60) { word(`+${span(e.s)}, within ${dist(e.p90)}`, x + 12, y - 12, C.yellow); lx = x; ly = y; } }
      if (far) { fx.setLineDash([5, 5]); line([[p[1], p[2]], far], C.yellow, 1.4, .9); fx.setLineDash([]); }
    } else if (h.q) {                                                    // the replay knows what came next: the line, and how far it was off
      const q = onward(p[1], p[2], p[5], p[4] * 1.852 * (h.q[0] - p[0]) / 3600), off = km(q[0], q[1], h.q[1], h.q[2]);
      fx.setLineDash([5, 5]); line([[p[1], p[2]], q], C.yellow, 1.4, .9); line([q, [h.q[1], h.q[2]]], C.red, 1.6, .95); fx.setLineDash([]);
      fx.strokeStyle = C.yellow; fx.beginPath(); fx.arc(X(q[1]), Y(q[0]), 5, 0, TAU); fx.stroke(); word(`${dist(off)} off after ${span(h.q[0] - p[0])}`, X(q[1]) + 9, Y(q[0]) + 4, C.red);
    }
  }
  const windCol = k => k == null ? C.dim : k < 34 ? C.cyan : k < 64 ? C.yellow : k < 96 ? C.orange : C.red;
  function drawStorms(t) {
    const d = S.storms; if (!d) return;
    for (const s of d.storms) {
      const me = S.sel === s.id, segs = [s.pts], h = at(segs, t, S.cur == null ? 36 * 3600 : 12 * 3600), gone = s.pts.filter(p => p[0] <= t);
      if (!gone.length) continue; const a = me || s.active || S.cur != null && h ? 1 : d.active || S.sel ? .32 : .75;
      line(s.pts.map(p => [p[1], p[2]]), C.dim, 1, .3 * a + (me ? .3 : 0));
      for (let i = 1; i < gone.length; i++) line([[gone[i - 1][1], gone[i - 1][2]], [gone[i][1], gone[i][2]]], windCol(gone[i][3]), me ? 3 : 2.2, a);
      if (h && h.q) line([[h.p[1], h.p[2]], [h.lat, h.lon]], windCol(h.p[3]), 2.4, a);
      if (me) for (const p of gone) { fx.fillStyle = windCol(p[3]); fx.beginPath(); fx.arc(X(p[2]), Y(p[1]), 3, 0, TAU); fx.fill(); spots.push({ x: X(p[2]), y: Y(p[1]), r: 6, storm: s.id, tip: `${stamp(p[0])}${p[3] != null ? " · " + num(p[3]) + " kt" : ""}` }); }
      const e = h || { lat: gone[gone.length - 1][1], lon: gone[gone.length - 1][2], p: gone[gone.length - 1] }, x = X(e.lon), y = Y(e.lat);
      if (h) { fx.save(); fx.translate(x, y); fx.rotate((e.lat < 0 ? 1 : -1) * phase * .6); fx.strokeStyle = windCol(e.p[3]); fx.lineWidth = 2.4; fx.beginPath(); fx.arc(0, 0, 6, 0, TAU); for (const q of [0, Math.PI]) { fx.moveTo(7 * Math.cos(q), 7 * Math.sin(q)); fx.quadraticCurveTo(13 * Math.cos(q + .5), 13 * Math.sin(q + .5), 14 * Math.cos(q + 1.25), 14 * Math.sin(q + 1.25)); } fx.stroke(); fx.restore(); word(s.name.replace(/^Tropical (Cyclone|Storm|Depression) /, ""), x + 17, y - 12, C.white, true); }
      else if (me) word(s.name, x + 10, y + 4, C.white, true);
      spots.push({ x, y, r: 16, storm: s.id, tip: `${s.name} · ${stamp(e.p[0])}` });
      if (S.cur == null && s.ahead.length && (me || s.active)) {
        fx.setLineDash([5, 5]); line([[e.p[1], e.p[2]], ...s.ahead.map(q => [q.lat, q.lon])], C.yellow, 1.4, .9); fx.setLineDash([]); let lx = x, ly = y;
        for (const q of s.ahead) { const ax = X(q.lon), ay = Y(q.lat); if (q.p90) ring(q.lat, q.lon, q.p90, C.yellow, .4, [3, 5]); if (q.p50) ring(q.lat, q.lon, q.p50, C.yellow, .8, [2, 3]); if ((me || V.k > 9) && Math.hypot(ax - lx, ay - ly) > 24) { word(`+${q.h} h, estimate`, ax + 10, ay + 5, C.yellow); lx = ax; ly = ay; } }
      }
    }
  }
  /* ── satellites: SGP4 in the page, from published elements ── */
  function spot(rec, t) {
    const d = new Date(t * 1000), v = satellite.propagate(rec, d); if (!v || !v.position || typeof v.position !== "object") return null;                                             // eslint-disable-line no-undef
    const g = satellite.eciToGeodetic(v.position, satellite.gstime(d)), a = g.latitude / RAD, o = wrap(g.longitude / RAD); return isFinite(a) && isFinite(o) ? { lat: a, lon: o, h: g.height, v: Math.hypot(v.velocity.x, v.velocity.y, v.velocity.z) } : null;      // eslint-disable-line no-undef
  }
  const epoch = l1 => { const y = +l1.slice(18, 20), d = +l1.slice(20, 32); return Date.UTC(y < 57 ? 2000 + y : 1900 + y, 0, 1) / 1000 + (d - 1) * 86400; };      // two-digit year and day of the year: https://celestrak.org/NORAD/documentation/tle-fmt.php
  async function loadSats() {
    const d = await get("/api/globalmap/layer/satellites"); if (!d || !d.sats || !d.sats.length) { S.satWait = d && d.status === "error" ? "CelesTrak and AMSAT give no answer now." : "Fetching the orbit data…"; panels(); return; }
    if (typeof satellite === "undefined") await new Promise((ok, no) => { const s = document.createElement("script"); s.src = "/static/vendor/satellite.min.js"; s.onload = ok; s.onerror = no; document.head.append(s); });
    const rows = d.sats.map(s => { try { return { id: String(s.id), name: s.name, group: s.group, at: epoch(s.l1), rec: satellite.twoline2satrec(s.l1, s.l2) }; } catch (e) { return null; } }).filter(Boolean);      // eslint-disable-line no-undef
    S.sats = { rows, from: d.fetched_at, provider: (d.meta || {}).provider || "CelesTrak" }; S.satWait = "";
    if (S.tab === "sats" && !S.sel) { const i = rows.find(r => r.id === "25544") || rows[0]; if (i) pick(i.id); }
    panels(); dirty = true;
  }
  function passes(rec, p) {                                              // the next 24 hours, more than 10 degrees above the horizon
    const out = [], g = { latitude: p.lat * RAD, longitude: p.lon * RAD, height: 0 }, t0 = now(); let cur = null;
    const look = t => { const d = new Date(t * 1000), v = satellite.propagate(rec, d); if (!v || !v.position || typeof v.position !== "object") return null; const l = satellite.ecfToLookAngles(g, satellite.eciToEcf(v.position, satellite.gstime(d))); return { el: l.elevation / RAD, az: (l.azimuth / RAD + 360) % 360 }; };      // eslint-disable-line no-undef
    for (let t = t0; t < t0 + 86400 && out.length < 6; t += 20) {
      const l = look(t); if (!l) return out;
      if (l.el > 10) { if (!cur) cur = { t, el: 0, az: l.az }; if (l.el > cur.el) { cur.el = l.el; cur.top = t; } cur.end = t; cur.to = l.az; } else if (cur) { out.push(cur); cur = null; }
    }
    return out;
  }
  let satAt = { t: 0, list: [] };
  function drawSats(t) {
    if (!S.sats) return;
    if (Math.abs(satAt.t - t) > .9) satAt = { t, list: S.sats.rows.map(r => ({ r, q: spot(r.rec, t) })).filter(x => x.q) };
    for (const { r, q } of satAt.list) { const x = X(q.lon), y = Y(q.lat), me = r.id === S.sel; fx.globalAlpha = r.group === "starlink" ? .35 : .85; fx.fillStyle = me ? C.white : r.group === "stations" ? C.orange : C.violet; fx.beginPath(); fx.arc(x, y, me ? 5 : r.group === "starlink" ? 1.4 : 2.3, 0, TAU); fx.fill(); fx.globalAlpha = 1; spots.push({ x, y, r: 8, sat: r.id, tip: `${r.name} · ${num(q.h)} km up` }); }
    const s = S.sats.rows.find(r => r.id === S.sel), q = s && spot(s.rec, t); if (!q) return;
    const path = (a, b) => { const o = []; for (let m = a; m <= b; m += 1.5) { const p = spot(s.rec, t + m * 60); if (p) o.push([p.lat, p.lon]); } return o; };
    line(path(-50, 0), C.cyan, 1.4, .5); fx.setLineDash([7, 5]); line(path(0, 100), C.yellow, 1.6, .9); fx.setLineDash([]);
    ring(q.lat, q.lon, 6371 * Math.acos(6371 / (6371 + q.h)), C.cyan, .35, [2, 5]); word(s.name, X(q.lon) + 10, Y(q.lat) - 8, C.white, true);
    const h = place(); if (h) { arrow(X(h.lon), Y(h.lat), null, 9, C.mild); word("here", X(h.lon) + 8, Y(h.lat) + 4, C.mild); }
  }
  const SHIP = { "passenger ship": C.mild, "cargo ship": C.cyan, tanker: C.orange, "fishing boat": C.yellow };
  function drawShips() {
    const d = S.ships; if (!d) return; const hot = new Set(pats("ships").map(p => p.k));
    if (S.one && S.sel) for (const s of S.one.p) line(s.map(p => [p[1], p[2]]), C.cyan, 1.8, .8);
    for (const s of d.rows) {
      const x = X(s.lon), y = Y(s.lat); if (x < -9 || x > W + 9 || y < -9 || y > H + 9) continue; const me = S.sel === s.k, moves = s.kt != null && s.kt >= .5, col = me ? C.white : SHIP[s.type] || C.violet;
      if (moves && s.dir != null) { const q = onward(s.lat, s.lon, s.dir, s.kt * 1.852 / 6); line([[s.lat, s.lon], q], col, 1, .55); }
      arrow(x, y, moves ? s.dir : null, me ? 9 : 5.5, col, moves ? 1 : .55); if (hot.has(s.k)) ring(s.lat, s.lon, 0, C.orange, .8, [4, 4]);
      spots.push({ x, y, r: 9, k: s.k, tip: `${s.label} · ${s.type} · ${s.odd || s.kt == null ? "speed " + sails(s) : sails(s)}` });
    }
  }
  function draw() {
    if (bgDirty) drawBg(); spots = []; fx.setTransform(dpr, 0, 0, dpr, 0, 0); fx.clearRect(0, 0, W, H); fx.lineJoin = fx.lineCap = "round"; const t = when();
    ({ sky: drawSky, storms: drawStorms, sats: drawSats, ships: drawShips }[S.tab] || (() => {}))(t);
    const h = place(); if (h && S.tab === "sky" && S.src === "air") { arrow(X(h.lon), Y(h.lat), null, 9, C.mild); word("here", X(h.lon) + 8, Y(h.lat) + 4, C.mild); }
    dirty = false;
  }
  let lastF = 0, lastT = 0;
  function frame() {
    if (!W || mapless() || document.hidden) return; const n = performance.now(), dt = Math.min(.2, (n - lastF) / 1000);
    if (S.play) { const b = range()[1]; S.cur = (S.cur == null || S.cur >= b - 1 && S.tab !== "sats" ? start() : S.cur) + dt * S.speed * (S.tab === "storms" ? 720 : 1); if (S.cur >= b) { S.cur = S.tab === "sats" ? b : null; S.play = false; bar(); } dirty = true; }
    lastF = n; if (!still.matches) phase = n / 420;
    if (dirty || n - lastT > (still.matches ? 1000 : 240)) { lastT = n; draw(); head(); }
  }
  const mapless = () => S.tab === "camera" || S.tab === "rhythm";

  /* ── words around the map ── */
  function head() {
    const [a, b] = range(), t = when(), live = S.cur == null, sl = $("#mv-slide");
    $("#mv-when").innerHTML = live ? `<i class="mv-dot"></i>${S.tab === "storms" ? oldList(S.storms) ? `LIST FROM ${esc(oldList(S.storms).toUpperCase())}` : "LATEST POSITIONS" : `${S.tab === "sats" ? "NOW" : "LIVE"} · ${clock(t)}`}` : `${S.tab === "sats" && t > now() ? "COMPUTED FOR" : "REPLAY"} · ${esc(stamp(t))}`;
    if (document.activeElement !== sl || S.play) sl.value = Math.round((t - a) / (b - a) * 1000);
    sl.setAttribute("aria-valuetext", live ? "now" : stamp(t)); $("#mv-live").classList.toggle("on", live);
  }
  const seg = (id, list, cur) => { const e = $(id), h = list.map(([v, n]) => `<button type="button" data-v="${v}" aria-pressed="${String(v) === String(cur)}">${n}</button>`).join(""); if (e._h !== h) { e.innerHTML = h; e._h = h; } e.hidden = !list.length; };
  function bar() {
    $("#mv-bar").hidden = S.tab === "ships"; $(".mv-left").classList.toggle("tall", S.tab === "ships"); $("#mv-play").textContent = S.play ? "❚❚" : "▶"; $("#mv-play").setAttribute("aria-label", S.play ? "Pause the replay" : "Play the replay");
    seg("#mv-speed", [[60, "×1"], [300, "×5"], [1200, "×20"]], S.speed); seg("#mv-span", S.tab === "sky" ? [[1, "1 H"], [3, "3 H"], [12, "12 H"], [24, "24 H"]] : [], S.hours);
  }
  function tools() {
    const sky = S.tab === "sky", b = (d, n, on, t) => `<button type="button" ${d} aria-pressed="${!!on}" title="${esc(t)}">${n}</button>`;
    $("#mv-tools").innerHTML = sky ? (S.d && S.d.mine ? b(`data-src="mil"`, "WORLD · MILITARY", S.src === "mil", "Military aircraft that transmit, worldwide") + b(`data-src="air"`, "AROUND HERE", S.src === "air", "All aircraft the radar has seen around its place") : "") + b("data-ways", "COMMON ROUTES", S.ways, "Where many different aircraft flew the same way on several days") : "";
    const L = { sky: [["▲", C.cyan, "position and track"], ["▲", C.orange, "in a pattern"], ["◌", C.yellow, "straight on, estimate"], ...(S.ways ? [["▬", C.violet, "common route"]] : [])], storms: [["●", C.cyan, "wind below 63 km/h"], ["●", C.yellow, "63 to 118"], ["●", C.orange, "119 to 177"], ["●", C.red, "178 and more"], ["◌", C.yellow, "straight on, estimate"]],
      sats: [["●", C.orange, "stations"], ["●", C.violet, "others"], ["●", C.dim, "Starlink, a sample"], ["┅", C.yellow, "next 100 minutes"]], ships: [["▲", C.cyan, "cargo"], ["▲", C.orange, "tanker"], ["▲", C.mild, "passenger"], ["▲", C.yellow, "fishing"], ["▲", C.violet, "other"]] }[S.tab] || [];
    $("#mv-legend").innerHTML = L.map(([i, c, n]) => `<span><i style="color:${c}">${i}</i>${n}</span>`).join("");
    fg.setAttribute("aria-label", { sky: "Map of aircraft tracks", storms: "Map of storm paths", sats: "Map of satellites", ships: "Map of ships" }[S.tab] + ". Arrow keys move it, plus and minus zoom. Everything on it is in the list beside it.");
  }
  function gate() {
    const g = S.d && S.d.gate, b = $("#mv-gate"); if (!g) return;
    b.querySelector("i b").style.width = Math.round(g.left / g.limit * 100) + "%"; b.classList.toggle("low", g.left / g.limit < .15 || !!g.wait_until); b.querySelector("span").textContent = g.wait_until ? `adsb.lol: wait until ${clock(g.wait_until)}` : `${num(g.left)} of ${num(g.limit)} requests left`;
    const f = $("#mv-key"); if (f.hidden || f.contains(document.activeElement) || f.key && f.key.value) return;      // a typed key stays
    f.innerHTML = `<div class="mv-key-t"><b>THE DAILY ALLOWANCE OF ADSB.LOL</b><p>Used today: ${g.by.map(x => `${esc(x.who)} ${num(x.n)}`).join(" · ")}. New requests at ${clock(g.resets_at)}. The radar looks every ${span(g.radar_every_s)} now, the military picture every ${span(g.mil_every_s)} while nobody looks.${g.refused ? ` adsb.lol refused ${many(g.refused, "request")} today: another program behind your internet address may use the same allowance.` : ""}</p>
      <p>${g.key_refused ? "adsb.lol refused your key. BUCS goes on without it. " : ""}A free key gives more: <a href="${esc(link(g.url) || "")}" target="_blank" rel="noopener noreferrer">how to get one ↗</a>. It stays on this PC and is never shown again.</p></div>
      ${S.d.mine ? `<div class="mv-key-f"><input type="password" name="key" autocomplete="off" spellcheck="false" maxlength="200" placeholder="${g.key ? "A key is saved" : "Your adsb.lol key"}" aria-label="Your adsb.lol key"/><select name="plan" aria-label="Kind of key"><option value="adhoc">free key · 1,000 a day</option><option value="feeder">feeder key · 7,200 a day</option><option value="anonymous">anonymous key · 500 a day</option></select><button class="cmd-btn" type="submit">SAVE</button>${g.key ? `<button class="cmd-btn" type="button" data-nokey>REMOVE</button>` : ""}</div>` : ""}`;      // eslint-disable-line no-undef
    if (g.key) f.plan.value = g.plan;
  }
  function empty(t) { const e = $("#mv-empty"); e.hidden = !t; e.innerHTML = t || ""; }
  const chip = p => `<em class="mv-sure ${esc(p.sure)}">${SURE[p.sure] || ""}</em>`;
  const card = p => `<button type="button" class="mv-p${S.sel && S.sel === p.k ? " on" : ""}" data-pat="${esc(p.id)}"><span class="mv-p-h"><b>${esc(p.title)}</b>${chip(p)}</span><span class="mv-p-t">${esc(p.text)}</span><span class="mv-nums">${p.numbers.map(([k, v]) => `<i>${esc(k)} <b>${esc(v)}</b></i>`).join("")}</span></button>`;
  const nothing = t => `<div class="mv-none">${t}</div>`;
  function put(sel, html) { const e = $(sel); if (e._h !== html) { e.innerHTML = html; e._h = html; } }
  const oldList = s => s && s.known && s.error && s.fetched_at ? stamp(s.fetched_at) : "";      // EONET does not answer now: the kept list says from when it is
  function lists() {
    let h = "", l = "";
    if (S.tab === "sky" && S.d) {
      const p = pats("sky"), src = S.d.sources[S.src] || {}; h = `PATTERNS NOW · ${p.length}`;
      l = p.map(card).join("") || nothing(src.objects ? `No pattern in the tracks of ${many(src.objects, "aircraft", "aircraft")}. That is the usual case.` : "No tracks yet. They grow by themselves while BUCS runs.");      // eslint-disable-line no-undef
      if (p.length) l += nothing("A pattern describes a track, never a purpose. Tankers, survey, training and patrol flights fly in circles every day.");
      if (src.every_s > 45) l += nothing(`A look every ${span(src.every_s)}: enough for areas and turn backs. Circling needs one every 45 s.`);
    } else if (S.tab === "storms" && !S.storms) { h = "STORMS"; l = nothing("NASA EONET is still being asked. It can take half a minute.");
    } else if (S.tab === "storms") {
      const a = S.storms; h = `STORMS · ${a.active} ACTIVE`; l = pats("storms").map(card).join("") + a.storms.map(s => `<button type="button" class="mv-r${S.sel === s.id ? " on" : ""}" data-storm="${esc(s.id)}"><i style="background:${windCol(s.kt)}"></i><b>${esc(s.name)}</b><span>${s.active ? `moves ${esc(s.to || "–")} · ${s.kmh ?? "–"} km/h` : `ended · ${stamp(s.at)}`}</span><em>${s.kt == null ? "" : "wind " + kmh(s.kt)}</em></button>`).join("");
      if (!a.known) l = nothing(`NASA EONET gives no answer: ${esc(a.error || "no reason given")}. That says nothing about storms.`); else { if (!a.storms.length) l = nothing("EONET lists no storm in the last 60 days."); if (oldList(a)) l = nothing(`List from ${esc(oldList(a))}. ${/still being asked/.test(a.error) ? esc(a.error) : "NASA EONET does not answer now"}.`) + l; }
    } else if (S.tab === "sats") {
      const q = (S.satQ || "").toLowerCase(), r = S.sats ? S.sats.rows.filter(r => q ? r.name.toLowerCase().includes(q) : r.group !== "starlink") : [];
      h = S.sats ? `SATELLITES · ${num(S.sats.rows.length)}` : "SATELLITES"; l = S.sats ? r.slice(0, 60).map(s => `<button type="button" class="mv-r${S.sel === s.id ? " on" : ""}" data-sat="${esc(s.id)}"><i style="background:${s.group === "stations" ? C.orange : C.violet}"></i><b>${esc(s.name)}</b><span>orbit data from ${ago(s.at)}</span><em>${esc(s.group)}</em></button>`).join("") || nothing("No satellite of that name in the list.") : nothing(esc(S.satWait || "Fetching the orbit data…"));
    } else if (S.tab === "ships" && S.ships) {
      const a = S.ships, by = {}; for (const s of a.rows) by[s.nav] = (by[s.nav] || 0) + 1; const q = (S.shipQ || "").toLowerCase(), r = a.rows.filter(s => q ? (s.label + " " + s.to).toLowerCase().includes(q) : s.kt >= .5 || s.odd).sort((x, y) => (y.kt || 0) - (x.kt || 0));
      h = `SHIPS · ${num(a.rows.length)}`; l = (S.d && S.d.ships_cover === false ? nothing("<b>Your place is not covered.</b> No free source has all seas. What you see is the northern Baltic, from the Finnish authority Fintraffic.") : "") + pats("ships").map(card).join("")
        + (a.known ? `<div class="mv-n mv-wide">${Object.entries(by).sort((x, y) => y[1] - x[1]).slice(0, 3).map(([k, v]) => `<i>${esc(k)}<b>${v}</b></i>`).join("")}</div>` + r.slice(0, 40).map(s => `<button type="button" class="mv-r${S.sel === s.k ? " on" : ""}" data-ship="${esc(s.k)}"><i style="background:${SHIP[s.type] || C.violet}"></i><b>${esc(s.label)}</b><span>${esc(s.type)}${s.to ? " · to " + esc(s.to) : ""}</span><em${s.odd ? ` title="It reports more than a ship of this kind can do"` : s.kt == null ? "" : ` title="${num(s.kt, 1)} knots"`}>${s.odd ? "not plausible" : s.kt == null ? "–" : kmh(s.kt)}</em></button>`).join("") : nothing(`Fintraffic gives no answer: ${esc(a.error || "no reason given")}.`));
    }
    const find = S.tab === "sats" || S.tab === "ships", H = $("#mv-list-h"); if (H._t !== S.tab) { H._t = S.tab; H.innerHTML = `<span></span>${find ? `<input type="search" id="mv-find" placeholder="Find a name" aria-label="Find a name" value="${esc((S.tab === "sats" ? S.satQ : S.shipQ) || "")}"/>` : ""}`; }
    H.firstChild.textContent = h; put("#mv-list", l || `<div class="ft-skel"></div><div class="ft-skel"></div>`);
  }
  const spark = (pts, w, h, col) => { const v = pts.filter(p => p[1] != null); if (v.length < 2) return ""; const x0 = v[0][0], x1 = v[v.length - 1][0], hi = Math.max(...v.map(p => p[1])), lo = Math.min(...v.map(p => p[1])), y = q => h - 3 - (q - lo) / (hi - lo || 1) * (h - 6); return `<svg class="mv-spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><polyline points="${v.map(p => `${((p[0] - x0) / (x1 - x0 || 1) * w).toFixed(1)},${y(p[1]).toFixed(1)}`).join(" ")}" stroke="${col}"/></svg>`; };
  const kv = (k, v) => `<i>${esc(k)}<b>${esc(v)}</b></i>`;
  function detail() {
    const e = $("#mv-detail"); let t = "", b = "";
    if (S.tab === "sky" && S.sel && S.sky) {
      const o = S.sky.objs.find(o => o.k === S.sel); if (o) {
        const segs = S.one && S.one.k === S.sel ? S.one.p : o.p, s = segs[segs.length - 1], p = s[s.length - 1], pts = segs.flat(), err = errOf(S.src, p[3])[0], pub = S.src === "mil" && /^[0-9a-f]{6}$/i.test(o.k) ? `https://globe.adsb.lol/?icao=${o.k}` : null; t = o.l;
        b = `<div class="mv-n">${kv("type", o.t || "not said")}${kv("height", p[3] == null ? "not said" : num(p[3]) + " ft")}${kv("speed", p[4] == null ? "not said" : num(p[4] * 1.852) + " km/h")}${kv("flies", p[5] == null ? "not said" : comp(p[5]))}${kv("last position", ago(p[0]))}${kv("kept", many(pts.length, "position"))}</div>${spark(pts.map(p => [p[0], p[3]]), 300, 34, C.cyan)}<small>Height over the kept time. ${err ? `A straight line is ${dist(err.p50)} off after ${span(err.s)} in half of all cases${err.own ? ` (${num(err.n)} comparisons)` : " (first figures, from London)"}.` : "How good a straight line is here, BUCS does not know yet."}</small>
          <div class="mv-acts"><button type="button" class="cmd-btn" data-go="${esc(o.k)}">SHOW ITS WAY</button>${pub ? `<a class="cmd-btn" href="${pub}" target="_blank" rel="noopener noreferrer">ON ADSB.LOL ↗</a>` : ""}</div>`;      // eslint-disable-line no-undef
      }
    } else if (S.tab === "storms" && S.sel && S.storms) {
      const s = S.storms.storms.find(s => s.id === S.sel); if (s) { t = s.name; b = `<div class="mv-n">${kv("wind", s.kt == null ? "not said" : both(s.kt))}${kv("highest", s.top_kt == null ? "not said" : both(s.top_kt))}${kv("moves", s.kmh == null ? "–" : `${s.to} · ${s.kmh} km/h`)}${kv("way", num(s.path_km) + " km")}${kv("last position", ago(s.at))}${kv("positions", num(s.pts.length))}</div>${spark(s.pts.map(p => [p[0], p[3]]), 300, 40, C.orange)}<small>Wind over its life. ${s.active ? esc(S.storms.note) : "No longer followed."}</small>
        <div class="mv-acts"><button type="button" class="cmd-btn" data-replay="${esc(s.id)}">REPLAY ITS WAY</button>${link(s.url) ? `<a class="cmd-btn" href="${esc(link(s.url))}" target="_blank" rel="noopener noreferrer">SOURCE: ${esc(s.by)} ↗</a>` : ""}</div>`; }
    } else if (S.tab === "sats" && S.sel && S.sats) {
      const s = S.sats.rows.find(r => r.id === S.sel), q = s && spot(s.rec, when()); if (q) { if (S.passOf !== S.sel + (place() || {}).lat) { S.passOf = S.sel + (place() || {}).lat; S.pass = place() ? passes(s.rec, place()) : null; } t = s.name;
        b = `<div class="mv-n">${kv("height", num(q.h) + " km")}${kv("speed", num(q.v * 3600) + " km/h")}${kv("above", `${Math.abs(q.lat).toFixed(1)}° ${q.lat < 0 ? "S" : "N"}, ${Math.abs(q.lon).toFixed(1)}° ${q.lon < 0 ? "W" : "E"}`)}${kv("orbit data from", ago(s.at))}</div>${S.pass ? `<div class="mv-h2">OVER HERE IN THE NEXT 24 HOURS</div>${S.pass.length ? `<div class="mv-pass">${S.pass.map(p => `<button type="button" data-t="${p.top}"><b>${clock(p.t)}</b> to ${clock(p.end)} · ${Math.round(p.el)}° high · ${comp(p.az)} → ${comp(p.to)}</button>`).join("")}</div>` : nothing("Not higher than 10 degrees.")}` : ""}<small>Calculated on this device from published orbit data. Old data make it less exact, some kilometres for each day. Whether it can be seen also depends on light and clouds.</small>`; }
    } else if (S.tab === "ships" && S.sel && S.ships) {
      const s = S.ships.rows.find(s => s.k === S.sel); if (s) { t = s.label; b = `<div class="mv-n">${kv("kind", s.type)}${kv("speed", sails(s))}${kv("sails", s.dir == null ? "not said" : comp(s.dir))}${kv("reports", s.nav)}${kv("goes to", s.to || "not said")}${kv("last position", ago(s.ts))}</div><small>As the ship reports it. Its way is drawn as far as this section was open.</small>`; }
    }
    if (!t) { e.hidden = true; e._h = ""; return; }
    e.hidden = false; const html = `<div class="mv-d-h"><b>${esc(t)}</b><button type="button" class="s98-x" data-close aria-label="Close">✕</button></div>${b}`; if (e._h !== html) { e.innerHTML = html; e._h = html; }
  }

  /* ── the two charts below ── */
  function chart(host, title, sub, body) { put(host, `<div class="mv-h"><span>${title}</span></div>${body}<small>${sub}</small>`); }
  function charts() {
    if (mapless() || !S.d) return;
    const g = (rows, name) => { const hi = Math.max(...rows.map(r => r.p90 || 0), .1); return `<div class="mv-err">${rows.map(r => `<div class="mv-err-r"><span>${name(r)}</span><i>${r.p90 == null ? `<u>${num(r.n)} of ${r.need || 30} comparisons</u>` : `<b class="p90" style="width:${(r.p90 / hi * 100).toFixed(1)}%"></b><b class="p50" style="width:${(r.p50 / hi * 100).toFixed(1)}%"></b>`}</i><em>${r.p90 == null ? "–" : `${num(r.p50, r.p90 < 1 ? 2 : 1)} · ${num(r.p90, r.p90 < 1 ? 2 : 1)} km`}</em></div>`).join("")}</div>`; };
    if (S.tab === "storms") {
      const a = S.storms, e = (a && a.errors) || [], act = a ? a.storms.filter(s => s.pts.some(p => p[3] != null)).slice(0, 6) : [];
      chart("#mv-box-a", "WIND OF THE LATEST STORMS", "Highest wind each one reached, as EONET gives it. From 119 km/h on it is a hurricane or typhoon.", act.length ? `<div class="mv-err">${act.map(s => `<button type="button" class="mv-err-r" data-storm="${esc(s.id)}"><span>${esc(s.name.replace(/^Tropical /, ""))}</span><i><b style="width:${Math.min(100, s.top_kt / 1.6)}%;background:${windCol(s.top_kt)}"></b></i><em>${kmh(s.top_kt)}</em></button>`).join("")}</div>` : nothing("No wind figures now."));
      chart("#mv-box-b", "HOW WRONG WAS A STRAIGHT LINE", "Measured on the storms of the last 60 days: half of all positions were closer than the blue bar shows, nine of ten closer than the orange one.", g(e.map(x => ({ ...x, need: 10 })), r => `after ${r.h} h`));
    } else if (S.tab === "sky") {
      const h = S.d.hours, hi = Math.max(...h.map(x => Math.max(x.n || 0, x.median || 0)), 1), u = S.d.usual || {}, have = h.some(x => x.n != null);
      chart("#mv-box-a", "MILITARY AIRCRAFT BY HOUR", `${u.now == null ? "No look in the last hour." : `Now ${num(u.now)}.`} ${u.learning !== false ? `Still learning what is usual: ${u.days || 0} of 3 days.` : `Usual at this hour: ${num(u.median)}, from ${many(u.days, "day")}. <span title="Score ${u.z}. Out of the ordinary from 3.5 on">${Math.abs(u.z) < 3.5 ? "About as usual." : "Out of the ordinary."}</span>`} Only aircraft that transmit.`,      // eslint-disable-line no-undef
        have ? `<div class="mv-hours" role="img" aria-label="Military aircraft in each of the last 24 hours">${h.map(x => `<i title="${clock(x.t)}: ${x.n == null ? "no look" : num(x.n)}${x.median == null ? "" : ", usual " + num(x.median)}">${x.n == null ? "" : `<b style="height:${(x.n / hi * 100).toFixed(1)}%"></b>`}${x.median == null ? "" : `<u style="bottom:${(x.median / hi * 100).toFixed(1)}%"></u>`}</i>`).join("")}</div><div class="mv-axis"><span>${clock(h[0].t)}</span><span>${clock(h[12].t)}</span><span>now</span></div>` : nothing("Nothing counted yet. The first figure comes with the first look."));
      const e = S.d.errors.filter(x => x.src === S.src), mine = e.some(x => x.own);
      chart("#mv-box-b", "HOW WRONG WAS A STRAIGHT LINE", `${mine ? "Measured on the kept tracks" : S.src === "air" ? `First figures until BUCS has its own: ${esc(S.d.prior)}` : "Measured as soon as there are enough"}. Half of all positions were closer than the blue bar shows, nine of ten closer than the orange one.`, e.length ? g(e.filter(x => x.p90 != null || S.src === "mil").slice(0, 8), r => `${S.src === "air" ? esc(r.name) + ", " : ""}after ${span(r.s)}${r.own || r.p90 == null ? "" : " *"}`) : nothing("No comparisons yet."));
    } else if (S.tab === "sats") {
      const p = S.pass, t0 = now(); chart("#mv-box-a", "OVER HERE, HOUR BY HOUR", "Each bar is one passage above 10 degrees; the higher, the closer to overhead. Press one to see it.", p == null ? nothing(S.d.mine ? "Choose a satellite. Passages need a place: set one in TRAVEL MODE." : "Passages are shown to the commander at this PC.") : p.length ? `<div class="mv-line">${p.map(x => `<button type="button" data-t="${x.top}" style="left:${((x.t - t0) / 864).toFixed(2)}%;--h:${Math.max(14, x.el / .9).toFixed(0)}%" title="${clock(x.t)} · ${Math.round(x.el)}° high" aria-label="Passage at ${clock(x.t)}, ${Math.round(x.el)} degrees high"></button>`).join("")}</div><div class="mv-axis"><span>now</span><span>in 12 h</span><span>in 24 h</span></div>` : nothing("No passage above 10 degrees in 24 hours."));
      const o = S.sats && S.sats.rows, days = o ? o.map(r => (now() - r.at) / 86400).sort((a, b) => a - b) : []; chart("#mv-box-b", "HOW OLD IS THE ORBIT DATA", `${S.sats ? `${esc(S.sats.provider)}, fetched ${ago(S.sats.from)}. ` : ""}A satellite drifts away from what was published; new data come every few hours.`, days.length ? `<div class="mv-n mv-wide">${kv("satellites", num(days.length))}${kv("newest", span(Math.max(60, Math.round(days[0] * 86400))))}${kv("half younger than", span(Math.round(days[days.length >> 1] * 86400)))}${kv("oldest", days[days.length - 1] > 2 ? num(days[days.length - 1]) + " days" : span(Math.round(days[days.length - 1] * 86400)))}</div>` : nothing("Not here yet."));
    } else {
      const a = S.ships, kinds = {}; for (const s of (a && a.rows) || []) kinds[s.type] = (kinds[s.type] || 0) + 1; const top = Object.entries(kinds).sort((x, y) => y[1] - x[1]).slice(0, 7), hi = top.length ? top[0][1] : 1;
      chart("#mv-box-a", "WHAT SAILS THERE", a ? `Heard in the last 30 minutes. ${many(a.left_out, "sailing or pleasure boat")} left out: those are people's own.` : "", top.length ? `<div class="mv-err">${top.map(([k, n]) => `<div class="mv-err-r"><span>${esc(k)}</span><i><b style="width:${(n / hi * 100).toFixed(1)}%;background:${SHIP[k] || C.violet}"></b></i><em>${n}</em></div>`).join("")}</div>` : nothing("Nothing heard now."));      // eslint-disable-line no-undef
      chart("#mv-box-b", "HOW WRONG WAS A STRAIGHT LINE", "Measured on ships that were heard while this section was open.", g(S.d.errors.filter(x => x.src === "ship"), r => `after ${span(r.s)}`));
    }
  }

  /* ── the owner's own: camera and rhythm ── */
  const WD = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"];
  function own() {
    const d = S.own, cam = S.tab === "camera"; if (!d) return put("#mv-own", S.d && !S.d.mine ? nothing("Camera and rhythm are for the commander at this PC. They never leave it.") : `<div class="ft-skel"></div>`);
    const k = cam ? "camera" : "rhythm", on = d.on[k], sw = `<div class="mv-opt" data-own><div><b>${cam ? "WHICH PART OF THE PICTURE MOVES, HOUR BY HOUR" : "WHEN THIS COMPUTER IS USED, HOUR BY HOUR"}</b><p>${cam ? "Nine numbers a minute, one for each part of the picture. No picture is kept or sent, and nobody is recognised: it does not know who moves. It counts while OPERATOR VIEW shows your camera." : "Once a minute BUCS asks whether mouse or keyboard were touched, and counts the minute. It does not see keys, programs or pages."} Kept ${d.keep[k]} days in a file on this PC. Agents get it only when you ask about it.</p></div>
      <button type="button" class="mv-switch" role="switch" aria-checked="${on}" data-switch="${k}"><i></i><span>${on ? "ON" : "OFF"}</span></button></div>`;
    let h = "";
    if (cam) {
      const c = d.camera, sel = S.hour == null ? c.top_hour ?? d.hour : S.hour, x = c.hours[sel], hi = Math.max(...c.hours.flatMap(q => q.z), .001), sum = c.hours.map(q => q.z.reduce((a, b) => a + b, 0)), top = Math.max(...sum, .001), run = typeof Presence !== "undefined" && Presence.state !== "offline";      // eslint-disable-line no-undef
      h = !on && !c.min ? "" : `<div class="mv-cam"><div class="mv-grid" role="img" aria-label="Movement in nine parts of the picture at ${two(sel)} o'clock">${x.z.map((z, i) => `<div style="--h:${(z / hi).toFixed(3)}"><b>${x.min ? Math.round(z / (sum[sel] || 1) * 100) + "%" : "–"}</b><span>${d.sectors[i]}</span></div>`).join("")}</div>
        <div class="mv-cam-r"><div class="mv-n">${kv("camera now", run ? "counts" : "is off")}${kv("watched", hm(c.min))}${kv("days", num(c.days))}${kv("most movement", c.top_hour == null ? "–" : `${two(c.top_hour)} to ${two((c.top_hour + 1) % 24)} h`)}${kv("mostly in", c.top_sector ? `${c.top_sector.toLowerCase()}, ${c.top_part}%` : "–")}</div>
        ${c.found.map(f => `<div class="mv-p"><span class="mv-p-h"><b>${f.more ? "MORE" : "LESS"} MOVEMENT THAN USUAL</b><em class="mv-sure measured">MEASURED</em></span><span class="mv-p-t">Today between ${two(f.h)} and ${two((f.h + 1) % 24)} o'clock: ${num(f.now, 1)} a minute, usual is ${num(f.median, 1)} (${many(f.days, "day")}).</span></div>`).join("")}
        <div class="mv-h2">BY HOUR · PRESS ONE</div><div class="mv-hours mv-pick">${c.hours.map((q, i) => `<button type="button" data-hour="${i}" aria-pressed="${i === sel}" title="${two(i)} o'clock: ${q.min ? "watched " + hm(q.min) : "never watched"}" aria-label="${two(i)} o'clock">${q.min ? `<b style="height:${Math.max(4, sum[i] / top * 100).toFixed(1)}%"></b>` : ""}</button>`).join("")}</div><div class="mv-axis"><span>00</span><span>12</span><span>24</span></div></div></div>`;      // eslint-disable-line no-undef
      if (on && !c.min) h = nothing(run ? "The first figures come after a minute." : "Open the camera in OPERATOR VIEW, then the counting starts.");
    } else {
      const r = d.rhythm, g = r.grid, rows = g.slice(-30).reverse(), hi = 60;
      h = !g.length ? (on ? nothing(d.no_idle ? "This system does not say whether it is used. BUCS counts only while the camera runs." : "The first minute is being counted.") : "") : `<div class="mv-rh"><div class="mv-n mv-wide">${kv("today", hm(r.today_min))}${r.learning ? kv("learning", `${r.days} of 3 days`) : `${kv(`usual by ${two(r.until)}:00`, hm(r.usual_by_now))}${kv(`today by ${two(r.until)}:00`, hm(r.today_by_now))}${kv("begins about", two(r.first) + " h")}${kv("ends about", two((r.last + 1) % 24) + " h")}${kv("busiest hour", `${two(r.busiest)} to ${two((r.busiest + 1) % 24)} h`)}`}</div>
        <div class="mv-heat" role="img" aria-label="Minutes of use for each hour of the last ${many(rows.length, "day")}">${rows.map(x => { const w = new Date(x.d + "T12:00"); return `<span>${WD[w.getDay()]} ${w.getDate()}</span>${x.a.map((a, i) => `<i class="${x.r[i] ? "" : "no"}" style="--h:${(a / hi).toFixed(2)}" title="${x.d}, ${two(i)} h: ${x.r[i] ? a + " min used" : "BUCS did not run"}"></i>`).join("")}`; }).join("")}<span></span>${Array.from({ length: 24 }, (_, i) => `<u>${i % 3 ? "" : two(i)}</u>`).join("")}</div>
        <small>${r.learning ? "What is usual can be said after three full days." : `Usual day: ${hm(r.usual_min)}.${r.error_min == null ? "" : ` This estimate was off by ${hm(r.error_min)} in half of the last ${many(r.error_n, "day")}.`}`} Striped: BUCS did not run. These are minutes of use, not work, and no advice about health.</small></div>`;      // eslint-disable-line no-undef
    }
    const any = cam ? d.camera.min > 0 : d.rhythm.grid.length > 0;
    put("#mv-own", sw + h + (any ? `<div class="mv-acts" data-own><button type="button" class="cmd-btn mv-del" data-forget="${k}">DELETE ${cam ? "CAMERA NUMBERS" : "MY RHYTHM"}</button></div>` : ""));
  }

  function panels() {
    const m = !mapless(); $("#mv-stage").hidden = $("#mv-duo").hidden = !m; $("#mv-own").hidden = m;
    mount.querySelectorAll("[data-tab]").forEach(b => { const on = b.dataset.tab === S.tab; b.classList.toggle("on", on); b.setAttribute("aria-selected", on); });
    if (S.old) { $("#mv-sub").textContent = "This part starts after BUCS itself has been restarted."; return; }
    gate(); if (!m) own(); else { lists(); detail(); charts(); bar(); }
    const d = S.d; if (d) {
      const n = d.patterns.length, u = d.store; $("#mv-sub").textContent = `${n ? many(n, "pattern") : "No pattern"} now, storms and ships included · ${d.storms.known ? many(d.storms.active, "storm") + " followed" + (oldList(d.storms) ? `, list from ${oldList(d.storms)}` : "") : /still being asked/.test(d.storms.error || "") ? "NASA EONET is still being asked about storms" : "no answer about storms"} · ${u ? many(num(u.positions), "position") + ` kept, ${u.keep_days} days at most` : "no tracks kept"}`;      // eslint-disable-line no-undef
      if (!$("#mv-src [data-sure]")) $("#mv-src").innerHTML = `Sources: <a href="https://adsb.lol/" target="_blank" rel="noopener noreferrer">adsb.lol</a> (ADS-B, ODbL 1.0; military picture ${d.mil.fetched_at ? ago(d.mil.fetched_at) : "not here yet"}) · <a href="https://eonet.gsfc.nasa.gov/" target="_blank" rel="noopener noreferrer">NASA EONET</a>${d.storms.fetched_at ? " " + ago(d.storms.fetched_at) : ""} · CelesTrak or AMSAT · Source: <a href="https://www.digitraffic.fi/en/marine-traffic/" target="_blank" rel="noopener noreferrer">Fintraffic / digitraffic.fi</a>, license CC 4.0 BY. A pattern describes a track, never a purpose.${u && u.aside ? ` <b>The kept tracks were damaged. They were put aside, and new ones are collected since ${esc(stamp(u.aside))}.</b>` : ""}${d.mine && u && u.positions ? ` <button type="button" class="ft-link" data-own data-forget="tracks">DELETE ALL KEPT TRACKS</button>` : ""}`;
    }
    if (m) empty(S.tab === "sky" && S.sky && !S.sky.objs.length ? `<b>${S.src === "air" ? "NO AIRCRAFT KEPT AROUND HERE" : "NO TRACKS YET"}</b><span>${S.src === "air" ? "The radar fills this while its section is on the screen." : d && d.mil.error ? esc(d.mil.error) : "The first positions come with the next look at the military picture."}</span>` : "");
  }

  /* ── asking ── */
  let stops = [];
  async function get(p) { try { const r = await fetch(p); if (r.status === 404 && p === "/api/movement") S.old = true; return r.ok ? await r.json() : null; } catch (e) { return null; } }
  function feed(p, s, fn) {
    const f = (d, st) => { if (st && st !== 200) { if (p !== "/api/movement") return; if (st === 404) { S.old = true; panels(); } else if (!S.d) $("#mv-sub").textContent = d && d.error || "BUCS does not answer at the moment."; return; } S.old = false; fn(d); };
    if (window.bucsLine) return stops.push(window.bucsLine.watch(p, s, f));
    const go = async () => { if (!document.hidden) { const d = await get(p); if (d) f(d, 200); else if (S.old) panels(); } }, t = setInterval(go, s * 1000); go(); stops.push(() => clearInterval(t));
  }
  function wire() {
    for (const f of stops) f && f(); stops = []; if (!S.on) return;
    feed("/api/movement", 30, d => { const first = !S.d; S.d = d; S.skew = Date.now() / 1000 - d.generated; if (first) tools(); if (!d.mine && S.src === "air") S.src = "mil"; if (first && S.src === "air") home(); panels(); dirty = true; });
    const tab = S.tab;
    if (tab === "sky") feed(`/api/movement/tracks?src=${S.src}&hours=${S.hours}`, 60, d => { S.sky = d; panels(); dirty = true; });
    else if (tab === "storms") feed("/api/movement/storms", 60, d => { const first = !S.storms; S.storms = d; if (first) { home(); const a = d.storms.find(s => s.active); if (a && !S.sel) S.sel = a.id; } panels(); dirty = true; });
    else if (tab === "ships") feed("/api/movement/ships", 60, d => { S.ships = d; panels(); dirty = true; });
    else if (tab === "sats") { S.sats ? panels() : loadSats(); clearInterval(S.satT); S.satT = setInterval(() => { if (S.on && S.tab === "sats") S.sats ? panels() : loadSats(); else clearInterval(S.satT); }, 4000); }
    else feed("/api/movement/private", 60, d => { S.own = d; panels(); });
  }
  function open(tab) { S.tab = tab; keep("tab", tab); S.sel = null; S.one = null; S.cur = null; S.play = false; tools(); panels(); if (W && !mapless()) home(); else size(); wire(); dirty = true; }
  async function pick(k, go) {
    S.sel = k; S.one = null; dirty = true; panels(); if (!k) return;
    if (S.tab === "sky" || S.tab === "ships") { const src = S.tab === "ships" ? "ship" : S.src, d = await get(`/api/movement/track?src=${src}&k=${encodeURIComponent(k)}&hours=${Math.max(6, S.hours)}`); if (S.sel !== k) return; S.one = (d && d.objs[0]) || null; panels(); dirty = true; if (go && S.one) fit(S.one.p.flat().map(p => [p[1], p[2]]), 1.5); }
    else if (S.tab === "storms" && go) { const s = S.storms.storms.find(s => s.id === k); if (s) fit(s.pts.map(p => [p[1], p[2]]).concat(s.ahead.map(q => [q.lat, q.lon])), 1.5, 60); }
  }
  function toPattern(id) {
    const p = S.d.patterns.find(p => p.id === id); if (!p) return; S.cur = null; S.play = false;
    if (p.view === "storms") return pick(p.k, true);
    pick(p.k); if (p.lat != null) see(p.lat, p.lon, Math.min(800, H / Math.max(.4, (p.r_km || 12) / 111 * 5)));
  }

  /* ── hands ── */
  async function forget(b) {
    if (!b.dataset.sure) { b.dataset.sure = "1"; const t = b.textContent; b.textContent = "PRESS AGAIN: GONE FOR GOOD"; setTimeout(() => { delete b.dataset.sure; b.textContent = t; }, 4000); return; }
    const r = await bucsOrder("/api/movement/forget", { what: b.dataset.forget }); logOrder("movement", r, "Deleted.", "Not deleted"); if (r.ok) { delete b.dataset.sure; S.own = null; S.sky = null; S.sel = null; wire(); }                       // eslint-disable-line no-undef
  }
  mount.addEventListener("click", async e => {
    const b = e.target.closest("button, [data-pat]"); if (!b || !mount.contains(b)) return; const D = b.dataset;
    if (D.tab) return open(D.tab);
    if (D.z !== undefined) return +D.z ? see(V.lat, V.lon, V.k * (+D.z > 0 ? 1.7 : 1 / 1.7)) : home();
    if (D.src) { S.src = D.src; S.sel = null; S.sky = null; tools(); home(); panels(); return wire(); }
    if ("ways" in D) { S.ways = !S.ways; tools(); dirty = true; return; }
    if (D.pat) return toPattern(D.pat);
    if (D.storm) { if (S.tab === "storms") return pick(D.storm, true); return; }
    if (D.sat) return pick(D.sat); if (D.ship) { const s = S.ships.rows.find(s => s.k === D.ship); pick(D.ship); if (s) see(s.lat, s.lon, Math.max(V.k, 120)); return; }
    if ("close" in D) return pick(null);
    if (D.go) { const o = S.one || S.sky.objs.find(o => o.k === D.go); return o && fit(o.p.flat().map(p => [p[1], p[2]]), 1.4); }
    if (D.replay) { const s = S.storms.storms.find(s => s.id === D.replay); S.cur = s.pts[0][0]; S.play = true; bar(); return; }
    if (D.t) { S.cur = +D.t; S.play = false; dirty = true; bar(); const s = S.sats && S.sats.rows.find(r => r.id === S.sel); if (s) { const q = spot(s.rec, S.cur); if (q) see(q.lat, q.lon, Math.max(V.k, 8)); } return; }
    if (D.hour !== undefined) { S.hour = +D.hour; return own(); }
    if (D.forget) return forget(b);
    if (D.switch) { const on = b.getAttribute("aria-checked") !== "true", r = await bucsOrder("/api/movement/settings", { [D.switch]: on }); logOrder("movement", r, `${D.switch === "camera" ? "MY CAMERA" : "MY RHYTHM"} is ${on ? "on" : "off"}.`, "Not changed"); return wire(); }                    // eslint-disable-line no-undef
    if ("nokey" in D) { const r = await bucsOrder("/api/adsb/key", { key: "" }); logOrder("adsb.lol", r, "The key is removed.", "Not removed"); if (r.ok) { S.d.gate = r; document.activeElement.blur(); gate(); } return; }                                                                                         // eslint-disable-line no-undef
    if (b.id === "mv-play") { S.play = !S.play; if (S.play && S.cur == null) S.cur = start(); return bar(); }
    if (b.id === "mv-live") { S.cur = null; S.play = false; dirty = true; return bar(); }
    if (b.id === "mv-gate") { const f = $("#mv-key"); f.hidden = !f.hidden; b.setAttribute("aria-expanded", !f.hidden); return gate(); }
    const s = b.closest(".mv-seg"); if (s && s.id === "mv-speed") { S.speed = +D.v; return bar(); }
    if (s && s.id === "mv-span") { S.hours = +D.v; keep("hours", D.v); S.cur = null; bar(); return wire(); }
  });
  $("#mv-key").addEventListener("submit", async e => {
    e.preventDefault(); const f = e.target; if (!f.key.value.trim() && !S.d.gate.key) { orderNote("adsb.lol", "Paste a key first."); return f.key.focus(); }                       // eslint-disable-line no-undef
    const r = await bucsOrder("/api/adsb/key", { key: f.key.value.trim(), plan: f.plan.value }); logOrder("adsb.lol", r, "The key is saved on this PC.", "Not saved");                                                                                                            // eslint-disable-line no-undef
    if (r.ok) { f.key.value = ""; S.d.gate = r; document.activeElement.blur(); gate(); }
  });
  let slide = false;                                      // twenty-four narrow bars: a finger slides over them and gets the nearest hour
  mount.addEventListener("pointerdown", e => { slide = !!e.target.closest(".mv-pick"); });
  mount.addEventListener("pointermove", e => { const p = slide && e.buttons && $(".mv-pick"); if (!p) return; const r = p.getBoundingClientRect(), h = Math.max(0, Math.min(23, Math.floor((e.clientX - r.left) / r.width * 24))); if (h !== S.hour) { S.hour = h; own(); } });
  $("#mv-list-h").addEventListener("input", e => { if (e.target.id === "mv-find") { S[S.tab === "sats" ? "satQ" : "shipQ"] = e.target.value; lists(); } });
  $("#mv-slide").addEventListener("input", e => { const [a, b] = range(), v = +e.target.value; S.play = false; S.cur = v >= 1000 && S.tab !== "sats" ? null : a + (b - a) * v / 1000; dirty = true; bar(); });
  const hit = (x, y) => { let best = null, d = 1e9; for (const s of spots) { const q = Math.hypot(s.x - x, s.y - y); if (q < s.r + 3 && q < d) { d = q; best = s; } } return best; };
  const fingers = new Map(); let drag = null;
  fg.addEventListener("pointerdown", e => { fg.setPointerCapture(e.pointerId); fingers.set(e.pointerId, [e.offsetX, e.offsetY]); drag = { x: e.offsetX, y: e.offsetY, lat: V.lat, lon: V.lon, moved: false }; });
  fg.addEventListener("pointermove", e => {
    if (fingers.size === 2 && fingers.has(e.pointerId)) { const gap = () => { const [a, b] = [...fingers.values()]; return Math.hypot(a[0] - b[0], a[1] - b[1]); }, g0 = gap(); fingers.set(e.pointerId, [e.offsetX, e.offsetY]); if (drag) drag.moved = true; return see(V.lat, V.lon, V.k * gap() / (g0 || 1)); }
    if (drag && fingers.size) { const dx = e.offsetX - drag.x, dy = e.offsetY - drag.y; if (Math.hypot(dx, dy) > 5) drag.moved = true; if (drag.moved) see(drag.lat + dy / V.k, drag.lon - dx / V.k / cosV(), V.k); return; }
    const s = hit(e.offsetX, e.offsetY), t = $("#mv-tip"); fg.style.cursor = s ? "pointer" : "grab"; t.hidden = !s; if (s) { t.textContent = s.tip; t.style.left = Math.min(W - t.offsetWidth - 6, s.x + 12) + "px"; t.style.top = Math.max(4, s.y - 30) + "px"; }
  });
  const up = e => { fingers.delete(e.pointerId); if (!drag || fingers.size) return; const d = drag; drag = null; if (d.moved || e.type !== "pointerup") return; const s = hit(e.offsetX, e.offsetY); if (!s) return pick(null); if (s.pat) return toPattern(s.pat); if (s.storm) return pick(s.storm); if (s.sat || s.k) return pick(s.sat || s.k); };
  for (const n of ["pointerup", "pointercancel"]) fg.addEventListener(n, up);
  fg.addEventListener("pointerleave", () => { $("#mv-tip").hidden = true; });
  fg.addEventListener("wheel", e => { if (!e.ctrlKey && document.activeElement !== fg) return; e.preventDefault(); see(V.lat, V.lon, V.k * Math.exp(-e.deltaY / 400)); }, { passive: false });      // the page scrolls on; the map zooms once it was clicked
  fg.addEventListener("dblclick", e => { see(V.lat - (e.offsetY - H / 2) / V.k, V.lon + (e.offsetX - W / 2) / V.k / cosV(), V.k * 2); });
  fg.addEventListener("keydown", e => {
    const m = { ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [1, 0], ArrowDown: [-1, 0] }[e.key];
    if (m) see(V.lat + m[0] * H / 6 / V.k, V.lon + m[1] * W / 6 / V.k / cosV(), V.k); else if (e.key === "+" || e.key === "=") see(V.lat, V.lon, V.k * 1.5); else if (e.key === "-") see(V.lat, V.lon, V.k / 1.5); else if (e.key === "Escape" && S.sel) pick(null); else return;
    e.preventDefault();
  });

  /* ── the camera's nine numbers, once a minute, only while it is wanted, open and visible ── */
  let heat = null, wants = null;
  setInterval(async () => {
    if (S.own || S.d) wants = !!(S.d && S.d.on && S.d.on.camera);
    else if (wants === null && !S.old) { const d = await get("/api/movement/private"); wants = !!(d && d.on.camera); }                  // once, if the section was never on the screen
    if (typeof Presence === "undefined" || !wants) { heat = null; return; }                                                                        // eslint-disable-line no-undef
    const t = Date.now(), z = Presence.zoneHeat.slice(), was = heat; heat = Presence.state === "offline" || document.hidden ? null : { t, z };                                                                    // eslint-disable-line no-undef
    if (was && heat && t - was.t < 180000) await bucsOrder("/api/movement/camera", { z: z.map((v, i) => Math.max(0, Math.round((v - was.z[i]) * 10) / 10)), s: Math.round((t - was.t) / 1000) });         // eslint-disable-line no-undef
  }, 60000);

  if ("ResizeObserver" in window) new ResizeObserver(size).observe(box); else addEventListener("resize", size);
  const io = new IntersectionObserver(es => { const v = es[es.length - 1].isIntersecting; if (v === S.on) return; S.on = v; if (v) { world(); size(); } else S.play = false; wire(); }, { rootMargin: "200px" }); io.observe(mount);
  tools(); panels();
  if (typeof frameLoop === "function") frameLoop(fg, frame); else setInterval(frame, 40);                                                                                                                       // eslint-disable-line no-undef
  window.Movement = { open: t => TABS.some(x => x[0] === t) && open(t), get state() { return S; }, view: see, say };
})();
