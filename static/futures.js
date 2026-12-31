/* v11.1 · 82 FUTURES (futures.py): every calculated run of the next two days as one strand, and your plan put into all of them. Strands in which it fails end where it fails.
   Nothing is asked while the section is off the screen; the picture is drawn once and again only when something changed. Everything from outside is escaped. */
(() => {
  "use strict";
  const box = document.getElementById("futures-mount"); if (!box) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const B = "/api/futures", still = matchMedia("(prefers-reduced-motion: reduce)");
  const post = (p, b) => bucsOrder(B + p, b).catch(() => ({ ok: false, error: "BUCS did not answer" }));                                            // eslint-disable-line no-undef
  const load = async p => { const r = await fetch(B + p).catch(() => null); if (!r) return { ok: false, error: "BUCS did not answer" }; const d = await r.json().catch(() => null); return d && (r.ok || d.error) ? d : { ok: false, error: r.status === 404 ? "This part starts after BUCS itself has been restarted" : "BUCS gave no usable answer" }; };
  const dot = s => /[.!?…]$/.test(s) ? s : s + ".";
  const WHY = { rain: "rain", gust: "gusts", low: "cold", high: "heat", cloud: "cloud" };
  const LIM = [["rain", "Rain below", "mm", .1], ["gust", "Gusts below", "km/h", 5], ["low", "Not colder than", "°C", 1], ["high", "Not warmer than", "°C", 1]];
  box.innerHTML = `<div class="bs-card ft-card xi fu">
    <div class="ft-head"><div class="ft-head-txt"><div class="ft-kicker">EVERY RUN OF TWO WEATHER CENTRES</div><div class="bs-title">82 FUTURES</div><div class="bs-sub" id="fu-sub">The next two days, calculated 82 times. Put your plan into all of them.</div></div>
      <form class="fu-place"><input type="text" id="fu-where" maxlength="80" autocomplete="off" aria-label="Place" placeholder="Your place"><button class="cmd-btn" type="submit">LOOK AHEAD</button></form></div>
    <div class="fu-stage"><canvas id="fu-cv" role="img" aria-label="The futures are not loaded yet"></canvas><div class="fu-tip" id="fu-tip" hidden></div><div class="fu-veil" id="fu-veil" role="status"></div></div>
    <div class="fu-key" aria-hidden="true"><span><i class="e"></i>ECMWF</span><span><i class="n"></i>NOAA</span><span><i class="w"></i>RAIN</span><span><i class="x"></i>YOUR PLAN ENDS</span><span id="fu-hour"></span></div>
    <div class="fu-acts" role="group" aria-label="What do you want to do?"></div>
    <div class="fu-row" id="fu-row" role="group" aria-label="In how many futures it works, by hour of beginning"></div>
    <div class="fu-out" id="fu-out" aria-live="polite"></div>
    <details class="fu-more"><summary>MY OWN LIMITS</summary><div class="fu-lims"></div></details>
    <div class="fu-plans" id="fu-plans"></div><p class="xi-foot" id="fu-foot"></p></div>`;
  const $ = s => box.querySelector(s), cv = $("#fu-cv"), veil = $("#fu-veil"), tip = $("#fu-tip");
  let d = null, act = "walk", w = null, own = {}, dur = 0, cur = -1, seen = false, at = 0, asked = 0, tries = 0, timer = 0, frame = 0, grow = 1;
  try { act = localStorage.getItem("bucs.futures") || act; } catch (e) {}
  const loc = t => new Date((t + (d ? d.off : 0)) * 1000);                                      // the clock of the place that is looked at
  const hm = t => loc(t).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" });
  const day = t => { const n = Math.floor((t + d.off) / 86400) - Math.floor((Date.now() / 1000 + d.off) / 86400); return n === 0 ? "Today" : n === 1 ? "Tomorrow" : loc(t).toLocaleDateString("en-GB", { weekday: "long", timeZone: "UTC" }); };
  const share = (a, n) => a / n >= .8 ? "good" : a / n >= .5 ? "fair" : "poor";

  /* ═══ the picture ═══ */
  const pad = { l: 38, r: 12, t: 22, b: 24 };
  function geo() {
    const W = cv.clientWidth, H = cv.clientHeight, n = d.times.length - 1; let lo = 1e9, hi = -1e9;
    for (const r of d.runs) for (const t of r.t) { if (t < lo) lo = t; if (t > hi) hi = t; }
    lo = Math.floor(lo - 1); hi = Math.ceil(hi + 1);
    return { W, H, n, lo, hi, x: i => pad.l + (W - pad.l - pad.r) * i / n, y: v => pad.t + (H - pad.t - pad.b) * (1 - (v - lo) / (hi - lo)) };
  }
  function draw() {
    if (!d || !cv.clientWidth) return;
    const g = geo(), k = Math.min(2, devicePixelRatio || 1), css = getComputedStyle(box), C = n => css.getPropertyValue(n).trim();
    if (cv.width !== Math.round(g.W * k)) cv.width = Math.round(g.W * k); if (cv.height !== Math.round(g.H * k)) cv.height = Math.round(g.H * k);
    const c = cv.getContext("2d"); c.setTransform(k, 0, 0, k, 0, 0); c.clearRect(0, 0, g.W, g.H);
    const acc = C("--accent") || "#00d9ff", dim = C("--text-dim") || "#6b94b4", err = C("--error") || "#ff5555", second = C("--fu-2") || "#b58cff", wet = "#5aa2ff";
    c.fillStyle = "rgba(2, 6, 18, .55)"; for (let i = 0; i < g.n; i++) if (d.night[i] && d.night[i + 1]) c.fillRect(g.x(i), pad.t, g.x(i + 1) - g.x(i) + .6, g.H - pad.t - pad.b);
    c.font = "600 11px Rajdhani, sans-serif"; c.textBaseline = "middle"; c.lineWidth = 1; const stepY = g.hi - g.lo > 24 ? 10 : g.hi - g.lo > 10 ? 5 : 2;
    c.textAlign = "right"; for (let v = Math.ceil(g.lo / stepY) * stepY; v < g.hi; v += stepY) { c.strokeStyle = "rgba(120, 170, 210, .10)"; c.beginPath(); c.moveTo(pad.l, g.y(v)); c.lineTo(g.W - pad.r, g.y(v)); c.stroke(); c.fillStyle = dim; c.fillText(v + "°", pad.l - 7, g.y(v)); }
    c.textAlign = "center"; let last = -99;
    d.times.forEach((t, i) => { const h = loc(t).getUTCHours(), mid = h === 0, gap = g.W < 560 ? 12 : 6; if (h % gap || g.x(i) - last < 34) return; last = g.x(i); if (mid) { c.strokeStyle = "rgba(140, 190, 230, .28)"; c.beginPath(); c.moveTo(g.x(i), pad.t); c.lineTo(g.x(i), g.H - pad.b); c.stroke(); } c.fillStyle = mid ? C("--text") || "#c8e6ff" : dim; c.fillText(mid ? loc(t).toLocaleDateString("en-GB", { weekday: "short", timeZone: "UTC" }).toUpperCase() : String(h).padStart(2, "0"), Math.min(g.W - 14, Math.max(g.x(i), 14)), g.H - pad.b / 2 + 1); });
    const p = w && w.ok ? w.pick : null, a = p ? d.times.indexOf(p.start) : -1, b = p ? d.times.indexOf(p.end) : -1;
    if (p && a >= 0) { c.fillStyle = "rgba(255, 255, 255, .055)"; c.fillRect(g.x(a), pad.t, g.x(b) - g.x(a), g.H - pad.t - pad.b); }
    const edge = grow * g.n, ends = [];
    d.runs.forEach((r, m) => {
      const br = p && p.breaks.length === d.runs.length ? p.breaks[m] : null, stop = br ? br[0] : g.n, base = r.m === "noaa" ? second : acc;
      for (const part of [0, 1]) {                                                              // up to the failure, and the pale rest that does not happen for the plan
        const i0 = part ? stop : 0, i1 = Math.min(part ? g.n : stop, edge); if (i1 <= i0) continue;
        c.strokeStyle = base; c.globalAlpha = part ? .07 : br ? .3 : .44; c.lineWidth = part ? 1 : 1.15; c.beginPath(); c.moveTo(g.x(i0), g.y(r.t[i0]));
        for (let i = i0 + 1; i < i1; i++) c.quadraticCurveTo(g.x(i), g.y(r.t[i]), g.x(i + .5), (g.y(r.t[i]) + g.y(r.t[Math.min(g.n, i + 1)])) / 2); if (i1 === (part ? g.n : stop)) c.lineTo(g.x(i1), g.y(r.t[i1])); c.stroke();
        c.strokeStyle = wet; c.lineCap = "round";
        for (let i = i0 + 1; i <= i1; i++) if (r.r[i] >= .1) { c.globalAlpha = part ? .08 : .3 + Math.min(.55, r.r[i] * .22); c.lineWidth = 1.2 + Math.min(4.5, r.r[i] * .9); c.beginPath(); c.moveTo(g.x(i - .5), (g.y(r.t[i - 1]) + g.y(r.t[i])) / 2); c.quadraticCurveTo(g.x(i), g.y(r.t[i]), g.x(Math.min(g.n, i + .5)), (g.y(r.t[i]) + g.y(r.t[Math.min(g.n, i + 1)])) / 2); c.stroke(); }
        c.lineCap = "butt";
      }
      if (br && stop <= edge) ends.push([g.x(stop), g.y(r.t[stop])]);
    });
    c.globalAlpha = 1; c.fillStyle = err; for (const [x, y] of ends) { c.beginPath(); c.arc(x, y, 2.6, 0, 7); c.fill(); }
    if (cur >= 0) { c.strokeStyle = "rgba(255, 255, 255, .55)"; c.lineWidth = 1; c.beginPath(); c.moveTo(g.x(cur), pad.t); c.lineTo(g.x(cur), g.H - pad.b); c.stroke(); }
  }
  const paint = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(draw); };
  function unfold() {                                                                           // the strands grow once, from now into the two days
    cancelAnimationFrame(frame); if (still.matches || document.hidden) { grow = 1; return draw(); }
    const t0 = performance.now(), go = t => { grow = Math.min(1, Math.max(0, (t - t0) / 1300)); grow = 1 - (1 - grow) ** 3; draw(); if (grow < 1) frame = requestAnimationFrame(go); }; frame = requestAnimationFrame(go); setTimeout(() => { if (grow < 1) { grow = 1; paint(); } }, 2200);
  }
  function hour(i) {
    cur = i; if (i < 0 || !d) { tip.hidden = true; $("#fu-hour").textContent = ""; return paint(); }
    const n = d.runs.length, k = Math.max(1, i), t = d.runs.map(r => r.t[i]).sort((x, y) => x - y), gs = d.runs.map(r => r.g[k]).sort((x, y) => x - y), wet = d.runs.filter(r => r.r[k] >= .1).length, g = geo();
    tip.innerHTML = `<b>${esc(day(d.times[i]))} ${hm(d.times[i])}</b><span>${Math.round(t[0])}° to ${Math.round(t[n - 1])}°</span><span>rain in ${wet} of ${n}</span><span>gusts ${gs[Math.floor(n / 10)]} to ${gs[Math.ceil(n * .9) - 1]} km/h</span>`; tip.hidden = false;
    const W = tip.offsetWidth; tip.style.left = Math.max(4, Math.min(g.W - W - 4, g.x(i) < g.W / 2 ? g.x(i) + 12 : g.x(i) - W - 12)) + "px"; paint();
  }
  const near = e => { const r = cv.getBoundingClientRect(), g = geo(); return Math.max(0, Math.min(g.n, Math.round((e.clientX - r.left - pad.l) / (g.W - pad.l - pad.r) * g.n))); };
  cv.addEventListener("pointermove", e => { if (d) hour(near(e)); }); cv.addEventListener("pointerleave", e => { if (e.pointerType === "mouse") hour(-1); });
  cv.addEventListener("click", e => { if (d) { hour(near(e)); const i = near(e); if (w && w.ok && w.rows[i] && w.rows[i].hit != null) plan(w.rows[i].t); } });

  /* ═══ the plan ═══ */
  function chips() {
    if (!d) return; if (!d.acts[act]) act = Object.keys(d.acts)[0];
    box.querySelector(".fu-acts").innerHTML = Object.entries(d.acts).map(([k, a]) => `<button type="button" data-act="${esc(k)}" aria-pressed="${k === act}">${esc(a.name)}</button>`).join("") + `<label class="fu-dur"><select id="fu-dur" aria-label="How long">${[1, 2, 3, 4, 6, 8].map(h => `<option value="${h}"${h === (dur || d.acts[act].hours) ? " selected" : ""}>${h} ${h === 1 ? "HOUR" : "HOURS"}</option>`).join("")}</select></label>`;
    $(".fu-lims").innerHTML = LIM.map(([k, t, u, s]) => `<label>${t}<span><input type="number" step="${s}" data-lim="${k}" value="${own[k] ?? d.acts[act][k]}">${u}</span></label>`).join("") + `<button type="button" class="cmd-btn" data-go="limits">USE THESE LIMITS</button>`;
  }
  function verdict() {
    const o = $("#fu-out"), row = $("#fu-row"); if (!w) { o.innerHTML = row.innerHTML = ""; return; }
    if (!w.ok) { row.innerHTML = ""; o.innerHTML = `<div class="xi-no" role="status">${esc(dot(w.error.replace(/^./, c => c.toUpperCase())))}</div>`; return paint(); }
    const p = w.pick; let old = "";
    row.innerHTML = w.rows.filter(r => r.hit != null).map(r => { const dd = day(r.t), head = dd !== old ? `<em>${esc(dd)}</em>` : ""; old = dd; return `${head}<button type="button" data-start="${r.t}" class="${share(r.hit, w.n)}" aria-pressed="${r.t === p.start}" style="--h:${Math.round(100 * r.hit / w.n)}%" title="${esc(dd)} ${hm(r.t)}: works in ${r.hit} of ${w.n}" aria-label="${esc(dd)} ${hm(r.t)}, works in ${r.hit} of ${w.n}"><i></i><span>${hm(r.t).slice(0, 2)}</span></button>`; }).join("");
    const why = Object.entries(p.why).map(([k, n]) => `<span class="fu-why">${n} end by ${esc(WHY[k] || k)}</span>`).join("");
    o.innerHTML = `<div class="xi-verdict fu-v ${share(p.hit, p.n)}"><div class="xi-ring" style="--v:${Math.round(100 * p.hit / p.n)}"><b>${p.hit}</b><small>of ${p.n}</small></div><div><p class="xi-say">${esc(p.start === w.best[0].start ? w.say : `${day(p.start)} from ${hm(p.start)} to ${hm(p.end)}: it works in ${p.hit} of ${p.n} futures.`)}</p><div class="fu-whys">${why || (p.hit === p.n ? `<span class="fu-why ok">No future stands in the way</span>` : "")}</div></div>
      <div class="fu-best">${w.best.map((b, i) => `<button type="button" data-start="${b.start}" aria-pressed="${b.start === p.start}"><b>${i ? "OR" : "BEST"} ${esc(day(b.start))} ${hm(b.start)}</b><small>${b.hit} of ${b.n}</small></button>`).join("")}</div></div>`;
    paint();
  }
  async function plan(start) {
    const my = ++asked, lim = Object.keys(own).length ? own : null; if (act === "stars" && !(w && w.ok && w.act === "stars")) $("#fu-out").innerHTML = `<div class="xi-wait" role="status"><i></i>Reading the clouds of all runs…</div>`;
    const r = await post("/plan", { act, place: $("#fu-where").value.trim(), hours: dur || null, start: start || null, limits: lim }); if (my !== asked) return;
    if (r.loading && tries < 8) { tries++; clearTimeout(timer); timer = setTimeout(() => plan(start), 2500); return; }
    w = r; verdict();
  }

  /* ═══ loading ═══ */
  function covered(text, busy) { veil.hidden = !text; veil.className = "fu-veil" + (busy ? " busy" : ""); veil.innerHTML = text ? `${busy ? "<i></i>" : ""}<span>${esc(text)}</span>${busy ? "" : `<button type="button" class="cmd-btn" data-go="again">TRY AGAIN</button>`}` : ""; }
  async function get(fresh) {
    const my = ++at; clearTimeout(timer); if (fresh) { tries = 0; if (!d || fresh === "place") { covered("Reading 82 runs of the next two days. The first look at a region takes up to half a minute.", true); } }
    const r = await load("?place=" + encodeURIComponent($("#fu-where").value.trim())); if (my !== at) return;
    if (!r.ok) { if (r.loading && tries < 12) { tries++; timer = setTimeout(() => get(), 1500); return; } if (!d || fresh === "place") { d = null; w = null; verdict(); $("#fu-plans").innerHTML = ""; const c = cv.getContext("2d"); c.clearRect(0, 0, cv.width, cv.height); covered(dot(String(r.error || "No answer").replace(/^./, c => c.toUpperCase()))); } return; }
    const first = !d || fresh === "place"; d = r; covered("");
    $("#fu-sub").textContent = r.say; cv.setAttribute("aria-label", r.say); if (!$("#fu-where").value) $("#fu-where").placeholder = r.place;
    $("#fu-foot").innerHTML = `<b>WHAT IT CAN'T DO</b> ${esc(r.limit)} Clock of ${esc(r.place)}. ${r.models.map(m => `${esc(m.name)}: ${m.n} runs begun ${hm(m.run)}, ${esc(day(m.run).toLowerCase())}`).join(" · ")} · <a href="https://dynamical.org/catalog/" target="_blank" rel="noopener noreferrer">dynamical.org</a>, CC BY 4.0${r.silent.filter(s => !r.loading).map(s => ` · ${esc(s.name)}: ${esc(dot(s.why))}`).join("")}`;
    $("#fu-plans").innerHTML = r.plans.length ? `<div class="xi-h">YOUR APPOINTMENTS IN ALL FUTURES</div>` + r.plans.map(p => `<div class="fu-p ${share(p.hit, p.n)}"><b>${esc(p.title)}</b><span>${esc(day(p.start))} ${hm(p.start)}</span><i style="--h:${Math.round(100 * p.hit / p.n)}%"></i><span>holds in ${p.hit} of ${p.n}${Object.keys(p.why).length ? ", the rest: " + esc(WHY[Object.keys(p.why)[0]]) : ""}</span></div>`).join("") : "";
    if (first) { chips(); unfold(); } else paint();
    if (r.loading && tries < 12) { tries++; timer = setTimeout(() => get(), 2500); }           // one weather centre is still on its way
    plan(w && w.ok && !first ? w.pick.start : 0);
  }
  box.addEventListener("submit", e => { e.preventDefault(); w = null; get("place"); });
  box.addEventListener("click", e => { const b = e.target.closest("button"); if (!b) return; const s = b.dataset;
    if (s.act) { act = s.act; own = {}; dur = 0; tries = 0; try { localStorage.setItem("bucs.futures", act); } catch (x) {} chips(); plan(); box.querySelector(`[data-act="${CSS.escape(act)}"]`).focus({ preventScroll: true }); }
    else if (s.start) { const r = b.closest(".fu-row"), x = r ? r.scrollLeft : 0; plan(+s.start).then(() => { if (r) { r.scrollLeft = x; const n = r.querySelector(`[data-start="${s.start}"]`); if (n) n.focus({ preventScroll: true }); } }); }
    else if (s.go === "again") get("place");
    else if (s.go === "limits") { own = {}; for (const i of box.querySelectorAll("[data-lim]")) if (i.value !== "" && +i.value !== d.acts[act][i.dataset.lim]) own[i.dataset.lim] = +i.value; plan(); } });
  box.addEventListener("change", e => { if (e.target.id === "fu-dur") { dur = +e.target.value; plan(); } });
  addEventListener("bucs-msg", e => { const m = e.detail || {}; if (m.type !== "futures") return; if (m.act) act = m.act; own = {}; dur = 0; if (m.place) $("#fu-where").value = m.place; if (seen || m.place) { w = null; get(m.place ? "place" : 1); } });      // asked aloud: the picture shows the same
  new ResizeObserver(() => paint()).observe(cv);
  let slow = 0;
  const eye = on => { if (on === seen) return; seen = on; clearInterval(slow); if (on) { if (!d || Date.now() / 1000 - d.read > 1800) get(1); slow = setInterval(() => { if (!document.hidden && d && Date.now() / 1000 - d.read > 1800) get(1); }, 60000); } else clearTimeout(timer); };
  if ("IntersectionObserver" in window) new IntersectionObserver(es => eye(es[es.length - 1].isIntersecting), { rootMargin: "200px" }).observe(box); else eye(true);
  window.Futures = { get, state: () => ({ d, w, act }) };
})();
