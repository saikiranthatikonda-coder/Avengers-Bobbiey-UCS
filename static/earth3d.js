/* v9.18 · GOOGLE 3D EARTH + STREET VIEW + LOCATE ME, added to the Global Activity Map's satellite view.
   - 🛰 GOOGLE 3D: Google's photorealistic 3D tiles (Map Tiles API) in CesiumJS, with your own key (earth.py).
     No key: a setup card; the keyless 🌍 EARTH / TODAY / ◉ LIVE modes keep working.
   - 👁 STREET VIEW: Google Street View at the map centre (Maps Embed API with your key; without a key it
     opens Google Maps' own Street View in a new tab).
   - 📍 LOCATE ME: this device's own GPS position, drawn on whichever view is showing.
   Your position stays in this browser. Google requires its logo and data credits on screen; Cesium shows them. */
(function () {
  "use strict";
  const CES = "https://cdn.jsdelivr.net/npm/cesium@1.148.1/Build/Cesium/";
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let cfg = null, viewer = null, cesP = null, ov = null, you = null;

  async function config(force) {
    if (cfg && !force) return cfg;
    try { cfg = await (await fetch("/api/earth")).json(); } catch (e) { cfg = { google: false }; }
    return cfg;
  }
  function loadCesium() {
    if (window.Cesium) return Promise.resolve(window.Cesium);
    if (cesP) return cesP;
    window.CESIUM_BASE_URL = CES;
    const l = document.createElement("link"); l.rel = "stylesheet"; l.href = CES + "Widgets/widgets.css"; document.head.appendChild(l);
    cesP = new Promise((res, rej) => {
      const s = document.createElement("script"); s.src = CES + "Cesium.js"; s.async = true;
      s.onload = () => window.Cesium ? res(window.Cesium) : rej(new Error("Cesium missing"));
      s.onerror = () => { cesP = null; rej(new Error("could not load CesiumJS (offline?)")); };
      document.head.appendChild(s);
    });
    return cesP;
  }
  // where the satellite map is looking (falls back to the dashboard location)
  function center() {
    const st = window.GlobalMap && window.GlobalMap.state;
    if (st && st.sat) return { lat: st.sat.lat, lon: st.sat.lon, zoom: st.sat.zoom };
    const g = window._geo || {};
    return { lat: g.lat || 0, lon: g.lon || 0, zoom: g.lat != null ? 14 : 2 };
  }
  const rangeFor = z => Math.min(2.2e7, Math.max(350, 6.4e7 / Math.pow(2, z || 2)));

  function overlay(satv) {
    if (ov && ov.isConnected) return ov;
    ov = document.createElement("div");
    ov.className = "e3-ov"; ov.hidden = true;
    ov.innerHTML = `<div class="e3-view" id="e3-view"></div>
      <div class="e3-bar">
        <span class="e3-tag" id="e3-tag">🛰 GOOGLE 3D</span>
        <button type="button" class="gm-btn" data-e3="me" title="Fly to this device's own GPS position">📍 LOCATE ME</button>
        <button type="button" class="gm-btn" data-e3="sv" title="Street View here">👁 STREET VIEW</button>
        <button type="button" class="gm-btn" data-e3="tilt" title="Tilt between top-down and a 45° view">◢ TILT</button>
        <button type="button" class="gm-btn" data-e3="forget" title="Remove your Google key from this PC">⚿ REMOVE KEY</button>
        <button type="button" class="gm-btn e3-x" data-e3="close" title="Back to the keyless EARTH globe at this spot">✕ BACK TO EARTH</button>
      </div>
      <div class="e3-msg" id="e3-msg" aria-live="polite"></div>`;
    satv.appendChild(ov);
    ov.addEventListener("click", e => {
      const b = e.target.closest("[data-e3]"); if (!b) return;
      const a = b.dataset.e3;
      if (a === "close") close3d();
      else if (a === "me") locateMe();
      else if (a === "sv") streetView();
      else if (a === "tilt") tilt();
      else if (a === "save") saveKey();
      else if (a === "forget") forgetKey();
    });
    return ov;
  }
  const msg = (t, cls) => { const m = ov && ov.querySelector("#e3-msg"); if (m) { m.textContent = t || ""; m.className = "e3-msg " + (cls || ""); } };

  function setupCard() {
    ov.classList.add("e3-nokey");
    const v = ov.querySelector("#e3-view");
    if (viewer) { try { viewer.destroy(); } catch (e) { /* gone */ } viewer = null; }
    const origin = location.origin;
    v.innerHTML = `<div class="e3-setup">
      <div class="e3-k">🛰 GOOGLE PHOTOREALISTIC 3D · ONE-TIME SETUP</div>
      <h4>See real 3D cities, like Google Earth, inside this map.</h4>
      <p>Google's 3D data needs your own free Google Cloud API key (Google gives a free monthly allowance; a billing account must be on the project). BUCS can't create it for you.</p>
      <ol>
        <li>Open <b>console.cloud.google.com</b> and pick or create a project with billing turned on.</li>
        <li>Enable <b>Map Tiles API</b> (and <b>Maps Embed API</b> for Street View).</li>
        <li>Credentials → <b>Create credentials → API key</b>. Restrict it to websites: <code>${esc(origin)}/*</code></li>
        <li>Paste it here and press TEST &amp; SAVE. It is stored only on this PC.</li>
      </ol>
      ${cfg && cfg.google && !cfg.key ? `<p class="e3-note">Google 3D is set up on the commander's dashboard.</p>` : `
      <div class="e3-form"><input id="e3-key" type="password" autocomplete="off" spellcheck="false" placeholder="AIza…" aria-label="Google API key"/>
      <button type="button" class="gm-btn" data-e3="save">TEST &amp; SAVE</button></div>`}
      <p class="e3-note">Until then, 🌍 EARTH (satellite imagery on real terrain with 3D buildings), TODAY (NASA's pass from today) and ◉ LIVE (newest weather-satellite frame, radar and nearby webcams) need no key.</p>
    </div>`;
  }
  async function saveKey() {
    const inp = ov.querySelector("#e3-key"); if (!inp) return;
    msg("checking the key with Google…");
    let r;
    try {
      r = await (await fetch("/api/earth/key", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ key: inp.value.trim(), origin: location.origin }) })).json();
    } catch (e) { r = { ok: false, error: "BUCS did not answer" }; }
    inp.value = "";
    if (!r.ok) { msg("✕ " + (r.error || "key refused"), "bad"); return; }
    msg("✓ key works · loading Google 3D…", "ok");
    await config(true);
    open3d();
  }
  async function forgetKey() {
    const r = await fetch("/api/earth/key", { method: "DELETE" }).then(x => x.json()).catch(() => ({ ok: false, error: "BUCS did not answer" }));
    if (r.ok === false) { msg("✕ key not removed: " + (r.error || "refused"), "bad"); return; }
    await config(true); setupCard(); msg("key removed from this PC", "ok");
  }

  async function open3d() {
    const satv = document.getElementById("gm-satv"); if (!satv) return;
    overlay(satv).hidden = false;
    document.querySelectorAll("#gm-satv [data-sm]").forEach(b => b.classList.toggle("on", b.dataset.sm === "google3d"));
    await config();
    if (!cfg.google || !cfg.key) { setupCard(); return; }
    const c = center();
    if (viewer) { flyTo(c.lat, c.lon, rangeFor(c.zoom)); return; }
    const v = ov.querySelector("#e3-view"); v.innerHTML = "";
    ov.classList.remove("e3-nokey");
    msg("loading Google photorealistic 3D…");
    try {
      const C = await loadCesium();
      C.GoogleMaps.defaultApiKey = cfg.key;
      viewer = new C.Viewer(v, { globe: false, baseLayer: false, baseLayerPicker: false, geocoder: false, homeButton: false,
        sceneModePicker: false, navigationHelpButton: false, animation: false, timeline: false, fullscreenButton: false,
        infoBox: false, selectionIndicator: false, requestRenderMode: true, maximumRenderTimeChange: Infinity });
      viewer.scene.skyAtmosphere.show = true;
      viewer.scene.backgroundColor = C.Color.fromCssColorString("#000206");
      const ts = await C.createGooglePhotorealistic3DTileset();
      viewer.scene.primitives.add(ts);
      ts.tileFailed && ts.tileFailed.addEventListener(() => msg("some Google tiles failed to load (network or key quota)", "warn"));
      flyTo(c.lat, c.lon, rangeFor(c.zoom), 0);
      msg("");
    } catch (e) {
      msg("✕ Google 3D could not start: " + (e && e.message || e), "bad");
    }
  }
  function flyTo(lat, lon, range, dur) {
    if (!viewer) return;
    const C = window.Cesium;
    const sphere = new C.BoundingSphere(C.Cartesian3.fromDegrees(lon, lat, 0), 50);
    viewer.camera.flyToBoundingSphere(sphere, { offset: new C.HeadingPitchRange(0, C.Math.toRadians(-40), range),
      duration: reduced ? 0 : (dur == null ? 2.2 : dur) });
    viewer.scene.requestRender();
  }
  function camCenter() {
    if (!viewer) return center();
    const C = window.Cesium, sc = viewer.scene;
    const mid = new C.Cartesian2(sc.canvas.clientWidth / 2, sc.canvas.clientHeight / 2);
    let p = null;
    try { p = sc.pickPosition(mid); } catch (e) { p = null; }
    const carto = C.Cartographic.fromCartesian(p || viewer.camera.positionWC);
    const h = viewer.camera.positionCartographic.height;
    return { lat: C.Math.toDegrees(carto.latitude), lon: C.Math.toDegrees(carto.longitude), zoom: Math.max(2, Math.min(18.5, Math.log2(6.4e7 / Math.max(h, 50)))) };
  }
  function tilt() {
    if (!viewer) return;
    const c = camCenter(), C = window.Cesium;
    const pitch = viewer.camera.pitch < C.Math.toRadians(-70) ? -40 : -89;
    const sphere = new C.BoundingSphere(C.Cartesian3.fromDegrees(c.lon, c.lat, 0), 50);
    viewer.camera.flyToBoundingSphere(sphere, { offset: new C.HeadingPitchRange(viewer.camera.heading, C.Math.toRadians(pitch), rangeFor(c.zoom)), duration: reduced ? 0 : 1.2 });
  }
  function close3d() {
    const c = viewer ? camCenter() : null;
    if (ov) ov.hidden = true;
    const map = window.GlobalMap && window.GlobalMap._satMap && window.GlobalMap._satMap();
    if (c && map) map.jumpTo({ center: [c.lon, c.lat], zoom: c.zoom });
    const st = window.GlobalMap && window.GlobalMap.state;
    const cur = st && st.sat ? st.sat.mode : "earth";
    document.querySelectorAll("#gm-satv [data-sm]").forEach(b => b.classList.toggle("on", b.dataset.sm === cur));
  }

  function gps() {
    return new Promise((res, rej) => {
      if (!navigator.geolocation) return rej(new Error("this browser has no location service"));
      if (!window.isSecureContext) return rej(new Error("browsers only share GPS over https or on this PC itself (http://127.0.0.1)"));
      navigator.geolocation.getCurrentPosition(p => res(p.coords), e => rej(new Error(e.code === 1 ? "location permission was declined" : "no position fix yet")),
        { enableHighAccuracy: true, timeout: 15000, maximumAge: 30000 });
    });
  }
  async function locateMe() {
    msg("📍 asking this device for its position…");
    try {
      const co = await gps();
      const acc = Math.round(co.accuracy);
      if (viewer) {
        const C = window.Cesium;
        if (you) viewer.entities.remove(you);
        you = viewer.entities.add({ position: C.Cartesian3.fromDegrees(co.longitude, co.latitude, 2),
          point: { pixelSize: 14, color: C.Color.fromCssColorString("#00d9ff"), outlineColor: C.Color.WHITE, outlineWidth: 2, disableDepthTestDistance: Number.POSITIVE_INFINITY },
          label: { text: "YOU", font: "600 13px Rajdhani, sans-serif", pixelOffset: new C.Cartesian2(0, -22), fillColor: C.Color.WHITE,
            showBackground: true, backgroundColor: C.Color.fromCssColorString("#02060d").withAlpha(0.8), disableDepthTestDistance: Number.POSITIVE_INFINITY } });
        flyTo(co.latitude, co.longitude, Math.max(400, Math.min(4000, acc * 6)));
      } else if (window.GlobalMap && window.GlobalMap.myLocation) {
        await window.GlobalMap.myLocation();
      }
      msg(`📍 you are here · this device's GPS · ±${acc.toLocaleString()} m`, "ok");
      window.dispatchEvent(new CustomEvent("bucs:device-fix", { detail: { lat: co.latitude, lon: co.longitude, accuracy: co.accuracy } }));
    } catch (e) { msg("📍 " + e.message, "warn"); }
  }

  async function streetView() {
    const c = viewer ? camCenter() : center();
    await config();
    const lat = (+c.lat).toFixed(6), lon = (+c.lon).toFixed(6);
    if (!(cfg.google && cfg.key && cfg.street_view)) {
      window.open(`https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${lat},${lon}`, "_blank", "noopener");
      return;
    }
    const satv = document.getElementById("gm-satv"); if (!satv) return;
    let sv = satv.querySelector(".e3-sv");
    if (!sv) {
      sv = document.createElement("div"); sv.className = "e3-sv";
      sv.innerHTML = `<div class="e3-sv-bar"><span class="e3-tag">👁 STREET VIEW · Google</span><button type="button" class="gm-btn" data-sv="x">✕ CLOSE</button></div><iframe title="Google Street View" loading="lazy" allowfullscreen referrerpolicy="strict-origin-when-cross-origin"></iframe>`;
      sv.querySelector("[data-sv]").addEventListener("click", () => { sv.hidden = true; sv.querySelector("iframe").src = "about:blank"; });
      satv.appendChild(sv);
    }
    sv.hidden = false;
    sv.querySelector("iframe").src = `https://www.google.com/maps/embed/v1/streetview?key=${encodeURIComponent(cfg.key)}&location=${lat},${lon}&radius=200&fov=90`;
  }

  // attach to the satellite view once the Global Activity Map has drawn it
  function attach() {
    const satv = document.getElementById("gm-satv");
    const modes = satv && satv.querySelector(".gm-sat-modes");
    const ctl = satv && satv.querySelector(".gm-sat-ctl");
    if (!modes || !ctl) return false;
    if (!modes.querySelector('[data-sm="google3d"]')) {
      const b = document.createElement("button");
      b.type = "button"; b.dataset.sm = "google3d"; b.className = "e3-mode"; b.textContent = "🛰 GOOGLE 3D";
      b.title = "Google's photorealistic 3D cities (your own Google key)";
      modes.insertBefore(b, modes.children[1] || null);
      // capture phase: Google 3D is handled here, not by the MapLibre mode switcher
      modes.addEventListener("click", e => {
        const t = e.target.closest("[data-sm]"); if (!t) return;
        if (t.dataset.sm === "google3d") { e.stopPropagation(); e.preventDefault(); open3d(); }
        else if (ov && !ov.hidden) close3d();
      }, true);
    }
    if (!ctl.querySelector('[data-e3x="me"]')) {
      const mk = (k, label, title, fn) => { const b = document.createElement("button"); b.type = "button"; b.className = "gm-btn"; b.dataset.e3x = k; b.textContent = label; b.title = title; b.addEventListener("click", fn); return b; };
      ctl.insertBefore(mk("me", "📍 LOCATE ME", "This device's own GPS position (stays in this browser)", () => { overlay(satv); locateMe(); }), ctl.children[3] || null);
      ctl.insertBefore(mk("sv", "👁 STREET VIEW", "Google Street View at the map centre", streetView), ctl.children[4] || null);
    }
    overlay(satv);
    return true;
  }
  if (!attach()) {
    const mo = new MutationObserver(() => { if (attach()) mo.disconnect(); });
    mo.observe(document.body, { childList: true, subtree: true });
    setTimeout(() => mo.disconnect(), 120000);
  }
  window.Earth3D = { open: open3d, close: close3d, locateMe, streetView, config };
})();
