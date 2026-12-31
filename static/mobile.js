/* v10.3 · MOBILE COMMAND (mobile.py): BUCS on the phone, from the phone's own browser. v11: the same five places as the Android app, every section drawn here
   (mobilesections.py says what it consists of), whole answers, the tray, notifications (webpush.py), the devices' buttons.
   Everything shown comes from the PC at that moment. Kept on the phone: a few switches, never an answer. */
(() => {
  "use strict";
  const $ = id => document.getElementById(id), C = window.BucsOrb.AGENTS, UA = navigator.userAgent;
  const APPLE = /iPhone|iPad|iPod/.test(UA) || /Macintosh/.test(UA) && navigator.maxTouchPoints > 1, DROID = /Android/.test(UA), ICON = navigator.standalone === true || matchMedia("(display-mode: standalone)").matches, SAFE = window.isSecureContext;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  // building with text nodes only: what the PC sends can never become a part of the page
  const el = (tag, cls, ...kids) => { const e = document.createElement(tag); if (cls) e.className = cls; for (const k of kids.flat()) if (k != null && k !== false && k !== 0) e.append(k); return e; };      // 0 is what an empty list leaves behind
  const btn = (label, cls, fn) => { const b = el("button", cls, label); b.type = "button"; b.addEventListener("click", () => fn(b)); return b; };
  const row = (...k) => el("div", "mb-row", ...k), card = (title, ...k) => el("article", "mb-c wide", title && el("small", "", title), ...k), p = (t, c = "") => el("p", c, t);
  const pref = { get(k, or) { try { const v = localStorage.getItem("bucs-" + k); return v == null ? or : v === "1"; } catch (e) { return or; } }, set(k, v) { try { localStorage.setItem("bucs-" + k, v ? "1" : "0"); } catch (e) { /* a private window forgets */ } } };
  const orb = { color: C.jarvis, voice: "", busy: false, ask: false, level: 0 }, name = k => k === "widow" ? "BLACK WIDOW" : String(k || "jarvis").toUpperCase();
  let me = {}, need = null, tab = "talk", key = "", agent = "", again = null;
  window.BucsOrb.mount($("mb-cv"), orb);

  // ── asking the PC. The three helpers in window are what the dashboard's own scripts use (app.js) ──
  const NOPC = "Your PC does not answer. Is it on, does BUCS run, and is Tailscale on here?";
  const note = window.orderNote = (title, why) => { const n = $("order-note"); n.replaceChildren(title ? el("b", "", title) : "", why || ""); n.hidden = false; clearTimeout(note.t); note.t = setTimeout(() => { n.hidden = true; }, 6500); };
  const out = () => { location.href = me.phone || ICON ? "/pair" : "/login?next=/m"; return { ok: false, error: "sign in again" }; };
  window.bucsOrder = async (url, body, method = "POST") => {
    try {
      const r = await fetch(url, { method, headers: { "content-type": "application/json" }, body: JSON.stringify(body || {}) });
      if (r.status === 401) return out();
      let d = null; try { d = await r.json(); } catch (e) { /* no answer in words */ }
      return r.ok ? d || { ok: true } : { ...d, ok: false, error: (d && (d.error || (typeof d.detail === "string" && d.detail))) || "Your PC could not do it." };
    } catch (e) { return { ok: false, error: NOPC }; }
  };
  const order = window.bucsOrder;
  const read = async u => { try { const r = await fetch(u); if (r.status === 401) { out(); return null; } return r.ok ? await r.json() : null; } catch (e) { return null; } };
  const answer = async u => { try { const r = await fetch(u); if (r.status === 401) return out(); const d = await r.json(); return r.ok ? d : { ...d, ok: false }; } catch (e) { return { ok: false, error: NOPC }; } };

  // ── a question of this page itself: a sheet from below ──
  const sheet = o => new Promise(done => {
    const d = $("mb-sheet"), i = $("sh-in"); let said = null; $("sh-title").textContent = o.title; $("sh-text").textContent = o.text || ""; $("sh-text").hidden = !o.text; i.hidden = !o.input; i.value = ""; i.placeholder = o.hint || "";
    const end = v => { said = v; d.close(); };
    $("sh-list").replaceChildren(...(o.list || []).map(x => btn(x, "", () => end(x))));
    $("sh-do").replaceChildren(btn(o.no || "CANCEL", "no", () => end(null)), o.yes ? btn(o.yes, "", () => { if (o.input) { if (i.value.trim()) end(i.value.trim()); else i.focus(); } else end(true); }) : "");
    d.onclose = () => done(said); d.onclick = e => { if (e.target === d) end(null); }; d.showModal(); if (o.input) i.focus();
  });

  // ── places ──
  const TABS = ["talk", "sections", "army", "phone", "link"];
  function show(t, k = "", remember = true) {
    const same = t === tab && k === key; tab = t; key = k; again = null;
    for (const b of $("mb-nav").children) b.setAttribute("aria-current", String(b.dataset.tab === t)); for (const x of TABS) $("tab-" + x).classList.toggle("on", x === t);
    document.body.dataset.tab = t; $("mb-list").hidden = !!k; $("mb-one").hidden = !k;
    if (remember && !same) history[k ? "pushState" : "replaceState"]({ t, k }, "", "/m"); if (!same) scrollTo(0, 0);
    if (t === "sections") k ? one(k) : (again = now)(); if (t === "army") (again = army)(); if (t === "phone") (again = phone)(); if (t === "link") (again = link)();
  }
  addEventListener("popstate", e => { const s = e.state || { t: "talk", k: "" }; show(s.t, s.k, false); });
  window.goSee = e => { if (e.id === "ask-input") show("talk"); else e.scrollIntoView({ block: "center" }); };
  $("mb-nav").addEventListener("click", e => { const b = e.target.closest("button"); if (b) show(b.dataset.tab); });

  // ── talk ──
  const say = t => { $("mb-say").textContent = t; }, REST = "Hold the orb and speak, or write below.";
  function colour(k) { k = (k || "jarvis").toLowerCase(); orb.color = C[k] || C.jarvis; $("mb-who").textContent = name(k); $("mb-who").style.color = orb.color; }
  function talkTo(k) { agent = k === "jarvis" ? "" : k; colour(k); const b = $("mb-to"); b.hidden = !agent; b.textContent = "TO " + name(k) + " ✕"; b.style.setProperty("--c", orb.color); }
  $("mb-to").addEventListener("click", () => talkTo("jarvis"));
  const low = () => document.documentElement.scrollHeight - innerHeight - scrollY < 160;
  function bubble(to, who, text, cls = "") {
    const d = el("div", "mb-m " + cls, who && el("small", "", who), el("span", "", text)), end = low(); to.append(d); while (to.children.length > 60) to.firstChild.remove();
    if (to !== $("mb-chat") || end || cls === "me") d.scrollIntoView({ block: "nearest" }); return d;
  }
  const open = new Map(), early = new Map(); let posting = 0;                    // orders on their way, and messages that overtook the order's own reply
  const rest = () => { if (!posting) early.clear(); orb.busy = posting > 0 || open.size > 0 || !!rec; };
  async function send(text, o = {}) {
    text = String(text || "").trim(); if (!text) return; const to = o.to || $("mb-chat"); if (!o.to) show("talk"); if (o.voice || pref.get("loud", false)) unlock();
    bubble(to, "", text, "me"); say("…"); posting++; orb.busy = true;
    const r = await order("/api/command", { text, source: "ui", speak: false, ...(o.agent || agent ? { agent: o.agent || agent } : {}) }); posting--;
    if (!r.ok) { rest(); say(""); bubble(to, "BUCS", r.error || "That did not work.", "warn"); return; }
    open.set(r.id, { to, el: null, last: 0, buf: "", loud: o.voice || pref.get("loud", false), t: Date.now(), stops }); for (const m of early.get(r.id) || []) heard(m); rest();
  }
  /** One message about an order. Pieces of the answer are joined; a new line repeats old messages, so a piece that is not newer is dropped. */
  function heard(m) {
    const x = open.get(m.id); if (!x) { if (posting) { early.set(m.id, [...(early.get(m.id) || []), m]); if (early.size > 40) early.clear(); } return; }
    colour(m.agent); let text = "";
    if (m.stage === "progress" && m.detail) say(m.detail);
    if (m.stage === "delta") { const ms = +m.t_ms || 0; if (ms <= x.last) return; x.last = ms; x.buf += m.text || ""; text = x.buf.trim(); }
    else if (m.reply) { text = String(m.reply).trim(); const all = x.buf.trim(); if (all.length > text.length && all.startsWith(text)) text = all; }      // the last message carries 600 letters at most
    if (text) grow(x, text);
    if (!["done", "failed", "error", "cancelled"].includes(m.stage)) return;
    open.delete(m.id); rest(); say(open.size ? "…" : REST);
    if (m.stage !== "done" && !text) bubble(x.to, "BUCS", m.error || "Stopped.", "warn");
    if (m.stage === "done" && String(m.reply || "").length >= 600) whole(m.id, x, text); else if (m.stage === "done") aloud(x, text);
    setTimeout(needs, 300);
  }
  function grow(x, text) { const end = low(); if (!x.el || !x.el.isConnected) { if (!x.to.isConnected) x.to = $("mb-chat"); x.el = bubble(x.to, $("mb-who").textContent, ""); x.el.style.setProperty("--c", orb.color); } if (x.el.lastChild.textContent !== text) { x.el.lastChild.textContent = text; if (end) x.el.scrollIntoView({ block: "nearest" }); } }
  async function whole(id, x, had) { const d = await read("/api/mobile/reply/" + encodeURIComponent(id)), all = d && d.ok ? String(d.reply || "").trim() : "", text = all.length >= 590 ? all : had + "\n(shortened)"; grow(x, text); aloud(x, text); }
  /** After a pause: what became of the orders that were still open? */
  async function missed() {
    if (!open.size) return; const ids = new Set(open.keys()), d = await read("/api/engine"); if (!d) return;
    for (const c of [...(d.recent || []), ...(d.active || [])]) if (ids.delete(c.id) && ["done", "failed", "error", "cancelled"].includes(c.stage)) heard(c);
    for (const id of ids) { const x = open.get(id); if (!x) continue; const r = await read("/api/mobile/reply/" + encodeURIComponent(id)); if (r && r.ok) { if (["done", "failed", "error", "cancelled"].includes(r.stage)) heard({ id, stage: r.stage, reply: r.reply, agent: r.agent, error: r.error }); } else { open.delete(id); bubble(x.to, "BUCS", "The answer is no longer kept. Please ask again.", "warn"); } } rest();
  }
  $("mb-form").addEventListener("submit", e => { e.preventDefault(); const i = $("ask-input"), t = i.value; i.value = ""; send(t); });
  $("mb-quick").append(...["What's on today?", "Any threats?", "How is my PC?", "Weather tomorrow", "Top headlines", "What needs my decision?"].map(q => btn(q, "", () => send(q))));

  // ── its voice. iOS speaks only after a first word inside a touch, and stops in the middle of a long one, so it is said in pieces ──
  const synth = window.speechSynthesis; let unlocked = false, stops = 0;
  function unlock() { if (unlocked || !synth) return; unlocked = true; const u = new SpeechSynthesisUtterance(" "); u.volume = 0; synth.speak(u); }
  addEventListener("pointerup", () => { if (pref.get("loud", false)) unlock(); }, { passive: true });
  function aloud(x, text) {
    if (!x.loud || x.stops !== stops || !synth || !text || document.hidden) return; synth.cancel(); const parts = text.replace(/\[S\d+\]|[*_`#]+/g, "").match(/[^.!?।\n]+[.!?।\n]*/g) || []; let line = "", all = [];
    for (const s of parts) { if ((line + s).length > 180 && line) { all.push(line); line = ""; } line += s; } if (line.trim()) all.push(line);
    all.forEach((s, i) => { const u = new SpeechSynthesisUtterance(s.trim()); u.lang = /[\u0900-\u097f]/.test(s) ? "hi-IN" : /[\u0c00-\u0c7f]/.test(s) ? "te-IN" : "en-IN"; if (!i) u.onstart = () => { orb.voice = "speak"; }; if (i === all.length - 1) u.onend = () => { orb.voice = ""; }; u.onerror = () => { orb.voice = ""; }; synth.speak(u); });
  }

  // ── its ears: 16 kHz sound goes to the PC, where Whisper writes it down (/api/dictate); it is not stored ──
  let rec = null;
  async function hear() {
    if (!SAFE || !navigator.mediaDevices) { note("MICROPHONE", "A phone opens its microphone only on an https address. Use the Tailscale address, or the microphone of your keyboard."); return; }
    const r = rec = { parts: [], n: 0, t: performance.now(), hold: true, end: false }; synth && synth.cancel(); unlock();
    const ac = r.ac = new (window.AudioContext || window.webkitAudioContext)(); ac.resume && ac.resume();                          // inside the touch, or iOS leaves it asleep
    try { r.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } }); }
    catch (e) { if (rec === r) rec = null; ac.close(); note("MICROPHONE", e && e.name === "NotAllowedError" ? "This phone did not allow the microphone. " + (APPLE ? "Settings, Apps, Safari, Microphone." : "Allow it in the browser's settings for this page.") : "The microphone could not be opened."); return; }
    if (r.end) { r.stream.getTracks().forEach(t => t.stop()); ac.close(); if (rec === r) rec = null; say("Now hold the orb and speak."); return; }
    const src = ac.createMediaStreamSource(r.stream), n = ac.createScriptProcessor(4096, 1, 1);
    n.onaudioprocess = ev => { const x = ev.inputBuffer.getChannelData(0); let s = 0; for (const v of x) s += v * v; orb.level = Math.min(1, Math.sqrt(s / x.length) * 8); if (r.n < ac.sampleRate * 60) { r.parts.push(x.slice()); r.n += x.length; } else if (rec === r) done(); };
    src.connect(n); n.connect(ac.destination); orb.voice = "listen"; say(r.hold ? "Listening…" : "Listening… tap when you are done."); navigator.vibrate && navigator.vibrate(12);
  }
  function wav(parts, n, rate) {
    const all = new Float32Array(n); let o = 0; for (const x of parts) { all.set(x, o); o += x.length; }
    const m = Math.floor(n * 16000 / rate), b = new DataView(new ArrayBuffer(44 + m * 2)), w = (i, s) => { for (let k = 0; k < s.length; k++) b.setUint8(i + k, s.charCodeAt(k)); };
    w(0, "RIFF"); b.setUint32(4, 36 + m * 2, true); w(8, "WAVEfmt "); b.setUint32(16, 16, true); b.setUint16(20, 1, true); b.setUint16(22, 1, true); b.setUint32(24, 16000, true); b.setUint32(28, 32000, true); b.setUint16(32, 2, true); b.setUint16(34, 16, true); w(36, "data"); b.setUint32(40, m * 2, true);
    for (let i = 0; i < m; i++) { const a = Math.floor(i * rate / 16000), z = Math.max(a + 1, Math.floor((i + 1) * rate / 16000)); let s = 0, k = 0; for (let j = a; j < z && j < n; j++) { s += all[j]; k++; } b.setInt16(44 + i * 2, Math.max(-1, Math.min(1, s / (k || 1))) * 32767, true); }
    return b.buffer;
  }
  async function done() {
    const r = rec; if (!r) return; r.end = true; if (!r.stream) return; rec = null; const rate = r.ac.sampleRate; r.stream.getTracks().forEach(t => t.stop()); r.ac.close(); orb.voice = ""; orb.level = 0;
    if (r.n < rate * .35) { say(REST); return; } say("Understanding…"); orb.busy = true; let d;
    try { const x = await fetch("/api/dictate?lang=auto", { method: "POST", headers: { "content-type": "audio/wav" }, body: wav(r.parts, r.n, rate) }); d = await x.json(); } catch (e) { d = { ok: false, error: NOPC }; }
    rest(); if (!d.ok) { say(REST); note("VOICE", d.error || "That did not work."); } else if (!d.text) say("I heard nothing. Try again."); else send(d.text, { voice: true });
  }
  // hold it, or tap once and tap again: not every hand can hold, and VoiceOver only taps
  const O = $("mb-orb"); let fresh = false;
  O.addEventListener("pointerdown", e => { e.preventDefault(); try { O.setPointerCapture(e.pointerId); } catch (x) { /* a made-up pointer */ } fresh = !rec; if (fresh) hear(); });
  O.addEventListener("pointerup", () => { if (!rec) return; if (fresh && performance.now() - rec.t < 350) { rec.hold = false; if (rec.stream) say("Listening… tap when you are done."); } else done(); });
  O.addEventListener("pointercancel", () => done()); O.addEventListener("contextmenu", e => e.preventDefault()); O.addEventListener("click", e => { if (e.detail === 0) rec ? done() : hear(); });
  $("mb-stop").addEventListener("click", async () => {
    stops++; synth && synth.cancel(); orb.voice = ""; if (rec) { const r = rec; rec = null; r.end = true; r.stream && r.stream.getTracks().forEach(t => t.stop()); r.ac.close(); say(REST); } bell(0);
    const r = await order("/api/connection/stop"); note("STOP", !r.ok ? "NOT stopped. " + r.error : (r.stopped || []).length ? "Stopped: " + r.stopped.join(", ") : "Nothing was running."); rest(); if (again) again();
  });

  // ── what waits for a yes: only with FULL CONTROL, and not in the first moment, so that a finger on its way elsewhere presses nothing ──
  async function needs() {
    const d = me.hands ? await read("/api/connection") : null, w = d && d.waiting; if (me.hands && !d) return;
    if (need && w && w.id === need.id && w.text === need.text) return; need = w || null; orb.ask = !!need; $("mb-dot").hidden = !need; badge(need ? 1 : 0); const b = $("mb-need"); b.hidden = !need; b.replaceChildren(); if (!need) return;
    const mine = need, q = need.kind === "question", i = q ? el("input") : null, at = performance.now(); if (i) { i.maxLength = 400; i.placeholder = "Your answer"; i.setAttribute("aria-label", "Your answer"); }
    const decide = async yes => { if (performance.now() - at < 600 || yes && q && !i.value.trim()) return; for (const x of b.querySelectorAll("button")) x.disabled = true; const r = await order("/api/sidekick/decide", { id: mine.id, yes, text: yes && q ? i.value.trim() : "" }); if (!r.ok) note("NOT DONE", r.error || "It was not waiting any more."); need = null; needs(); };
    b.append(el("b", "", q ? "BUCS ASKS YOU" : need.kind === "countdown" ? "STARTS BY ITSELF" : "NEEDS YOUR YES"), p(need.text), i || "", row(btn("NO", "no", () => decide(false)), btn(q ? "SEND ANSWER" : need.kind === "countdown" ? "NOW" : "YES, DO IT", "yes", () => decide(true))));
  }
  const badge = n => { try { n ? navigator.setAppBadge && navigator.setAppBadge(n).catch(() => {}) : navigator.clearAppBadge && navigator.clearAppBadge().catch(() => {}); } catch (e) { /* no number on this icon */ } };

  // ── the building blocks of a section (mobilesections.py): figures, bars, rows, map, text, agents. An unknown one is left out ──
  const tone = t => ["bad", "warn", "good"].includes(t) ? t : "", many = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
  const ring = (v, text) => { const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"); s.setAttribute("viewBox", "0 0 64 56"); s.setAttribute("aria-hidden", "true"); for (const [c, x] of [["", 100], ["on", Math.min(100, Math.max(0, v))]]) { const a = document.createElementNS(s.namespaceURI, "path"); a.setAttribute("d", "M12.900 49.100A27 27 0 1 1 51.100 49.100"); a.setAttribute("pathLength", "100"); a.setAttribute("stroke-dasharray", `${x} 200`); if (c) a.setAttribute("class", c); s.append(a); } return el("div", "bl-ring", s, el("b", "", text)); };
  const DRAW = {
    figures: b => el("div", "bl-figs", b.items.map(f => el("div", "bl-fig", typeof f.pct === "number" ? ring(f.pct, String(f.v)) : el("b", String(f.v).length > 16 ? "s" : String(f.v).length > 9 ? "m" : "", String(f.v)), el("span", "", String(f.k))))),
    bars: b => el("div", "bl-box", b.items.map(f => { const i = el("i"), u = el("u"); u.style.width = Math.min(100, Math.max(0, 100 * (+f.of || 0))) + "%"; i.append(u); return el("div", "bl-bar", el("span", "", String(f.k)), el("b", "", String(f.v)), i); })),
    text: b => el("div", "bl-box bl-text", String(b.text || "")),
    rows: b => el("div", "bl-box", b.items.map(f => {
      const link = /^https:\/\//.test(f.url || ""), t = el(link ? "a" : "div", "bl-row " + tone(f.tone), el("div", "", el("strong", "", String(f.title || "")), f.sub && el("span", "", String(f.sub)), link && el("em", "", "OPEN THE SOURCE")), f.tag && el("b", "", String(f.tag))); if (link) { t.href = f.url; t.target = "_blank"; t.rel = "noopener noreferrer"; }
      return [t, (f.do || []).length && row((f.do || []).slice(0, 3).filter(Array.isArray).map(([label, word, arg]) => btn(String(label), /^(?:stop|no|drop)$/.test(word) ? "no" : "", x => act(word, String(arg), x))))];
    }).flat(), b.n > b.items.length && p(`and ${b.n - b.items.length} more in the full section`, "mb-dim")),
    agents: b => el("div", "bl-army", b.items.map(f => { const busy = f.status && f.status !== "idle", x = btn("", "bl-agent" + (busy ? " busy" : ""), () => { talkTo(f.key); show("talk"); $("ask-input").focus(); }); x.style.setProperty("--c", C[f.key] || C.jarvis); x.setAttribute("aria-label", "Talk to " + f.name); x.append(el("strong", "", f.name), el("span", "", f.role || ""), el("em", "", busy ? f.task || f.status : "ready")); return x; })),
    map: (b, old) => map(b.items, old),
  };
  function draw(to, blocks) {
    const old = to.querySelector(".bl-map"), view = old && old.view && old.view(); to.replaceChildren();
    for (const b of blocks || []) { if (!b || !DRAW[b.t] || b.t !== "text" && !Array.isArray(b.items)) continue; if (b.title) to.append(el("h2", "", String(b.title))); to.append(DRAW[b.t](b, view)); }
  }

  // ── a world map of its own: land from Natural Earth (public domain, the dashboard's file), points on it. No map service is asked ──
  let land = null, landing = null;
  const loadLand = () => landing = landing || fetch("/static/vendor/land-110m.json").then(r => r.json()).then(t => {
    const { scale: [sx, sy], translate: [tx, ty] } = t.transform, arcs = t.arcs.map(a => { let x = 0, y = 0; return a.map(q => [(x += q[0]) * sx + tx, (y += q[1]) * sy + ty]); }), out = new Path2D();
    const poly = r => { const one = new Path2D(); let turn = 0, was = 0, over = false, first = true; for (const k of r) { const a = k < 0 ? [...arcs[~k]].reverse() : arcs[k]; for (const [x, y] of first ? a : a.slice(1)) { if (!first && y > -60 && Math.abs(x - was) > 180) { turn += x < was ? 360 : -360; over = true; } was = x; first ? one.moveTo(x, -y) : one.lineTo(x + turn, -y); first = false; } } one.closePath(); out.addPath(one); if (over) for (const s of [360, -360]) out.addPath(one, new DOMMatrix([1, 0, 0, 1, s, 0])); };      // Russia and Fiji cross the date line
    for (const g of t.objects.land.geometries || [t.objects.land]) for (const a of g.type === "MultiPolygon" ? g.arcs.flat() : g.arcs) poly(a); land = out;
  }).catch(() => { landing = null; });
  function map(items, old) {
    const cv = el("canvas"), text = p("Two fingers or + and − zoom. Tap a point to read it.", "mb-dim"), box = el("div", "bl-map"), COL = { bad: "#ff5566", warn: "#ffb347", good: "#50fa7b" }, fingers = new Map();
    let v = old || null, w = 0, h = 0, fit = 1, sel = -1, moved = 0, two = 0, asked = 0;
    const hold = () => { const a = w / 2 / v.z, b = h / 2 / v.z; v.x = Math.max(-180 + a, Math.min(180 - a, v.x)); v.y = Math.max(Math.min(-88 + b, 0), Math.min(Math.max(84 - b, 0), v.y)); cv.style.touchAction = v.z > fit * 1.02 ? "none" : "pan-y"; paint(); };
    const X = o => w / 2 + (o.lon - v.x) * v.z, Y = o => h / 2 - (o.lat - v.y) * v.z;
    const paint = () => { if (!asked) asked = requestAnimationFrame(() => {
      asked = 0; if (!w) return; const d = Math.min(3, devicePixelRatio || 1), g = cv.getContext("2d"); if (cv.width !== Math.round(w * d)) { cv.width = Math.round(w * d); cv.height = Math.round(h * d); } g.setTransform(d, 0, 0, d, 0, 0); g.clearRect(0, 0, w, h);
      if (land) { g.save(); g.translate(w / 2 - v.x * v.z, h / 2 + v.y * v.z); g.scale(v.z, v.z); g.fillStyle = "#0d3146"; g.strokeStyle = "rgba(0,217,255,.55)"; g.lineWidth = .8 / v.z; g.fill(land, "evenodd"); g.stroke(land); g.restore(); }
      items.forEach((o, i) => { const x = X(o), y = Y(o); if (x < -9 || y < -9 || x > w + 9 || y > h + 9) return; const mine = o.layer === "me", c = mine ? "#ffffff" : COL[o.tone] || "#00d9ff"; g.fillStyle = c; g.globalAlpha = .22; g.beginPath(); g.arc(x, y, i === sel ? 14 : 8, 0, 7); g.fill(); g.globalAlpha = 1; g.beginPath(); g.arc(x, y, i === sel ? 6 : 3.6, 0, 7); g.fill(); if (i === sel) { g.strokeStyle = "#fff"; g.lineWidth = 2; g.stroke(); } });
    }); };
    const zoom = (k, fx = w / 2, fy = h / 2) => { const lon = v.x + (fx - w / 2) / v.z, lat = v.y - (fy - h / 2) / v.z; v.z = Math.max(fit, Math.min(fit * 60, v.z * k)); v.x = lon - (fx - w / 2) / v.z; v.y = lat + (fy - h / 2) / v.z; hold(); };
    const size = () => { const b = cv.getBoundingClientRect(); if (!b.width) return; const was = fit; w = b.width; h = b.height; fit = Math.max(w / 360, h / 172);
      if (!v) { v = { x: 10, y: 15, z: fit }; const la = items.map(i => i.lat), lo = items.map(i => i.lon), [a, z, c, e] = [Math.min(...la), Math.max(...la), Math.min(...lo), Math.max(...lo)]; if (items.length > 1 && z - a < 30 && e - c < 60) v = { x: (c + e) / 2, y: (a + z) / 2, z: Math.max(fit, Math.min(w / Math.max(1, (e - c) * 1.3), h / Math.max(.6, (z - a) * 1.4))) }; }
      else if (v.z <= was * 1.02 || v.z < fit) v.z = fit; hold(); };
    const at = e => { const b = cv.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top]; };
    cv.addEventListener("pointerdown", e => { fingers.set(e.pointerId, at(e)); if (fingers.size === 1) moved = 0; two = 0; });
    cv.addEventListener("pointermove", e => { const f = fingers.get(e.pointerId); if (!f || !v) return; const [x, y] = at(e); if (fingers.size === 1) { moved += Math.hypot(x - f[0], y - f[1]); if (v.z > fit * 1.02) { v.x -= (x - f[0]) / v.z; v.y += (y - f[1]) / v.z; hold(); } } fingers.set(e.pointerId, [x, y]); if (fingers.size === 2) { moved = 99; const [a, b] = [...fingers.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]); if (two) zoom(d / two, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2); two = d; } });
    for (const t of ["pointerup", "pointercancel"]) cv.addEventListener(t, e => { const f = fingers.get(e.pointerId); fingers.delete(e.pointerId); two = 0; if (t !== "pointerup" || !f || moved > 9 || !v) return; let best = 30; sel = -1; items.forEach((o, i) => { const d = Math.hypot(X(o) - f[0], Y(o) - f[1]); if (d < best) { best = d; sel = i; } }); if (sel >= 0) { text.textContent = [items[sel].title, items[sel].sub].filter(Boolean).join("\n"); text.className = "bl-point"; } paint(); });
    cv.setAttribute("role", "img"); cv.setAttribute("aria-label", "Map with " + many(items.length, "place")); const plus = btn("+", "", () => zoom(1.8)), minus = btn("−", "", () => zoom(1 / 1.8)); plus.setAttribute("aria-label", "Zoom in"); minus.setAttribute("aria-label", "Zoom out");
    box.append(el("div", "bl-sea", cv, el("div", "bl-zoom", plus, minus)), text, el("small", "bl-by", "Land: Natural Earth")); box.view = () => v; new ResizeObserver(size).observe(cv); loadLand().then(paint); return box;
  }

  // ── the words of small buttons. The PC names a button and its thing; what a word does is decided here, and an unknown one does nothing ──
  async function act(word, x, b) {
    const then = r => { if (!r.ok) { b.disabled = false; note("NOT DONE", r.error || "That did not work."); } if (again) again(); }, go = async (u, d) => { b.disabled = true; then(await order(u, d)); };
    if (word === "ring" || word === "hush") { b.disabled = true; const r = await order(word === "ring" ? "/api/mobile/ring" : "/api/mobile/ring/stop", { id: x }); if (r.ok && r.say) note("RING", r.say); then(r); }
    else if (word === "send") { const s = await sheet({ title: "SEND A TEXT OR A LINK", text: "It appears there, and nothing opens by itself.", input: true, yes: "SEND IT" }); if (s) { const r = await order("/api/tray", /^https:\/\/\S+$/.test(s) ? { to: x, kind: "page", url: s } : { to: x, kind: "text", text: s }); note(r.ok ? "SENT" : "NOT SENT", r.ok ? "To " + r.to + "." : r.error); } }
    else if (word === "say") send(x, key || tab !== "talk" ? { to: here(b) } : {});
    else if (word === "stop") go("/api/together/tasks/stop", { id: x });
    else if (word === "yes" || word === "no") go("/api/sidekick/decide", { id: x, yes: word === "yes", text: "" });
    else if (word === "answer") { const s = await sheet({ title: "YOUR ANSWER", input: true, yes: "SEND IT" }); if (s) go("/api/sidekick/decide", { id: x, yes: true, text: s }); }
    else if (word === "take") take(x, b);
    else if (word === "open" && /^https:\/\//.test(x)) window.open(x, "_blank", "noopener,noreferrer");
    else if (word === "copy") { try { await navigator.clipboard.writeText(x); note("COPIED", x.slice(0, 80)); } catch (e) { note("NOT COPIED", "The browser did not allow it. Hold the text and copy it by hand."); } }
    else if (word === "go" && /^[a-z_]{2,20}$/.test(x)) { const k = keyOf(x); if (k) show("sections", k); else location.href = "/?go=" + x; }
    else if (word === "drop" && /^[0-9a-f]{16}$/.test(x)) go(`/api/tray/${x}/drop`);
  }
  /** Where the answer to a button appears: below the card that it stands in, or in the open section. */
  const here = b => { if (key) return $("one-out") || $("mb-chat"); const c = b.closest("article, .bl-box") || b.parentElement; let o = c.nextElementSibling; if (!o || !o.classList.contains("mb-chat")) { o = el("div", "mb-chat"); c.after(o); } return o; };

  // ── every section ──
  let ALL = new Map(), groups = [];                                            // the PC's own list, so that no section is ever missing here
  const keyOf = go => ALL.has(go) ? go : ([...ALL.values()].find(x => x.go === go) || {}).key || "";
  const sections = async () => { const d = await read("/api/mobile/sections"); if (!d || !d.groups) return; groups = d.groups; ALL = new Map(d.groups.flatMap(g => g.items.map(x => [x.key, x]))); grid(); };
  function grid() {
    const q = $("mb-find").value.trim().toLowerCase(), out = []; for (const g of groups) { const it = g.items.filter(x => (x.title + " " + x.key).toLowerCase().includes(q)); if (!it.length) continue; out.push(el("h2", "", g.name), el("div", "mb-grid", it.map(x => { const b = btn(x.title, "mb-tile", () => show("sections", x.key)); b.style.setProperty("--c", C[x.agent] || C.jarvis); return b; }))); }
    $("mb-grid").replaceChildren(...(out.length ? out : [p(groups.length ? "No section of that name." : "The list comes from your PC, and it does not answer now.", "mb-dim")]));
  }
  $("mb-find").addEventListener("input", grid);
  async function now() {
    const [s, w, a, t] = await Promise.all(["/api/status", "/api/weather", "/api/agenda", "/api/threats"].map(read)), M = (s && s.metrics) || {}, i = (a && a.intel) || {}, cpu = M.cpu ?? M.cpu_percent, mem = M.mem ?? M.memory_percent;
    const c = (k, t, big, ...x) => { const b = btn("", "mb-c", () => show("sections", k)); b.append(el("small", "", t), el("b", "", big), ...x.filter(Boolean).slice(0, 2).map(y => p(String(y)))); return b; };
    $("mb-now").replaceChildren(w && w.temp_c != null ? c("weather", "WEATHER", `${Math.round(w.temp_c)}°`, w.label, [w.city, w.rain_pct != null && `rain ${w.rain_pct}%`].filter(Boolean).join(" · ")) : c("weather", "WEATHER", "–", "The source is silent."),
      c("system", "YOUR PC", cpu != null ? `${Math.round(cpu)}%` : "–", "processor", mem != null && `memory ${Math.round(mem)}%`), c("threats", "THREATS", t && t.risk_score != null ? String(t.risk_score) : "–", t ? `risk of 100 · ${t.level || ""}` : "The source is silent.", t && t.events && t.events[0] && t.events[0].title),
      a && a.source === "disconnected" && !(a.sources || []).length && !a.events_today ? c("agenda", "TODAY", "–", "No calendar is connected.") : c("agenda", "TODAY", a && a.events_today != null ? String(a.events_today) : "–", a ? "events" : "The source is silent.", i.next_title ? `next: ${i.next_title}` : a && "nothing next"));
  }
  let alerts = [];
  function alarm(m) { if (alerts.some(x => x.ts === m.ts && x.title === m.title)) return; alerts = [m, ...alerts].sort((a, b) => (b.ts || 0) - (a.ts || 0)).slice(0, 4); const t = x => new Date(x.ts * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }); $("mb-alerts").replaceChildren(el("h2", "", "last alerts"), DRAW.rows({ items: alerts.map(x => ({ title: x.title, sub: [t(x), x.detail].filter(Boolean).join(" · "), tag: x.severity, tone: /critical|emergency|high/.test(x.severity) ? "bad" : "warn" })) })); }

  function one(k) {
    const info = ALL.get(k) || { title: k, agent: "jarvis", go: k }, box = $("mb-one"), sub = p("reading…", "mb-dim"), body = el("div", "bl"), acts = el("div"), said = el("div", "mb-chat"); said.id = "one-out"; box.style.setProperty("--accent", C[info.agent] || C.jarvis);
    const back = btn("‹", "mb-back", () => history.state && history.state.k ? history.back() : show("sections")); back.setAttribute("aria-label", "Back to all sections");
    const full = el("a", "mb-btn", "OPEN THE FULL SECTION"); full.href = "/?go=" + encodeURIComponent(info.go || k); box.replaceChildren(el("div", "mb-head", back, el("div", "", el("h1", "", info.title), sub)), body, acts, said, full);
    if (k === "skywindow" && window.SkyWindow) { const s = el("div", "mb-sky"); body.before(s); body.hidden = true; window.SkyWindow.mount(s, { phone: true }); }      // the sky itself, which this phone can be pointed at
    let is = "", ready = false; const fill = async () => {
      const d = await answer("/api/mobile/section/" + encodeURIComponent(k)); if (key !== k || !body.isConnected) return;
      sub.textContent = d.ok ? "as of " + d.as_of + (d.source ? " · " + d.source : "") : "not available now"; if (!d.ok && is) return;                                                  // what was there stays; the line above says how old it is
      const text = JSON.stringify([d.ok, d.blocks, d.why]); if (text !== is) { if (body.contains(document.activeElement) && document.activeElement.matches("input, textarea")) return; is = text; draw(body, d.blocks); const why = d.why || d.error; if (!(d.blocks || []).length || !d.ok) body.append(el("div", "bl-box bl-text", why || "Nothing here right now.")); }
      if (!ready && d.ok) { ready = true; tools(k, d, acts, said); }
    }; again = fill; fill();
  }
  function tools(k, d, to, said) {
    if (d.ask) { const f = el("form", "mb-in"), i = el("input"), b = el("button", "", "➤"); i.placeholder = d.ask.hint; i.maxLength = 1000; i.setAttribute("aria-label", d.ask.hint); i.enterKeyHint = "send"; i.autocomplete = "off"; b.setAttribute("aria-label", "Send"); f.append(i, b); f.addEventListener("submit", e => { e.preventDefault(); const s = i.value.trim(); if (s) { i.value = ""; i.blur(); send(d.ask.say.replace("{x}", () => s), { to: said }); } }); to.append(f); }
    if ((d.actions || []).length) to.append(el("div", "mb-acts", d.actions.map(([l, s]) => btn(l, "", () => send(s, { to: said })))));
    if (d.pc && me.hands) { const list = el("div"); to.append(el("div", "mb-acts two", btn("SHOW IT ON MY PC", "", async b => { b.disabled = true; const r = await order("/api/together/show", { section: k }); b.disabled = false; note(r.ok ? "ON YOUR PC" : "NOT SHOWN", r.ok ? "It is on your PC's screen." : r.error); }), btn("ITS BUTTONS ON MY PC", "", async b => { b.disabled = true; b.textContent = "ASKING YOUR PC…"; const r = await answer("/api/together/controls/" + encodeURIComponent(k)); b.disabled = false; b.textContent = "ITS BUTTONS ON MY PC"; controls(k, r, list); })), list); }
  }
  /** RUN IT ON MY PC: the buttons of this section, pressed there. The PC answers with what happened. */
  function controls(k, d, to) {
    const items = (d.items || []).filter(x => ["button", "switch", "list", "field"].includes(x.kind)).slice(0, 40), said = p(!d.ok ? d.error : items.length ? "These are pressed on your PC. It answers with what happened." : "This section has no buttons there now.", "mb-dim");
    const press = async (x, what, text, sure, then) => { said.className = "mb-said"; said.textContent = "Your PC does it…"; const r = await order("/api/together/press", { section: k, do: what, name: x.name, text: text || "", sure: !!sure });
      if (!r.ok && r.needs && !["control", "https"].includes(r.needs)) { said.textContent = "It waits for your yes."; if (await sheet({ title: `Press “${r.needs}” on your PC?`, text: "This may not be undone.", yes: "YES, PRESS IT", no: "NO" })) press(x, what, text, true, then); else said.textContent = "Not pressed."; return; }
      said.textContent = r.ok ? r.say || "Done." : r.error || "That did not work."; said.className = "mb-said " + (r.ok ? "good" : "warn"); if (r.ok && then) then(); };
    to.replaceChildren(said, el("div", "mb-acts", items.map(x => { let on = !!x.on; const label = () => x.label + (x.kind === "switch" ? on ? " · ON" : " · OFF" : x.kind === "field" ? " …" : x.kind === "list" ? " ▾" : ""), b = btn(label(), x.kind === "switch" && on ? "go" : "", async () => {
      if (x.kind === "switch") press(x, on ? "off" : "on", "", false, () => { on = !on; b.textContent = label(); b.className = on ? "go" : ""; }); else if (x.kind === "field") { const s = await sheet({ title: x.label, input: true, yes: "WRITE IT" }); if (s) press(x, "type", s); } else if (x.kind === "list" && (x.options || []).length) { const s = await sheet({ title: x.label, list: x.options.slice(0, 40).map(String) }); if (s) press(x, "choose", s); } else press(x, "press"); }); return b; })));
  }

  // ── the army ──
  let armyIs = ""; async function army() { const d = await answer("/api/mobile/section/roster"), t = JSON.stringify([d.ok, d.blocks, d.why, d.error]); if (t === armyIs) return; armyIs = t; if (d.ok) draw($("mb-army"), d.blocks); else $("mb-army").replaceChildren(p(d.why || d.error || "Your PC does not answer.", "mb-dim")); }

  // ── this phone: notifications ──
  const flip = (text, on, fn) => { const i = el("input"), l = el("label", "mb-flip", el("span", "", text), i); i.type = "checkbox"; i.setAttribute("role", "switch"); i.checked = on; i.addEventListener("change", () => fn(i.checked, i)); return l; };
  const bytes = s => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - s.length % 4) % 4)), c => c.charCodeAt(0)), PUSH = SAFE && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  const mine = (s, k) => { const have = s.options && s.options.applicationServerKey; return !have || String(new Uint8Array(have)) === String(bytes(k)); };      // made for this PC's key, or for an older one
  let pushIs = "";
  async function pushes(over) {
    const to = $("mb-push"), put = (...k) => { to.replaceChildren(el("small", "", "NOTIFICATIONS"), ...k.filter(Boolean)); pushIs = ""; }, home = "So your PC reaches this phone while BUCS is closed.";
    if (!SAFE) return put(p("Notifications need the encrypted address (https://….ts.net). This page came over an open one."));
    if (APPLE && !ICON) return put(p("An iPhone gives notifications only to BUCS on the Home Screen (iOS 16.4 or newer). It takes three presses."), row(btn("SHOW ME HOW", "", () => { location.href = "/pair"; })));
    if (!PUSH) return put(p(APPLE ? "This iPhone is older than iOS 16.4. Notifications come with that update." : "This browser has no notifications."));
    if (!me.phone) return put(p(home + " Your PC must know this phone first: LINK, ASK TO BE REMEMBERED."));
    if (Notification.permission === "denied") return put(p(APPLE ? "They are switched off in the iPhone's settings: Settings, Notifications, BUCS, Allow Notifications. Then come back." : "This browser was told to refuse them. Allow notifications for this page in its settings, then come back."));
    const d = over || await answer("/api/mobile/push"); if (!d.ok) return put(p(d.error));
    let sub = null; try { const r = await navigator.serviceWorker.getRegistration("/"); sub = r && await r.pushManager.getSubscription(); } catch (e) { /* none */ }
    const same = !sub || mine(sub, d.key), via = (d.by || [])[0] || (APPLE ? "Apple" : "the browser's maker");
    if (!sub || !d.on || !same) return put(p(home), btn(d.on && !sub ? "SWITCH ON HERE" : "SWITCH ON NOTIFICATIONS", "mb-big", b => subscribe(d.key, b, sub && !same ? sub : null)), p(`They go through ${via}, encrypted: ${via} sees that something was sent, never what. Only you can answer, here in BUCS.`, "mb-dim"));
    const text = JSON.stringify(d); if (text === pushIs) return; const set = k => async (v, i) => { i.disabled = true; const r = await order("/api/mobile/push", { do: "set", [k]: v }); if (!r.ok) { note("NOT CHANGED", r.error); pushes(); } else pushes(r); }, l = d.last;
    put(me.phone.control && flip("What needs my yes", d.yes, set("yes")), flip("Urgent alerts", d.urgent, set("urgent")), flip("Every warning, too", d.warn, set("warn")), flip("Show the words on the locked screen", d.words, set("words")),
      l && p(l.ok ? `${via} took the last one at ${new Date(l.ts * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}.` : l.why, l.ok ? "mb-dim" : "mb-said warn"),
      row(btn("SEND A TEST", "", async b => { b.disabled = true; const r = await order("/api/mobile/push", { do: "test" }); note(r.ok ? "SENT" : "NOT SENT", r.ok ? `${via} has it. It should appear in a moment.` : r.error); b.disabled = false; pushes(); }), btn("SWITCH OFF", "no", async b => { b.disabled = true; const r = await order("/api/mobile/push", { do: "off", endpoint: sub.endpoint }); if (r.ok) { pref.set("push", false); await sub.unsubscribe().catch(() => {}); } else note("NOT SWITCHED OFF", r.error); pushes(); }))); pushIs = text;
  }
  async function subscribe(k, b, old) {
    b.disabled = true; b.textContent = "ONE MOMENT…";                                                                                          // the phone's own question must come straight from this press
    try {
      const yes = await Notification.requestPermission(); if (yes !== "granted") { note("NOT SWITCHED ON", "This phone did not allow notifications."); pushes(); return; }
      const reg = await navigator.serviceWorker.register("/sw.js"); await navigator.serviceWorker.ready; if (old) await old.unsubscribe();
      const s = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(k) }), r = await order("/api/mobile/push", { do: "on", sub: s.toJSON() }); if (!r.ok) { await s.unsubscribe().catch(() => {}); note("NOT SWITCHED ON", r.error); } else pref.set("push", true); pushes(r.ok ? r : null);
    } catch (e) { note("NOT SWITCHED ON", "The phone could not reach its notification service. Try again when it is online."); pushes(); }
  }
  /** The service may give the phone a new address at any time, and the PC may have forgotten the old one. */
  async function pushAgain() { if (!PUSH || !me.phone || !pref.get("push", true) || Notification.permission !== "granted") return; try { const r = await navigator.serviceWorker.getRegistration("/"), s = r && await r.pushManager.getSubscription(); if (!s) return; const d = await answer("/api/mobile/push"); if (d.ok && mine(s, d.key)) await order("/api/mobile/push", { do: "on", sub: s.toJSON() }); } catch (e) { /* at the next start */ } }

  // ── this phone: what arrived, and sending ──
  let dest = "", sending = false; const kept = new Map();                       // files that were loaded and checked, until they are saved
  const size = n => n == null ? "" : n < 1024 ? n + " B" : n < 1048576 ? Math.round(n / 1024) + " KB" : (n / 1048576).toFixed(1) + " MB";
  async function tray() {
    const d = await read("/api/tray"); if (!d) return; const got = d.items || [], g = $("mb-got"); $("mb-new").hidden = !got.length; g.hidden = !got.length;
    g.replaceChildren(el("small", "", "ARRIVED FOR THIS PHONE"), ...got.map(x => el("div", "tr-item", el("strong", "", x.title || x.name || "A text"), p(["from " + x.from, x.host, size(x.size)].filter(Boolean).join(" · "), "mb-dim"), x.text && el("div", "bl-text", x.text), row(x.kind === "file" ? btn(kept.has(x.id) ? "SAVE OR SHARE IT" : "GET IT", "", b => take(x.id, b, x)) : x.kind === "page" ? btn("OPEN IT", "", b => act("open", x.url, b)) : x.kind === "section" ? btn("OPEN IT", "", b => act("go", x.go, b)) : btn("COPY", "", b => act("copy", x.text, b)), btn("DONE WITH IT", "no", b => act("drop", x.id, b))))));
    $("tr-form").hidden = !d.full; const why = $("tr-why"); why.hidden = !!d.full; why.textContent = "This phone may see and ask. To send something it needs FULL CONTROL: LINK, ASK FOR MORE POWER."; const all = d.to || []; if (!all.some(x => x.id === dest)) dest = all[0] ? all[0].id : "";
    $("tr-to").replaceChildren(...all.map(x => { const b = btn(x.name, x.id === dest ? "on" : "", () => { dest = x.id; tray(); }); b.setAttribute("aria-pressed", String(x.id === dest)); return b; }));
  }
  /** A file that was sent here: loaded, checked against what the PC says about it, then handed to the phone's own sheet. */
  async function take(id, b, x) {
    const has = kept.get(id);
    if (has) { const f = new File([has.blob], has.name, { type: has.blob.type }); if (navigator.canShare && navigator.canShare({ files: [f] })) { try { await navigator.share({ files: [f] }); } catch (e) { if (e.name !== "AbortError") note("NOT SAVED", "The phone did not take it."); } return; } const a = el("a"); a.href = URL.createObjectURL(has.blob); a.download = has.name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); return; }
    if (!x) { const d = await read("/api/tray"); x = d && (d.items || []).find(y => y.id === id); } if (!x) { note("NOT THERE", "It is no longer waiting."); return; } b.disabled = true; b.textContent = "LOADING…";
    try {
      const r = await fetch(`/api/tray/${id}/file`); if (!r.ok) throw 0; const buf = await r.arrayBuffer(), sum = x.sha256 && crypto.subtle ? [...new Uint8Array(await crypto.subtle.digest("SHA-256", buf))].map(v => v.toString(16).padStart(2, "0")).join("") : "";
      if (buf.byteLength !== x.size || sum && sum !== x.sha256) { note("NOT COMPLETE", "Something is missing in it. Try again."); b.disabled = false; b.textContent = "GET IT"; return; }
      const T = { jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", gif: "image/gif", webp: "image/webp", heic: "image/heic", pdf: "application/pdf", mp4: "video/mp4", mov: "video/quicktime", mp3: "audio/mpeg", m4a: "audio/mp4", txt: "text/plain", csv: "text/csv" }; kept.set(id, { name: x.name, blob: new Blob([buf], { type: T[(x.name.split(".").pop() || "").toLowerCase()] || "application/octet-stream" }) }); b.disabled = false; b.textContent = "SAVE OR SHARE IT";
    } catch (e) { note("NOT LOADED", "Your PC did not send it. Try again."); b.disabled = false; b.textContent = "GET IT"; }
  }
  const told = (t, ok) => { const e = $("tr-said"); e.textContent = t; e.className = "mb-said " + (ok === true ? "good" : ok === false ? "warn" : ""); };
  $("tr-go").addEventListener("click", async () => { const s = $("tr-text").value.trim(); if (!s) { told("Write something, or choose a file.", false); return; } const link = /^https:\/\/\S+$/.test(s), r = await order("/api/tray", { to: dest || "pc", ...(link ? { kind: "page", url: s } : { kind: "text", text: s }) }); if (r.ok) $("tr-text").value = ""; told(r.ok ? `Sent to ${r.to}. ${link ? "It waits there to be opened." : "It waits there to be read."}` : r.error, r.ok); });
  function upload(f, title) {
    return new Promise(done => { const x = new XMLHttpRequest(); x.open("POST", "/api/tray/file"); x.setRequestHeader("content-type", "application/octet-stream"); x.setRequestHeader("X-To", dest || "pc"); x.setRequestHeader("X-Name", encodeURIComponent(title)); x.upload.onprogress = e => { if (e.lengthComputable && f.size > 200000) told(`Sending ${title}: ${Math.round(100 * e.loaded / e.total)}%`); }; x.onload = () => { let d; try { d = JSON.parse(x.responseText); } catch (e) { d = { ok: false, error: "Your PC could not take it." }; } done(d); }; x.onerror = () => done({ ok: false, error: NOPC }); x.send(f); });
  }
  async function files(list, title) {
    const all = [...list].slice(0, 10), bad = []; let good = 0; if (!all.length || sending) return; sending = true;
    for (const f of all) { const n = title || f.name; if (f.size > 100 * 1048576) { bad.push(`${n} is larger than 100 MB.`); continue; } told(`Sending ${n}…`); const r = await upload(f, n); if (r.ok) good++; else bad.push(`${n}: ${r.error}`); }
    sending = false; told([good && `${good} of ${all.length} ${good === 1 ? "is" : "are"} there${dest === "pc" || !dest ? ", in Downloads, folder BUCS" : ""}.`, ...bad, list.length > 10 && "Only ten go at once. Choose the rest again."].filter(Boolean).join(" "), !bad.length);
  }
  $("tr-file").addEventListener("change", async e => { const l = [...e.target.files]; await files(l); e.target.value = ""; });
  /** A photo is drawn anew before it goes: that makes it small, and leaves out the place where it was taken. */
  $("tr-photo").addEventListener("change", async e => {
    const f = e.target.files[0]; if (!f) return; told("One moment…"); let b = null;
    try { const i = await createImageBitmap(f, { imageOrientation: "from-image" }), k = Math.min(1, 2560 / Math.max(i.width, i.height)), c = el("canvas"); c.width = Math.round(i.width * k); c.height = Math.round(i.height * k); c.getContext("2d").drawImage(i, 0, 0, c.width, c.height); b = await new Promise(r => c.toBlob(r, "image/jpeg", .88)); } catch (x) { /* a format this browser can't draw */ }
    e.target.value = ""; if (!b) { told("This photo could not be read. Use CHOOSE FILES.", false); return; } const d = new Date(), z = n => String(n).padStart(2, "0"); files([b], `Photo ${d.getFullYear()}-${z(d.getMonth() + 1)}-${z(d.getDate())} ${z(d.getHours())}.${z(d.getMinutes())}.jpg`);
  });
  if (!SAFE) $("tr-cam").hidden = true;

  // ── this phone: somebody else's text (quote.py). It never goes to /api/command: whatever it says, it is no order ──
  $("mb-quote").addEventListener("click", async e => {
    const b = e.target.closest("[data-qu]"); if (!b) return; const text = $("qu-text").value.trim(), to = $("qu-out"); if (!text) { $("qu-text").focus(); return; } const all = $("mb-quote").querySelectorAll("button"); all.forEach(x => x.disabled = true); to.replaceChildren(p("Your PC reads it…", "mb-dim"));
    const r = await order("/api/quote", { text, do: b.dataset.qu, lang: $("qu-lang").value }); all.forEach(x => x.disabled = false); if (!r.ok) { to.replaceChildren(p(r.error, "mb-said warn")); return; }
    const L = { danger: ["DANGER", "bad"], care: ["BE CAREFUL", "warn"], unknown: ["NO KNOWN SIGN", ""] }[r.level]; to.replaceChildren(...[L && el("strong", "qu-level " + L[1], L[0]), ...(r.signs || []).map(s => el("div", "bl-row " + (s.strong ? "bad" : "warn"), el("div", "", el("strong", "", s.sign), el("span", "", s.why), s.words && el("span", "", "“" + s.words + "”")))), r.answer && el("div", "bl-box bl-text", r.answer), r.answer && !L && row(btn("COPY", "", x => act("copy", r.answer, x))), r.cut && p("Only the beginning was read: the text is very long.", "mb-dim")].filter(Boolean)); to.scrollIntoView({ block: "nearest" });
  });

  // ── this phone: ringing. Only while BUCS is open here, only when it is allowed here ──
  let ac = null, bellT = 0, bellN = 0; const session = t => { try { if (navigator.audioSession) navigator.audioSession.type = t; } catch (e) { /* older */ } };
  const wake = () => { if (!pref.get("ring", true) || !(window.AudioContext || window.webkitAudioContext)) return; ac = ac || new (window.AudioContext || window.webkitAudioContext)(); if (ac.state !== "running") ac.resume().catch(() => {}); };
  addEventListener("pointerup", wake, { passive: true });
  async function rings(m) {
    if (!me.phone || m.to !== me.phone.id) return; if (!m.n) { bell(0); return; } const d = await read("/api/mobile"); if (!d || !d.phone || d.phone.ring !== m.n || bellN === m.n) return;      // an old message never rings
    if (!pref.get("ring", true) || !ac || ac.state !== "running") { order("/api/mobile/ringing", { n: m.n, state: "blocked" }); note("YOUR PC LOOKS FOR THIS PHONE", "The browser allows no sound before the first touch."); return; }
    bellN = m.n; session("playback"); order("/api/mobile/ringing", { n: m.n, state: "ringing" }); const end = Date.now() + 30000;
    const beep = () => { if (Date.now() > end || document.hidden && !ac) { bell(0); return; } for (const [f, t] of [[880, 0], [1175, .18], [1568, .36]]) { const o = ac.createOscillator(), g = ac.createGain(); o.frequency.value = f; g.gain.setValueAtTime(0, ac.currentTime + t); g.gain.linearRampToValueAtTime(.7, ac.currentTime + t + .02); g.gain.linearRampToValueAtTime(0, ac.currentTime + t + .16); o.connect(g); g.connect(ac.destination); o.start(ac.currentTime + t); o.stop(ac.currentTime + t + .17); } };
    clearInterval(bellT); beep(); bellT = setInterval(beep, 900); const n = m.n; sheet({ title: "YOUR PC IS LOOKING FOR THIS PHONE", yes: "FOUND IT", no: "STOP THE SOUND" }).then(v => { if (bellN === n) { order("/api/mobile/ringing", { n, state: "found" }); bell(0); } });
  }
  function bell(n) { if (n || !bellN) return; bellN = 0; clearInterval(bellT); session("auto"); if ($("mb-sheet").open) $("mb-sheet").close(); }
  let cell = null; async function beat() {
    if (!me.phone) return; if (!cell && navigator.getBattery) { try { cell = await navigator.getBattery(); for (const t of ["levelchange", "chargingchange"]) cell.addEventListener(t, beat); } catch (e) { /* not told */ } } const c = navigator.connection;      // an iPhone tells neither: null, never a guess
    order("/api/mobile/beat", { battery: cell ? Math.round(cell.level * 100) : null, charging: !!(cell && cell.charging), net: c && c.type ? { wifi: "Wi-Fi", cellular: "mobile" }[c.type] || "" : "", ring: pref.get("ring", true) && !!(window.AudioContext || window.webkitAudioContext), app: "web" });
  }
  function phone() { pushes(); tray(); if (!$("mb-find-me").children.length) $("mb-find-me").append(el("small", "", "FIND THIS PHONE"), flip("My PC may ring this phone while BUCS is open on it", pref.get("ring", true), v => { pref.set("ring", v); if (v) wake(); else bell(0); beat(); })); $("mb-limits").hidden = !APPLE; }

  // ── the link to the PC ──
  let ask = null, linkIs = "";
  async function link() {
    const [m, cu, dv] = await Promise.all([read("/api/mobile"), read("/api/computeruse"), read("/api/together/devices")]); if (m) me = m; const T = cu && cu.task, on = cu && !["idle", "off"].includes(cu.status), state = JSON.stringify([me, cu && cu.status, T && [T.task, T.step], ask, dv && dv.devices, ICON]); if (state === linkIs) return; linkIs = state;
    $("mb-right").replaceChildren(card("THIS PHONE", el("b", "", me.hands ? "FULL CONTROL" : me.phone ? "SEES AND ASKS" : "SIGNED IN"), p(me.hands ? "Your orders work on the PC, and you can answer its questions here." : me.phone && me.phone.control ? "It is allowed full control, but this address is not encrypted. Open the https address." : "It sees everything, asks every agent and stops everything. Orders to the PC need your yes at the PC."),
      ...(me.hands || me.host ? [] : ask ? [p("Now press ALLOW at the PC, in MOBILE COMMAND. The number there must be"), el("b", "", ask.code)] : [row(btn(me.phone ? "ASK FOR MORE POWER" : "ASK TO BE REMEMBERED", "", more))])),
      card("COMPUTER USE", el("b", "", cu ? String(cu.status || "–").toUpperCase() : "–"), p(T ? T.task : cu ? "Nothing is running." : "Your PC does not answer."), T && T.max_steps && p(`step ${T.step} of ${T.max_steps}`), on ? row(btn("STOP IT", "no", async () => { const r = await order("/api/computeruse/control", { action: "stop", reason: "stopped from the phone" }); if (!r.ok) note("NOT STOPPED", r.error); link(); })) : me.hands && row(btn("GIVE THE PC A TASK", "", () => { show("talk"); $("ask-input").value = "use my computer to "; $("ask-input").focus(); }))));
    const LOOK = { on: ["ON", "good"], off: ["OFF", ""], away: ["AWAY", "warn"] }, fact = x => [x.battery != null && `battery ${x.battery}%${x.charging ? ", charging" : ""}`, x.cpu != null && `processor ${x.cpu}%`, x.mem != null && `memory ${x.mem}%`, x.disk != null && `disk ${x.disk}% used`, x.net, x.label, ...(x.look || [])].filter(Boolean).join(" · ");
    $("mb-devices").replaceChildren(...(dv && dv.devices && dv.devices.length ? dv.devices.map(x => { const [t, c] = me.phone && x.id === "phone:" + me.phone.id ? ["THIS PHONE", "good"] : LOOK[x.state] || ["NOT KNOWN", ""], can = t === "THIS PHONE" ? [] : x.can || []; return el("article", "mb-c wide dv " + c, el("div", "dv-top", el("strong", "", x.name || "device"), el("i", c, t)), fact(x) && p(fact(x)), can.length && el("div", "mb-acts", can.slice(0, 8).map(y => btn(y.label, "", b => y.say ? act("say", y.say, b) : act(y.do, y.id, b))))); }) : [p(dv ? "No device is connected yet." : "Your PC does not answer now.", "mb-dim")]));
    if (dv && dv.devices && !dv.full) $("mb-devices").append(p("Their buttons need FULL CONTROL.", "mb-dim"));
    const app = [card("ITS VOICE", flip("Read every answer aloud", pref.get("loud", false), v => { pref.set("loud", v); if (v) { unlocked = false; unlock(); } else synth && synth.cancel(); }))];
    if (!ICON) app.push(card("THE HOME SCREEN", p(APPLE ? "As an app BUCS fills the whole screen and can send notifications." : "BUCS as an icon beside your other apps."), row(btn("PUT BUCS ON THE HOME SCREEN", "", () => { if (APPLE) location.href = "/pair"; else if (inst) { inst.prompt(); inst = null; } else note("HOME SCREEN", "In the browser's menu: Add to Home screen, or Install app. It needs the https address."); }))));
    if (APPLE && !ICON && me.phone) app.push(card("ITS ICON ASKS FOR A NUMBER?", p("An icon that lost its sign-in gets a new one with a number from here."), row(btn("SHOW ME A NUMBER", "", () => { location.href = "/pair?app=number"; }))));
    if (DROID) { const a = el("a", "mb-btn", "DOWNLOAD THE APP"), b = el("a", "mb-btn", "I HAVE IT: CONNECT IT"); a.href = "https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/releases/bucs-android.apk"; b.href = "bucs://connect?url=" + encodeURIComponent(location.origin); app.push(card("THE ANDROID APP", p("Faster, with its own voice, a widget, SIDEKICK over other apps, and on request an AI that runs on the phone itself. After the download open the file and allow this browser to install it."), row(a, b))); }
    const full = el("a", "mb-btn", "OPEN THE FULL DASHBOARD"); full.href = "/"; $("mb-app").replaceChildren(...app, row(full));
  }
  let inst = null; addEventListener("beforeinstallprompt", e => { e.preventDefault(); inst = e; });
  async function more() {
    const kind = /iPhone|iPad|Android/.exec(UA), r = await order("/api/mobile/ask", { name: me.phone ? me.phone.name : (kind ? kind[0] : "phone") + " " + new Date().toLocaleDateString("en-GB", { day: "numeric", month: "short" }) }); if (!r.ok) { note("NOT ASKED", r.error); return; } ask = r; link();
    while (ask === r) { await new Promise(x => setTimeout(x, 1500)); if (document.hidden) continue; const a = await order("/api/mobile/claim", { id: r.id, key: r.key }); if (a.waiting || a.error === NOPC) continue; ask = null; note(a.ok ? "DONE" : "NOT ALLOWED", a.ok ? a.control ? "This phone may now control your PC." : "This phone is remembered." : a.error); me = await read("/api/mobile") || me; link(); needs(); beat(); }
  }

  // ── the live line. It rests while the page is hidden: the PC then knows that a notification is needed ──
  let ws = null, wait = 1500, timer = 0, up = 0; const lamp = v => { $("mb-link").dataset.on = v ? 1 : 0; $("mb-link").textContent = v ? "LIVE" : "NO PC"; };
  function line() {
    clearTimeout(timer); if (document.hidden || ws) return; const s = ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
    s.onopen = async () => { up = Date.now(); lamp(true); me = await read("/api/mobile") || me; if (!ALL.size) sections(); dispatchEvent(new Event("bucs-reboot")); needs(); missed(); beat(); tray(); if (again) again(); };
    s.onmessage = e => {
      let m; try { m = JSON.parse(e.data); } catch (x) { return; } dispatchEvent(new CustomEvent("bucs-msg", { detail: m })); const t = m.type;
      if (t === "cmd") heard(m); else if (t === "alert" && /critical|emergency|high|warning/.test(m.severity || "")) alarm(m); else if (t === "ring") rings(m); else if (t === "tray") { if (me.phone && m.to === me.phone.id) tray(); }
      if (["talk", "computeruse", "hyperdrive", "mobile", "agentos", "swarm"].includes(t)) { clearTimeout(needs.t); needs.t = setTimeout(() => { needs(); if (tab === "link" || key === "shared" || key === "together") again && again(); }, 300); }
      if (t === "dash-cmd" && open.size) { const x = [...open.values()].pop(), k = keyOf(m.target); if (k && !x.go && Date.now() - x.t < 4000) { x.go = 1; const b = bubble(x.to, "", ""); b.replaceChildren(btn("OPEN IT ON THIS PHONE", "mb-btn", () => show("sections", k))); } }
    };
    s.onclose = async () => { if (ws === s) ws = null; lamp(false); if (document.hidden) return; if (up && Date.now() - up > 20000) wait = 1500; up = 0; timer = setTimeout(line, wait); wait = Math.min(60000, wait * 2); const r = await fetch("/api/mobile").catch(() => null); if (r && r.status === 401) out(); };
  }
  document.addEventListener("visibilitychange", () => { if (document.hidden) { if (rec) done(); if (ws) { const s = ws; ws = null; s.onclose = null; s.close(); lamp(false); } clearTimeout(timer); } else { wait = 1500; badge(need ? 1 : 0); line(); } });
  addEventListener("online", () => { wait = 1500; line(); }); setInterval(() => { if (!document.hidden && again) again(); }, 20000);

  // ── the keyboard of an iPhone lies over the page instead of making it smaller ──
  const vv = window.visualViewport; if (vv) { const fit = () => { const gap = Math.max(0, innerHeight - vv.height - vv.offsetTop), k = vv.scale < 1.05 && innerHeight - vv.height > 140; document.body.classList.toggle("kb", k); document.documentElement.style.setProperty("--kb", k ? gap + "px" : "0px"); }; vv.addEventListener("resize", fit); vv.addEventListener("scroll", fit); }

  // ── begin ──
  function arrive(h) { if (h === "yes") { show("talk"); needs(); } else if (h === "alert") show("sections"); else if (h === "ring") note("FOUND", "Your PC was looking for this phone."); }
  const hash = location.hash.slice(1); history.replaceState({ t: "talk", k: "" }, "", "/m"); document.body.dataset.tab = "talk"; addEventListener("hashchange", () => { const h = location.hash.slice(1); if (h) { history.replaceState({ t: tab, k: key }, "", "/m"); arrive(h); } });
  badge(0); grid(); sections(); read("/api/mobile").then(d => {
    me = d || {}; needs(); pushAgain(); arrive(hash);
    if (APPLE && !ICON && SAFE && me.phone) { const l = document.querySelector("link[rel=manifest]"); l.crossOrigin = "use-credentials"; l.href = "/pair?manifest=1"; }      // an icon made from this page starts with a pass, too
  }); line();
  if ("serviceWorker" in navigator && SAFE) { navigator.serviceWorker.register("/sw.js").catch(() => {}); navigator.serviceWorker.addEventListener("message", e => { if (e.data && typeof e.data.open === "string") arrive(e.data.open); }); }
})();
