/* COMMAND NEXUS · v9.15 — one keystroke to anything in BUCS.
   Ctrl+K (⌘K on a Mac) or "/" opens it. Type to:
     · jump to any section (fuzzy match on its live title) — opens it in FOCUS view
     · ▣ open any program of this computer by its name (v10.2, programs.js)
     · ⚡ run it with HYPERDRIVE (the server's Computer Use gate decides; a countdown opens the
       HYPERDRIVE panel so CANCEL is on screen)
     · 🐝 give it to MISSION SWARM · ⚔ fight it out in MODEL ARENA
     · 🧠 ask JARVIS, or any agent with "@widow …" — the answer appears right here
   Empty box: a LIVE PULSE read from BUCS's own APIs (Truth score, AI Frontier news, HYPERDRIVE
   stats). Ranking is plain rules, shown as hints; nothing is guessed. Recent picks are kept in
   localStorage on this PC only. */
(function () {
  "use strict";
  if (window.Nexus) return;

  const AGENTS = [   // id, label, colour — same identities and colours as agents.py
    ["jarvis", "JARVIS", "#00d9ff"], ["captain", "CAPTAIN", "#3b82f6"], ["stark", "STARK", "#ff6b00"],
    ["widow", "BLACK WIDOW", "#c74545"], ["hawkeye", "HAWKEYE", "#a78bfa"], ["hulk", "HULK", "#22c55e"],
    ["thor", "THOR", "#facc15"], ["vision", "VISION", "#e879f9"], ["doom", "DOOM", "#2bd46f"], ["bob", "BOB", "#f2c14e"]];
  const HD_VERB = /^(open|launch|go to|visit|search( for)?|scroll|press|type|new tab|close tab|reopen|copy|paste|volume|mute|play|pause|show desktop|wait|hyper ?drive)\b/i;
  const FORGE_RX = /^(every|daily|each (day|morning|evening|night)|hourly|weekdays|on (mon|tue|wed|thu|fri|sat|sun))\b|\bevery (day|weekday|morning|evening|night|\d+ ?(min|minutes?|h|hours?))\b/i;
  const LENS_RX = /^(explain|lens|what does|what's on|whats on|read me)\s+(the\s+)?/i;
  const SWARM_VERB = /^(plan|am i|should i|what should|brief me|how is|is it safe|prepare|summari[sz]e my|what's happening|whats happening)\b/i;
  const RECENT_KEY = "bucs.nexus.recent.v1";
  /* v10.2 · every place on the page by the names people use for it, the small cards too: the same keys and words as the spoken commands (DASH_TARGETS in
     app.js, VOICE_SECTIONS and ALONE_SECTIONS in intents.py; a test keeps them equal) */
  const PLACES = {
    core: ["HOMOSAPIEN × SUPER INTELLIGENCE", "sidekick core|core|homosapien x super intelligence|homo sapien x super intelligence|homosapien super intelligence|super intelligence|human x ai connection|human ai connection|human by ai connection|ai connection|connection center|connection centre|command center|command centre|senses"],
    hyperdrive: ["HYPERDRIVE", "hyper drive"], mind: ["AGENT MIND", "mind"], forge: ["ROUTINE FORGE", "routines|forge"], swarm: ["MISSION SWARM", "swarm"], models: ["MODEL LIBRARY", "ai models|models"], together: ["ALL DEVICES", "all my devices|my devices"], shared: ["SHARED TASKS", "task board"], mobile: ["MOBILE COMMAND", "mobile app|phone app|my phone"], frontier: ["AI FRONTIER", "frontier"],
    tactical: ["TACTICAL ANALYSIS", "tactical|tactical picture|civil situational awareness"], tripwires: ["TRIPWIRES", "trip wires|tripwire|my assumptions"], dayfilm: ["DAY FILM", "film of my day"],
    intelligence: ["EXTRAORDINARY INTELLIGENCE", "super powers|proof mode|track record|day premortem|find anything|rival explanations|personal normal"], things: ["EVERYDAY THINGS", "my things|household things"],
    arena: ["MODEL ARENA", "arena"], truth: ["TRUTH ENGINE", "truth"], horizon: ["HORIZON", "next 24 hours"], futures: ["82 FUTURES", "futures|my futures|possible futures"], globalmap: ["GLOBAL ACTIVITY MAP", "global map|activity map|world map|globe|earth|map|satellite"],
    weather: ["WEATHER", "forecast|weather forecast|rain|temperature"], news: ["WORLD FEED", "news|news feed|headlines"], agenda: ["AGENDA", "calendar|schedule|meetings"], camera: ["OPERATOR CAMERA", "camera|webcam"],
    roster: ["AGENT ARMY", "roster|agents|avengers|army|team"], network: ["NETWORK", "internet|wifi"], brief: ["SITUATION BRIEF", "brief"], trips: ["TRIPS", "flights"], osint: ["OSINT THEATRE", "osint|osint theater|world monitor|intelligence theatre"],
    disaster: ["DISASTER RESPONSE", "disaster|disasters|disaster map|disaster centre|disaster center|earthquakes"], incidents: ["WATCH ZONES & INCIDENTS", "incidents|watch zones|zones|watch zones and incidents|watch zones incidents"], radar: ["SURROUNDINGS RADAR", "radar|situational awareness|situation awareness|surroundings"], movement: ["MOVEMENT PATTERNS", "movement patterns|movement|patterns of movement"], skywindow: ["SKY WINDOW", "night sky|sky|planetarium|star map|stars|planets"],
    travel: ["TRAVEL MODE", "travel|my trip location|new location"], mesh: ["DEVICE MESH", "mesh"], smartgear: ["SMART DEVICES", "smart gear|wearables|wearable devices"], devices: ["DEVICES", "devices"], audio: ["AUDIO LINK", "audio|audio devices|bluetooth|headset"], screens: ["SCREEN LINK", "screens|displays|digital screens"],
    predict: ["PREDICTIVE ANALYTICS", "trend forecast"], watch: ["WATCHTOWER", "watch tower|watches"], scout: ["SIGNAL SCOUT", "scout|last 30 days"], skills: ["SKILL DECK", "skills"],
    connections: ["CONNECTIONS HUB", "connections"], computeruse: ["COMPUTER USE", "computer use"], phone: ["PHONE AGENT", "phone|call desk"], privacy: ["PRIVACY SHIELD", "privacy"], sentinel: ["DOOM SENTINEL", "sentinel"],
    secagent: ["CYBER ANALYST", "security agent"], threats: ["THREAT MONITOR", "threats|threat analytics|threat|security|threat matrix|threat board"], timemachine: ["TIME MACHINE", "history"], openintel: ["OPEN INTELLIGENCE", "open intel"],
    agentos: ["AI CORE", "ai control center|control center"], evolution: ["AUTONOMOUS EVOLUTION", "evolution"], insights: ["JARVIS INSIGHTS", "insights"], readiness: ["MISSION READINESS", "readiness"], system: ["RESOURCE MONITOR", "system|system monitor|system vitals|resources|cpu|memory"],
    hardware: ["EXTERNAL HARDWARE", "hardware"], fleet: ["COMMAND FLEET", "fleet|nodes|computers"], selfheal: ["SELF-HEALING", "self healing|self heal"], missions: ["MISSIONS", "orchestration"], decisions: ["DECISION SUPPORT", "decisions"],
    productivity: ["OPERATOR PRODUCTIVITY", "productivity|focus"], brain: ["LOCAL AI", "brain|local models"], enterprise: ["ENTERPRISE COMMAND", "enterprise"], licence: ["LICENCE", "license"], india: ["INDIA · NATIONAL GRID", "india|india map|national grid|india national grid"], telangana: ["TELANGANA", "telangana map"],
  };
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const post = (u, b) => fetch(u, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(b || {}) })
    .then(async r => { let j = {}; try { j = await r.json(); } catch (e) {} if (!r.ok && j.ok === undefined) j.ok = false; return j; });
  const getj = u => fetch(u).then(r => r.ok ? r.json() : null).catch(() => null);

  let root, inp, list, out, pulseEl, items = [], sel = 0, open = false, prevFocus = null, busy = false;

  // ── fuzzy scoring: contiguous > word-start > subsequence ─────────────────
  function score(q, text) {
    q = q.toLowerCase().trim(); const t = text.toLowerCase();
    if (!q) return 0;
    const i = t.indexOf(q);
    if (i === 0) return 100;
    if (i > 0) return (/[\s·:\-/]/.test(t[i - 1]) ? 85 : 70) - Math.min(i, 20) * 0.3;
    let ti = 0, hits = 0, starts = 0, first = -1;
    for (const ch of q) {
      if (ch === " ") continue;
      const f = t.indexOf(ch, ti); if (f < 0) return 0;
      if (first < 0) first = f;
      if (f === 0 || /[\s·:\-/]/.test(t[f - 1])) starts++;
      hits++; ti = f + 1;
    }
    const gaps = (ti - first) - hits;              // letters skipped between matches
    return Math.max(0, 20 + starts * 6 + hits - gaps * 1.5);
  }

  function sections() {
    const out = [];
    const kicker = id => {           // the section's name line, e.g. "TRUTH ENGINE · LIVE DATA ACCURACY"
      const el = document.getElementById(id); if (!el) return "";
      const k = el.querySelector(".eyebrow, .bs-kicker, [class*='-kicker'], [class*='-eyebrow'], .hd-k, .fr-k, .ar-k, .tr-k, .sw-k, .hz-k");
      const line = (k ? k.textContent : (el.innerText || "").split("\n").find(x => x.trim().length > 2) || "").replace(/\s+/g, " ").trim();
      return line.slice(0, 90);
    };
    try { (window.SectionShell ? window.SectionShell.list() : []).forEach(s => out.push({ id: s.id, title: s.title, kick: kicker(s.el || s.id) })); } catch (e) {}
    const have = new Set(out.map(s => s.id));
    // the top columns are not shelled: offer them by their panel titles
    document.querySelectorAll("main .panel[id], main section[id]").forEach(el => {
      if (have.has(el.id) || el.closest(".ss-shell")) return;
      const t = el.querySelector(".panel-title, .bs-title, h2, h3");
      const title = t ? t.textContent.replace(/\s+/g, " ").replace(/[ⓘ◇].*$/, "").trim() : "";
      if (title && el.offsetParent !== null) { out.push({ id: el.id, title, plain: true, kick: "" }); have.add(el.id); }
    });
    const at = typeof DASH_TARGETS === "undefined" ? {} : DASH_TARGETS, named = new Set(), flat = s => s.toLowerCase().replace(/[^a-z0-9]+/g, " ");
    for (const [key, [name, words]] of Object.entries(PLACES)) {
      const el = at[key] && document.querySelector(at[key]); if (!el) continue;
      const own = named.has(el) ? null : out.find(s => s.id && s.id === el.id), say = (name + "|" + words).toLowerCase();
      named.add(el);
      if (!own) { out.push({ id: el.id, place: key, title: name, kick: "", words: say }); continue; }
      own.words = say;
      if (own.title.startsWith(name + " · ")) { own.kick = own.title.slice(name.length + 3); own.title = name; }      // the name is what is looked for, the headline explains it
      else if (!flat(own.title).includes(flat(name))) { own.kick = own.title; own.title = name; }
    }
    return out;
  }
  function called(q, words) {
    return Math.max(0, ...(words || "").split("|").map(w => w === q ? 100 : w && w.startsWith(q) ? 92 : w.includes(" " + q) ? 80 : 0));
  }

  function recent() { try { return JSON.parse(localStorage.getItem(RECENT_KEY) || "[]").slice(0, 5); } catch (e) { return []; } }
  function remember(entry) {
    try {
      const r = recent().filter(x => x.k !== entry.k);
      r.unshift(entry); localStorage.setItem(RECENT_KEY, JSON.stringify(r.slice(0, 6)));
    } catch (e) {}
  }

  // ── build the result list ────────────────────────────────────────────────
  function compute(q) {
    const res = [];
    const raw = q.trim();
    const at = raw.match(/^@(\w+)\s*(.*)$/);
    if (at) {
      const a = AGENTS.find(x => x[0].startsWith(at[1].toLowerCase()) || x[1].toLowerCase().replace(/\s/g, "").startsWith(at[1].toLowerCase()));
      if (a) res.push({ kind: "ask", agent: a, text: at[2], label: at[2] ? `Ask ${a[1]}: “${at[2]}”` : `Ask ${a[1]}… (type your question)`, hint: "AGENT", score: 200 });
      AGENTS.filter(x => x !== a && x[0].startsWith(at[1].toLowerCase())).forEach(x =>
        res.push({ kind: "ask", agent: x, text: at[2], label: `Ask ${x[1]}${at[2] ? `: “${at[2]}”` : "…"}`, hint: "AGENT", score: 150 }));
      return res;
    }
    if (!raw) {
      recent().forEach(r => res.push({ ...r, hint: "RECENT", score: 1 }));
      const FEATURED = ["core-mount", "hyperdrive-mount", "mind-mount", "forge-mount", "swarm-mount", "frontier-mount", "arena-mount", "truth-mount", "horizon-mount", "osint-mount", "disaster-mount"];
      const all = sections(), rank = s => { const i = FEATURED.indexOf(s.id); return i < 0 ? 99 : i; };
      all.slice().sort((a, b) => rank(a) - rank(b)).slice(0, 8).forEach(s => res.push({ kind: "sec", id: s.id, label: s.title, kick: s.kick, hint: "SECTION", score: 0, plain: s.plain, place: s.place }));
      return res;
    }
    if (FORGE_RX.test(raw)) res.push({ kind: "forge", text: raw, label: `ROUTINE FORGE: ${raw}`, hint: "SCHEDULE IT", score: 190 });
    if (LENS_RX.test(raw)) {
      const q2 = raw.replace(LENS_RX, "").replace(/\s+(section|panel)$/i, "");
      const best = sections().map(s => ({ s, sc: Math.max(called(q2.toLowerCase(), s.words), score(q2, s.title), score(q2, s.kick || ""), score(q2, s.id.replace(/-(mount|row)$/, "").replace(/[-_]/g, " "))) }))
        .filter(x => x.sc >= 20 && x.s.id).sort((a, b) => b.sc - a.sc).slice(0, 3);
      best.forEach((x, i) => res.push({ kind: "lens", id: x.s.id, label: `AI LENS: explain ${x.s.title}`, kick: x.s.kick, hint: "EXPLAIN", score: 230 - i * 10 }));
    }
    const bare = raw.replace(/^(?:please\s+)?(?:(?:open|show(?: me)?|go to|jump to|bring up)\s+)?(?:(?:the|my)\s+)?(?=\S)/i, "").replace(/(\S)\s+(?:section|panel|card)$/i, "$1").toLowerCase();
    const oneWord = !/\s/.test(bare) && bare.length <= 14;
    sections().forEach(s => {
      const words = s.id.replace(/-(mount|row)$/, "").replace(/[-_]/g, " ");
      const name = called(bare, s.words);
      let sc = Math.max(name, score(bare, s.title), score(bare, s.kick || "") * 0.95, score(bare, words) * 0.95);
      if (name === 100 && bare !== raw.toLowerCase()) sc = 190;           // "open weather": BUCS's own section, as for a spoken command
      else if (sc >= 24 && oneWord) sc += 45;                             // a single word is usually a place to go, not a question
      if (sc >= 12) res.push({ kind: "sec", id: s.id, label: s.title, kick: s.kick, hint: "SECTION", score: sc, plain: s.plain, place: s.place });
    });
    const P = window.BucsPrograms, opens = P && P.verb.exec(raw);          // a section with the same name comes first, unless "open …" is typed
    (P && !/^(?:open|launch|start|switch|bring up|run)$/i.test(raw) ? P.best(opens ? opens[2] : raw, opens ? 5 : 3) : []).forEach((n, i) => res.push({ kind: "app", name: n, label: `Open ${n}`, hint: "PROGRAM", score: (opens ? 185 : P.same(n, raw) ? 144 : 90) - i }));
    const hdBoost = HD_VERB.test(raw) ? 120 : 8, swBoost = SWARM_VERB.test(raw) ? 110 : 6;
    res.push({ kind: "hd", text: raw.replace(/^hyper ?drive[,:]?\s*/i, ""), label: `HYPERDRIVE: ${raw}`, hint: HD_VERB.test(raw) ? "DOES IT" : "PC ACTION", score: hdBoost });
    res.push({ kind: "ask", agent: AGENTS[0], text: raw, label: `Ask JARVIS: “${raw}”`, hint: "ANSWER HERE", score: 60 });
    res.push({ kind: "swarm", text: raw, label: `MISSION SWARM: ${raw}`, hint: "TEAM + SOURCES", score: swBoost });
    res.push({ kind: "arena", text: raw, label: `MODEL ARENA: ${raw}`, hint: "ALL MODELS", score: 4 });
    return res.sort((a, b) => b.score - a.score).slice(0, 12);
  }

  function render() {
    items = compute(inp.value);
    sel = Math.min(sel, Math.max(0, items.length - 1));
    list.innerHTML = items.map((it, i) => {
      const dot = it.agent ? `<i class="nx-dot" style="--c:${it.agent[2]}"></i>` : `<i class="nx-ico nx-${it.kind}"></i>`;
      return `<li role="option" id="nx-o${i}" aria-selected="${i === sel}" class="nx-it${i === sel ? " on" : ""}" data-i="${i}">${dot}<span class="nx-l">${esc(it.label)}${it.kick && it.kick.toUpperCase() !== String(it.label).toUpperCase() ? `<small>${esc(it.kick)}</small>` : ""}</span><b class="nx-h">${esc(it.hint)}</b></li>`;
    }).join("") || `<li class="nx-empty">Nothing matches. Press Enter to ask JARVIS.</li>`;
    inp.setAttribute("aria-activedescendant", items.length ? "nx-o" + sel : "");
    const on = list.querySelector(".on"); if (on) on.scrollIntoView({ block: "nearest" });
    pulseEl.hidden = !!inp.value.trim();
  }

  // ── actions ──────────────────────────────────────────────────────────────
  function say(html, cls) { out.hidden = false; out.className = "nx-out " + (cls || ""); out.innerHTML = html; }
  function goSection(id, plain) {
    close();
    const ok = !plain && window.SectionShell && window.SectionShell.focus(id);
    if (!ok) {
      const el = document.getElementById(id);
      if (el) { goSee(el); el.classList.remove("nx-flash"); void el.offsetWidth; el.classList.add("nx-flash"); }
    }
  }
  async function run(it) {
    if (!it || busy) return;
    if (it.kind === "sec") {
      remember({ k: "sec:" + (it.place || it.id), kind: "sec", id: it.id, label: it.label, plain: it.plain, place: it.place });
      if (it.place) { close(); return execDashCmd(it.place, "nexus"); }       // app.js: a card inside a row, or a part of a column
      return goSection(it.id, it.plain);
    }
    if (it.kind === "ask" && !it.text) { inp.value = "@" + it.agent[0] + " "; inp.focus(); return render(); }
    busy = true; root.classList.add("busy");
    try {
      if (it.kind === "app") {
        say(`<span class="nx-spin"></span> Opening ${esc(it.name)}…`);
        const r = await window.BucsPrograms.open(it.name);
        remember({ k: "app:" + it.name, kind: "app", name: it.name, label: it.label });
        say(`${r.ok ? "" : "<b>Not opened.</b> "}${esc(r.say)}`, r.ok ? "good" : "bad");
      } else if (it.kind === "hd") {
        say(`<span class="nx-spin"></span> HYPERDRIVE is checking “${esc(it.text)}” against the safety gate…`);
        const r = await post("/api/hyperdrive/go", { text: it.text });
        remember({ k: "hd:" + it.text, kind: "hd", text: it.text, label: `HYPERDRIVE: ${it.text}` });
        if (!r.ok && r.mode === "instant" && r.run) { const bad = (r.run.steps || []).find(x => !x.ok); say(`<b>A step failed.</b> ${esc(bad ? bad.action + ": " + bad.result : "see the HYPERDRIVE panel")}`, "bad"); }
        else if (!r.ok) say(`<b>Not done.</b> ${esc(r.error || r.status || "refused")}`, "bad");
        else if (r.mode === "countdown") { say(`<b>Waiting for you:</b> this sends or submits, so it waits ${r.pending && r.pending.deadline ? Math.max(1, Math.round(r.pending.deadline - Date.now() / 1000)) : 4} s. CANCEL is on the HYPERDRIVE panel.`, "warn"); setTimeout(() => goSection("hyperdrive-mount"), 500); }
        else if (r.mode === "agent") { say(`<b>On it.</b> This needs the AI, so it runs as a supervised Computer Use task. Watch it on the HYPERDRIVE panel.`); setTimeout(() => goSection("hyperdrive-mount"), 700); }
        else { const ms = r.run && r.run.ms != null ? Math.round(r.run.ms) : null; say(`<b>Done${ms != null ? ` in ${ms} ms` : ""}.</b> ${esc((r.run && (r.run.actions || []).join(" → ")) || "")}`, "good"); }
      } else if (it.kind === "ask") {
        say(`<span class="nx-spin"></span> <b style="color:${it.agent[2]}">${it.agent[1]}</b> is thinking…`);
        const r = await post("/api/ask", { prompt: it.text, agent: it.agent[0] });
        remember({ k: "ask:" + it.agent[0] + it.text, kind: "ask", agent: it.agent, text: it.text, label: `Ask ${it.agent[1]}: “${it.text}”` });
        const who = AGENTS.find(a => a[1] === String(r.agent || "").toUpperCase()) || it.agent;
        if (r.error && !r.reply) say(`<b>Couldn't answer.</b> ${esc(r.error)}`, "bad");
        else say(`<div class="nx-who" style="--c:${who[2]}">${esc(who[1])}</div><div class="nx-ans">${esc(r.reply || "(no reply)")}</div>`, "ans");
      } else if (it.kind === "swarm") {
        const r = await post("/api/swarm/run", { goal: it.text });
        remember({ k: "sw:" + it.text, kind: "swarm", text: it.text, label: `MISSION SWARM: ${it.text}` });
        if (!r.ok) say(`<b>Not started.</b> ${esc(r.error || "")}`, "bad");
        else { close(); goSection("swarm-mount"); }
      } else if (it.kind === "lens") {
        close();
        if (window.Lens) window.Lens.explain(it.id); else goSection(it.id);
      } else if (it.kind === "forge") {
        say(`<span class="nx-spin"></span> ROUTINE FORGE is reading your schedule…`);
        const r = await post("/api/forge", { text: it.text });
        if (!r.ok) say(`<b>Not scheduled.</b> ${esc(r.error || "")}`, "bad");
        else {
          const nx = r.routine.next_run ? new Date(r.routine.next_run * 1000) : null;
          say(`<b>Scheduled:</b> ${esc(r.routine.summary)}${nx ? `<br>First run ${esc(nx.toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" }))}. Pause or delete it on the ROUTINE FORGE panel.` : ""}`, "good");
          window.dispatchEvent(new CustomEvent("bucs:forge-changed"));
        }
      } else if (it.kind === "arena") {
        remember({ k: "ar:" + it.text, kind: "arena", text: it.text, label: `MODEL ARENA: ${it.text}` });
        post("/api/arena/run", { prompt: it.text }).then(r => { if (r && r.ok === false) console.warn("arena:", r.error); });
        close(); goSection("arena-mount");
      }
    } catch (e) { say(`<b>Failed:</b> ${esc(e.message)}`, "bad"); }
    finally { busy = false; root && root.classList.remove("busy"); }
  }

  // ── live pulse (empty box) — every number read from BUCS's own API ───────
  async function pulse() {
    pulseEl.innerHTML = `<span class="nx-p">reading live state…</span>`;
    const [t, f, h, s, fg] = await Promise.all([getj("/api/truth"), getj("/api/frontier"), getj("/api/hyperdrive"), getj("/api/swarm"), getj("/api/forge")]);
    if (!open) return;
    const chip = (k, v, c, title) => `<span class="nx-p" style="--c:${c}" title="${esc(title)}"><b>${esc(v)}</b>${esc(k)}</span>`;
    const parts = [];
    if (t && t.score != null) parts.push(chip("truth score", t.score + "%", t.score >= 85 ? "var(--success)" : t.score >= 60 ? "var(--warn)" : "var(--error)", `${t.counted} live feeds graded; clock ${t.clock && t.clock.ok ? "in sync" : "unchecked"}`));
    if (f && f.ok) parts.push(chip("new in AI", f.new_count || 0, "#c084fc", "AI Frontier items since your last look"));
    if (h && h.stats) parts.push(chip("hyperdrive avg", h.stats.avg_ms != null ? Math.round(h.stats.avg_ms) + " ms" : "—", "var(--accent)", `${h.stats.instant} instant runs · ${h.stats.refused} refused`));
    if (fg && fg.routines && !fg.locked) parts.push(chip("routines on", fg.routines.filter(r => r.enabled).length, "var(--success)", `${fg.results.length} results in the ROUTINE INBOX`));
    if (s && s.specialists) parts.push(chip("swarm agents ready", Object.keys(s.specialists).length, "#818cf8", "Specialists Mission Swarm can brief"));
    pulseEl.innerHTML = parts.length ? `<span class="nx-plabel">LIVE PULSE</span>` + parts.join("") : `<span class="nx-p">live state unavailable</span>`;
  }

  // ── open / close ─────────────────────────────────────────────────────────
  function build() {
    root = document.createElement("div");
    root.id = "nexus"; root.hidden = true; root.tabIndex = -1;       // a click on an answer keeps the focus in here
    root.innerHTML = `<div class="nx-back" data-x="1"></div>
      <div class="nx-box" role="dialog" aria-modal="true" aria-label="Command Nexus">
        <div class="nx-top"><span class="nx-brand">COMMAND NEXUS</span><input id="nx-in" type="text" autocomplete="off" spellcheck="false"
          role="combobox" aria-expanded="true" aria-controls="nx-list" placeholder="Jump to a section, open a program, or say what to do…"><kbd>ESC</kbd></div>
        <div class="nx-pulse" id="nx-pulse"></div>
        <ul class="nx-list" id="nx-list" role="listbox"></ul>
        <div class="nx-out" id="nx-out" hidden aria-live="polite"></div>
        <div class="nx-foot"><span><kbd>↑</kbd><kbd>↓</kbd> choose</span><span><kbd>↵</kbd> run</span><span><kbd>@</kbd> agent</span><span>⚡ PC actions pass the Computer Use safety gate</span></div>
      </div>`;
    document.body.append(root);
    inp = root.querySelector("#nx-in"); list = root.querySelector("#nx-list"); out = root.querySelector("#nx-out"); pulseEl = root.querySelector("#nx-pulse");
    inp.addEventListener("input", () => { sel = 0; out.hidden = true; render(); });
    inp.addEventListener("keydown", e => {
      if (e.key === "ArrowDown") { e.preventDefault(); sel = (sel + 1) % Math.max(1, items.length); render(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); sel = (sel - 1 + items.length) % Math.max(1, items.length); render(); }
      else if (e.key === "Enter") { e.preventDefault(); run(items[sel] || (inp.value.trim() && { kind: "ask", agent: AGENTS[0], text: inp.value.trim() })); }
      else if (e.key === "Tab") e.preventDefault();
    });
    list.addEventListener("mousemove", e => { const li = e.target.closest(".nx-it"); if (li && +li.dataset.i !== sel) { sel = +li.dataset.i; render(); } });
    list.addEventListener("click", e => { const li = e.target.closest(".nx-it"); if (li) run(items[+li.dataset.i]); });
    root.addEventListener("click", e => { if (e.target.dataset.x) close(); });
  }
  // The browser's own full screen shows one element, and nothing outside of it reacts any more (a popover is drawn over it and stays dead:
  // measured). Only a modal window may, so NEXUS moves into one for that time
  let carrier = null;
  function over() {
    const full = document.fullscreenElement; if (!full || full.contains(root)) return;
    const d = carrier = document.createElement("dialog"); d.id = "nexus-over"; d.append(root); document.body.append(d);
    d.addEventListener("close", () => { if (carrier === d) close(); });
    try { d.showModal(); } catch (e) { under(); document.exitFullscreen().catch(() => {}); }
  }
  function under() { const d = carrier; carrier = null; if (d) { document.body.append(root); d.remove(); } }
  function show(prefill) {
    if (!root) build();
    if (open) { inp.focus(); return; }
    prevFocus = document.activeElement; open = true; root.hidden = false; out.hidden = true;
    over();
    inp.value = prefill || ""; sel = 0; render(); pulse();
    if (window.BucsPrograms) window.BucsPrograms.load().then(() => { if (open && inp.value.trim()) render(); });
    inp.focus({ preventScroll: true });                       // at once: on a busy computer the first letters went elsewhere
    requestAnimationFrame(() => root.classList.add("in"));
  }
  function close() {
    if (!open) return;
    open = false; root.classList.remove("in"); root.hidden = true; under();
    try { if (prevFocus && prevFocus.isConnected) prevFocus.focus({ preventScroll: true }); } catch (e) {}
  }

  document.addEventListener("keydown", e => {
    const k = (e.key || "").toLowerCase();
    if (open && k === "escape") { e.preventDefault(); close(); return; }          // wherever the cursor is; the view underneath stays (sectionshell.js)
    if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && k === "k") { e.preventDefault(); open ? close() : show(); return; }
    if (k === "/" && !open && !e.ctrlKey && !e.metaKey && !e.altKey) {
      const t = e.target;
      if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
      e.preventDefault(); show();
    }
  });
  // a small launcher in the header area for mouse users
  function launcher() {
    if (document.getElementById("nx-launch")) return;
    const b = document.createElement("button");
    b.id = "nx-launch"; b.type = "button"; b.title = "Command Nexus (Ctrl+K)"; b.setAttribute("aria-label", "Open the command box, Control K");
    b.innerHTML = `<span>⌕</span><i>COMMAND <kbd>Ctrl K</kbd></i>`;
    setTimeout(() => { b.classList.add("mini"); setTimeout(settle, 450); }, 9000);      // it floats over the page: once seen, it folds to its icon and covers next to nothing
    b.addEventListener("click", () => show());
    document.body.append(b);
    // v10: it never lies on a control. When the page comes to rest it looks what is under it and takes the nearest free spot
    const CTL = "button,a[href],input,select,textarea,summary,label,[role=button],[role=switch],[role=tab],[role=slider]";
    const spots = [];
    for (let up = 0; up <= 288; up += 24) for (let left = 0; left <= 192; left += 48) spots.push([left, up, Math.hypot(left * 1.25, up)]);
    spots.sort((a, c) => a[2] - c[2]);
    const free = (x, y, w, h) => [[.5, .5], [.12, .12], [.88, .12], [.12, .88], [.88, .88], [.5, 0], [.5, 1], [0, .5], [1, .5]].every(([px, py]) => {
      const e = document.elementsFromPoint(x + px * w, y + py * h).find(n => !b.contains(n)), c = e && e.closest(CTL);
      return !c || c.offsetWidth > 240;                     // a wide row can be pressed anywhere else
    });
    let timer = 0, at = spots[0];
    function settle(stay) {
      if (document.hidden) return;
      const w = b.offsetWidth, h = b.offsetHeight, x = innerWidth - 18 - w, y = innerHeight - 18 - h;
      const ok = ([left, up]) => x - left > 8 && y - up > 8 && free(x - left, y - up, w, h);
      if (stay && (b.matches(":hover") || ok(at))) return;    // without a scroll it only leaves a spot that was taken
      at = spots.find(ok) || spots[0];
      b.style.transform = at[0] || at[1] ? `translate(${-at[0]}px, ${-at[1]}px)` : "";
    }
    const later = () => { clearTimeout(timer); timer = setTimeout(() => settle(), 140); };
    addEventListener("scroll", later, { passive: true, capture: true });
    addEventListener("resize", later, { passive: true });
    setInterval(() => settle(true), 5000);                  // sections grow and shrink without a scroll
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", launcher, { once: true }); else launcher();
  window.Nexus = { open: show, close, _score: score };
})();
