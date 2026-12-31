/* v11.1 · DAY FILM (dayfilm.py). The server writes the script from real records: scenes, seconds, numbers and where each came from. This file draws and plays it, here in the browser.
   One picture is a function of the second alone (paint): the same film, second and form give the same picture, so pausing, scrubbing, SAVE PICTURE and SAVE VIDEO all show the same thing.
   Chance is seeded by the date. The orb of SIDEKICK (orb.js) is the only face. The sound is computed sample by sample and played with WebAudio, no files. Nothing is sent anywhere: a saved video is written by this browser.
   At rest nothing runs; while it plays it uses the page's common beat. Everything is painted on a canvas off the page first (a font set on a visible canvas restyles the whole page). */
(() => {
  "use strict";
  const mount = document.getElementById("dayfilm-mount"); if (!mount) return;
  const TAU = Math.PI * 2, CY = "#00d9ff", OR = "#ff9a3d", WH = "#effaff", DIM = "#86adc9", calmWish = matchMedia("(prefers-reduced-motion: reduce)");
  const FORMS = { "16:9": [1280, 720], "9:16": [720, 1280] }, WHEN = [["today", "TODAY"], ["yesterday", "YESTERDAY"], ["week", "SEVEN DAYS"], ["year", "THIS YEAR"]];
  const KIND = { mission: OR, task: "#ffd166", alert: "#ff5d73", approval: "#5cf2a5", meeting: "#b69cff", ask: "#7cc7ff", order: CY, day: CY };
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v)), mix = (a, b, k) => a + (b - a) * k, out = x => 1 - Math.pow(1 - clamp(x), 3), io = x => { x = clamp(x); return x * x * (3 - 2 * x); };
  const num = n => Math.round(n).toLocaleString("en-US"), mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  const beat = f => typeof onBeat === "function" ? onBeat(f) : requestAnimationFrame(f);                                   // eslint-disable-line no-undef
  const dice = seed => { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; };
  const APP = /; wv\)/.test(navigator.userAgent), INAPP = "The app shows the film but can't save it. To save it, open BUCS in the phone's browser or at the PC.";
  const keep = (k, v) => { try { if (v === undefined) return localStorage.getItem("dayfilm." + k); localStorage.setItem("dayfilm." + k, v); } catch (e) { return null; } };
  const hex = h => { const n = parseInt(h.slice(1), 16); return [n >> 16 & 255, n >> 8 & 255, n & 255]; }, ink = (h, a) => `rgba(${hex(h)},${a})`;
  const blend = (a, b, k) => { const x = hex(a), y = hex(b); return "#" + x.map((v, i) => Math.round(mix(v, y[i], k)).toString(16).padStart(2, "0")).join(""); };

  /* ═══ drawing ═══ */
  const SKY = [[0, "#01030b", "#040f26", "#0b2246"], [5, "#040a20", "#1c2150", "#6a3f66"], [6.5, "#0a1b40", "#3d4c80", "#ff9d5c"], [9, "#052347", "#0c4c82", "#55b8e2"], [13, "#042a55", "#0a5897", "#6ad6f2"], [17, "#0a2049", "#40508c", "#ffb56b"], [18.7, "#091134", "#4d2c66", "#ff6e3c"], [20, "#040a20", "#151b47", "#432f66"], [24, "#01030b", "#040f26", "#0b2246"]];
  const skyAt = h => { const i = Math.max(1, SKY.findIndex(k => k[0] >= h)), a = SKY[i - 1], b = SKY[i], k = (h - a[0]) / (b[0] - a[0]); return [1, 2, 3].map(j => blend(a[j], b[j], k)); };
  const layer = (w, h) => { const c = document.createElement("canvas"); c.width = w; c.height = h; return c; };

  function View(film, form, o = {}) {                                                              // everything that stays the same during a film
    const [W, H] = FORMS[form] || FORMS["16:9"], r = dice(film.seed + 7), v = { film, form, W, H, P: H > W, calm: !!o.calm, caps: o.caps !== false, a: 1, orb: layer(384, 384) };
    v.stars = [0, 1, 2].map(z => { const l = layer(W + 160, H), c = l.getContext("2d"); for (let i = 0; i < [150, 70, 26][z]; i++) { const x = r() * W, y = r() * H, s = [.7, 1.1, 1.8][z] * (.7 + r() * .6); c.fillStyle = r() < .2 ? ink("#ffd9a8", .4 + r() * .5) : ink("#bfe9ff", .3 + r() * .6); for (const q of [x, x + W]) { c.beginPath(); c.arc(q, y, s, 0, TAU); c.fill(); } } return l; });
    v.base = layer(W, H); const c = v.base.getContext("2d"); let g = c.createLinearGradient(0, 0, 0, H); g.addColorStop(0, "#010409"); g.addColorStop(.6, "#03101d"); g.addColorStop(1, "#010409"); c.fillStyle = g; c.fillRect(0, 0, W, H);
    for (const [x, y, s, k] of [[.2, .25, .7, "#0a4a78"], [.85, .7, .6, "#3a1c66"], [.6, .1, .4, "#0a3a5a"]]) { g = c.createRadialGradient(W * x, H * y, 0, W * x, H * y, Math.max(W, H) * s); g.addColorStop(0, ink(k, .34)); g.addColorStop(1, ink(k, 0)); c.fillStyle = g; c.fillRect(0, 0, W, H); }
    v.edge = layer(W, H); const e = v.edge.getContext("2d"); g = e.createRadialGradient(W / 2, H / 2, Math.min(W, H) * .42, W / 2, H / 2, Math.hypot(W, H) * .56); g.addColorStop(0, "rgba(0,2,6,0)"); g.addColorStop(1, "rgba(0,2,6,.82)"); e.fillStyle = g; e.fillRect(0, 0, W, H);
    v.rays = Array.from({ length: 34 }, () => [r() * TAU, .012 + r() * .05, .5 + r() * .5]); return v;
  }
  const FACE = { d: "Orbitron, Rajdhani, system-ui, sans-serif", m: '"Share Tech Mono", ui-monospace, monospace', b: "Rajdhani, system-ui, sans-serif" };
  function txt(c, v, s, x, y, size, o = {}) {
    s = String(s); const w = o.w || 700, f = n => `${w} ${n}px ${FACE[o.f || "d"]}`, sp = o.sp || 0; c.textAlign = o.align || "center"; c.textBaseline = "middle";
    const set = n => { c.font = f(n); if ("letterSpacing" in c) c.letterSpacing = `${sp * n}px`; }; set(size);
    if (o.max) { const m = c.measureText(s).width; if (m > o.max) { size = Math.max(9, size * o.max / m); set(size); } }
    c.globalAlpha = v.a * (o.a == null ? 1 : clamp(o.a)); if (o.glow) { c.shadowColor = o.glow; c.shadowBlur = size * .55; } c.fillStyle = o.c || WH; c.fillText(s, x + (o.align ? 0 : sp * size / 2), y); c.shadowBlur = 0; const m = c.measureText(s).width; if ("letterSpacing" in c) c.letterSpacing = "0px"; return m;
  }
  function wrap(c, s, size, max, f, most = 2) {
    c.font = `600 ${size}px ${FACE[f]}`; const rows = [""]; for (const w of String(s).split(" ")) { const t = (rows[rows.length - 1] + " " + w).trim(); if (c.measureText(t).width > max && rows[rows.length - 1]) rows.push(w); else rows[rows.length - 1] = t; }
    if (rows.length > most) { rows.length = most; let l = rows[most - 1] + "…"; while (l.length > 2 && c.measureText(l).width > max) l = l.slice(0, -2) + "…"; rows[most - 1] = l; } return rows;
  }
  const glow = (c, v, x, y, r, col, a) => { const g = c.createRadialGradient(x, y, 0, x, y, r); g.addColorStop(0, ink(col, 1)); g.addColorStop(.35, ink(col, .35)); g.addColorStop(1, ink(col, 0)); c.globalAlpha = v.a * a; c.fillStyle = g; c.fillRect(x - r, y - r, r * 2, r * 2); };
  const ring = (c, v, x, y, r, col, w, a, from = 0, to = TAU) => { c.globalAlpha = v.a * clamp(a); c.strokeStyle = col; c.lineWidth = w; c.beginPath(); c.arc(x, y, Math.max(0, r), from, to); c.stroke(); };
  function face(c, v, t, x, y, size, look = [0, 0], st = {}, a = 1) {
    const s = { color: CY, voice: "", busy: false, ask: false, ...st }; if (!window.BucsOrb || !BucsOrb.film) return ring(c, v, x, y, size * .38, CY, 3, a);                                                                                            // eslint-disable-line no-undef
    BucsOrb.film(v.orb, v.calm ? 1 : t, s, v.calm ? [0, 0] : look); c.globalAlpha = v.a * a; c.drawImage(v.orb, x - size / 2, y - size / 2, size, size);                                                                                               // eslint-disable-line no-undef
  }
  const drawStars = (c, v, t, a = 1, speed = 1) => v.stars.forEach((l, i) => { const dx = v.calm ? 0 : (t * [3, 7, 15][i] * speed) % v.W; c.globalAlpha = v.a * a; c.drawImage(l, -dx, 0); if (dx > 160) c.drawImage(l, v.W - dx, 0); });

  const SCENE = {
    open(c, v, s, k, t) {
      const { W, H, P, film } = v, q = v.calm ? 1 : out(k / 2.2), [a, b, d] = skyAt(s.sky), low = H * (P ? .8 : .83), R = W * (P ? 1.5 : 1.25);
      let g = c.createLinearGradient(0, 0, 0, low); g.addColorStop(0, a); g.addColorStop(.62, b); g.addColorStop(1, d); c.globalAlpha = v.a * .82; c.fillStyle = g; c.fillRect(0, 0, W, H);
      const day = clamp(1 - Math.abs(s.sky - 12.2) / 6.6), night = clamp(1 - day * 2.4); drawStars(c, v, t, .25 + .75 * night);
      const up = (s.sky - 5.6) / 13.2, sun = up > 0 && up < 1, f = sun ? up : ((s.sky + 24 - 18.8) % 24) / 10.8, sx = (x => Math.abs(x - W / 2) < (P ? 235 : 230) ? W / 2 + (x < W / 2 ? -1 : 1) * (P ? 235 : 230) : x)(W * mix(.1, .9, clamp(f))), sy = low - Math.sin(clamp(f, .04, .96) * Math.PI) * H * (P ? .62 : .66) * mix(.9, 1, q);
      if (sun) { glow(c, v, sx, sy, H * .34, day > .5 ? "#fff0c8" : "#ffb070", .5); glow(c, v, sx, sy, 44, "#fffaf0", 1); }
      else {                                                                                        // the moon as it was lit on that day
        const r = 30, ph = s.moon.age / 29.530588853 * TAU; glow(c, v, sx, sy, 150, "#bfe0ff", .1 + .3 * s.moon.lit); c.globalAlpha = v.a; c.fillStyle = "#16273c"; c.beginPath(); c.arc(sx, sy, r, 0, TAU); c.fill();
        c.fillStyle = "#eef6ff"; c.beginPath(); const wax = ph < Math.PI, e = Math.cos(ph) * r; c.arc(sx, sy, r, -Math.PI / 2, Math.PI / 2, !wax); c.ellipse(sx, sy, Math.abs(e), r, 0, Math.PI / 2, -Math.PI / 2, wax === (e > 0)); c.fill();
      }
      g = c.createRadialGradient(W / 2, low + R, R * .985, W / 2, low + R, R * 1.09); g.addColorStop(0, ink(CY, .95)); g.addColorStop(.12, ink(CY, .42)); g.addColorStop(1, ink(CY, 0)); c.globalAlpha = v.a * mix(.3, 1, q); c.fillStyle = g; c.fillRect(0, 0, W, H);
      c.globalAlpha = v.a; g = c.createLinearGradient(0, low, 0, H); g.addColorStop(0, "#04192b"); g.addColorStop(.5, "#010810"); g.addColorStop(1, "#010409"); c.fillStyle = g; c.beginPath(); c.arc(W / 2, low + R, R, 0, TAU); c.fill();
      c.save(); c.clip(); c.strokeStyle = CY; c.lineWidth = 1; const turn = v.calm ? 0 : t * .012; for (let i = 0; i < 40; i++) { const an = -Math.PI / 2 + (i / 40 - .5) * 1.5 + (turn % (1.5 / 40)); c.globalAlpha = v.a * .16; c.beginPath(); c.moveTo(W / 2 + Math.cos(an) * R, low + R + Math.sin(an) * R); c.lineTo(W / 2 + Math.cos(an) * R * .7, low + R + Math.sin(an) * R * .7); c.stroke(); } for (let i = 1; i < 6; i++) ring(c, v, W / 2, low + R, R * (1 - i * i * .008), CY, 1, .2 - i * .025); c.restore();
      const oy = mix(low + 90, H * (P ? .31 : .3), v.calm ? 1 : out(k / 1.9)), size = P ? 330 : 270; glow(c, v, W / 2, oy, size * .95, CY, .22); face(c, v, t, W / 2, oy, size, [mix(sx > W / 2 ? .8 : -.8, 0, io((k - 1.6) / .8)), mix(-.5, 0, io((k - 1.6) / .8))]);
      const y = H * (P ? .5 : .545), on = d => v.calm ? 1 : out((k - d) / .8), up2 = d => v.calm ? 0 : (1 - on(d)) * 26;
      txt(c, v, film.range === "week" ? "YOUR WEEK WITH BUCS" : film.range === "year" ? "YOUR YEAR" : "YOUR DAY WITH BUCS", W / 2, y + up2(.7), 19, { w: 500, f: "m", sp: .3, c: CY, a: on(.7) });
      txt(c, v, film.title.big, W / 2, y + (P ? 78 : 66) + up2(.9), P ? 96 : 84, { w: 900, sp: .06, a: on(.9), glow: ink(CY, .8), max: W - 100 });
      txt(c, v, film.title.date, W / 2, y + (P ? 152 : 132) + up2(1.15), 29, { w: 700, sp: .2, c: "#bfeaff", a: on(1.15), max: W - 100 });
      if (s.weather) txt(c, v, `${s.weather.low}° TO ${s.weather.high}°`, W / 2, y + (P ? 200 : 174) + up2(1.4), 20, { w: 500, f: "m", sp: .2, c: "#ffd9a8", a: on(1.4) });
    },

    line(c, v, s, k, t) {
      const { W, H, P } = v, T = s.dur * .7, len = P ? H - 520 : W - 190, a0 = P ? 190 : 95, cross = P ? W * .27 : H * .55, head = v.calm ? s.to : s.to * io(k / T), pull = v.calm ? 1 : io((k - T) / (s.dur * .16)), z = mix(P ? 1.7 : 2.1, 1, pull);
      const mid = a0 + len / 2, at = mix(a0 + len * head, mid, pull), al = x => (a0 + len * x - at) * z + mix(P ? H * .46 : W * .5, mid, pull), pt = (a, b) => P ? [cross + b, a] : [a, cross - b];
      const n = s.bins.length, most = Math.max(...s.bins), tall = P ? 118 : 138, hi = i => s.bins[i] / most * tall, on = i => !s.on || s.on[Math.min(s.on.length - 1, Math.floor(i / n * s.on.length))];
      drawStars(c, v, t, .7, 2); const [hx, hy] = pt(al(head), 0); glow(c, v, hx, hy, 260, CY, .2);
      c.save(); if (P) { c.beginPath(); c.rect(0, 172, W, H); c.clip(); }                             // upright, the line runs out under the headline
      // the way itself: solid where BUCS was running, dotted where it was not, thin where the day has not come yet
      for (let i = 0; i < n; i++) {
        const x0 = al(i / n), x1 = al((i + 1) / n), past = i / n <= head; if (x1 < -40 || x0 > (P ? H : W) + 40) continue; const [ax, ay] = pt(x0, 0), [bx, by] = pt(x1, 0); c.lineCap = "butt"; c.strokeStyle = CY; c.globalAlpha = v.a * (past ? on(i) ? .95 : .4 : .16); c.lineWidth = past && on(i) ? 3 : 1.5; c.setLineDash(past && on(i) ? [] : [3, 5]); c.beginPath(); c.moveTo(ax, ay); c.lineTo(bx, by); c.stroke();
      }
      c.setLineDash([]); const wide = Math.max(2, len / n * z * .62), done = i => clamp((head - i / n) * n / 1.2);
      c.lineCap = "round"; for (let i = 0; i < n; i++) if (s.bins[i] && done(i) > 0) { const a = al((i + .5) / n); if (a < -40 || a > (P ? H : W) + 40) continue; const h = hi(i) * out(done(i)), [x, y] = pt(a, 2), [x2, y2] = pt(a, 2 + h), fresh = clamp(1 - (head - (i + .5) / n) * 14); const g = c.createLinearGradient(x, y, x2, y2); g.addColorStop(0, ink(CY, .25)); g.addColorStop(1, fresh > 0 ? blend(CY, "#ffffff", fresh) : CY); c.globalAlpha = v.a; c.strokeStyle = g; c.lineWidth = Math.min(wide, 16); c.beginPath(); c.moveTo(x, y); c.lineTo(x2, y2); c.stroke(); glow(c, v, x2, y2, 16 + 16 * fresh, CY, .35 + .5 * fresh); }
      // the curve over the bars
      c.beginPath(); let px, py, begun = false; for (let i = 0; i < n && (i + .5) / n <= head; i++) { const [x, y] = pt(al((i + .5) / n), 2 + hi(i)); if (!begun) { c.moveTo(x, y); begun = true; } else { const mx = (px + x) / 2, my = (py + y) / 2; if (P) c.bezierCurveTo(px, my, x, my, x, y); else c.bezierCurveTo(mx, py, mx, y, x, y); } px = x; py = y; }
      if (begun) for (const [w, a] of [[9, .1], [4, .22], [1.6, .85]]) { c.globalAlpha = v.a * a; c.strokeStyle = "#8fefff"; c.lineWidth = w; c.stroke(); }
      for (const q of s.ticks) { const a = al(q.x); if (a < 20 || a > (P ? H : W) - 20) continue; const [x, y] = pt(a, P ? -20 : -24), [u, w] = pt(a, -5), [u2, w2] = pt(a, -11); c.globalAlpha = v.a * .6; c.strokeStyle = CY; c.lineWidth = 1.5; c.beginPath(); c.moveTo(u, w); c.lineTo(u2, w2); c.stroke(); txt(c, v, q.t, x, y, 17, { w: 500, f: "m", c: DIM, align: P ? "right" : "center" }); }
      face(c, v, t, ...pt(al(head), 0), 92, P ? [0, .7] : [.7, 0], { busy: head < s.to });
      v.marks = v.marks || spread(s.marks, a0, len, P, v);
      s.marks.forEach((m, i) => {
        const q = v.calm ? 1 : out((k - reach(m.x / s.to) * T) / .55); if (q <= 0) return; const L = v.marks[i], col = KIND[m.kind] || CY, a = al(m.x), dim = P ? clamp((a + L.shift - 190) / 50) : 1, lift = 2 + hi(Math.min(n - 1, Math.floor(m.x * n))), far = L.b * mix(.88, 1, q), [x, y] = pt(a, L.b > 0 ? lift + 8 : -34), [lx, ly] = pt(a + L.shift, far);
        c.globalAlpha = v.a * .75 * q; c.strokeStyle = col; c.lineWidth = 1.5; c.beginPath(); c.moveTo(x, y); if (P) c.lineTo(lx - 12, ly); else c.lineTo(lx, ly + (L.b > 0 ? 34 : -34)); c.stroke(); glow(c, v, ...pt(a, L.b > 0 ? lift : 0), 18, col, q);
        const o = { align: P ? "left" : "center", a: q * dim }, rows = m.text ? 1 : 0; txt(c, v, m.at, lx, ly - 13 - rows * 8, 25, { ...o, w: 700, glow: ink(col, .7) }); txt(c, v, m.label.toUpperCase(), lx, ly + 13 - rows * 8, 17, { ...o, w: 500, f: "m", sp: .1, c: col, max: L.room }); if (rows) txt(c, v, wrap(c, m.text, 19, L.room, "b", 1)[0], lx, ly + 27, 19, { ...o, w: 600, f: "b", c: WH });
      });
      c.restore(); const T1 = v.film.range === "week" ? "SEVEN DAYS, ONE LINE" : v.film.range === "year" ? "THE YEAR, ONE LINE" : "YOUR DAY, ONE LINE"; txt(c, v, T1, W / 2, P ? 130 : 92, 24, { w: 700, sp: .3, c: "#bfeaff", a: v.calm ? 1 : out(k / .8), max: W - 200 });
    },

    numbers(c, v, s, k, t) {
      const { W, H, P } = v, n = s.items.length, cols = P ? (n > 3 ? 2 : 1) : n > 4 ? 3 : n === 4 ? 2 : n, rows = Math.ceil(n / cols), step = v.calm ? 0 : Math.min(1.1, (s.dur - 2.4) / n), cw = Math.min(P ? 320 : 350, (W - 90) / cols), ch = Math.min(P ? 330 : 270, (H * (P ? .74 : .72)) / rows), r = Math.min(ch * .37, cw * .36), y0 = H * (P ? .47 : .465) - (rows - 1) * ch / 2;
      drawStars(c, v, t, .9); s.items.forEach((it, i) => {
        const row = Math.floor(i / cols), here = row === rows - 1 ? n - row * cols : cols, x = W / 2 + (i % cols - (here - 1) / 2) * cw, y = y0 + row * ch - 12, d = i * step, q = v.calm ? 1 : clamp((k - d) / 1.5), e = v.calm ? 1 : out((k - d) / .6), col = [CY, OR, "#ffd166", "#7cc7ff", "#5cf2a5", "#b69cff"][i % 6]; if (e <= 0) return;
        glow(c, v, x, y, r * 1.7, col, .16 * e); ring(c, v, x, y, r, col, 2, .22 * e); ring(c, v, x, y, r, col, 5, e, -Math.PI / 2, -Math.PI / 2 + TAU * out(q)); const an = -Math.PI / 2 + TAU * out(q); if (q < 1) glow(c, v, x + Math.cos(an) * r, y + Math.sin(an) * r, 26, "#ffffff", .9);
        const p = v.calm ? 2 : (k - d - 1.35) / .8; if (p > 0 && p < 1) ring(c, v, x, y, r * (1 + .28 * out(p)), col, 3 * (1 - p), 1 - p);
        for (let j = 0; j < 48; j++) { const b = j / 48 * TAU, w = j % 4 ? 5 : 10; c.globalAlpha = v.a * .35 * e; c.strokeStyle = col; c.lineWidth = 1; c.beginPath(); c.moveTo(x + Math.cos(b) * (r - 12), y + Math.sin(b) * (r - 12)); c.lineTo(x + Math.cos(b) * (r - 12 - w), y + Math.sin(b) * (r - 12 - w)); c.stroke(); }
        txt(c, v, num(it.value * (q >= 1 ? 1 : out(q))), x, y + 2, r * .82, { w: 900, a: e, glow: ink(col, .7), max: r * 1.42 }); txt(c, v, it.label, x, y + r + 26, 18, { w: 700, sp: .14, c: "#d4efff", a: e, max: cw - 26 });
      });
    },

    busiest(c, v, s, k, t) {
      const { W, H, P } = v, n = s.per.length, x = W / 2, y = H * (P ? .46 : .46), r0 = P ? 160 : 126, len = P ? 104 : 92, most = Math.max(...s.per), sw = v.calm ? 1 : io(k / 1.7), lit = v.calm ? 1 : out((k - 1.6) / .6), turn = -Math.PI / 2;
      drawStars(c, v, t, .7); glow(c, v, x, y, r0 * 2.3, CY, .12); ring(c, v, x, y, r0 - 12, CY, 1.5, .5); ring(c, v, x, y, r0 + len + 14, CY, 1, .25); if (!v.calm) ring(c, v, x, y, r0 + len + 14, CY, 3, .8, t * .5, t * .5 + .5);
      const w = Math.min(40, TAU * r0 / n * .56); c.lineCap = "round";
      s.per.forEach((p, i) => { const q = clamp(sw * (n + 3) - i, 0, 1), a = turn + (i + .5) / n * TAU, best = i === s.best, L = 4 + p / most * len * out(q), col = best && lit > 0 ? blend(CY, OR, lit) : CY; if (q <= 0) return; if (best) glow(c, v, x + Math.cos(a) * (r0 + L), y + Math.sin(a) * (r0 + L), 60, OR, lit * .8); c.globalAlpha = v.a * (p ? best ? 1 : mix(.9, .45, lit) : .2); c.strokeStyle = col; c.lineWidth = p ? w : 2; c.beginPath(); c.moveTo(x + Math.cos(a) * r0, y + Math.sin(a) * r0); c.lineTo(x + Math.cos(a) * (r0 + L), y + Math.sin(a) * (r0 + L)); c.stroke(); });
      const every = n > 12 ? Math.ceil(n / 8) : 1; for (let i = 0; i < n; i += every) { const a = turn + (i + (s.unit === "hour" ? 0 : .5)) / n * TAU, R = r0 + len + 36; txt(c, v, s.short[i], x + Math.cos(a) * R, y + Math.sin(a) * R, 17, { w: 500, f: "m", c: DIM, a: sw }); }
      txt(c, v, "BUSIEST " + s.unit.toUpperCase(), x, y - 48, 16, { w: 700, sp: .16, c: OR, a: lit, max: r0 * 1.5 }); txt(c, v, s.label, x, y - 12, 24, { w: 900, a: lit, max: r0 * 1.62, glow: ink(OR, .6) }); txt(c, v, num(s.value * (v.calm ? 1 : out((k - 1.7) / .9))), x, y + 32, 44, { w: 900, c: OR, a: lit }); txt(c, v, s.value === 1 ? "RECORD" : "RECORDS", x, y + 66, 14, { w: 500, f: "m", sp: .2, c: DIM, a: lit });
    },

    quiet(c, v, s, k, t) {
      const { W, H, P } = v, x = W / 2, y = H * (P ? .37 : .345), q = v.calm ? 1 : out(k / 1.4); drawStars(c, v, t, 1, .4);
      for (let i = 0; i < 4; i++) { const p = v.calm ? (i + .5) / 4 : (t * .16 + i / 4) % 1; ring(c, v, x, y, 90 + p * (P ? 260 : 230), "#8fd8ff", 1.4, (1 - p) * .5 * q); }
      face(c, v, t, x, y, P ? 270 : 220, [Math.sin(t * .5) * .25, .35], { color: "#7cc7ff", busy: true }, q); const e = v.calm ? 1 : out((k - .7) / .9), b = H * (P ? .6 : .645);
      txt(c, v, "QUIETEST " + s.unit.toUpperCase(), x, b, 20, { w: 500, f: "m", sp: .34, c: "#9fdcff", a: e }); txt(c, v, s.label, x, b + 56, P ? 58 : 54, { w: 700, sp: .06, a: e, max: W - 110, glow: ink("#7cc7ff", .6) }); txt(c, v, s.value ? `${num(s.value)} ${s.value === 1 ? "RECORD" : "RECORDS"}` : "NO RECORD OF YOURS", x, b + 108, 20, { w: 500, f: "m", sp: .2, c: DIM, a: v.calm ? 1 : out((k - 1.2) / .9) });
    },

    world(c, v, s, k, t) {
      const { W, H, P } = v, x = W * (P ? .5 : .33), y = H * (P ? .32 : .465), r = P ? 135 : 142, q = v.calm ? 1 : out(k / 1.3), spin = v.calm ? .4 : t * .35; drawStars(c, v, t, .9); glow(c, v, x, y, r * 2.2, CY, .22 * q);
      c.globalAlpha = v.a; const g = c.createRadialGradient(x - r * .4, y - r * .5, r * .1, x, y, r); g.addColorStop(0, "#0c3c5e"); g.addColorStop(1, "#02101c"); c.fillStyle = g; c.beginPath(); c.arc(x, y, r * q, 0, TAU); c.fill(); ring(c, v, x, y, r * q, CY, 2.5, .95);
      c.strokeStyle = CY; c.lineWidth = 1; for (let i = 0; i < 9; i++) { const a = (i / 9 * Math.PI + spin) % Math.PI; c.globalAlpha = v.a * .4 * q; c.beginPath(); c.ellipse(x, y, Math.abs(Math.cos(a)) * r * q, r * q, 0, 0, TAU); c.stroke(); } for (let i = -3; i < 4; i++) { const h = i / 4 * r * q, w = Math.sqrt(Math.max(0, r * r * q * q - h * h)); c.globalAlpha = v.a * .3; c.beginPath(); c.ellipse(x, y + h, w, w * .14, 0, 0, TAU); c.stroke(); }
      const cols = ["#ff7a5c", "#ffd166", "#7cc7ff", "#5cf2a5", "#b69cff"]; s.rings.forEach((o, i) => {
        const e = v.calm ? 1 : out((k - .5 - i * .35) / .8), R = r + 34 + i * (P ? 24 : 25), tilt = .34 + i * .05, rot = -.35 + i * .24, m = Math.min(o.value, 36), lx = P ? W * .16 : W * .61, ly = (P ? H * .57 : H * .45) + (i - (P ? 0 : (s.rings.length - 1) / 2)) * 62; if (e <= 0) return;
        c.save(); c.translate(x, y); c.rotate(rot); c.globalAlpha = v.a * .35 * e; c.strokeStyle = cols[i]; c.lineWidth = 1.2; c.beginPath(); c.ellipse(0, 0, R, R * tilt, 0, 0, TAU); c.stroke(); for (let j = 0; j < m; j++) { const a = j / m * TAU + spin * (1.4 - i * .16); glow(c, v, Math.cos(a) * R, Math.sin(a) * R * tilt, 11, cols[i], (Math.sin(a) > 0 ? 1 : .4) * e); } c.restore();
        txt(c, v, num(o.value * (v.calm ? 1 : out((k - .6 - i * .35) / 1.1))), lx + 88, ly, 42, { w: 900, align: "right", c: cols[i], a: e, max: 110 }); txt(c, v, o.label, lx + 112, ly + 1, 21, { w: 700, sp: .08, align: "left", a: e, max: W - lx - 150 });
      });
      txt(c, v, "MEANWHILE IN THE WORLD", W / 2, P ? 130 : 92, 24, { w: 700, sp: .28, c: "#bfeaff", a: q, max: W - 200 }); if (s.text) { const rows = wrap(c, s.text, 23, P ? W - 130 : W * .34, "b"), ly = P ? H * .57 + s.rings.length * 62 + 26 : H * .45 + (s.rings.length + 1) / 2 * 62 + 6; rows.forEach((l, i) => txt(c, v, l, P ? W * .1 : W * .61, ly + i * 28, 23, { w: 600, f: "b", align: "left", c: "#ffe2b8", a: v.calm ? 1 : out((k - 2) / .8) })); }
    },

    highlight(c, v, s, k, t) {
      const { W, H, P } = v, x = W / 2, y = H * (P ? .36 : s.text ? .3 : .335), hit = v.calm ? 1 : out((k - .55) / .5), col = KIND[s.kind] || OR; drawStars(c, v, t, .8, 3); glow(c, v, x, y, Math.max(W, H) * .5 * hit, col, .3);
      c.save(); c.translate(x, y); c.rotate(v.calm ? 0 : t * .05); for (const [a, w, l] of v.rays) { const L = Math.max(W, H) * .75 * l * hit, g = c.createLinearGradient(0, 0, Math.cos(a) * L, Math.sin(a) * L); g.addColorStop(0, ink(col, .5)); g.addColorStop(1, ink(col, 0)); c.globalAlpha = v.a * .5; c.fillStyle = g; c.beginPath(); c.moveTo(0, 0); c.lineTo(Math.cos(a - w) * L, Math.sin(a - w) * L); c.lineTo(Math.cos(a + w) * L, Math.sin(a + w) * L); c.fill(); } c.restore();
      if (!v.calm) for (const d of [.55, .8]) { const p = (k - d) / 1.1; if (p > 0 && p < 1) ring(c, v, x, y, 90 + out(p) * W * .5, "#ffffff", 5 * (1 - p), (1 - p) * .8); }
      face(c, v, t, x, y, (P ? 290 : 240) * mix(.7, 1, hit), [0, .1], { color: col, ask: hit > 0 && k < 1.6 }); const b = H * (P ? .57 : s.text ? .555 : .61), e = d => v.calm ? 1 : out((k - d) / .7);
      txt(c, v, s.kind === "day" ? "OF THE YEAR" : "THE HIGHLIGHT", x, b, 19, { w: 500, f: "m", sp: .34, c: col, a: e(.7) }); txt(c, v, s.head, x, b + 56, P ? 66 : 64, { w: 900, sp: .05, a: e(.8), max: W - 110, glow: ink(col, .9) }); txt(c, v, s.when + (s.kind === "day" ? "  ·  " + s.why.toUpperCase() : ""), x, b + 112, 30, { w: 700, sp: .12, c: "#ffe9cf", a: e(1), max: W - 110 });
      if (s.text) wrap(c, s.text, 27, W - (P ? 110 : 320), "b", P ? 3 : 1).forEach((l, i) => txt(c, v, l, x, b + 156 + i * 34, 27, { w: 600, f: "b", a: e(1.3) }));
    },

    end(c, v, s, k, t) {
      const { W, H, P } = v, x = W / 2, y = H * (P ? .37 : .355), q = v.calm ? 1 : out(k / 1.4), all = Object.values((window.BucsOrb || {}).AGENTS || { a: CY }); drawStars(c, v, t, .9); glow(c, v, x, y, 330, CY, .26 * q);
      all.forEach((col, i) => { const a = i / all.length * TAU - Math.PI / 2 + (v.calm ? 0 : t * .22 + (1 - q) * 3), R = mix(W * .7, P ? 210 : 180, q), ax = x + Math.cos(a) * R, ay = y + Math.sin(a) * R * .96; c.globalAlpha = v.a * .28 * q; c.strokeStyle = col; c.lineWidth = 1.2; c.beginPath(); c.moveTo(x + Math.cos(a) * 95, y + Math.sin(a) * 95); c.lineTo(ax, ay); c.stroke(); glow(c, v, ax, ay, 24, col, 1); c.globalAlpha = v.a; c.fillStyle = "#fff"; c.beginPath(); c.arc(ax, ay, 3.2, 0, TAU); c.fill(); });
      ring(c, v, x, y, P ? 210 : 180, CY, 1, .25 * q); face(c, v, t, x, y, P ? 270 : 230, [Math.sin(t * .7) * .2, 0]); const b = H * (P ? .61 : .68), e = d => v.calm ? 1 : out((k - d) / .9), rows = P ? s.text.split(/(?<=\.) (?=[A-Z])/) : [s.text];
      rows.forEach((l, i) => txt(c, v, l, x, b + i * 56, P ? 44 : 42, { w: 700, a: e(.8), max: W - 100, glow: ink(CY, .7) })); const d = b + rows.length * 56; txt(c, v, "HOMOSAPIEN × SUPER INTELLIGENCE", x, d + 2, 19, { w: 700, sp: .2, c: CY, a: e(1.4), max: W - 100 }); txt(c, v, "MADE ON THIS PC BY BUCS", x, d + 34, 16, { w: 500, f: "m", sp: .22, c: DIM, a: e(1.8), max: W - 100 });
    },
  };
  // when the orb passes a place of the line (0..1 of the way → 0..1 of the time): the other way round of io()
  const reach = p => { let a = 0, b = 1; for (let i = 0; i < 22; i++) { const m = (a + b) / 2; if (io(m) < p) a = m; else b = m; } return (a + b) / 2; };
  // no label lies on another one: neighbours of a side are pushed apart, their stems lead back
  function spread(marks, a0, len, P, v) {
    const L = marks.map((m, i) => ({ b: P ? 160 : i % 2 ? -98 : 206, want: a0 + len * m.x, room: P ? v.W - v.W * .27 - 160 - 40 : 186 })), gap = P ? 88 : 200, lo = P ? 200 : 120, hi = P ? v.H - 330 : v.W - 120;
    for (const side of P ? [L] : [L.filter((_, i) => i % 2 === 0), L.filter((_, i) => i % 2)]) { let at = lo - gap; for (const l of side) at = l.pos = Math.max(l.want, at + gap); at = hi + gap; for (const l of [...side].reverse()) at = l.pos = Math.min(l.pos, at - gap); }
    return L.map(l => ({ ...l, shift: l.pos - l.want }));
  }

  const FADE = .6;
  function paint(c, v, t) {                                                                         // one picture of the film
    const { film, W, H, P } = v; t = clamp(t, 0, film.duration); c.save(); c.setTransform(1, 0, 0, 1, 0, 0); v.a = 1; c.globalAlpha = 1; c.drawImage(v.base, 0, 0); const list = film.scenes, i = Math.max(0, list.findLastIndex ? list.findLastIndex(s => t >= s.at) : list.reduce((p, s, j) => t >= s.at ? j : p, 0)), s = list[i], k = t - s.at;
    const one = (sc, kk, a, z) => { c.save(); v.a = a; if (!v.calm && z !== 1) { c.translate(W / 2, H / 2); c.scale(z, z); c.translate(-W / 2, -H / 2); } SCENE[sc.id](c, v, sc, kk, t); c.restore(); };
    if (i && k < FADE) one(list[i - 1], t - list[i - 1].at, 1 - io(k / FADE), 1 + .1 * io(k / FADE)); one(s, k, i ? io(k / FADE) : 1, i && k < FADE ? mix(.94, 1, io(k / FADE)) : 1); v.a = 1; c.globalAlpha = 1; c.shadowBlur = 0; c.setLineDash([]); c.drawImage(v.edge, 0, 0);
    if (!v.calm && i && k < .5) { const p = k / .5, x = mix(-.3, 1.3, p) * W, g = c.createLinearGradient(x - 220, 0, x + 220, 0); g.addColorStop(0, ink(CY, 0)); g.addColorStop(.5, ink("#bff4ff", .2 * (1 - p))); g.addColorStop(1, ink(CY, 0)); c.fillStyle = g; c.fillRect(0, 0, W, H); }
    // the frame: corners, the name, the thread of time
    const m = 34; c.strokeStyle = CY; c.globalAlpha = .55; c.lineWidth = 2; for (const [x, y, a, b] of [[m, m, 1, 1], [W - m, m, -1, 1], [m, H - m, 1, -1], [W - m, H - m, -1, -1]]) { c.beginPath(); c.moveTo(x + 26 * a, y); c.lineTo(x, y); c.lineTo(x, y + 26 * b); c.stroke(); }
    txt(c, v, "BUCS · DAY FILM", m + 18, m + 20, 15, { w: 700, sp: .16, align: "left", c: CY, a: .85 }); if (s.id !== "open") txt(c, v, film.title.date, W - m - 18, m + 20, 15, { w: 500, f: "m", sp: .1, align: "right", c: DIM, a: v.calm ? 1 : clamp(k), max: W * .5 });
    const x0 = m + 18, x1 = W - m - 18, y = H - m - 8; c.globalAlpha = .25; c.strokeStyle = CY; c.lineWidth = 2; c.beginPath(); c.moveTo(x0, y); c.lineTo(x1, y); c.stroke(); c.globalAlpha = 1; c.beginPath(); c.moveTo(x0, y); c.lineTo(mix(x0, x1, t / film.duration), y); c.stroke(); for (const q of list) { const x = mix(x0, x1, q.at / film.duration); c.globalAlpha = t >= q.at ? 1 : .4; c.fillStyle = CY; c.beginPath(); c.arc(x, y, 3, 0, TAU); c.fill(); }
    if (v.caps && s.id !== "open" && s.id !== "end") { const size = P ? 28 : 25, rows = wrap(c, s.say, size, W - (P ? 130 : 260), "b", 3), h = rows.length * (size + 7) + 16, wide = Math.max(...rows.map(l => c.measureText(l).width)) + 44, by = H - (P ? 96 : 66) - h, a = clamp(k / .4) * clamp((s.at + s.dur - t) / .3 + (i === list.length - 1 ? 1 : 0)); c.globalAlpha = .72 * a; c.fillStyle = "#010810"; c.beginPath(); if (c.roundRect) c.roundRect(W / 2 - wide / 2, by, wide, h, 12); else c.rect(W / 2 - wide / 2, by, wide, h); c.fill(); rows.forEach((l, j) => txt(c, v, l, W / 2, by + 8 + (size + 7) * (j + .5), size, { w: 600, f: "b", a })); }
    if (!v.calm && t < .5) { c.globalAlpha = 1 - t / .5; c.fillStyle = "#000206"; c.fillRect(0, 0, W, H); } c.restore();
  }

  /* ═══ sound: computed sample by sample, once for a film, so it can be entered at any second. A worker does it, so the picture never waits ═══ */
  const songs = new Map(), RATE = 44100, rest = () => new Promise(r => setTimeout(r, 0));
  async function samples(film) {
    const D = film.duration, N = Math.ceil(D * RATE), L = new Float32Array(N), R = new Float32Array(N), wet = new Float32Array(N), r = dice(film.seed + 99), root = [110, 98, 116.54, 103.83][film.seed % 4], st = n => root * Math.pow(2, n / 12), hiss = new Float32Array(65536).map(() => r() * 2 - 1);
    const WAVE = { sine: p => Math.sin(p * TAU), triangle: p => 1 - 4 * Math.abs(p - .5), square: p => p < .5 ? 1 : -1, sawtooth: p => 2 * p - 1 };
    const put = (i, x, l, q) => { L[i] += x * l; R[i] += x * q; wet[i] += x * .3; };
    // one note: up in `up` seconds, held till `hold`, then falling; `to` bends its pitch, `cut` → `open` is a soft low-pass
    const tone = (type, f, at, dur, vol, o = {}) => {
      const i0 = Math.max(0, Math.round(at * RATE)), i1 = Math.min(N, Math.round((at + dur) * RATE)); if (i1 <= i0) return; const w = WAVE[type], n = i1 - i0, up = (o.up || .01) * RATE, hold = Math.max(up, (o.hold || .02) * RATE), down = Math.exp(-1 / ((o.fall || dur / 5) * RATE)), bend = o.to ? Math.pow(o.to / f, 1 / n) : 1, pan = o.pan || 0, l = Math.SQRT1_2 * Math.sqrt(1 - pan), q = Math.SQRT1_2 * Math.sqrt(1 + pan);
      let step = f / RATE, p = o.at || 0, e = 1, y = 0, z = 0; for (let i = 0; i < n; i++) { let x = w(p); p += step; if (p >= 1) p -= 1; step *= bend; if (o.cut) { const k = Math.min(.9, TAU * (o.cut + (o.open - o.cut) * i / n) / RATE); y += (x - y) * k; z += (y - z) * k; x = z; } if (i > hold) e *= down; put(i0 + i, x * vol * (i < up ? i / up : 1) * e * Math.min(1, (n - i) / 220), l, q); }
    };
    // a breath of noise whose colour slides from a to b
    const air = (at, dur, vol, a, b) => { const i0 = Math.max(0, Math.round(at * RATE)), i1 = Math.min(N, Math.round((at + dur) * RATE)), n = i1 - i0; let lo = 0, band = 0, k = 0; for (let i = 0; i < n; i++) { if (!(i & 63)) k = 2 * Math.sin(Math.PI * Math.min(a * Math.pow(b / a, i / n), RATE / 6.5) / RATE); const hi = hiss[i & 65535] - lo - .9 * band; band += k * hi; lo += k * band; const x = i / n; put(i0 + i, band * vol * (x < .55 ? x / .55 : (1 - x) / .45), .7, .7); } };
    const CH = { open: [0, 7, 15, 22], line: [-4, 3, 8, 15], numbers: [3, 10, 15, 19], busiest: [-2, 5, 10, 14], quiet: [0, 7, 14, 19], world: [-4, 3, 7, 12], highlight: [3, 7, 10, 15], end: [0, 7, 12, 19] }, SC = [0, 3, 5, 7, 10, 12, 15, 17, 19], bpm = 60 / 88;
    for (const [i, s] of film.scenes.entries()) {
      const ch = CH[s.id], len = s.dur + 1.4, soft = s.id === "quiet";
      for (const [j, n] of ch.entries()) for (const b of [-7, 6]) tone("sawtooth", st(n + 12) * Math.pow(2, (b + j) / 1200), s.at - .1, len, soft ? .03 : .05, { up: 1.1, hold: s.dur - .3, fall: .5, cut: 420, open: soft ? 600 : 1500, pan: (j / 3 - .5) * (b > 0 ? 1.2 : -1.2), at: r() });
      tone("sine", st(ch[0]) / (ch[0] < 0 ? 1 : 2), s.at, len, .24, { up: .4, hold: s.dur - .2, fall: .4 }); if (i) air(s.at - .75, 1.15, .14, 300, 5200); await rest();
      if (["line", "numbers", "busiest", "world"].includes(s.id)) for (let b = 0; b * bpm < s.dur - .3; b++) { const at = s.at + b * bpm; tone("sine", 104, at, .34, .4, { to: 42, up: .004, fall: .09 }); if (b % 2) air(at, .07, .09, 5200, 6400); for (const h of [0, .5]) if (r() < .74) tone("triangle", st(ch[0] + 24 + SC[Math.floor(r() * SC.length)]), at + h * bpm, .5, .06, { fall: .13, pan: r() * 1.4 - .7 }); }
      if (s.id === "line") s.marks.forEach((m, j) => { const at = s.at + reach(m.x / s.to) * s.dur * .7; tone("sine", st(36 + SC[j % 5]), at, 1.6, .11, { fall: .42 }); tone("sine", st(48 + SC[j % 5]), at, 1.1, .04, { fall: .25 }); });
      if (s.id === "numbers") { const step = Math.min(1.1, (s.dur - 2.4) / s.items.length); s.items.forEach((x, j) => { for (let q = 0; q < 14; q++) tone("square", st(36 + j * 2), s.at + j * step + 1.35 * (1 - Math.sqrt(1 - q / 14)), .035, .014, { fall: .012 }); tone("sine", st(39 + SC[j % 7]), s.at + j * step + 1.35, 1.4, .1, { fall: .36 }); }); }
      if (s.id === "busiest") { air(s.at + .2, 1.5, .1, 400, 3200); tone("sine", st(31), s.at + 1.65, 1.6, .13, { fall: .4 }); }
      if (s.id === "highlight") { air(s.at - .5, 1.05, .24, 260, 6400); tone("sine", 90, s.at + .55, 1.8, .6, { to: 30, up: .004, fall: .42 }); [27, 34, 39, 43].forEach((n, j) => tone("triangle", st(n), s.at + .55 + j * .07, 2.8, .08, { fall: .8, pan: j / 2 - .75 })); }
      if (s.id === "end") [24, 31, 36, 39, 43].forEach((n, j) => tone("sine", st(n), s.at + .8 + j * .2, 3.2, .07, { fall: .9, pan: (j / 2 - 1) * .9 })); await rest();
    }
    // the room: four echoes for each ear that feed themselves and lose their brightness, then one that blurs them
    for (const [out0, sizes] of [[L, [1557, 1617, 1491, 1422]], [R, [1580, 1640, 1514, 1445]]]) { const sum = new Float32Array(N); for (const d of sizes) { const mem = new Float32Array(d); let p = 0, low = 0; for (let i = 0; i < N; i++) { const y = mem[p]; low += (y - low) * .62; mem[p] = wet[i] + low * .84; sum[i] += y; if (++p === d) p = 0; } } const d = 556, mem = new Float32Array(d); let p = 0; for (let i = 0; i < N; i++) { const y = mem[p] - sum[i] * .5; mem[p] = sum[i] + y * .5; out0[i] += y * .3; if (++p === d) p = 0; } await rest(); }
    for (const c of [L, R]) for (let i = 0; i < N; i++) { const t = i / RATE; c[i] = Math.tanh(c[i] * 1.15) * .86 * Math.min(1, t / 1.2, Math.max(0, (D - t) / 2.6)); } return [L, R];
  }
  const alone = film => new Promise((ok, no) => {                                                  // the same function in a thread of its own; it gets no more than the script
    const u = URL.createObjectURL(new Blob([`"use strict";const TAU=${TAU},RATE=${RATE},clamp=${clamp},io=${io},dice=${dice},reach=${reach},rest=${rest};${samples};onmessage=e=>samples(e.data).then(x=>postMessage(x,x.map(c=>c.buffer)))`], { type: "text/javascript" })), w = new Worker(u), end = () => { w.terminate(); URL.revokeObjectURL(u); };
    w.onmessage = e => { end(); ok(e.data); }; w.onerror = e => { end(); no(e); }; w.postMessage({ seed: film.seed, duration: film.duration, scenes: film.scenes.map(s => ({ id: s.id, at: s.at, dur: s.dur, to: s.to, marks: (s.marks || []).map(m => ({ x: m.x })), items: s.items && s.items.map(() => 1) })) });
  });
  function song(film) {
    const key = JSON.stringify([film.seed, film.duration, film.scenes.map(s => [s.id, s.at, (s.items || s.marks || []).length])]); if (songs.has(key)) return songs.get(key);
    const Ctx = window.OfflineAudioContext || window.webkitOfflineAudioContext, p = !Ctx ? Promise.resolve(null) : alone(film).catch(() => samples(film)).then(([l, r]) => { const b = new Ctx(2, l.length, RATE).createBuffer(2, l.length, RATE); b.getChannelData(0).set(l); b.getChannelData(1).set(r); return b; }).catch(() => null);
    songs.set(key, p); if (songs.size > 6) songs.delete(songs.keys().next().value); return p;
  }

  /* ═══ saving ═══ */
  const TYPES = ['video/mp4;codecs="avc1.42E01F,mp4a.40.2"', 'video/webm;codecs="vp9,opus"', 'video/webm;codecs="vp8,opus"', "video/webm", "video/mp4"];
  const typeFor = want => typeof MediaRecorder === "undefined" || !HTMLCanvasElement.prototype.captureStream ? null : [...(want ? [want] : []), ...TYPES].find(x => MediaRecorder.isTypeSupported(x)) || null;
  // Chrome writes a WebM as if it never ended, without its length. It is put into the Info part, or players show no time and can't jump.
  async function withLength(blob, ms) {
    const head = new Uint8Array(await blob.slice(0, 4096).arrayBuffer()), size = (i, keep0) => { let n = 1; while (n <= 8 && !(head[i] & 1 << 8 - n)) n++; let v = keep0 ? head[i] : head[i] & (1 << 8 - n) - 1; for (let j = 1; j < n; j++) v = v * 256 + head[i + j]; return [v, n]; };
    let i = -1; for (let j = 0; j < head.length - 12; j++) if (head[j] === 0x15 && head[j + 1] === 0x49 && head[j + 2] === 0xA9 && head[j + 3] === 0x66) { i = j; break; } if (i < 0) return blob;
    const [len, n] = size(i + 4), body = i + 4 + n; if (!len || body + len > head.length) return blob; let at = -1, unit = 1e6; for (let j = body; j < body + len;) { const [id, a] = size(j, true), [l, b] = size(j + a), d = j + a + b; if (id === 0x4489) at = d; if (id === 0x2AD7B1) { unit = 0; for (let q = 0; q < l; q++) unit = unit * 256 + head[d + q]; } j = d + l; } const val = ms * 1e6 / unit;
    if (at >= 0) { const l = head[at - 1] & 0x7f, dv = new DataView(head.buffer); if (l === 8) dv.setFloat64(at, val); else if (l === 4) dv.setFloat32(at, val); return new Blob([head, blob.slice(head.length)], { type: blob.type }); }
    const add = new Uint8Array(11); add.set([0x44, 0x89, 0x88]); new DataView(add.buffer).setFloat64(3, val); const total = len + 11, sz = new Uint8Array(8); let rest = total; for (let q = 7; q > 0; q--) { sz[q] = rest & 255; rest = Math.floor(rest / 256); } sz[0] = 1; return new Blob([head.slice(0, i + 4), sz, head.slice(body, body + len), add, blob.slice(body + len)], { type: blob.type });
  }
  /* The film is played once from its start into a recorder, off the page. A hidden tab gets no pictures: the recording waits there and goes on afterwards. */
  async function record(film, o = {}) {
    const type = typeFor(o.type); if (!type) throw new Error("This browser can't record a picture that moves. SAVE PICTURE works."); await fonts();
    const v = View(film, o.form, o), cv = layer(v.W, v.H), c = cv.getContext("2d", { alpha: false }), stream = cv.captureStream(30), parts = []; paint(c, v, 0); let ax = null, src = null, buf = o.sound === false ? null : await song(film);
    if (buf) try { ax = new (window.AudioContext || window.webkitAudioContext)(); if (ax.state !== "running") await Promise.race([ax.resume(), new Promise(r => setTimeout(r, 1200))]); if (ax.state !== "running") throw 0; const d = ax.createMediaStreamDestination(); src = ax.createBufferSource(); src.buffer = buf; src.connect(d); d.stream.getAudioTracks().forEach(t => stream.addTrack(t)); } catch (e) { if (ax) ax.close(); ax = src = null; }
    const rec = new MediaRecorder(stream, { mimeType: type, videoBitsPerSecond: 8e6, audioBitsPerSecond: 160000 }); rec.ondataavailable = e => { if (e.data && e.data.size) parts.push(e.data); };
    let t0 = 0, held = 0, since = 0, stop = null, frames = 0, last = 0; const now = () => ax ? ax.currentTime : performance.now() / 1000, at = () => now() - t0 - held;
    const hide = () => { if (document.hidden && !since) { since = now(); if (rec.state === "recording") rec.pause(); if (ax) ax.suspend(); } else if (!document.hidden && since) { const go = () => { held += now() - since; since = 0; if (rec.state === "paused") rec.resume(); beat(step); }; if (ax) ax.resume().then(go); else go(); } };
    const end = new Promise((ok, no) => { rec.onstop = ok; rec.onerror = e => no(e.error || new Error("The recorder stopped.")); });
    const step = () => { if (stop || since) return; const t = Math.max(last, at()); last = t; if (o.off && o.off()) { stop = "off"; rec.stop(); return; } paint(c, v, t); frames++; if (o.tell) o.tell(clamp(t / film.duration)); if (t >= film.duration) { stop = "done"; setTimeout(() => rec.state !== "inactive" && rec.stop(), 120); } else beat(step); };
    document.addEventListener("visibilitychange", hide); try { rec.start(1000); t0 = now() + (src ? .03 : 0); if (src) src.start(t0); beat(step); await end; } finally { document.removeEventListener("visibilitychange", hide); stream.getTracks().forEach(t => t.stop()); if (ax) ax.close(); }
    if (stop !== "done") return null; let blob = new Blob(parts, { type: type.split(";")[0] }); if (/webm/.test(type)) blob = await withLength(blob, last * 1000); return { blob, type, frames, seconds: last, sound: !!src, ext: /mp4/.test(type) ? "mp4" : "webm" };
  }
  let ready = null; const fonts = () => ready || (ready = document.fonts && document.fonts.load ? Promise.race([Promise.all(['900 40px Orbitron', '700 40px Orbitron', '500 20px "Share Tech Mono"', '600 20px Rajdhani'].map(f => document.fonts.load(f).catch(() => 0))), new Promise(r => setTimeout(r, 2500))]) : Promise.resolve());

  /* ═══ the section ═══ */
  const S = { range: "today", form: innerWidth < 700 ? "9:16" : "16:9", sound: keep("sound") !== "0", caps: keep("caps") !== "0", calm: keep("calm") == null ? calmWish.matches : keep("calm") === "1", words: false, film: null, view: null, t: 0, play: false, rec: null, asked: 0, at: 0 };
  if (FORMS[keep("form")]) S.form = keep("form");
  mount.innerHTML = `<div class="bs-card ft-card df">
    <div class="ft-head"><div class="ft-head-txt"><div class="ft-kicker">REAL RECORDS · MADE ON THIS PC</div><div class="bs-title">DAY FILM</div><div class="bs-sub">Your day, your week or your year as a short film. Every number is a count of what BUCS wrote down.</div></div></div>
    <div class="df-top"><div class="df-seg" role="group" aria-label="Which time">${WHEN.map(([k, l]) => `<button type="button" data-range="${k}">${l}</button>`).join("")}</div><div class="df-seg df-two" role="group" aria-label="Form of the picture"><button type="button" data-form="16:9">16:9</button><button type="button" data-form="9:16">9:16</button></div></div>
    <div class="df-body" id="df-body"><div class="df-left"><div class="df-stage" id="df-stage"><canvas id="df-cv" role="img" aria-label="The film"></canvas><button type="button" class="df-big" id="df-big" aria-label="Play the film"><i></i></button><p class="df-none" id="df-none" hidden></p></div>
      <div class="df-bar"><button type="button" class="df-play" id="df-play" aria-label="Play">▶</button><input type="range" id="df-seek" min="0" max="1" step="0.01" value="0" aria-label="Place in the film"><span id="df-time">0:00</span></div></div>
    <div class="df-side" data-stays><div class="df-sw">${[["sound", "SOUND"], ["caps", "CAPTIONS"], ["calm", "CALM PICTURE"], ["words", "SHOW WORDS"]].map(([k, l]) => `<button type="button" class="cmd-btn" data-sw="${k}"${k === "words" ? " data-own" : ""}>${l}</button>`).join("")}</div>
      <p class="df-note" id="df-note" role="status"></p><h4>SCENES</h4><div class="df-scenes" id="df-scenes"></div><div class="df-save"><button type="button" class="cmd-btn" id="df-video" data-own>SAVE VIDEO</button><button type="button" class="cmd-btn" id="df-pic" data-own>SAVE PICTURE</button></div></div></div>
    <div class="df-under" id="df-under" data-stays></div></div>`;
  const $ = i => document.getElementById(i), cv = $("df-cv"), pen = cv.getContext("2d"), back = layer(1280, 720);
  const say = (t, bad) => { const n = $("df-note"); n.textContent = t || ""; n.classList.toggle("bad", !!bad); };
  const idle = () => S.words ? "Your words and names are in this film now. Look at it before you share it." : "No words, names or places are in this film. Private lines never are.";

  function show() {                                                                                 // paints the second S.t onto the page
    if (!S.view) return; const v = S.view; if (back.width !== v.W || back.height !== v.H) { back.width = v.W; back.height = v.H; } paint(back.getContext("2d", { alpha: false }), v, S.t); if (cv.width !== v.W || cv.height !== v.H) { cv.width = v.W; cv.height = v.H; } pen.drawImage(back, 0, 0);
    const D = S.film.duration; if (document.activeElement !== $("df-seek") || S.play) $("df-seek").value = S.t; $("df-time").textContent = `${mmss(S.t)} / ${mmss(D)}`; const i = S.film.scenes.reduce((p, s, j) => S.t >= s.at ? j : p, 0); if (S.scene !== i) { S.scene = i; cv.setAttribute("aria-label", "The film: " + S.film.scenes[i].say); document.querySelectorAll("#df-scenes button").forEach((b, j) => b.toggleAttribute("aria-current", j === i)); }
  }
  function look() {                                                                                 // the buttons say what is on
    mount.querySelectorAll("[data-range]").forEach(b => b.setAttribute("aria-pressed", b.dataset.range === S.range)); mount.querySelectorAll("[data-form]").forEach(b => b.setAttribute("aria-pressed", b.dataset.form === S.form)); mount.querySelectorAll("[data-sw]").forEach(b => b.setAttribute("aria-pressed", !!S[b.dataset.sw]));
    const ok = !!(S.film && S.film.enough), busy = !!S.rec; $("df-body").classList.toggle("empty", !ok); $("df-stage").classList.toggle("tall", S.form === "9:16"); $("df-play").textContent = S.play ? "❚❚" : "▶"; $("df-play").setAttribute("aria-label", S.play ? "Pause" : "Play"); $("df-big").hidden = !ok || S.play || S.t > 0 && S.t < S.film.duration; for (const i of ["df-play", "df-seek", "df-pic"]) $(i).disabled = !ok || busy; $("df-big").disabled = busy;
    if (APP) $("df-pic").disabled = true; const can = !APP && typeFor(); $("df-video").disabled = !ok || !can; $("df-video").textContent = busy ? "STOP SAVING" : "SAVE VIDEO"; $("df-video").title = can ? "" : APP ? INAPP : "This browser can't record a video";
  }
  function fresh() { S.view = S.film && S.film.enough ? View(S.film, S.form, { calm: S.calm, caps: S.caps }) : null; S.scene = -1; }

  async function load(range = S.range, then) {
    halt(); S.range = range; const mine = ++S.asked; look(); let d = null, code = 0;
    try { const r = await fetch(`/api/dayfilm?range=${range}&words=${S.words ? 1 : 0}`); code = r.status; d = await r.json(); } catch (e) { d = null; }
    if (mine !== S.asked) return; S.at = Date.now(); S.t = 0; const none = $("df-none");
    S.film = d && d.ok ? d : null; const why = S.film ? S.film.enough ? "" : S.film.say : code === 404 ? "This section needs a restart of BUCS." : d && d.error || "BUCS does not answer right now."; none.hidden = !why; none.textContent = why; if (S.film && S.film.enough) $("df-seek").max = S.film.duration;
    fresh(); lists(); look(); say(S.film && S.film.enough ? APP ? INAPP : typeFor() ? idle() : "This browser can't save a video. SAVE PICTURE works." : ""); if (!S.view) { pen.clearRect(0, 0, cv.width, cv.height); $("df-time").textContent = "0:00"; return; }
    await fonts(); if (mine !== S.asked) return; S.t = then ? 0 : Math.min(2.8, S.film.duration); show(); S.t = 0; $("df-seek").value = 0; $("df-time").textContent = `0:00 / ${mmss(S.film.duration)}`; if (then) start();
  }
  function lists() {
    const f = S.film, ok = f && f.enough; $("df-scenes").innerHTML = ok ? f.scenes.map(s => `<button type="button" data-at="${s.at}"><i>${mmss(s.at)}</i><span>${esc(s.say)}</span></button>`).join("") : "";
    const go = s => s.go && typeof DASH_TARGETS !== "undefined" && DASH_TARGETS[s.go] ? `<button type="button" class="lo-b" data-go="${esc(s.go)}">${esc(s.from)}</button>` : `<em>${esc(s.from)}</em>`;                                                  // eslint-disable-line no-undef
    $("df-under").innerHTML = !f ? "" : (ok ? `<details${innerWidth > 700 ? " open" : ""}><summary>WHERE EVERY NUMBER COMES FROM</summary><div class="df-src">${f.sources.map(s => `<div><b>${esc(s.what)}</b><strong>${typeof s.value === "number" ? num(s.value) : esc(s.value)}</strong><small>${esc(s.how)}</small>${go(s)}</div>`).join("")}</div></details>` : "")
      + `${ok ? `<section><h4>HOW IT CHOOSES</h4><ul>${f.rules.map(r => `<li>${esc(r)}</li>`).join("")}</ul></section>` : ""}<section><h4>NOT IN THIS FILM</h4><ul>${f.left.map(l => `<li><b>${esc(l.what)}</b>: ${esc(l.why)}.</li>`).join("")}<li><b>Private lines</b>: whatever BUCS keeps as private is left out and not counted.</li></ul></section>`;
  }

  // ── playing ──
  let ctx = null, node = null, t0 = 0, from = 0, turn = 0;
  function halt() { turn++; if (node) { try { node.stop(); } catch (e) { /* it had ended */ } node = null; } S.play = false; }
  async function start() {                                                                         // the picture goes at once; the sound joins it at the right second as soon as it is computed
    if (!S.view || S.rec) return; if (S.t >= S.film.duration - .05) S.t = 0; halt(); const me = turn; S.play = true; look(); let now = () => performance.now() / 1000; from = S.t; t0 = now(); say(idle());
    const step = () => { if (me !== turn) return; S.t = Math.min(S.film.duration, from + Math.max(0, now() - t0)); show(); if (S.t >= S.film.duration) { halt(); look(); } else beat(step); }; beat(step);
    if (!S.sound) return; if (window.dashAudioMuted) return say("BUCS is muted, so the film plays without sound. A saved video has it.");
    let why = "The browser holds the sound back until you click on the page.";
    try {
      ctx = ctx || new (window.AudioContext || window.webkitAudioContext)(); const open = ctx.state === "running" ? null : ctx.resume(), buf = await song(S.film); if (me !== turn) return; if (!buf) { why = "This browser can't compute the sound."; throw 0; }
      if (open) await Promise.race([open, new Promise(r => setTimeout(r, 700))]); if (me !== turn) return; if (ctx.state !== "running") throw 0;
      node = ctx.createBufferSource(); const vol = ctx.createGain(); vol.gain.setValueAtTime(0, ctx.currentTime); vol.gain.linearRampToValueAtTime(1, ctx.currentTime + .25); node.buffer = buf; node.connect(vol).connect(ctx.destination); from = S.t; node.start(0, from); t0 = ctx.currentTime; now = () => ctx.currentTime;
    } catch (e) { if (me === turn) say(why); }
  }
  const pause = () => { if (S.play) { halt(); look(); } };
  function jump(t) { const on = S.play; halt(); S.t = clamp(t, 0, S.film ? S.film.duration : 0); show(); look(); if (on) start(); }
  // the phone apps show this page in a window without downloads: nothing would be saved, so nothing says it was
  function give(blob, name) { const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); }
  const name = ext => `bucs-day-film-${S.film.title.file}-${S.form.replace(":", "x")}.${ext}`;
  async function video() {
    if (S.rec) { S.rec.off = true; return; } if (!S.view) return; halt(); const me = S.rec = { off: false }, film = S.film; look(); say("Saving: the film runs once into the file. Keep this page open and in front.");
    try {
      const r = await record(film, { form: S.form, calm: S.calm, caps: S.caps, sound: S.sound, off: () => me.off, tell: p => { $("df-video").style.setProperty("--p", `${Math.round(p * 100)}%`); if (!me.said || p - me.said > .05) { me.said = p; say(`Saving, ${Math.round(p * 100)}%. Keep this page open and in front.`); } } });
      if (!r) say("Not saved: you stopped it."); else { give(r.blob, name(r.ext)); say(`The video is made: ${(r.blob.size / 1e6).toFixed(1)} MB, ${Math.round(r.seconds)} seconds${S.sound && !r.sound ? ", without sound, because the browser held it back" : ""}. Your browser keeps it with its downloads. ${S.words ? "It holds your words." : ""}`); }
    } catch (e) { say(e && e.message ? e.message : "The browser could not record the film.", true); } finally { S.rec = null; $("df-video").style.removeProperty("--p"); look(); }
  }
  const picture = () => { if (!S.view || APP) return; const c = layer(S.view.W, S.view.H), t = S.t || Math.min(2.8, S.film.duration); paint(c.getContext("2d", { alpha: false }), View(S.film, S.form, { calm: S.calm, caps: S.caps }), t); c.toBlob(b => { if (b) { give(b, name("png")); say(`The picture of second ${mmss(t)} is made. Your browser keeps it with its downloads.`); } else say("The browser could not make the picture.", true); }, "image/png"); };

  mount.addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b || b.disabled) return; const d = b.dataset;
    if (S.rec && b.id !== "df-video" && !d.go) return say("The film is being saved. STOP SAVING ends it.");
    if (d.range) load(d.range); else if (d.form) { S.form = d.form; keep("form", d.form); fresh(); look(); show(); } else if (d.at) jump(+d.at + (S.play ? 0 : 1.6)); else if (d.go) { if (typeof execDashCmd === "function") execDashCmd(d.go, "click"); }                                   // eslint-disable-line no-undef
    else if (d.sw === "words") { S.words = !S.words; load(S.range); } else if (d.sw) { S[d.sw] = !S[d.sw]; keep(d.sw, S[d.sw] ? "1" : "0"); const on = S.play; if (d.sw === "sound") { if (on) start(); } else { fresh(); show(); } look(); }
    else if (b.id === "df-play" || b.id === "df-big") { if (S.play) pause(); else start(); } else if (b.id === "df-video") video(); else if (b.id === "df-pic") picture();
  });
  $("df-seek").addEventListener("input", e => jump(+e.target.value)); cv.addEventListener("click", () => { if (S.rec) return; if (S.play) pause(); else start(); });
  document.addEventListener("visibilitychange", () => { if (document.hidden) pause(); });
  // it is read when the section comes near, plays only while it can be seen, and rests otherwise
  let near = false; if ("IntersectionObserver" in window) { new IntersectionObserver(es => { if (es.some(x => x.isIntersecting) && !near) { near = true; if (!S.asked) load(); } }, { rootMargin: "400px" }).observe(mount); new IntersectionObserver(es => { if (!es[es.length - 1].isIntersecting) pause(); }).observe(cv); } else load();
  addEventListener("bucs-msg", e => { const m = e.detail || {}; if (m.type !== "dayfilm" || S.rec || document.hidden) return; load(m.range, !!m.play); });
  window.DayFilm = { load, start, pause, jump, record, song, View, paint, layer, fonts, typeFor, withLength, state: S };
  look();
})();
