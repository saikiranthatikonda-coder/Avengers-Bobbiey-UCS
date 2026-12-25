/* PRIVACY SHIELD · v8.7 / v9.8 — DOOM's live proof of what stays on this machine and what leaves it.
   Data: GET /api/privacy (privacyshield.py) every 15 s while visible. Everything shown is measured:
   this BUCS process's own sockets, git's own ignore check, the active AI route. Nothing simulated.
   v9.8: every finding opens with its recommended fix · every host opens its full ledger entry and can
   be judged (labelled) by the commander · outbound filter · score trend from the Time Machine ·
   KEEP AI ON THIS PC protection through the real model switch (/api/models/select). */
(function () {
  "use strict";
  const mount = document.getElementById("privacy-mount");
  if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const ago = t => { if (!t) return "—"; const s = Math.max(0, Date.now() / 1000 - t); return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : `${(s / 3600).toFixed(1)} h ago`; };
  const kb = n => n == null ? "—" : n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1048576).toFixed(1)} MB`;
  const tstr = t => t ? new Date(t * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "—";
  let last = null, filter = "live", trendH = 24, trend = null, models = null, modelsAt = 0;
  try { filter = localStorage.getItem("pv.filter") || "live"; } catch (e) { /* private mode */ }
  mount.innerHTML = `
  <div class="bs-card ft-card pv-card s98-host" id="pv-card">
    <div class="ft-head">
      <div class="ft-head-txt">
        <div class="ft-kicker">DOOM · MEASURED ON THIS PC · NOTHING SIMULATED</div>
        <div class="bs-title">PRIVACY SHIELD</div>
        <div class="bs-sub">What stays on this machine, and every host that hears from it · <span id="pv-when">sampling…</span></div>
      </div>
      <div class="ft-actions">
        <button class="cmd-btn" id="pv-scan" type="button" title="Sample this process's connections now">SCAN NOW</button>
        <button class="cmd-btn" id="pv-protect" type="button" title="Protections this install really supports">PROTECTIONS</button>
        <button class="cmd-btn" id="pv-ask" type="button" title="Ask DOOM for a privacy verdict">ASK DOOM</button>
      </div>
    </div>
    <div class="pv-grid">
      <div class="pv-score">
        <svg viewBox="0 0 120 120" class="pv-ring" aria-hidden="true"><circle cx="60" cy="60" r="50" class="pv-ring-bg"/><circle cx="60" cy="60" r="50" class="pv-ring-fg" id="pv-ring" pathLength="100" stroke-dasharray="0 100"/></svg>
        <div class="pv-num" id="pv-num">—</div><div class="pv-lbl">PRIVACY</div>
        <button type="button" class="pv-trend" id="pv-trend" title="Privacy score history recorded by the Time Machine (every 5 min)"><span id="pv-trend-l">SCORE · 24 H</span><span id="pv-trend-s"></span></button>
        <ul class="pv-factors" id="pv-factors"></ul>
      </div>
      <div class="pv-col">
        <div class="pv-h">OUTBOUND <span id="pv-live-n" class="pv-badge">—</span></div>
        <div class="s98-tabs" role="group" aria-label="Filter outbound hosts" id="pv-filt">${[["live", "LIVE"], ["all", "ALL SEEN"], ["unl", "UNLABELLED"], ["lan", "LAN"], ["mine", "LABELLED BY YOU"]].map(([k, l]) => `<button type="button" class="s98-tab" data-pvf="${k}" aria-pressed="false">${l}</button>`).join("")}</div>
        <div class="pv-table" id="pv-out"><div class="tf-empty">sampling this process's sockets…</div></div>
        <div class="pv-foot" id="pv-out-foot"></div>
      </div>
      <div class="pv-col">
        <div class="pv-h">AI PROMPTS <button type="button" class="s98-tab" data-pv-act="protect" id="pv-keep">KEEP LOCAL ▸</button></div>
        <div class="pv-ai" id="pv-ai">—</div>
        <div class="pv-h">PERIMETER</div>
        <div class="pv-ai" id="pv-perim">—</div>
        <div class="pv-h">DATA AT REST · NEVER UPLOADED</div>
        <ul class="pv-files" id="pv-files"></ul>
        <div class="pv-h">SELF-DEVELOPMENT GUARD · YOU APPROVE EVERY CHANGE <button type="button" class="s98-tab" data-pv-act="guard">HOW ▸</button></div>
      </div>
    </div>
  </div>`;
  const $ = id => document.getElementById(id);
  const card = $("pv-card");

  /* ── drill-down drawer (over the card, never taller) ── */
  let opener = null;
  function drawer(title, html) {
    let d = card.querySelector(":scope > .s98-drawer");
    if (!d) {
      d = document.createElement("div"); d.className = "s98-drawer"; d.tabIndex = -1; d.setAttribute("role", "dialog"); d.setAttribute("aria-label", "Privacy detail");
      d.innerHTML = `<div class="s98-dh"><b></b><button type="button" class="s98-x" aria-label="Close detail">✕</button></div><div class="s98-db"></div>`;
      card.append(d);
      d.querySelector(".s98-x").addEventListener("click", closeDrawer);
      d.addEventListener("keydown", e => { if (e.key === "Escape") { e.preventDefault(); closeDrawer(); } });
    }
    if (!d.hidden && d.dataset.k === title) { /* refresh in place */ } else opener = document.activeElement;
    d.dataset.k = title;
    d.querySelector(".s98-dh b").textContent = title; d.querySelector(".s98-db").innerHTML = html; d.hidden = false;
    if (opener && card.contains(opener) && !d.contains(opener)) { d.querySelector(".s98-x").focus({ preventScroll: true }); if (innerWidth < 700) d.scrollIntoView({ block: "nearest" }); }
    return d.querySelector(".s98-db");
  }
  function closeDrawer() { const d = card.querySelector(":scope > .s98-drawer"); if (d) d.hidden = true; if (opener && opener.focus) opener.focus(); }
  const kv = rows => `<div class="s98-kv">${rows.filter(r => r[1] != null && r[1] !== "").map(([k, v]) => `<span>${esc(k)}</span><b>${v}</b>`).join("")}</div>`;
  const spark = (pts, cls) => {
    if (!pts || pts.length < 2) return "";
    const vs = pts.map(p => p[1]), lo = Math.min(...vs), hi = Math.max(...vs), w = 200, h = 26;
    const xy = pts.map((p, i) => `${(i / (pts.length - 1) * w).toFixed(1)},${(h - 2 - (p[1] - lo) / ((hi - lo) || 1) * (h - 4)).toFixed(1)}`).join(" ");
    return `<svg class="${cls || "s98-spark"}" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><polyline points="${xy}"/></svg>`;
  };
  function askDoom(q) {
    const inp = document.getElementById("ask-input"); if (!inp) return;
    inp.value = q; inp.dispatchEvent(new Event("input", { bubbles: true }));
    document.getElementById("ask-form")?.scrollIntoView({ behavior: "smooth", block: "center" }); inp.focus();
  }
  const copy = (txt, el) => navigator.clipboard?.writeText(txt).then(() => { if (el) { const o = el.textContent; el.textContent = "COPIED"; setTimeout(() => { el.textContent = o; }, 1400); } }).catch(() => {});

  /* ── findings → recommended fix ── */
  function findingKind(f) {
    const w = f.why || "";
    if (f.delta === 0) return "clean";
    if (/AI prompts/.test(w)) return "ai";
    if (/without a known purpose/.test(w)) return "unl";
    if (/NOT ignored by git/.test(w)) return "git";
    if (/\.update/.test(w)) return "upd";
    return "other";
  }
  function openFinding(i) {
    const f = last && (last.factors || [])[i]; if (!f) return;
    const k = findingKind(f), o = last.outbound || {}, ai = last.ai || {};
    let fix = "", acts = "", extra = "";
    if (k === "clean") fix = "Nothing to fix. Keep remote access off (or password-protected) and keep prompts local if you want a perfect score.";
    if (k === "ai") {
      fix = `Prompts currently go to ${esc(ai.where)}. Switch the brain to a local model so prompts never leave this PC (−20 removed).`;
      acts = `<button type="button" class="cmd-btn" data-pv-act="protect">OPEN PROTECTIONS</button>`;
    }
    if (k === "unl") {
      const unl = (o.ledger || []).filter(h => h.scope === "internet" && !h.purpose);
      fix = "Open each host, decide what it is, and label it if you recognise it (−5 per host removed). If you do not recognise one, ask DOOM and keep the feature that uses it off.";
      extra = `<div class="s98-h">UNLABELLED HOSTS (${unl.length})</div><div class="s98-list">${unl.map(h => `<button type="button" class="s98-li" style="--c:#ffb86c" data-pv-ip="${esc(h.ip)}"><small>${esc(h.ip)}</small><span>${esc(h.name || "no DNS name")}</span><time>${ago(h.last_seen)}</time></button>`).join("") || `<div class="s98-empty">none right now</div>`}</div>`;
    }
    if (k === "git" || k === "upd") {
      const names = k === "upd" ? [".update/"] : (last.at_rest.files || []).filter(x => x.git_ignored === false).map(x => x.name);
      fix = `Add ${names.map(n => `<b>${esc(n)}</b>`).join(", ")} to <b>.gitignore</b> so it can never be committed or published, then re-scan.`;
      acts = `<button type="button" class="cmd-btn" data-pv-copy="${esc(names.join("\n"))}">COPY .gitignore LINES</button>`;
    }
    if (k === "other") fix = "Ask DOOM for the recommended fix.";
    drawer(`FINDING · ${f.delta ? f.delta : "✓"}`, `<p>${esc(f.why)}</p><div class="s98-h">RECOMMENDED FIX</div><div class="s98-fix">${fix}</div>
      <div class="s98-acts">${acts}<button type="button" class="cmd-btn" data-pv-ask="${esc("@doom privacy finding: " + f.why + ". What exactly should I do?")}">ASK DOOM</button><button type="button" class="cmd-btn" data-pv-act="scan">RE-SCAN</button></div>${extra}
      <div class="s98-note">Score = 100 minus measured deductions (privacyshield.py). Sampled ${last.sampled_at ? ago(last.sampled_at) : "—"}.</div>`);
  }
  function hostByIp(ip) { const o = (last && last.outbound) || {}; return (o.ledger || []).concat(o.live || []).find(h => h.ip === ip); }
  function openHost(ip) {
    const h = hostByIp(ip); if (!h) { drawer("HOST", `<div class="s98-empty">${esc(ip)} has left the ledger (the shield keeps the most recent 120 hosts).</div>`); return; }
    const mine = /\(labelled by you\)$/.test(h.purpose || "");
    const live = (last.outbound.live || []).some(x => x.ip === ip);
    drawer(`HOST · ${h.name || h.ip}`, kv([
      ["state", live ? `<span class="pv-dot ok"></span>CONNECTED NOW` : "not connected this minute"],
      ["purpose", esc(h.purpose || (h.scope === "lan" ? "local network" : "UNLABELLED — judge it"))],
      ["ip", esc(h.ip)], ["BUCS asked for", esc(h.asked || "—")], ["name", esc(h.name || "no reverse-DNS name")],
      ["scope", esc(h.scope)], ["ports", esc((h.ports || []).map(p => ":" + p).join(" "))],
      ["first seen", esc(tstr(h.first_seen))], ["last seen", `${esc(tstr(h.last_seen))} (${ago(h.last_seen)})`], ["samples", h.samples],
    ]) + `<div class="s98-h">JUDGE THIS HOST</div>
      <div class="s98-acts"><input class="s98-in" id="pv-lab" maxlength="60" placeholder="what is it? e.g. my NAS backup" value="${mine ? esc(h.purpose.replace(/ \(labelled by you\)$/, "")) : ""}" aria-label="Label for ${esc(h.ip)}">
        <button type="button" class="cmd-btn" data-pv-label="${esc(h.ip)}">${mine ? "UPDATE LABEL" : "LABEL"}</button>${mine ? `<button type="button" class="cmd-btn" data-pv-unlabel="${esc(h.ip)}">REMOVE LABEL</button>` : ""}</div>
      <div class="s98-msg" id="pv-lab-msg">Commander, host console only · audited · stored in .update/ on this PC.</div>
      <div class="s98-acts"><button type="button" class="cmd-btn" data-pv-copy="${esc(h.ip)}">COPY IP</button>
        <button type="button" class="cmd-btn" data-pv-ask="${esc(`@doom who is ${h.name || h.ip} (${h.ip}) and why would BUCS talk to it on port ${(h.ports || []).join(", ")}?`)}">ASK DOOM</button></div>`);
  }
  async function saveLabel(ip, purpose) {
    const msg = $("pv-lab-msg");
    try {
      const r = await fetch("/api/sections/privacy/label", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ip, purpose }) });
      const j = r.status === 404 ? { ok: false, error: "label service not installed on this server yet" } : await r.json();
      if (!j.ok) { if (msg) { msg.textContent = j.error || "refused"; msg.className = "s98-msg bad"; } return; }
      await load(); openHost(ip);
      const m2 = $("pv-lab-msg"); if (m2) { m2.textContent = purpose ? "labelled · the score is recomputed now" : "label removed"; m2.className = "s98-msg ok"; }
    } catch (e) { if (msg) { msg.textContent = "failed: " + e.message; msg.className = "s98-msg bad"; } }
  }
  function openFile(name) {
    const r = (last && last.at_rest) || {};
    const f = name === ".update/" ? { name: ".update/", git_ignored: r.update_dir_ignored, bytes: null, n: r.update_dir_files } : (r.files || []).find(x => x.name === name);
    if (!f) return;
    const st = f.git_ignored ? "git-ignored: can never be committed" : f.git_ignored === false ? "NOT ignored by git: could be committed by accident" : "no git repository here";
    drawer(`AT REST · ${f.name}`, kv([["status", esc(st)], ["size", f.bytes != null ? kb(f.bytes) : f.n + " files"], ["modified", f.modified ? esc(tstr(f.modified)) + ` (${ago(f.modified)})` : null], ["uploaded", "never: names and sizes only, contents are not read"]])
      + (f.git_ignored === false ? `<div class="s98-h">RECOMMENDED FIX</div><div class="s98-fix">Add <b>${esc(f.name)}</b> to .gitignore.</div><div class="s98-acts"><button type="button" class="cmd-btn" data-pv-copy="${esc(f.name)}">COPY LINE</button></div>` : ""));
  }

  /* ── protections the backend really supports ── */
  async function getModels(force) {
    if (!force && models && Date.now() - modelsAt < 60000) return models;
    try { models = await (await fetch("/api/models", { cache: "no-store" })).json(); modelsAt = Date.now(); } catch (e) { models = null; }
    return models;
  }
  async function openProtect() {
    drawer("PROTECTIONS", `<div class="s98-empty">reading the live AI route…</div>`);
    const m = await getModels(true), d = last || {}, per = d.perimeter || {};
    const local = (m && m.local || []).map(x => typeof x === "string" ? x : x.name).filter(Boolean);
    const onLocal = !!(m && m.force_local);
    const pick = m && (m.selected && local.includes(m.selected) ? m.selected : local[0]);
    let ai;
    if (!m) ai = `<div class="s98-msg bad">model list unavailable</div>`;
    else if (onLocal) ai = `<p><span class="pv-dot ok"></span>ON · prompts are answered by <b>${esc(m.selected)}</b> on this PC.</p><div class="s98-acts"><button type="button" class="cmd-btn" data-pv-ai="claude">ALLOW CLOUD AI (CLAUDE)</button></div>`;
    else if (pick) ai = `<p><span class="pv-dot warn"></span>OFF · prompts go to ${esc((d.ai || {}).where || m.active_brain)}.</p><div class="s98-acts"><button type="button" class="cmd-btn" data-pv-ai="${esc(pick)}">KEEP AI ON THIS PC (${esc(pick)})</button></div>`;
    else ai = `<p><span class="pv-dot warn"></span>OFF · no local model is installed (${m.local_available ? "endpoint up, no models" : "Ollama not reachable"}). Install one in AI CORE, then switch here.</p>`;
    const body = drawer("PROTECTIONS", `<div class="s98-h">KEEP AI PROMPTS ON THIS PC</div>${ai}<div class="s98-msg" id="pv-ai-msg">Uses the same model switch as AI CORE (commander, audited).</div>
      <div class="s98-h">REMOTE ACCESS</div><p><span class="pv-dot ${/disabled|password/.test(per.remote_access || "") ? "ok" : ""}"></span>${esc(per.remote_access || "unknown")}. Change it under ENTERPRISE COMMAND → access password.</p>
      <div class="s98-acts"><button type="button" class="cmd-btn" data-pv-jump="#ent-card">OPEN ENTERPRISE COMMAND</button></div>
      <div class="s98-h">PRIVATE FILES</div><p>${((d.at_rest || {}).files || []).filter(f => f.git_ignored).length} of ${((d.at_rest || {}).files || []).length} private files are git-ignored. Contents are never read or uploaded.</p>`);
    return body;
  }
  async function setAI(model, btn) {
    btn.disabled = true;
    const msg = $("pv-ai-msg");
    try {
      const r = await (await fetch("/api/models/select", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ model }) })).json();
      if (r.ok === false) { if (msg) { msg.textContent = r.error || "refused"; msg.className = "s98-msg bad"; } btn.disabled = false; return; }
      await load(); await openProtect();
      const m2 = $("pv-ai-msg"); if (m2) { m2.textContent = model === "claude" ? "switched to cloud AI" : (r.endpoint_ok === false ? "switched, but the local endpoint did not answer the probe" : "prompts now stay on this PC"); m2.className = "s98-msg " + (r.endpoint_ok === false ? "bad" : "ok"); }
    } catch (e) { if (msg) { msg.textContent = "failed: " + e.message; msg.className = "s98-msg bad"; } btn.disabled = false; }
  }

  /* ── score trend (Time Machine's privacy_score metric, 5-min samples) ── */
  async function loadTrend() {
    try {
      const t = await (await fetch(`/api/timeline?hours=${trendH}`, { cache: "no-store" })).json();
      trend = (t.series || {}).privacy_score || [];
    } catch (e) { trend = null; }
    $("pv-trend-l").textContent = `SCORE · ${trendH < 48 ? trendH + " H" : trendH / 24 + " D"}` + (trend && trend.length ? ` · low ${Math.min(...trend.map(p => p[1]))}` : trend ? " · collecting (5-min samples)" : " · unavailable");
    $("pv-trend-s").innerHTML = spark(trend);
  }
  function openTrend() {
    const pts = trend || [];
    const vs = pts.map(p => p[1]);
    const lo = vs.length ? Math.min(...vs) : null, hi = vs.length ? Math.max(...vs) : null;
    const lowAt = vs.length ? pts[vs.indexOf(lo)][0] : null;
    drawer("PRIVACY SCORE · HISTORY", `<div class="s98-tabs" role="group" aria-label="Trend range">${[24, 72, 168].map(h => `<button type="button" class="s98-tab${trendH === h ? " on" : ""}" data-pv-th="${h}">${h < 48 ? h + " H" : h / 24 + " D"}</button>`).join("")}</div>
      ${pts.length >= 2 ? spark(pts, "s98-chart") : `<div class="s98-empty">the Time Machine records the score every 5 minutes; ${many(pts.length, "sample")} so far</div>`}
      ${kv([["now", last ? last.score : "—"], ["lowest", lo != null ? `${lo} at ${esc(tstr(lowAt))}` : "—"], ["highest", hi], ["samples", pts.length]])}
      <div class="s98-note">Source: Time Machine metric privacy_score (/api/timeline), stored only on this PC.</div>`);
  }

  function render(d) {
    if (!d || d.ok === false) { $("pv-when").textContent = (d && d.error) || "unavailable"; return; }
    last = d;
    $("pv-when").textContent = d.sampled_at ? `sampled ${ago(d.sampled_at)}` : "first sample pending";
    $("pv-num").textContent = d.score;
    const ring = $("pv-ring"); ring.setAttribute("stroke-dasharray", `${d.score} ${100 - d.score}`);
    ring.classList.toggle("warn", d.score < 80); ring.classList.toggle("bad", d.score < 60);
    $("pv-factors").innerHTML = (d.factors || []).map((f, i) => `<li class="${f.delta < 0 ? "neg" : "ok"}"><button type="button" data-pv-f="${i}" title="Open this finding and its recommended fix">${f.delta ? f.delta : "✓"} · ${esc(f.why)} ▸</button></li>`).join("");
    const o = d.outbound || {};
    $("pv-live-n").textContent = `${o.live_count ?? 0} now · ${o.hosts_seen ?? 0} seen${o.unlabelled ? ` · ${o.unlabelled} unlabelled` : ""}`;
    mount.querySelectorAll("[data-pvf]").forEach(b => { const on = b.dataset.pvf === filter; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on ? "true" : "false"); });
    const led = o.ledger || [];
    const rows = filter === "live" ? (o.live && o.live.length ? o.live : led.slice(0, 12)) : filter === "unl" ? led.filter(h => h.scope === "internet" && !h.purpose)
      : filter === "lan" ? led.filter(h => h.scope === "lan") : filter === "mine" ? led.filter(h => /\(labelled by you\)$/.test(h.purpose || "")) : led;
    $("pv-out").innerHTML = rows.length ? rows.map(h => `<button type="button" class="pv-row ${h.purpose ? "" : "unl"}" data-pv-ip="${esc(h.ip)}" title="Open ${esc(h.ip)}">
        <b title="${esc(h.ip)}">${esc(h.name || h.ip)}</b>
        <span>${esc(h.purpose || (h.scope === "lan" ? "local network" : "UNLABELLED — judge it"))}</span>
        <small>:${esc((h.ports || []).join(", :"))} · ${ago(h.last_seen)}</small></button>`).join("")
      : `<div class="tf-empty">${filter === "live" ? "no outbound connections right now — nothing is leaving this machine" : filter === "unl" ? "every host seen has a known purpose" : "no hosts in this view"}</div>`;
    $("pv-out-foot").textContent = d.error ? `socket read: ${d.error}` : (filter === "live" && !(o.live && o.live.length) ? "showing the most recent hosts (none connected this minute)" : "click a host for its full ledger entry");
    const ai = d.ai || {};
    $("pv-ai").innerHTML = `<span class="pv-dot ${ai.local ? "ok" : ai.local === false ? "warn" : ""}"></span>${esc(ai.where || "—")}`;
    $("pv-keep").textContent = ai.local ? "LOCAL ✓" : "KEEP LOCAL ▸";
    $("pv-perim").innerHTML = `<span class="pv-dot ${/disabled|password/.test((d.perimeter || {}).remote_access || "") ? "ok" : ""}"></span>remote access ${esc((d.perimeter || {}).remote_access || "—")} · host console only trusted`;
    const r = d.at_rest || {};
    $("pv-files").innerHTML = (r.files || []).map(f => `<li><button type="button" data-pv-file="${esc(f.name)}"><span class="pv-dot ${f.git_ignored ? "ok" : f.git_ignored === false ? "bad" : ""}"></span>${esc(f.name)} <small>${kb(f.bytes)} · ${f.git_ignored ? "git-ignored" : f.git_ignored === false ? "NOT ignored" : "no repo"}</small></button></li>`).join("")
      + (r.update_dir_files ? `<li><button type="button" data-pv-file=".update/"><span class="pv-dot ${r.update_dir_ignored ? "ok" : ""}"></span>.update/ <small>${r.update_dir_files} private state files · ${r.update_dir_ignored ? "git-ignored" : "check"}</small></button></li>` : "");
    const dr = card.querySelector(":scope > .s98-drawer");               // keep an open host drawer current
    if (dr && !dr.hidden && /^HOST · /.test(dr.dataset.k || "") && !dr.contains(document.activeElement)) {
      const ip = dr.querySelector("[data-pv-label]")?.dataset.pvLabel; if (ip) openHost(ip);
    }
  }
  async function load() {
    try { render(await (await fetch("/api/privacy", { cache: "no-store" })).json()); } catch (e) { $("pv-when").textContent = "unavailable"; }
  }
  async function scan() {
    $("pv-scan").disabled = true;
    try {
      const r = await fetch("/api/privacy/scan", { method: "POST" }); const j = await r.json();
      if (!r.ok || j.ok === false) $("pv-when").textContent = j.error || "scan refused"; else render(j);
    } catch (e) { /* shown by next load */ }
    $("pv-scan").disabled = false;
  }
  $("pv-scan").addEventListener("click", scan);
  $("pv-protect").addEventListener("click", openProtect);
  $("pv-trend").addEventListener("click", openTrend);
  $("pv-ask").addEventListener("click", () => askDoom("@doom privacy report: who is BUCS talking to, and is anything leaving this machine that shouldn't?"));
  mount.addEventListener("click", e => {
    const t = e.target.closest("button"); if (!t || !mount.contains(t)) return;
    const ds = t.dataset;
    if (ds.pvf) { filter = ds.pvf; try { localStorage.setItem("pv.filter", filter); } catch (x) { /* private */ } render(last); return; }
    if (ds.pvF != null) return openFinding(+ds.pvF);
    if (ds.pvIp) return openHost(ds.pvIp);
    if (ds.pvFile) return openFile(ds.pvFile);
    if (ds.pvLabel) { const v = ($("pv-lab") || {}).value || ""; if (!v.trim()) { const m = $("pv-lab-msg"); if (m) { m.textContent = "type what the host is first"; m.className = "s98-msg bad"; } return; } return saveLabel(ds.pvLabel, v); }
    if (ds.pvUnlabel) return saveLabel(ds.pvUnlabel, "");
    if (ds.pvCopy) return copy(ds.pvCopy, t);
    if (ds.pvAsk) return askDoom(ds.pvAsk);
    if (ds.pvAi) return setAI(ds.pvAi, t);
    if (ds.pvTh) { trendH = +ds.pvTh; loadTrend().then(openTrend); return; }
    if (ds.pvJump) { closeDrawer(); if (window.bucsJump) window.bucsJump(ds.pvJump); else document.querySelector(ds.pvJump)?.scrollIntoView({ behavior: "smooth", block: "center" }); return; }
    if (ds.pvAct === "scan") return scan();
    if (ds.pvAct === "protect") return openProtect();
    if (ds.pvAct === "guard") return drawer("SELF-DEVELOPMENT GUARD", `<p>Every change the agents write for themselves: <b>sandbox + tests</b> → <b>DOOM scans the exact bytes</b> (blocks secrets, shell, eval, TLS-off, private files) → <b>BOB signs</b> → <b>you approve</b>. Nothing deploys without you.</p><div class="s98-acts"><button type="button" class="cmd-btn" data-pv-jump="#sentinel-mount">DOOM SENTINEL</button></div>`);
  });
  mount.addEventListener("keydown", e => { if (e.key === "Enter" && e.target.id === "pv-lab") { e.preventDefault(); mount.querySelector("[data-pv-label]")?.click(); } });
  window.addEventListener("bucs-msg", e => { const m = e.detail || {}; if (m.type === "models-updated") { modelsAt = 0; if (vis) load(); } });
  let vis = true;
  if ("IntersectionObserver" in window) new IntersectionObserver(es => { vis = es[0].isIntersecting; if (vis) { load(); loadTrend(); } }).observe(mount);
  setInterval(() => { if (vis && !document.hidden) load(); }, 15000);
  setInterval(() => { if (vis && !document.hidden) loadTrend(); }, 300000);
  load(); loadTrend();
})();
