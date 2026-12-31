/* ═══ COMPUTER USE · SUPERVISED DESKTOP AGENT (computeruse.py) ═══
   Renders into #computeruse-mount. Polls /api/computeruse (fast while a task runs).
   Every string from the server / model / screen is escaped before it touches the DOM. */
(() => {
  const mount = document.getElementById("computeruse-mount");
  if (!mount) return;
  const esc = (s) => (typeof escapeHTML === "function" ? escapeHTML(String(s ?? ""))
    : String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c])));
  const log = (html, kind = "info") => { try { logEvent(`<span class="tag">[computer]</span> ${html}`, kind); } catch (e) {} };
  const ACTIVE = ["starting", "thinking", "acting", "awaiting_approval", "awaiting_input", "paused", "taken_over"];
  const LABEL = {
    idle: "IDLE", starting: "STARTING", thinking: "THINKING", acting: "ACTING", awaiting_approval: "WAITING FOR APPROVAL",
    awaiting_input: "WAITING FOR YOUR ANSWER", paused: "PAUSED", taken_over: "YOU HAVE CONTROL", done: "DONE",
    failed: "FAILED", stopped: "STOPPED",
  };
  let data = null, timer = null, frameKey = "", settingsDirty = false, lastPendingKey = "", adapterSaving = false;

  mount.innerHTML = `
  <div class="bs-card cu-card" id="cu-card">
    <div class="bs-head">
      <div class="bs-title">COMPUTER USE · SUPERVISED DESKTOP AGENT</div>
      <div class="bs-sub"><span class="cu-dot" id="cu-dot"></span><span id="cu-state">IDLE</span> · MODEL <span id="cu-model">—</span> · <span id="cu-safe">FAIL-SAFE: MOUSE TO ANY CORNER</span></div>
      <div class="bs-sub"><span class="src-local">SOURCE · this machine's screen (local capture, frames auto-delete; no web page)</span></div>
    </div>
    <div class="cu-grid">
      <div class="cu-left">
        <div class="intel-divider">TASK</div>
        <textarea id="cu-task" class="cu-input" rows="3" maxlength="1000" placeholder="e.g. Open Notepad and type: hello from BUCS"></textarea>
        <div class="cu-tpl" id="cu-tpl">
          <select id="cu-tpl-sel" class="cu-select" title="Saved task templates" aria-label="Saved task templates"><option value="">TEMPLATES…</option></select>
          <button class="ft-link" id="cu-tpl-save" type="button" title="Save the task text above as a template">＋ SAVE AS TEMPLATE</button>
          <button class="ft-link" id="cu-tpl-del" type="button" title="Delete the selected template" disabled>✕ DELETE</button>
        </div>
        <div class="cu-where" id="cu-where" role="radiogroup" aria-label="Where the task runs">
          <button type="button" role="radio" aria-checked="true" class="on" data-where="" title="Your own windows: SIDEKICK uses their buttons and fields">THIS SCREEN</button>
          <button type="button" role="radio" aria-checked="false" data-where="web" title="A browser window of BUCS's own: your mouse and keyboard stay free">OWN BROWSER</button>
        </div>
        <div class="cu-note" id="cu-where-note"></div>
        <div class="cu-row">
          <select id="cu-adapter" class="cu-select" title="Vision model"></select>
          <button class="cmd-btn cu-go" id="cu-start" type="button">RUN TASK</button>
        </div>
        <div class="cu-nomodel" id="cu-nomodel" hidden></div>
        <div class="cu-perm" id="cu-perm" hidden></div>
        <div class="intel-divider">CONTROLS</div>
        <div class="cu-ctrls">
          <button class="cmd-btn" id="cu-pause" type="button" data-ctl="pause">PAUSE</button>
          <button class="cmd-btn" id="cu-resume" type="button" data-ctl="resume">RESUME</button>
          <button class="cmd-btn" id="cu-take" type="button" data-ctl="takeover" title="Agent pauses and releases mouse & keyboard to you">TAKE OVER</button>
          <button class="cmd-btn" id="cu-hand" type="button" data-ctl="handback" title="Give control back to the agent">HAND BACK</button>
          <button class="cmd-btn cu-stop" id="cu-stop" type="button" data-ctl="stop">STOP</button>
        </div>
        <div class="cu-note" id="cu-hk">Emergency stop: slam the mouse into any screen corner.</div>
        <details class="cu-set" id="cu-set">
          <summary>PERMISSIONS &amp; LIMITS</summary>
          <div class="cu-form">
            <label>Monitor <select id="cu-mon" class="cu-select"></select></label>
            <label>Max steps <input id="cu-steps" class="cu-num" type="number" min="1" max="100"></label>
            <label>Max minutes <input id="cu-mins" class="cu-num" type="number" min="1" max="60"></label>
            <label>Min gap (s) <input id="cu-gap" class="cu-num" type="number" min="0.2" max="5" step="0.1"></label>
            <label class="cu-chk" id="cu-direct-l"><input id="cu-direct" type="checkbox"> Use the real buttons and fields first (fastest)</label>
            <label class="cu-chk"><input id="cu-all" type="checkbox"> Approve every action (step mode)</label>
            <label class="cu-chk"><input id="cu-mouse" type="checkbox"> Pause when I move the mouse</label>
            <label class="cu-chk"><input id="cu-apps" type="checkbox"> Allow launching apps</label>
            <label class="cu-chk"><input id="cu-urls" type="checkbox"> Allow opening URLs</label>
            <label class="cu-wide">Readable folders (one per line; empty = no file access)
              <textarea id="cu-dirs" class="cu-input" rows="2" placeholder="C:\\Users\\you\\Documents\\shared"></textarea></label>
            <button class="cmd-btn" id="cu-save" type="button">SAVE SETTINGS</button>
            <div class="cu-note" id="cu-set-msg"></div>
          </div>
        </details>
      </div>
      <div class="cu-mid">
        <div class="intel-divider">LIVE SCREEN · <span id="cu-frame-lab">no frame</span></div>
        <div class="cu-screen" id="cu-screen">
          <img id="cu-img" alt="Latest screenshot the agent saw" hidden>
          <svg id="cu-ov" class="cu-ov" preserveAspectRatio="none" aria-hidden="true"></svg>
          <div class="cu-empty" id="cu-empty">The agent's view appears here while a task runs.<br>Screenshots stay on this PC and are deleted 10 min after the task ends.</div>
          <div class="cu-speed" id="cu-speed" hidden></div>
          <div class="cu-banner" id="cu-banner" hidden></div>
        </div>
        <div class="cu-think" id="cu-think"></div>
        <div class="cu-ask" id="cu-approve" hidden></div>
        <div class="cu-ask" id="cu-question" hidden>
          <div class="cu-ask-h">THE AGENT ASKS</div>
          <div class="cu-ask-q" id="cu-q-text"></div>
          <div class="cu-row"><input id="cu-q-in" class="cu-input" maxlength="1000" placeholder="Your answer">
            <button class="cmd-btn" id="cu-q-send" type="button">ANSWER</button></div>
        </div>
      </div>
      <div class="cu-right">
        <div class="intel-divider">STEPS · <span id="cu-step-n">0</span></div>
        <div class="cu-steps" id="cu-steps-list"><div class="tf-empty">no task yet</div></div>
        <div class="intel-divider">TASK HISTORY</div>
        <div class="cu-hist" id="cu-hist"><div class="tf-empty">none</div></div>
      </div>
    </div>
  </div>`;

  const $c = (id) => document.getElementById(id);
  const post = (u, b) => fetch(u, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(b || {}) })
    .then((r) => r.json()).catch((e) => ({ ok: false, error: e.message }));
  const t2 = (ts) => ts ? new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "";

  function marker(fw, fh, s, pending) {
    if (!s || s.x == null) return "";
    const r = Math.max(fw, fh) / 70, cls = pending ? "cu-mk pend" : "cu-mk";
    let h = "";
    if (s.x2 != null) h += `<line class="${cls}" x1="${s.x}" y1="${s.y}" x2="${s.x2}" y2="${s.y2}" />`;
    h += `<circle class="${cls}" cx="${s.x}" cy="${s.y}" r="${r}" /><circle class="${cls} core" cx="${s.x}" cy="${s.y}" r="${r / 4}" />`;
    h += `<line class="${cls} hair" x1="${s.x - r * 2}" y1="${s.y}" x2="${s.x + r * 2}" y2="${s.y}" /><line class="${cls} hair" x1="${s.x}" y1="${s.y - r * 2}" x2="${s.x}" y2="${s.y + r * 2}" />`;
    return h;
  }

  /* A task done through the real controls has no pictures: its measured time is the picture. */
  const sec = (s) => s < 10 ? s.toFixed(s < 1 ? 2 : 1) + " s" : s < 90 ? Math.round(s) + " s" : Math.round(s / 60) + " min";
  function speed(t) {
    const x = t && t.direct;
    if (!x || !x.steps) return "";
    const own = x.total_s || t.elapsed || 0, w = Math.max(1.5, Math.min(100, 100 * own / Math.max(own, x.hand_s)));
    return `<div class="cu-sp-k">${x.web ? "OWN BROWSER" : "REAL CONTROLS"} · ${x.steps} STEP${x.steps === 1 ? "" : "S"} · ${Math.round(x.ms / x.steps)} ms EACH</div>
      <div class="cu-sp-n">${sec(own)}</div>
      <div class="cu-sp-r"><span>BUCS</span><i><b style="width:${w}%"></b></i><em>${sec(own)}</em></div>
      <div class="cu-sp-r hand"><span>BY HAND</span><i><b style="width:${Math.min(100, 100 * x.hand_s / Math.max(own, x.hand_s))}%"></b></i><em>≈ ${sec(x.hand_s)}</em></div>
      <div class="cu-sp-s">${x.rounds ? `The AI planned it in ${x.rounds} round${x.rounds === 1 ? "" : "s"}.` : "No AI call was needed."} “By hand” is an estimate from usual pointing and typing times.</div>`;
  }
  window.cuSpeed = speed;

  function renderScreen(d) {
    const t = d.task, img = $c("cu-img"), ov = $c("cu-ov");
    const fr = t && t.frame, sp = fr && t.frames_kept ? "" : speed(t);
    if ($c("cu-speed").dataset.h !== sp) { $c("cu-speed").innerHTML = sp; $c("cu-speed").dataset.h = sp; }
    $c("cu-speed").hidden = !sp;
    if (sp) { img.hidden = true; ov.innerHTML = ""; $c("cu-empty").hidden = true; $c("cu-frame-lab").textContent = "used directly, no pictures taken"; frameKey = ""; return; }
    if (!t || !fr || !t.frames_kept) {
      img.hidden = true; ov.innerHTML = ""; $c("cu-empty").hidden = false;
      $c("cu-frame-lab").textContent = t && t.frame && !t.frames_kept ? "screenshots deleted" : "no frame";
      frameKey = ""; return;
    }
    const key = `${t.id}/${fr.step}`;
    if (key !== frameKey) { frameKey = key; img.src = `/api/computeruse/frame/${encodeURIComponent(t.id)}/${fr.step}?t=${Date.now()}`; }
    img.hidden = false; $c("cu-empty").hidden = true;
    ov.setAttribute("viewBox", `0 0 ${fr.w} ${fr.h}`);
    const pend = d.pending && d.pending.kind === "approval" && d.pending.x != null ? d.pending : null;
    const last = [...(t.steps || [])].reverse().find((s) => s.frame === fr.step && s.x != null);
    ov.innerHTML = marker(fr.w, fr.h, pend || last, !!pend);
    $c("cu-frame-lab").textContent = `${fr.w}×${fr.h} · MONITOR ${fr.monitor[2]}×${fr.monitor[3]} · ${t2(fr.ts)}`;
  }

  function renderApproval(d) {
    const p = d.pending, box = $c("cu-approve"), q = $c("cu-question");
    if (p && p.kind === "approval") {
      const left = Math.max(0, Math.round(p.timeout - (Date.now() / 1000 - p.since)));
      box.hidden = false;
      const key = `${p.since}`;
      if (key !== lastPendingKey) { lastPendingKey = key; log(`approval needed: <b>${esc(p.category)}</b> · ${esc(p.action)}`, "warn"); }
      box.innerHTML = `<div class="cu-ask-h">APPROVAL REQUIRED · ${esc(String(p.category || "").toUpperCase())} <span class="cu-tmo">${left}s</span></div>
        <div class="cu-ask-q"><b>${esc(p.action)}</b></div>
        <div class="cu-ask-r">${esc(p.reason)}</div>
        ${p.reasoning ? `<div class="cu-ask-m">Agent: ${esc(p.reasoning)}</div>` : ""}
        <div class="cu-row cu-ask-btns">
          <button class="cmd-btn cu-ok" type="button" data-decide="approve">APPROVE</button>
          <button class="cmd-btn" type="button" data-decide="deny">DENY</button>
          <button class="cmd-btn" type="button" data-own data-decide="takeover">TAKE OVER</button>
          <button class="cmd-btn cu-stop" type="button" data-decide="stop">STOP</button></div>`;
    } else { box.hidden = true; box.innerHTML = ""; }
    if (p && p.kind === "question") {
      q.hidden = false; $c("cu-q-text").textContent = p.question || "";
    } else q.hidden = true;
  }

  function renderSteps(d) {
    const t = d.task;
    $c("cu-step-n").textContent = t ? `${t.step}/${t.max_steps} · ${sec(t.elapsed)}` : "0";
    if (!t || !t.steps.length) { $c("cu-steps-list").innerHTML = `<div class="tf-empty">${t ? "waiting for the first action…" : "no task yet"}</div>`; return; }
    const list = $c("cu-steps-list"), atBottom = list.scrollTop + list.clientHeight >= list.scrollHeight - 8;
    list.innerHTML = t.steps.map((s) => `
      <details class="cu-st ${s.ok ? "ok" : "bad"}${s.gate ? " gated" : ""}">
        <summary><span class="cu-st-n">${s.n}</span><span class="cu-st-d">${esc(s.desc)}</span>
          ${s.gate ? `<span class="cu-tag">${esc(String(s.gate.category || "").toUpperCase())}</span>` : ""}</summary>
        <div class="cu-st-b">${s.reasoning ? `<div><b>WHY</b> ${esc(s.reasoning)}</div>` : ""}
          <div><b>RESULT</b> ${esc(s.result)}</div><div class="cu-st-t">${t2(s.ts)}</div></div>
      </details>`).join("");
    if (atBottom) list.scrollTop = list.scrollHeight;
  }

  // ── saved templates (load into the task box; RUN TASK still goes through every gate) ──
  let templates = [];
  function renderTemplates(d) {
    templates = d.templates || [];
    const sel = $c("cu-tpl-sel"), cur = sel.value;
    const html = `<option value="">${templates.length ? "TEMPLATES · " + templates.length : "no templates yet"}</option>` +
      templates.map((t) => `<option value="${esc(t.id)}">${esc(t.name)}</option>`).join("");
    if (sel.dataset.h !== html) { sel.innerHTML = html; sel.dataset.h = html; if (templates.some((t) => t.id === cur)) sel.value = cur; }
    $c("cu-tpl-del").disabled = !sel.value;
  }
  $c("cu-tpl-sel").addEventListener("change", (e) => {
    const t = templates.find((x) => x.id === e.target.value);
    $c("cu-tpl-del").disabled = !t;
    if (t) { $c("cu-task").value = t.task; $c("cu-task").focus(); }
  });
  $c("cu-tpl-save").addEventListener("click", async (e) => {
    const task = $c("cu-task").value.trim();
    if (!task) { log("Type a task first, then save it as a template.", "warn"); return; }
    const sel = templates.find((x) => x.id === $c("cu-tpl-sel").value);
    const name = prompt("Template name:", sel ? sel.name : task.slice(0, 40));
    if (!name) return;
    const b = e.currentTarget; b.disabled = true;
    const r = await fetch("/api/computeruse/templates", { method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ name, task, id: sel && sel.name === name ? sel.id : undefined }) }).then((x) => x.json()).catch((er) => ({ ok: false, error: er.message }));
    b.disabled = false;
    if (!r.ok) { log(esc(r.error || "template not saved"), "warn"); return; }
    renderTemplates(r); $c("cu-tpl-sel").value = r.template.id; $c("cu-tpl-del").disabled = false;
    log(`template saved: ${esc(r.template.name)}`);
  });
  $c("cu-tpl-del").addEventListener("click", async () => {
    const t = templates.find((x) => x.id === $c("cu-tpl-sel").value); if (!t) return;
    if (!confirm(`Delete the template "${t.name}"?`)) return;
    const r = await fetch(`/api/computeruse/templates/${encodeURIComponent(t.id)}/delete`, { method: "POST" }).then((x) => x.json()).catch((er) => ({ ok: false, error: er.message }));
    if (!r.ok) { log(esc(r.error || "not deleted"), "warn"); return; }
    $c("cu-tpl-sel").value = ""; renderTemplates(r); log(`template deleted: ${esc(t.name)}`);
  });
  // a past task can be re-used: click its row to load it into the task box
  document.addEventListener("click", (e) => {
    const row = e.target.closest("#cu-hist .cu-h[data-task]"); if (!row) return;
    $c("cu-task").value = row.dataset.task; $c("cu-task").focus();
  });
  window.addEventListener("bucs:sync", (e) => { if (e.detail && e.detail.topic === "computeruse" && typeof refresh === "function") refresh(); });

  function renderHistory(d) {
    renderTemplates(d);
    const h = d.history || [];
    $c("cu-hist").innerHTML = h.length ? h.slice(0, 10).map((x) => `
      <div class="cu-h ${esc(x.status)}" data-task="${esc(x.task)}" role="button" tabindex="0" title="${esc(x.summary || x.error)} · click to re-use this task"><span class="cu-h-s">${esc(String(x.status).toUpperCase())}</span>
        <span class="cu-h-t">${esc(x.task)}</span><span class="cu-h-m">${x.steps} steps · ${esc(new Date(x.started * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }))}</span>
        <span class="cu-h-r">${esc(x.summary || x.error)}</span></div>`).join("") : `<div class="tf-empty">none</div>`;
  }

  function renderSettings(d) {
    // the model picker mirrors the SAVED choice (server-side settings.json), so every open tab
    // and a restart show the same model; a saved model that is unavailable right now stays
    // visible and is labelled instead of silently turning into AUTO
    const sel = $c("cu-adapter"), saved = d.settings.adapter || "auto", cands = (d.candidates || []).filter((c) => c.id !== "error");
    const opts = [`<option value="auto">AUTO · best available</option>`].concat(cands.map((c) =>
      `<option value="${esc(c.id)}" ${c.available || c.id === saved ? "" : "disabled"}>${esc(c.name)}${c.available ? "" : " — " + esc(c.reason)}</option>`));
    if (saved !== "auto" && !cands.some((c) => c.id === saved)) opts.push(`<option value="${esc(saved)}">${esc(saved)} — not available now</option>`);
    const html = opts.join("");
    if (sel.dataset.h !== html) { sel.innerHTML = html; sel.dataset.h = html; }
    if (!adapterSaving && document.activeElement !== sel) sel.value = saved;
    if (settingsDirty) return;
    const s = d.settings;
    $c("cu-steps").value = s.max_steps; $c("cu-mins").value = s.max_minutes; $c("cu-gap").value = s.min_interval;
    $c("cu-direct").checked = s.direct !== false; $c("cu-direct-l").hidden = !(d.direct && d.direct.available);
    $c("cu-all").checked = s.approve_all; $c("cu-mouse").checked = s.pause_on_mouse;
    $c("cu-apps").checked = s.allow_apps; $c("cu-urls").checked = s.allow_urls;
    $c("cu-dirs").value = (s.allowed_dirs || []).join("\n");
    const mon = $c("cu-mon");
    if (!mon.options.length) mon.innerHTML = `<option value="${s.monitor}">Display ${s.monitor}</option>`;
    mon.value = String(s.monitor);
  }

  function render(d) {
    if (!d || !d.settings) return;
    data = d;
    const st = d.status || "idle", active = ACTIVE.includes(st);
    $c("cu-state").textContent = LABEL[st] || st.toUpperCase();
    $c("cu-dot").className = "cu-dot " + st;
    const dr = d.direct || {}, web = where === "web";
    const chosen = d.task && active ? d.task.adapter_name : web ? "OWN BROWSER" : (dr.ready ? "REAL CONTROLS" + (d.chosen ? ", then " + d.chosen.name : "") : d.chosen ? d.chosen.name : "none available");
    renderWhere(dr);
    $c("cu-model").textContent = chosen;
    $c("cu-safe").textContent = d.hotkey ? `FAIL-SAFE: MOUSE TO A CORNER · ${d.hotkey.toUpperCase()}` : "FAIL-SAFE: MOUSE TO A CORNER";
    $c("cu-hk").textContent = `Emergency stop: slam the mouse into any screen corner${d.hotkey ? " or press " + d.hotkey : ""}. Moving the mouse during a task pauses the agent.`;
    const nm = $c("cu-nomodel");
    nm.hidden = !d.no_model || web || dr.ready; if (d.no_model) nm.innerHTML = `<b>NO VISION MODEL</b> ${esc(d.howto)}`;
    const pm = d.permissions || {}, pb = $c("cu-perm");
    pb.hidden = pm.ok !== false || web;
    if (pm.ok === false) pb.innerHTML = `<b>SCREEN CONTROL UNAVAILABLE</b> ${esc((pm.problems || []).join("; "))}${(pm.howto || []).length ? `<br>${(pm.howto || []).map(esc).join("<br>")}` : ""}`;
    $c("cu-start").disabled = active || (web ? !dr.web : pm.ok === false || (!!d.no_model && !dr.ready));
    $c("cu-pause").disabled = !active || ["paused", "taken_over"].includes(st);
    $c("cu-resume").disabled = st !== "paused";
    $c("cu-take").disabled = !active || st === "taken_over";
    $c("cu-hand").disabled = st !== "taken_over";
    $c("cu-stop").disabled = !active;
    const bn = $c("cu-banner"), t = d.task;
    if (st === "taken_over" || st === "paused") { bn.hidden = false; bn.className = "cu-banner hold"; bn.textContent = (st === "taken_over" ? "YOU HAVE CONTROL — " : "PAUSED — ") + (d.paused_reason || ""); }
    else if (t && ["done", "failed", "stopped"].includes(t.status)) { bn.hidden = false; bn.className = "cu-banner " + t.status; bn.textContent = `${t.status.toUpperCase()} · ${t.summary || t.error || ""}`; }
    else bn.hidden = true;
    $c("cu-think").textContent = t && active && t.reasoning ? t.reasoning : "";
    renderScreen(d); renderApproval(d); renderSteps(d); renderHistory(d); renderSettings(d);
    clearTimeout(timer);
    timer = setTimeout(refresh, active ? 900 : 8000);
  }

  // ── where a task runs: the person's own screen, or a browser window of BUCS's own ──
  let where = "", adding = "";
  function renderWhere(dr) {
    const box = $c("cu-where"), note = $c("cu-where-note");
    box.hidden = !("web" in dr);                              // a BUCS from before v10 has only the screen
    note.hidden = box.hidden;
    const html = where === "web"
      ? (dr.web ? "Runs in a separate window. Your mouse and keyboard stay free, and passwords stay yours to type."
        : /add-ons/.test(dr.web_why || "") ? `This needs one small part first: <button class="ft-link" type="button" id="cu-web-add">${adding || "＋ ADD BROWSER HANDS"}</button> (Playwright MCP by Microsoft, Apache-2.0, about 19 MB)`
        : esc(dr.web_why || "not ready"))
      : dr.ready ? "Uses the real buttons and fields of the window in front, and looks at the screen only when a program hides them."
        : esc(dr.available && !dr.on ? "Real buttons and fields are switched off under PERMISSIONS & LIMITS." : dr.why || "Looks at the screen for every step.");
    if (note.dataset.h !== html) { note.innerHTML = html; note.dataset.h = html; }
  }
  $c("cu-where").addEventListener("click", (e) => {
    const b = e.target.closest("[data-where]"); if (!b) return;
    where = b.dataset.where;
    for (const x of $c("cu-where").children) { x.classList.toggle("on", x === b); x.setAttribute("aria-checked", x === b); }
    $c("cu-adapter").disabled = where === "web";
    if (data) render(data);
  });
  mount.addEventListener("click", async (e) => {
    if (e.target.id !== "cu-web-add" || adding) return;
    adding = "ADDING…"; if (data) renderWhere(data.direct || {});
    const r = await post("/api/addons/install", { id: "browser" });
    if (r.ok === false) { adding = ""; log(esc(r.error || "not added"), "warn"); refresh(); }
  });

  // every step of a task announces itself: show it at once instead of at the next look
  let soon = 0;
  window.addEventListener("bucs-msg", (e) => {
    const m = e.detail || {};
    if (m.type === "addon" && m.id === "browser") {
      adding = m.done ? "" : `ADDING… ${Math.round(m.pct || 0)} %`;
      if (m.error) log(esc(m.error), "warn");
      if (m.done) setTimeout(refresh, 300); else if (data) renderWhere(data.direct || {});
    }
    if (m.type !== "computeruse" || soon) return;
    soon = setTimeout(() => { soon = 0; refresh(); }, 60);
  });

  async function refresh() {
    try { render(await (await fetch("/api/computeruse", { cache: "no-store" })).json()); }
    catch (e) { clearTimeout(timer); timer = setTimeout(refresh, 10000); }
  }

  $c("cu-start").addEventListener("click", async (e) => {
    const b = e.currentTarget, task = $c("cu-task").value.trim();
    if (!task) { $c("cu-task").focus(); return; }
    b.disabled = true; b.textContent = "STARTING…";
    const r = await post("/api/computeruse/task", { task, adapter: where === "web" ? null : $c("cu-adapter").value, hands: where || null });
    b.textContent = "RUN TASK";
    if (r.ok === false) log(esc(r.error || "refused") + (r.howto ? ` — ${esc(Array.isArray(r.howto) ? r.howto.join("; ") : r.howto)}` : ""), "warn");
    else log(`task started with ${esc(r.adapter && r.adapter.name)}`);
    refresh();
  });
  $c("cu-task").addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) $c("cu-start").click(); });

  mount.addEventListener("click", async (e) => {
    const el = e.target.closest("[data-ctl],[data-decide]");
    if (!el || !mount.contains(el)) return;
    el.disabled = true;
    const r = el.dataset.ctl ? await post("/api/computeruse/control", { action: el.dataset.ctl })
      : await post("/api/computeruse/approve", { decision: el.dataset.decide });
    if (r.ok === false) log(esc(r.error || "refused"), "warn");
    el.disabled = false; refresh();
  });

  $c("cu-q-send").addEventListener("click", async () => {
    const text = $c("cu-q-in").value.trim();
    if (!text) return;
    const r = await post("/api/computeruse/reply", { text });
    if (r.ok === false) log(esc(r.error || "refused"), "warn"); else $c("cu-q-in").value = "";
    refresh();
  });

  $c("cu-set").addEventListener("input", () => { settingsDirty = true; });
  $c("cu-set").addEventListener("toggle", async () => {
    if (!$c("cu-set").open) return;
    try {
      const r = await (await fetch("/api/computeruse/monitors", { cache: "no-store" })).json();
      if (r.monitors && r.monitors.length) {
        const mon = $c("cu-mon"), cur = data ? String(data.settings.monitor) : "1";
        mon.innerHTML = r.monitors.map((m) => `<option value="${m.index}">${m.index}${m.primary ? " · primary" : ""} · ${m.width}×${m.height}</option>`).join("");
        mon.value = cur;
      }
    } catch (e) {}
  });
  $c("cu-save").addEventListener("click", async () => {
    const body = {
      monitor: +$c("cu-mon").value || 1, max_steps: +$c("cu-steps").value, max_minutes: +$c("cu-mins").value,
      min_interval: +$c("cu-gap").value, direct: $c("cu-direct").checked, approve_all: $c("cu-all").checked, pause_on_mouse: $c("cu-mouse").checked,
      allow_apps: $c("cu-apps").checked, allow_urls: $c("cu-urls").checked, adapter: $c("cu-adapter").value,
      allowed_dirs: $c("cu-dirs").value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean),
    };
    const btn = $c("cu-save");
    btn.disabled = true; $c("cu-set-msg").textContent = "saving…";
    const r = await post("/api/computeruse/settings", body);
    btn.disabled = false;
    $c("cu-set-msg").textContent = r.ok ? "saved" : (r.errors || [r.error]).filter(Boolean).join(" · ") || "refused";
    // refused outright (observer / not host / task running / network): keep the operator's edits;
    // saved (even with per-field errors): show what the server actually stored
    if (r.settings) settingsDirty = false;
    refresh();
  });

  // choosing a model SAVES it (it is a real setting, restored after a restart and shown in every tab)
  $c("cu-adapter").addEventListener("change", async (e) => {
    const sel = e.currentTarget, want = sel.value;
    adapterSaving = true; sel.disabled = true;
    const r = await post("/api/computeruse/settings", { adapter: want });
    sel.disabled = false; adapterSaving = false;
    if (r.settings) log(`model set to ${esc(r.settings.adapter === "auto" ? "AUTO" : r.settings.adapter)}`);
    else { log(`model not saved: ${esc(r.error || "refused")}`, "warn"); if (data) sel.value = data.settings.adapter || "auto"; }
    if (data && r.settings) data.settings = r.settings;
    refresh();
  });

  refresh();
})();
