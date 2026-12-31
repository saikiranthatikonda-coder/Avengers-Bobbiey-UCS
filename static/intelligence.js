/* v11 · EXTRAORDINARY INTELLIGENCE (intelligence.py): seven powers behind seven buttons. Each pane is built when it is opened first and says what it can't do.
   Nothing is asked while the section is off the screen. Everything from outside (facts, file texts, answers) is escaped. */
(() => {
  "use strict";
  const box = document.getElementById("intelligence-mount"); if (!box) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const link = u => (typeof safeHttpUrl === "function" ? safeHttpUrl(u) : null);                                                               // eslint-disable-line no-undef
  const B = "/api/intelligence", order = (p, body) => bucsOrder(B + p, body).catch(() => ({ ok: false, error: "BUCS did not answer" })), log = (r, done, not) => logOrder("intelligence", r, done, not);       // eslint-disable-line no-undef
  const load = async p => { const r = await fetch(B + p).catch(() => null); if (!r) return { ok: false, error: "BUCS did not answer." }; const d = await r.json().catch(() => null); return d && (r.ok || d.error) ? d : { ok: false, error: r.status === 404 ? "This part starts after BUCS itself has been restarted." : "BUCS gave no usable answer." }; };
  const hm = t => new Date(t * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  const dm = t => new Date(t * 1000).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", ...(new Date(t * 1000).getFullYear() !== new Date().getFullYear() ? { year: "numeric" } : {}) });
  const cap = s => String(s || "").replace(/^./, c => c.toUpperCase()), dot = s => /[.!?…]$/.test(s) ? s : s + ".";
  const wait = t => `<div class="xi-wait" role="status"><i></i>${esc(t)}</div>`, bad = t => `<div class="xi-no" role="status">${esc(dot(cap(t)))}</div>`, none = t => `<div class="tf-empty">${t}</div>`;
  const G = {      // one small sign per power
    proof: '<path d="M4 12.5l5 5L20 6.5"/>', odds: '<circle cx="7" cy="7" r="2.2"/><circle cx="17" cy="7" r="2.2"/><circle cx="7" cy="17" r="2.2"/><circle cx="17" cy="17" r="2.2"/><circle cx="12" cy="12" r="2.2"/>', record: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
    premortem: '<path d="M3 12h6m6 0h6M9 7l6 10M15 7L9 17"/>', normal: '<path d="M2 15h4l3-9 5 13 3-8 1.500 4H22"/>', find: '<circle cx="10.500" cy="10.500" r="6.500"/><path d="M15.500 15.500L21 21"/>', rivals: '<path d="M12 4v16M5 8h14M5 8l-3 6h6zM19 8l-3 6h6zM8 20h8"/>' };
  const P = [["proof", "PROOF MODE", "Source or struck out"], ["odds", "ODDS", "Weather runs, counted"], ["record", "TRACK RECORD", "Who is right how often"], ["premortem", "DAY PREMORTEM", "What breaks today"], ["normal", "NORMAL", "What is usual for you"], ["find", "FIND ANYTHING", "In your own files"], ["rivals", "RIVALS", "Why, with evidence"]];
  box.innerHTML = `<div class="bs-card ft-card xi">
    <div class="ft-head"><div class="ft-head-txt"><div class="ft-kicker">COUNTED BY CODE · WITH ITS SOURCES</div><div class="bs-title">EXTRAORDINARY INTELLIGENCE</div><div class="bs-sub" id="xi-sub">Seven powers that turn fluent AI into work you can check</div></div></div>
    <div class="xi-tiles" role="tablist" aria-label="Powers">${P.map(([k, t, s]) => `<button type="button" role="tab" class="xi-tile" id="xi-t-${k}" data-power="${k}" aria-selected="false" aria-controls="xi-p-${k}"><svg viewBox="0 0 24 24" aria-hidden="true">${G[k]}</svg><b>${t}</b><small data-line="${k}">${s}</small></button>`).join("")}</div>
    ${P.map(([k]) => `<div class="xi-pane" role="tabpanel"${k === "normal" || k === "find" ? " data-stays" : ""} id="xi-p-${k}" aria-labelledby="xi-t-${k}" hidden></div>`).join("")}</div>`;
  const pane = k => box.querySelector("#xi-p-" + k), q = (k, s) => pane(k).querySelector(s), qa = (k, s) => [...pane(k).querySelectorAll(s)];
  const foot = t => `<p class="xi-foot"><b>WHAT IT CAN'T DO</b> ${esc(t)}</p>`;
  const PW = {}; let cur = "", state = null, seen = false;

  /* ═══ PROOF MODE ═══ */
  PW.proof = () => {
    const el = pane("proof"), kept = {}; let res = null, mode = "ask";                  // one result per tab: an answer never stands under the boxes of another
    el.innerHTML = `<div class="xi-bar"><div class="xi-seg" role="group" aria-label="What to check"><button type="button" data-mode="ask" aria-pressed="true">ASK</button><button type="button" data-mode="check" aria-pressed="false">CHECK A TEXT</button><button type="button" data-mode="swarm" aria-pressed="false">LAST SWARM ANSWER</button></div><span class="xi-hint" id="xi-ai"></span></div>
      <form class="xi-form" data-form="ask"><input type="text" id="xi-q" required pattern=".*\\S.*" maxlength="400" autocomplete="off" aria-label="Your question" placeholder="Ask about your day, this PC, the weather, the news…"><label class="xi-ck"><input type="checkbox" id="xi-web"> NEWS &amp; WIKIPEDIA</label><label class="xi-ck"><input type="checkbox" id="xi-files" data-own> MY FILES</label><button class="cmd-btn xi-go" type="submit">ANSWER WITH PROOF</button></form>
      <form class="xi-form xi-two" data-form="check" hidden><textarea id="xi-text" required rows="5" maxlength="12000" aria-label="The text to check" placeholder="Paste an answer, a summary, a post…"></textarea><textarea id="xi-src" rows="5" maxlength="12000" aria-label="Its sources" placeholder="Paste the source it should stand on. Empty: BUCS takes its own dashboard."></textarea><button class="cmd-btn xi-go" type="submit">CHECK EVERY SENTENCE</button></form>
      <div class="xi-out" aria-live="polite">${none("Every sentence keeps its place only if code finds its figures, names and quotes in a source.")}</div><p class="xi-foot"><b>WHAT IT CAN'T DO</b> Tell whether the source itself is right, or who did what to whom. A true sentence in quite different words is struck out too.</p>`;
    const out = el.querySelector(".xi-out"), empty = out.innerHTML;
    function draw(r) {
      res = r; if (!r.ok) { out.innerHTML = bad(r.error) + (r.facts && r.facts.length ? facts(r.facts, []) : ""); return; }
      const used = new Set(r.sentences.flatMap(s => s.verdict === "sourced" ? s.ids : [])), c = r.counts, pct = r.claims ? Math.round(100 * c.sourced / r.claims) : 0;
      out.innerHTML = `<div class="xi-verdict"><div class="xi-ring" style="--v:${pct}"><b>${c.sourced}</b><small>of ${r.claims}</small></div><div><p class="xi-say">${esc(r.say)}</p><small>${r.engine ? `${esc(r.engine)}${r.stayed_here === false ? ", asked over the internet" : r.stayed_here ? ", on this PC" : ""} · ` : ""}${esc(r.limit)}</small></div><button type="button" class="cmd-btn" data-act="copy" ${c.sourced ? "" : "disabled"}>COPY WHAT STANDS</button></div>
        <div class="xi-cols"><div><div class="xi-h">EVERY SENTENCE</div>${r.sentences.map(s => `<div class="xi-s ${s.verdict}"><span>${esc(s.text)}</span>${s.verdict === "sourced" ? s.ids.map(i => `<button type="button" class="xi-id" data-fact="${esc(i)}" title="Show the source">${esc(i)}</button>`).join("") : ""}${s.why.length ? `<small>${esc(dot(cap(s.why.join("; "))))}</small>` : s.verdict === "open" ? "<small>No claim</small>" : s.found ? "<small>Source found by BUCS</small>" : ""}</div>`).join("")}</div>${facts(r.facts, used)}</div>`;
    }
    const facts = (fs, used) => { const u = new Set(used); return `<div><div class="xi-h">SOURCES</div><div class="xi-facts">${[...fs].sort((a, b) => u.has(b.id) - u.has(a.id)).map(f => `<div class="xi-f ${u.has(f.id) ? "on" : ""}" data-id="${esc(f.id)}"><i>${esc(f.id)}</i><span>${esc(f.text)}<small>${link(f.url) ? `<a href="${esc(link(f.url))}" target="_blank" rel="noopener noreferrer">${esc(f.source)}</a>` : esc(f.source)}${f.time ? " · " + esc(f.time) : ""}</small></span></div>`).join("")}</div></div>`; };
    async function go(p, body, t) { const b = [...el.querySelectorAll(".xi-go")]; const m = mode; b.forEach(x => { x.disabled = true; }); out.innerHTML = wait(t); const r = body ? await order(p, body) : await load(p); b.forEach(x => { x.disabled = false; }); kept[m] = r; if (mode === m) draw(r); }
    el.addEventListener("submit", e => { e.preventDefault(); const v = i => el.querySelector(i).value.trim();
      if (e.target.dataset.form === "ask") { if (v("#xi-q")) go("/proof/ask", { question: v("#xi-q"), web: el.querySelector("#xi-web").checked, files: el.querySelector("#xi-files").checked }, "Collecting facts, asking, then checking every sentence…"); el.querySelector("#xi-files").checked = false; }      // your files: for this one question
      else if (v("#xi-text")) go("/proof/check", { text: v("#xi-text"), sources: v("#xi-src") }, "Checking every sentence…"); });
    el.addEventListener("click", async e => { const b = e.target.closest("button"); if (!b) return;
      if (b.dataset.mode) { mode = b.dataset.mode; el.querySelectorAll("[data-mode]").forEach(x => x.setAttribute("aria-pressed", x === b)); el.querySelectorAll("[data-form]").forEach(f => { f.hidden = f.dataset.form !== mode; }); ai(); if (kept[mode]) draw(kept[mode]); else out.innerHTML = empty; if (mode === "swarm") go("/proof/swarm", null, "Checking the last answer of the swarm…"); }
      else if (b.dataset.fact) { const f = el.querySelector(`.xi-f[data-id="${CSS.escape(b.dataset.fact)}"]`); if (f) { el.querySelectorAll(".xi-f.hit").forEach(x => x.classList.remove("hit")); f.classList.add("hit"); const l = f.parentElement; if (l.scrollHeight > l.clientHeight) l.scrollTop = f.offsetTop - l.offsetTop - 8; else if (f.getBoundingClientRect().bottom > innerHeight || f.getBoundingClientRect().top < 60) goSee(f); } }      // eslint-disable-line no-undef
      else if (b.dataset.act === "copy") navigator.clipboard.writeText(res.kept).then(() => { b.textContent = "COPIED"; }, () => { b.textContent = "NOT ALLOWED"; }); });
    const ai = () => { const a = state && state.ai; el.querySelector("#xi-ai").textContent = mode !== "ask" ? "Checked on this PC, no AI is asked" : !a ? "" : !a.ready ? "No AI connected: checking a text works without one" : a.here ? `${a.name} answers on this PC` : `${a.name} answers: the facts and your question go to it`; el.querySelector("#xi-files").disabled = !!state && !state.here; };
    ai(); return { state: ai, open: () => {} };
  };

  /* ═══ ODDS ═══ */
  PW.odds = () => {
    const el = pane("odds"); let info = null, day = 1; const on = new Map([["dry", null]]), ANTI = { dry: "rain", rain: "dry", calm: "windy", windy: "calm" };      // both at once would always be 0%
    el.innerHTML = `<form class="xi-form"><input type="text" id="xi-place" maxlength="80" autocomplete="off" aria-label="Place" placeholder="Place"><div class="xi-seg xi-days" role="group" aria-label="Day"></div><label class="xi-time">FROM <input type="time" id="xi-a" value="17:00" required></label><label class="xi-time">TO <input type="time" id="xi-b" value="20:00" required></label></form>
      <div class="xi-conds" role="group" aria-label="Conditions, up to three"></div><div class="xi-mid"><button type="button" class="cmd-btn xi-go" data-act="ask">COUNT THE RUNS</button></div>
      <div class="xi-out" aria-live="polite">${none("Choose a time and up to three conditions. BUCS counts how many runs of two weather models meet all of them at once.")}</div>
      <div id="xi-ofoot"></div>`;
    const out = el.querySelector(".xi-out"), days = () => { const n = new Date(); el.querySelector(".xi-days").innerHTML = [0, 1, 2, 3, 4, 5, 6].map(i => { const d = new Date(n.getFullYear(), n.getMonth(), n.getDate() + i); return `<button type="button" data-day="${i}" aria-pressed="${i === day}" title="${esc(d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" }))}">${i === 0 ? "TODAY" : d.toLocaleDateString("en-GB", { weekday: "short" }).toUpperCase()}</button>`; }).join(""); };
    const conds = () => { if (!info) return; el.querySelector(".xi-conds").innerHTML = Object.entries(info.kinds).map(([k, v]) => `<div class="xi-cond ${on.has(k) ? "on" : ""}"><button type="button" data-cond="${k}" aria-pressed="${on.has(k)}">${esc(cap(v.say))}</button>${v.fixed ? "" : `<input type="number" step="any" data-lim="${k}" value="${on.get(k) ?? v.limit}" aria-label="${esc(cap(v.say))}, limit in ${esc(v.unit)}"><span>${esc(v.unit)}</span>`}</div>`).join(""); };
    const fig = (v, u) => `${+(+v).toFixed(1)}${u === "%" ? "%" : " " + u}`;
    function sys(s, d, big) {
      const runs = [...s.runs].sort((a, b) => b[1] - a[1] || a[0][0] - b[0][0]), cols = s.n > 40 ? 17 : s.n > 25 ? 16 : 10;
      return `<div class="xi-sys ${big ? "big" : ""}"><div class="xi-sys-h"><b>${s.pct}%</b><span>${esc(s.name)}<small>${s.hit} of ${s.n} runs · read ${hm(s.read)}</small></span></div>
        <div class="xi-dots" style="--c:${cols}" role="img" aria-label="${s.hit} of ${s.n} runs meet it">${runs.map(r => `<i class="${r[1] ? "y" : ""}" title="${esc(r[0].map((v, i) => fig(v, d.conds[i].unit)).join(" · "))}"></i>`).join("")}</div>
        ${d.conds.map((c, i) => s.spread[i] ? `<p>${esc(cap(c.say))}: <b>${s.each[i]} of ${s.n}</b><small>eight in ten runs lie between ${fig(s.spread[i].low, c.unit)} and ${fig(s.spread[i].high, c.unit)}</small></p>` : "").join("")}</div>`;
    }
    function draw(d) {
      if (!d.ok) { out.innerHTML = bad(d.error); return; }
      out.innerHTML = `<div class="xi-verdict"><div class="xi-ring" style="--v:${d.pct}"><b>${d.pct}</b><small>percent</small></div><div><p class="xi-say">${esc(d.text)}</p><small>${esc(d.place)} · ${dm(d.start)}, ${hm(d.start)} to ${hm(d.end)}, by this device's clock · <a href="https://dynamical.org/catalog/" target="_blank" rel="noopener noreferrer">${esc(d.source)}</a>, ${esc(d.licence)}</small></div><button type="button" class="cmd-btn" data-act="keep" title="Goes into TRACK RECORD and settles itself">KEEP AS A PREDICTION</button></div>
        <div class="xi-systems n${d.systems.length}">${d.systems.map((s, i) => sys(s, d, !i)).join("")}</div>${d.silent.map(s => `<p class="xi-foot">${esc(s.name)}: ${esc(dot(s.why))}</p>`).join("")}`;
    }
    async function get() { const d = await load("/odds"); if (!d.ok) { out.innerHTML = bad(d.error); return; } const first = !info; info = d; if (first) conds(); el.querySelector("#xi-place").placeholder = d.home ? `Place (empty: ${d.home})` : "Place, like Pune"; el.querySelector("#xi-ofoot").innerHTML = foot(d.limit); if (d.last) draw(d.last); }
    async function ask() {
      const n = new Date(), at = (i, plus) => { const [h, m] = el.querySelector(i).value.split(":").map(Number); return new Date(n.getFullYear(), n.getMonth(), n.getDate() + day + plus, h || 0, m || 0).getTime() / 1000; };
      const a = at("#xi-a", 0); let b = at("#xi-b", 0); if (b <= a) b = at("#xi-b", 1);
      out.innerHTML = wait("Reading 82 runs of two weather centres. The first time for a region takes up to half a minute…"); const btn = q("odds", "[data-act=ask]"); btn.disabled = true;
      const r = await order("/odds", { place: el.querySelector("#xi-place").value, start: a < Date.now() / 1000 && Date.now() / 1000 < b ? Date.now() / 1000 : a, end: b, conds: [...on].map(([k, v]) => ({ kind: k, limit: v })) }); btn.disabled = false; draw(r); refresh();
    }
    el.addEventListener("submit", e => { e.preventDefault(); ask(); });
    el.addEventListener("input", e => { const k = e.target.dataset.lim; if (k) { const v = e.target.value === "" ? null : +e.target.value; if (on.has(k)) on.set(k, v); else if (on.size - on.has(ANTI[k]) < 3) { if (on.delete(ANTI[k])) { const o = el.querySelector(`[data-cond="${ANTI[k]}"]`); o.setAttribute("aria-pressed", "false"); o.parentElement.classList.remove("on"); } on.set(k, v); const c = e.target.closest(".xi-cond"); c.classList.add("on"); c.querySelector("button").setAttribute("aria-pressed", "true"); } } });
    el.addEventListener("click", async e => { const b = e.target.closest("button"); if (!b) return; const d = b.dataset;
      if (d.day) { day = +d.day; days(); } else if (d.act === "ask") ask();
      else if (d.cond) { if (on.has(d.cond)) { if (on.size > 1) on.delete(d.cond); } else { on.delete(ANTI[d.cond]); if (on.size >= 3) on.delete([...on.keys()][0]); const i = el.querySelector(`[data-lim="${d.cond}"]`); on.set(d.cond, i && i.value !== "" ? +i.value : null); } conds(); }
      else if (d.act === "keep") { b.disabled = true; const r = await order("/odds/keep"); b.textContent = r.ok ? "KEPT" : "NOT KEPT"; if (!log(r, `kept: ${esc((r.row || {}).text)}`, "Not kept")) b.title = r.error; refresh(); } });
    days(); get(); return { open: () => { days(); get(); } };
  };

  /* ═══ TRACK RECORD ═══ */
  const WORD = p => p < 5 ? "almost no chance" : p < 20 ? "very unlikely" : p < 45 ? "unlikely" : p < 55 ? "roughly even" : p < 80 ? "likely" : p < 95 ? "very likely" : "almost certain";
  PW.record = () => {
    const el = pane("record"); let d = null;
    el.innerHTML = `<form class="xi-form xi-pred"><input type="text" id="xi-pt" required pattern=".*\\S.*" maxlength="240" autocomplete="off" aria-label="Your prediction" placeholder="The parcel arrives, the train is on time, I finish the draft…"><label class="xi-slide"><span id="xi-pw"></span><input type="range" id="xi-pp" min="1" max="99" value="70" aria-label="How likely, in percent"></label><label class="xi-time">BY <input type="date" id="xi-pd" required></label><label class="xi-ck" title="Yours is written down first. BUCS is not told your number."><input type="checkbox" id="xi-duel"> BUCS TOO</label><button class="cmd-btn xi-go" type="submit">PREDICT</button></form><div class="xi-note" hidden></div>
      <div class="xi-who"></div><div class="xi-cols"><div><div class="xi-h">WAITING</div><div class="xi-list" id="xi-open"></div></div><div><div class="xi-h">SETTLED</div><div class="xi-list" id="xi-done"></div></div></div><div id="xi-rfoot"></div>`;
    const word = () => { const p = +el.querySelector("#xi-pp").value; el.querySelector("#xi-pw").innerHTML = `<b>${p}%</b> ${WORD(p)}`; };
    const iso = x => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`;
    const chart = w => { const X = v => 12 + v * .96, Y = v => 108 - v * .96; return `<svg class="xi-cal" viewBox="0 0 120 120" role="img" aria-label="How often it happened against what was said"><path d="M12 108H108M12 108V12" class="ax"/><path d="M12 108L108 12" class="id"/>${w.bands.filter(b => b.pct !== null).map(b => `<circle cx="${X(b.said)}" cy="${Y(b.pct)}" r="${Math.min(9, 2.5 + Math.sqrt(b.n))}"><title>Said ${b.said}% on average, happened ${b.pct}% (n=${b.n})</title></circle>`).join("")}<text x="108" y="117" text-anchor="end">SAID</text><text x="16" y="17">HAPPENED</text></svg>`; };
    const card = (k, w) => w.brier === undefined ? `<div class="xi-w"><div class="xi-ring" style="--v:${Math.round(100 * w.settled / d.min)}"><b>${w.settled}</b><small>of ${d.min}</small></div><div><b>${esc(w.name)}</b><p>${w.settled ? `${many(w.needs, "more settled prediction")} until anything is said.` : k === "weather" ? "Keep an answer from ODDS: it settles itself." : k === "bucs" ? "Tick BUCS TOO: it gives its own number." : "Predict something, then say what happened."}</p></div></div>`                       // eslint-disable-line no-undef
      : `<div class="xi-w done">${chart(w)}<div><b>${esc(w.name)}</b><p class="xi-big">${w.brier.toFixed(2)}<small>Brier score · 0 is perfect, 0.25 is a coin</small></p><p>${esc(w.say)}</p><p>Said ${w.said_pct}% on average, it happened ${w.happened_pct}%: ${esc(w.lean)}. ${many(w.settled, "prediction")}.</p></div></div>`;                       // eslint-disable-line no-undef
    const row = r => `<div class="xi-r ${r.happened === true ? "yes" : r.happened === false ? "no" : r.due_now ? "due" : ""}"><b>${r.p}%</b><span>${esc(r.text)}<small>${esc(r.name)} · ${r.happened === null ? `by ${dm(r.due)}` : `${r.happened ? "happened" : "did not happen"} · ${esc(r.by === "you" ? "you said so" : r.by)}`}${r.why ? " · " + esc(r.why) : ""}</small></span>
      <div class="xi-acts">${r.happened === null ? (r.auto && !r.due_now ? "<small>settles itself</small>" : `<button type="button" class="xi-b" data-set="1" data-id="${r.id}">HAPPENED</button>${r.due_now ? `<button type="button" class="xi-b" data-set="0" data-id="${r.id}">DID NOT</button>` : ""}`) + (r.due_now ? "" : `<button type="button" class="xi-b" data-back="${r.id}" title="Take it back. It stays in the count of taken-back ones.">✕</button>`) : `<button type="button" class="xi-b" data-set="${r.happened ? 0 : 1}" data-id="${r.id}" title="Correct what happened">CORRECT</button>`}</div></div>`;
    function draw(x) { if (!x.ok) { el.querySelector(".xi-who").innerHTML = bad(x.error); return; } d = x; el.querySelector(".xi-who").innerHTML = Object.entries(x.who).map(([k, w]) => card(k, w)).join("") + (x.duel.you !== undefined ? `<p class="xi-duel">HEAD TO HEAD, ${many(x.duel.n, "question")}: you ${x.duel.you.toFixed(2)}, BUCS ${x.duel.bucs.toFixed(2)}. Lower is better.</p>` : "");                       // eslint-disable-line no-undef
      el.querySelector("#xi-open").innerHTML = x.open.map(row).join("") || none("Nothing waits."); el.querySelector("#xi-done").innerHTML = x.done.map(row).join("") || none("Nothing settled yet."); el.querySelector("#xi-rfoot").innerHTML = foot(x.limit) + (x.open.length + x.done.length ? `<div class="xi-mid"><button type="button" class="xi-b" data-act="forget" data-own>DELETE ALL PREDICTIONS</button></div>` : ""); }
    const get = async () => draw(await load("/record"));
    el.addEventListener("input", word);
    el.addEventListener("submit", async e => { e.preventDefault(); const t = el.querySelector("#xi-pt"), day = el.querySelector("#xi-pd").value, n = el.querySelector(".xi-note"), duel = el.querySelector("#xi-duel").checked, b = el.querySelector(".xi-go"); if (!t.value.trim() || !day) return;
      b.disabled = true; n.hidden = false; n.innerHTML = duel ? wait("Yours is written down. Asking BUCS for its own number…") : ""; const [y, m, dd] = day.split("-").map(Number);
      const r = await order("/record", { text: t.value, p: +el.querySelector("#xi-pp").value, due: new Date(y, m - 1, dd, 23, 59).getTime() / 1000, duel }); b.disabled = false;
      if (log(r, r.ok ? `prediction kept: ${esc(r.row.text)}, ${r.row.p}%` : "", "Not kept")) { t.value = ""; n.innerHTML = r.bucs ? (r.bucs.ok ? `<p>You say ${r.row.p}%, BUCS says ${r.bucs.p}%. ${esc(r.bucs.why)}</p>` : bad("Yours is kept. " + dot(cap(r.bucs.error)))) : ""; n.hidden = !r.bucs; } else n.innerHTML = bad(r.error);
      get(); refresh(); });
    el.addEventListener("click", async e => { const b = e.target.closest("button"); if (!b) return; const s = b.dataset;
      if (s.set) { b.disabled = true; const r = await order(`/record/${s.id}/settle`, { happened: s.set === "1" }); if (!log(r, `settled: ${esc((r.row || {}).text)}`, "Not settled")) { const n = el.querySelector(".xi-note"); n.hidden = false; n.innerHTML = bad(r.error); } else el.querySelector(".xi-note").hidden = true; get(); refresh(); }
      else if (s.back) { const r = await order(`/record/${s.back}/back`); log(r, "prediction taken back", "Not taken back"); get(); }
      else if (s.act === "forget") sure(b, "DELETE ALL?", async () => { const r = await order("/record/forget"); log(r, `${many(r.gone || 0, "prediction")} deleted`, "Not deleted"); if (r.ok) el.querySelector(".xi-note").hidden = true; get(); refresh(); }); });                       // eslint-disable-line no-undef
    const t = new Date(); t.setDate(t.getDate() + 1); el.querySelector("#xi-pd").value = iso(t); el.querySelector("#xi-pd").min = iso(new Date()); word(); get(); return { open: get };
  };

  /* ═══ DAY PREMORTEM ═══ */
  PW.premortem = () => {
    const el = pane("premortem"); let d = null, day = "today", delay = 15, at = "", busy = 0;
    el.innerHTML = `<div class="xi-bar"><div class="xi-seg" role="group" aria-label="Day"><button type="button" data-day="today" aria-pressed="true">TODAY</button><button type="button" data-day="tomorrow" aria-pressed="false">TOMORROW</button></div><div class="xi-seg" role="group" aria-label="How late an appointment ends"><span>ENDS LATE BY</span>${[10, 15, 30, 60].map(m => `<button type="button" data-delay="${m}" aria-pressed="${m === 15}">${m} MIN</button>`).join("")}</div></div><div class="xi-out" aria-live="polite"></div>`;
    const out = el.querySelector(".xi-out");
    function draw() {
      const x = d, had = new Map([...out.querySelectorAll(".xi-ask")].map(f => [f.dataset.pair, f.querySelector("input").value])), nf = out.querySelector(".xi-need"), half = nf && [nf.parentElement.open, nf.querySelector("input").value, [...nf.querySelectorAll("input")].filter(i => i.checked).map(i => i.value)]; if (!x.ok) { out.innerHTML = bad(x.error); return; }
      if (!x.n) { out.innerHTML = none(`${esc(x.say)} ${x.linked ? "" : "Connect a calendar in CONNECTIONS HUB, or add an appointment in AGENDA."}`) + foot(x.limit); return; }
      const p = x.points.find(n => n.key === at) || x.points.find(n => x.top && n.key === x.top.key) || x.points[0], falls = new Map((p ? p.falls : []).map(f => [f.id, f.how])), a = Math.floor(Math.min(...x.events.map(e => e.start)) / 3600) * 3600, z = Math.ceil(Math.max(...x.events.map(e => e.end)) / 3600) * 3600, pc = t => (100 * (t - a) / (z - a)).toFixed(2);
      out.innerHTML = `<div class="xi-verdict ${x.top && x.top.n > 1 ? "hot" : ""}"><div class="xi-ring" style="--v:${x.top ? Math.round(100 * x.top.n / x.n) : 0}"><b>${x.top ? x.top.n : 0}</b><small>of ${x.n}</small></div><div><p class="xi-say">${esc(x.say)}</p>${x.do ? `<p class="xi-do"><b>DO THIS</b> ${esc(x.do)}</p>` : ""}<small>${x.sources.map(esc).join(" · ")} · ${hm(x.at)}${x.silent.map(s => " · " + esc(s)).join("")}</small></div></div>
        ${x.clash.map(c => `<div class="xi-no">${esc(dot(c))}</div>`).join("")}
        <div class="xi-cols xi-day"><div><div class="xi-h">TAKE ONE AWAY</div><div class="xi-list">${x.points.map(n => `<button type="button" class="xi-pt ${n === p ? "on" : ""}" data-pt="${esc(n.key)}" aria-pressed="${n === p}"><b>${n.n}</b><span>${esc(n.name)}<small>${esc(n.weak || n.why)}</small></span>${n.weak ? "<em>WEAK NOW</em>" : ""}</button>`).join("")}</div></div>
        <div><div class="xi-h">${p ? "WHAT HAPPENS THEN" : "THE DAY"}</div><div class="xi-gantt" style="--n:${Math.round((z - a) / 3600)}">${x.events.map(e => { const f = falls.get(e.id); return `<div class="xi-ev ${f ? "hit" : ""}"><span>${hm(e.start)} ${esc(e.title)}<small>${f ? esc(f) : e.flight ? "flight " + esc(e.flight) : e.online ? "online" : esc(e.place) || "no place, no link"}</small></span><div><i style="left:${pc(e.start)}%;width:${Math.max(1.5, pc(e.end) - pc(e.start))}%"></i></div></div>`; }).join("")}<div class="xi-axis"><small>${hm(a)}</small><small>${hm((a + z) / 2)}</small><small>${hm(z)}</small></div></div>
        ${p && p.key !== (x.top || {}).key ? `<p class="xi-do"><b>DO THIS</b> ${esc(p.do)}</p>` : ""}</div></div>
        ${x.ask.length ? `<div class="xi-h">UNKNOWN, AND NOT GUESSED</div><div class="xi-list">${x.ask.map(w => `<form class="xi-ask" data-pair="${esc(w.pair)}"><span>${esc(w.from)} to ${esc(w.to)}<small>${w.gap} min between them</small></span><input type="number" min="0" max="1440" aria-label="Minutes for this way" placeholder="min"><button class="xi-b" type="submit">SAVE</button></form>`).join("")}</div>` : ""}
        ${x.blank.length ? `<p class="xi-foot">Without a place or a link, so nothing is known about them: ${x.blank.map(esc).join(", ")}.</p>` : ""}
        <details class="xi-more"><summary>ADD SOMETHING THE DAY LEANS ON</summary><form class="xi-need"><input type="text" maxlength="60" autocomplete="off" aria-label="What they need" placeholder="The slides, the car, the passport…"><div class="xi-picks">${x.events.map(e => `<label class="xi-ck"><input type="checkbox" value="${e.id}"> ${esc(e.title.slice(0, 40))}</label>`).join("")}</div><button class="cmd-btn" type="submit">ADD</button></form>${x.needs.length ? `<div class="xi-picks">${x.needs.map(n => `<button type="button" class="xi-b" data-drop="${esc(n.id)}">✕ ${esc(n.name)}</button>`).join("")}</div>` : ""}</details>${foot(x.limit)}`;
      for (const f of out.querySelectorAll(".xi-ask")) f.querySelector("input").value = had.get(f.dataset.pair) || "";      // minutes typed for the other ways stay
      if (half) { const n = out.querySelector(".xi-need"); n.parentElement.open = half[0]; n.querySelector("input").value = half[1]; for (const i of n.querySelectorAll("input[type=checkbox]")) i.checked = half[2].includes(i.value); }
    }
    async function get() { const n = ++busy; if (!d) out.innerHTML = wait("Taking your day apart…"); const x = await load(`/premortem?day=${day}&delay=${delay}`); if (n !== busy) return; d = x; draw(); }
    const tell = r => { if (!r.ok) { const n = document.createElement("div"); n.innerHTML = bad(r.error); out.prepend(n); } };
    el.addEventListener("click", async e => { const b = e.target.closest("button"); if (!b) return; const s = b.dataset;
      if (s.day) { day = s.day; at = ""; d = null; el.querySelectorAll("[data-day]").forEach(x => x.setAttribute("aria-pressed", x === b)); get(); }
      else if (s.delay) { delay = +s.delay; el.querySelectorAll("[data-delay]").forEach(x => x.setAttribute("aria-pressed", x === b)); get(); }
      else if (s.pt) { at = s.pt; draw(); } else if (s.drop) { const r = await order(`/premortem/need/${s.drop}/drop`); await get(); tell(r); } });
    el.addEventListener("submit", async e => { e.preventDefault(); const f = e.target; const r = f.dataset.pair ? await order("/premortem/way", { pair: f.dataset.pair, minutes: f.querySelector("input").value === "" ? null : +f.querySelector("input").value }) : await order("/premortem/need", { name: f.querySelector("input[type=text]").value, events: [...f.querySelectorAll("input:checked")].map(c => c.value), day }); if (r.ok) { if (!f.dataset.pair) for (const i of f.querySelectorAll("input")) { if (i.type === "checkbox") i.checked = false; else i.value = ""; } at = r.id ? "own:" + r.id : at; await get(); } else tell(r); });
    get(); return { open: get };
  };

  /* ═══ PERSONAL NORMAL ═══ */
  PW.normal = () => {
    const el = pane("normal"); el.innerHTML = `<div class="xi-out" aria-live="polite">${wait("Reading what is usual…")}</div>`; const out = el.firstChild;
    const f = (v, u) => (Math.abs(v) >= 20 ? Math.round(v).toLocaleString("en-GB") : +(+v).toFixed(1)) + u;
    const spark = t => { if (t.length < 3) return ""; const lo = Math.min(...t), hi = Math.max(...t), k = hi - lo || 1; return `<svg class="xi-spark" viewBox="0 0 100 24" preserveAspectRatio="none" role="img" aria-label="The last seven days"><polyline points="${t.map((v, i) => `${(100 * i / (t.length - 1)).toFixed(1)},${(22 - 20 * (v - lo) / k).toFixed(1)}`).join(" ")}"/></svg>`; };
    function gauge(r) {
      if (!r.known) return `<div class="xi-g learn"><i style="width:${Math.round(100 * r.days / (r.days + r.needs))}%"></i></div>`;
      const lo = Math.min(r.low, r.now, 0 <= r.low ? r.low : 0), hi = Math.max(r.high, r.now), w = (hi - lo) || 1, x = v => (4 + 92 * (v - lo) / w).toFixed(1);
      return `<div class="xi-g"><i style="left:${x(Math.max(lo, r.low))}%;width:${(x(r.high) - x(Math.max(lo, r.low))).toFixed(1)}%" title="Usual: ${esc(f(Math.max(0, r.low), r.unit))} to ${esc(f(r.high, r.unit))}"></i><b style="left:${x(r.median)}%"></b><em style="left:${x(r.now)}%"></em></div>`;
    }
    function draw(d) {
      if (!d.ok) { out.innerHTML = bad(d.error); return; }
      if (!d.on) { out.innerHTML = `<div class="xi-verdict"><div><p class="xi-say">What is usual for you is nobody's business but yours, so this is off until you switch it on.${d.why ? " " + esc(dot(cap(d.why))) : ""}</p><small>Then BUCS notes one figure an hour for each of: processor, memory, disk, sending, receiving and the reply time of the internet. It stays on this PC for 120 days, is not shown to any AI, and you can delete it at any time.</small></div><button type="button" class="cmd-btn xi-go" data-do="on" data-own>SWITCH ON</button></div>${d.kept ? `<div class="xi-mid"><button type="button" class="xi-b" data-do="forget" data-own>DELETE WHAT WAS NOTED</button></div>` : ""}${foot(d.limit)}`; return; }
      out.innerHTML = `<div class="xi-verdict ${d.odd ? "hot" : ""}"><div class="xi-ring" style="--v:${Math.min(100, Math.round(100 * d.days / 28))}"><b>${d.days}</b><small>${d.days === 1 ? "day" : "days"}</small></div><div><p class="xi-say">${esc(d.say)}</p><small>Measured on this PC · ${hm(d.at)} · the bar is what is usual at this hour, the mark is now</small></div><button type="button" class="cmd-btn" data-do="off" data-own>SWITCH OFF</button></div>
        <div class="xi-norms">${d.rows.map(r => `<div class="xi-n ${r.odd ? "odd" : ""}"><div class="xi-n-h"><b>${esc(r.name)}</b><span>${esc(f(r.now, r.unit))}</span></div>${gauge(r)}<p>${esc(r.text)}</p>${spark(r.trail)}</div>`).join("")}</div><div class="xi-mid"><button type="button" class="xi-b" data-do="forget" data-own>DELETE EVERYTHING AND SWITCH OFF</button></div>${foot(d.limit)}`;
    }
    const get = async () => draw(await load("/normal"));
    el.addEventListener("click", async e => { const b = e.target.closest("[data-do]"); if (!b) return; const go = async () => { const r = await order("/normal/" + b.dataset.do, {}); log(r, { on: "personal normal is on", off: "personal normal is off", forget: `${(r.gone || 0).toLocaleString("en-GB")} figures deleted` }[b.dataset.do], "Not changed"); if (!r.ok) out.innerHTML = bad(r.error); else get(); refresh(); }; if (b.dataset.do === "forget") sure(b, "DELETE?", go); else go(); });
    get(); return { open: get, poll: get };
  };

  /* ═══ FIND ANYTHING ═══ */
  PW.find = () => {
    const el = pane("find"); let d = null, res = null, stop = null, here = null, later = 0;
    el.innerHTML = `<form class="xi-form"><input type="search" id="xi-fq" required pattern=".*\\S.*" maxlength="200" autocomplete="off" aria-label="What to find" placeholder="solar invoice January, “warranty two years”, the name of a person…"><button class="cmd-btn xi-go" type="submit">FIND</button></form><div class="xi-folders"></div><div class="xi-dirs" hidden></div><div class="xi-prog" hidden></div><div class="xi-out" aria-live="polite"></div><div id="xi-ffoot"></div>`;
    const out = el.querySelector(".xi-out"), mark = t => esc(t).replace(/\u0002/g, "<mark>").replace(/\u0003/g, "</mark>").replace(/\n/g, "<br>");
    const LEFT = { private: "private by name", picture: "with pictures only", scan: "scanned, so without text", pdf: "in PDF, which needs the add-on “Open PDF files”", cloud: "only in the cloud", big: "over 25 MB", bad: "not readable", empty: "without text" };
    function draw() {
      if (!d.ok) { out.innerHTML = bad(d.error); el.querySelector("form").hidden = true; return; }
      clearTimeout(later); if (el.querySelector(".xi-folders .sure")) later = setTimeout(draw, 1000);      // a question stands there: it is not wiped away
      else el.querySelector(".xi-folders").innerHTML = d.folders.map(f => `<span class="xi-fold" title="${esc(f.path)}">${esc(f.name)} <small>${many(f.files || 0, "file")}</small><button type="button" data-own data-leave="${esc(f.path)}" aria-label="Take ${esc(f.name)} away" title="Take this folder away, with everything read from it">✕</button></span>`).join("") + `<button type="button" class="xi-b" data-act="pick" aria-expanded="${!el.querySelector(".xi-dirs").hidden}">+ A FOLDER</button>` + (d.folders.length ? `<button type="button" class="xi-b" data-act="look" ${d.run.busy ? "disabled" : ""}>LOOK FOR CHANGES</button><button type="button" class="xi-b" data-act="forget" data-own>DELETE THE INDEX</button>` : "");                       // eslint-disable-line no-undef
      const r = d.run, p = el.querySelector(".xi-prog"); p.hidden = !r.busy; p.innerHTML = r.busy ? `<div class="xi-g learn"><i style="width:${r.all ? Math.round(100 * r.done / r.all) : 3}%"></i></div><small>${esc(cap(r.step || "starting"))}${r.all ? `: ${r.done.toLocaleString("en-GB")} of ${r.all.toLocaleString("en-GB")}` : ""}${r.file ? " · " + esc(r.file) : ""}</small><button type="button" class="xi-b" data-act="stop">STOP</button>` : "";
      const left = Object.entries(d.left).map(([k, n]) => `${n.toLocaleString("en-GB")} ${LEFT[k] || k}`).join(" · ");
      el.querySelector("#xi-ffoot").innerHTML = (d.folders.length ? `<p class="xi-foot">${many(d.files, "file")}, ${many(d.passages, "passage")}${d.meaning ? `, ${d.meaning.toLocaleString("en-GB")} also found by meaning` : ". By words only: with an embedding model from MODEL LIBRARY (nomic-embed-text) also by meaning"}.${left ? ` Left out: ${esc(left)}.` : ""}${d.why ? " " + esc(dot(d.why)) : ""} All of it stays on this PC.</p>` : d.why ? `<p class="xi-foot">${esc(dot(cap(d.why)))}</p>` : "") + foot(d.limit);                       // eslint-disable-line no-undef
      if (!res) out.innerHTML = d.folders.length ? "" : `<div class="xi-start"><p>Pick the folders BUCS may read. Nothing is read before.</p><div class="xi-picks">${d.usual.map(u => `<button type="button" class="cmd-btn" data-pick="${esc(u.path)}" data-own>${esc(u.name.toUpperCase())}</button>`).join("")}<button type="button" class="cmd-btn" data-act="pick">ANOTHER FOLDER</button></div><small>Never read: BUCS's own files, hidden and system folders, and files whose name says password, key, passport or similar. A list of passwords with an ordinary name can slip through: do not pick its folder.</small></div>`;
      if (d.run.busy && !stop && seen) { stop = window.bucsLine ? window.bucsLine.watch(B + "/find", 2, x => { if (x && x.ok) { d = x; draw(); } }) : null; } else if ((!d.run.busy || !seen) && stop) { stop(); stop = null; refresh(); }
    }
    function hits(r) {
      res = r; if (!r.ok) { out.innerHTML = bad(r.error); return; }
      out.innerHTML = r.hits.length ? `<div class="xi-h">${many(r.hits.length, "PASSAGE", "PASSAGES")} · ${r.ms} MS${r.model ? " · WORDS AND MEANING" : ""}</div><div class="xi-hits">${r.hits.map(h => `<article class="xi-hit"><header><b>${esc(h.name)}</b><small>${esc([h.where, h.folder, dm(h.changed)].filter(Boolean).join(" · "))}</small></header><p>${mark(h.mark)}</p><footer><small>${{ words: "found by its words", meaning: "found by meaning", both: "words and meaning" }[h.by]}</small><button type="button" class="xi-b" data-show="${h.id}" title="Open its folder on this PC">SHOW THE FILE</button><button type="button" class="xi-b" data-copy="${h.id}">COPY</button></footer></article>`).join("")}</div>` : none(`Nothing about “${esc(r.q)}” in ${many(r.files, "file")}.`);                       // eslint-disable-line no-undef
    }
    async function browse(p) { here = await load("/find/dirs?path=" + encodeURIComponent(p)); const b = el.querySelector(".xi-dirs"); b.hidden = false; b.innerHTML = !here.ok ? bad(here.error) : `<div class="xi-dirs-h"><button type="button" class="xi-b" data-dir="${esc(here.up)}" ${here.path ? "" : "disabled"}>◀ UP</button><span>${esc(here.path || "Where should BUCS look?")}</span>${here.path ? `<button type="button" class="cmd-btn" data-pick="${esc(here.path)}" data-own ${here.can ? "" : "disabled"} title="${esc(here.why || "")}">SEARCH THIS FOLDER</button>` : ""}<button type="button" class="xi-b" data-act="shut" aria-label="Close">✕</button></div><div class="xi-picks">${here.dirs.map(x => `<button type="button" class="xi-b" data-dir="${esc(x.path)}">${esc(x.name)}</button>`).join("") || "<small>No folders in here.</small>"}</div>`; draw(); }
    const get = async () => { d = await load("/find"); if (d.ok && d.last && !res) hits(d.last); draw(); };
    el.addEventListener("submit", async e => { e.preventDefault(); const v = el.querySelector("#xi-fq").value.trim(); if (!v) return; out.innerHTML = wait("Searching…"); hits(await order("/find", { q: v })); });
    el.addEventListener("click", async e => { const b = e.target.closest("button"); if (!b) return; const s = b.dataset;
      if (s.pick) { b.disabled = true; const r = await order("/find/folder", { path: s.pick }); if (log(r, "folder added, reading it now", "Folder not added")) { el.querySelector(".xi-dirs").hidden = true; res = null; } else { const n = el.querySelector(".xi-dirs"); n.hidden = false; n.insertAdjacentHTML("beforeend", bad(r.error)); b.disabled = false; return; } get(); refresh(); }
      else if ("dir" in s) browse(s.dir); else if (s.act === "pick") browse(""); else if (s.act === "shut") { el.querySelector(".xi-dirs").hidden = true; draw(); }
      else if (s.leave) sure(b, "TAKE AWAY?", async () => { const r = await order("/find/leave", { path: s.leave }); log(r, "folder taken away", "Not taken away"); res = null; get(); refresh(); });
      else if (s.act === "look" || s.act === "stop") { const r = await order("/find/" + s.act); log(r, s.act === "look" ? "looking for changed files" : "stopped", "Not done"); get(); }
      else if (s.act === "forget") sure(b, "DELETE?", async () => { const r = await order("/find/forget"); log(r, "the index is deleted", "Not deleted"); res = null; get(); refresh(); });
      else if (s.show) { const r = await order("/find/show-" + s.show); b.textContent = r.ok ? "FOLDER OPENS" : "NOT THERE"; }
      else if (s.copy) { const h = res.hits.find(x => x.id === +s.copy); navigator.clipboard.writeText(`${h.text}\n(${h.name}${h.where ? ", " + h.where : ""})`).then(() => { b.textContent = "COPIED"; }, () => { b.textContent = "NOT ALLOWED"; }); } });
    get(); return { open: () => { res = null; get(); }, rest: () => { if (stop) { stop(); stop = null; } }, wake: get };
  };

  /* ═══ RIVAL EXPLANATIONS ═══ */
  PW.rivals = () => {
    const el = pane("rivals"); let d = null, at = "", says = "", work = "";
    const SIGN = { "+": ["fits", "+"], "-": ["speaks against", "−"], "--": ["speaks strongly against", "− −"], "0": ["says nothing", "·"], "?": ["open", "?"] }, NEXT = { "?": "+", "+": "-", "-": "--", "--": "0", "0": "?" };
    el.innerHTML = `<form class="xi-form"><input type="text" id="xi-rq" required pattern=".*\\S.*" maxlength="200" autocomplete="off" aria-label="What do you want explained" placeholder="Why did sales drop, why is the kitchen cold, why is the internet slow?"><button class="cmd-btn xi-go" type="submit">COMPARE EXPLANATIONS</button></form><div class="xi-boards xi-picks"></div><div class="xi-out" aria-live="polite"></div><div id="xi-hfoot"></div>`;
    const out = el.querySelector(".xi-out"), board = () => d.boards.find(b => b.id === at) || d.boards[0];
    function draw() {
      if (!d.ok) { out.innerHTML = bad(d.error); return; }
      const b = board(), had = b && b.id === out.dataset.of ? [...out.querySelectorAll("[data-add] input")].map(i => [i.closest("form").dataset.add, i.value, i === document.activeElement && [i.selectionStart, i.selectionEnd]]) : [];      // half a sentence stays, at its own question
      out.dataset.of = b ? b.id : ""; el.querySelector(".xi-boards").innerHTML = d.boards.length ? d.boards.map(x => `<button type="button" class="xi-b" data-board="${x.id}" aria-pressed="${x === b}">${esc(x.q.slice(0, 48))}</button>`).join("") : d.examples.map(x => `<button type="button" class="xi-b" data-try="${esc(x)}">${esc(x)}</button>`).join("");
      el.querySelector("#xi-hfoot").innerHTML = foot(d.limit);
      if (!b) { out.innerHTML = (says ? bad(says) : "") + none("Ask why. Two questions are answered from measured figures at once: slow internet and a slow PC. For others you or the AI write the explanations."); return; }
      const r = b.result, top = Math.max(1, ...Object.values(r.sums)), hs = b.hyps, ai = state && state.ai && state.ai.ready;
      out.innerHTML = `${work ? wait(work) : ""}${says ? bad(says) : ""}<div class="xi-verdict"><div><p class="xi-say">${esc(r.say)}</p>${r.check ? `<p class="xi-do"><b>THE ONE CHECK</b> ${esc(r.check)}</p>` : ""}${r.rests ? `<p>${esc(r.rests)}</p>` : ""}<small>${esc(r.note)}</small></div><div class="xi-acts">${b.busy || work ? "" : `<button type="button" class="cmd-btn" data-act="fill" ${ai && (r.open || !hs.length) ? "" : "disabled"} title="${!ai ? "No AI is connected" : r.open || !hs.length ? "A cell that is set stays as it is" : "No cell is open"}">${hs.length ? "AI: FILL OPEN CELLS" : "AI: PROPOSE EXPLANATIONS"}</button>`}<button type="button" class="xi-b" data-act="remove">REMOVE</button></div></div>
        ${hs.length || b.ev.length ? `<div class="xi-m-w"><table class="xi-m" style="--h:${hs.length}"><thead><tr><th scope="col">EVIDENCE</th>${hs.map(h => `<th scope="col" class="${r.order[0] === h.id && r.sums[h.id] < (r.sums[r.order[1]] ?? 1e9) ? "lead" : ""}"><span><i>${h.id}</i>${esc(h.text)}</span><div class="xi-against"><i style="width:${Math.round(100 * r.sums[h.id] / top)}%"></i></div><small>${r.sums[h.id]} against</small><button type="button" class="xi-x" data-droph="${h.id}" aria-label="Take this explanation away">✕</button></th>`).join("")}</tr></thead>
        <tbody>${b.ev.map(x => `<tr class="${r.same.includes(x.id) ? "dull" : ""}${r.pillars.includes(x.id) ? " pillar" : ""}"><th scope="row"><i>${x.id}</i><span>${esc(x.text)}<small>${esc(x.source)} · ${hm(x.at)}${r.same.includes(x.id) ? " · says the same of all, so it decides nothing" : r.pillars.includes(x.id) ? " · the result rests on this" : ""}</small></span><button type="button" class="xi-x" data-trust="${x.id}" aria-pressed="${x.good}" title="${x.good ? "Counts fully. Press if you doubt the source" : "Counts half, because you doubt the source"}">${x.good ? "FULL" : "HALF"}</button><button type="button" class="xi-x" data-drope="${x.id}" aria-label="Take this evidence away">✕</button></th>${hs.map(h => { const c = x.cells[h.id] || "?"; return `<td data-l="${h.id}"><button type="button" class="xi-c c${{ "+": "p", "-": "n", "--": "nn", "0": "z", "?": "q" }[c]}" data-e="${x.id}" data-h="${h.id}" data-v="${c}" aria-label="${x.id}, ${esc(h.text)}: ${SIGN[c][0]}" title="${cap(SIGN[c][0])}${x.mine.includes(h.id) ? ", set by you" : ""}. Press to change">${SIGN[c][1]}</button></td>`; }).join("")}</tr>`).join("")}</tbody></table></div>` : ""}
        <div class="xi-key">${["+", "-", "--", "0", "?"].map(k => SIGN[k]).map(([t, s]) => `<span><b>${s}</b> ${t}</span>`).join("")}</div>
        <div class="xi-cols"><form class="xi-form" data-add="explanation"><input type="text" required maxlength="140" autocomplete="off" aria-label="Another explanation" placeholder="Another explanation"><button class="xi-b" type="submit">ADD</button></form><form class="xi-form" data-add="evidence"><input type="text" required maxlength="200" autocomplete="off" aria-label="More evidence" placeholder="Something you know or saw"><button class="xi-b" type="submit">ADD</button></form></div>`;
      for (const [k, v, f] of had) { const i = out.querySelector(`[data-add="${k}"] input`); if (i) { i.value = v; if (f) { i.focus({ preventScroll: true }); i.setSelectionRange(...f); } } }
    }
    const put = r => { says = r.ok ? "" : r.error; if (r.board) { const i = d.boards.findIndex(b => b.id === r.board.id); if (i < 0) d.boards.unshift(r.board); else d.boards[i] = r.board; at = r.board.id; } draw(); };
    const get = async () => { d = await load("/rivals"); at = at || ""; draw(); };
    async function make(t) { if (d && d.ok && board()) { work = "Reading the evidence…"; draw(); } else out.innerHTML = wait("Reading the evidence…"); const r = await order("/rivals", { question: t }); work = ""; put(r); if (!state) await refresh(); if (r.ok && !r.board.hyps.length && state && state.ai && state.ai.ready) fill(); refresh(); return r.ok; }
    async function fill() { const b = board(); work = b.hyps.length ? "The AI judges the open cells…" : "The AI looks for explanations…"; draw(); const r = await order(`/rivals/${b.id}/fill`); work = ""; put(r); }
    el.addEventListener("submit", async e => { e.preventDefault(); const i = e.target.querySelector("input"), v = i.value.trim(); if (!v) return; if (e.target.dataset.add) { const k = e.target.dataset.add, r = await order(`/rivals/${board().id}/${k}`, { text: v }), n = out.querySelector(`[data-add="${k}"] input`); if (r.ok && n) n.value = ""; put(r); } else { i.value = ""; if (!await make(v) && !i.value) i.value = v; } });
    el.addEventListener("click", async e => { const b = e.target.closest("button"); if (!b) return; const s = b.dataset, id = d && d.ok && board() && board().id;
      if (s.try) make(s.try); else if (s.board) { at = s.board; says = ""; draw(); } else if (s.act === "fill") { b.disabled = true; fill(); }
      else if (s.act === "remove") sure(b, "REMOVE?", async () => { const r = await order(`/rivals/${id}/remove`, {}); if (r.ok) { at = ""; get(); refresh(); } else put(r); });
      else if (s.e) { put(await order(`/rivals/${id}/cell`, { e: s.e, h: s.h, v: NEXT[s.v] })); const n = el.querySelector(`[data-e="${s.e}"][data-h="${s.h}"]`); if (n) n.focus({ preventScroll: true }); }
      else if (s.trust) put(await order(`/rivals/${id}/trust`, { e: s.trust })); else if (s.drope) put(await order(`/rivals/${id}/drop`, { e: s.drope })); else if (s.droph) put(await order(`/rivals/${id}/drop`, { h: s.droph })); });
    get(); return { open: () => { at = ""; get(); }, state: () => { if (d && d.ok) draw(); } };
  };

  // ── the section ──
  function sure(b, t, go) { if (b.dataset.sure === "1") { b.dataset.sure = ""; b.classList.remove("sure"); b.disabled = true; return go(); } const was = b.textContent; b.dataset.sure = "1"; b.textContent = t; b.classList.add("sure"); setTimeout(() => { if (b.isConnected) { b.dataset.sure = ""; b.textContent = was; b.classList.remove("sure"); } }, 3000); }
  function lines(d) {
    if (!d || !d.powers) { if (d && d.error) box.querySelector("#xi-sub").textContent = dot(cap(d.error)); return; }
    state = d; for (const [k, p] of Object.entries(d.powers)) { const t = box.querySelector(`[data-power="${k}"]`), l = t.querySelector("small"); l.textContent = p.line; t.classList.toggle("live", !!p.on); t.classList.toggle("alert", !!(p.odd || p.due)); }
    for (const v of Object.values(PW)) if (v.state) v.state();
  }
  const refresh = async () => lines(await load(""));
  function show(k, by) {
    if (!PW[k]) return; const old = PW[cur]; if (old && old.rest) old.rest(); const again = cur === k; cur = k;
    for (const [n] of P) { pane(n).hidden = n !== k; const t = box.querySelector(`[data-power="${n}"]`); t.setAttribute("aria-selected", n === k); t.tabIndex = n === k ? 0 : -1; }
    try { localStorage.setItem("bucs.intelligence", k); } catch (e) {}
    if (typeof PW[k] === "function") PW[k] = PW[k](); else if ((by || !again) && PW[k].open) PW[k].open();
  }
  box.querySelector(".xi-tiles").addEventListener("click", e => { const b = e.target.closest("[data-power]"); if (b) show(b.dataset.power); });
  box.querySelector(".xi-tiles").addEventListener("keydown", e => { const i = P.findIndex(p => p[0] === cur), n = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: P.length - 1 }[e.key]; if (n === undefined) return; e.preventDefault(); const k = P[(n + P.length) % P.length][0]; show(k); box.querySelector(`[data-power="${k}"]`).focus({ preventScroll: true }); });
  addEventListener("bucs-msg", e => { const m = e.detail || {}; if (m.type === "intelligence" && PW[m.what]) { if (m.show || cur === m.what && seen) show(m.what, true); if (seen) refresh(); } });      // said aloud: its pane opens. Work in the background never changes the pane
  let stop = null, slow = 0;
  const eye = on => {                                                                       // nothing is asked while nobody looks
    if (on === seen) return; seen = on;
    if (on) { if (!cur) { let k = "proof"; try { k = localStorage.getItem("bucs.intelligence") || k; } catch (e) {} show(PW[k] ? k : "proof"); } else if (PW[cur].wake) PW[cur].wake();
      if (window.bucsLine) stop = window.bucsLine.watch(B, 60, d => lines(d)); else refresh(); slow = setInterval(() => { if (!document.hidden && PW[cur] && PW[cur].poll) PW[cur].poll(); }, 60000); }
    else { if (stop) stop(); stop = null; clearInterval(slow); if (PW[cur] && PW[cur].rest) PW[cur].rest(); }
  };
  if ("IntersectionObserver" in window) new IntersectionObserver(es => eye(es[es.length - 1].isIntersecting), { rootMargin: "200px" }).observe(box); else eye(true);
  window.Intelligence = { show, refresh };
})();
