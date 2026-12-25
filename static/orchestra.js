/* v9.13 · three new command sections
   HORIZON · NEXT 24 HOURS   (horizon.py)  your agenda laid over the hourly forecast + air quality
   TRUTH ENGINE              (truth.py)    how fresh and trustworthy every live feed is, right now
   MISSION SWARM             (swarm.py)    one goal → the team works in parallel → one cited answer
   Every value shown comes from the API with its source and time. Nothing here is random or estimated. */
(function () {
  "use strict";
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const j = async (url, opt) => { const r = await fetch(url, opt); let d = {}; try { d = await r.json(); } catch (e) {} if (!r.ok && !d.error) d.error = `HTTP ${r.status}`; return d; };
  const hm = t => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const hh = t => new Date(t * 1000).toLocaleTimeString([], { hour: "numeric" }).replace(/\s/g, "").toLowerCase();
  const age = s => s == null ? "never" : s < 90 ? `${Math.round(s)} s` : s < 5400 ? `${Math.round(s / 60)} min` : s < 172800 ? `${(s / 3600).toFixed(1)} h` : `${Math.round(s / 86400)} d`;
  const vis = el => { const r = el.getBoundingClientRect(); return r.bottom > -200 && r.top < innerHeight + 200 && !document.hidden; };

  /* ═════════════════════════ HORIZON ═════════════════════════ */
  (function horizon() {
    const mount = document.getElementById("horizon-mount");
    if (!mount) return;
    mount.innerHTML = `
    <div class="bs-card ft-card hz-card">
      <div class="ft-head">
        <div class="ft-head-txt">
          <div class="ft-kicker">HORIZON · NEXT 24 HOURS · LIVE</div>
          <div class="bs-title" data-section="HORIZON">YOUR DAY, AGAINST THE SKY</div>
          <div class="bs-sub" id="hz-sub">reading the forecast for where you are…</div>
        </div>
        <div class="ft-actions"><button class="cmd-btn" type="button" data-hz="ai" title="Ask the AI to plan around these facts">✦ PLAN MY DAY</button>
          <button class="cmd-btn" type="button" data-hz="refresh" title="Fetch again">↻</button></div>
      </div>
      <div class="hz-strip" id="hz-strip"><div class="ft-skel"></div></div>
      <div class="hz-ai" id="hz-ai" hidden></div>
      <div class="hz-grid">
        <div class="hz-col"><div class="hz-h">WHAT TO KNOW</div><ul class="hz-sum" id="hz-sum"></ul></div>
        <div class="hz-col"><div class="hz-h">YOUR EVENTS × WEATHER</div><div id="hz-events"></div></div>
      </div>
      <div class="ft-note" id="hz-src"></div>
    </div>`;
    const $ = id => mount.querySelector("#" + id);
    let data = null, timer = 0;

    function strip(d) {
      const H = d.hours || [];
      if (!H.length) return `<div class="ft-note">no hourly forecast</div>`;
      const W = 960, top = 18, ch = 70, rainH = 26, aqH = 8, evH = 18;
      const t0 = H[0].t, t1 = H[H.length - 1].t + 3600, X = t => ((t - t0) / (t1 - t0)) * W;
      const temps = H.map(h => h.temp).filter(v => v != null);
      const lo = Math.min(...temps) - 1, hi = Math.max(...temps) + 1, Y = v => top + ch - ((v - lo) / (hi - lo || 1)) * ch;
      const bw = W / H.length;
      let s = `<svg viewBox="0 0 ${W} ${top + ch + rainH + aqH + evH + 34}" class="hz-svg" preserveAspectRatio="none" role="img" aria-label="Next 24 hours: temperature, rain, air quality and your events">`;
      s += `<defs><linearGradient id="hzT" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="var(--warn)" stop-opacity=".55"/><stop offset="1" stop-color="var(--warn)" stop-opacity="0"/></linearGradient></defs>`;
      H.forEach((h, i) => { if (!h.day) s += `<rect x="${i * bw}" y="0" width="${bw + 0.5}" height="${top + ch + rainH}" fill="rgba(40,60,140,.18)"/>`; });
      (d.clear_windows || []).forEach(c => s += `<rect x="${X(c.from)}" y="2" width="${X(c.to) - X(c.from)}" height="${top + ch - 2}" rx="6" fill="rgba(43,212,111,.10)" stroke="rgba(43,212,111,.45)" stroke-dasharray="4 3"/><text x="${X(c.from) + 6}" y="13" class="hz-lbl hz-g">CLEAR ${c.hours} H</text>`);
      const pts = H.filter(h => h.temp != null).map(h => `${X(h.t + 1800).toFixed(1)},${Y(h.temp).toFixed(1)}`);
      s += `<path d="M${pts[0].split(",")[0]},${top + ch} L${pts.join(" L")} L${pts[pts.length - 1].split(",")[0]},${top + ch} Z" fill="url(#hzT)"/>`;
      s += `<polyline points="${pts.join(" ")}" fill="none" stroke="var(--warn)" stroke-width="2.2" class="hz-line"/>`;
      H.forEach((h, i) => { if (i % 3 === 0 && h.temp != null) s += `<text x="${X(h.t + 1800)}" y="${Y(h.temp) - 6}" class="hz-lbl" text-anchor="middle">${Math.round(h.temp)}°</text>`; });
      const ry = top + ch;
      H.forEach((h, i) => {
        const p = (h.rain_prob || 0) / 100;
        if (p > 0) s += `<rect x="${i * bw + 1}" y="${ry + rainH * (1 - p)}" width="${bw - 2}" height="${rainH * p}" rx="2" fill="rgba(77,160,255,${0.25 + 0.6 * p})"><title>${hm(h.t)} · rain ${Math.round(h.rain_prob)}% · ${h.rain_mm ?? 0} mm</title></rect>`;
      });
      const ay = ry + rainH + 2;
      H.forEach((h, i) => {
        const a = h.aqi; if (a == null) return;
        const c = a <= 50 ? "#2bd46f" : a <= 100 ? "#ffd23f" : a <= 150 ? "#ff8c42" : a <= 200 ? "#ff3b3b" : "#a050ff";
        s += `<rect x="${i * bw}" y="${ay}" width="${bw + 0.5}" height="${aqH}" fill="${c}" opacity=".8"><title>${hm(h.t)} · US AQI ${Math.round(a)}</title></rect>`;
      });
      const ey = ay + aqH + 4;
      (d.events || []).forEach(e => {
        const x = Math.max(0, X(e.start_ts)), w = Math.max(6, Math.min(W, X(e.end_ts)) - x), bad = (e.flags || []).length;
        s += `<g><rect x="${x}" y="${ey}" width="${w}" height="${evH}" rx="4" fill="${bad ? "rgba(255,90,90,.35)" : "rgba(0,217,255,.28)"}" stroke="${bad ? "var(--error)" : "var(--accent)"}"/><text x="${x + 4}" y="${ey + 12.5}" class="hz-lbl hz-ev">${esc((bad ? (e.flags[0].icon + " ") : "") + e.title).slice(0, Math.max(3, Math.floor(w / 6.2)))}</text><title>${esc(e.title)} · ${hm(e.start_ts)}${bad ? " · " + esc(e.flags.map(f => f.text).join("; ")) : ""}</title></g>`;
      });
      const ty = ey + evH + 14;
      H.forEach((h, i) => { if (i % 3 === 0) s += `<text x="${X(h.t)}" y="${ty}" class="hz-lbl hz-dim">${hh(h.t)}</text>`; });
      (d.sun || []).forEach(x => s += `<line x1="${X(x.t)}" x2="${X(x.t)}" y1="0" y2="${ry + rainH}" stroke="var(--warn)" stroke-dasharray="2 3" opacity=".7"/><text x="${X(x.t) + 3}" y="${ty + 12}" class="hz-lbl hz-sun">${x.kind === "sunrise" ? "☀↑" : "☀↓"} ${hm(x.t)}</text>`);
      const nx = X(Date.now() / 1000);
      s += `<line x1="${nx}" x2="${nx}" y1="0" y2="${ey + evH}" stroke="var(--accent)" stroke-width="2" class="hz-now"/><text x="${nx + 4}" y="${ty + 12}" class="hz-lbl hz-nowt">NOW</text>`;
      s += `</svg><div class="hz-legend"><span><i style="background:var(--warn)"></i>temperature</span><span><i style="background:rgba(77,160,255,.8)"></i>rain chance</span><span><i style="background:linear-gradient(90deg,#2bd46f,#ffd23f,#ff8c42,#ff3b3b)"></i>air quality (US AQI)</span><span><i style="background:rgba(43,212,111,.4)"></i>best clear window</span><span><i style="background:rgba(40,60,140,.5)"></i>night</span></div>`;
      return s;
    }

    function render() {
      const d = data;
      if (!d || !d.ok) { $("hz-sub").textContent = (d && d.error) || "forecast unavailable"; $("hz-strip").innerHTML = ""; return; }
      $("hz-sub").textContent = `${d.place || "your location"}${d.pinned ? " · pinned" : ""} · forecast ${age(Date.now() / 1000 - d.fetched_at)} old${d.stale_note ? " · " + d.stale_note : ""}`;
      $("hz-strip").innerHTML = strip(d);
      const flags = (d.day_flags || []).map(f => `<li class="hz-f hz-${f.level}">${f.icon} ${esc(f.text)}</li>`).join("");
      $("hz-sum").innerHTML = (d.summary || []).map(l => `<li>${esc(l)}</li>`).join("") + flags;
      const ev = d.events || [];
      $("hz-events").innerHTML = ev.length ? ev.slice(0, 8).map(e => `
        <div class="hz-e ${e.flags.length ? "hz-e-bad" : ""}"><div class="hz-et">${hm(e.start_ts)}</div>
          <div class="hz-eb"><b>${esc(e.title)}</b>${e.location ? ` <span class="hz-dimt">· ${esc(e.location)}</span>` : ""}${e.online ? ` <span class="hz-dimt">· online</span>` : ""}
          <div class="hz-ef">${e.flags.length ? e.flags.map(f => `<span class="hz-chip hz-${f.level}">${f.icon} ${esc(f.text)}</span>`).join("") : `<span class="hz-chip hz-ok">✓ ${e.temp != null ? Math.round(e.temp) + "°C, " : ""}${esc(e.sky || "fine")}</span>`}</div></div></div>`).join("")
        : `<div class="ft-note">No events in the next 24 hours${d.agenda_source === "disconnected" ? " · connect a calendar in CONNECTIONS to see them here" : ""}.</div>`;
      $("hz-src").innerHTML = `Sources: ${d.sources.map(s => s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.name)}</a>` : esc(s.name)).join(" · ")}. Flags use fixed thresholds (rain ≥ ${d.thresholds.rain_prob}% or ${d.thresholds.rain_mm} mm/h, UV ≥ ${d.thresholds.uv}, AQI ≥ ${d.thresholds.aqi_sensitive}, gusts ≥ ${d.thresholds.gust} km/h). Position rounded to ~1 km.${d.air_available ? "" : " Air quality unavailable right now."}`;
    }
    async function load() { data = await j("/api/horizon"); render(); }
    mount.addEventListener("click", async e => {
      const b = e.target.closest("[data-hz]"); if (!b) return;
      if (b.dataset.hz === "refresh") load();
      if (b.dataset.hz === "ai") {
        const box = $("hz-ai"); box.hidden = false; box.innerHTML = `<span class="hz-spin"></span> thinking over the measured facts…`;
        const r = await j("/api/horizon/advice");
        box.innerHTML = r.ok ? `<span class="hz-ai-k">${r.ai ? "✦ AI · " + esc(r.engine) : "PLAIN SUMMARY · " + esc(r.engine)}</span> ${esc(r.text)}` : esc(r.error || "unavailable");
      }
    });
    load();
    timer = setInterval(() => { if (vis(mount)) load(); }, 300000);
    window.addEventListener("bucs:location-changed", () => load());     // the place moved: re-read the next 24 hours
    setInterval(() => { if (data && data.ok && vis(mount)) $("hz-strip").innerHTML = strip(data); }, 60000);   // move NOW
    window.addEventListener("bucs-reboot", load);
  })();

  /* ═════════════════════════ TRUTH ENGINE ═════════════════════════ */
  (function truth() {
    const mount = document.getElementById("truth-mount");
    if (!mount) return;
    mount.innerHTML = `
    <div class="bs-card ft-card tr-card">
      <div class="ft-head">
        <div class="ft-head-txt">
          <div class="ft-kicker">TRUTH ENGINE · LIVE DATA ACCURACY</div>
          <div class="bs-title" data-section="TRUTH ENGINE">CAN YOU TRUST WHAT YOU SEE?</div>
          <div class="bs-sub" id="tr-sub">auditing every live feed…</div>
        </div>
        <div class="ft-actions"><button class="cmd-btn" type="button" data-tr="refresh" title="Audit every feed again now">↻ AUDIT NOW</button></div>
      </div>
      <div class="tr-top">
        <div class="tr-gauge" id="tr-gauge"></div>
        <div class="tr-side">
          <div class="tr-pills" id="tr-pills"></div>
          <div class="tr-clock" id="tr-clock"></div>
          <div class="tr-formula" id="tr-formula"></div>
        </div>
      </div>
      <div class="tr-list" id="tr-list"><div class="ft-skel"></div></div>
      <div class="ft-note">Each feed is graded on the age of its last good reading against the refresh budget it should keep: <b>fresh</b> within it, <b>aging</b> up to 3×, <b>stale</b> beyond, <b>down</b> failing now. Feeds you have not set up, and on-demand feeds nobody has opened yet (pending), are left out of the score. Read through BUCS's own API, exactly as the dashboard sees them.</div>
    </div>`;
    const $ = id => mount.querySelector("#" + id);
    const COL = { fresh: "var(--success)", aging: "var(--warn)", stale: "var(--stark)", down: "var(--error)", pending: "#8aa0b8", "not set up": "#56606c" };
    let data = null;

    function gauge(score) {
      const R = 54, C = 2 * Math.PI * R, v = score == null ? 0 : score / 100;
      const col = score == null ? "#56606c" : score >= 85 ? "var(--success)" : score >= 60 ? "var(--warn)" : "var(--error)";
      return `<svg viewBox="0 0 140 140" class="tr-svg"><circle cx="70" cy="70" r="${R}" class="tr-track"/>
        <circle cx="70" cy="70" r="${R}" class="tr-arc" stroke="${col}" stroke-dasharray="${(C * v).toFixed(1)} ${C.toFixed(1)}" transform="rotate(-90 70 70)" style="filter:drop-shadow(0 0 6px ${col})"/>
        <text x="70" y="70" text-anchor="middle" class="tr-num" fill="${col}">${score == null ? "—" : score}<tspan class="tr-pct">${score == null ? "" : "%"}</tspan></text>
        <text x="70" y="92" text-anchor="middle" class="tr-cap">TRUTH SCORE</text></svg>`;
    }
    function render() {
      const d = data; if (!d || !d.ok) { $("tr-sub").textContent = (d && d.error) || "unavailable"; return; }
      const rows = d.feeds || [];
      $("tr-sub").textContent = `${rows.length} feeds audited · ${new Date(d.generated * 1000).toLocaleTimeString()} · slowest answer ${Math.max(0, ...Object.values(d.latency_ms || {}))} ms`;
      $("tr-gauge").innerHTML = gauge(d.score);
      const n = d.by_grade || {}, off = rows.filter(r => r.grade === "not set up").length;
      $("tr-pills").innerHTML = ["fresh", "aging", "stale", "down", "pending"].map(g => `<span class="tr-pill" style="--c:${COL[g]}"><b>${n[g] || 0}</b> ${g}</span>`).join("") + (off ? `<span class="tr-pill" style="--c:${COL["not set up"]}"><b>${off}</b> not set up</span>` : "");
      const c = d.clock || {};
      $("tr-clock").innerHTML = c.ok ? `⏱ This PC's clock is <b>${Math.abs(c.drift_s) < 1 ? "in sync" : (c.drift_s > 0 ? "ahead" : "behind") + " by " + Math.abs(c.drift_s).toFixed(1) + " s"}</b> vs ${esc(c.reference)} (±1 s; every timestamp depends on it)` : `⏱ Clock check: ${esc(c.error || "unavailable")}`;
      $("tr-formula").textContent = d.formula || "";
      const groups = {};
      rows.forEach(r => (groups[r.group] = groups[r.group] || []).push(r));
      $("tr-list").innerHTML = Object.entries(groups).map(([g, rs]) => `<div class="tr-g"><div class="tr-gh">${esc(g)}</div>${rs.map(r => {
        const frac = r.age_s == null ? 0 : Math.min(1, r.age_s / (r.budget_s * 3));
        return `<div class="tr-r" title="${esc(r.error || r.note || "")}"><span class="tr-dot" style="--c:${COL[r.grade] || "#888"}"></span>
          <span class="tr-n">${esc(r.name)}${r.count != null ? ` <span class="tr-c">${r.count}</span>` : ""}</span>
          <span class="tr-bar"><i style="width:${(frac * 100).toFixed(0)}%;background:${COL[r.grade]}"></i><em style="left:33.3%"></em></span>
          <span class="tr-a">${r.grade === "not set up" ? "not set up" : r.age_s == null ? (r.error ? "error" : "waiting") : age(r.age_s) + " old"}</span>
          <span class="tr-g2" style="color:${COL[r.grade]}">${r.grade.toUpperCase()}</span></div>`;
      }).join("")}</div>`).join("");
    }
    async function load(force) { data = await j("/api/truth" + (force ? "?force=1" : "")); render(); }
    mount.addEventListener("click", e => { if (e.target.closest("[data-tr=refresh]")) load(true); });
    load();
    setInterval(() => { if (vis(mount)) load(); }, 30000);
    window.addEventListener("bucs-reboot", () => load(true));
  })();

  /* ═════════════════════════ MISSION SWARM ═════════════════════════ */
  (function swarm() {
    const mount = document.getElementById("swarm-mount");
    if (!mount) return;
    const IDEAS = ["Plan my next 24 hours", "Am I exposed to anything right now?", "What should I know before tomorrow?", "Is my PC and network healthy?"];
    mount.innerHTML = `
    <div class="bs-card ft-card sw-card">
      <div class="ft-head">
        <div class="ft-head-txt">
          <div class="ft-kicker">MISSION SWARM · AI ORCHESTRATION · LIVE</div>
          <div class="bs-title" data-section="MISSION SWARM">ONE GOAL. THE WHOLE TEAM. ONE ANSWER.</div>
          <div class="bs-sub" id="sw-sub">JARVIS splits your goal across the specialists, each reads its live data, VISION merges the answers with sources.</div>
        </div>
      </div>
      <form class="sw-form" id="sw-form"><input id="sw-goal" maxlength="300" placeholder="Give the team a goal… e.g. plan my afternoon around the weather" autocomplete="off" />
        <button class="cmd-btn sw-go" type="submit">▶ LAUNCH</button></form>
      <div class="sw-ideas">${IDEAS.map(i => `<button type="button" class="sw-idea" data-idea="${esc(i)}">${esc(i)}</button>`).join("")}</div>
      <div class="sw-stage"><svg class="sw-graph" id="sw-graph" viewBox="0 0 520 300"></svg><div class="sw-log" id="sw-log"></div></div>
      <div class="sw-answer" id="sw-answer" hidden></div>
      <div class="sw-hist" id="sw-hist"></div>
    </div>`;
    const $ = id => mount.querySelector("#" + id);
    let specs = {}, run = null, runs = [];
    const POS = (n, i) => { const a = -Math.PI / 2 + (i / n) * Math.PI * 2; return [260 + Math.cos(a) * 190, 150 + Math.sin(a) * 105]; };

    function graph() {
      const plan = run ? run.plan : Object.keys(specs).slice(0, 4).map(k => ({ agent: k, label: specs[k].label }));
      const n = plan.length || 1;
      const phase = run ? run.status : "idle";
      let s = `<defs><radialGradient id="swCore"><stop offset="0" stop-color="var(--accent)" stop-opacity=".9"/><stop offset="1" stop-color="var(--accent)" stop-opacity="0"/></radialGradient></defs>`;
      plan.forEach((p, i) => {
        const [x, y] = POS(n, i), a = run && run.agents[p.agent] || {}, st = a.status || (run ? "queued" : "idle");
        s += `<line x1="260" y1="150" x2="${x}" y2="${y}" class="sw-edge sw-${st}"/>`;
        if (st === "gathering" || st === "thinking") s += `<circle r="3.5" class="sw-pulse"><animateMotion dur="${st === "gathering" ? 1.1 : 1.6}s" repeatCount="indefinite" path="M${x},${y} L260,150"/></circle>`;
      });
      if (phase === "synthesising" || phase === "done") s += `<line x1="260" y1="150" x2="260" y2="272" class="sw-edge sw-${phase === "done" ? "done" : "thinking"}"/>`;
      s += `<circle cx="260" cy="150" r="46" fill="url(#swCore)" class="${run && run.status !== "done" ? "sw-core-on" : ""}"/><circle cx="260" cy="150" r="24" class="sw-node sw-jarvis"/><text x="260" y="154" text-anchor="middle" class="sw-t">JARVIS</text>`;
      plan.forEach((p, i) => {
        const [x, y] = POS(n, i), a = run && run.agents[p.agent] || {}, st = a.status || (run ? "queued" : "idle");
        s += `<g class="sw-ag sw-${st}"><circle cx="${x}" cy="${y}" r="20" class="sw-node"/><text x="${x}" y="${y + 3.5}" text-anchor="middle" class="sw-t">${esc((p.label || "").split(" ").pop().slice(0, 7))}</text>
          <text x="${x}" y="${y + 33}" text-anchor="middle" class="sw-st">${st === "done" ? `✓ ${a.facts ? a.facts.length : 0} fact${a.facts && a.facts.length === 1 ? "" : "s"} · ${(a.ms / 1000).toFixed(1)} s` : st}</text></g>`;
      });
      s += `<g class="sw-ag sw-${phase === "done" ? "done" : phase === "synthesising" ? "thinking" : "idle"}"><circle cx="260" cy="272" r="17" class="sw-node"/><text x="260" y="275.5" text-anchor="middle" class="sw-t">VISION</text></g>`;
      $("sw-graph").innerHTML = s;
    }
    function cite(text, facts) {
      const F = {}; (facts || []).forEach(f => F[f.id] = f);
      return esc(text).replace(/\[(S\d+)\]/g, (m, id) => F[id] ? `<span class="sw-cite" tabindex="0" title="${esc(F[id].text + " — " + F[id].source)}">${id}</span>` : m).replace(/\n/g, "<br>");
    }
    function answer() {
      const box = $("sw-answer");
      if (!run || run.status !== "done" && run.status !== "failed") { box.hidden = true; return; }
      box.hidden = false;
      if (run.status === "failed") { box.innerHTML = `<b>Mission failed:</b> ${esc(run.error || "")}`; return; }
      const facts = run.facts || [];
      box.innerHTML = `<div class="sw-ak">${run.synth_ai ? "✦ SYNTHESIS · " + esc(run.engine) : "TEAM FINDINGS · " + esc(run.engine)} · ${((run.finished - run.started) || 0).toFixed(1)} s · ${facts.length} live facts</div>
        <div class="sw-at">${cite(run.answer || "", facts)}</div>
        <details class="sw-src"><summary>Sources (${facts.length})</summary>${facts.map(f => `<div><b>${f.id}</b> <span class="sw-who">${esc((specs[f.agent] || {}).label || f.agent)}</span> ${esc(f.text)} <i>— ${esc(f.source)}</i></div>`).join("")}</details>`;
    }
    function hist() {
      $("sw-hist").innerHTML = runs.filter(r => !run || r.id !== run.id).slice(0, 4).map(r => `<button type="button" class="sw-h" data-run="${r.id}">${esc(r.goal)} <span>${r.status}</span></button>`).join("");
    }
    function log(t) { const l = $("sw-log"); l.insertAdjacentHTML("afterbegin", `<div>${new Date().toLocaleTimeString()} · ${t}</div>`); while (l.children.length > 14) l.lastChild.remove(); }
    async function load() { const d = await j("/api/swarm"); if (!d.ok) return; specs = d.specialists || {}; runs = d.runs || []; if (!run && runs[0]) run = runs[0]; graph(); answer(); hist(); }
    async function launch(goal) {
      const r = await j("/api/swarm/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ goal }) });
      if (!r.ok) { log(`<b class="sw-err">${esc(r.error)}</b>`); return; }
      run = r.run; run.agents = run.agents || {}; runs.unshift(run); $("sw-log").innerHTML = "";
      log(`mission: <b>${esc(goal)}</b>`); r.run.plan.forEach(p => log(`${esc(p.label)} ← ${esc(p.domain)} <i>(${esc(p.why)})</i>`));
      graph(); answer();
    }
    window.addEventListener("bucs-msg", e => {
      const m = e.detail || {}; if (m.type !== "swarm" || !run || m.run !== run.id) return;
      if (m.phase === "plan") { run.engine = m.engine; log(`engine: ${esc(m.engine)}`); }
      if (m.phase === "agent") {
        const a = run.agents[m.agent] = Object.assign(run.agents[m.agent] || {}, { status: m.status });
        const L = (specs[m.agent] || {}).label || m.agent;
        if (m.status === "thinking") { a.facts = new Array(m.facts || 0); log(`${esc(L)} read ${m.facts} live fact${m.facts === 1 ? "" : "s"}`); }
        if (m.status === "done") { a.ms = m.ms; a.answer = m.answer; log(`${esc(L)} answered in ${(m.ms / 1000).toFixed(1)} s${m.ai ? "" : " (facts only)"}`); }
      }
      if (m.phase === "synth") { run.status = "synthesising"; log("VISION is merging the answers"); }
      if (m.phase === "done") { run.status = "done"; run.answer = m.answer; run.synth_ai = m.synth_ai; run.facts = m.facts; run.finished = Date.now() / 1000; log("<b>mission complete</b>"); setTimeout(load, 400); }
      if (m.phase === "failed") { run.status = "failed"; run.error = m.error; log(`<b class="sw-err">${esc(m.error)}</b>`); }
      graph(); answer();
    });
    mount.addEventListener("submit", e => { e.preventDefault(); const g = $("sw-goal").value.trim(); if (g) launch(g); });
    mount.addEventListener("click", e => {
      const i = e.target.closest("[data-idea]"); if (i) { $("sw-goal").value = i.dataset.idea; launch(i.dataset.idea); }
      const h = e.target.closest("[data-run]"); if (h) { run = runs.find(r => r.id === h.dataset.run) || run; graph(); answer(); hist(); }
    });
    load();
  })();
})();
