/* CONNECTIONS HUB · v9.1 — sign in once per account; BUCS keeps the agenda, the social feed and every
   agent up to date. Data: GET /api/connectors (connectors.py), refreshed every 20 s while visible and
   instantly on "agenda-change". Read-only access everywhere; tokens never reach this page. */
(function () {
  "use strict";
  const mount = document.getElementById("connections-mount");
  if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safe = u => (typeof u === "string" && /^https:\/\/[^\s"'<>]+$/.test(u) ? u : null);
  const ago = t => { if (!t) return "never"; let s = Date.now() / 1000 - t; if (s < -90) { s = -s; return s < 5400 ? `in ${Math.round(s / 60)} min` : s < 172800 ? `in ${(s / 3600).toFixed(1)} h` : `in ${Math.round(s / 86400)} d`; } s = Math.max(0, s); return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 172800 ? `${(s / 3600).toFixed(1)} h ago` : `${Math.round(s / 86400)} d ago`; };
  const ICON = { google: "G", microsoft: "⊞", github: "⌥", bluesky: "🦋", mastodon: "🐘", ics: "📅" };
  const KIND = { new: "NEW", moved: "MOVED", cancelled: "CANCELLED", mail: "MAIL" };
  mount.innerHTML = `
  <div class="bs-card ft-card cx-card" id="cx-card">
    <div class="ft-head">
      <div class="ft-head-txt">
        <div class="ft-kicker">SIGN IN ONCE · SYNCED EVERY 5 MIN · READ-ONLY · AGENTS KEPT IN THE LOOP</div>
        <div class="bs-title">CONNECTIONS HUB</div>
        <div class="bs-sub" id="cx-sub">loading…</div>
      </div>
      <div class="ft-actions"><button class="cmd-btn" id="cx-ask" type="button" title="Ask the team what changed">WHAT CHANGED?</button></div>
    </div>
    <div class="lk" id="lk"></div>
    <div class="pv-h cx-in-h">ACCOUNTS WITH A SIGN-IN</div>
    <div class="cx-grid">
      <div class="cx-list" id="cx-list"></div>
      <div class="cx-side">
        <div class="pv-h">AGENDA CHANGES · TOLD TO EVERY AGENT</div>
        <div class="cx-changes" id="cx-changes"><div class="tf-empty">no changes since start-up</div></div>
        <div class="pv-h">SOCIAL &amp; NOTIFICATIONS <span class="pv-badge" id="cx-unread">0</span></div>
        <div class="cx-feed" id="cx-feed"><div class="tf-empty">connect GitHub, Bluesky or Mastodon to see notifications here</div></div>
        <div class="pv-h">NOT POSSIBLE YET (HONESTLY)</div>
        <ul class="cx-na" id="cx-na"></ul>
      </div>
    </div>
    <div class="cx-modal" id="cx-modal" hidden tabindex="-1" role="dialog" aria-label="Connect an account"></div>
  </div>`;
  const $ = id => document.getElementById(id);
  let data = null;

  function row(c) {
    const st = c.pending ? "pending" : c.connected ? (c.error ? "warn" : "ok") : "off";
    const counts = Object.entries(c.counts || {}).filter(([, v]) => v != null).map(([k, v]) => `${v} ${k}`).join(" · ");
    let action;
    if (c.connected) action = `<button type="button" class="cmd-btn" data-cx-sync="${c.key}">SYNC NOW</button>` + (c.key === "ics" ? `<button type="button" class="cmd-btn" data-cx-open="ics">+ ADD</button>` : "") +
      `<button type="button" class="cmd-btn cx-off" data-cx-off="${c.key}">DISCONNECT</button>`;
    else action = `<button type="button" class="cmd-btn cx-on" data-cx-open="${c.key}">${c.key === "ics" ? "ADD A CALENDAR LINK" : "SIGN IN"}</button>`;
    const pend = c.pending && c.pending.user_code ? `<div class="cx-code">Open <a href="${esc(safe(c.pending.verification_uri) || "#")}" target="_blank" rel="noopener">${esc(c.pending.verification_uri)}</a> and enter <b>${esc(c.pending.user_code)}</b> · waiting for your approval…</div>`
      : c.pending && c.pending.instance ? `<div class="cx-code">Finish the approval in the ${esc(c.pending.instance)} tab…</div>` : "";
    const cals = c.key === "ics" && c.calendars && c.calendars.length ? `<div class="cx-cals">${c.calendars.map((k, i) => `<span>${esc(k.name)} <small>${esc(k.host)}</small> <button type="button" data-cx-rmcal="${i}" title="Remove this calendar" aria-label="Remove ${esc(k.name)}">✕</button></span>`).join("")}</div>` : "";
    return `<div class="cx-row ${st}">
      <div class="cx-ic" aria-hidden="true">${ICON[c.key] || "◆"}</div>
      <div class="cx-body">
        <div class="cx-name"><b>${esc(c.name)}</b>${c.account ? ` <span class="cx-acct">${esc(c.account)}</span>` : ""}<span class="cx-dot ${st}"></span></div>
        <div class="cx-reads">${esc(c.reads)}</div>
        <div class="cx-meta">${c.connected ? `synced ${ago(c.last_sync)}${counts ? " · " + esc(counts) : ""}` : c.needs_client_id ? "needs the BUCS app ID once (owner setup)" : c.needs_setup ? "needs Google's app file once" : "not connected"}${c.error ? ` · <span class="bad">${esc(c.error)}</span>` : ""}</div>
        ${pend}${cals}
      </div>
      <div class="cx-act">${action}</div>
    </div>`;
  }
  function render(d) {
    data = d;
    const on = d.connectors.filter(c => c.connected).length;
    $("cx-sub").textContent = `${on} of ${d.connectors.length} accounts and ${many(lk ? lk.links.length : 0, "app")} connected · ${d.privacy}`;
    $("cx-list").innerHTML = d.connectors.map(row).join("");
    $("cx-changes").innerHTML = d.changes.length ? d.changes.map(c => `<div class="cx-ch ${esc(c.kind)}"><em>${esc(KIND[c.kind] || c.kind)}</em><span>${esc(c.text)}</span><small>${esc(c.source)} · ${ago(c.ts)}</small></div>`).join("")
      : `<div class="tf-empty">no changes since start-up · new, moved and cancelled meetings and new mail appear here and every agent is told</div>`;
    $("cx-unread").textContent = `${d.feed_unread} unread`;
    $("cx-feed").innerHTML = d.feed.length ? d.feed.slice(0, 14).map(n => `<a class="cx-n ${n.unread ? "unread" : ""}" ${safe(n.url) ? `href="${esc(n.url)}" target="_blank" rel="noopener noreferrer"` : ""}>
        <em>${esc(n.source)}</em><b>${esc(n.who || "")}</b> <span>${esc(n.kind || "")}</span>${n.title ? `<div>${esc(n.title)}</div>` : ""}<small>${ago(n.ts)}</small></a>`).join("")
      : `<div class="tf-empty">connect GitHub, Bluesky or Mastodon to see notifications here</div>`;
    $("cx-na").innerHTML = d.unavailable.map(u => `<li><b>${esc(u.name)}</b> ${esc(u.why)}</li>`).join("");
  }
  async function load() {
    try { const r = await fetch("/api/connectors", { cache: "no-store" }); render(await r.json()); } catch (e) { $("cx-sub").textContent = "unavailable"; }
  }
  async function post(path, body) {
    const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
    let j = {}; try { j = await r.json(); } catch (e) { /* empty */ }
    if (!r.ok && !j.error) j.error = "HTTP " + r.status;
    return j;
  }

  // ── sign-in dialogs ──
  const modal = $("cx-modal");
  function open(key) {
    const c = data && data.connectors.find(x => x.key === key); if (!c) return;
    let form = "";
    if (key === "google") form = c.needs_setup
      ? `<p>Google needs its app file <b>once</b> on this PC (a Desktop OAuth client from console.cloud.google.com, with the Calendar, Gmail and Tasks APIs enabled). Choose the downloaded JSON file:</p>
         <input type="file" id="cx-gfile" accept=".json,application/json"><div class="cx-row-btns"><button class="cmd-btn cx-on" data-cx-go="google-file">UPLOAD &amp; SIGN IN</button></div>`
      : `<p>A Google window opens. Approve <b>read-only</b> access to Calendar, Gmail and Tasks once; BUCS stays signed in.</p><div class="cx-row-btns"><button class="cmd-btn cx-on" data-cx-go="google">SIGN IN WITH GOOGLE</button></div>`;
    else if (key === "microsoft" || key === "github") form = c.needs_client_id
      ? `<p>${key === "microsoft" ? "Microsoft" : "GitHub"} sign-in needs the BUCS <b>public app ID</b> once. It identifies the app and is not a password. The owner creates it once (see <code>connectors_public.json</code>) and pastes it here:</p>
         <input type="text" id="cx-cid" placeholder="${key === "microsoft" ? "Application (client) ID, e.g. 1a2b3c4d-…" : "Client ID, e.g. Ov23li…"}" autocomplete="off"><div class="cx-row-btns"><button class="cmd-btn cx-on" data-cx-go="${key}-cid">SAVE &amp; SIGN IN</button></div>`
      : `<p>BUCS shows a short code. Open ${key === "microsoft" ? "microsoft.com/devicelogin" : "github.com/login/device"}, enter it and approve <b>read-only</b> access once. No password is typed into BUCS.</p><div class="cx-row-btns"><button class="cmd-btn cx-on" data-cx-go="${key}">GET MY CODE</button></div>`;
    else if (key === "bluesky") form = `<p>Use an <b>app password</b>, never your main password: Bluesky → Settings → Privacy and security → App passwords → Add. BUCS keeps only the session tokens, not the password.</p>
         <input type="text" id="cx-bh" placeholder="handle, e.g. you.bsky.social" autocomplete="username"><input type="password" id="cx-bp" placeholder="app password xxxx-xxxx-xxxx-xxxx" autocomplete="off">
         <div class="cx-row-btns"><button class="cmd-btn cx-on" data-cx-go="bluesky">CONNECT</button></div>`;
    else if (key === "mastodon") form = `<p>Enter your server. A tab opens there; approve once and it returns to this dashboard.</p>
         <input type="text" id="cx-mi" placeholder="mastodon.social" autocomplete="off"><div class="cx-row-btns"><button class="cmd-btn cx-on" data-cx-go="mastodon">CONTINUE</button></div>`;
    else if (key === "ics") form = `<p>Paste a calendar's <b>private or public ICS link</b> (it ends in <code>.ics</code> or starts with <code>webcal://</code>). Works for iCloud (Share Calendar → Public), Outlook.com (Settings → Shared calendars → Publish), Zoho, Proton, and school or work calendars.</p>
         <input type="text" id="cx-in" placeholder="name, e.g. Family" maxlength="40" autocomplete="off"><input type="url" id="cx-iu" placeholder="https://… or webcal://…" autocomplete="off">
         <div class="cx-row-btns"><button class="cmd-btn cx-on" data-cx-go="ics">ADD CALENDAR</button></div>`;
    modal.innerHTML = `<div class="cx-dlg"><div class="cx-dlg-h"><b>${esc(c.name)}</b><button type="button" data-cx-close aria-label="Close">✕</button></div>
      <div class="cx-reads">${esc(c.reads)} · read-only</div>${form}<div class="cx-msg" id="cx-msg"></div></div>`;
    modal.hidden = false;
    const f = modal.querySelector("input"); if (f) f.focus();
  }
  const msg = (t, bad) => { const m = $("cx-msg"); if (m) { m.textContent = t; m.classList.toggle("bad", !!bad); } };
  async function go(what, btn) {
    btn.disabled = true;
    try {
      let r;
      if (what === "google") { msg("A Google sign-in window is opening…"); r = await post("/api/connectors/google/connect"); }
      else if (what === "google-file") {
        const f = $("cx-gfile").files[0]; if (!f) { msg("choose the JSON file first", true); return; }
        const up = await post("/api/google/credentials", { content: await f.text() });
        if (!up.ok) { msg(up.error || "that file was not accepted", true); return; }
        msg("App file saved. A Google sign-in window is opening…"); r = await post("/api/connectors/google/connect");
      } else if (what === "microsoft-cid" || what === "github-cid") {
        const k = what.split("-")[0];
        const s = await post(`/api/connectors/${k}/client`, { client_id: $("cx-cid").value });
        if (!s.ok) { msg(s.error, true); return; }
        await load(); open(k); return;
      } else if (what === "microsoft" || what === "github") {
        r = await post(`/api/connectors/${what}/connect`);
        if (r.ok) { msg(r.message); if (safe(r.verification_uri)) window.open(r.verification_uri, "_blank", "noopener"); await load(); return; }
      } else if (what === "bluesky") r = await post("/api/connectors/bluesky/connect", { handle: $("cx-bh").value, app_password: $("cx-bp").value });
      else if (what === "mastodon") {
        r = await post("/api/connectors/mastodon/connect", { instance: $("cx-mi").value });
        if (r.ok && safe(r.authorize_url)) { window.open(r.authorize_url, "_blank", "noopener"); msg("Approve BUCS in the tab that opened; this panel updates when you're back."); await load(); return; }
      } else if (what === "ics") r = await post("/api/connectors/ics/connect", { name: $("cx-in").value, url: $("cx-iu").value });
      if (r && r.ok) { modal.hidden = true; await load(); }
      else msg((r && r.error) || "failed", true);
    } catch (e) { msg(e.message, true); }
    finally { btn.disabled = false; }
  }
  mount.addEventListener("click", async e => {
    const t = e.target;
    const op = t.closest("[data-cx-open]"); if (op) { open(op.dataset.cxOpen); return; }
    if (await apps(t)) return;
    if (t.closest("[data-cx-close]")) { modal.hidden = true; return; }
    const g = t.closest("[data-cx-go]"); if (g) { go(g.dataset.cxGo, g); return; }
    const sy = t.closest("[data-cx-sync]"); if (sy) { sy.disabled = true; await post(`/api/connectors/${sy.dataset.cxSync}/sync`); await load(); return; }
    const off = t.closest("[data-cx-off]");
    if (off) {
      const c = data.connectors.find(x => x.key === off.dataset.cxOff);
      if (!confirm(`Disconnect ${c ? c.name : off.dataset.cxOff}?\n\nBUCS deletes its sign-in tokens on this PC and removes that account's events, mail and notifications from the dashboard. Nothing is deleted from the account itself.`)) return;
      await post(`/api/connectors/${off.dataset.cxOff}/disconnect`); await load(); return;
    }
    const rc = t.closest("[data-cx-rmcal]");
    if (rc) { if (!confirm("Remove this calendar link?")) return; await post("/api/connectors/ics/disconnect", { index: +rc.dataset.cxRmcal }); await load(); }
  });
  modal.addEventListener("keydown", e => { if (e.key === "Escape") { e.preventDefault(); modal.hidden = true; } });
  $("cx-ask").addEventListener("click", () => {
    const inp = document.getElementById("ask-input"); if (!inp) return;
    inp.value = "What changed in my agenda and connected accounts since my last briefing?";
    inp.dispatchEvent(new Event("input", { bubbles: true }));
    document.getElementById("ask-form")?.scrollIntoView({ behavior: "smooth", block: "center" }); inp.focus();
  });
  // ── v10.4: apps and services (links.py) ──
  const LIKED = "whatsapp telegram slack discord teams signal todoist notion trello jira gitlab airtable n8n zapier jellyfin steam obsidian mcp".split(" ");
  let lk = null, group = "*", find = "";
  const host = $("lk");
  function services() {
    if (!lk) { host.innerHTML = ""; return; }
    const have = new Set(lk.links.map(l => l.key)), q = find.trim().toLowerCase(), show = q ? lk.services.filter(s => `${s.name} ${s.reads} ${s.group}`.toLowerCase().includes(q)) : group === "*" ? LIKED.map(k => lk.services.find(s => s.key === k)).filter(Boolean) : lk.services.filter(s => !group || s.group === group);
    const live = lk.links.map(l => `<div class="lo-row ${l.error ? "warn" : "good"}"><span class="wt-dot"></span><div class="lo-body"><b>${esc(l.name)}</b><span>${esc(l.account || "")}</span>${l.code && !l.paired ? `<span>Send <span class="lk-code">${esc(l.code)}</span> to your bot in Telegram to pair it.</span>` : ""}
        <div class="lk-facts">${Object.entries(l.facts).map(([k, v]) => `<span>${esc(k)}: ${esc(v)}</span>`).join("")}</div><small>${l.error ? esc(l.error) : l.can_read ? "read " + ago(l.last_sync) : "ready to send"}</small></div>
      <div class="wt-acts">${l.can_send ? `<button type="button" class="lo-b" data-lk="alerts" data-id="${esc(l.id)}" aria-pressed="${l.alerts}" title="Send what the WATCHTOWER finds here">ALERTS</button>` : ""}<button type="button" class="lo-b" data-lk="${l.can_send ? "test" : "sync"}" data-id="${esc(l.id)}">${l.can_send ? "SEND A TEST" : "READ NOW"}</button><button type="button" class="lo-b" data-lk="disconnect" data-id="${esc(l.id)}">DISCONNECT</button></div></div>`).join("");
    if (!$("lk-find")) {
      host.innerHTML = `<div class="lk-top"><div class="pv-h">APPS &amp; SERVICES · ${lk.services.length} TO CHOOSE FROM</div><input id="lk-find" type="search" placeholder="Find an app: Slack, chess, printer …" aria-label="Find an app" autocomplete="off" spellcheck="false"></div><div id="lk-body"></div>`;
      $("lk-find").addEventListener("input", e => { find = e.target.value; services(); });
    }
    const n = g => g === "*" ? "" : ` <small>${g ? lk.services.filter(s => s.group === g).length : lk.services.length}</small>`;
    $("lk-body").innerHTML = `${live ? `<div class="lk-live">${live}</div>` : ""}
      <div class="lk-tabs" role="group" aria-label="Kind of service">${["*", ...lk.groups, ""].map(g => `<button type="button" class="lo-chip" data-lk-group="${esc(g)}" aria-pressed="${!q && g === group}">${esc(g === "*" ? "POPULAR" : g || "ALL")}${n(g)}</button>`).join("")}</div>
      ${show.length ? "" : `<div class="tf-empty">No app of that name. ANY WEBHOOK, MCP SERVER and ANY FEED reach many more.</div>`}<div class="lk-grid">${show.map(s => `<button type="button" class="lk-svc ${have.has(s.key) ? "on" : ""}" data-lk-open="${esc(s.key)}"><b>${esc(s.name)}</b><span>${esc(s.reads)}</span></button>`).join("")}</div>`;
  }
  async function loadApps() { try { const r = await fetch("/api/links", { cache: "no-store" }); if (r.ok) { lk = await r.json(); services(); if (data) render(data); } } catch (e) { /* an older server */ } }
  function openApp(key) {
    const s = lk.services.find(x => x.key === key); if (!s) return;
    modal.innerHTML = `<div class="cx-dlg"><div class="cx-dlg-h"><b>${esc(s.name)}</b><button type="button" data-cx-close aria-label="Close">✕</button></div><div class="cx-reads">${esc(s.reads)}</div><p>${esc(s.where)}</p>
      <form class="lk-form" data-lk-form="${esc(s.key)}">${s.fields.map(f => `<label>${esc(f.label)}<input type="${f.secret ? "password" : "text"}" name="${esc(f.id)}" placeholder="${esc(f.hint)}" autocomplete="off" spellcheck="false"></label>`).join("")}<div class="cx-row-btns"><button class="cmd-btn cx-on" type="submit">CONNECT</button></div></form>
      <div class="cx-msg" id="cx-msg">BUCS asks the service first. The key stays on this PC and is never shown again.</div></div>`;
    modal.hidden = false; const f = modal.querySelector("input"); if (f) f.focus();
  }
  modal.addEventListener("submit", async e => {
    const f = e.target.closest("[data-lk-form]"); if (!f) return; e.preventDefault();
    const b = f.querySelector("button"), s = lk.services.find(x => x.key === f.dataset.lkForm); b.disabled = true; msg(`Asking ${s.name}…`);
    const r = await post(`/api/links/${s.key}/connect`, Object.fromEntries(new FormData(f))); b.disabled = false;
    if (!r.ok) return msg(r.error, true);
    if (r.code) msg(`Connected to ${r.account}. Now open your bot in Telegram and send it ${r.code}. Only that chat is answered.`); else modal.hidden = true;
    loadApps(); load();
  });
  async function apps(t) {
    const g = t.closest("[data-lk-group]"); if (g) { group = g.dataset.lkGroup; find = ""; $("lk-find").value = ""; services(); return true; }
    const o = t.closest("[data-lk-open]"); if (o) { openApp(o.dataset.lkOpen); return true; }
    const b = t.closest("[data-lk]"); if (!b) return false;
    const l = lk.links.find(x => x.id === b.dataset.id), k = b.dataset.lk; if (!l) return true;
    if (k === "disconnect" && !confirm(`Disconnect ${l.name}? BUCS deletes its key on this PC. Nothing is deleted in ${l.name} itself.`)) return true;
    b.disabled = true; const r = await post(`/api/links/${l.id}/${k}`);
    logOrder("connections", r, { test: `test sent to ${esc(l.name)}`, sync: `${esc(l.name)} read`, alerts: `${esc(l.name)}: alerts ${r.alerts ? "on" : "off"}`, disconnect: `${esc(l.name)} disconnected` }[k], esc(l.name));      // eslint-disable-line no-undef
    await loadApps(); return true;
  }
  setInterval(() => { if (vis && lk && lk.links.length && !document.hidden && modal.hidden) loadApps(); }, 30000);
  loadApps();
  window.addEventListener("bucs:agenda-change", () => load());
  window.addEventListener("focus", () => load());            // back from a provider's sign-in tab
  let vis = true;
  if ("IntersectionObserver" in window) new IntersectionObserver(es => { vis = es[0].isIntersecting; if (vis) load(); }).observe(mount);
  setInterval(() => { if ((vis || (data && data.connectors.some(c => c.pending))) && !document.hidden) load(); }, 20000);
  setInterval(() => { if (data && data.connectors.some(c => c.pending) && !document.hidden) load(); }, 4000);
  load();
  window.ConnectionsHub = { reload: load, open };
})();
