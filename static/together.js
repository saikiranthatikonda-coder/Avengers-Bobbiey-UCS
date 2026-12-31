/* v10.8 · ALL DEVICES and SHARED TASKS (together.py, tray.py): every machine once around SIDEKICK, one question to all of them, things that go from one to the other, and one list of what they do.
   Every figure comes from /api/together/*; what a device did not tell is a dash. */
(() => {
  "use strict";
  const devs = document.getElementById("together-mount"), work = document.getElementById("shared-mount");
  if (!devs || !work) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const ICON = { pc: "M4 5h16v10H4zM9 19h6M12 15v4", computer: "M5 6h14v9H5zM3 18h18", phone: "M8 3h8v18H8zM11 18h2", camera: "M3 8h12v9H3zM15 11l6-3v9l-6-3z", smart: "M12 3a6 6 0 0 1 4 10v3H8v-3a6 6 0 0 1 4-10zM9 20h6" };
  const icon = k => `<svg class="tg-i" viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON[k] || ICON.smart}"/></svg>`;
  const STATE = { on: "ON", away: "AWAY", off: "OFF", unknown: "NOT CHECKED" }, KIND = { pc: "THIS PC", computer: "COMPUTER", phone: "PHONE", camera: "CAMERA", smart: "SMART DEVICE", screen: "THIS PC'S SCREEN OR SOUND" };
  const FROM = { fleet: "FLEET", phone: "MOBILE COMMAND", mesh: "DEVICE MESH", devices: "DEVICES", tailscale: "Tailscale" };
  const ago = s => s == null ? "" : s < 90 ? "a moment ago" : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 172800 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} days ago`;
  const ago1 = t => t ? ago(Math.max(0, Date.now() / 1000 - t)) : "";
  let d = null, tasks = null, tray = null, show = "all", hit = [], said = "", to = "", busy = "", note = "", picked = false, sending = false;

  devs.innerHTML = `<div class="bs-card ft-card tg-card"><div class="ft-head"><div class="ft-head-txt"><div class="ft-kicker">ONE SYSTEM</div><div class="bs-title">ALL DEVICES</div>
      <div class="bs-sub">Every computer, phone, camera and smart device in one place. Ask them all at once, or send something from one to another.</div></div>
      <div class="ft-actions"><button class="cmd-btn" type="button" data-tg="refresh">↻ REFRESH</button></div></div>
    <form class="tg-ask"><input id="tg-q" maxlength="200" autocomplete="off" aria-label="Ask all your devices" placeholder="Ask all your devices: which one is low on battery?"><button class="cmd-btn" type="submit">ASK ALL</button></form>
    <div class="tg-chips">${["How are all my devices?", "Which device is low on battery?", "Which computer has the most free space?", "Which devices are offline?"].map(q => `<button type="button" class="hd-chip" data-q="${q}">${q}</button>`).join("")}</div>
    <p class="tg-say" id="tg-say" role="status" hidden></p>
    <div class="tg"><div class="tg-sky" id="tg-sky"></div><div class="tg-side"><div class="tg-tabs" id="tg-tabs"></div><div class="tg-list" id="tg-list"></div></div></div>
    <div class="tg-tray"><form class="tg-box" id="tg-send"><h4>SEND SOMETHING THERE</h4><div class="tg-to" id="tg-to"></div>
      <textarea id="tg-text" maxlength="20000" rows="3" aria-label="Text or link" placeholder="A text, or a link that starts with https://"></textarea>
      <div class="tg-row"><label class="hd-chip tg-file">CHOOSE A FILE<input type="file" id="tg-file" multiple hidden></label><button type="button" class="hd-chip" data-tg="clip">WHAT I COPIED</button><button type="submit" class="hd-chip go">SEND IT</button></div><p class="tg-dim" id="tg-note" role="status"></p></form>
      <div class="tg-box"><h4>ARRIVED HERE</h4><div id="tg-in"></div></div></div></div>`;
  work.innerHTML = `<div class="bs-card ft-card tg-card"><div class="ft-head"><div class="ft-head-txt"><div class="ft-kicker">STARTED ANYWHERE, SEEN EVERYWHERE</div><div class="bs-title">SHARED TASKS</div>
      <div class="bs-sub">What BUCS does now, what waits for you and what is done since it started, and which device asked for it. The same list is on your phone.</div></div>
      <div class="ft-actions"><button class="cmd-btn" type="button" data-tg="refresh">↻ REFRESH</button></div></div>
    <form class="tg-ask" id="tg-do"><input id="tg-order" maxlength="1000" autocomplete="off" aria-label="Give BUCS a task" placeholder="Give BUCS a task or a question"><button class="cmd-btn" type="submit">START IT</button></form>
    <div class="tg-cols" id="tg-cols"></div></div>`;
  const $ = i => document.getElementById(i);

  // ── all devices ──
  const facts = m => [m.battery != null && `battery ${m.battery}%${m.charging ? " ⚡" : ""}`, m.cpu != null && `processor ${m.cpu}%`, m.mem != null && `memory ${m.mem}%`, m.disk != null && `disk ${m.disk}%`, m.gpu != null && `graphics ${m.gpu}%`, m.models ? `${m.models} AI model${m.models > 1 ? "s" : ""}` : "", m.net && m.state === "on" && m.net, m.label].filter(Boolean);
  const chosen = () => d.devices.filter(m => show === "all" || show === "look" ? show === "all" || m.look.length : show === "on" ? m.state === "on" : m.state !== "on");
  function sky() {
    const all = d.devices.filter(m => m.kind !== "screen"), xs = all.slice(0, 12), n = xs.length, at = i => { const a = -Math.PI / 2 + i * 2 * Math.PI / Math.max(1, n); return [50 + 37 * Math.cos(a), 50 + 37 * Math.sin(a)]; };
    $("tg-sky").innerHTML = `<div class="tg-map"><svg viewBox="0 0 100 100" aria-hidden="true"><circle class="orbit" cx="50" cy="50" r="37"/><circle class="orbit in" cx="50" cy="50" r="24"/>${xs.map((m, i) => { const [x, y] = at(i); return `<line class="${m.state}" x1="50" y1="50" x2="${x}" y2="${y}" pathLength="10" style="animation-delay:-${i * .37}s"/>`; }).join("")}</svg>
      <div class="tg-orb" aria-hidden="true"><b></b><b></b></div>${xs.map((m, i) => { const [x, y] = at(i); return `<button type="button" class="tg-dot ${m.state} ${m.look.length ? "look" : ""} ${hit.includes(m.id) ? "hit" : ""}" data-see="${esc(m.id)}" style="left:${x}%;top:${y}%" title="${esc(m.name)} · ${STATE[m.state]}" aria-label="${esc(m.name)}, ${STATE[m.state]}">${icon(m.kind)}</button>`; }).join("")}</div>
      <div class="tg-nums"><span><b>${d.totals.on}</b>ON</span><span><b>${d.totals.all}</b>ALL</span><span class="${d.totals.look ? "warn" : ""}"><b>${d.totals.look}</b>NEED A LOOK</span></div>${all.length > 12 ? `<p class="tg-dim">The 12 first ones are shown here, all ${all.length} in the list.</p>` : ""}`;
  }
  const button = (c, m) => `<button type="button" class="hd-chip ${c.do === "ring" || c.do === "hush" ? "go" : ""}" data-do="${c.do || "say"}" data-id="${esc(c.id || "")}" data-say="${esc(c.say || "")}" data-name="${esc(m.name)}">${esc(c.label)}</button>`;
  const card = m => `<article class="tg-d ${m.state} ${hit.includes(m.id) ? "hit" : ""}" data-card="${esc(m.id)}"><header>${icon(m.kind)}<div><b>${esc(m.name)}</b><span>${KIND[m.kind]}${m.control && m.kind === "phone" ? " · FULL CONTROL" : ""}</span></div><em class="${m.state}">${STATE[m.state]}</em></header>
      <p>${facts(m).map(esc).join(" · ") || (m.state === "on" ? "It is there. It tells no figures." : "–")}</p><small>${m.look.length ? `<i>${esc(m.look.join(", ").toUpperCase())}</i>` : ""}${m.state !== "on" && m.seen_s != null ? `heard ${ago(m.seen_s)} · ` : ""}${m.parts.map(p => FROM[p]).join(" · ")}</small>${m.dev && window.bucsControls ? window.bucsControls.html({ id: m.dev, name: m.name, controls: m.controls }, true) : ""}${m.can.length ? `<footer>${m.can.filter(c => !(m.controls && m.controls.length && c.say)).map(c => button(c, m)).join("")}</footer>` : ""}</article>`;
  function drawDevices() {
    if (!d) return;
    sky();
    $("tg-tabs").innerHTML = [["all", "ALL", d.totals.all], ["on", "ON", d.totals.on], ["look", "NEED A LOOK", d.totals.look], ["off", "NOT ON", d.totals.all - d.totals.on]].map(([k, t, n]) => `<button type="button" class="hd-chip ${show === k ? "go" : ""}" data-show="${k}" aria-pressed="${show === k}">${t} ${n}</button>`).join("");
    const list = $("tg-list"), top = list.scrollTop, cu = window.bucsControls;
    if (cu && cu.held(list)) return;
    const draw = () => { list.innerHTML = d.ask.map(q => `<div class="tg-same"><span><b>${esc(q.name)}</b> is here twice: once from ${FROM[q.parts[0]]}, once from ${FROM[q.parts[1]]}. Is that the same machine?</span><button type="button" class="hd-chip go" data-same="1" data-a="${esc(q.a)}" data-b="${esc(q.b)}" data-own>YES, THE SAME</button><button type="button" class="hd-chip" data-same="" data-a="${esc(q.a)}" data-b="${esc(q.b)}" data-own>NO, TWO</button></div>`).join("")
      + (chosen().map(card).join("") || `<p class="tg-dim">${show === "look" ? "None of them needs you now." : "None now."}</p>`)
      + (show === "all" ? `<div class="tg-add"><button type="button" class="hd-chip" data-do="go" data-id="mobile">+ PHONE</button><button type="button" class="hd-chip" data-do="go" data-id="fleet">+ COMPUTER</button><button type="button" class="hd-chip" data-do="go" data-id="mesh">+ CAMERA</button><button type="button" class="hd-chip" data-do="go" data-id="devices">+ SMART DEVICE${d.found ? ` · ${d.found} FOUND` : ""}</button></div>` : ""); };
    if (cu) cu.redraw(list, draw); else draw();
    list.scrollTop = top;
  }
  async function ask(q) {
    said = "Asking them…"; hit = []; drawSaid();
    const r = await bucsOrder("/api/together/ask", { q });
    if (r.ok) { said = r.say; hit = r.ids; show = "all"; drawDevices(); }
    else if (r.agent) { const c = await bucsOrder("/api/command", { text: q, source: "ui" }); said = c.ok ? "That one goes to the agents. The answer is in SHARED TASKS and is spoken." : c.error; }
    else said = r.error;
    drawSaid();
  }
  const drawSaid = () => { $("tg-say").hidden = !said; $("tg-say").textContent = said; };

  // ── the tray ──
  function drawTray() {
    if (!tray) return;
    if (!tray.to.some(p => p.id === to)) {                                                      // never silently to somebody else
      if (to) note = "That device is not connected any more. Choose where it goes."; else if (!picked && tray.to.length) to = tray.to[0].id;
      if (!tray.to.some(p => p.id === to)) { picked = picked || !!to; to = ""; }
    }
    $("tg-to").innerHTML = tray.to.map(p => `<button type="button" class="hd-chip ${p.id === to ? "go" : ""}" data-to="${esc(p.id)}" aria-pressed="${p.id === to}">${icon(p.id === "pc" ? "pc" : "phone")}${esc(p.name)}</button>`).join("") || `<p class="tg-dim">${tray.full === false ? "This device may see and ask. To send something it needs FULL CONTROL: MOBILE COMMAND, at the PC." : "Connect a phone first, in MOBILE COMMAND."}</p>`;
    for (const x of $("tg-send").querySelectorAll("textarea, button, input")) if (!x.closest("#tg-to")) x.disabled = !to || sending;
    $("tg-note").textContent = note;
    $("tg-in").innerHTML = tray.items.map(x => `<div class="tg-got"><b>${esc(x.title || x.name || "A TEXT")}</b><span>from ${esc(x.from)} · ${ago1(x.ts)}${x.host ? ` · ${esc(x.host)}` : ""}${x.saved ? " · in your Downloads, folder BUCS" : ""}</span>${x.text ? `<p>${esc(x.text)}</p>` : ""}
      <div>${x.kind === "page" ? `<a class="hd-chip go" href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">OPEN IT</a>` : ""}${x.kind === "section" ? `<button type="button" class="hd-chip go" data-do="go" data-id="${esc(x.go)}">OPEN IT</button>` : ""}${x.text || x.url ? `<button type="button" class="hd-chip" data-copy="${esc(x.id)}">COPY</button>` : ""}<button type="button" class="hd-chip" data-drop="${esc(x.id)}">DONE WITH IT</button></div></div>`).join("")
      || `<p class="tg-dim">Nothing waits here. On your phone, share a page, a photo or a text with BUCS and press SEND TO MY PC.</p>`;
  }
  async function send(body) { const r = await bucsOrder("/api/tray", { to, ...body }); note = r.ok ? `Sent to ${r.to}.` : r.error; if (r.ok) $("tg-text").value = ""; drawTray(); }
  function words(t) { t = t.trim(); if (!t) { note = "Write something, or choose a file."; drawTray(); return; } return send(/^https:\/\/\S+$/.test(t) ? { kind: "page", url: t } : { kind: "text", text: t }); }
  async function files(list) {
    const dest = to, all = [...list], bad = []; let good = 0; if (!dest || !all.length || sending) return; sending = true;
    for (const f of all.slice(0, 10)) {
      if (f.size > 100 * 1048576) { bad.push(`${f.name} is larger than 100 MB.`); continue; }
      note = `Sending ${f.name}…`; drawTray();
      try { const r = await fetch("/api/tray/file", { method: "POST", headers: { "content-type": "application/octet-stream", "X-To": dest, "X-Name": encodeURIComponent(f.name) }, body: f }), j = await r.json(); if (j.ok) good++; else bad.push(`${f.name}: ${j.error}`); }
      catch (e) { bad.push(`${f.name}: BUCS did not answer.`); }
    }
    sending = false; note = [good ? `${good} of ${all.length} ${good === 1 ? "is" : "are"} there.` : "Nothing was sent.", ...bad, all.length > 10 ? "Only ten files go at once. Choose the rest again." : ""].filter(Boolean).join(" "); drawTray();
  }

  // ── shared tasks ──
  const who = x => !x.from.name ? "<span></span>" : `<span class="tg-by ${x.from.id === "pc" ? "" : "ph"}">${icon(x.from.id === "pc" ? "pc" : "phone")}${esc(x.from.name)}</span>`;
  const WAITS = { approval: "BUCS ASKS FOR A YES", question: "BUCS ASKS YOU", countdown: "STARTS BY ITSELF" };
  function drawTasks() {
    if (!tasks) return;
    const r = tasks.running, w = tasks.waiting, x = tasks.done, typed = work.querySelector(".tg-answer input"), keep = typed && document.activeElement === typed ? typed.value : null;
    $("tg-cols").innerHTML = `<section><h4>RUNNING <b>${r.length}</b></h4>${r.map(t => `<article class="tg-t run"${t.private ? " data-stays" : ""}><div>${who(t)}<em>${esc(t.kind)}</em></div><b>${esc(t.title)}</b><p>${esc(t.line || t.state)}</p>${t.max ? `<i class="tg-bar"><u style="width:${Math.min(100, 100 * t.n / t.max)}%"></u></i>` : `<i class="tg-bar go"><u></u></i>`}${t.can.includes("stop") ? `<footer><button type="button" class="hd-chip" data-stop="${esc(t.id)}" ${busy === t.id ? "disabled" : ""}>STOP</button></footer>` : ""}</article>`).join("") || `<p class="tg-dim">Nothing runs now.${tasks.others ? ` ${tasks.others} for other devices.` : ""}</p>`}</section>
      <section><h4>WAITS FOR YOU <b>${w.length}</b></h4>${w.map(t => `<article class="tg-t wait"><div><em>${WAITS[t.kind] || ""}</em></div><b>${esc(t.text)}</b>${t.can.includes("answer") ? `<form class="tg-answer" data-own data-id="${esc(t.id)}"><input maxlength="400" aria-label="Your answer"><button class="hd-chip go" type="submit" data-own>ANSWER</button></form>` : `<footer><button type="button" class="hd-chip go" data-yes="1" data-id="${esc(t.id)}" data-own>YES</button><button type="button" class="hd-chip" data-yes="" data-id="${esc(t.id)}" data-own>NO</button></footer>`}</article>`).join("") || `<p class="tg-dim">Nothing waits for you.</p>`}</section>
      <section><h4>DONE <b>${x.length}</b></h4><div class="tg-done">${x.map(t => `<article class="tg-t ${t.ok ? "" : "bad"}"${t.private ? " data-stays" : ""}><div>${who(t)}<em>${ago1(t.ended)}</em></div><b>${esc(t.title)}</b><p>${esc(t.line || (t.ok ? "Done." : "It was stopped or did not work."))}</p></article>`).join("") || `<p class="tg-dim">Nothing yet since BUCS started.</p>`}</div></section>`;
    if (keep != null) { const i = work.querySelector(".tg-answer input"); if (i) { i.value = keep; i.focus(); } }
  }

  // ── reading ──
  const OLD = "BUCS was updated and still runs its older version. Restart it once, then this section works.";
  const read = async (u, f) => { try { const r = await fetch(u); if (r.status === 404) { said = OLD; drawSaid(); devs.classList.add("tg-old"); $("tg-cols").innerHTML = `<p class="tg-dim">${OLD}</p>`; } else if (r.ok) f(await r.json()); } catch (e) { /* the last picture stays */ } };
  const loadDevices = () => read("/api/together/devices", x => { d = x; drawDevices(); }), loadTray = () => read("/api/tray", x => { tray = x; drawTray(); }), loadTasks = () => read("/api/together/tasks", x => { tasks = x; drawTasks(); });
  const near = {}, wait = {};
  const soon = (k, f, ms) => { if (near[k] && !wait[k]) wait[k] = setTimeout(() => { wait[k] = 0; f(); }, ms); };
  addEventListener("bucs-msg", e => {
    const t = e.detail && e.detail.type;
    if (["cmd", "computeruse", "swarm", "hyperdrive", "talk", "agentos"].includes(t)) soon("tasks", loadTasks, 900);
    else if (["mobile", "mesh", "ring", "devices"].includes(t)) soon("devs", () => { loadDevices(); loadTray(); }, 600);
    else if (t === "tray") { loadTray().then(() => { if (tray && tray.items.length && e.detail.to === "pc" && Date.now() / 1000 - tray.items[0].ts < 20) orderNote("ARRIVED", `${tray.items[0].title || tray.items[0].name || "A text"} from ${tray.items[0].from}. It is in ALL DEVICES.`); }); }
  });
  addEventListener("bucs-device", () => { if (near.devs) setTimeout(loadDevices, 1200); });
  addEventListener("bucs-reboot", () => { if (near.devs) { loadDevices(); loadTray(); } if (near.tasks) loadTasks(); });
  const watch = (el, k, f, every) => { new IntersectionObserver(x => { near[k] = x.some(i => i.isIntersecting); if (near[k]) f(); }, { rootMargin: "300px" }).observe(el); setInterval(() => { if (near[k] && !document.hidden) f(); }, every); };
  watch(devs, "devs", () => { loadDevices(); loadTray(); }, 15000); watch(work, "tasks", loadTasks, 12000);

  // ── presses ──
  async function press(e) {
    const b = e.target.closest("button"); if (!b) return; const s = b.dataset;
    if (s.tg === "refresh") { loadDevices(); loadTray(); loadTasks(); }
    else if (s.tg === "clip") { try { words(await navigator.clipboard.readText()); } catch (x) { note = "The browser did not allow reading what you copied. Paste it into the box."; drawTray(); } }
    else if (s.q) { $("tg-q").value = s.q; ask(s.q); }
    else if (s.show) { show = s.show; drawDevices(); }
    else if (s.see) { show = "all"; hit = [s.see]; drawDevices(); const c = devs.querySelector(`[data-card="${CSS.escape(s.see)}"]`); const l = $("tg-list"); if (c && l.scrollHeight > l.clientHeight + 4) l.scrollTo({ top: c.offsetTop - 8, behavior: "smooth" }); else if (c) goSee(c); }
    else if (s.a) { const r = await bucsOrder("/api/together/same", { a: s.a, b: s.b, yes: !!s.same }); if (!r.ok) orderNote("ALL DEVICES", r.error); loadDevices(); }
    else if (s.to) { to = s.to; picked = true; note = ""; drawTray(); }
    else if (s.copy) { const x = tray.items.find(i => i.id === s.copy); try { await navigator.clipboard.writeText(x.text || x.url); b.textContent = "COPIED"; } catch (x) { orderNote("", "The browser did not allow copying."); } }
    else if (s.drop) { await bucsOrder(`/api/tray/${s.drop}/drop`, {}); loadTray(); }
    else if (s.stop) { busy = s.stop; b.disabled = true; const r = await bucsOrder("/api/together/tasks/stop", { id: s.stop }); busy = ""; if (!r.ok) orderNote("SHARED TASKS", r.error); loadTasks(); }
    else if ("yes" in s) { for (const x of b.parentNode.children) x.disabled = true; const r = await bucsOrder("/api/sidekick/decide", { id: s.id, yes: !!s.yes }); if (!r.ok) orderNote("SHARED TASKS", r.error); loadTasks(); }
    else if (s.do === "go") execDashCmd(s.id, "click");
    else if (s.do === "send") { if (!tray || !tray.to.some(p => p.id === s.id)) { orderNote(s.name.toUpperCase(), "That is the device you are using now."); return; } to = s.id; picked = true; note = ""; drawTray(); goSee($("tg-send")); $("tg-text").focus({ preventScroll: true }); }
    else if (s.do === "ring" || s.do === "hush") { b.disabled = true; const r = await bucsOrder(s.do === "ring" ? "/api/mobile/ring" : "/api/mobile/ring/stop", { id: s.id }); if (!r.ok) orderNote(s.name.toUpperCase(), r.error); loadDevices(); }
    else if (s.say) { b.disabled = true; const r = await bucsOrder("/api/command", { text: s.say, source: "ui" }); if (!r.ok) orderNote("BUCS", r.error); setTimeout(() => { b.disabled = false; }, 1500); }
  }
  devs.addEventListener("click", press); work.addEventListener("click", press);
  devs.querySelector(".tg-ask").addEventListener("submit", e => { e.preventDefault(); const q = $("tg-q").value.trim(); if (q) ask(q); });
  $("tg-send").addEventListener("submit", e => { e.preventDefault(); if (to) words($("tg-text").value); });
  $("tg-file").addEventListener("change", e => { files(e.target.files); e.target.value = ""; });
  const box = $("tg-send");
  box.addEventListener("dragover", e => { if (to) { e.preventDefault(); box.classList.add("over"); } }); box.addEventListener("dragleave", () => box.classList.remove("over"));
  box.addEventListener("drop", e => { e.preventDefault(); box.classList.remove("over"); if (to && e.dataTransfer.files.length) files(e.dataTransfer.files); });
  work.addEventListener("submit", async e => {
    e.preventDefault(); const f = e.target, i = f.querySelector("input"), v = i.value.trim(); if (!v) return;
    const r = f.id === "tg-do" ? await bucsOrder("/api/command", { text: v, source: "ui" }) : await bucsOrder("/api/sidekick/decide", { id: f.dataset.id, yes: true, text: v });
    if (r.ok) i.value = ""; else orderNote("SHARED TASKS", r.error); loadTasks();
  });
})();
