/* v11 · TACTICAL ANALYSIS (tactical.py) and TRIPWIRES (tripwires.py).
   The four columns, the ranks and the changes come from /api/tactical, the watched assumptions from /api/tripwires. This file adds no figure of its own:
   a source without an answer is drawn as silent. Text from outside is escaped. Nothing is asked for while the section is off the screen. */
(() => {
  "use strict";
  const ta = document.getElementById("tactical-mount"), tw = document.getElementById("tripwires-mount");
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const calm = matchMedia("(prefers-reduced-motion: reduce)"), num = n => Math.round(n).toLocaleString("en-US");
  const day = t => new Date(t * 1000).toDateString();
  const hm = t => { if (!t) return ""; const d = new Date(t * 1000), c = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }); return day(t) === new Date().toDateString() ? c : `${d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" })} ${c}`; };
  const log = (...a) => { if (typeof logOrder === "function") return logOrder(...a); };                                     // eslint-disable-line no-undef
  const order = async (u, b) => {
    try {
      if (typeof bucsOrder === "function") return await bucsOrder(u, b);                                                    // eslint-disable-line no-undef
      const r = await fetch(u, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(b || {}) }); return await r.json();
    } catch (e) { return { ok: false, error: "BUCS does not answer right now" }; }
  };
  const go = t => { if (typeof execDashCmd === "function") execDashCmd(t, "click"); };                                      // eslint-disable-line no-undef
  const see = el => { if (el && typeof goSee === "function") goSee(el); };                                                  // eslint-disable-line no-undef
  const web = u => (typeof safeHttpUrl === "function" ? safeHttpUrl(u) : /^https?:\/\/[^\s"'<>]+$/.test(u || "") ? u : null);      // eslint-disable-line no-undef
  const notYet = x => x.detail === "Not Found" ? "This part starts after BUCS itself has been restarted." : x.error || "BUCS does not answer at the moment.";
  const s_ = (n, w) => `${n} ${n === 1 ? w : w + "s"}`;

  // draws only what is different, and gives the focus back to the same button
  function put(el, html) {
    if (!el || el._h === html) return;
    const f = document.activeElement, k = f && el.contains(f) && f.dataset ? f.dataset.k : null, top = el.scrollTop;
    el.innerHTML = el._h = html; el.scrollTop = top;
    if (k) { const b = [...el.querySelectorAll("[data-k]")].find(x => x.dataset.k === k); if (b) b.focus({ preventScroll: true }); }
  }
  // a watched address, only while its section can be seen
  function live(mount, seconds, url, got, events, turned) {
    let stop = null, on = false;
    const start = () => {
      if (stop || !on || document.hidden) return;
      const u = url();
      if (window.bucsLine) { stop = window.bucsLine.watch(u, seconds, got, events); return; }
      const ask = () => { if (!document.hidden) fetch(u).then(r => r.json()).then(got, () => {}); };
      const t = setInterval(ask, seconds * 1000); ask(); stop = () => clearInterval(t);
    };
    const end = () => { if (stop) stop(); stop = null; };
    const turn = v => { if (v === on) return; on = v; if (on) start(); else end(); if (turned) turned(on && !document.hidden); };
    if ("IntersectionObserver" in window) new IntersectionObserver(es => turn(es[es.length - 1].isIntersecting), { rootMargin: "60px" }).observe(mount); else turn(true);
    document.addEventListener("visibilitychange", () => { if (document.hidden) end(); else start(); if (turned) turned(on && !document.hidden); });
    return { again: () => { end(); start(); }, now: () => fetch(url()).then(r => r.json()).then(got, () => {}) };
  }

  /* ═══ TACTICAL ANALYSIS ═══════════════════════════════════════════════════ */
  if (ta) {
    const SINCE = [["look", "LAST LOOK"], ["1h", "1 H"], ["24h", "24 H"], ["7d", "7 DAYS"]];
    const PART = { severity: "SEVERITY", nearness: "NEARNESS", yours: "YOURS", fresh: "FRESH", change: "CHANGE", doubt: "DOUBT" };
    const LAMP = { ok: "ANSWERS", old: "LAST ANSWER IS OLD", silent: "SILENT", rest: "RESTING", off: "NOT SET UP" };
    let since = "look", d = null, sel = "", all = false, shownAt = 0, from = 0, case_ = null, ai = null, aiBusy = false, mine = false, wired = {};
    ta.innerHTML = `<div class="bs-card ft-card tac wait"><div class="ft-head"><div class="ft-head-txt"><div class="ft-kicker">CIVIL SITUATIONAL AWARENESS</div><div class="bs-title">TACTICAL ANALYSIS</div>
        <div class="bs-sub">What changed, what matters to you and why, what you can do about it.</div></div>
        <div class="ft-actions" role="group" aria-label="Changes since">${SINCE.map(([k, t]) => `<button type="button" class="cmd-btn" data-since="${k}" data-k="s:${k}" aria-pressed="${k === since}">${t}</button>`).join("")}<button type="button" class="cmd-btn" data-act="seen" id="tac-seen">MARK AS SEEN</button></div></div>
      <div class="tac-top" id="tac-top" role="status"><p class="tac-dim">Reading the sections…</p></div>
      <div class="tac-mid"><div class="tac-src" id="tac-world"></div><div class="tac-dial"><canvas id="tac-cv" role="img" aria-label="What is near, by distance and direction"></canvas><p class="tac-dim tac-cap" id="tac-cap"></p></div><div class="tac-src mine" id="tac-mine"></div></div>
      <div class="tac-sum" id="tac-sum"></div>
      <div class="tac-four"><section><h4>CHANGED <span id="tac-c0"></span></h4><div class="tac-list" id="tac-changed"></div></section><section><h4>MATTERS <span id="tac-c1"></span></h4><div class="tac-list" id="tac-matters"></div></section>
        <section><h4>OPTIONS <span id="tac-c2"></span></h4><div class="tac-list" id="tac-options"></div></section><section><h4>NEXT MOVES <span id="tac-c3"></span></h4><div class="tac-list" id="tac-moves"></div></section></div>
      <div class="tac-two" id="tac-two"><section id="tac-rival"><h4>RIVAL EXPLANATIONS</h4><div id="tac-r"></div></section><section><h4>IN THE AI'S WORDS</h4><div id="tac-ai"></div></section></div></div>`;
    const $ = i => document.getElementById(i), cv = $("tac-cv"), item = id => d && d.items.find(i => i.id === id);
    const cur = () => item(sel) || (d && d.items[0]) || null;

    // ── the dial: north is up, the distance is logarithmic, your own things stand in the middle ──
    const RINGS = [10, 50, 200, 1000, 5000], TOP = Math.log(1 + 20000 / 5), IN = 0.2;
    const far = km => IN + (1 - IN) * Math.min(1, Math.log(1 + Math.max(0, km) / 5) / TOP);
    let spots = [], sheet = null, W = 0, H = 0, R = 0;
    const css = n => getComputedStyle(ta).getPropertyValue(n).trim();
    function layout() {
      const c = W / 2, own = d.items.filter(i => i.own).slice(0, 9), out = d.items.filter(i => !i.own && i.km != null && i.brg != null), none = d.items.filter(i => !i.own && (i.km == null || i.brg == null)).slice(0, Math.floor((W - 20) / 24));
      const s = out.slice(0, 14).map(i => { const a = (i.brg - 90) * Math.PI / 180, r = far(i.km) * R; return { i, x: c + r * Math.cos(a), y: c + r * Math.sin(a), r: 11 }; });
      for (const p of s) { p.x0 = p.x; p.y0 = p.y; }
      for (let n = 0; n < 40; n++) for (let a = 0; a < s.length; a++) for (let b = a + 1; b < s.length; b++) {         // two marks never cover each other; a thin line leads to the true place
        let dx = s[b].x - s[a].x, dy = s[b].y - s[a].y, l = Math.hypot(dx, dy); if (l >= 24) continue;
        if (l < .1) { dx = 1; dy = a % 2 ? .6 : -.6; l = Math.hypot(dx, dy); }
        const m = (24 - l) / 2 + .1; s[a].x -= dx / l * m; s[a].y -= dy / l * m; s[b].x += dx / l * m; s[b].y += dy / l * m;
      }
      for (const p of s) { const l = Math.hypot(p.x - c, p.y - c), lo = IN * R + 14, k = l < lo ? lo / Math.max(l, .1) : l > R - 12 ? (R - 12) / l : 1; p.x = c + (p.x - c) * k; p.y = c + (p.y - c) * k; }
      own.forEach((i, n) => { const a = -Math.PI / 2 + n * 2 * Math.PI / own.length, r = own.length === 1 ? 0 : IN * R * .64; s.push({ i, x: c + r * Math.cos(a), y: c + r * Math.sin(a), r: own.length > 6 ? 8 : 10 }); });
      none.forEach((i, n) => s.push({ i, x: c + (n - (none.length - 1) / 2) * 24, y: H - 19, r: 10 }));
      return s;
    }
    const tone = i => css(["--panel-edge-bright", "--accent", "--warn", "--stark", "--error"][i.sev]);
    function paint() {
      W = Math.round(cv.clientWidth); if (!W || !d) return;
      H = W + 42; R = W / 2 - 14;
      const px = Math.min(2, devicePixelRatio || 1), c = W / 2; sheet = document.createElement("canvas");
      for (const x of [cv, sheet]) { x.width = W * px; x.height = H * px; } cv.style.height = H + "px";
      const g = sheet.getContext("2d"), acc = css("--accent"), dim = css("--text-dim"), disp = css("--font-display"); g.scale(px, px);
      const wash = g.createRadialGradient(c, c, 0, c, c, R); wash.addColorStop(0, "rgba(0,217,255,.13)"); wash.addColorStop(1, "rgba(2,10,20,.55)");
      g.fillStyle = wash; g.beginPath(); g.arc(c, c, R, 0, 7); g.fill();
      g.strokeStyle = acc; g.lineWidth = 1;
      for (let a = 0; a < 360; a += 10) { const t = a * Math.PI / 180, l = a % 90 ? a % 30 ? 4 : 7 : 11; g.globalAlpha = .5; g.beginPath(); g.moveTo(c + R * Math.cos(t), c + R * Math.sin(t)); g.lineTo(c + (R - l) * Math.cos(t), c + (R - l) * Math.sin(t)); g.stroke(); }
      for (const k of RINGS) { g.globalAlpha = .22; g.beginPath(); g.arc(c, c, far(k) * R, 0, 7); g.stroke(); }
      g.globalAlpha = .8; g.beginPath(); g.arc(c, c, R, 0, 7); g.stroke();
      g.globalAlpha = .5; g.setLineDash([3, 4]); g.beginPath(); g.arc(c, c, IN * R, 0, 7); g.stroke(); g.setLineDash([]);
      for (const [z, i] of (d.zones || []).map((z, i) => [z, i])) {                                                     // a watch zone at its place; its size is not to scale on a logarithmic dial
        const a = (z.brg - 90) * Math.PI / 180, r = far(z.km) * R, w = Math.max(7, Math.min(26, (far(z.km + z.r) - far(Math.max(0, z.km - z.r))) * R / 2));
        g.globalAlpha = .75; g.strokeStyle = css("--success"); g.setLineDash([4, 3]); g.beginPath(); g.arc(c + r * Math.cos(a), c + r * Math.sin(a), w, 0, 7); g.stroke(); g.setLineDash([]);
      }
      g.globalAlpha = .45; g.fillStyle = dim; for (const [km, brg] of d.dots || []) { const a = (brg - 90) * Math.PI / 180, r = far(km) * R; g.beginPath(); g.arc(c + r * Math.cos(a), c + r * Math.sin(a), 1.4, 0, 7); g.fill(); }
      g.globalAlpha = 1; g.font = `600 9px ${disp}`; g.textAlign = "center"; g.textBaseline = "middle";
      for (const k of RINGS) { const y = c - far(k) * R, t = `${num(k)} km`, w = g.measureText(t).width + 6; g.fillStyle = "#04101d"; g.fillRect(c - w / 2, y - 6, w, 12); g.fillStyle = dim; g.fillText(t, c, y); }
      g.font = `700 11px ${disp}`; g.fillStyle = acc; g.fillText("N", c, 7); g.fillText("S", c, 2 * c - 7); g.fillText("W", 7, c); g.fillText("E", W - 7, c);
      spots = layout();
      for (const p of spots) {
        const t = tone(p.i), on = cur() && p.i.id === cur().id;
        if (p.x0 != null && Math.hypot(p.x - p.x0, p.y - p.y0) > 3) { g.globalAlpha = .7; g.strokeStyle = t; g.lineWidth = 1; g.beginPath(); g.moveTo(p.x, p.y); g.lineTo(p.x0, p.y0); g.stroke(); g.fillStyle = t; g.beginPath(); g.arc(p.x0, p.y0, 1.8, 0, 7); g.fill(); }
        g.globalAlpha = 1; g.fillStyle = on ? t : "#04101d"; g.strokeStyle = t; g.lineWidth = on ? 2.4 : 1.5; g.beginPath(); g.arc(p.x, p.y, p.r, 0, 7); g.fill(); g.stroke();
        g.fillStyle = on ? "#02060d" : "#fff"; g.font = `700 ${p.r > 9 ? 10 : 9}px ${disp}`; g.fillText(p.i.n, p.x, p.y + .5);
      }
      if (!d.items.some(i => i.own)) { g.fillStyle = dim; g.font = `600 9px ${disp}`; g.fillText("YOU", c, c); }
      blit();
    }
    function blit() {
      if (!sheet) return;
      const g = cv.getContext("2d"), px = cv.width / W; g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, cv.width, cv.height); g.drawImage(sheet, 0, 0);
      const p = spots.find(x => cur() && x.i.id === cur().id); if (!p || calm.matches) return;
      const t = performance.now() % 2400 / 2400; g.setTransform(px, 0, 0, px, 0, 0); g.globalAlpha = (1 - t) * .8; g.strokeStyle = "#fff"; g.lineWidth = 1.4; g.beginPath(); g.arc(p.x, p.y, p.r + 1 + t * 11, 0, 7); g.stroke(); g.globalAlpha = 1;
    }
    if (typeof frameLoop === "function") frameLoop(cv, () => { if (!calm.matches) blit(); });                                 // eslint-disable-line no-undef
    let wide = 0; if ("ResizeObserver" in window) new ResizeObserver(() => { if (Math.round(cv.clientWidth) !== wide) { wide = Math.round(cv.clientWidth); paint(); } }).observe(cv);
    const at = e => { const b = cv.getBoundingClientRect(), k = W / b.width, x = (e.clientX - b.left) * k, y = (e.clientY - b.top) * k; return spots.map(p => [Math.hypot(p.x - x, p.y - y), p]).filter(q => q[0] < 17).sort((a, b_) => a[0] - b_[0]).map(q => q[1])[0]; };
    cv.addEventListener("click", e => { const p = at(e); if (p) pick(p.i.id); });
    cv.addEventListener("mousemove", e => { const p = at(e); cv.style.cursor = p ? "pointer" : ""; cv.title = p ? `${p.i.n} · ${p.i.title}` : ""; });

    // ── the parts of the page ──
    const place = i => i.own ? "yours" : i.km == null ? "place not known" : i.dir ? `${i.km < 1 ? "under 1" : num(i.km)} km ${i.dir}` : `within ${num(i.km)} km`;
    const when = i => !i.t ? "" : i.ahead && i.t > d.generated ? `at ${hm(i.t)}` : hm(i.t);
    const lamp = s => `<button type="button" class="tac-lamp ${s.state}" data-go="${esc(s.go)}" data-k="l:${esc(s.key)}" title="${esc(s.why || s.gap || (s.at ? `${LAMP[s.state]}, ${hm(s.at)}` : LAMP[s.state]))}"><i></i><span><b>${esc(s.name)}</b><small>${esc(s.state === "ok" ? s.gap || (s.at ? `answers, ${hm(s.at)}` : "answers") : s.why || LAMP[s.state].toLowerCase())}</small></span><em>${s.state === "ok" || s.state === "old" ? s.n : "–"}</em></button>`;
    const doIt = (o, k) => { const a = o.do, u = a.link && web(a.link), done = a.wire && wired[a.wire];
      return (a.say ? `<button type="button" class="lo-b" data-say="${esc(a.say)}" data-k="${k}:s">ASK THIS</button>` : "") + (u ? `<a class="lo-b" href="${esc(u)}" target="_blank" rel="noopener noreferrer" data-k="${k}:u">OPEN THE SOURCE ↗</a>` : "")
        + (a.go ? `<button type="button" class="lo-b" data-go="${esc(a.go)}" data-k="${k}:g">OPEN THE SECTION</button>` : "") + (a.rival && d.full ? `<button type="button" class="lo-b" data-rival="${esc(a.rival)}" data-k="${k}:r">COMPARE EXPLANATIONS</button>` : "")
        + (a.wire && d.full ? `<button type="button" class="lo-b" data-own data-wire="${esc(a.wire)}" data-k="${k}:w"${done ? " disabled" : ""}>${done ? "IT IS WATCHED" : "WATCH IT"}</button>` : ""); };
    function sum() {
      const i = cur(); if (!i) return put($("tac-sum"), "");
      for (const n of ["tac-sum", "tac-options"]) $(n).toggleAttribute("data-stays", !!i.private);      // LENS leaves these lines out for a model somewhere else (forge.js)
      const plus = i.sum.filter(p => p.pts > 0);
      put($("tac-sum"), `<div class="tac-pick"><b class="tac-n s${i.sev}">${i.n}</b><div><strong>${esc(i.title)}</strong><small>${[place(i), when(i), i.via, i.also && `also in ${i.also.join(", ")}`, i.conf && `confidence ${i.conf.toLowerCase()}`].filter(Boolean).map(esc).join(" · ")}</small>${i.detail ? `<small>${esc(i.detail)}</small>` : ""}</div><div class="tac-total ${i.word}"><b>${i.score}</b><span>${i.word}</span></div></div>
        <div class="tac-bar" role="img" aria-label="${i.score} of 100 points">${plus.map(p => `<u class="p-${p.k}" style="width:${p.pts}%"></u>`).join("")}</div>
        <ul class="tac-why">${i.sum.map(p => `<li class="p-${p.k} ${p.pts ? "" : "zero"}"><b>${p.pts > 0 ? "+" : ""}${p.pts}</b><span><em>${PART[p.k]}</em>${esc(p.why)}</span></li>`).join("")}</ul>`);
    }
    function draw() {
      if (!d) return;
      if (sel && !item(sel)) sel = "";
      const c = d.counts, world = d.sources.filter(s => s.side === d.sources[0].side), own = d.sources.filter(s => s.side !== d.sources[0].side), i = cur();
      put($("tac-top"), `<div class="tac-nums"><span class="ACT"><b>${c.ACT}</b>ACT</span><span class="WATCH"><b>${c.WATCH}</b>WATCH</span><span class="KNOW"><b>${c.KNOW}</b>KNOW</span></div>
        <div class="tac-say"><b>${esc(d.head)}</b><small>${d.answering} of ${d.sources.length} sources answer${d.dark.length ? `. Silent, so unknown: ${esc(d.dark.join(", "))}` : ""}.${d.hidden ? ` ${s_(d.hidden, "line")} only for the commander.` : ""} Picture of ${hm(d.generated)}.</small></div>`);
      put($("tac-world"), `<h5>THE WORLD</h5>${world.map(lamp).join("")}`); put($("tac-mine"), `<h5>YOURS</h5>${own.map(lamp).join("")}`);
      const p = d.place, lost = d.items.filter(x => !x.own && (x.km == null || x.brg == null)).length;
      put($("tac-cap"), !p ? `Your place is not known, so nothing is near or far. <button type="button" class="lo-b" data-go="travel" data-k="cap">SET IT IN TRAVEL MODE</button>` : `Distances from ${esc(p.name)}${p.basis === "exact" ? "" : p.basis === "centre" ? ", centre of the place" : ", an estimate"}.${lost ? " Bottom row: without a known direction." : ""}`);
      sum();
      put($("tac-c0"), d.changes.length + d.changes_more ? String(d.changes.length + d.changes_more) : "");
      const t0 = d.since === "look" && !d.seen ? "since BUCS began to look" : `since ${hm(d.since_t)}`, late = d.record_from && d.since !== "look" && d.record_from > d.since_t + 3600;
      put($("tac-changed"), `<p class="tac-dim">${t0}${late ? `. The record begins ${hm(d.record_from)}` : ""}</p>` + (d.changes.map((x, n) => `<button type="button" class="tac-row ${x.kind}" ${x.private ? "data-stays " : ""}${x.live && item(x.id) ? `data-pick="${esc(x.id)}"` : "disabled"} data-k="c:${esc(x.id)}"><em>${esc(x.word)}</em><span>${esc(x.title)}</span><small>${x.how ? `${esc(x.how)} · ` : ""}${hm(x.ts)}</small></button>`).join("") || `<p class="tac-none">Nothing changed in what the sources report.</p>`)
        + (d.changes_more ? `<p class="tac-dim">and ${d.changes_more} more</p>` : ""));
      put($("tac-c1"), d.items.length ? String(d.items.length + d.more) : "");
      const show = all ? d.items : d.items.slice(0, 7);
      put($("tac-matters"), (show.map(x => `<button type="button" class="tac-row m ${i && x.id === i.id ? "on" : ""}" ${x.private ? "data-stays " : ""}data-pick="${esc(x.id)}" data-k="m:${esc(x.id)}" aria-pressed="${!!i && x.id === i.id}"><b class="tac-n s${x.sev}">${x.n}</b><span>${esc(x.title)}</span><b class="tac-pts ${x.word}">${x.score}</b><small>${esc([place(x), when(x)].filter(Boolean).join(" · "))}${x.change ? ` <mark>${esc(x.change.toUpperCase())}</mark>` : ""}</small></button>`).join("") || `<p class="tac-none">${esc(d.head)}</p>`)
        + (d.items.length > 7 ? `<button type="button" class="lo-b tac-more" data-act="all" data-k="all">${all ? "SHOW THE FIRST 7" : `SHOW ${d.items.length}`}</button>` : ""));
      put($("tac-c2"), i ? `FOR ${i.n}` : "");
      put($("tac-options"), i ? (i.options || []).map((o, n) => `<article class="tac-opt"><strong>${esc(o.title)}</strong><dl><dt>COSTS</dt><dd>${esc(o.cost)}</dd><dt>UNKNOWN</dt><dd>${esc(o.unknown)}</dd><dt>CAN BE UNDONE</dt><dd>${esc(o.undo)}</dd></dl>${o.do.note ? `<small>${esc(o.do.note)}</small>` : ""}<div class="tac-do">${doIt(o, "o" + n)}</div></article>`).join("") || `<p class="tac-none">No options for this one.</p>` : `<p class="tac-none">Nothing asks for a decision.</p>`);
      put($("tac-moves"), d.moves.map((m, n) => { const a = m.do, w = a.wire && wired[a.wire];
        const attr = a.decide ? `data-own data-decide="${esc(a.decide)}"` : a.say ? `data-say="${esc(a.say)}"` : a.go ? `data-go="${esc(a.go)}"` : a.rival ? `data-rival="${esc(a.rival)}"` : `data-own data-wire="${esc(a.wire)}"`;
        return `<button type="button" class="tac-move ${a.decide ? "ask" : ""}" ${d.items.some(x => x.private && m.why.includes(x.title.slice(0, 90))) ? "data-stays " : ""}${attr} data-k="v${n}"${w ? " disabled" : ""}><b>${a.decide ? "APPROVE: " : ""}${esc(m.label)}</b><small>${w ? "it is watched now" : esc(m.why)}</small></button>`; }).join(""));
      $("tac-seen").hidden = $("tac-two").hidden = !d.full;
      rival(); words(); paint();
    }

    // ── rival explanations: the page counts like tactical.ach() ──
    function rank(r) { return r.hyps.map((name, i) => ({ i, name, against: r.evidence.filter(e => e.cells[i] === "I").length, fits: r.evidence.filter(e => e.cells[i] === "C").length })).sort((a, b) => a.against - b.against || b.fits - a.fits || a.i - b.i); }
    function rival() {
      const cs = d.cases || [], chips = `<div class="lo-chips">${cs.map(c => `<button type="button" class="lo-chip" data-rival="${esc(c.key)}" data-k="rc:${esc(c.key)}" aria-pressed="${!!case_ && case_.key === c.key}">${esc(c.label)}</button>`).join("")}</div>`;
      if (!case_) return put($("tac-r"), (cs.length ? chips : "") + `<p class="tac-dim">${cs.length ? "Pick a question. Each measurement is held against every explanation, and what speaks against one counts, not what fits." : "There is no question to compare explanations for right now."}</p>`);
      if (case_.wait) return put($("tac-r"), chips + `<p class="tac-dim">Collecting what is measured…</p>`);
      if (!case_.r.ok) return put($("tac-r"), chips + `<p class="tac-none">${esc(case_.r.error || "It could not be read.")}</p>`);
      const r = case_.r, k = rank(r), tie = k[0].against === k[1].against, key = [k[0].i, k[1].i].sort((a, b) => a - b).join("-"), most = Math.max(1, ...k.map(x => x.against));
      put($("tac-r"), chips + `<ol class="tac-hyp">${k.map((x, n) => `<li class="${!n || tie && x.against === k[0].against ? "best" : ""}"><i>${x.i + 1}</i><span>${esc(x.name)}</span><u><b style="width:${x.against / most * 100}%"></b></u><em>${x.against} against</em></li>`).join("")}</ol>
        <p class="tac-verdict">${tie ? `“${esc(k[0].name)}” and “${esc(k[1].name)}” can't be told apart with what is measured.` : `Least contradicted: ${esc(k[0].name)}.`}${r.checks[key] ? ` <b>What would tell the first two apart:</b> ${esc(r.checks[key])}` : ""}</p>
        <table class="tac-mx"><thead><tr><th>MEASURED</th>${r.hyps.map((h, n) => `<th title="${esc(h)}">${n + 1}</th>`).join("")}</tr></thead><tbody>${r.evidence.map((e, n) => `<tr><td>${esc(e.text)}<small>${esc(e.source)}${e.at ? `, ${hm(e.at)}` : ""}</small></td>${e.cells.map((c, m) => `<td><button type="button" class="${c}${(case_.mine || {})[n + ":" + m] ? " mine" : ""}" data-cell="${n}:${m}" data-k="x${n}:${m}" aria-label="${esc(r.hyps[m])}: ${c === "C" ? "fits" : c === "I" ? "speaks against it" : "says nothing"}">${c === "C" ? "fits" : c === "I" ? "against" : "–"}</button></td>`).join("")}</tr>`).join("")}</tbody></table>
        <p class="tac-dim">${esc(r.note)}${case_.mine ? ` <button type="button" class="lo-b" data-act="table" data-k="tb">BACK TO THE FIXED TABLE</button>` : ""}</p>`);
    }
    async function compare(key, jump) {
      case_ = { key, wait: true }; rival(); if (jump) see($("tac-rival"));
      let r; try { r = await (await fetch("/api/tactical/rivals?case=" + encodeURIComponent(key))).json(); } catch (e) { r = { ok: false, error: "BUCS does not answer right now" }; }
      if (case_ && case_.key === key) { case_ = { key, r, first: JSON.stringify(r) }; rival(); }
    }

    // ── the AI's words: only when you ask, every sentence with its line ──
    function words() {
      const e = d.ai || {}, box = e.on && !e.here ? `<label class="tac-own"><input type="checkbox" id="tac-mineok" data-own ${mine ? "checked" : ""}> also send the lines about my own day and area</label>` : "";
      let h = !e.on ? `<p class="tac-dim">No AI is connected. The four columns are complete without one.</p>` : `<div class="tac-do"><button type="button" class="cmd-btn" data-act="ai" data-k="ai"${aiBusy ? " disabled" : ""}>${aiBusy ? "IT WRITES…" : "PUT IT IN WORDS"}</button>${box}</div><p class="tac-dim">${e.here ? `${esc(e.name)} runs on this PC, so nothing leaves it.` : `Goes to ${esc(e.name)}. ${mine ? "Your own lines go along." : "Lines about your own day, your zones and your area stay here."}`}</p>`;
      if (ai && !ai.ok) h += `<p class="tac-none">${esc(ai.error)}</p>`;
      else if (ai && ai.ai) h += `<div class="tac-ai">${ai.lines.map(l => `<p>${esc(l.text)} ${l.refs.map(r => `<button type="button" class="tac-ref" data-pick="${esc(r.id)}" title="Show line ${r.n}">${r.n}</button>`).join("")}</p>`).join("") || `<p class="tac-none">No sentence of the answer was covered by a line of the picture.</p>`}</div>${ai.struck.length ? `<details><summary>${s_(ai.struck.length, "sentence")} struck out by the check</summary>${ai.struck.map(x => `<p><s>${esc(x.text)}</s><small>${esc(x.why)}</small></p>`).join("")}</details>` : ""}<p class="tac-dim">${esc([ai.note, `Written ${hm(ai.ts)} by ${ai.engine}.`, ai.limit].filter(Boolean).join(" "))}</p>`;
      else if (ai && ai.note) h += `<p class="tac-dim">${esc(ai.note)}</p>`;
      put($("tac-ai"), h);
    }

    function pick(id) { sel = id; draw(); }
    const got = x => { if (!x || !x.ok) { if (!d && x) put($("tac-top"), `<p class="tac-dim">${esc(notYet(x))}</p>`); return; } if (!d) ta.firstChild.classList.remove("wait"); d = x; shownAt = x.generated; draw(); };
    // seen = the CHANGED column was on the screen for six seconds in a row; it counts when the section leaves the screen, so the list stands still while you read it
    let read = false; const look = on => { if (on) from = from || performance.now(); else { read = read || from && performance.now() - from > 6000; from = 0; } };
    const seen = () => { look(false); if (read && since === "look" && d && d.full && shownAt > (d.seen || 0)) order("/api/tactical/seen", { at: shownAt }); read = false; };
    if ("IntersectionObserver" in window) new IntersectionObserver(es => look(es[es.length - 1].isIntersecting && !document.hidden), { threshold: .2 }).observe($("tac-changed"));
    const line = live(ta, 20, () => "/api/tactical?since=" + since, got, ["tripwire", "decision", "incident", "zone_alert", "location"], on => { if (!on) seen(); });
    ta.addEventListener("change", e => { if (e.target.id === "tac-mineok") { mine = e.target.checked; words(); } });
    ta.addEventListener("click", async e => {
      const b = e.target.closest("button"); if (!b || !ta.contains(b)) return;
      const x = b.dataset;
      if (x.since) { since = x.since; for (const o of ta.querySelectorAll("[data-since]")) o.setAttribute("aria-pressed", o === b); line.again(); }
      else if (x.pick) pick(x.pick);
      else if (x.go) go(x.go);
      else if (x.say) { if (window.askBucs) window.askBucs(x.say); }
      else if (x.rival) compare(x.rival, !b.closest("#tac-r"));
      else if (x.cell) { const [n, m] = x.cell.split(":"), row = case_.r.evidence[n]; row.cells[m] = { C: "I", I: "N", N: "C" }[row.cells[m]]; (case_.mine = case_.mine || {})[x.cell] = 1; rival(); }
      else if (x.wire) { b.disabled = true; const r = await order("/api/tripwires", { signal: x.wire }); if (log("tripwires", r, "BUCS watches it and calls out when it gets worse", "Not watched")) wired[x.wire] = 1; draw(); if (!r.ok) b.disabled = false; }
      else if (x.decide) { b.disabled = true; const r = await order("/api/decisions/execute", { id: x.decide }); log("decision", r, "Approved", "Not done"); if (!r.ok) b.disabled = false; line.now(); }
      else if (x.act === "seen") { const r = await order("/api/tactical/seen", { at: shownAt }); if (r.ok) { if (since !== "look") { since = "look"; for (const o of ta.querySelectorAll("[data-since]")) o.setAttribute("aria-pressed", o.dataset.since === "look"); line.again(); } else line.now(); } else if (typeof orderNote === "function") orderNote("MARK AS SEEN", r.error); }      // eslint-disable-line no-undef
      else if (x.act === "all") { all = !all; draw(); }
      else if (x.act === "table") { case_ = { key: case_.key, r: JSON.parse(case_.first), first: case_.first }; rival(); }
      else if (x.act === "ai") { aiBusy = true; ai = null; words(); ai = await order("/api/tactical/explain", { mine }); aiBusy = mine = false; words(); }      // your own lines: for this one time
    });
  }

  /* ═══ TRIPWIRES ═══════════════════════════════════════════════════════════ */
  if (tw) {
    const STATE = { holds: "HOLDS", broken: "BROKEN", unknown: "NOT KNOWN", waits: "LATER", over: "OVER", new: "FIRST LOOK" };
    let d = null, ed = null, useAi = false, busy = false, note = "", open = null, sure = "";
    tw.innerHTML = `<div class="bs-card ft-card tac tw"><div class="ft-head"><div class="ft-head-txt"><div class="ft-kicker">WHAT YOUR PLAN RESTS ON</div><div class="bs-title">TRIPWIRES</div>
        <div class="bs-sub">Write a plan. BUCS finds what it rests on, watches it and calls out when it no longer holds.</div></div><div class="ft-actions" id="tw-n"></div></div>
      <div id="tw-full"><form class="tw-ask" id="tw-ask"><input id="tw-text" required pattern=".*\\S.*" maxlength="600" autocomplete="off" aria-label="Your plan" placeholder="Site visit tomorrow 3 to 6 pm by car, as long as it stays dry"><button class="cmd-btn" type="submit" id="tw-go">DRAFT IT</button></form>
        <div class="lo-chips" id="tw-offers"></div><p class="tw-note" id="tw-note" role="status" hidden></p><div id="tw-draft"></div>
        <div class="tw-two"><section><h4>ARMED PLANS</h4><div class="tw-plans" id="tw-plans"></div></section><section><h4>CALLED OUT</h4><div class="tac-list" id="tw-log"></div></section></div></div></div>`;
    const $ = i => document.getElementById(i);
    const swap = (says, a, b) => a == null || a === b ? says : says.replace(new RegExp(`(^|[^\\d.])${String(a).replace(".", "\\.")}(?![\\d.])`), `$1${b}`);
    function draft() {
      const x = d.draft;
      if (!x) ed = null; else if (!ed || ed.ts !== x.ts) ed = { ts: x.ts, name: x.name, text: x.text, open: x.open, by: x.by, voice: true, alerts: true, wires: x.wires.map(w => ({ ...w, on: true, was: w.limit })) };
      if (!ed) return put($("tw-draft"), "");
      const f = document.activeElement; if (f && f.matches("input[type=number], #tw-name") && $("tw-draft").contains(f)) return;      // you are writing in it
      const free = Object.entries(d.senses).filter(([k, s]) => s.limit != null && !ed.wires.some(w => w.sense === k));
      put($("tw-draft"), `<div class="tw-box"><header><input id="tw-name" maxlength="80" aria-label="Name of the plan" value="${esc(ed.name)}"><small>drafted by ${esc(ed.by)}, not watched yet</small></header>
        <ul class="tw-w">${ed.wires.map((w, n) => { const s = d.senses[w.sense]; return `<li class="${w.on ? "" : "off"}"><label><input type="checkbox" data-on="${n}" data-k="on${n}" ${w.on ? "checked" : ""}><span>${esc(swap(w.says, w.was, w.limit))}${w.ai ? `<small>the AI: ${esc(w.why || "")}</small>` : ""}</span></label>${w.limit != null ? `<span class="tw-lim">limit <input type="number" data-lim="${n}" data-k="lim${n}" min="${s.lo}" max="${s.hi}" value="${w.limit}" aria-label="Limit in ${esc(s.unit)}"> ${esc(s.unit)}</span>` : ""}<small class="tw-src">${esc(s.src)}</small></li>`; }).join("") || `<li class="tac-none">Nothing in it can be measured.</li>`}</ul>
        ${ed.open.length ? `<p class="tw-open"><b>NOBODY WATCHES THIS, BECAUSE IT CAN'T BE MEASURED:</b> ${ed.open.map(esc).join(" · ")}</p>` : ""}
        <div class="tac-do">${free.length ? `<select id="tw-add" aria-label="Add an assumption"><option value="">+ ADD AN ASSUMPTION</option>${free.map(([k, s]) => `<option value="${k}">${esc(s.name)}</option>`).join("")}</select>` : ""}
          <button type="button" class="lo-b" data-flag="voice" data-k="fv" aria-pressed="${ed.voice}">SAY IT ALOUD</button><button type="button" class="lo-b" data-flag="alerts" data-k="fa" aria-pressed="${ed.alerts}">TO MY CONNECTIONS</button><span class="tw-gap"></span>
          <button type="button" class="cmd-btn" data-act="drop" data-k="drop">DISCARD</button><button type="button" class="cmd-btn tw-arm" data-own data-act="arm" data-k="arm"${busy || !ed.wires.some(w => w.on) ? " disabled" : ""}>ARM ${s_(ed.wires.filter(w => w.on).length, "TRIPWIRE").toUpperCase().replace("TRIPWIRES", "TRIPWIRES")}</button></div></div>`);
    }
    const wire = w => `<li class="tw-l ${w.state}"><div class="tw-says"><b>${esc(w.says)}</b><em>${STATE[w.state] || ""}</em></div><div class="tw-line" aria-hidden="true"><i></i><u></u><u></u><i></i></div><div class="tw-now"><span>${esc(w.now || (w.state === "over" ? "its time has passed" : "not looked at yet"))}</span><small>${esc(w.source || "")}${w.at ? `, ${hm(w.at)}` : ""}${w.checked ? ` · looked ${hm(w.checked)}` : ""}</small></div></li>`;
    function plan(p) {
      const bad = p.wires.filter(w => w.state === "broken").length, always = bad || p.state === "armed" && d.plans.length < 4, wide = always || open === p.id;
      return `<article class="tw-p ${p.state} ${bad ? "bad" : ""}"><header><button type="button" class="tw-t" data-open="${esc(p.id)}" data-k="op:${esc(p.id)}" aria-expanded="${!!wide}"${always ? " disabled" : ""}><b>${esc(p.name)}</b><small>${p.state === "over" ? `over since ${hm(p.ended || p.until)}` : p.state === "paused" ? "paused, nobody looks" : `watched until ${hm(p.until)}`}</small></button><em>${bad ? `${bad} BROKEN` : p.state === "armed" ? p.wires.some(w => w.state === "unknown") ? "PARTLY UNKNOWN" : p.wires.some(w => w.state === "holds") ? "HOLDS" : "LATER" : p.state.toUpperCase()}</em></header>
        ${wide ? `<ul>${p.wires.map(wire).join("")}</ul>${p.open.length ? `<p class="tac-dim">Not watched, because it can't be measured: ${p.open.map(esc).join(" · ")}</p>` : ""}<div class="tac-do">${p.state === "over" ? "" : `<button type="button" class="lo-b" data-do="check" data-id="${esc(p.id)}" data-k="ck:${esc(p.id)}">LOOK NOW</button><button type="button" class="lo-b" data-do="pause" data-id="${esc(p.id)}" data-k="pa:${esc(p.id)}">${p.state === "paused" ? "GO ON" : "PAUSE"}</button><button type="button" class="lo-b" data-do="voice" data-id="${esc(p.id)}" data-k="vo:${esc(p.id)}" aria-pressed="${p.voice}">SAY IT ALOUD</button><button type="button" class="lo-b" data-do="alerts" data-id="${esc(p.id)}" data-k="al:${esc(p.id)}" aria-pressed="${p.alerts}">TO MY CONNECTIONS</button>`}<button type="button" class="lo-b" data-do="remove" data-id="${esc(p.id)}" data-k="rm:${esc(p.id)}">${sure === p.id ? "PRESS AGAIN TO REMOVE" : "REMOVE"}</button></div>` : ""}</article>`;
    }
    function draw() {
      if (!d) return;
      const c = d.counts;
      put($("tw-n"), `<span class="tw-c"><b>${c.plans}</b>ARMED</span><span class="tw-c ok"><b>${c.holds}</b>HOLD</span><span class="tw-c bad"><b>${c.broken}</b>BROKEN</span><span class="tw-c"><b>${c.unknown}</b>NOT KNOWN</span>`);
      if (!d.full) return put($("tw-full"), `<p class="tac-none">The plans themselves are only for the commander.</p>`);
      const a = d.ai || {}, off = d.offers || [];
      put($("tw-offers"), off.map((o, n) => `<button type="button" class="lo-chip" data-offer="${n}" data-k="of${n}">${esc(o.title)} <b>${esc(o.when)}</b></button>`).join("") + (a.on ? `<button type="button" class="lo-chip" data-act="ai" data-k="useai" aria-pressed="${useAi}" title="${a.here ? "It runs on this PC" : `The text of your plan goes to ${esc(a.name)}`}">LET ${a.here ? "THE LOCAL AI" : "THE CLOUD AI"} HELP</button>` : ""));
      $("tw-note").hidden = !note; $("tw-note").textContent = note; $("tw-go").disabled = busy; $("tw-go").textContent = busy ? "ONE MOMENT…" : "DRAFT IT";
      draft();
      put($("tw-plans"), d.plans.map(plan).join("") || `<p class="tac-none">Nothing is armed. Write a plan above, or pick an appointment.</p>`);
      put($("tw-log"), d.log.map(l => `<div class="tw-e ${l.kind}"><em>${{ broke: "BROKEN", again: "HOLDS AGAIN", dark: "NOT KNOWN", over: "OVER" }[l.kind] || ""}</em><span><b>${esc(l.plan)}</b> ${esc(l.text)}</span><small>${hm(l.ts)}</small></div>`).join("") || `<p class="tac-none">Nothing was called out yet.</p>`);
    }
    const got = x => { if (x && x.ok) { if (!d) $("tw-note").hidden = true; d = x; draw(); } else if (!d && x) { $("tw-note").hidden = false; $("tw-note").textContent = notYet(x); } };
    const line = live(tw, 15, () => "/api/tripwires", got, ["tripwire"]);
    async function offer(body) { busy = true; note = ""; draw(); const r = await order("/api/tripwires/draft", body); busy = false; note = r.ok ? r.note : `Not drafted: ${r.error}.`; if (r.ok) { d.draft = r.draft; ed = null; } draw(); }
    $("tw-ask").addEventListener("submit", async e => { e.preventDefault(); const t = $("tw-text").value.trim(); if (!d) await line.now(); if (t && d && !busy) offer({ text: t, ai: useAi }); });
    tw.addEventListener("change", e => {
      const x = e.target.dataset;
      if (x.on) ed.wires[x.on].on = e.target.checked;
      else if (x.lim) { const w = ed.wires[x.lim], v = parseFloat(e.target.value); if (Number.isFinite(v)) w.limit = Math.max(+e.target.min, Math.min(+e.target.max, v)); e.target.blur(); }
      else if (e.target.id === "tw-name") { ed.name = e.target.value; return; }
      else if (e.target.id === "tw-add" && e.target.value) {
        const k = e.target.value, s = d.senses[k], w = ed.wires.find(q => q.from || q.to) || {}, p = ed.wires.find(q => q.spot || q.where) || {};
        ed.wires.push({ sense: k, what: k === "hazard" ? "any" : "", limit: s.limit, was: s.limit, from: w.from, to: w.to, spot: p.spot, where: p.where, says: `${s.name.toLowerCase()}: ${s.fine} ${s.limit} ${s.unit}`.trim(), on: true });
      } else return;
      draw();
    });
    tw.addEventListener("click", async e => {
      const b = e.target.closest("button"); if (!b || !tw.contains(b) || b.type === "submit") return;
      const x = b.dataset;
      if (x.offer) { const o = d.offers[x.offer]; if (!busy) offer({ event: { title: o.title, start: o.start } }); }
      else if (x.flag) { ed[x.flag] = !ed[x.flag]; draw(); }
      else if (x.open) { open = open === x.open ? null : x.open; draw(); }
      else if (x.act === "ai") { useAi = !useAi; draw(); }
      else if (x.act === "drop") { await order("/api/tripwires/drop"); d.draft = null; note = ""; draw(); }
      else if (x.act === "arm") {
        busy = true; draw();
        const pickd = ed.wires.filter(w => w.on).map(({ sense, what, limit, from, to, where, spot, start }) => ({ sense, what, limit, from, to, where, spot, start }));
        const r = await order("/api/tripwires", { name: ed.name, text: ed.text, wires: pickd, open: ed.open, voice: ed.voice, alerts: ed.alerts }); busy = false;
        if (log("tripwires", r, `${esc(ed.name)} is armed`, "Not armed")) { note = r.broken.length ? `Armed. ${s_(r.broken.length, "assumption")} ${r.broken.length === 1 ? "is" : "are"} broken already: ${r.broken.join("; ")}.` : "Armed. BUCS calls out when one of them breaks."; d.draft = null; ed = null; open = r.id; $("tw-text").value = ""; } else note = `Not armed: ${r.error}.`;
        draw(); line.now();
      } else if (x.do) {
        if (x.do === "remove" && sure !== x.id) { sure = x.id; draw(); return; }
        sure = ""; b.disabled = true;
        const r = await order(`/api/tripwires/${x.id}/${x.do}`); if (!r.ok) note = `Not done: ${r.error}.`; b.disabled = false; line.now();
      }
    });
  }
})();
