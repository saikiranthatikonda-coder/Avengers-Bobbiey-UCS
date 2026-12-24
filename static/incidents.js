/* WATCH ZONES & INCIDENTS · v9.3 — correlated incidents (correlate.py) + your watch zones (zones.py)
   on one map. Click the map to place a zone, set its radius, pick what to watch. Incidents show the
   evidence chain that triggered them. LIVE TRACK enter/leave notices are computed HERE in the
   browser from the position event livetrack.js emits, so your position never leaves the browser. */
(function () {
  "use strict";
  const mount = document.getElementById("incidents-mount");
  if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safe = u => (typeof u === "string" && /^https?:\/\/[^\s"'<>]+$/.test(u) ? u : null);
  const ago = t => { if (!t) return ""; const s = Math.max(0, Date.now() / 1000 - t); return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 172800 ? `${(s / 3600).toFixed(1)} h ago` : `${Math.round(s / 86400)} d ago`; };
  const SEV = ["#6b94b4", "#4dd2ff", "#ffd84d", "#ff8c42", "#ff3b5c"];
  let inc = null, zon = null, map = null, draft = null, inside = {};
  mount.innerHTML = `
  <div class="bs-card ft-card iz-card">
    <div class="ft-head">
      <div class="ft-head-txt">
        <div class="ft-kicker">CORRELATION ENGINE · WATCH ZONES · EVERY INCIDENT SHOWS ITS EVIDENCE</div>
        <div class="bs-title">WATCH ZONES &amp; INCIDENTS</div>
        <div class="bs-sub" id="iz-sub">loading…</div>
      </div>
      <div class="ft-actions"><button class="cmd-btn" id="iz-add" type="button">+ ADD A ZONE</button></div>
    </div>
    <div class="iz-main">
      <div class="iz-map" id="iz-map"></div>
      <div class="iz-side">
        <div class="iz-form" id="iz-form" hidden>
          <div class="pv-h">NEW WATCH ZONE · CLICK THE MAP TO PLACE IT</div>
          <input id="iz-name" placeholder="name, e.g. Home, Office, Parents" maxlength="40">
          <label class="iz-r">RADIUS <input type="range" id="iz-rad" min="1" max="500" value="25"><b id="iz-radv">25 km</b></label>
          <div class="iz-ch">${[["hazards", "Hazards & alerts"], ["weather", "Dangerous weather"], ["aircraft", "Aircraft emergencies"], ["incidents", "Incidents"]].map(([k, l]) =>
            `<label><input type="checkbox" value="${k}" checked> ${l}</label>`).join("")}</div>
          <div class="iz-coords" id="iz-coords">no point chosen yet</div>
          <div class="iz-btns"><button type="button" class="cmd-btn" id="iz-here">USE MY LOCATION</button><button type="button" class="cmd-btn cx-on" id="iz-save">SAVE ZONE</button><button type="button" class="cmd-btn" id="iz-cancel">CANCEL</button></div>
          <div class="iz-msg" id="iz-msg"></div>
        </div>
        <div class="pv-h">OPEN INCIDENTS <span class="pv-badge" id="iz-n">0</span></div>
        <div class="iz-inc" id="iz-inc"><div class="tf-empty">no correlated incidents right now</div></div>
        <div class="pv-h">YOUR ZONES</div>
        <div class="iz-zones" id="iz-zones"><div class="tf-empty">no zones yet: add home, office or family</div></div>
        <div class="pv-h">ZONE ALERTS</div>
        <div class="iz-alerts" id="iz-alerts"><div class="tf-empty">no zone alerts yet</div></div>
      </div>
    </div>
    <div class="ft-note" id="iz-note"></div>
  </div>`;
  const $ = id => document.getElementById(id);
  function circle(lat, lon, km) {
    const ring = [], d = km / 6371, la = lat * Math.PI / 180, lo = lon * Math.PI / 180;
    for (let k = 0; k <= 64; k++) {
      const b = k / 64 * 2 * Math.PI, la2 = Math.asin(Math.sin(la) * Math.cos(d) + Math.cos(la) * Math.sin(d) * Math.cos(b));
      ring.push([(lo + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(la), Math.cos(d) - Math.sin(la) * Math.sin(la2))) * 180 / Math.PI, la2 * 180 / Math.PI]);
    }
    return ring;
  }
  const fc = f => ({ type: "FeatureCollection", features: f });
  function draw() {
    if (!map || !map.ready) return;
    const M = map.map, zf = (zon ? zon.zones : []).map(z => ({ type: "Feature", properties: { name: z.name, a: z.alerts_24h }, geometry: { type: "Polygon", coordinates: [circle(z.lat, z.lon, z.radius_km)] } }));
    if (draft && draft.lat != null) zf.push({ type: "Feature", properties: { name: "new zone", draft: 1 }, geometry: { type: "Polygon", coordinates: [circle(draft.lat, draft.lon, +$("iz-rad").value)] } });
    M.getSource("iz-zones").setData(fc(zf));
    M.getSource("iz-inc").setData(fc((inc ? inc.open : []).filter(i => i.lat != null).map(i => ({ type: "Feature", properties: { id: i.id, c: SEV[i.severity] || "#ff8c42", t: i.title }, geometry: { type: "Point", coordinates: [i.lon, i.lat] } }))));
  }
  function renderInc() {
    const o = inc.open, dark = inc.known === false && !o.length;      // v10.1: silent hazard feeds are no "no incidents"
    $("iz-n").textContent = dark ? "—" : o.length;
    $("iz-inc").innerHTML = o.length ? o.map(i => `<details class="iz-i" style="--c:${SEV[i.severity] || "#ff8c42"}"><summary><b>${esc(i.title)}</b>
        <small>${esc(i.rule)} · confidence ${esc(i.confidence)} · since ${ago(i.first_seen)}</small></summary>
        <ul>${i.evidence.map(e => `<li>${safe(e.link) ? `<a href="${esc(e.link)}" target="_blank" rel="noopener noreferrer">${esc(e.title)} ↗</a>` : esc(e.title)} <small>${esc(e.source || "")}${e.time ? " · " + ago(e.time) : ""}</small></li>`).join("")}</ul>
        ${i.lat != null ? `<button type="button" class="cmd-btn" data-fly="${i.lat},${i.lon}">SHOW ON MAP</button>` : ""}</details>`).join("")
      : `<div class="tf-empty">${dark ? "incidents are unknown: no hazard feed answers right now" : "no correlated incidents right now"} · rules: ${esc(inc.rules.join(", "))}</div>`;
    if (inc.gap && !dark) $("iz-inc").innerHTML += `<div class="tf-empty">${esc(inc.gap)}</div>`;
  }
  function renderZones() {
    $("iz-zones").innerHTML = zon.zones.length ? zon.zones.map(z => {
      const w = z.weather || {};
      return `<div class="iz-z${inside[z.id] ? " in" : ""}"><b>${esc(z.name)}</b> <small>${z.radius_km} km · ${esc((z.channels || []).join(", "))}</small>
        <span>${w.temperature_2m != null ? `${Math.round(w.temperature_2m)}°C · wind ${Math.round(w.wind_speed_10m || 0)} km/h${w.precipitation ? ` · rain ${w.precipitation} mm` : ""}` : w.error ? "weather unavailable" : "weather pending"} · ${z.alerts_24h} alert${z.alerts_24h === 1 ? "" : "s"} in 24 h${inside[z.id] ? " · <em>YOU ARE HERE</em>" : ""}</span>
        <button type="button" data-zfly="${z.lat},${z.lon},${z.radius_km}" title="Show">◎</button><button type="button" data-zrm="${esc(z.id)}" title="Remove" aria-label="Remove ${esc(z.name)}">✕</button></div>`;
    }).join("") : `<div class="tf-empty">no zones yet: add home, office or family</div>`;
    $("iz-alerts").innerHTML = zon.alerts.length ? zon.alerts.slice(0, 12).map(a => `<div class="iz-a" style="--c:${SEV[a.severity] || "#ffd84d"}"><em>${esc(a.zone)}</em><span>${esc(a.text)}</span><small>${esc(a.source)} · ${ago(a.ts)}</small></div>`).join("")
      : `<div class="tf-empty">no zone alerts yet</div>`;
    $("iz-note").textContent = zon.privacy + ` Weather thresholds: rain ≥ ${zon.thresholds.rain_mm} mm/h, heat ≥ ${zon.thresholds.heat_c}°C, cold ≤ ${zon.thresholds.cold_c}°C, wind ≥ ${zon.thresholds.wind_kmh} km/h, thunderstorms.`;
  }
  async function load() {
    try {
      [inc, zon] = await Promise.all([fetch("/api/incidents").then(r => r.json()), fetch("/api/zones").then(r => r.json())]);
      const many = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
      $("iz-sub").textContent = `${inc.known === false && !inc.open.length ? "incidents unknown, no hazard feed answers" : many(inc.open.length, "open incident")} · ${many(zon.zones.length, "zone")} · ${many(zon.alerts.filter(a => Date.now() / 1000 - a.ts < 86400).length, "zone alert")} in 24 h · engine ran ${ago(inc.ran_at)}`;
      renderInc(); renderZones(); draw();
    } catch (e) { $("iz-sub").textContent = "unavailable · " + e.message; }
  }
  function initMap() {
    if (!window.ImmersiveMap) return;
    map = window.ImmersiveMap.create($("iz-map"), { key: "zones", mode: "dark", modes: ["dark", "sat", "hybrid", "topo", "live"], home: { lat: 20, lon: 78, zoom: 2.2 }, minZoom: 0.8, compact: true });
    map.on("ready", M => {
      M.addSource("iz-zones", { type: "geojson", data: fc([]) }); M.addSource("iz-inc", { type: "geojson", data: fc([]) });
      M.addLayer({ id: "iz-zf", type: "fill", source: "iz-zones", paint: { "fill-color": ["case", ["has", "draft"], "#ffd84d", "#00d9ff"], "fill-opacity": 0.12 } });
      M.addLayer({ id: "iz-zl", type: "line", source: "iz-zones", paint: { "line-color": ["case", ["has", "draft"], "#ffd84d", "#00d9ff"], "line-width": 1.6, "line-dasharray": [2, 1.5] } });
      M.addLayer({ id: "iz-ih", type: "circle", source: "iz-inc", paint: { "circle-color": "rgba(0,0,0,0)", "circle-radius": 16, "circle-stroke-color": ["get", "c"], "circle-stroke-width": 2 } });
      M.addLayer({ id: "iz-i", type: "circle", source: "iz-inc", paint: { "circle-color": ["get", "c"], "circle-radius": 6, "circle-stroke-color": "#fff", "circle-stroke-width": 1.5 } });
      M.on("click", e => {
        if (draft) { draft.lat = +e.lngLat.lat.toFixed(5); draft.lon = +e.lngLat.lng.toFixed(5); $("iz-coords").textContent = `${draft.lat}, ${draft.lon}`; draw(); return; }
        const f = M.queryRenderedFeatures(e.point, { layers: ["iz-i"] })[0];
        if (f) map.popup(e.lngLat, `<div class="rm-card"><div class="rm-card-k">INCIDENT</div><div class="rm-card-t">${esc(f.properties.t)}</div></div>`);
      });
      draw();
    });
  }
  mount.addEventListener("click", async e => {
    const t = e.target;
    if (t.closest("#iz-add")) { draft = { lat: null, lon: null }; $("iz-form").hidden = false; $("iz-name").focus(); $("iz-msg").textContent = ""; return; }
    if (t.closest("#iz-cancel")) { draft = null; $("iz-form").hidden = true; draw(); return; }
    if (t.closest("#iz-here")) {
      if (!navigator.geolocation) return;
      navigator.geolocation.getCurrentPosition(p => { draft.lat = +p.coords.latitude.toFixed(4); draft.lon = +p.coords.longitude.toFixed(4); $("iz-coords").textContent = `${draft.lat}, ${draft.lon} (±${Math.round(p.coords.accuracy)} m)`; map && map.flyTo(draft.lat, draft.lon, 9); draw(); },
        err => { $("iz-msg").textContent = "location not available: " + err.message; }, { enableHighAccuracy: true, timeout: 15000 });
      return;
    }
    if (t.closest("#iz-save")) {
      if (!draft || draft.lat == null) { $("iz-msg").textContent = "click the map (or USE MY LOCATION) to place the zone"; return; }
      const ch = [...mount.querySelectorAll(".iz-ch input:checked")].map(i => i.value);
      const r = await fetch("/api/zones", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: $("iz-name").value, lat: draft.lat, lon: draft.lon, radius_km: +$("iz-rad").value, channels: ch }) }).then(r => r.json());
      if (!r.ok) { $("iz-msg").textContent = r.error; return; }
      draft = null; $("iz-form").hidden = true; $("iz-name").value = ""; load(); return;
    }
    const rm = t.closest("[data-zrm]");
    if (rm) { if (!confirm("Remove this watch zone?")) return; await fetch(`/api/zones/${encodeURIComponent(rm.dataset.zrm)}/remove`, { method: "POST" }); load(); return; }
    const zf = t.closest("[data-zfly]"); if (zf && map) { const [la, lo, r] = zf.dataset.zfly.split(",").map(Number); map.flyTo(la, lo, Math.max(3, 11 - Math.log2(r)), { pitch: 0 }); return; }
    const fl = t.closest("[data-fly]"); if (fl && map) { const [la, lo] = fl.dataset.fly.split(",").map(Number); map.flyTo(la, lo, 5, { pitch: 0 }); }
  });
  $("iz-rad").addEventListener("input", () => { $("iz-radv").textContent = $("iz-rad").value + " km"; draw(); });
  // LIVE TRACK geofence — browser only: livetrack.js dispatches "bucs:position"; nothing is sent anywhere
  function hav(a1, o1, a2, o2) { const r = Math.PI / 180, h = Math.sin((a2 - a1) * r / 2) ** 2 + Math.cos(a1 * r) * Math.cos(a2 * r) * Math.sin((o2 - o1) * r / 2) ** 2; return 12742 * Math.asin(Math.min(1, Math.sqrt(h))); }
  window.addEventListener("bucs:position", e => {
    if (!zon) return;
    const { lat, lon } = e.detail || {};
    for (const z of zon.zones) {
      const now = hav(z.lat, z.lon, lat, lon) <= z.radius_km;
      if (inside[z.id] !== undefined && inside[z.id] !== now) {
        const msg = `${now ? "You entered" : "You left"} ${z.name}`;
        try { logEvent(`<span class="tag">[zone]</span> ${esc(msg)} (LIVE TRACK, computed in this browser)`); } catch (x) { /* app.js not ready */ }
      }
      inside[z.id] = now;
    }
    renderZones();
  });
  let vis = false;
  if ("IntersectionObserver" in window) new IntersectionObserver(es => { vis = es[0].isIntersecting; if (vis) { if (!map) initMap(); load(); } }, { rootMargin: "300px" }).observe(mount);
  setInterval(() => { if (vis && !document.hidden) load(); }, 30000);
  window.addEventListener("bucs:zone-alert", () => load());
  window.WatchZones = { reload: load };
})();
