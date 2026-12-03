/* SITUATION BRIEF & MY TRIPS · v9.3 / v9.8 — brief.py + trips.py.
   The latest brief by section (each names its source), BRIEF ME NOW, read aloud (browser voice),
   print / save as PDF, schedule; your flights found in calendar + mail with live ADS-B position.
   v9.8: open each item to its source and jump to the panel it came from · read one item aloud ·
   COPY the whole brief · SPEAK ON PC through the dashboard's own voice (/api/speak) · open any
   earlier brief in full (/api/sections/brief/{ts}). */
(function () {
  "use strict";
  const mount = document.getElementById("brief-mount");
  if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const ago = t => { if (!t) return "—"; const s = Math.max(0, Date.now() / 1000 - t); return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 172800 ? `${(s / 3600).toFixed(1)} h ago` : `${Math.round(s / 86400)} d ago`; };
  // where each brief section's data lives on the dashboard
  const PANEL = { agenda: "#agenda-list", changes: "#agenda-list", weather: "#weather-card", zones: "#incidents-mount", incidents: "#incidents-mount",
                  osint: "#osint-mount", security: "#sentinel-mount", mesh: "#mesh-mount", trips: "#bf-trips", since: "#timemachine-mount" };
  let br = null, tr = null, shown = null, pinned = false;
  mount.innerHTML = `
  <div class="bs-card ft-card bf-card s98-host" id="bf-card">
    <div class="ft-head">
      <div class="ft-head-txt">
        <div class="ft-kicker">ONE BRIEF FROM THE WHOLE DASHBOARD · SPOKEN MORNING &amp; EVENING · EVERY LINE SOURCED</div>
        <div class="bs-title">SITUATION BRIEF</div>
        <div class="bs-sub" id="bf-sub">loading…</div>
      </div>
      <div class="ft-actions">
        <button class="cmd-btn cx-on" id="bf-now" type="button">BRIEF ME NOW</button>
        <button class="cmd-btn" id="bf-say" type="button" title="Read aloud in this browser">▶ READ ALOUD</button>
        <button class="cmd-btn" id="bf-pc" type="button" title="Speak it through the PC speakers with the dashboard voice">SPEAK ON PC</button>
        <button class="cmd-btn" id="bf-copy" type="button" title="Copy the brief as text">COPY</button>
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
        <div class="pv-h">EARLIER BRIEFS <span class="pv-badge">click to open</span></div>
        <div class="bf-hist" id="bf-hist"></div>
      </div>
    </div>
  </div>`;
  const $ = id => document.getElementById(id);
  const textOf = b => `${b.greeting}. ${b.kind} brief, ${new Date(b.ts * 1000).toLocaleString()}.\n\n` + b.sections.map(s => `${s.title}\n${s.text}\n(Source: ${s.source})`).join("\n\n");
  const spoken = b => b.greeting + ". " + b.sections.map(s => s.title.toLowerCase() + ". " + s.text).join(" ");
  const flash = (msg, bad) => { const s = $("bf-sub"); s.textContent = msg; s.style.color = bad ? "#ff8095" : ""; setTimeout(() => { s.style.color = ""; }, 3000); };
  function doc(b) {
    shown = b;
    if (!b) { $("bf-doc").innerHTML = `<div class="tf-empty">no brief yet · press BRIEF ME NOW</div>`; return; }
    const isLatest = br && br.latest && Math.abs(br.latest.ts - b.ts) < 1;
    $("bf-doc").innerHTML = `<div class="bf-h"><b>${esc(b.greeting)}.</b><span>${esc(b.kind)} brief · ${new Date(b.ts * 1000).toLocaleString()}${isLatest ? "" : ` · <button type="button" class="s98-tab" data-bf="latest">BACK TO LATEST</button>`}</span></div>` +
      b.sections.map((s, i) => `<section class="bf-s"><button type="button" class="bf-sx" data-bf-s="${i}" aria-expanded="false" title="Open the source of this item"><em>${esc(s.title)} ▸</em><p>${esc(s.text)}</p></button><small>${esc(s.source)}</small>
        <div class="bf-more" hidden><div class="s98-acts">${PANEL[s.key] && document.querySelector(PANEL[s.key]) ? `<button type="button" class="cmd-btn" data-bf-jump="${PANEL[s.key]}">OPEN ${esc(s.title)} PANEL</button>` : ""}
          <button type="button" class="cmd-btn" data-bf-read="${i}">READ THIS</button><button type="button" class="cmd-btn" data-bf-copy="${i}">COPY</button>
          <button type="button" class="cmd-btn" data-bf-ask="${i}">ASK ABOUT THIS</button></div>
          <div class="s98-note">Source: ${esc(s.source)} · section "${esc(s.key)}" · composed ${ago(b.ts)} from the live engine, not re-read since.</div></div></section>`).join("");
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
  function hist() {
    $("bf-hist").innerHTML = (br.history || []).slice(1, 8).map(h => `<button type="button" data-bf-h="${h.ts}" class="${shown && Math.abs(shown.ts - h.ts) < 1 ? "on" : ""}" title="Open this brief in full">${new Date(h.ts * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })} · ${esc(h.kind)} · ${h.n} sections ▸</button>`).join("") || "<i>none yet</i>";
  }
  async function load() {
    try {
      [br, tr] = await Promise.all([fetch("/api/brief").then(r => r.json()), fetch("/api/trips").then(r => r.json())]);
      $("bf-sub").textContent = br.latest ? `latest: ${br.latest.kind} brief, ${ago(br.latest.ts)} · ${br.latest.sections.length} sections` : "no brief yet";
      if (!pinned && (!shown || !br.latest || Math.abs(shown.ts - br.latest.ts) >= 1)) doc(br.latest);
      trips(tr);
      $("bf-m").value = br.settings.morning || ""; $("bf-e").value = br.settings.evening || ""; $("bf-sp").checked = !!br.settings.speak;
      hist();
    } catch (e) { $("bf-sub").textContent = "unavailable · " + e.message; }
  }
  async function openEarlier(ts) {
    try {
      const res = await fetch(`/api/sections/brief/${ts}`, { cache: "no-store" });
      const r = res.status === 404 && !(res.headers.get("content-type") || "").includes("json") ? { ok: false, error: "earlier-brief service not installed on this server yet" } : await res.json();
      if (!r.ok) { flash(r.error || "unavailable", true); return; }
      pinned = true; doc(r.brief); hist();
      $("bf-sub").textContent = `showing an earlier brief (${ago(r.brief.ts)}) · BACK TO LATEST returns`;
    } catch (e) { flash("failed: " + e.message, true); }
  }
  function sayBrowser(text) {
    if (!window.speechSynthesis) { flash("this browser has no speech voice · use SPEAK ON PC", true); return; }
    if (speechSynthesis.speaking) { speechSynthesis.cancel(); return; }
    speechSynthesis.speak(Object.assign(new SpeechSynthesisUtterance(text), { rate: 1.02 }));
  }
  mount.addEventListener("click", async e => {
    const t = e.target;
    if (t.closest("#bf-now")) { t.disabled = true; $("bf-sub").textContent = "composing from every panel…";
      const r = await fetch("/api/brief/now", { method: "POST" }).then(r => r.json()); t.disabled = false;
      if (r.ok) { pinned = false; doc(r.brief); load(); } else $("bf-sub").textContent = r.error; return; }
    if (t.closest("#bf-say")) { const b = shown; if (b) sayBrowser(spoken(b)); return; }
    if (t.closest("#bf-pc")) {
      const b = shown; if (!b) { flash("no brief to speak yet", true); return; }
      const btn = t.closest("#bf-pc"); btn.disabled = true;
      try {
        const r = await (await fetch("/api/speak", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: spoken(b).slice(0, 1200) }) })).json();
        flash(r.spoken ? "speaking through the PC speakers" : (r.error || "the PC voice is off or muted"), !r.spoken);
      } catch (x) { flash("failed: " + x.message, true); }
      btn.disabled = false; return;
    }
    if (t.closest("#bf-copy")) {
      const b = shown; if (!b) return;
      navigator.clipboard?.writeText(textOf(b)).then(() => flash("brief copied as text")).catch(() => flash("clipboard blocked by the browser", true)); return;
    }
    if (t.closest("#bf-print")) {
      const b = shown; if (!b) return;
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
    const sx = t.closest("[data-bf-s]");
    if (sx) { const more = sx.parentElement.querySelector(".bf-more"); const open = more.hidden; more.hidden = !open; sx.setAttribute("aria-expanded", String(open)); return; }
    const b = shown;
    const rd = t.closest("[data-bf-read]"); if (rd && b) { const s = b.sections[+rd.dataset.bfRead]; sayBrowser(s.title.toLowerCase() + ". " + s.text); return; }
    const cp = t.closest("[data-bf-copy]"); if (cp && b) { const s = b.sections[+cp.dataset.bfCopy]; navigator.clipboard?.writeText(`${s.title}: ${s.text} (Source: ${s.source})`).then(() => { cp.textContent = "COPIED"; setTimeout(() => { cp.textContent = "COPY"; }, 1400); }).catch(() => {}); return; }
    const ak = t.closest("[data-bf-ask]");
    if (ak && b) { const s = b.sections[+ak.dataset.bfAsk]; const inp = document.getElementById("ask-input"); if (inp) { inp.value = `Tell me more about this from my situation brief (${s.title.toLowerCase()}): ${s.text}`; inp.dispatchEvent(new Event("input", { bubbles: true })); document.getElementById("ask-form")?.scrollIntoView({ behavior: "smooth", block: "center" }); inp.focus(); } return; }
    const jp = t.closest("[data-bf-jump]"); if (jp) { const sel = jp.dataset.bfJump; if (window.bucsJump) window.bucsJump(sel); else document.querySelector(sel)?.scrollIntoView({ behavior: "smooth", block: "center" }); return; }
    const hh = t.closest("[data-bf-h]"); if (hh) { openEarlier(hh.dataset.bfH); return; }
    if (t.closest("[data-bf=latest]")) { pinned = false; doc(br && br.latest); hist(); $("bf-sub").textContent = br && br.latest ? `latest: ${br.latest.kind} brief, ${ago(br.latest.ts)} · ${br.latest.sections.length} sections` : "no brief yet"; return; }
    const tp = t.closest("[data-trip]");
    if (tp) { const [la, lo, name] = tp.dataset.trip.split(","); if (window.bucsShowOnMap) window.bucsShowOnMap({ lat: +la, lon: +lo, label: name }); }
  });
  window.addEventListener("bucs:brief", () => { pinned = false; load(); });
  window.addEventListener("bucs-msg", e => { if ((e.detail || {}).type === "brief") { pinned = false; load(); } });
  let vis = false;
  if ("IntersectionObserver" in window) new IntersectionObserver(es => { vis = es[0].isIntersecting; if (vis) load(); }, { rootMargin: "200px" }).observe(mount);
  setInterval(() => { if (vis && !document.hidden) load(); }, 60000);
  window.SituationBrief = { reload: load };
})();
