/* SECTION SHELL · v9.8 — compact, immersive dashboard sections.
   Wraps every major dashboard section below the top three columns in a light "shell":
     · full height by default (v9.10): no scrolling inside a section unless you choose ↕ COMPACT for it;
       only long feeds and logs inside a panel keep their own scroll
     · a small toolbar on each section: ↕ full height inline · ⤢ FOCUS (immersive overlay with
       ◀ ▶ / ←→ / swipe navigation, section index, Esc) · ▾ collapse to a one-line live summary
     · per-section state remembered in localStorage (wrapped in try/catch; works without it)
     · on wide screens (≥ 1180 px) related medium sections are laid out two-up ("bento")
   The Global Activity Map row (#globalmap-mount) is deliberately left untouched at full size.
   Sections are never re-rendered: the real DOM node is moved (into the shell, into the focus
   overlay and back), so each panel's own JS, canvases and maps keep working. A window "resize"
   event is dispatched after every layout change so canvases/maps re-measure themselves.
   API (for voice commands): window.SectionShell = { focus, next, prev, close, reveal, collapse, tall, list, refresh } */
(function () {
  "use strict";
  if (window.SectionShell) return;

  const STORE_KEY = "bucs.sectionshell.v2";        // v2: full height by default; remembers the sections you made compact
  const OLD_KEY = "bucs.sectionshell.v1";
  const EXCLUDE_ID = "globalmap-mount";            // the Global Activity Map keeps its full size
  const DEFAULT_CAP = 440;                         // px, compact height for tall sections
  // larger caps where a canvas / map would lose too much at the default height
  const CAPS = { "disaster-mount": 560, "radar-mount": 600, "things-mount": 720, "movement-mount": 720, "skywindow-mount": 900, "osint-mount": 540, "incidents-mount": 540,
                 "openintel-mount": 480, "orch-row": 460, "evolution-mount": 460 };
  // related sections laid out two-up on wide screens [first stays in place, second joins it]
  const PAIRS = [["phone-mount", "audio-mount"], ["agentos-mount", "customagents-mount"],
                 ["mesh-mount", "devices-mount"],
                 ["secagent-mount", "timemachine-mount"], ["privacy-mount", "sentinel-mount"],
                 ["heal-row", "fleet-row"], ["computeruse-mount", "screens-mount"],
                 ["osint-mount", "incidents-mount"]];
  const reduceMotion = () => { try { return matchMedia("(prefers-reduced-motion: reduce)").matches; } catch (e) { return false; } };
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const clean = s => String(s || "").replace(/\s+/g, " ").replace(/ⓘ/g, "").trim();

  // ── persisted per-section state ───────────────────────────────────────────
  let saved = { collapsed: [], compact: [] };
  try {
    const raw = localStorage.getItem(STORE_KEY) || localStorage.getItem(OLD_KEY);   // v1: keep only the collapsed list
    if (raw) { const o = JSON.parse(raw); if (o && typeof o === "object") saved = { collapsed: Array.isArray(o.collapsed) ? o.collapsed : [], compact: Array.isArray(o.compact) ? o.compact : [] }; }
  } catch (e) { /* storage blocked or corrupt: start with defaults */ }
  function persist() {
    try {
      const st = { collapsed: [], compact: [] };
      for (const s of shells) { if (s.collapsed) st.collapsed.push(s.id); if (!s.tall) st.compact.push(s.id); }
      localStorage.setItem(STORE_KEY, JSON.stringify(st));
    } catch (e) { /* storage unavailable: state just isn't remembered */ }
  }

  const shells = [];                 // in navigation order (DOM order after pairing)
  const navList = () => shells.filter(s => !s.sec.hidden);   // skip hidden sections (e.g. web3 when off)
  const byId = new Map();
  let ov = null, ovCur = null, ovPrevFocus = null;

  function kickResize() {
    requestAnimationFrame(() => { try { window.dispatchEvent(new Event("resize")); } catch (e) {} });
  }

  function sectionId(sec, used) {
    let id = sec.id || (sec.classList[0] || "section");
    let n = 2, base = id;
    while (used.has(id)) id = base + "-" + n++;
    used.add(id);
    return id;
  }

  // v10.2: eleven sections have a headline that doesn't say what they are called ("TALK. IT CLICKS."): data-section holds the name
  function titleOf(s) {
    const t = [...s.sec.querySelectorAll(".bs-title, .panel-title")].map(e => [e.dataset.section, clean(e.textContent)].filter(Boolean).join(" · ")).filter(Boolean);
    if (!t.length) return s.id.replace(/-(mount|row)$/, "").replace(/-/g, " ").toUpperCase();
    return t.length > 2 ? `${t[0]} · ${t[1]} +${t.length - 2}` : t.join(" · ");
  }
  function summaryOf(s) {
    const subs = [...s.sec.querySelectorAll(".bs-sub")].map(e => clean(e.textContent)).filter(Boolean);
    if (!subs.length) return "";
    return subs.slice(0, 3).join("  ·  ").slice(0, 220);
  }

  // ── build shells ──────────────────────────────────────────────────────────
  function build() {
    const main = document.querySelector("main.hud-grid");
    const used = new Set();
    const candidates = [...document.querySelectorAll("body > section")].filter(sec => {
      if (sec.id === EXCLUDE_ID || sec.querySelector("#" + EXCLUDE_ID)) return false;   // keep the global map row untouched
      if (sec.classList.contains("lp-strip")) return false;
      if (main && !(main.compareDocumentPosition(sec) & Node.DOCUMENT_POSITION_FOLLOWING)) return false;
      return true;
    });
    for (const sec of candidates) {
      const id = sectionId(sec, used);
      const shell = document.createElement("div");
      shell.className = "ss-shell";
      shell.dataset.ssId = id;
      sec.before(shell);
      const bar = document.createElement("div");
      bar.className = "ss-bar";
      bar.setAttribute("role", "toolbar");
      bar.innerHTML = `<span class="ss-idx" aria-hidden="true"></span>
        <button type="button" class="ss-b ss-tall" data-ss="tall" aria-pressed="false" title="Compact: cap this section's height and scroll inside it">↕</button>
        <button type="button" class="ss-b ss-foc" data-ss="focus" title="Focus: open full screen (← → to move between sections, Esc to close)">⤢<span class="ss-bl"> FOCUS</span></button>
        <button type="button" class="ss-b ss-col" data-ss="collapse" aria-expanded="true" title="Collapse to a one-line summary">▾</button>`;
      const sum = document.createElement("button");
      sum.type = "button";
      sum.className = "ss-sum";
      sum.hidden = true;
      const more = document.createElement("button");
      more.type = "button";
      more.className = "ss-more";
      more.tabIndex = -1;
      more.setAttribute("aria-hidden", "true");
      more.textContent = "▾ MORE";
      shell.append(bar, sum, sec, more);
      sec.classList.add("ss-sec");
      sec.style.setProperty("--ss-cap", (CAPS[id] || DEFAULT_CAP) + "px");
      const s = { id, shell, sec, bar, sum, more, collapsed: saved.collapsed.includes(id), tall: !saved.compact.includes(id) };
      shells.push(s); byId.set(id, s);
      if (sec.id && sec.id !== id) byId.set(sec.id, s);
      bar.addEventListener("click", e => {
        const b = e.target.closest("[data-ss]"); if (!b) return;
        const act = b.dataset.ss;
        if (act === "focus") focus(s);
        else if (act === "collapse") setCollapsed(s, !s.collapsed);
        else if (act === "tall") setTall(s, !s.tall);
      });
      sum.addEventListener("click", () => setCollapsed(s, false));
      more.addEventListener("click", () => sec.scrollBy({ top: sec.clientHeight * 0.8, behavior: reduceMotion() ? "auto" : "smooth" }));
      sec.addEventListener("scroll", () => queueOverflow(s), { passive: true });
    }
    // bento pairs
    for (const [a, b] of PAIRS) {
      const A = byId.get(a), B = byId.get(b);
      if (!A || !B || A === B) continue;
      const pair = document.createElement("div");
      pair.className = "ss-pair";
      A.shell.before(pair);
      pair.append(A.shell, B.shell);
    }
    // navigation order = document order after pairing
    shells.sort((x, y) => (x.shell.compareDocumentPosition(y.shell) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
    shells.forEach((s, i) => {
      s.bar.querySelector(".ss-idx").textContent = String(i + 1).padStart(2, "0");
      applyState(s);
    });
    // overflow (fade hint) detection: sizes change as panels load data
    if ("ResizeObserver" in window) {
      const ro = new ResizeObserver(entries => {
        for (const en of entries) { const s = shellOf(en.target); if (s) queueOverflow(s); }
      });
      for (const s of shells) { ro.observe(s.sec); for (const c of s.sec.children) ro.observe(c); }
    }
    // panels that replace their content: re-observe new children cheaply every few seconds
    setInterval(() => { if (!document.hidden) shells.forEach(queueOverflow); refreshSummaries(); }, 4000);
    shells.forEach(queueOverflow);
  }

  // ── what is off the screen rests: its small animations stop and its gauges jump instead of gliding (style.css, .is-away).
  // Every frame the browser draws, it looks at all running animations again, also at those nobody can see.
  const FULL = ":fullscreen, .camfs-on, .voice-fs, .gm-fs";
  function rest() {
    if (!("IntersectionObserver" in window)) return;
    const fills = el => { try { return !!el.querySelector(FULL); } catch (e) { return false; } };       // a part of it fills the whole screen
    const io = new IntersectionObserver(es => { for (const e of es) e.target.classList.toggle("is-away", !e.isIntersecting && !fills(e.target)); }, { rootMargin: "120px" });
    document.querySelectorAll(".ss-shell, .map-row > *, #lp-strip, main.hud-grid > section > *").forEach(b => io.observe(b));      // the three columns: card by card
    const wake = () => document.querySelectorAll(".is-away").forEach(b => { if (fills(b)) b.classList.remove("is-away"); });
    for (const n of ["fullscreenchange", "resize"]) addEventListener(n, wake);
  }

  function shellOf(el) {
    const sh = el.closest && el.closest(".ss-shell");
    return sh ? byId.get(sh.dataset.ssId) : null;
  }

  const ofQueue = new Set(); let ofRaf = 0;
  function queueOverflow(s) {
    ofQueue.add(s);
    if (!ofRaf) ofRaf = requestAnimationFrame(() => {
      ofRaf = 0;
      // read everything first, then write (no layout thrash)
      const res = [...ofQueue].map(x => {
        const el = x.sec;
        const scrollable = !x.collapsed && !x.tall && el.scrollHeight - el.clientHeight > 6;
        const atEnd = el.scrollTop + el.clientHeight >= el.scrollHeight - 6;
        return [x, scrollable, scrollable && !atEnd, scrollable || el.scrollHeight > (CAPS[x.id] || DEFAULT_CAP) + 6];
      });
      ofQueue.clear();
      for (const [x, scrollable, more, capped] of res) {
        x.shell.classList.toggle("ss-scrollable", scrollable);
        x.shell.classList.toggle("ss-hasmore", more);
        x.bar.querySelector(".ss-tall").hidden = !capped && !x.tall;
      }
    });
  }

  function applyState(s) {
    s.shell.classList.toggle("ss-collapsed", s.collapsed);
    s.shell.classList.toggle("ss-is-tall", s.tall);
    s.sum.hidden = !s.collapsed;
    const cb = s.bar.querySelector(".ss-col");
    cb.textContent = s.collapsed ? "▸" : "▾";
    cb.setAttribute("aria-expanded", String(!s.collapsed));
    cb.title = s.collapsed ? "Expand this section" : "Collapse to a one-line summary";
    const tb = s.bar.querySelector(".ss-tall");
    tb.setAttribute("aria-pressed", String(!s.tall));
    tb.title = s.tall ? "Compact: cap this section's height and scroll inside it" : "Back to full height (no scrolling inside)";
    if (s.collapsed) paintSummary(s);
  }
  function paintSummary(s) {
    const title = titleOf(s), sub = summaryOf(s);
    const html = `<span class="ss-sum-i" aria-hidden="true">▸</span><span class="ss-sum-n">${esc(s.bar.querySelector(".ss-idx").textContent)}</span>` +
      `<span class="ss-sum-t">${esc(title)}</span>${sub ? `<span class="ss-sum-s">${esc(sub)}</span>` : ""}<span class="ss-sum-x">EXPAND</span>`;
    if (s.sum._h !== html) { s.sum.innerHTML = html; s.sum._h = html; }
    s.sum.setAttribute("aria-label", `Expand ${title}`);
  }
  function refreshSummaries() {
    if (document.hidden) return;
    for (const s of shells) if (s.collapsed) paintSummary(s);
  }

  function setCollapsed(s, on) {
    s = resolve(s); if (!s) return false;
    s.collapsed = !!on;
    applyState(s); persist(); queueOverflow(s);
    if (!on) kickResize();
    return true;
  }
  function setTall(s, on) {
    s = resolve(s); if (!s) return false;
    s.tall = !!on;
    applyState(s); persist(); queueOverflow(s); kickResize();
    return true;
  }

  function resolve(x) {
    if (!x) return null;
    if (typeof x === "object" && x.shell && x.sec) return x;
    if (typeof x === "string") return byId.get(x) || byId.get(x.replace(/^#/, "")) || null;
    if (x instanceof Element) return shellOf(x) || (x.querySelector && shellOf(x.querySelector(".ss-sec") || x)) || null;
    if (typeof x === "number") return shells[x] || null;
    return null;
  }

  // ── focus overlay ─────────────────────────────────────────────────────────
  function buildOverlay() {
    ov = document.createElement("div");
    ov.className = "ss-ov";
    ov.hidden = true;
    ov.setAttribute("role", "dialog");
    ov.setAttribute("aria-modal", "true");
    ov.setAttribute("aria-label", "Section focus view");
    ov.innerHTML = `
      <div class="ss-ov-head">
        <button type="button" class="ss-ov-b" data-ov="prev" aria-label="Previous section (left arrow)">◀<span class="ss-ov-bl"> PREV</span></button>
        <div class="ss-ov-tt">
          <div class="ss-ov-k"><span class="ss-ov-pos"></span> · FOCUS VIEW · ← → OR SWIPE · ESC TO CLOSE</div>
          <div class="ss-ov-title"></div>
        </div>
        <button type="button" class="ss-ov-b" data-ov="index" aria-expanded="false" aria-label="Section index">☰<span class="ss-ov-bl"> SECTIONS</span></button>
        <button type="button" class="ss-ov-b" data-ov="next" aria-label="Next section (right arrow)"><span class="ss-ov-bl">NEXT </span>▶</button>
        <button type="button" class="ss-ov-b ss-ov-x" data-ov="close" aria-label="Close focus view (Esc)">✕</button>
      </div>
      <div class="ss-ov-index" hidden></div>
      <div class="ss-ov-body"></div>
      <div class="ss-ov-dots" aria-hidden="true"></div>`;
    document.body.append(ov);
    ov.addEventListener("click", e => {
      const b = e.target.closest("[data-ov]");
      if (b) {
        const a = b.dataset.ov;
        if (a === "prev") prev(); else if (a === "next") next(); else if (a === "close") close();
        else if (a === "index") toggleIndex();
        return;
      }
      const j = e.target.closest("[data-jump]");
      if (j) { toggleIndex(false); focus(shells[+j.dataset.jump]); }
    });
    // swipe navigation (ignored on canvases, maps, form fields and horizontally scrollable areas)
    let sx = 0, sy = 0, st = 0, ok = false;
    ov.addEventListener("touchstart", e => {
      if (e.touches.length !== 1) { ok = false; return; }
      const t = e.target;
      ok = !(t.closest("canvas, input, textarea, select, .maplibregl-map, .leaflet-container, [contenteditable]") || hScrollable(t));
      sx = e.touches[0].clientX; sy = e.touches[0].clientY; st = Date.now();
    }, { passive: true });
    ov.addEventListener("touchend", e => {
      if (!ok) return; ok = false;
      const t = e.changedTouches[0]; const dx = t.clientX - sx, dy = t.clientY - sy;
      if (Date.now() - st < 700 && Math.abs(dx) > 70 && Math.abs(dx) > Math.abs(dy) * 1.6) (dx < 0 ? next : prev)();
    }, { passive: true });
  }
  function hScrollable(el) {
    for (let n = el; n && n !== ov; n = n.parentElement) {
      if (n.scrollWidth > n.clientWidth + 4) { const ox = getComputedStyle(n).overflowX; if (ox === "auto" || ox === "scroll") return true; }
    }
    return false;
  }
  function toggleIndex(force) {
    const box = ov.querySelector(".ss-ov-index"), btn = ov.querySelector('[data-ov="index"]');
    const open = force === undefined ? box.hidden : !!force;
    if (open) {
      box.innerHTML = navList().map(s => [s, shells.indexOf(s)]).map(([s, i]) =>
        `<button type="button" class="ss-ov-j${s === ovCur ? " on" : ""}${s.collapsed ? " col" : ""}" data-jump="${i}">` +
        `<b>${String(i + 1).padStart(2, "0")}</b><span>${esc(titleOf(s))}</span></button>`).join("");
    }
    box.hidden = !open;
    btn.setAttribute("aria-expanded", String(open));
    if (open) { const on = box.querySelector(".on") || box.querySelector("button"); on && on.focus(); }
  }
  function onEsc(e) {                                                 // the last to hear it: what lies on top of this view closes first
    if (e.key !== "Escape" || e.defaultPrevented || !ov || ov.hidden) return;
    e.preventDefault();
    if (!ov.querySelector(".ss-ov-index").hidden) toggleIndex(false); else close();
  }
  function onArrow(e) {                                               // also the last to hear it: a map, a globe or a row of tabs in here uses the arrows itself
    if (e.defaultPrevented || !mineKey(e)) return;
    if (e.key === "ArrowRight") { e.preventDefault(); next(); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); prev(); }
  }
  function mineKey(e) {
    if (!ov || ov.hidden) return false;
    const t = e.target;
    if (t && t !== document.body && !ov.contains(t)) return false;    // a window above this view has the keyboard
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return false;
    return !(e.altKey || e.ctrlKey || e.metaKey);
  }
  function onKey(e) {
    if (e.key === "Tab" && mineKey(e)) {                                     // keep focus inside the dialog
      const f = [...ov.querySelectorAll("button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])")].filter(x => !x.disabled && x.offsetParent !== null);
      if (!f.length) return;
      if (!ov.contains(document.activeElement)) { e.preventDefault(); f[0].focus(); return; }
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    }
  }

  /* v10.2: somebody goes to a place on the page ("show me the weather") while this view covers it. A section comes into the view, for
     anything else the view makes room. → true: the place is in here now */
  function reveal(el) {
    if (!ov || ov.hidden || !el) return false;
    if (!ov.contains(el)) {
      const s = shellOf(el);
      if (!s || !focus(s)) { close(); return false; }
    }
    el.scrollIntoView({ block: el.offsetHeight > innerHeight * 0.8 ? "start" : "center", behavior: reduceMotion() ? "instant" : "smooth" });
    return true;
  }
  // the same when a button in here puts the cursor somewhere else on the page: ASK puts it into the command bar
  let pressed = -1e9;
  for (const t of ["pointerdown", "keydown"]) addEventListener(t, () => { pressed = performance.now(); }, { capture: true, passive: true });
  document.addEventListener("focusin", e => {
    if (!ov || ov.hidden || ov.contains(e.target) || performance.now() - pressed > 1500) return;       // only what the person has just done
    let top = e.target;
    while (top.parentElement && top.parentElement !== document.body) top = top.parentElement;
    if (getComputedStyle(top).position === "fixed") return;           // a window above this view
    close();
    (window.goSee || (x => x.scrollIntoView({ block: "center" })))(e.target);
  });

  function returnCurrent() {
    if (!ovCur) return;
    const s = ovCur;
    const ph = s.shell.querySelector(".ss-ph");
    if (ph) ph.replaceWith(s.sec); else s.shell.insertBefore(s.sec, s.more);
    s.sec.classList.remove("ss-in-ov");
    ovCur = null;
    queueOverflow(s);
  }
  function focus(x) {
    const s = resolve(x); if (!s) return false;
    if (!ov) buildOverlay();
    const opening = ov.hidden;
    if (opening) ovPrevFocus = document.activeElement;
    if (ovCur === s && !opening) return true;
    if (window.BucsFull) window.BucsFull.makeRoom();                   // a map in full screen would cover this view
    returnCurrent();
    const ph = document.createElement("div");
    ph.className = "ss-ph";
    ph.style.height = Math.max(40, s.collapsed ? 0 : s.sec.offsetHeight) + "px";
    ph.innerHTML = `<span>⤢ open in focus view</span>`;
    s.sec.replaceWith(ph);
    s.sec.classList.add("ss-in-ov");
    const body = ov.querySelector(".ss-ov-body");
    body.append(s.sec);
    body.scrollTop = 0;
    ovCur = s;
    const nav = navList(), i = Math.max(0, nav.indexOf(s));
    ov.querySelector(".ss-ov-pos").textContent = `${String(i + 1).padStart(2, "0")} / ${String(nav.length).padStart(2, "0")}`;
    ov.querySelector(".ss-ov-title").textContent = titleOf(s);
    ov.querySelector(".ss-ov-dots").innerHTML = nav.map((_, k) => `<i class="${k === i ? "on" : ""}"></i>`).join("");
    if (opening) {
      ov.hidden = false;
      document.documentElement.classList.add("ss-lock");
      document.addEventListener("keydown", onKey, true);
      window.addEventListener("keydown", onEsc);
      window.addEventListener("keydown", onArrow);
      ov.querySelector('[data-ov="close"]').focus();
    }
    if (!reduceMotion()) { body.classList.remove("ss-enter"); void body.offsetWidth; body.classList.add("ss-enter"); }
    kickResize();
    try { window.dispatchEvent(new CustomEvent("bucs:section-focus", { detail: { id: s.id } })); } catch (e) {}
    return true;
  }
  function close() {
    if (!ov || ov.hidden) return false;
    const s = ovCur;
    returnCurrent();
    toggleIndex(false);
    ov.hidden = true;
    document.documentElement.classList.remove("ss-lock");
    document.removeEventListener("keydown", onKey, true);
    window.removeEventListener("keydown", onEsc);
    window.removeEventListener("keydown", onArrow);
    kickResize();
    try { if (ovPrevFocus && ovPrevFocus.isConnected) ovPrevFocus.focus({ preventScroll: true }); } catch (e) {}
    if (s) s.shell.scrollIntoView({ block: "nearest", behavior: "auto" });
    return true;
  }
  function step(d) {
    const nav = navList();
    if (!nav.length) return false;
    if (!ov || ov.hidden || !ovCur) return focus(nav[d > 0 ? 0 : nav.length - 1]);
    const i = nav.indexOf(ovCur);
    return focus(nav[(i + d + nav.length) % nav.length]);
  }
  const next = () => step(1), prev = () => step(-1);

  function list() {
    return navList().map((s, i) => ({ index: i + 1, id: s.id, el: s.sec.id || null, title: titleOf(s),
      collapsed: s.collapsed, tall: s.tall, focused: s === ovCur }));
  }

  function init() {
    build(); rest();
    window.SectionShell = {
      focus, next, prev, close, reveal, list,
      collapse: (id, on) => { const s = resolve(id); return s ? setCollapsed(s, on === undefined ? !s.collapsed : on) : false; },
      tall: (id, on) => { const s = resolve(id); return s ? setTall(s, on === undefined ? !s.tall : on) : false; },
      refresh: () => { shells.forEach(queueOverflow); refreshSummaries(); },
    };
    kickResize();
    try { window.dispatchEvent(new CustomEvent("bucs:sectionshell-ready")); } catch (e) {}
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, { once: true });
  else init();
})();
