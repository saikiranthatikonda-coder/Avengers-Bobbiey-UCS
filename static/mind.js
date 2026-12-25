/* v9.17 · AGENT MIND (awareness.py) — what the agents know right now, and what each answer actually read.
   Facts come from /api/awareness; the trace is built from the real-time engine's own events
   ({"type":"cmd"} stages: received → routed → grounding → thinking → delta → done). Nothing random. */
(function () {
  "use strict";
  const mount = document.getElementById("mind-mount");
  if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const COL = { jarvis: "#00d9ff", captain: "#3b82f6", stark: "#ff6b00", widow: "#c74545", hawkeye: "#a78bfa", hulk: "#22c55e",
    thor: "#facc15", vision: "#e879f9", doom: "#2bd46f", bob: "#f2c14e" };
  const NAME = { jarvis: "JARVIS", captain: "CAPTAIN", stark: "STARK", widow: "BLACK WIDOW", hawkeye: "HAWKEYE", hulk: "HULK",
    thor: "THOR", vision: "VISION", doom: "DOOM", bob: "BOB" };
  const SRC = { gps: "DEVICE GPS", travel: "TRAVEL MODE", set: "SET ON DASHBOARD" };
  mount.innerHTML = `
  <div class="bs-card ft-card mi-card">
    <div class="ft-head">
      <div class="ft-head-txt">
        <div class="ft-kicker">AGENT MIND · WHAT THE TEAM KNOWS · LIVE</div>
        <div class="bs-title" data-section="AGENT MIND">SEE WHAT JARVIS KNOWS.</div>
        <div class="bs-sub">Every answer starts from the same live facts: where you are, what's connected, which brain is answering, and every section the team can read. Ask anything and watch which sections it reads, and how fast.</div>
      </div>
      <div class="ft-actions"><span class="mi-stat" id="mi-stat"></span></div>
    </div>
    <div class="mi-grid">
      <div class="mi-left">
        <svg class="mi-sky" id="mi-sky" viewBox="0 0 400 400" role="img" aria-label="Sections the agents can read; lit ones were read by the latest answer"></svg>
        <div class="mi-legend"><span><i class="mi-dot"></i>readable section</span><span><i class="mi-dot on"></i>read by the latest answer</span></div>
      </div>
      <div class="mi-right">
        <div class="hz-h">KNOWS RIGHT NOW</div>
        <div class="mi-facts" id="mi-facts"><div class="ft-note">reading…</div></div>
        <div class="hz-h">THOUGHT TRACE</div>
        <div class="mi-trace" id="mi-trace"><div class="ft-note">Ask JARVIS anything (voice, the command bar or Ctrl+K). Each request appears here with the agent that took it, the sections it read and its measured timings.</div></div>
      </div>
    </div>
    <div class="ft-note">Timings are measured by the real-time engine on this PC. Lit sections are the ones whose live data was put in front of the agent for that answer.</div>
  </div>`;
  const $ = id => mount.querySelector("#" + id);
  let readers = [], nodes = {}, facts = null;
  const cmds = new Map(), order = [];

  function sky() {
    const n = readers.length, cx = 200, cy = 200;
    let h = `<defs><radialGradient id="mi-core" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="var(--accent-soft, #4dffff)"/><stop offset=".55" stop-color="var(--accent)" stop-opacity=".55"/><stop offset="1" stop-color="var(--accent)" stop-opacity="0"/></radialGradient></defs>`;
    h += `<circle cx="${cx}" cy="${cy}" r="150" class="mi-orbit"/><circle cx="${cx}" cy="${cy}" r="108" class="mi-orbit"/>`;
    h += `<g id="mi-beams"></g>`;
    readers.forEach((r, i) => {
      const ring = i % 2 ? 108 : 150, a = (i / n) * Math.PI * 2 - Math.PI / 2;
      const x = cx + Math.cos(a) * ring, y = cy + Math.sin(a) * ring;
      nodes[r.key] = { x, y, a };
      h += `<g class="mi-node" data-k="${esc(r.key)}"><circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="5"/><title>${esc(r.title)}</title></g>`;
    });
    h += `<circle cx="${cx}" cy="${cy}" r="46" fill="url(#mi-core)" class="mi-core"/><text x="${cx}" y="${cy + 4}" text-anchor="middle" class="mi-core-t" id="mi-core-t">JARVIS</text>`;
    h += `<g id="mi-labels"></g>`;
    $("mi-sky").innerHTML = h;
  }
  function light(keys, agent) {
    const svg = $("mi-sky"); if (!svg || !readers.length) return;
    svg.querySelectorAll(".mi-node.on").forEach(g => g.classList.remove("on"));
    const c = COL[agent] || "var(--accent)";
    let beams = "", labels = "";
    (keys || []).forEach(k => {
      const p = nodes[k]; if (!p) return;
      const g = svg.querySelector(`.mi-node[data-k="${CSS.escape(k)}"]`); if (g) { g.classList.add("on"); g.style.setProperty("--c", c); }
      beams += `<line x1="200" y1="200" x2="${p.x.toFixed(1)}" y2="${p.y.toFixed(1)}" class="mi-beam" style="--c:${c}"/>`;
      const t = (readers.find(r => r.key === k) || {}).title || k, lx = 200 + Math.cos(p.a) * 178, ly = 200 + Math.sin(p.a) * 178;
      labels += `<text x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" text-anchor="${Math.cos(p.a) > 0.3 ? "start" : Math.cos(p.a) < -0.3 ? "end" : "middle"}" class="mi-lab">${esc(t.split(/[·(/]/)[0].trim().slice(0, 22))}</text>`;
    });
    svg.querySelector("#mi-beams").innerHTML = beams;
    svg.querySelector("#mi-labels").innerHTML = labels;
    const ct = svg.querySelector("#mi-core-t"); if (ct) { ct.textContent = NAME[agent] || "JARVIS"; ct.style.fill = c; }
  }
  function drawFacts() {
    if (!facts) return;
    const row = (k, v, tag, cls) => `<div class="mi-f ${cls || ""}"><span class="mi-fk">${k}</span><span class="mi-fv">${v}</span>${tag ? `<span class="mi-tag">${tag}</span>` : ""}</div>`;
    const L = facts.location;
    let h = row("LOCATION", L && L.name ? esc(L.name) : L ? "set (details for the commander)" : "not known yet",
      L ? esc(SRC[L.source] || "DETECTED") + (L.pinned && L.source === "travel" ? " · PINNED" : "") : "", L && !["travel", "set", "gps"].includes(L.source) ? "warn" : "");
    h += row("AGENDA", esc(facts.agenda || "—"), "");
    h += row("BRAIN", esc(facts.brain || "—"), "", /offline/i.test(facts.brain || "") ? "warn" : "");
    if (facts.mic) h += row("MICROPHONE", esc(facts.mic.text), facts.mic.state === "ok" ? "" : facts.mic.state.toUpperCase(), facts.mic.state === "ok" ? "" : "bad");
    if (facts.live && facts.live.length) h += row("LIVE", esc(facts.live.join(" · ")), "");
    $("mi-facts").innerHTML = h;
    $("mi-stat").innerHTML = `<b>${readers.length}</b> sections readable`;
  }
  const fmt = ms => ms < 1000 ? `${Math.max(1, Math.round(ms))} ms` : `${(ms / 1000).toFixed(1)} s`;
  function trace() {
    const list = order.slice(-6).reverse().map(id => cmds.get(id)).filter(Boolean);
    if (!list.length) return;
    $("mi-trace").innerHTML = list.map(c => {
      const col = COL[c.agent] || "var(--accent)";
      const st = s => c.stages.has(s) ? "on" : "";
      return `<div class="mi-t ${c.done ? (c.failed ? "bad" : "done") : "live"}" style="--c:${col}">
        <div class="mi-tq">“${esc(c.text)}”</div>
        <div class="mi-pipe">
          <span class="mi-s on">HEARD</span><i></i>
          <span class="mi-s ${c.agent ? "on" : ""}">${c.agent ? esc(NAME[c.agent] || c.agent.toUpperCase()) : "ROUTING"}${c.intent ? " · instant" : ""}</span><i></i>
          ${c.done && c.intent && !c.stages.has("grounding") ? `<span class="mi-s on">NO AI CALL · ANSWERED FROM LIVE DATA</span><i></i>` : `
          <span class="mi-s ${st("grounding")}">${c.sections.length ? `READ ${c.sections.length}` : c.live ? "LIVE WEB" : "READ"}</span><i></i>
          <span class="mi-s ${c.first != null ? "on" : ""}">${c.first != null ? `FIRST WORD ${fmt(c.first)}` : c.done ? "NO STREAM" : "THINKING"}</span><i></i>`}
          <span class="mi-s ${c.done ? "on" : ""}">${c.done ? (c.failed ? "FAILED" : `DONE ${fmt(c.total)}`) : "…"}</span>
        </div>
        ${c.sections.length ? `<div class="mi-secs">${c.sections.map(k => `<span>${esc(((readers.find(r => r.key === k) || {}).title || k).split(/[·(]/)[0].trim())}</span>`).join("")}</div>` : ""}
      </div>`;
    }).join("");
  }
  window.addEventListener("bucs-msg", e => {
    const m = e.detail || {};
    if (m.type !== "cmd" || !m.id || m.stage === "delta" && cmds.has(m.id) && cmds.get(m.id).first != null) return;
    let c = cmds.get(m.id);
    if (!c) {
      if (!m.text) return;
      c = { text: m.text, agent: null, sections: [], stages: new Set(), first: null, total: 0, done: false, failed: false, live: false, intent: null };
      cmds.set(m.id, c); order.push(m.id);
      light([], null);
      while (order.length > 30) cmds.delete(order.shift());
    }
    c.stages.add(m.stage);
    if (m.agent) c.agent = m.agent;
    if (m.stage === "grounding") {
      if (m.sources === "dashboard") { c.sections = m.sections || []; light(c.sections, c.agent); }
      else c.live = true;
    }
    if (m.stage === "delta" && c.first == null) c.first = m.t_ms;
    if (["done", "failed", "cancelled"].includes(m.stage)) {
      c.done = true; c.failed = m.stage !== "done"; c.total = m.t_ms || 0; c.intent = m.intent || null;
      if (c.first == null && m.marks && m.marks.first_token_ms != null) c.first = m.marks.first_token_ms;
    }
    trace();
  });
  async function load() {
    try {
      const r = await fetch("/api/awareness"); if (!r.ok) return;
      facts = await r.json();
      if (!readers.length && facts.readers) { readers = facts.readers; sky(); if (facts.last_grounding && facts.last_grounding.sections) light(facts.last_grounding.sections, "jarvis"); }
      drawFacts();
    } catch (e) { /* next tick */ }
  }
  load();
  setInterval(() => { const b = mount.getBoundingClientRect(); if (b.bottom > -200 && b.top < innerHeight + 200 && !document.hidden) load(); }, 20000);
  window.addEventListener("bucs:location-changed", load);
})();
