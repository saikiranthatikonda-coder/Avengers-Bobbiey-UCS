/* GLOBAL ACTIVITY MAP · live planetary overview — renders into #globalmap-mount.
   Data: GET /api/globalmap (+ /layer/flights, /layer/satellites) from globalmap.py,
   /api/fleet and /api/geo from main.py. Every layer names its source and fetch time;
   a feed that cannot be reached is shown as stale/unavailable, never invented.
   2D TACTICAL: canvas + d3-geo (land cached to an offscreen bitmap, markers batched).
   3D GLOBE / ORBITAL: static/planet.js, the real Earth (NASA imagery, live clouds, the sun's true position)
   with satellites at their real altitude. Zooming in dives into SATELLITE at the same place, zooming out rises back.
   SATELLITE: MapLibre GL (lazy, pinned) over Esri World Imagery / AWS Terrarium DEM /
   OpenFreeMap buildings / NASA Black Marble — archival imagery, labelled "not a live feed".
   Public API: window.GlobalMap = { focus({lat, lon, id, layer}), highlight(layer) } */
(function () {
  "use strict";
  const mount = document.getElementById("globalmap-mount");
  if (!mount) return;

  const CDN = {
    d3: "/static/vendor/d3.min.js",
    topo: "/static/vendor/topojson-client.min.js",
    sat: "/static/vendor/satellite.min.js",
    countries: "/static/vendor/countries-50m.json",
    land50: "/static/vendor/land-50m.json",
    land: "/static/vendor/land-110m.json",
    india: "/static/geo/india_world.json",
    // 6.4.1: fixes GHSA-jrc7-96c5-q579 (attribution sanitizer bypass). ES-module only → loaded with import()
    maplibre: "/static/vendor/maplibre-gl.mjs",
    maplibreCss: "/static/vendor/maplibre-gl.css",
  };
  const LAYERS = [
    ["quakes", "EARTHQUAKES", "Q"], ["disasters", "GDACS ALERTS", "G"], ["events", "NATURAL EVENTS", "E"],
    ["volcanoes", "VOLCANOES", "V"], ["wxalerts", "WEATHER ALERTS", "W"], ["outages", "INTERNET OUTAGES", "N"],
    ["flights", "AIR TRAFFIC", "A"], ["satellites", "SATELLITES", "S"], ["space", "SPACE WEATHER", "K"],
    ["clouds", "LIVE CLOUDS", "C"], ["daynight", "DAY / NIGHT", "D"], ["fleet", "BUCS FLEET", "F"],
  ];
  const LOCAL_LAYERS = { daynight: "computed locally from solar position", fleet: "/api/fleet · this BUCS install",
    clouds: "EUMETSAT world cloud picture from all weather satellites (infrared), a new one every 3 hours" };
  const LAYER_COLOR = { quakes: "#ffd84d", disasters: "#ff8c42", events: "#ff6b3d", volcanoes: "#ff3b5c",
    wxalerts: "#ffb000", outages: "#b07cff", flights: "#8fe3ff", satellites: "#d6a8ff", space: "#39ff9f",
    daynight: "#6b94b4", fleet: "#00d9ff", clouds: "#dfeeff" };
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
  function ago(ts) {                                            // "5m ago"; a warning that starts later says "in 5h"
    if (!ts) return "—";
    const s = Math.round(nowS() - ts), a = Math.abs(s), t = a < 90 ? a + "s" : a < 5400 ? Math.round(a / 60) + "m" : a < 129600 ? Math.round(a / 3600) + "h" : Math.round(a / 86400) + "d";
    return s < -60 ? "in " + t : (s < 0 ? "0s" : t) + " ago";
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

  // ───────── DOM: the map fills the whole stage, everything else floats on it
  mount.innerHTML = `
  <h2 class="panel-title">
    <span>GLOBAL ACTIVITY MAP <span class="map-sub">· LIVE PLANETARY OVERVIEW</span></span>
    <span class="title-badge" id="gm-badge">CONNECTING…</span>
  </h2>
  <div class="gm" id="gm-root" data-mode="2d">
    <div class="gm-stage" id="gm-stage">
      <canvas class="gm-view gm-cv in" id="gm-cv" tabindex="0" role="application" aria-label="World map of live events. Arrow keys move it, plus and minus zoom."></canvas>
      <div class="gm-view gm-globe" id="gm-globe" tabindex="0" role="application" aria-label="3D Earth with live events. Arrow keys turn it, plus and minus zoom." hidden></div>
      <div class="gm-view gm-satv" id="gm-satv" hidden></div>
      <div class="gm-bar">
        <div class="gm-chips">
          <button type="button" class="gm-btn gm-rt" data-rail="layers" aria-pressed="false">☰ LAYERS</button>
          <button type="button" class="gm-chip" id="gm-kp" title="NOAA SWPC planetary K-index">Kp —</button>
          <span class="gm-chip gm-utc" id="gm-utc">--:--:-- UTC</span>
        </div>
        <div class="gm-modes" role="tablist" aria-label="Map mode">
          <button type="button" role="tab" data-mode="2d" class="on" aria-selected="true">2D TACTICAL</button>
          <button type="button" role="tab" data-mode="3d" aria-selected="false">3D GLOBE</button>
          <button type="button" role="tab" data-mode="orbit" aria-selected="false">ORBITAL</button>
          <button type="button" role="tab" data-mode="sat" aria-selected="false" title="Satellite imagery, 3D terrain and 3D city (MapLibre GL)">SATELLITE</button>
        </div>
        <div class="gm-actions">
          <button type="button" class="gm-btn" id="gm-me" title="Fly to your exact location in any view (asks the browser for location; falls back to this dashboard's city from its IP)">📍 MY LOCATION</button>
          <button type="button" class="gm-btn" id="gm-near" title="Focus on your location (${NEAR_KM} km ring)">◎ NEAR ME</button>
          <button type="button" class="gm-btn" id="gm-places" title="Saved places: jump to, save, rename or delete a map view">★ PLACES</button>
          <button type="button" class="gm-btn" id="gm-reset" title="Reset view" aria-label="Reset view">⟲</button>
          <button type="button" class="gm-btn on" id="gm-hud" title="Show or hide the panels on the map" aria-pressed="true">HUD</button>
          <button type="button" class="gm-btn" id="gm-full" title="Full screen" aria-label="Full screen">⤢</button>
          <button type="button" class="gm-btn gm-rt" data-rail="events" aria-pressed="false">⚡ EVENTS</button>
        </div>
      </div>
      <aside class="gm-rail gm-rail-l" id="gm-rail-l" aria-label="Map layers"><div class="gm-rail-h"><b>LAYERS</b><span id="gm-lyr-n"></span></div><div class="gm-layers" id="gm-layers"></div></aside>
      <aside class="gm-rail gm-rail-r" id="gm-events" aria-label="Live events"><div class="gm-rail-h"><b>LIVE EVENTS</b><button type="button" class="gm-btn gm-tour" id="gm-tour" title="Fly through the strongest live events (touch the globe to stop)">▶ LIVE TOUR</button></div><div class="gm-evs" id="gm-evs"></div></aside>
      <div class="gm-ctl" id="gm-ctl" role="toolbar" aria-label="Map controls">
        <button type="button" class="gm-btn" data-mc="in" title="Zoom in" aria-label="Zoom in">+</button>
        <button type="button" class="gm-btn" data-mc="out" title="Zoom out" aria-label="Zoom out">−</button>
        <button type="button" class="gm-btn gm-3" data-mc="tilt" aria-pressed="false" title="Lean the view towards the horizon">TILT</button>
        <button type="button" class="gm-btn gm-3" data-mc="spin" aria-pressed="false" title="Let the planet turn slowly">SPIN</button>
      </div>
      <div class="gm-time">
        <button type="button" class="gm-btn" id="gm-play" title="Replay the last 24 h" aria-label="Replay the last 24 hours">▶</button>
        <div class="gm-scrub"><canvas id="gm-hist" aria-hidden="true"></canvas>
          <input type="range" id="gm-range" min="-1440" max="0" step="5" value="0" aria-label="Time: last 24 hours"></div>
        <button type="button" class="gm-btn gm-live on" id="gm-now">LIVE</button>
        <span class="gm-tlabel" id="gm-tlabel">last 24 h</span>
      </div>
      <div class="gm-tip" id="gm-tip" hidden></div>
      <div class="gm-card" id="gm-card" hidden></div>
      <div class="gm-msg" id="gm-msg" role="status">loading world geometry…</div>
      <div class="gm-foot" id="gm-foot"></div>
    </div>
    <div class="gm-ticker" id="gm-ticker" aria-label="Latest events"><div class="gm-ticker-track" id="gm-track"><span class="gm-tick-empty">waiting for first fetch…</span></div></div>
  </div>`;
  mount.classList.add("gm-panel");
  const root = $("#gm-root"), stage = $("#gm-stage"), cv = $("#gm-cv"), ctx = cv.getContext("2d"), globeEl = $("#gm-globe");
  const tip = $("#gm-tip"), card = $("#gm-card"), msg = $("#gm-msg");
  // the bar breaks into two or three lines on narrow screens: what hangs below it starts where it really ends
  const bar = mount.querySelector(".gm-bar");
  new ResizeObserver(() => { if (bar.offsetHeight) stage.style.setProperty("--gm-bar", bar.offsetTop + bar.offsetHeight + "px"); }).observe(bar);
  // one view fades into the next; the old one stays until the new one has something to show
  function reveal(el) {
    for (const v of [cv, globeEl, $("#gm-satv")]) {
      clearTimeout(v._t);
      if (v === el) { v.hidden = false; void v.offsetWidth; v.classList.add("in"); }
      else { v.classList.remove("in"); if (!v.hidden) v._t = setTimeout(() => { v.hidden = true; }, reduced ? 0 : 480); }
    }
  }
  // a page scroll that runs over the map keeps scrolling the page; a wheel turn that starts on the map zooms it
  let pageWheel = -1e9;
  const isFull = () => document.fullscreenElement === mount || mount.classList.contains("gm-fs");
  window.addEventListener("wheel", e => { if (!stage.contains(e.target)) pageWheel = performance.now(); }, { passive: true, capture: true });
  function wheelOk() { const t = performance.now(); if (isFull() || t - pageWheel > 260) return true; pageWheel = t; return false; }
  // panels on the map: HUD hides them all, narrow screens open one at a time
  const small = matchMedia("(max-width: 1100px)");
  function rails() {
    const on = store("hud") !== false; root.classList.toggle("no-hud", !on);
    const b = $("#gm-hud"); b.classList.toggle("on", on); b.setAttribute("aria-pressed", on);
  }
  $("#gm-hud").addEventListener("click", () => { store("hud", store("hud") === false); rails(); scheduleResize(); });
  $(".gm-bar").addEventListener("click", e => {
    const b = e.target.closest("[data-rail]"); if (!b) return; const k = b.dataset.rail, open = root.dataset.rail === k ? "" : k; root.dataset.rail = open;
    mount.querySelectorAll("[data-rail]").forEach(x => { if (x === root) return; const on = x.dataset.rail === open; x.classList.toggle("on", on); x.setAttribute("aria-pressed", on); });
  });
  rails();

  // ───────── layer panel
  function renderLayers() {
    const L = (S.data && S.data.layers) || {};
    $("#gm-layers").innerHTML = LAYERS.map(([k, label]) => {
      const info = L[k];
      let st = info ? info.status : (LOCAL_LAYERS[k] ? "ok" : "pending");
      let count = info ? (info.count || !/^(unavailable|pending|limited)$/.test(info.status) ? info.count : info.status === "pending" ? "" : "—") : "";     // v10.1: no answer is not a 0
      let sub = info ? srcLine(info, k) : (k === "daynight" ? "solar position · local" : "");
      if (k === "clouds") { st = S.cloudAt ? "ok" : S.cloudErr ? "unavailable" : "pending"; sub = "EUMETSAT · " + (S.cloudAt ? ago(S.cloudAt) : S.cloudErr ? "unavailable" : "loading…"); }
      if (k === "fleet") {
        const f = S.fleet;
        st = f ? "ok" : "pending";
        count = f ? f.nodes.length : "";
        sub = f ? `${f.online} online · ${esc(f.city || "site")} (IP geo)` : "/api/fleet";
      }
      if (k === "flights" && !S.on.flights) sub = "off · no OpenSky calls";
      return `<button type="button" class="gm-lyr ${S.on[k] ? "on" : ""} st-${st} ${S.hl === k ? "hl" : ""}" data-l="${k}" aria-pressed="${S.on[k]}"
        title="${esc(info ? info.sources.join(", ") + " · " + st + (info.fetched_at ? " · fetched " + utc(info.fetched_at) : "") : (LOCAL_LAYERS[k] || ""))}">
        <i style="--c:${LAYER_COLOR[k]}"></i><span class="gm-ln">${label}</span><b>${typeof count === "number" ? count.toLocaleString() : count}</b>
        <span class="gm-st" aria-label="${st}"></span><small>${sub}</small></button>`;
    }).join("");
    $("#gm-lyr-n").textContent = `${LAYERS.filter(([k]) => S.on[k]).length} of ${LAYERS.length} on`;
  }
  function srcLine(info, k) {
    const names = { usgs: "USGS", gdacs: "GDACS", eonet: "NASA EONET", gvp: "Smithsonian GVP", nws: "NWS", sachet: "NDMA SACHET",
      ioda: "IODA", swpc: "NOAA SWPC", ovation: "OVATION", opensky: "OpenSky", celestrak: "CelesTrak" };
    const prov = k => { const m = ((S.data && S.data.sources) || []).find(x => x.key === k); return m && m.meta && m.meta.provider; };
    const s = info.sources.map(k => (k === "celestrak" && /AMSAT/.test(prov(k) || "") ? "AMSAT (CelesTrak down)" : names[k] || k)).join(" + ");
    if (info.status === "pending") return s + (S.on[k] ? " · fetching…" : " · loads when you switch it on");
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
    if (k === "clouds") loadClouds();
    renderLayers(); renderEvents(); invalidate(true); syncViews();
  });

  // ───────── live events: the strongest and newest first, never more than five of a kind
  let evRows = [];
  function topEvents(max, each) {
    const n = {}, now = nowS();
    return items().map(i => ({ i, w: i.severity * 10 + (i.layer === "quakes" ? Math.max(0, (i.mag || 0) - 4) * 9 : 0) + (S.fresh.has(i.id) ? 12 : 0) - Math.min(28, i.time ? Math.abs(now - i.time) / 7200 : 14) }))
      .sort((a, b) => b.w - a.w).filter(({ i }) => (n[i.layer] = (n[i.layer] || 0) + 1) <= each).slice(0, max).map(x => x.i);
  }
  function renderEvents() {
    evRows = topEvents(30, 6);
    $("#gm-evs").innerHTML = evRows.map((i, n) => `<button type="button" class="gm-ev${S.selected && S.selected.it === i ? " on" : ""}" data-n="${n}" style="--c:${i.layer === "outages" ? LAYER_COLOR.outages : SEV[i.severity]}" title="${esc(i.title)}">
      <b>${S.fresh.has(i.id) ? "<em>NEW</em> " : ""}${esc(i.title)}</b><small>${esc(layerName(i.layer))}${i.time ? " · " + ago(i.time) : ""}${S.op ? " · " + Math.round(km(S.op.lat, S.op.lon, i.lat, i.lon)).toLocaleString() + " km" : ""}</small></button>`).join("")
      || `<p class="gm-ev-none">${!S.data ? "waiting for the first feeds…" : LAYERS.some(([k]) => S.on[k] && ((S.data.layers || {})[k] || {}).status === "ok") ? "No events in the layers that are switched on." : "Unknown: none of the feeds that are switched on gives an answer."}</p>`;
  }
  $("#gm-evs").addEventListener("click", e => { const b = e.target.closest(".gm-ev"), i = b && evRows[+b.dataset.n]; if (i) { stopTour(); api.focus({ id: i.id, lat: i.lat, lon: i.lon, layer: i.layer }); } });

  // ───────── data
  function items() {
    const all = (S.data && S.data.items) || [];
    const T = S.replay == null ? null : nowS() + S.replay * 60;
    return all.filter(i => S.on[i.layer] && (T == null || !i.time || i.time <= T));
  }
  async function pollSummary() {
    if (document.hidden && S.data) return;
    try {
      const d = await getJSON("/api/globalmap"); if (typeof d3 === "undefined") await loadScript(CDN.d3).catch(() => 0);      // the warning areas below are turned with it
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
      renderLayers(); renderKp(); renderTicker(); renderHist(); renderBadge(); renderEvents(); invalidate(true);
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
      try { if (typeof userFix !== "undefined" && userFix) { lat = userLat; lon = userLon; how = "your GPS position"; } } catch (e) { /* not exposed */ }
    }
    if (lat == null && g && g.lat != null) { lat = g.lat; lon = g.lon; how = placeFrom(g.source); }
    if (lat == null) return;
    if (!S.op || S.op.lat !== lat || S.op.lon !== lon || S.op.how !== how) {
      S.op = { lat, lon, how, pinned, p: proj ? proj([lon, lat]) : null };
      renderEvents(); invalidate(true); syncViews();
    }
  }

  // ───────── space weather chip
  function renderKp() {
    const sp = S.data && S.data.space, chip = $("#gm-kp");
    const st = S.data && S.data.layers.space;
    if (!sp || sp.kp == null) { chip.textContent = st && st.status === "unavailable" ? "Kp · SWPC unavailable" : "Kp —"; chip.className = "gm-chip"; return; }
    const g = sp.scales && sp.scales.G != null && !sp.kp_label.toUpperCase().startsWith("G" + sp.scales.G) ? ` · G${sp.scales.G}` : "";      // not "G1 STORM · G1"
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
    refProj = d3.geoNaturalEarth1().scale(REF_SCALE).translate([0, 0]).precision(0.3);
    refPath = d3.geoPath(refProj);                             // before anything else is awaited: a frame may be drawn meanwhile
    if (typeof topojson === "undefined") await loadScript(CDN.topo);
    GEO.sphere = P2({ type: "Sphere" }); GEO.grat = P2(d3.geoGraticule10());
    const [l, ind] = await Promise.all([getJSON(CDN.land), getJSON(CDN.india).catch(() => null)]);
    india = ind;
    const lf = topojson.feature(l, l.objects.land);
    GEO.flat = { type: "MultiPolygon", coordinates: (lf.features || [lf]).flatMap(f => f.geometry.type === "MultiPolygon" ? f.geometry.coordinates : [f.geometry.coordinates]) };
    GEO.land = P2(lf); GEO.india = P2(india);
    msg.textContent = "";
    setTimeout(hiRes, 1500);             // sharper 1:50m coast + borders once the page is idle
  }
  async function hiRes() {
    try {
      const [w, l] = await Promise.all([getJSON(CDN.countries), getJSON(CDN.land50)]);
      const feats = topojson.feature(w, w.objects.countries).features;
      S.countryFeat = new Map(feats.map(f => [String(f.id), f]));
      if (!india) { india = feats.find(f => String(f.id) === "356"); GEO.india = P2(india); }
      const land = new Path2D(), bp = new Path2D(), lf = topojson.feature(l, l.objects.land), parts = (lf.features || [lf]).flatMap(f => f.geometry.type === "MultiPolygon" ? f.geometry.coordinates.map(c => ({ type: "Polygon", coordinates: c })) : [f.geometry]);
      let t = performance.now(); const rest = async () => { if (performance.now() - t > 8) { await new Promise(r => setTimeout(r, 10)); t = performance.now(); } };      // never holds the page
      for (const g of parts) { const d = refPath(g); if (d) land.addPath(new Path2D(d)); await rest(); }
      for (const f of feats) { if (String(f.id) === "356") continue; const d = refPath(f); if (d) bp.addPath(new Path2D(d)); await rest(); }
      GEO.land = land; GEO.borders = bp; GEO.lines = feats.filter(f => String(f.id) !== "356").map(f => f.geometry);
      landBmp = null; invalidate(true); if (P) P.borders(GEO.lines, india && india.geometry);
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
    if (P && isGlobe()) P.size();
    DPR = Math.min(2, window.devicePixelRatio || 1);
    const side = Math.max(8, $("#gm-rail-l").offsetWidth && !small.matches ? $("#gm-rail-l").offsetWidth + 22 : 8);      // the whole world fits between the two panels
    if (cw === W && ch === H && cv.width === Math.round(W * DPR) && side === S.side && (proj || !refPath)) return;      // measured before the map library was there: the size is known but nothing is drawn yet
    W = cw; H = ch; S.side = side;
    cv.width = Math.round(W * DPR); cv.height = Math.round(H * DPR);
    if (!refPath) return;
    const band = { type: "MultiPoint", coordinates: [] };
    for (let lon = -180; lon <= 180; lon += 5) band.coordinates.push([lon, -58], [lon, 0], [lon, 78]);      // the equator is the widest line: both edges stay in view
    proj = d3.geoNaturalEarth1().fitExtent([[side, 48], [W - side, H - 58]], band);
    gpath = d3.geoPath(proj);
    if (!zoomer) {
      zoomer = d3.zoom().scaleExtent([1, 24]).on("zoom", e => { T = e.transform; hideTip(); invalidate(); scheduleCrisp(); })
        .filter(e => (!e.ctrlKey || e.type === "wheel") && !e.button && (e.type !== "wheel" || ((T.k > 1.001 || e.deltaY < 0) && wheelOk()))
          && !(e.type === "touchstart" && e.touches.length === 1 && T.k < 1.02 && !isFull()));      // one finger on the whole world scrolls the page
      d3.select(cv).call(zoomer).on("dblclick.zoom", null);
    }
    zoomer.translateExtent([[-W * 0.1, -H * 0.1], [W * 1.1, H * 1.1]]).extent([[0, 0], [W, H]]);
    reproject(); landBmp = null; S.gen++; invalidate(true);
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
      let k = withRef(c); const near = T.k > 7 ? Math.max(0, 1 - (T.k - 7) / 7) : 1;           // the relief picture ends where it would get coarse
      c.fillStyle = "#041322"; c.fill(GEO.sphere);
      if (GEO.land) { c.fillStyle = "#0f2d44"; c.fill(GEO.land); if (GEO.india) c.fill(GEO.india); }
      if (PIC.relief && near) { c.save(); c.clip(GEO.sphere); c.globalAlpha = near; drape(c, PIC.relief); c.restore(); k = withRef(c); }
      c.lineWidth = 0.5 / k; c.strokeStyle = "rgba(0,217,255,0.09)"; c.stroke(GEO.grat);
      if (GEO.land) {
        if (GEO.borders) { c.lineWidth = 0.5 / k; c.strokeStyle = "rgba(120,200,240,0.34)"; c.stroke(GEO.borders); }
        if (GEO.india) {        // official boundary, drawn opaque over any neighbouring line
          c.save(); c.clip(GEO.india); if (PIC.relief && near) { c.globalAlpha = near; drape(c, PIC.relief); withRef(c); } else { c.fillStyle = "#0f2d44"; c.fill(GEO.india); } c.restore(); withRef(c);
          c.lineWidth = 1 / k; c.strokeStyle = "rgba(0,217,255,0.75)"; c.stroke(GEO.india);
        }
        c.lineWidth = 2.6 / k; c.strokeStyle = "rgba(0,217,255,0.13)"; c.stroke(GEO.land);
        c.lineWidth = 0.75 / k; c.strokeStyle = "rgba(90,225,255,0.62)"; c.stroke(GEO.land);
      }
      c.lineWidth = 5 / k; c.strokeStyle = "rgba(0,217,255,0.10)"; c.stroke(GEO.sphere); c.lineWidth = 1 / k; c.strokeStyle = "rgba(0,217,255,0.45)"; c.stroke(GEO.sphere);
    }
    landBmp = b; landT = { k: T.k, x: T.x, y: T.y };
  }

  // Pictures under the tactical map: NASA relief, NASA city lights and EUMETSAT's newest cloud picture, toned once
  // to the dashboard's colours. In this projection every line of latitude is straight, so a flat picture is laid in row by row.
  const PIC = {}; let picJob = null;
  function drape(c, img) {
    const x0 = proj([0, 0])[0], st = 2, w = cv.width, h = cv.height; c.setTransform(1, 0, 0, 1, 0, 0); c.imageSmoothingEnabled = true;
    for (let y = 0; y < h; y += st) {
      const a = proj.invert([x0, (y / DPR - T.y) / T.k]), b = proj.invert([x0, ((y + st) / DPR - T.y) / T.k]); if (!a || !b || Math.abs(a[1]) > 90 || Math.abs(b[1]) > 90 || b[1] >= a[1]) continue;
      const half = proj([179.999, (a[1] + b[1]) / 2])[0] - x0, X = DPR * (T.x + T.k * (x0 - half)), full = 2 * DPR * T.k * half, from = Math.max(0, -X / full), to = Math.min(1, (w - X) / full); if (to <= from) continue;
      c.drawImage(img, from * img.width, (90 - a[1]) / 180 * img.height, (to - from) * img.width, Math.max(.5, (a[1] - b[1]) / 180 * img.height), X + from * full, y, (to - from) * full, st);
    }
  }
  async function tone(bmps, w, h, fn) {                        // fn(r, g, b, out, at) for every pixel, in short pieces
    const c = document.createElement("canvas"); c.width = w; c.height = h; const x = c.getContext("2d", { willReadFrequently: true }); bmps.forEach(b => { x.drawImage(b.img, b.x, b.y); if (b.img.close) b.img.close(); });
    for (let y = 0; y < h; y += 64) { const d = x.getImageData(0, y, w, Math.min(64, h - y)), p = d.data; for (let i = 0; i < p.length; i += 4) fn(p[i], p[i + 1], p[i + 2], p, i); x.putImageData(d, 0, y); await new Promise(r => setTimeout(r, 4)); }
    const o = document.createElement("canvas"); o.width = w; o.height = h; o.getContext("2d").drawImage(c, 0, 0); return o;       // a plain canvas stays on the graphics card
  }
  const worldTiles = url => Promise.all([0, 1, 2].flatMap(r => [0, 1, 2, 3, 4].map(async c => ({ img: await createImageBitmap(await Planet.picture(url(2, r, c))), x: c * 512, y: r * 512 }))));
  function loadPics() {                                         // the first time the 2D map is really seen
    if (picJob || !window.Planet || S.mode !== "2d" || !S.visible) return;
    picJob = (async () => {
      PIC.relief = await tone(await worldTiles(Planet.day), 2560, 1280, (r, g, b, p, i) => {
        const l = (r * .3 + g * .59 + b * .11) / 255, sea = Math.min(1, Math.max(0, (b - r - 8) / 40)), v = Math.min(.62, Math.pow(l, .85));
        p[i] = (10 + 84 * v) * (1 - sea) + (3 + 10 * l) * sea; p[i + 1] = (32 + 138 * v) * (1 - sea) + (15 + 62 * l) * sea; p[i + 2] = (50 + 150 * v) * (1 - sea) + (30 + 92 * l) * sea; });
      landBmp = null; invalidate(true);
      PIC.lights = await tone(await worldTiles(Planet.night), 2560, 1280, (r, g, b, p, i) => { p[i] = 255; p[i + 1] = 198; p[i + 2] = 122; p[i + 3] = 255 * Math.pow(Math.max(0, r / 255 - .16) / .84, .75); });
      S.gen++; invalidate(true);
    })().catch(() => { picJob = null; });
  }
  async function loadClouds(force) {
    if (!window.Planet || !(S.on.clouds || (S.mode === "sat" && satMode === "live"))) return;
    try {
      const c = await Planet.clouds(force); S.cloudErr = ""; if (!force) setTimeout(() => loadClouds(true), 400);
      if (c.time !== S.cloudAt) { S.cloudAt = c.time; PIC.clouds = null; }
      if ((S.mode === "2d" || (S.mode === "sat" && (satMode === "earth" || satMode === "live"))) && S.visible && !PIC.clouds) {
        const b = await createImageBitmap(c.blob); PIC.clouds = await tone([{ img: b, x: 0, y: 0 }], b.width, b.height, (r, g, bl, p, i) => { const k = Math.min(1, Math.max(0, (r / 255 - .33) / .45)); p[i] = 226; p[i + 1] = 241; p[i + 2] = 255; p[i + 3] = 240 * k * k * (3 - 2 * k); });
        S.gen++; invalidate(true); satClouds();
      }
    } catch (e) { S.cloudErr = String(e.message || e); }
    renderLayers();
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
  function nightShape(t, r) {
    const [lon, lat] = subsolar(t);
    return d3.geoCircle().center([lon + 180, -lat]).radius(r || 90).precision(3)();
  }

  function prepAurora() {
    const a = S.data && S.data.aurora;
    S.aur = null;
    if (!a || !proj) return;
    if (!a._pic) {                                              // the forecast's one-degree grid as a small picture, so it glows instead of showing squares
      const c = a._pic = document.createElement("canvas"), x = c.getContext("2d"), d = x.createImageData(c.width = 360, c.height = 181), n = d.data;
      for (const [lo, la, pr] of a.cells) { const i = 4 * ((90 - Math.round(la)) * 360 + (Math.round(lo) + 180) % 360); n[i] = 40; n[i + 1] = 255; n[i + 2] = 150; n[i + 3] = Math.min(118, Math.pow(pr / 100, 1.15) * 190); }
      x.putImageData(d, 0, 0); const big = document.createElement("canvas"); big.width = 1440; big.height = 724; const y = big.getContext("2d"); y.imageSmoothingQuality = "high"; y.drawImage(c, 0, 0, 1440, 724); a._pic = big;
    }
    S.aur = { pic: a._pic, north: a.north, south: a.south };
  }

  function buildOverlay(t) {
    const key = [S.gen, W, H, Math.floor(t / 60), S.on.daynight, S.on.space, S.on.wxalerts, S.on.outages, S.on.clouds,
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
    const see = T.k > 7 ? Math.max(0, 1 - (T.k - 7) / 7) : 1;
    if (S.on.clouds && PIC.clouds && see && S.replay == null) { c.save(); c.clip(GEO.sphere); c.globalAlpha = .56 * see; drape(c, PIC.clouds); c.restore(); withRef(c); }
    if (S.on.daynight) {
      c.globalAlpha = 1;                                        // dusk in four steps: sun at 0, 4, 8 and 12 degrees below the horizon
      for (const r of [90, 86, 82, 78]) { c.fillStyle = "rgba(0,3,12,0.17)"; c.fill(P2(nightShape(t, r))); }
      if (PIC.lights) { c.save(); c.clip(P2(nightShape(t, 85))); c.globalCompositeOperation = "lighter"; c.globalAlpha = .95; drape(c, PIC.lights); c.restore(); withRef(c); }
      c.lineWidth = 1 / k; c.strokeStyle = "rgba(255,190,90,0.30)"; c.stroke(P2(nightShape(t)));
    }
    if (S.on.space && S.aur) {
      c.save(); c.clip(GEO.sphere); c.globalAlpha = dim("space"); drape(c, S.aur.pic); c.restore(); withRef(c); c.globalAlpha = dim("space");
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
    if (!force) syncPlanetFlights();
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
    syncPlanetSats(force);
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
      hex(x, y, 6, S.accent);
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
    }
    const iss = S.on.satellites && S.satPos.find(q => q.iss), names = here().filter(h => h.p).map(h => ({ x: X(h.p), y: Y(h.p), text: h.text, col: S.accent }));
    if (iss && iss.p) names.push({ x: X(iss.p), y: Y(iss.p), text: "ISS", col: "#ffffff" });
    tags(ctx, names.concat(topNow().filter(i => i._p).map(i => ({ x: X(i._p), y: Y(i._p), text: i.title, col: itemCol(i) }))));
    // selection
    const sel = S.selected && selPos();
    if (sel) { ring(X(sel), Y(sel), 11 + (reduced ? 0 : 3 * Math.sin((ts || 0) / 200)), "#fff", 1.5); leader(ctx, X(sel), Y(sel)); }
    frameMs = performance.now() - t0;
    S.frameMs = frameMs;
  }
  // YOU and the fleet: one tag when they are at the same place
  function here() {
    const f = S.on.fleet && S.fleet, fl = f ? `FLEET ${f.online}/${f.nodes.length}` : "", same = f && S.op && km(f.lat, f.lon, S.op.lat, S.op.lon) < 60, out = [];
    if (S.op) out.push({ lat: S.op.lat, lon: S.op.lon, p: S.op.p, text: same ? "YOU · " + fl : "YOU" }); if (f && !same) out.push({ lat: f.lat, lon: f.lon, p: f.p, text: fl });
    return out;
  }
  // name tags with a short lead line; a tag that would cover another one, or a panel, is left out
  function tags(c, list) {
    const side = S.side > 20 ? S.side - 6 : 4, box = [], low = H - 52 - (S.mode === "sat" ? 90 : 0); c.font = "600 11px Rajdhani, 'Segoe UI', sans-serif"; c.textBaseline = "middle";
    for (const t of list) {
      const text = t.text.length > 34 ? t.text.slice(0, 33) + "…" : t.text, w = c.measureText(text).width + 12, right = t.x < W * .62; let ok = null;
      for (const [dx, dy] of right ? [[16, -18], [16, 18], [-16 - w, -18]] : [[-16 - w, -18], [-16 - w, 18], [16, -18]]) {
        const b = [t.x + dx, t.y + dy - 9, t.x + dx + w, t.y + dy + 9]; if (b[0] < side || b[2] > W - side || b[1] < 46 || b[3] > low || box.some(o => b[0] < o[2] + 4 && b[2] > o[0] - 4 && b[1] < o[3] + 3 && b[3] > o[1] - 3)) continue; ok = [b, dx > 0, dy]; break;
      }
      if (!ok) continue; const [b, r, dy] = ok; box.push(b); const ex = r ? b[0] : b[2];
      c.strokeStyle = t.col; c.globalAlpha = .75; c.lineWidth = 1; c.beginPath(); c.moveTo(t.x + (r ? 5 : -5), t.y + Math.sign(dy) * 5); c.lineTo(ex, t.y + dy); c.stroke();
      c.globalAlpha = .82; c.fillStyle = "rgba(2,10,20,.82)"; c.fillRect(b[0], b[1], w, 18); c.globalAlpha = 1; c.fillStyle = t.col; c.fillRect(r ? b[0] : b[2] - 2, b[1], 2, 18); c.fillStyle = "#eaf8ff"; c.fillText(text, b[0] + 6, t.y + dy + 1);
    }
    c.textBaseline = "alphabetic"; c.globalAlpha = 1;
  }
  function leader(c, x, y) {                                    // from the chosen event to its card
    if (card.hidden || small.matches || !S.cardAt) return; const [cx, cy] = S.cardAt; if (cx < x + 24) return;
    c.strokeStyle = S.accent; c.globalAlpha = .7; c.lineWidth = 1; c.beginPath(); c.moveTo(x + 13, y); c.lineTo(Math.max(x + 20, cx - 26), y); c.lineTo(cx - 8, cy); c.lineTo(cx, cy); c.stroke(); c.fillStyle = S.accent; c.beginPath(); c.arc(cx, cy, 2.4, 0, 6.283); c.fill(); c.globalAlpha = 1;
  }
  let gctxPath = null;
  function gpathCtx() { if (!gctxPath) gctxPath = d3.geoPath(proj, ctx); else gctxPath.projection(proj); return gctxPath; }
  function ring(x, y, r, col, w, a) { ctx.save(); ctx.globalAlpha *= (a == null ? 1 : a); ctx.strokeStyle = col; ctx.lineWidth = w; ctx.beginPath(); ctx.arc(x, y, r, 0, 6.283); ctx.stroke(); ctx.restore(); }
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
    if (o.kind === "fleet") return { title: `BUCS fleet · ${many(S.fleet.nodes.length, "node")}`, sub: `${S.fleet.online} online · ${S.fleet.city}`, col: S.accent };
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
        <dl>${row("FROM", esc(S.op.how))}${row(`WITHIN ${NEAR_KM} KM`, many(nearCount(), "event"))}</dl>
        <p class="gm-nosrc">SOURCE · ${S.op.pinned ? "TRAVEL MODE (the location you set on this PC)" : "this browser / this machine"} (location; no web page)</p>`;
    }
    openCard(h); invalidate(); satSel(); planetSel(); if (o.kind === "item") renderEvents();
  }
  function srcKey(i) {
    const id = String(i.id || ""); const p = id.split(":")[0].replace("-zone", "");
    return p === "nws" ? "nws" : p;
  }
  function openCard(h) {
    card.innerHTML = `<button type="button" class="gm-x" aria-label="Close">✕</button>${h}`;
    card.hidden = false; card.scrollTop = 0; stage.style.setProperty("--card", card.offsetHeight + 8 + "px"); S.cardAt = [card.offsetLeft, card.offsetTop + Math.min(26, card.offsetHeight / 2)];
  }
  function closeCard() { const was = S.selected; card.hidden = true; stage.style.removeProperty("--card"); S.selected = null; invalidate(); satSel(); planetSel(); if (was && was.kind === "item") renderEvents(); }
  card.addEventListener("click", e => { if (e.target.closest(".gm-x")) closeCard(); });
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
    stopTour();
    if (S.mode === "sat") { satFly(lat, lon, satZ != null ? satZ : Math.min(17, Math.log2(Math.max(1, k)) + 2), ms); return; }
    if (S.mode !== "2d") { if (P) P.fly(S.mode === "orbit" ? { lat, lon, dist: P.fit(.31) } : { lat, lon, dist: Math.max(1.5, distOfZ(Math.log2(Math.max(1, k)) + 2, lat)), tilt: 24, bearing: 0 }, ms); return; }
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
    const btn = $("#gm-me"); if (btn) btn.classList.add("busy"); stopTour();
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
      lat = S.op.lat; lon = S.op.lon; how = S.op.pinned || /GPS/.test(S.op.how) ? S.op.how : `${S.op.how} · city-level (allow location for exact)`;
    }
    S.op = { lat, lon, how, acc, pinned: pos ? null : S.op && S.op.pinned, p: proj ? proj([lon, lat]) : null };
    invalidate(true); syncViews();
    const precise = (acc != null && acc < 3000) || !!S.op.pinned;
    if (S.mode === "sat") { satFly(lat, lon, precise ? 16.5 : 11); if (M && M._gmReady) setData("gm-dash", [pt(lon, lat)]); }
    else if (S.mode === "2d") zoomTo(lat, lon, precise ? 48 : 12);
    else if (P) landAt(lat, lon, precise ? 16.5 : 11);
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
  // fly to a named place (voice: "show Goa on the map"). v10.1: BUCS's own finder (/api/places/find, OpenStreetMap) knows states, older names and sights; a server
  // without it: the list of towns, as before
  async function findPlace(q) {
    const r = await fetch("/api/places/find?q=" + encodeURIComponent(q));
    if (r.status !== 404) {
      const p = await r.json(); if (!p.ok) { if (/no such/.test(p.error || "")) return null; throw new Error(p.error || "HTTP " + r.status); }
      const k = p.kind, big = /^(country|archipelago)$/.test(k), wide = /^(state|region|province|territory|state_district|island)$/.test(k), town = /^(city|town|municipality|county|district|borough)$/.test(k);
      return { name: p.short, full: p.name, country: p.country, lat: p.lat, lon: p.lon, big: big || wide, k: big ? 4 : wide ? 8 : town ? 14 : 22, z: big ? 5 : wide ? 6.8 : town ? 11 : /^(village|suburb|hamlet|city_district|neighbourhood|quarter)$/.test(k) ? 13 : 16, by: p.source };
    }
    const d = await (await fetch(`https://geocoding-api.open-meteo.com/v1/search?count=1&language=en&name=${encodeURIComponent(q)}`, { referrerPolicy: "no-referrer", credentials: "omit" })).json();
    const g = d && d.results && d.results[0]; if (!g) return null;
    const big = /^PCL|^ADM1/.test(g.feature_code || ""), many = (g.population || 0) > 1e6;
    return { name: g.name, full: [g.name, g.admin1, g.country].filter(Boolean).join(", "), country: g.country, lat: g.latitude, lon: g.longitude, big, k: big ? 4 : many ? 14 : 22, z: big ? 5 : many ? 10.5 : 12.5, by: "Open-Meteo" };
  }
  async function flyToPlace(q) {
    q = String(q || "").trim(); if (!q) return null; stopTour();
    msg.textContent = `finding ${q}…`;
    try {
      const g = await findPlace(q);
      if (!g) { msg.textContent = `couldn't find “${q}”`; return null; }
      if (S.mode === "sat") satFly(g.lat, g.lon, g.z);
      else if (S.mode === "2d") zoomTo(g.lat, g.lon, g.k);
      else if (P && g.big) P.fly({ lat: g.lat, lon: g.lon, dist: g.z > 6 ? 1.45 : 1.75, tilt: 0, bearing: 0 }); else if (P) landAt(g.lat, g.lon, g.z);
      msg.textContent = `◎ ${g.full} · place: ${g.by}`;
      setTimeout(() => { if (msg.textContent.startsWith("◎")) msg.textContent = ""; }, 7000);
      return { name: g.name, country: g.country, lat: g.lat, lon: g.lon };
    } catch (e) { msg.textContent = `place search failed (${e.message})`; return null; }
  }
  $("#gm-reset").addEventListener("click", () => {
    S.near = false; $("#gm-near").classList.remove("on"); closeCard(); stopTour();
    if (S.mode === "2d" && zoomer) d3.select(cv).transition().duration(reduced ? 0 : 700).call(zoomer.transform, d3.zoomIdentity);
    else if (S.mode === "sat") satReset();
    else if (P) goHome(homeView()).then(idleSpin);
  });
  // + and − for the 2D map and the planet
  $("#gm-ctl").addEventListener("click", e => {
    const b = e.target.closest("[data-mc]"); if (!b) return; const a = b.dataset.mc; stopTour();
    if (a === "in" || a === "out") { if (S.mode === "2d") { if (zoomer) d3.select(cv).transition().duration(reduced ? 0 : 260).call(zoomer.scaleBy, a === "in" ? 1.7 : 1 / 1.7); } else if (P) P.zoom(a === "in" ? .62 : 1.6); }
    else if (a === "tilt" && P) { P.fly({ tilt: P.view.tilt > 8 ? 0 : 48 }, 900); ctl(); }
    else if (a === "spin" && P) { store("spin", store("spin") === false); ctl(); if (store("spin") === false) P.spin(0); else P.spin(1.4); }
  });
  function ctl() { const set = (k, on) => { const b = $(`[data-mc="${k}"]`); b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); }; set("spin", store("spin") !== false); setTimeout(() => { if (P) set("tilt", P.view.tilt > 8); }, 950); }
  cv.addEventListener("keydown", e => {
    if (!zoomer) return; const k = { ArrowLeft: [60, 0], ArrowRight: [-60, 0], ArrowUp: [0, 60], ArrowDown: [0, -60] }[e.key], z = d3.select(cv);
    if (k) z.call(zoomer.translateBy, k[0] / T.k, k[1] / T.k); else if (e.key === "+" || e.key === "=") z.call(zoomer.scaleBy, 1.4); else if (e.key === "-") z.call(zoomer.scaleBy, 1 / 1.4); else return; e.preventDefault();
  });
  // ───────── saved places (GET/POST/DELETE /api/globalmap/places · operator bookmarks, server-side)
  let places = null, placesErr = "", placeEdit = null;
  // what is on screen now, the same way for all three engines: { lat, lon, z } with z like a web map's zoom
  const HALF = Math.tan(17 * Math.PI / 180);
  const distOfZ = (z, lat) => 1 + H / (2 * HALF) * 2 * Math.PI * Math.cos(lat * Math.PI / 180) / (512 * 2 ** z);
  const zOfDist = (d, lat) => Math.log2(H / (2 * HALF * (d - 1)) * 2 * Math.PI * Math.cos(lat * Math.PI / 180) / 512);
  function seenAt() {
    if (S.mode === "sat") { if (!M) return null; const c = M.getCenter(); return { lat: c.lat, lon: c.lng, z: M.getZoom() }; }
    if (S.mode !== "2d") { if (!P) return null; const v = P.view; return { lat: v.lat, lon: v.lon, z: zOfDist(v.dist, v.lat) }; }
    if (!proj || !proj.invert) return null;
    const q = proj.invert([(W / 2 - T.x) / T.k, (H / 2 - T.y) / T.k]);
    return q && isFinite(q[0]) && isFinite(q[1]) ? { lat: q[1], lon: q[0], z: Math.log2(T.k) + 2 } : null;
  }
  function viewNow() { const v = seenAt(); return v && { lat: v.lat, lon: v.lon, zoom: Math.max(1, Math.min(24, 2 ** (v.z - 2))) }; }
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
    $("#gm-now").classList.toggle("on", S.replay == null);
    $("#gm-tlabel").textContent = S.replay == null ? "last 24 h" : `${utc(nowS() + min * 60).slice(5)} · −${Math.floor(-min / 60)}h${String(-min % 60).padStart(2, "0")} · replay (no aircraft or clouds: no history)`;
    updateSats(); invalidate(true); syncViews(); if (!S.playing) renderEvents();
  }
  $("#gm-range").addEventListener("input", e => { stopPlay(); setReplay(+e.target.value); });
  $("#gm-now").addEventListener("click", () => { stopPlay(); setReplay(0); });
  let playT = 0;
  function stopPlay() { S.playing = false; clearInterval(playT); $("#gm-play").textContent = "▶"; renderEvents(); }
  $("#gm-play").addEventListener("click", () => {
    if (S.playing) return stopPlay();
    S.playing = true; $("#gm-play").textContent = "❚❚";
    let m = S.replay == null || S.replay > -30 ? -1440 : S.replay;
    setReplay(m);
    playT = setInterval(() => { m += 10; if (m >= 0) { stopPlay(); setReplay(0); } else setReplay(m); }, reduced ? 400 : 120);
  });

  // ───────── 3D GLOBE / ORBITAL (static/planet.js: the real Earth, drawn by the graphics card)
  let P = null, pInit = null, pTries = 0, dived = false, diving = false, geoDone = null, tour = null, idleAt = 0;
  const RGB = {}, rgb = h => RGB[h] || (RGB[h] = (n => [(n >> 16) / 255, (n >> 8 & 255) / 255, (n & 255) / 255])(parseInt(h.slice(1), 16)));
  const surf = i => i._v || (i._v = Planet.vec(i.lat, i.lon, 1.0015));
  const itemCol = i => (i.layer === "outages" ? LAYER_COLOR.outages : SEV[i.severity]);
  function initPlanet() {
    if (pInit) return pInit;
    pInit = (async () => {
      if (!window.Planet) throw new Error("planet.js did not load");
      await geoDone;
      const p = Planet.create(globeEl, { still: reduced, accent: S.accent, min: 1.42, max: 9, wheel: wheelOk });
      p.base(GEO.flat, india && india.geometry);
      p.on("draw", planetHud).on("view", planetView).on("stop", stopTour).on("lost", planetLost)
        .on("load", d => { S.planet = d; if (d.clouds && S.cloudAt !== d.clouds.time) { S.cloudAt = d.clouds.time; renderLayers(); } tickClock(); });
      let hov = 0; p.hud.addEventListener("pointermove", e => {
        if (hov || e.buttons) return; const r = p.hud.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
        hov = requestAnimationFrame(() => { hov = 0; const o = hitPlanet(x, y); p.hud.style.cursor = o ? "pointer" : "grab"; showTip(o, x, y); });
      });
      p.hud.addEventListener("pointerleave", hideTip);
      p.load();
      try { await p.ready; } catch (e) { p.destroy(); throw e; }
      P = p; if (GEO.lines) p.borders(GEO.lines, india && india.geometry);
    })();
    pInit.catch(() => { pInit = null; });
    return pInit;
  }
  function planetLost() {                                       // the graphics driver restarted: build it again, twice at most
    const was = isGlobe() ? S.mode : ""; try { if (P) P.destroy(); } catch (e) { /* gone */ } P = null; pInit = null; stopTour();
    if (was) { S.mode = "x"; setTimeout(() => setMode(pTries++ < 2 ? was : "2d"), 1200); }
  }
  const homeView = () => ({ lat: S.mode === "orbit" ? 26 : 16, lon: S.op ? S.op.lon : 20, dist: P.fit(S.mode === "orbit" ? .3 : .37), tilt: 0, bearing: 0 });
  function idleSpin(ok) { if (ok !== false && P && isGlobe() && !tour && store("spin") !== false && card.hidden) P.spin(1.4); }
  setInterval(() => { if (P && isGlobe() && S.visible && !tour && !P.flying && !P.spinning && P.view.tilt < 8 && performance.now() - idleAt > 40000) idleSpin(); }, 5000);
  function planetView(kind, v) {
    if (kind === "move") { hideTip(); idleAt = performance.now(); }
    else if (kind === "tap") { const o = hitPlanet(v.x, v.y); if (o) select(o); else closeCard(); }
    else if (kind === "dive") { if (S.mode === "orbit") setMode("3d"); else dive(); }
    else if (kind === "far" && S.mode === "3d") setMode("orbit");
  }
  // from space down into SATELLITE at the same place and size; zooming out again rises back to the planet
  async function dive() {
    if (diving || S.mode !== "3d") return; diving = true;
    try { if (!["earth", "sat", "hybrid"].includes(satMode)) applySatMode("earth", false); await setMode("sat"); dived = true; } finally { diving = false; }
  }
  async function landAt(lat, lon, z) {
    if (S.mode === "orbit") await setMode("3d");
    if (!P || !await P.fly({ lat, lon, dist: 1.5, tilt: 0, bearing: 0 })) return;
    await dive(); if (S.mode === "sat") satFly(lat, lon, z);
  }
  function hitPlanet(mx, my) {
    let best = null, bd = 1e9; const hit = (q, lim, o) => { const c = P.see(q), d = Math.hypot(c[0] - mx, c[1] - my); if (c[2] && d < lim && d < bd) { bd = d; best = o; } };
    if (S.op) hit(Planet.vec(S.op.lat, S.op.lon, 1.002), 9, { kind: "op" });
    for (const i of items()) hit(surf(i), 12, { kind: "item", it: i });
    if (best) return best;
    if (S.on.fleet && S.fleet) hit(Planet.vec(S.fleet.lat, S.fleet.lon, 1.002), 9, { kind: "fleet" });
    if (S.on.satellites) for (const q of S.satPos) if (q.at) hit(q.at, 9, { kind: "sat", id: q.s.id });
    if (!best && S.mode === "3d" && S.on.flights && S.fl && S.fl.v && S.replay == null) for (let n = 0; n < S.fl.n; n++) hit([S.fl.v[n * 9], S.fl.v[n * 9 + 1], S.fl.v[n * 9 + 2]], 6, { kind: "flight", n });
    return best;
  }
  // everything live, handed to the graphics card (only when it changed)
  function planetSync() {
    if (!P || !isGlobe()) return;
    P.set({ real: S.on.daynight ? 1 : 0, clouds: S.on.clouds && S.replay == null ? 1 : 0, aurora: S.on.space ? 1 : 0, grid: S.mode === "orbit" ? .09 : .05 });
    P.at(S.replay == null ? null : nowS() + S.replay * 60);
    const a = S.data && S.data.aurora; if (a && S.aurSent !== a) { S.aurSent = a; P.aurora(a.cells); }
    const pt = [], ring = [], beam = [], poly = []; let n = 0;
    for (const i of items()) {
      const v = surf(i), d = dim(i.layer) * (i.stale ? .55 : 1), c = rgb(itemCol(i)).map(x => x * d), mag = Math.max(0, (i.mag || 2.5) - 2.5), quake = i.layer === "quakes";
      pt.push(...v, ...c, i.layer === "outages" ? 4 : i.layer === "volcanoes" || i.type === "wildfire" ? 2 : i.layer === "disasters" ? 1 : i.layer === "wxalerts" ? 3 : 0, quake ? 12 + mag * 6 : 14 + i.severity * 2, 0);
      if (!reduced && (i.severity >= 4 || S.fresh.has(i.id))) ring.push(...v, ...c, 5, 58 + mag * 8, n * .37 % 1);
      const h = quake ? (mag > 1.4 ? .02 + mag * .034 : 0) : i.severity >= 3 ? .05 + (i.severity - 3) * .045 : 0;      // light beams: magnitude, or how severe it is
      if (h) beam.push(...v, ...v.map(x => x * (1 + h)), ...c, .9, ...c, 0, 2.6);
      if (i.poly && S.on.wxalerts) { const seg = i._seg || (i._seg = i.poly.flatMap(r => r.slice(1).map((q, k) => [...Planet.vec(r[k][1], r[k][0], 1.001), ...Planet.vec(q[1], q[0], 1.001)]))); for (const g of seg) poly.push(...g, ...c, .8, ...c, .8, 1.3); }
      n++;
    }
    if (S.on.fleet && S.fleet) pt.push(...Planet.vec(S.fleet.lat, S.fleet.lon, 1.002), ...rgb("#00d9ff"), 1, 20, 0);
    if (S.op) { const v = Planet.vec(S.op.lat, S.op.lon, 1.002); pt.push(...v, 1, 1, 1, 0, 13, 0, ...v, ...rgb("#00d9ff"), 4, 30, 0); if (!reduced) ring.push(...v, ...rgb("#00d9ff"), 5, 80, 0); }
    P.points("events", new Float32Array(pt)); P.points("rings", new Float32Array(ring)); P.lines("beams", new Float32Array(beam)); P.lines("areas", new Float32Array(poly));
    syncPlanetFlights(); syncPlanetSats(true); planetSel();
  }
  function planetSel() {
    if (!P || !isGlobe()) return; const o = S.selected; let v = null;
    if (o && o.kind === "item") v = surf(o.it); else if (o && o.kind === "op" && S.op) v = Planet.vec(S.op.lat, S.op.lon, 1.002); else if (o && o.kind === "fleet" && S.fleet) v = Planet.vec(S.fleet.lat, S.fleet.lon, 1.002);
    else if (o && o.kind === "flight" && S.fl) v = Planet.vec(S.fl.lat[o.n], S.fl.lon[o.n], 1.004); else if (o && o.kind === "sat") { const q = S.satPos.find(q => q.s.id === o.id); v = q && q.at; }
    S.selV = v || null; P.points("sel", v && !reduced ? new Float32Array([...v, 1, 1, 1, 5, 96, 0]) : null);
    const near = []; if (S.near && S.op) { const A = S.op.lat * Math.PI / 180, r = NEAR_KM / 6371, q = b => { const la = Math.asin(Math.sin(A) * Math.cos(r) + Math.cos(A) * Math.sin(r) * Math.cos(b)); return Planet.vec(la * 180 / Math.PI, S.op.lon + Math.atan2(Math.sin(b) * Math.sin(r) * Math.cos(A), Math.cos(r) - Math.sin(A) * Math.sin(la)) * 180 / Math.PI, 1.0015); };
      for (let k = 0; k < 96; k += 1) near.push(...q(k / 96 * 6.28319), ...q((k + .62) / 96 * 6.28319), 0, .85, 1, .9, 0, .85, 1, .9, 1.6); }
    P.lines("near", new Float32Array(near));
  }
  function syncPlanetFlights() {
    if (!P || !isGlobe()) return; const fl = S.fl;
    if (!S.on.flights || !fl || S.replay != null || S.mode !== "3d") { P.points("flights"); P.lines("flights"); return; }
    const p = fl.v = new Float32Array(fl.n * 9), s = new Float32Array(fl.n * 15), d = dim("flights"), c = rgb(LAYER_COLOR.flights).map(x => x * d * .85), R = Math.PI / 180;
    for (let n = 0; n < fl.n; n++) {
      const la = fl.lat[n], lo = fl.lon[n], r = S.flights.rows[n]; if (la !== la || lo !== lo) continue;
      const v = Planet.vec(la, lo, 1.002 + (r[5] || 0) / 6371000 * 2); p.set([v[0], v[1], v[2], c[0], c[1], c[2], 0, 5.2, 0], n * 9);
      if (r[7] == null) continue; const a = r[7] * R, w = Planet.vec(la - .75 * Math.cos(a), lo - .75 * Math.sin(a) / Math.max(.2, Math.cos(la * R)), 1.002 + (r[5] || 0) / 6371000 * 2);
      s.set([v[0], v[1], v[2], w[0], w[1], w[2], c[0], c[1], c[2], .55 * d, c[0], c[1], c[2], 0, 1.3], n * 15);
    }
    P.points("flights", p); P.lines("flights", s);
  }
  // satellites: the light trail is the path they really flew (space does not turn with the Earth, so trails are bent like orbits)
  let tails = null;
  function spaceAt(rec, date, turn) { const o = satellite.propagate(rec, date); if (!o || !o.position || typeof o.position !== "object") return null; const g = satellite.eciToGeodetic(o.position, turn); return isFinite(g.height) ? Planet.vec(satellite.degreesLat(g.latitude), satellite.degreesLong(g.longitude), 1 + g.height / 6371) : null; }
  function syncPlanetSats(force) {
    if (!P || !isGlobe()) return;
    if (!S.on.satellites || !S.satPos.length || typeof satellite === "undefined") { P.points("sats"); P.lines("sats"); P.lines("orbits"); return; }
    const orbit = S.mode === "orbit", date = satTime(), turn = satellite.gstime(date), d = dim("satellites"), c = rgb(LAYER_COLOR.satellites).map(x => x * d), pick = S.selected && S.selected.kind === "sat" ? S.selected.id : 0, p = [], seg = [];
    if (force || !tails || tails.orbit !== orbit || tails.pick !== pick || Math.abs(date - tails.date) > 20000) {
      tails = { orbit, pick, date, m: new Map() }; const n = S.playing ? 0 : orbit ? 7 : 3, step = orbit ? 150000 : 60000, path = [];
      for (const q of S.satPos) tails.m.set(q.s.id, Array.from({ length: n }, (_, k) => spaceAt(q.rec, new Date(+date - (k + 1) * step), turn)).filter(Boolean));
      if (orbit) for (const q of S.satPos) if (q.iss || q.s.id === pick) {                  // the whole orbit, once round
        const per = 1440 / (parseFloat(q.s.l2.slice(52, 63)) || 15) * 60000, col = q.iss && q.s.id !== pick ? [1, 1, 1] : rgb(LAYER_COLOR.satellites); let last = null;
        for (let k = 0; k <= 120; k++) { const v = spaceAt(q.rec, new Date(+date + (k / 120 - .5) * per), turn); if (v && last) path.push(...last, ...v, ...col, .55, ...col, .55, q.s.id === pick ? 2.2 : 1.5); last = v; }
      }
      if (!orbit) for (let k = 1; k < S.issTrack.length; k++) { const a = S.issTrack[k - 1], b = S.issTrack[k]; if (k % 3) path.push(...Planet.vec(a[1], a[0], 1.0025), ...Planet.vec(b[1], b[0], 1.0025), 1, 1, 1, a[3] < 0 ? .22 : .6, 1, 1, 1, a[3] < 0 ? .22 : .6, 1.3); }
      P.lines("orbits", new Float32Array(path));
    }
    for (const q of S.satPos) {
      const v = q.at = Planet.vec(q.lat, q.lon, 1 + q.alt / 6371), col = q.iss ? [1, 1, 1] : c, t = tails.m.get(q.s.id) || []; let prev = v;
      p.push(...v, ...col, q.iss ? 1 : 0, q.iss ? 22 : orbit ? 9 : 7, 0); if (q.iss) p.push(...v, .6, .85, 1, 6, 60, 0);
      t.forEach((w, k) => { seg.push(...prev, ...w, ...col, .62 * (1 - k / t.length), ...col, .62 * (1 - (k + 1) / t.length), q.iss ? 2.4 : 1.4); prev = w; });
    }
    P.points("sats", new Float32Array(p)); P.lines("sats", new Float32Array(seg)); if (pick) planetSel();
  }
  let topAt = 0, topList = [];
  function topNow() { const t = performance.now(); if (t - topAt > 1500) { topAt = t; topList = topEvents(12, 3).filter(i => i.severity >= 2); } return topList; }
  // drawn over the planet: compass ring or altitude shells, name tags, the line to the open card
  function planetHud(c, ts) {
    if (!P) return; const v = P.view, orbit = S.mode === "orbit", r = P.radius(), mid = P.see([0, 0, 0]), x = mid[0], y = mid[1], far = v.tilt < 6;
    c.strokeStyle = c.fillStyle = S.accent; c.lineWidth = 1; c.textAlign = "center"; c.textBaseline = "middle"; c.font = "9px 'Share Tech Mono', monospace";
    if (!orbit && far && r < H * .42) {
      const R = r + 13; c.globalAlpha = .2; c.beginPath(); c.arc(x, y, R, 0, 6.2832); c.stroke(); c.globalAlpha = .6; c.beginPath();
      for (let a = 0; a < 360; a += 5) { const q = (a - v.bearing - 90) * Math.PI / 180, l = a % 30 ? 3 : 7; c.moveTo(x + R * Math.cos(q), y + R * Math.sin(q)); c.lineTo(x + (R + l) * Math.cos(q), y + (R + l) * Math.sin(q)); } c.stroke();
      for (let a = 0; a < 360; a += 30) { const q = (a - v.bearing - 90) * Math.PI / 180; c.globalAlpha = a % 90 ? .55 : 1; c.fillText({ 0: "N", 90: "E", 180: "S", 270: "W" }[a] || String(a).padStart(3, "0"), x + (R + 16) * Math.cos(q), y + (R + 16) * Math.sin(q)); }
    }
    if (orbit && far) for (const [h, a] of [[500, .95], [1000, .72], [2000, .5]]) { const R = P.radius(h / 6371); if (R > H * .5) continue; c.globalAlpha = .34; c.setLineDash([2, 5]); c.beginPath(); c.arc(x, y, R, 0, 6.2832); c.stroke(); c.setLineDash([]); c.globalAlpha = .9; c.textAlign = "left"; c.fillText(h.toLocaleString() + " km up", x + R * Math.cos(a) + 8, y + R * Math.sin(a)); }
    c.textAlign = "left"; c.globalAlpha = 1; const list = [], add = (q, id, text, col) => { const s = P.see(q); if (s[2]) list.push({ id, x: s[0], y: s[1], text, col }); };
    const pick = S.selected && S.selected.kind === "sat" && S.satPos.find(q => q.s.id === S.selected.id); if (pick && pick.at) add(pick.at, "pick", `${pick.s.name} · ${Math.round(pick.alt)} km`, LAYER_COLOR.satellites);
    const iss = S.on.satellites && S.satPos.find(q => q.iss); if (iss && iss.at && iss !== pick) add(iss.at, "iss", `ISS · ${Math.round(iss.alt)} km`, "#ffffff");
    for (const h of here()) add(Planet.vec(h.lat, h.lon, 1.002), "you", h.text, S.accent);
    if (!orbit) for (const i of topNow()) add(surf(i), i.id, i.title, itemCol(i));
    tags(c, list);
    if (S.selV) {
      const q = P.see(S.selV); if (!q[2]) return; leader(c, q[0], q[1]); const t = reduced ? 0 : (ts || 0) / 2600;
      c.strokeStyle = "#ffffff"; c.globalAlpha = .95; c.lineWidth = 1.6;
      for (let n = 0; n < 4; n++) { c.beginPath(); c.arc(q[0], q[1], 17, t + n * 1.5708 + .32, t + n * 1.5708 + 1.25); c.stroke(); }
      c.strokeStyle = S.accent; c.lineWidth = 1; c.globalAlpha = .8; for (let n = 0; n < 4; n++) { const a = n * 1.5708, x = Math.cos(a), y = Math.sin(a); c.beginPath(); c.moveTo(q[0] + 22 * x, q[1] + 22 * y); c.lineTo(q[0] + 30 * x, q[1] + 30 * y); c.stroke(); }
      c.globalAlpha = 1;
    }
  }

  // ───────── LIVE TOUR: flies through the strongest live events, one after the other
  $("#gm-tour").addEventListener("click", () => (tour ? stopTour() : startTour()));
  function tourLabel() { const b = $("#gm-tour"); b.classList.toggle("on", !!tour); b.textContent = tour ? `■ STOP ${Math.max(1, tour.n + 1)}/${tour.stops.length}` : "▶ LIVE TOUR"; }
  async function startTour() {
    const stops = []; for (const i of topEvents(60, 14)) if (stops.length < 8 && stops.every(s => km(s.lat, s.lon, i.lat, i.lon) > 900)) stops.push(i);
    if (!stops.length) { msg.textContent = "no live events to visit yet"; setTimeout(() => { msg.textContent = ""; }, 3500); return false; }
    stopPlay(); if (S.replay != null) setReplay(0); closeCard();
    if (S.mode !== "3d") await setMode("3d"); if (S.mode !== "3d" || !P) return false;
    tour = { stops, n: -1, t: 0 }; nextStop(); return true;
  }
  async function nextStop() {
    const t = tour; if (!t) return; if (S.mode !== "3d" || !P) return stopTour();
    if (!S.visible) { t.t = setTimeout(nextStop, 1500); return; }                            // waits while the map is off the screen
    if (++t.n >= t.stops.length) { stopTour(); closeCard(); goHome(homeView()).then(idleSpin); return; }
    const i = t.stops[t.n]; tourLabel(); closeCard();
    await P.fly({ lat: Math.max(-72, Math.min(72, i.lat)), lon: i.lon, dist: 1.85, tilt: 36, bearing: t.n % 2 ? 18 : -18 }); if (tour !== t) return;
    select({ kind: "item", it: i }); if (!reduced) P.spin(1.1); t.t = setTimeout(nextStop, 6800);
  }
  function stopTour() { if (!tour) return; clearTimeout(tour.t); tour = null; tourLabel(); if (P && P.spinning) P.spin(0); }

  // on the way to the home view: another view opened meanwhile starts at its own home, not half way
  let homeNo = 0, homing = 0;
  function goHome(v, ms) { const n = homing = ++homeNo; return P.fly(v, ms).then(ok => { if (homing === n) homing = 0; return ok; }); }

  let turnNo = 0;
  async function setMode(m) {
    if (m === S.mode) return;
    const from = S.mode, at = seenAt(), me = ++turnNo, whole = !at || !!homing || (from === "2d" && T.k < 1.5), lean = from === "sat" && M ? M.getBearing() : 0;
    if (tour && m !== "3d") { stopTour(); closeCard(); }
    S.mode = m;
    if (["2d", "3d", "orbit", "sat"].includes(m)) store("mode", m);   // view pref: restored on reload
    mount.querySelectorAll(".gm-modes button").forEach(b => { const on = b.dataset.mode === m; b.classList.toggle("on", on); b.setAttribute("aria-selected", on); });
    root.dataset.mode = m; hideTip(); msg.textContent = "";
    if (m === "sat") { await openSat(whole ? null : { ...at, z: Math.max(1.7, at.z) }); setTimeout(() => { if (P && !isGlobe()) P.pause(); }, 520); return; }
    satVis(false); dived = false;
    if (m === "2d") {
      reveal(cv); setTimeout(() => { if (P && !isGlobe()) P.pause(); }, 520);
      if (!whole && zoomer && at.z > 2.6) zoomTo(at.lat, at.lon, Math.max(1, Math.min(24, 2 ** (at.z - 2))), 1);
      invalidate(true); kickLoop(); loadPics(); loadClouds(); return;
    }
    try {
      if (!P) msg.textContent = "starting the planet…";
      await initPlanet(); if (me !== turnNo) return;
      const orbit = m === "orbit", first = !S.globeSeen; S.globeSeen = true; msg.textContent = "";
      globeEl.hidden = false; P.size(); P.limits(orbit ? 1.9 : 1.42, orbit ? 14 : 9); const home = homeView();
      if (first && whole && !reduced) P.fly({ lat: 6, lon: home.lon + 80, dist: home.dist * 2.1, tilt: 0, bearing: 0 }, 0);
      else if (at && !whole && from !== "3d" && from !== "orbit") P.fly({ lat: at.lat, lon: at.lon, dist: Math.max(1.45, Math.min(9, distOfZ(at.z, at.lat))), tilt: 0, bearing: lean }, 0);
      planetSync(); ctl(); if (S.visible) P.play(); reveal(globeEl); tickClock();        // off the screen it waits: until v10.0 it drew 60 pictures a second far below the window
      const keep = !whole && !orbit && from !== "orbit" && at.z > 2.2, hop = from === "3d" || from === "orbit" ? { lat: at.lat, lon: at.lon, dist: home.dist, tilt: 0, bearing: 0 } : home;
      if (!keep) goHome(hop, first && whole ? 2600 : null).then(idleSpin);
      else if (from === "sat") P.go({ dist: Math.min(home.dist, P.view.dist * 1.25), bearing: 0 });
    } catch (e) {
      msg.textContent = "3D planet unavailable (" + (e.message || e) + "), staying in 2D";
      setTimeout(() => { msg.textContent = ""; }, 6000);
      S.mode = "x"; setMode("2d");
    }
  }
  mount.querySelector(".gm-modes").addEventListener("click", e => { const b = e.target.closest("button[data-mode]"); if (b) setMode(b.dataset.mode); });
  setInterval(() => { if (P && isGlobe() && S.visible) { updateSats(); tickClock(); } }, 1000);
  setInterval(() => { if (P && S.mode === "3d" && S.visible) updateFlights(); }, 10000);

  // ───────── SATELLITE view (MapLibre GL, lazy + pinned; loaded only when this view is picked)
  // Imagery is archival (capture dates vary by place) — it is always labelled "not a live feed".
  // The live layers drawn on top are the same items/flights/satellites the other views use.
  function isGlobe() { return S.mode === "3d" || S.mode === "orbit"; }
  function syncViews() { topAt = 0; planetSync(); if (M && S.mode === "sat") syncSat(); }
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
    earth: "🌍 EARTH · Esri imagery on real terrain, 3D buildings up close · imagery archival, capture dates vary",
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
  // 3D TERRAIN picked from space: the nearest of these is where relief is worth seeing
  const RELIEF = [["Mount Everest, Himalaya", 27.95, 86.92], ["Nanda Devi, Himalaya", 30.38, 79.97], ["Grand Canyon", 36.1, -112.1], ["Matterhorn, Alps", 45.98, 7.66], ["Mount Fuji", 35.36, 138.73],
    ["Kilimanjaro", -3.07, 37.35], ["Aconcagua, Andes", -32.65, -70.01], ["Yosemite, Sierra Nevada", 37.74, -119.57], ["Table Mountain", -33.96, 18.41], ["Aoraki / Mount Cook", -43.6, 170.14], ["Denali, Alaska", 63.07, -151.0], ["Torres del Paine, Patagonia", -50.94, -73.0]];
  const LENS = {                                             // one small tile from the same source the lens uses
    earth: "World_Imagery/MapServer/tile/2/1/2", sat: "World_Imagery/MapServer/tile/9/228/359", hybrid: "World_Street_Map/MapServer/tile/9/228/359", terrain: "World_Imagery/MapServer/tile/10/428/758",
    city: "World_Imagery/MapServer/tile/16/24638/19294", topo: "World_Topo_Map/MapServer/tile/9/214/379", dark: "Canvas/World_Dark_Gray_Base/MapServer/tile/5/13/22" };
  const lensPic = k => (LENS[k] ? `https://server.arcgisonline.com/ArcGIS/rest/services/${LENS[k]}` : k === "night" ? "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_Black_Marble/default/2016-01-01/GoogleMapsCompatible_Level8/4/6/11.png"
    : k === "today" ? "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/BlueMarble_NextGeneration/default/GoogleMapsCompatible_Level8/3/3/5.jpeg" : "");
  // v9.0 · Google-Earth-style realism: deep-space sky, a bright atmospheric limb on the globe, haze at the horizon
  const SAT_SKY = { "sky-color": "#000814", "horizon-color": "#4a8fc4", "fog-color": "#a9c9e6",
    "sky-horizon-blend": 0.55, "horizon-fog-blend": 0.6, "fog-ground-blend": 0.82, "atmosphere-blend": ["interpolate", ["linear"], ["zoom"], 0, 1, 5, 1, 7, 0] };
  const EARTH_TERRAIN_UNTIL = 14;          // EARTH: real terrain below z14, flat ground + 3D buildings from z14 (camera never sinks into hills)
  const globeOn = () => store("globe") !== false;
  let M = null, satInit = null, satPending = null, satTileErr = "", orbitOn = false, orbitRaf = 0, orbitLast = 0, dash = null, flown = null;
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
      <button type="button" class="gm-btn" data-sa="track" title="Fly to this dashboard's own location (from /api/geo)">◎ THIS DASHBOARD</button>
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
    syncSatFlights(); syncSatSats(); satSel(); satClouds();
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
    const sky = satMode === "earth" && M && M.getLayer("b-clouds") && M.getZoom() < 6 && S.on.clouds && S.replay == null && S.cloudAt ? ` · clouds from space: EUMETSAT ${hhmm(S.cloudAt)}` : "";
    $("#gm-sat-label").textContent = SAT_LABEL[satMode] + sky + (satTileErr ? ` · some tiles failed (${satTileErr})` : "");
  }

  const satLib = () => Promise.all([loadCSS(CDN.maplibreCss).catch(() => null),
    window.maplibregl ? null : import(CDN.maplibre).then(m => { window.maplibregl = m.default && m.default.Map ? m.default : m; })]);
  for (const ev of ["pointerenter", "focus"]) mount.querySelector('.gm-modes [data-mode="sat"]').addEventListener(ev, () => { if (!satInit) satLib().catch(() => 0); }, { once: true });      // ready before the click
  async function initSat() {
    const probe = document.createElement("canvas");
    if (!(probe.getContext("webgl2") || probe.getContext("webgl"))) throw new Error("WebGL is disabled or unsupported in this browser");
    await satLib();
    if (!window.maplibregl || !maplibregl.Map) throw new Error("MapLibre GL did not initialise");
    const c = satPending || { lat: 18, lon: S.op ? S.op.lon : 20, z: 1.7 };
    const map = new maplibregl.Map({ container: $("#gm-sat-map"), style: satStyle(), center: [c.lon, c.lat], zoom: c.z,
      maxZoom: 19, maxPitch: 72, attributionControl: false, fadeDuration: 150, cooperativeGestures: false });
    M = map;                                                // (satFail removes it if loading fails)
    map.addControl(new maplibregl.AttributionControl({ compact: true }), "bottom-right");
    map.on("error", e => {                                  // tile/network errors: say so, never fake a tile
      const src = (e && e.sourceId) || "";
      const name = { esri: "Esri imagery", esriPlaces: "Esri labels", esriRoads: "Esri roads", night: "NASA GIBS", dem: "AWS terrain", ofm: "OpenFreeMap",
        lsat: "live satellite", lradar: "RainViewer radar" }[src] || (/^lsat\d$/.test(src) ? "live satellite" : src);
      if (name && !satTileErr.includes(name)) { satTileErr = satTileErr ? satTileErr + ", " + name : name; satLabel(); }
    });
    await new Promise((ok, bad) => {
      let waited = 0;                                       // count only time the page is actually shown:
      const t = setInterval(() => {                         // background tabs don't render, so don't fail there
        if (!document.hidden) waited++;
        if (waited > 25) { clearInterval(t); bad(new Error("map did not load within 25 s")); }
      }, 1000);
      map.once("style.load", () => { clearInterval(t); ok(); });
    });
    addOverlays();
    map.on("click", e => {
      if (liveOn && map.getLayer("o-cams")) {
        const cf = map.queryRenderedFeatures([[e.point.x - 7, e.point.y - 7], [e.point.x + 7, e.point.y + 7]], { layers: ["o-cams"] })[0];
        if (cf) { openCam(cf.properties.n); return; }
      }
      const o = satHit(e.point); if (o) select(o); else closeCard();
    });
    map.on("resize", () => setTimeout(() => { const at = map.getContainer().querySelector(".maplibregl-compact-show"); if (at) at.classList.remove("maplibregl-compact-show"); }, 0));
    map.on("moveend", liveMoved);
    map.on("zoomend", e => { earthTerrain(); satLabel(); if (dived && e.originalEvent && map.getZoom() < 3.5) setMode("3d"); });      // back up into space
    map.on("idle", () => { earthTerrain(); if (liveOn) renderLive(); });
    satv.addEventListener("wheel", e => { if (!wheelOk() && !e.target.closest(".gm-cams")) e.stopPropagation(); }, { passive: true, capture: true });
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
    if (window.ImmersiveMap) ImmersiveMap.quiet(map);          // credits stay folded behind (i)
    applySatMode(satMode, false);
    syncSat(); loadClouds();
    if (satPending) { const p = satPending; satPending = null; satFly(p.lat, p.lon, p.z, 0); }
  }
  // the view before stays on screen until the first pictures of this one are there
  function painted(ms) { return new Promise(ok => { const t0 = performance.now(); (function look() { const t = performance.now() - t0; if (!M || t > ms || (t > 160 && M.areTilesLoaded())) return ok(); setTimeout(look, 50); })(); }); }
  async function openSat(at) {
    $("#gm-sat-err").hidden = true; satv.hidden = false;
    satv.querySelectorAll("[data-sm]").forEach(b => { const u = lensPic(b.dataset.sm); if (u && !b.style.backgroundImage) b.style.backgroundImage = `url("${u}")`; });
    try {
      if (at && !satPending) satPending = at;
      if (!satInit) { msg.textContent = "opening the satellite view…"; satInit = initSat(); await satInit; }
      else { await satInit; M.resize(); if (satPending) { const p = satPending; satPending = null; M.jumpTo({ center: [p.lon, p.lat], zoom: p.z, pitch: 0, bearing: 0 }); } }
      if (S.mode !== "sat") return;
      syncSat(); await painted(2600); if (S.mode !== "sat") return;
      msg.textContent = ""; reveal(satv); satVis(S.visible); earthTerrain();
    } catch (e) { satFail(e); }
  }
  function satFail(e) {
    msg.textContent = ""; if (S.mode === "sat") reveal(satv);
    satInit = null; setOrbit(false);
    if (M) { try { M.remove(); } catch (x) { /* already gone */ } M = null; }
    $("#gm-sat-map").innerHTML = "";
    const el = $("#gm-sat-err");
    el.innerHTML = `<b>SATELLITE VIEW UNAVAILABLE</b><span>${esc(e && e.message || e)}</span>
      <span>Needs WebGL (graphics acceleration). 2D TACTICAL, 3D GLOBE and ORBITAL still work.</span>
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
    if (b) { b.classList.toggle("on", want === "globe"); b.setAttribute("aria-pressed", want === "globe"); }
  }
  // EARTH: real relief while you're above the hills, flat ground + 3D buildings once you're among them
  function earthTerrain() {
    if (!M || !M._gmReady) return;
    // from far away relief cannot be seen, and it kept the planet black until every height tile had arrived
    const z = M.getZoom(), was = M._gmTerr || 0, want = satMode === "terrain" && z > (was ? 5.5 : 6.5) ? 1.3 : satMode === "earth" && z < EARTH_TERRAIN_UNTIL && z > (was ? 7.5 : 8.5) ? 1.25 : 0;
    if (want && !was && !M.areTilesLoaded()) return;             // pictures first ("idle" asks again)
    if (want === (M._gmTerr || 0)) return;
    try { M.setTerrain(want ? { source: "dem", exaggeration: want } : null); M._gmTerr = want; } catch (e) { /* terrain unsupported */ }
  }
  // the newest cloud picture over EARTH as seen from space; it thins out on the way down. The picture is a plain
  // latitude/longitude one, the map wants square Mercator tiles: each tile is cut out of it row by row.
  let cloudProto = false;
  async function cloudTile(q) {
    const [z, x, y] = q.url.split("/").slice(-3).map(Number), n = 2 ** z, img = PIC.clouds, c = document.createElement("canvas"), k = c.getContext("2d"), lat = v => Math.atan(Math.sinh(Math.PI * (1 - 2 * v / n))) * 180 / Math.PI;
    c.width = c.height = 256;
    if (img) for (let r = 0; r < 256; r += 2) { const a = lat(y + r / 256), b = lat(y + (r + 2) / 256); k.drawImage(img, x / n * img.width, (90 - a) / 180 * img.height, img.width / n, Math.max(.5, (a - b) / 180 * img.height), 0, r, 256, 2); }
    return { data: await createImageBitmap(c) };
  }
  function satClouds() {
    if (!M || !M._gmReady || !maplibregl.addProtocol) return;
    const on = ((satMode === "earth" && S.on.clouds) || satMode === "live") && S.replay == null && !!PIC.clouds;      // under LIVE it fills the wait for the slower colour pictures
    if (on) {
      if (!cloudProto) { cloudProto = true; maplibregl.addProtocol("gmclouds", cloudTile); }
      liveLayer("b-clouds", "gmclouds", [`gmclouds://${S.cloudAt}/{z}/{x}/{y}`], 3, "Clouds © EUMETSAT", { "raster-opacity": ["interpolate", ["linear"], ["zoom"], 3.5, 0.95, 6.5, 0], "raster-fade-duration": 400 }, "b-roads");
    }
    if (M.getLayer("b-clouds")) M.setLayoutProperty("b-clouds", "visibility", on ? "visible" : "none");
    satLabel();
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
    if (m === "earth" && satMode !== "earth") store("globe", true);
    satMode = m; store("satmode", m); root.dataset.lens = m;
    if (satInfoKind) satInfo("");                               // a line that belonged to the lens before
    satv.querySelectorAll("[data-sm]").forEach(b => { const on = b.dataset.sm === m; b.classList.toggle("on", on); b.setAttribute("aria-selected", on);
      const s = b.parentElement; if (on && s.scrollWidth > s.clientWidth) s.scrollTo({ left: b.offsetLeft - (s.clientWidth - b.offsetWidth) / 2, behavior: reduced ? "auto" : "smooth" }); });      // a narrow strip brings the chosen lens into view
    satLabel();
    if (!M || !M._gmReady) return;
    const vis = (id, on) => { if (M.getLayer(id)) M.setLayoutProperty(id, "visibility", on ? "visible" : "none"); };
    if (m === "city" || m === "earth") ensureBuildings();
    vis("b-esri", !["night", "topo", "dark"].includes(m)); vis("b-night", m === "night");
    vis("b-topo", m === "topo"); vis("b-dark", m === "dark"); vis("b-darkref", m === "dark");
    satClouds(); if (m === "earth" || m === "live") loadClouds();
    vis("b-places", ["hybrid", "live", "today", "earth"].includes(m)); vis("b-roads", m === "hybrid"); vis("b-bld", m === "city" || m === "earth");
    if (m === "today") ensureToday(); else vis("b-today", false);
    setLive(m === "live");
    applyProjection();
    earthTerrain();
    // MapLibre 4 places the camera relative to sea level: zoomed in close over high ground (Andes,
    // Himalaya) a pitched camera ends up inside the mountain, so 3D terrain stops at a safe zoom
    M.setMaxZoom(m === "terrain" ? TERRAIN_MAXZ : 19);
    if (fly === false) return;
    const z = M.getZoom(), c = M.getCenter(), far = z < 7;
    const to = { pitch: SAT_3D[m] ? 60 : m === "earth" && z > 9 ? 55 : 0, duration: reduced ? 0 : 1400, essential: true };
    if (m === "city" && z < 13) {
      // stay where the user went; from space, or from a mountain this map flew to by itself, go to the user's own city
      const stay = z >= 9 && !(flown && km(c.lat, c.lng, flown[1], flown[2]) < 80), home = stay ? { lat: c.lat, lon: c.lng } : dash || S.op || { lat: 40.7549, lon: -73.984, place: "Manhattan, New York" };
      Object.assign(to, { center: [home.lon, home.lat], zoom: 15.5, bearing: -20 }); if (!reduced) to.duration = 3600; warm(home.lat, home.lon, 15);
      satInfo(stay ? "" : `3D CITY · flying to ${esc(home.place || "your approximate location")} — buildings appear from zoom 13`, "hint");
    } else if (m === "terrain" && far) {
      const r = flown = RELIEF.slice().sort((a, b) => km(c.lat, c.lng, a[1], a[2]) - km(c.lat, c.lng, b[1], b[2]))[0];
      Object.assign(to, { center: [r[2], r[1]], zoom: 10.6, pitch: 66, bearing: 24 }); if (!reduced) to.duration = 3600; warm(r[1], r[2], 10);
      satInfo(`3D TERRAIN · flying to ${esc(r[0])}, the nearest famous relief — zoom in anywhere to see yours`, "hint");
    }
    if (to.center) closeCard();
    if (m === "night" && z > 6.5) Object.assign(to, { zoom: 6, bearing: 0 });            // as close as these pictures are sharp
    else if (m === "today" && z > 9) Object.assign(to, { zoom: 8, bearing: 0 });
    else if (m === "live" && z > 7.5) Object.assign(to, { zoom: 6, bearing: 0 });
    M.flyTo(to);
  }
  // ask for the pictures of the place we are flying to while the camera is still on its way
  function warm(lat, lon, z) {
    for (const q of [z, z - 2, z - 4]) {
      const n = 2 ** q, x = Math.floor((lon + 180) / 360 * n), r = lat * Math.PI / 180, y = Math.floor((1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2 * n);
      for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) fetch(`${ESRI}World_Imagery/MapServer/tile/${q}/${y + b}/${x + a}`, { credentials: "omit", referrerPolicy: "no-referrer" }).catch(() => 0);
    }
  }
  function satFly(lat, lon, z, ms) {
    if (!M || !M._gmReady) { satPending = { lat, lon, z }; return; }
    setOrbit(false);
    if (satMode === "terrain") z = Math.min(z, TERRAIN_FLYZ); else if (satMode === "night" && z > 7) applySatMode("earth", false);
    warm(lat, lon, Math.round(Math.min(z, 17)));
    const o = { center: [lon, lat], zoom: z, pitch: SAT_3D[satMode] ? 60 : 0, essential: true, speed: 1.3, curve: 1.45 };
    if (reduced || ms === 0) o.duration = 0; else if (ms) o.duration = Math.max(ms, 1800);   // a present-but-undefined duration breaks flyTo
    M.flyTo(o);
  }
  function satReset() {
    if (!M) return;
    setOrbit(false);
    M.flyTo({ center: [S.op ? S.op.lon : 0, 18], zoom: 1.7, bearing: 0, pitch: 0, essential: true, duration: reduced ? 0 : 1200 });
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
    const how = g.source === "travel" ? `set by you in TRAVEL MODE · ${g.trip && g.trip.pinned ? "pinned" : g.trip ? g.trip.left_label : ""} · ${(+g.lat).toFixed(4)}, ${(+g.lon).toFixed(4)}`
      : (placeFrom(g.source) || "source unknown") + (g.source === "ip-geo" || g.source === "last-known" ? ": the town, not the street" : "");
    dash = { lat: +g.lat, lon: +g.lon, place, how };
    setData("gm-dash", [pt(dash.lon, dash.lat)]);
    satInfo(`◎ <b>${esc(place)}</b> · ${esc(how)}`);
    satFly(dash.lat, dash.lon, g.source === "travel" || g.source === "gps" ? 15 : g.source === "ip-geo" ? 10.5 : 9);   // city-level zoom: no false street precision
  }
  function setOrbit(on) {
    orbitOn = !!on;
    const b = satv.querySelector('[data-sa="orbit"]');
    if (b) { b.classList.toggle("on", orbitOn); b.setAttribute("aria-pressed", orbitOn); }
    if (orbitRaf) { cancelAnimationFrame(orbitRaf); orbitRaf = 0; }
    orbitLast = 0;
    if (orbitOn && M) {
      if (M.getPitch() < 45 && M.getZoom() > 5) M.easeTo({ pitch: 55, duration: reduced ? 0 : 1600 });
      orbitRaf = requestAnimationFrame(orbitStep);
    }
  }
  function orbitStep(ts) {
    orbitRaf = 0;
    if (!orbitOn || !M || !S.visible || S.mode !== "sat") return;
    const dt = orbitLast ? Math.min(100, ts - orbitLast) : 16; orbitLast = ts;
    if (!M.isEasing || !M.isEasing()) {
      if (M.getZoom() <= 5) { const c = M.getCenter(); M.setCenter([c.lng + dt * (reduced ? 0.001 : 0.004), c.lat]); }            // from space the planet turns
      else M.setBearing((M.getBearing() + dt * (reduced ? 0.0015 : 0.005)) % 360);                                               // close by the camera circles, ≈5°/s
    }
    orbitRaf = requestAnimationFrame(orbitStep);
  }
  function satVis(v) {                                      // panel off-screen / tab hidden: stop the orbit loop
    if (!v || S.mode !== "sat") { if (orbitRaf) cancelAnimationFrame(orbitRaf); orbitRaf = 0; orbitLast = 0; return; }
    if (orbitOn && !orbitRaf && M) orbitRaf = requestAnimationFrame(orbitStep);
  }
  // Fullscreen API on the whole map panel; CSS fallback (.gm-fs) when the API is missing, refused,
  // or silently ignored (embedded webviews leave the promise pending)
  let fsWait = 0;                                                // the fallback waits for the browser's own answer; an answer, or leaving, ends the wait
  function toggleFull() {
    const on = document.fullscreenElement === mount || mount.classList.contains("gm-fs"); clearTimeout(fsWait);
    if (on) {
      if (document.fullscreenElement === mount) document.exitFullscreen().catch(() => {});
      mount.classList.remove("gm-fs"); fsLabel(); scheduleResize(); return;
    }
    const fb = () => { if (document.fullscreenElement !== mount && !mount.classList.contains("gm-fs")) { mount.classList.add("gm-fs"); fsLabel(); scheduleResize(); } };
    if (!mount.requestFullscreen) return fb();
    try { const p = mount.requestFullscreen(); if (p && p.catch) p.catch(fb); } catch (e) { return fb(); }
    fsWait = setTimeout(fb, 700);
  }
  function fsLabel() {
    const on = document.fullscreenElement === mount || mount.classList.contains("gm-fs");
    const b = satv.querySelector('[data-sa="fs"]'); if (b) b.textContent = on ? "✕ EXIT FULLSCREEN" : "⛶ FULLSCREEN";
  }
  document.addEventListener("fullscreenchange", () => { clearTimeout(fsWait); fsLabel(); });
  // Esc: an open detail card closes first, then the CSS-fallback full screen (the browser's own one ends by itself). On window, after whatever
  // lies above the map; and when the FOCUS view shows another section, that Esc is not meant for this map
  addEventListener("keydown", e => {
    if (e.key !== "Escape" || e.defaultPrevented) return;
    const full = mount.classList.contains("gm-fs");
    if (!full && document.documentElement.classList.contains("ss-lock") && !mount.closest(".ss-ov")) return;
    if (!card.hidden) { e.preventDefault(); closeCard(); }
    else if (full) { e.preventDefault(); clearTimeout(fsWait); mount.classList.remove("gm-fs"); fsLabel(); scheduleResize(); }
  });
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
    if (a === "in") M.zoomIn({}, { originalEvent: e }); else if (a === "out") M.zoomOut({}, { originalEvent: e });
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
  const BANDS = [[-180, -110, -145], [-110, -40, -75], [-40, 25, -8], [25, 105, 65], [105, 180, 142]], WORLD_Z = 4.4;      // who looks at which part (globalmap_live.py)
  function liveLayer(id, src, tiles, maxzoom, attribution, paint, before, bounds) {
    const s = M.getSource(src);
    if (s && s._gmTiles === tiles[0]) return;
    if (M.getLayer(id)) M.removeLayer(id);
    if (s) M.removeSource(src);
    M.addSource(src, Object.assign({ type: "raster", tiles, tileSize: 256, maxzoom, attribution }, bounds ? { bounds } : {}));
    M.getSource(src)._gmTiles = tiles[0];
    M.addLayer({ id, type: "raster", source: src, paint, layout: { visibility: liveOn ? "visible" : "none" } }, M.getLayer(before) ? before : undefined);
  }
  function liveVis() {
    const v = (id, on) => { if (M && M.getLayer(id)) M.setLayoutProperty(id, "visibility", on ? "visible" : "none"); };
    const world = !!(live && live.world); BANDS.forEach((_, n) => v("l-sat" + n, liveOn && world));
    v("l-sat", !!(liveOn && !world && live && live.satellite && live.satellite.ok));
    v("l-radar", !!(liveOn && radarOn() && live && live.radar && live.radar.ok));
    v("o-cams", liveOn); v("o-cams-h", liveOn);
  }
  async function fetchLive() {
    if (!M || !M._gmReady || !liveOn) return;
    const c = M.getCenter(); let lon = ((c.lng + 540) % 360 + 360) % 360 - 180;
    try {
      if (M.getZoom() < WORLD_Z) {
        const all = await Promise.all(BANDS.map(([a, b, l], n) => getJSON(`/api/globalmap/live?lat=0&lon=${l}`).then(d => ({ ...d, a, b, n }), () => null))); if (!liveOn || !M) return;
        const ok = all.filter(d => d && d.satellite && d.satellite.ok), r = (all.find(d => d && d.radar && d.radar.ok) || {}).radar; if (!ok.length) throw new Error("no weather satellite answered");
        live = { world: ok.map(d => d.satellite), of: BANDS.length, radar: r || { ok: false, error: "no radar picture" }, satellite: ok[0].satellite, at: Date.now() };
        for (const d of ok) liveLayer("l-sat" + d.n, "lsat" + d.n, d.satellite.tiles, d.satellite.maxzoom, esc(d.satellite.attribution), { "raster-opacity": 1, "raster-fade-duration": 0 }, "b-roads", [d.a, -80, d.b, 80]);
        if (r) liveLayer("l-radar", "lradar", r.tiles, r.maxzoom, esc(r.attribution), { "raster-opacity": 0.72, "raster-fade-duration": 0 }, "b-roads");
        liveVis(); renderLive(); fetchCams(); return;
      }
      const d = await getJSON(`/api/globalmap/live?lat=${c.lat.toFixed(3)}&lon=${lon.toFixed(3)}`);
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
  const liveWait = () => !!M && ["lsat", "lsat0", "lsat1", "lsat2", "lsat3", "lsat4"].some((s, n) => { const l = n ? "l-sat" + (n - 1) : "l-sat"; return M.getLayer(l) && M.getLayoutProperty(l, "visibility") !== "none" && !M.isSourceLoaded(s); });
  function renderLive() {
    if (!liveOn) { liveEl.hidden = true; return; }
    const wait = liveWait() ? ` · <i>pictures arriving…</i>` : "", note = "live weather pictures are arriving…";
    if (wait && S.mode === "sat" && (!msg.textContent || msg.textContent === note)) msg.textContent = note; else if (msg.textContent === note) msg.textContent = "";
    const L = live, now = Date.now(), lines = [];
    if (!L) lines.push(`<div class="gl-row"><span class="gl-dot wait"></span>finding the newest satellite frame for this area…</div>`);
    else if (L.error) lines.push(`<div class="gl-row bad"><span class="gl-dot bad"></span>live layers unavailable · ${esc(L.error)}</div>`);
    else {
      const drift = (now - L.at) / 1000, s = L.satellite, r = L.radar;
      if (L.world) {
        const age = L.world.map(x => x.age_s + drift);
        lines.push(`<div class="gl-row"><span class="gl-dot on"></span><b>LIVE PLANET</b> ${L.world.length} of ${L.of} weather satellites side by side · newest frame <b>${agoS(Math.min(...age))}</b>, oldest ${agoS(Math.max(...age))}${wait}
          <small>${L.world.map(x => esc(x.name.split(" (")[0]) + " " + hhmm(x.time).replace(" UTC", "")).join(" · ")} UTC</small></div>`);
      } else lines.push(s && s.ok
        ? `<div class="gl-row"><span class="gl-dot on"></span><b>LIVE SATELLITE</b> ${esc(s.name)} · frame ${hhmm(s.time)} · <b>${agoS(s.age_s + drift)}</b>${s.stale ? " · <i>refresh failed, showing last frame</i>" : ""}${wait}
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
    const min = store("live.camsmin"), mini = min == null ? small.matches : min === true;       // on a small screen it starts as a button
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
  let todayInfo = null, dayProto = false;
  const dayBefore = d => new Date(Date.parse(d + "T00:00:00Z") - 864e5).toISOString().slice(0, 10);
  async function dayTile(q, ab) {
    const [date, z, y, x] = q.url.split("/").slice(-4), get = async d => {
      const r = await fetch(todayInfo.tiles[0].replace(todayInfo.date, d).replace("{z}", z).replace("{y}", y).replace("{x}", x), { signal: ab && ab.signal, credentials: "omit", referrerPolicy: "no-referrer" });
      if (!r.ok) throw new Error("NASA GIBS " + r.status); return createImageBitmap(await r.blob()); };
    const [a, b] = await Promise.all([get(date).catch(() => null), get(dayBefore(date)).catch(() => null)]); if (!a && !b) throw new Error("no daily picture here");
    const c = document.createElement("canvas"), k = c.getContext("2d", { willReadFrequently: true }); c.width = c.height = 256;
    if (!a || !b) k.drawImage(a || b, 0, 0);
    else {
      k.drawImage(a, 0, 0); const d = k.getImageData(0, 0, 256, 256), p = d.data; let gap = 0;
      for (let i = 0; i < p.length; i += 4) if (p[i] + p[i + 1] + p[i + 2] < 40) { p[i + 3] = 0; gap++; }
      if (gap) { k.putImageData(d, 0, 0); k.globalCompositeOperation = "destination-over"; k.drawImage(b, 0, 0); }
    }
    return { data: await createImageBitmap(c) };
  }
  async function ensureToday() {
    if (!M || !M._gmReady) return;
    try {
      if (!todayInfo || Date.now() - todayInfo.at > 30 * 60000) todayInfo = { ...(await getJSON("/api/globalmap/today")), at: Date.now() };
      if (satMode !== "today") return;
      if (!todayInfo.ok) { satInfo(`TODAY unavailable · ${esc(todayInfo.error || "?")}`); return; }
      const both = !!maplibregl.addProtocol && todayInfo.tiles[0].includes(todayInfo.date); if (both && !dayProto) { dayProto = true; maplibregl.addProtocol("gmday", dayTile); }
      liveLayer("b-today", "today", both ? [`gmday://${todayInfo.date}/{z}/{y}/{x}`] : todayInfo.tiles, todayInfo.maxzoom, esc(todayInfo.attribution),
        { "raster-opacity": ["interpolate", ["linear"], ["zoom"], 8.5, 1, 11, 0], "raster-fade-duration": 0 }, "b-roads");
      M.setLayoutProperty("b-today", "visibility", "visible");
      satInfo(`<b>TODAY</b> · ${esc(todayInfo.name)} · <b>${esc(todayInfo.date)}</b> (UTC) where the satellite has already passed${both ? `, ${dayBefore(todayInfo.date)} elsewhere` : ""} · ~${todayInfo.km_per_px * 1000} m per pixel · clouds are real`, "today");
    } catch (e) { satInfo(`TODAY unavailable · ${esc(e.message)}`); }
  }
  function setLive(on) {
    const was = liveOn; if (!on && /^live weather/.test(msg.textContent)) msg.textContent = "";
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
    if (isGlobe()) {
      const l = S.planet || {}, c = S.on.clouds && S.replay == null && l.clouds;
      f = `${l.day ? "NASA Blue Marble (archive)" : l.error ? "NASA pictures unavailable, bundled map shown" : "loading NASA pictures…"} · city lights 2016 · ${S.on.daynight ? "sunlight computed for " + (S.replay == null ? "now" : "the replayed time") : "day everywhere"}${c ? ` · clouds: EUMETSAT ${hhmm(c.time)}, ${ago(c.time)}` : ""} · ` + f;
    }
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
    if (S.visible) { kickLoop(); if (P && isGlobe()) P.play(); satVis(true); if (S.data) { loadPics(); loadClouds(); } }
    else { if (raf) cancelAnimationFrame(raf); raf = 0; if (P) P.pause(); satVis(false); }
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
      if (r.bottom < 0 || r.top > innerHeight || document.documentElement.classList.contains("ss-lock")) goSee(mount);      // the FOCUS view covers the page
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
    tour(on) { return on === false ? (stopTour(), true) : startTour(); },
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
        pitch: Math.round(M.getPitch()), bearing: Math.round(M.getBearing()), orbit: orbitOn } : null,
      planet: P ? { ...P.view, ...P.stats, loaded: P.loaded, touring: !!tour } : null }; },
  };
  window.GlobalMap = api;

  // full screen: after a few seconds without the mouse only the planet stays
  let calm = 0;
  function awake() { root.classList.remove("gm-calm"); clearTimeout(calm); if (isFull()) calm = setTimeout(() => { if (isFull() && card.hidden && !stage.querySelector(".gm-rail:hover, .gm-bar:hover, .gm-time:hover")) root.classList.add("gm-calm"); }, 5000); }
  for (const ev of ["pointermove", "pointerdown", "keydown"]) mount.addEventListener(ev, awake, { passive: true });
  document.addEventListener("fullscreenchange", awake);

  // ───────── boot
  renderLayers(); renderEvents(); ctl();
  geoDone = initGeo().catch(() => { msg.textContent = "world geometry unavailable — markers only"; });
  (async () => {
    S.accent = cssVar("--accent", "#00d9ff"); resize();
    if (store("planet") !== 1) { store("planet", 1); store("mode", "3d"); }            // the first start with the real planet shows it
    const m = store("mode"), place = locate();                                         // remembered 2D / 3D / ORBITAL / SATELLITE view
    if (["3d", "orbit", "sat"].includes(m)) Promise.race([place, new Promise(r => setTimeout(r, 1200))]).then(() => { if (S.mode === "2d") setMode(m); });      // waits for neither the map library nor the feeds
    const feeds = Promise.all([pollSummary(), place, pollFleet()]);
    await geoDone; resize(); invalidate(true); await feeds;
    pollFlights(); pollSats();
    renderHist(); invalidate(true);
    loadPics(); loadClouds();
    if (S.mode === "2d" && !reduced) setTimeout(() => { if (S.visible) initPlanet().catch(() => 0); }, 6000);      // ready before the first click
  })();
  setInterval(pollSummary, 60000);
  setInterval(pollFlights, 60000);
  setInterval(pollSats, 3600000);
  setInterval(pollFleet, 60000);
  setInterval(locate, 30000);
  setInterval(() => { const a = cssVar("--accent", "#00d9ff"); if (a !== S.accent) { S.accent = a; if (P && /^#[0-9a-f]{6}$/i.test(a)) P.accent(a); } renderLayers(); }, 30000);
  setInterval(() => { if (S.visible) { renderEvents(); loadClouds(true); if (P) P.refreshClouds(); } }, 900000);
})();
