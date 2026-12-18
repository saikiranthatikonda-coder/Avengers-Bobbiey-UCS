/* v9.17 · website · AGENT MIND interactive demo (scripted examples, clearly labelled) + scroll HUD.
   Deterministic: no randomness. In BUCS itself, answers come from your own live data. */
(function () {
  "use strict";
  // scroll progress HUD
  const bar = document.getElementById("hud-progress");
  if (bar) {
    const upd = () => { const h = document.documentElement; const m = h.scrollHeight - h.clientHeight; bar.style.width = (m > 0 ? (h.scrollTop / m) * 100 : 0) + "%"; };
    addEventListener("scroll", upd, { passive: true }); upd();
  }
  const root = document.getElementById("mind-demo");
  if (!root) return;
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const NODES = ["Agenda & inbox", "Horizon · 24 h", "Weather", "Truth Engine", "AI Frontier", "Routine Forge", "HYPERDRIVE", "Model Arena",
    "Mission Swarm", "Threat matrix", "Cyber analyst", "DOOM Sentinel", "Privacy Shield", "OSINT Theatre", "Disaster response", "Global map",
    "Radar", "Travel mode", "Device mesh", "Fleet", "Self-healing", "News", "Time machine", "Connections"];
  const AG = { JARVIS: "#00d9ff", CAPTAIN: "#3b82f6", DOOM: "#2bd46f", VISION: "#e879f9", "BLACK WIDOW": "#c74545", STARK: "#ff6b00" };
  const DEMOS = [
    { q: "What's on my agenda today?", agent: "CAPTAIN", via: "", reads: ["Agenda & inbox", "Horizon · 24 h", "Weather"], first: 640, total: 2.1,
      a: "Three events today. Your 4 pm site visit lands in the only rain window, so leave by 3:30 and take an umbrella." },
    { q: "Explain the Truth Engine", agent: "VISION", via: "AI LENS", reads: ["Truth Engine"], first: 520, total: 1.8,
      a: "In short: 34 of 35 live feeds are fresh, so the dashboard is trustworthy right now. One feed is waiting for its first reading." },
    { q: "Every weekday at 8am brief me", agent: "JARVIS", via: "ROUTINE FORGE", reads: ["Routine Forge"], first: 90, total: 0.2,
      a: "Scheduled: weekdays at 08:00 → live briefing. First run tomorrow at 08:00, with a source on every line." },
    { q: "Am I exposed to anything right now?", agent: "DOOM", via: "", reads: ["Threat matrix", "Cyber analyst", "DOOM Sentinel", "Privacy Shield"], first: 710, total: 2.6,
      a: "Risk is low. No open critical findings; one unknown host contacted this PC overnight, and it's on the Privacy Shield for you to label." },
    { q: "Open GitHub and search for qwen", agent: "JARVIS", via: "HYPERDRIVE · INSTANT", reads: ["HYPERDRIVE"], first: 0, total: 1.2,
      a: "Done: new tab → github.com → search “qwen”. Rule-based, so no AI call was needed." },
    { q: "What's new in AI this week?", agent: "BLACK WIDOW", via: "", reads: ["AI Frontier", "News"], first: 600, total: 2.3,
      a: "Twelve new releases since you last looked; two touch your setup: a new llama.cpp build and an Ollama release with faster local models." },
  ];
  root.innerHTML = `
    <div class="md-sky"><svg viewBox="0 0 500 500" role="img" aria-label="The sections BUCS agents can read; lit ones are read for the current example">
      <defs><linearGradient id="md-grad" x1="0" x2="1"><stop offset="0" stop-color="#c084fc"/><stop offset=".5" stop-color="#00d9ff"/><stop offset="1" stop-color="#4dffff"/></linearGradient>
      <radialGradient id="md-core" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#4dffff"/><stop offset=".5" stop-color="#00d9ff" stop-opacity=".5"/><stop offset="1" stop-color="#00d9ff" stop-opacity="0"/></radialGradient></defs>
      <circle cx="250" cy="250" r="205" class="md-ring" stroke-dasharray="3 9"/><circle cx="250" cy="250" r="170" class="md-orbit"/><circle cx="250" cy="250" r="125" class="md-orbit"/>
      <g id="md-beams"></g><g id="md-nodes"></g>
      <circle cx="250" cy="250" r="58" fill="url(#md-core)" class="md-core"/><text x="250" y="255" text-anchor="middle" class="md-core-t" id="md-core-t">JARVIS</text>
    </svg></div>
    <div class="md-panel">
      <div class="md-head"><span>⌁ ASK THE TEAM</span><span class="md-tag">INTERACTIVE DEMO · SCRIPTED EXAMPLES</span></div>
      <form class="md-form" id="md-form"><input id="md-in" maxlength="120" autocomplete="off" placeholder="Try: what's on my agenda today?" aria-label="Type a request"/><button type="submit">ASK</button></form>
      <div class="md-chips">${DEMOS.map((d, i) => `<button type="button" class="md-chip" data-i="${i}">${esc(d.q)}</button>`).join("")}</div>
      <div class="md-pipe" id="md-pipe"></div>
      <div class="md-reads" id="md-reads"></div>
      <div class="md-reply" id="md-reply"><b>REPLY</b>Pick a request and watch which agent takes it, which sections it reads, and how it answers.</div>
      <div class="md-knows">
        <div class="md-k"><em>LOCATION</em><span>the place you set, everywhere</span></div>
        <div class="md-k"><em>CONNECTED</em><span>calendars, mail, tasks</span></div>
        <div class="md-k"><em>BRAIN</em><span>Claude, Ollama or any model</span></div>
        <div class="md-k"><em>SECTIONS</em><span>40+ it can read and open</span></div>
      </div>
      <div class="md-note">Scripted example of how BUCS routes a request; timings shown are examples. In BUCS, every answer comes from your own live data, and its AGENT MIND panel shows what was really read.</div>
    </div>`;
  const svg = root.querySelector("svg"), $ = id => root.querySelector("#" + id);
  const pos = {};
  $("md-nodes").innerHTML = NODES.map((n, i) => {
    const r = i % 2 ? 125 : 170, a = (i / NODES.length) * Math.PI * 2 - Math.PI / 2;
    const x = 250 + Math.cos(a) * r, y = 250 + Math.sin(a) * r, lx = 250 + Math.cos(a) * (r + 16), ly = 250 + Math.sin(a) * (r + 16);
    pos[n] = { x, y };
    const anc = Math.cos(a) > .25 ? "start" : Math.cos(a) < -.25 ? "end" : "middle";
    return `<g class="md-node" data-n="${esc(n)}"><circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="6"/>${i % 2 ? "" : `<text x="${lx.toFixed(1)}" y="${(ly + 3).toFixed(1)}" text-anchor="${anc}">${esc(n)}</text>`}<title>${esc(n)}</title></g>`;
  }).join("");
  let run = 0, auto = 0, cur = -1, inView = false, user = false;
  const wait = ms => new Promise(r => setTimeout(r, reduce ? 0 : ms));
  async function play(i) {
    const my = ++run, d = DEMOS[i], c = AG[d.agent] || "#00d9ff";
    cur = i;
    root.querySelectorAll(".md-chip").forEach(b => b.classList.toggle("on", +b.dataset.i === i));
    root.style.setProperty("--c", c);
    svg.querySelectorAll(".md-node.on").forEach(g => g.classList.remove("on"));
    $("md-beams").innerHTML = ""; $("md-reads").innerHTML = "";
    const ct = $("md-core-t"); ct.textContent = "JARVIS"; ct.style.fill = "#00d9ff";
    const st = ["HEARD", d.via ? `${d.agent} · ${d.via}` : d.agent, `READ ${d.reads.length}`, d.first ? `FIRST WORD ${d.first} ms` : "NO AI CALL", `DONE ${d.total} s`];
    $("md-pipe").innerHTML = st.map((s, k) => `${k ? "<i></i>" : ""}<span class="md-s" data-k="${k}">${esc(s)}</span>`).join("");
    const on = k => { const e = $("md-pipe").querySelector(`[data-k="${k}"]`); if (e) e.classList.add("on"); };
    $("md-reply").innerHTML = `<b>${esc(d.agent)}</b><span class="md-caret"></span>`;
    on(0); await wait(380); if (my !== run) return;
    on(1); ct.textContent = d.agent.length > 8 ? d.agent.split(" ").pop() : d.agent; ct.style.fill = c; await wait(420); if (my !== run) return;
    for (const n of d.reads) {
      const g = svg.querySelector(`.md-node[data-n="${CSS.escape(n)}"]`), p = pos[n];
      if (g) { g.classList.add("on"); g.style.setProperty("--c", c); }
      if (p) $("md-beams").insertAdjacentHTML("beforeend", `<line x1="250" y1="250" x2="${p.x.toFixed(1)}" y2="${p.y.toFixed(1)}" class="md-beam" style="--c:${c}"/>`);
      $("md-reads").insertAdjacentHTML("beforeend", `<span>${esc(n)}</span>`);
      await wait(260); if (my !== run) return;
    }
    on(2); await wait(300); if (my !== run) return;
    on(3);
    const out = $("md-reply"), words = d.a.split(" ");
    for (let k = 1; k <= words.length; k++) {
      out.innerHTML = `<b>${esc(d.agent)}</b>${esc(words.slice(0, k).join(" "))}<span class="md-caret"></span>`;
      await wait(55); if (my !== run) return;
    }
    out.innerHTML = `<b>${esc(d.agent)}</b>${esc(d.a)}`;
    on(4);
  }
  function match(t) {
    const w = t.toLowerCase();
    const rules = [[/agenda|calendar|meeting|today|schedule/, 0], [/explain|truth|lens|trust/, 1], [/every|daily|weekday|remind|routine/, 2],
      [/expos|threat|secur|hack|safe|risk/, 3], [/open|search|github|click|type|tab/, 4], [/ai|model|release|new/, 5]];
    for (const [rx, i] of rules) if (rx.test(w)) return i;
    return 0;
  }
  root.querySelector(".md-chips").addEventListener("click", e => { const b = e.target.closest("[data-i]"); if (!b) return; user = true; play(+b.dataset.i); });
  $("md-form").addEventListener("submit", e => { e.preventDefault(); const t = $("md-in").value.trim(); if (!t) return; user = true; play(match(t)); });
  function cycle() {
    clearTimeout(auto);
    if (!inView || user) return;
    play((cur + 1) % DEMOS.length);
    auto = setTimeout(cycle, 9000);
  }
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(es => { inView = es[0].isIntersecting; if (inView && !user) { if (cur < 0) cycle(); else auto = setTimeout(cycle, 2500); } else clearTimeout(auto); },
      { threshold: .15 }).observe(root);
  } else play(0);
})();
