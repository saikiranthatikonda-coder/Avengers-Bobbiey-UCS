/* LIVE TRACK (v9.0) — real-time "where am I" for every MapLibre map in BUCS (global map, India,
   Telangana, Disaster Response). Uses the browser's own high-accuracy location stream
   (navigator.geolocation.watchPosition: GPS on phones/laptops with GPS, Wi-Fi/cell otherwise).
     · blue position dot that glides smoothly between fixes, heading cone, accuracy circle
     · FOLLOW keeps you centred; NAV VIEW is heading-up 3D (pitch 60°) for travelling
     · live speed, heading, accuracy (with an honest quality label), altitude, distance, trail
     · jump filter: a fix far worse than the last good one is not allowed to teleport the dot
     · optional screen wake lock while tracking, so the map stays on during a journey
   PRIVACY: coordinates stay in this browser tab — never sent to BUCS, never stored, never in a URL.
   API: window.LiveTrack.attach(map, {host, onState}) -> controller {start, stop, toggle, follow, nav, state} */
(function () {
  "use strict";
  const reduced = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const R = 6371008.8;
  const rad = d => d * Math.PI / 180, deg = r => r * 180 / Math.PI;
  function dist(a, b) {                                          // metres
    const dl = rad(b[1] - a[1]), dp = rad(b[0] - a[0]);
    const h = Math.sin(dp / 2) ** 2 + Math.cos(rad(a[0])) * Math.cos(rad(b[0])) * Math.sin(dl / 2) ** 2;
    return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
  }
  function bearing(a, b) {
    const y = Math.sin(rad(b[1] - a[1])) * Math.cos(rad(b[0]));
    const x = Math.cos(rad(a[0])) * Math.sin(rad(b[0])) - Math.sin(rad(a[0])) * Math.cos(rad(b[0])) * Math.cos(rad(b[1] - a[1]));
    return (deg(Math.atan2(y, x)) + 360) % 360;
  }
  function circle(lat, lon, m) {
    const ring = [], d = m / R;
    for (let k = 0; k <= 48; k++) {
      const b = k / 48 * 2 * Math.PI, la = rad(lat), lo = rad(lon);
      const la2 = Math.asin(Math.sin(la) * Math.cos(d) + Math.cos(la) * Math.sin(d) * Math.cos(b));
      const lo2 = lo + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(la), Math.cos(d) - Math.sin(la) * Math.sin(la2));
      ring.push([deg(lo2), deg(la2)]);
    }
    return { type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [ring] } };
  }
  const compass = h => h == null ? "" : ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"][Math.round(h / 22.5) % 16];
  const quality = a => a == null ? "—" : a <= 15 ? "GPS-grade" : a <= 60 ? "good" : a <= 250 ? "Wi-Fi / cell" : "approximate (city level)";
  const fc = f => ({ type: "FeatureCollection", features: f });

  function attach(map, o) {
    o = o || {};
    const host = o.host || map.getContainer();
    let watch = null, last = null, shown = null, anim = 0, follow = true, nav = false, trail = [], travelled = 0, fixes = 0,
      wake = null, err = "", startedAt = 0, heading = null, speed = null, lastGood = null;
    const panel = document.createElement("div");
    panel.className = "lt-panel"; panel.hidden = true;
    panel.innerHTML = `
      <div class="lt-head"><span class="lt-dot"></span><b>LIVE TRACK</b><span class="lt-q" data-lt="q">waiting for a fix…</span>
        <button type="button" data-lt="stop" title="Stop tracking" aria-label="Stop tracking">✕</button></div>
      <div class="lt-grid">
        <div><em>SPEED</em><b data-lt="spd">—</b></div><div><em>HEADING</em><b data-lt="hdg">—</b></div>
        <div><em>ACCURACY</em><b data-lt="acc">—</b></div><div><em>ALTITUDE</em><b data-lt="alt">—</b></div>
        <div><em>TRAVELLED</em><b data-lt="dst">0 m</b></div><div><em>FIXES</em><b data-lt="fx">0</b></div>
      </div>
      <div class="lt-act">
        <button type="button" data-lt="follow" aria-pressed="true" title="Keep the map centred on you">◎ FOLLOW</button>
        <button type="button" data-lt="nav" aria-pressed="false" title="Heading-up 3D view for travelling">➤ NAV VIEW</button>
        <button type="button" data-lt="clear" title="Clear the trail and distance">CLEAR TRAIL</button>
      </div>
      <div class="lt-note">Your position stays in this browser tab: never sent to BUCS, never stored.</div>`;
    host.appendChild(panel);
    const el = document.createElement("div");
    el.className = "lt-me"; el.innerHTML = `<span class="lt-cone"></span><span class="lt-core"></span>`;
    let marker = null;
    const $ = k => panel.querySelector(`[data-lt="${k}"]`);

    function ensureLayers() {
      if (map.getSource("lt-acc")) return;
      map.addSource("lt-acc", { type: "geojson", data: fc([]) });
      map.addSource("lt-trail", { type: "geojson", data: fc([]) });
      map.addLayer({ id: "lt-acc", type: "fill", source: "lt-acc", paint: { "fill-color": "#3b9bff", "fill-opacity": 0.13 } });
      map.addLayer({ id: "lt-acc-l", type: "line", source: "lt-acc", paint: { "line-color": "#3b9bff", "line-opacity": 0.55, "line-width": 1 } });
      map.addLayer({ id: "lt-trail", type: "line", source: "lt-trail", layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": "#00e5ff", "line-width": ["interpolate", ["linear"], ["zoom"], 4, 2, 16, 5], "line-opacity": 0.85 } });
    }
    function setAcc(lat, lon, a) { const s = map.getSource("lt-acc"); if (s) s.setData(fc(a ? [circle(lat, lon, a)] : [])); }
    function setTrail() {
      const s = map.getSource("lt-trail");
      if (s) s.setData(fc(trail.length > 1 ? [{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: trail.map(p => [p[1], p[0]]) } }] : []));
    }
    function moveCam(p, ms) {
      if (!follow) return;
      const moving = speed != null && speed > 1.5;
      const to = { center: [p[1], p[0]], duration: reduced ? 0 : Math.max(300, Math.min(1500, ms)), essential: true, easing: t => t };
      if (nav) Object.assign(to, { pitch: 62, zoom: Math.max(map.getZoom(), moving ? 17 : 16), bearing: heading != null ? heading : map.getBearing() });
      map.easeTo(to);
    }
    function glide(to, ms) {                                     // animate the dot between fixes
      cancelAnimationFrame(anim);
      const from = shown || to, t0 = performance.now(), dur = reduced ? 0 : Math.max(250, Math.min(1500, ms));
      const step = now => {
        const k = dur ? Math.min(1, (now - t0) / dur) : 1;
        shown = [from[0] + (to[0] - from[0]) * k, from[1] + (to[1] - from[1]) * k];
        marker.setLngLat([shown[1], shown[0]]);
        if (k < 1) anim = requestAnimationFrame(step);
      };
      anim = requestAnimationFrame(step);
    }
    function onFix(pos) {
      const c = pos.coords, p = [c.latitude, c.longitude], t = pos.timestamp || Date.now(), a = c.accuracy;
      // jump filter: a much worse fix right after a good one (e.g. Wi-Fi fallback indoors) must not teleport the dot
      if (lastGood && a > Math.max(150, lastGood.a * 4) && t - lastGood.t < 30000) { $("q").textContent = `ignored a ±${Math.round(a)} m fix (keeping the ±${Math.round(lastGood.a)} m one)`; return; }
      fixes++; err = "";
      const dt = last ? t - last.t : 1000;
      if (last) {
        const d = dist(last.p, p);
        if (d > Math.max(3, Math.min(a, last.a) * 0.5)) {        // real movement, not jitter
          travelled += d;
          if (c.heading == null || isNaN(c.heading)) heading = bearing(last.p, p);
        }
        speed = c.speed != null && !isNaN(c.speed) ? c.speed : dt > 0 ? d / (dt / 1000) : null;
      } else speed = c.speed != null && !isNaN(c.speed) ? c.speed : null;
      if (c.heading != null && !isNaN(c.heading) && (speed == null || speed > 0.5)) heading = c.heading;
      last = { p, t, a };
      if (a <= 100) lastGood = { p, t, a };
      if (a <= 80 && (!trail.length || dist(trail[trail.length - 1], p) > 4)) { trail.push(p); if (trail.length > 5000) trail.shift(); setTrail(); }
      if (!marker) { marker = new window.maplibregl.Marker({ element: el, rotationAlignment: "map", pitchAlignment: "map" }).setLngLat([p[1], p[0]]).addTo(map); shown = p; }
      glide(p, dt);
      el.classList.toggle("has-hdg", heading != null);
      el.style.setProperty("--hdg", (heading || 0) + "deg");
      setAcc(p[0], p[1], a);
      // in-page only (watch-zone enter/leave in incidents.js); never sent anywhere
      try { window.dispatchEvent(new CustomEvent("bucs:position", { detail: { lat: p[0], lon: p[1], acc: a } })); } catch (x) { /* old browser */ }
      if (fixes === 1) map.flyTo({ center: [p[1], p[0]], zoom: Math.max(map.getZoom(), a < 100 ? 16 : a < 1000 ? 13 : 10), essential: true, ...(reduced ? { duration: 0 } : {}) });
      else moveCam(p, dt);
      render(c);
    }
    function render(c) {
      const a = last && last.a;
      $("q").textContent = `${quality(a)}${last ? " · " + new Date(last.t).toLocaleTimeString() : ""}`;
      panel.classList.toggle("poor", a != null && a > 250);
      $("spd").textContent = speed == null ? "—" : `${(speed * 3.6).toFixed(speed * 3.6 < 10 ? 1 : 0)} km/h`;
      $("hdg").textContent = heading == null ? "—" : `${Math.round(heading)}° ${compass(heading)}`;
      $("acc").textContent = a == null ? "—" : `±${a < 10 ? a.toFixed(1) : Math.round(a)} m`;
      $("alt").textContent = c && c.altitude != null ? `${Math.round(c.altitude)} m${c.altitudeAccuracy ? ` ±${Math.round(c.altitudeAccuracy)}` : ""}` : "—";
      $("dst").textContent = travelled < 1000 ? `${Math.round(travelled)} m` : `${(travelled / 1000).toFixed(2)} km`;
      $("fx").textContent = fixes;
      if (o.onState) try { o.onState(state()); } catch (e) { /* ignore */ }
    }
    function onErr(e) {
      err = e.code === 1 ? "location permission denied — allow it in the browser's site settings" : e.code === 2 ? "position unavailable (no GPS / Wi-Fi fix)" : "no fix yet — still trying";
      $("q").textContent = err;
      panel.classList.add("poor");
      if (e.code === 1) stop(true);
    }
    async function lockScreen(on) {
      try {
        if (on && "wakeLock" in navigator && !wake) { wake = await navigator.wakeLock.request("screen"); wake.addEventListener("release", () => { wake = null; }); }
        if (!on && wake) { await wake.release(); wake = null; }
      } catch (e) { wake = null; }
    }
    document.addEventListener("visibilitychange", () => { if (!document.hidden && watch != null) lockScreen(true); });
    function start() {
      if (watch != null) return true;
      if (!("geolocation" in navigator)) { panel.hidden = false; $("q").textContent = "this browser has no location service"; return false; }
      ensureLayers();
      panel.hidden = false; startedAt = Date.now();
      watch = navigator.geolocation.watchPosition(onFix, onErr, { enableHighAccuracy: true, maximumAge: 0, timeout: 20000 });
      lockScreen(true);
      if (o.onState) o.onState(state());
      return true;
    }
    function stop(keepPanel) {
      if (watch != null) navigator.geolocation.clearWatch(watch);
      watch = null; cancelAnimationFrame(anim); lockScreen(false);
      if (!keepPanel) { panel.hidden = true; if (marker) { marker.remove(); marker = null; } setAcc(0, 0, 0); }
      if (nav) setNav(false);
      if (o.onState) o.onState(state());
    }
    function setFollow(on) { follow = on; const b = $("follow"); b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); if (on && last) moveCam(last.p, 600); }
    function setNav(on) {
      nav = on; const b = $("nav"); b.classList.toggle("on", on); b.setAttribute("aria-pressed", on);
      if (on) { setFollow(true); if (last) moveCam(last.p, 900); } else map.easeTo({ pitch: 0, bearing: 0, duration: reduced ? 0 : 700 });
    }
    panel.addEventListener("click", e => {
      const b = e.target.closest("[data-lt]"); if (!b) return;
      const k = b.dataset.lt;
      if (k === "stop") stop(); else if (k === "follow") setFollow(!follow); else if (k === "nav") setNav(!nav);
      else if (k === "clear") { trail = last ? [last.p] : []; travelled = 0; setTrail(); render(null); }
    });
    for (const ev of ["mousedown", "touchstart", "wheel"]) map.getCanvasContainer().addEventListener(ev, () => { if (follow && watch != null && !nav) setFollow(false); }, { passive: true });
    setFollow(true);
    function state() {
      return { on: watch != null, follow, nav, fixes, travelled_m: Math.round(travelled), accuracy_m: last ? Math.round(last.a) : null,
        speed_kmh: speed == null ? null : +(speed * 3.6).toFixed(1), heading: heading == null ? null : Math.round(heading), error: err || null,
        since: startedAt || null };
    }
    return { start, stop, toggle: () => (watch != null ? (stop(), false) : start()), follow: setFollow, nav: setNav, state, get on() { return watch != null; } };
  }

  window.LiveTrack = { attach, _dist: dist, _bearing: bearing };
})();
