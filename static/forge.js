/* v9.16 · AI LENS (lens.py) · ROUTINE FORGE (forge.py)
   LENS explains what a section shows using only its on-screen text. FORGE runs AI briefings,
   questions and missions on a schedule written in plain English. Nothing random, nothing invented. */
(function () {
  "use strict";
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const j = async (url, opt) => { const r = await fetch(url, opt); let d = {}; try { d = await r.json(); } catch (e) {} if (!r.ok && !d.error) d.error = `HTTP ${r.status}`; return d; };
  const post = (url, body) => j(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  const on = (type, fn) => window.addEventListener("bucs-msg", e => { const m = e.detail || {}; if (m.type === type) fn(m); });
  const vis = el => { const r = el.getBoundingClientRect(); return r.bottom > -200 && r.top < innerHeight + 200 && !document.hidden; };
  const hm = t => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const when = t => { const d = new Date(t * 1000), now = new Date(); const same = d.toDateString() === now.toDateString();
    return (same ? "today " : d.toLocaleDateString([], { weekday: "short" }) + " ") + hm(t); };
  const until = t => { const s = Math.round(t - Date.now() / 1000); if (s <= 0) return "due now"; if (s < 90) return `in ${s} s`;
    if (s < 5400) return `in ${Math.round(s / 60)} min`; if (s < 172800) return `in ${Math.round(s / 3600)} h`; return `in ${Math.round(s / 86400)} d`; };
  const ago = t => { const s = Math.max(0, Date.now() / 1000 - t); return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 172800 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} d ago`; };
  const fmt = txt => {       // plain-text answer → safe HTML (bullets, lead line, next step)
    const out = []; let ul = false;
    String(txt || "").split(/\r?\n/).map(x => x.trim()).filter(Boolean).forEach(ln => {
      const b = ln.match(/^[-•*]\s+(.*)$/);
      if (b) { if (!ul) { out.push("<ul>"); ul = true; } out.push(`<li>${cite(esc(b[1]))}</li>`); return; }
      if (ul) { out.push("</ul>"); ul = false; }
      const m = ln.match(/^(in short|next step|bottom line|summary)\s*:\s*(.*)$/i);
      if (m) out.push(`<p class="${/next/i.test(m[1]) ? "ln-next" : "ln-lead"}"><b>${esc(m[1].toUpperCase())}</b> ${cite(esc(m[2]))}</p>`);
      else out.push(`<p>${cite(esc(ln))}</p>`);
    });
    if (ul) out.push("</ul>");
    return out.join("");
  };
  const cite = h => h.replace(/\[(S\d{1,2})\]/g, '<sup class="fg-cite">$1</sup>');

  /* ═══════════════════════ AI LENS ═══════════════════════ */
  const Lens = (function () {
    let pop = null, scan = null, cur = null, status = { ai: null };
    j("/api/lens").then(d => { status = d || status; }).catch(() => {});

    function info(id) {
      const list = (window.SectionShell && window.SectionShell.list()) || [];
      const e = list.find(x => x.id === id || x.el === id) || null;
      let shell = document.querySelector(`.ss-shell[data-ss-id="${CSS.escape(e ? e.id : id)}"]`);
      let sec = e && e.el ? document.getElementById(e.el) : null;
      if (!sec && shell) sec = shell.querySelector(":scope > .ss-sec");
      if (!sec && e && e.focused) sec = document.querySelector(".ss-ov-body > .ss-sec");
      if (!sec) { sec = document.getElementById(id); shell = shell || (sec && sec.closest(".ss-shell")); }
      const title = e ? e.title : (sec && (sec.querySelector(".bs-title, .panel-title") || {}).textContent) || id;
      return { id: e ? e.id : id, sec, shell, title: String(title).trim() };
    }
    function closePop() { if (pop) pop.remove(); if (scan) scan.remove(); pop = scan = null; cur = null; }
    const step = r => r.command ? `<button type="button" class="cmd-btn ln-run" data-ln="run" data-cmd="${esc(r.command)}">▸ ${esc(r.command)}</button>` : "";
    async function explain(id) {
      const x = info(id);
      if (!x.sec) return false;
      if (!x.sec.closest(".ss-ov")) goSee(x.sec);                 // app.js: "explain the radar" brings it into the FOCUS view when that is open
      const inOv = !!x.sec.closest(".ss-ov");
      closePop();
      cur = x.id;
      const host = inOv ? document.querySelector(".ss-ov-body") : (x.shell || x.sec.parentElement);
      scan = document.createElement("div");
      scan.className = "ln-scan"; scan.setAttribute("aria-hidden", "true");
      host.append(scan);
      pop = document.createElement("div");
      pop.className = "ln-pop" + (inOv ? " ln-in-ov" : "");
      pop.setAttribute("role", "dialog"); pop.setAttribute("aria-label", "AI LENS explanation");
      pop.innerHTML = `<div class="ln-h"><span class="ln-k">✦ AI LENS</span><span class="ln-t">${esc(x.title)}</span>
        <button type="button" class="ln-x" data-ln="re" title="Explain again with the latest data">↻</button>
        <button type="button" class="ln-x" data-ln="x" title="Close (Esc)">✕</button></div>
        <div class="ln-b"><div class="ln-think"><span class="ln-orb"></span>VISION is reading ${esc(x.title)}…</div></div>
        <form class="ln-ask"><input type="text" maxlength="300" autocomplete="off" aria-label="Ask this section" placeholder="ask this section anything…"><button class="cmd-btn" type="submit">ASK</button></form>`;
      (inOv ? document.querySelector(".ss-ov") : host).append(pop);
      pop.addEventListener("click", e => { const b = e.target.closest("[data-ln]"); if (!b) return; if (b.dataset.ln === "x") closePop(); else if (b.dataset.ln === "run") { b.disabled = true; b.textContent = "SENT"; post("/api/command", { text: b.dataset.cmd, source: "ui", speak: true }); } else explain(x.id); });
      pop.querySelector("form").addEventListener("submit", async e => {
        e.preventDefault();
        const inp = e.target.querySelector("input"), q = inp.value.trim(), mine = pop; if (!q) return;
        inp.value = "";
        const d = document.createElement("div"); d.className = "ln-qa";
        d.innerHTML = `<p class="ln-q">${esc(q)}</p><div class="ln-think"><span class="ln-orb"></span>VISION is checking…</div>`;
        mine.querySelector(".ln-b").append(d); d.scrollIntoView({ block: "nearest" });
        const r = await post("/api/lens", { id: x.id, title: x.title, text: read(), question: q });
        d.innerHTML = `<p class="ln-q">${esc(q)}</p>` + (r.ok ? `<div class="ln-ans">${fmt(r.answer)}</div>${step(r)}` : `<div class="ln-err">${esc(r.error || "LENS could not answer")}</div>`);
        d.scrollIntoView({ block: "nearest" });
      });
      const near = await j("/api/lens").catch(() => null); if (near) status = near;
      if (cur !== x.id) return true;
      const read = () => {
        const stays = status.here || status.ai === false ? [] : [...x.sec.querySelectorAll("[data-stays]")].filter(n => n.offsetParent);      // the section promises that this part stays on this PC
        stays.forEach(n => n.style.setProperty("visibility", "hidden", "important"));      // innerText leaves out what is not visible; nothing is painted in between
        const t = x.sec.innerText || (stays.length ? "" : x.sec.textContent) || "";
        stays.forEach(n => n.style.removeProperty("visibility"));
        return (t + (stays.length ? "\n(A part of this section stays on this PC and is not read here.)" : "")).replace(/\n{3,}/g, "\n\n").slice(0, 6000);
      };
      const LOADING = /\b(loading|connecting|fetching|waiting for)\b|…\s*$/im;
      let text = read();
      for (let k = 0; k < 12 && LOADING.test(text); k++) {      // panels load their live data when they scroll into view
        await new Promise(r => setTimeout(r, 500));
        if (cur !== x.id) return true;
        text = read();
      }
      const r = await post("/api/lens", { id: x.id, title: x.title, text });
      if (cur !== x.id || !pop) return true;
      if (scan) { scan.classList.add("done"); setTimeout(() => { scan && scan.remove(); scan = null; }, 600); }
      const b = pop.querySelector(".ln-b");
      if (!r.ok) { b.querySelector(":scope > .ln-think").outerHTML = `<div class="ln-err">${esc(r.error || "LENS could not read this section")}</div>`; return true; }
      const first = document.createElement("div"); b.prepend(first); const th = b.querySelector(":scope > .ln-think"); if (th) th.remove();
      first.innerHTML = `<div class="ln-ans">${fmt(r.answer)}</div>${step(r)}
        ${r.alerts && r.alerts.length ? `<div class="ln-sub">WARNINGS ON SCREEN</div><div class="ln-chips">${r.alerts.map(a => `<span class="ln-chip ln-warn">${esc(a)}</span>`).join("")}</div>` : ""}
        ${r.readings && r.readings.length ? `<div class="ln-sub">READINGS ON SCREEN</div><div class="ln-chips">${r.readings.map(a => `<span class="ln-chip">${esc(a)}</span>`).join("")}</div>` : ""}
        <div class="ln-f">${r.mode === "ai" ? `VISION · ${esc(r.engine)}` : "NO AI · word for word"} · ${r.ms != null ? r.ms + " ms" : ""}${r.cached ? " · cached" : ""} · uses only what this section shows</div>`;
      return true;
    }
    function addButtons() {
      document.querySelectorAll(".ss-shell > .ss-bar").forEach(bar => {
        if (bar.querySelector(".ss-lens")) return;
        const b = document.createElement("button");
        b.type = "button"; b.className = "ss-b ss-lens";
        b.title = "AI LENS: explain what this section shows, in plain words";
        b.innerHTML = `✦<span class="ss-bl"> LENS</span>`;
        b.addEventListener("click", e => { e.stopPropagation(); explain(bar.parentElement.dataset.ssId); });
        const idx = bar.querySelector(".ss-idx");
        idx ? idx.after(b) : bar.prepend(b);
      });
    }
    function addOverlayButton() {
      const head = document.querySelector(".ss-ov .ss-ov-head");
      if (!head || head.querySelector(".ss-ov-lens")) return;
      const b = document.createElement("button");
      b.type = "button"; b.className = "ss-ov-b ss-ov-lens"; b.title = "AI LENS: explain this section (L)";
      b.innerHTML = `✦<span class="ss-ov-bl"> LENS</span>`;
      b.addEventListener("click", () => { const f = (window.SectionShell.list() || []).find(x => x.focused); if (f) explain(f.id); });
      const idx = head.querySelector("[data-ov='index']");
      idx ? idx.before(b) : head.append(b);
    }
    function init() {
      addButtons();
      const ovWatch = () => {            // leaving or paging the focus view closes a LENS that belongs to it
        const ov = document.querySelector(".ss-ov"); if (!ov) return;
        const chk = () => { if (!pop || !pop.classList.contains("ln-in-ov")) return; const f = ov.hidden ? null : (window.SectionShell.list() || []).find(x => x.focused); if (!f || f.id !== cur) closePop(); };
        new MutationObserver(chk).observe(ov, { attributes: true, attributeFilter: ["hidden"] });
        new MutationObserver(chk).observe(ov.querySelector(".ss-ov-title"), { childList: true, characterData: true, subtree: true });
      };
      new MutationObserver((m, obs) => { if (document.querySelector(".ss-ov")) { addOverlayButton(); ovWatch(); obs.disconnect(); } }).observe(document.body, { childList: true });
      document.addEventListener("keydown", e => {
        if (e.key === "Escape" && pop) { e.stopPropagation(); closePop(); return; }
        const ov = document.querySelector(".ss-ov");
        if ((e.key === "l" || e.key === "L") && ov && !ov.hidden && !e.ctrlKey && !e.metaKey && !e.altKey && !/input|textarea|select/i.test((document.activeElement || {}).tagName || "")) {
          const f = (window.SectionShell.list() || []).find(x => x.focused); if (f) { e.preventDefault(); explain(f.id); }
        }
      }, true);
    }
    if (window.SectionShell) init(); else window.addEventListener("bucs:sectionshell-ready", init, { once: true });
    return { explain, close: closePop, status: () => status };
  })();
  window.Lens = Lens;

  /* ═══════════════════════ ROUTINE FORGE ═══════════════════════ */
  (function forge() {
    const mount = document.getElementById("forge-mount");
    if (!mount) return;
    const EX = ["every weekday at 8am brief me", "every day at 7pm ask captain what's left for tomorrow", "every 2 hours ask doom if anything new threatens me",
      "on mondays at 9 plan my week", "every evening at 9 ask thor if I need an umbrella tomorrow", "every morning catch me up on AI"];
    mount.innerHTML = `
    <div class="bs-card ft-card fg-card">
      <div class="ft-head">
        <div class="ft-head-txt">
          <div class="ft-kicker">ROUTINE FORGE · AI ON A SCHEDULE · LIVE</div>
          <div class="bs-title" data-section="ROUTINE FORGE">SAY IT ONCE. IT KEEPS RUNNING.</div>
          <div class="bs-sub">Write a schedule the way you'd say it. BUCS shows how it understood you, then briefs you, asks an agent or runs a Mission Swarm on time, with every fact sourced.</div>
        </div>
        <div class="ft-actions"><span class="fg-stat" id="fg-stat"></span></div>
      </div>
      <form class="fg-form" id="fg-form"><span class="fg-glyph">⟳</span><input id="fg-in" maxlength="300" autocomplete="off" placeholder="e.g. every weekday at 8am brief me" /><button class="cmd-btn" type="submit">FORGE IT</button></form>
      <div class="fg-parse" id="fg-parse">&nbsp;</div>
      <div class="fg-ex">${EX.map(x => `<button type="button" class="hd-chip" data-ex="${esc(x)}">${esc(x)}</button>`).join("")}</div>
      <div class="hz-h">NEXT 24 HOURS</div>
      <svg class="fg-tl" id="fg-tl" viewBox="0 0 1000 64" preserveAspectRatio="none" role="img" aria-label="Routine runs in the next 24 hours"></svg>
      <div class="fg-grid">
        <div><div class="hz-h">ROUTINES</div><div class="fg-list" id="fg-list"></div></div>
        <div><div class="hz-h">ROUTINE INBOX</div><div class="fg-inbox" id="fg-inbox"></div></div>
      </div>
      <div class="ft-note">Routines never move your mouse or press keys: anything like "open…", "send…" or "buy…" is refused (that's HYPERDRIVE's job, live, with STOP). Shortest repeat: every 15 minutes. Runs missed while BUCS was off are not replayed. Your routines and results stay on this PC.</div>
    </div>`;
    const $ = id => mount.querySelector("#" + id);
    let snap = null, ptimer = 0, lastParse = "";

    async function preview() {
      const t = $("fg-in").value.trim();
      if (t === lastParse) return; lastParse = t;
      if (t.length < 6) { $("fg-parse").innerHTML = "&nbsp;"; $("fg-parse").className = "fg-parse"; return; }
      const r = await post("/api/forge/parse", { text: t });
      if ($("fg-in").value.trim() !== t) return;
      $("fg-parse").className = "fg-parse " + (r.ok ? "ok" : "bad");
      $("fg-parse").innerHTML = r.ok ? `<b>UNDERSTOOD</b> ${esc(r.summary)}` : `<b>NOT YET</b> ${esc(r.error || "")}`;
    }
    $("fg-in").addEventListener("input", () => { clearTimeout(ptimer); ptimer = setTimeout(preview, 320); });
    mount.querySelector(".fg-ex").addEventListener("click", e => { const b = e.target.closest("[data-ex]"); if (!b) return; $("fg-in").value = b.dataset.ex; preview(); $("fg-in").focus(); });
    $("fg-form").addEventListener("submit", async e => {
      e.preventDefault();
      const t = $("fg-in").value.trim(); if (!t) return;
      const r = await post("/api/forge", { text: t });
      if (!r.ok) { $("fg-parse").className = "fg-parse bad"; $("fg-parse").innerHTML = `<b>NOT SAVED</b> ${esc(r.error || "")}`; return; }
      $("fg-in").value = ""; lastParse = "";
      $("fg-parse").className = "fg-parse ok"; $("fg-parse").innerHTML = `<b>FORGED</b> ${esc(r.routine.summary)} · first run ${esc(when(r.routine.next_run))}`;
      load(r.routine.id);
    });

    function runsIn24(r) {
      if (!r.enabled || !r.next_run) return [];
      const now = Date.now() / 1000, end = now + 86400, out = [];
      if (r.schedule.kind === "every") { for (let t = r.next_run; t <= end && out.length < 96; t += r.schedule.every_min * 60) out.push(t); }
      else if (r.next_run <= end) out.push(r.next_run);
      return out;
    }
    function timeline() {
      const svg = $("fg-tl"), now = Date.now() / 1000, X = t => 20 + (t - now) / 86400 * 960;
      let h = `<line x1="20" y1="34" x2="980" y2="34" class="fg-axis"/>`;
      h += `<text x="20" y="58" class="fg-tt" text-anchor="start">NOW</text>`;
      const first = Math.ceil(now / 3600) * 3600;
      for (let t = first; t < now + 86400; t += 3600) {           // a tick every hour, a label every 3 hours on the clock
        const x = X(t), d = new Date(t * 1000), lab = d.getHours() % 3 === 0 && x > 60 && x < 950;
        h += `<line x1="${x}" y1="${lab ? 28 : 31}" x2="${x}" y2="${lab ? 40 : 37}" class="fg-tick"/>` + (lab ? `<text x="${x}" y="58" class="fg-tt" text-anchor="middle">${esc(d.getHours() === 0 ? d.toLocaleDateString([], { weekday: "short" }).toUpperCase() : String(d.getHours()).padStart(2, "0") + ":00")}</text>` : "");
      }
      h += `<circle cx="20" cy="34" r="5" class="fg-now"/>`;
      const colors = { brief: "var(--accent)", ask: "#818cf8", mission: "#c084fc" };
      (snap.routines || []).forEach((r, i) => runsIn24(r).forEach(t => {
        const x = X(t), y = 34 - 12 - (i % 2) * 6;
        h += `<g class="fg-run" style="--c:${colors[r.job.kind] || "var(--accent)"}"><line x1="${x}" y1="${y}" x2="${x}" y2="34" class="fg-stem"/><circle cx="${x}" cy="${y}" r="4.5"><title>${esc(when(t) + " · " + r.summary)}</title></circle></g>`;
      }));
      svg.innerHTML = h;
    }
    function list(hl) {
      const rs = snap.routines || [];
      $("fg-list").innerHTML = rs.length ? rs.map(r => `
        <div class="fg-row ${r.enabled ? "" : "off"} ${snap.running.includes(r.id) ? "running" : ""} ${hl === r.id ? "fresh" : ""}" data-id="${esc(r.id)}">
          <button type="button" class="fg-sw" data-act="toggle" role="switch" aria-checked="${r.enabled}" title="${r.enabled ? "Pause" : "Resume"}"><i></i></button>
          <div class="fg-rt"><div class="fg-sum"><span class="fg-kind fg-${esc(r.job.kind)}">${esc(r.job.kind === "ask" ? "ASK" : r.job.kind === "mission" ? "MISSION" : "BRIEF")}</span>${esc(r.summary)}</div>
            <div class="fg-meta">${snap.running.includes(r.id) ? `<span class="hz-spin"></span> running now` : r.enabled ? `next ${esc(when(r.next_run))} · <b>${esc(until(r.next_run))}</b>` : "paused"} · ${r.runs || 0} run${r.runs === 1 ? "" : "s"}${r.last_run ? ` · last ${esc(ago(r.last_run))}` : ""}</div></div>
          <button type="button" class="cmd-btn fg-b" data-act="run" title="Run it now">▶</button>
          <button type="button" class="cmd-btn fg-b fg-del" data-act="delete" title="Delete">✕</button>
        </div>`).join("") : `<div class="ft-note">No routines yet. Try one of the examples above: it takes one line.</div>`;
    }
    function inbox() {
      const rs = snap.results || [];
      $("fg-inbox").innerHTML = rs.length ? rs.slice(0, 12).map((x, i) => `
        <div class="fg-msg ${x.ok ? "" : "bad"} ${i === 0 && Date.now() / 1000 - x.ts < 30 ? "fresh" : ""}">
          <div class="fg-mh"><span class="fg-kind fg-${esc(x.kind)}">${esc(x.mode === "ai" ? "AI" : x.mode === "facts" ? "FACTS" : x.mode === "mission" ? "MISSION" : x.mode === "no-ai" ? "NO AI" : (x.mode || "").toUpperCase())}</span>
            <span class="fg-mt">${esc(x.summary)}</span><span class="fg-ma">${esc(ago(x.ts))}${x.manual ? " · manual" : ""} · ${Math.round((x.ms || 0) / 100) / 10} s</span></div>
          <div class="fg-mb">${fmt(x.text)}</div>
          ${x.facts && x.facts.length ? `<details class="fg-facts"><summary>${x.facts.length} sourced facts</summary><ol>${x.facts.map(f => `<li>${esc(f.text)} <span class="fg-src">${esc(f.source)}</span></li>`).join("")}</ol></details>` : ""}
        </div>`).join("") : `<div class="ft-note">Results land here the moment a routine runs, and are pushed live to every open dashboard.</div>`;
    }
    function stat() {
      const on = (snap.routines || []).filter(r => r.enabled), nx = on.map(r => r.next_run).filter(Boolean).sort((a, b) => a - b)[0];
      $("fg-stat").innerHTML = `<b>${on.length}</b> on${nx ? ` · next <b>${esc(until(nx))}</b>` : ""}`;
    }
    function draw(hl) { if (!snap) return; if (snap.locked) { $("fg-list").innerHTML = `<div class="ft-note">Routines are private to the commander.</div>`; return; } list(hl); inbox(); timeline(); stat(); }
    async function load(hl) { const d = await j("/api/forge"); if (d && d.ok) { snap = d; draw(hl); } }

    $("fg-list").addEventListener("click", async e => {
      const b = e.target.closest("[data-act]"); if (!b) return;
      const id = b.closest(".fg-row").dataset.id, act = b.dataset.act;
      if (act === "delete" && !confirm("Delete this routine?")) return;
      const r = await post("/api/forge/" + act, { id });
      if (r && r.ok === false) $("fg-parse").innerHTML = `<b>NOTE</b> ${esc(r.error)}`;
      load();
    });
    on("forge", m => {
      if (!snap) return load();
      if (m.phase === "start") { if (!snap.running.includes(m.id)) snap.running.push(m.id); draw(); }
      else load();
    });
    window.addEventListener("bucs:forge-changed", () => load());
    load();
    setInterval(() => { if (snap && vis(mount)) { draw(); } }, 15000);
    setInterval(() => { if (vis(mount)) load(); }, 60000);
  })();
})();
