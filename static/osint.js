/* WORLD MONITOR · OSINT · v9.2 — open-source intelligence, correlated with BUCS's live data.
   Data: GET /api/osint (osint.py) every 30 s while visible; cables GeoJSON once (/api/osint/cables).
   Map: static/immersivemap.js (DARK default, every imagery mode). Military aircraft (adsb.lol), submarine
   cables (TeleGeography), cable-risk events, GDELT news pulse + surge, country risk index, live news TV. */
(function () {
  "use strict";
  const mount = document.getElementById("osint-mount");
  if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safe = u => (typeof u === "string" && /^https?:\/\/[^\s"'<>]+$/.test(u) ? u : null);
  const ago = t => { if (!t) return "—"; const s = Math.max(0, Date.now() / 1000 - t); return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : `${(s / 3600).toFixed(1)} h ago`; };
  const ROLE_C = { tanker: "#ffd84d", "ISR / recon": "#ff3b5c", AWACS: "#ff8c42", transport: "#4dd2ff", fighter: "#b07cff", helicopter: "#39ff9f", trainer: "#8fa3b0", "VIP / liaison": "#ffffff", other: "#6b94b4" };
  const TOPIC_C = { conflict: "#ff3b5c", protest: "#ff8c42", cyber: "#b07cff", disaster: "#ffd84d", energy: "#39ff9f" };
  let data = null, tab = (() => { try { return localStorage.getItem("osint.tab") || "pulse"; } catch (e) { return "pulse"; } })(), map = null, cablesOn = true, milOn = true;
  mount.innerHTML = `
  <div class="bs-card ft-card os-card" id="os-card">
    <div class="ft-head">
      <div class="ft-head-txt">
        <div class="ft-kicker">WORLD MONITOR · OPEN-SOURCE INTELLIGENCE · LIVE · EVERY ITEM SOURCED</div>
        <div class="bs-title">OSINT THEATRE</div>
        <div class="bs-sub" id="os-sub">connecting to adsb.lol · GDELT · TeleGeography…</div>
      </div>
      <div class="ft-actions"><button class="cmd-btn" id="os-ask" type="button" title="Ask DOOM for an intelligence brief">INTEL BRIEF</button></div>
    </div>
    <div class="os-stats" id="os-stats"></div>
    <div class="os-main">
      <div class="os-mapcol">
        <div class="os-map" id="os-map"></div>
        <div class="dim-bar os-tog">
          <span class="dim-lab">LAYERS</span>
          <button type="button" data-ol="mil" class="on" aria-pressed="true">✈ MILITARY AIR</button>
          <button type="button" data-ol="cables" class="on" aria-pressed="true">〰 SUBMARINE CABLES</button>
          <span class="dim-lab">GO</span>
          <button type="button" data-og="Middle East">MIDDLE EAST</button><button type="button" data-og="Europe">EUROPE</button>
          <button type="button" data-og="Indo-Pacific">INDO-PACIFIC</button><button type="button" data-og="world">WORLD</button>
        </div>
      </div>
      <div class="os-side">
        <div class="ft-tabs os-tabs" role="tablist">
          ${[["pulse", "NEWS PULSE"], ["risk", "RISK INDEX"], ["mil", "MILITARY AIR"], ["cables", "CABLES"], ["tv", "LIVE TV"]].map(([k, l]) =>
            `<button type="button" role="tab" data-ot="${k}">${l}</button>`).join("")}
        </div>
        <div class="os-pane" id="os-pane"><div class="tf-empty">loading…</div></div>
      </div>
    </div>
    <div class="ft-note" id="os-src"></div>
  </div>`;
  const $ = id => document.getElementById(id);

  function spark(vals, col) {
    if (!vals || vals.length < 2) return "";
    const mx = Math.max(...vals) || 1, w = 90, h = 22;
    const pts = vals.map((v, i) => `${(i / (vals.length - 1) * w).toFixed(1)},${(h - v / mx * h).toFixed(1)}`).join(" ");
    return `<svg class="os-spark" viewBox="0 0 ${w} ${h}" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="${col}" stroke-width="1.4"/></svg>`;
  }
  function stats(d) {
    const m = d.military, cr = d.cables.at_risk || [], top = d.risk.countries[0];
    const surges = Object.entries(d.pulse).filter(([, v]) => v.surge && v.surge.ratio >= 1.3);
    // nothing read yet is "—", never "0 · all normal"
    const all = d.pulse_meta.topics.length, trend = Object.values(d.pulse).filter(v => v.surge && v.surge.ratio).length, read = Object.values(d.pulse).filter(v => v.fetched_at).length;
    $("os-stats").innerHTML = [
      [m.status === "ok" ? m.airborne : "—", "MILITARY AIRBORNE", m.emergencies && m.emergencies.length ? `${m.emergencies.length} squawking emergency` : `${Object.keys(m.by_theatre || {}).length} theatres`, m.emergencies && m.emergencies.length ? "crit" : ""],
      [trend ? surges.length : "—", "NEWS SURGES", surges.map(([k, v]) => `${v.label} ×${v.surge.ratio}`).join(" · ") || (trend === all ? "coverage at normal levels" : trend ? `normal in ${trend} of ${all} topics` : "waiting for GDELT"), surges.length ? "high" : ""],
      [top ? top.score : "—", "TOP RISK", top ? `${top.country} · ${top.level}${(d.risk.unread || []).length ? " · without news yet" : ""}` : "building from live signals", top && top.score >= 70 ? "high" : ""],
      [d.cables.count ? cr.length : "—", "CABLES AT RISK", cr.length ? `${cr[0].n_cables} cable${cr[0].n_cables === 1 ? "" : "s"} near ${cr[0].event}`.slice(0, 60) : d.cables.count ? `${d.cables.count} cables watched` : "cable map not read yet", cr.length ? "crit" : ""],
      [read ? d.hotspots.length : "—", "HOTSPOTS", d.hotspots.slice(0, 3).map(h => h.country).join(" · ") || (read ? "no country stands out" : "waiting for GDELT"), ""],
    ].map(([n, l, s, c]) => `<div class="ft-stat ${c}"><b>${esc(n)}</b><span>${esc(l)}</span><small>${esc(s)}</small></div>`).join("");
  }
  function pane() {
    mount.querySelectorAll("[data-ot]").forEach(b => { const on = b.dataset.ot === tab; b.classList.toggle("on", on); b.setAttribute("aria-selected", on); });
    const d = data; if (!d) return;
    let h = "";
    if (tab === "pulse") {
      const next = d.pulse_meta.next_try ? Math.max(1, Math.ceil((d.pulse_meta.next_try - Date.now() / 1000) / 60)) : 0;
      const why = v => !v.error ? "no headlines yet" : (/429/.test(v.error) ? "GDELT is busy: too many requests from this network." : `GDELT gave no answer (${v.error}).`) + (next ? ` Next try in ${next} min.` : "");
      const word = { error: "no answer", stale: "older", cached: "saved", ok: "no trend yet" };
      h = d.pulse_meta.topics.map(t => {
        const v = d.pulse[t.key] || {}, s = v.surge || {}, col = TOPIC_C[t.key];
        const arts = (v.articles || []).slice(0, 3);
        return `<div class="os-topic" style="--c:${col}"><div class="os-th"><b>${esc(t.label)}</b>${s.ratio ? `<span class="os-surge ${s.ratio >= 1.3 ? "up" : s.ratio <= 0.8 ? "down" : ""}">${s.ratio >= 1 ? "▲" : "▼"} ×${s.ratio} vs 3-day avg</span>` : `<span class="os-surge">${esc(word[v.status] || v.status || "pending")}</span>`}${spark(s.spark, col)}</div>
          ${arts.map(a => `<a class="os-art" ${safe(a.url) ? `href="${esc(a.url)}" target="_blank" rel="noopener noreferrer"` : ""}><span>${esc(a.title)}</span><small>${esc(a.domain || "")} · ${esc(a.country || "")} · ${ago(a.ts)}</small></a>`).join("") || `<div class="tf-empty">${esc(why(v))}</div>`}</div>`;
      }).join("") + `<div class="os-hot"><div class="pv-h">HOTSPOTS · COUNTRIES IN THE HEADLINES (24 H)</div>${d.hotspots.map(x => `<span>${esc(x.country)} <b>${x.n}</b></span>`).join("") || "<i>none yet</i>"}</div>`;
    } else if (tab === "risk") {
      h = `<div class="os-note">${esc(d.risk.note)}. Conflict ×3 and protest ×2 headlines are scaled by how unusual they are for that country (${d.risk.baseline_days >= 3 ? `vs its own ${d.risk.baseline_days}-day average` : "by their share of its headlines, until 3 days of history exist"}); internet outages ×2, disaster alerts ×1.5, other headlines ×0.3. The scale is fixed: one alert alone is 7, eight conflict headlines are 70.</div>` +
        (d.risk.countries.map(r => `<div class="os-risk ${r.level.toLowerCase()}"><b>${esc(r.country)}</b><i style="--w:${r.score}%"></i><em>${r.score}</em>
          <small>${Object.entries(r.factors).map(([k, v]) => `${v} ${esc(k)}`).join(" · ")}</small></div>`).join("") || `<div class="tf-empty">waiting for the news pulse and disaster feeds</div>`);
    } else if (tab === "mil") {
      const m = d.military, mx = Math.max(1, ...Object.values(m.by_theatre || {}), ...Object.values(m.by_role || {}));
      const bars = o => Object.entries(o || {}).map(([k, v]) => `<div class="os-bar"><span>${esc(k)}</span><i style="--w:${v / mx * 100}%;--c:${ROLE_C[k] || "#4dd2ff"}"></i><b>${v}</b></div>`).join("");
      h = `<div class="os-note">${esc(m.note)} · ${esc(m.source)} · ${ago(m.fetched_at)}</div>
        <div class="pv-h">BY THEATRE (AIRBORNE)</div>${bars(m.by_theatre)}<div class="pv-h">BY ROLE</div>${bars(m.by_role)}
        <div class="pv-h">EMERGENCY SQUAWKS</div>${(m.emergencies || []).map(e => `<div class="os-em">⚠ ${esc(e.cs || e.hex)} ${esc(e.type || "")} · ${esc(e.emergency)} · ${esc(e.theatre)}</div>`).join("") || `<div class="tf-empty">none: no military aircraft is squawking 7500/7600/7700</div>`}`;
    } else if (tab === "cables") {
      const c = d.cables;
      h = `<div class="os-note">${c.count || "—"} submarine cables · ${esc(c.source)} · watching M6+ earthquakes and high-severity disasters within ${c.risk_km} km of a cable route.</div>` +
        ((c.at_risk || []).map(r => `<button type="button" class="os-cr" data-fly="${r.lat},${r.lon}"><b>${esc(r.event)}</b><small>${esc(r.severity || "")} · ${esc(r.source || "")} · ${ago(r.time)}</small>
          <span>${r.cables.map(x => `${esc(x.name)} (${x.km} km)`).join(" · ")}${r.n_cables > r.cables.length ? ` +${r.n_cables - r.cables.length}` : ""}</span></button>`).join("") || `<div class="tf-empty">no severe event is near a cable route right now</div>`);
    } else if (tab === "tv") {
      h = `<div class="os-note">Official live streams via YouTube's privacy-enhanced player (youtube-nocookie.com). Nothing plays until you pick a channel. If a channel isn't live, YouTube says so in the player.</div>
        <div class="os-ch">${d.tv.map(c => `<button type="button" data-tv="${esc(c.channel)}">${esc(c.name)}</button>`).join("")}</div><div class="os-tv" id="os-tv"></div>`;
    }
    $("os-pane").innerHTML = h;
  }
  function src(d) {
    $("os-src").innerHTML = `Sources: <a href="https://adsb.lol/" target="_blank" rel="noopener">adsb.lol</a> (military ADS-B, ${esc(d.military.status)}) · <a href="https://www.gdeltproject.org/" target="_blank" rel="noopener">GDELT</a> (news pulse, ${esc(d.pulse_meta.status)}, ${ago(d.pulse_meta.fetched_at)}) · <a href="https://www.submarinecablemap.com/" target="_blank" rel="noopener">TeleGeography</a> (cables, ${esc(d.cables.status)}) · BUCS disaster and outage feeds. Polled only while this panel is on screen or an agent asks.`;
    const st = (s, at) => s === "ok" ? "updated " + ago(at) : s === "cached" ? `saved ${ago(at)} · refreshing…` : s;
    $("os-sub").textContent = `military air ${st(d.military.status, d.military.fetched_at)} · news pulse ${st(d.pulse_meta.status, d.pulse_meta.fetched_at)} · ${d.headlines.length} headlines tracked`;
  }
  function drawMap() {
    if (!map || !map.ready || !data) return;
    const M = map.map, m = data.military;
    M.getSource("os-mil").setData({ type: "FeatureCollection", features: milOn ? (m.rows || []).filter(r => !r.ground).map(r => ({ type: "Feature",
      properties: { cs: r.cs || r.hex, t: r.type || "", role: r.role, alt: r.alt_ft, gs: r.gs_kt, th: r.theatre, hex: r.hex, c: ROLE_C[r.role] || "#6b94b4", em: r.emergency ? 1 : 0 },
      geometry: { type: "Point", coordinates: [r.lon, r.lat] } })) : [] });
    M.getSource("os-risk").setData({ type: "FeatureCollection", features: (data.cables.at_risk || []).map(r => ({ type: "Feature", properties: { t: r.event, n: r.n_cables }, geometry: { type: "Point", coordinates: [r.lon, r.lat] } })) });
    M.setLayoutProperty("os-cables", "visibility", cablesOn ? "visible" : "none");
  }
  function initMap() {
    if (!window.ImmersiveMap) return;
    map = window.ImmersiveMap.create($("os-map"), { key: "osint", mode: "dark", modes: ["dark", "sat", "hybrid", "night", "topo", "live"], home: { lat: 25, lon: 45, zoom: 1.3 }, minZoom: 0.8, maxZoom: 12, compact: true });
    map.on("ready", async M => {
      const fc = { type: "FeatureCollection", features: [] };
      M.addSource("os-cables", { type: "geojson", data: fc });
      M.addSource("os-mil", { type: "geojson", data: fc });
      M.addSource("os-risk", { type: "geojson", data: fc });
      M.addLayer({ id: "os-cables", type: "line", source: "os-cables", paint: { "line-color": ["coalesce", ["get", "color"], "#00d9ff"], "line-opacity": 0.45, "line-width": ["interpolate", ["linear"], ["zoom"], 1, 0.6, 6, 1.6] } });
      M.addLayer({ id: "os-risk-h", type: "circle", source: "os-risk", paint: { "circle-color": "rgba(255,59,92,0.15)", "circle-radius": 26, "circle-stroke-color": "#ff3b5c", "circle-stroke-width": 1.5 } });
      M.addLayer({ id: "os-mil", type: "circle", source: "os-mil", paint: { "circle-color": ["get", "c"], "circle-radius": ["interpolate", ["linear"], ["zoom"], 1, 2.6, 6, 5],
        "circle-stroke-color": ["case", ["==", ["get", "em"], 1], "#ff3b5c", "rgba(0,0,0,0.7)"], "circle-stroke-width": ["case", ["==", ["get", "em"], 1], 3, 0.8] } });
      M.on("click", "os-mil", e => { const p = e.features[0].properties;
        map.popup(e.lngLat, `<div class="rm-card"><div class="rm-card-k" style="color:${esc(p.c)}">MILITARY · ${esc(p.role).toUpperCase()} · ${esc(p.th)}</div><div class="rm-card-t">${esc(p.cs)}</div>
          <dl><div><dt>TYPE</dt><dd>${esc(p.t || "—")}</dd></div><div><dt>ALTITUDE</dt><dd>${p.alt != null && p.alt !== "null" ? esc(p.alt) + " ft" : "—"}</dd></div><div><dt>SPEED</dt><dd>${p.gs != null && p.gs !== "null" ? Math.round(p.gs) + " kt" : "—"}</dd></div><div><dt>ICAO</dt><dd>${esc(p.hex)}</dd></div></dl>
          <div class="rm-card-s">adsb.lol community ADS-B · position as broadcast</div><div class="rm-card-act">${/^[0-9a-f]{6}$/i.test(p.hex) ? `<a href="https://globe.adsb.lol/?icao=${esc(p.hex)}" target="_blank" rel="noopener">TRACK ON ADSB.LOL ↗</a>` : ""}</div></div>`); });
      M.on("click", "os-cables", e => { const p = e.features[0].properties; map.popup(e.lngLat, `<div class="rm-card"><div class="rm-card-k">SUBMARINE CABLE</div><div class="rm-card-t">${esc(p.name)}</div><div class="rm-card-s">TeleGeography Submarine Cable Map</div></div>`); });
      for (const l of ["os-mil", "os-cables"]) { M.on("mouseenter", l, () => { M.getCanvas().style.cursor = "pointer"; }); M.on("mouseleave", l, () => { M.getCanvas().style.cursor = ""; }); }
      try { const r = await fetch("/api/osint/cables"); if (r.ok) M.getSource("os-cables").setData(await r.json()); } catch (e) { /* shown in the source line */ }
      drawMap();
    });
  }
  const GO = { "Middle East": [29, 44, 3.2], Europe: [50, 15, 3], "Indo-Pacific": [15, 120, 2.6], world: [25, 45, 1.3] };
  mount.addEventListener("click", e => {
    const t = e.target.closest("[data-ot]"); if (t) { tab = t.dataset.ot; try { localStorage.setItem("osint.tab", tab); } catch (x) { /* private mode */ } pane(); return; }
    const l = e.target.closest("[data-ol]");
    if (l) { const on = l.getAttribute("aria-pressed") !== "true"; l.classList.toggle("on", on); l.setAttribute("aria-pressed", on); if (l.dataset.ol === "mil") milOn = on; else cablesOn = on; drawMap(); return; }
    const g = e.target.closest("[data-og]"); if (g && map) { const [la, lo, z] = GO[g.dataset.og]; map.flyTo(la, lo, z, { pitch: 0 }); return; }
    const f = e.target.closest("[data-fly]"); if (f && map) { const [la, lo] = f.dataset.fly.split(",").map(Number); map.flyTo(la, lo, 5, { pitch: 30 }); return; }
    const tv = e.target.closest("[data-tv]");
    if (tv && /^UC[\w-]{22}$/.test(tv.dataset.tv)) {
      mount.querySelectorAll("[data-tv]").forEach(b => b.classList.toggle("on", b === tv));
      $("os-tv").innerHTML = `<iframe src="https://www.youtube-nocookie.com/embed/live_stream?channel=${tv.dataset.tv}&autoplay=1&mute=1" title="${esc(tv.textContent)} live" allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen referrerpolicy="strict-origin-when-cross-origin"></iframe>`;
    }
  });
  $("os-ask").addEventListener("click", () => {
    const inp = document.getElementById("ask-input"); if (!inp) return;
    inp.value = "@doom give me an OSINT intelligence brief: military air activity, news surges, country risk and anything near submarine cables";
    inp.dispatchEvent(new Event("input", { bubbles: true }));
    document.getElementById("ask-form")?.scrollIntoView({ behavior: "smooth", block: "center" }); inp.focus();
  });
  async function load() {
    try {
      const r = await fetch("/api/osint", { cache: "no-store" }); data = await r.json();
      stats(data); src(data); if (tab !== "tv" || !$("os-tv")) pane(); drawMap();
      // first minutes: GDELT topics arrive one by one (rate-limited) → re-poll quickly until everything is in
      const pending = ["pending", "cached"].includes(data.military.status) || ["pending", "cached"].includes(data.pulse_meta.status) || Object.keys(data.pulse).length < 5;
      clearTimeout(window._osFast); if (pending && vis) window._osFast = setTimeout(load, 8000);
    } catch (e) { $("os-sub").textContent = "OSINT feeds unavailable · " + e.message; }
  }
  let vis = false;
  if ("IntersectionObserver" in window) new IntersectionObserver(es => { vis = es[0].isIntersecting; if (vis) { if (!map) initMap(); load(); } }, { rootMargin: "300px" }).observe(mount);
  else { vis = true; initMap(); load(); }
  setInterval(() => { if (vis && !document.hidden) load(); }, 30000);
  window.OsintTheatre = { reload: load, tab: t => { tab = t; pane(); } };
})();
