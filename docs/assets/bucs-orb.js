/* v9.20 · THE ORB: the one face of BUCS. It takes the colour of whichever agent is live. The agents have no faces of their
   own, only a badge that shows what they do. Used by the dashboard, the sign-in and activation pages and the website
   (docs/assets/bucs-orb.js is this same file).
   BucsOrb.mount(canvas, state)   the live orb; state = {color, voice: ""|"listen"|"speak", busy, ask, level: 0..1}
   BucsOrb.badge(agent, text)     an agent's badge (SVG); text is shown for agents without an icon of their own
   BucsOrb.army(agents, names)    the agents around the orb: beams, the orb's canvas and one button per agent
   BucsOrb.film(canvas, t, state, [x, y])   one picture of the orb at the second t, looking that way: always the same for the same values (DAY FILM)
   BucsOrb.gather(canvas)         loading screen: a reactor with the agents as its coils and the orb as its core; it opens onto the page
   BucsOrb.sound(name)            one of the small sounds (the popup's own notes, sidekick_mood.py); silent while the dashboard is muted
   BucsOrb.touch(canvas, name)    a mood by name: love, wink, giggle, surprised, dizzy
   v11.2: it likes to be touched. A press, stroking it, tickling it (five quick presses) and a pointer that rushes at it each have a face
   and a sound of their own. A browser allows sound only after the first press on the page.
   The eyes follow the pointer, widen when it moves fast, and answer a press. No dependencies; pauses off-screen and when hidden.
   v10: positions are read after the browser has laid the page out, never during a frame (that forced a full layout each time), and
   the orb rests at 30 frames a second while nothing happens. */
(() => {
  "use strict";
  if (window.BucsOrb) return;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const AGENTS = { jarvis: "#00d9ff", captain: "#3b82f6", stark: "#ff6b00", widow: "#c74545", hawkeye: "#a78bfa", hulk: "#22c55e", thor: "#facc15", vision: "#e879f9", doom: "#2bd46f", bob: "#f2c14e" };
  const live = { color: AGENTS.jarvis, voice: "", busy: false, ask: false };          // the state every dashboard orb shares
  const ptr = { x: innerWidth / 2, y: innerHeight / 3, v: 0, t: -1e5 }, orbs = new Set();
  let raf = 0, last = 0, moved = true, seenAt = 0;
  const rgb = h => { const n = parseInt(String(h).slice(1), 16); return [n >> 16 & 255, n >> 8 & 255, n & 255]; };
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v)), out3 = x => 1 - Math.pow(1 - clamp(x, 0, 1), 3);

  /* the small sounds: [start Hz, end Hz, seconds, loudness, wobble Hz] one after another. The same notes as the popup window */
  const SOUNDS = { hello: [[523,659,0.08,0.8,0],[784,988,0.13,1,0]], bye: [[784,659,0.08,0.8,0],[523,440,0.14,0.8,0]], chirp: [[880,1320,0.05,0.8,0],[1175,1760,0.07,0.9,0]], pop: [[420,880,0.06,0.9,0]], fold: [[880,420,0.06,0.7,0]], purr: [[118,132,0.95,1,24]], giggle: [[1050,1400,0.05,0.8,0],[1000,1320,0.05,0.8,0],[1100,1500,0.05,0.9,0],[1040,1380,0.05,0.7,0],[1180,1600,0.07,0.8,0]], boing: [[190,430,0.2,1,19]], whoosh: [[260,940,0.11,0.5,0],[940,300,0.13,0.4,0]], tada: [[523,523,0.08,0.8,0],[659,659,0.08,0.8,0],[784,784,0.08,0.9,0],[1047,1055,0.24,1,0]], uhoh: [[440,415,0.13,0.9,0],[330,294,0.2,0.9,0]], yawn: [[420,700,0.25,0.6,0],[700,230,0.5,0.6,0]], wake: [[392,784,0.1,0.8,0],[988,1175,0.09,0.8,0]], ask: [[660,660,0.08,0.9,0],[990,1000,0.13,0.9,0]], eep: [[1300,1900,0.08,0.7,0]], kiss: [[700,1900,0.055,0.7,0],[2100,900,0.045,0.6,0]], coo: [[500,640,0.12,0.8,0],[640,590,0.2,0.9,7]] };
  let ac = null, busyTill = 0, may = false;
  const allow = () => { may = true; if (ac && ac.state === "suspended") ac.resume(); };
  for (const e of ["pointerdown", "keydown"]) addEventListener(e, allow, { passive: true, capture: true });
  function sound(name) {
    const A = window.AudioContext || window.webkitAudioContext, talk = live.voice === "listen" || live.voice === "speak";
    if (!A || !may || !SOUNDS[name] || window.dashAudioMuted || talk || document.hidden) return false;       // never into a sentence
    try {
      ac = ac || new A(); if (ac.state === "suspended") ac.resume();
      let t = Math.max(ac.currentTime + 0.015, Math.min(busyTill, ac.currentTime + 0.06));
      for (const [f0, f1, sec, vol, wob] of SOUNDS[name]) {
        const g = ac.createGain(); g.connect(ac.destination); g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(0.13 * vol, t + 0.006); g.gain.setValueAtTime(0.13 * vol, t + Math.max(0.007, sec - 0.03)); g.gain.linearRampToValueAtTime(0, t + sec);
        for (const [k, v] of [[1, 1], [2, 0.28]]) { const o = ac.createOscillator(), h = ac.createGain(); h.gain.value = v; o.frequency.setValueAtTime(f0 * k, t); o.frequency.linearRampToValueAtTime(f1 * k, t + sec); o.connect(h); h.connect(g); o.start(t); o.stop(t + sec); }
        if (wob) { const w = ac.createOscillator(), d = ac.createGain(); w.frequency.value = wob; d.gain.value = 0.05 * vol; w.connect(d); d.connect(g.gain); w.start(t + 0.01); w.stop(t + Math.max(0.02, sec - 0.03)); }
        t += sec;
      }
      busyTill = t; return true;
    } catch (e) { return false; }
  }

  /* moods: what a hand does to it */
  const LASTS = { love: 2600, giggle: 1100, wink: 800, surprised: 800, dizzy: 2400 }, SINGS = { love: "purr", giggle: "giggle", wink: "kiss", surprised: "eep", dizzy: "boing" };
  const feel = (o, name, s) => { o.mood = name; o.since = performance.now(); o.until = o.since + LASTS[name]; sound(s || SINGS[name]); kick(); };
  const mine = (o, el) => el === o.cv || !!(el && el.nodeType === 1 && o.cv.parentNode && o.cv.parentNode.contains(el));       // not something that lies over it
  function pressed(o, n) {
    o.clicks = (o.clicks || []).filter(t => n - t < 1600).concat(n); const k = o.clicks.length;
    if (k >= 8) { o.clicks = []; feel(o, "dizzy"); } else if (k === 5) feel(o, "giggle"); else if (k === 3) feel(o, "love", "coo"); else if (k === 2) feel(o, "wink"); else if (k < 5) sound("chirp"); else sound("pop");
  }
  function stroked(o, e, dx, n, d, ms) {
    const b = o.box; if (!b || !b.width) return;
    const far = Math.hypot(e.clientX - b.left - b.width / 2, e.clientY - b.top - b.height / 2), size = b.width * 0.42;
    if (far > size * 1.6) { o.turns = null; o.way = 0; o.out = far > size * 2.4; return; }
    if (far > size) return;
    if (!mine(o, e.target)) return;
    if (o.out && d / Math.max(8, ms) > 2.4 && n - (o.eep || -1e5) > 8000 && n > (o.until || 0)) { o.eep = n; feel(o, "surprised"); }
    o.out = false;
    const way = dx > 0.4 ? 1 : dx < -0.4 ? -1 : o.way || 0;
    if (way && o.way && way !== o.way) o.turns = (o.turns || []).filter(t => n - t < 1400).concat(n);
    o.way = way; const k = (o.turns || []).length, on = n < (o.until || 0) ? o.mood : "";
    if (k >= 8 && n - o.turns[k - 8] < 750 && on !== "giggle") { o.turns = []; feel(o, "giggle"); }
    else if (k >= 3 && on !== "love" && on !== "giggle") feel(o, "love");
    else if (k >= 3 && on === "love") { o.until = Math.max(o.until, n + 1400); if (n - (o.purr || 0) > 2200 && n - o.since > 1000) { o.purr = n; sound("purr"); } }
  }

  addEventListener("pointermove", e => {
    const n = performance.now(), d = Math.hypot(e.clientX - ptr.x, e.clientY - ptr.y), dx = e.clientX - ptr.x, ms = n - ptr.t;
    for (const o of orbs) if (o.on) stroked(o, e, dx, n, d, ms);
    ptr.v = Math.max(ptr.v, Math.min(1, d / Math.max(8, n - ptr.t) / 2.6)); ptr.x = e.clientX; ptr.y = e.clientY; ptr.t = n;
  }, { passive: true });
  // where the orbs are: read right after a frame, when the layout is settled, and only if something may have moved them
  const measure = () => { seenAt = performance.now(); moved = false; for (const o of orbs) if (o.on) o.box = o.cv.getBoundingClientRect(); };
  for (const e of ["scroll", "resize"]) addEventListener(e, () => { moved = true; }, { passive: true, capture: true });
  addEventListener("pointerdown", e => {
    ptr.x = e.clientX; ptr.y = e.clientY; ptr.t = performance.now(); measure();
    for (const o of orbs) { const b = o.box || o.cv.getBoundingClientRect(); const hit = Math.hypot(ptr.x - b.left - b.width / 2, ptr.y - b.top - b.height / 2) < b.width * 0.42; o[hit ? "poke" : "tap"] = ptr.t; if (hit && o.on && e.button !== 2 && mine(o, e.target)) pressed(o, ptr.t); }
  }, { passive: true, capture: true });

  const make = (cv, st) => ({ cv, st, gx: 0, gy: 0, wide: 0, hot: 0, poke: -1e5, tap: -1e5, on: false, mood: "", since: 0, until: 0, col: rgb(st.color || AGENTS.jarvis), c: cv.getContext("2d") });
  const heart = (c, x, y, a) => { c.beginPath(); c.moveTo(x, y + a); c.bezierCurveTo(x - a * 1.5, y - a * 0.1, x - a * 0.75, y - a * 1.15, x, y - a * 0.35); c.bezierCurveTo(x + a * 0.75, y - a * 1.15, x + a * 1.5, y - a * 0.1, x, y + a); c.fill(); };
  function mount(cv, st) {
    const o = make(cv, st);
    orbs.add(o);
    new IntersectionObserver(es => { const e = es[es.length - 1]; o.on = e.isIntersecting; o.box = e.boundingClientRect; kick(); }, { rootMargin: "60px" }).observe(cv);
    o.box = cv.getBoundingClientRect(); draw(o, 1, 1); return st;
  }
  function draw(o, t, dt) {
    const { c, cv, st } = o, S = cv.width, m = S / 2, r = S * 0.31, R = S * 0.38, F = o.film, now = F ? t * 1000 : performance.now(), to = rgb(st.color || AGENTS.jarvis);
    const quick = F || reduced ? 1 : 1 - Math.exp(-dt * 15), slow = F || reduced ? 1 : 1 - Math.exp(-dt * 6);
    o.col = o.col.map((v, i) => v + (to[i] - v) * slow);                                   // the colour melts from one agent to the next
    const col = `rgb(${o.col.map(Math.round)})`, clear = `rgba(${o.col.map(Math.round)},0)`;
    // where to look: at the pointer, sharply when it is near; around the room when nobody has moved for a while
    const b = F ? { left: 0, top: 0, width: S, height: S } : o.at || o.box || cv.getBoundingClientRect(), dx = ptr.x - b.left - b.width / 2, dy = ptr.y - b.top - b.height / 2, far = Math.hypot(dx, dy) || 1, pull = far / (far + Math.max(46, b.width * 0.55));
    const away = F || now - ptr.t > 5000, tx = F ? F[0] : away ? 0.62 * Math.sin(t * 0.8) * Math.sin(t * 0.33 + 1) : dx / far * pull, ty = F ? F[1] : away ? 0.3 * Math.sin(t * 0.51) : dy / far * pull;
    o.gx += (tx - o.gx) * quick; o.gy += (ty - o.gy) * quick;
    o.wide += ((away ? 0 : ptr.v) - o.wide) * quick; o.hot += ((far < b.width * 0.42 && !away ? 1 : 0) - o.hot) * quick;
    const M = !F && o.until > now ? o.mood : "", age = M ? (now - o.since) / 1000 : 0;
    const talk = st.voice === "speak" || st.voice === "listen", lvl = !talk ? 0 : st.level != null ? st.level : 0.4 + 0.35 * Math.sin(t * 9) * Math.sin(t * 3.7);
    const p = (now - o.poke) / 1000, jelly = p < 1.1 ? Math.exp(-p * 4.5) * Math.cos(p * 21) * 0.13 : 0, squint = (now - o.tap) / 230;
    c.clearRect(0, 0, S, S);
    let g = c.createRadialGradient(m, m, r * 0.7, m, m, S / 2);
    g.addColorStop(0, col); g.addColorStop(1, clear); c.globalAlpha = 0.34 + 0.3 * lvl + 0.2 * o.hot; c.fillStyle = g; c.fillRect(0, 0, S, S); c.globalAlpha = 1;
    if (p < 1) {                                                                           // a press: ten sparks, one per agent, and two ripples
      Object.values(AGENTS).forEach((k, i) => { const a = i * 0.628 + 0.3, q = out3(p / 0.75), d = R + (S * 0.47 - R) * q; c.globalAlpha = 1 - q; c.fillStyle = k; c.beginPath(); c.arc(m + Math.cos(a) * d, m + Math.sin(a) * d, S * 0.017 * (1.2 - q), 0, 7); c.fill(); });
      for (const j of [0, 0.14]) { const q = (p - j) / 0.6; if (q > 0 && q < 1) { c.globalAlpha = (1 - q) * 0.9; c.strokeStyle = col; c.lineWidth = S * 0.016 * (1 - q) + 0.5; c.beginPath(); c.arc(m, m, R + (S * 0.48 - R) * out3(q), 0, 7); c.stroke(); } }
      c.globalAlpha = 1;
    }
    c.save(); if (M === "giggle" && !reduced) c.translate(Math.sin(age * 58) * S * 0.012, -Math.abs(Math.sin(age * 29)) * S * 0.012);
    c.translate(m + o.gx * S * 0.022, m + o.gy * S * 0.022); c.scale(1 + jelly, 1 - jelly); c.translate(-m, -m);        // it leans towards you
    if (c.createConicGradient) { g = c.createConicGradient(t * (st.busy ? 4.5 : 1.1), m, m); g.addColorStop(0, clear); g.addColorStop(0.55, col); g.addColorStop(1, "#ffffff"); } else g = col;
    c.strokeStyle = g; c.lineWidth = S * (0.026 + 0.008 * o.hot); c.beginPath(); c.arc(m, m, R, 0, 7); c.stroke();
    c.fillStyle = "#02060d"; c.beginPath(); c.arc(m, m, r, 0, 7); c.fill();
    c.save(); c.clip();
    const lx = m - o.gx * r * 0.3, ly = m + r * 0.5 - o.gy * r * 0.2;
    g = c.createRadialGradient(lx, ly, 0, lx, ly, r * 1.2); g.addColorStop(0, col); g.addColorStop(1, clear); c.globalAlpha = 0.36; c.fillStyle = g; c.fillRect(0, 0, S, S);
    const sx = m - r * 0.12 - o.gx * r * 0.16, sy = m - r * 0.66 - o.gy * r * 0.1;           // the reflection slides the other way
    g = c.createLinearGradient(0, sy - r * 0.26, 0, sy + r * 0.3); g.addColorStop(0, "rgba(255,255,255,.36)"); g.addColorStop(1, "rgba(255,255,255,0)"); c.globalAlpha = 1; c.fillStyle = g;
    c.beginPath(); c.ellipse(sx, sy, r * 0.5, r * 0.24, -0.2, 0, 7); c.fill(); c.restore();
    // eyes sit on a ball: they slide around it and the far one narrows as the head turns
    const blink = !M && t % 4.3 < 0.13, happy = M === "giggle" || (!M && p > 0.05 && p < 0.95);
    const w = r * (st.ask ? 0.19 : 0.155) * (1 + 0.12 * o.wide + 0.08 * o.hot), Y = o.gy * 0.36 - (st.busy ? 0.1 : 0);
    let h = r * (st.ask ? 0.36 : st.voice === "listen" ? 0.34 + 0.08 * lvl : st.busy ? 0.21 : 0.3) * (1 + 0.26 * o.wide + 0.1 * o.hot);
    if (squint < 1) h *= 1 - 0.72 * Math.sin(squint * 3.1416);
    if (blink) h = r * 0.03;
    if (M === "surprised") h = r * 0.4;
    c.fillStyle = c.strokeStyle = "#fff"; if (st.still || happy) { c.shadowColor = col; c.shadowBlur = S * 0.09; }
    for (const side of [-1, 1]) {
      const X = clamp(o.gx * 0.46 + side * 0.34, -0.86, 0.86), turn = Math.sqrt(1 - X * X) / 0.94, ex = m + X * r, ey = m + Y * r, ew = w * turn;
      const arc = happy || (M === "wink" && side === 1);
      if (!st.still && !arc) {                                                           // the glow of the eyes, painted instead of blurred: ten times cheaper
        const gw = ew + S * 0.062, gh = h + S * 0.062; c.save(); c.translate(ex, ey); c.scale(gw, gh);
        g = c.createRadialGradient(0, 0, 0.45, 0, 0, 1); g.addColorStop(0, col); g.addColorStop(1, clear); c.globalAlpha = 0.8; c.fillStyle = g; c.fillRect(-1, -1, 2, 2); c.restore();
      }
      c.beginPath();
      if (M === "love") { c.fillStyle = "#ff5d8f"; heart(c, ex, ey, r * 0.25 * (1 + 0.1 * Math.sin(age * 9)) * turn); c.fillStyle = "#fff"; }
      else if (M === "dizzy") { c.lineWidth = r * 0.055; for (let a = 0; a < 11; a += 0.35) { const q = r * 0.018 * a, z = a + side * age * 9; c.lineTo(ex + Math.cos(z) * q, ey + Math.sin(z) * q); } c.stroke(); }
      else if (arc) { c.lineWidth = r * 0.125; c.lineCap = "round"; c.arc(ex, ey + r * 0.09, r * 0.17 * turn, 3.5, 5.92); c.stroke(); }
      else { if (c.roundRect) c.roundRect(ex - ew, ey - h, ew * 2, h * 2, Math.min(ew, h)); else c.rect(ex - ew, ey - h, ew * 2, h * 2); c.fill(); }
    }
    if (st.voice === "speak") for (let i = 0; i < 5; i++) { const a = r * (0.03 + 0.1 * Math.abs(Math.sin(t * 11 + i * 1.3))); c.fillStyle = col; c.fillRect(m + o.gx * r * 0.4 + (i - 2) * r * 0.13 - r * 0.03, m + (Y + 0.54) * r - a, r * 0.06, a * 2); }
    c.shadowBlur = 0;
    if (M) {
      const cheek = clamp(Math.min(age * 5, (o.until - now) / 260), 0, 1);
      if (M !== "surprised" && M !== "dizzy") for (const side of [-1, 1]) { c.globalAlpha = 0.5 * cheek; c.fillStyle = "#ff5d8f"; c.beginPath(); c.ellipse(m + (o.gx * 0.4 + side * 0.56) * r, m + (o.gy * 0.3 + 0.3) * r, r * 0.13, r * 0.075, 0, 0, 7); c.fill(); }
      c.globalAlpha = 1; c.strokeStyle = c.fillStyle = "#fff"; c.lineWidth = r * 0.06; c.beginPath(); const mx = m + o.gx * r * 0.42, my = m + (o.gy * 0.34 + 0.44) * r;
      if (M === "surprised" || M === "dizzy") c.arc(mx, my, r * 0.075, 0, 7); else c.arc(mx, my - r * 0.06, r * 0.15, 0.35, 2.79);
      c.stroke();
    }
    c.restore();
    if (M === "love" && !reduced) for (let i = 0; i < 3; i++) { const q = (age * 0.75 + i / 3) % 1; c.globalAlpha = Math.sin(q * 3.1416) * 0.95; c.fillStyle = "#ff5d8f"; heart(c, m + (i - 1) * r * 0.95 + Math.sin(age * 4 + i * 2) * r * 0.1, m - r * (0.55 + 0.85 * q), S * (0.035 + 0.014 * (i % 2))); c.globalAlpha = 1; }
  }
  const film = (cv, t, st, look = [0, 0]) => { const o = cv._film || (cv._film = make(cv, st)); o.st = st; o.film = look; draw(o, t, 1); };
  const seen = () => !document.hidden && [...orbs].some(o => o.on);
  // 60 frames a second while you move, press or talk; 30 while it only breathes
  const lively = n => n - ptr.t < 1500 || [...orbs].some(o => o.on && (o.st.voice || o.st.busy || n - o.poke < 1500 || n - o.tap < 400 || n < o.until));
  function loop(ms) {
    raf = 0; ms = ms || performance.now();
    const dt = Math.min(0.1, (ms - last) / 1000); last = ms; ptr.v *= Math.exp(-dt * 3.2);
    for (const o of orbs) { if (!o.cv.isConnected) orbs.delete(o); else if (o.on) draw(o, reduced ? 1 : ms / 1000, dt); }
    if (moved || ms - seenAt > 1000) setTimeout(measure);
    kick();
  }
  // at rest it asks for a frame only when one is due (on the page's common beat, if there is one)
  function kick() {
    if (raf || !seen()) return;
    raf = reduced ? setTimeout(loop, 250) : lively(performance.now()) ? requestAnimationFrame(loop) : typeof onBeat === "function" ? onBeat(loop) : setTimeout(() => requestAnimationFrame(loop), 25);
  }
  document.addEventListener("visibilitychange", kick);

  /* badges: what each agent does, in a hexagon of its own colour */
  const ICON = {
    jarvis: '<path d="M4 10v4M8 7v10M12 4v16M16 7v10M20 10v4"/>',
    captain: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4M9 15l2 2 4-4"/>',
    stark: '<path d="M14.700 6.300a4.200 4.200 0 0 0-5.500 5.400L4 16.900 7.100 20l5.200-5.200a4.200 4.200 0 0 0 5.400-5.500l-2.700 2.700-2.500-.500-.500-2.500z"/>',
    widow: '<circle cx="10.500" cy="10.500" r="6.500"/><path d="M15.500 15.500 21 21M8 10.500h5M10.500 8v5"/>',
    hawkeye: '<circle cx="12" cy="12" r="7.500"/><path d="M12 2v5M12 17v5M2 12h5M17 12h5"/>',
    hulk: '<rect x="7" y="7" width="10" height="10" rx="1.500"/><path d="M10 7V3M14 7V3M10 21v-4M14 21v-4M7 10H3M7 14H3M21 10h-4M21 14h-4"/>',
    thor: '<path d="M4 10v4h3l8 4V6l-8 4zM18.500 9a4.200 4.200 0 0 1 0 6"/>',
    vision: '<path d="M12 3l9 4.500-9 4.500-9-4.500zM3 12l9 4.500 9-4.500M3 16.500 12 21l9-4.500"/>',
    doom: '<path d="M12 2.500l8 3v6c0 5-3.400 8.400-8 10-4.600-1.600-8-5-8-10v-6z"/><path d="M8.500 12l2.500 2.500 4.500-5"/>',
    bob: '<rect x="9" y="3" width="6" height="5" rx="1"/><rect x="3" y="16" width="6" height="5" rx="1"/><rect x="15" y="16" width="6" height="5" rx="1"/><path d="M12 8v4M6 16v-3h12v3M12 12v1"/>',
  };
  const FACETS = ["5.400 13.250 24 2.500", "24 2.500 42.600 13.250", "42.600 13.250v21.500", "42.600 34.750 24 45.500", "24 45.500 5.400 34.750", "5.400 34.750v-21.500"]
    .map((d, i) => `<path class="ab-f" opacity="${[0.5, 0.36, 0.2, 0.08, 0.14, 0.3][i]}" d="M24 24 ${d}z"/>`).join("");
  const badge = (id, text) => `<svg class="ag-badge" viewBox="0 0 48 48" aria-hidden="true"><path class="ab-hex" d="M24 2.500 42.600 13.250v21.500L24 45.500 5.400 34.750v-21.500z"/>${FACETS}<path class="ab-edge" d="M24 2.500 42.600 13.250v21.500L24 45.500 5.400 34.750v-21.500z"/>${ICON[id] ? `<g class="ab-ico" transform="translate(12 12)">${ICON[id]}</g>` : `<text class="ab-txt" x="24" y="28.500" text-anchor="middle">${String(text || id || "").replace(/[^\p{L}\p{N}]/gu, "").slice(0, 3)}</text>`}</svg>`;

  /* names sit on the outer side of each badge, so a beam never runs through one */
  function army(ids, names = {}) {
    const at = (i, r) => { const a = i / ids.length * 6.28318 - 1.5708; return [r * Math.cos(a), r * Math.sin(a)]; }, f = v => v.toFixed(2);
    return `<svg class="ar-beams" viewBox="0 0 400 400" aria-hidden="true">${ids.map((k, i) => { const p = at(i, 86), q = at(i, 122); return `<line data-w="${k}" style="--c:${AGENTS[k]}" x1="${f(200 + p[0])}" y1="${f(200 + p[1])}" x2="${f(200 + q[0])}" y2="${f(200 + q[1])}"/>`; }).join("")}</svg><canvas width="420" height="420" aria-hidden="true"></canvas>`
      + ids.map((k, i) => { const p = at(i, 37.5), n = (names[k] || k).toUpperCase(); return `<button type="button" class="ar-ag${p[1] < 0 ? " up" : ""}" data-ag="${k}" style="--c:${AGENTS[k]};left:${f(50 + p[0])}%;top:${f(50 + p[1])}%">${badge(k)}<span>${n}</span></button>`; }).join("");
  }

  /* Loading screen: a reactor. The ten agents are its coils, SIDEKICK is the core. The coils light in mirrored pairs and feed the
     core, so it is symmetrical at every moment. finish(open) lights the last coil, then the core opens like a camera iris: the page
     appears inside the ring, the ring flies past you and the orb lands on `land` (its place in the header). */
  function gather(cv, { y = 0.405, land = "" } = {}) {
    const c = cv.getContext("2d"), box = cv.parentNode, off = document.createElement("canvas"), ids = Object.keys(AGENTS), N = ids.length, TAU = Math.PI * 2, seg = TAU / N;
    const st = { color: AGENTS.jarvis, busy: true }, o = make(off, st), cols = ids.map(k => rgb(AGENTS[k]).join()), T0 = performance.now();
    off.width = off.height = 240;
    const ico = ids.map(k => { const i = new Image(); i.src = "data:image/svg+xml," + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICON[k]}</svg>`); return i; });
    const dot = cols.map(k => { const d = document.createElement("canvas"), x = d.getContext("2d"); d.width = d.height = 64; const g = x.createRadialGradient(32, 32, 0, 32, 32, 32); g.addColorStop(0, "#fff"); g.addColorStop(0.18, `rgba(${k},.95)`); g.addColorStop(0.5, `rgba(${k},.28)`); g.addColorStop(1, `rgba(${k},0)`); x.fillStyle = g; x.fillRect(0, 0, 64, 64); return d; });
    const pair = i => Math.min(i, N - i), ease = x => x < 0.5 ? 4 * x * x * x : 1 - Math.pow(2 - 2 * x, 3) / 2, lit = new Array(N).fill(0);
    let W, H, D, cx, cy, R, th, S, silk, was = T0, end = 0, open = null, spot = null, gone = false, home = null, goal = null;
    const fit = () => {
      D = Math.min(1.75, devicePixelRatio || 1); W = cv.clientWidth || innerWidth; H = cv.clientHeight || innerHeight; cv.width = W * D; cv.height = H * D; home = cv.getBoundingClientRect(); goal = null;
      cx = W / 2; cy = H * y; R = Math.min(W * 0.345, H * 0.24, 300); th = R * 0.2; S = clamp(R * 0.5, 62, 124);
      silk = cols.map(k => { const g = c.createRadialGradient(0, 0, S * 0.36, 0, 0, R); g.addColorStop(0, `rgba(${k},.75)`); g.addColorStop(0.5, `rgba(${k},.16)`); g.addColorStop(1, `rgba(${k},.62)`); return g; });
    };
    fit(); addEventListener("resize", fit);
    const ring = (r, w, style, dash, turn) => { c.lineWidth = w; c.strokeStyle = style; c.setLineDash(dash || []); c.lineDashOffset = (turn || 0) * r; c.beginPath(); c.arc(0, 0, r, -Math.PI / 2, TAU - Math.PI / 2); c.stroke(); };
    const coil = (i, r0, r1, half) => { const a = i * seg - Math.PI / 2; c.beginPath(); c.arc(0, 0, r1, a - half, a + half); c.arc(0, 0, r0, a + half, a - half, true); c.closePath(); };
    const poke = e => { const q = o.at; if (q && Math.hypot(e.clientX - q.left - q.width / 2, e.clientY - q.top - q.height / 2) < q.width * 0.5) { o.poke = performance.now(); feel(o, "love", "hello"); } };
    addEventListener("pointerdown", poke);
    const close = () => { gone = true; removeEventListener("pointerdown", poke); removeEventListener("resize", fit); if (spot) spot.style.visibility = ""; box.remove(); };

    function paint(now) {
      const t = (now - T0) / 1000, dt = Math.min(0.1, (now - was) / 1000), x = end ? (now - end) / 1000 : 0; was = now;
      const go = end ? clamp((x - 0.34) / 1.05, 0, 1) : 0, rise = reduced ? 1 : out3(t / 0.95), r0 = S * 0.4, r1 = R - th / 2;
      if (go > 0 && open) { const f = open; open = null; box.style.background = "none"; box.classList.add("out"); f(); spot = land && document.querySelector(land); if (spot && !spot.getBoundingClientRect().width) spot = null; if (spot) spot.style.visibility = "hidden"; }
      const zoom = Math.pow(Math.hypot(W, H) / R * 1.15, ease(go)), warp = end ? 1 + 9 * clamp(x, 0, 1) : 1, flash = end ? Math.max(0, 1 - Math.abs(x - 0.34) / 0.3) : 0;
      for (let i = 0; i < N; i++) { const last = pair(i) === N / 2, on = reduced || end ? 1 : t < 0.42 + pair(i) * 0.17 ? 0 : last ? 0.34 + 0.26 * Math.sin(t * 5) : 1; lit[i] += (on - lit[i]) * (1 - Math.exp(-dt * (end ? 14 : 8))); }
      c.setTransform(D, 0, 0, D, 0, 0); c.clearRect(0, 0, W, H); c.setLineDash([]);
      if (go > 0) { c.fillStyle = "#02060d"; c.fillRect(0, 0, W, H); }
      let g = c.createRadialGradient(cx, cy, 0, cx, cy, R * 2.6); g.addColorStop(0, `rgba(${o.col.map(Math.round)},${0.2 + 0.25 * flash})`); g.addColorStop(1, `rgba(${o.col.map(Math.round)},0)`); c.fillStyle = g; c.fillRect(0, 0, W, H);
      c.translate(cx, cy); c.globalCompositeOperation = "lighter"; c.lineCap = "round";
      // a kaleidoscope of light rushing outwards: every streak has nineteen mirrored twins
      const far = Math.hypot(W, H) * 0.62, near = R * 1.42;
      if (!reduced) for (let j = 0; j < 13; j++) {
        const q = (t * (0.16 + 0.05 * (j % 4)) + j * 0.618 + (end ? x * x * 0.9 : 0)) % 1, a = seg / 2 * ((j * 0.618) % 1), r = near * Math.pow(far / near, q), l = r * 0.05 * warp;
        c.strokeStyle = `rgba(${j % 3 ? "0,217,255" : "200,230,255"},${(Math.sin(q * Math.PI) * 0.5 * rise).toFixed(3)})`; c.lineWidth = 0.8 + 1.5 * q; c.beginPath();
        for (let i = 0; i < N; i++) for (const m of [-1, 1]) { const b = i * seg + m * a - Math.PI / 2, X = Math.cos(b), Y = Math.sin(b); c.moveTo(X * r, Y * r); c.lineTo(X * (r + l), Y * (r + l)); }
        c.stroke();
      }
      const z = zoom * (0.72 + 0.28 * rise);
      c.save(); c.scale(z, z * Math.max(0.06, Math.sin(rise * 1.5708))); c.rotate(go * go * 1.9); c.globalAlpha = rise;
      // measuring rings, turning against each other
      ring(R * 1.3, R * 0.034, "rgba(0,217,255,.4)", [1.4, R * 1.3 * TAU / 120 - 1.4], t * 0.12);
      ring(R * 1.225, 1, "rgba(0,217,255,.26)");
      ring(R * 1.37, 2, "rgba(200,230,255,.6)", [R * 1.37 * seg * 0.3, R * 1.37 * seg * 0.7], R * 0 - t * 0.35 + seg * 0.15); ring(R * 1.37, 2, "rgba(0,217,255,.45)", [R * 1.37 * seg * 0.3, R * 1.37 * seg * 0.7], t * 0.35 + seg * 0.15);
      ring(R * 0.8, 1, "rgba(0,217,255,.24)"); ring(R * 0.8, 3, "rgba(0,217,255,.5)", [R * 0.8 * seg * 0.12, R * 0.8 * seg * 0.88], t * 0.5 + seg * 0.06); ring(R * 0.8, 3, "rgba(0,217,255,.5)", [R * 0.8 * seg * 0.12, R * 0.8 * seg * 0.88], -t * 0.5 + seg * 0.06);
      c.setLineDash([]);
      // silk of light from every coil to the core, woven from two mirrored halves
      const sway = 0.36 * Math.sin(t * 1.1 + 0.6); c.lineWidth = 0.9;
      for (let i = 0; i < N; i++) {
        const q = lit[i]; if (q < 0.02) continue;
        c.strokeStyle = silk[i]; c.beginPath();
        for (const m of [-1, 1]) for (let s = -3; s <= 3; s++) for (let k = 0; k <= 16; k++) { const u = 1 - q * k / 16, w = Math.sin(u * Math.PI), a = i * seg - Math.PI / 2 + (s * 0.088 + m * sway) * w, r = r0 + (r1 - r0) * u; c[k ? "lineTo" : "moveTo"](Math.cos(a) * r, Math.sin(a) * r); }
        c.stroke();
      }
      if (!reduced) for (let n = 0; n < 2; n++) { const q = (t * 0.95 + n / 2) % 1, u = 1 - q * q, w = Math.sin(u * Math.PI) * sway, r = r0 + (r1 - r0) * u, e = R * 0.05 * (1.5 - u * 0.6); for (let i = 0; i < N; i++) if (lit[i] > 0.6) for (const m of [-1, 1]) { const a = i * seg - Math.PI / 2 + m * w; c.drawImage(dot[i], Math.cos(a) * r - e, Math.sin(a) * r - e, e * 2, e * 2); } }
      const wave = (t * 0.7) % 1; if (!reduced) ring(r0 + (R * 1.5 - r0) * out3(wave), 2.4 * (1 - wave), `rgba(${o.col.map(Math.round)},${(0.55 * (1 - wave) * (1 - wave)).toFixed(3)})`);
      // the coils
      const half = seg / 2 - 0.045;
      for (let i = 0; i < N; i++) {
        const q = lit[i], a = i * seg - Math.PI / 2, X = Math.cos(a) * R, Y = Math.sin(a) * R, beat = 0.86 + 0.14 * Math.sin(t * 6 - pair(i) * 0.8);
        c.globalCompositeOperation = "source-over"; coil(i, r1, R + th / 2, half); c.fillStyle = "rgba(3,14,26,.94)"; c.fill();
        c.globalCompositeOperation = "lighter"; c.fillStyle = `rgba(${cols[i]},${(0.05 + 0.4 * q * beat + 0.4 * flash).toFixed(3)})`; c.fill();
        c.save(); c.clip(); c.lineCap = "butt"; c.lineWidth = th; c.setLineDash([1.2, 3.4]); c.strokeStyle = `rgba(${cols[i]},${(0.1 + 0.42 * q).toFixed(3)})`; c.beginPath(); c.arc(0, 0, R, a - half, a + half); c.stroke(); c.restore();
        coil(i, r1, R + th / 2, half); c.lineWidth = 1.5; c.strokeStyle = `rgba(${cols[i]},${(0.3 + 0.7 * q).toFixed(3)})`; c.stroke();
        c.lineCap = "round"; c.lineWidth = 2.6; c.strokeStyle = `rgba(255,255,255,${(0.85 * q * beat).toFixed(3)})`; c.beginPath(); c.arc(0, 0, r1 + 1, a - half * 0.82 * q, a + half * 0.82 * q); c.stroke();
        const e = th * 1.7; c.globalAlpha = rise * 0.42 * q * beat; c.drawImage(dot[i], X - e, Y - e, e * 2, e * 2); c.globalAlpha = rise;
        c.globalCompositeOperation = "source-over"; const f = th * 0.62; c.save(); c.translate(X, Y); c.rotate(-go * go * 1.9); c.globalAlpha = rise * 0.8; c.fillStyle = "#02060d"; c.beginPath(); c.arc(0, 0, th * 0.44, 0, 7); c.fill();
        c.globalAlpha = rise * (0.35 + 0.65 * q); if (ico[i].complete && ico[i].naturalWidth) c.drawImage(ico[i], -f / 2, -f / 2, f, f); c.restore(); c.globalAlpha = rise; c.globalCompositeOperation = "lighter";
      }
      c.restore();
      if (go > 0) {                                                                        // the iris: ten blades of light, one per agent
        const q = r1 * zoom * out3(go / 0.42) * 0.985, turn = 0.9 - go * 2.6, at = i => [Math.cos(turn + i * seg) * q, Math.sin(turn + i * seg) * q];
        c.globalCompositeOperation = "destination-out"; c.fillStyle = "#000"; c.beginPath(); for (let i = 0; i < N; i++) c.lineTo(...at(i)); c.closePath(); c.fill();
        c.globalCompositeOperation = "lighter"; c.lineWidth = 3 + 3 * go; for (let i = 0; i < N; i++) { const p = at(i), n = at(i + 1); c.strokeStyle = `rgba(${cols[i]},${(1 - go * 0.6).toFixed(3)})`; c.beginPath(); c.moveTo(...p); c.lineTo(n[0] + (n[0] - p[0]) * 0.22, n[1] + (n[1] - p[1]) * 0.22); c.stroke(); }
      }
      c.globalCompositeOperation = "source-over";
      // SIDEKICK
      st.color = end ? AGENTS.jarvis : AGENTS[ids[Math.floor(Math.max(0, t - 0.42) / 0.34) % N]];
      const b = home, fly = ease(clamp(go / 0.9, 0, 1)); let X = 0, Y = 0, s = S * (reduced ? 1 : out3((t - 0.05) / 0.5)) * (1 + 0.16 * flash);
      if (go > 0) { if (spot) { const q = goal = goal || spot.getBoundingClientRect(); X = (q.left + q.width / 2 - b.left - cx) * fly; Y = (q.top + q.height / 2 - b.top - cy) * fly; s += (q.width - s) * fly; } else c.globalAlpha = 1 - fly; }
      o.at = { left: b.left + cx + X - s / 2, top: b.top + cy + Y - s / 2, width: s, height: s };
      draw(o, now / 1000, dt); c.drawImage(off, X - s / 2, Y - s / 2, s, s); c.globalAlpha = 1;
      if (go >= 1) close();
    }
    const run = now => { if (gone || !cv.isConnected) return removeEventListener("resize", fit); paint(now); if (!gone) requestAnimationFrame(run); };
    if (reduced) { lit.fill(1); for (const i of ico) i.onload = () => gone || paint(performance.now()); paint(T0 + 2000); } else requestAnimationFrame(run);
    return { state: st, finish(f) { if (end || gone) return; if (reduced || document.hidden) { gone = true; removeEventListener("resize", fit); f(); box.classList.add("out", "fade"); setTimeout(() => box.remove(), 350); return; } open = f; end = performance.now(); } };
  }

  window.BucsOrb = { mount, film, sound, SOUNDS, touch: (cv, name) => { for (const o of orbs) if (o.cv === cv && LASTS[name]) feel(o, name); }, badge, army, gather, AGENTS, live, get pointer() { return ptr; } };

  /* the dashboard's loading screen runs from here because this file loads first. It leaves when the live link is up,
     on a click, or 5 s after the page is built if BUCS does not answer */
  const load = document.getElementById("core-load");
  if (load) {
    const show = gather(load.querySelector("canvas"), { land: ".core-logo" }), t0 = performance.now(); let going = false;
    const leave = () => { if (going) return; going = true; show.finish(() => {}); };
    addEventListener("bucs-msg", e => { if (!going && e.detail && e.detail.type === "snapshot") { load.querySelector("i").textContent = "Ten agents ready"; setTimeout(leave, Math.max(0, 1700 - (performance.now() - t0))); } });
    addEventListener("DOMContentLoaded", () => setTimeout(leave, 5000));
    load.addEventListener("click", leave);
  }
})();
