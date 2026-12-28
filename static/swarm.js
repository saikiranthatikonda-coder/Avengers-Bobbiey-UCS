/* v10.3 · MISSION SWARM (swarm.py): the small circle graph with its log, now with the whole Agent Army. JARVIS plans in the middle, VISION merges at the
   bottom, four agents on each side, a mirror image. A circle is a button: it joins or leaves the team, or says what it knows right now. Every line, time
   and number is an event of the run. */
(() => {
  "use strict";
  const mount = document.getElementById("swarm-mount");
  if (!mount) return;
  const $ = id => mount.querySelector("#" + id);
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const COLOR = (window.BucsOrb && window.BucsOrb.AGENTS) || {}, calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  // where they stand, in percent of the graph: every 40 degrees around JARVIS, the same on both sides
  const AT = { jarvis: [50, 48], captain: [37, 14], stark: [18, 31], hulk: [12.5, 55], thor: [26, 76], widow: [63, 14], hawkeye: [82, 31], doom: [87.5, 55], bob: [74, 76], vision: [50, 84] };
  const NAME = { jarvis: "JARVIS", captain: "CAPTAIN", stark: "STARK", hulk: "HULK", thor: "THOR", widow: "BLACK WIDOW", hawkeye: "HAWKEYE", doom: "DOOM", bob: "BOB", vision: "VISION" };
  const IDEAS = ["Plan my next 24 hours", "Am I exposed to anything right now?", "What should I know before tomorrow?", "Is my PC and network healthy?", "What needs my decision?"];
  let specs = {}, run = null, runs = [], team = new Set(), peek = null;

  mount.innerHTML = `
  <div class="bs-card ft-card sw-card">
    <div class="ft-head"><div class="ft-head-txt">
      <div class="ft-kicker">MISSION SWARM · AI ORCHESTRATION · LIVE</div>
      <div class="bs-title" data-section="MISSION SWARM">ONE GOAL. TEN MINDS. ONE ANSWER.</div>
      <div class="bs-sub" id="sw-sub">JARVIS plans, every agent reads the live data of its own field, VISION merges it into one answer with its sources.</div></div></div>
    <form class="sw-form" id="sw-form"><input id="sw-goal" maxlength="300" placeholder="Give the army a goal… e.g. plan my afternoon around the weather" autocomplete="off" aria-label="Goal of the mission" />
      <button class="cmd-btn sw-go" type="submit" id="sw-go">▶ LAUNCH</button><button class="cmd-btn sw-stop" type="button" id="sw-stop" hidden>■ STOP</button></form>
    <div class="sw-ideas"><button type="button" class="sw-idea sw-pick" data-team="auto" aria-pressed="true">JARVIS PICKS</button><button type="button" class="sw-idea sw-pick" data-team="all" aria-pressed="false">WHOLE ARMY</button>
      ${IDEAS.map(i => `<button type="button" class="sw-idea" data-idea="${esc(i)}">${esc(i)}</button>`).join("")}</div>
    <div class="sw-stage" id="sw-stage" data-phase="idle"><div class="swx"><div class="swx-in"><svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true" id="sw-beams"></svg>
      ${Object.keys(AT).map(k => `<button type="button" class="swx-a" data-agent="${k}" style="left:${AT[k][0]}%;top:${AT[k][1]}%;--c:${COLOR[k] || "#00d9ff"}" aria-label="${NAME[k]}"><b>${NAME[k].split(" ").pop()}</b><i>&nbsp;</i></button>`).join("")}</div></div>
      <div class="sw-log" id="sw-log" aria-live="polite"></div></div>
    <div class="swx-peek" id="sw-peek" hidden></div>
    <div class="sw-answer" id="sw-answer" hidden></div>
    <div class="sw-hist" id="sw-hist"></div>
  </div>`;
  const members = () => (run ? run.plan.map(p => p.agent) : [...team]);
  const live = () => !!run && !["done", "failed"].includes(run.status);
  const state = k => {
    if (!run) return team.has(k) ? "picked" : "idle";
    if (k === "jarvis" && !run.agents.jarvis) return run.status === "planning" ? "thinking" : "done";
    if (k === "vision" && !run.agents.vision) return run.status === "synthesising" ? "thinking" : run.status === "done" ? "done" : "queued";
    if (!members().includes(k)) return "off";
    return (run.agents[k] || {}).status || (run.status === "failed" ? "off" : "queued");
  };
  const SAY = { idle: "", picked: "on the team", queued: "waits", gathering: "reads", thinking: "thinks", off: "" };

  function draw() {
    const stage = $("sw-stage"), phase = run ? run.status : "idle";
    stage.dataset.phase = phase;
    let s = "", dots = "";
    for (const k in AT) {
      const st = state(k), [x, y] = AT[k], a = (run && run.agents[k]) || {}, el = stage.querySelector(`[data-agent="${k}"]`), n = (a.facts || []).length;
      if (k !== "jarvis") s += `<path d="M${x},${y} L${AT.jarvis}" class="swx-beam ${st}" style="--c:${COLOR[k]}"/>`;
      if (k !== "jarvis" && !calm && (st === "gathering" || st === "thinking")) dots += `<em style="--c:${COLOR[k]};--x:${x}%;--y:${y}%"></em>`;
      el.className = `swx-a ${st}`;
      el.setAttribute("aria-pressed", String(!run ? team.has(k) : members().includes(k)));
      el.lastElementChild.textContent = st === "done" ? (a.ms != null ? `✓ ${n} fact${n === 1 ? "" : "s"} · ${(a.ms / 1000).toFixed(1)} s` : k === "jarvis" ? "planned" : "merged") : SAY[st] || ((specs[k] || {}).short || " ").toLowerCase();
    }
    $("sw-beams").innerHTML = s;
    stage.querySelectorAll(".swx-in > em").forEach(e => e.remove()); $("sw-beams").insertAdjacentHTML("afterend", dots);
    const busy = live();
    $("sw-stop").hidden = !busy; $("sw-go").hidden = busy;
    mount.querySelectorAll("[data-team]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.team === "all" ? team.size === Object.keys(AT).length : !team.size)));
  }
  // what happened, newest first
  function log(html) { const l = $("sw-log"); l.insertAdjacentHTML("afterbegin", `<div>${new Date().toLocaleTimeString()} · ${html}</div>`); while (l.children.length > 24) l.lastChild.remove(); }
  const who = k => `<b style="color:${COLOR[k] || ""}">${NAME[k] || esc(k)}</b>`;
  function retell() {                                                      // an older or finished mission, from its record
    const l = $("sw-log"); l.innerHTML = "";
    if (!run) { l.innerHTML = `<p>${team.size ? `${team.size} chosen by you: ${[...team].map(who).join(", ")}` : "Tap circles to choose a team, or let JARVIS pick."}</p>`; return; }
    const at = Object.entries(run.agents).filter(([, a]) => a.ms != null).sort((a, b) => a[1].ms - b[1].ms), T = run.finished ? new Date(run.finished * 1000).toLocaleTimeString() : "";
    l.innerHTML = `<div>${T} · <b>${esc(run.status)}</b>${run.finished ? ` after ${(run.finished - run.started).toFixed(1)} s, ${(run.facts || []).length} live facts` : ""}</div>` + at.reverse().map(([k, a]) => `<div>${who(k)} ${(a.facts || []).length} facts in ${(a.ms / 1000).toFixed(1)} s</div>`).join("") + `<div>${who("jarvis")} plan: ${run.plan.map(p => who(p.agent)).join(", ")}</div>`;
  }
  function cite(text, facts) {
    const F = {}; (facts || []).forEach(f => { F[f.id] = f; });
    return esc(text).replace(/\[(S\d+)\]/g, (m, id) => F[id] ? `<span class="sw-cite" tabindex="0" title="${esc(F[id].text + " — " + F[id].source)}">${id}</span>` : m).replace(/\n/g, "<br>");
  }
  function answer() {
    const box = $("sw-answer");
    if (!run || live()) { box.hidden = true; return; }
    box.hidden = false;
    if (run.status === "failed") { box.innerHTML = `<b>The mission ended early:</b> ${esc(run.error || "")}`; return; }
    const f = run.facts || [];
    box.innerHTML = `<div class="sw-ak">${run.synth_ai ? "✦ ONE ANSWER · " : "WHAT THE TEAM FOUND · "}${esc(run.engine)} · ${f.length} LIVE FACTS</div><div class="sw-at">${cite(run.answer || "", f)}</div>
      <div class="swx-acts"><button type="button" class="hd-chip" data-act="copy">COPY</button><button type="button" class="hd-chip" data-act="say">READ ALOUD</button><button type="button" class="hd-chip" data-act="again">RUN AGAIN</button><button type="button" class="hd-chip" data-act="new">NEW MISSION</button></div>
      <details class="sw-src"><summary>Sources (${f.length})</summary>${f.map(x => `<div><b>${x.id}</b> <span class="sw-who" style="color:${COLOR[x.agent] || ""}">${esc(NAME[x.agent] || x.agent)}</span> ${esc(x.text)} <i>— ${esc(x.source)}</i></div>`).join("")}</details>`;
  }
  const hist = () => { $("sw-hist").innerHTML = runs.filter(r => !run || r.id !== run.id).slice(0, 5).map(r => `<button type="button" class="sw-h" data-run="${r.id}">${esc(r.goal)} <span>${esc(r.status)}</span></button>`).join(""); };
  const all = () => { draw(); answer(); hist(); if (!live()) retell(); };
  const get = async u => { try { return await (await fetch(u)).json(); } catch (e) { return {}; } };

  async function load() {
    const d = await get("/api/swarm"); if (!d.ok) return;
    specs = d.specialists || {}; runs = d.runs || [];
    if (run) run = runs.find(r => r.id === run.id) || run; else if (d.busy && runs[0]) run = runs[0];
    all();
  }
  async function launch(goal) {
    const r = await bucsOrder("/api/swarm/run", { goal, agents: [...team] });
    if (!r.ok) { orderNote("MISSION SWARM", r.error || "did not start"); return; }
    run = r.run; run.agents = run.agents || {}; runs.unshift(run); $("sw-peek").hidden = true; $("sw-log").innerHTML = ""; all(); log(`${who("jarvis")} splits the goal: ${run.plan.map(p => who(p.agent)).join(", ")}`);
  }
  // what one agent knows right now, or found in this mission
  async function show(k) {
    const box = $("sw-peek"); peek = k; box.hidden = false; box.style.setProperty("--c", COLOR[k]);
    const a = run && run.agents[k], F = (run && run.facts) || [];
    if (a && a.answer) { box.innerHTML = `<b>${NAME[k]}</b><p>${cite(a.answer, F)}</p><div class="swx-acts"><button type="button" class="hd-chip" data-act="shut">CLOSE</button></div>`; return; }
    box.innerHTML = `<b>${NAME[k]}</b><p>reads ${esc((specs[k] || {}).domain || "its field")}…</p>`;
    const d = await get(`/api/swarm/facts/${k}`); if (peek !== k) return;
    box.innerHTML = `<b>${NAME[k]}</b> <span>${esc((specs[k] || {}).domain || "")}</span>${d.ok ? (d.facts || []).map(f => `<p>${esc(f.text)} <i>— ${esc(f.source)}</i></p>`).join("") || "<p>Nothing to report.</p>" : `<p>${esc(d.error || "not available")}</p>`}
      <div class="swx-acts"><button type="button" class="hd-chip" data-act="ask" data-k="${k}">ASK ${NAME[k]}</button><button type="button" class="hd-chip" data-act="join" data-k="${k}">${team.has(k) ? "LEAVE THE TEAM" : "JOIN THE TEAM"}</button><button type="button" class="hd-chip" data-act="shut">CLOSE</button></div>`;
  }
  mount.addEventListener("submit", e => { e.preventDefault(); const g = $("sw-goal").value.trim(); if (g) launch(g); else $("sw-goal").focus(); });
  mount.addEventListener("click", async e => {
    const t = e.target.closest("button"); if (!t) return;
    if (t.dataset.idea) { $("sw-goal").value = t.dataset.idea; launch(t.dataset.idea); }
    else if (t.dataset.team) { if (live()) return; run = null; team = new Set(t.dataset.team === "all" ? Object.keys(AT) : []); all(); }
    else if (t.dataset.agent) { const k = t.dataset.agent; if (!run) { team.has(k) ? team.delete(k) : team.add(k); all(); } show(k); }
    else if (t.dataset.run) { run = runs.find(r => r.id === t.dataset.run) || run; all(); }
    else if (t.id === "sw-stop") { const r = await bucsOrder("/api/swarm/stop"); if (!r.ok) orderNote("MISSION SWARM", r.error || "nothing to stop"); }
    else if (t.dataset.act === "copy") { try { await navigator.clipboard.writeText(run.answer || ""); t.textContent = "COPIED"; } catch (x) { orderNote("", "The browser did not allow copying."); } }
    else if (t.dataset.act === "say") { const r = await bucsOrder("/api/swarm/say", { run: run.id }); if (!r.ok) orderNote("READ ALOUD", r.error || "speech is off"); }
    else if (t.dataset.act === "again") launch(run.goal);
    else if (t.dataset.act === "new") { run = null; all(); $("sw-goal").value = ""; $("sw-goal").focus({ preventScroll: true }); }
    else if (t.dataset.act === "shut") { peek = null; $("sw-peek").hidden = true; }
    else if (t.dataset.act === "join") { const k = t.dataset.k; if (run && !live()) run = null; team.has(k) ? team.delete(k) : team.add(k); all(); show(k); }
    else if (t.dataset.act === "ask") { const i = document.getElementById("ask-input"); if (i) { goSee(i); i.value = `${NAME[t.dataset.k].toLowerCase()}, `; i.focus({ preventScroll: true }); } }
  });
  addEventListener("bucs-msg", e => {
    const m = e.detail || {}; if (m.type !== "swarm") return;
    if (!run || m.run !== run.id) { if (m.phase === "plan") load(); return; }                 // started by voice or by another window
    if (m.phase === "plan") { run.engine = m.engine; run.status = "gathering"; }
    if (m.phase === "agent") {
      const a = run.agents[m.agent] = Object.assign(run.agents[m.agent] || {}, { status: m.status });
      if (m.status === "thinking") a.facts = new Array(m.facts || 0).fill("");
      if (m.status === "gathering") log(`${who(m.agent)} reads its live data`);
      if (m.status === "done") { a.ms = m.ms; a.answer = m.answer; log(`${who(m.agent)} ${(a.facts || []).length} facts in ${(m.ms / 1000).toFixed(1)} s`); }
    }
    if (m.phase === "synth") { run.status = "synthesising"; log(`${who("vision")} merges the answers`); }
    if (m.phase === "done") { Object.assign(run, { status: "done", answer: m.answer, synth_ai: m.synth_ai, facts: m.facts, finished: Date.now() / 1000 }); log("<b>done</b>"); setTimeout(load, 400); }
    if (m.phase === "failed") { run.status = "failed"; run.error = m.error; log(`<b class="sw-err">${esc(m.error)}</b>`); }
    draw(); answer();
  });
  addEventListener("bucs-reboot", load);
  draw(); load();
})();
