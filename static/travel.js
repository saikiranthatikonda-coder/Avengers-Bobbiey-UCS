/* TRAVEL MODE · SURROUNDINGS · v9.9 — tell BUCS where you are working from, and see what is around you.
   Backend: travel.py. While a trip is active, weather, disaster "near you", the surroundings radar and the
   maps all follow it; it ends on its own when its days are up. Every number below comes from a named
   source with its fetch time; a source that can't be reached says so. */
(function () {
  "use strict";
  const mount = document.getElementById("travel-mount");
  if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const j = async (url, opt) => { const r = await fetch(url, opt); let d = {}; try { d = await r.json(); } catch (e) {} if (!r.ok && !d.error) d.error = `HTTP ${r.status}`; return d; };
  const post = (url, body) => j(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  const ago = t => { if (!t) return "—"; const s = Math.max(0, Date.now() / 1000 - t); return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : `${(s / 3600).toFixed(1)} h ago`; };
  const n0 = v => v == null || !isFinite(v) ? "—" : Math.round(v);
  const WMO = { 0: ["☀", "Clear"], 1: ["🌤", "Mostly clear"], 2: ["⛅", "Partly cloudy"], 3: ["☁", "Overcast"], 45: ["🌫", "Fog"], 48: ["🌫", "Rime fog"],
    51: ["🌦", "Light drizzle"], 53: ["🌦", "Drizzle"], 55: ["🌧", "Heavy drizzle"], 61: ["🌧", "Light rain"], 63: ["🌧", "Rain"], 65: ["🌧", "Heavy rain"],
    66: ["🌧", "Freezing rain"], 67: ["🌧", "Freezing rain"], 71: ["🌨", "Light snow"], 73: ["🌨", "Snow"], 75: ["❄", "Heavy snow"], 77: ["❄", "Snow grains"],
    80: ["🌦", "Rain showers"], 81: ["🌧", "Heavy showers"], 82: ["🌧", "Violent showers"], 85: ["🌨", "Snow showers"], 86: ["❄", "Heavy snow showers"],
    95: ["⛈", "Thunderstorm"], 96: ["⛈", "Storm with hail"], 99: ["⛈", "Severe storm"] };
  const MOON = { 0: "🌙", 1: "🌙", 2: "☁", 51: "🌧", 53: "🌧", 80: "🌧" };                     // no sun in the picture after sunset
  const wmo = (c, night) => { const w = WMO[c] || ["◐", "—"]; return night && MOON[c] ? [MOON[c], w[1]] : w; };
  const CAT_ICON = { medical: "✚", pharmacy: "℞", police: "⛨", fuel: "⛽", cash: "₹", ev: "⚡", transit: "🚉" };
  let pending = 0, trip = null, data = null, busy = false, openCat = "medical", openDay = null, results = [], timer = 0, visible = true;

  mount.innerHTML = `
  <div class="bs-card ft-card tv-card">
    <div class="ft-head">
      <div class="ft-head-txt">
        <div class="ft-kicker">TRAVEL MODE · SURROUNDINGS · LIVE</div>
        <div class="bs-title" id="tv-title" data-section="TRAVEL MODE">WHERE ARE YOU WORKING FROM?</div>
        <div class="bs-sub" id="tv-sub">reading location…</div>
      </div>
      <div class="ft-actions"><button class="cmd-btn" type="button" data-tv="refresh" title="Fetch everything again now">↻ REFRESH</button></div>
    </div>
    <div class="tv-loc">
      <form class="tv-search" id="tv-form" autocomplete="off">
        <input id="tv-q" maxlength="60" placeholder="Where are you? A place, or exact coordinates like 18.5204, 73.8567" aria-label="Place you are working from" />
        <select id="tv-days" aria-label="How long">${[1, 2, 3, 4, 5, 7, 10, 14].map(d => `<option value="${d}" ${d === 3 ? "selected" : ""}>${d} DAY${d > 1 ? "S" : ""}</option>`).join("")}<option value="0">📌 PIN · UNTIL I CHANGE IT</option></select>
        <button class="cmd-btn" type="submit">FIND</button>
        <button class="cmd-btn" type="button" data-tv="gps" title="Ask this browser for its position (precise only if the PC has GPS or a Wi-Fi fix)">⌖ USE GPS</button>
      </form>
      <div class="tv-results" id="tv-results"></div>
      <div class="tv-trip" id="tv-trip" hidden>
        <button class="cmd-btn" type="button" data-tv="extend">+1 DAY</button>
        <button class="cmd-btn" type="button" data-tv="shorten">−1 DAY</button>
        <button class="cmd-btn tv-end" type="button" data-tv="end">END · BACK TO AUTOMATIC</button>
      </div>
    </div>
    <div class="tv-tiles" id="tv-tiles"></div>
    <div class="tv-grid">
      <div class="tv-box"><div class="tv-h">OUTLOOK <small id="tv-src-w"></small></div><div class="tv-days" id="tv-daysrow"></div><div class="tv-daydetail" id="tv-daydetail"></div></div>
      <div class="tv-box"><div class="tv-h">ESSENTIALS NEARBY <small id="tv-src-e"></small></div><div class="tv-cats" id="tv-cats" role="tablist" aria-label="Nearby essentials"></div><div class="tv-list" id="tv-catlist"></div></div>
      <div class="tv-box"><div class="tv-h">HAZARDS WITHIN 500 KM <small id="tv-src-h"></small></div><div class="tv-list" id="tv-haz"></div></div>
      <div class="tv-box"><div class="tv-h">LOCAL NEWS <small id="tv-src-n"></small></div><div class="tv-list" id="tv-news"></div></div>
    </div>
    <div class="tv-foot" id="tv-foot"></div>
    <div class="sl-result" id="tv-result" role="status"></div>
  </div>`;

  const $ = s => mount.querySelector(s);
  const say = (t, cls) => { const r = $("#tv-result"); r.className = "sl-result " + (cls || ""); r.textContent = t || ""; };
  const srcLine = sec => !sec ? "" : `${esc(sec.source)} · ${sec.status === "ok" ? ago(sec.fetched_at) : sec.status === "stale" ? "STALE · " + ago(sec.fetched_at) : sec.status === "loading" ? "SEARCHING…" : "UNAVAILABLE"}`;
  const unavailable = (sec, what) => `<div class="tv-empty">${esc(what)} unavailable${sec && sec.error ? ` (${esc(sec.error)})` : ""}. Try ↻ REFRESH.</div>`;

  function localTime(offsetS) {
    if (offsetS == null) return null;
    const d = new Date(Date.now() + offsetS * 1000);
    return d.toISOString().slice(11, 16);
  }
  const hm = iso => (iso && iso.length >= 16) ? iso.slice(11, 16) : "—";
  const dayName = iso => { try { return new Date(iso + "T12:00:00").toLocaleDateString("en-GB", { weekday: "short", day: "numeric" }).toUpperCase(); } catch (e) { return iso; } };

  function renderHead() {
    const t = trip, p = data && data.place;
    $("#tv-trip").hidden = !t;
    mount.querySelectorAll('[data-tv="extend"],[data-tv="shorten"]').forEach(b => { b.hidden = !!(t && t.pinned); });
    if (t) {
      $("#tv-title").textContent = `${t.pinned ? "📌 PINNED" : "TRAVELLING"} · ${t.name.toUpperCase()}`;
      $("#tv-sub").textContent = `${t.left_label} · set by ${t.source === "gps" ? `GPS${t.accuracy_m ? ` (±${t.accuracy_m >= 1000 ? (t.accuracy_m / 1000).toFixed(1) + " km" : t.accuracy_m + " m"})` : ""}` : t.source === "coords" ? "exact coordinates" : t.source} · ${(+t.lat).toFixed(4)}, ${(+t.lon).toFixed(4)} · weather, hazards, radar and every map follow this place`;
    } else {
      $("#tv-title").textContent = p ? `${p.basis === "estimate" ? "PROBABLY" : "AT HOME"} · ${String(p.name).toUpperCase()}` : "WHERE ARE YOU WORKING FROM?";
      $("#tv-sub").textContent = (p && p.basis === "estimate" ? "Estimated from your internet address, which can be another town. " : "") + "Not where the dashboard thinks? Search the place or paste exact coordinates, then pick days or 📌 PIN until you change it.";
    }
  }

  function renderTiles() {
    const host = $("#tv-tiles");
    if (!data || !data.ok) { host.innerHTML = `<div class="tv-empty">${esc((data && data.error) || "loading surroundings…")}</div>`; return; }
    const w = data.weather, wd = w.data || {}, a = data.air, ad = a.data || {}, day0 = (wd.days || [])[0] || {};
    const band = ad.band || {}, aqiCls = ad.us_aqi == null ? "" : ad.us_aqi <= 50 ? "ok" : ad.us_aqi <= 100 ? "mid" : ad.us_aqi <= 150 ? "warn" : "bad";
    const lt = localTime(wd.utc_offset_s);
    host.innerHTML = `
      <button type="button" class="tv-tile" data-tile="weather" title="${esc(srcLine(w))}"><span>NOW</span><b>${w.data ? `${wmo(wd.code, wd.is_day === 0)[0]} ${n0(wd.temp_c)}°C` : "—"}</b><small>${w.data ? `${esc(wmo(wd.code)[1])} · feels ${n0(wd.feels_c)}°` : esc(w.status)}</small></button>
      <button type="button" class="tv-tile" data-tile="wind" title="${esc(srcLine(w))}"><span>HUMID · WIND</span><b>${w.data ? `${n0(wd.humidity)}% · ${n0(wd.wind_kmh)}` : "—"}</b><small>km/h</small></button>
      <button type="button" class="tv-tile tv-aqi ${aqiCls}" data-tile="air" title="${esc(band.advice || srcLine(a))}"><span>AIR · US AQI</span><b>${a.data ? n0(ad.us_aqi) : "—"}</b><small>${a.data ? `${esc(band.label || "")} · PM2.5 ${n0(ad.pm2_5)}` : esc(a.status)}</small></button>
      <button type="button" class="tv-tile" data-tile="sun" title="local sunrise / sunset (${esc(wd.timezone || "")})"><span>SUN ↑ ↓</span><b>${hm(day0.sunrise)} · ${hm(day0.sunset)}</b><small>UV max ${day0.uv == null ? "—" : day0.uv.toFixed(1)}</small></button>
      <button type="button" class="tv-tile" data-tile="time" title="${esc(wd.timezone || "")}"><span>LOCAL TIME</span><b>${lt || "—"}</b><small>${esc(wd.timezone || "")}${wd.elevation_m != null ? ` · ${n0(wd.elevation_m)} m` : ""}</small></button>`;
  }

  function renderDays() {
    const w = data && data.weather, host = $("#tv-daysrow"), det = $("#tv-daydetail");
    $("#tv-src-w").textContent = w ? srcLine(w) : "";
    if (!w || !w.data) { host.innerHTML = w ? unavailable(w, "Forecast") : ""; det.innerHTML = ""; return; }
    const days = w.data.days || [];
    if (openDay == null || !days[openDay]) openDay = 0;
    host.innerHTML = days.map((d, i) => `<button type="button" class="tv-day ${i === openDay ? "on" : ""}" data-day="${i}" aria-pressed="${i === openDay}">
      <span>${i === 0 ? "TODAY" : dayName(d.date)}</span><b>${wmo(d.code)[0]}</b><small>${n0(d.max_c)}° / ${n0(d.min_c)}°</small>
      <i class="tv-rain" style="--p:${Math.max(0, Math.min(100, d.rain_pct || 0))}%" title="chance of rain ${n0(d.rain_pct)}%"></i></button>`).join("");
    const d = days[openDay];
    det.innerHTML = `<b>${esc(wmo(d.code)[1])}</b> · rain ${n0(d.rain_pct)}% (${d.rain_mm == null ? "—" : d.rain_mm.toFixed(1)} mm) · wind up to ${n0(d.wind_kmh)} km/h · UV ${d.uv == null ? "—" : d.uv.toFixed(1)} · sun ${hm(d.sunrise)}–${hm(d.sunset)}`
      + (d.rain_pct >= 60 ? ` <span class="tv-tag warn">CARRY AN UMBRELLA</span>` : "") + (d.uv >= 8 ? ` <span class="tv-tag warn">HIGH UV</span>` : "") + (d.max_c >= 38 ? ` <span class="tv-tag bad">HEAT</span>` : "");
  }

  function renderEssentials() {
    const e = data && data.essentials, cats = $("#tv-cats"), list = $("#tv-catlist");
    $("#tv-src-e").textContent = e ? srcLine(e) : "";
    if (e && e.status === "loading" && !e.data) { cats.innerHTML = ""; list.innerHTML = '<div class="tv-empty">searching OpenStreetMap for hospitals, pharmacies, police, fuel, ATMs and stations within 5 km… (public map servers can take up to a minute)</div>'; return; }
    if (!e || !e.data) { cats.innerHTML = ""; list.innerHTML = e ? unavailable(e, "Nearby places") : ""; return; }
    const C = e.data.categories || [];
    cats.innerHTML = C.map(c => `<button type="button" role="tab" class="tv-cat ${c.key === openCat ? "on" : ""}" data-cat="${c.key}" aria-selected="${c.key === openCat}" title="${c.count == null ? "unavailable" : (c.capped ? "at least " : "") + c.count} within ${e.data.radius_km} km">
      <i>${CAT_ICON[c.key] || "•"}</i>${esc(c.label)}<b>${c.count == null ? "?" : c.capped ? c.count + "+" : c.count}</b></button>`).join("");
    const cur = C.find(c => c.key === openCat) || C[0];
    if (!cur) { list.innerHTML = ""; return; }
    if (cur.count == null) { list.innerHTML = `<div class="tv-empty bad">Couldn't load ${esc(cur.label.toLowerCase())} just now (the map service didn't answer). BUCS retries in 2 minutes, or press ↻ REFRESH.</div>`; return; }
    list.innerHTML = cur.nearest.length ? cur.nearest.map(p => `<div class="tv-row">
        <span class="tv-km">≈${p.km} km</span>
        <span class="tv-name">${esc(p.name)}${p.kind && !p.name.includes(p.kind) ? ` <small>${esc(p.kind)}</small>` : ""}${p.open_24_7 ? ' <span class="tv-tag ok">24/7</span>' : ""}${p.emergency ? ' <span class="tv-tag bad">EMERGENCY</span>' : ""}${p.phone ? ` <small>☎ ${esc(p.phone)}</small>` : ""}</span>
        <a class="sl-ib" href="https://www.openstreetmap.org/directions?route=%3B${p.lat}%2C${p.lon}#map=16/${p.lat}/${p.lon}" target="_blank" rel="noopener" title="Open in OpenStreetMap">MAP ↗</a></div>`).join("")
      : `<div class="tv-empty">No ${esc(cur.label.toLowerCase())} mapped within ${e.data.radius_km} km on OpenStreetMap.</div>`;
    const p = data.place || {};              // v10.1: without GPS the distances start in the middle of the town
    if (p.basis === "centre" || p.basis === "estimate") list.insertAdjacentHTML("beforeend", `<div class="tv-empty">Distances are from the centre of ${esc(String(p.name).split(",")[0])}, not from you. ⌖ USE GPS finds the ones closest to you.</div>`);
  }

  function renderHazards() {
    const h = data && data.hazards, host = $("#tv-haz");
    $("#tv-src-h").textContent = h ? (h.status === "ok" ? "Disaster Response feeds · live" : "UNAVAILABLE") : "";
    if (!h) { host.innerHTML = ""; return; }
    if (h.status !== "ok") { host.innerHTML = `<div class="tv-empty bad">Hazards here are unknown${h.error ? `: ${esc(h.error)}` : ""}. Try ↻ REFRESH.</div>`; return; }
    host.innerHTML = h.items.length ? h.items.map(i => `<div class="tv-row">
        <span class="tv-sev s${i.severity || 0}">${esc(i.sev_label || "")}</span>
        <span class="tv-name">${esc(i.title)} <small>${i.distance_km} km · ${esc(i.source || "")}${i.stale ? " · stale" : ""}</small></span>
        ${i.url ? `<a class="sl-ib" href="${esc(i.url)}" target="_blank" rel="noopener">SOURCE ↗</a>` : ""}</div>`).join("")
      : `<div class="tv-empty${h.gap ? "" : " ok"}">No earthquakes, storms, floods, fires or official alerts within ${h.radius_km} km${h.gap ? " in the feeds that answered" : " right now"}.</div>`;
    if (h.gap) host.innerHTML += `<div class="tv-empty">${esc(h.gap)}</div>`;      // v10.1: what this list leaves out
  }

  function renderNews() {
    const n = data && data.news, host = $("#tv-news");
    $("#tv-src-n").textContent = n ? srcLine(n) : "";
    if (!n) { host.innerHTML = ""; return; }
    if (!n.data) { host.innerHTML = unavailable(n, "Local news"); return; }
    host.innerHTML = n.data.length ? n.data.map(a => `<a class="tv-row tv-news" href="${esc(a.url)}" target="_blank" rel="noopener">
        <span class="tv-name">${esc(a.title)} <small>${esc(a.source || "")}${a.published ? " · " + esc(a.published.slice(0, 16)) : ""}</small></span><span class="tv-go">↗</span></a>`).join("")
      : `<div class="tv-empty">No recent headlines mention this place.</div>`;
  }

  function renderFoot() {
    const f = $("#tv-foot");
    if (!data || !data.ok) { f.textContent = ""; return; }
    f.innerHTML = `Position shared with sources: ${data.place.rounded.join(", ")} (rounded, ~1 km) · ${esc(data.privacy)}`;
  }

  function renderAll() { renderHead(); renderTiles(); renderDays(); renderEssentials(); renderHazards(); renderNews(); renderFoot(); }

  async function load(force) {
    if (busy) return; busy = true;
    try {
      const s = await j("/api/travel"); trip = s.trip || null;
      renderHead();
      data = await j("/api/travel/surroundings" + (force ? "?force=1" : ""));
      renderAll();
      // nearby places finish in the background on slow map servers: look again shortly (bounded)
      if (data && data.essentials && data.essentials.status === "loading" && pending < 12) { pending++; setTimeout(() => load(false), 8000); }
      else pending = 0;
    } catch (e) { say("could not reach BUCS: " + e.message, "bad"); }
    finally { busy = false; }
  }

  async function startTrip(body) {
    say("switching location…");
    const r = await post("/api/travel/start", { days: +$("#tv-days").value, ...body });
    if (!r.ok) { say(r.error || "could not start the trip", "bad"); return; }
    trip = r.trip; results = []; $("#tv-results").innerHTML = ""; $("#tv-q").value = "";
    say(`Location set: ${r.trip.name}, ${r.trip.pinned ? "pinned until you change it" : `for ${r.trip.days} day${r.trip.days === 1 ? "" : "s"}`}. Gathering surroundings…`, "ok");
    try { window.bucsReGeo && window.bucsReGeo(); } catch (e) {}
    data = null; renderAll(); await load(true);
  }

  $("#tv-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const q = $("#tv-q").value.trim(); if (q.length < 2) { say("type at least 2 letters", "bad"); return; }
    $("#tv-results").innerHTML = '<div class="tv-empty">searching…</div>';
    const r = await j("/api/weather/search?q=" + encodeURIComponent(q));
    results = r.results || [];
    $("#tv-results").innerHTML = r.ok === false ? `<div class="tv-empty bad">${esc(r.error)}</div>`
      : results.length ? results.map((p, i) => `<button type="button" class="tv-pick" data-pick="${i}">📍 ${esc(p.name)} <small>${(+p.lat).toFixed(4)}, ${(+p.lon).toFixed(4)}${p.note ? " · " + esc(p.note) : ""}</small><b>WORK FROM HERE</b></button>`).join("")
      : '<div class="tv-empty">no place found with that name</div>';
  });

  mount.addEventListener("click", async (ev) => {
    const pick = ev.target.closest("[data-pick]"), b = ev.target.closest("[data-tv]"), day = ev.target.closest("[data-day]"), cat = ev.target.closest("[data-cat]"), tile = ev.target.closest("[data-tile]");
    if (pick) { const p = results[+pick.dataset.pick]; if (p) await startTrip({ name: /^exact/.test(p.note || "") ? "" : p.name, lat: p.lat, lon: p.lon, source: /^exact/.test(p.note || "") ? "coords" : "search" }); return; }
    if (day) { openDay = +day.dataset.day; renderDays(); return; }
    if (cat) { openCat = cat.dataset.cat; renderEssentials(); return; }
    if (tile) { const k = tile.dataset.tile; if (k === "air" && data && data.air && data.air.data && data.air.data.band) say(`Air: ${data.air.data.band.label}. ${data.air.data.band.advice}`); else if (k === "weather" || k === "sun") { openDay = 0; renderDays(); $("#tv-daysrow").scrollIntoView({ block: "nearest", behavior: "smooth" }); } return; }
    if (!b) return;
    const act = b.dataset.tv;
    if (act === "refresh") { say("refreshing…"); await load(true); say("updated", "ok"); }
    else if (act === "gps") {
      if (!navigator.geolocation) { say("this browser has no location service; search the place instead", "bad"); return; }
      say("asking the browser for its position…");
      navigator.geolocation.getCurrentPosition(async (pos) => {
        const { latitude, longitude, accuracy } = pos.coords;
        if (accuracy > 5000) { say(`This PC's position is only accurate to ±${Math.round(accuracy / 1000)} km (no GPS or Wi-Fi fix), so it may still show your home city. Search the place by name instead.`, "bad"); return; }
        await startTrip({ name: "", lat: latitude, lon: longitude, source: "gps", accuracy_m: accuracy });
      }, (err) => say("location not available: " + (err && err.message ? err.message : "denied") + ". Search the place by name instead.", "bad"),
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 });
    }
    else if (act === "extend" || act === "shorten") {
      const r = await post("/api/travel/extend", { days: act === "extend" ? 1 : -1 });
      if (!r.ok) { say(r.error, "bad"); return; } trip = r.trip; renderHead(); say(`Trip now ends in ${r.trip.left_label}.`, "ok");
    }
    else if (act === "end") {
      const r = await post("/api/travel/end", {});
      if (!r.ok) { say(r.error, "bad"); return; }
      trip = null; say("Back home: location is automatic again.", "ok");
      try { window.bucsReGeo && window.bucsReGeo(); } catch (e) {}
      data = null; renderAll(); await load(true);
    }
  });

  // another tab, the voice command or the trip expiring changes the location → follow it
  window.addEventListener("bucs-msg", (e) => {
    const m = e.detail; if (!m || m.type !== "travel") return;
    const key = t => t ? `${t.name}|${t.lat}|${t.lon}` : "";
    const was = key(trip); trip = m.trip || null;
    if (key(trip) !== was) { try { window.bucsReGeo && window.bucsReGeo(); } catch (x) {} load(true); } else renderHead();
  });

  try { new IntersectionObserver(es => { visible = es.some(x => x.isIntersecting); }).observe(mount); } catch (e) {}
  load(false);
  clearInterval(timer);
  timer = setInterval(() => { if (visible && !document.hidden) load(false); }, 10 * 60 * 1000);   // server caches per source
  window.TravelMode = { reload: () => load(true), state: () => ({ trip, data }) };
})();
