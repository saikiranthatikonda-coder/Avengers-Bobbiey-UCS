/* v10.4 · SIGNAL SCOUT (scout.py) · WATCHTOWER (watchtower.py) · SKILL DECK (skills.py)
   Three sections that look outside for you. Every line keeps its source and its time; an empty list says how to fill it. */
(function () {
  "use strict";
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const link = u => (typeof safeHttpUrl === "function" ? safeHttpUrl(u) : null);                                                        // eslint-disable-line no-undef
  const ago = t => { if (!t) return "not yet"; const s = Math.max(0, Date.now() / 1000 - t); return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 172800 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} d ago`; };
  const every = m => m < 60 ? `every ${m} min` : m % 1440 ? `every ${many(Math.round(m / 60), "hour")}` : `every ${m === 1440 ? "day" : m / 1440 + " days"}`;                          // eslint-disable-line no-undef
  const on = (type, fn) => addEventListener("bucs-msg", e => { const m = e.detail || {}; if (m.type === type) fn(m); });
  const order = (...a) => bucsOrder(...a), log = (...a) => logOrder(...a);                                                             // eslint-disable-line no-undef
  const watch = (...a) => window.bucsLine && window.bucsLine.watch(...a);
  const OLD = "This part starts after BUCS itself has been restarted.";                                                                       // the page is newer than the running program
  const title = u => u ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">` : "";
  const prose = t => String(t || "").split(/\r?\n/).map(x => x.trim()).filter(Boolean).map(x => { const b = x.match(/^[-•*]\s+(.*)$/); return b ? `<li>${esc(b[1])}</li>` : `<p>${esc(x)}</p>`; }).join("");
  const head = (k, t, sub, acts) => `<div class="ft-head"><div class="ft-head-txt"><div class="ft-kicker">${k}</div><div class="bs-title">${t}</div><div class="bs-sub">${sub}</div></div><div class="ft-actions">${acts}</div></div>`;

  /* ═══ SIGNAL SCOUT ═══ */
  const Scout = (() => {
    const box = document.getElementById("scout-mount"); if (!box) return null;
    box.innerHTML = `<div class="bs-card ft-card lo-card lo-scout">${head("NINE OPEN SOURCES · NO KEY NEEDED · EVERY LINE LINKED", "SIGNAL SCOUT", `<span id="so-sub">What people said and built about any topic</span>`,
      `<button type="button" class="cmd-btn" id="so-sum" disabled>SUMMARY</button><button type="button" class="cmd-btn" id="so-keep" disabled>WATCH THIS</button><button type="button" class="cmd-btn" id="so-copy" disabled>COPY</button>`)}
      <form class="lo-form" id="so-form"><input type="text" id="so-in" maxlength="80" autocomplete="off" aria-label="Topic to search" placeholder="any topic: local AI models, Formula 1, rust, solar panels…">
        <div class="lo-seg" role="group" aria-label="How far back">${[1, 7, 30].map(d => `<button type="button" data-days="${d}" aria-pressed="${d === 30}">${d === 1 ? "24 HOURS" : d + " DAYS"}</button>`).join("")}</div><button class="cmd-btn lo-go" type="submit">SCOUT</button></form>
      <div class="lo-chips" id="so-topics"></div>
      <div class="lo-two"><div class="lo-main"><div class="so-text" id="so-text" hidden></div><div class="lo-list" id="so-list"></div></div>
        <aside class="lo-side"><div class="lo-h">SIGNALS OVER TIME</div><div class="so-bars" id="so-bars"></div><div class="lo-h">WORDS THAT COME UP</div><div class="lo-chips" id="so-words"></div><div class="lo-h">SOURCES</div><div class="so-src" id="so-src"></div></aside></div></div>`;
    const $ = i => box.querySelector("#so-" + i);
    let days = 30, res = null, only = "", topics = [], busy = false;
    const START = ["AI agents", "local LLM", "home automation", "cybersecurity", "space", "electric cars"];
    function chips() {
      const own = topics.length ? topics : START;
      $("topics").innerHTML = `<span class="lo-lbl">${topics.length ? "YOUR TOPICS" : "TRY"}</span>` + own.slice(0, 12).map(t => `<button type="button" class="lo-chip" data-topic="${esc(t)}">${esc(t)}</button>`).join("") + (res && res.ok ? `<button type="button" class="lo-chip lo-star" data-save aria-pressed="${topics.some(t => t.toLowerCase() === res.topic.toLowerCase())}">${topics.some(t => t.toLowerCase() === res.topic.toLowerCase()) ? "★ SAVED" : "☆ SAVE TOPIC"}</button>` : "");
    }
    function draw() {
      chips();
      const r = res; box.querySelector(".lo-two").classList.toggle("lone", !r); for (const b of ["sum", "keep", "copy"]) $(b).disabled = !(r && r.ok && r.items.length);
      if (!r) { $("list").innerHTML = `<div class="tf-empty">Pick a topic, or say “what's new about solar panels in the last week”.</div>`; $("bars").innerHTML = $("words").innerHTML = $("src").innerHTML = ""; return; }
      $("sub").textContent = `${r.topic} · ${many(r.found, "signal")} in ${r.days === 1 ? "24 hours" : r.days + " days"} · ${ago(r.ts)}`;                                       // eslint-disable-line no-undef
      const rows = r.items.filter(x => !only || x.places.includes(only));
      $("list").innerHTML = rows.length ? rows.map((x, i) => `<div class="lo-row"><span class="so-score" style="--v:${x.score}" title="Interest, freshness and in how many places: ${x.score} of 100">${x.score}</span><div class="lo-body">${title(link(x.url))}${esc(x.title)}${link(x.url) ? "</a>" : ""}<small>${x.places.map(esc).join(" + ")}${x.why ? " · " + esc(x.why) : ""}${x.who ? " · " + esc(x.who) : ""} · ${ago(x.ts)}</small></div><button type="button" class="lo-b" data-ask="${i}" title="Ask your agents about this">ASK</button></div>`).join("") : `<div class="tf-empty">Nothing here${only ? " from " + esc(only) : ""}. Try a longer time or another word.</div>`;
      const top = Math.max(1, ...r.per);
      $("bars").innerHTML = r.per.map((n, i) => { const back = r.per.length - 1 - i; return `<i style="--h:${Math.round(100 * n / top)}%" title="${many(n, "signal")}, ${back ? many(back, r.unit) + " ago" : r.unit === "day" ? "today" : "this hour"}"></i>`; }).join("");     // eslint-disable-line no-undef
      $("words").innerHTML = r.words.length ? r.words.map(w => `<button type="button" class="lo-chip" data-more="${esc(w.w)}" title="Scout “${esc(r.topic)} ${esc(w.w)}”">${esc(w.w)} <b>${w.n}</b></button>`).join("") : `<span class="lo-lbl">none twice</span>`;
      $("src").innerHTML = r.sources.map(s => `<button type="button" class="${only === s.name ? "on" : ""}" data-only="${esc(s.name)}" aria-pressed="${only === s.name}" ${s.found ? "" : "disabled"}><span>${esc(s.name)}</span><b>${s.error ? esc(s.error) : s.found || "nothing"}</b></button>`).join("");
    }
    async function go(t, fresh) {
      t = String(t || "").trim(); if (t.length < 2 || busy) return;
      busy = true; $("in").value = t; $("text").hidden = true; only = ""; $("list").innerHTML = `<div class="lo-wait"><i></i>Asking nine sources about ${esc(t)}…</div>`;
      const r = await order("/api/scout/run", { topic: t, days, fresh: !!fresh }); busy = false;
      if (r.ok) { res = r; draw(); } else { $("list").innerHTML = `<div class="tf-empty">${esc(r.error)}</div>`; }
      log("signal scout", r, `${esc(t)}: ${r.ok ? many(r.found, "signal") : ""}`, "The scout found nothing");                                               // eslint-disable-line no-undef
    }
    box.addEventListener("submit", e => { e.preventDefault(); go($("in").value, true); });
    box.addEventListener("click", async e => {
      const b = e.target.closest("button"); if (!b) return; const d = b.dataset;
      if (d.days) { days = +d.days; box.querySelectorAll("[data-days]").forEach(x => x.setAttribute("aria-pressed", x === b)); if (res) go(res.topic); }
      else if (d.topic) go(d.topic); else if (d.more) go(`${res.topic} ${d.more}`); else if (d.only) { only = only === d.only ? "" : d.only; draw(); }
      else if ("save" in d) { const r = await order("/api/scout/topic", { topic: res.topic }); if (log("signal scout", r, `${esc(res.topic)} ${r.saved ? "saved" : "taken off your topics"}`, "Not saved")) { topics = r.topics; chips(); } }
      else if (d.ask) { const x = res.items.filter(y => !only || y.places.includes(only))[+d.ask]; window.askBucs && window.askBucs(`Tell me more about this: ${x.title} ${x.url}`); }
      else if (b.id === "so-sum") {
        b.disabled = true; $("text").hidden = false; $("text").innerHTML = `<div class="lo-wait"><i></i>Reading the signals…</div>`;
        const r = await order("/api/scout/digest", { topic: res.topic, days }); b.disabled = false;
        $("text").innerHTML = r.ok ? prose(r.text) + `<small>Written by your AI from the numbered lines below, nothing else.</small>` : `<p>${esc(r.error)}</p>`;
        if (r.ok) $("text").querySelectorAll("p, li").forEach(p => { p.innerHTML = p.innerHTML.replace(/\[S(\d{1,2})\]/g, (m, n) => res.items[n - 1] ? `<button type="button" class="so-ref" data-ref="${n - 1}">${n}</button>` : ""); });
      } else if (d.ref) { only = ""; draw(); const row = $("list").children[+d.ref]; if (row) { goSee(row); row.classList.add("flash-target"); setTimeout(() => row.classList.remove("flash-target"), 1400); } }        // eslint-disable-line no-undef
      else if (b.id === "so-keep") { const r = await order("/api/watch", { kind: "topic", target: res.topic }); log("watchtower", r, `${esc(res.topic)} ${r.already ? "is already watched" : "is watched twice a day"}`, "Not watched"); }
      else if (b.id === "so-copy") { await navigator.clipboard.writeText(res.items.map(x => `${x.title}\n${x.url}`).join("\n\n")).then(() => log("signal scout", { ok: true }, `${many(res.items.length, "line")} copied`), () => log("signal scout", { ok: false, error: "the browser did not allow it" }, "", "Not copied")); }     // eslint-disable-line no-undef
    });
    fetch("/api/scout").then(r => r.ok ? r.json() : null).then(d => { if (d) { topics = d.topics; if (d.last && !res) res = d.last; draw(); } else $("sub").textContent = OLD; }).catch(() => {});
    on("scout", async m => { if (busy || (res && res.topic === m.topic && res.days === m.days && Date.now() / 1000 - res.ts < 5)) return; const d = await fetch("/api/scout").then(r => r.json()).catch(() => null); if (d && d.last) { res = d.last; days = res.days; box.querySelectorAll("[data-days]").forEach(x => x.setAttribute("aria-pressed", +x.dataset.days === days)); $("in").value = res.topic; draw(); } });
    draw(); return { go };
  })();

  /* ═══ WATCHTOWER ═══ */
  const KIND = {
    page: ["A PAGE", "page changed", "Address", "example.com/news", "Only when these words appear or go (optional)"], number: ["A PRICE", "figure on a page", "Address", "shop.example.com/item", "Words in front of the figure (optional)"],
    site: ["A SITE", "is it up", "Address of the site or server", "example.com"], release: ["RELEASES", "new on GitHub", "Repository", "owner/name"], feed: ["A FEED", "RSS, YouTube, podcast", "Address of the feed", "example.com/feed.xml"],
    topic: ["A TOPIC", "news about it", "Topic", "solar panels"], pc: ["THIS PC", "CPU, memory, disk", "What", "cpu"] };
  const Tower = (() => {
    const box = document.getElementById("watch-mount"); if (!box) return null;
    box.innerHTML = `<div class="bs-card ft-card lo-card lo-watch">${head("24/7, ALSO WITH THIS PAGE CLOSED · TELLS YOU ONLY WHAT CHANGED", "WATCHTOWER", `<span id="wt-sub">…</span>`, `<button type="button" class="cmd-btn" id="wt-all">LOOK AT ALL NOW</button>`)}
      <div class="wt-kinds" role="group" aria-label="What to watch">${Object.entries(KIND).map(([k, v]) => `<button type="button" data-kind="${k}" aria-pressed="false"><b>${v[0]}</b><small>${v[1]}</small></button>`).join("")}</div>
      <form class="lo-form wt-form" id="wt-form" hidden></form>
      <div class="lo-two"><div class="lo-main"><div class="lo-h">WATCHED FOR YOU</div><div class="lo-list" id="wt-list"></div></div><aside class="lo-side"><div class="lo-h">WHAT CHANGED</div><div class="lo-list wt-log" id="wt-log"></div></aside></div></div>`;
    const $ = i => box.querySelector("#wt-" + i); let data = null, kind = "";
    function form(k) {
      kind = kind === k ? "" : k; const v = KIND[kind], f = $("form"); f.hidden = !v;
      box.querySelectorAll("[data-kind]").forEach(b => b.setAttribute("aria-pressed", b.dataset.kind === kind));
      if (!v) return;
      const limit = kind === "number" || kind === "pc";
      f.innerHTML = (kind === "pc" ? `<select id="wt-target" aria-label="What">${["cpu", "memory", "disk", "battery"].map(x => `<option value="${x}">${x.toUpperCase()}</option>`).join("")}</select>` : `<input type="text" id="wt-target" maxlength="400" autocomplete="off" aria-label="${v[2]}" placeholder="${v[3]}">`)
        + (v[4] ? `<input type="text" id="wt-words" maxlength="120" autocomplete="off" aria-label="${v[4]}" placeholder="${v[4]}">` : "")
        + (limit ? `<select id="wt-op" aria-label="Above or below"><option value="below">BELOW</option><option value="above"${kind === "pc" ? " selected" : ""}>ABOVE</option></select><input type="number" step="any" id="wt-limit" class="wt-n" aria-label="Limit" placeholder="${kind === "pc" ? "90" : "499"}">` : "")
        + `<label class="wt-v"><input type="checkbox" id="wt-voice"> SAY IT ALOUD</label><button class="cmd-btn lo-go" type="submit">WATCH</button>`;
      f.querySelector("input, select").focus({ preventScroll: true });
    }
    const flag = (w, k, t, why) => `<button type="button" class="lo-b" data-do="${k}" data-id="${w.id}" aria-pressed="${!!w[k]}" title="${why}">${t}</button>`;
    function draw() {
      if (!data) return; const w = data.watches, live = w.filter(x => x.on);
      $("sub").textContent = w.length ? `${many(live.length, "watch", "watches")} running${data.bad ? ` · ${data.bad} down` : ""}` : "Nothing watched yet";                       // eslint-disable-line no-undef
      $("all").disabled = !live.length;
      $("list").innerHTML = w.length ? w.map(x => `<div class="lo-row ${x.down ? "bad" : x.error ? "warn" : x.on ? "good" : "off"}"><span class="wt-dot"></span><div class="lo-body"><span>${title(link(x.target))}${esc(x.name)}${link(x.target) ? "</a>" : ""}</span><small>${x.busy ? "looking…" : x.error ? esc(x.error) : esc(x.now || "first look coming")} · ${x.on ? every(x.every) : "switched off"} · ${ago(x.last)}</small></div>
        <div class="wt-acts">${flag(x, "on", x.on ? "ON" : "OFF", "Switch this watch on or off")}${flag(x, "voice", "VOICE", "Say it aloud when it changes")}${flag(x, "alerts", "ALERT", "Also send it to the connections with ALERTS on")}<button type="button" class="lo-b" data-do="check" data-id="${x.id}" title="Look now">LOOK</button><button type="button" class="lo-b" data-do="remove" data-id="${x.id}" title="Take it off the list" aria-label="Remove ${esc(x.name)}">✕</button></div></div>`).join("")
        : `<div class="tf-empty">Choose above what to watch, or say “tell me when example.com changes”, “tell me when my disk is above 90 percent”.</div>`;
      $("log").innerHTML = data.log.length ? data.log.map(l => `<div class="lo-row"><div class="lo-body"><b>${esc(l.watch)}</b><span>${title(link(l.url))}${esc(l.text)}${link(l.url) ? "</a>" : ""}</span><small>${ago(l.ts)}</small></div></div>`).join("") : `<div class="tf-empty">Nothing changed so far. The first look only learns how things are.</div>`;
    }
    const load = async () => { const d = await fetch("/api/watch").then(r => r.ok ? r.json() : null).catch(() => null); if (d) { data = d; draw(); } else if (!data) $("sub").textContent = OLD; };
    box.addEventListener("submit", async e => {
      e.preventDefault(); const v = i => (box.querySelector("#wt-" + i) || {}).value || "", b = e.target.querySelector(".lo-go"); if (!v("target").trim()) return;
      b.disabled = true; b.textContent = "LOOKING…";
      const r = await order("/api/watch", { kind, target: v("target"), words: v("words"), op: v("op"), limit: v("limit") === "" ? null : +v("limit"), voice: $("voice").checked });
      b.disabled = false; b.textContent = "WATCH";
      if (log("watchtower", r, r.ok ? `watching: ${esc(r.watch.name)}${r.first && r.first.error ? ` (first look: ${esc(r.first.error)})` : ""}` : "", "Not watched")) form(kind);
      else { let n = box.querySelector(".lo-err"); if (!n) { n = document.createElement("p"); n.className = "lo-err"; e.target.append(n); } n.textContent = r.error; }
      load();
    });
    box.addEventListener("click", async e => {
      const b = e.target.closest("button"); if (!b) return;
      if (b.dataset.kind) return form(b.dataset.kind);
      if (b.id === "wt-all") { b.disabled = true; const r = await order("/api/watch/all/check"); log("watchtower", r, `looked at ${many(r.looked || 0, "watch", "watches")}`, "Not looked"); return load(); }               // eslint-disable-line no-undef
      if (!b.dataset.do) return; const w = data.watches.find(x => x.id === b.dataset.id); if (!w) return;
      if (b.dataset.do === "remove" && b.dataset.sure !== "1") { b.dataset.sure = "1"; b.textContent = "REMOVE?"; setTimeout(() => { if (b.isConnected) { b.dataset.sure = ""; b.textContent = "✕"; } }, 3000); return; }
      b.disabled = true; const r = await order(`/api/watch/${w.id}/${b.dataset.do}`);
      log("watchtower", r, { check: `${esc(w.name)}: ${esc(r.now || "looked")}`, remove: `${esc(w.name)} taken off`, on: `${esc(w.name)} ${r.on ? "on" : "off"}`, voice: `${esc(w.name)}: voice ${r.voice ? "on" : "off"}`, alerts: `${esc(w.name)}: alerts ${r.alerts ? "on" : "off"}` }[b.dataset.do], esc(w.name)); load();
    });
    on("watch", m => { if (m.news && typeof orderNote === "function") orderNote(m.name, m.text); load(); });                                              // eslint-disable-line no-undef
    watch("/api/watch", 60, d => { if (d && d.watches) { data = d; draw(); } }); load(); return { form, load };
  })();

  /* ═══ SKILL DECK ═══ */
  (() => {
    const box = document.getElementById("skills-mount"); if (!box) return;
    box.innerHTML = `<div class="bs-card ft-card lo-card lo-skills">${head("OPEN AGENT SKILLS FORMAT · ADDS KNOW-HOW, NO RIGHTS", "SKILL DECK", `<span id="sk-sub">…</span>`, `<button type="button" class="cmd-btn" id="sk-add">+ ADD YOUR OWN</button>`)}
      <div class="lo-chips" id="sk-groups"></div><div class="sk-grid" id="sk-grid"></div><div class="sk-desk" id="sk-desk" hidden></div></div>`;
    const $ = i => box.querySelector("#sk-" + i); let all = [], group = "", cur = null;
    function draw() {
      const gs = [...new Set(all.map(s => s.group))]; $("sub").textContent = `${many(all.length, "skill")} ready · say “use the meeting notes skill”`;                                       // eslint-disable-line no-undef
      $("groups").innerHTML = ["", ...gs].map(g => `<button type="button" class="lo-chip" data-group="${esc(g)}" aria-pressed="${g === group}">${esc(g || "ALL")}</button>`).join("");
      $("grid").innerHTML = all.filter(s => !group || s.group === group).map(s => `<button type="button" class="sk-card" data-skill="${esc(s.name)}" aria-pressed="${!!cur && cur.name === s.name}"><small>${esc(s.group)}${s.own ? " · YOURS" : ""}</small><b>${esc(s.title)}</b><span>${esc(s.description)}</span></button>`).join("") || `<div class="tf-empty">No skills found.</div>`;
    }
    const load = async () => { const d = await fetch("/api/skills").then(r => r.ok ? r.json() : null).catch(() => null); if (d) { all = d.skills; draw(); } else if (!all.length) $("sub").textContent = OLD; };
    function open(s) {
      cur = s; const d = $("desk"); d.hidden = false; draw();
      d.innerHTML = `<div class="lo-h">${esc(s.title)}${s.needs ? ` · GIVE IT ${esc(s.needs.toUpperCase())}` : ""}</div><textarea id="sk-text" rows="4" maxlength="12000" aria-label="What the skill works on" placeholder="${esc(s.needs ? "Paste " + s.needs + " here" : "Anything to add? You can leave this empty.")}"></textarea>
        <div class="sk-row"><button type="button" class="cmd-btn lo-go" data-sk="run">RUN</button><button type="button" class="cmd-btn" data-sk="paste">PASTE</button><button type="button" class="cmd-btn" data-sk="read">READ THE SKILL</button>${s.own ? `<button type="button" class="cmd-btn" data-sk="remove">REMOVE</button>` : ""}<button type="button" class="cmd-btn" data-sk="close">CLOSE</button></div><div class="so-text" id="sk-out" hidden></div>`;
      const g = d.getBoundingClientRect(); if (g.bottom > innerHeight || g.top < 60) goSee(d);                                                    // eslint-disable-line no-undef
      $("text").focus({ preventScroll: true });
    }
    function adding() {
      cur = null; const d = $("desk"); d.hidden = false; draw();
      d.innerHTML = `<div class="lo-h">YOUR OWN SKILL · A SKILL.MD FILE</div><textarea id="sk-md" rows="8" maxlength="24000" aria-label="The text of SKILL.md" spellcheck="false" placeholder="---\nname: my-skill\ndescription: when to use it\n---\n\nHow to do it, step by step."></textarea>
        <div class="sk-row"><button type="button" class="cmd-btn lo-go" data-sk="look">CHECK</button><label class="cmd-btn">OPEN A FILE<input type="file" id="sk-file" accept=".md,text/markdown,text/plain" hidden></label><button type="button" class="cmd-btn" data-sk="close">CLOSE</button></div><div class="so-text" id="sk-out" hidden></div>`;
      $("file").addEventListener("change", async e => { const f = e.target.files[0]; if (f && f.size < 60000) $("md").value = await f.text(); });
    }
    const out = h => { const o = $("out"); o.hidden = false; o.innerHTML = h; };
    box.addEventListener("click", async e => {
      const b = e.target.closest("button"); if (!b) return; const d = b.dataset;
      if (d.skill) return open(all.find(s => s.name === d.skill)); if ("group" in d) { group = d.group; return draw(); } if (b.id === "sk-add") return adding();
      if (d.sk === "close") { cur = null; $("desk").hidden = true; return draw(); }
      if (d.sk === "paste") { try { $("text").value = await navigator.clipboard.readText(); } catch (x) { out("<p>The browser did not allow it. Press Ctrl and V in the field.</p>"); } return; }
      if (d.sk === "read") { const r = await fetch("/api/skills/" + encodeURIComponent(cur.name)).then(x => x.json()).catch(() => ({ ok: false })); return out(r.ok ? `<pre>${esc(r.text)}</pre>` : "<p>It could not be read.</p>"); }
      if (d.sk === "run") {
        const s = cur; b.disabled = true; out(`<div class="lo-wait"><i></i>${esc(s.title)} is working…</div>`);
        const r = await order("/api/skills/run", { name: s.name, text: $("text").value }); b.disabled = false; if (cur !== s) return;
        out(r.ok ? prose(r.text) + `<div class="sk-row"><button type="button" class="cmd-btn" data-sk="copy">COPY</button></div>` : `<p>${esc(r.error)}</p>`); if (r.ok) $("out").dataset.text = r.text; return;
      }
      if (d.sk === "copy") { await navigator.clipboard.writeText($("out").dataset.text || "").then(() => { b.textContent = "COPIED"; }, () => { b.textContent = "NOT ALLOWED"; }); return; }
      if (d.sk === "look") { const r = await order("/api/skills/look", { md: $("md").value }); return out(r.ok ? `<p><b>${esc(r.name)}</b>: ${esc(r.description)}</p><p>Keep it only if you wrote it or trust who did: your agents follow its text. It gives them no new rights.</p><div class="sk-row"><button type="button" class="cmd-btn lo-go" data-sk="save">KEEP IT</button></div>` : `<p>${esc(r.error)}</p>`); }
      if (d.sk === "save") { const r = await order("/api/skills/save", { md: $("md").value }); if (log("skill deck", r, `${esc(r.name)} added`, "Not added")) { await load(); open(all.find(s => s.name === r.name)); } else out(`<p>${esc(r.error)}</p>`); return; }
      if (d.sk === "remove") { if (d.sure !== "1") { d.sure = "1"; b.textContent = "REALLY REMOVE?"; return; } const r = await order(`/api/skills/${encodeURIComponent(cur.name)}/remove`); if (log("skill deck", r, `${esc(cur.name)} removed`, "Not removed")) { cur = null; $("desk").hidden = true; load(); } }
    });
    load();
  })();
  window.Lookouts = { Scout, Tower };
})();
