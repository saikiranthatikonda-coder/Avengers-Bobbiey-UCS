/* v10.3 · MOBILE COMMAND (mobile.py): BUCS on the phone. Talk, the Agent Army, live facts, power over the PC, and every section of the dashboard.
   Everything shown comes from the PC at that moment; nothing is kept on the phone. */
(() => {
  "use strict";
  const $ = id => document.getElementById(id), C = window.BucsOrb.AGENTS;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const orb = { color: C.jarvis, voice: "", busy: false, ask: false, level: 0 };
  let me = {}, ws = null, mine = new Map(), need = null, seen = 0, ask = null, tab = "talk";
  window.BucsOrb.mount($("mb-cv"), orb);

  // the three helpers the dashboard's own scripts use (app.js)
  window.orderNote = (name, why) => { const n = $("order-note"); n.hidden = false; n.innerHTML = (name ? `<b>${esc(name)}</b>` : "") + esc(why); clearTimeout(window.orderNote.t); window.orderNote.t = setTimeout(() => { n.hidden = true; }, 6000); };
  window.bucsOrder = async (url, body, method = "POST") => {
    try {
      const r = await fetch(url, { method, headers: { "content-type": "application/json" }, body: JSON.stringify(body || {}) });
      if (r.status === 401) { location.href = "/login?next=/m"; return { ok: false, error: "sign in again" }; }
      let d = null; try { d = await r.json(); } catch (e) {}
      return r.ok ? d || { ok: true } : { ...d, ok: false, error: (d && (d.error || (typeof d.detail === "string" && d.detail))) || `HTTP ${r.status}` };
    } catch (e) { return { ok: false, error: "Your PC does not answer. Is BUCS running and the phone connected?" }; }
  };
  const read = async u => { try { const r = await fetch(u); if (r.status === 401) location.href = "/login?next=/m"; return r.ok ? await r.json() : null; } catch (e) { return null; } };
  const show = t => { tab = t; for (const b of document.querySelectorAll("#mb-nav button")) b.setAttribute("aria-current", String(b.dataset.tab === t)); for (const s of document.querySelectorAll(".mb-tab")) s.classList.toggle("on", s.id === "tab-" + t); scrollTo(0, 0); if (t === "live") live(); if (t === "power") power(); };
  window.goSee = el => { if (el.id === "ask-input") show("talk"); else el.scrollIntoView({ block: "center" }); };
  $("mb-nav").addEventListener("click", e => { const b = e.target.closest("button"); if (b) show(b.dataset.tab); });

  // ── talk ──
  const say = t => { $("mb-say").textContent = t; };
  function bubble(who, text, cls = "") { const d = document.createElement("div"); d.className = "mb-m " + cls; d.innerHTML = (who ? `<small>${esc(who)}</small>` : "") + `<span></span>`; d.lastChild.textContent = text; $("mb-chat").append(d); while ($("mb-chat").children.length > 40) $("mb-chat").firstChild.remove(); d.scrollIntoView({ block: "nearest" }); return d; }
  function speak(t) { if (!spoken || !("speechSynthesis" in window) || !t) return; const u = new SpeechSynthesisUtterance(t.replace(/\[S\d+\]/g, "").slice(0, 600)); u.lang = "en-IN"; u.onstart = () => { orb.voice = "speak"; }; u.onend = u.onerror = () => { orb.voice = ""; }; speechSynthesis.cancel(); speechSynthesis.speak(u); }
  let spoken = false;
  async function send(text, byVoice = false) {
    text = text.trim(); if (!text) return;
    show("talk"); bubble("", text, "me"); spoken = byVoice; orb.busy = true; say("…");
    const r = await window.bucsOrder("/api/command", { text, source: "ui", speak: false });
    if (!r.ok) { orb.busy = false; say(""); bubble("BUCS", r.error || "That did not work."); return; }
    mine.set(r.id, { el: null, t: Date.now() }); (early.get(r.id) || []).forEach(onCmd); early.clear();
  }
  const early = new Map();                                              // an instant answer can overtake the order's own reply
  function onCmd(m) {
    const x = mine.get(m.id); if (!x) { if (orb.busy) early.set(m.id, [...(early.get(m.id) || []), m]); return; }
    const who = (m.agent || "jarvis").toLowerCase(); orb.color = C[who] || C.jarvis; $("mb-who").textContent = who === "widow" ? "BLACK WIDOW" : who.toUpperCase(); $("mb-who").style.color = orb.color;
    const text = m.reply || (m.stage === "delta" ? m.text : "");
    if (m.stage === "progress" && m.detail) say(m.detail);
    if (text) { if (!x.el) x.el = bubble($("mb-who").textContent, ""); x.el.style.setProperty("--c", orb.color); x.el.children[1].textContent = text; x.el.scrollIntoView({ block: "nearest" }); }
    if (["done", "failed", "error", "cancelled"].includes(m.stage)) { orb.busy = false; say(""); if (m.stage !== "done" && !text) bubble("BUCS", m.error || "Stopped."); if (m.stage === "done") speak(m.reply); setTimeout(() => mine.delete(m.id), 1500); setTimeout(needs, 300); }
  }
  $("mb-form").addEventListener("submit", e => { e.preventDefault(); const i = $("ask-input"), t = i.value; i.value = ""; send(t); });
  $("mb-quick").innerHTML = ["What's on today?", "Any threats?", "How is my PC?", "Weather tomorrow", "Top headlines", "What needs my decision?"].map(q => `<button type="button">${q}</button>`).join("");
  $("mb-quick").addEventListener("click", e => { const b = e.target.closest("button"); if (b) send(b.textContent); });

  // hold the orb: 16 kHz sound goes to the PC, where Whisper writes it down (/api/dictate); it is not stored
  let rec = null;
  async function hear() {
    if (rec) return;
    if (!window.isSecureContext || !navigator.mediaDevices) { window.orderNote("MICROPHONE", "A phone only opens its microphone on an https address. Use the Tailscale address, or your keyboard's own microphone."); return; }
    const me2 = rec = { parts: [], n: 0, stop: false }; speechSynthesis && speechSynthesis.cancel();
    try { me2.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } }); }
    catch (e) { rec = null; window.orderNote("MICROPHONE", "The phone did not allow the microphone."); return; }
    if (me2.stop) { me2.stream.getTracks().forEach(t => t.stop()); rec = null; say("Hold the orb while you speak."); return; }
    const ac = me2.ac = new AudioContext(), src = ac.createMediaStreamSource(me2.stream), p = ac.createScriptProcessor(4096, 1, 1);
    p.onaudioprocess = ev => { const x = ev.inputBuffer.getChannelData(0); let s = 0; for (const v of x) s += v * v; orb.level = Math.min(1, Math.sqrt(s / x.length) * 8); if (me2.n < ac.sampleRate * 60) { me2.parts.push(x.slice()); me2.n += x.length; } };
    src.connect(p); p.connect(ac.destination); orb.voice = "listen"; say("Listening…"); navigator.vibrate && navigator.vibrate(12);
  }
  function wav(parts, n, rate) {
    const all = new Float32Array(n); let o = 0; for (const p of parts) { all.set(p, o); o += p.length; }
    const m = Math.floor(n * 16000 / rate), b = new DataView(new ArrayBuffer(44 + m * 2)), w = (i, s) => { for (let k = 0; k < s.length; k++) b.setUint8(i + k, s.charCodeAt(k)); };
    w(0, "RIFF"); b.setUint32(4, 36 + m * 2, true); w(8, "WAVEfmt "); b.setUint32(16, 16, true); b.setUint16(20, 1, true); b.setUint16(22, 1, true); b.setUint32(24, 16000, true); b.setUint32(28, 32000, true); b.setUint16(32, 2, true); b.setUint16(34, 16, true); w(36, "data"); b.setUint32(40, m * 2, true);
    for (let i = 0; i < m; i++) { const a = Math.floor(i * rate / 16000), z = Math.max(a + 1, Math.floor((i + 1) * rate / 16000)); let s = 0, k = 0; for (let j = a; j < z && j < n; j++) { s += all[j]; k++; } b.setInt16(44 + i * 2, Math.max(-1, Math.min(1, s / (k || 1))) * 32767, true); }
    return b.buffer;
  }
  async function heard() {
    const r = rec; if (!r) return; r.stop = true; if (!r.ac) return;
    rec = null; const rate = r.ac.sampleRate; r.stream.getTracks().forEach(t => t.stop()); r.ac.close(); orb.voice = ""; orb.level = 0;
    if (r.n < rate * .35) { say("Hold the orb while you speak."); return; }
    say("Understanding…"); orb.busy = true;
    let d; try { const x = await fetch("/api/dictate?lang=auto", { method: "POST", headers: { "content-type": "audio/wav" }, body: wav(r.parts, r.n, rate) }); d = await x.json(); } catch (e) { d = { ok: false, error: "Your PC does not answer." }; }
    orb.busy = false;
    if (!d.ok) { say(""); window.orderNote("VOICE", d.error || "did not work"); } else if (!d.text) say("I heard nothing. Try again."); else send(d.text, true);
  }
  const O = $("mb-orb"); O.addEventListener("pointerdown", e => { e.preventDefault(); O.setPointerCapture(e.pointerId); hear(); }); for (const t of ["pointerup", "pointercancel"]) O.addEventListener(t, heard); O.addEventListener("contextmenu", e => e.preventDefault());
  $("mb-stop").addEventListener("click", async () => { window.speechSynthesis && speechSynthesis.cancel(); const r = await window.bucsOrder("/api/connection/stop"); window.orderNote("STOP", !r.ok ? "NOT stopped: " + r.error : r.stopped.length ? "Stopped: " + r.stopped.join(", ") : "Nothing was running."); power(); });

  // ── what waits for a yes (only with FULL CONTROL) ──
  async function needs() {
    const d = me.hands ? await read("/api/connection") : null; if (need && d && d.waiting && d.waiting.id === need.id && d.waiting.text === need.text && $("mb-answer")) return; need = d && d.waiting; orb.ask = !!need; $("mb-dot").hidden = !need;
    const b = $("mb-need"); b.hidden = !need; if (!need) return;
    b.innerHTML = `<b>NEEDS YOUR YES</b>${esc(need.text)}${need.kind === "question" ? `<div class="mb-row"><input id="mb-answer" maxlength="400" placeholder="Your answer" aria-label="Your answer"></div>` : ""}<div class="mb-row"><button type="button" data-y="1">${need.kind === "question" ? "SEND ANSWER" : need.kind === "countdown" ? "NOW" : "YES, DO IT"}</button><button type="button" class="no" data-y="0">NO</button></div>`;
  }
  $("mb-need").addEventListener("click", async e => { const b = e.target.closest("[data-y]"); if (!b || !need) return; for (const x of $("mb-need").querySelectorAll("button")) x.disabled = true; const words = $("mb-answer") && b.dataset.y === "1" ? $("mb-answer").value.trim() : ""; const r = await window.bucsOrder("/api/sidekick/decide", { id: need.id, yes: b.dataset.y === "1", text: words }); if (!r.ok) window.orderNote("NOT DONE", r.error || "it was not waiting any more"); needs(); });

  // ── live ──
  async function live() {
    const [s, w, a, t] = await Promise.all(["/api/status", "/api/weather", "/api/agenda", "/api/threats"].map(read)), M = (s && s.metrics) || {}, i = (a && a.intel) || {}, c = [];
    const card = (go, k, big, ...p) => c.push(`<a class="mb-c" href="/?go=${go}"><small>${k}</small><b>${esc(big)}</b>${p.filter(Boolean).map(x => `<p>${esc(x)}</p>`).join("")}</a>`);
    if (w && w.temp_c != null) card("weather", "WEATHER", `${Math.round(w.temp_c)}°`, w.label, `rain ${w.rain_pct ?? "–"}% · ${w.city || ""}`); else card("weather", "WEATHER", "–", "The source is silent.");
    card("system", "YOUR PC", M.cpu != null || M.cpu_percent != null ? `${Math.round(M.cpu ?? M.cpu_percent)}%` : "–", "processor", M.mem != null || M.memory_percent != null ? `memory ${Math.round(M.mem ?? M.memory_percent)}%` : "");
    card("threats", "THREATS", t ? `${t.risk_score}` : "–", t ? `risk of 100 · ${t.level}` : "The source is silent.", t && t.events && t.events[0] ? t.events[0].title : "");
    card("agenda", "TODAY", a ? String(a.events_today ?? "–") : "–", "events", i.next_title ? `next: ${i.next_title} in ${i.next_in_min} min` : a ? "nothing next" : "");
    $("mb-cards").innerHTML = c.join("");
  }

  // ── power over the PC ──
  async function power() {
    me = await read("/api/mobile") || me; const p = $("mb-power"), cu = await read("/api/computeruse"), T = cu && cu.task, on = cu && !["idle", "off"].includes(cu.status);
    p.innerHTML = `<div class="mb-c wide"><small>THIS PHONE</small><b>${me.hands ? "FULL CONTROL" : me.phone ? "SEES AND ASKS" : "SIGNED IN"}</b><p>${me.hands ? "Your orders work on the PC, and you can answer its questions here." : me.phone && me.phone.control ? "Approved for full control, but this connection is not encrypted. Open the https address." : "It can see everything, ask every agent and stop everything. Orders to the PC itself need your approval at the PC."}</p>
      ${me.hands || me.host ? "" : ask ? `<p>Now press ALLOW on the PC, in MOBILE COMMAND. The number there must be</p><b>${esc(ask.code)}</b>` : `<div class="mb-row"><button type="button" data-p="ask">ASK FOR MORE POWER</button></div>`}</div>
      <div class="mb-c wide" style="margin-top:.6rem"><small>COMPUTER USE</small><b>${esc((cu ? cu.status : "–").toUpperCase())}</b><p>${esc(T ? T.task : "Nothing is running.")}</p>${T && T.steps && T.steps.length ? `<p>step ${T.step} of ${T.max_steps}</p>` : ""}
      ${on ? `<div class="mb-row"><button type="button" class="no" data-p="stop">■ STOP IT</button></div>` : me.hands ? `<div class="mb-row"><button type="button" data-p="task">GIVE THE PC A TASK</button></div>` : ""}</div>
      ${/Android/.test(navigator.userAgent) ? `<div class="mb-c wide" style="margin-top:.6rem"><small>THE ANDROID APP</small><b>BUCS AS A REAL APP</b><p>Faster, with its own voice, a widget, alerts and approvals while it is closed. After the download open the file and allow this browser to install it.</p><div class="mb-row"><a class="mb-a" href="https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/releases/bucs-android.apk">DOWNLOAD THE APP</a><a class="mb-a" href="bucs://connect?url=${encodeURIComponent(location.origin)}">I HAVE IT: CONNECT IT</a></div></div>` : ""}
      <div class="mb-row"><button type="button" data-p="install">PUT BUCS ON THE HOME SCREEN</button></div>`;
  }
  $("mb-power").addEventListener("click", async e => {
    const b = e.target.closest("[data-p]"); if (!b) return; const a = b.dataset.p;
    if (a === "stop") { const r = await window.bucsOrder("/api/computeruse/control", { action: "stop", reason: "stopped from the phone" }); if (r.ok === false) window.orderNote("NOT STOPPED", r.error || ""); power(); }
    if (a === "task") { show("talk"); $("ask-input").value = "use my computer to "; $("ask-input").focus(); }
    if (a === "ask") { const n = /iPhone|iPad|Android/.exec(navigator.userAgent), r = await window.bucsOrder("/api/mobile/ask", { name: (n ? n[0] : "phone") + " " + new Date().toLocaleDateString("en-GB", { day: "numeric", month: "short" }) }); if (!r.ok) { window.orderNote("NOT ASKED", r.error); return; } ask = r; power(); claim(); }
    if (a === "install") { if (inst) { inst.prompt(); inst = null; } else window.orderNote("HOME SCREEN", matchMedia("(display-mode: standalone)").matches ? "It is already open as an app." : /iPhone|iPad/.test(navigator.userAgent) ? "In Safari: the Share button, then Add to Home Screen." : "In the browser's menu: Add to Home screen, or Install app. It needs the https address."); }
  });
  async function claim() {
    while (ask) { await new Promise(r => setTimeout(r, 1500)); if (!ask) return; const r = await window.bucsOrder("/api/mobile/claim", { id: ask.id, key: ask.key }); if (r.waiting) continue; ask = null; window.orderNote(r.ok ? "DONE" : "NO", r.ok ? (r.control ? "This phone may now control your PC." : "This phone is remembered.") : r.error); await power(); needs(); }
  }
  let inst = null; addEventListener("beforeinstallprompt", e => { e.preventDefault(); inst = e; });

  // ── every section: the same dashboard, opened at that place ──
  const ALL = [["core", "Homosapien × Super Intelligence"], ["swarm", "Mission Swarm"], ["models", "Model Library"], ["roster", "Agent Army"], ["agenda", "Agenda"], ["weather", "Weather"], ["news", "World Feed"], ["threats", "Threats"], ["globalmap", "Global Activity Map"], ["india", "India"], ["telangana", "Telangana"], ["radar", "Radar"], ["travel", "Travel"], ["brief", "Brief"], ["horizon", "Horizon"], ["computeruse", "Computer Use"], ["hyperdrive", "Hyperdrive"], ["forge", "Agent Forge"], ["arena", "Model Arena"], ["mind", "Mind"], ["frontier", "Frontier"], ["agentos", "AI Core"], ["brain", "Local AI"], ["openintel", "Open Intelligence"], ["osint", "OSINT"], ["secagent", "Security Agent"], ["incidents", "Incidents"], ["timemachine", "Time Machine"], ["devices", "Devices"], ["mesh", "Device Mesh"], ["fleet", "Fleet"], ["screens", "Screens"], ["audio", "Audio"], ["camera", "Camera"], ["connections", "Connections"], ["watch", "Watchtower"], ["scout", "Signal Scout"], ["skills", "Skill Deck"], ["system", "System"], ["hardware", "Hardware"], ["decisions", "Decisions"], ["missions", "Missions"], ["productivity", "Focus"], ["insights", "Insights"], ["evolution", "Evolution"], ["selfheal", "Self-healing"], ["enterprise", "Enterprise"], ["licence", "Licence"]];
  const grid = q => { $("mb-grid").innerHTML = `<a href="/">FULL DASHBOARD</a>` + ALL.filter(x => x[1].toLowerCase().includes(q)).map(x => `<a href="/?go=${x[0]}">${esc(x[1])}</a>`).join(""); };
  grid(""); $("mb-find").addEventListener("input", e => grid(e.target.value.trim().toLowerCase()));

  // ── the live line ──
  const on = v => { $("mb-link").dataset.on = v ? 1 : 0; $("mb-link").textContent = v ? "LIVE" : "NOT CONNECTED"; };
  function link() {
    ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
    ws.onopen = () => { on(true); dispatchEvent(new Event("bucs-reboot")); needs(); };
    ws.onmessage = e => {
      let m; try { m = JSON.parse(e.data); } catch (x) { return; } seen = Date.now();
      dispatchEvent(new CustomEvent("bucs-msg", { detail: m }));
      if (m.type === "cmd") onCmd(m);
      if (["talk", "computeruse", "hyperdrive", "mobile", "agentos"].includes(m.type)) { clearTimeout(needs.t); needs.t = setTimeout(() => { needs(); if (tab === "power") power(); }, 250); }
      if (m.type === "dash-cmd" && mine.size && ALL.some(x => x[0] === m.target)) { const x = [...mine.values()].pop(); if (Date.now() - x.t < 4000 && !x.go) { x.go = 1; const b = bubble("", ""); b.innerHTML = `<a class="mb-go" href="/?go=${esc(m.target)}">OPEN IT ON THIS PHONE</a>`; } }
    };
    ws.onclose = () => { on(false); setTimeout(link, 2500); };
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) { if (ws && ws.readyState > 1) return; if (Date.now() - seen > 45000 && ws) ws.close(); if (tab === "live") live(); } });
  setInterval(() => { if (!document.hidden && tab === "live") live(); }, 20000);
  read("/api/mobile").then(d => { me = d || {}; needs(); }); link();
  if ("serviceWorker" in navigator && window.isSecureContext) navigator.serviceWorker.register("/sw.js").catch(() => {});
})();
