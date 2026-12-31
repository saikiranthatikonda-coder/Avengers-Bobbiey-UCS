/* v9.20 · SIDEKICK CORE: the orb in the dashboard. Every agent answers through this one face, which takes the colour
   of the agent that is live (real events from the hub: cmd, talk, voice, agent status).
   SCAN EVERYTHING (button, or say it) reads every section's live data and returns what needs you, each with a command you can
   press (POST /api/lens/sweep). Nothing runs until you press it, and the usual approvals still apply. */
(() => {
  "use strict";
  const Orb = window.BucsOrb; if (!Orb) return;
  const COL = { ...Orb.AGENTS }, $ = (s, r = document) => r.querySelector(s);
  const esc = s => String(s == null ? "" : s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const NAMES = { jarvis: "JARVIS", captain: "CAPTAIN", stark: "STARK", widow: "WIDOW", hawkeye: "HAWKEYE", hulk: "HULK", thor: "THOR", vision: "VISION", doom: "DOOM", bob: "BOB" };
  const face = Orb.live, trail = [];
  let agent = "jarvis", back = 0, root = null, online = false;

  /* header logo */
  const title = $(".hud-title");
  if (title) { const c = document.createElement("canvas"); c.width = c.height = 104; c.className = "core-logo"; c.title = "SIDEKICK CORE"; c.setAttribute("aria-hidden", "true"); title.prepend(c); Orb.mount(c, face); c.addEventListener("click", () => { const m = $("#core-mount"); if (m) m.scrollIntoView({ behavior: "smooth", block: "center" }); }); }

  const mount = $("#core-mount");
  if (mount) {
    const ids = Object.keys(NAMES);
    mount.innerHTML = `<div class="bs-card core-card" id="core-card">
      <div class="bs-head"><div class="bs-title">SIDEKICK CORE</div><div class="bs-sub">ONE FACE · TEN AGENTS · <span id="core-now">READY</span></div></div>
      <div class="core-in">
        <div class="core-ring">${Orb.army(ids, NAMES)}</div>
        <div class="core-side">
          <div class="core-line"><b>HEARD</b><p id="core-heard">Nothing yet. Talk, type, or tap an agent.</p></div>
          <div class="core-line"><b id="core-who">JARVIS</b><p id="core-reply" aria-live="polite">—</p></div>
          <form class="core-form" id="core-form"><input id="core-in" type="text" maxlength="600" autocomplete="off" aria-label="Ask any agent" placeholder="ask anything, or start with a name…"><button class="cmd-btn" type="submit">SEND</button></form>
          <div class="core-acts"><button type="button" class="cmd-btn core-scan" id="core-scan">◎ SCAN EVERYTHING</button><button type="button" class="cmd-btn" id="core-float">⧉ FLOATING WINDOW</button><button type="button" class="cmd-btn" id="core-stop">■ STOP</button></div>
          <div class="core-trail" id="core-trail" aria-label="Recent agents"></div>
        </div>
        <div class="core-find" id="core-find"><div class="core-empty">Press SCAN EVERYTHING, or say “scan everything”. BUCS reads every section and lists what needs you, most important first. Nothing runs until you press it.</div></div>
      </div></div>`;
    root = mount; Orb.mount($(".core-ring canvas", mount), face);
    const input = $("#core-in");
    mount.addEventListener("click", e => {
      const a = e.target.closest("[data-ag]"), run = e.target.closest("[data-run]"), go = e.target.closest("[data-go]");
      if (a) { live(a.dataset.ag, 6000); input.value = NAMES[a.dataset.ag].toLowerCase() + ", "; input.focus(); }
      else if (run) { run.disabled = true; run.textContent = "SENT"; send(run.dataset.run); }
      else if (go && window.execDashCmd) window.execDashCmd(AT[go.dataset.go] || go.dataset.go);
    });
    $("#core-form").addEventListener("submit", e => { e.preventDefault(); const t = input.value.trim(); if (t) { input.value = ""; send(t); } });
    $("#core-stop").addEventListener("click", () => post("/api/sidekick/stop", {}).catch(() => ({ ok: false })).then(r => { if (r.ok === false) return say("NOT stopped: BUCS did not answer. To stop it at once, push the mouse into a screen corner of that computer."); face.busy = false; say(r.stopped === false ? "Nothing was running." : "Stopped."); }));
    $("#core-float").addEventListener("click", async () => { const r = await post("/api/sidekick/open", {}).catch(() => ({ ok: false, error: "BUCS is not reachable" })); if (!r.ok) say(r.error || "The window could not open."); });
    $("#core-scan").addEventListener("click", scan);
    paint();
  }

  async function post(u, b) { const r = await fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) }); return r.json(); }
  const say = (t, own) => { const e = $("#core-reply"); if (e) { e.textContent = t || "—"; e.toggleAttribute("data-stays", !!own); } };      // own: the commander's own, which LENS leaves out for a model somewhere else (forge.js)
  const heard = (t, own) => { const e = $("#core-heard"); if (e) { e.textContent = t; e.toggleAttribute("data-stays", !!own); } };
  // whose words are on screen: another agent starting a job must not put its name on them
  const by = k => { const e = $("#core-who"); if (e && COL[k]) { e.textContent = NAMES[k]; e.style.color = COL[k]; } };
  async function send(text) {
    heard(text); say("…");
    const r = await post("/api/command", { text, source: "ui", speak: true }).catch(() => ({ ok: false, error: "BUCS is not reachable" }));
    if (!r.ok) say(r.error || "That could not be sent.");
  }
  function live(a, ms) {
    a = String(a || "").toLowerCase(); if (!COL[a]) return;
    if (a !== trail[0]) { trail.unshift(a); trail.length = Math.min(trail.length, 8); }
    agent = a; clearTimeout(back); if (ms) back = setTimeout(() => { if (!face.busy && !face.voice) { agent = "jarvis"; paint(); } }, ms);
    paint();
  }
  function paint() {
    face.color = COL[agent]; document.documentElement.style.setProperty("--orb", COL[agent]);
    if (!root) return;
    const on = face.busy || face.voice; root.style.setProperty("--c", COL[agent]);
    root.querySelectorAll("[data-ag],[data-w]").forEach(e => e.classList.toggle("on", (e.dataset.ag || e.dataset.w) === agent));
    $("#core-now").textContent = face.ask ? "NEEDS YOU" : face.voice === "listen" ? "LISTENING" : face.voice === "speak" ? NAMES[agent] + " SPEAKING" : on ? NAMES[agent] + " WORKING" : online ? "READY" : "CONNECTING";
    $("#core-trail").innerHTML = trail.length ? "<b>ROUTE</b>" + trail.map(k => `<i style="--c:${COL[k]}">${NAMES[k]}</i>`).join("") : "";
  }

  /* real events only */
  let reply = "", mine = 0;      // mine: until when the orb belongs to the agent that answered you; background jobs wait
  window.addEventListener("bucs-msg", e => {
    const m = e.detail || {}; online = true;
    if (m.type === "cmd") {
      if (m.stage === "received") { reply = ""; if (m.text) heard(m.text, m.private); face.busy = true; by(m.agent || "jarvis"); live(m.agent || "jarvis"); }
      else if (m.stage === "delta") { by(m.agent); reply = (reply + (m.text || "")).slice(-900); say(reply, m.private); }
      else if (["done", "failed", "cancelled"].includes(m.stage)) { face.busy = false; mine = Date.now() + 7000; by(m.agent); if (m.reply) say(String(m.reply).slice(0, 900), m.private); else if (m.stage !== "done") say(m.stage === "failed" ? "That didn't work." : "Stopped."); live(m.agent || agent, 9000); }
      else if (m.agent) { by(m.agent); live(m.agent); }
    } else if (m.type === "sweep") { m.stage === "start" ? reading() : found(m); }
    else if (m.type === "talk" && m.event === "tool") { face.busy = true; if ($("#core-now")) $("#core-now").textContent = String(m.tool || "").replace(/_/g, " ").toUpperCase(); }
    else if (m.type === "voice") {
      if (m.event === "speak") { face.voice = "speak"; live(m.agent || agent); }
      else if (m.event === "listening") { face.voice = "listen"; paint(); }
      else if (["idle", "waiting", "processing"].includes(m.event)) { face.voice = ""; live(agent, 7000); }
      else if (m.event === "heard") heard(m.text || "", m.private);
    } else if (m.agent && m.status && COL[m.agent]) { if (m.status !== "idle" && !face.busy && Date.now() > mine) live(m.agent, 9000); }
  });

  /* SCAN EVERYTHING: the server reads every section's live data; every open page gets the same result over the hub */
  const AT = { timeline: "timemachine", aicore: "agentos", regions: "india" };
  function reading() { const b = $("#core-scan"), box = $("#core-find"); if (!b) return; b.disabled = true; face.busy = true; live("vision"); box.innerHTML = `<div class="core-empty">VISION is reading every section…</div>`; }
  function found(r, old) {
    const b = $("#core-scan"), box = $("#core-find"); if (!b) return;
    if (!old) { b.disabled = false; face.busy = false; live("vision", 6000); }
    if (!r.ok) { box.innerHTML = `<div class="core-empty">${esc(r.error || "The scan did not finish.")}</div>`; return; }
    const n = r.items.length, at = new Date(r.ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    box.innerHTML = `<div class="core-fh">${n ? n + (n > 1 ? " THINGS NEED YOU" : " THING NEEDS YOU") : "NOTHING NEEDS YOU"} · ${r.read} SECTIONS READ AT ${at}${r.missed ? ` · ${r.missed} NOT AVAILABLE` : ""} · ${r.mode === "ai" ? "RANKED BY AI" : n ? "NO AI CONNECTED: WARNINGS WORD FOR WORD" : "NO AI CONNECTED: ONLY WARNINGS CHECKED"}</div>${n ? "" : `<div class="core-empty">All quiet. Nothing in your sections is asking for you.</div>`}` + r.items.map((x, i) =>
      `<div class="core-item"><i>${i + 1}</i><div><button type="button" class="core-sec" data-go="${esc(x.id)}">${esc(x.title)}</button><p>${esc(x.why)}</p>${x.command ? `<button type="button" class="cmd-btn" data-run="${esc(x.command)}">▸ ${esc(x.command)}</button>` : ""}</div></div>`).join("");
  }
  async function scan() {
    if (!$("#core-scan") || $("#core-scan").disabled) return;
    reading(); found(await post("/api/lens/sweep", {}).catch(() => ({ ok: false, error: "BUCS is not reachable" })));
  }
  if (mount) fetch("/api/lens").then(r => r.json()).then(d => { if (d.last && !face.busy) found(d.last, true); }).catch(() => {});
  window.SidekickCore = { live, scan, get state() { return { agent, ...face }; } };
})();
