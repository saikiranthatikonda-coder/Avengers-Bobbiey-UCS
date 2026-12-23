/* BUCS website v9.20: command bar, SIDEKICK's orb and live stage, capability explorer, DOOM's quantum chip, sky layer.
   No dependencies. Demos are scripted and say so; everything pauses off-screen and respects reduced motion. */
(() => {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const wait = ms => new Promise(r => setTimeout(r, reduced ? Math.min(ms, 250) : ms));
  const seen = (el, cb, m = "0px") => el && new IntersectionObserver(es => cb(es[es.length - 1].isIntersecting), { rootMargin: m }).observe(el);
  const hash = n => { const x = Math.sin(n * 127.1) * 43758.5453; return x - Math.floor(x); };
  const CY = "#00d9ff", GR = "#2bd46f", OR = "#ff6b00", RD = "#ff5555";

  const { mount, army, AGENTS } = window.BucsOrb, ticks = [];      // assets/bucs-orb.js: the same orb as in the app
  const orbState = {};
  (function loop(ms) { if (!document.hidden) ticks.forEach(f => f((ms || 0) / 1000)); requestAnimationFrame(loop); })(0);
  $$("canvas[data-orb]").forEach(cv => { orbState[cv.dataset.orb] = mount(cv, { color: cv.dataset.color || CY, voice: cv.dataset.orb === "hero" ? "listen" : "" }); });

  /* ───────── command bar ───────── */
  const nav = $("#nav"), links = $("#cb-links"), pill = $(".cb-pill"), as = $$("a", links), prog = $("#hud-progress"), burger = $(".cb-menu");
  let active = null;
  const slide = a => { if (!a) { pill.style.opacity = 0; return; } pill.style.width = a.offsetWidth + "px"; pill.style.transform = `translateX(${a.offsetLeft}px)`; pill.style.opacity = 1; };
  const setMenu = v => { nav.classList.toggle("open", v); burger.setAttribute("aria-expanded", String(v)); };
  as.forEach(a => { a.addEventListener("pointerenter", () => slide(a)); a.addEventListener("focus", () => slide(a)); a.addEventListener("click", () => setMenu(false)); });
  links.addEventListener("pointerleave", () => slide(active));
  burger.addEventListener("click", () => setMenu(!nav.classList.contains("open")));
  addEventListener("keydown", e => { if (e.key === "Escape") setMenu(false); });
  document.addEventListener("click", e => { if (!nav.contains(e.target)) setMenu(false); });
  const secs = as.map(a => [$(a.getAttribute("href")), a]).filter(x => x[0]);
  function spy() {
    nav.classList.toggle("scrolled", scrollY > 30);
    if (prog) prog.style.transform = `scaleX(${clamp(scrollY / Math.max(1, document.documentElement.scrollHeight - innerHeight), 0, 1)})`;
    const mid = innerHeight * 0.42; let now = null;
    for (const [s, a] of secs) { const r = s.getBoundingClientRect(); if (r.top <= mid && r.bottom > mid) now = a; }
    if (now !== active) { if (active) active.classList.remove("on"); active = now; if (now) now.classList.add("on"); if (!links.matches(":hover")) slide(now); }
  }
  addEventListener("scroll", spy, { passive: true }); addEventListener("resize", () => { spy(); slide(active); }); spy();

  /* ───────── hero command line ───────── */
  const HERO = [["Jarvis, what's on today?", "JARVIS reads your agenda and answers", CY], ["Open Notepad and write my shopping list", "STARK uses your mouse and keyboard while you watch", OR],
    ["Doom, is anything exposed on my network?", "DOOM scans, then proposes a fix for you to approve", GR], ["Show me Tokyo in 3D", "HAWKEYE flies the map there", "#a78bfa"],
    ["What's new in AI this week?", "BLACK WIDOW searches, reads and sums it up", RD]];
  const ty = $("#hx-type"), who = $("#hx-who"); let heroOn = true;
  seen($("#top"), v => { heroOn = v; });
  if (ty && !reduced) (async () => {
    const st = orbState.hero;
    for (let i = 0; ; i = (i + 1) % HERO.length) {
      while (!heroOn || document.hidden) await wait(600);
      const [t, w, c] = HERO[i]; Object.assign(st, { voice: "listen", busy: false, color: c }); who.style.opacity = 0; who.style.setProperty("--c", c);
      for (let n = 1; n <= t.length; n++) { ty.textContent = t.slice(0, n); await wait(34); }
      Object.assign(st, { voice: "", busy: true }); await wait(420); who.textContent = w; who.style.opacity = 1; await wait(500); st.busy = false; st.voice = "speak"; await wait(2300);
    }
  })();

  /* ───────── SIDEKICK live stage ───────── */
  const I = {
    note: '<path d="M6 3h9l4 4v14H6z"/><path d="M9 11h7M9 15h7"/>', web: '<circle cx="11" cy="11" r="7"/><path d="M16.200 16.200L21 21"/>', send: '<path d="M21 3L3 10.500l7 3L13.500 21z"/><path d="M10 13.500L21 3"/>',
    cal: '<rect x="4" y="5" width="16" height="16" rx="2"/><path d="M4 10h16M8 3v4M16 3v4"/>', vol: '<path d="M4 9v6h4l5 4V5L8 9z"/><path d="M16.500 9a4 4 0 0 1 0 6M19 6.500a8 8 0 0 1 0 11"/>', stop: '<rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor"/>',
  };
  const sx = $("#sx");
  if (sx) {
    sx.innerHTML = `<div class="sx-desk glass"><span class="sx-tag">Scripted demo of a PC screen</span><div class="sx-win" id="sx-win"><header id="sx-h"></header><div class="sx-body" id="sx-b"></div></div>
      <svg class="sx-cur" id="sx-cur" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 2l15 11-7 1.200L8.500 21z" fill="#fff" stroke="#02060d" stroke-width="1.400"/></svg>
      <div class="sx-kick" id="sx-kick" style="--c:${CY}"><div class="sx-ask" id="sx-ask"><span id="sx-q"></span><div><button type="button" data-y="1">YES, GO</button><button type="button" data-y="0">NO</button></div></div>
        <div class="sx-card" aria-live="polite"><div class="sx-top"><span id="sx-st">READY</span><canvas id="sx-wave" width="236" height="40"></canvas></div><div class="sx-heard" id="sx-he">Just talk to me</div><div class="sx-say" id="sx-sa">Tap an icon below and I'll show you.</div><canvas class="orb" id="sx-orb" width="208" height="208" aria-hidden="true"></canvas></div></div></div>
      <div class="sx-dock" role="group" aria-label="Tell SIDEKICK what to do">${[["note", "Write a list", "#facc15"], ["web", "Look it up", CY], ["send", "Send a message", "#3b82f6"], ["cal", "Plan my day", "#a78bfa"], ["vol", "Turn it down", GR], ["stop", "Stop", RD]]
        .map(([k, l, c]) => `<button type="button" data-k="${k}" style="--c:${c};"><svg viewBox="0 0 24 24" style="color:${c}">${I[k]}</svg>${l}</button>`).join("")}</div>`;
    const el = id => $("#sx-" + id), win = el("win"), cur = el("cur"), body = el("b"), kick = el("kick"), desk = $(".sx-desk", sx), face = { color: CY };
    mount(el("orb"), face);
    let run = 0, answer = null, touched = false, wave = Array(26).fill(0.04), wt = 0;
    const st = (label, color, o = {}) => { el("st").textContent = label; kick.style.setProperty("--c", color); Object.assign(face, { color, voice: "", busy: false, ask: false }, o); };
    const say = t => { el("sa").textContent = t; };
    const wc = el("wave").getContext("2d");
    ticks.push(t => {
      if (t - wt < 0.05) return; wt = t;
      wave = wave.slice(1).concat(face.voice ? 0.2 + 0.75 * Math.abs(Math.sin(t * 7) * Math.sin(t * 2.3)) : 0.05);
      wc.clearRect(0, 0, 236, 40); wc.fillStyle = face.color;
      wave.forEach((v, i) => { wc.globalAlpha = 0.3 + 0.7 * i / 26; const h = Math.max(3, v * 36); wc.fillRect(i * 9 + 2, 20 - h / 2, 4, h); });
    });
    class Halt extends Error {}
    async function play(k) {
      const id = ++run, W = async ms => { await wait(ms); if (id !== run) throw new Halt(); };
      const hear = async t => { win.classList.remove("on"); el("ask").classList.remove("on"); st("LISTENING", GR, { voice: "listen" }); say(""); for (let i = 1; i <= t.length; i++) { el("he").textContent = "“" + t.slice(0, i) + "”"; await W(26); } await W(350); };
      const open = async (c, h, html) => { win.style.setProperty("--c", c); el("h").textContent = h; body.innerHTML = html; win.classList.add("on"); await W(520); };
      const go = async (target, tap = true) => { const a = target.getBoundingClientRect(), d = desk.getBoundingClientRect(); cur.style.transform = `translate(${a.left - d.left + Math.min(a.width * 0.6, 150)}px,${a.top - d.top + a.height * 0.55}px)`; await W(800); if (tap) { cur.classList.remove("tap"); void cur.getBoundingClientRect(); cur.classList.add("tap"); await W(260); } };
      const type = async (node, t) => { for (const ch of t) { node.append(ch); await W(30); } };
      const work = (n, t) => { st(`WORKING · STEP ${n}`, OR, { busy: true }); say(t); };
      const done = async t => { st("SPEAKING", CY, { voice: "speak" }); say(t); await W(2600); st("READY", CY); };
      $$(".sx-dock button", sx).forEach(b => b.classList.toggle("on", b.dataset.k === k));
      try {
        if (k === "stop") { win.classList.remove("on"); el("ask").classList.remove("on"); el("he").textContent = "“stop”"; st("STOPPED", RD); say("Stopped. Nothing else will happen until you say so."); await W(2200); st("READY", CY); }
        if (k === "note") { await hear("Open Notepad and write milk, eggs and bread"); work(1, "Opening Notepad"); await open("#facc15", "Notepad", ""); work(2, "Clicking the page"); await go(body); work(3, "Typing your list"); await type(body, "Shopping list\n• milk\n• eggs\n• bread"); await W(300);
          st("LISTENING", GR, { voice: "listen" }); el("he").textContent = "“oh, and butter”"; say("Adding butter"); await W(1000); work(4, "Adding butter"); await type(body, "\n• butter"); await done("Done. Your list has four things on it."); }
        if (k === "web") { await hear("Find a quiet place to work near me"); work(1, "Searching the web"); await open(CY, "Browser", '<span class="fld" id="sx-f"></span><span class="sk-l" style="--w:86%"></span><span class="sk-l" style="--w:64%"></span><span class="sk-l" style="--w:78%"></span><span class="sk-l" style="--w:52%"></span>');
          const f = $("#sx-f"); await go(f); await type(f, "quiet cafe to work from, open now"); work(2, "Reading the top pages"); const l = $$(".sk-l", body); for (const x of l) { await go(x, false); x.style.filter = "brightness(2.2)"; } await done("I compare what the pages say, tell you which one I'd pick, and show where I read it."); }
        if (k === "send") { await hear("Tell Sam I'm running ten minutes late"); work(1, "Writing the message"); await open("#3b82f6", "Messages", '<span class="fld">To <b>Sam</b></span><p id="sx-f" style="min-height:3.4em;margin-top:10px"></p><span class="sx-send" id="sx-go">Send</span>');
          const f = $("#sx-f"); await go(f); await type(f, "Running about ten minutes late, sorry!"); await go($("#sx-go"), false); st("NEEDS YOU", OR, { ask: true }); say("Ready to send. Shall I?"); el("q").textContent = "Send “Running about ten minutes late, sorry!” to Sam?"; el("ask").classList.add("on");
          answer = null; let waited = 0; while (answer === null) { await W(120); waited += 120; if (!touched && waited > 6000) answer = false; }
          el("ask").classList.remove("on"); if (answer) { await go($("#sx-go")); $("#sx-go").textContent = "Sent"; $("#sx-go").classList.add("done"); await done("Sent. Sam knows you're on the way."); } else await done("Okay, I haven't sent it. The draft is still there."); }
        if (k === "cal") { await hear("Plan my day around the rain"); work(1, "Reading your agenda and the forecast"); await open("#a78bfa", "Calendar", '<span class="ev">10:00 <b>Team call</b></span><span class="ev">13:00 <b>Site visit</b></span><span class="ev">16:00 <b>Review</b></span>');
          const e = $$(".ev", body); await go(e[1]); e[1].classList.add("hit"); await done("Rain is likely at one. Shall I ask to move the site visit to three?"); }
        if (k === "vol") { await hear("Turn it down a bit"); await open("#facc15", "Sound", '<div class="sx-vol" id="sx-v" style="--v:80%"></div>'); st("DONE INSTANTLY", GR); say("No AI needed for simple commands."); const v = $("#sx-v"); go(v, false).catch(() => {}); for (let x = 80; x >= 45; x--) { v.style.setProperty("--v", x + "%"); await W(16); } await W(1500); st("READY", CY); }
      } catch (e) { if (!(e instanceof Halt)) throw e; }
      return id === run;
    }
    sx.addEventListener("click", e => {
      const b = e.target.closest("[data-k]"), y = e.target.closest("[data-y]");
      if (b) { touched = true; play(b.dataset.k); } else if (y) { touched = true; answer = y.dataset.y === "1"; }
    });
    let auto = false;
    seen(desk, async v => { if (!v || auto || touched) return; auto = true; for (const k of ["note", "send"]) { await wait(600); if (touched || !(await play(k)) || touched) break; } }, "-25% 0px");
  }

  /* ───────── the agent army: pick an agent and watch the orb take its colour ───────── */
  const RT = [
    ["jarvis", "Where am I?", "Runs the conversation and answers from your live location.", "Answers aloud"],
    ["captain", "Plan my day around the rain", "Puts your agenda next to the hourly forecast.", "Asks before moving anything"],
    ["stark", "Sort my downloads by date", "Uses your mouse and keyboard, step by step, while you watch.", "Say stop at any time"],
    ["widow", "What's new in AI this week?", "Searches, opens the pages and compares what they say.", "Shows its sources"],
    ["hawkeye", "Anything dangerous near me?", "Checks quakes, storms, alerts and aircraft around you.", "Names the source of each alert"],
    ["hulk", "Why is my PC slow?", "Finds what is using your memory and processor.", "Suggests, you choose"],
    ["thor", "Read me the important mail", "Goes through the inbox and reads out what matters.", "Sending needs your yes"],
    ["vision", "Scan everything", "Reads every section at once and connects the dots.", "Suggests commands, you press them"],
    ["doom", "Is my network exposed?", "Scans ports, devices and sign-ins, and explains the evidence.", "Proposes a fix for you to approve"],
    ["bob", "Is anything broken?", "Watches BUCS itself and repairs what it safely can.", "Every repair is logged"],
  ];
  const rt = $("#rt");
  if (rt) {
    rt.innerHTML = `<div class="rt-ring">${army(RT.map(x => x[0]))}</div>
      <div class="rt-card glass" aria-live="polite"><p class="rt-q"></p><ol><li><b>Goes to</b><span class="rt-a"></span></li><li><b>What happens</b><span class="rt-d"></span></li><li><b>You stay in charge</b><span class="rt-s"></span></li></ol></div>`;
    const st = mount($("canvas", rt), { color: CY }), bs = $$("button", rt), ls = $$("line", rt), card = $(".rt-card", rt);
    let at = 0, held = false, vis = false, tm = 0;
    const pick = i => {
      at = i; const [k, q, d, s] = RT[i]; card.style.setProperty("--c", AGENTS[k]); Object.assign(st, { color: AGENTS[k], busy: true, voice: "" });
      bs.forEach((b, n) => { b.classList.toggle("on", n === i); b.setAttribute("aria-pressed", String(n === i)); }); ls.forEach((l, n) => l.classList.toggle("on", n === i));
      $(".rt-q", rt).textContent = "“" + q + "”"; $(".rt-a", rt).textContent = k === "widow" ? "BLACK WIDOW" : k.toUpperCase(); $(".rt-d", rt).textContent = d; $(".rt-s", rt).textContent = s;
      card.classList.remove("in"); void card.offsetWidth; card.classList.add("in"); clearTimeout(tm);
      tm = setTimeout(() => { st.busy = false; st.voice = "speak"; tm = setTimeout(() => { st.voice = ""; if (!held && vis && !reduced) pick((at + 1) % RT.length); }, 2600); }, 1100);
    };
    rt.addEventListener("click", e => { const b = e.target.closest("button"); if (b) { held = true; pick(bs.indexOf(b)); } });
    seen(rt, v => { const was = vis; vis = v; if (v && !was && !held) pick(at); }, "-15% 0px");
  }

  /* ───────── capability explorer ───────── */
  const EX = [
    ["Voice control", "hyperdrive", OR, '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>', "Say it and it's done. Simple commands run instantly; bigger ones become a task you can watch and stop.", "new tab, then go to github.com"],
    ["SIDEKICK Core", "core", "#4dffff", '<circle cx="12" cy="12" r="8"/><path d="M9.500 10.500v3M14.500 10.500v3M12 1v1.500M12 21.500V23M1 12h1.500M21.500 12H23"/>', "One face for all ten agents. Talk, type or tap one, and see who took the job.", "scan everything"],
    ["Command centre", "dashboard", CY, '<rect x="3" y="4" width="18" height="15" rx="2"/><path d="M3 9h18M10 9v10"/>', "Your agenda, mail, security, devices, news and weather in one live view.", "brief me"],
    ["Live Earth", "earth", "#3b82f6", '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>', "Satellite maps from orbit to street, with earthquakes, flights, weather and outages on top.", "show me Tokyo on the map"],
    ["Disaster watch", "disaster", RD, '<path d="M12 3l9.500 17h-19z"/><path d="M12 10v4M12 17v.200"/>', "Quakes, storms, fires and official alerts as they arrive, sized by severity.", "anything dangerous near me?"],
    ["World monitor", "osint", GR, '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/><path d="M12 12l6-6"/>', "Open data from around the world, every item with its source.", "what's moving in my region?"],
    ["India in detail", "regions", "#facc15", '<path d="M12 21s7-6.500 7-11a7 7 0 1 0-14 0c0 4.500 7 11 7 11z"/><circle cx="12" cy="10" r="2.500"/>', "Every state, and every Telangana district, with live weather, air and alerts.", "which district is hottest?"],
    ["AI radar", "frontier", "#c084fc", '<path d="M12 3l2.200 6.300L21 12l-6.800 2.700L12 21l-2.200-6.300L3 12l6.800-2.700z"/>', "The week's rising AI projects and models, each tagged with what it could do for you.", "what's new in AI this week?"],
    ["Routines", "forge", "#a78bfa", '<path d="M20 12a8 8 0 1 1-2.500-5.800M20 3v4h-4"/>', "Say it once and it keeps running, on your schedule.", "every weekday at 8, brief me"],
    ["Truth check", "truth", GR, '<path d="M12 3l8 3v6c0 5-3.500 8-8 9-4.500-1-8-4-8-9V6z"/><path d="M8.500 12l2.500 2.500 4.500-5"/>', "Shows how fresh every number is, and says so when a feed is down.", "can I trust the dashboard right now?"],
    ["Find anything", "nexus", CY, '<rect x="3" y="6" width="18" height="12" rx="3"/><path d="M7 10v4M7 12l3-2M7 12l3 2M14 10v4h3"/>', "Ctrl+K opens one box for every section, agent and command.", "@widow top headlines"],
  ];
  const ex = $("#ex");
  if (ex) {
    ex.innerHTML = `<div class="ex-dock" role="group" aria-label="Powers">${EX.map((x, i) => `<button type="button" data-i="${i}" style="--c:${x[2]}"><svg viewBox="0 0 24 24">${x[3]}</svg>${x[0]}</button>`).join("")}</div>
      <div class="ex-view"><div class="ex-card glass"><div class="ex-shot"></div><div class="ex-bar"></div><div class="ex-txt"><h3></h3><p></p><q></q></div></div></div>`;
    const card = $(".ex-card", ex), shot = $(".ex-shot", ex), bar = $(".ex-bar", ex), btn = $$("button", ex); let at = -1, held = false, inView = false;
    const show = i => {
      at = i; const [n, f, c, , d, q] = EX[i]; card.style.setProperty("--c", c); btn.forEach((b, k) => { b.classList.toggle("on", k === i); b.setAttribute("aria-pressed", String(k === i)); });
      let im = $(`img[data-f="${f}"]`, shot); if (!im) { im = new Image(); im.dataset.f = f; im.alt = `Screenshot: ${n} in the BUCS dashboard`; im.src = `assets/readme/${f}.jpg`; shot.append(im); void im.offsetWidth; }
      $$("img", shot).forEach(x => x.classList.toggle("on", x === im)); $("h3", card).textContent = n; $("p", card).textContent = d; $("q", card).textContent = q;
      bar.classList.remove("go"); if (!held && inView && !reduced) { void bar.offsetWidth; bar.classList.add("go"); }
      const dock = $(".ex-dock", ex); if (dock.scrollWidth > dock.clientWidth) dock.scrollTo({ left: btn[i].offsetLeft - dock.clientWidth / 2 + 60, behavior: "smooth" });
    };
    ex.addEventListener("click", e => { const b = e.target.closest("[data-i]"); if (b) { held = true; show(+b.dataset.i); } });
    bar.addEventListener("animationend", () => { if (!held && inView) show((at + 1) % EX.length); });
    seen(ex, v => { inView = v; if (v && at < 0) show(0); else if (v && !held) show(at); else bar.classList.remove("go"); }, "-15% 0px");
    if (matchMedia("(hover: hover)").matches && !reduced) {
      card.addEventListener("pointermove", e => { const r = card.getBoundingClientRect(); card.style.setProperty("--ry", ((e.clientX - r.left) / r.width - 0.5) * 7 + "deg"); card.style.setProperty("--rx", (0.5 - (e.clientY - r.top) / r.height) * 5 + "deg"); });
      card.addEventListener("pointerleave", () => { card.style.setProperty("--ry", "0deg"); card.style.setProperty("--rx", "0deg"); });
    }
  }

  /* ───────── DOOM's quantum chip: a 3×3 superconducting processor, drawn from scratch ───────── */
  const chip = $("#doom-emblem");
  if (chip) {
    const P = [], out = []; for (let y = 0; y < 3; y++) for (let x = 0; x < 3; x++) P.push([88 + x * 62, 88 + y * 62]);
    let pins = "", meander = "", links = "", q = "";
    for (let i = 0; i < 13; i++) { const a = 44 + i * 17.700; for (const [x, y, w, h] of [[a, 6, 7, 15], [a, 279, 7, 15], [6, a, 15, 7], [279, a, 15, 7]]) pins += `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="1.500"/>`; }
    P.forEach(([x, y], i) => { if (i % 3 < 2) links += `M${x + 15} ${y}h32`; if (i < 6) links += `M${x} ${y + 15}v32`; });
    // readout resonators: the wavy lines that lead each edge qubit out to the bond pads
    const wav = (x, y, dx, dy) => { let d = `M${x} ${y}`; for (let k = 0; k < 4; k++) d += dx ? `h${dx * 4}v${k % 2 ? -11 : 11}` : `v${dy * 4}h${k % 2 ? -11 : 11}`; return d + (dx ? `h${dx * 7}` : `v${dy * 7}`); };
    [0, 1, 2].forEach(k => { out.push(wav(P[k][0], P[k][1] - 15, 0, -1), wav(P[6 + k][0], P[6 + k][1] + 15, 0, 1), wav(P[k * 3][0] - 15, P[k * 3][1], -1, 0), wav(P[k * 3 + 2][0] + 15, P[k * 3 + 2][1], 1, 0)); });
    meander = out.join("");
    P.forEach(([x, y], i) => { q += `<path class="q" data-q="${i}" fill="#2bd46f" d="M${x - 4} ${y - 15}h8v11h11v8h-11v11h-8v-11h-11v-8h11z"/><circle cx="${x}" cy="${y}" r="2" fill="#02060d"/>`; });
    chip.innerHTML = `<svg viewBox="0 0 300 300" aria-hidden="true"><defs>
      <linearGradient id="qg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ffb86c"/><stop offset=".3" stop-color="#f2c14e"/><stop offset=".5" stop-color="#fff"/><stop offset=".62" stop-color="#f2c14e"/><stop offset="1" stop-color="#ff7a00"/></linearGradient>
      <linearGradient id="qd" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0d3a5a"/><stop offset=".45" stop-color="#071422"/><stop offset="1" stop-color="#0b2540"/></linearGradient>
      <linearGradient id="qs" x1="0" y1="0" x2="1" y2="1"><stop offset=".25" stop-color="#fff" stop-opacity="0"/><stop offset=".42" stop-color="#c8e6ff" stop-opacity=".2"/><stop offset=".5" stop-color="#fff" stop-opacity="0"/></linearGradient></defs>
      <g fill="url(#qg)">${pins}</g><rect x="18" y="18" width="264" height="264" rx="16" fill="url(#qg)"/><rect x="25" y="25" width="250" height="250" rx="11" fill="#02060d"/><rect x="31" y="31" width="238" height="238" rx="7" fill="url(#qd)" stroke="#1f6fa8"/>
      <g fill="none" stroke-linejoin="round" stroke-linecap="round"><path d="${meander}" stroke="#f2c14e" stroke-width="1.900"/><path d="${links}" stroke="#1f8a4c" stroke-width="4"/>
      <path class="w" d="${links}" stroke="#4dffff" stroke-width="2"/><path class="w" d="${meander}" stroke="#fff" stroke-width="1.700"/></g>${q}<rect x="31" y="31" width="238" height="238" rx="7" fill="url(#qs)"/></svg>`;
    const qs = $$(".q", chip), hint = $("#qx-hint"); let n = 0;
    chip.addEventListener("click", () => {
      const a = (n * 4 + 1) % 9, b = (n * 7 + 5) % 9 === a ? (a + 3) % 9 : (n * 7 + 5) % 9; n++;
      qs.forEach((e, i) => e.classList.toggle("on", i === a || i === b));
      hint.textContent = n % 2 ? `Qubits ${a + 1} and ${b + 1} are entangled: measure one and you know about the other` : `Now ${a + 1} and ${b + 1} share one state. Ask DOOM why that matters for encryption`;
    });
    if (!reduced) addEventListener("pointermove", e => { chip.style.setProperty("--qz", (e.clientX / innerWidth - 0.5) * 16 + "deg"); chip.style.setProperty("--qx", (0.5 - e.clientY / innerHeight) * 14 + "deg"); }, { passive: true });
  }

  /* ───────── sky: real-looking stars, then clouds you fall through on the way down ───────── */
  const cv = $("#sky"), orbit = $("#orbit");
  const gl = cv && !reduced && cv.getContext("webgl", { alpha: true, premultipliedAlpha: true, antialias: false, powerPreference: "low-power" });
  if (gl) {
    const phone = matchMedia("(pointer: coarse)").matches || innerWidth < 700, OCT = phone ? 4 : 5;
    const VS = "attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}";
    const FS = `precision highp float;uniform vec2 r;uniform float t,s,o;
float h(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*f*(f*(f*6.-15.)+10.);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
float fb(vec2 p){float a=.5,v=0.;for(int i=0;i<${OCT};i++){v+=a*n(p);p=mat2(1.6,1.2,-1.2,1.6)*p+7.3;a*=.5;}return v;}
vec4 star(vec2 u){vec3 c=vec3(0.);for(int k=0;k<2;k++){float g=k==0?70.:150.;vec2 q=u*g+vec2(0.,s*g*(k==0?.5:.25)),i=floor(q),f=fract(q)-.5;float z=h(i+float(k)*31.);
if(z>.94){vec2 off=vec2(h(i+3.),h(i+9.))*.6-.3;float d=length(f-off),m=(z-.94)*16.5;float tw=.75+.25*sin(t*(1.+z*3.)+z*90.);
c+=1.7*mix(vec3(.72,.84,1.),vec3(1.,.86,.72),h(i+5.))*m*tw*smoothstep(k==0?.16:.26,0.,d);}}
float milky=fb(vec2(u.x*1.5+u.y*1.2,u.y*3.-u.x*2.2)+3.)*exp(-pow((u.y*.8-u.x*.55-.05)*2.6,2.));c+=vec3(.16,.21,.34)*milky*.75;return vec4(c,max(max(c.r,c.g),c.b));}
void main(){vec2 u=(gl_FragCoord.xy-.5*r)/min(r.x,r.y);vec4 col=vec4(0.);
if(o<.5){float a=smoothstep(.34,.04,s);if(a>0.)col=star(u)*a;}
float band=smoothstep(.16,.36,s)*(1.-smoothstep(.62,.84,s));
if(band>0.){vec2 L=normalize(vec2(.6,.8));for(int k=0;k<3;k++){float z=fract(s*3.2+float(k)/3.),near=smoothstep(0.,.3,z)*(1.-smoothstep(.72,1.,z));
float sc=mix(2.6,.42,z);vec2 p=u*sc+vec2(t*.012+float(k)*13.1,s*1.6+float(k)*5.7);float w=fb(p*1.3+4.);vec2 q=p+(w-.5)*.35;float d=smoothstep(.42,.78,fb(q));
float l=clamp(.86+(d-smoothstep(.42,.78,fb(q+L*.3)))*.45,.5,1.);vec3 c=mix(vec3(.42,.52,.66),vec3(.97,.98,1.),l);float a=d*near*band*mix(.35,1.,smoothstep(.2,.8,length(u*vec2(.75,1.))))*.85;
col=vec4(c*a,a)+col*(1.-a);}}
gl_FragColor=col;}`;
    const sh = (ty, src) => { const x = gl.createShader(ty); gl.shaderSource(x, src); gl.compileShader(x); return x; };
    const pr = gl.createProgram(); gl.attachShader(pr, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(pr);
    if (gl.getProgramParameter(pr, gl.LINK_STATUS)) {
      gl.useProgram(pr); gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
      gl.enableVertexAttribArray(0); gl.bindAttribLocation(pr, 0, "p"); const loc = gl.getAttribLocation(pr, "p"); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
      const U = k => gl.getUniformLocation(pr, k), ur = U("r"), ut = U("t"), us = U("s"), uo = U("o"); let end = 1, cur = 0, last = 0, lastS = -1, slow = 0, q = 1;
      const size = () => { const stars = cur < 0.35, k = (stars ? Math.min(devicePixelRatio || 1, 1.500) : 0.5) * q, w = Math.round(innerWidth * k), h = Math.round(innerHeight * k); if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; gl.viewport(0, 0, w, h); } };
      const measure = () => { end = orbit ? Math.max(innerHeight, orbit.offsetTop + orbit.offsetHeight / 2 - innerHeight / 2) : document.documentElement.scrollHeight - innerHeight; };
      measure(); addEventListener("resize", measure); if ("ResizeObserver" in window) new ResizeObserver(measure).observe(document.body);
      ticks.push(t => {
        const to = clamp(scrollY / end, 0, 1); cur += (to - cur) * 0.12; const moving = Math.abs(to - cur) > 0.0004;
        if (cur > 0.86 && lastS > 0.86) return;                                  // below the clouds: nothing to draw
        if (!moving && t - last < 0.09) return;                                  // still: a slow drift is enough
        const t0 = performance.now(); last = t; lastS = cur; size(); cv.style.zIndex = cur < 0.34 ? -1 : 0;      // stars sit behind the planet, clouds in front
        gl.uniform2f(ur, cv.width, cv.height); gl.uniform1f(ut, t % 1000); gl.uniform1f(us, cur); gl.uniform1f(uo, cur > 0.34 ? 1 : 0); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); gl.drawArrays(gl.TRIANGLES, 0, 3);
        if (performance.now() - t0 > 24 && ++slow > 12 && q > 0.4) { q *= 0.7; slow = 0; }      // slow graphics: fewer pixels
      });
    }
  }
})();
