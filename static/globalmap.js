/* GLOBAL ACTIVITY MAP · live planetary overview — renders into #globalmap-mount.
   Data: GET /api/globalmap (+ /layer/flights, /layer/satellites) from globalmap.py,
   /api/fleet and /api/geo from main.py. Every layer names its source and fetch time;
   a feed that cannot be reached is shown as stale/unavailable, never invented.
   2D TACTICAL: canvas + d3-geo (land cached to an offscreen bitmap, markers batched).
   3D GLOBE / ORBITAL: globe.gl (lazy, pinned) with satellites at their real altitude.
   SATELLITE: MapLibre GL (lazy, pinned) over Esri World Imagery / AWS Terrarium DEM /
   OpenFreeMap buildings / NASA Black Marble — archival imagery, labelled "not a live feed".
   Public API: window.GlobalMap = { focus({lat, lon, id, layer}), highlight(layer) } */
(function () {
  "use strict";
  const mount = document.getElementById("globalmap-mount");
  if (!mount) return;

  const CDN = {
    d3: "https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js",
    topo: "https://cdn.jsdelivr.net/npm/topojson-client@3.1.0/dist/topojson-client.min.js",
    globe: "https://cdn.jsdelivr.net/npm/globe.gl@2.46.2/dist/globe.gl.min.js",
    sat: "https://cdn.jsdelivr.net/npm/satellite.js@6.0.1/dist/satellite.min.js",
    countries: "https://cdn.jsdelivr.net/npm/world-atlas@2.0.2/countries-50m.json",
    land50: "https://cdn.jsdelivr.net/npm/world-atlas@2.0.2/land-50m.json",
    land: "https://cdn.jsdelivr.net/npm/world-atlas@2.0.2/land-110m.json",
    india: "/static/geo/india_world.json",
    // 6.4.1: fixes GHSA-jrc7-96c5-q579 (attribution sanitizer bypass). ES-module only → loaded with import()
    maplibre: "https://unpkg.com/maplibre-gl@6.4.1/dist/maplibre-gl.mjs",
    maplibreCss: "https://unpkg.com/maplibre-gl@6.4.1/dist/maplibre-gl.css",
  };
  const LAYERS = [
    ["quakes", "EARTHQUAKES", "Q"], ["disasters", "GDACS ALERTS", "G"], ["events", "NATURAL EVENTS", "E"],
    ["volcanoes", "VOLCANOES", "V"], ["wxalerts", "WEATHER ALERTS", "W"], ["outages", "INTERNET OUTAGES", "N"],
    ["flights", "AIR TRAFFIC", "A"], ["satellites", "SATELLITES", "S"], ["space", "SPACE WEATHER", "K"],
    ["daynight", "DAY / NIGHT", "D"], ["fleet", "BUCS FLEET", "F"],
  ];
  const LOCAL_LAYERS = { daynight: "computed locally from solar position", fleet: "/api/fleet · this BUCS install" };
  const LAYER_COLOR = { quakes: "#ffd84d", disasters: "#ff8c42", events: "#ff6b3d", volcanoes: "#ff3b5c",
    wxalerts: "#ffb000", outages: "#b07cff", flights: "#8fe3ff", satellites: "#d6a8ff", space: "#39ff9f",
    daynight: "#6b94b4", fleet: "#00d9ff" };
  const SEV = ["#6b94b4", "#4dd2ff", "#ffd84d", "#ff8c42", "#ff3b5c"];
  const SEV_NAME = ["INFO", "LOW", "MEDIUM", "HIGH", "CRITICAL"];
  const NEAR_KM = 500, DAY = 86400;
  const reduced = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ───────── helpers
  const $ = (s, r = mount) => r.querySelector(s);
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = u => (typeof u === "string" && /^https?:\/\/[^\s"'<>]+$/.test(u) ? u : null);
  // public source pages built from documented patterns with the real id (validated), else no link
  const adsbx = icao => (/^[0-9a-f]{6}$/i.test(String(icao || "")) ? `https://globe.adsbexchange.com/?icao=${String(icao).toLowerCase()}` : null);
  const satUrl = s => safeUrl(s && s.url) || (/^\d{1,6}$/.test(String(s && s.id)) && +s.id > 0 ? `https://www.n2yo.com/satellite/?s=${+s.id}` : null);
  const celestrakUrl = id => (/^\d{1,6}$/.test(String(id)) && +id > 0 ? `https://celestrak.org/NORAD/elements/gp.php?CATNR=${+id}&FORMAT=tle` : null);
  const SWPC_LINKS = { kp: "https://www.swpc.noaa.gov/products/planetary-k-index", scales: "https://www.swpc.noaa.gov/noaa-scales-explanation",
    wind: "https://www.swpc.noaa.gov/products/real-time-solar-wind", aurora: "https://www.swpc.noaa.gov/products/aurora-30-minute-forecast",
    alerts: "https://www.swpc.noaa.gov/products/alerts-watches-and-warnings" };
  const nowS = () => Date.now() / 1000;
  function ago(ts) {
    if (!ts) return "—";
    const s = Math.max(0, nowS() - ts);
    return s < 90 ? Math.round(s) + "s ago" : s < 5400 ? Math.round(s / 60) + "m ago" : s < 172800 ? Math.round(s / 3600) + "h ago" : Math.round(s / 86400) + "d ago";
  }
  const utc = ts => (ts ? new Date(ts * 1000).toISOString().slice(0, 16).replace("T", " ") + " UTC" : "—");
  const ll = (lat, lon) => `${Math.abs(lat).toFixed(2)}°${lat >= 0 ? "N" : "S"} ${Math.abs(lon).toFixed(2)}°${lon >= 0 ? "E" : "W"}`;
  function km(a1, o1, a2, o2) {
    const r = Math.PI / 180, dp = (a2 - a1) * r, dl = (o2 - o1) * r;
    const h = Math.sin(dp / 2) ** 2 + Math.cos(a1 * r) * Math.cos(a2 * r) * Math.sin(dl / 2) ** 2;
    return 2 * 6371 * Math.asin(Math.min(1, Math.sqrt(h)));
  }
  function store(k, v) { try { if (v === undefined) return JSON.parse(localStorage.getItem("gm." + k)); localStorage.setItem("gm." + k, JSON.stringify(v)); } catch (e) { return null; } }
  const loaded = {};
  function loadScript(url) {
    if (!loaded[url]) loaded[url] = new Promise((ok, bad) => {
      const s = document.createElement("script"); s.src = url; s.async = true; s.crossOrigin = "anonymous";
      s.onload = ok; s.onerror = () => { delete loaded[url]; bad(new Error("load failed: " + url)); };
      document.head.appendChild(s);
    });
    return loaded[url];
  }
  function loadCSS(url) {
    if (!loaded[url]) loaded[url] = new Promise((ok, bad) => {
      const l = document.createElement("link"); l.rel = "stylesheet"; l.href = url; l.crossOrigin = "anonymous";
      l.onload = ok; l.onerror = () => { delete loaded[url]; l.remove(); bad(new Error("load failed: " + url)); };
      document.head.appendChild(l);
    });
    return loaded[url];
  }
  async function getJSON(url) { const r = await fetch(url, { cache: "no-store" }); if (!r.ok) throw new Error(url + " " + r.status); return r.json(); }
  const cssVar = (n, d) => (getComputedStyle(document.body).getPropertyValue(n).trim() || d);

  // ───────── state
  const saved = store("layers") || {};
  const S = {
    mode: "2d", data: null, flights: null, sats: null, satrecs: [], satPos: [], issTrack: [], fleet: null, op: null,
    on: Object.fromEntries(LAYERS.map(([k]) => [k, saved[k] !== undefined ? !!saved[k] : true])),
    replay: null, playing: false, selected: null, hl: null, hlUntil: 0, seen: null, fresh: new Map(),
    near: false, visible: true, accent: "#00d9ff", gen: 0,
  };

  // ───────── DOM
  mount.innerHTML = `
  <h2 class="panel-title">
    <span>GLOBAL ACTIVITY MAP <span class="map-sub">· LIVE PLANETARY OVERVIEW</span></span>
    <span class="title-badge" id="gm-badge">CONNECTING…</span>
  </h2>
  <div class="gm" id="gm-root">
    <div class="gm-bar">
      <div class="gm-modes" role="tablist" aria-label="Map mode">
        <button type="button" role="tab" data-mode="2d" class="on" aria-selected="true">2D TACTICAL</button>
        <button type="button" role="tab" data-mode="3d" aria-selected="false">3D GLOBE</button>
        <button type="button" role="tab" data-mode="orbit" aria-selected="false">ORBITAL</button>
        <button type="button" role="tab" data-mode="sat" aria-selected="false" title="Satellite imagery, 3D terrain and 3D city (MapLibre GL)">SATELLITE</button>
      </div>
      <div class="gm-chips">
        <button type="button" class="gm-chip" id="gm-kp" title="NOAA SWPC planetary K-index">Kp —</button>
        <span class="gm-chip gm-utc" id="gm-utc">--:--:-- UTC</span>
      </div>
      <div class="gm-actions">
        <button type="button" class="gm-btn" id="gm-me" title="Fly to your exact location in any view (asks the browser for location; falls back to this dashboard's city from its IP)">📍 MY LOCATION</button>
        <button type="button" class="gm-btn" id="gm-near" title="Focus on your location (${NEAR_KM} km ring)">◎ NEAR ME</button>
        <button type="button" class="gm-btn" id="gm-places" title="Saved places: jump to, save, rename or delete a map view">★ PLACES</button>
        <button type="button" class="gm-btn" id="gm-reset" title="Reset view">⟲</button>
        <button type="button" class="gm-btn" id="gm-full" title="Full screen" aria-label="Full screen">⤢</button>
      </div>
    </div>
    <div class="gm-body">
      <div class="gm-stage" id="gm-stage">
        <canvas class="gm-cv" id="gm-cv" aria-label="World map of live events" role="img"></canvas>
        <div class="gm-globe" id="gm-globe" hidden></div>
        <div class="gm-satv" id="gm-satv" hidden></div>
        <div class="gm-tip" id="gm-tip" hidden></div>
        <div class="gm-card" id="gm-card" hidden></div>
        <div class="gm-msg" id="gm-msg">loading world geometry…</div>
        <div class="gm-foot" id="gm-foot"></div>
      </div>
      <aside class="gm-layers" id="gm-layers" aria-label="Map layers"></aside>
    </div>
    <div class="gm-time">
      <button type="button" class="gm-btn" id="gm-play" title="Replay the last 24 h">▶</button>
      <div class="gm-scrub"><canvas id="gm-hist" aria-hidden="true"></canvas>
        <input type="range" id="gm-range" min="-1440" max="0" step="5" value="0" aria-label="Time: last 24 hours"></div>
      <button type="button" class="gm-btn gm-live on" id="gm-live">LIVE</button>
      <span class="gm-tlabel" id="gm-tlabel">LIVE</span>
    </div>
    <div class="gm-ticker" id="gm-ticker" aria-label="Latest events"><div class="gm-ticker-track" id="gm-track"><span class="gm-tick-empty">waiting for first fetch…</span></div></div>
  </div>`;
  mount.classList.add("gm-panel");
  const root = $("#gm-root"), stage = $("#gm-stage"), cv = $("#gm-cv"), ctx = cv.getContext("2d");
  const tip = $("#gm-tip"), card = $("#gm-card"), msg = $("#gm-msg");

  // ───────── layer panel
  function renderLayers() {
    const L = (S.data && S.data.layers) || {};
    $("#gm-layers").innerHTML = LAYERS.map(([k, label]) => {
      const info = L[k];
      let st = info ? info.status : (LOCAL_LAYERS[k] ? "ok" : "pending");
      let count = info ? info.count : "";
      let sub = info ? srcLine(info) : (k === "daynight" ? "solar position · local" : "");
      if (k === "fleet") {
        const f = S.fleet;
        st = f ? "ok" : "pending";
        count = f ? f.nodes.length : "";
        sub = f ? `${f.online} online · ${esc(f.city || "site")} (IP geo)` : "/api/fleet";
      }
      if (k === "flights" && !S.on.flights) sub = "off · no OpenSky calls";
      return `<button type="button" class="gm-lyr ${S.on[k] ? "on" : ""} st-${st} ${S.hl === k ? "hl" : ""}" data-l="${k}" aria-pressed="${S.on[k]}"
        title="${esc(info ? info.sources.join(", ") + " · " + st + (info.fetched_at ? " · fetched " + utc(info.fetched_at) : "") : (LOCAL_LAYERS[k] || ""))}">
        <i style="--c:${LAYER_COLOR[k]}"></i><span class="gm-ln">${label}</span><b>${count === "" ? "" : Number(count).toLocaleString()}</b>
        <span class="gm-st" aria-label="${st}"></span><small>${sub}</small></button>`;
    }).join("");
  }
  function srcLine(info) {
    const names = { usgs: "USGS", gdacs: "GDACS", eonet: "NASA EONET", gvp: "Smithsonian GVP", nws: "NWS", sachet: "NDMA SACHET",
      ioda: "IODA", swpc: "NOAA SWPC", ovation: "OVATION", opensky: "OpenSky", celestrak: "CelesTrak" };
    const prov = k => { const m = ((S.data && S.data.sources) || []).find(x => x.key === k); return m && m.meta && m.meta.provider; };
    const s = info.sources.map(k => (k === "celestrak" && /AMSAT/.test(prov(k) || "") ? "AMSAT (CelesTrak down)" : names[k] || k)).join(" + ");
    if (info.status === "pending") return s + " · fetching…";
    if (info.status === "unavailable") return s + " · unavailable";
    if (info.status === "limited") return s + " · rate-limited";
    return `${s} · ${ago(info.fetched_at)}${info.status === "stale" ? " · STALE" : info.degraded ? " · partial" : ""}`;
  }
  $("#gm-layers").addEventListener("click", e => {
    const b = e.target.closest(".gm-lyr"); if (!b) return;
    const k = b.dataset.l; S.on[k] = !S.on[k];
    store("layers", S.on);
    if (k === "flights" && S.on.flights) pollFlights();
    if (k === "satellites" && S.on.satellites && !S.sats) pollSats();
    renderLayers(); invalidate(true); syncViews();
  });

  // ───────── data
  function items() {
    const all = (S.data && S.data.items) || [];
    const T = S.replay == null ? null : nowS() + S.replay * 60;
    return all.filter(i => S.on[i.layer] && (T == null || !i.time || i.time <= T));
  }
  async function pollSummary() {
    if (document.hidden && S.data) return;
    try {
      const d = await getJSON("/api/globalmap");
      const ids = new Set(d.items.map(i => i.id));
      if (S.seen) for (const id of ids) if (!S.seen.has(id)) S.fresh.set(id, nowS());
      S.seen = ids;
      for (const [id, t] of S.fresh) if (nowS() - t > 900) S.fresh.delete(id);
      S.data = d;
      for (const i of d.items) {
        projItem(i);
        // GeoJSON (RFC 7946) rings are counter-clockwise; d3-geo reads those as the
        // complement (the whole world minus the polygon), so rewind when needed
        if (i.poly && typeof d3 !== "undefined") i.poly = i.poly.map(r => (d3.geoArea({ type: "Polygon", coordinates: [r] }) > 2 * Math.PI ? r.slice().reverse() : r));
      }
      prepAurora();
      renderLayers(); renderKp(); renderTicker(); renderHist(); renderBadge(); invalidate(true);
      syncViews();
      const pend = Object.values(d.layers).some(l => l.status === "pending");
      if (pend) setTimeout(pollSummary, 5000);
    } catch (e) {
      $("#gm-badge").textContent = "BACKEND OFFLINE";
    }
  }
  async function pollFlights() {
    if (!S.on.flights || (document.hidden && S.flights)) return;
    try {
      const d = await getJSON("/api/globalmap/layer/flights");
      if (!S.flights || !d.meta || !S.flights.meta || d.meta.time !== S.flights.meta.time) {
        S.flights = d; S.flightsAt = d.meta && d.meta.time;
        S.fl = { n: d.rows.length, lat: new Float32Array(d.rows.length), lon: new Float32Array(d.rows.length),
          x: new Float32Array(d.rows.length), y: new Float32Array(d.rows.length) };
        updateFlights(true);
      } else S.flights = Object.assign(S.flights, { status: d.status, source: d.source, gate: d.gate, count: d.count });
      if (d.status === "pending") setTimeout(pollFlights, 6000);
      renderLayers(); renderTicker();
    } catch (e) { /* summary shows the status */ }
  }
  async function pollSats() {
    if (!S.on.satellites) return;
    try {
      const d = await getJSON("/api/globalmap/layer/satellites");
      if (d.status === "pending") setTimeout(pollSats, 6000);
      if (!d.sats || !d.sats.length) { S.sats = S.sats || null; return; }
      await loadScript(CDN.sat);
      S.sats = d;
      S.satrecs = d.sats.map(s => { try { return { s, rec: satellite.twoline2satrec(s.l1, s.l2) }; } catch (e) { return null; } }).filter(Boolean);
      updateSats(true);
      renderLayers();
    } catch (e) { S.satErr = String(e.message || e); }
  }
  async function pollFleet() {
    try {
      const f = await getJSON("/api/fleet");
      const site = f.site || {};
      if (site.lat == null) return;
      const nodes = f.nodes || [];
      S.fleet = { nodes, online: nodes.filter(n => n.status === "online").length, lat: site.lat, lon: site.lon,
        city: [site.city, site.country].filter(Boolean).join(", ") };
      S.fleet.p = proj ? proj([site.lon, site.lat]) : null;
      renderLayers(); invalidate();
    } catch (e) { /* fleet optional */ }
  }
  async function locate() {
    let lat = null, lon = null, how = "", pinned = null, g = null;
    // a location the operator set (TRAVEL MODE · pinned or trip) beats every automatic guess
    try { g = await getJSON("/api/geo"); } catch (e) { /* none */ }
    if (g && g.source === "travel" && g.lat != null) {
      lat = +g.lat; lon = +g.lon; pinned = (g.trip && g.trip.name) || g.city || "set location";
      how = `set by you · ${pinned}${g.trip && g.trip.pinned ? " (pinned)" : g.trip ? " · " + g.trip.left_label : ""}`;
    }
    if (lat == null) {
      try { if (typeof userLat !== "undefined" && userLat != null && typeof userLon !== "undefined") { lat = userLat; lon = userLon; how = "dashboard location"; } } catch (e) { /* not exposed */ }
    }
    if (lat == null && g && g.lat != null) { lat = g.lat; lon = g.lon; how = g.source === "ip-geo" ? "public-IP geolocation (city-level)" : "configured location"; }
    if (lat == null) return;
    if (!S.op || S.op.lat !== lat || S.op.lon !== lon || S.op.how !== how) {
      S.op = { lat, lon, how, pinned, p: proj ? proj([lon, lat]) : null };
      invalidate(true); syncViews();
    }
  }

  // ───────── space weather chip
  function renderKp() {
    const sp = S.data && S.data.space, chip = $("#gm-kp");
    const st = S.data && S.data.layers.space;
    if (!sp || sp.kp == null) { chip.textContent = st && st.status === "unavailable" ? "Kp · SWPC unavailable" : "Kp —"; chip.className = "gm-chip"; return; }
    const g = sp.scales && sp.scales.G != null ? ` · G${sp.scales.G}` : "";
    chip.innerHTML = `<i></i>Kp ${sp.kp.toFixed(1)} · ${esc(sp.kp_label.toUpperCase())}${g}`;
    chip.className = "gm-chip kp " + (sp.kp >= 7 ? "sev4" : sp.kp >= 5 ? "sev3" : sp.kp >= 4 ? "sev2" : "sev1");
    const w = sp.wind;
    chip.title = `Kp ${sp.kp.toFixed(1)} · ${sp.kp_label.toUpperCase()}${g} — NOAA SWPC · Kp ${sp.kp} (${utc(sp.kp_time)})` + (w ? ` · solar wind ${w.speed_kms ?? "—"} km/s, Bt ${w.bt_nt ?? "—"} nT, Bz ${w.bz_nt ?? "—"} nT` : "");
  }
  function renderBadge() {
    const L = Object.values(S.data.layers);
    const live = L.filter(l => l.status === "ok").length;
    const b = $("#gm-badge");
    b.textContent = `${live}/${L.length} FEEDS LIVE`;
    b.title = L.map(l => `${l.label}: ${l.status}`).join("\n");
  }

  // ───────── ticker
  function tickerRows() {
    const rows = ((S.data && S.data.items) || []).filter(i => i.time && nowS() - i.time < DAY && (i.severity >= 2 || i.layer === "quakes"))
      .map(i => ({ t: i.time, sev: i.severity, text: i.title, layer: i.layer, id: i.id }));
    for (const a of ((S.data && S.data.space && S.data.space.alerts) || []).slice(0, 4))
      rows.push({ t: a.time, sev: a.severity, text: `SWPC ${a.kind}: ${a.title}`, layer: "space", id: a.id });
    for (const e of ((S.flights && S.flights.meta && S.flights.meta.emergencies) || []))
      rows.push({ t: S.flights.meta.time, sev: 3, text: `Squawk ${e.squawk} (${e.meaning}) reported by ${e.callsign || e.icao24}`, layer: "flights", lat: e.lat, lon: e.lon });
    const seen = new Set();
    return rows.sort((a, b) => b.t - a.t).filter(r => !seen.has(r.text) && seen.add(r.text)).slice(0, 28);
  }
  function renderTicker() {
    const rows = tickerRows(), tr = $("#gm-track");
    if (!rows.length) { tr.innerHTML = `<span class="gm-tick-empty">no events in the last 24 h from the active feeds</span>`; return; }
    const html = rows.map((r, n) => `<button type="button" class="gm-tick sev${r.sev}" data-n="${n}"><i style="--c:${LAYER_COLOR[r.layer]}"></i>
      <em>${new Date(r.t * 1000).toISOString().slice(11, 16)}Z</em>${esc(r.text)}</button>`).join("");
    tr.innerHTML = html + (reduced ? "" : `<span class="gm-dup" aria-hidden="true">${html}</span>`);
    tr.style.animationDuration = Math.max(40, rows.length * 6) + "s";
    tr._rows = rows;
  }
  $("#gm-track").addEventListener("click", e => {
    const b = e.target.closest(".gm-tick"); if (!b) return;
    const r = $("#gm-track")._rows[+b.dataset.n]; if (!r) return;
    if (r.layer === "space") return showSpaceCard();
    api.focus({ id: r.id, lat: r.lat, lon: r.lon, layer: r.layer });
  });

  // ───────── 2D projection / land
  let W = 0, H = 0, DPR = 1, proj = null, gpath = null, T = { k: 1, x: 0, y: 0 }, zoomer = null;
  let ovlT = null;
  let india = null, landBmp = null, landT = null, ovlBmp = null, ovlKey = "";
  let night = null, nightAt = 0;
  const grat = () => d3.geoGraticule10();

  // Geometry is projected ONCE into a fixed reference projection and kept as Path2D;
  // every redraw (resize, zoom, pan) is then a plain affine transform - no d3 work.
  const REF_SCALE = 1000;
  let refProj = null, refPath = null;
  const GEO = {};
  function P2(geo) { const d = geo && refPath(geo); return d ? new Path2D(d) : null; }
  async function initGeo() {
    if (typeof d3 === "undefined" || !d3.geoNaturalEarth1) await loadScript(CDN.d3);
    if (typeof topojson === "undefined") await loadScript(CDN.topo);
    refProj = d3.geoNaturalEarth1().scale(REF_SCALE).translate([0, 0]).precision(0.3);
    refPath = d3.geoPath(refProj);
    GEO.sphere = P2({ type: "Sphere" }); GEO.grat = P2(d3.geoGraticule10());
    const [l, ind] = await Promise.all([getJSON(CDN.land), getJSON(CDN.india).catch(() => null)]);
    india = ind;
    GEO.land = P2(topojson.feature(l, l.objects.land)); GEO.india = P2(india);
    msg.textContent = "";
    setTimeout(hiRes, 1500);             // sharper 1:50m coast + borders once the page is idle
  }
  async function hiRes() {
    try {
      const [w, l] = await Promise.all([getJSON(CDN.countries), getJSON(CDN.land50)]);
      const feats = topojson.feature(w, w.objects.countries).features;
      S.countryFeat = new Map(feats.map(f => [String(f.id), f]));
      if (!india) { india = feats.find(f => String(f.id) === "356"); GEO.india = P2(india); }
      const land = P2(topojson.feature(l, l.objects.land));
      const bp = new Path2D();
      for (const f of feats) { if (String(f.id) === "356") continue; const d = refPath(f); if (d) bp.addPath(new Path2D(d)); }
      GEO.land = land; GEO.borders = bp;
      landBmp = null; invalidate(true);
    } catch (e) { /* 1:110m land stays */ }
  }
  function withRef(c) {
    const s = proj.scale() / REF_SCALE, t = proj.translate(), k = T.k * s;
    c.setTransform(DPR * k, 0, 0, DPR * k, DPR * (T.k * t[0] + T.x), DPR * (T.k * t[1] + T.y));
    return k;
  }

  // The canvas never takes part in layout (absolute, 100% x 100%); its backing store is
  // sized from the stage's clientWidth/clientHeight, clamped, and debounced, so the map
  // can never feed its own size back into the dashboard grid.
  const MAX_W = 3840, MAX_H = 2160;
  let resizeT = 0;
  function scheduleResize() { clearTimeout(resizeT); resizeT = setTimeout(resize, 120); }
  function resize() {
    const cw = Math.min(MAX_W, Math.max(0, Math.floor(stage.clientWidth)));
    const ch = Math.min(MAX_H, Math.max(0, Math.floor(stage.clientHeight)));
    if (!cw || !ch) return;
    if (M && S.mode === "sat") { try { M.resize(); } catch (e) { /* map gone */ } }
    DPR = Math.min(2, window.devicePixelRatio || 1);
    if (cw === W && ch === H && cv.width === Math.round(W * DPR)) return;
    W = cw; H = ch;
    cv.width = Math.round(W * DPR); cv.height = Math.round(H * DPR);
    if (typeof d3 === "undefined" || !d3.geoNaturalEarth1) return;
    const band = { type: "MultiPoint", coordinates: [] };
    for (let lon = -180; lon <= 180; lon += 5) band.coordinates.push([lon, -58], [lon, 78]);
    proj = d3.geoNaturalEarth1().fitExtent([[6, 6], [W - 6, H - 6]], band);
    gpath = d3.geoPath(proj);
    if (!zoomer) {
      zoomer = d3.zoom().scaleExtent([1, 24]).on("zoom", e => { T = e.transform; hideTip(); invalidate(); scheduleCrisp(); })
        .filter(e => (!e.ctrlKey || e.type === "wheel") && !e.button);
      d3.select(cv).call(zoomer).on("dblclick.zoom", null);
    }
    zoomer.translateExtent([[-W * 0.1, -H * 0.1], [W * 1.1, H * 1.1]]).extent([[0, 0], [W, H]]);
    reproject(); landBmp = null; S.gen++; invalidate(true);
    if (G) G.width(W).height(H);
  }
  function reproject() {
    if (!proj) return;
    for (const i of ((S.data && S.data.items) || [])) projItem(i);
    if (S.op) S.op.p = proj([S.op.lon, S.op.lat]);
    if (S.fleet) S.fleet.p = proj([S.fleet.lon, S.fleet.lat]);
    updateFlights(true); updateSats(true); prepAurora();
  }
  function projItem(i) { i._p = proj ? proj([i.lon, i.lat]) : null; }
  let crispTimer = 0;
  function scheduleCrisp() { clearTimeout(crispTimer); crispTimer = setTimeout(() => { landBmp = null; S.gen++; invalidate(); }, 160); }

  function withT(c, t) { c.setTransform(DPR * t.k, 0, 0, DPR * t.k, DPR * t.x, DPR * t.y); }
  function buildLand() {
    const b = landBmp || document.createElement("canvas");
    b.width = cv.width; b.height = cv.height;
    const c = b.getContext("2d");
    c.setTransform(1, 0, 0, 1, 0, 0); c.clearRect(0, 0, b.width, b.height);
    if (GEO.sphere) {
      const k = withRef(c);
      c.fillStyle = "rgba(3,14,26,0.85)"; c.fill(GEO.sphere);
      c.lineWidth = 0.5 / k; c.strokeStyle = "rgba(0,217,255,0.08)"; c.stroke(GEO.grat);
      if (GEO.land) {
        c.fillStyle = "#0f2d44"; c.fill(GEO.land);
        if (GEO.borders) { c.lineWidth = 0.45 / k; c.strokeStyle = "rgba(90,170,220,0.32)"; c.stroke(GEO.borders); }
        if (GEO.india) {        // official boundary, drawn opaque over any neighbouring line
          c.fillStyle = "#0f2d44"; c.fill(GEO.india);
          c.lineWidth = 0.9 / k; c.strokeStyle = "rgba(0,217,255,0.55)"; c.stroke(GEO.india);
        }
        c.lineWidth = 0.7 / k; c.strokeStyle = "rgba(0,217,255,0.45)"; c.stroke(GEO.land);
      }
      c.lineWidth = 1 / k; c.strokeStyle = "rgba(0,217,255,0.35)"; c.stroke(GEO.sphere);
    }
    landBmp = b; landT = { k: T.k, x: T.x, y: T.y };
  }

  // solar position → night hemisphere (real, computed locally)
  function subsolar(t) {
    const d = new Date(t * 1000), jd = t / 86400 + 2440587.5, n = jd - 2451545.0;
    const L = (280.46 + 0.9856474 * n) % 360, g = ((357.528 + 0.9856003 * n) % 360) * Math.PI / 180;
    const lam = (L + 1.915 * Math.sin(g) + 0.02 * Math.sin(2 * g)) * Math.PI / 180, eps = (23.439 - 4e-7 * n) * Math.PI / 180;
    const dec = Math.asin(Math.sin(eps) * Math.sin(lam));
    const ra = Math.atan2(Math.cos(eps) * Math.sin(lam), Math.cos(lam));
    const gmst = (280.46061837 + 360.98564736629 * n) % 360;
    let lon = (ra * 180 / Math.PI - gmst) % 360; if (lon < -180) lon += 360; if (lon > 180) lon -= 360;
    return [lon, dec * 180 / Math.PI, d];
  }
  function nightShape(t) {
    const [lon, lat] = subsolar(t);
    return d3.geoCircle().center([lon + 180, -lat]).radius(90)();
  }

  function prepAurora() {
    const a = S.data && S.data.aurora;
    S.aur = null;
    if (!a || !proj) return;
    S.aur = { cells: a.cells.map(c => { const p = proj([c[0], c[1]]); return p ? [p[0], p[1], c[2]] : null; }).filter(Boolean),
      north: a.north, south: a.south };
  }

  function buildOverlay(t) {
    const key = [S.gen, W, H, Math.floor(t / 60), S.on.daynight, S.on.space, S.on.wxalerts, S.on.outages,
      S.data && S.data.generated, S.hl].join("|");
    if (key === ovlKey && ovlBmp) return false;
    ovlKey = key;
    const b = ovlBmp || document.createElement("canvas");
    b.width = cv.width; b.height = cv.height;
    const c = b.getContext("2d");
    c.setTransform(1, 0, 0, 1, 0, 0); c.clearRect(0, 0, b.width, b.height);
    const k = withRef(c);
    if (S.on.outages && S.countryFeat) {
      c.globalAlpha = dim("outages");
      for (const i of items().filter(i => i.layer === "outages")) {
        const f = S.countryFeat.get(String(i.iso_num)); if (!f) continue;
        const cp = f._p2 || (f._p2 = P2(f)); if (!cp) continue;
        c.fillStyle = "rgba(176,124,255,0.22)"; c.fill(cp);
        c.lineWidth = 0.8 / k; c.strokeStyle = "rgba(176,124,255,0.7)"; c.stroke(cp);
      }
    }
    if (S.on.daynight) {
      c.globalAlpha = 1;
      const np = P2(nightShape(t));
      c.fillStyle = "rgba(0,4,12,0.42)"; c.fill(np);
      c.lineWidth = 1 / k; c.strokeStyle = "rgba(255,200,90,0.18)"; c.stroke(np);
    }
    if (S.on.space && S.aur) {
      c.globalAlpha = dim("space");
      c.save(); withT(c, T);
      const s = Math.max(1.4, 2.2 * Math.min(T.k, 3)) / T.k;
      for (const [x, y, pr] of S.aur.cells) { c.fillStyle = `rgba(57,255,159,${Math.min(0.5, pr / 90)})`; c.fillRect(x - s, y - s, 2 * s, 2 * s); }
      c.restore();
      c.lineWidth = 1.1 / k; c.strokeStyle = "rgba(57,255,159,0.75)"; c.setLineDash([4 / k, 3 / k]);
      for (const edge of [S.aur.north, S.aur.south]) {
        if (edge.length < 2) continue;
        if (!edge._p2) edge._p2 = P2({ type: "LineString", coordinates: edge });
        c.stroke(edge._p2);
      }
      c.setLineDash([]);
    }
    if (S.on.wxalerts) {
      c.globalAlpha = dim("wxalerts");
      for (const i of items().filter(i => i.poly)) {
        if (!i._p2) i._p2 = P2({ type: "MultiPolygon", coordinates: i.poly.map(r => [r]) });
        if (!i._p2) continue;
        c.fillStyle = hexA(SEV[i.severity], 0.22); c.fill(i._p2);
        c.lineWidth = 0.8 / k; c.strokeStyle = hexA(SEV[i.severity], 0.8); c.stroke(i._p2);
      }
    }
    c.globalAlpha = 1;
    ovlBmp = b; ovlT = { k: T.k, x: T.x, y: T.y };
    return true;
  }
  function hexA(h, a) { const n = parseInt(h.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`; }
  const dim = l => (S.hl && S.hlUntil > nowS() && S.hl !== l ? 0.22 : 1);

  // ───────── flights (dead reckoning between OpenSky reports, ≤10 min)
  function updateFlights(force) {
    const f = S.flights, fl = S.fl;
    if (!f || !fl || !proj) return;
    const dtBase = Math.min(600, Math.max(0, nowS() - (f.meta && f.meta.time || nowS())));
    for (let n = 0; n < fl.n; n++) {
      const r = f.rows[n];
      let lat = r[4], lon = r[3];
      if (r[6] && r[7] != null) {
        const d = r[6] * dtBase, a = r[7] * Math.PI / 180;
        lat += d * Math.cos(a) / 111320;
        lon += d * Math.sin(a) / (111320 * Math.max(0.2, Math.cos(lat * Math.PI / 180)));
        if (lon > 180) lon -= 360; if (lon < -180) lon += 360;
      }
      fl.lat[n] = lat; fl.lon[n] = lon;
      const p = proj([lon, lat]); fl.x[n] = p ? p[0] : NaN; fl.y[n] = p ? p[1] : NaN;
    }
    fl.dt = dtBase;
    if (G && isGlobe() && !force) syncGlobeFlights();
  }

  // ───────── satellites (SGP4 via satellite.js, propagated client-side)
  function satAt(rec, date) {
    const pv = satellite.propagate(rec, date);
    if (!pv || !pv.position || typeof pv.position !== "object") return null;
    const g = satellite.eciToGeodetic(pv.position, satellite.gstime(date));
    const v = pv.velocity ? Math.hypot(pv.velocity.x, pv.velocity.y, pv.velocity.z) : null;
    const lat = satellite.degreesLat(g.latitude), lon = satellite.degreesLong(g.longitude);
    if (!isFinite(lat) || !isFinite(lon) || !isFinite(g.height)) return null;
    return { lat, lon, alt: g.height, v };
  }
  function satTime() { return new Date((S.replay == null ? nowS() : nowS() + S.replay * 60) * 1000); }
  function updateSats(force) {
    if (!S.satrecs.length || typeof satellite === "undefined") return;
    const date = satTime();
    S.satPos = S.satrecs.map(o => {
      const q = satAt(o.rec, date); if (!q) return null;
      q.s = o.s; q.rec = o.rec; q.p = proj ? proj([q.lon, q.lat]) : null;
      q.iss = o.s.id === 25544; return q;
    }).filter(Boolean);
    const iss = S.satrecs.find(o => o.s.id === 25544);
    if (iss && (force || !S.issAt || Math.abs(date - S.issAt) > 30000)) {
      S.issAt = date; S.issTrack = [];
      for (let m = -50; m <= 95; m += 1) {
        const q = satAt(iss.rec, new Date(+date + m * 60000)); if (q) S.issTrack.push([q.lon, q.lat, q.alt, m]);
      }
    }
    if (G && isGlobe()) syncGlobeSats();
  }

  // ───────── 2D draw
  let dirty = true, lastDraw = 0, raf = 0, frameMs = 0;
  function invalidate(ovl) { if (ovl) ovlKey = ""; dirty = true; kickLoop(); }
  function animating() {
    if (reduced) return false;
    if (S.playing) return true;
    return items().some(i => i.severity >= 4 || S.fresh.has(i.id)) || !!S.selected;
  }
  function kickLoop() { if (!raf && S.visible && S.mode === "2d") raf = requestAnimationFrame(loop); }
  let lastSlow = 0;
  function loop(ts) {
    raf = 0;
    if (!S.visible || S.mode !== "2d") return;
    if (ts - lastSlow > 1000) { lastSlow = ts; updateFlights(); updateSats(); dirty = true; tickClock(); }
    const anim = animating();
    if (dirty || (anim && ts - lastDraw > 33)) { draw(ts); lastDraw = ts; dirty = false; }
    raf = requestAnimationFrame(loop);
  }
  function draw(ts) {
    if (!proj || !W) return;
    const t0 = performance.now(), k = T.k;
    const tNow = S.replay == null ? nowS() : nowS() + S.replay * 60;
    let tA = performance.now();
    if (!landBmp) { buildLand(); S.landMs = performance.now() - tA; }
    tA = performance.now();
    if (buildOverlay(tNow)) S.ovlMs = performance.now() - tA;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, cv.width, cv.height);
    for (const [bmp, bt] of [[landBmp, landT], [ovlBmp, ovlT]]) {
      const r = T.k / bt.k;
      ctx.setTransform(r, 0, 0, r, DPR * (T.x - bt.x * r), DPR * (T.y - bt.y * r));
      ctx.drawImage(bmp, 0, 0);
    }
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    const X = p => T.x + T.k * p[0], Y = p => T.y + T.k * p[1];
    const zs = Math.min(2.2, 0.8 + Math.log2(k) * 0.35);
    // flights
    if (S.on.flights && S.fl && S.replay == null) {
      ctx.globalAlpha = 0.75 * dim("flights");
      const fl = S.fl;
      ctx.fillStyle = LAYER_COLOR.flights;
      const sz = k > 3 ? 2 : 1.4;
      ctx.beginPath();
      for (let n = 0; n < fl.n; n++) {
        const x = T.x + k * fl.x[n], y = T.y + k * fl.y[n];
        if (x < -4 || y < -4 || x > W + 4 || y > H + 4 || x !== x) continue;
        ctx.rect(x - sz / 2, y - sz / 2, sz, sz);
      }
      ctx.fill();
      if (k > 3) {                         // heading ticks when zoomed in
        ctx.strokeStyle = LAYER_COLOR.flights; ctx.lineWidth = 1; ctx.beginPath();
        for (let n = 0; n < fl.n; n++) {
          const tr = S.flights.rows[n][7]; if (tr == null) continue;
          const x = T.x + k * fl.x[n], y = T.y + k * fl.y[n];
          if (x < 0 || y < 0 || x > W || y > H) continue;
          const a = tr * Math.PI / 180; ctx.moveTo(x, y); ctx.lineTo(x + 6 * Math.sin(a), y - 6 * Math.cos(a));
        }
        ctx.stroke();
      }
      for (const e of ((S.flights.meta && S.flights.meta.emergencies) || [])) {
        const p = proj([e.lon, e.lat]); if (!p) continue;
        ring(X(p), Y(p), 7, "#ff3b5c", 1.5);
      }
      ctx.globalAlpha = 1;
    }
    // ISS ground track + satellites
    if (S.on.satellites && S.satPos.length) {
      ctx.globalAlpha = dim("satellites");
      if (S.issTrack.length) {
        ctx.lineWidth = 1.2; ctx.setLineDash([5, 4]);
        let prev = null;
        ctx.strokeStyle = "rgba(255,255,255,0.55)"; ctx.beginPath();
        for (const [lo, la] of S.issTrack) {
          const p = proj([lo, la]); if (!p) { prev = null; continue; }
          const x = X(p), y = Y(p);
          if (prev && Math.abs(lo - prev) < 90) ctx.lineTo(x, y); else ctx.moveTo(x, y);
          prev = lo;
        }
        ctx.stroke(); ctx.setLineDash([]);
      }
      ctx.fillStyle = LAYER_COLOR.satellites; ctx.beginPath();
      for (const q of S.satPos) { if (!q.p || q.iss) continue; const x = X(q.p), y = Y(q.p); ctx.moveTo(x + 1.5, y); ctx.arc(x, y, 1.5, 0, 6.283); }
      ctx.fill();
      const iss = S.satPos.find(q => q.iss);
      if (iss && iss.p) {
        const x = X(iss.p), y = Y(iss.p);
        ctx.shadowColor = "#fff"; ctx.shadowBlur = 10; ctx.fillStyle = "#fff";
        ctx.fillRect(x - 3, y - 3, 6, 6); ctx.shadowBlur = 0;
        ctx.strokeStyle = "#fff"; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(x - 9, y); ctx.lineTo(x + 9, y); ctx.stroke();
        label("ISS", x + 8, y - 6, "#fff");
      }
      ctx.globalAlpha = 1;
    }
    // events (batched: rare enough to draw individually)
    const list = items().filter(i => i._p);
    const pulse = ts ? (ts % 1800) / 1800 : 0;
    for (const i of list) {
      if (i.poly && S.on.wxalerts) continue;          // drawn as polygon in the overlay
      const x = X(i._p), y = Y(i._p);
      if (x < -10 || y < -10 || x > W + 10 || y > H + 10) continue;
      ctx.globalAlpha = dim(i.layer) * (i.stale ? 0.55 : 1);
      glyph(i, x, y, zs);
      if (!reduced && (i.severity >= 4 || S.fresh.has(i.id))) ring(x, y, 4 + 14 * pulse, SEV[Math.max(2, i.severity)], 1.4, 1 - pulse);
    }
    ctx.globalAlpha = 1;
    // fleet
    if (S.on.fleet && S.fleet && S.fleet.p) {
      const x = X(S.fleet.p), y = Y(S.fleet.p);
      hex(x, y, 6, S.accent); label(`FLEET ${S.fleet.online}/${S.fleet.nodes.length}`, x + 9, y + 12, S.accent);
    }
    // operator
    if (S.op && S.op.p) {
      const x = X(S.op.p), y = Y(S.op.p);
      if (S.near) {
        ctx.save(); withT(ctx, T); ctx.beginPath(); gpathCtx()(d3.geoCircle().center([S.op.lon, S.op.lat]).radius(NEAR_KM / 111.2)());
        ctx.fillStyle = hexA("#00d9ff", 0.06); ctx.fill(); ctx.setLineDash([4 / k, 4 / k]); ctx.lineWidth = 1 / k; ctx.strokeStyle = S.accent; ctx.stroke(); ctx.restore();
        ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
      }
      ctx.strokeStyle = "#fff"; ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.arc(x, y, 5, 0, 6.283); ctx.moveTo(x - 10, y); ctx.lineTo(x - 6, y); ctx.moveTo(x + 6, y); ctx.lineTo(x + 10, y);
      ctx.moveTo(x, y - 10); ctx.lineTo(x, y - 6); ctx.moveTo(x, y + 6); ctx.lineTo(x, y + 10); ctx.stroke();
      ctx.fillStyle = S.accent; ctx.beginPath(); ctx.arc(x, y, 2, 0, 6.283); ctx.fill();
      label("YOU", x + 9, y - 7, "#fff");
    }
    // selection
    const sel = S.selected && selPos();
    if (sel) ring(X(sel), Y(sel), 11 + (reduced ? 0 : 3 * Math.sin((ts || 0) / 200)), "#fff", 1.5);
    frameMs = performance.now() - t0;
    S.frameMs = frameMs;
  }
  let gctxPath = null;
  function gpathCtx() { if (!gctxPath) gctxPath = d3.geoPath(proj, ctx); else gctxPath.projection(proj); return gctxPath; }
  function ring(x, y, r, col, w, a) { ctx.save(); ctx.globalAlpha *= (a == null ? 1 : a); ctx.strokeStyle = col; ctx.lineWidth = w; ctx.beginPath(); ctx.arc(x, y, r, 0, 6.283); ctx.stroke(); ctx.restore(); }
  function label(t, x, y, col) { ctx.font = "600 9px 'Share Tech Mono', monospace"; ctx.fillStyle = "rgba(0,0,0,0.6)"; ctx.fillText(t, x + 1, y + 1); ctx.fillStyle = col; ctx.fillText(t, x, y); }
  function hex(x, y, r, col) {
    ctx.beginPath(); for (let n = 0; n < 6; n++) { const a = Math.PI / 3 * n + Math.PI / 6; ctx[n ? "lineTo" : "moveTo"](x + r * Math.cos(a), y + r * Math.sin(a)); }
    ctx.closePath(); ctx.fillStyle = hexA("#00d9ff", 0.25); ctx.fill(); ctx.strokeStyle = col; ctx.lineWidth = 1.4; ctx.stroke();
  }
  function glyph(i, x, y, zs) {
    const col = i.layer === "outages" ? LAYER_COLOR.outages : SEV[i.severity];
    ctx.fillStyle = col; ctx.strokeStyle = "rgba(0,0,0,0.7)"; ctx.lineWidth = 0.8;
    ctx.beginPath();
    if (i.layer === "quakes") {
      const r = (2 + Math.max(0, (i.mag || 2.5) - 2.5) * 1.5) * zs; ctx.arc(x, y, r, 0, 6.283);
      ctx.globalAlpha *= 0.85; ctx.fill(); ctx.stroke(); return;
    }
    const r = 3.6 * zs;
    if (i.layer === "volcanoes" || i.type === "wildfire") { ctx.moveTo(x, y - r * 1.2); ctx.lineTo(x + r, y + r * 0.8); ctx.lineTo(x - r, y + r * 0.8); ctx.closePath(); }
    else if (i.layer === "disasters") { ctx.moveTo(x, y - r * 1.2); ctx.lineTo(x + r, y); ctx.lineTo(x, y + r * 1.2); ctx.lineTo(x - r, y); ctx.closePath(); }
    else if (i.layer === "outages") { ctx.arc(x, y, r * 1.2, 0, 6.283); ctx.strokeStyle = col; ctx.lineWidth = 2; ctx.stroke(); return; }
    else if (i.layer === "wxalerts") { ctx.rect(x - r * 0.85, y - r * 0.85, r * 1.7, r * 1.7); }
    else ctx.arc(x, y, r, 0, 6.283);
    ctx.fill(); ctx.stroke();
    if (i.approx) { ctx.setLineDash([2, 2]); ctx.strokeStyle = col; ctx.beginPath(); ctx.arc(x, y, r * 2, 0, 6.283); ctx.stroke(); ctx.setLineDash([]); }
  }
  function selPos() {
    const s = S.selected;
    if (s.kind === "item") return s.it._p;
    if (s.kind === "flight" && S.fl) return [S.fl.x[s.n], S.fl.y[s.n]];
    if (s.kind === "sat") { const q = S.satPos.find(q => q.s.id === s.id); return q && q.p; }
    return null;
  }

  // ───────── hit test, tooltip, detail card
  function hitAt(mx, my) {
    let best = null, bd = 1e9;
    const X = p => T.x + T.k * p[0], Y = p => T.y + T.k * p[1];
    const consider = (d, o, lim) => { if (d < lim && d < bd) { bd = d; best = o; } };
    for (const i of items()) if (i._p) consider(Math.hypot(X(i._p) - mx, Y(i._p) - my), { kind: "item", it: i }, 10);
    if (best) return best;
    if (S.op && S.op.p) consider(Math.hypot(X(S.op.p) - mx, Y(S.op.p) - my), { kind: "op" }, 9);
    if (S.on.fleet && S.fleet && S.fleet.p) consider(Math.hypot(X(S.fleet.p) - mx, Y(S.fleet.p) - my), { kind: "fleet" }, 9);
    if (S.on.satellites) for (const q of S.satPos) if (q.p) consider(Math.hypot(X(q.p) - mx, Y(q.p) - my), { kind: "sat", id: q.s.id }, 7);
    if (best) return best;
    if (S.on.flights && S.fl && S.replay == null) {
      const fl = S.fl;
      for (let n = 0; n < fl.n; n++) { const dx = T.x + T.k * fl.x[n] - mx; if (dx > 6 || dx < -6) continue; consider(Math.hypot(dx, T.y + T.k * fl.y[n] - my), { kind: "flight", n }, 6); }
    }
    return best;
  }
  function describe(o) {
    if (o.kind === "item") { const i = o.it; return { title: i.title, sub: `${layerName(i.layer)} · ${SEV_NAME[i.severity]} · ${ago(i.time)}`, col: SEV[i.severity] }; }
    if (o.kind === "flight") { const r = S.flights.rows[o.n]; return { title: r[1] || r[0], sub: `AIRCRAFT · ${r[2]} · ${r[5] != null ? Math.round(r[5] * 3.281).toLocaleString() + " ft" : "alt —"}`, col: LAYER_COLOR.flights }; }
    if (o.kind === "sat") { const q = S.satPos.find(q => q.s.id === o.id); return q ? { title: q.s.name, sub: `SATELLITE · ${Math.round(q.alt)} km · ${q.s.group}`, col: LAYER_COLOR.satellites } : null; }
    if (o.kind === "fleet") return { title: `BUCS fleet · ${S.fleet.nodes.length} node(s)`, sub: `${S.fleet.online} online · ${S.fleet.city}`, col: S.accent };
    if (o.kind === "op") return { title: "Your location", sub: S.op.how, col: "#fff" };
    return null;
  }
  const layerName = l => (LAYERS.find(x => x[0] === l) || [l, l.toUpperCase()])[1];
  function showTip(o, mx, my) {
    const d = o && describe(o);
    if (!d) return hideTip();
    tip.innerHTML = `<b style="color:${d.col}">${esc(d.title)}</b><span>${esc(d.sub)}</span>`;
    tip.hidden = false;
    const tw = tip.offsetWidth, th = tip.offsetHeight;
    tip.style.left = Math.min(W - tw - 6, mx + 12) + "px"; tip.style.top = Math.max(4, Math.min(H - th - 4, my - th - 8)) + "px";
  }
  function hideTip() { tip.hidden = true; }
  let moveRaf = 0;
  cv.addEventListener("pointermove", e => {
    if (moveRaf) return;
    const r = cv.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
    moveRaf = requestAnimationFrame(() => { moveRaf = 0; const o = hitAt(mx, my); cv.style.cursor = o ? "pointer" : "grab"; showTip(o, mx, my); });
  });
  cv.addEventListener("pointerleave", hideTip);
  cv.addEventListener("click", e => {
    const r = cv.getBoundingClientRect(), o = hitAt(e.clientX - r.left, e.clientY - r.top);
    if (o) select(o); else closeCard();
  });

  function row(k, v) { return v == null || v === "" ? "" : `<div><dt>${k}</dt><dd>${v}</dd></div>`; }
  function distRow(lat, lon) { return S.op ? row("FROM YOU", Math.round(km(S.op.lat, S.op.lon, lat, lon)).toLocaleString() + " km") : ""; }
  function select(o) {
    S.selected = o; hideTip();
    let h = "";
    if (o.kind === "item") {
      const i = o.it, src = (S.data.sources || []).find(s => s.key === srcKey(i));
      h = `<div class="gm-card-h" style="--c:${SEV[i.severity]}"><span>${layerName(i.layer)}</span><em>${SEV_NAME[i.severity]}</em></div>
        <h3>${esc(i.title)}</h3>${i.detail ? `<p>${esc(i.detail)}</p>` : ""}
        <dl>${row("TIME", i.time ? `${utc(i.time)} · ${ago(i.time)}` : "")}${i.until ? row("UNTIL", utc(i.until)) : ""}
        ${i.mag != null ? row("MAGNITUDE", "M" + Number(i.mag).toFixed(1)) : ""}
        ${row("POSITION", ll(i.lat, i.lon) + (i.approx ? " · approx (area centroid)" : ""))}${distRow(i.lat, i.lon)}
        ${row("SOURCE", esc(i.source) + (src ? ` · fetched ${ago(src.last_ok)}` : ""))}${i.stale ? row("STATUS", "STALE — source unreachable, last good data") : ""}</dl>
        ${safeUrl(i.link) ? `<a href="${esc(safeUrl(i.link))}" target="_blank" rel="noopener noreferrer">OPEN SOURCE · ${esc(i.source)} ↗</a>` : `<p class="gm-nosrc">SOURCE · ${esc(i.source)} (no public page for this item)</p>`}`;
    } else if (o.kind === "flight") {
      const r = S.flights.rows[o.n], m = S.flights.meta || {};
      const sq = r[10] && { 7500: "unlawful interference", 7600: "radio failure", 7700: "general emergency" }[r[10]];
      h = `<div class="gm-card-h" style="--c:${LAYER_COLOR.flights}"><span>AIR TRAFFIC</span><em>${sq ? "SQUAWK " + r[10] : "AIRBORNE"}</em></div>
        <h3>${esc(r[1] || "(no callsign)")} <small>${esc(r[0])}</small></h3>
        <dl>${row("REGISTERED", esc(r[2]))}${row("ALTITUDE", r[5] != null ? `${Math.round(r[5] * 3.281).toLocaleString()} ft · ${r[5].toLocaleString()} m` : "—")}
        ${row("SPEED", r[6] != null ? `${Math.round(r[6] * 1.944)} kt` : "—")}${row("HEADING", r[7] != null ? r[7] + "°" : "—")}
        ${row("CLIMB", r[8] != null ? r[8] + " m/s" : "")}${sq ? row("SQUAWK", `${r[10]} · ${sq} (as transmitted)`) : ""}
        ${row("POSITION", ll(S.fl.lat[o.n], S.fl.lon[o.n]))}${distRow(S.fl.lat[o.n], S.fl.lon[o.n])}
        ${row("REPORTED", `${utc(m.time)} · position extrapolated ${Math.round(S.fl.dt || 0)} s from heading & speed`)}
        ${row("SOURCE", "OpenSky Network (anonymous state vectors)")}</dl>
        ${adsbx(r[0]) ? `<a href="${esc(adsbx(r[0]))}" target="_blank" rel="noopener noreferrer">OPEN ON ADS-B EXCHANGE ↗</a>` : `<p class="gm-nosrc">SOURCE · OpenSky Network (no valid ICAO address to link)</p>`}`;
    } else if (o.kind === "sat") {
      const q = S.satPos.find(q => q.s.id === o.id); if (!q) return;
      const mm = parseFloat(q.s.l2.slice(52, 63)), period = mm ? 1440 / mm : null, inc = parseFloat(q.s.l2.slice(8, 16));
      h = `<div class="gm-card-h" style="--c:${LAYER_COLOR.satellites}"><span>SATELLITE · ${esc(q.s.group.toUpperCase())}</span><em>NORAD ${q.s.id}</em></div>
        <h3>${esc(q.s.name)}</h3>
        <dl>${row("ALTITUDE", Math.round(q.alt).toLocaleString() + " km")}${row("VELOCITY", q.v ? q.v.toFixed(2) + " km/s" : "")}
        ${row("PERIOD", period ? period.toFixed(1) + " min" : "")}${row("INCLINATION", isFinite(inc) ? inc.toFixed(1) + "°" : "")}
        ${row("SUB-POINT", ll(q.lat, q.lon))}${distRow(q.lat, q.lon)}
        ${row("SOURCE", esc((S.sats.meta && S.sats.meta.provider) || "CelesTrak") + " element set · SGP4 propagated in your browser" + (S.sats.source ? " · fetched " + ago(S.sats.source.last_ok) : ""))}</dl>
        ${satUrl(q.s) ? `<a href="${esc(satUrl(q.s))}" target="_blank" rel="noopener noreferrer">SATELLITE PAGE · N2YO ↗</a>` : ""}
        ${celestrakUrl(q.s.id) ? `<a href="${esc(celestrakUrl(q.s.id))}" target="_blank" rel="noopener noreferrer">ELEMENT SET · CELESTRAK ↗</a>` : ""}`;
    } else if (o.kind === "fleet") {
      const f = S.fleet;
      h = `<div class="gm-card-h" style="--c:${S.accent}"><span>BUCS FLEET</span><em>${f.online}/${f.nodes.length} ONLINE</em></div>
        <h3>${esc(f.city || "Fleet site")}</h3>
        <dl>${f.nodes.slice(0, 8).map(n => row(esc((n.name || n.node_id || "node").toUpperCase()), `${esc(n.status)}${n.cpu != null ? ` · CPU ${Math.round(n.cpu)}%` : ""}`)).join("")}
        ${row("LOCATION", S.op && S.op.pinned ? "the location you set (TRAVEL MODE)" : "host public-IP geolocation (approximate)")}</dl>
        <p class="gm-nosrc">SOURCE · BUCS fleet registry (/api/fleet node reports; no web page)</p>`;
    } else if (o.kind === "op") {
      h = `<div class="gm-card-h" style="--c:#fff"><span>OPERATOR</span><em>${S.op.pinned ? "📌 PINNED" : "YOU"}</em></div><h3>${S.op.pinned ? esc(S.op.pinned) + " · " : ""}${ll(S.op.lat, S.op.lon)}</h3>
        <dl>${row("FROM", esc(S.op.how))}${row(`WITHIN ${NEAR_KM} KM`, nearCount() + " event(s)")}</dl>
        <p class="gm-nosrc">SOURCE · ${S.op.pinned ? "TRAVEL MODE (the location you set on this PC)" : "this browser / this machine"} (location; no web page)</p>`;
    }
    openCard(h); invalidate(); satSel();
  }
  function srcKey(i) {
    const id = String(i.id || ""); const p = id.split(":")[0].replace("-zone", "");
    return p === "nws" ? "nws" : p;
  }
  function openCard(h) {
    card.innerHTML = `<button type="button" class="gm-x" aria-label="Close">✕</button>${h}`;
    card.hidden = false;
  }
  function closeCard() { card.hidden = true; S.selected = null; invalidate(); if (G) syncGlobeRings(); satSel(); }
  card.addEventListener("click", e => { if (e.target.closest(".gm-x")) closeCard(); });
  document.addEventListener("keydown", e => { if (e.key === "Escape" && !card.hidden) closeCard(); });
  function nearCount() { return S.op ? items().filter(i => km(S.op.lat, S.op.lon, i.lat, i.lon) <= NEAR_KM).length : 0; }

  function showSpaceCard() {
    const sp = S.data && S.data.space, a = S.data && S.data.aurora, st = S.data && S.data.layers.space;
    if (!sp) { openCard(`<div class="gm-card-h"><span>SPACE WEATHER</span><em>${esc(st ? st.status.toUpperCase() : "—")}</em></div><p>NOAA SWPC data not available yet.</p>`); return; }
    const sc = sp.scales || {}, w = sp.wind || {}, swpcLinks = sp.links || SWPC_LINKS;
    const bars = (sp.kp_3h || []).map(h => `<i title="${utc(h.time)} Kp ${h.kp}" style="height:${Math.max(6, h.kp / 9 * 100)}%;--c:${h.kp >= 5 ? SEV[3] : h.kp >= 4 ? SEV[2] : "#39ff9f"}"></i>`).join("");
    openCard(`<div class="gm-card-h" style="--c:#39ff9f"><span>SPACE WEATHER · NOAA SWPC</span><em>${esc(sp.kp_label.toUpperCase())}</em></div>
      <h3>Kp ${sp.kp != null ? sp.kp.toFixed(2) : "—"} <small>${ago(sp.kp_time)}</small></h3>
      <div class="gm-kpbars">${bars}</div>
      <dl>${row("NOAA SCALES", `G${sc.G ?? "—"} · S${sc.S ?? "—"} · R${sc.R ?? "—"}`)}${row("SOLAR WIND", w.speed_kms != null ? `${w.speed_kms} km/s` : "—")}
      ${row("IMF", w.bt_nt != null ? `Bt ${w.bt_nt} nT · Bz ${w.bz_nt} nT` : "—")}
      ${a ? row("AURORA OVAL", `equatorward edge of ≥${a.threshold}% probability · OVATION ${utc(a.forecast)}`) : ""}</dl>
      ${(sp.alerts || []).slice(0, 4).map(x => `<p class="gm-al">${utc(x.time)} · ${safeUrl(x.link) ? `<a href="${esc(safeUrl(x.link))}" target="_blank" rel="noopener noreferrer"><b>${esc(x.kind)}</b> ${esc(x.title)} ↗</a>` : `<b>${esc(x.kind)}</b> ${esc(x.title)}`}</p>`).join("") || "<p>No SWPC alerts in the last 24 h.</p>"}
      <div class="gm-srcs">${[["kp", "Kp INDEX"], ["scales", "NOAA SCALES"], ["wind", "SOLAR WIND"], ["aurora", "AURORA"], ["alerts", "ALERTS"]]
        .map(([k, l]) => safeUrl(swpcLinks[k]) ? `<a href="${esc(safeUrl(swpcLinks[k]))}" target="_blank" rel="noopener noreferrer">${l} · SWPC ↗</a>` : "").join("")}</div>`);
  }
  $("#gm-kp").addEventListener("click", () => { api.highlight("space"); showSpaceCard(); });

  // ───────── view control
  function zoomTo(lat, lon, k, ms, satZ) {
    if (S.mode === "sat") { satFly(lat, lon, satZ != null ? satZ : Math.min(17, Math.log2(Math.max(1, k)) + 2), ms); return; }
    if (S.mode !== "2d") { if (G) G.pointOfView({ lat, lng: lon, altitude: S.mode === "orbit" ? 2.6 : 1.4 }, ms || 1000); return; }
    const p = proj && proj([lon, lat]); if (!p || !zoomer) return;
    const t = d3.zoomIdentity.translate(W / 2 - k * p[0], H / 2 - k * p[1]).scale(k);
    const sel = d3.select(cv);
    (reduced ? sel : sel.transition().duration(ms || 900)).call(zoomer.transform, t);
  }
  $("#gm-near").addEventListener("click", async () => {
    await locate();
    if (!S.op) { msg.textContent = "location unavailable (no GPS / IP geolocation)"; return; }
    S.near = !S.near; $("#gm-near").classList.toggle("on", S.near);
    if (S.near) { zoomTo(S.op.lat, S.op.lon, 5); select({ kind: "op" }); } else invalidate();
  });
  // 📍 MY LOCATION (v8.6) — every view. Exact when the browser shares its position (the
  // dashboard runs on localhost, a secure context); otherwise the dashboard's IP-based city,
  // labelled as such. The position stays in this page.
  async function myLocation() {
    const btn = $("#gm-me"); if (btn) btn.classList.add("busy");
    msg.textContent = "locating…";
    let pos = null;
    if (navigator.geolocation && window.isSecureContext) {
      pos = await new Promise(res => navigator.geolocation.getCurrentPosition(p => res(p), () => res(null),
        { enableHighAccuracy: true, timeout: 12000, maximumAge: 60000 }));
    }
    let lat, lon, how, acc = null;
    await locate();
    if (S.op && S.op.pinned && (!pos || pos.coords.accuracy > 1000)) pos = null;   // a coarse browser guess must not move a location you set
    if (pos) { lat = pos.coords.latitude; lon = pos.coords.longitude; acc = Math.round(pos.coords.accuracy); how = `browser location · ±${acc.toLocaleString()} m`; }
    else {
      if (!S.op) { msg.textContent = "location unavailable (permission declined and no IP location)"; if (btn) btn.classList.remove("busy"); return null; }
      lat = S.op.lat; lon = S.op.lon; how = S.op.pinned ? S.op.how : `${S.op.how} · city-level (allow location for exact)`;
    }
    S.op = { lat, lon, how, acc, pinned: pos ? null : S.op && S.op.pinned, p: proj ? proj([lon, lat]) : null };
    invalidate(true); syncViews();
    const precise = (acc != null && acc < 3000) || !!S.op.pinned;
    if (S.mode === "sat") { satFly(lat, lon, precise ? 16.5 : 11); if (M && M._gmReady) setData("gm-dash", [pt(lon, lat)]); }
    else if (S.mode === "2d") zoomTo(lat, lon, precise ? 48 : 12);
    else if (G) G.pointOfView({ lat, lng: lon, altitude: precise ? 0.06 : 0.45 }, reduced ? 0 : 1600);
    select({ kind: "op" });
    msg.textContent = "📍 " + how;
    setTimeout(() => { if (msg.textContent.startsWith("📍")) msg.textContent = ""; }, 7000);
    if (btn) btn.classList.remove("busy");
    return { lat, lon, how, acc };
  }
  $("#gm-me").addEventListener("click", myLocation);
  // TRAVEL MODE changed (panel, voice or another tab): move the YOU pin, and the dashboard pin if it is showing
  window.addEventListener("bucs-msg", e => {
    const m = e.detail; if (!m || m.type !== "travel") return;
    setTimeout(async () => { await locate(); if (dash) trackDashboard(); }, 400);
  });
  // fly to a named place (voice: "show Tokyo on the map") — Open-Meteo geocoding, keyless
  async function flyToPlace(q) {
    q = String(q || "").trim(); if (!q) return null;
    msg.textContent = `finding ${q}…`;
    try {
      const r = await fetch(`https://geocoding-api.open-meteo.com/v1/search?count=1&language=en&name=${encodeURIComponent(q)}`,
        { referrerPolicy: "no-referrer", credentials: "omit" });
      const d = await r.json(), g = d && d.results && d.results[0];
      if (!g) { msg.textContent = `couldn't find “${q}”`; return null; }
      const big = /^PCL|^ADM1/.test(g.feature_code || "");
      const k = big ? 4 : (g.population || 0) > 1e6 ? 14 : 22;
      if (S.mode === "sat") satFly(g.latitude, g.longitude, big ? 5 : (g.population || 0) > 1e6 ? 10.5 : 12.5);
      else if (S.mode === "2d") zoomTo(g.latitude, g.longitude, k);
      else if (G) G.pointOfView({ lat: g.latitude, lng: g.longitude, altitude: big ? 1.0 : 0.25 }, reduced ? 0 : 1600);
      msg.textContent = `◎ ${[g.name, g.admin1, g.country].filter(Boolean).join(", ")} · geocoding: Open-Meteo`;
      setTimeout(() => { if (msg.textContent.startsWith("◎")) msg.textContent = ""; }, 7000);
      return { name: g.name, country: g.country, lat: g.latitude, lon: g.longitude };
    } catch (e) { msg.textContent = `place search failed (${e.message})`; return null; }
  }
  $("#gm-reset").addEventListener("click", () => {
    S.near = false; $("#gm-near").classList.remove("on"); closeCard();
    if (S.mode === "2d" && zoomer) d3.select(cv).transition().duration(reduced ? 0 : 700).call(zoomer.transform, d3.zoomIdentity);
    else if (S.mode === "sat") satReset();
    else if (G) G.pointOfView({ lat: 20, lng: S.op ? S.op.lon : 0, altitude: S.mode === "orbit" ? 3.4 : 1.75 }, 900);
  });
  // ───────── saved places (GET/POST/DELETE /api/globalmap/places · operator bookmarks, server-side)
  let places = null, placesErr = "", placeEdit = null;
  function viewNow() {
    if (S.mode === "sat") {
      if (!M) return null;
      const c = M.getCenter();
      return { lat: c.lat, lon: c.lng, zoom: Math.max(1, Math.min(24, 2 ** (M.getZoom() - 2))) };
    }
    if (S.mode !== "2d") {
      const pv = G && G.pointOfView ? G.pointOfView() : null;
      return pv ? { lat: pv.lat, lon: pv.lng, zoom: 4 } : null;
    }
    if (!proj || !proj.invert) return null;
    const ll = proj.invert([(W / 2 - T.x) / T.k, (H / 2 - T.y) / T.k]);
    return ll && isFinite(ll[0]) && isFinite(ll[1]) ? { lat: ll[1], lon: ll[0], zoom: Math.max(1, Math.min(24, T.k)) } : null;
  }
  async function placeCall(method, path, body) {
    const r = await fetch("/api/globalmap/places" + path, { method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
    let j = null; try { j = await r.json(); } catch (e) {}
    if (!r.ok || !j || j.ok === false) throw new Error((j && j.error) || "HTTP " + r.status);
    places = j; placesErr = "";
    return j;
  }
  async function loadPlaces() {
    try { await placeCall("GET", ""); } catch (e) { placesErr = "saved places unavailable: " + (e && e.message || "error"); }
    if (S.selected && S.selected.kind === "places") showPlaces();
  }
  function showPlaces() {
    S.selected = { kind: "places" };
    const list = places ? places.places : null, can = places && places.commander;
    const rows = !list ? `<p>${placesErr ? esc(placesErr) : "loading saved places…"}</p>`
      : !list.length ? `<p>No saved places yet. Move the map where you want it, name the view and press SAVE.</p>`
      : list.map(p => placeEdit === p.id
        ? `<div class="gm-place"><input type="text" class="gm-pl-in" id="gm-pl-edit" maxlength="60" value="${esc(p.name)}" aria-label="Place name">
             <button type="button" class="gm-btn" data-pl-ok="${esc(p.id)}">OK</button><button type="button" class="gm-btn" data-pl-cancel="1">✕</button></div>`
        : `<div class="gm-place"><button type="button" class="gm-pl-go" data-pl-go="${esc(p.id)}" title="Jump to ${esc(p.name)}${p.layers ? " and restore its layers" : ""}">
             <b>${esc(p.name)}</b><small>${(+p.lat).toFixed(2)}, ${(+p.lon).toFixed(2)} · ×${(+p.zoom).toFixed(1)}${p.layers ? " · layers" : ""}</small></button>
             ${can ? `<button type="button" class="gm-btn" data-pl-ren="${esc(p.id)}" title="Rename">✎</button>
             <button type="button" class="gm-btn" data-pl-upd="${esc(p.id)}" title="Replace with the current view and layers">⟳</button>
             <button type="button" class="gm-btn" data-pl-del="${esc(p.id)}" title="Delete this saved place">🗑</button>` : ""}</div>`).join("");
    openCard(`<div class="gm-card-h"><em>SAVED PLACES</em><span>${list ? list.length + "/" + places.max : ""}</span></div>
      <div class="gm-places">${rows}</div>
      ${places && !can ? `<p class="gm-al">Observer role: switch to COMMANDER to save or edit places.</p>` : ""}
      ${can ? `<div class="gm-place gm-pl-new"><input type="text" class="gm-pl-in" id="gm-pl-name" maxlength="60" placeholder="name this view" aria-label="Name for the current view">
        <button type="button" class="gm-btn" id="gm-pl-save" title="Save the current centre, zoom and layer set">SAVE VIEW</button></div>` : ""}
      <p class="gm-al" id="gm-pl-msg">${placesErr && list ? esc(placesErr) : ""}</p>`);
  }
  function placeMsg(t) { const m = $("#gm-pl-msg"); if (m) m.textContent = t; }
  async function placeAct(fn) {
    try { await fn(); placeEdit = null; showPlaces(); }
    catch (e) { placeMsg("not saved: " + (e && e.message || "error")); }
  }
  $("#gm-places").addEventListener("click", () => {
    if (S.selected && S.selected.kind === "places") { closeCard(); return; }
    placeEdit = null; showPlaces(); loadPlaces();
  });
  card.addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b || !places) return;
    const d = b.dataset, find = id => places.places.find(p => p.id === id);
    if (b.id === "gm-pl-save") {
      const name = ($("#gm-pl-name").value || "").trim(), v = viewNow();
      if (!name) { placeMsg("give the view a name first"); return; }
      if (!v) { placeMsg("the map view is not ready yet"); return; }
      placeAct(() => placeCall("POST", "", Object.assign({ name, layers: Object.assign({}, S.on) }, v)));
    } else if (d.plGo) {
      const p = find(d.plGo); if (!p) return;
      if (p.layers) {
        Object.keys(S.on).forEach(k => { if (k in p.layers) S.on[k] = !!p.layers[k]; });
        store("layers", S.on); renderLayers(); invalidate(true);
        if (S.on.flights) pollFlights(); if (S.on.satellites) pollSats();
        syncViews();
      }
      zoomTo(+p.lat, +p.lon, +p.zoom || 4);
    } else if (d.plRen) { placeEdit = d.plRen; showPlaces(); const i = $("#gm-pl-edit"); if (i) { i.focus(); i.select(); } }
    else if (d.plCancel) { placeEdit = null; showPlaces(); }
    else if (d.plOk) {
      const name = ($("#gm-pl-edit").value || "").trim();
      if (!name) { placeMsg("name cannot be empty"); return; }
      placeAct(() => placeCall("POST", "/" + encodeURIComponent(d.plOk), { name }));
    } else if (d.plUpd) {
      const v = viewNow(); if (!v) { placeMsg("the map view is not ready yet"); return; }
      placeAct(() => placeCall("POST", "/" + encodeURIComponent(d.plUpd), Object.assign({ layers: Object.assign({}, S.on) }, v)));
    } else if (d.plDel) {
      const p = find(d.plDel);
      if (b.dataset.sure !== "1") { b.dataset.sure = "1"; b.textContent = "SURE?"; placeMsg(`press again to delete "${p ? p.name : ""}"`); return; }
      placeAct(() => placeCall("DELETE", "/" + encodeURIComponent(d.plDel)));
    }
  });
  card.addEventListener("keydown", e => {
    if (e.key !== "Enter") return;
    if (e.target.id === "gm-pl-name") { e.preventDefault(); $("#gm-pl-save").click(); }
    if (e.target.id === "gm-pl-edit") { e.preventDefault(); const ok = card.querySelector("[data-pl-ok]"); if (ok) ok.click(); }
  });
  // another tab changed the saved places: main broadcasts {"type":"sync","topic":"globalmap"}
  window.addEventListener("bucs:sync", e => { if (e && e.detail && e.detail.topic === "globalmap") loadPlaces(); });

  $("#gm-full").addEventListener("click", () => toggleFull());
  document.addEventListener("fullscreenchange", scheduleResize);

  // ───────── timeline (24 h replay)
  function renderHist() {
    const c = $("#gm-hist"), cw = Math.min(MAX_W, c.clientWidth), ch = Math.min(64, c.clientHeight); if (!cw || !ch) return;
    c.width = Math.round(cw * DPR); c.height = Math.round(ch * DPR);
    const g = c.getContext("2d"), bins = new Array(48).fill(0), now = nowS();
    for (const i of ((S.data && S.data.items) || [])) if (i.time && now - i.time < DAY) bins[Math.min(47, Math.floor((DAY - (now - i.time)) / 1800))]++;
    const mx = Math.max(1, ...bins), bw = c.width / 48;
    g.clearRect(0, 0, c.width, c.height); g.fillStyle = hexA("#00d9ff", 0.35);
    bins.forEach((b, n) => { const h = (b / mx) * c.height; g.fillRect(n * bw + 1, c.height - h, bw - 2, h); });
  }
  function setReplay(min) {
    S.replay = min >= 0 ? null : min;
    $("#gm-range").value = S.replay == null ? 0 : min;
    $("#gm-live").classList.toggle("on", S.replay == null);
    $("#gm-tlabel").textContent = S.replay == null ? "LIVE" : `${utc(nowS() + min * 60).slice(5)} · −${Math.floor(-min / 60)}h${String(-min % 60).padStart(2, "0")} · replay (aircraft hidden: no history)`;
    updateSats(); invalidate(true); syncViews();
  }
  $("#gm-range").addEventListener("input", e => { stopPlay(); setReplay(+e.target.value); });
  $("#gm-live").addEventListener("click", () => { stopPlay(); setReplay(0); });
  let playT = 0;
  function stopPlay() { S.playing = false; clearInterval(playT); $("#gm-play").textContent = "▶"; }
  $("#gm-play").addEventListener("click", () => {
    if (S.playing) return stopPlay();
    S.playing = true; $("#gm-play").textContent = "❚❚";
    let m = S.replay == null || S.replay > -30 ? -1440 : S.replay;
    setReplay(m);
    playT = setInterval(() => { m += 10; if (m >= 0) { stopPlay(); setReplay(0); } else setReplay(m); }, reduced ? 400 : 120);
  });

  // ───────── 3D globe / orbital (globe.gl, lazy)
  let G = null, landFeats = null;
  async function initGlobe() {
    msg.textContent = "loading 3D engine…";
    await Promise.all([loadScript(CDN.globe), S.on.satellites ? loadScript(CDN.sat) : null]);
    if (!landFeats) {
      const l = await getJSON(CDN.land);
      const f = topojson.feature(l, l.objects.land);
      landFeats = (f.features || [f]).flatMap(ft => ft.geometry.type === "MultiPolygon"
        ? ft.geometry.coordinates.map(c => ({ type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: c } })) : [ft]);
      if (india) landFeats.push(Object.assign({}, india, { properties: { india: true } }));
    }
    const el = $("#gm-globe");
    let g;
    try { g = new Globe(el, { animateIn: false }); } catch (e) { g = Globe({ animateIn: false })(el); }
    g.width(W).height(H).backgroundColor("rgba(0,0,0,0)").showAtmosphere(true).atmosphereColor(S.accent).atmosphereAltitude(0.17)
      .showGraticules(true)
      .polygonsData(landFeats).polygonCapColor(f => f.properties.india ? "rgba(30,96,132,0.96)" : "rgba(24,80,114,0.94)")
      .polygonSideColor(() => "rgba(0,0,0,0)").polygonStrokeColor(f => f.properties.india ? "rgba(0,217,255,0.95)" : "rgba(80,200,255,0.55)")
      .polygonAltitude(f => (f.properties.india ? 0.0065 : 0.005)).polygonsTransitionDuration(0)
      .pointLat("lat").pointLng("lon").pointColor(d => d.col).pointAltitude(d => d.alt).pointRadius(d => d.r).pointsMerge(false).pointsTransitionDuration(0)
      .pointLabel(() => "").onPointHover(d => globeTip(d && d.o)).onPointClick(d => d && select(d.o))
      .ringLat("lat").ringLng("lon").ringColor(d => t => hexA(d.col, 1 - t)).ringMaxRadius(d => d.max || 4).ringPropagationSpeed(2.5).ringRepeatPeriod(1400)
      .particleLat("lat").particleLng("lon").particleAltitude("alt").particlesSize(d => d.size).particlesColor(d => d.col).particlesSizeAttenuation(false)
      .onParticleHover(d => globeTip(d && d.o)).onParticleClick(d => d && select(d.o))
      .pathPoints("pts").pathPointLat(p => p[1]).pathPointLng(p => p[0]).pathPointAlt(p => p[2]).pathColor(d => d.col).pathStroke(d => d.w || 1)
      .pathDashLength(d => d.dash || 1).pathDashGap(d => d.gap || 0).pathTransitionDuration(0)
      .labelLat("lat").labelLng("lon").labelText("text").labelColor(d => d.col).labelSize(0.55).labelDotRadius(0.25).labelAltitude(0.012).labelResolution(2)
      .onGlobeClick(() => closeCard());
    const mat = g.globeMaterial(); if (mat && mat.color) { mat.color.set("#04121f"); if (mat.emissive) mat.emissive.set("#020c16"); }
    const ctl = g.controls(); ctl.autoRotate = !reduced; ctl.autoRotateSpeed = 0.35; ctl.enableDamping = true;
    ctl.addEventListener("start", () => { ctl.autoRotate = false; });
    G = g;
    msg.textContent = "";
    syncGlobe();
  }
  function globeTip(o) {
    if (!o) return hideTip();
    const d = describe(o); if (!d) return hideTip();
    tip.innerHTML = `<b style="color:${d.col}">${esc(d.title)}</b><span>${esc(d.sub)}</span>`;
    tip.hidden = false; tip.style.left = "12px"; tip.style.top = "12px";
  }
  function syncGlobe() {
    if (!G || !isGlobe()) return;
    const pts = items().map(i => ({
      lat: i.lat, lon: i.lon, o: { kind: "item", it: i },
      col: i.layer === "outages" ? LAYER_COLOR.outages : SEV[i.severity],
      alt: i.layer === "quakes" ? 0.01 + Math.max(0, (i.mag || 2.5) - 2.5) * 0.02 : 0.012 + i.severity * 0.012,
      r: i.layer === "quakes" ? 0.18 + Math.max(0, (i.mag || 2.5) - 2.5) * 0.09 : 0.32,
    }));
    if (S.op) pts.push({ lat: S.op.lat, lon: S.op.lon, col: "#ffffff", alt: 0.02, r: 0.35, o: { kind: "op" } });
    if (S.on.fleet && S.fleet) pts.push({ lat: S.fleet.lat, lon: S.fleet.lon, col: S.accent, alt: 0.05, r: 0.3, o: { kind: "fleet" } });
    G.pointsData(pts);
    const labels = [];
    if (S.op) labels.push({ lat: S.op.lat, lon: S.op.lon, text: "YOU", col: "#ffffff" });
    G.labelsData(labels);
    syncGlobeRings(); syncGlobeSats(); syncGlobeFlights(); syncGlobePaths();
  }
  function syncGlobeRings() {
    if (!G) return;
    const r = reduced ? [] : items().filter(i => i.severity >= 4 || S.fresh.has(i.id)).map(i => ({ lat: i.lat, lon: i.lon, col: SEV[Math.max(2, i.severity)] }));
    const s = S.selected && S.selected.kind === "item" ? S.selected.it : null;
    if (s) r.push({ lat: s.lat, lon: s.lon, col: "#ffffff", max: 2.5 });
    G.ringsData(r);
  }
  let partSats = [], partFlights = [];
  function syncGlobeSats() {
    if (!G) return;
    const orbit = S.mode === "orbit";
    partSats = S.on.satellites ? S.satPos.map(q => ({ lat: q.lat, lon: q.lon, alt: q.alt / 6371, o: { kind: "sat", id: q.s.id },
      col: q.iss ? "#ffffff" : LAYER_COLOR.satellites, size: q.iss ? 7 : orbit ? 3 : 2.2 })) : [];
    pushParticles();
  }
  function syncGlobeFlights() {
    if (!G) return;
    partFlights = [];
    if (S.on.flights && S.fl && S.replay == null && S.mode === "3d") {
      for (let n = 0; n < S.fl.n; n++) {
        const a = S.flights.rows[n][5] || 0;
        partFlights.push({ lat: S.fl.lat[n], lon: S.fl.lon[n], alt: 0.006 + (a / 6371000) * 3, o: { kind: "flight", n } });
      }
    }
    pushParticles();
  }
  function pushParticles() {
    const sets = [];
    if (partFlights.length) { partFlights.col = LAYER_COLOR.flights; partFlights.size = 1.6; sets.push(partFlights); }
    const iss = partSats.filter(p => p.size >= 7), rest = partSats.filter(p => p.size < 7);
    if (rest.length) { rest.col = LAYER_COLOR.satellites; rest.size = rest[0].size; sets.push(rest); }
    if (iss.length) { iss.col = "#ffffff"; iss.size = 7; sets.push(iss); }
    G.particlesData(sets).particlesColor(s => s.col).particlesSize(s => s.size);
  }
  function syncGlobePaths() {
    if (!G) return;
    const paths = [];
    if (S.on.satellites && S.issTrack.length) {
      const pts = S.issTrack.map(([lo, la, h]) => [lo, la, S.mode === "orbit" ? h / 6371 : 0.004]);
      paths.push({ pts, col: "rgba(255,255,255,0.6)", w: S.mode === "orbit" ? 0.6 : 0.4, dash: 0.02, gap: 0.01 });
    }
    if (S.on.space && S.data && S.data.aurora) for (const e of [S.data.aurora.north, S.data.aurora.south]) {
      if (e.length > 2) paths.push({ pts: e.map(([lo, la]) => [lo, la, 0.01]), col: "rgba(57,255,159,0.8)", w: 0.5 });
    }
    if (S.selected && S.selected.kind === "sat" && S.mode === "orbit") {
      const o = S.satrecs.find(o => o.s.id === S.selected.id);
      if (o) {
        const mm = parseFloat(o.s.l2.slice(52, 63)) || 15, per = 1440 / mm, d = satTime(), pts = [];
        for (let m = 0; m <= per; m += per / 120) { const q = satAt(o.rec, new Date(+d + m * 60000)); if (q) pts.push([q.lon, q.lat, q.alt / 6371]); }
        paths.push({ pts, col: "rgba(214,168,255,0.9)", w: 0.5 });
      }
    }
    G.pathsData(paths);
  }

  async function setMode(m) {
    if (m === S.mode) return;
    S.mode = m;
    if (["2d", "3d", "orbit", "sat"].includes(m)) store("mode", m);   // view pref: restored on reload
    mount.querySelectorAll(".gm-modes button").forEach(b => { const on = b.dataset.mode === m; b.classList.toggle("on", on); b.setAttribute("aria-selected", on); });
    root.dataset.mode = m;
    hideTip();
    if (m !== "sat") { satv.hidden = true; satVis(false); }
    if (m === "sat") {
      cv.hidden = true; $("#gm-globe").hidden = true; satv.hidden = false;
      if (G) G.pauseAnimation();
      await openSat();
      return;
    }
    if (m === "2d") {
      $("#gm-globe").hidden = true; cv.hidden = false;
      if (G) G.pauseAnimation();
      invalidate(true); kickLoop(); return;
    }
    cv.hidden = true; $("#gm-globe").hidden = false;
    try {
      if (!G) await initGlobe();
      G.resumeAnimation();
      G.width(W).height(H);
      syncGlobe();
      G.pointOfView({ lat: S.op ? S.op.lat : 20, lng: S.op ? S.op.lon : 0, altitude: m === "orbit" ? 3.4 : 1.75 }, reduced ? 0 : 1200);
    } catch (e) {
      msg.textContent = "3D engine unavailable (" + (e.message || e) + ") — staying in 2D";
      setTimeout(() => { msg.textContent = ""; }, 6000);
      S.mode = "x"; setMode("2d");
    }
  }
  mount.querySelector(".gm-modes").addEventListener("click", e => { const b = e.target.closest("button[data-mode]"); if (b) setMode(b.dataset.mode); });
  setInterval(() => { if (G && isGlobe() && S.visible) { updateSats(); syncGlobePaths(); tickClock(); } }, 2000);
  setInterval(() => { if (G && S.mode === "3d" && S.visible) { updateFlights(); } }, 10000);

  // ───────── SATELLITE view (MapLibre GL, lazy + pinned; loaded only when this view is picked)
  // Imagery is archival (capture dates vary by place) — it is always labelled "not a live feed".
  // The live layers drawn on top are the same items/flights/satellites the other views use.
  function isGlobe() { return S.mode === "3d" || S.mode === "orbit"; }
  function syncViews() { if (G) syncGlobe(); if (M && S.mode === "sat") syncSat(); }
  const SAT_MODES = [["earth", "🌍 EARTH"], ["sat", "SATELLITE"], ["hybrid", "HYBRID"], ["terrain", "3D TERRAIN"], ["city", "3D CITY"], ["night", "NIGHT"], ["today", "TODAY"], ["topo", "TOPO"], ["dark", "DARK"], ["live", "◉ LIVE"]];
  const ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/";
  const ATTR = {
    esri: "Imagery © Esri, Maxar, Earthstar Geographics, and the GIS User Community",
    esriRef: "Boundaries, places &amp; transportation © Esri",
    terrain: "Terrain: Mapzen / AWS Open Data",
    ofm: "© OpenFreeMap © OpenMapTiles © OpenStreetMap contributors",
    night: "Night lights: NASA Earth Observatory · VIIRS Black Marble 2016 via NASA GIBS",
  };
  const SAT_LABEL = {
    earth: "🌍 EARTH · 3D globe with atmosphere · Esri imagery on real terrain (AWS Terrarium) · labels · OpenStreetMap 3D buildings up close · imagery archival, capture dates vary",
    sat:"SATELLITE IMAGERY · NOT A LIVE FEED · Esri World Imagery, capture dates vary",
    hybrid: "SATELLITE IMAGERY + Esri labels · NOT A LIVE FEED · capture dates vary",
    terrain: "SATELLITE IMAGERY on AWS Terrarium elevation ×1.3 · NOT A LIVE FEED",
    city: "SATELLITE IMAGERY + OpenStreetMap building heights (zoom ≥ 13) · NOT A LIVE FEED",
    night: "NIGHT LIGHTS · NASA Black Marble 2016 annual composite (VIIRS) · NOT A LIVE FEED · max detail zoom 8",
    today: "TODAY · NASA daily true-colour pass (NOAA-20 VIIRS, ~375 m/px) · fades to archive imagery when you zoom in close",
    topo: "TOPOGRAPHIC · Esri World Topographic Map · relief, roads, places",
    dark: "DARK TACTICAL · Esri dark canvas · live layers stand out",
    live: "◉ LIVE · newest geostationary-satellite frame + radar + nearby webcams, each with its capture time · ground imagery is archival",
  };
  const SAT_3D = { terrain: 1, city: 1 };
  const TERRAIN_MAXZ = 12, TERRAIN_FLYZ = 10.5;
  // v9.0 · Google-Earth-style realism: deep-space sky, a bright atmospheric limb on the globe, haze at the horizon
  const SAT_SKY = { "sky-color": "#000814", "horizon-color": "#4a8fc4", "fog-color": "#a9c9e6",
    "sky-horizon-blend": 0.55, "horizon-fog-blend": 0.6, "fog-ground-blend": 0.82, "atmosphere-blend": ["interpolate", ["linear"], ["zoom"], 0, 1, 5, 1, 8, 0.4, 12, 0] };
  const EARTH_TERRAIN_UNTIL = 14;          // EARTH: real terrain below z14, flat ground + 3D buildings from z14 (camera never sinks into hills)
  const globeOn = () => satMode === "earth" || store("globe") !== false;
  let M = null, satInit = null, satPending = null, satTileErr = "", orbitOn = false, orbitRaf = 0, orbitLast = 0, dash = null;
  let satMode = SAT_MODES.some(x => x[0] === store("satmode")) ? store("satmode") : "earth";
  const satObjs = [];
  const satv = $("#gm-satv");
  satv.innerHTML = `
    <div class="gm-sat-map" id="gm-sat-map"></div>
    <div class="gm-sat-top">
      <div class="gm-sat-modes" role="tablist" aria-label="Satellite map mode">${SAT_MODES.map(([k, l]) =>
        `<button type="button" role="tab" data-sm="${k}" aria-selected="${k === satMode}" class="${k === satMode ? "on" : ""}">${l}</button>`).join("")}</div>
      <div class="gm-sat-label" id="gm-sat-label">${esc(SAT_LABEL[satMode])}</div>
      <div class="gm-sat-info" id="gm-sat-info" hidden></div>
      <div class="gm-live" id="gm-live" hidden aria-live="polite"></div>
    </div>
    <div class="gm-cams" id="gm-cams" hidden></div>
    <div class="gm-pip" id="gm-pip" hidden role="dialog" aria-label="Live webcam"></div>
    <div class="gm-sat-ctl" role="toolbar" aria-label="Satellite map controls">
      <button type="button" class="gm-btn" data-sa="in" title="Zoom in" aria-label="Zoom in">+</button>
      <button type="button" class="gm-btn" data-sa="out" title="Zoom out" aria-label="Zoom out">−</button>
      <button type="button" class="gm-btn" data-sa="north" title="Reset bearing (north up)" aria-label="Reset bearing"><span class="gm-compass" id="gm-compass">➤</span></button>
      <button type="button" class="gm-btn" data-sa="track" title="Fly to this dashboard's own location (from /api/geo)">◎ TRACK THIS DASHBOARD</button>
      <button type="button" class="gm-btn gm-lt" data-sa="livetrack" aria-pressed="false" title="Live GPS tracking of YOUR position: follows you smoothly while travelling, with speed, heading and accuracy. Stays in this browser.">◉ LIVE TRACK ME</button>
      <button type="button" class="gm-btn" data-sa="globe" aria-pressed="true" title="3D globe or flat map projection">🌐 GLOBE</button>
      <button type="button" class="gm-btn" data-sa="orbit" aria-pressed="false" title="Slow cinematic auto-rotate (stops when you drag)">⟳ ORBIT</button>
      <button type="button" class="gm-btn" data-sa="fs" title="Full screen (Esc to exit)">⛶ FULLSCREEN</button>
    </div>
    <div class="gm-sat-err" id="gm-sat-err" hidden></div>`;

  function satStyle() {
    const ras = (tiles, attribution, maxzoom) => ({ type: "raster", tiles, tileSize: 256, maxzoom, attribution });
    return { version: 8,
      sources: {
        esri: ras([ESRI + "World_Imagery/MapServer/tile/{z}/{y}/{x}"], ATTR.esri, 19),
        esriPlaces: ras([ESRI + "Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}"], ATTR.esriRef, 19),
        esriRoads: ras([ESRI + "Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}"], ATTR.esriRef, 19),
        night: ras(["https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_Black_Marble/default/2016-01-01/GoogleMapsCompatible_Level8/{z}/{y}/{x}.png"], ATTR.night, 8),
        topo: ras([ESRI + "World_Topo_Map/MapServer/tile/{z}/{y}/{x}"], "Topographic map © Esri and contributors", 19),
        dark: ras([ESRI + "Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}"], "Dark canvas © Esri, HERE, Garmin, OpenStreetMap contributors", 16),
        darkRef: ras([ESRI + "Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}"], "© Esri", 16),
        dem: { type: "raster-dem", tiles: ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"],
          encoding: "terrarium", tileSize: 256, maxzoom: 15, attribution: ATTR.terrain },
      },
      sky: SAT_SKY,
      layers: [
        { id: "b-bg", type: "background", paint: { "background-color": "#020a12" } },
        { id: "b-esri", type: "raster", source: "esri", layout: { visibility: "none" } },
        { id: "b-night", type: "raster", source: "night", layout: { visibility: "none" } },
        { id: "b-topo", type: "raster", source: "topo", layout: { visibility: "none" } },
        { id: "b-dark", type: "raster", source: "dark", layout: { visibility: "none" } },
        { id: "b-darkref", type: "raster", source: "darkRef", layout: { visibility: "none" } },
        { id: "b-roads", type: "raster", source: "esriRoads", layout: { visibility: "none" }, paint: { "raster-opacity": 0.75 } },
        { id: "b-places", type: "raster", source: "esriPlaces", layout: { visibility: "none" } },
      ] };
  }
  const fc = features => ({ type: "FeatureCollection", features });
  const pt = (lon, lat, properties) => ({ type: "Feature", geometry: { type: "Point", coordinates: [lon, lat] }, properties: properties || {} });
  function setData(id, feats) { const s = M && M.getSource(id); if (s) s.setData(fc(feats)); }
  function addOverlays() {
    for (const id of ["gm-poly", "gm-trk", "gm-fl", "gm-sats", "gm-ev", "gm-dash", "gm-sel"]) M.addSource(id, { type: "geojson", data: fc([]) });
    M.addLayer({ id: "o-poly", type: "fill", source: "gm-poly", paint: { "fill-color": ["get", "c"], "fill-opacity": 0.2 } });
    M.addLayer({ id: "o-poly-l", type: "line", source: "gm-poly", paint: { "line-color": ["get", "c"], "line-width": 1, "line-opacity": 0.8 } });
    M.addLayer({ id: "o-trk", type: "line", source: "gm-trk", paint: { "line-color": "#ffffff", "line-opacity": 0.55, "line-width": 1.2, "line-dasharray": [3, 2] } });
    M.addLayer({ id: "o-fl", type: "circle", source: "gm-fl", paint: { "circle-color": LAYER_COLOR.flights, "circle-opacity": 0.8,
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 1, 1.4, 6, 2.6, 10, 4] } });
    M.addLayer({ id: "o-sats", type: "circle", source: "gm-sats", paint: { "circle-color": ["get", "c"], "circle-radius": ["get", "r"],
      "circle-stroke-color": "rgba(0,0,0,0.6)", "circle-stroke-width": 0.6 } });
    M.addLayer({ id: "o-dash-h", type: "circle", source: "gm-dash", paint: { "circle-color": "rgba(0,217,255,0.10)", "circle-radius": 26,
      "circle-stroke-color": "rgba(0,217,255,0.6)", "circle-stroke-width": 1, "circle-pitch-alignment": "map" } });
    M.addLayer({ id: "o-ev", type: "circle", source: "gm-ev", paint: { "circle-color": ["get", "c"], "circle-radius": ["get", "r"],
      "circle-opacity": ["get", "o"], "circle-stroke-color": ["get", "s"], "circle-stroke-width": ["get", "w"] } });
    M.addLayer({ id: "o-dash", type: "circle", source: "gm-dash", paint: { "circle-color": "#00d9ff", "circle-radius": 5,
      "circle-stroke-color": "#ffffff", "circle-stroke-width": 2 } });
    M.addLayer({ id: "o-sel", type: "circle", source: "gm-sel", paint: { "circle-color": "rgba(0,0,0,0)", "circle-radius": 13,
      "circle-stroke-color": "#ffffff", "circle-stroke-width": 2 } });
    M.addSource("gm-cams", { type: "geojson", data: fc([]) });
    M.addLayer({ id: "o-cams-h", type: "circle", source: "gm-cams", layout: { visibility: "none" },
      paint: { "circle-color": "rgba(255,59,92,0.18)", "circle-radius": 11 } });
    M.addLayer({ id: "o-cams", type: "circle", source: "gm-cams", layout: { visibility: "none" },
      paint: { "circle-color": "#ff3b5c", "circle-radius": 5, "circle-stroke-color": "#ffffff", "circle-stroke-width": 1.6 } });
  }
  function ensureBuildings() {
    if (M.getSource("ofm")) return;
    M.addSource("ofm", { type: "vector", url: "https://tiles.openfreemap.org/planet", attribution: ATTR.ofm });
    M.addLayer({ id: "b-bld", type: "fill-extrusion", source: "ofm", "source-layer": "building", minzoom: 13, layout: { visibility: "none" },
      paint: {
        "fill-extrusion-color": ["interpolate", ["linear"], ["coalesce", ["get", "render_height"], 0], 0, "#1e3a52", 30, "#3f7aa3", 120, "#8fdcff"],
        "fill-extrusion-height": ["coalesce", ["get", "render_height"], 0],
        "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0],
        "fill-extrusion-opacity": 0.85 } }, "o-poly");
  }
  function syncSat() {
    if (!M || !M._gmReady) return;
    satObjs.length = 0;
    const ev = [], poly = [];
    for (const i of items()) {
      if (!isFinite(i.lat) || !isFinite(i.lon)) continue;
      const n = satObjs.push({ kind: "item", it: i }) - 1;
      ev.push(pt(i.lon, i.lat, { k: "i", n, c: LAYER_COLOR[i.layer] || "#ffffff", o: i.stale ? 0.5 : 0.92,
        r: i.layer === "quakes" ? 3 + Math.max(0, (i.mag || 2.5) - 2.5) * 2 : 5,
        s: i.severity >= 4 ? "#ffffff" : SEV[i.severity] || "#000", w: i.severity >= 3 ? 1.6 : 0.8 }));
      if (i.poly && S.on.wxalerts) poly.push({ type: "Feature", properties: { c: SEV[i.severity] },
        geometry: { type: "MultiPolygon", coordinates: i.poly.map(r => [r]) } });
    }
    if (S.on.fleet && S.fleet) ev.push(pt(S.fleet.lon, S.fleet.lat, { k: "i", n: satObjs.push({ kind: "fleet" }) - 1, c: S.accent, o: 1, r: 6, s: "#ffffff", w: 1.4 }));
    if (S.op) ev.push(pt(S.op.lon, S.op.lat, { k: "i", n: satObjs.push({ kind: "op" }) - 1, c: "#ffffff", o: 1, r: 4, s: S.accent, w: 2 }));
    setData("gm-ev", ev); setData("gm-poly", poly);
    syncSatFlights(); syncSatSats(); satSel();
  }
  function syncSatFlights() {
    if (!M || !M._gmReady) return;
    const f = [];
    if (S.on.flights && S.fl && S.replay == null)
      for (let n = 0; n < S.fl.n; n++) { const la = S.fl.lat[n], lo = S.fl.lon[n]; if (la === la && lo === lo) f.push(pt(lo, la, { k: "f", n })); }
    setData("gm-fl", f);
  }
  function syncSatSats() {
    if (!M || !M._gmReady) return;
    const f = [], segs = [];
    if (S.on.satellites) {
      for (const q of S.satPos) f.push(pt(q.lon, q.lat, { k: "s", n: q.s.id, c: q.iss ? "#ffffff" : LAYER_COLOR.satellites, r: q.iss ? 5 : 2.4 }));
      let cur = [], prev = null;
      for (const [lo, la] of S.issTrack) {                 // split the ground track at the antimeridian
        if (prev != null && Math.abs(lo - prev) > 180) { if (cur.length > 1) segs.push(cur); cur = []; }
        cur.push([lo, la]); prev = lo;
      }
      if (cur.length > 1) segs.push(cur);
    }
    setData("gm-sats", f);
    setData("gm-trk", segs.length ? [{ type: "Feature", properties: {}, geometry: { type: "MultiLineString", coordinates: segs } }] : []);
  }
  function satSel() {
    if (!M || !M._gmReady) return;
    const s = S.selected; let p = null;
    if (s && s.kind === "item") p = [s.it.lon, s.it.lat];
    else if (s && s.kind === "flight" && S.fl) p = [S.fl.lon[s.n], S.fl.lat[s.n]];
    else if (s && s.kind === "sat") { const q = S.satPos.find(q => q.s.id === s.id); if (q) p = [q.lon, q.lat]; }
    else if (s && s.kind === "fleet" && S.fleet) p = [S.fleet.lon, S.fleet.lat];
    else if (s && s.kind === "op" && S.op) p = [S.op.lon, S.op.lat];
    setData("gm-sel", p && isFinite(p[0]) && isFinite(p[1]) ? [pt(p[0], p[1])] : []);
  }
  const SAT_HIT = ["o-ev", "o-sats", "o-fl"];
  function satHit(point) {
    const b = [[point.x - 6, point.y - 6], [point.x + 6, point.y + 6]];
    const fs = M.queryRenderedFeatures(b, { layers: SAT_HIT.filter(l => M.getLayer(l)) });
    for (const layer of SAT_HIT) {                         // events first, then satellites, then aircraft
      const f = fs.find(x => x.layer.id === layer); if (!f) continue;
      const pr = f.properties;
      if (pr.k === "i") return satObjs[pr.n] || null;
      if (pr.k === "s") return { kind: "sat", id: pr.n };
      if (pr.k === "f" && S.flights && S.flights.rows[pr.n]) return { kind: "flight", n: pr.n };
    }
    return null;
  }
  let satInfoKind = "";
  function satInfo(t, kind) { const el = $("#gm-sat-info"); el.innerHTML = t || ""; el.hidden = !t; satInfoKind = t ? kind || "" : ""; }
  function satLabel() {
    $("#gm-sat-label").textContent = SAT_LABEL[satMode] + (satTileErr ? ` · some tiles failed (${satTileErr})` : "");
  }

  async function initSat() {
    const probe = document.createElement("canvas");
    if (!(probe.getContext("webgl2") || probe.getContext("webgl"))) throw new Error("WebGL is disabled or unsupported in this browser");
    await Promise.all([loadCSS(CDN.maplibreCss).catch(() => null),
      window.maplibregl ? null : import(CDN.maplibre).then(m => { window.maplibregl = m.default && m.default.Map ? m.default : m; })]);
    if (!window.maplibregl || !maplibregl.Map) throw new Error("MapLibre GL did not initialise");
    const c = satPending || (S.op ? { lat: S.op.lat, lon: S.op.lon, z: 3 } : { lat: 20, lon: 0, z: 1.4 });
    const map = new maplibregl.Map({ container: $("#gm-sat-map"), style: satStyle(), center: [c.lon, c.lat], zoom: c.z,
      maxZoom: 19, maxPitch: 72, attributionControl: false, fadeDuration: 150, cooperativeGestures: false });
    M = map;                                                // (satFail removes it if loading fails)
    map.addControl(new maplibregl.AttributionControl({ compact: true }), "bottom-right");
    map.on("error", e => {                                  // tile/network errors: say so, never fake a tile
      const src = (e && e.sourceId) || "";
      const name = { esri: "Esri imagery", esriPlaces: "Esri labels", esriRoads: "Esri roads", night: "NASA GIBS", dem: "AWS terrain", ofm: "OpenFreeMap",
        lsat: "live satellite", lradar: "RainViewer radar" }[src] || src;
      if (name && !satTileErr.includes(name)) { satTileErr = satTileErr ? satTileErr + ", " + name : name; satLabel(); }
    });
    await new Promise((ok, bad) => {
      let waited = 0;                                       // count only time the page is actually shown:
      const t = setInterval(() => {                         // background tabs don't render, so don't fail there
        if (!document.hidden) waited++;
        if (waited > 25) { clearInterval(t); bad(new Error("map did not load within 25 s")); }
      }, 1000);
      map.once("load", () => { clearInterval(t); ok(); });
    });
    addOverlays();
    map.on("click", e => {
      if (liveOn && map.getLayer("o-cams")) {
        const cf = map.queryRenderedFeatures([[e.point.x - 7, e.point.y - 7], [e.point.x + 7, e.point.y + 7]], { layers: ["o-cams"] })[0];
        if (cf) { openCam(cf.properties.n); return; }
      }
      const o = satHit(e.point); if (o) select(o); else closeCard();
    });
    map.on("moveend", liveMoved);
    map.on("zoomend", earthTerrain);
    let hovRaf = 0;
    map.on("mousemove", e => {
      if (hovRaf) return;
      hovRaf = requestAnimationFrame(() => { hovRaf = 0; const o = satHit(e.point); map.getCanvas().style.cursor = o ? "pointer" : ""; showTip(o, e.point.x, e.point.y); });
    });
    map.on("mouseout", hideTip);
    map.on("rotate", compass); map.on("pitch", compass);
    const cont = map.getCanvasContainer();
    for (const ev of ["pointerdown", "wheel", "touchstart"]) cont.addEventListener(ev, () => { if (orbitOn) setOrbit(false); }, { passive: true });
    map.getCanvas().addEventListener("webglcontextlost", () => satFail(new Error("WebGL context lost")));
    M._gmReady = true;
    const at = map.getContainer().querySelector(".maplibregl-ctrl-attrib");
    if (at) at.classList.remove("maplibregl-compact-show");  // start collapsed: (i) opens the full credits
    applySatMode(satMode, satPending || satMode !== "city" ? false : undefined);
    syncSat();
    if (satPending) { const p = satPending; satPending = null; satFly(p.lat, p.lon, p.z, 0); }
  }
  async function openSat() {
    $("#gm-sat-err").hidden = true;
    try {
      if (!satInit) { msg.textContent = "loading satellite engine…"; satInit = initSat(); }
      await satInit;
      msg.textContent = "";
      if (S.mode !== "sat") return;
      M.resize(); syncSat(); satVis(S.visible);
    } catch (e) { satFail(e); }
  }
  function satFail(e) {
    msg.textContent = "";
    satInit = null; setOrbit(false);
    if (M) { try { M.remove(); } catch (x) { /* already gone */ } M = null; }
    $("#gm-sat-map").innerHTML = "";
    const el = $("#gm-sat-err");
    el.innerHTML = `<b>SATELLITE VIEW UNAVAILABLE</b><span>${esc(e && e.message || e)}</span>
      <span>Needs WebGL and the MapLibre CDN (unpkg.com). 2D TACTICAL, 3D GLOBE and ORBITAL still work.</span>
      <button type="button" class="gm-btn" data-sa="retry">RETRY</button>`;
    el.hidden = false;
    store("mode", "2d");                                    // a reload won't land on a broken view
  }
  // v9.0 · 🌐 GLOBE projection (MapLibre ≥5): the planet is a sphere at low zoom and blends to a flat
  // map as you descend, like Google Earth. EARTH mode always uses it; other modes follow the toggle.
  function applyProjection() {
    if (!M || !M._gmReady || typeof M.setProjection !== "function") return;
    const want = globeOn() ? "globe" : "mercator";
    try { if (!M._gmProj || M._gmProj !== want) { M.setProjection({ type: want }); M._gmProj = want; } } catch (e) { /* older engine: stays flat */ }
    const b = satv.querySelector('[data-sa="globe"]');
    if (b) { b.classList.toggle("on", want === "globe"); b.setAttribute("aria-pressed", want === "globe"); b.disabled = satMode === "earth"; }
  }
  // EARTH: real relief while you're above the hills, flat ground + 3D buildings once you're among them
  function earthTerrain() {
    if (!M || !M._gmReady) return;
    const want = satMode === "terrain" ? 1.3 : satMode === "earth" && M.getZoom() < EARTH_TERRAIN_UNTIL ? 1.25 : 0;
    if (want === (M._gmTerr || 0)) return;
    try { M.setTerrain(want ? { source: "dem", exaggeration: want } : null); M._gmTerr = want; } catch (e) { /* terrain unsupported */ }
  }
  let lt = null;
  function liveTrack(on) {
    if (!M || !M._gmReady || !window.LiveTrack) return false;
    if (!lt) lt = window.LiveTrack.attach(M, { host: satv, onState: s => {
      const b = satv.querySelector('[data-sa="livetrack"]');
      if (b) { b.classList.toggle("on", s.on); b.setAttribute("aria-pressed", s.on); b.textContent = s.on ? "◉ TRACKING…" : "◉ LIVE TRACK ME"; }
    } });
    if (on === undefined) return lt.toggle();
    if (on) return lt.start();
    lt.stop(); return false;
  }
  function applySatMode(m, fly) {
    satMode = m; store("satmode", m);
    if (satInfoKind === "hint") satInfo("");
    satv.querySelectorAll("[data-sm]").forEach(b => { const on = b.dataset.sm === m; b.classList.toggle("on", on); b.setAttribute("aria-selected", on); });
    satLabel();
    if (!M || !M._gmReady) return;
    const vis = (id, on) => { if (M.getLayer(id)) M.setLayoutProperty(id, "visibility", on ? "visible" : "none"); };
    if (m === "city" || m === "earth") ensureBuildings();
    vis("b-esri", !["night", "topo", "dark"].includes(m)); vis("b-night", m === "night");
    vis("b-topo", m === "topo"); vis("b-dark", m === "dark"); vis("b-darkref", m === "dark");
    vis("b-places", ["hybrid", "live", "today", "earth"].includes(m)); vis("b-roads", m === "hybrid"); vis("b-bld", m === "city" || m === "earth");
    if (m === "today") ensureToday(); else vis("b-today", false);
    setLive(m === "live");
    applyProjection();
    earthTerrain();
    // MapLibre 4 places the camera relative to sea level: zoomed in close over high ground (Andes,
    // Himalaya) a pitched camera ends up inside the mountain, so 3D terrain stops at a safe zoom
    M.setMaxZoom(m === "terrain" ? TERRAIN_MAXZ : 19);
    if (fly === false) { if (SAT_3D[m]) M.jumpTo({ pitch: 60 }); return; }
    const z = M.getZoom(), c = M.getCenter();
    const to = { pitch: SAT_3D[m] ? 60 : m === "earth" && z > 9 ? 55 : 0, duration: reduced ? 0 : 1400, essential: true };
    if (m === "city" && z < 13) {
      const home = z >= 9 ? { lat: c.lat, lon: c.lng } : dash || S.op || { lat: c.lat, lon: c.lng };
      Object.assign(to, { center: [home.lon, home.lat], zoom: 15.5, bearing: -20 });
      satInfo(z >= 9 ? "" : `3D CITY · flying to ${esc(dash ? dash.place : "your approximate location")} — buildings render from zoom 13`, "hint");
    } else if (m === "terrain" && z < 3) Object.assign(to, { zoom: 4 });
    M.flyTo(to);
  }
  function satFly(lat, lon, z, ms) {
    if (!M || !M._gmReady) { satPending = { lat, lon, z }; return; }
    setOrbit(false);
    if (satMode === "terrain") z = Math.min(z, TERRAIN_FLYZ);
    const o = { center: [lon, lat], zoom: z, pitch: SAT_3D[satMode] ? 60 : 0, essential: true, speed: 1.3, curve: 1.45 };
    if (reduced || ms === 0) o.duration = 0; else if (ms) o.duration = Math.max(ms, 1800);   // a present-but-undefined duration breaks flyTo
    M.flyTo(o);
  }
  function satReset() {
    if (!M) return;
    setOrbit(false);
    M.flyTo({ center: [S.op ? S.op.lon : 0, 20], zoom: 1.4, bearing: 0, pitch: 0, essential: true, duration: reduced ? 0 : 1200 });
  }
  function compass() {
    const c = $("#gm-compass"); if (!c || !M) return;
    c.style.transform = `rotateX(${M.getPitch() * 0.6}deg) rotate(${-90 - M.getBearing()}deg)`;
  }
  async function trackDashboard() {
    let g = null;
    try { g = await getJSON("/api/geo"); } catch (e) { /* reported below */ }
    if (!g || g.lat == null || !isFinite(+g.lat) || !isFinite(+g.lon)) { satInfo("◎ dashboard location unavailable (/api/geo returned no position)"); return; }
    const place = [g.city, g.region, g.country].filter(Boolean).join(", ") || ll(+g.lat, +g.lon);
    const how = g.source === "ip-geo" ? "IP-based, city-level · approximate (public-IP lookup of this host)"
      : g.source === "travel" ? `set by you in TRAVEL MODE · ${g.trip && g.trip.pinned ? "pinned" : g.trip ? g.trip.left_label : ""} · ${(+g.lat).toFixed(4)}, ${(+g.lon).toFixed(4)}`
      : g.source === "default" ? "configured default city · NOT measured (IP lookup failed)" : "source: " + (g.source || "unknown");
    dash = { lat: +g.lat, lon: +g.lon, place, how };
    setData("gm-dash", [pt(dash.lon, dash.lat)]);
    satInfo(`◎ <b>${esc(place)}</b> · ${esc(how)}`);
    satFly(dash.lat, dash.lon, g.source === "travel" ? 15 : g.source === "ip-geo" ? 10.5 : 9);   // city-level zoom: no false street precision
  }
  function setOrbit(on) {
    orbitOn = !!on;
    const b = satv.querySelector('[data-sa="orbit"]');
    if (b) { b.classList.toggle("on", orbitOn); b.setAttribute("aria-pressed", orbitOn); }
    if (orbitRaf) { cancelAnimationFrame(orbitRaf); orbitRaf = 0; }
    orbitLast = 0;
    if (orbitOn && M) {
      if (M.getPitch() < 45) M.easeTo({ pitch: 55, duration: reduced ? 0 : 1600 });
      orbitRaf = requestAnimationFrame(orbitStep);
    }
  }
  function orbitStep(ts) {
    orbitRaf = 0;
    if (!orbitOn || !M || !S.visible || S.mode !== "sat") return;
    const dt = orbitLast ? Math.min(100, ts - orbitLast) : 16; orbitLast = ts;
    if (!M.isEasing || !M.isEasing()) M.setBearing((M.getBearing() + dt * (reduced ? 0.0015 : 0.005)) % 360);   // ≈5°/s
    orbitRaf = requestAnimationFrame(orbitStep);
  }
  function satVis(v) {                                      // panel off-screen / tab hidden: stop the orbit loop
    if (!v || S.mode !== "sat") { if (orbitRaf) cancelAnimationFrame(orbitRaf); orbitRaf = 0; orbitLast = 0; return; }
    if (orbitOn && !orbitRaf && M) orbitRaf = requestAnimationFrame(orbitStep);
  }
  // Fullscreen API on the whole map panel; CSS fallback (.gm-fs) when the API is missing, refused,
  // or silently ignored (embedded webviews leave the promise pending)
  function toggleFull() {
    const on = document.fullscreenElement === mount || mount.classList.contains("gm-fs");
    if (on) {
      if (document.fullscreenElement === mount) document.exitFullscreen().catch(() => {});
      mount.classList.remove("gm-fs"); fsLabel(); scheduleResize(); return;
    }
    const fb = () => { if (document.fullscreenElement !== mount && !mount.classList.contains("gm-fs")) { mount.classList.add("gm-fs"); fsLabel(); scheduleResize(); } };
    if (!mount.requestFullscreen) return fb();
    try { const p = mount.requestFullscreen(); if (p && p.catch) p.catch(fb); } catch (e) { return fb(); }
    setTimeout(fb, 700);
  }
  function fsLabel() {
    const on = document.fullscreenElement === mount || mount.classList.contains("gm-fs");
    const b = satv.querySelector('[data-sa="fs"]'); if (b) b.textContent = on ? "✕ EXIT FULLSCREEN" : "⛶ FULLSCREEN";
  }
  document.addEventListener("fullscreenchange", fsLabel);
  // CSS-fallback full screen has no browser Esc handling: exit it here (an open detail card closes first)
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && mount.classList.contains("gm-fs") && card.hidden) { mount.classList.remove("gm-fs"); fsLabel(); scheduleResize(); }
  }, true);
  satv.addEventListener("click", e => {
    const m = e.target.closest("[data-sm]");
    if (m) { applySatMode(m.dataset.sm); return; }
    const lv = e.target.closest("[data-live]");
    if (lv && lv.tagName === "BUTTON") {
      const k = lv.dataset.live;
      if (k === "radar") { store("live.radar", !radarOn()); liveVis(); renderLive(); }
      else if (k === "pipclose") closePip();
      else if (k === "camsretry") { camsKey = ""; fetchCams(true); }
      else if (k === "camsmin" || k === "camsmax") { store("live.camsmin", k === "camsmin"); renderCams(); }
      return;
    }
    const cam = e.target.closest("[data-cam]"); if (cam) { openCam(+cam.dataset.cam); return; }
    const b = e.target.closest("[data-sa]"); if (!b) return;
    const a = b.dataset.sa;
    if (a === "retry") { openSat(); return; }
    if (a === "fs") { toggleFull(); return; }
    if (a === "track") { trackDashboard(); return; }
    if (!M) return;
    if (a === "livetrack") { liveTrack(); return; }
    if (a === "globe") { store("globe", !globeOn()); applyProjection(); return; }
    if (a === "in") M.zoomIn(); else if (a === "out") M.zoomOut();
    else if (a === "north") { setOrbit(false); M.easeTo({ bearing: 0, pitch: SAT_3D[satMode] ? 60 : 0, duration: reduced ? 0 : 600 }); }
    else if (a === "orbit") setOrbit(!orbitOn);
  });

  // ───────── ◉ LIVE (v8.5) · the newest geostationary-satellite frame for this part of the world
  // (10–15 min cadence, ~0.5–3 km/px), RainViewer radar and the public webcams near the view —
  // each with its own capture time. The ground underneath stays the archival Esri mosaic and is
  // labelled that way: nothing archival is ever presented as live. Backend: globalmap_live.py.
  let live = null, liveOn = false, liveTimer = 0, liveMoveT = 0, liveCams = null, camsKey = "", camsBusy = false;
  const liveEl = $("#gm-live"), camsEl = $("#gm-cams"), pipEl = $("#gm-pip");
  const radarOn = () => store("live.radar") !== false;
  const hhmm = t => { const d = typeof t === "number" ? new Date(t * 1000) : new Date(t); return isNaN(d) ? "?" : d.toISOString().slice(11, 16) + " UTC"; };
  const agoS = s => s == null || !isFinite(s) ? "" : s < 90 ? `${Math.max(0, Math.round(s))} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : `${(s / 3600).toFixed(1)} h ago`;
  function liveLayer(id, src, tiles, maxzoom, attribution, paint, before) {
    const s = M.getSource(src);
    if (s && s._gmTiles === tiles[0]) return;
    if (M.getLayer(id)) M.removeLayer(id);
    if (s) M.removeSource(src);
    M.addSource(src, { type: "raster", tiles, tileSize: 256, maxzoom, attribution });
    M.getSource(src)._gmTiles = tiles[0];
    M.addLayer({ id, type: "raster", source: src, paint, layout: { visibility: liveOn ? "visible" : "none" } }, M.getLayer(before) ? before : undefined);
    const at = M.getContainer().querySelector(".maplibregl-ctrl-attrib");   // keep credits collapsed behind (i)
    if (at) setTimeout(() => at.classList.remove("maplibregl-compact-show"), 0);
  }
  function liveVis() {
    const v = (id, on) => { if (M && M.getLayer(id)) M.setLayoutProperty(id, "visibility", on ? "visible" : "none"); };
    v("l-sat", !!(liveOn && live && live.satellite && live.satellite.ok));
    v("l-radar", !!(liveOn && radarOn() && live && live.radar && live.radar.ok));
    v("o-cams", liveOn); v("o-cams-h", liveOn);
  }
  async function fetchLive() {
    if (!M || !M._gmReady || !liveOn) return;
    const c = M.getCenter();
    try {
      const d = await getJSON(`/api/globalmap/live?lat=${c.lat.toFixed(3)}&lon=${c.lng.toFixed(3)}`);
      if (!liveOn || !M) return;
      live = { ...d, at: Date.now() };
      const s = d.satellite, r = d.radar;
      if (s && s.ok) liveLayer("l-sat", "lsat", s.tiles, s.maxzoom, esc(s.attribution),
        { "raster-opacity": ["interpolate", ["linear"], ["zoom"], 2, 0.95, 6, 0.8, 9, 0.5, 13, 0.32], "raster-fade-duration": 0 }, "b-roads");
      if (r && r.ok) liveLayer("l-radar", "lradar", r.tiles, r.maxzoom, esc(r.attribution), { "raster-opacity": 0.72, "raster-fade-duration": 0 }, "b-roads");
      liveVis(); renderLive();
      fetchCams();
    } catch (e) { live = { error: e.message, at: Date.now() }; renderLive(); }
  }
  function renderLive() {
    if (!liveOn) { liveEl.hidden = true; return; }
    const L = live, now = Date.now(), lines = [];
    if (!L) lines.push(`<div class="gl-row"><span class="gl-dot wait"></span>finding the newest satellite frame for this area…</div>`);
    else if (L.error) lines.push(`<div class="gl-row bad"><span class="gl-dot bad"></span>live layers unavailable · ${esc(L.error)}</div>`);
    else {
      const drift = (now - L.at) / 1000, s = L.satellite, r = L.radar;
      lines.push(s && s.ok
        ? `<div class="gl-row"><span class="gl-dot on"></span><b>LIVE SATELLITE</b> ${esc(s.name)} · frame ${hhmm(s.time)} · <b>${agoS(s.age_s + drift)}</b>${s.stale ? " · <i>refresh failed, showing last frame</i>" : ""}
           <small>${esc(s.band)} · new frame every ${s.cadence_min} min · ~${s.km_per_px} km per pixel · ${esc(s.operator)}</small></div>`
        : `<div class="gl-row bad"><span class="gl-dot bad"></span>live satellite unavailable · ${esc(s ? s.error : "?")}</div>`);
      lines.push(r && r.ok
        ? `<div class="gl-row"><span class="gl-dot ${radarOn() ? "on" : "off"}"></span><b>RADAR</b> RainViewer · ${hhmm(r.time)} · ${agoS(r.age_s + drift)}
           <button type="button" class="gl-tog" data-live="radar" aria-pressed="${radarOn()}">${radarOn() ? "HIDE" : "SHOW"}</button>
           <small>precipitation · coverage varies by country</small></div>`
        : `<div class="gl-row bad"><span class="gl-dot bad"></span>radar unavailable · ${esc(r ? r.error : "?")}</div>`);
      lines.push(`<div class="gl-row dim"><span class="gl-dot off"></span><b>GROUND</b> Esri archival mosaic · capture dates vary · <b>not live</b></div>`);
    }
    liveEl.innerHTML = lines.join("");
    liveEl.hidden = false;
  }
  function camRadius() {
    const b = M.getBounds(), c = M.getCenter();
    return Math.max(5, Math.min(250, Math.round(km(c.lat, c.lng, b.getNorth(), b.getEast()))));
  }
  async function fetchCams(force) {
    if (!M || !liveOn) return;
    if (M.getZoom() < 7.5) { liveCams = { far: true }; camsKey = ""; renderCams(); setData("gm-cams", []); return; }
    const c = M.getCenter(), rad = camRadius();
    const key = `${c.lat.toFixed(1)},${c.lng.toFixed(1)},${Math.round(rad / 10)}`;
    if (!force && key === camsKey && liveCams && !liveCams.far) return;
    if (camsBusy) return;
    camsBusy = true; camsKey = key;
    try {
      const d = await getJSON(`/api/globalmap/webcams?lat=${c.lat.toFixed(3)}&lon=${c.lng.toFixed(3)}&radius=${rad}`);
      liveCams = d;
      setData("gm-cams", (d.webcams || []).map((w, n) => pt(w.lon, w.lat, { k: "c", n })));
    } catch (e) { liveCams = { ok: false, configured: true, error: e.message, webcams: [] }; }
    finally { camsBusy = false; }
    renderCams();
  }
  function renderCams() {
    if (!liveOn) { camsEl.hidden = true; return; }
    const d = liveCams, n = d && d.webcams ? d.webcams.length : 0;
    const mini = store("live.camsmin") === true;
    camsEl.classList.toggle("min", mini);
    if (mini) {
      camsEl.innerHTML = `<button type="button" class="gc-pill" data-live="camsmax" aria-label="Show live webcams">📹 WEBCAMS${n ? ` · ${n}` : ""}</button>`;
      camsEl.hidden = false; return;
    }
    let h = `<div class="gc-h">📹 LIVE WEBCAMS NEAR VIEW<button type="button" class="gc-min" data-live="camsmin" aria-label="Minimise webcams panel" title="Minimise">–</button></div>`;
    if (!d || d.far) h += `<p class="gc-p">Zoom in on a city or region to find public webcams near it.</p>`;
    else if (!d.configured) h += `<p class="gc-p">Live public cameras come from the <b>Windy Webcams API</b>. Add your own free key
        (<a href="https://api.windy.com/keys" target="_blank" rel="noopener noreferrer">api.windy.com/keys ↗</a>, choose “Webcams API”). It stays on this machine.</p>
        <form class="gc-key" data-live="keyform" autocomplete="off"><input type="password" name="k" placeholder="paste Windy Webcams API key" aria-label="Windy Webcams API key" spellcheck="false"/>
        <button type="submit" class="gm-btn">SAVE</button></form><p class="gc-err" id="gc-err" hidden></p>`;
    else if (d.error) h += `<p class="gc-p bad">${esc(d.error)}</p><button type="button" class="gm-btn" data-live="camsretry">RETRY</button>`;
    else if (!d.webcams.length) h += `<p class="gc-p">No public webcams within ${d.radius_km} km of the map centre. Try zooming out a little.</p>`;
    else h += `<div class="gc-sub">${d.webcams.length} camera${d.webcams.length > 1 ? "s" : ""} within ${d.radius_km} km · windy.com</div><ul class="gc-list">` +
      d.webcams.map((w, n) => `<li><button type="button" data-cam="${n}">
        ${w.preview ? `<img src="${esc(w.preview)}" alt="" loading="lazy" referrerpolicy="no-referrer"/>` : `<span class="gc-noimg">📹</span>`}
        <span class="gc-t"><b>${esc(w.title)}</b><small>${esc(w.place || "")}${w.updated ? " · image " + esc(agoS((Date.now() - Date.parse(w.updated)) / 1000)) : ""}</small>
        <small class="gc-kind ${w.player_kind === "live stream" ? "live" : ""}">${w.player_kind === "live stream" ? "● LIVE STREAM" : "TIMELAPSE · today"}</small></span></button></li>`).join("") + `</ul>`;
    camsEl.innerHTML = h; camsEl.hidden = false;
  }
  function openCam(n) {
    const w = liveCams && liveCams.webcams && liveCams.webcams[n]; if (!w) return;
    const body = w.player
      ? `<iframe src="${esc(w.player)}" title="${esc(w.title)}" allow="fullscreen; autoplay" allowfullscreen loading="lazy"
           referrerpolicy="strict-origin-when-cross-origin" sandbox="allow-scripts allow-same-origin allow-presentation allow-popups"></iframe>`
      : w.preview ? `<img src="${esc(w.preview)}" alt="${esc(w.title)}" referrerpolicy="no-referrer"/>` : `<p class="gc-p">No player for this camera.</p>`;
    pipEl.innerHTML = `<div class="gp-h"><span class="gp-live ${w.player_kind === "live stream" ? "on" : ""}">${w.player_kind === "live stream" ? "● LIVE" : "TIMELAPSE"}</span>
      <b>${esc(w.title)}</b><span class="gp-s">${esc(w.place || "")}</span>
      ${w.detail ? `<a href="${esc(w.detail)}" target="_blank" rel="noopener noreferrer" title="Open on windy.com">↗</a>` : ""}
      <button type="button" data-live="pipclose" aria-label="Close camera">✕</button></div>${body}
      <div class="gp-f">Webcam by windy.com${w.updated ? " · last image " + esc(hhmm(w.updated)) : ""}</div>`;
    pipEl.hidden = false;
    if (M) M.easeTo({ center: [w.lon, w.lat], zoom: Math.max(M.getZoom(), 12), duration: reduced ? 0 : 900 });
  }
  function closePip() { pipEl.hidden = true; pipEl.innerHTML = ""; }
  // TODAY (v8.6): NASA's newest daily mosaic — a real pass from today/yesterday, dated by GIBS
  let todayInfo = null;
  async function ensureToday() {
    if (!M || !M._gmReady) return;
    try {
      if (!todayInfo || Date.now() - todayInfo.at > 30 * 60000) todayInfo = { ...(await getJSON("/api/globalmap/today")), at: Date.now() };
      if (satMode !== "today") return;
      if (!todayInfo.ok) { satInfo(`TODAY unavailable · ${esc(todayInfo.error || "?")}`); return; }
      liveLayer("b-today", "today", todayInfo.tiles, todayInfo.maxzoom, esc(todayInfo.attribution),
        { "raster-opacity": ["interpolate", ["linear"], ["zoom"], 8.5, 1, 11, 0], "raster-fade-duration": 0 }, "b-roads");
      M.setLayoutProperty("b-today", "visibility", "visible");
      satInfo(`<b>TODAY</b> · ${esc(todayInfo.name)} · pass dated <b>${esc(todayInfo.date)}</b> (UTC) · ~${todayInfo.km_per_px * 1000} m per pixel · ${esc(todayInfo.note)}`, "today");
    } catch (e) { satInfo(`TODAY unavailable · ${esc(e.message)}`); }
  }
  function setLive(on) {
    const was = liveOn;
    liveOn = !!on;
    clearInterval(liveTimer); liveTimer = 0;
    if (!liveOn) { liveVis(); liveEl.hidden = true; camsEl.hidden = true; if (was) closePip(); return; }
    renderLive(); renderCams(); fetchLive();
    liveTimer = setInterval(() => {
      if (!liveOn || S.mode !== "sat" || !S.visible) return;
      if (!live || Date.now() - live.at > 120000) fetchLive(); else renderLive();
    }, 30000);
  }
  function liveMoved() {
    if (!liveOn) return;
    clearTimeout(liveMoveT);
    liveMoveT = setTimeout(fetchLive, 1200);
  }
  satv.addEventListener("submit", async e => {
    const f = e.target.closest('[data-live="keyform"]'); if (!f) return;
    e.preventDefault();
    const k = f.k.value.trim(), err = $("#gc-err");
    try {
      const r = await fetch("/api/globalmap/webcams/key", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ key: k }) });
      const d = await r.json();
      if (!d.ok) throw new Error(d.error || "rejected");
      f.k.value = ""; camsKey = ""; liveCams = null; fetchCams(true);
    } catch (x) { if (err) { err.textContent = x.message; err.hidden = false; } }
  });
  let satTick = 0;
  setInterval(() => {
    if (!M || S.mode !== "sat" || !S.visible) return;
    satTick++;
    updateSats(); syncSatSats(); satSel(); tickClock();
    if (satTick % 5 === 0) { updateFlights(true); syncSatFlights(); }
  }, 2000);

  // ───────── clock / footer / visibility
  function tickClock() {
    $("#gm-utc").textContent = new Date().toISOString().slice(11, 19) + " UTC";
    const d = S.data; if (!d) return;
    const fl = S.flights, gate = fl && fl.gate;
    let f = `updated ${new Date(d.generated * 1000).toISOString().slice(11, 19)}Z`;
    if (S.on.flights && fl && fl.meta) f += ` · aircraft: ${fl.meta.shown.toLocaleString()} airborne${fl.meta.sampled ? " (sample of " + fl.meta.airborne.toLocaleString() + ")" : ""}, OpenSky ${ago(fl.meta.time)}${gate ? `, next ≥ ${Math.max(0, Math.round((gate.next_at - nowS()) / 60))} min (anon. budget)` : ""}`;
    if (S.mode === "2d" && S.frameMs != null) f += ` · ${S.frameMs.toFixed(1)} ms/frame`;
    $("#gm-foot").textContent = f;
  }
  if ("IntersectionObserver" in window) new IntersectionObserver(es => {
    S.visible = es[0].isIntersecting && !document.hidden; onVis();
  }, { threshold: 0.02 }).observe(mount);
  document.addEventListener("visibilitychange", () => {
    S.visible = !document.hidden && (mount.getBoundingClientRect().bottom > 0 && mount.getBoundingClientRect().top < innerHeight);
    onVis();
    if (!document.hidden) { pollSummary(); pollFlights(); }
  });
  function onVis() {
    if (S.visible) { kickLoop(); if (G && isGlobe()) G.resumeAnimation(); satVis(true); }
    else { if (raf) cancelAnimationFrame(raf); raf = 0; if (G) G.pauseAnimation(); satVis(false); }
  }
  if ("ResizeObserver" in window) new ResizeObserver(() => { scheduleResize(); scheduleHist(); }).observe(stage);
  else window.addEventListener("resize", scheduleResize);
  let histT = 0;
  function scheduleHist() { clearTimeout(histT); histT = setTimeout(renderHist, 150); }

  // ───────── public API
  const api = {
    focus(o) {
      o = o || {};
      let it = null;
      if (o.id && S.data) it = S.data.items.find(i => i.id === o.id || i.id === "usgs:" + o.id || String(i.id).endsWith(":" + o.id));
      // callers outside the map (disaster "SHOW ON MAP", threat cards) pass their own layer names
      // ("disaster", "threats"): only a real map layer may narrow the proximity match
      const known = !!o.layer && LAYERS.some(l => l[0] === o.layer);
      if (!it && o.lat != null && o.lon != null && S.data) {
        it = S.data.items.filter(i => (!known || i.layer === o.layer) && km(i.lat, i.lon, o.lat, o.lon) < 30)
          .sort((a, b) => km(a.lat, a.lon, o.lat, o.lon) - km(b.lat, b.lon, o.lat, o.lon))[0] || null;
      }
      const lat = it ? it.lat : +o.lat, lon = it ? it.lon : +o.lon;
      if (it && !S.on[it.layer]) { S.on[it.layer] = true; store("layers", S.on); renderLayers(); invalidate(true); }
      const r = mount.getBoundingClientRect();
      if (r.bottom < 0 || r.top > innerHeight) mount.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "center" });
      if (S.replay != null) setReplay(0);
      if (isFinite(lat) && isFinite(lon)) zoomTo(lat, lon, 4.5, undefined, 12);
      if (it) select({ kind: "item", it }); else if (known) api.highlight(o.layer);
      syncViews();
      return !!it || (isFinite(lat) && isFinite(lon));
    },
    highlight(layer) {
      if (!LAYERS.some(l => l[0] === layer)) return false;
      if (!S.on[layer]) { S.on[layer] = true; store("layers", S.on); if (layer === "flights") pollFlights(); if (layer === "satellites") pollSats(); }
      S.hl = layer; S.hlUntil = nowS() + 6;
      renderLayers(); invalidate(true);
      setTimeout(() => { if (S.hlUntil <= nowS() + 0.1) { S.hl = null; renderLayers(); invalidate(true); } }, 6100);
      return true;
    },
    _bench(n = 20) {          // diagnostics: synchronous frame timings (works while the tab is hidden)
      if (!proj) return null;
      landBmp = null; ovlKey = "";
      draw(performance.now());
      const first = { land: S.landMs, overlay: S.ovlMs, frame: S.frameMs };
      let tot = 0, mx = 0;
      for (let i = 0; i < n; i++) { draw(performance.now() + i * 33); tot += S.frameMs; mx = Math.max(mx, S.frameMs); }
      return { rebuild: first, steadyAvgMs: +(tot / n).toFixed(2), steadyMaxMs: +mx.toFixed(2), flights: S.fl ? S.fl.n : 0, sats: S.satPos.length, items: items().length, W, H, k: T.k };
    },
    _satMap() { return M; },
    // v8.6 · remote control (agents, voice) — same functions as the buttons
    async setView(view, sat) {
      if (!["2d", "3d", "orbit", "sat"].includes(view)) return false;
      await setMode(view);
      if (view === "sat" && sat && SAT_MODES.some(x => x[0] === sat)) {
        const wait = Date.now();
        while ((!M || !M._gmReady) && Date.now() - wait < 20000) await new Promise(r => setTimeout(r, 250));
        applySatMode(sat);
      }
      return true;
    },
    myLocation() { return myLocation(); },
    flyToPlace(q) { return flyToPlace(q); },
    // v9.0 · live GPS tracking of the operator (opens EARTH if no satellite view is showing)
    async liveTrack(on, nav) {
      if (on !== false && S.mode !== "sat") await this.setView("sat", "earth");
      const wait = Date.now();
      while ((!M || !M._gmReady) && Date.now() - wait < 20000) await new Promise(r => setTimeout(r, 250));
      const r = liveTrack(on !== false);
      if (r && nav && lt) lt.nav(true);
      return r;
    },
    get tracking() { return lt ? lt.state() : { on: false }; },
    screen() {                                           // what the operator is looking at (for the agents)
      const d = S.selected ? describe(S.selected) : null;
      const st = this.state;
      return { view: S.mode, sat_mode: S.mode === "sat" ? satMode : null, sat: st.sat,
        layers_on: Object.keys(S.on).filter(k => S.on[k]),
        selected: d ? { title: String(d.title || "").slice(0, 120), detail: String(d.sub || "").slice(0, 160) } : null,
        live_satellite: liveOn && live && live.satellite && live.satellite.ok ? { name: live.satellite.name, frame_utc: live.satellite.time } : null,
        today_pass: satMode === "today" && todayInfo && todayInfo.ok ? todayInfo.date : null,
        my_location: S.op ? { how: S.op.how } : null, live_tracking: lt ? (({ on, fixes, accuracy_m, speed_kmh }) => ({ on, fixes, accuracy_m, speed_kmh }))(lt.state()) : null };
    },  // diagnostics: the MapLibre instance (null until SATELLITE has loaded)
    get state() { return { mode: S.mode, layers: Object.assign({}, S.on), frameMs: S.frameMs, landMs: S.landMs, ovlMs: S.ovlMs, replay: S.replay,
      sat: M && M._gmReady ? { mode: satMode, lat: +M.getCenter().lat.toFixed(4), lon: +M.getCenter().lng.toFixed(4), zoom: +M.getZoom().toFixed(2),
        pitch: Math.round(M.getPitch()), bearing: Math.round(M.getBearing()), orbit: orbitOn } : null }; },
  };
  window.GlobalMap = api;

  // ───────── boot
  renderLayers();
  (async () => {
    try { await initGeo(); } catch (e) { msg.textContent = "world geometry unavailable (CDN) — markers only"; }
    S.accent = cssVar("--accent", "#00d9ff");
    resize();
    await Promise.all([pollSummary(), locate(), pollFleet()]);
    pollFlights(); pollSats();
    renderHist(); invalidate(true);
    const m = store("mode");                       // remembered 2D / 3D / ORBITAL view
    if (m === "3d" || m === "orbit" || m === "sat") setMode(m);
  })();
  setInterval(pollSummary, 60000);
  setInterval(pollFlights, 60000);
  setInterval(pollSats, 3600000);
  setInterval(pollFleet, 60000);
  setInterval(locate, 30000);
  setInterval(() => { S.accent = cssVar("--accent", "#00d9ff"); renderLayers(); }, 30000);
})();
