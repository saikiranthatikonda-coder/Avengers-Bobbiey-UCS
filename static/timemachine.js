/* TIME MACHINE · v9.3 — replay what the dashboard saw (timemachine.py, 7 days, stored on this PC).
   Stacked timeline per channel, metric sparklines (DEFCON, military aircraft, hazards, devices…),
   click any hour to see exactly what happened; WHAT HAPPENED? asks for a plain-language summary. */
(function () {
  "use strict";
  const mount = document.getElementById("timemachine-mount");
  if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const COL = { hazard: "#ff8c42", outage: "#b07cff", osint: "#ff3b5c", security: "#2bd46f", mesh: "#4dd2ff", agenda: "#ffd84d", incident: "#ff6b81", zone: "#00e5ff", camera: "#f2c14e" };
  const METRICS = [["defcon", "DEFCON", true], ["military_airborne", "MILITARY AIRBORNE"], ["hazards_active", "ACTIVE HAZARDS"], ["incidents_open", "OPEN INCIDENTS"],
                   ["devices_online", "DEVICES ONLINE"], ["privacy_score", "PRIVACY"], ["cyber_score", "CYBER"]];
  let hours = (() => { try { return +localStorage.getItem("tm.hours") || 24; } catch (e) { return 24; } })(), data = null, sel = null;
  mount.innerHTML = `
  <div class="bs-card ft-card tm-card">
    <div class="ft-head">
      <div class="ft-head-txt">
        <div class="ft-kicker">7-DAY LOCAL MEMORY · STORED ONLY ON THIS PC · REPLAY ANY HOUR</div>
        <div class="bs-title">TIME MACHINE</div>
        <div class="bs-sub" id="tm-sub">loading…</div>
      </div>
      <div class="ft-actions">
        <div class="tm-range" role="group" aria-label="Time range">${[6, 24, 72, 168].map(h => `<button type="button" class="cmd-btn" data-h="${h}">${h < 48 ? h + " H" : h / 24 + " D"}</button>`).join("")}</div>
        <button class="cmd-btn cx-on" id="tm-what" type="button">WHAT HAPPENED?</button>
      </div>
    </div>
    <div class="tm-what" id="tm-whattext" hidden></div>
    <div class="tm-chart" id="tm-chart" role="img" aria-label="Events per hour by channel"></div>
    <div class="tm-legend" id="tm-legend"></div>
    <div class="tm-metrics" id="tm-metrics"></div>
    <div class="pv-h" id="tm-evh">EVENTS · CLICK A BAR TO REPLAY THAT HOUR</div>
    <div class="tm-events" id="tm-events"></div>
  </div>`;
  const $ = id => document.getElementById(id);
  const t2 = ts => { const d = new Date(ts * 1000); return d.toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" }); };
  function chart(d) {
    const n = d.counts.hazard.length, keys = Object.keys(d.channels);
    const tot = i => keys.reduce((a, k) => a + d.counts[k][i], 0);
    const mx = Math.max(1, ...Array.from({ length: n }, (_, i) => tot(i)));
    $("tm-chart").innerHTML = Array.from({ length: n }, (_, i) => {
      const t0 = d.start + i * d.step;
      const segs = keys.filter(k => d.counts[k][i]).map(k => `<i style="height:${d.counts[k][i] / mx * 100}%;background:${COL[k]}" title="${esc(d.channels[k])}: ${d.counts[k][i]}"></i>`).join("");
      return `<button type="button" class="tm-b${sel === t0 ? " on" : ""}" data-t="${t0}" title="${t2(t0)} · ${tot(i)} event(s)">${segs}</button>`;
    }).join("");
    $("tm-legend").innerHTML = keys.map(k => `<span><i style="background:${COL[k]}"></i>${esc(d.channels[k])} <b>${d.counts[k].reduce((a, b) => a + b, 0)}</b></span>`).join("");
  }
  function spark(pts, inv) {
    if (!pts || pts.length < 2) return `<em>collecting…</em>`;
    const vs = pts.map(p => p[1]), lo = Math.min(...vs), hi = Math.max(...vs), w = 140, h = 30;
    const path = pts.map((p, i) => `${(i / (pts.length - 1) * w).toFixed(1)},${(h - ((inv ? hi - p[1] : p[1] - lo) / ((hi - lo) || 1)) * h).toFixed(1)}`).join(" ");
    return `<svg viewBox="0 0 ${w} ${h}" aria-hidden="true"><polyline points="${path}" fill="none" stroke="#00d9ff" stroke-width="1.4"/></svg><b>${vs[vs.length - 1]}</b>`;
  }
  async function events(t0, t1, title) {
    const r = await fetch(`/api/timeline/events?frm=${t0}&to=${t1}&limit=150`).then(r => r.json());
    $("tm-evh").textContent = title;
    $("tm-events").innerHTML = r.events.length ? r.events.map(e => `<div class="tm-e" style="--c:${COL[e.channel] || "#888"}"><time>${t2(e.ts)}</time><em>${esc(e.channel.toUpperCase())}</em>
      <span>${e.data && e.data.link && /^https?:/.test(e.data.link) ? `<a href="${esc(e.data.link)}" target="_blank" rel="noopener noreferrer">${esc(e.title)} ↗</a>` : esc(e.title)}</span><small>${esc(e.source || "")}</small></div>`).join("")
      : `<div class="tf-empty">nothing was recorded in this window</div>`;
  }
  async function load() {
    try {
      data = await fetch(`/api/timeline?hours=${hours}`).then(r => r.json());
      mount.querySelectorAll("[data-h]").forEach(b => b.classList.toggle("on", +b.dataset.h === hours));
      $("tm-sub").textContent = `${data.total} event(s) in the last ${hours < 48 ? hours + " hours" : hours / 24 + " days"} · keeps ${data.keep_days} days · sampled every 5 min`;
      chart(data);
      $("tm-metrics").innerHTML = METRICS.map(([k, l, inv]) => `<div class="tm-m"><span>${l}</span>${spark(data.series[k], inv)}</div>`).join("");
      if (sel == null) events(data.end - hours * 3600, data.end, `ALL EVENTS · LAST ${hours < 48 ? hours + " H" : hours / 24 + " D"} · CLICK A BAR TO REPLAY ONE HOUR`);
    } catch (e) { $("tm-sub").textContent = "unavailable · " + e.message; }
  }
  mount.addEventListener("click", async e => {
    const h = e.target.closest("[data-h]");
    if (h) { hours = +h.dataset.h; sel = null; try { localStorage.setItem("tm.hours", hours); } catch (x) { /* private */ } load(); return; }
    const b = e.target.closest(".tm-b[data-t]");
    if (b) { const t0 = +b.dataset.t; sel = sel === t0 ? null : t0; chart(data);
      if (sel == null) load(); else events(t0, t0 + data.step, `REPLAY · ${t2(t0)} → ${t2(t0 + data.step)}`); return; }
    if (e.target.closest("#tm-what")) {
      const r = await fetch(`/api/timeline/summary?hours=${Math.min(hours, 24)}`).then(r => r.json());
      const w = $("tm-whattext"); w.textContent = r.text; w.hidden = false;
    }
  });
  let vis = false;
  if ("IntersectionObserver" in window) new IntersectionObserver(es => { vis = es[0].isIntersecting; if (vis) load(); }, { rootMargin: "200px" }).observe(mount);
  setInterval(() => { if (vis && !document.hidden && sel == null) load(); }, 60000);
  window.TimeMachine = { reload: load };
})();
