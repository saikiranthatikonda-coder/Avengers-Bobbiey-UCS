/* v10 · HOMOSAPIEN × SUPER INTELLIGENCE (connection.py): SIDEKICK CORE grown into one command centre.
   Six senses around the orb (listen, see, think · speak, act, home), the conversation, running work, what waits for you.
   Everything shown comes from GET /api/connection and real events from the hub. A light runs along a line only when that
   sense really did something. A BUCS from before v10 has no /api/connection: SIDEKICK CORE then stays as it was. */
(() => {
  "use strict";
  const card = document.getElementById("core-card"), Orb = window.BucsOrb;
  if (!card || !Orb) return;
  const $ = (s, r = card) => r.querySelector(s), $$ = (s, r = card) => [...r.querySelectorAll(s)];
  const esc = s => String(s == null ? "" : s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const post = (u, b) => fetch(u, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(b || {}) }).then(async r => ({ ...(await r.json().catch(() => ({}))), http: r.status })).catch(() => ({ ok: false, error: "BUCS is not reachable" }));
  const sec = ms => ms == null ? "" : ms < 950 ? Math.round(ms) + " ms" : (ms / 1000).toFixed(ms < 9500 ? 1 : 0) + " s";
  const COL = Orb.AGENTS || {}, still = matchMedia("(prefers-reduced-motion: reduce)");

  const SIDES = [["listen", "see", "think"], ["speak", "act", "home"]];
  const NAME = { listen: "LISTEN", see: "SEE", think: "THINK", speak: "SPEAK", act: "ACT", home: "HOME" };
  const WORD = { on: "ON", busy: "ACTIVE", wait: "PAUSED", off: "OFF", need: "NEEDS YOU" };
  const ICON = {
    listen: '<path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM6 11a6 6 0 0 0 12 0M12 17v4M9 21h6"/>',
    see: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    think: '<circle cx="12" cy="12" r="3.4"/><path d="M12 3v3.2M12 17.8V21M3 12h3.2M17.8 12H21M5.8 5.8l2.3 2.3M15.9 15.9l2.3 2.3M18.2 5.8l-2.3 2.3M8.1 15.9l-2.3 2.3"/>',
    speak: '<path d="M4 10v4h4l5 4V6l-5 4H4zM16.5 9a4.5 4.5 0 0 1 0 6M19 6.5a8 8 0 0 1 0 11"/>',
    act: '<path d="M5 3.5l14.5 7.6-6.2 1.9-2.6 6zM13.4 13.4l5 5.6"/>',
    home: '<path d="M3 11.2L12 3.5l9 7.7M5.4 9.6V20.5h13.2V9.6M10 20.5v-6h4v6"/>',
  };
  /* the parts each sense is made of (add-ons.py), and its real checks */
  const PARTS = { listen: ["voice"], see: ["ocr-fast", "ocr", "pdf", "objects"], think: [], speak: ["piper", "piper-northern", "piper-norman", "piper-telugu"], act: ["browser"], home: [] };
  const CHECKS = { listen: [["listen", "CHECK LISTENING"]], see: [["see", "CHECK READING"]], think: [["think", "CHECK THE AI"], ["local", "CHECK THE LOCAL MODEL"]], speak: [["speak", "CHECK THE VOICE"]],
    act: [["act", "CHECK REAL CONTROLS"], ["browser", "CHECK OWN BROWSER"]], home: [["home", "CHECK THE HOME"]] };

  let d = null, open = "", parts = null, liveId = "", built = false, tick = 0;
  const said = {}, checking = new Set();                       // results of the checks, by name

  /* ── first answer from a v10 server: rebuild the section around the ring ── */
  function build() {
    built = true;
    card.classList.add("hc");
    $(".bs-title").textContent = "HOMOSAPIEN × SUPER INTELLIGENCE";
    $(".bs-sub").insertAdjacentHTML("afterbegin", "SIDEKICK CORE · ");
    const tile = k => `<div class="hc-t" data-sense="${k}" data-state="off"><button type="button" class="hc-open" aria-expanded="false" aria-controls="hc-panel" aria-label="${NAME[k]}: details"></button>
      <svg class="hc-i" viewBox="0 0 24 24" aria-hidden="true">${ICON[k]}</svg><div class="hc-h"><b>${NAME[k]}</b><span class="hc-w">…</span><em></em></div><p></p><div class="hc-sws"></div></div>`;
    const box = $(".core-in"), ring = $(".core-ring"), [hear, reply] = $$(".core-side .core-line");
    const el = document.createElement("div"); el.className = "hc-all";
    el.innerHTML = `<div class="hc-hero">
        <svg class="hc-beams" aria-hidden="true"></svg>
        <div class="hc-side hc-l">${SIDES[0].map(tile).join("")}</div>
        <div class="hc-mid"><div class="hc-wave"><canvas aria-hidden="true"></canvas><span id="hc-now">CONNECTING</span></div></div>
        <div class="hc-side hc-r">${SIDES[1].map(tile).join("")}</div>
      </div>
      <div class="hc-ask" id="hc-ask" data-own role="alertdialog" aria-label="BUCS needs an answer" hidden></div>
      <div class="hc-bar" id="hc-bar"></div>
      <div class="hc-panel" id="hc-panel" hidden></div>
      <div class="hc-cols">
        <div class="hc-talk"><div class="hc-k">CONVERSATION <span id="hc-n"></span></div><div class="hc-log" id="hc-log" tabindex="0" aria-label="Conversation"></div><div class="hc-live" id="hc-live" hidden></div></div>
        <div class="hc-work"><div class="hc-k">WORK <span id="hc-wn"></span></div><div id="hc-jobs"></div><div id="hc-notes"></div></div>
      </div>`;
    $(".hc-mid", el).prepend(ring);
    $("#hc-live", el).append(hear, reply);
    $(".hc-talk", el).append($("#core-form"), $("#core-trail"));
    $(".hc-work", el).append($("#core-find"));
    const bar = $("#hc-bar", el), was = $("#core-stop"), stop = was.cloneNode(true); was.remove();        // a copy without the old listener
    bar.append($("#core-scan"), $("#core-float"));
    bar.insertAdjacentHTML("beforeend", `<button type="button" class="cmd-btn" data-hc="pause">❚❚ PAUSE</button><button type="button" class="cmd-btn" data-hc="quiet" title="Stop the answer that is being given or spoken">✋ INTERRUPT</button>`);
    stop.textContent = "■ EMERGENCY STOP"; stop.classList.add("hc-stop"); stop.title = "Stops speech, answers, screen and browser tasks, agent missions, workflows, and what waits for you"; stop.dataset.hc = "stop"; bar.append(stop);
    $(".bs-head").insertAdjacentHTML("beforeend", `<div class="hc-sys" id="hc-sys" aria-label="This computer"></div>`);
    box.replaceWith(el);
    $("#core-in").addEventListener("focus", () => { if (d && d.full) post("/api/hotline/ready"); });
    card.addEventListener("click", click);
    card.addEventListener("change", change);
    card.addEventListener("submit", submit);
    new ResizeObserver(() => { cancelAnimationFrame(tick); tick = requestAnimationFrame(lay); }).observe($(".hc-hero"));
    setInterval(clock, 1000);
  }

  /* ── the lines between the senses and the orb ── */
  const beams = {};
  function lay() {
    const hero = $(".hc-hero"), svg = $(".hc-beams"), r0 = hero.getBoundingClientRect(), rg = $(".core-ring").getBoundingClientRect();
    if (!r0.width || getComputedStyle(svg).display === "none") return;
    svg.setAttribute("viewBox", `0 0 ${r0.width.toFixed(0)} ${r0.height.toFixed(0)}`);
    const cx = rg.left - r0.left + rg.width / 2, cy = rg.top - r0.top + rg.height / 2, R = rg.width / 2 * 0.99;
    svg.innerHTML = SIDES.flat().map(k => {
      const left = SIDES[0].includes(k), b = $(`.hc-t[data-sense="${k}"]`).getBoundingClientRect(), i = SIDES[left ? 0 : 1].indexOf(k) - 1;
      const x = (left ? b.right : b.left) - r0.left, y = b.top - r0.top + b.height / 2, a = i * 0.5, ex = cx + (left ? -1 : 1) * Math.cos(a) * R, ey = cy + Math.sin(a) * R, m = (x + ex) / 2;
      const p = `M${x.toFixed(1)} ${y.toFixed(1)}C${m.toFixed(1)} ${y.toFixed(1)} ${m.toFixed(1)} ${ey.toFixed(1)} ${ex.toFixed(1)} ${ey.toFixed(1)}`;
      return `<path class="hc-b" data-b="${k}" d="${p}"/><path class="hc-p" data-p="${k}" d="${p}" pathLength="100"/>`;
    }).join("");
    paintBeams();
  }
  const paintBeams = () => { if (d) for (const k in d.senses) { const b = $(`[data-b="${k}"]`); if (b) b.dataset.state = d.senses[k].state; } };
  /* something really happened: light runs from the sense to the orb (in) or from the orb to the sense */
  function hit(k, out) {
    const now = performance.now(); if (now - (beams[k] || 0) < 650 || document.hidden) return; beams[k] = now;
    const t = $(`.hc-t[data-sense="${k}"]`), p = $(`[data-p="${k}"]`);
    if (t) { t.classList.add("hit"); setTimeout(() => t.classList.remove("hit"), 700); }
    if (!p || still.matches || !p.animate) return;
    const from = { strokeDashoffset: out ? -100 : 18 }, to = { strokeDashoffset: out ? 18 : -100 };
    p.animate([{ ...from, opacity: 1 }, { ...to, opacity: 1 }], { duration: 620, easing: "cubic-bezier(.4,0,.3,1)" });
  }

  /* ── your voice: the last twelve seconds as BUCS heard them ── */
  const mic = []; let lastMic = 0;
  function wave() {
    const c = $(".hc-wave canvas"); if (!c) return;
    const w = c.clientWidth, h = c.clientHeight, q = Math.min(2, devicePixelRatio || 1); if (!w) return;
    if (c.width !== Math.round(w * q)) { c.width = Math.round(w * q); c.height = Math.round(h * q); }
    const g = c.getContext("2d"), n = 48, st = w / n; g.setTransform(q, 0, 0, q, 0, 0); g.clearRect(0, 0, w, h);
    const css = getComputedStyle(card), hot = css.getPropertyValue("--orb").trim() || "#00d9ff";
    for (let i = 0; i < n; i++) {
      const m = mic[mic.length - n + i], v = m ? Math.min(1, m[0]) : 0, s = m && m[1] >= 0.5, bh = Math.max(2, v * (h - 6));
      g.globalAlpha = m ? (s ? 1 : 0.38) : 0.16; g.fillStyle = s ? hot : "#7fa6c4";
      g.fillRect(i * st + st * 0.2, (h - bh) / 2, st * 0.6, bh);
    }
  }
  function onMic(m) {
    lastMic = Date.now();
    mic.push([Math.sqrt(Math.min(1, (m.rms || 0) / Math.max(400, (m.trigger || 120) * 6))), m.speech == null ? (m.rms > m.trigger ? 1 : 0) : m.speech]);
    if (mic.length > 96) mic.splice(0, 48);
    if (m.speech >= 0.5) hit("listen");
    if (!document.hidden) wave();
    const p = $("#hc-prob"); if (p && m.speech != null) { p.firstElementChild.style.width = Math.round(m.speech * 100) + "%"; p.lastElementChild.textContent = Math.round(m.speech * 100) + "%"; }
  }

  /* ── drawing what the server says ── */
  function draw(x) {
    if (!x || !x.ok || !x.senses) return;
    d = x; if (!built) build();
    for (const k in x.senses) {
      const s = x.senses[k], t = $(`.hc-t[data-sense="${k}"]`); if (!t) continue;
      t.dataset.state = s.state; set($(".hc-w", t), WORD[s.state] || s.state); set($("p", t), s.line);
      set($("em", t), s.ms ? "≈ " + sec(s.ms) : "");
      const sw = switches(k, s); html($(".hc-sws", t), sw);
    }
    paintBeams(); talk(); jobs(); ask(); now();
    if (open) panel(true);
    if (x.senses.see.allow && x.senses.see.allow.camera && x.full && !cam.on && cam.may) camera(true); else if (cam.on && !(x.senses.see.allow || {}).camera) camera(false);
  }
  const set = (e, t) => { if (e && e.textContent !== t) e.textContent = t; };
  const html = (e, h) => { if (e && e._h !== h) { e._h = h; e.innerHTML = h; } };
  const sw = (id, label, on, title) => `<button type="button" class="hc-sw" role="switch" aria-checked="${!!on}" data-sw="${id}" title="${esc(title || "")}" ${d.full ? "" : "disabled"}><i></i>${label}</button>`;
  function switches(k, s) {
    if (k === "listen") return s.running ? sw("listen", "MICROPHONE", s.state !== "wait", "Pause or resume listening") : "";
    if (k === "see") return s.allow ? sw("screen", "SCREEN", s.allow.screen, "BUCS may read the window in front of you") + sw("camera", "CAMERA", s.allow.camera, "BUCS may recognise people and things in the camera picture") : "";
    if (k === "speak") return "muted" in s ? sw("sound", "SOUND", !s.muted, "Speak the answers") : "";
    if (k === "act") return "live" in s ? sw("live", "LIVE CONTROL", s.live, "SIDEKICK's floating window: say or type what to do in any program") : "";
    return "";
  }
  function now() {
    const s = d.senses, e = $("#hc-now"); if (!e) return;
    const off = Date.now() - lastMic > 3000;
    set(e, s.act.state === "busy" ? "BUCS IS WORKING" : s.speak.state === "busy" ? "BUCS IS SPEAKING" : s.listen.state === "on" ? (off ? "YOUR VOICE · WAITING FOR SOUND" : "YOUR VOICE") : s.listen.state === "wait" ? "MICROPHONE PAUSED" : "MICROPHONE OFF · TYPE BELOW");
    if (off && mic.length) { mic.length = 0; wave(); }
  }

  const nice = a => (a || "jarvis").toUpperCase();
  function talk() {
    const log = $("#hc-log"), ts = (d.turns || []).filter(t => t.id !== liveId);
    const h = ts.map(t => `<article${t.private ? " data-stays" : ""}>${t.you ? `<p class="hc-you">${t.voice ? '<i title="spoken">🎙</i>' : ""}${esc(t.you)}</p>` : ""}
      <p class="hc-ai" style="--a:${COL[t.agent] || "#00d9ff"}"><b>${esc(nice(t.agent))}</b>${esc(t.reply || (t.stage === "cancelled" ? "Stopped." : t.error || "—"))}${t.ms ? `<small>${sec(t.first_ms || t.ms)}</small>` : ""}</p></article>`).join("");
    const end = log.scrollTop + log.clientHeight >= log.scrollHeight - 30;
    const empty = d.full ? "Say something, or type below. What you say and every answer appears here. It is kept in memory only and is gone when BUCS stops." : "The conversation is shown to the commander, on the computer BUCS runs on.";
    if (log._h !== h) { log._h = h; log.innerHTML = h || `<div class="core-empty">${empty}</div>`; if (end || !log._was) log.scrollTop = log.scrollHeight; log._was = 1; }
    set($("#hc-n"), ts.length ? "· " + ts.length : "");
  }

  const DOING = { awaiting_approval: "NEEDS YOUR YES", awaiting_input: "ASKS YOU", taken_over: "YOU HAVE CONTROL", thinking: "THINKING", acting: "WORKING", starting: "STARTING", paused: "PAUSED", done: "DONE", failed: "NOT FINISHED", stopped: "STOPPED", received: "READING", delta: "ANSWERING", adding: "ADDING" };
  const span = w => { const s = Math.max(0, (w.ended || Date.now() / 1000) - w.started); return s < 90 ? s.toFixed(s < 10 && w.ended ? 1 : 0) + " s" : Math.round(s / 60) + " min"; };
  function jobs() {
    const ws = d.work || [], run = ws.filter(w => !w.ended);
    set($("#hc-wn"), run.length ? `· ${run.length} RUNNING` : "");
    html($("#hc-jobs"), ws.map(w => {
      const x = w.direct && w.direct.steps ? `${w.direct.steps} step${w.direct.steps > 1 ? "s" : ""} in ${sec((w.direct.total_s || 0) * 1000 || w.direct.ms)}, by hand about ${Math.round(w.direct.hand_s)} s (estimate)` : "";
      const pct = w.pct != null ? w.pct : w.max && !w.ended ? Math.min(100, 100 * w.n / w.max) : null;
      return `<div class="hc-job"${w.private ? " data-stays" : ""} data-state="${esc(w.state)}"><div class="hc-jh"><i>${esc(w.kind)}</i><b>${esc(DOING[w.state] || String(w.state).toUpperCase())}</b>${w.started ? `<em data-t="${w.started}" data-e="${w.ended || ""}">${span(w)}</em>` : pct != null ? `<em>${Math.round(pct)} %</em>` : ""}</div>
        <p>${esc(w.title)}</p>${w.line ? `<small>${esc(w.line)}</small>` : ""}${x ? `<small class="hc-fast">⚡ ${x}</small>` : ""}${pct != null ? `<span class="hc-pct"><i style="width:${pct.toFixed(0)}%"></i></span>` : ""}
        ${!w.ended && (w.id === "cu" || w.kind === "ANSWER") ? `<button type="button" class="ft-link" data-hc="${w.id === "cu" ? "stopcu" : "stopone"}" data-id="${esc(w.id)}">■ STOP</button>` : ""}</div>`;
    }).join("") || `<div class="core-empty hc-idle">Nothing is running. Try “click Save” with LIVE CONTROL on, or “use your browser to find …”.</div>`);
    const cu = run.find(w => w.id === "cu"), p = $('[data-hc="pause"]');
    p.disabled = !cu; p.dataset.do = cu && ["paused", "taken_over"].includes(cu.state) ? "resume" : "pause"; set(p, p.dataset.do === "resume" ? "▶ RESUME" : "❚❚ PAUSE");
    html($("#hc-notes"), (d.notes || []).map(n => `<div class="hc-note"><i>NOTICED IN ${esc((n.app || "A PROGRAM").toUpperCase())}</i><p>${esc(n.text)}</p><button type="button" class="ft-link" data-hc="explain" data-id="${esc(n.id)}">✦ EXPLAIN</button><p class="hc-ex" hidden></p></div>`).join(""));
  }
  function clock() {
    if (!d || document.hidden) return;
    for (const e of $$("#hc-jobs em[data-t]")) if (!e.dataset.e) set(e, span({ started: +e.dataset.t }));
    now();
  }

  /* ── what waits for you ── */
  function ask() {
    const w = d.waiting, b = $("#hc-ask"), key = w ? w.id + w.kind + w.text : "";
    b.hidden = !w; if (!w || b._k === key) { if (!w) b._k = ""; return; }
    b._k = key;
    b.innerHTML = w.kind === "question"
      ? `<div><i>BUCS ASKS</i><p>${esc(w.text)}</p></div><form data-form="answer"><input maxlength="600" aria-label="Your answer" placeholder="your answer…"><button class="cmd-btn" type="submit">ANSWER</button></form>`
      : `<div><i>${w.kind === "countdown" ? "STARTS IN A MOMENT" : "BUCS NEEDS YOUR YES"}</i><p>${esc(w.text)}</p></div><div class="hc-yn"><button type="button" class="cmd-btn hc-yes" data-hc="yes">${w.kind === "countdown" ? "DO IT NOW" : "YES, DO IT"}</button><button type="button" class="cmd-btn hc-no" data-hc="no">${w.kind === "countdown" ? "CANCEL" : "NO"}</button></div>`;
  }

  /* ── details of one sense ── */
  let more = {};                                               // extra answers a panel needs: mouth, home
  async function show(k) {
    open = open === k ? "" : k;
    for (const t of $$(".hc-t")) { const on = t.dataset.sense === open; t.classList.toggle("open", on); $(".hc-open", t).setAttribute("aria-expanded", on); }
    const p = $("#hc-panel"); p.hidden = !open; if (!open) { p._k = ""; return; }
    p.innerHTML = ""; p._k = ""; panel();
    const get = u => fetch(u).then(r => r.json()).catch(() => null);
    if (k === "speak") more.mouth = await get("/api/mouth");
    if (k === "home") more.home = await get("/api/home");
    if (k === "see") more.eyes = await get("/api/eyes");
    if (PARTS[k].length) parts = ((await get("/api/addons")) || {}).items || [];
    if (open === k) { p._k = ""; panel(); if (p.getBoundingClientRect().bottom > innerHeight) p.scrollIntoView({ block: "nearest", behavior: still.matches ? "auto" : "smooth" }); }
  }
  const fact = (k, v) => v == null || v === "" || v === false ? "" : `<div><span>${k}</span><b>${esc(v)}</b></div>`;
  const dis = () => d.full ? "" : "disabled";
  function part(id) {
    const a = (parts || []).find(x => x.id === id); if (!a) return "";
    const b = a.busy, act = b ? `<span class="hc-pct"><i style="width:${b.pct || 0}%"></i></span><small>${esc(b.step || "adding")}</small>`
      : a.installed ? (a.own ? `<button type="button" class="ft-link" data-hc="rm" data-id="${id}" ${dis()}>✕ REMOVE</button>` : `<small>part of BUCS</small>`)
        : a.blocked ? `<small>${esc(a.blocked)}</small>` : `<button type="button" class="ft-link" data-hc="add" data-id="${id}" ${dis()}>＋ ADD · ${a.mb} MB</button>`;
    return `<div class="hc-part ${a.installed ? "in" : ""}"><div><b>${esc(a.name)}</b> <a href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">${esc(a.by)}</a> <small>${esc(a.licence)}</small></div><p>${esc(a.what)}${a.note && !a.installed ? " " + esc(a.note) : ""}</p><div class="hc-pa">${act}</div></div>`;
  }
  const checks = k => CHECKS[k].map(([id, label]) => `<div class="hc-check"><button type="button" class="cmd-btn" data-hc="check" data-id="${id}" ${checking.has(id) ? "disabled" : dis()}>${checking.has(id) ? "CHECKING…" : "✓ " + label}</button>${said[id] ? `<small class="${said[id].ok ? "ok" : "bad"}">${said[id].ok ? "WORKS · " : said[id].ok === false ? "NOT YET · " : ""}${esc(said[id].text)}</small>` : ""}</div>`).join("");

  const BODY = {
    listen: s => `<div class="hc-c"><div class="hc-k">NOW</div>${s.running ? `<div class="hc-prob" id="hc-prob"><span>THIS IS A VOICE</span><i><u></u></i><b>—</b></div>` : ""}<div class="hc-facts">${fact("Voice detection", s.running && (s.vad === "Silero" ? "Silero VAD, on this computer" : "loudness" + (s.vad_note ? ` (${s.vad_note})` : "")))}${fact("Speech to text", s.model && "Whisper " + s.model + ", on this computer")}${fact("A sentence takes", s.ms && sec(s.ms))}${fact("Noises ignored", s.ignored)}${fact("You interrupted BUCS", s.barge_ins && s.barge_ins + "×")}</div></div>
      <div class="hc-c"><div class="hc-k">HOW IT LISTENS</div>${s.running ? sw("handsfree", "HANDS-FREE", s.handsfree, "Talk back and forth without a wake word") : ""}<p class="hc-txt">${s.running ? "With hands-free on, talk back and forth without a wake word and interrupt whenever you like. The sound never leaves this computer." : "One switch, and you can talk instead of typing. The sound never leaves this computer."}</p><div data-vp></div>${s.running ? checks("listen") : ""}</div>`,
    speak: s => { const m = more.mouth || {}, eng = m.engines || []; return `<div class="hc-c"><div class="hc-k">VOICE</div><div class="hc-pick" role="radiogroup" aria-label="Voice engine">${eng.map(e => `<button type="button" role="radio" aria-checked="${m.engine === e.id}" class="${m.engine === e.id ? "on" : ""}" data-hc="engine" data-id="${e.id}" title="${esc(e.why || "")}" ${e.why && e.id !== "cosyvoice" ? "disabled" : dis()}>${esc(e.name)}</button>`).join("")}</div>
      ${(m.voices || []).length ? `<label class="hc-f">Piper voice <select data-set="voice" ${dis()}>${m.voices.map(v => `<option value="${v.id}" ${v.id === m.voice ? "selected" : ""}>${esc(v.name)}</option>`).join("")}</select></label>` : ""}
      <label class="hc-f">Speed <input type="range" min="0.7" max="1.4" step="0.05" value="${m.speed || 1}" data-set="speed" ${dis()}><b>${(m.speed || 1).toFixed(2)}×</b></label>
      <button type="button" class="cmd-btn" data-hc="hear" ${dis()}>▶ HEAR IT</button>${checks("speak")}</div>
      <div class="hc-c"><div class="hc-k">COSYVOICE · YOUR OWN VOICE SERVER</div><p class="hc-txt">CosyVoice (FunAudioLLM, Apache-2.0) needs a computer with a graphics card; without one, each second of speech took six in our test. Start its server there and enter the address; BUCS then speaks with it and falls back to the system voice if it stops.</p>
      ${m.cosy ? `<form class="hc-form" data-form="cosy"><input name="url" value="${esc(m.cosy.url)}" placeholder="http://127.0.0.1:50000" aria-label="CosyVoice server address"><input name="speaker" value="${esc(m.cosy.speaker)}" placeholder="speaker name" aria-label="Speaker"><button class="cmd-btn" type="submit" ${dis()}>CONNECT</button></form>` : ""}</div>`; },
    see: s => { const e = more.eyes || {}; return `<div class="hc-c"><div class="hc-k">SCREEN</div><p class="hc-txt">While SCREEN is on, BUCS reads the text of the window in front and can tell you about error messages. Windows with passwords or private files are skipped. No picture is kept.</p>
      <button type="button" class="cmd-btn" data-hc="read" ${s.allow && s.allow.screen ? dis() : "disabled"}>◉ READ IT NOW</button><div class="hc-out" id="hc-read">${esc(e.screen && e.screen.text ? e.screen.text : "")}</div>${checks("see")}</div>
      <div class="hc-c"><div class="hc-k">CAMERA</div><div class="hc-cam"><canvas></canvas><span>${s.allow && s.allow.camera ? "starting…" : "CAMERA is off"}</span></div><small id="hc-seen"></small></div>
      <div class="hc-c"><div class="hc-k">DOCUMENT</div><label class="hc-drop" id="hc-drop"><input type="file" accept="image/*,application/pdf" ${dis()}><b>Drop a picture or PDF here</b><small>or click to choose one, up to 25 MB. It is read on this computer.</small></label><div class="hc-out" id="hc-doc">${esc(e.document && e.document.text ? e.document.text : "")}</div>
      <form class="hc-form" data-form="see"><select name="about" aria-label="Ask about"><option value="document">document</option><option value="screen">screen</option><option value="camera">camera</option></select><input name="q" maxlength="400" placeholder="ask about it…" aria-label="Question"><button class="cmd-btn" type="submit" ${dis()}>ASK</button></form><p class="hc-txt" id="hc-ans"></p></div>`; },
    act: s => { const x = s.direct || {}; return `<div class="hc-c"><div class="hc-k">YOUR PROGRAMS</div>${x.available ? sw("direct", "REAL BUTTONS AND FIELDS", x.on, "Use a program's own buttons and fields instead of looking at pictures of the screen") : `<p class="hc-txt">${esc(x.why || "")}</p>`}
      <div class="hc-facts">${fact("Tasks done this way", x.tasks || null)}${fact("Time per step", x.ms_per_step && sec(x.ms_per_step))}</div><p class="hc-txt">Say “click Save” or “put Asha in Name” with LIVE CONTROL on. Sending, paying, deleting and installing always wait for your yes. Passwords stay yours to type.</p><button type="button" class="ft-link" data-hc="go" data-id="computeruse">OPEN COMPUTER USE →</button></div>
      <div class="hc-c"><div class="hc-k">OWN BROWSER</div><p class="hc-txt">${x.web ? "BUCS works in a browser window of its own, so your mouse and keyboard stay free." : esc(x.web_why || "")}</p><form class="hc-form" data-form="web"><input name="t" maxlength="600" placeholder="e.g. open python.org and tell me the newest version" aria-label="Task for BUCS's own browser" ${x.web ? dis() : "disabled"}><button class="cmd-btn" type="submit" ${x.web ? dis() : "disabled"}>RUN</button></form>
      <div class="hc-row"><button type="button" class="ft-link" data-hc="webopen" ${x.web ? dis() : "disabled"}>SHOW ITS WINDOW</button><button type="button" class="ft-link" data-hc="webclose" ${x.web ? dis() : "disabled"}>CLOSE IT</button></div></div>
      <div class="hc-c"><div class="hc-k">CHECKS</div>${checks("act")}</div>`; },
    home: () => { const hs = (more.home || {}).homes || []; return hs.length ? hs.map(h => `<div class="hc-c hc-wide"><div class="hc-k">${esc(h.name)} · ${h.connected ? h.things + " THINGS" + (h.ms ? " · " + sec(h.ms) : "") : esc((h.error || "not connected").toUpperCase())}</div>
        ${h.rooms.map(r => `<div class="hc-room"><span>${esc(r.name)}</span><div>${r.items.map(i => `<button type="button" class="hc-dev ${i.on ? "on" : ""}" data-hc="dev" data-home="${esc(h.id)}" data-id="${esc(i.id)}" data-kind="${esc(i.kind)}" data-on="${i.on ? 1 : ""}" title="${esc(i.kind.replace(/_/g, " "))}" ${dis()}><b>${esc(i.name)}</b><small>${esc(i.level != null && i.on ? i.level + " %" : i.state)}</small></button>`).join("")}</div></div>`).join("")}</div>`).join("") + `<div class="hc-c">${checks("home")}</div>`
      : `<div class="hc-c"><div class="hc-k">CONNECT YOUR HOME</div><p class="hc-txt">BUCS talks to your own Home Assistant (Apache-2.0), directly in your network. In Home Assistant create a long-lived access token (your profile → Security), then add it here under DEVICES. Lights, switches, climate, covers, locks and sensors then answer to your voice. Locks, garage doors and alarms always wait for your yes.</p><button type="button" class="cmd-btn" data-hc="go" data-id="devices">OPEN DEVICES →</button></div><div class="hc-c"><div class="hc-k">CHECK</div>${checks("home")}</div>`; },
    think: s => `<div class="hc-c"><div class="hc-k">WHO ANSWERS</div><div class="hc-facts">${fact("Now", s.who || "nobody")}${fact("First word after", s.ms && sec(s.ms))}${fact("A line is open", s.who === "Claude" ? (s.ready ? "yes, the next answer starts at once" : "it opens when you start to talk or type") : null)}${fact("On this computer", (s.local || []).join(", ") || "Ollama has no model running here")}</div><p class="hc-txt">Without internet BUCS keeps thinking with a local Ollama model, if there is one.</p><button type="button" class="ft-link" data-hc="go" data-id="brain">CHOOSE THE AI →</button>${s.claude ? `</div><div class="hc-c hc-ways"><div class="hc-k">GET AN AI</div>
      <p class="hc-txt"><b>Free, on this computer.</b> Pick a model in the MODEL LIBRARY. It works without internet.</p><button type="button" class="cmd-btn" data-hc="go" data-id="models">OPEN THE MODEL LIBRARY</button>
      <p class="hc-txt"><b>Your Claude plan.</b> ${s.claude === "missing" ? `BUCS works with <a href="https://claude.com/claude-code" target="_blank" rel="noopener noreferrer">Claude Code ↗</a>; the Claude app alone is not enough. Install it: BUCS finds it by itself within a minute.` : "Claude opens its own sign-in window. BUCS never sees your password."}</p>
      ${s.claude === "missing" ? "" : `<button type="button" class="cmd-btn" data-hc="signin" ${dis()}>SIGN IN TO CLAUDE</button> `}<button type="button" class="ft-link" data-hc="look" ${dis()}>LOOK AGAIN</button> <small id="hc-ai"></small>` : ""}</div><div class="hc-c"><div class="hc-k">CHECKS</div>${checks("think")}</div>`,
  };
  function panel(quiet) {
    const p = $("#hc-panel"), k = open, s = d.senses[k]; if (!k || !s) return;
    const typing = p.contains(document.activeElement) && /INPUT|SELECT/.test(document.activeElement.tagName);
    if (quiet && typing) return;                               // never redraw under the operator's hands
    const h = `<div class="hc-ph"><svg viewBox="0 0 24 24" aria-hidden="true">${ICON[k]}</svg><b>${NAME[k]}</b><p>${esc(s.line)}</p><button type="button" class="hc-x" data-hc="shut" aria-label="Close details">✕</button></div><div class="hc-body">${BODY[k](s)}</div>${PARTS[k].length ? `<div class="hc-parts"><div class="hc-k">WHAT IT IS MADE OF</div><div>${parts ? PARTS[k].map(part).join("") : "…"}</div></div>` : ""}`;
    if (p._k === k + h) return;
    const top = $$(".hc-out", p).map(o => o.scrollTop);
    p._k = k + h; p.innerHTML = h;
    $$(".hc-out", p).forEach((o, i) => { o.scrollTop = top[i] || 0; });
    if (k === "see") showCam();
    if (k === "listen" && window.VoicePower) window.VoicePower.paint();
  }

  /* ── the camera: pictures go to BUCS on this computer only, and only while CAMERA is on ── */
  const cam = { on: false, may: false, stream: null, busy: false, last: null };
  if (navigator.permissions && navigator.permissions.query) navigator.permissions.query({ name: "camera" }).then(p => { cam.may = p.state === "granted"; }).catch(() => {});
  async function camera(on) {
    if (!on) { cam.on = false; if (cam.stream) cam.stream.getTracks().forEach(t => t.stop()); cam.stream = cam.last = null; showCam(); return true; }
    if (cam.on) return true;
    cam.on = true;
    try { cam.stream = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 960 }, frameRate: { ideal: 15 } } }); cam.may = true; }
    catch (e) { cam.on = false; seen(e.name === "NotAllowedError" ? "The browser does not allow the camera here: click the camera sign in the address bar." : "No camera was found."); return false; }
    cam.video = document.createElement("video"); cam.video.muted = true; cam.video.playsInline = true; cam.video.srcObject = cam.stream; await cam.video.play().catch(() => {});
    showCam(); setTimeout(frame, 200); return true;
  }
  const seen = t => set($("#hc-seen"), t);
  async function frame() {
    if (!cam.on) return;
    if (!document.hidden && cam.video && cam.video.videoWidth) {
      const c = document.createElement("canvas"), k = Math.min(1, 800 / cam.video.videoWidth); c.width = cam.video.videoWidth * k; c.height = cam.video.videoHeight * k;
      c.getContext("2d").drawImage(cam.video, 0, 0, c.width, c.height);
      const r = await post("/api/eyes/camera", { frame: c.toDataURL("image/jpeg", 0.8) });
      if (!cam.on) return;
      if (r.ok) { cam.last = r; hit("see"); const n = {}; for (const o of r.objects) n[o.name] = (n[o.name] || 0) + 1; seen((Object.entries(n).map(([a, b]) => `${b} ${a}${b > 1 ? "s" : ""}`).join(", ") || "nothing it knows") + ` · ${sec(r.ms)}`); }
      else { cam.last = null; seen(r.error || "not recognised"); if (r.http === 409) { setTimeout(frame, 15000); return; } }
    }
    setTimeout(frame, 900);
  }
  function showCam() {
    const box = $(".hc-cam"); if (!box) return;
    const c = $("canvas", box), t = $("span", box); t.hidden = cam.on; if (!cam.on || !cam.video) { c.width = c.width; return; }
    const paint = () => {
      if (!cam.on || !c.isConnected) return;
      const w = cam.video.videoWidth, h = cam.video.videoHeight;
      if (w && !document.hidden) {
        if (c.width !== w) { c.width = w; c.height = h; }
        const g = c.getContext("2d"); g.drawImage(cam.video, 0, 0);
        const l = cam.last; if (l && l.size) { const kx = w / l.size[0], ky = h / l.size[1]; g.lineWidth = 3; g.font = "600 18px Rajdhani, sans-serif";
          for (const o of l.objects) { const [x, y, x2, y2] = o.box; g.strokeStyle = o.name === "person" ? "#00d9ff" : "#ffb86c"; g.strokeRect(x * kx, y * ky, (x2 - x) * kx, (y2 - y) * ky); g.fillStyle = g.strokeStyle; g.fillText(`${o.name} ${Math.round(o.score * 100)}%`, x * kx + 6, y * ky + 20); } }
      }
      setTimeout(paint, 66);
    };
    paint();
  }

  /* ── your hands ── */
  async function click(e) {
    const o = e.target.closest(".hc-open"); if (o) { show(o.parentElement.dataset.sense); return; }
    const s = e.target.closest("[data-sw]"); if (s) { flip(s); return; }
    const b = e.target.closest("[data-hc]"); if (!b || b.disabled) return;
    const a = b.dataset.hc, id = b.dataset.id;
    if (a === "shut") show(open);
    else if (a === "signin" || a === "look") {
      b.disabled = true; const r = await post(a === "look" ? "/api/brain/look" : "/api/brain/claude-login", {}), t = $("#hc-ai"); b.disabled = false;
      if (t) t.textContent = r.ok === false ? r.error : r.say || (r.answers ? "An AI answers now." : r.claude === "signed out" ? "Claude Code is here, but nobody is signed in." : "Nothing new found.");
    }
    else if (a === "go") { if (window.execDashCmd) window.execDashCmd(id); }
    else if (a === "stop") { const r = await post("/api/connection/stop"); note(r.ok ? (r.stopped.length ? "Stopped: " + r.stopped.join(", ") + "." : "Nothing was running.") : r.error); }
    else if (a === "pause") tell(post("/api/computeruse/control", { action: b.dataset.do }));
    else if (a === "quiet") tell(post("/api/command/cancel"));
    else if (a === "stopcu") tell(post("/api/computeruse/control", { action: "stop" }));
    else if (a === "stopone") tell(post("/api/command/cancel", { id }));
    else if (a === "yes" || a === "no") { for (const x of $$("#hc-ask button")) x.disabled = true; const r = await post("/api/sidekick/decide", { id: d.waiting && d.waiting.id, yes: a === "yes" }); if (r.ok === false) { $("#hc-ask")._k = ""; note(r.error); } }
    else if (a === "explain") { const p = $(".hc-ex", b.parentElement); p.hidden = false; p.textContent = "reading it…"; b.disabled = true; const r = await post("/api/connection/explain", { id }); p.textContent = r.text || r.error || "no answer"; b.disabled = false; }
    else if (a === "check") check(id);
    else if (a === "add") { b.disabled = true; const r = await post("/api/addons/install", { id }); if (r.ok === false) note(r.error); }
    else if (a === "rm") { const p = (parts || []).find(x => x.id === id); if (!confirm(`Remove “${p ? p.name : id}” from this computer? You can add it again at any time.`)) return; const r = await post("/api/addons/remove", { id }); if (r.ok === false) note(r.error); }
    else if (a === "engine") { if (id === "cosyvoice" && !((more.mouth || {}).cosy || {}).url) { const f = $('[data-form="cosy"] input'); if (f) f.focus(); return; } mouth({ engine: id }); }
    else if (a === "hear") { const r = await post("/api/mouth/say", {}); if (r.ok === false || r.error) note(r.error); }
    else if (a === "read") { b.disabled = true; const r = await post("/api/eyes/screen"); b.disabled = false; $("#hc-read").textContent = r.ok ? `${r.app} · ${r.lines} lines · ${sec(r.ms)}\n${r.text}` : r.error; more.eyes = { ...(more.eyes || {}), screen: { text: $("#hc-read").textContent } }; }
    else if (a === "webopen") { const r = await post("/api/webhands/open"); if (r.ok === false) note(r.error); }
    else if (a === "webclose") post("/api/webhands/close");
    else if (a === "dev") device(b);
  }
  async function check(id) {
    checking.add(id); delete said[id]; $("#hc-panel")._k = ""; panel();
    const r = await post("/api/connection/test", { sense: id });
    checking.delete(id); said[id] = { ok: r.passed, text: r.detail || r.error || "no answer" }; $("#hc-panel")._k = ""; panel();
  }
  async function mouth(b) { const r = await post("/api/mouth", b); if (r.ok === false) note(r.error); else more.mouth = { ...more.mouth, ...r }; $("#hc-panel")._k = ""; panel(); }
  async function device(b) {
    const service = { cover: b.dataset.on ? "close_cover" : "open_cover", lock: b.dataset.on ? "lock" : "unlock", scene: "turn_on", script: "turn_on", button: "press", input_button: "press", vacuum: b.dataset.on ? "return_to_base" : "start" }[b.dataset.kind] || "toggle";
    const q = { home: b.dataset.home, entity_id: b.dataset.id, service }; b.disabled = true;
    let r = await post("/api/home/control", q);
    if (r.ask && confirm(`${r.question}\n${r.error}`)) r = await post("/api/home/control", { ...q, sure: true });
    b.disabled = false; if (r.ok === false && !r.ask) note(r.error);
    more.home = await fetch("/api/home").then(x => x.json()).catch(() => more.home); $("#hc-panel")._k = ""; panel(true);
  }
  async function flip(s) {
    const id = s.dataset.sw, on = s.getAttribute("aria-checked") !== "true"; s.disabled = true; s.setAttribute("aria-checked", on);
    let r = { ok: true };
    if (id === "listen") r = await post("/api/sidekick/listen", { on });
    else if (id === "handsfree") r = await post("/api/conversation", { on: on || undefined, handsfree: on });
    else if (id === "sound") r = await post("/api/audio", { muted: !on });
    else if (id === "screen" || id === "camera") { r = await post("/api/eyes/allow", { what: id, on }); if (id === "camera" && r.ok) { if (on && open !== "see") show("see"); if (!(await camera(on)) && on) { await post("/api/eyes/allow", { what: "camera", on: false }); } } }
    else if (id === "live") r = await post(on ? "/api/sidekick/open" : "/api/sidekick/live", on ? {} : { on: false }).then(async x => { if (on && x.ok) await post("/api/sidekick/live", { on: true }); return x; });
    else if (id === "direct") r = await post("/api/computeruse/settings", { direct: on });
    if (r.ok === false || r.error) note(r.error);
    for (const t of $$(".hc-sws")) t._h = null; $("#hc-panel")._k = "";
    if (window.bucsLine) again();
  }
  function change(e) {
    const k = e.target.dataset && e.target.dataset.set;
    if (k) mouth({ [k]: k === "speed" ? +e.target.value : e.target.value });
    else if (e.target.type === "file" && e.target.files[0]) readDoc(e.target.files[0]);
  }
  async function readDoc(f) {
    const o = $("#hc-doc"); if (!o) return; o.textContent = `reading ${f.name}…`;
    const r = await fetch("/api/eyes/document?name=" + encodeURIComponent(f.name.slice(0, 80)), { method: "POST", headers: { "content-type": "application/octet-stream" }, body: f }).then(x => x.json()).catch(() => ({ ok: false, error: "BUCS is not reachable" }));
    o.textContent = r.ok ? `${r.name} · ${r.read} of ${r.pages} page${r.pages > 1 ? "s" : ""} · ${sec(r.ms)}\n${r.text || "no text found"}` : r.error; more.eyes = { ...(more.eyes || {}), document: { text: o.textContent } };
  }
  card.addEventListener("dragover", e => { if (e.target.closest("#hc-drop")) { e.preventDefault(); e.target.closest("#hc-drop").classList.add("over"); } });
  card.addEventListener("dragleave", e => { const x = e.target.closest("#hc-drop"); if (x) x.classList.remove("over"); });
  card.addEventListener("drop", e => { const x = e.target.closest("#hc-drop"); if (x) { e.preventDefault(); x.classList.remove("over"); if (d.full && e.dataTransfer.files[0]) readDoc(e.dataTransfer.files[0]); } });
  async function submit(e) {
    const f = e.target.dataset.form; if (!f) return; e.preventDefault();
    const v = n => (e.target.elements[n] ? e.target.elements[n].value.trim() : ""), b = $("button[type=submit]", e.target);
    if (f === "answer") { const t = $("input", e.target).value.trim(); if (t) { b.disabled = true; const r = await post("/api/sidekick/decide", { id: d.waiting.id, yes: true, text: t }); if (r.ok === false) { note(r.error); b.disabled = false; } } }
    else if (f === "cosy") { document.activeElement.blur(); mouth({ url: v("url"), speaker: v("speaker"), ...(v("url") ? { engine: "cosyvoice" } : {}) }); }
    else if (f === "web" && v("t")) { const r = await post("/api/webhands/task", { task: v("t") }); if (r.ok === false) note(r.error); else e.target.reset(); }
    else if (f === "see" && v("q")) { b.disabled = true; $("#hc-ans").textContent = "reading…"; const r = await post("/api/eyes/ask", { about: v("about"), question: v("q") }); $("#hc-ans").textContent = r.answer || r.error || "no answer"; b.disabled = false; }
  }
  const tell = async p => { const r = await p; if (r.ok === false) note(r.error); };
  /* a refusal is said where the operator looks */
  function note(t) { if (!t) return; const e = $("#core-reply"), l = $("#hc-live"); if (l) l.hidden = false; if (e) e.textContent = t; try { if (window.logEvent) logEvent(`<span class="tag">[connection]</span> ${esc(t)}`, "warn"); } catch (x) {} }

  /* ── real events ── */
  window.addEventListener("bucs-msg", e => {
    const m = e.detail || {};
    if (!built) { if (m.type === "snapshot") begin(); return; }
    if (m.type === "mic") onMic(m);
    else if (m.type === "metrics") set($("#hc-sys"), `THIS COMPUTER  ·  CPU ${Math.round(m.cpu)} %  ·  MEMORY ${Math.round(m.mem)} %  ·  NETWORK ${Math.round(m.net_down + m.net_up)} KB/s`);
    else if (m.type === "cmd") {
      if (m.stage === "received" && m.text) { liveId = m.id; const l = $("#hc-live"); l.hidden = false; l.dataset.on = "1"; hit("think"); }
      else if (m.stage === "delta") hit("think", true);
      else if (["done", "failed", "cancelled"].includes(m.stage)) $("#hc-live").dataset.on = "";
    }
    else if (m.type === "voice") { if (m.event === "speak") hit("speak", true); else if (["heard", "listening", "processing"].includes(m.event)) hit("listen"); }
    else if (m.type === "eyes") { if (["screen", "camera", "document", "note"].includes(m.what)) hit("see"); }
    else if (m.type === "home") { hit("home", !m.items); if (open === "home") fetch("/api/home").then(r => r.json()).then(h => { more.home = h; panel(true); }).catch(() => {}); }
    else if (m.type === "computeruse" || m.type === "hyperdrive") hit("act", true);
    else if (m.type === "talk" && m.event === "tool") hit("think");
    else if (m.type === "addon") {
      const a = (parts || []).find(x => x.id === m.id);
      if (a && !m.done) { a.busy = { pct: m.pct, step: m.step }; if (open && PARTS[open].includes(m.id)) panel(true); }
      if (m.done) { if (m.error) note(m.error); fetch("/api/addons").then(r => r.json()).then(r => { parts = r.items; if (open) { $("#hc-panel")._k = ""; panel(true); } }).catch(() => {}); if (/^piper/.test(m.id) && open === "speak") fetch("/api/mouth").then(r => r.json()).then(r => { more.mouth = r; panel(true); }).catch(() => {}); }
    }
  });

  const WAKE = ["cmd", "voice", "eyes", "home", "mouth", "addon", "computeruse", "talk", "hyperdrive", "swarm", "audio", "conversation", "sidekick"];
  const again = () => fetch("/api/connection").then(r => r.ok ? r.json() : null).then(x => x && draw(x)).catch(() => {});
  let begun = false;
  async function begin() {
    if (begun) return; begun = true;
    const x = await fetch("/api/connection").then(r => r.ok ? r.json() : null).catch(() => null);
    if (!x || !x.ok) { begun = false; return; }                // an older BUCS: SIDEKICK CORE stays as it is
    draw(x); wave();
    if (window.bucsLine) window.bucsLine.watch("/api/connection", 3, draw, WAKE); else setInterval(again, 3000);
  }
  begin();
  window.BucsConnection = { show, get data() { return d; }, get open() { return open; } };
})();
