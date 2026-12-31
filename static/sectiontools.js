/* v10.4 · MORE TO CLICK, EVERYWHERE.
   1 · every section gets one row of actions: what it is about right now, read aloud, copy, watch, ask, and shortcuts that belong to it. Each one is an
       ordinary sentence or an existing route, so it can do no more than you could by speaking.
   2 · a click on any figure or line that did nothing so far opens a small menu: ask, explain, copy, search, say it, watch.
   3 · AUTOPILOT's switches in SIDEKICK CORE (autopilot.py). They are marked as your own click: no agent presses them. */
(() => {
  "use strict";
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const order = (...a) => bucsOrder(...a), log = (...a) => logOrder(...a);                                                             // eslint-disable-line no-undef
  const say = t => order("/api/command", { text: t, source: "text", wait: false }).then(r => log("you", r, esc(t), "Not sent"));
  window.askBucs = window.askBucs || say;

  // shortcuts of a section: [label, sentence]
  const MORE = {
    predict: [["WHAT'S COMING?", "will this computer run out of memory soon?"]],
    weather: [["RAIN SOON?", "will it rain today?"], ["SUNSET", "when is sunset?"], ["AIR", "how is the air quality?"]], news: [["READ THE TOP", "what are the top headlines?"], ["MY REGION", "news about India"]],
    agenda: [["NEXT", "what's my next meeting?"], ["TODAY", "what's on my agenda today?"], ["CONFLICTS?", "do my meetings overlap this week?"]], system: [["HOW IS THIS PC?", "how is this computer?"], ["WHAT USES IT?", "what uses the most memory right now?"]],
    threats: [["ANYTHING NOW?", "are there threats right now?"], ["CLOSE THE GAPS", "how can I make this PC safer?"]], network: [["SPEED", "how is my network?"], ["WHO TALKS?", "which programs use the network now?"]],
    globalmap: [["MY PLACE", "show my location on the map"], ["QUAKES", "any earthquakes?"], ["WHAT STANDS OUT?", "what stands out on the global map?"]], disaster: [["NEAR ME?", "any disaster near me?"], ["QUAKES", "any earthquakes?"]],
    incidents: [["WORST ONE", "what is the most serious incident?"]], osint: [["PICTURE NOW", "give me the OSINT summary"]], radar: [["WHAT'S AROUND?", "what is around me?"]], movement: [["ANY PATTERN?", "any movement patterns?"], ["CIRCLING?", "what is circling?"], ["STORMS", "which storms are moving, and where to?"]], skywindow: [["TONIGHT", "what's in the sky tonight?"], ["ABOVE ME NOW", "what is above me?"], ["NEXT ISS PASS", "when can I see the ISS?"], ["PLANETS", "which planets can I see tonight?"]], trips: [["MY FLIGHT", "how is my flight?"]],
    brief: [["READ IT", "brief me"]], dayfilm: [["MY DAY", "show me the film of my day"], ["YESTERDAY", "make a film of yesterday"], ["MY WEEK", "make a film of my week"], ["MY YEAR", "play my year"]], timemachine: [["OVERNIGHT", "what happened overnight?"], ["YESTERDAY", "what happened yesterday?"]], horizon: [["NEXT 24 H", "what is coming in the next 24 hours?"]], openintel: [["CURRENCIES", "exchange rates"], ["ROCKETS", "next rocket launch"]],
    core: [["SENSES", "what can you do right now?"], ["NEEDS ME?", "what needs my attention?"]], roster: [["WHO IS BUSY?", "who is working right now?"]], hyperdrive: [["LAST ACTION", "what was the last pc action?"]], computeruse: [["WHAT CAN IT DO?", "what can computer use do?"]],
    swarm: [["PLAN MY DAY", "swarm: plan my day"], ["LAST RESULT", "what did the last swarm find?"]], models: [["INSTALLED", "which local models are installed?"], ["BEST FOR ME", "which model fits this PC best?"]], arena: [["WHO WINS?", "which model is best in the arena?"]], frontier: [["NEW IN AI", "latest AI releases"]],
    forge: [["MY ROUTINES", "what routines do I have?"]], mind: [["WHAT DO YOU KNOW?", "what do you know about me?"]], truth: [["ALL FRESH?", "is the dashboard's data fresh?"]], privacy: [["WHO SEES ME?", "which programs send data right now?"]], sentinel: [["ATTACKS?", "did anyone try to attack BUCS?"]], secagent: [["CHECK ME", "how secure is this PC?"]],
    selfheal: [["ALL WELL?", "is everything healthy?"]], fleet: [["ALL NODES", "how are my computers?"]], devices: [["WHAT IS ON?", "which devices are on?"]], mesh: [["WHO IS THERE?", "which devices are in the mesh?"]], smartgear: [["MY HEART RATE", "what's my heart rate?"], ["LAST NIGHT", "how did I sleep last night?"], ["STEPS TODAY", "how many steps have I taken today?"]], phone: [["CALLS", "any missed calls?"]], connections: [["WHAT CHANGED?", "what changed in my connected accounts?"]],
    audio: [["WHICH MIC?", "which microphone do you use?"]], together: [["HOW ARE THEY?", "how are all my devices?"], ["LOW BATTERY?", "which device is low on battery?"], ["MOST FREE SPACE", "which computer has the most free space?"], ["WHAT IS OFFLINE?", "which devices are offline?"]], shared: [["WHAT WAITS?", "what needs my decision?"], ["WHAT RUNS?", "what is running now?"]], mobile: [["MY PHONES", "is my phone connected?"]], india: [["GRID NOW", "how is the Indian power grid?"]], telangana: [["TODAY", "what is happening in Telangana?"]], productivity: [["MY FOCUS", "how was my focus today?"]], decisions: [["DECIDE FOR ME", "what should I decide first?"]],
    missions: [["RUNNING?", "which missions are running?"]], evolution: [["WHAT'S NEW?", "what did you improve lately?"]], insights: [["TOP INSIGHT", "what is your most important insight?"]], readiness: [["AM I READY?", "how is my mission readiness?"]],
    tactical: [["WHAT CHANGED?", "what changed since I last looked?"], ["WHAT MATTERS?", "what matters most right now?"], ["MY OPTIONS", "what are my tactical options?"], ["NEXT MOVE", "what is my next tactical move?"]], tripwires: [["DO THEY HOLD?", "do my assumptions still hold?"]],
    intelligence: [["WHAT BREAKS MY DAY?", "what breaks my day?"], ["STAYS DRY?", "what are the odds it stays dry tomorrow?"], ["CHECK THE SWARM", "check the last swarm answer"], ["WHO IS RIGHT?", "how good are your predictions?"]],
    futures: [["BEST HOUR TO RUN", "best time for a run"], ["DRY MY LAUNDRY", "when should I dry my laundry?"], ["DOES MY DAY HOLD?", "how many futures does my day hold in?"], ["STARS TONIGHT", "best time to see the stars tonight"]],
    things: [["WHAT IS DUE?", "what is due at home?"], ["WHAT RUNS NOW?", "which of my everyday things is running now?"], ["WARRANTIES", "which warranties of my things end soon?"]],
    watch: [["ALL WATCHES", "what are you watching?"]], scout: [["AI, 7 DAYS", "scout AI agents for the last week"]], skills: [["WHAT CAN THEY DO?", "which skills do you have?"]], agentos: [["WHICH TOOLS?", "which tools can you use?"]], brain: [["WHICH MODEL?", "which AI model are you using?"]],
    hardware: [["BATTERY", "how is my battery?"], ["DISK SPACE", "how full is my disk?"]], screens: [["MY SCREENS", "which screens are linked?"]], camera: [["WHAT DO YOU SEE?", "what do you see?"]], enterprise: [["WHO IS HERE?", "who are the operators?"]], licence: [["MY PLAN", "which licence do I have?"]] };
  const at = typeof DASH_TARGETS === "undefined" ? {} : DASH_TARGETS;                                                                  // eslint-disable-line no-undef
  const boxOf = el => el.closest("#weather-card") || el.closest("section.panel, [id$='-mount'], .bs-card, .panel") || el;
  const words = el => (el.innerText || "").replace(/[ \t]+/g, " ").replace(/\n{2,}/g, "\n").trim();
  const nameOf = (key, box) => { const t = box.querySelector(".bs-title, .panel-title, h2"); return ((t && (t.dataset.section || t.textContent)) || key).replace(/[ⓘ⚙↻⟳✕×↗⤢★◎+◇]+/g, " ").replace(/ASK\s*$/, "").replace(/\s+/g, " ").trim().slice(0, 60); };

  function rows() {
    const done = new Set();
    for (const [key, sel] of Object.entries(at)) {
      const el = document.querySelector(sel); if (!el) continue;
      const box = boxOf(el); if (done.has(box) || box.querySelector(":scope > .st-row, :scope > .bs-card > .st-row")) { done.add(box); continue; }
      done.add(box);
      const row = document.createElement("div"); row.className = "st-row"; row.dataset.key = key; row.setAttribute("role", "toolbar"); row.setAttribute("aria-label", "More for this section");
      row.innerHTML = (MORE[key] || []).map(([l, q]) => `<button type="button" class="lo-b" data-say="${esc(q)}" title="${esc(q)}">${esc(l)}</button>`).join("")
        + `<button type="button" class="lo-b" data-st="ask" title="Ask your agents about this section">ASK</button><button type="button" class="lo-b" data-st="loud" title="Read the main facts aloud">SAY IT</button><button type="button" class="lo-b" data-st="copy" title="Copy what this section shows">COPY</button>`;
      if (!box.dataset.stSeen) { box.dataset.stSeen = "1"; new MutationObserver(() => { if (!box.querySelector(".st-row")) { clearTimeout(box._st); box._st = setTimeout(rows, 60); } }).observe(box, { childList: true }); }       // a section that draws itself anew
      const head = box.matches(".bs-card, .panel, #weather-card") ? box : box.querySelector(":scope > .bs-card, :scope > .panel") || box;
      head.append(row);
    }
  }
  addEventListener("click", async e => {
    const b = e.target.closest && e.target.closest(".st-row button"); if (!b) return;
    const key = b.parentElement.dataset.key, box = boxOf(b.parentElement.parentElement), name = nameOf(key, box);
    if (b.dataset.say) return say(b.dataset.say);
    if (b.dataset.st === "ask") return ask(`About ${name}: `);
    if (b.dataset.st === "copy") return copy(words(box), name);
    if (b.dataset.st === "loud") return say(`Read me the main facts of ${name} in two sentences`);
  });
  function ask(t) {
    const i = document.getElementById("ask-input"); if (!i) return say(t);
    i.value = t; i.dispatchEvent(new Event("input", { bubbles: true })); goSee(i); i.focus({ preventScroll: true }); i.setSelectionRange(t.length, t.length);                    // eslint-disable-line no-undef
  }
  const copy = (t, name) => navigator.clipboard.writeText(t).then(() => log("copy", { ok: true }, `${esc(name)}: ${many(t.length, "character")} copied`), () => log("copy", { ok: false, error: "the browser did not allow it" }, "", esc(name)));     // eslint-disable-line no-undef

  // ── click anything ──
  const BUSY = "a, button, input, select, textarea, label, summary, video, canvas, svg, iframe, [role], [onclick], [tabindex], [contenteditable], [draggable=true], .st-row, .ca-menu, .ss-bar, .modal, .maplibregl-map, .leaflet-container, .log, #ask-form";
  let menu = null, lit = null;
  function shut() { if (menu) menu.remove(); if (lit) lit.classList.remove("ca-on"); menu = lit = null; }
  function pick(t) {
    if (!(t instanceof HTMLElement) || t.closest(BUSY) || getComputedStyle(t).cursor === "pointer") return null;
    let el = t; for (let i = 0; i < 3 && el && !(el.innerText || "").trim(); i++) el = el.parentElement;
    if (!el || el.children.length > 14 || !el.closest("section, .panel, .bs-card, [id$='-mount']") || el.matches("section, .panel, .bs-card, [id$='-mount'], main, body")) return null;
    let txt = words(el); if (txt.length < 24 && el.parentElement && !el.parentElement.matches("section, .panel, .bs-card, [id$='-mount']") && words(el.parentElement).length < 160 && !el.parentElement.querySelector(BUSY)) { el = el.parentElement; txt = words(el); }
    return txt.length > 1 && txt.length < 600 && /[\p{L}\p{N}]/u.test(txt) ? { el, txt: txt.replace(/\n/g, " · ") } : null;
  }
  addEventListener("click", e => {
    if (menu && !e.target.closest(".ca-menu")) { shut(); return; }
    if (e.defaultPrevented || e.button || String(getSelection()).length > 1) return;
    const p = pick(e.target); if (!p) return;
    const box = boxOf(p.el), name = nameOf("", box); lit = p.el; lit.classList.add("ca-on");
    menu = document.createElement("div"); menu.className = "ca-menu"; menu.setAttribute("role", "menu"); menu.setAttribute("aria-label", "What to do with this");
    const stays = !!p.el.closest("[data-stays], #smartgear-mount");      // readings of the body and the like: every button but COPY would send these words to the AI or to the web
    menu.innerHTML = `<p>${esc(p.txt)}</p>${stays ? `<p>These words stay on this PC.</p>` : ""}<div>${[["explain", "EXPLAIN"], ["ask", "ASK"], ["scout", "WHAT'S NEW"], ["search", "WEB SEARCH"], ["loud", "SAY IT"], ["copy", "COPY"]].filter(([k]) => !stays || k === "copy").map(([k, l]) => `<button type="button" role="menuitem" class="lo-b" data-ca="${k}">${l}</button>`).join("")}</div>`;
    (document.fullscreenElement || document.body).append(menu);
    const r = menu.getBoundingClientRect(); menu.style.left = Math.max(8, Math.min(innerWidth - r.width - 8, e.clientX + 6)) + "px"; menu.style.top = Math.max(8, Math.min(innerHeight - r.height - 8, e.clientY + 6)) + "px";
    menu.addEventListener("click", x => {
      const b = x.target.closest("[data-ca]"); if (!b) return; const t = p.txt.slice(0, 220), k = b.dataset.ca; shut();
      if (k === "explain") say(`Explain this from ${name || "the dashboard"} in plain words: ${t}`); else if (k === "ask") ask(`About “${t.slice(0, 120)}”: `); else if (k === "copy") copy(p.txt, "text");
      else if (k === "search") window.open("https://duckduckgo.com/?q=" + encodeURIComponent(t.slice(0, 160)), "_blank", "noopener");
      else if (k === "loud") say(`Read this aloud exactly: ${t}`); else if (k === "scout" && window.Lookouts && window.Lookouts.Scout) { goSee(document.getElementById("scout-mount")); window.Lookouts.Scout.go(t.replace(/[·|:].*$/, "").trim().split(" ").slice(0, 5).join(" ")); }      // eslint-disable-line no-undef
    });
  });
  addEventListener("keydown", e => { if (menu && e.key === "Escape") { e.stopPropagation(); shut(); } }, true);
  addEventListener("scroll", () => { if (menu) shut(); }, { passive: true, capture: true });

  // ── AUTOPILOT ──
  let auto = null, apBox = null;
  function draw() {
    const m = document.getElementById("core-mount"); if (!m || !auto) return;
    if (!apBox || !apBox.isConnected) { apBox = document.createElement("div"); apBox.className = "ap"; apBox.dataset.own = ""; { const row = m.querySelector(".st-row"); row ? row.before(apBox) : (m.querySelector(":scope > *") || m).append(apBox); } apBox.addEventListener("click", press); }
    const on = auto.mode !== "off"; apBox.classList.toggle("on", on);
    apBox.innerHTML = `<b>AUTOPILOT</b><span>${on ? esc(auto.says || "On: I don't stop for approvals.") : "Off: I ask before I send, delete, install or buy anything."} ${on ? "Passwords, codes and Windows' own questions stay yours." : ""}</span>`
      + [["task", "ONE TASK"], ["time", "30 MINUTES"], ["off", "ASK ME"]].map(([k, l]) => `<button type="button" class="lo-b" data-ap="${k}" aria-pressed="${auto.mode === k}">${l}</button>`).join("") + `<button type="button" class="lo-b" data-ap="pay" aria-pressed="${!!auto.pay}" title="Also skip the question before payments and before unlocking doors">PAY &amp; UNLOCK TOO</button>`;
  }
  async function press(e) {
    const b = e.target.closest("[data-ap]"); if (!b || !e.isTrusted) return; const k = b.dataset.ap;
    const r = await order("/api/autopilot", k === "pay" ? { mode: auto.mode === "off" ? "task" : auto.mode, pay: !auto.pay } : { mode: k, pay: k !== "off" && !!auto.pay });
    if (log("autopilot", r, r.ok ? { task: "on for one task", time: "on for 30 minutes", off: "off, I ask again" }[r.mode] || "" : "", "Not changed")) { auto = { ...auto, ...r }; draw(); }
  }
  addEventListener("bucs-msg", e => { const m = e.detail || {}; if (m.type === "autopilot") { auto = { ...auto, ...m }; draw(); } });
  const boot = () => { rows(); fetch("/api/autopilot").then(r => r.ok ? r.json() : null).then(d => { if (d) { auto = d; draw(); } }).catch(() => {}); setTimeout(rows, 2500); setTimeout(() => { rows(); draw(); }, 7000); };
  if (window.SectionShell) boot(); else addEventListener("bucs:sectionshell-ready", boot, { once: true });
  window.SectionTools = { rows, pick, MORE };
})();
