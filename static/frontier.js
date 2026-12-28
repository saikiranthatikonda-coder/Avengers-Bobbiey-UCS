/* v9.14 · HYPERDRIVE (hyperdrive.py) · AI FRONTIER (frontier.py) · MODEL ARENA (arena.py)
   Every time shown is measured; every list comes from a named public source with its age. Nothing random. */
(function () {
  "use strict";
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const j = async (url, opt) => { const r = await fetch(url, opt); let d = {}; try { d = await r.json(); } catch (e) {} if (!r.ok && !d.error) d.error = `HTTP ${r.status}`; return d; };
  const post = (url, body) => j(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  const ago = t => { if (!t) return "—"; const s = Math.max(0, Date.now() / 1000 - t); return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 172800 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} d ago`; };
  const num = n => n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? (n / 1e3).toFixed(1) + "k" : String(n || 0);
  const vis = el => { const r = el.getBoundingClientRect(); return r.bottom > -200 && r.top < innerHeight + 200 && !document.hidden; };
  const on = (type, fn) => window.addEventListener("bucs-msg", e => { const m = e.detail || {}; if (m.type === type) fn(m); });

  /* ═══════════════════════ HYPERDRIVE ═══════════════════════ */
  (function hyperdrive() {
    const mount = document.getElementById("hyperdrive-mount");
    if (!mount) return;
    const EX = ["new tab then go to github.com", "search for qwen 4 on youtube", "scroll down 5", "open notepad then type hello from BUCS", "click Save", "volume down", "open my downloads folder and sort by date"];
    mount.innerHTML = `
    <div class="bs-card ft-card hd-card" data-state="idle">
      <div class="ft-head">
        <div class="ft-head-txt">
          <div class="ft-kicker">HYPERDRIVE · VOICE COMPUTER CONTROL · LIVE</div>
          <div class="bs-title" data-section="HYPERDRIVE">TALK. IT CLICKS.</div>
          <div class="bs-sub" id="hd-sub">Say or type what to do. Shortcuts and plain commands like “click Save” or “put Asha in Name” run at once on the real buttons and fields, with no AI call. The AI plans the rest, and you approve what matters.</div>
        </div>
        <div class="ft-actions"><button class="cmd-btn hd-stop" type="button" data-hd="stop" title="Stop everything now (Esc twice)">■ STOP</button></div>
      </div>
      <div class="hd-main">
        <div class="hd-orb-wrap">
          <button class="hd-orb" type="button" id="hd-mic" title="Hold to talk (or Ctrl+Space on this page)" aria-label="Hold to talk">
            <svg viewBox="0 0 120 120"><circle cx="60" cy="60" r="54" class="hd-ring"/><circle cx="60" cy="60" r="54" class="hd-cd" id="hd-cd"/>
            <path d="M60 34a10 10 0 0 0-10 10v16a10 10 0 0 0 20 0V44a10 10 0 0 0-10-10zm-18 26a18 18 0 0 0 36 0M60 78v10" class="hd-mic"/></svg>
          </button>
          <div class="hd-st" id="hd-st">READY</div>
        </div>
        <div class="hd-right">
          <form id="hd-form" class="hd-form"><input id="hd-in" maxlength="600" autocomplete="off" placeholder="e.g. new tab then go to github.com" /><button class="cmd-btn" type="submit">⚡ GO</button></form>
          <div class="hd-live" id="hd-live">&nbsp;</div>
          <div class="hd-tiers" id="hd-tiers"></div>
          <div class="hd-ex">${EX.map(x => `<button type="button" class="hd-chip" data-ex="${esc(x)}">${esc(x)}</button>`).join("")}</div>
        </div>
      </div>
      <div class="hd-count" id="hd-count" hidden></div>
      <div class="hd-grid">
        <div><div class="hz-h">ACTION STREAM</div><div class="hd-stream" id="hd-stream"><div class="ft-note">Nothing yet. Try "new tab".</div></div></div>
        <div><div class="hz-h">AGENT VIEW</div><div class="hd-view" id="hd-view"><div class="ft-note">When a command needs the AI, its live view of your screen appears here.</div></div></div>
      </div>
      <div class="hd-stats" id="hd-stats"></div>
      <div class="ft-note">Safety: the Computer Use gate checks every action. Sends and submits wait ${"4"} s with CANCEL; payments, deletes, installs and credentials never run instantly. Secrets are never typed. STOP, Esc twice or the mouse in a screen corner stop everything.</div>
    </div>`;
    const $ = id => mount.querySelector("#" + id);
    const card = mount.querySelector(".hd-card");
    let snap = null, pend = null, cdTimer = 0, rec = null, listening = false, lastEsc = 0, cuPoll = 0, frameKey = "";
    const setState = (s, label) => { card.dataset.state = s; $("hd-st").textContent = label || s.toUpperCase(); };

    function tiers() {
      if (!snap) return;
      $("hd-tiers").innerHTML = `<span class="hd-tl">SPEED</span>` + Object.entries(snap.tiers).map(([k, t]) =>
        `<button type="button" class="hd-tier ${snap.tier === k ? "on" : ""}" data-tier="${k}" title="settle ${t.settle}s · frames ${t.long_edge}px · up to ${t.batch} actions per AI reply">${t.label}</button>`).join("");
    }
    function stats() {
      const s = snap && snap.stats; if (!s) return;
      $("hd-stats").innerHTML = [["INSTANT RUNS", s.instant], ["AI TASKS", s.agent], ["ACTIONS", s.actions], ["AVG PER ACTION", s.avg_ms == null ? "—" : s.avg_ms + " ms"], ["CANCELLED", s.cancelled], ["REFUSED", s.refused]]
        .map(([l, v]) => `<div class="hd-s"><b>${esc(v)}</b><span>${l}</span></div>`).join("");
    }
    function stream() {
      const runs = (snap && snap.runs) || [];
      if (!runs.length) return;
      $("hd-stream").innerHTML = runs.slice(0, 8).map(r => `<div class="hd-run hd-${esc(r.status.replace(/\s/g, "-"))}">
        <div class="hd-rh"><b>${esc(r.text)}</b><span>${r.mode === "instant" ? "⚡ INSTANT" : r.direct && r.direct.steps && !r.direct.rounds ? "⚡ REAL CONTROLS" : "🧠 AI · " + esc((r.tier || "").toUpperCase())}${r.ms != null ? " · " + r.ms + " ms" : ""} · ${ago(r.ts)}</span></div>
        ${(r.steps || []).length ? r.steps.map(s => `<div class="hd-step ${s.ok ? "" : "bad"}">${s.ok ? "✓" : "✗"} ${esc(s.action)} <i>${s.ms} ms</i></div>`).join("") : r.actions.map(a => `<div class="hd-step">· ${esc(a)}</div>`).join("")}
        ${r.note ? `<div class="hd-note">${esc(r.note)}</div>` : ""}</div>`).join("");
    }
    async function load() { snap = await j("/api/hyperdrive"); if (snap && snap.ok) { tiers(); stats(); stream(); if (snap.pending) countdown(snap.pending); } }

    function countdown(p) {
      pend = p; clearInterval(cdTimer);
      const box = $("hd-count"); box.hidden = false; setState("countdown", "CONFIRM");
      const total = snap ? snap.countdown_s : 4, cd = $("hd-cd"), C = 2 * Math.PI * 54;
      const draw = () => {
        const left = Math.max(0, p.deadline - Date.now() / 1000);
        cd.style.strokeDasharray = `${(C * left / total).toFixed(1)} ${C.toFixed(1)}`;
        box.innerHTML = `<div class="hd-ct"><b>${left.toFixed(1)} s</b> · ${esc(p.reason)}</div><div class="hd-ca">${p.actions.map(a => `<span>${esc(a)}</span>`).join(" → ")}</div>
          <div class="hd-cb"><button class="cmd-btn hd-cancel" data-hd="cancel">✕ CANCEL</button><button class="cmd-btn" data-hd="now">DO IT NOW</button></div>`;
        if (left <= 0) { clearInterval(cdTimer); }
      };
      draw(); cdTimer = setInterval(draw, 100);
    }
    function clearCount() { pend = null; clearInterval(cdTimer); $("hd-count").hidden = true; $("hd-cd").style.strokeDasharray = "0 400"; }

    async function go(text) {
      text = (text || "").trim(); if (!text) return;
      $("hd-live").textContent = "› " + text; setState("working", "WORKING");
      const r = await post("/api/hyperdrive/go", { text });
      if (!r.ok) { setState("error", { stopped: "STOPPED", failed: "FAILED" }[r.status] || "REFUSED"); $("hd-live").innerHTML = `<span class="hd-err">${esc(r.error || "refused")}</span>`; setTimeout(() => setState("idle", "READY"), 2600); }
      else if (r.mode === "countdown") countdown(r.pending);
      else if (r.mode === "instant") { setState("done", `${Math.round(r.run.ms)} ms`); setTimeout(() => setState("idle", "READY"), 2200); }
      else if (r.mode === "agent") { setState("thinking", "AI DRIVING"); pollCU(); }
      load();
    }
    function pollCU() {
      clearInterval(cuPoll);
      const tick = async () => {
        const d = await j("/api/computeruse"); const t = d.task;
        if (!t) return;
        const fr = t.frame;
        if (fr && fr.step != null) {
          const key = t.id + ":" + fr.step;
          if (key !== frameKey) { frameKey = key; $("hd-view").innerHTML = `<img alt="what the agent sees" src="/api/computeruse/frame/${encodeURIComponent(t.id)}/${fr.step}?t=${Date.now()}"><div class="hd-vcap">step ${t.step}/${t.max_steps} · ${esc(t.adapter_name || "")} · ${t.elapsed}s</div>`; }
        }
        const last = (t.steps || []).slice(-1)[0];
        if (last) $("hd-live").innerHTML = `🧠 ${esc(last.desc || last.action || "")} <span class="hd-dim">${esc((t.reasoning || "").slice(0, 120))}</span>`;
        const sp = !(fr && fr.step != null) && window.cuSpeed ? window.cuSpeed(t) : "";      // done through real controls: no picture, a measured time
        if (sp && $("hd-view").dataset.h !== sp) { $("hd-view").innerHTML = `<div class="hd-speed">${sp}</div>`; $("hd-view").dataset.h = sp; frameKey = ""; }
        if (d.pending) setState("countdown", "APPROVE ON COMPUTER USE");
        else if (["done", "failed", "stopped", "error"].includes(t.status)) { clearInterval(cuPoll); setState(t.status === "done" ? "done" : "error", t.status.toUpperCase()); $("hd-live").textContent = t.summary || t.error || t.status; setTimeout(() => setState("idle", "READY"), 4000); }
        else setState("thinking", "AI DRIVING");
      };
      tick(); cuPoll = setInterval(tick, 1200);
    }

    /* voice: hold the orb (or Ctrl+Space) and talk; partial words appear live */
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    function listen(start) {
      if (!SR) { $("hd-live").textContent = "Voice needs Chrome or Edge: type instead."; return; }
      if (start && !listening) {
        rec = new SR(); rec.lang = navigator.language || "en-US"; rec.interimResults = true; rec.continuous = false;
        let finalText = "";
        rec.onresult = e => { let s = ""; for (const r of e.results) { s += r[0].transcript; if (r.isFinal) finalText = s; } $("hd-live").textContent = "🎙 " + s; $("hd-in").value = s; };
        rec.onend = () => { listening = false; if (card.dataset.state === "listening") setState("idle", "READY"); const t = finalText || $("hd-in").value; if (t) go(t); };
        rec.onerror = ev => { listening = false; setState("idle", "READY"); $("hd-live").textContent = "voice: " + ev.error; };
        listening = true; setState("listening", "LISTENING"); $("hd-in").value = ""; rec.start();
      } else if (!start && listening && rec) rec.stop();
    }
    const mic = $("hd-mic");
    mic.addEventListener("pointerdown", e => { e.preventDefault(); listen(true); });
    ["pointerup", "pointerleave"].forEach(ev => mic.addEventListener(ev, () => listen(false)));
    document.addEventListener("keydown", e => {
      if (e.ctrlKey && e.code === "Space" && !e.repeat) { e.preventDefault(); listen(true); }
      if (e.key === "Escape") { const n = Date.now(); if (n - lastEsc < 600) stop(); lastEsc = n; }
    });
    document.addEventListener("keyup", e => { if (e.code === "Space" && listening) listen(false); });
    // an order that did not get through must never look done, least of all a stop
    function unheard(label, why) { setState("error", label); $("hd-live").textContent = (why || "BUCS refused.") + (label === "NOT STARTED" ? "" : " To stop it at once, push the mouse into a screen corner of that computer."); }
    async function stop() {
      const r = await post("/api/hyperdrive/stop"); load();
      if (r.ok === false || r.error) return unheard("NOT STOPPED", r.error);
      clearCount(); clearInterval(cuPoll); setState("idle", "STOPPED"); setTimeout(() => setState("idle", "READY"), 1500);
    }

    mount.addEventListener("submit", e => { e.preventDefault(); go($("hd-in").value); });
    mount.addEventListener("click", async e => {
      const b = e.target.closest("[data-hd],[data-tier],[data-ex]"); if (!b) return;
      if (b.dataset.ex) { $("hd-in").value = b.dataset.ex; go(b.dataset.ex); }
      if (b.dataset.tier) { await post("/api/hyperdrive/tier", { tier: b.dataset.tier }); load(); }
      const a = b.dataset.hd;
      if (a === "stop") stop();
      if ((a === "cancel" || a === "now") && pend) { const id = pend.id; if (a === "cancel") clearCount(); const r = await post("/api/hyperdrive/decide", { id, decision: a });
        if (r.ok === false || r.error) unheard(a === "cancel" ? "NOT CANCELLED" : "NOT STARTED", r.error);
        else if (a === "cancel") { setState("idle", "CANCELLED"); setTimeout(() => setState("idle", "READY"), 1500); } }
    });
    on("hyperdrive", m => {
      if (m.phase === "countdown" && m.pending) countdown(m.pending);
      if (m.phase === "cancelled") clearCount();
      if (m.phase === "step") $("hd-live").innerHTML = `${m.ok ? "✓" : "✗"} ${esc(m.action)} <span class="hd-dim">${m.ms} ms</span>`;
      if (m.phase === "done") { clearCount(); setState(m.run && m.run.status === "done" ? "done" : "error", m.run ? `${Math.round(m.run.ms)} ms` : "DONE"); setTimeout(() => setState("idle", "READY"), 2200); load(); }
      if (m.phase === "agent") pollCU();
    });
    load();
  })();

  /* ═══════════════════════ AI FRONTIER ═══════════════════════ */
  (function frontier() {
    const mount = document.getElementById("frontier-mount");
    if (!mount) return;
    mount.innerHTML = `
    <div class="bs-card ft-card fr-card">
      <div class="ft-head">
        <div class="ft-head-txt">
          <div class="ft-kicker">AI FRONTIER · WHAT CHANGED IN AI · LIVE</div>
          <div class="bs-title" data-section="AI FRONTIER">AI MOVES DAILY. SO DOES YOUR DASHBOARD.</div>
          <div class="bs-sub" id="fr-sub">reading GitHub and Hugging Face…</div>
        </div>
        <div class="ft-actions"><button class="cmd-btn" data-fr="brief" title="Summarise this week from these items">✦ WEEKLY BRIEF</button><button class="cmd-btn" data-fr="seen" title="Mark everything as seen">✓ SEEN</button><button class="cmd-btn" data-fr="refresh">↻</button></div>
      </div>
      <div class="fr-sec" id="fr-sec"></div>
      <div class="hz-ai" id="fr-brief" hidden></div>
      <div class="ft-tabs" id="fr-tabs"><button class="ft-tab on" data-tab="repos">RISING REPOS</button><button class="ft-tab" data-tab="releases">RELEASES YOU WATCH</button><button class="ft-tab" data-tab="models">TRENDING MODELS</button></div>
      <div class="fr-list" id="fr-list"><div class="ft-skel"></div></div>
      <details class="fr-watch"><summary>Edit watched repositories</summary><form id="fr-wf"><textarea id="fr-w" rows="3" spellcheck="false"></textarea><button class="cmd-btn" type="submit">SAVE</button></form></details>
      <div class="ft-note" id="fr-src"></div>
    </div>`;
    const $ = id => mount.querySelector("#" + id);
    let d = null, tab = "repos";
    const rel = it => (it.relevance || []).map(r => `<span class="fr-rel" title="${esc(r.why)}">→ ${esc(r.section)}</span>`).join("");
    function list() {
      if (!d) return;
      const src = d[tab] || {}, items = src.items || [];
      const head = src.error ? `<div class="fr-err">${esc(src.error)}${src.age_s != null ? ` · list from ${ago(Date.now() / 1000 - src.age_s)}` : ""}</div>` : "";
      if (tab === "repos") $("fr-list").innerHTML = head + items.map((r, i) => `<a class="fr-it" href="${esc(r.url)}" target="_blank" rel="noopener">
        <span class="fr-rank">${i + 1}</span><div class="fr-b"><div class="fr-t">${esc(r.name)} ${r.new ? `<em class="fr-new">NEW</em>` : ""}</div><div class="fr-d">${esc(r.desc)}</div>
        <div class="fr-m">★ ${num(r.stars)} · ${esc(r.lang || "—")} · created ${ago(r.created)}${r.license ? " · " + esc(r.license) : ""} ${rel(r)}</div></div></a>`).join("") || `<div class="ft-note">no repositories</div>`;
      if (tab === "releases") $("fr-list").innerHTML = head + items.map(r => `<a class="fr-it" href="${esc(r.url)}" target="_blank" rel="noopener">
        <span class="fr-rank fr-tag">${esc(r.tag || "—")}</span><div class="fr-b"><div class="fr-t">${esc(r.repo)} ${r.new && r.tag ? `<em class="fr-new">NEW</em>` : ""}${r.prerelease ? ` <em class="fr-pre">PRE</em>` : ""}</div>
        <div class="fr-d">${esc(r.notes || r.name)}</div><div class="fr-m">${r.published ? "released " + ago(r.published) : "no release yet"} ${rel(r)}</div></div></a>`).join("");
      if (tab === "models") $("fr-list").innerHTML = head + items.map((m, i) => `<div class="fr-it">
        <span class="fr-rank">${i + 1}</span><div class="fr-b"><div class="fr-t"><a href="${esc(m.url)}" target="_blank" rel="noopener">${esc(m.name)}</a> ${m.new ? `<em class="fr-new">NEW</em>` : ""}</div>
        <div class="fr-m">${esc(m.task || "model")} · ♥ ${num(m.likes)} · ⇩ ${num(m.downloads)}${m.license ? " · " + esc(m.license) : ""} · ${ago(m.created)} ${rel(m)}</div></div>
        ${m.ollama ? `<button class="cmd-btn fr-pull" data-pull="${esc(m.ollama)}" title="Pull into your local Ollama (AI CORE, audited)">⇩ OLLAMA</button>` : ""}</div>`).join("");
    }
    function render() {
      if (!d || !d.ok) { $("fr-sub").textContent = (d && d.error) || "unavailable"; return; }
      $("fr-sub").innerHTML = `${d.new_count ? `<b class="fr-newc">${d.new_count} new</b> since your last look · ` : ""}new AI repos since ${esc(d.since)} · watching ${d.watch.length} projects`;
      $("fr-sec").innerHTML = (d.by_section || []).slice(0, 7).map(([s, n]) => `<span class="fr-chip"><b>${n}</b> ${esc(s)}</span>`).join("");
      $("fr-w").value = d.watch.join("\n");
      $("fr-src").innerHTML = `Sources: ${d.sources.map(s => `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.name)}</a>`).join(" · ")}. Repos refresh hourly, releases every 3 h, models every 30 min. "→ SECTION" tags come from fixed keyword rules.`;
      list();
    }
    async function load(force) { d = await j("/api/frontier" + (force ? "?force=1" : "")); render(); }
    mount.addEventListener("click", async e => {
      const t = e.target.closest("[data-tab]"); if (t) { tab = t.dataset.tab; mount.querySelectorAll("[data-tab]").forEach(x => x.classList.toggle("on", x === t)); list(); }
      const b = e.target.closest("[data-fr]");
      if (b && b.dataset.fr === "refresh") load(true);
      if (b && b.dataset.fr === "seen" && d) { const ids = ["repos", "releases", "models"].flatMap(k => (d[k].items || []).map(x => x.id)); await post("/api/frontier/seen", { ids }); load(); }
      if (b && b.dataset.fr === "brief") { const box = $("fr-brief"); box.hidden = false; box.innerHTML = `<span class="hz-spin"></span> BLACK WIDOW is reading this week's items…`; const r = await j("/api/frontier/brief"); box.innerHTML = r.ok ? `<span class="hz-ai-k">${r.ai ? "✦ AI · " + esc(r.engine) : "TOP ITEMS · " + esc(r.engine)}</span><div class="fr-bt">${esc(r.text).replace(/\n/g, "<br>")}</div>` : esc(r.error); }
      const p = e.target.closest("[data-pull]");
      if (p) { p.disabled = true; p.textContent = "PULLING…"; const r = await post("/api/agentos/ollama/pull", { model: p.dataset.pull }); p.textContent = r.ok === false ? "✗ " + (r.error || "failed").slice(0, 24) : "✓ STARTED"; }
    });
    mount.addEventListener("submit", async e => { e.preventDefault(); const r = await post("/api/frontier/watch", { repos: $("fr-w").value.split(/[\s,]+/).filter(Boolean) }); if (r.ok) load(); else alert(r.error); });
    load();
    setInterval(() => { if (vis(mount)) load(); }, 600000);
  })();

  /* ═══════════════════════ MODEL ARENA ═══════════════════════ */
  (function arena() {
    const mount = document.getElementById("arena-mount");
    if (!mount) return;
    mount.innerHTML = `
    <div class="bs-card ft-card ar-card">
      <div class="ft-head"><div class="ft-head-txt">
        <div class="ft-kicker">MODEL ARENA · YOUR MODELS, YOUR QUESTIONS</div>
        <div class="bs-title" data-section="MODEL ARENA">WHICH AI IS BEST FOR YOU? FIND OUT.</div>
        <div class="bs-sub" id="ar-sub">One prompt goes to every model you have connected at the same moment. Times are measured; you pick the winner.</div>
      </div></div>
      <div class="ar-cont" id="ar-cont"></div>
      <form class="sw-form" id="ar-form"><input id="ar-p" maxlength="2000" placeholder="Ask all your models the same thing… e.g. explain my top security risk in one paragraph" /><button class="cmd-btn sw-go" type="submit">⚔ FIGHT</button></form>
      <div class="ar-grid" id="ar-grid"></div>
      <div class="hz-h" style="margin-top:.8rem">YOUR SCOREBOARD</div><div class="ar-board" id="ar-board"><div class="ft-note">No rounds yet.</div></div>
    </div>`;
    const $ = id => mount.querySelector("#" + id);
    let d = null, cur = null;
    function cont() { $("ar-cont").innerHTML = (d.contenders || []).map(c => `<label class="ar-c ${c.available ? "" : "off"}"><input type="checkbox" value="${esc(c.id)}" ${c.available ? "checked" : "disabled"}> ${esc(c.name)} <i>${esc(c.tier)}</i></label>`).join(""); }
    function board() {
      const b = d.board || []; if (!b.length) return;
      const max = Math.max(1, ...b.map(r => r.wins));
      $("ar-board").innerHTML = b.map(r => `<div class="ar-row"><span class="ar-n">${esc(r.name)}</span><span class="ar-bar"><i style="width:${(100 * r.wins / max).toFixed(0)}%"></i></span><span class="ar-v">${r.wins} win${r.wins === 1 ? "" : "s"} / ${r.rounds}</span><span class="ar-v">${r.avg_ms == null ? "—" : (r.avg_ms / 1000).toFixed(1) + " s avg"}</span></div>`).join("");
    }
    function grid() {
      if (!cur) { $("ar-grid").innerHTML = ""; return; }
      $("ar-grid").innerHTML = cur.answers.map(a => `<div class="ar-a ${cur.winner === a.id ? "win" : ""} ${a.error ? "err" : ""}">
        <div class="ar-ah"><b>${esc(a.name)}</b><span>${a.error ? esc(a.error) : (a.ms / 1000).toFixed(1) + " s · " + a.words + " words"}${cur.fastest === a.id ? " · ⚡ fastest" : ""}</span></div>
        <div class="ar-at">${esc(a.text || "").replace(/\n/g, "<br>")}</div>
        ${a.error ? "" : `<button class="cmd-btn ar-vote" data-vote="${esc(a.id)}">${cur.winner === a.id ? "★ YOUR PICK" : "☆ BEST ANSWER"}</button>`}</div>`).join("") +
        (cur.pending ? `<div class="ar-a ar-wait"><span class="hz-spin"></span> waiting for ${cur.pending} more…</div>` : "");
    }
    async function load() { d = await j("/api/arena"); if (!d.ok) return; cont(); board(); if (!cur && d.rounds && d.rounds[0]) { cur = d.rounds[0]; grid(); } }
    mount.addEventListener("submit", async e => {
      e.preventDefault();
      const ids = [...mount.querySelectorAll(".ar-c input:checked")].map(x => x.value);
      const prompt = $("ar-p").value.trim(); if (!prompt) return;
      cur = { id: null, answers: [], pending: ids.length, winner: null }; grid();
      const r = await post("/api/arena/run", { prompt, ids });
      if (!r.ok) { $("ar-grid").innerHTML = `<div class="fr-err">${esc(r.error)}</div>`; cur = null; return; }
      cur = r.round; grid(); load();
    });
    on("arena", m => { if (cur && cur.pending && !cur.id) { cur.answers.push(m.answer); cur.pending = Math.max(0, cur.pending - 1); grid(); } });
    mount.addEventListener("click", async e => { const v = e.target.closest("[data-vote]"); if (!v || !cur) return; const r = await post("/api/arena/vote", { round: cur.id, id: v.dataset.vote }); if (r.ok) { cur.winner = r.winner; d.board = r.board; grid(); board(); } });
    load();
  })();
})();
