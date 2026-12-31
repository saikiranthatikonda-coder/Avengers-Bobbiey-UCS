/* v10.3 · MODEL LIBRARY (offlineai.py): free AI models for this PC. GET, USE, LOAD, UNLOAD, SPEED TEST and REMOVE do what they say through Ollama;
   other local AI programs that are running (LM Studio, Jan, llama.cpp …) are found and connected. Speeds are measured here, never quoted. */
(() => {
  "use strict";
  const mount = document.getElementById("models-mount");
  if (!mount) return;
  const $ = id => mount.querySelector("#" + id);
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const KINDS = [["all", "ALL"], ["mine", "ON THIS PC"], ["fast", "FASTEST"], ["smart", "SMARTER"], ["code", "CODE"], ["reason", "THINKS"], ["vision", "SEES"], ["memory", "MEMORY"], ["cloud", "☁ FREE IN THE CLOUD"]];
  let d = null, kind = "all", busy = {}, sure = "", engines = [];
  mount.innerHTML = `
  <div class="bs-card ft-card mh-card">
    <div class="ft-head"><div class="ft-head-txt"><div class="ft-kicker">LOCAL INTELLIGENCE · FREE · NO INTERNET NEEDED</div>
      <div class="bs-title">MODEL LIBRARY</div>
      <div class="bs-sub" id="mh-sub">looking at this PC…</div></div>
      <div class="ft-actions"><button class="cmd-btn" type="button" data-mh="refresh" title="Look again">↻ REFRESH</button></div></div>
    <div class="mh-top"><div class="mh-gauge" id="mh-gauge"></div><div class="mh-eng" id="mh-eng"></div></div>
    <div class="mh-kinds" role="group" aria-label="Kind of model">${KINDS.map(([k, n]) => `<button type="button" class="hd-chip" data-kind="${k}" aria-pressed="${k === "all"}">${n}</button>`).join("")}</div>
    <div class="mh-cloud" id="mh-cloud" hidden></div>
    <div class="mh-grid" id="mh-grid"></div>
    <form class="sw-form mh-own" id="mh-own"><input id="mh-name" maxlength="80" placeholder="Any other model from ollama.com, by its name… e.g. olmo-3:7b" autocomplete="off" aria-label="Name of a model" /><button class="cmd-btn" type="submit">⬇ GET IT</button></form>
  </div>`;
  const tag = n => (String(n).includes(":") ? String(n) : n + ":latest");
  const has = n => (d.models || []).some(m => tag(m.name) === tag(n)), on = n => (d.loaded || []).some(m => tag(m) === tag(n));
  const using = n => d.active_brain === "ollama" && tag(d.selected) === tag(n);

  function card(m) {
    const p = (d.pulls || {})[m.name], here = has(m.name), pulls = p && p.status === "downloading", sp = (d.speeds || {})[m.name];
    const fit = d.ram_gb >= m.min_ram_gb ? (d.free_gb == null || here && on(m.name) || d.free_gb > m.size_gb + .5 ? ["ok", "FITS NOW"] : ["mid", "CLOSE SOMETHING FIRST"]) : ["no", `NEEDS ${m.min_ram_gb} GB`];
    const b = (a, t, c = "") => `<button type="button" class="hd-chip ${c}" data-do="${a}" data-m="${esc(m.name)}" ${busy[m.name] ? "disabled" : ""}>${busy[m.name] === a ? "WORKING…" : t}</button>`;
    return `<article class="mh-m ${here ? "here" : ""} ${using(m.name) ? "use" : ""}"><header><b>${esc(m.name)}</b><span>${m.size_gb ? m.size_gb.toFixed(1) + " GB" : ""}</span></header>
      <p>${esc(m.good_for || "installed by you")}</p><small>${esc([m.maker, m.licence].filter(Boolean).join(" · "))}</small>
      <div class="mh-fit ${fit[0]}">${using(m.name) ? "● ANSWERS NOW" : on(m.name) ? "● READY IN MEMORY" : here ? "ON THIS PC" : fit[1]}${sp ? `<i>first word ${sp.first_ms} ms · ${sp.per_s}/s</i>` : ""}</div>
      ${pulls ? `<div class="mh-bar"><i style="width:${p.pct || 0}%"></i></div><small>${p.pct || 0}% · ${esc(p.phase || "starting")}</small>` : p && p.status === "error" ? `<small class="mh-bad">${esc(p.error)}</small>` : ""}
      <footer>${here ? `${using(m.name) || m.kind === "memory" ? "" : b("use", "◆ USE", "go")}${m.kind === "memory" ? "" : on(m.name) ? b("unload", "UNLOAD") : b("load", "⚡ LOAD")}${m.kind === "memory" ? "" : b("speed", "SPEED TEST")}${b("remove", sure === m.name ? "SURE? REMOVE" : "✕", sure === m.name ? "bad" : "")}` : pulls ? "" : fit[0] === "no" ? "" : b("pull", `⬇ GET ${m.size_gb.toFixed(1)} GB`, "go")}</footer></article>`;
  }
  function draw() {
    if (!d) return;
    const known = d.catalog || [], own = (d.models || []).filter(m => !known.some(k => tag(k.name) === tag(m.name))).map(m => ({ ...m, kind: "mine", min_ram_gb: 0 }));
    const rows = [...own, ...known].filter(m => kind === "all" || (kind === "mine" ? has(m.name) : m.kind === kind)).sort((a, b) => has(b.name) - has(a.name) || a.size_gb - b.size_gb);
    $("mh-sub").textContent = !d.installed ? "Ollama runs these models. It is free. Install it, come back here, and choose a model: BUCS notices it by itself." : !d.running ? "Ollama is installed and not running." : `${(d.models || []).length} on this PC · ${(d.loaded || []).length} ready in memory · ${known.length} to choose from`;
    const used = Math.max(0, d.ram_gb - (d.free_gb || 0));
    $("mh-gauge").innerHTML = `<span>MEMORY</span><div class="mh-bar"><i style="width:${(used / d.ram_gb * 100).toFixed(0)}%"></i></div><b>${d.free_gb == null ? "—" : d.free_gb.toFixed(1)} GB FREE</b>${d.installed && !d.running ? `<button type="button" class="hd-chip go" data-mh="start">⏻ START OLLAMA</button>` : ""}${!d.installed ? `<a class="hd-chip go" href="${esc(d.download_page)}" target="_blank" rel="noopener">GET OLLAMA</a>` : ""}`;
    $("mh-eng").innerHTML = engines.length ? engines.map(e => `<button type="button" class="hd-chip go" data-eng="${esc(e.id)}" title="${esc(e.models.join(", "))}">${d.active_brain === e.id ? "● " : "◆ CONNECT "}${esc(e.name)} · ${esc(e.models[0])}</button>`).join("") : `<span>LM Studio, Jan, llama.cpp, GPT4All, KoboldCpp and vLLM appear here while they run.</span>`;
    $("mh-grid").innerHTML = rows.map(card).join("") || `<p class="hd-dim">Nothing of this kind on this PC yet.</p>`;
  }
  // today's free cloud models, from OpenRouter's own list: with the operator's own key, and with what that means said first
  let cl = null;
  async function cloud() {
    const box = $("mh-cloud"), on = kind === "cloud"; box.hidden = !on; $("mh-grid").hidden = $("mh-own").hidden = on; if (!on) return;
    if (!cl) box.textContent = "reading today's list…";
    try { const r = await fetch("/api/offline-ai/cloud"); if (r.ok) cl = await r.json(); } catch (e) {}
    if (kind !== "cloud") return;
    if (!cl || !cl.models.length) { box.innerHTML = `<p class="hd-dim">OpenRouter does not answer right now. The models on this PC need no internet.</p>`; return; }
    box.innerHTML = `<p>These ${cl.models.length} cost nothing today. They run on their maker's computers, so <b>what you ask leaves this PC</b>, and free use has a daily limit${cl.left ? `: <b>${cl.left.remaining} of ${cl.left.limit} questions left today</b>, for all free models together` : ""}. BUCS spends them only on what you ask, not on its own work.${cl.key ? "" : ` You need your own free key: <a href="https://openrouter.ai/keys" target="_blank" rel="noopener">openrouter.ai/keys</a>`}</p>${cl.note ? `<p class="llm-why">${esc(cl.note)}</p>` : ""}
      <div class="mh-grid">${cl.models.map(m => `<article class="mh-m ${cl.using === m.id ? "use" : ""}"><header><b>${esc(m.name)}</b><span>${m.context ? Math.round(m.context / 1000) + "K" : ""}</span></header><small>${esc(m.maker)}${m.sees ? " · sees pictures" : ""}</small><footer>${cl.using === m.id ? `<span class="mh-fit">${cl.note ? "○ CHOSEN, RESTS NOW" : "● ANSWERS NOW"}</span>` : `<button type="button" class="hd-chip go" data-cloud="${esc(m.id)}">◆ USE</button>`}</footer></article>`).join("")}</div><small>Source: openrouter.ai, read ${new Date(cl.as_of * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</small>`;
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden && d && !(d.installed && d.running)) load(); });     // back from installing it
  async function load() {
    try { const r = await fetch("/api/offline-ai"); const x = await r.json(); if (r.ok) d = x; const e = await (await fetch("/api/offline-ai/engines")).json(); engines = e.engines || []; } catch (e) { $("mh-sub").textContent = "BUCS does not answer right now."; return; }
    draw();
  }
  async function act(m, a) {
    if (a === "remove" && sure !== m) { sure = m; draw(); setTimeout(() => { if (sure === m) { sure = ""; draw(); } }, 5000); return; }
    sure = ""; busy[m] = a; draw();
    const r = a === "pull" ? await bucsOrder("/api/offline-ai/pull", { model: m }) : a === "use" ? await bucsOrder("/api/models/select", { model: m }) : await bucsOrder("/api/offline-ai/model", { model: m, do: a });
    delete busy[m];
    if (!r.ok) orderNote(m, r.error || "that did not work");
    await load();
  }
  mount.addEventListener("click", async e => {
    const t = e.target.closest("button"); if (!t) return;
    if (t.dataset.kind) { kind = t.dataset.kind; mount.querySelectorAll("[data-kind]").forEach(b => b.setAttribute("aria-pressed", String(b === t))); draw(); cloud(); }
    else if (t.dataset.cloud) { t.disabled = true; const r = await bucsOrder("/api/offline-ai/connect", { id: "openrouter", model: t.dataset.cloud }); if (!r.ok) { orderNote("NOT CONNECTED", r.error || ""); const p = r.need_key && document.getElementById("lai-card"); if (p) goSee(p); } cloud(); }
    else if (t.dataset.do) act(t.dataset.m, t.dataset.do);
    else if (t.dataset.mh === "refresh") load();
    else if (t.dataset.mh === "start") { t.disabled = true; t.textContent = "STARTING…"; const r = await bucsOrder("/api/offline-ai/start"); if (!r.ok) orderNote("OLLAMA", r.error || "did not start"); load(); }
    else if (t.dataset.eng) { const r = await bucsOrder("/api/offline-ai/connect", { id: t.dataset.eng }); if (!r.ok) orderNote("CONNECT", r.error || "did not answer"); load(); }
  });
  $("mh-own").addEventListener("submit", e => { e.preventDefault(); const n = $("mh-name").value.trim(); if (n) act(n, "pull"); });
  addEventListener("bucs-msg", e => {
    const m = e.detail || {};
    if (m.type === "offline-ai" && m.status === "pull" && d) { (d.pulls = d.pulls || {})[m.model] = { status: "downloading", pct: m.pct, phase: m.phase }; draw(); }
    else if (m.type === "offline-ai" || m.type === "models-updated") load();
  });
  addEventListener("bucs-reboot", load);
  new IntersectionObserver((es, o) => { if (es.some(x => x.isIntersecting)) { o.disconnect(); load(); } }, { rootMargin: "500px" }).observe(mount);
})();
