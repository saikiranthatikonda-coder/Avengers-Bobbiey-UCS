/* AGENT LINK · v8.6 — the agents see and drive the dashboard like the operator does.
   1. SCREEN REPORT: every few seconds (only when something changed) this tab tells the server what
      it shows: each panel's title + visible text, the Global Activity Map view / mode / selection,
      theme, camera full screen, open dialog. dashboard_context.py serves it to the agents as the
      "On screen now" section, so "what does the world clocks panel say?" is answered from the screen.
   2. UI COMMANDS: the server's {"type":"ui"} messages (voice / chat: "switch the map to live
      satellite", "show Tokyo on the map", "doom theme", "camera full screen", "scroll down") run here
      through the same functions the buttons use.
   3. ASK: a small ◇ ASK chip on every panel puts "About the <panel> panel: " in the command bar.
   4. VOICE BAR under the orb: CONVERSATION · HANDS-FREE · AGENT VOICES, each a real switch.
   Nothing here sends data anywhere but this BUCS server. */
(function () {
  "use strict";
  const $ = s => document.querySelector(s);
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const log = (t, lvl) => { try { logEvent(`<span class="tag">[agents]</span> ${t}`, lvl); } catch (e) { /* app.js not ready */ } };

  // ── 1. screen report ──
  // every signed-in device can read the report, so lines that are the commander's own stay out of it: innerText leaves out what is not visible, and nothing is painted in between
  function shown(n) {
    if (n.closest("[data-stays]")) return "";
    const stays = [...n.querySelectorAll("[data-stays]")];
    stays.forEach(x => x.style.setProperty("visibility", "hidden", "important"));
    const t = n.innerText || "";
    stays.forEach(x => x.style.removeProperty("visibility"));
    return t;
  }
  function panels() {
    const out = [], seen = new Set();
    const vh = innerHeight, own = "#smartgear-mount, #tripwires-mount, #intelligence-mount, #futures-mount, #things-mount, #tactical-mount, #movement-mount, #skywindow-mount, #dayfilm-mount";      // agents read these from the server, each with the rights of whoever asks
    document.querySelectorAll("section.panel, [id$='-mount']").forEach(sec => {
      if (seen.has(sec) || sec.closest("[hidden]") || sec.closest(own)) return;
      seen.add(sec);
      const heads = sec.querySelectorAll(".panel-title, h2, h3");
      const r = sec.getBoundingClientRect();
      const visible = r.bottom > 0 && r.top < vh && r.width > 0;
      if (!heads.length) return;
      // a tall column holds several titled blocks: report each block under its own title
      heads.forEach((h, i) => {
        if (h.closest(own)) return;
        const title = (h.textContent || "").replace("◇ ASK", "").replace(/[ⓘ⚙↻⟳✕×↗⤢★◎+]+/g, " ").replace(/\s+/g, " ").trim();
        if (!title || title.length > 70) return;
        let txt = "", n = h.nextElementSibling, guard = 0;
        while (n && guard++ < 12 && !(heads[i + 1] && (n === heads[i + 1] || n.contains(heads[i + 1])))) {
          if (!n.hidden && n.offsetParent !== null && !n.matches(own) && !n.querySelector(own)) txt += " " + shown(n);
          if (txt.length > 900) break;
          n = n.nextElementSibling;
        }
        if (!txt.trim() && heads.length === 1) txt = shown(sec);
        const hr = h.getBoundingClientRect();
        out.push({ title, visible: visible && hr.bottom > 0 && hr.top < vh, text: txt.replace(/\s+/g, " ").trim().slice(0, 900) });
      });
    });
    return out.slice(0, 40);
  }
  let lastSent = "", lastAt = 0;
  async function report(force) {
    if (document.hidden) return;
    let map = null;
    try { map = window.GlobalMap && window.GlobalMap.screen ? window.GlobalMap.screen() : null; } catch (e) { map = null; }
    const theme = ([...document.body.classList].find(c => c.startsWith("theme-")) || "").slice(6);
    const modal = $(".modal:not([hidden]) .modal-title, #modal:not([hidden]) #modal-title, [role=dialog]:not([hidden]) h2");
    const body = { panels: panels(), map, theme, camfs: !!(window.CamFS && window.CamFS.active),
      modal: modal ? modal.textContent.trim() : null, scroll: scrollY < 200 ? "top" : (innerHeight + scrollY >= document.body.scrollHeight - 200 ? "bottom" : "middle") };
    const key = JSON.stringify(body);
    if (!force && key === lastSent && Date.now() - lastAt < 60000) return;      // unchanged: re-send once a minute
    lastSent = key; lastAt = Date.now();
    try { await fetch("/api/dashboard/screen", { method: "POST", headers: { "content-type": "application/json" }, body: key }); } catch (e) { /* offline */ }
  }
  setInterval(report, 5000);
  setTimeout(() => report(true), 2500);
  let scrollT = 0;
  addEventListener("scroll", () => { clearTimeout(scrollT); scrollT = setTimeout(report, 900); }, { passive: true });

  // ── 2. UI commands from the agents (voice / chat) ──
  const mapEl = () => $("#globalmap-mount");
  const showMap = () => { const m = mapEl(); if (m) goSee(m); };       // app.js: also out of the FOCUS view
  // v9.6 · voice "full screen the <section>" / "exit full screen". A voice command has no user
  // gesture, so the browser refuses the Fullscreen API: panels with their own full-screen control
  // use it (it has a CSS fallback); any other panel gets the .voice-fs overlay.
  const SECTION_SEL = { globalmap: "#globalmap-mount", map: "#globalmap-mount", osint: "#osint-mount", disaster: "#disaster-mount",
    india: ".india-panel", telangana: ".telangana-panel", mesh: "#mesh-mount", radar: "#radar-mount", audio: "#audio-mount", screens: "#screens-mount", travel: "#travel-mount", incidents: "#incidents-mount",
    zones: "#incidents-mount", timemachine: "#timemachine-mount", brief: "#brief-mount", trips: "#brief-mount",
    connections: "#connections-mount", news: "#news-list", agenda: "#agenda-list", threats: ".bs-threat", roster: "#avengers-panel" };
  // a column with a blurred background keeps everything inside itself, even a full-screen panel: what is around the panel lets go until it is closed (as in camfs.js)
  function fill(el) {
    unfill(); for (let e = el.parentElement; e && e !== document.body; e = e.parentElement) e.classList.add("fs-host");
    el.classList.add("voice-fs"); el.scrollTop = 0;
  }
  const unfill = () => document.querySelectorAll(".voice-fs, .fs-host").forEach(e => e.classList.remove("voice-fs", "fs-host"));
  // v10.2: out of any full screen: the browser's own, a map's or the camera's stand-in for it, "full screen the news" by voice
  function leaveFull() {
    if (document.fullscreenElement && document.exitFullscreen) document.exitFullscreen().catch(() => {});
    unfill();
    for (const [full, button] of [[".gm-fs", '[data-sa="fs"]'], [".im-fs", '[data-ic="fs"]']]) document.querySelectorAll(full).forEach(e => e.querySelector(button)?.click());
    if (window.CamFS && window.CamFS.active) window.CamFS.exit();
    dispatchEvent(new Event("resize"));
  }
  // somebody goes to another place on the page: it would lie behind what fills the screen (goSee in app.js, the FOCUS view)
  function makeRoom(to) {
    const f = document.fullscreenElement || document.querySelector(".camfs-on, .gm-fs, .im-fs, .voice-fs");
    if (f && !(to && (f.contains(to) || to.contains(f)))) leaveFull();
  }
  window.BucsFull = { leave: leaveFull, makeRoom };
  const floats = e => { while (e.parentElement && e.parentElement !== document.body) e = e.parentElement; return getComputedStyle(e).position === "fixed"; };      // it belongs to a window above the page
  // a button in there puts the cursor behind it: ASK, into the command bar (sectionshell.js does the same for its view)
  document.addEventListener("focusin", e => { if (performance.now() - goSee.hand < 1500 && !floats(e.target)) makeRoom(e.target); });      // only what the person has just done
  // what is typed from now on must not go into a field that nobody sees
  function letGo(el) { const a = document.activeElement; if (a && a !== document.body && !el.contains(a) && !floats(a)) a.blur(); }
  function fullscreen(m) {
    if (m.on === false) { leaveFull(); log("full screen off"); return; }
    if (m.target === "camera") { if (window.CamFS) window.CamFS.enter(); return; }
    const el = $(SECTION_SEL[m.target] || (typeof DASH_TARGETS !== "undefined" && DASH_TARGETS[m.target]) || "#none");      // v10.3: every section, not only a dozen
    if (!el) { log(`full screen: no “${esc(m.target)}” section on this dashboard`, "warn"); return; }
    // a block that nobody has scrolled to yet still waits, see-through and shifted, for its entrance (fx.js): inside it nothing can fill the screen
    const waits = el.closest(".fx-pend"); if (waits) waits.classList.remove("fx-pend");
    letGo(el);
    if (m.target === "globalmap" || m.target === "map") {
      const b = el.querySelector('[data-sa="fs"]');
      if (b && !el.classList.contains("gm-fs")) { b.click(); log("global map → full screen (Esc to leave)"); return; }
    }
    fill(el);
    dispatchEvent(new Event("resize"));
    log(`${esc(m.target)} → full screen · say “exit full screen” or press Esc`);
  }
  addEventListener("keydown", e => {
    if (e.key === "Escape" && !e.defaultPrevented && document.querySelector(".voice-fs")) {      // what lies above it closes first, the FOCUS view below stays
      e.preventDefault(); unfill(); dispatchEvent(new Event("resize"));
    }
  });
  // ── v10.3 · native actions (acts.py): "close it", "go back", "camera off", "refresh the news", "press SCAN" ──
  const place = t => (typeof DASH_TARGETS !== "undefined" && DASH_TARGETS[t] && document.querySelector(DASH_TARGETS[t])) || null;
  const boxOf = el => el && (el.closest(".ss-shell") || el.closest("section.panel, [id$='-mount'], .bs-card") || el);
  const seen = e => !e.disabled && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== "hidden";
  function flash(el) { el.classList.add("flash-target"); setTimeout(() => el.classList.remove("flash-target"), 1400); }
  function goBack() {
    clearTimeout(goSee.t);                                    // its second look would pull the page to the place that was just left
    leaveFull(); if (window.SectionShell) window.SectionShell.close();
    if (typeof wasAt === "undefined" || !wasAt.length) return false;
    scrollTo({ top: wasAt.pop(), behavior: document.hidden ? "instant" : "smooth" }); return true;
  }
  // whatever lies on top of the page, the top one first; `all`: every one of them
  function closeTop(all) {
    let n = 0;
    const shut = [() => window.Nexus && !$("#nexus")?.hidden && $("#nexus") ? (window.Nexus.close(), 1) : 0,
      () => { const c = $("#cx-modal:not([hidden])"); if (!c) return 0; c.hidden = true; return 1; },
      () => { const t = $("#tool-modal:not([hidden])"); if (!t) return 0; closeToolModal(); return 1; },                       // eslint-disable-line no-undef
      () => { if (!document.fullscreenElement && !document.querySelector(".camfs-on, .gm-fs, .im-fs, .voice-fs")) return 0; leaveFull(); return 1; },
      () => (window.SectionShell && window.SectionShell.close() ? 1 : 0),
      () => { const d = [...document.querySelectorAll(".s98-drawer:not([hidden])")].filter(seen); d.forEach(x => { x.hidden = true; }); return d.length; }];
    for (const f of shut) { n += f(); if (n && !all) break; }
    return n;
  }
  function closeSection(t) {
    const el = place(t); if (!el) return false;
    closeTop(true);
    const sec = el.closest(".ss-shell > section") || el;
    if (window.SectionShell) window.SectionShell.collapse(sec, true);
    goBack(); return true;
  }
  function refresh(t) {
    const box = boxOf(place(t)), b = box && [...box.querySelectorAll("button")].find(x => seen(x) && (/refresh|reload/i.test(`${x.id} ${x.title} ${[...x.attributes].map(a => a.value).join(" ")}`) || /^[\s↻⟳]*(refresh|re-check)?[\s↻⟳]*$/i.test(x.textContent) && /[↻⟳]/.test(x.textContent)));
    if (b) { b.click(); flash(box); return "its own refresh button"; }
    dispatchEvent(new Event("bucs-reboot"));
    if (box) flash(box);
    return "every section reads its data again";
  }
  const words = s => String(s || "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  // the button that is called so: the whole name before its beginning, its beginning before a part of it; what is on the screen before the rest
  function press(m) {
    const want = words(m.label), box = m.target ? boxOf(place(m.target)) : document;
    let best = null, top = 0;
    for (const b of box ? box.querySelectorAll("button, a[href], [role=button], [role=tab], summary, label.switch") : []) {
      if (!seen(b)) continue;
      for (const [i, n] of [b.getAttribute("aria-label"), b.innerText, b.title].entries()) {        // innerText: two lines are two words
        const w = words(n); if (!w || w.length > 90) continue;
        let s = w === want ? 100 : w.startsWith(want + " ") ? 70 : want.length > 3 && ` ${w} `.includes(` ${want} `) ? 45 : 0;
        if (!s) continue;
        const r = b.getBoundingClientRect(); s += (r.bottom > 0 && r.top < innerHeight ? 12 : 0) - i * 3 - Math.min(8, w.length / 12);
        if (s > top) { top = s; best = b; }
      }
    }
    if (!best) return tell(`There is no button called “${m.label}”${m.target ? " in that section" : " on this page"}.`, true);
    const name = (best.getAttribute("aria-label") || best.innerText || "").replace(/\s+/g, " ").trim().slice(0, 60);
    if (best.closest("[data-own]") || window.DashHands && window.DashHands.own(best) || /\b(approve|allow|authori[sz]e|grant)\b/i.test(name)) return tell(`“${name}” is an approval: that is your click.`, true);
    if (!m.sure && /\b(delete|remove|erase|reset|wipe|send|pay|buy|publish|ship|uninstall|restart|shut ?down|revoke|emergency|rotate)\b/i.test(name)) return tell(`“${name}” changes something for good. Say its full name to be asked first.`, true);
    goSee(best); flash(best); best.click(); tell(`Pressed “${name}”.`);
  }
  function tell(t, bad) { log(esc(t), bad ? "warn" : ""); if (bad && typeof orderNote === "function") orderNote("", t); }     // eslint-disable-line no-undef
  // "next section" / "previous section": the dashboard's top-level blocks, in page order
  function stepSection(dir) {
    const blocks = [...document.querySelectorAll("body > header, body > main > *, body > section")]
      .filter(b => b.offsetHeight > 80 && getComputedStyle(b).display !== "none");
    const mid = innerHeight * 0.35;
    let i = blocks.findIndex(b => b.getBoundingClientRect().bottom > mid);
    if (i < 0) i = blocks.length - 1;
    const cur = blocks[i];
    if (dir < 0 && cur && cur.getBoundingClientRect().top < -40) i += 1;   // inside a tall block: go to its top first
    const next = blocks[Math.max(0, Math.min(blocks.length - 1, i + dir))];
    if (next) next.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  async function run(m) {
    const GM = window.GlobalMap;
    try {
      if (m.action === "map-mode" && GM && GM.setView) {
        const [view, sat] = String(m.mode || "").split(":");
        showMap(); await GM.setView(view, sat); log(`map → ${esc(m.mode)}`);
      } else if (m.action === "map-locate" && GM && GM.myLocation) {
        showMap(); const r = await GM.myLocation(); log(r ? `map → your location (${esc(r.how)})` : "map → location unavailable", r ? "" : "warn");
      } else if (m.action === "map-fly" && GM && GM.flyToPlace) {
        showMap(); const r = await GM.flyToPlace(m.q); log(r ? `map → ${esc(r.name)}, ${esc(r.country || "")}` : `map → couldn't find “${esc(m.q)}”`, r ? "" : "warn");
      } else if (m.action === "map-tour" && GM && GM.tour) {
        showMap(); const ok = await GM.tour(m.on !== false); log(m.on === false ? "live tour stopped" : ok === false ? "live tour: no events to visit yet" : "live tour on · touch the globe to stop", ok === false ? "warn" : "");
      } else if (m.action === "live-track" && GM && GM.liveTrack) {
        showMap();
        const on = await GM.liveTrack(m.on !== false, !!m.nav);
        log(m.on === false ? "live tracking off" : on ? "live tracking on · your position stays in this browser" : "live tracking unavailable (no location permission?)", m.on === false || on ? "" : "warn");
      } else if (/^region-(mode|metric|tour|air|d3)$/.test(m.action || "")) {
        // v8.8 · INDIA / TELANGANA / DISASTER immersive maps (regionmap.js, disaster.js)
        const reg = m.region === "india" || m.region === "telangana" ? m.region : "disaster";
        const panel = reg === "disaster" ? $("#disaster-mount") : $(reg === "india" ? ".india-panel" : ".telangana-panel");
        if (panel) goSee(panel);
        const RM = window.RegionMaps, DM = window.DisasterMap;
        let ok = false;
        if (reg === "disaster") ok = !!(DM && (m.action === "region-mode" ? DM.mode(m.mode) : m.action === "region-tour" ? DM.tour() : false));
        else if (RM) ok = m.action === "region-mode" ? RM.mode(reg, m.mode) : m.action === "region-metric" ? RM.metric(reg, m.metric)
          : m.action === "region-tour" ? RM.tour(reg, true) : m.action === "region-d3" ? RM.d3(reg, true) : RM.air(reg, true);
        log(`${reg} map → ${esc(m.mode || m.metric || m.action.slice(7))}${ok ? "" : " (map still loading — try again in a moment)"}`, ok ? "" : "warn");
      } else if (m.action === "theme") {
        const b = document.querySelector(`.theme-btn[data-theme="${CSS.escape(m.theme || "")}"]`); if (b) b.click();
      } else if (m.action === "camfs" && window.CamFS) {
        const cam = $("#operator-cam"); if (cam) goSee(cam);
        if (m.on === false) window.CamFS.exit(); else { letGo(cam || document.body); window.CamFS.enter(); }
      } else if (m.action === "scroll") {
        const to = m.to;
        const view = document.querySelector(".voice-fs") || document.querySelector(".ss-ov:not([hidden]) .ss-ov-body"), box = view || window;      // v10.2: what fills the screen moves
        if (to === "top") box.scrollTo({ top: 0, behavior: "smooth" });
        else if (to === "bottom") box.scrollTo({ top: (view || document.body).scrollHeight, behavior: "smooth" });
        else box.scrollBy({ top: (to === "up" ? -1 : 1) * innerHeight * (+m.amount || 0.8), behavior: "smooth" });
      } else if (m.action === "operator-view" && window.OperatorView) {
        // v9.6 · camera docked beside the dashboard
        if (m.on === false) window.OperatorView.off(); else window.OperatorView.on();
        log(m.on === false ? "operator view off" : "operator view on · camera docked beside the dashboard");
      } else if (m.action === "fullscreen") {
        fullscreen(m);
      } else if (m.action === "close-section") {
        log(closeSection(m.target) ? `${esc(m.target)} closed` : `no section called ${esc(m.target)}`);
      } else if (m.action === "close-top") {
        log(closeTop(m.all) ? "closed" : "nothing lay on top of the page");
      } else if (m.action === "back") {
        log(goBack() ? "back where you were" : "this is where you started");
      } else if (m.action === "refresh") {
        log(`refresh: ${refresh(m.target)}`);
      } else if (m.action === "press") {
        press(m);
      } else if (m.action === "camera") {
        if (m.on) { const c = $("#operator-cam"); if (c) { if (typeof wasAt !== "undefined") wasAt.push(scrollY); goSee(c); } await startCamera(); }     // eslint-disable-line no-undef
        else { if (window.CamFS && window.CamFS.active) window.CamFS.exit(); if (window.OperatorView && window.OperatorView.active) window.OperatorView.off(); stopCamera(); }     // eslint-disable-line no-undef
      } else if (m.action === "map-zoom") {
        const el = mapEl(), b = el && el.querySelector(`[data-sa="${m.dir > 0 ? "in" : "out"}"]`); if (b) { showMap(); b.click(); b.click(); }
      } else if (m.action === "section") {
        const SS = window.SectionShell;
        if (SS && SS.list().some(s => s.focused)) m.dir > 0 ? SS.next() : SS.prev(); else { makeRoom(); stepSection(m.dir > 0 ? 1 : -1); }
      } else if (m.action === "lens") {                  // v9.17: "explain the truth engine" → AI LENS on that section
        const sel = (typeof DASH_TARGETS !== "undefined" && DASH_TARGETS[m.target]) || ("#" + m.target + "-mount");   // eslint-disable-line no-undef
        const el = document.querySelector(sel), sh = el && el.closest(".ss-shell");
        if (window.Lens && (sh || el)) window.Lens.explain(sh ? sh.dataset.ssId : el.id);
        else log(`no section called ${esc(m.target)}`, "warn");
      }
    } catch (e) { log(`dashboard command failed: ${esc(e.message)}`, "warn"); }
    setTimeout(() => report(true), 1800);
  }

  // ── 3. ◇ ASK on every panel ──
  function addAsk() {
    document.querySelectorAll(".panel-title").forEach(h => {
      if (h.querySelector(".ask-chip")) return;
      const b = document.createElement("button");
      b.type = "button"; b.className = "ask-chip"; b.textContent = "◇ ASK";
      b.title = "Ask an agent about this panel (it reads what the panel shows right now)";
      b.addEventListener("click", e => {
        e.stopPropagation();
        const title = h.textContent.replace("◇ ASK", "").replace(/\s+/g, " ").trim();
        const inp = $("#ask-input"); if (!inp) return;
        inp.value = `About the ${title} panel: `;
        inp.dispatchEvent(new Event("input", { bubbles: true }));
        makeRoom(inp); $("#ask-form")?.scrollIntoView({ behavior: "smooth", block: "center" });
        inp.focus(); try { inp.setSelectionRange(inp.value.length, inp.value.length); } catch (x) { /* textarea */ }
        report(true);
      });
      h.appendChild(b);
    });
  }
  setTimeout(addAsk, 1500); setInterval(addAsk, 15000);

  // ── 4. voice bar: CONVERSATION · HANDS-FREE · AGENT VOICES ──
  const bar = document.createElement("div");
  bar.className = "vmode"; bar.id = "vmode"; bar.setAttribute("role", "group"); bar.setAttribute("aria-label", "Voice modes");
  bar.innerHTML = `<button type="button" data-vm="conv" aria-pressed="true" title="Conversation ON: agents listen to the room. OFF: only “Hey Jarvis…” at the start of a sentence reaches them (talk with colleagues freely)">CONVERSATION <b>—</b></button>
    <button type="button" data-vm="hf" aria-pressed="true" title="Hands-free: just talk, no wake word (needs Conversation ON). OFF: say an agent's name">HANDS-FREE <b>—</b></button>
    <button type="button" data-vm="mute" aria-pressed="false" title="Mute every agent's voice: replies stay on screen">AGENT VOICES <b>—</b></button>
    <span class="vmode-note" id="vmode-note" aria-live="polite"></span>`;
  const wrap = $(".orb-wrap");
  if (wrap && wrap.parentNode) wrap.parentNode.insertBefore(bar, wrap.nextSibling);
  function paintVoice() {
    const C = window.ConversationMode || {}, hf = C.hf || {};
    let A = null; try { A = AudioCtl; } catch (e) { A = null; }
    const on = C.on !== false, hfOn = hf.enabled !== false, muted = !!(A && A.muted);
    // v9.5: write only when something changed — rebuilding every 1.5 s re-created the RESUME button
    // under the pointer (clicks could land on a removed element) and forced needless layout
    const set = (k, val, txt) => { const b = bar.querySelector(`[data-vm="${k}"]`); if (!b) return;
      if (b.getAttribute("aria-pressed") !== String(val)) { b.setAttribute("aria-pressed", String(val)); b.classList.toggle("on", val); }
      const t = b.querySelector("b"); if (t.textContent !== txt) t.textContent = txt; };
    set("conv", on, on ? "ON" : "OFF");
    set("hf", on && hfOn, hfOn ? (on ? (hf.asleep ? "PAUSED" : "ON") : "ON · idle") : "OFF");
    set("mute", !muted, muted ? "MUTED" : "ON");
    const who = String(hf.agent || "jarvis").toUpperCase();
    const note = $("#vmode-note");
    const vp = window.VoicePower && window.VoicePower.now, off = vp && vp.state !== "on" && vp.state !== "wait";
    const html = off ? (vp.on ? esc(vp.line) : `the microphone is off · <button type="button" class="hf-link" data-mic-on>SWITCH IT ON</button>`) : !on ? "agents ignore room talk · start with “Hey Jarvis…”"
      : hfOn ? (hf.asleep ? `paused · say a name · <button type="button" class="hf-link" data-hf-wake>RESUME</button>` : `talking to <b>${esc(who)}</b> · name another agent to switch`)
      : "say an agent's name to ask";
    if (note && note._html !== html) { note.innerHTML = html; note._html = html; }
  }
  bar.addEventListener("click", async e => {
    if (e.target.closest("[data-mic-on]")) return window.openVoiceEngineModal && window.openVoiceEngineModal();
    const b = e.target.closest("[data-vm]"); if (!b) return;
    const C = window.ConversationMode;
    if (b.dataset.vm === "conv" && C) await C.toggle();
    else if (b.dataset.vm === "hf" && C) {
      const next = !(C.hf && C.hf.enabled !== false);
      const d = await C.patch({ handsfree: next });
      if (d && d.ok !== false) log(`hands-free ${next ? "ON — just talk" : "OFF — say an agent's name"}`);
    } else if (b.dataset.vm === "mute") { try { await AudioCtl.toggleMute(); } catch (x) { /* no audio control */ } }
    paintVoice();
  });
  setInterval(paintVoice, 1500); setTimeout(paintVoice, 800);

  window.AgentLink = { run, report, paintVoice };
})();
