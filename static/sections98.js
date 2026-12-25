/* SECTIONS 98 · v9.8 — THREAT ANALYTICS, COMMAND FLEET and SELF-HEALING operate as named.
   Injected into the existing cards (app.js keeps rendering them; this file only adds controls and
   drill-downs on top, re-applied after every re-render). Every value comes from a live endpoint:
     /api/threats + /api/sections/threats   the incidents behind a bar / segment / moment
     /api/fleet  + /api/sections/fleet/history   per-node CPU/MEM/DISK samples (since server start)
     /api/health + /api/sections/heal/history    per-check status/value samples (since server start)
   A missing source shows "unavailable"; nothing is generated in the browser. */
(function () {
  "use strict";
  if (window.__s98) return; window.__s98 = true;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const ago = t => { if (!t) return "—"; const s = Math.max(0, Date.now() / 1000 - t); return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : `${(s / 3600).toFixed(1)} h ago`; };
  const hm = t => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const getJSON = async u => { const r = await fetch(u, { cache: "no-store" }); if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); };
  const postJSON = async (u, b) => (await fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b || {}) })).json();
  const visible = el => { const r = el.getBoundingClientRect(); return r.bottom > -200 && r.top < innerHeight + 200 && !document.hidden; };
  const jump = sel => { if (window.bucsJump) window.bucsJump(sel); else document.querySelector(sel)?.scrollIntoView({ behavior: "smooth", block: "center" }); };

  /* ── shared drawer over a card ── */
  function drawerFor(card, label) {
    card.classList.add("s98-host");
    let d = card.querySelector(":scope > .s98-drawer"), opener = null;
    const close = () => { d.hidden = true; if (opener && opener.focus && card.contains(opener)) opener.focus(); };
    if (!d) {
      d = document.createElement("div"); d.className = "s98-drawer"; d.hidden = true; d.tabIndex = -1; d.setAttribute("role", "dialog"); d.setAttribute("aria-label", label);
      d.innerHTML = `<div class="s98-dh"><b></b><button type="button" class="s98-x" aria-label="Close detail">✕</button></div><div class="s98-db"></div>`;
      card.append(d);
      d.querySelector(".s98-x").addEventListener("click", close);
      d.addEventListener("keydown", e => { if (e.key === "Escape") { e.preventDefault(); close(); } });
    }
    return {
      open(title, html, key) {
        if (d.hidden) opener = document.activeElement;
        d.dataset.k = key || title; d.querySelector(".s98-dh b").textContent = title; d.querySelector(".s98-db").innerHTML = html;
        const wasHidden = d.hidden; d.hidden = false; if (wasHidden) { d.querySelector(".s98-x").focus({ preventScroll: true }); if (innerWidth < 700) d.scrollIntoView({ block: "nearest" }); }
        return d.querySelector(".s98-db");
      },
      close, get key() { return d.hidden ? null : d.dataset.k; }, el: d,
    };
  }
  const kv = rows => `<div class="s98-kv">${rows.filter(r => r[1] != null && r[1] !== "").map(([k, v]) => `<span>${esc(k)}</span><b>${v}</b>`).join("")}</div>`;
  function spark(vals, cls, max) {
    const v = vals.filter(x => x != null);
    if (v.length < 2) return "";
    const hi = max != null ? max : Math.max(...v), lo = max != null ? 0 : Math.min(...v), w = 200, h = cls === "s98-chart" ? 80 : 24;
    const pts = vals.map((x, i) => x == null ? null : `${(i / (vals.length - 1) * w).toFixed(1)},${(h - 2 - ((x - lo) / ((hi - lo) || 1)) * (h - 4)).toFixed(1)}`).filter(Boolean).join(" ");
    return `<svg class="${cls || "s98-spark"}" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><polyline points="${pts}"/></svg>`;
  }

  /* ═══ THREAT ANALYTICS ═══ */
  (function threats() {
    const card = document.getElementById("tic-analytics"); if (!card) return;
    const dist = document.getElementById("ta-dist"), cv = document.getElementById("risk-trend");
    const D = drawerFor(card, "Threat analytics detail");
    const RANGES = [[15, "15 MIN"], [30, "30 MIN"], [120, "2 H"], [0, "WHOLE BOARD"]];
    const CAT_COL = ["#00d9ff", "#ff8c42", "#b07cff", "#2bd46f", "#ffd84d", "#ff6b81", "#4dd2ff", "#f2c14e"];
    const SEV_COL = { critical: "#ff3c3c", high: "#ff8c42", medium: "#facc15", low: "#4dd2ff", info: "#7e96b3" };
    let range = 30, snap = null, board = null;
    try { range = +(localStorage.getItem("s98.ta.range") ?? 30); } catch (e) { /* private */ }
    const bar = document.createElement("div"); bar.className = "s98-ta-bar";
    bar.innerHTML = `<span class="s98-lbl">DRILL-DOWN</span><div class="s98-tabs" role="group" aria-label="Time range">${RANGES.map(([m, l]) => `<button type="button" class="s98-tab" data-ta-r="${m}">${l}</button>`).join("")}</div>
      <div class="s98-cats" id="s98-cats" role="group" aria-label="Incidents by category. Click a segment for its incidents"></div><span class="s98-lbl" id="s98-cat-l"></span>
      <button type="button" class="s98-tab" data-ta-all="1">ALL ▸</button>`;
    card.querySelector(".bs-head")?.after(bar);
    const label = card.querySelector(".ta-trend-label"), baseLabel = label ? label.textContent : "";
    if (cv) { cv.classList.add("s98-click"); cv.setAttribute("tabindex", "0"); cv.setAttribute("role", "button"); cv.setAttribute("aria-label", "Risk trend: click a moment for the incidents on the board then"); }
    const catColor = c => CAT_COL[Object.keys((snap && snap.by_category) || {}).sort().indexOf(c) % CAT_COL.length] || "#7e96b3";

    function paint() {
      bar.querySelectorAll("[data-ta-r]").forEach(b => { const on = +b.dataset.taR === range; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
      const c = (snap && snap.by_category) || {}, tot = Object.values(c).reduce((a, b) => a + b, 0);
      const keys = Object.keys(c).sort();
      document.getElementById("s98-cats").innerHTML = tot ? keys.map(k => `<button type="button" data-ta-cat="${esc(k)}" style="flex:${c[k]};background:${catColor(k)}" title="${esc(k)}: ${many(c[k], "incident")} · click for the list" aria-label="${esc(k)} ${c[k]} incidents"></button>`).join("") : "";
      document.getElementById("s98-cat-l").textContent = tot ? `${tot} by category` : snap ? "no incidents in range" : "loading…";
      if (dist) dist.querySelectorAll(".ta-d-row").forEach(r => {
        if (r.dataset.s98) return; r.dataset.s98 = "1";
        const sev = (r.querySelector(".ta-d-name")?.textContent || "").trim().toLowerCase();
        r.dataset.taSev = sev; r.setAttribute("tabindex", "0"); r.setAttribute("role", "button"); r.setAttribute("aria-label", `${sev} incidents: open the list`); r.title = "Click for these incidents";
      });
    }
    async function refresh() {
      try { snap = await getJSON(`/api/sections/threats${range ? "?minutes=" + range : ""}`); } catch (e) { snap = null; }
      paint();
      const k = D.key; if (k && k.startsWith("list:")) list(JSON.parse(k.slice(5)), true);
    }
    function row(e) {
      return `<button type="button" class="s98-li" style="--c:${SEV_COL[e.severity] || "#7e96b3"}" data-incident="${esc(e.id)}" title="${esc(e.detail || "open incident detail")}">
        <time>${hm(e.ts)}</time><span>${esc(e.title)}</span><small>${esc(e.severity.toUpperCase())} · ${esc(e.stage || "")}</small></button>`;
    }
    async function list(f, quiet) {
      const q = new URLSearchParams(); if (range) q.set("minutes", range); if (f.severity) q.set("severity", f.severity); if (f.category) q.set("category", f.category);
      const title = `${f.severity ? f.severity.toUpperCase() + " " : ""}${f.category ? f.category.toUpperCase() + " " : ""}INCIDENTS · ${range ? "LAST " + RANGES.find(r => r[0] === range)[1] : "WHOLE BOARD"}`;
      if (!quiet) D.open(title, `<div class="s98-empty">reading the threat engine…</div>`, "list:" + JSON.stringify(f));
      let r; try { r = await getJSON("/api/sections/threats?" + q); } catch (e) { r = { ok: false, error: e.message === "HTTP 404" ? "drill-down service not installed on this server yet" : e.message }; }
      if (!r.ok) { D.open(title, `<div class="s98-msg bad">${esc(r.error || "unavailable")}</div>`, "list:" + JSON.stringify(f)); return; }
      D.open(title, `<div class="s98-tabs" role="group" aria-label="Severity">${["", "critical", "high", "medium", "low"].map(s => `<button type="button" class="s98-tab${(f.severity || "") === s ? " on" : ""}" data-ta-sev="${s}">${s ? s.toUpperCase() + " " + (r.by_severity[s] || 0) : "ALL"}</button>`).join("")}</div>
        <div class="s98-list" style="margin-top:.4rem">${r.events.map(row).join("") || `<div class="s98-empty">no incidents match</div>`}</div>
        <div class="s98-note">${r.events.length} shown · click one for its full detail, ACK and lifecycle · ${esc(r.note)} (keeps ${r.board_max || "?"})</div>`, "list:" + JSON.stringify(f));
    }
    function trendAt(clientX) {
      const hist = (board && board.history) || []; if (hist.length < 2 || !cv) return null;
      const rc = cv.getBoundingClientRect(); const x = Math.max(0, Math.min(1, (clientX - rc.left - 2) / Math.max(1, rc.width - 4)));
      return hist[Math.round(x * (hist.length - 1))];
    }
    async function loadBoard() { try { board = await getJSON("/api/threats"); } catch (e) { board = null; } }
    function openMoment(h) {
      const evs = ((board && board.events) || []).filter(e => e.ts <= h.ts + 30 && h.ts - e.ts <= 1800);
      D.open(`RISK ${h.score} · ${hm(h.ts)}`, kv([["risk score", `${h.score} / 100`], ["moment", new Date(h.ts * 1000).toLocaleString()], ["window", "incidents still counting toward risk (raised ≤ 30 min before)"]])
        + `<div class="s98-h">ON THE BOARD THEN (${evs.length})</div><div class="s98-list">${evs.map(row).join("") || `<div class="s98-empty">none: the score was the baseline</div>`}</div>`
        + `<div class="s98-note">Risk samples: threats.py history (~30 min, 20 s ticks). Incidents: the latest ${((board && board.events) || []).length} on the board.</div>`, "moment");
    }
    if (cv) {
      cv.addEventListener("mousemove", e => { const h = trendAt(e.clientX); if (label) label.textContent = h ? `RISK ${h.score} · ${hm(h.ts)} · CLICK FOR INCIDENTS` : baseLabel; });
      cv.addEventListener("mouseleave", () => { if (label) label.textContent = baseLabel; });
      cv.addEventListener("click", async e => { await loadBoard(); const h = trendAt(e.clientX); if (h) openMoment(h); else D.open("RISK TREND", `<div class="s98-empty">collecting risk samples…</div>`); });
      cv.addEventListener("keydown", async e => { if (e.key !== "Enter" && e.key !== " ") return; e.preventDefault(); await loadBoard(); const hist = (board && board.history) || []; if (hist.length) openMoment(hist[hist.length - 1]); });
    }
    card.addEventListener("click", e => {
      const t = e.target.closest("[data-ta-r], [data-ta-all], [data-ta-cat], [data-ta-sev]"); if (!t || !card.contains(t)) return;
      if (t.dataset.taR != null) { range = +t.dataset.taR; try { localStorage.setItem("s98.ta.range", range); } catch (x) { /* private */ } refresh(); return; }
      if (t.dataset.taAll) return list({});
      if (t.dataset.taCat) return list({ category: t.dataset.taCat });
      if (t.dataset.taSev != null) { const k = D.key; const f = k && k.startsWith("list:") && t.closest(".s98-drawer") ? JSON.parse(k.slice(5)) : {}; f.severity = t.dataset.taSev || undefined; return list(f); }
    });
    card.addEventListener("keydown", e => { const r = e.target.closest && e.target.closest(".ta-d-row[data-ta-sev]"); if (r && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); r.click(); } });
    if (dist) new MutationObserver(paint).observe(dist, { childList: true });
    window.addEventListener("bucs-msg", e => { if ((e.detail || {}).type === "threat-event") refresh(); });
    setInterval(() => { if (visible(card)) refresh(); }, 20000);
    refresh();
  })();

  /* ═══ COMMAND FLEET ═══ */
  (function fleet() {
    const card = document.getElementById("fleet-card"), host = document.getElementById("fleet-nodes"); if (!card || !host) return;
    const D = drawerFor(card, "Fleet node detail");
    let nodes = [], hist = {}, metric = "cpu", show = "all", busy = false;
    const MI = { cpu: 1, mem: 2, disk: 3 };
    const bar = document.createElement("div"); bar.className = "s98-fl-bar";
    bar.innerHTML = `<div class="s98-tabs" role="group" aria-label="Show nodes">${["all", "online", "stale", "offline"].map(s => `<button type="button" class="s98-tab" data-fl-show="${s}">${s.toUpperCase()}</button>`).join("")}</div>
      <div class="s98-tabs" role="group" aria-label="Sparkline metric">${["cpu", "mem", "disk"].map(m => `<button type="button" class="s98-tab" data-fl-m="${m}">${m.toUpperCase()}</button>`).join("")}</div>
      <button type="button" class="s98-tab" data-fl-code="1" title="Copy the 6-character pairing code">COPY PAIR CODE</button>
      <button type="button" class="s98-tab" data-fl-pair="1" title="Open the join instructions">ADD NODE ▸</button>`;
    (document.getElementById("fleet-agg") || host).after(bar);

    function decorate() {
      bar.querySelectorAll("[data-fl-show]").forEach(b => { const on = b.dataset.flShow === show; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
      bar.querySelectorAll("[data-fl-m]").forEach(b => { const on = b.dataset.flM === metric; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
      host.querySelectorAll(".node-card").forEach(c => {
        const n = nodes[+c.dataset.idx];
        const st = n ? n.status : ["online", "stale", "offline"].find(s => c.classList.contains(s)) || "";
        c.classList.toggle("s98-hide", show !== "all" && st !== show);
        if (!c.hasAttribute("tabindex")) { c.setAttribute("tabindex", "0"); c.setAttribute("role", "button"); c.setAttribute("aria-label", `${n ? n.name : "node"}: open hardware detail`); }
        if (!n) return;
        const h = hist[n.node_id] || [];
        const vals = h.map(p => p[MI[metric]]);
        let box = c.querySelector(".s98-fl-x");
        if (!box) { box = document.createElement("div"); box.className = "s98-fl-x"; c.append(box); }
        box.innerHTML = `<div class="s98-fl-spark"><span title="${metric.toUpperCase()} over the last ${h.length ? Math.round((Date.now() / 1000 - h[0][0]) / 60) + " min" : "—"} (one sample per report)">${metric.toUpperCase()}</span>${spark(vals, "s98-spark", 100) || `<em>collecting…</em>`}<span class="s98-seen ${esc(n.status)}" title="last report ${esc(String(n.last_seen_sec))} s ago">${esc(n.status.toUpperCase())} · ${n.last_seen_sec}s</span><button type="button" class="s98-tab" data-fl-hist="${esc(n.node_id)}" aria-label="History of ${esc(n.name)}">HISTORY ▸</button><button type="button" class="s98-tab" data-fl-copy="${esc(n.node_id)}" title="Copy node id">ID</button></div>`;
      });
    }
    async function refresh() {
      if (busy) return; busy = true;
      try {
        const [f, h] = await Promise.all([getJSON("/api/fleet"), getJSON("/api/sections/fleet/history").catch(() => null)]);
        nodes = f.nodes || []; hist = (h && h.nodes) || {};
      } catch (e) { /* app.js shows the fleet state */ }
      busy = false; decorate();
      const k = D.key; if (k && k.startsWith("node:")) openHist(k.slice(5), true);
    }
    function openHist(id, quiet) {
      const n = nodes.find(x => x.node_id === id); if (!n) { if (!quiet) D.open("NODE", `<div class="s98-empty">this node is no longer reporting</div>`); return; }
      const h = hist[id] || [];
      const stat = i => { const v = h.map(p => p[i]).filter(x => x != null); return v.length ? `now ${v[v.length - 1]}% · min ${Math.min(...v)}% · max ${Math.max(...v)}%` : "no samples yet"; };
      D.open(`${n.name}${n.is_local ? " · LOCAL HOST" : ""} · LAST ${h.length ? Math.round((Date.now() / 1000 - h[0][0]) / 60) + " MIN" : "—"}`,
        kv([["status", `<span class="s98-seen ${esc(n.status)}">${esc(n.status.toUpperCase())}</span> last report ${n.last_seen_sec}s ago`], ["platform", esc(n.platform)], ["cores / RAM", `${n.cpu_cores || "?"} · ${n.mem_total_gb || "?"} GB`], ["GPU", n.gpu == null ? "N/A" : Math.round(n.gpu) + "%"], ["net", `↑ ${n.net_up_kbps ?? "—"} kbps · ↓ ${n.net_down_kbps ?? "—"} kbps`], ["AI", n.ollama && n.ollama.available ? `Ollama · ${many(n.ollama.count, "model")}` : "no local AI advertised"], ["node id", esc(n.node_id)], ["ip", esc(n.ip || "—")]])
        + ["cpu", "mem", "disk"].map(m => `<div class="s98-h">${m.toUpperCase()} · ${stat(MI[m])}</div>${spark(h.map(p => p[MI[m]]), "s98-chart", 100) || `<div class="s98-empty">collecting (one sample per report)</div>`}`).join("")
        + `<div class="s98-acts"><button type="button" class="cmd-btn" data-fl-detail="${esc(id)}">FULL HARDWARE DETAIL</button>${n.ip ? `<button type="button" class="cmd-btn" data-fl-copy="${esc(n.ip)}">COPY IP</button>` : ""}<button type="button" class="cmd-btn" data-fl-copy="${esc(id)}">COPY ID</button></div><div class="s98-note">Samples: each report this node sent since the server started (memory only, last hour).</div>`, "node:" + id);
    }
    card.addEventListener("click", async e => {
      const t = e.target.closest("[data-fl-show], [data-fl-m], [data-fl-code], [data-fl-pair], [data-fl-hist], [data-fl-copy], [data-fl-detail]");
      if (!t || !card.contains(t)) return;
      e.stopPropagation();                                   // never also open the node's modal
      const ds = t.dataset;
      if (ds.flShow) { show = ds.flShow; decorate(); return; }
      if (ds.flM) { metric = ds.flM; decorate(); return; }
      if (ds.flHist) return openHist(ds.flHist);
      if (ds.flCopy) { navigator.clipboard?.writeText(ds.flCopy).then(() => { const o = t.textContent; t.textContent = "COPIED"; setTimeout(() => { t.textContent = o; }, 1300); }).catch(() => {}); return; }
      if (ds.flCode) {
        let p = null; try { p = await getJSON("/api/fleet/paircode"); } catch (x) { /* shown below */ }
        if (!p || !p.code) t.textContent = p ? "NO CODE" : "UNAVAILABLE";
        else { try { await navigator.clipboard.writeText(p.code); t.textContent = "CODE COPIED"; } catch (x) { t.textContent = "CODE " + p.code; } }   // clipboard blocked: show it to read
        setTimeout(() => { t.textContent = "COPY PAIR CODE"; }, 4000); return;
      }
      if (ds.flPair) { const d = card.querySelector(".fleet-add"); if (d) { d.open = true; d.querySelector("summary")?.focus(); d.scrollIntoView({ behavior: "smooth", block: "nearest" }); } return; }
      if (ds.flDetail) { const i = nodes.findIndex(n => n.node_id === ds.flDetail); D.close(); host.querySelector(`.node-card[data-idx="${i}"]`)?.click(); }
    }, true);
    host.addEventListener("keydown", e => { const c = e.target.closest && e.target.closest(".node-card"); if (c && e.target === c && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); c.click(); } });
    new MutationObserver(() => decorate()).observe(host, { childList: true });
    let lastMsg = 0;
    window.addEventListener("bucs-msg", e => { if ((e.detail || {}).type === "fleet" && Date.now() - lastMsg > 5000) { lastMsg = Date.now(); if (visible(card)) refresh(); } });
    setInterval(() => { if (visible(card)) refresh(); }, 15000);
    refresh();
  })();

  /* ═══ SELF-HEALING ═══ */
  (function heal() {
    const card = document.getElementById("heal-card"), grid = document.getElementById("heal-grid"), log = document.getElementById("heal-log"); if (!card || !grid) return;
    const D = drawerFor(card, "Self-healing check detail");
    const NAMES = (typeof HEAL_NAMES !== "undefined" && HEAL_NAMES) || {};    // app.js labels
    const keyOf = name => Object.keys(NAMES).find(k => NAMES[k] === name) || name.toLowerCase();
    const ORDER = { fail: 0, warn: 1, unknown: 2, idle: 3, ok: 4 };
    let snap = null, hist = {}, lf = "all";
    const bar = document.createElement("div"); bar.className = "s98-heal-bar";
    bar.innerHTML = `<span class="s98-lbl pv-badge" id="s98-heal-l">WATCHDOG PASSES</span><div class="s98-strip" id="s98-heal-strip" role="img" aria-label="Worst status of each watchdog pass"></div>
      <button type="button" class="s98-tab" data-hl-run="1">RUN NOW</button>`;
    grid.before(bar);
    if (log) {
      const lt = document.createElement("div"); lt.className = "s98-tabs"; lt.setAttribute("role", "group"); lt.setAttribute("aria-label", "Filter repair log"); lt.style.margin = "0 0 .25rem";
      lt.innerHTML = [["all", "ALL"], ["repair", "REPAIRS"], ["error", "ERRORS"]].map(([k, l]) => `<button type="button" class="s98-tab" data-hl-f="${k}">${l}</button>`).join("");
      log.before(lt);
    }
    function passes() {                                       // group check samples into watchdog passes (same few seconds)
      const all = [];
      for (const [k, arr] of Object.entries(hist)) for (const p of arr) all.push([p[0], p[1], k]);
      all.sort((a, b) => a[0] - b[0]);
      const out = [];
      for (const s of all) {
        const last = out[out.length - 1];
        if (last && s[0] - last.ts <= 5) { if ((ORDER[s[1]] ?? 5) < (ORDER[last.st] ?? 5)) last.st = s[1]; }
        else out.push({ ts: s[0], st: s[1] });
      }
      return out.slice(-80);
    }
    function decorate() {
      grid.querySelectorAll(".heal-chk").forEach(c => {
        if (c.dataset.hlK) return;
        const name = (c.querySelector(".hc-name")?.textContent || "").trim();
        c.dataset.hlK = keyOf(name); c.setAttribute("tabindex", "0"); c.setAttribute("role", "button"); c.setAttribute("aria-label", `${name}: open check detail and history`);
      });
      const ps = passes();
      document.getElementById("s98-heal-strip").innerHTML = ps.map(p => `<i class="${esc(p.st)}" title="${hm(p.ts)} · ${esc(p.st)}"></i>`).join("");
      document.getElementById("s98-heal-l").textContent = ps.length ? `${ps.length} PASSES · ${ps.filter(p => p.st === "fail").length} FAILED` : "WATCHDOG PASSES · collecting";
      card.querySelectorAll("[data-hl-f]").forEach(b => { const on = b.dataset.hlF === lf; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
      if (log) { log.classList.toggle("s98-f-repair", lf === "repair"); log.classList.toggle("s98-f-error", lf === "error"); }
    }
    async function refresh() {
      try { const [s, h] = await Promise.all([getJSON("/api/health"), getJSON("/api/sections/heal/history").catch(() => null)]); snap = s; hist = (h && h.checks) || {}; } catch (e) { /* app.js shows state */ }
      decorate();
      const k = D.key; if (k && k.startsWith("chk:")) openCheck(k.slice(4), true);
    }
    function openCheck(key, quiet) {
      const c = snap && snap.checks && snap.checks[key];
      const name = NAMES[key] || key.toUpperCase();
      if (!c) { if (!quiet) D.open(name, `<div class="s98-empty">this check has not run yet</div>`); return; }
      const h = hist[key] || [];
      const words = name.toLowerCase().split(/\s+/).filter(w => w.length > 3).concat([key.replace("_", " ")]);
      const rel = ((snap && snap.log) || []).filter(e => words.some(w => String(e.msg).toLowerCase().includes(w)));
      const vals = h.map(p => p[2]);
      D.open(`${name} · ${String(c.status).toUpperCase()}`, kv([["status", esc(c.status)], ["detail", esc(c.detail)], ["value", c.value == null ? "—" : esc(String(c.value))], ["checked", `${new Date(c.ts * 1000).toLocaleTimeString()} (${ago(c.ts)})`], ["auto-repair", snap.auto ? "ON" : "OFF"]])
        + `<div class="s98-h">STATUS · LAST ${h.length} PASSES</div><div class="s98-strip">${h.map(p => `<i class="${esc(p[1])}" title="${hm(p[0])} · ${esc(p[1])}${p[2] != null ? " · " + p[2] : ""}"></i>`).join("") || ""}</div>${h.length ? "" : `<div class="s98-empty">history starts with the next pass (every 30 s)</div>`}`
        + (vals.filter(v => v != null).length >= 2 ? `<div class="s98-h">VALUE · min ${Math.min(...vals.filter(v => v != null))} · max ${Math.max(...vals.filter(v => v != null))}</div>${spark(vals, "s98-chart")}` : "")
        + `<div class="s98-h">REPAIR HISTORY (${rel.length})</div><div class="s98-list">${rel.map(e => `<div class="s98-li" style="--c:${e.level === "error" ? "#ff5d6c" : e.level === "warn" ? "#ffb86c" : "#2bd46f"}"><time>${hm(e.ts)}</time><span title="${esc(e.msg)}">${esc(e.msg)}</span><small>${esc(e.kind)}</small></div>`).join("") || `<div class="s98-empty">no repair has touched this check</div>`}</div>
        <div class="s98-acts"><button type="button" class="cmd-btn" data-hl-run="1">RUN CHECKS NOW</button><button type="button" class="cmd-btn" data-hl-diag="1">AI DIAGNOSE</button></div><div class="s98-msg" id="s98-hl-msg"></div>`, "chk:" + key);
    }
    card.addEventListener("click", async e => {
      const t = e.target.closest("[data-hl-run], [data-hl-diag], [data-hl-f], .heal-chk[data-hl-k]"); if (!t || !card.contains(t)) return;
      if (t.dataset.hlF) { lf = t.dataset.hlF; decorate(); return; }
      if (t.dataset.hlK && t.classList.contains("heal-chk")) return openCheck(t.dataset.hlK);
      if (t.dataset.hlRun) {
        t.disabled = true; const msg = document.getElementById("s98-hl-msg"); if (msg) msg.textContent = "running every check…";
        try { const r = await postJSON("/api/health/run"); if (r.ok === false && msg) { msg.textContent = r.error; msg.className = "s98-msg bad"; } } catch (x) { /* next refresh */ }
        t.disabled = false; await refresh();
        if (typeof refreshHeal === "function") refreshHeal();     // app.js repaints the grid + log
        return;
      }
      if (t.dataset.hlDiag) {
        t.disabled = true; const msg = document.getElementById("s98-hl-msg"); if (msg) { msg.textContent = "asking the connected AI…"; msg.className = "s98-msg"; }
        try { const r = await postJSON("/api/health/diagnose"); if (msg) { msg.textContent = r.text || r.error || "no answer"; msg.className = "s98-msg " + (r.ok === false ? "bad" : "ok"); } } catch (x) { if (msg) msg.textContent = "failed: " + x.message; }
        t.disabled = false; if (typeof refreshHeal === "function") refreshHeal();
      }
    });
    grid.addEventListener("keydown", e => { const c = e.target.closest && e.target.closest(".heal-chk"); if (c && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); c.click(); } });
    new MutationObserver(decorate).observe(grid, { childList: true });
    window.addEventListener("bucs-msg", e => { if ((e.detail || {}).type === "selfheal") refresh(); });
    setInterval(() => { if (visible(card)) refresh(); }, 30000);
    refresh();
  })();
})();
