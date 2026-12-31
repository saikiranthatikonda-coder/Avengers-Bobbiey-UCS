/* TIME MACHINE · v9.3 / v9.8 — replay what the dashboard saw (timemachine.py, 7 days, stored on this PC).
   Stacked timeline per channel, metric sparklines (DEFCON, military aircraft, hazards, devices…),
   click any hour to see exactly what happened; WHAT HAPPENED? asks for a plain-language summary.
   v9.8: scrub the timeline (slider / arrow keys) · jump to 1 h / 24 h ago · filter by channel (legend) ·
   COMPARE two moments (metrics + events side by side) · open any metric for its range and extremes.
   Every number is a recorded sample; a moment with no sample says so. */
(function () {
  "use strict";
  const mount = document.getElementById("timemachine-mount");
  if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const COL = { hazard: "#ff8c42", outage: "#b07cff", osint: "#ff3b5c", security: "#2bd46f", mesh: "#4dd2ff", agenda: "#ffd84d", incident: "#ff6b81", zone: "#00e5ff", camera: "#f2c14e", movement: "#c89bff" };
  const METRICS = [["defcon", "DEFCON", true], ["military_airborne", "MILITARY AIRBORNE"], ["hazards_active", "ACTIVE HAZARDS"], ["incidents_open", "OPEN INCIDENTS"],
                   ["devices_online", "DEVICES ONLINE"], ["privacy_score", "PRIVACY"], ["cyber_score", "CYBER"]];
  let hours = (() => { try { return +localStorage.getItem("tm.hours") || 24; } catch (e) { return 24; } })(), data = null, sel = null, chan = null;
  const cmp = { on: false, a: null, b: null };
  mount.innerHTML = `
  <div class="bs-card ft-card tm-card s98-host" id="tm-card">
    <div class="ft-head">
      <div class="ft-head-txt">
        <div class="ft-kicker">7-DAY LOCAL MEMORY · STORED ONLY ON THIS PC · REPLAY ANY HOUR</div>
        <div class="bs-title">TIME MACHINE</div>
        <div class="bs-sub" id="tm-sub">loading…</div>
      </div>
      <div class="ft-actions">
        <div class="tm-range" role="group" aria-label="Time range">${[6, 24, 72, 168].map(h => `<button type="button" class="cmd-btn" data-h="${h}">${h < 48 ? h + " H" : h / 24 + " D"}</button>`).join("")}</div>
        <div class="tm-range" role="group" aria-label="Jump to a moment"><button type="button" class="cmd-btn" data-jump="1" title="Replay the hour one hour ago">−1 H</button><button type="button" class="cmd-btn" data-jump="24" title="Replay the hour 24 hours ago">−24 H</button><button type="button" class="cmd-btn" data-jump="now" title="Back to the live view">NOW</button></div>
        <button class="cmd-btn" id="tm-cmp" type="button" aria-pressed="false" title="Pick two bars to compare those moments">COMPARE</button>
        <button class="cmd-btn cx-on" id="tm-what" type="button">WHAT HAPPENED?</button>
      </div>
    </div>
    <div class="tm-what" id="tm-whattext" hidden></div>
    <div class="tm-chart" id="tm-chart" role="group" aria-label="Events per hour by channel. Click a bar to replay that hour"></div>
    <div class="tm-tools"><div class="tm-legend" id="tm-legend" role="group" aria-label="Filter events by channel"></div>
      <input type="range" class="tm-scrub" id="tm-scrub" min="0" max="0" value="0" aria-label="Scrub the timeline"></div>
    <div class="tm-metrics" id="tm-metrics"></div>
    <div class="pv-h" id="tm-evh">EVENTS · CLICK A BAR TO REPLAY THAT HOUR</div>
    <div class="tm-events" id="tm-events"></div>
  </div>`;
  const $ = id => document.getElementById(id);
  const card = $("tm-card");
  const t2 = ts => { const d = new Date(ts * 1000); return d.toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" }); };
  const rangeTxt = () => hours < 48 ? hours + " H" : hours / 24 + " D";

  /* ── drawer ── */
  let opener = null;
  function drawer(title, html) {
    let d = card.querySelector(":scope > .s98-drawer");
    if (!d) {
      d = document.createElement("div"); d.className = "s98-drawer"; d.tabIndex = -1; d.setAttribute("role", "dialog"); d.setAttribute("aria-label", "Time Machine detail");
      d.innerHTML = `<div class="s98-dh"><b></b><button type="button" class="s98-x" aria-label="Close detail">✕</button></div><div class="s98-db"></div>`;
      card.append(d);
      d.querySelector(".s98-x").addEventListener("click", closeDrawer);
      d.addEventListener("keydown", e => { if (e.key === "Escape") { e.preventDefault(); closeDrawer(); } });
    }
    if (d.hidden) opener = document.activeElement;
    d.querySelector(".s98-dh b").textContent = title; d.querySelector(".s98-db").innerHTML = html; d.hidden = false;
    d.querySelector(".s98-x").focus({ preventScroll: true }); if (innerWidth < 700) d.scrollIntoView({ block: "nearest" });
  }
  function closeDrawer() { const d = card.querySelector(":scope > .s98-drawer"); if (d) d.hidden = true; if (opener && opener.focus && card.contains(opener)) opener.focus(); }

  function chart(d) {
    const n = d.counts.hazard.length, keys = Object.keys(d.channels);
    const shown = chan ? [chan] : keys;
    const tot = i => shown.reduce((a, k) => a + d.counts[k][i], 0);
    const mx = Math.max(1, ...Array.from({ length: n }, (_, i) => tot(i)));
    $("tm-chart").innerHTML = Array.from({ length: n }, (_, i) => {
      const t0 = d.start + i * d.step;
      const segs = shown.filter(k => d.counts[k][i]).map(k => `<i style="height:${d.counts[k][i] / mx * 100}%;background:${COL[k]}" title="${esc(d.channels[k])}: ${d.counts[k][i]}"></i>`).join("");
      const cls = (sel === t0 ? " on" : "") + (cmp.a === t0 ? " cmpA" : "") + (cmp.b === t0 ? " cmpB" : "");
      return `<button type="button" class="tm-b${cls}" data-t="${t0}" title="${t2(t0)} · ${many(tot(i), "event")}" aria-label="${t2(t0)}, ${many(tot(i), "event")}">${segs}</button>`;
    }).join("");
    $("tm-legend").innerHTML = keys.map(k => `<button type="button" data-ch="${k}" aria-pressed="${chan === k}" title="Show only ${esc(d.channels[k])}"><i style="background:${COL[k]}"></i>${esc(d.channels[k])} <b>${d.counts[k].reduce((a, b) => a + b, 0)}</b></button>`).join("")
      + (chan ? `<button type="button" data-ch="" aria-pressed="false">ALL ✕</button>` : "");
    const sc = $("tm-scrub"); sc.max = String(n - 1); sc.value = String(sel == null ? n - 1 : Math.round((sel - d.start) / d.step));
  }
  function spark(pts, inv) {
    if (!pts || pts.length < 2) return `<em>collecting…</em>`;
    const vs = pts.map(p => p[1]), lo = Math.min(...vs), hi = Math.max(...vs), w = 140, h = 30;
    const path = pts.map((p, i) => `${(i / (pts.length - 1) * w).toFixed(1)},${(h - ((inv ? hi - p[1] : p[1] - lo) / ((hi - lo) || 1)) * h).toFixed(1)}`).join(" ");
    return `<svg viewBox="0 0 ${w} ${h}" aria-hidden="true"><polyline points="${path}" fill="none" stroke="#00d9ff" stroke-width="1.4"/></svg><b>${vs[vs.length - 1]}</b>`;
  }
  async function events(t0, t1, title) {
    const r = await fetch(`/api/timeline/events?frm=${t0}&to=${t1}&limit=150${chan ? "&channel=" + chan : ""}`).then(r => r.json());
    $("tm-evh").textContent = title + (chan ? ` · ${data.channels[chan].toUpperCase()} ONLY` : "");
    $("tm-events").innerHTML = r.events.length ? r.events.map(e => `<div class="tm-e" style="--c:${COL[e.channel] || "#888"}"><time>${t2(e.ts)}</time><em>${esc(e.channel.toUpperCase())}</em>
      <span>${e.data && e.data.link && /^https?:/.test(e.data.link) ? `<a href="${esc(e.data.link)}" target="_blank" rel="noopener noreferrer">${esc(e.title)} ↗</a>` : esc(e.title)}</span><small>${esc(e.source || "")}</small></div>`).join("")
      : `<div class="tf-empty">nothing was recorded in this window${chan ? " on this channel" : ""}</div>`;
  }
  function showEvents() {
    if (!data) return;
    if (sel == null) events(data.end - hours * 3600, data.end, `ALL EVENTS · LAST ${rangeTxt()} · CLICK A BAR TO REPLAY ONE HOUR`);
    else events(sel, sel + data.step, `REPLAY · ${t2(sel)} → ${t2(sel + data.step)}`);
  }
  async function load() {
    try {
      data = await fetch(`/api/timeline?hours=${hours}`).then(r => r.json());
      mount.querySelectorAll("[data-h]").forEach(b => b.classList.toggle("on", +b.dataset.h === hours));
      $("tm-sub").textContent = `${many(data.total, "event")} in the last ${hours < 48 ? hours + " hours" : hours / 24 + " days"} · keeps ${data.keep_days} days · sampled every 5 min`;
      if (sel != null && (sel < data.start - data.step || sel > data.end)) sel = null;
      chart(data);
      $("tm-metrics").innerHTML = METRICS.map(([k, l, inv]) => `<button type="button" class="tm-m" data-m="${k}" title="Open ${l}: range, extremes, samples"><span>${l}</span>${spark(data.series[k], inv)}</button>`).join("");
      if (sel == null) showEvents();
    } catch (e) { $("tm-sub").textContent = "unavailable · " + e.message; }
  }
  function select(t0) {
    sel = t0; chart(data); showEvents();
  }
  let scrubT = 0;
  $("tm-scrub").addEventListener("input", e => {
    if (!data) return;
    const i = +e.target.value; sel = data.start + i * data.step; chart(data);
    clearTimeout(scrubT); scrubT = setTimeout(showEvents, 160);
  });
  async function jump(h) {
    if (h === "now") { sel = null; cmp.a = cmp.b = null; if (data) { chart(data); showEvents(); } return; }
    if (hours < h + 1) { hours = h >= 24 ? 72 : 6; try { localStorage.setItem("tm.hours", hours); } catch (x) { /* private */ } await load(); }
    if (!data) return;
    const target = data.end - h * 3600;
    const i = Math.max(0, Math.min(data.counts.hazard.length - 1, Math.floor((target - data.start) / data.step)));
    select(data.start + i * data.step);
  }

  /* ── metric value at a moment: the recorded sample inside that bucket (latest one), never interpolated ── */
  function valueIn(key, t0) {
    const s = (data.series || {})[key] || [];
    let v = null;
    for (const p of s) { if (p[0] >= t0 && p[0] < t0 + data.step) v = p[1]; }
    return v;
  }
  function countIn(t0) {
    const i = Math.round((t0 - data.start) / data.step), out = {};
    for (const k of Object.keys(data.channels)) out[k] = data.counts[k][i] || 0;
    return out;
  }
  function openCompare() {
    const A = cmp.a, B = cmp.b; if (A == null || B == null) return;
    const ca = countIn(A), cb = countIn(B);
    const row = (l, a, b, inv) => {
      const d = a != null && b != null ? +(b - a).toFixed(2) : null;
      const cls = d == null || d === 0 ? "" : (d > 0) !== !!inv ? "up" : "dn";
      return `<tr><td>${esc(l)}</td><td>${a == null ? "no sample" : a}</td><td>${b == null ? "no sample" : b}</td><td class="${cls}">${d == null ? "—" : (d > 0 ? "+" : "") + d}</td></tr>`;
    };
    drawer("COMPARE TWO MOMENTS", `<table class="s98-cmp"><thead><tr><th></th><th style="color:#00e5ff">A · ${esc(t2(A))}</th><th style="color:#ff6bd6">B · ${esc(t2(B))}</th><th>B − A</th></tr></thead><tbody>
      ${METRICS.map(([k, l, inv]) => row(l, valueIn(k, A), valueIn(k, B), inv)).join("")}
      ${Object.keys(data.channels).map(k => row(data.channels[k] + " events", ca[k], cb[k])).join("")}</tbody></table>
      <div class="s98-acts"><button type="button" class="cmd-btn" data-replay="${A}">REPLAY A</button><button type="button" class="cmd-btn" data-replay="${B}">REPLAY B</button><button type="button" class="cmd-btn" data-cmp-reset="1">PICK AGAIN</button></div>
      <div class="s98-note">Values are the samples recorded inside each ${data.step / 3600} h bucket (latest one); "no sample" means BUCS recorded none then. Event counts are first sightings.</div>`);
  }
  function openMetric(key) {
    const m = METRICS.find(x => x[0] === key); if (!m || !data) return;
    const s = (data.series || {})[key] || [], vs = s.map(p => p[1]);
    const lo = vs.length ? Math.min(...vs) : null, hi = vs.length ? Math.max(...vs) : null;
    const at = v => { const p = s.find(q => q[1] === v); return p ? t2(p[0]) : "—"; };
    const w = 300, h = 80;
    const svg = s.length >= 2 ? `<svg class="s98-chart" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><polyline points="${s.map((p, i) => `${(i / (s.length - 1) * w).toFixed(1)},${(h - 4 - ((m[2] ? hi - p[1] : p[1] - lo) / ((hi - lo) || 1)) * (h - 8)).toFixed(1)}`).join(" ")}"/></svg>` : `<div class="s98-empty">collecting: ${many(s.length, "sample")} in this range</div>`;
    drawer(`${m[1]} · LAST ${rangeTxt()}`, svg + `<div class="s98-kv"><span>latest</span><b>${vs.length ? vs[vs.length - 1] : "—"} ${s.length ? "· " + esc(t2(s[s.length - 1][0])) : ""}</b><span>lowest</span><b>${lo ?? "—"} ${lo != null ? "· " + esc(at(lo)) : ""}</b><span>highest</span><b>${hi ?? "—"} ${hi != null ? "· " + esc(at(hi)) : ""}</b><span>samples</span><b>${s.length}${s.length >= 200 ? " (thinned to ≤200 for the chart)" : ""}</b></div>
      ${hi != null ? `<div class="s98-acts"><button type="button" class="cmd-btn" data-at="${s.find(q => q[1] === (m[2] ? lo : hi))[0]}">REPLAY THE ${m[2] ? "WORST" : "PEAK"} MOMENT</button></div>` : ""}
      <div class="s98-note">Source: Time Machine metric "${esc(key)}" (/api/timeline), recorded every 5 min on this PC.</div>`);
  }

  mount.addEventListener("click", async e => {
    const h = e.target.closest("[data-h]");
    if (h) { hours = +h.dataset.h; sel = null; cmp.a = cmp.b = null; try { localStorage.setItem("tm.hours", hours); } catch (x) { /* private */ } load(); return; }
    const j = e.target.closest("[data-jump]");
    if (j) { jump(j.dataset.jump === "now" ? "now" : +j.dataset.jump); return; }
    const ch = e.target.closest("[data-ch]");
    if (ch) { const v = ch.dataset.ch || null; chan = chan === v ? null : v; chart(data); showEvents(); return; }
    const b = e.target.closest(".tm-b[data-t]");
    if (b) {
      const t0 = +b.dataset.t;
      if (cmp.on) {
        if (cmp.a == null || cmp.b != null) { cmp.a = t0; cmp.b = null; $("tm-sub").textContent = `COMPARE · A = ${t2(t0)} · now pick B`; chart(data); }
        else { cmp.b = t0; chart(data); openCompare(); }
        return;
      }
      sel = sel === t0 ? null : t0; chart(data);
      if (sel == null) load(); else showEvents(); return;
    }
    const m = e.target.closest("[data-m]");
    if (m) { openMetric(m.dataset.m); return; }
    const rp = e.target.closest("[data-replay], [data-at]");
    if (rp) {
      closeDrawer(); cmp.on = false; $("tm-cmp").classList.remove("cx-on"); $("tm-cmp").setAttribute("aria-pressed", "false");
      const t = +(rp.dataset.replay || rp.dataset.at); select(data.start + Math.max(0, Math.floor((t - data.start) / data.step)) * data.step); return;
    }
    if (e.target.closest("[data-cmp-reset]")) { closeDrawer(); cmp.on = true; cmp.a = cmp.b = null; chart(data); $("tm-sub").textContent = "COMPARE · pick moment A"; return; }
    if (e.target.closest("#tm-cmp")) {
      cmp.on = !cmp.on; cmp.a = cmp.b = null;
      $("tm-cmp").classList.toggle("cx-on", cmp.on); $("tm-cmp").setAttribute("aria-pressed", String(cmp.on));
      $("tm-sub").textContent = cmp.on ? "COMPARE · click bar A, then bar B" : `${many(data ? data.total : 0, "event")} in the last ${rangeTxt()}`;
      if (data) chart(data); return;
    }
    if (e.target.closest("#tm-what")) {
      const r = await fetch(`/api/timeline/summary?hours=${Math.min(hours, 24)}`).then(r => r.json());
      const w = $("tm-whattext"); w.textContent = r.text; w.hidden = false;
    }
  });
  let vis = false;
  if ("IntersectionObserver" in window) new IntersectionObserver(es => { vis = es[0].isIntersecting; if (vis) load(); }, { rootMargin: "200px" }).observe(mount);
  setInterval(() => { if (vis && !document.hidden && sel == null && !cmp.on) load(); }, 60000);
  window.TimeMachine = { reload: load, jump };
})();
