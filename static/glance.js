/* v11 · GLANCE (smartgear.py): one large card at a time. ◀ ▶ or a swipe turn the cards, ▲ ▼ scroll, Enter opens the menu, FLOAT puts the card into the room (WebXR).
   GET /api/glance/feed every 10 s while it is seen. Without a pass it shows four digits that the operator allows at the PC. It never sends an order. */
(() => {
  "use strict";
  /* pure parts, tested in Node */
  const wrap = (text, wide, measure) => {                     // words → lines no wider than `wide`
    const out = [""]; for (const w of String(text || "").split(/\s+/).filter(Boolean)) { const l = out[out.length - 1], n = l ? l + " " + w : w; if (!l || measure(n) <= wide) out[out.length - 1] = n; else out.push(w); } return out.filter(Boolean);
  };
  const turn = (i, by, n) => n ? ((i + by) % n + n) % n : 0;
  const mul = (a, b) => { const o = new Float32Array(16); for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) { let s = 0; for (let k = 0; k < 4; k++) s += a[k * 4 + r] * b[c * 4 + k]; o[c * 4 + r] = s; } return o; };      // column-major, as WebGL wants it
  if (typeof module !== "undefined" && module.exports) { module.exports = { wrap, turn, mul }; return; }

  const $ = i => document.getElementById("gl-" + i), root = document.getElementById("gl"), card = $("card"), menu = $("menu");
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const post = async (u, b) => { const r = await fetch(u, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(b) }); let d = {}; try { d = await r.json(); } catch (e) {} return { ...d, ok: r.ok && d.ok !== false }; };
  const keep = { get: (k, d) => { try { const v = localStorage.getItem("bucs.glance." + k); return v == null ? d : v; } catch (e) { return d; } }, set: (k, v) => { try { localStorage.setItem("bucs.glance." + k, v); } catch (e) {} } };
  let feed = null, at = 0, last = 0, timer = 0, pairing = false, auto = 0, shown = "", xr = null;
  const me = /Quest|OculusBrowser/i.test(navigator.userAgent) ? "Meta Quest" : /Vision/i.test(navigator.userAgent) ? "Vision Pro" : /Android/i.test(navigator.userAgent) ? "Android device" : /iPhone|iPad/i.test(navigator.userAgent) ? "iPhone or iPad" : "Glasses or headset";

  function lines(c) {
    if (c.gap) return `<p class="gl-gap">No answer from the source: ${esc(c.gap)}</p>`;
    if (!c.lines.length) return `<p class="gl-gap">${esc(c.empty || "Nothing now.")}</p>`;
    return c.lines.map(l => l.big ? `<div class="gl-l big"><strong>${esc(l.big)}</strong><b>${esc(l.text)}</b><small>${esc(l.small)}</small></div>` : `<div class="gl-l${l.warn ? " warn" : ""}"><b>${esc(l.text)}</b><small>${esc(l.small)}</small></div>`).join("");
  }
  function draw() {
    if (!feed || pairing) return; const cs = feed.cards; at = turn(at, 0, cs.length); const c = cs[at];
    $("name").textContent = c ? "" : feed.name; $("nav").hidden = false; root.classList.toggle("old", Date.now() - last > 45000);
    $("dots").innerHTML = cs.map((x, i) => `<i class="${i === at ? "on" : ""}"></i>`).join("");
    const html = c ? `<h1>${esc(c.title)}</h1>${lines(c)}${c.source ? `<p class="gl-src">${esc(c.source)}${c.as_of ? " · " + esc(c.as_of) : ""}</p>` : ""}` : `<p class="gl-gap">No card is switched on for this device. Choose some in SMART DEVICES.</p>`;
    if (html !== shown) { shown = html; card.innerHTML = html; } if (xr) xr.dirty = true;
  }
  const go = by => { if (!feed || !feed.cards.length) return; at = turn(at, by, feed.cards.length); shown = ""; card.scrollTop = 0; draw(); };
  const clock = () => { const d = new Date(); $("time").textContent = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); setTimeout(clock, (60 - d.getSeconds()) * 1000 + 30); };

  async function pull() {
    clearTimeout(timer); if (document.hidden && !xr) return;
    try {
      const r = await fetch("/api/glance/feed", { cache: "no-store" }), d = await r.json();
      if (d.ok) { feed = d; last = Date.now(); draw(); } else if (d.pair && !pairing) return pair(); else draw();
    } catch (e) { root.classList.add("old"); if (!feed) card.innerHTML = `<p class="gl-gap">Your PC does not answer. Is BUCS running, and Tailscale on both?</p>`; else draw(); }
    timer = setTimeout(pull, 10000);
  }
  async function pair() {
    pairing = true; $("nav").hidden = true; const link = /^#([\w-]{20,40})$/.exec(location.hash); if (location.hash) history.replaceState(null, "", location.pathname);
    const done = () => { pairing = false; shown = ""; pull(); };
    const fail = t => { card.innerHTML = `<div class="gl-pair"><p>${esc(t)}</p><button type="button" data-again>ASK AGAIN</button></div>`; const b = card.querySelector("button"); b.onclick = pair; b.focus(); };
    try {
      if (link) { const r = await post("/api/glance/claim", { link: link[1], name: me }); if (r.ok) return done(); return fail(r.error || "That code has ended."); }
      const h = await post("/api/glance/hello", { name: me }); if (!h.ok) return fail(h.error || "BUCS did not answer.");
      card.innerHTML = `<div class="gl-pair"><p>Allow this device in SMART DEVICES on your PC</p><strong>${esc(h.code)}</strong><p>The same four digits stand there. This page can only read.</p></div>`;
      const ask = async () => { let r; try { r = await post("/api/glance/claim", { id: h.id, key: h.key }); } catch (e) { return setTimeout(ask, 4000); } if (r.waiting) return setTimeout(ask, 2000); if (r.ok) return done(); fail(r.error || "That request has ended."); };
      setTimeout(ask, 2000);
    } catch (e) { fail("Your PC does not answer."); }
  }

  // ── menu ──
  const SIZES = [1, 1.25, 1.5, 0.85], LOOKS = { colour: "full colour", mono: "green, for one-colour glasses" };
  let size = SIZES.includes(+keep.get("size", 1)) ? +keep.get("size", 1) : 1, look = keep.get("look", "colour"), every = +keep.get("auto", 0) || 0, can = "";
  function apply() { document.documentElement.style.setProperty("--size", size); document.documentElement.classList.toggle("mono", look === "mono"); clearInterval(auto); if (every) auto = setInterval(() => { if (!document.hidden && !menu.open) go(1); }, every * 1000); }
  function items() {
    $("items").innerHTML = [["size", "TEXT SIZE", `${Math.round(size * 100)} %`], ["auto", "TURN BY ITSELF", every ? `every ${every} seconds` : "off"], ["look", "COLOUR", LOOKS[look]], ["full", "FULL SCREEN", document.fullscreenElement ? "on" : "off"], ...(can ? [["float", "FLOAT", can === "immersive-ar" ? "in your room" : "in a dark room"]] : []), ["close", "CLOSE", ""]].map(([k, l, s]) => `<button type="button" data-do="${k}">${l}<small>${esc(s)}</small></button>`).join("");
  }
  function open() { items(); menu.showModal(); $("items").querySelector("button").focus(); }
  $("items").addEventListener("click", async e => {
    const b = e.target.closest("[data-do]"); if (!b) return; const k = b.dataset.do;
    if (k === "size") { size = SIZES[(SIZES.indexOf(size) + 1) % SIZES.length]; keep.set("size", size); } else if (k === "auto") { every = every === 0 ? 8 : every === 8 ? 20 : 0; keep.set("auto", every); } else if (k === "look") { look = look === "mono" ? "colour" : "mono"; keep.set("look", look); }
    else if (k === "full") { try { document.fullscreenElement ? await document.exitFullscreen() : await document.documentElement.requestFullscreen(); } catch (x) {} } else { menu.close(); if (k === "float") float(); return; }
    apply(); items(); const n = $("items").querySelector(`[data-do=${k}]`); if (n) n.focus();
  });
  addEventListener("keydown", e => {
    if (menu.open) { const bs = [...$("items").querySelectorAll("button")], i = bs.indexOf(document.activeElement), step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key]; if (step) { e.preventDefault(); bs[turn(Math.max(0, i), step, bs.length)].focus(); } return; }
    if (e.key === "ArrowRight") go(1); else if (e.key === "ArrowLeft") go(-1); else if (e.key === "ArrowDown") card.scrollBy({ top: card.clientHeight * 0.7 }); else if (e.key === "ArrowUp") card.scrollBy({ top: -card.clientHeight * 0.7 });
    else if (e.key === "Enter" && !(document.activeElement && document.activeElement.matches("button")) && feed && !pairing) open(); else return; e.preventDefault();
  });
  $("nav").addEventListener("click", e => { const b = e.target.closest("button"); if (!b) return; if (b.dataset.go) go(+b.dataset.go); else open(); b.blur(); });
  let down = null; card.addEventListener("pointerdown", e => { down = [e.clientX, e.clientY]; }); card.addEventListener("pointerup", e => { if (!down) return; const dx = e.clientX - down[0], dy = e.clientY - down[1]; down = null; if (Math.abs(dx) > 50 && Math.abs(dx) > 1.5 * Math.abs(dy)) go(dx < 0 ? 1 : -1); });

  // ── FLOAT: one card as a pane 1.3 m in front of where you stood (WebXR Device API, https only) ──
  function paint(cv) {
    const c = cv.getContext("2d"), W = cv.width, H = cv.height; c.clearRect(0, 0, W, H); c.fillStyle = "rgba(0,6,14,.82)"; c.beginPath(); c.roundRect(4, 4, W - 8, H - 8, 40); c.fill(); c.lineWidth = 4; c.strokeStyle = "#00d9ff"; c.stroke();
    const f = (px, w = 600) => { c.font = `${w} ${px}px Rajdhani, "Segoe UI", system-ui, sans-serif`; }, x = feed && feed.cards[at]; let y = 86; f(40, 800); c.fillStyle = "#00d9ff"; c.fillText(x ? x.title : "GLANCE", 60, y); f(44, 700); c.fillStyle = "#fff"; c.textAlign = "right"; c.fillText($("time").textContent, W - 60, y); c.textAlign = "left"; y += 30;
    if (!x) return; if (x.source) { f(26, 500); c.fillStyle = "#6f93aa"; c.fillText(`${x.source}${x.as_of ? " · " + x.as_of : ""}`.slice(0, 70), 60, H - 30); } const text = (t, px, col, w) => { f(px, w); c.fillStyle = col; for (const l of wrap(t, W - 120, s => c.measureText(s).width)) { y += px * 1.18; if (y > H - 62) return; c.fillText(l, 60, y); } };
    if (x.gap || !x.lines.length) return text(x.gap ? "No answer from the source: " + x.gap : x.empty || "Nothing now.", 44, "#a9cbe0");
    for (const l of x.lines) { if (l.big) { text(`${l.big}  ${l.text || ""}`, 110, "#fff", 800); } else text(l.text, 50, l.warn ? "#ffb35c" : "#eaf8ff", 700); text(l.small, 32, "#8db4cc"); y += 16; if (y > H - 90) break; }
  }
  async function float() {
    const no = () => card.insertAdjacentHTML("beforeend", `<p class="gl-gap">The headset did not allow it.</p>`); let s;
    try { s = await navigator.xr.requestSession(can, { optionalFeatures: ["local-floor"] }); } catch (e) { return no(); }
    try { await room(s); } catch (e) { xr = null; try { await s.end(); } catch (x) {} no(); }        // never leave somebody in an empty room
  }
  async function room(s) {
    const cv = document.createElement("canvas"); cv.width = 1024; cv.height = 640; const cvs = document.createElement("canvas"), gl = cvs.getContext("webgl", { xrCompatible: true, alpha: true, antialias: true }); if (gl.makeXRCompatible) await gl.makeXRCompatible();
    s.updateRenderState({ baseLayer: new XRWebGLLayer(s, gl) }); const space = await s.requestReferenceSpace("local");                                  // eslint-disable-line no-undef
    const sh = (t, src) => { const o = gl.createShader(t); gl.shaderSource(o, src); gl.compileShader(o); return o; }, p = gl.createProgram();
    gl.attachShader(p, sh(gl.VERTEX_SHADER, "attribute vec2 a;uniform mat4 m;varying vec2 u;void main(){u=vec2(a.x*.5+.5,.5-a.y*.5);gl_Position=m*vec4(a.x*.6,a.y*.375,-1.3,1.);}")); gl.attachShader(p, sh(gl.FRAGMENT_SHADER, "precision mediump float;varying vec2 u;uniform sampler2D t;void main(){gl_FragColor=texture2D(t,u);}")); gl.linkProgram(p); gl.useProgram(p);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW); const a = gl.getAttribLocation(p, "a"); gl.enableVertexAttribArray(a); gl.vertexAttribPointer(a, 2, gl.FLOAT, false, 0, 0);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture()); for (const [k, v] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); const m = gl.getUniformLocation(p, "m");
    xr = { dirty: true, s, frames: 0 }; let minute = "";
    s.addEventListener("select", () => go(1)); s.addEventListener("squeeze", () => go(-1)); s.addEventListener("end", () => { xr = null; pull(); });
    const frame = (t, fr) => {
      s.requestAnimationFrame(frame); const pose = fr.getViewerPose(space), layer = s.renderState.baseLayer; gl.bindFramebuffer(gl.FRAMEBUFFER, layer.framebuffer); gl.clearColor(0, 0, 0, can === "immersive-ar" ? 0 : 1); gl.clear(gl.COLOR_BUFFER_BIT); if (!pose) return;
      const now = $("time").textContent; if (xr && (xr.dirty || now !== minute)) { minute = now; xr.dirty = false; paint(cv); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, cv); }
      for (const v of pose.views) { const q = layer.getViewport(v); gl.viewport(q.x, q.y, q.width, q.height); gl.uniformMatrix4fv(m, false, mul(v.projectionMatrix, v.transform.inverse.matrix)); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); } if (xr) xr.frames++;
    };
    s.requestAnimationFrame(frame);
  }
  (async () => { if (!navigator.xr) return; for (const m of ["immersive-ar", "immersive-vr"]) try { if (await navigator.xr.isSessionSupported(m)) { can = m; return; } } catch (e) {} })();
  document.addEventListener("visibilitychange", () => { if (!document.hidden && !pairing) pull(); });
  addEventListener("resize", () => { shown = ""; draw(); });
  apply(); clock(); pull(); window.Glance = { go, open, float, get xr() { return xr; }, get at() { return at; } };
})();
