/* LIVE PULSE · v9.8 — a compact strip of real-time mini visualisations under the top columns.
   Every value is real, from this BUCS server:
     · CPU / memory / disk / network ↓↑   hub "metrics" messages (psutil, every ~2 s)
     · latency + packet loss               hub "net" messages (network probe, every ~15 s)
     · agents active / total               hub "snapshot" + "agent" status messages
     · risk score + open threats           GET /api/threats (risk history is the server's own) + hub "risk"
     · mic level + voice state             hub "mic" / "voice" messages (only while the voice loop runs)
     · hub events per minute               count of hub messages (periodic telemetry excluded)
   History lives in memory only (3-5 min windows). Nothing is simulated: tiles say "waiting for
   data" until a real value arrives and "STALE" when a source goes quiet.
   One requestAnimationFrame draws all sparklines, only when new data arrived and the strip is on
   screen and the tab visible. Each tile is a button: it opens the related section (SectionShell
   focus view) or scrolls to it. */
(function () {
  "use strict";
  if (document.getElementById("lp-strip")) return;

  const now = () => Date.now();
  const WIN = 180e3;                                   // 3 min window for 2 s telemetry
  const reduceMotion = () => { try { return matchMedia("(prefers-reduced-motion: reduce)").matches; } catch (e) { return false; } };

  // ── series store ──────────────────────────────────────────────────────────
  const S = {};                                        // name -> [{t, v}]
  function push(name, v, win) {
    if (typeof v !== "number" || !isFinite(v)) return;
    const a = S[name] || (S[name] = []);
    const t = now();
    a.push({ t, v });
    const cut = t - (win || WIN);
    while (a.length && a[0].t < cut) a.shift();
  }
  const last = name => { const a = S[name]; return a && a.length ? a[a.length - 1] : null; };

  const st = {
    metricsAt: 0, netAt: 0, micAt: 0, threatsAt: 0, agents: new Map(), agentsAt: 0,
    risk: null, level: null, open: null, bySev: null, voice: null, voiceAt: 0, trigger: null, latency: null, loss: null, disk: null,
    events: [],                                        // timestamps of non-periodic hub messages (5 min)
    seenAny: false,
  };

  // ── tiles ────────────────────────────────────────────────────────────────
  const TILES = [
    { k: "cpu", label: "CPU", target: "bottom-strip", hint: "Resource monitor" },
    { k: "mem", label: "MEMORY", target: "bottom-strip", hint: "Resource monitor" },
    { k: "disk", label: "DISK", target: "bottom-strip", hint: "Resource monitor" },
    { k: "net", label: "NETWORK ↓↑", target: "devices-mount", hint: "Devices & connectivity" },
    { k: "lat", label: "LATENCY", target: "mesh-mount", hint: "Device mesh" },
    { k: "agents", label: "AGENTS", target: "#avengers-panel", hint: "Agent Army" },
    { k: "risk", label: "RISK", target: "threat-row", hint: "Threat matrix" },
    { k: "threats", label: "OPEN THREATS", target: "threat-row", hint: "Security operations" },
    { k: "mic", label: "MIC · VOICE", target: "audio-mount", hint: "Bluetooth mic & headphones" },
    { k: "evt", label: "EVENTS / MIN", target: "#event-stream", hint: "Live event stream" },
  ];

  const strip = document.createElement("div");
  strip.className = "lp-strip";
  strip.id = "lp-strip";
  strip.setAttribute("role", "region");
  strip.setAttribute("aria-label", "Live pulse: real-time system telemetry");
  strip.innerHTML = `<div class="lp-k" aria-hidden="true"><span class="lp-dot"></span>LIVE<br>PULSE</div>` + TILES.map(t => `
    <button type="button" class="lp-tile lp-wait" data-k="${t.k}" title="${t.hint} · click to open">
      <span class="lp-l">${t.label}</span>
      <span class="lp-v" aria-live="off">—</span>
      <span class="lp-s">waiting for data…</span>
      <canvas class="lp-c" aria-hidden="true"></canvas>
    </button>`).join("");
  const anchor = document.querySelector("main.hud-grid");
  if (anchor) anchor.after(strip); else document.body.prepend(strip);

  const tiles = {};
  for (const el of strip.querySelectorAll(".lp-tile")) {
    const k = el.dataset.k;
    tiles[k] = { el, v: el.querySelector(".lp-v"), s: el.querySelector(".lp-s"), c: el.querySelector(".lp-c"), w: 0, h: 0, dirty: true, def: TILES.find(t => t.k === k) };
  }

  // ── navigation ───────────────────────────────────────────────────────────
  strip.addEventListener("click", e => {
    const b = e.target.closest(".lp-tile"); if (!b) return;
    const t = tiles[b.dataset.k].def;
    go(t.target);
  });
  function go(target) {
    if (target[0] !== "#" && window.SectionShell && window.SectionShell.focus(target)) return;
    const el = target[0] === "#" ? document.querySelector(target) : (document.getElementById(target) || document.querySelector("." + target));
    if (!el) return;
    el.scrollIntoView({ block: el.offsetHeight > window.innerHeight * 0.8 ? "start" : "center", behavior: reduceMotion() ? "auto" : "smooth" });
    el.classList.remove("ss-flash-el"); void el.offsetWidth; el.classList.add("ss-flash-el");
    setTimeout(() => el.classList.remove("ss-flash-el"), 1300);
  }

  // ── formatting ───────────────────────────────────────────────────────────
  const kbps = v => (v >= 1024 ? (v / 1024).toFixed(v >= 10240 ? 0 : 1) + " MB/s" : Math.round(v) + " KB/s");
  const ago = t => { const s = Math.round((now() - t) / 1000); return s < 90 ? s + " s" : Math.round(s / 60) + " min"; };
  function setText(tile, v, s) {
    if (tile.v._t !== v) { tile.v.textContent = v; tile.v._t = v; }
    if (tile.s._t !== s) { tile.s.textContent = s; tile.s._t = s; }
  }
  function setState(tile, cls) {
    const el = tile.el;
    el.classList.toggle("lp-wait", cls === "wait");
    el.classList.toggle("lp-stale", cls === "stale");
    el.classList.toggle("lp-warn", cls === "warn");
    el.classList.toggle("lp-crit", cls === "crit");
  }
  const micPct = v => Math.max(0, Math.min(100, (Math.log10(Math.max(v, 100)) - 2) / (Math.log10(32767) - 2) * 100));

  // ── text/state refresh (cheap; runs on data and once a second for staleness) ──
  function paintText() {
    const t = now();
    // metrics family
    const mStale = st.metricsAt && t - st.metricsAt > 10e3;
    for (const [k, unit] of [["cpu", "%"], ["mem", "%"]]) {
      const tl = tiles[k], p = last(k);
      if (!p) { setState(tl, "wait"); continue; }
      const a = S[k], avg = a.reduce((x, y) => x + y.v, 0) / a.length;
      const mx = Math.max(...a.map(x => x.v));
      setText(tl, p.v.toFixed(0) + unit, mStale ? `STALE · ${ago(st.metricsAt)} ago` : `avg ${avg.toFixed(0)} · peak ${mx.toFixed(0)} · ${Math.round(a.length > 1 ? (t - a[0].t) / 60e3 * 10 : 0) / 10} min`);
      setState(tl, mStale ? "stale" : p.v >= 90 ? "crit" : p.v >= 75 ? "warn" : "");
    }
    { const tl = tiles.disk;
      if (st.disk == null) setState(tl, "wait");
      else { setText(tl, st.disk.toFixed(0) + "%", mStale ? `STALE · ${ago(st.metricsAt)} ago` : "system drive used");
             setState(tl, mStale ? "stale" : st.disk >= 95 ? "crit" : st.disk >= 85 ? "warn" : ""); } }
    { const tl = tiles.net, d = last("down"), u = last("up");
      if (!d || !u) setState(tl, "wait");
      else { setText(tl, `${kbps(d.v)}`, mStale ? `STALE · ${ago(st.metricsAt)} ago` : `↑ ${kbps(u.v)} · this machine`); setState(tl, mStale ? "stale" : ""); } }
    { const tl = tiles.lat, p = last("lat");
      if (!p) { setState(tl, "wait"); if (st.netAt) setText(tl, "—", "probe returned no latency"); }
      else { const stale = t - st.netAt > 60e3;
             setText(tl, Math.round(p.v) + " ms", stale ? `STALE · ${ago(st.netAt)} ago` : `loss ${st.loss != null ? st.loss + "%" : "—"} · probe ${ago(st.netAt)} ago`);
             setState(tl, stale ? "stale" : (st.loss || 0) >= 5 || p.v >= 300 ? "warn" : ""); } }
    { const tl = tiles.agents, n = st.agents.size;
      if (!n) setState(tl, "wait");
      else { let act = 0; for (const a of st.agents.values()) if (a.status && a.status !== "idle") act++;
             const busy = [...st.agents.values()].filter(a => a.status && a.status !== "idle").map(a => a.name).slice(0, 2).join(", ");
             setText(tl, `${act}/${n}`, act ? `active: ${busy}` : "all idle · ready"); setState(tl, ""); } }
    { const tl = tiles.risk;
      if (st.risk == null) setState(tl, "wait");
      else { setText(tl, `${Math.round(st.risk)}`, `/100 · ${(st.level || "—").toUpperCase()}`);
             setState(tl, st.level === "high" ? "crit" : st.level === "elevated" || st.level === "medium" ? "warn" : ""); } }
    { const tl = tiles.threats;
      if (st.open == null) setState(tl, st.threatsErr ? "stale" : "wait");
      else { const sv = st.bySev || {};
             setText(tl, String(st.open), st.threatsErr ? `STALE · ${st.threatsErr}` : `high ${sv.high || 0} · med ${sv.medium || 0} · low ${sv.low || 0}`);
             setState(tl, st.threatsErr ? "stale" : (sv.critical || sv.high) ? "crit" : st.open ? "warn" : ""); } }
    { const tl = tiles.mic, p = last("mic");
      const live = p && t - st.micAt < 5e3;
      const vs = st.voice && t - st.voiceAt < 600e3 ? st.voice.toUpperCase() : null;
      if (!p) { setState(tl, "wait"); if (vs) setText(tl, vs, "no mic level from the voice loop yet"); else if (st.micOff) setText(tl, "off", "voice listener is off"); }
      else { setText(tl, live ? Math.round(micPct(p.v)) + "%" : "idle", live ? `${vs || "LISTENING"} · peak ${p.v}` : `voice loop quiet · last level ${ago(st.micAt)} ago`);
             setState(tl, live ? "" : "stale"); } }
    { const tl = tiles.evt;
      if (!st.seenAny) setState(tl, "wait");
      else { const n1 = st.events.filter(x => t - x < 60e3).length;
             setText(tl, String(n1), `${st.events.length} in 5 min · hub messages`); setState(tl, ""); } }
  }

  // ── sparkline drawing: one rAF for everything ───────────────────────────
  let raf = 0, onScreen = true, accent = "#00d9ff", accentAt = 0;
  function readAccent() {
    if (now() - accentAt < 10e3) return;
    accentAt = now();
    try { const v = getComputedStyle(document.body).getPropertyValue("--accent").trim(); if (v) accent = v; } catch (e) {}
  }
  function request() {
    if (raf || document.hidden || !onScreen) return;
    raf = requestAnimationFrame(draw);
  }
  function markAll() { for (const k in tiles) tiles[k].dirty = true; request(); }
  function prep(tl) {
    const c = tl.c, dpr = Math.min(2, window.devicePixelRatio || 1);
    const w = tl.w, h = tl.h;
    if (!w || !h) return null;
    if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
    const g = c.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    return g;
  }
  function spark(g, w, h, arr, opt) {
    if (!arr || arr.length < 2) return;
    if (opt.map) arr = arr.map(p => ({ t: p.t, v: opt.map(p.v) }));   // mic: log-scale % rather than raw peaks
    const t1 = now(), t0 = t1 - (opt.win || WIN);
    let lo = opt.min != null ? opt.min : Math.min(...arr.map(p => p.v));
    let hi = opt.max != null ? opt.max : Math.max(...arr.map(p => p.v));
    if (opt.max == null) hi = Math.max(hi * 1.15, (opt.floor || 1));
    if (hi - lo < 1e-6) hi = lo + 1;
    const X = tt => (Math.max(t0, tt) - t0) / (t1 - t0) * (w - 3) + 1;
    const Y = v => h - 2 - (Math.min(hi, Math.max(lo, v)) - lo) / (hi - lo) * (h - 5);
    g.beginPath();
    arr.forEach((p, i) => (i ? g.lineTo(X(p.t), Y(p.v)) : g.moveTo(X(p.t), Y(p.v))));
    g.strokeStyle = opt.color; g.lineWidth = 1.3; g.globalAlpha = opt.alpha || 1; g.stroke();
    if (opt.fill) {
      g.lineTo(X(arr[arr.length - 1].t), h); g.lineTo(X(arr[0].t), h); g.closePath();
      g.globalAlpha = 0.16; g.fillStyle = opt.color; g.fill();
    }
    g.globalAlpha = 1;
    const lp = arr[arr.length - 1];
    g.beginPath(); g.arc(X(lp.t), Y(lp.v), 1.8, 0, Math.PI * 2); g.fillStyle = opt.color; g.fill();
  }
  function bar(g, w, h, pct, color, mark) {
    g.fillStyle = "rgba(100,200,255,0.10)"; g.fillRect(0, h / 2 - 3, w, 6);
    g.fillStyle = color; g.fillRect(0, h / 2 - 3, w * Math.max(0, Math.min(1, pct / 100)), 6);
    if (mark != null) { g.fillStyle = "#ffd84d"; g.fillRect(w * Math.min(1, mark / 100) - 1, h / 2 - 7, 2, 14); }
  }
  const sevColor = { critical: "#ff3b5c", high: "#ff8c42", medium: "#ffd84d", low: "#4dd2ff", info: "#6b94b4" };
  function draw() {
    raf = 0;
    readAccent();
    const warnC = "#ffd84d";
    for (const k in tiles) {
      const tl = tiles[k];
      if (!tl.dirty) continue;
      tl.dirty = false;
      const g = prep(tl); if (!g) continue;
      const w = tl.w, h = tl.h;
      if (k === "cpu" || k === "mem") spark(g, w, h, S[k], { min: 0, max: 100, color: accent, fill: true });
      else if (k === "disk") { if (st.disk != null) bar(g, w, h, st.disk, st.disk >= 85 ? warnC : accent); }
      else if (k === "net") {
        const hi = Math.max(1, ...(S.down || []).map(p => p.v), ...(S.up || []).map(p => p.v)) * 1.15;
        spark(g, w, h, S.down, { min: 0, max: hi, color: accent, fill: true });
        spark(g, w, h, S.up, { min: 0, max: hi, color: "#ff8c42", alpha: 0.9 });
      }
      else if (k === "lat") spark(g, w, h, S.lat, { min: 0, floor: 50, color: accent, fill: true, win: 300e3 });
      else if (k === "risk") spark(g, w, h, S.risk, { min: 0, max: 100, color: st.level === "high" ? "#ff3b5c" : accent, fill: true, win: 300e3 });
      else if (k === "mic") {
        const p = last("mic");
        if (p && now() - st.micAt < 5e3) bar(g, w, h * 0.55, micPct(p.v), accent, st.trigger != null ? micPct(st.trigger) : null);
        g.save(); g.translate(0, h * 0.5);
        spark(g, w, h * 0.5, S.mic, { min: 0, max: 100, color: accent, alpha: 0.55, win: 60e3, map: micPct });
        g.restore();
      }
      else if (k === "agents") {
        const list = [...st.agents.values()]; if (!list.length) continue;
        const gap = 2, sw = (w - gap * (list.length - 1)) / list.length;
        list.forEach((a, i) => {
          const on = a.status && a.status !== "idle";
          g.globalAlpha = on ? 1 : 0.22; g.fillStyle = a.color || accent;
          g.fillRect(i * (sw + gap), on ? 2 : h / 2 - 2, sw, on ? h - 4 : 4);
        });
        g.globalAlpha = 1;
      }
      else if (k === "threats") {
        const sv = st.bySev; if (!sv) continue;
        const order = ["critical", "high", "medium", "low", "info"];
        const tot = order.reduce((x, s) => x + (sv[s] || 0), 0);
        if (!tot) { g.fillStyle = "rgba(100,200,255,0.10)"; g.fillRect(0, h / 2 - 3, w, 6); continue; }
        let x = 0;
        for (const s of order) { const n = sv[s] || 0; if (!n) continue; const bw = n / tot * w; g.fillStyle = sevColor[s]; g.fillRect(x, h / 2 - 4, Math.max(1, bw - 1), 8); x += bw; }
      }
      else if (k === "evt") {
        // 10 s buckets over the last 3 min
        const B = 18, t1 = now(), cnt = new Array(B).fill(0);
        for (const ts of st.events) { const i = Math.floor((t1 - ts) / 10e3); if (i >= 0 && i < B) cnt[B - 1 - i]++; }
        const mx = Math.max(1, ...cnt), bw = w / B;
        cnt.forEach((n, i) => { const bh = n / mx * (h - 3); g.globalAlpha = n ? 0.9 : 0.15; g.fillStyle = accent; g.fillRect(i * bw + 0.5, h - Math.max(1.5, bh), bw - 1.5, Math.max(1.5, bh)); });
        g.globalAlpha = 1;
      }
    }
  }

  // ── sizing + visibility ──────────────────────────────────────────────────
  if ("ResizeObserver" in window) {
    const ro = new ResizeObserver(ents => {
      for (const en of ents) {
        const tl = tiles[en.target.closest(".lp-tile").dataset.k];
        const r = en.contentRect; tl.w = Math.round(r.width); tl.h = Math.round(r.height); tl.dirty = true;
      }
      request();
    });
    for (const k in tiles) ro.observe(tiles[k].c);
  } else {
    for (const k in tiles) { const r = tiles[k].c.getBoundingClientRect(); tiles[k].w = r.width; tiles[k].h = r.height; }
  }
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(ents => { onScreen = ents[0].isIntersecting; if (onScreen) markAll(); }, { rootMargin: "100px" }).observe(strip);
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) markAll(); });

  // ── live data ────────────────────────────────────────────────────────────
  const PERIODIC = new Set(["metrics", "mic", "net"]);
  let textQueued = false;
  function queueText() { if (!textQueued) { textQueued = true; setTimeout(() => { textQueued = false; paintText(); }, 120); } }
  function dirty(...ks) { for (const k of ks) tiles[k].dirty = true; request(); queueText(); }

  window.addEventListener("bucs-msg", e => {
    const m = e.detail; if (!m || typeof m !== "object") return;
    const t = now();
    if (!PERIODIC.has(m.type)) {
      st.seenAny = true; st.events.push(t);
      while (st.events.length && st.events[0] < t - 300e3) st.events.shift();
      tiles.evt.dirty = true;
    } else if (!st.seenAny) { st.seenAny = true; }
    switch (m.type) {
      case "metrics":
        st.metricsAt = t;
        push("cpu", +m.cpu); push("mem", +m.mem); push("down", +m.net_down); push("up", +m.net_up);
        if (typeof m.disk === "number") st.disk = m.disk;
        dirty("cpu", "mem", "disk", "net"); break;
      case "net":
        st.netAt = t;
        if (typeof m.latency_ms === "number") push("lat", m.latency_ms, 300e3);
        st.loss = typeof m.loss_pct === "number" ? m.loss_pct : st.loss;
        dirty("lat"); break;
      case "snapshot":
        if (Array.isArray(m.agents)) {
          st.agents.clear();
          for (const a of m.agents) st.agents.set(a.name, { name: a.codename || a.name, status: a.status, color: a.color });
          dirty("agents");
        } break;
      case "agent":
        if (m.event === "status" && st.agents.has(m.agent)) { st.agents.get(m.agent).status = m.status; dirty("agents"); }
        break;
      case "risk":
        if (typeof m.score === "number") { st.risk = m.score; st.level = m.level || st.level; push("risk", m.score, 300e3); dirty("risk"); }
        break;
      case "threat-event":
        clearTimeout(st.thT); st.thT = setTimeout(loadThreats, 1500); break;
      case "mic":
        st.micAt = t; st.trigger = typeof m.trigger === "number" ? m.trigger : st.trigger;
        push("mic", +m.peak, 60e3); dirty("mic"); break;
      case "voice":
        if (m.event && !["heard", "routed", "unrouted", "handsfree", "engaged", "summon", "mic-quiet", "mic-silent"].includes(m.event)) { st.voice = m.event === "speak" ? "speaking" : m.event; st.voiceAt = t; dirty("mic"); }
        break;
    }
    request();
  });

  // ── REST seeds (real server state; no polling of external sources) ───────
  async function loadThreats() {
    try {
      const r = await fetch("/api/threats", { cache: "no-store" });
      if (!r.ok) throw new Error("HTTP " + r.status);
      const d = await r.json();
      st.threatsErr = null; st.threatsAt = now();
      if (typeof d.risk_score === "number") {
        st.risk = d.risk_score; st.level = d.level || st.level;
        if (!S.risk || S.risk.length < 2) {
          // seed the risk sparkline with the server's own recorded history (real timestamps)
          S.risk = (d.history || []).filter(h => typeof h.score === "number" && h.ts * 1000 > now() - 300e3).map(h => ({ t: h.ts * 1000, v: h.score }));
        }
        push("risk", d.risk_score, 300e3);
      }
      const active = (d.events || []).filter(ev => ev.stage === "active");
      st.open = (d.soc && typeof d.soc.investigations === "number") ? d.soc.investigations : active.length;
      const sv = {}; for (const ev of active) sv[ev.severity] = (sv[ev.severity] || 0) + 1;
      st.bySev = sv;
    } catch (e) { st.threatsErr = "threat feed unavailable"; }
    dirty("risk", "threats");
  }
  async function loadStatus() {
    try {
      const r = await fetch("/api/status", { cache: "no-store" });
      if (!r.ok) return;
      const d = await r.json();
      if (Array.isArray(d.agents) && !st.agents.size) for (const a of d.agents) st.agents.set(a.name, { name: a.codename || a.name, status: a.status, color: a.color });
      const m = d.metrics;
      if (m && typeof m.cpu === "number" && !S.cpu) {
        st.metricsAt = now();
        push("cpu", m.cpu); push("mem", m.mem); push("down", m.net_down); push("up", m.net_up);
        if (typeof m.disk === "number") st.disk = m.disk;
      }
      dirty("agents", "cpu", "mem", "disk", "net");
    } catch (e) { /* the WebSocket feed will fill the tiles */ }
  }
  async function loadMic() {                                  // no level can come while the listener itself is off: say so
    try {
      const d = await (await fetch("/api/audiolink", { cache: "no-store" })).json();
      st.micOff = !!d.in_use && d.in_use.input === "voice listener off";
      dirty("mic");
    } catch (e) { /* the tile keeps waiting */ }
  }
  loadStatus(); loadThreats(); setTimeout(loadMic, 3000);
  setInterval(() => { if (!document.hidden) loadThreats(); }, 30e3);
  // staleness / "x s ago" text and the event histogram roll forward once a second
  setInterval(() => { if (document.hidden) return; paintText(); tiles.evt.dirty = true; tiles.mic.dirty = true; request(); }, 1000);
  paintText();
})();
