/* SITUATION BRIEF & MY TRIPS · v9.3 — brief.py + trips.py.
   The latest brief by section (each names its source), BRIEF ME NOW, read aloud (browser voice),
   print / save as PDF, schedule; your flights found in calendar + mail with live ADS-B position. */
(function () {
  "use strict";
  const mount = document.getElementById("brief-mount");
  if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const ago = t => { if (!t) return "—"; const s = Math.max(0, Date.now() / 1000 - t); return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 172800 ? `${(s / 3600).toFixed(1)} h ago` : `${Math.round(s / 86400)} d ago`; };
  let br = null, tr = null;
  mount.innerHTML = `
  <div class="bs-card ft-card bf-card">
    <div class="ft-head">
      <div class="ft-head-txt">
        <div class="ft-kicker">ONE BRIEF FROM THE WHOLE DASHBOARD · SPOKEN MORNING &amp; EVENING · EVERY LINE SOURCED</div>
        <div class="bs-title">SITUATION BRIEF</div>
        <div class="bs-sub" id="bf-sub">loading…</div>
      </div>
      <div class="ft-actions">
        <button class="cmd-btn cx-on" id="bf-now" type="button">BRIEF ME NOW</button>
        <button class="cmd-btn" id="bf-say" type="button">▶ READ ALOUD</button>
        <button class="cmd-btn" id="bf-print" type="button">PRINT / PDF</button>
      </div>
    </div>
    <div class="bf-main">
      <div class="bf-doc" id="bf-doc"><div class="tf-empty">no brief yet · press BRIEF ME NOW</div></div>
      <div class="bf-side">
        <div class="pv-h">SCHEDULE</div>
        <div class="bf-set">
          <label>MORNING <input type="time" id="bf-m"></label><label>EVENING <input type="time" id="bf-e"></label>
          <label class="bf-chk"><input type="checkbox" id="bf-sp"> speak it through the PC speakers</label>
          <button type="button" class="cmd-btn" id="bf-save">SAVE</button><span id="bf-msg"></span>
        </div>
        <div class="pv-h">MY TRIPS <span class="pv-badge" id="bf-tn">0</span></div>
        <div class="bf-trips" id="bf-trips"><div class="tf-empty">no flights found in your calendar or mail</div></div>
        <div class="ft-note" id="bf-tnote"></div>
        <div class="pv-h">EARLIER BRIEFS</div>
        <div class="bf-hist" id="bf-hist"></div>
      </div>
    </div>
  </div>`;
  const $ = id => document.getElementById(id);
  function doc(b) {
    if (!b) { $("bf-doc").innerHTML = `<div class="tf-empty">no brief yet · press BRIEF ME NOW</div>`; return; }
    $("bf-doc").innerHTML = `<div class="bf-h"><b>${esc(b.greeting)}.</b><span>${esc(b.kind)} brief · ${new Date(b.ts * 1000).toLocaleString()}</span></div>` +
      b.sections.map(s => `<section class="bf-s"><em>${esc(s.title)}</em><p>${esc(s.text)}</p><small>${esc(s.source)}</small></section>`).join("");
  }
  function trips(t) {
    $("bf-tn").textContent = t.trips.length;
    $("bf-tnote").textContent = t.note;
    $("bf-trips").innerHTML = t.trips.length ? t.trips.map(x => {
      const lv = x.live || {};
      const st = lv.status === "airborne" ? `✈ AIRBORNE · ${lv.alt_ft ? Number(lv.alt_ft).toLocaleString() + " ft" : ""} · ${lv.gs_kt ? Math.round(lv.gs_kt * 1.852) + " km/h" : ""}` :
        lv.status === "on the ground" ? "ON THE GROUND" : lv.status === "not visible" ? "not visible on ADS-B right now" : lv.status === "error" ? `lookup failed (${esc(lv.error)})` : "checked closer to departure";
      return `<div class="bf-t ${lv.status === "airborne" ? "air" : ""}${lv.emergency ? " em" : ""}"><b>${esc(x.flight)}</b> <span>${esc(x.airline)} · ${esc(x.callsign)}</span>
        <small>${x.when ? new Date(x.when * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" }) : "date not stated"} · found in ${esc(x.found_in)}</small>
        <div class="bf-ts">${esc(st)}${lv.emergency ? ` · ⚠ ${esc(lv.emergency)}` : ""}${lv.checked_at ? ` · ${ago(lv.checked_at)}` : ""}</div>
        ${lv.lat != null ? `<button type="button" class="cmd-btn" data-trip="${lv.lat},${lv.lon},${esc(x.flight)}">SHOW ON EARTH</button>` : ""}</div>`;
    }).join("") : `<div class="tf-empty">no flights found in your calendar or mail · connect accounts in the Connections Hub</div>`;
  }
  async function load() {
    try {
      [br, tr] = await Promise.all([fetch("/api/brief").then(r => r.json()), fetch("/api/trips").then(r => r.json())]);
      $("bf-sub").textContent = br.latest ? `latest: ${br.latest.kind} brief, ${ago(br.latest.ts)} · ${br.latest.sections.length} sections` : "no brief yet";
      doc(br.latest); trips(tr);
      $("bf-m").value = br.settings.morning || ""; $("bf-e").value = br.settings.evening || ""; $("bf-sp").checked = !!br.settings.speak;
      $("bf-hist").innerHTML = br.history.slice(1, 8).map(h => `<span>${new Date(h.ts * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })} · ${esc(h.kind)} · ${h.n} sections</span>`).join("") || "<i>none yet</i>";
    } catch (e) { $("bf-sub").textContent = "unavailable · " + e.message; }
  }
  mount.addEventListener("click", async e => {
    const t = e.target;
    if (t.closest("#bf-now")) { t.disabled = true; $("bf-sub").textContent = "composing from every panel…";
      const r = await fetch("/api/brief/now", { method: "POST" }).then(r => r.json()); t.disabled = false;
      if (r.ok) { doc(r.brief); load(); } else $("bf-sub").textContent = r.error; return; }
    if (t.closest("#bf-say")) {
      const b = br && br.latest; if (!b || !window.speechSynthesis) return;
      if (speechSynthesis.speaking) { speechSynthesis.cancel(); return; }
      speechSynthesis.speak(Object.assign(new SpeechSynthesisUtterance(b.greeting + ". " + b.sections.map(s => s.title.toLowerCase() + ". " + s.text).join(" ")), { rate: 1.02 }));
      return;
    }
    if (t.closest("#bf-print")) {
      const b = br && br.latest; if (!b) return;
      const w = window.open("", "_blank", "width=820,height=900"); if (!w) return;
      w.document.write(`<!doctype html><meta charset="utf-8"><title>BUCS Situation Brief</title><style>body{font:15px/1.55 system-ui;margin:40px;color:#111}h1{font-size:20px;letter-spacing:.08em}em{font-style:normal;font-weight:700;font-size:12px;letter-spacing:.12em;color:#036}small{color:#666}section{margin:14px 0;border-top:1px solid #ddd;padding-top:8px}</style>
        <h1>BUCS · SITUATION BRIEF</h1><p><b>${esc(b.greeting)}.</b> ${esc(b.kind)} brief · ${new Date(b.ts * 1000).toLocaleString()}</p>
        ${b.sections.map(s => `<section><em>${esc(s.title)}</em><p>${esc(s.text)}</p><small>Source: ${esc(s.source)}</small></section>`).join("")}`);
      w.document.close(); w.focus(); w.print(); return;
    }
    if (t.closest("#bf-save")) {
      const r = await fetch("/api/brief/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ morning: $("bf-m").value, evening: $("bf-e").value, speak: $("bf-sp").checked }) }).then(r => r.json());
      $("bf-msg").textContent = r.ok ? "saved" : r.error; return;
    }
    const tp = t.closest("[data-trip]");
    if (tp) { const [la, lo, name] = tp.dataset.trip.split(","); if (window.bucsShowOnMap) window.bucsShowOnMap({ lat: +la, lon: +lo, label: name }); }
  });
  window.addEventListener("bucs:brief", () => load());
  let vis = false;
  if ("IntersectionObserver" in window) new IntersectionObserver(es => { vis = es[0].isIntersecting; if (vis) load(); }, { rootMargin: "200px" }).observe(mount);
  setInterval(() => { if (vis && !document.hidden) load(); }, 60000);
  window.SituationBrief = { reload: load };
})();
