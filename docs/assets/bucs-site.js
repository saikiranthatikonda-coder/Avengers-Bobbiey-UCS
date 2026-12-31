/* BUCS website v10: command bar, HOMOSAPIEN × SUPER INTELLIGENCE, SIDEKICK's orb and live stage, capability explorer, DOOM's quantum chip, sky layer.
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
    ["Do I need an umbrella tomorrow?", "BUCS answers at once, without an AI", CY], ["Doom, is anything exposed on my network?", "DOOM scans, then proposes a fix for you to approve", GR], ["Show me Tokyo in 3D", "HAWKEYE flies the map there", "#a78bfa"],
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

  /* ───────── SIDEKICK's moods (v10.3): pictures drawn by the popup itself (tools/mood_pictures.py), sounds from the same notes (sidekick_mood.py) ───────── */
  const md = $("#md");
  if (md) {
    const NOTES = {"ask":[[660,660,0.08,0.9,0],[990,1000,0.13,0.9,0]],"boing":[[190,430,0.2,1,19]],"chirp":[[880,1320,0.05,0.8,0],[1175,1760,0.07,0.9,0]],"giggle":[[1050,1400,0.05,0.8,0],[1000,1320,0.05,0.8,0],[1100,1500,0.05,0.9,0],[1040,1380,0.05,0.7,0],[1180,1600,0.07,0.8,0]],"purr":[[118,132,0.95,1,24]],"tada":[[523,523,0.08,0.8,0],[659,659,0.08,0.8,0],[784,784,0.08,0.9,0],[1047,1055,0.24,1,0]],"yawn":[[420,700,0.25,0.6,0],[700,230,0.5,0.6,0]]};
    md.innerHTML = [["love", "Stroke it", "purr"], ["giggle", "Tickle it", "giggle"], ["dizzy", "Throw it", "boing"], ["dance", "Let it dance", "tada"], ["curious", "Wait beside it", "chirp"], ["proud", "It finished your task", "tada"], ["surprised", "It needs your yes", "ask"], ["asleep", "Leave it alone", "yawn"]].map(([f, t, n]) => `<button type="button" data-n="${n}"><img src="assets/moods/${f}.webp" width="205" height="205" loading="lazy" decoding="async" alt="SIDEKICK's face: ${f}"><span>${t}</span></button>`).join("");
    let ac = null;
    md.addEventListener("click", e => {
      const b = e.target.closest("[data-n]"); if (!b) return;
      b.classList.remove("hit"); void b.offsetWidth; b.classList.add("hit");
      const A = window.AudioContext || window.webkitAudioContext; if (!A) return; ac = ac || new A(); ac.resume();
      let t = ac.currentTime + 0.02;
      for (const [f0, f1, sec, vol, wob] of NOTES[b.dataset.n]) {
        const g = ac.createGain(); g.connect(ac.destination); g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(0.13 * vol, t + 0.006); g.gain.setValueAtTime(0.13 * vol, t + Math.max(0.007, sec - 0.03)); g.gain.linearRampToValueAtTime(0, t + sec);
        for (const [k, v] of [[1, 1], [2, 0.28]]) { const o = ac.createOscillator(), h = ac.createGain(); h.gain.value = v; o.frequency.setValueAtTime(f0 * k, t); o.frequency.linearRampToValueAtTime(f1 * k, t + sec); o.connect(h); h.connect(g); o.start(t); o.stop(t + sec); }
        if (wob) { const w = ac.createOscillator(), d = ac.createGain(); w.frequency.value = wob; d.gain.value = 0.05 * vol; w.connect(d); d.connect(g.gain); w.start(t + 0.01); w.stop(t + sec - 0.03); }
        t += sec;
      }
    });
  }

  /* ───────── HOMOSAPIEN × SUPER INTELLIGENCE: six senses around one face. The little scenes are scripted, the numbers are measured
     (tools/real_checks.py on GitHub's machines; THINK on a laptop, hotline.py) ───────── */
  const cx = $("#cx");
  if (cx) {
    const TAU = Math.PI * 2, GY = "#4a6a86", VI = "#a78bfa", YE = "#facc15";
    const box = (c, x, y, w, h, col, a = 1, r = 3) => { c.globalAlpha = a; c.fillStyle = col; c.beginPath(); c.roundRect(x, y, w, h, Math.min(r, w / 2, h / 2)); c.fill(); c.globalAlpha = 1; };
    const line = (c, x, y, w, h, col, r = 6, lw = 1.5) => { c.strokeStyle = col; c.lineWidth = lw; c.beginPath(); c.roundRect(x, y, w, h, r); c.stroke(); };
    const say = (c, s, x, y, col, size = 14, al = "left") => { c.font = `600 ${size}px Rajdhani,sans-serif`; c.textAlign = al; c.fillStyle = col; c.fillText(s, x, y); };
    const ease = v => { v = clamp(v, 0, 1); return v * v * (3 - 2 * v); };
    const SCENE = {
      listen(c, t, W, H) {                                              // a door, a fan, then a person
        const kind = u => { u = ((u % 7) + 7) % 7; return u < 0.8 ? 0 : u < 1.7 ? 1 : u < 3 ? 2 : u < 6.4 ? 3 : 0; }, n = Math.floor(W / 9), m = H * 0.56;
        let run = null; const runs = [];
        for (let i = 0; i < n; i++) {
          const k = Math.floor(t / 0.06) - (n - i), u = k * 0.06, v = kind(u), p = ((u % 7) + 7) % 7;
          const h = v === 1 ? Math.exp(-(p - 0.8) * 5) : v === 2 ? 0.2 + 0.08 * hash(k) : v === 3 ? 0.16 + 0.8 * Math.abs(Math.sin(u * 5.3) * Math.sin(u * 2.1 + 1)) : 0.03;
          box(c, i * 9 + 2, m - h * H * 0.34, 5, Math.max(4, h * H * 0.68), v === 3 ? GR : GY, v ? 1 : 0.5);
          if (!run || run.v !== v) runs.push(run = { v, a: i, b: i }); else run.b = i;
        }
        for (const r of runs) if (r.v && (r.b - r.a) * 9 > 56) say(c, ["", "A DOOR", "A FAN", "YOUR VOICE"][r.v], (r.a + r.b) / 2 * 9 + 5, 20, r.v === 3 ? GR : "#8fb4cf", 14, "center");
      },
      see(c, t, W, H) {                                                 // a letter and two cats, looked at from top to bottom
        const p = t % 6, y = ease(p / 1.8) * (H - 16) + 8, pw = Math.min(150, W * 0.38), x0 = W * 0.5 - pw - 18, x1 = W * 0.5 + 14;
        box(c, x0, 10, pw, H - 20, "#c8e6ff", 0.94, 8);
        [0.62, 0.86, 0.78, 0.5].forEach((w, i) => { const ly = 32 + i * (H - 56) / 4; box(c, x0 + 14, ly, (pw - 28) * w, 7, "#1f3a52", 0.85); if (y > ly + 4) line(c, x0 + 9, ly - 6, (pw - 28) * w + 10, 19, "#0083a8", 4, 2); });
        const cat = (x, s, name, flip) => {
          const g = H - 20; c.save(); c.translate(x, g); c.scale(flip ? -s : s, s); c.fillStyle = "#8fb4cf";
          c.beginPath(); c.ellipse(0, -22, 23, 22, 0, 0, TAU); c.fill(); c.beginPath(); c.arc(8, -54, 15, 0, TAU); c.fill();
          c.beginPath(); c.moveTo(-6, -60); c.lineTo(-3, -80); c.lineTo(9, -68); c.moveTo(10, -68); c.lineTo(20, -80); c.lineTo(23, -58); c.fill();
          c.strokeStyle = "#8fb4cf"; c.lineWidth = 7; c.lineCap = "round"; c.beginPath(); c.moveTo(-18, -8); c.quadraticCurveTo(-42, -6, -34, -34 - 5 * Math.sin(t * 2)); c.stroke(); c.restore();
          const top = g - 84 * s, bx = x - (flip ? 25 : 42) * s, bw = 67 * s;
          if (y > top + 20) { line(c, bx, top, bw, 86 * s, CY, 5, 2); say(c, name, bx, top - 6, CY, 14); }
        };
        cat(x1 + 42, 1.12, "cat 0.89", false); cat(x1 + 128, 0.9, "cat 0.83", true);
        if (p < 1.9) { const g = c.createLinearGradient(0, y - 26, 0, y); g.addColorStop(0, "rgba(0,217,255,0)"); g.addColorStop(1, "rgba(0,217,255,.5)"); c.fillStyle = g; c.fillRect(x0 - 10, y - 26, W * 0.5 + pw + 18 - x0, 26); box(c, x0 - 10, y, W * 0.5 + pw + 18 - x0, 2, CY); }
      },
      think(c, t, W, H) {                                               // real time: when does the first word come?
        const p = Math.min(t % 4.6, 3), L = 8, U = (W - 16) / 3, X = s => L + s * U;
        [1, 2].forEach(s => { box(c, X(s), 22, 1, H - 44, "#2a4a66"); say(c, s + " s", X(s), H - 6, "#8fb4cf", 13, "center"); });
        [["a program that has to start first", 1.6, 2.4, GY, 30], ["already on the line", 0.8, 1.7, VI, H * 0.5]].forEach(([n, a, b, col, y]) => {
          say(c, n, L, y + 6, col === GY ? "#8fb4cf" : "#fff", 15); box(c, L, y + 16, W - 16, 14, col, 0.16, 7); box(c, X(a), y + 16, (b - a) * U, 14, col, 0.35, 7);
          if (p > a) box(c, X(a), y + 16, (Math.min(p, b) - a) * U, 14, col, 1, 7);
        });
        box(c, X(p) - 1, 22, 2.5, H - 44, "#fff"); c.fillStyle = "#fff"; c.beginPath(); c.arc(X(p), 20, 5, 0, TAU); c.fill();
      },
      speak(c, t, W, H) {                                               // made in a quarter of a second, spoken in 2.6
        const p = t % 5, n = Math.floor(W / 8), made = clamp(p / 0.25, 0, 1), at = clamp((p - 0.45) / 2.6, 0, 1), m = H * 0.57;
        for (let i = 0; i < n; i++) { const u = i / n, h = (0.14 + 0.86 * Math.abs(Math.sin(u * 31) * Math.sin(u * 9 + 0.6))) * (u > 0.44 && u < 0.5 ? 0.08 : 1) * Math.sin(Math.PI * clamp(u * 1.04, 0.03, 0.97)) ** 0.4; if (u < made) box(c, i * 8 + 2, m - h * H * 0.32, 4.5, Math.max(4, h * H * 0.64), "#4dffff", u < at ? 1 : 0.26); }
        say(c, p < 0.45 ? "made" : at < 1 ? `speaking · ${(at * 2.6).toFixed(1)} of 2.6 s` : "2.6 s of speech", W / 2, 18, p < 0.45 ? "#fff" : "#4dffff", 15, "center");
      },
      act(c, t, W, H) {                                                 // the same five steps twice: real speed, then a hundred times slower
        const p = t % 8, slow = p > 1.9, d = slow ? clamp((p - 2.5) / 4, 0, 1) * 5 : p > 0.7 ? 5 : 0, w = Math.min(300, W - 16), x = (W - w) / 2, rh = (H - 42) / 3;
        say(c, slow ? "a hundred times slower" : "real speed", W / 2, 16, slow ? "#8fb4cf" : "#fff", 15, "center");
        [["Name", "Asha Rao"], ["Email", "asha@example.com"], ["City", "Chennai"]].forEach(([k, v], i) => {
          const y = 26 + i * rh, on = d > i, now = slow && d > i && d < i + 1, ww = i === 2 ? w * 0.48 : w; box(c, x, y, ww, rh - 8, "#071c30", 1, 7); line(c, x, y, ww, rh - 8, now ? OR : on ? "#7a4a22" : "#1f4a6a", 7, now ? 2.5 : 1.2);
          say(c, on ? v.slice(0, slow ? Math.ceil(clamp(d - i, 0, 1) * v.length) : 99) : k, x + 12, y + rh / 2 + 1, on ? "#fff" : "#6b94b4", 15); });
        const y = 26 + 2 * rh, tick = d > 3, sv = d > 4, tx = x + w * 0.54, bx = x + w * 0.74, bw = w * 0.26;
        line(c, tx, y + rh / 2 - 13, 18, 18, slow && tick && !sv ? OR : "#1f6fa8", 4, 2); if (tick) { c.strokeStyle = OR; c.lineWidth = 3; c.lineCap = "round"; c.beginPath(); c.moveTo(tx + 4, y + rh / 2 - 4); c.lineTo(tx + 8, y + rh / 2); c.lineTo(tx + 15, y + rh / 2 - 10); c.stroke(); }
        box(c, bx, y, bw, rh - 8, sv ? "#22c55e" : "#1f4a6a", 1, 7); say(c, sv ? "Saved" : "Save", bx + bw / 2, y + rh / 2 + 1, "#fff", 15, "center");
      },
      home(c, t, W, H) {                                                // the lights go at once, the door waits for a yes
        const p = t % 8, off = p > 1, ask = p > 3, yes = p > 5.2, m = W / 2, g = H - 12, hw = Math.min(250, W * 0.7), x = m - hw / 2, top = H * 0.42;
        c.strokeStyle = "#8fb4cf"; c.lineWidth = 2.5; c.lineJoin = "round"; c.beginPath(); c.moveTo(x - 14, top); c.lineTo(m, H * 0.13); c.lineTo(x + hw + 14, top); c.moveTo(x, top - 7); c.lineTo(x, g); c.lineTo(x + hw, g); c.lineTo(x + hw, top - 7); c.stroke();
        const win = (wx, lit, n) => { c.save(); if (lit) { c.shadowColor = YE; c.shadowBlur = 22; } box(c, wx, top + 14, 44, 30, lit ? YE : "#0b2540", 1, 4); c.restore(); line(c, wx, top + 14, 44, 30, "#8fb4cf", 4, 1.2); say(c, n, wx + 22, top + 60, lit ? YE : "#6b94b4", 13, "center"); };
        win(x + 16, true, "living room"); win(x + hw * 0.36, !off, "kitchen"); const dx = x + hw - 62;
        box(c, dx, top + 14, yes ? 18 : 40, g - top - 14, yes ? "#b8752a" : "#5a3a1a", 1, 3); line(c, dx, top + 14, 40, g - top - 14, ask && !yes ? OR : yes ? GR : "#8fb4cf", 3, ask ? 2.5 : 1.2);
        if (ask) { const a = yes ? 1 : 0.65 + 0.35 * Math.sin(t * 6); const px = Math.min(x + hw + 2, W - 66); box(c, px, top - 30, 64, 26, yes ? GR : OR, a, 13); say(c, yes ? "YES" : "YES?", px + 32, top - 12, "#02060d", 15, "center"); }
        say(c, yes ? "the door opens after your yes" : ask ? "unlock the front door?" : off ? "the kitchen lights are off" : "", m, 14, "#fff", 15, "center");
      },
    };
    const CX = [
      ["listen", "LISTEN", GR, '<path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM6 11a6 6 0 0 0 12 0M12 17v4M9 21h6"/>', "Knows your voice from a slammed door and writes down what you say.", "Silero VAD · Whisper", "Jarvis, any meetings today?", "1.00", "out of 1 for a spoken sentence. Two seconds of plain noise got 0.05."],
      ["see", "SEE", CY, '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>', "Reads your screen, letters and photos, and only while you switch it on.", "PaddleOCR · YOLO", "What does this letter want from me?", "0.13 s", "to read a picture of text without a mistake. The slowest machine took 0.28\u00a0s."],
      ["think", "THINK", VI, '<circle cx="12" cy="12" r="3.4"/><path d="M12 3v3.2M12 17.8V21M3 12h3.2M17.8 12H21M5.8 5.8l2.3 2.3M15.9 15.9l2.3 2.3M18.2 5.8l-2.3 2.3M8.1 15.9l-2.3 2.3"/>', "The AI is on the line before you ask. Offline, your own model answers.", "Claude · Ollama", "Which of these two offers is better?", "0.8 s", "to the first word at best, 1.7\u00a0s at most. It used to be 1.6 to 2.4\u00a0s."],
      ["speak", "SPEAK", "#4dffff", '<path d="M4 10v4h4l5 4V6l-5 4H4zM16.5 9a4.5 4.5 0 0 1 0 6M19 6.5a8 8 0 0 1 0 11"/>', "Answers in a natural voice that is made on your own computer.", "Piper · CosyVoice", "Good morning. Brief me.", "0.25 s", "to make 2.6 seconds of speech, offline. A busy laptop took 1\u00a0s."],
      ["act", "ACT", OR, '<path d="M5 3.5l14.5 7.6-6.2 1.9-2.6 6zM13.4 13.4l5 5.6"/>', "Opens your programs by name, presses their buttons and fills in web pages.", "Playwright MCP · Windows controls", "Put Asha in Name, then press Save", "0.04 s", "for five steps in a real Windows program. Plain commands need no AI at all."],
      ["home", "HOME", YE, '<path d="M3 11.2L12 3.500l9 7.700M5.400 9.600V20.500h13.200V9.600M10 20.500v-6h4v6"/>', "Lights, locks and sensors by plain sentences. No door without your yes.", "Home Assistant", "Turn off the kitchen lights", "0.007 s", "until BUCS knows that something changed in Home Assistant."],
    ];
    const card = (x, i) => `<button type="button" class="cx-s" data-i="${i}" style="--c:${x[2]}"><svg viewBox="0 0 24 24" aria-hidden="true">${x[3]}</svg><b>${x[1]}</b><span>${x[4]}</span><small>${x[5]}</small></button>`;
    cx.innerHTML = `<canvas class="cx-cv" aria-hidden="true"></canvas><div class="cx-col">${CX.slice(0, 3).map(card).join("")}</div>
      <div class="cx-c"><canvas class="cx-o" width="420" height="420" aria-hidden="true"></canvas><p class="cx-q"></p><canvas class="cx-st" aria-hidden="true"></canvas><p class="cx-n"></p><p class="cx-l"></p><p class="cx-d"></p></div>
      <div class="cx-col">${CX.slice(3).map((x, i) => card(x, i + 3)).join("")}</div>`;
    const face = mount($(".cx-o", cx), { color: GR }), bs = $$(".cx-s", cx), mid = $(".cx-c", cx), stage = $(".cx-st", cx), sc = stage.getContext("2d"), wires = $(".cx-cv", cx), wc = wires.getContext("2d");
    let at = 0, held = false, vis = false, t0 = 0, tm = 0, ways = [], dirty = true;
    const lay = () => {                                                 // where the lines run: from each sense to the orb
      const k = Math.min(devicePixelRatio || 1, 2), r = cx.getBoundingClientRect(), o = $(".cx-o", cx).getBoundingClientRect(), s = stage.getBoundingClientRect();
      const ox = o.left - r.left + o.width / 2, oy = o.top - r.top + o.height / 2, R = o.width * 0.41, wide = getComputedStyle(cx).gridTemplateColumns.split(" ").length > 1;
      Object.assign(wires, { width: r.width * k, height: r.height * k }); wc.setTransform(k, 0, 0, k, 0, 0); Object.assign(stage, { width: s.width * k, height: s.height * k }); sc.setTransform(k, 0, 0, k, 0, 0);
      ways = !wide ? [] : bs.map((b, i) => { const q = b.getBoundingClientRect(), L = i < 3, x = (L ? q.right : q.left) - r.left, y = q.top - r.top + q.height / 2, a = (L ? Math.PI : 0) + (L ? -1 : 1) * [-0.62, 0, 0.62][i % 3], ex = ox + Math.cos(a) * R, ey = oy + Math.sin(a) * R, d = Math.abs(ex - x) * 0.55; return [x, y, x + (L ? d : -d), y, ex - (L ? d : -d) * 0.7, ey, ex, ey]; });
      dirty = false;
    };
    const along = (w, u) => { const v = 1 - u; return [0, 1].map(i => v * v * v * w[i] + 3 * v * v * u * w[2 + i] + 3 * v * u * u * w[4 + i] + u * u * u * w[6 + i]); };
    const show = t => {
      if (dirty) lay();
      const W = stage.clientWidth, H = stage.clientHeight; if (!t0) t0 = t;
      sc.clearRect(0, 0, W, H); SCENE[CX[at][0]](sc, reduced ? 5.4 : t - t0, W, H);
      wc.clearRect(0, 0, cx.clientWidth, cx.clientHeight);
      ways.forEach((w, i) => {
        const on = i === at, c = CX[i][2]; wc.strokeStyle = c; wc.globalAlpha = on ? 0.9 : 0.26; wc.lineWidth = on ? 2 : 1.3; wc.beginPath(); wc.moveTo(w[0], w[1]); wc.bezierCurveTo(...w.slice(2)); wc.stroke();
        for (let k = 0; on && k < 5; k++) { let u = ((reduced ? 0 : t * 0.75) + k / 5) % 1; if (i === 3 || i === 4) u = 1 - u; const [x, y] = along(w, u); wc.globalAlpha = Math.sin(Math.PI * u); const g = wc.createRadialGradient(x, y, 0, x, y, 11); g.addColorStop(0, "#fff"); g.addColorStop(0.3, c); g.addColorStop(1, c + "00"); wc.fillStyle = g; wc.fillRect(x - 11, y - 11, 22, 22); }
        wc.globalAlpha = 1;
      });
    };
    const pick = i => {
      at = i; t0 = 0; const [k, , c, , d, , q, n, l] = CX[i]; mid.style.setProperty("--c", c);
      Object.assign(face, { color: c, voice: k === "listen" || k === "speak" ? k : "", busy: k === "think" || k === "act", ask: false });
      bs.forEach((b, j) => { b.classList.toggle("on", j === i); b.setAttribute("aria-pressed", String(j === i)); });
      $(".cx-q", cx).textContent = "“" + q + "”"; $(".cx-n", cx).textContent = n; $(".cx-l", cx).textContent = l; $(".cx-d", cx).textContent = d;
      mid.classList.remove("in"); void mid.offsetWidth; mid.classList.add("in"); clearTimeout(tm);
      if (reduced) requestAnimationFrame(ms => show(ms / 1000)); else tm = setTimeout(() => { if (!held && vis) pick((at + 1) % 6); }, 8000);
    };
    cx.addEventListener("click", e => { const b = e.target.closest("[data-i]"); if (b) { held = true; pick(+b.dataset.i); } });
    addEventListener("resize", () => { dirty = true; if (reduced && vis) requestAnimationFrame(ms => show(ms / 1000)); }); if ("ResizeObserver" in window) new ResizeObserver(() => { dirty = true; }).observe(cx);
    if (!reduced) ticks.push(t => { if (vis) show(t); });
    seen(cx, v => { const was = vis; vis = v; if (v && !was) { dirty = true; pick(at); } }, "-12% 0px");
  }

  /* ───────── the army in your pocket (v10.3): six powers around a phone. The phone is a scripted example of the real app (android/);
     the times were measured on a laptop; the phone's own AI is tested by .github/workflows/android.yml ───────── */
  const pk = $("#pk");
  if (pk) {
    const me = t => `<p class="pk-me">${t}</p>`, it = (n, c, t) => `<p class="pk-it" style="--c:${c}"><small>${n}</small>${t}</p>`, OUT = [["jarvis", 50, 4], ["captain", 20, 17], ["widow", 80, 17], ["stark", 17, 38], ["hawkeye", 83, 38], ["hulk", 17, 62], ["doom", 83, 62], ["thor", 20, 83], ["bob", 80, 83], ["vision", 50, 96]];
    const PK = [
      ["SAY IT, DONE", GR, '<path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM6 11a6 6 0 0 0 12 0M12 17v4"/>', "Open it, close it, go back, make it bigger. Small orders are done before you look up.", "0.02 to 0.16 s, without any AI", 0, me("Open the calendar") + it("JARVIS", CY, "Here's the calendar.") + me("Okay, close it") + it("JARVIS", CY, "Closed the agenda.")],
      ["ONE GOAL, TEN MINDS", CY, '<circle cx="12" cy="12" r="3"/><circle cx="4" cy="6" r="1.600"/><circle cx="20" cy="6" r="1.600"/><circle cx="4" cy="18" r="1.600"/><circle cx="20" cy="18" r="1.600"/><path d="M5.500 7l4 3M18.500 7l-4 3M5.500 17l4-3M18.500 17l-4-3"/>', "Launch the whole Agent Army. Every agent reads its own live data and VISION merges it.", "every fact with its source", 1, `<div class="pk-army"><svg viewBox="0 0 100 100" preserveAspectRatio="none">${OUT.map(([k, x, y], i) => `<line x1="${x}" y1="${y}" x2="50" y2="50" style="--c:${AGENTS[k]};--i:${i}"/>`).join("")}</svg>${OUT.map(([k, x, y], i) => `<b style="left:${x}%;top:${y}%;--c:${AGENTS[k]};--i:${i}">${k === "widow" ? "BLACK WIDOW" : k.toUpperCase()}</b>`).join("")}</div>`],
      ["AN AI OF ITS OWN", "#a78bfa", '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9.500 9.500h5v5h-5zM9 6V3M15 6V3M9 21v-3M15 21v-3M6 9H3M6 15H3M21 9h-3M21 15h-3"/>', "Give your phone its own AI model, once. It explains, writes and translates with no internet, even in flight mode.", "what you write stays on the phone", 0, `<div class="pk-tiles"><b>FLIGHT MODE ON</b><b>PC OFF</b></div>` + me("Why is the sky blue?") + it("AI ON THIS PHONE", "#a78bfa", "Air scatters blue sunlight more than red, so blue reaches your eyes from every side.")],
      ["EVERY SECTION", "#4dffff", '<rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><rect x="14" y="14" width="6" height="6" rx="1"/>', "Maps, threats, agenda, devices, news: 64 sections, drawn by the app itself, live from your PC.", "64 sections, native", 0, `<div class="pk-tiles">${["Mission Swarm", "Global Map", "Threats", "Agenda", "Weather", "Devices", "World Feed", "Radar"].map(x => `<b>${x}</b>`).join("")}</div>`],
      ["YOUR YES COUNTS", OR, '<path d="M12 3l8 3v6c0 4.500-3.200 8-8 9-4.800-1-8-4.500-8-9V6z"/><path d="M8.500 12l2.500 2.500 4.500-5"/>', "BUCS asks before it sends or deletes. Answer from wherever you are.", "only phones you approved at the PC", 0, `<div class="pk-ask"><small>NEEDS YOUR YES</small>Send the order form to Asha?<div><b>YES, DO IT</b><i>NO</i></div></div>` + it("JARVIS", CY, "I filled in the form. It is ready to go.")],
      ["ONE STOP", RD, '<rect x="4" y="4" width="16" height="16" rx="4"/><path d="M9.500 9.500h5v5h-5z"/>', "One press ends whatever is running: the mouse, a task, the voice.", "no approval needed", 0, it("JARVIS", CY, "Sorting your downloads, step 4 of 9") + `<div class="pk-stop">■ STOP</div>` + it("BUCS", RD, "Stopped: Computer Use.")],
    ];
    const card = (x, i) => `<button type="button" class="cx-s" data-i="${i}" style="--c:${x[1]}"><svg viewBox="0 0 24 24" aria-hidden="true">${x[2]}</svg><b>${x[0]}</b><span>${x[3]}</span><small>${x[4]}</small></button>`;
    pk.innerHTML = `<div class="cx-col">${PK.slice(0, 3).map(card).join("")}</div><div class="pk-ph" aria-hidden="true"><div class="pk-top"><b>BUCS</b><i>LIVE</i></div><canvas width="320" height="320"></canvas><div class="pk-in"></div><div class="pk-bar">Ask or order anything…</div><div class="pk-nav">${["TALK", "SECTIONS", "ARMY", "PHONE", "LINK"].map(x => `<i>${x}</i>`).join("")}</div></div><div class="cx-col">${PK.slice(3).map((x, i) => card(x, i + 3)).join("")}</div>`;
    const ph = $(".pk-ph", pk), st = mount($("canvas", pk), { color: GR }), bs = $$(".cx-s", pk), tabs = $$(".pk-nav i", pk), NAV = [0, 2, 1, 1, 0, 0];
    let at = 0, held = false, vis = false, tm = 0;
    const pick = i => {
      at = i; const x = PK[i]; ph.style.setProperty("--c", x[1]); ph.classList.toggle("army", !!x[5]); $(".pk-in", pk).innerHTML = x[6];
      Object.assign(st, { color: x[1], voice: i === 0 ? "listen" : "", busy: i === 1 || i === 2, ask: i === 4 });
      bs.forEach((b, n) => { b.classList.toggle("on", n === i); b.setAttribute("aria-pressed", String(n === i)); }); tabs.forEach((t, n) => t.classList.toggle("on", n === NAV[i]));
      ph.classList.remove("in"); void ph.offsetWidth; ph.classList.add("in"); clearTimeout(tm); if (!reduced) tm = setTimeout(() => { if (!held && vis) pick((at + 1) % PK.length); }, 5200);
    };
    pk.addEventListener("click", e => { const b = e.target.closest("[data-i]"); if (b) { held = true; pick(+b.dataset.i); } });
    seen(pk, v => { const was = vis; vis = v; if (v && !was) pick(at); }, "-12% 0px");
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
    ["The core", "core", "#4dffff", '<circle cx="12" cy="12" r="8"/><path d="M9.500 10.500v3M14.500 10.500v3M12 1v1.500M12 21.500V23M1 12h1.500M21.500 12H23"/>', "Six senses around one face, the conversation, running work, and what waits for your yes.", "what can you do right now?"],
    ["Tactical analysis", "tactical", OR, '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4.500"/><path d="M12 1.500v5M12 17.500v5M1.500 12h5M17.500 12h5"/>', "What changed since you last looked, what matters, your options and your next moves. Write down a plan, and tripwires speak up when something it rests on no longer holds.", "what changed since I last looked?"],
    ["Movement patterns", "movement", "#4dffff", '<path d="M3 17c4 0 4-10 9-10s4 8 9 5"/><circle cx="3" cy="17" r="1.500"/><path d="M18 9l3.500 3-4 2.500"/>', "Plays the aircraft of the last hours again and points out possible orbits, and holding patterns near you. Storms, satellites and ships too, with every estimate marked as one.", "what is circling?"],
    ["82 futures", "futures", CY, '<path d="M2 12h5c4 0 5-7 15-8M7 12c5 0 6-2 15-2M7 12c5 0 6 3 15 3M7 12c4 0 5 8 15 8"/>', "Two weather centres calculate the next two days 82 times. BUCS draws every run and counts in how many of them your plan works, and what ends the others.", "best time for a run tomorrow"],
    ["Sky window", "skywindow", "#818cf8", '<circle cx="12" cy="12" r="9"/><path d="M3.500 15c5-3 12-3 17 0"/><path d="M8 6l.600 1.400L10 8l-1.400.600L8 10l-.600-1.400L6 8l1.400-.600zM15.500 8.500v.200M13 11.500v.200M17 12v.200"/>', "The planets, the stars, the Moon and the ISS over your place, worked out on your own PC. On a phone, point it at the sky.", "what's in the sky tonight?"],
    ["Day film", "dayfilm", "#f2c14e", '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 5v14M17 5v14M3 9.500h4M3 14.500h4M17 9.500h4M17 14.500h4M11 10l3 2-3 2z"/>', "Your day, week or year as a short film with its own music. Every number is counted from real records, and nothing leaves your device until you share it.", "make a film of my day"],
    ["Seven AI powers", "intelligence", "#c084fc", '<path d="M12 3a6 6 0 0 0-3.500 10.900V17h7v-3.100A6 6 0 0 0 12 3zM9.500 20.500h5M12 7v3l2 1.500"/>', "Extraordinary intelligence. Answers where every sentence keeps its source, odds counted from up to 82 weather runs, the weak point of your day, and a search through your own files.", "what is the weak point of my day?"],
    ["Smart devices", "smartgear", GR, '<circle cx="12" cy="12" r="6"/><path d="M9 6.500 9.500 2h5l.500 4.500M9 17.500l.500 4.500h5l.500-4.500M9 12h1.500l1-2 1.500 4 1-2h1"/>', "Rings, watches, headsets, glasses, scales. Of 73 kinds BUCS shows how to connect 65, and why it can't connect the other 8. Your readings stay on your PC.", "how do I connect my Oura ring?"],
    ["Everyday things", "things", "#facc15", '<path d="M12 14v7M8 21h8"/><circle cx="12" cy="8" r="6"/><path d="M12 8V2M12 8l5 3M12 8l-5 3"/>', "The fan, the old TV, the washing machine, the boiler. An infrared box presses the remotes, a plug that measures power tells when the machine is done, a label knows the manual.", "is the washing machine done?"],
    ["Voice control", "hyperdrive", OR, '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>', "Say it and it's done. \"Open the calendar\", \"okay, close it\": small orders run at once, without an AI. Bigger ones become a task you can watch and stop.", "new tab, then go to github.com"],
    ["Mission Swarm", "swarm", "#4dffff", '<circle cx="12" cy="12" r="3"/><circle cx="12" cy="3.500" r="1.500"/><circle cx="19.500" cy="8" r="1.500"/><circle cx="19.500" cy="16" r="1.500"/><circle cx="12" cy="20.500" r="1.500"/><circle cx="4.500" cy="16" r="1.500"/><circle cx="4.500" cy="8" r="1.500"/>', "One goal, ten minds, one answer. Each agent reads its own live data at the same moment, and every fact names its source.", "plan my next 24 hours"],
    ["Free AI models", "models", "#a78bfa", '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9.500 9.500h5v5h-5zM9 6V2.500M15 6V2.500M9 21.500V18M15 21.500V18M6 9H2.500M6 15H2.500M21.500 9H18M21.500 15H18"/>', "29 free models for your own PC, one press each, with maker, licence and size. No internet needed once they are there.", "open the model library"],
    ["Watchtower", "watch", GR, '<path d="M9 21l1.500-10h3L15 21M7 21h10M8 11h8l-1-4H9zM12 7V4M4 6l3 2M20 6l-3 2"/>', "A page, a price, a site, a release: watched day and night, also with the browser closed. You hear only what changed.", "tell me when example.com changes"],
    ["Signal scout", "scout", "#818cf8", '<circle cx="12" cy="17" r="2"/><path d="M8 13.500a5.500 5.500 0 0 1 8 0M5 10.500a10 10 0 0 1 14 0M2 7.500a14.500 14.500 0 0 1 20 0"/>', "What people said and built about any topic in the last 30 days, from nine open sources, every line with its link.", "scout solar panels for the last week"],
    ["136 apps", "links", OR, '<path d="M9 12a4 4 0 0 1 4-4h3a4 4 0 0 1 0 8h-1M15 12a4 4 0 0 1-4 4H8a4 4 0 0 1 0-8h1"/>', "WhatsApp Business, Telegram, Slack, Notion, Jira, n8n, Jellyfin, Stripe, any MCP server. Keys stay on your PC.", "send dinner is ready to Telegram"],
    ["Screens and printers", "screens", "#4dffff", '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>', "Samsung, LG, Sony, Android TV, Chromecast, network printers and your own monitors. Only the buttons your device really has, and each one waits for its answer.", "volume of the living room TV to 20"],
    ["Command centre", "dashboard", CY, '<rect x="3" y="4" width="18" height="15" rx="2"/><path d="M3 9h18M10 9v10"/>', "Your agenda, mail, security, devices, news and weather in one live view.", "brief me"],
    ["Live Earth", "earth", "#3b82f6", '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>', "The real planet with today's clouds, city lights and live events. Zoom in and you dive to street level.", "show me Tokyo on the map"],
    ["Disaster watch", "disaster", RD, '<path d="M12 3l9.500 17h-19z"/><path d="M12 10v4M12 17v.200"/>', "Quakes, storms, fires and official alerts as they arrive, sized by severity.", "anything dangerous near me?"],
    ["World monitor", "osint", GR, '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/><path d="M12 12l6-6"/>', "Open data from around the world, every item with its source.", "what's moving in my region?"],
    ["India in detail", "regions", "#facc15", '<path d="M12 21s7-6.500 7-11a7 7 0 1 0-14 0c0 4.500 7 11 7 11z"/><circle cx="12" cy="10" r="2.500"/>', "Every state, and every Telangana district, with live weather, air and alerts.", "which district is hottest?"],
    ["AI radar", "frontier", "#c084fc", '<path d="M12 3l2.200 6.300L21 12l-6.800 2.700L12 21l-2.200-6.300L3 12l6.800-2.700z"/>', "The week's rising AI projects and models, each tagged with what it could do for you.", "what's new in AI this week?"],
    ["Routines", "forge", "#a78bfa", '<path d="M20 12a8 8 0 1 1-2.500-5.800M20 3v4h-4"/>', "Say it once and it keeps running, on your schedule.", "every weekday at 8, brief me"],
    ["Truth check", "truth", GR, '<path d="M12 3l8 3v6c0 5-3.500 8-8 9-4.500-1-8-4-8-9V6z"/><path d="M8.500 12l2.500 2.500 4.500-5"/>', "Shows how fresh every number is, and says so when a feed is down.", "can I trust the dashboard right now?"],
    ["Agent mind", "mind", "#4dffff", '<path d="M9 4a3 3 0 0 0-3 3 3 3 0 0 0-1.500 5.500A3 3 0 0 0 7 17a2.500 2.500 0 0 0 5 .500V6a2.500 2.500 0 0 0-3-2zM15 4a3 3 0 0 1 3 3 3 3 0 0 1 1.500 5.500A3 3 0 0 1 17 17a2.500 2.500 0 0 1-5 .500"/>', "See what the team knows right now, which sections an answer read, and how many milliseconds it took.", "what do you know about today?"],
    ["One search box", "nexus", CY, '<rect x="3" y="6" width="18" height="12" rx="3"/><path d="M7 10v4M7 12l3-2M7 12l3 2M14 10v4h3"/>', "Ctrl+K opens one box for every section, agent and command.", "@widow top headlines"],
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
      hint.textContent = n % 2 ? `Cells ${a + 1} and ${b + 1} are linked: measure one and you know about the other` : `Now ${a + 1} and ${b + 1} act as one. Ask DOOM why that matters for your passwords`;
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
