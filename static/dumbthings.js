/* v11 · EVERYDAY THINGS (dumbthings.py): what is not smart gets a remote, a watched plug, a read meter, a label and its chores.
   Left all things, right the one that is chosen. Nothing here is guessed: an estimate says so, and an infrared order is "sent", never "done". */
(function () {
  "use strict";
  const box = document.getElementById("things-mount"); if (!box) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = (n, w, ws) => `${n} ${+n === 1 ? w : ws || w + "s"}`, two = n => String(n).padStart(2, "0");
  const clock = t => { const d = new Date(t * 1000); return `${two(d.getHours())}:${two(d.getMinutes())}`; };
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const date = t => { const d = new Date(t * 1000); return `${d.getDate()} ${MON[d.getMonth()]}`; };
  const when = t => new Date(t * 1000).toDateString() === new Date().toDateString() ? `today ${clock(t)}` : `${date(t)} ${clock(t)}`;
  const span = s => { const m = Math.round(s / 60); return m < 60 ? num(m, "minute") : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`; };
  const watt = w => w >= 1000 ? `${(w / 1000).toFixed(2)} kW` : `${w >= 100 ? Math.round(w) : +w.toFixed(1)} W`;
  const link = u => (typeof safeHttpUrl === "function" ? safeHttpUrl(u) : /^https?:\/\/[^\s"'<>\\`]+$/i.test(u || "") ? u : null);          // eslint-disable-line no-undef
  const order = async (url, body) => { try { const r = await bucsOrder(url, body); return !r.ok && /^HTTP \d/.test(r.error || "") ? { ...r, error: "BUCS could not do it." } : r; } catch (e) { return { ok: false, error: "BUCS does not answer." }; } };      // eslint-disable-line no-undef
  const send = (path, body) => order("/api/things" + path, body);
  const note = (n, t) => { if (typeof orderNote === "function") orderNote(n, t); };                                                          // eslint-disable-line no-undef
  const see = el => { if (typeof goSee === "function") goSee(el); else el.scrollIntoView({ block: "center" }); };                            // eslint-disable-line no-undef
  const I = {
    ac: "M3 5h18v7H3zM6 9h12M7 16c0 2-2 2-2 4M12 16v4M17 16c0 2 2 2 2 4", fan: "M12 12m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0M12 10c-1-7 6-7 5-2-.5 2-3 2-3.200 3M14 13c7 1 5 7 1 6-2-1-1-3-1.500-4M10 13c-6 4-9-2-5-4 2-1 3 1 5 2",
    tv: "M3 5h18v12H3zM8 21h8M12 17v4", audio: "M7 3h10v18H7zM12 14m-3 0a3 3 0 1 0 6 0a3 3 0 1 0-6 0M12 7v.01", washer: "M4 3h16v18H4zM12 14m-4.500 0a4.500 4.500 0 1 0 9 0a4.500 4.500 0 1 0-9 0M7 6h2M8 14c2-2 5 2 8 0",
    fridge: "M6 2h12v20H6zM6 9h12M9 5v2M9 12v4", iron: "M3 17h18c0-6-3-9-8-9H9M3 17c0-4 3-6 7-6h8M9 8h8", heater: "M4 6h16v12H4zM8 6v12M12 6v12M16 6v12M6 18v3M18 18v3", cooker: "M4 4h16v17H4zM4 9h16M8 6.500v.01M12 6.500v.01M16 6.500v.01M7 12h10v6H7z",
    geyser: "M7 3h10v13a5 5 0 0 1-10 0zM10 21v-2M14 21v-2M12 7v5", light: "M9 18h6M10 21h4M12 3a6 6 0 0 0-3.500 10.900c.6.500 1 1.200 1 2.100h5c0-.9.4-1.600 1-2.100A6 6 0 0 0 12 3z", pump: "M4 18h16M7 18V9h7v9M14 12h4V7M7 12H4V7",
    gas: "M12 3c1 4 5 5 5 10a5 5 0 0 1-10 0c0-2 1-3 2-4 0 2 1 2 2 2 1-2 0-5 1-8z", medical: "M9 3h6v6h6v6h-6v6H9v-6H3V9h6z", door: "M6 3h12v18H6zM14.500 12v.01M3 21h18", alarm: "M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4",
    purifier: "M6 3h12v18H6zM9 7h6M9 10h6M9 13h6", computer: "M4 5h16v10H4zM2 19h20", charger: "M8 3v5M16 3v5M6 8h12v4a6 6 0 0 1-12 0zM12 18v4", meter: "M4 4h16v16H4zM7 8h10v4H7zM10 8v4M14 8v4M8 16h8", other: "M12 3l8 4.500v9L12 21l-8-4.500v-9zM4 7.500l8 4.500 8-4.500M12 12v9" };
  const icon = l => `<svg class="th-i" viewBox="0 0 24 24" aria-hidden="true"><path d="${I[l] || I.other}"/></svg>`;
  const btn = (act, text, more = "", cls = "") => `<button type="button" class="cmd-btn ${cls}" data-a="${act}" ${more}>${text}</button>`;
  const chip = (act, text, more = "", cls = "") => `<button type="button" class="th-b ${cls}" data-a="${act}" ${more}>${text}</button>`;
  const opts = (rows, v) => rows.map(([k, t]) => `<option value="${esc(k)}"${String(k) === String(v) ? " selected" : ""}>${esc(t)}</option>`).join("");

  box.innerHTML = `<div class="bs-card ft-card th-card"><div class="ft-head"><div class="ft-head-txt"><div class="ft-kicker">NOT SMART, STILL CONNECTED · KEPT ON THIS PC</div><div class="bs-title">EVERYDAY THINGS</div>
      <div class="bs-sub" id="th-sub" role="status">One moment…</div></div><div class="ft-actions">${btn("new", "ADD A THING", "", "th-main")}${btn("boxes", "INFRARED BOXES")}${btn("sheet", "PRINT LABELS")}</div></div>
    <div class="ft-stats th-stats" id="th-stats"></div><div class="th-due" id="th-due" hidden></div>
    <div class="th-two"><div class="th-left"><div class="th-grid" id="th-grid"></div><div class="th-news" id="th-news"></div></div><div class="th-desk" id="th-desk"></div></div></div>`;
  const $ = i => box.querySelector("#th-" + i);
  let d = null, cur = "", tab = "card", mode = "", busy = "", say = null, only = "", plugs = null, label = null, photo = null, edit = false, found = null;
  const T = id => d && d.things.find(t => t.id === id), R = t => t && t.remote ? d.remotes.find(r => r.id === t.remote) : null;

  /* ── asking once more, in place ── */
  function sure(what, why, yes = "YES, DO IT") {
    const at = $("desk");
    return new Promise(done => {
      at.querySelectorAll(".th-sure").forEach(x => x.remove());
      const s = document.createElement("div"); s.className = "th-sure"; s.setAttribute("role", "alertdialog"); s.setAttribute("data-own", "");      // a person's own click: no agent presses it (dashhands.js)
      s.innerHTML = `<b>${esc(what.charAt(0).toUpperCase() + what.slice(1))}?</b><span>${esc(why)}</span><div>${btn("", esc(yes), 'data-y="1"')}${btn("", "NO", 'data-y=""')}</div>`;
      s.addEventListener("click", e => { const b = e.target.closest("[data-y]"); if (!b) return; e.stopPropagation(); s.remove(); done(!!b.dataset.y); });
      at.prepend(s); see(s); s.querySelector('[data-y=""]').focus({ preventScroll: true });
    });
  }
  // what was typed or chosen in a form and not sent yet
  let sent = "";
  const typed = () => [...$("desk").querySelectorAll("form input:not([type=file]), form textarea, form select")].filter(i => i.matches("select") ? i.selectedIndex !== Math.max(0, [...i.options].findIndex(o => o.defaultSelected)) : i.value !== i.defaultValue);
  /* one order with its question, its answer under the buttons, and the list read again */
  async function go(path, body, done) {
    const key = path + JSON.stringify(body || {}); if (busy === key) return { ok: false }; busy = key; const mine = sent;
    tell("One moment…");
    let r = await send(path, body);
    if (r.ask) { busy = ""; tell(""); if (await sure(r.what || "keep it", r.what ? `BUCS asks because ${r.why}.` : r.why)) { tell("One moment…"); r = await send(path, { ...body, yes: true }); } else { tell("Nothing was done."); return { ok: false }; } }
    busy = ""; tell(r.ok ? r.say || done || "" : r.error || "It did not work.", !r.ok);
    const rest = typed().filter(i => i.form.dataset.form !== mine).map(i => [i.dataset.k, i.value]);                                  // half a line in another field of the same card
    await load(r.ok); for (const [k, v] of rest) { const n = $("desk").querySelector(`[data-k="${k}"]`); if (n) n.value = v; }      // refused: everything typed stays
    return r;
  }
  function tell(t, bad) { say = t ? { t, bad } : null; const p = box.querySelector(".th-say"); if (p) { p.textContent = t || ""; p.classList.toggle("bad", !!bad); p.hidden = !t; } else if (t && bad) note("EVERYDAY THINGS", t); }

  /* ── the list ── */
  function spark(line, cls = "") {
    const v = line.map(x => x[1]), top = Math.max(5, ...v.filter(x => x != null)); let p = "", pen = false;
    v.forEach((x, i) => { if (x == null) { pen = false; return; } p += `${pen ? "L" : "M"}${(i / (v.length - 1) * 240).toFixed(1)} ${(46 - x / top * 42).toFixed(1)}`; if (!pen && v[i + 1] == null) p += "h1.500"; pen = true; });
    return `<svg class="th-line ${cls}" viewBox="0 0 240 48" preserveAspectRatio="none" role="img" aria-label="Power in the last 24 hours, at most ${esc(watt(top))}"><path class="z" d="M0 46H240"/><path d="${p}"/></svg>`;
  }
  const is = t => t.load !== "other" ? t.what : t.meter ? { electricity: "electricity meter", water: "water meter", gas: "gas meter", other: "meter" }[t.meter.kind] : "a thing at home";
  function tile(t) {
    const p = t.power, r = R(t), m = t.meter, last = m && m.readings.length ? m.readings[m.readings.length - 1] : null;
    const line = p ? `<b>${p.w == null ? "no reading" : watt(p.w)}</b> ${esc(p.says)}` : last ? `<b>${last.v} ${esc(m.unit)}</b> on ${date(last.t)}` : r && r.ac ? `<b>${r.ac.state.on ? `${r.ac.state.temp} °C` : "off"}</b> ${r.ac.sent ? `sent ${when(r.ac.sent)}` : "not used yet"}` : r && (d.full || t.load !== "ac") ? `Remote with ${num(r.buttons.length, "button")}` : t.next || m && !d.full ? "" : t.place ? esc(is(t)) : "Give it a remote, a plug or a chore.";
    const n = t.next;
    return `<button type="button" class="th-t ${cur === t.id ? "on" : ""} ${p && p.phase === "run" ? "run" : ""}" data-a="open" data-id="${t.id}" aria-pressed="${cur === t.id}">${icon(m && t.load === "other" ? "meter" : t.load)}<span class="th-tt"><strong>${esc(t.name)}</strong><em>${esc(t.place || is(t))}</em></span>
      ${line ? `<span class="th-tl"${p || last ? " data-stays" : ""}>${line}</span>` : ""}${n ? `<span class="th-tn ${n.state}">${esc(n.what)} · ${esc(n.says)}</span>` : ""}${p && p.line && p.line.some(x => x[1] != null) ? spark(p.line) : ""}</button>`;
  }
  function draw(force) {
    if (!d) return;
    const run = d.running.length, places = [...new Set(d.things.map(t => t.place).filter(Boolean))];
    $("sub").textContent = !d.things.length ? "Remote controls, plugs, meters and chores of the things at home that have no app" : `${num(d.things.length, "thing")}${run ? ` · ${run === 1 ? `${(T(d.running[0]) || {}).name} is running` : `${run} running`}` : ""}${d.due.length ? ` · ${num(d.due.length, "chore")} due` : " · nothing is due"}`;
    const st = (f, v, t, cls = "") => `<button type="button" class="ft-stat ${only === f && f ? "on" : ""} ${cls}" data-a="only" data-f="${f}" aria-pressed="${only === f}"><b>${v}</b><span>${t}</span></button>`;
    $("stats").innerHTML = st("", d.things.length, "ALL THINGS", "ok") + st("due", d.due.length, "CHORES DUE", d.due.length ? "med" : "ok") + st("remote", d.remotes.length, "REMOTES", "ok") + st("power", d.watts == null ? "–" : watt(d.watts), "MEASURED NOW", "ok") + st("today", d.today == null ? "–" : `${d.today} kWh`, "TODAY, THESE PLUGS", "ok") + st("meter", d.things.filter(t => t.meter).length, "METERS", "ok");
    const due = $("due"); due.hidden = !d.due.length;
    due.innerHTML = d.due.slice(0, 4).map(x => `<div class="th-d"><span><b>${esc(x.name)}</b> ${esc(x.what)} <em>${esc(x.says)}</em></span>${d.full ? chip("done", "DONE", `data-id="${x.id}" data-job="${x.job}"`, "good") : ""}</div>`).join("");
    const f = { due: t => d.due.some(x => x.id === t.id), remote: t => t.remote, power: t => t.watched, today: t => t.watched, meter: t => t.meter }[only] || (t => !only || t.place === only.slice(2));
    const rows = d.things.filter(f);
    $("grid").innerHTML = (places.length > 1 ? `<div class="th-places">${places.slice(0, 10).map(p => chip("only", esc(p), `data-f="p:${esc(p)}" aria-pressed="${only === "p:" + p}"`)).join("")}</div>` : "")
      + (rows.length ? rows.map(tile).join("") : `<div class="tf-empty th-wide">${d.things.length ? "None of your things is in this group." : "Nothing here yet. Add the first thing: the washing machine, the air conditioner, the electricity meter."}</div>`);
    $("news").innerHTML = d.full ? `<div class="th-h"><span>WHAT BUCS NOTICED</span><span class="th-tell">${[["voice", "SAY IT ALOUD"], ["alerts", "SEND TO CONNECTIONS"]].map(([k, t]) => chip("tell", t, `data-k="${k}" aria-pressed="${d.tell[k]}"`)).join("")}${d.news.length ? chip("clear", "CLEAR") : ""}</span></div>`
      + (d.news.length ? `<ul>${d.news.slice(0, 6).map(n => `<li class="${esc(n.kind)}"><time>${when(n.t)}</time><span>${esc(n.text)}</span></li>`).join("")}</ul>` : `<p class="th-p">Nothing so far. A run that ended, something left on, a chore that is due: it stands here first.</p>`) : "";
    const a = document.activeElement, hand = $("desk").contains(a) && a.matches("input, textarea, select") || $("desk").querySelector(".th-sure") || busy === "learn" || photo && tab === "meter" && cur || typed().length;
    if (force === true || !hand) desk();
  }

  /* ── the right side ── */
  const head = (t, sub, x = true) => `<div class="th-dh"><div><strong>${t}</strong><em>${sub}</em></div>${x ? chip("close", "CLOSE") : ""}</div>`;
  const foot = () => `<p class="th-say${say && say.bad ? " bad" : ""}" role="status" ${say ? "" : "hidden"}>${say ? esc(say.t) : ""}</p>`;
  function desk() {
    const el = $("desk"), t = T(cur), at = document.activeElement && el.contains(document.activeElement) ? document.activeElement.dataset.k || "" : "";
    el.classList.toggle("open", !!(mode || t));
    if (mode === "new" || edit && t) el.innerHTML = form(edit ? t : null);
    else if (mode === "boxes") el.innerHTML = boxes();
    else if (t) {
      const tabs = [["card", "CARD"], ["remote", "REMOTE"], ["power", "POWER"], ["meter", "METER"], ["label", "LABEL"]].filter(([k]) => d.full || k === "card");
      el.innerHTML = head(esc(t.name), esc([is(t).charAt(0).toUpperCase() + is(t).slice(1), t.place].filter(Boolean).join(" · "))) + `<div class="ft-tabs th-tabs" role="tablist">${tabs.map(([k, x]) => `<button type="button" role="tab" data-a="tab" data-t="${k}" class="${tab === k ? "on" : ""}" aria-selected="${tab === k}">${x}</button>`).join("")}</div><div class="th-pane"${tab === "power" || tab === "meter" ? " data-stays" : ""}>${{ card, remote, power, meter, label: sticker }[tab](t)}</div>` + foot();
    } else el.innerHTML = welcome();
    if (at) { const n = el.querySelector(`[data-k="${CSS.escape(at)}"]`); if (n) n.focus({ preventScroll: true }); }
  }
  const welcome = () => `<div class="th-how"><div class="th-h"><span>HOW A PLAIN THING GETS CONNECTED</span></div>${[["tv", "ITS REMOTE", "A Broadlink, Tasmota or ESPHome infrared box learns the buttons. BUCS then presses them for you, also by voice."], ["washer", "ITS PLUG", "A Shelly or Tasmota plug tells its power. BUCS learns one run and says when the machine has finished."], ["meter", "ITS METER", "Type the number or take a photo and confirm it. BUCS shows what you use in a day."], ["other", "ITS LABEL", "A QR or NFC sticker opens the card: manual, warranty, notes and what was done last."]].map(([i, t, x]) => `<div class="th-hw">${icon(i)}<div><b>${t}</b><p>${x}</p></div></div>`).join("")}</div>`;
  const kinds = v => Object.entries(d.loads).filter(([k]) => k !== "other").map(([k, x]) => [k, x.name.replace(/^(an?|the) /, "")]).sort((a, b) => a[1].localeCompare(b[1])).concat([["other", "something else"]]).map(([k, x]) => `<option value="${k}"${k === v ? " selected" : ""}>${esc(x.charAt(0).toUpperCase() + x.slice(1))}</option>`).join("");
  const field = (n, t, v, more = "", tag = "") => `<label class="th-f ${tag}"><span>${t}</span><input name="${n}" data-k="f-${n}" value="${esc(v || "")}" autocomplete="off" ${more}></label>`;
  function form(t) {
    const v = t || {};
    return head(t ? `Change ${esc(t.name)}` : "A new thing", "Only the name is needed. Everything else can come later.") + `<form class="th-form" data-form="thing">${field("name", "Name", v.name, 'maxlength="40" required placeholder="Washing machine"')}
      <label class="th-f"><span>What it is</span><select name="load" data-k="f-load">${kinds(v.load || "other")}</select></label>${field("place", "Place", v.place, 'maxlength="40" placeholder="Bathroom"')}${field("model", "Maker and model", v.model, 'maxlength="60"')}
      ${field("manual", "Address of the manual", v.manual, 'maxlength="600" inputmode="url" placeholder="https://"')}${field("warranty", "Warranty until", v.warranty ? v.warranty.until : "", 'type="date"')}
      <label class="th-f wide"><span>Notes</span><textarea name="notes" data-k="f-notes" maxlength="2000" rows="3">${esc(v.notes || "")}</textarea></label>
      <div class="th-r wide"><button class="cmd-btn th-main" type="submit">${t ? "KEEP" : "ADD"}</button>${btn("close", "CANCEL")}</div></form>${foot()}`;
  }

  function card(t) {
    const m = link(t.manual), w = t.warranty;
    return `${m || w || t.model ? `<div class="th-facts">${t.model ? `<div><span>MODEL</span><b>${esc(t.model)}</b></div>` : ""}${w ? `<div class="${w.state}"><span>WARRANTY</span><b>${esc(w.says)}</b></div>` : ""}${m ? `<div><span>MANUAL</span><a href="${esc(m)}" target="_blank" rel="noopener noreferrer">OPEN</a></div>` : ""}</div>` : ""}
      ${t.notes ? `<p class="th-notes">${esc(t.notes)}</p>` : t.veiled ? `<p class="th-p">There are notes. They are for the commander, at the PC or on a phone with FULL CONTROL.</p>` : ""}
      <div class="th-h"><span>WHAT HAS TO BE DONE</span></div><div class="th-jobs">${t.jobs.map(j => `<div class="th-j ${j.state}"><i></i><div><b>${esc(j.what)}</b><small>${esc(j.says)}${j.last && !/^last done/.test(j.says) ? ` · last done ${esc(j.done)}` : ""}</small></div>${d.full ? chip("done", "DONE", `data-id="${t.id}" data-job="${j.id}"`, "good") + chip("nojob", "×", `data-job="${j.id}" aria-label="Remove ${esc(j.what)}" title="Remove"`) : ""}</div>`).join("") || `<p class="th-p">No chore yet.</p>`}</div>
      ${d.full ? `<form class="th-in" data-form="job"><input name="what" data-k="j-what" maxlength="60" placeholder="Clean the filter" aria-label="What has to be done" required><input name="every" data-k="j-every" type="number" min="0" max="3650" placeholder="days" aria-label="Every how many days"><button class="cmd-btn" type="submit">ADD</button></form>
      ${t.ideas.length ? `<div class="th-ideas">${t.ideas.map(i => chip("idea", `${esc(i.what)} · every ${i.every} days`, `data-what="${esc(i.what)}" data-every="${i.every}"`)).join("")}</div>` : ""}` : ""}
      ${t.log.length ? `<div class="th-h"><span>DONE SO FAR</span></div><ul class="th-log">${t.log.map(l => `<li><time>${date(l.t)}</time>${esc(l.what)}</li>`).join("")}</ul>` : ""}
      ${d.full ? `<div class="th-r end">${btn("edit", "CHANGE")}${btn("remove", "REMOVE", "", "bad")}</div>` : `<p class="th-p">Changing things needs this PC, or a phone with FULL CONTROL.</p>`}`;
  }

  /* ── its remote ── */
  function remote(t) {
    const r = R(t), bx = d.boxes, L = d.loads[t.load] || {};
    if (busy === "learn") return `<div class="th-hear"><i></i><b>LISTENING</b><p>Hold the old remote a hand's width in front of the box and press ${mode2.what ? `<strong>${esc(mode2.what)}</strong>` : "any button"} once, shortly.</p>${btn("stop", "STOP")}</div>`;
    if (L.rule === "read") return `<p class="th-p">This is ${esc(L.name)}. BUCS never switches such a thing, so it keeps no remote for it.</p>`;
    if (!bx.length) return `<p class="th-p">A small infrared box in the room does the pressing. Add one first: Broadlink RM, Tasmota with infrared, ESPHome, or a remote in Home Assistant.</p>${btn("boxes", "ADD AN INFRARED BOX", "", "th-main")}`;
    if (!r) {
      const sel = `<label class="th-f"><span>Infrared box in the same room</span><select name="box" data-k="r-box">${opts(bx.map(b => [b.id, b.name]))}</select></label>`;
      if (t.load === "ac") { const fam = [...d.families.map(f => [f[0], f[2] || f[1]]), ...(bx[0].families || [])]; return `<form class="th-form" data-form="remote">${sel}<label class="th-f"><span>Maker of the air conditioner</span><select name="family" data-k="r-fam">${opts([["", "not in this list, or not sure"], ...fam])}</select></label>
        <div class="th-r wide"><button class="cmd-btn th-main" type="submit">USE THIS</button>${btn("try", "TRY IT: COOL, 24 °C")}${btn("whichac", "FIND OUT WITH THE OLD REMOTE")}</div></form><p class="th-p">TRY IT sends one signal. When the unit beeps, the maker is right.</p>`; }
      return `<form class="th-form" data-form="remote">${sel}${t.load === "tv" ? `<label class="th-f"><span>Buttons</span><select name="table" data-k="r-tab">${opts([["", "teach them with the old remote"], ...d.tables.map(x => [x[0], x[1] + ", known buttons"])])}</select></label>` : ""}<div class="th-r wide"><button class="cmd-btn th-main" type="submit">GIVE IT A REMOTE</button></div></form>
        <p class="th-p">${L.rule === "off" ? `This is ${esc(L.name)}. BUCS learns only a button that switches it off and nothing else, and it never switches it on from afar.` : "Next, BUCS learns each button from the old remote."}</p>`;
    }
    const a = r.ac, s = a && a.state, seg = (k, rows, v) => `<div class="th-seg" role="group" aria-label="${k}">${rows.map(([x, n]) => `<button type="button" data-a="ac" data-k="ac-${k}-${x}" data-key="${k}" data-v="${esc(x)}" aria-pressed="${String(v) === String(x)}">${esc(n)}</button>`).join("")}</div>`;
    const live = r.buttons.filter(b => b.usable), dead = r.buttons.length - live.length;
    return (a ? `<div class="th-ac ${s.on ? "on" : ""}"><div class="th-dial"><button type="button" data-a="ac" data-k="ac-dn" data-key="temp" data-v="${s.temp - 1}" ${s.temp <= 17 ? "disabled" : ""} aria-label="One degree cooler">−</button><div><b>${s.temp}</b><span>°C</span></div><button type="button" data-a="ac" data-k="ac-up" data-key="temp" data-v="${s.temp + 1}" ${s.temp >= 30 ? "disabled" : ""} aria-label="One degree warmer">+</button></div>
        <div class="th-pw">${btn("ac", "ON", `data-key="on" data-k="ac-on" aria-pressed="${s.on}"`, "th-main")}${btn("ac", "OFF", `data-key="off" data-k="ac-off" aria-pressed="${!s.on}"`)}</div>${seg("mode", a.modes.map(([k, n]) => [k, k === "auto" ? "Auto" : n]), s.mode)}${seg("fan", ["auto", "low", "medium", "high"].map(f => [f, f === "auto" ? "Fan auto" : f.charAt(0).toUpperCase() + f.slice(1)]), s.fan)}${a.swing ? seg("swing", [["0", "Swing off"], ["1", "Swing on"]], s.swing ? "1" : "0") : ""}
        <p>${a.sent ? `Last sent ${when(a.sent)}. Infrared gives no answer, so BUCS can't see what it does now.` : "Nothing sent yet."}${s.on || !a.sent ? "" : " Settings go out when you press ON."}</p></div>` : "")
      + (live.length ? `<div class="th-keys ${edit2 ? "edit" : ""}">${live.map(b => `<button type="button" data-a="${edit2 ? "nokey" : "key"}" data-k="k-${b.id}" data-key="${b.id}" title="${esc(b.what)}">${esc(b.label)}${edit2 ? "<i>×</i>" : ""}</button>`).join("")}</div>` : a ? "" : `<p class="th-p">No button yet. Name the first one and press LEARN.</p>`)
      + (dead ? `<p class="th-p">${num(dead, "learned button")} not shown: they could switch it on.</p>` : "")
      + `<form class="th-in" data-form="learn"><input name="label" data-k="l-label" maxlength="24" placeholder="${L.rule === "off" ? "OFF" : "Name of the button"}" aria-label="Name of the button" ${L.rule === "off" ? 'value="OFF"' : ""} required><button class="cmd-btn th-main" type="submit">LEARN</button>${chip("paste", "PASTE A CODE", `aria-pressed="${!!paste}"`)}</form>`
      + (L.rule === "off" ? `<label class="th-ck"><input type="checkbox" id="th-pure" data-k="l-off"> This button only switches off. Pressed twice, it does not switch on again.</label>` : "")
      + (paste ? `<form class="th-form" data-form="paste"><label class="th-f wide"><span>Pronto hex, Broadlink base64 or a list of microseconds</span><textarea name="text" data-k="p-text" rows="3" maxlength="20000" required></textarea></label><div class="th-r wide"><button class="cmd-btn" type="submit">KEEP UNDER THE NAME ABOVE</button></div></form>` : "")
      + `<div class="th-r end">${(bx.find(b => b.id === r.box) || {}).way === "esphome" ? btn("take", "TAKE OVER ITS BUTTONS") : ""}${t.load === "ac" ? btn("whichac", a ? `${esc(a.name)}: CHANGE` : "FIND OUT THE MAKER") : ""}${r.buttons.length ? btn("edit2", edit2 ? "READY" : "REMOVE BUTTONS") : ""}</div>`
      + (t.load === "ac" && !a ? `<p class="th-p">${esc(d.learn_ac)}</p>` : "");
  }
  let mode2 = {}, edit2 = false, paste = false;

  /* ── its plug ── */
  function power(t) {
    const p = t.power;
    if (!p) return plugs === null ? (loadPlugs(), `<p class="th-p">Asking your plugs…</p>`) : (rows => rows.length ? `<form class="th-form" data-form="plug"><label class="th-f wide"><span>The plug it hangs on</span><select name="plug" data-k="p-plug">${opts(rows.map(x => [x.dev + "|" + x.ch, `${x.name} · ${watt(x.w)}`]))}</select></label>
        <label class="th-f"><span>What to look for</span><select name="kind" data-k="p-kind">${opts([["", "what suits it"], ["cycle", "it runs and finishes"], ["turns", "it cools in turns"], ["hot", "it must not be forgotten"], ["standby", "what it draws unused"], ["figures", "only the figures"]])}</select></label><div class="th-r"><button class="cmd-btn th-main" type="submit">WATCH THIS PLUG</button></div></form>
        <p class="th-p">When you wash and cook is private. The readings stay on this PC, and FORGET deletes them.</p>` : `<p class="th-p">No plug that measures power is under DEVICES yet. Shelly and Tasmota plugs with a meter do, and every power sensor of your Home Assistant.</p>${btn("again", "LOOK AGAIN")}`)(plugs.filter(x => x.w != null));
    const v = p.line || [], top = Math.max(0, ...v.map(x => x[1] || 0)), days = p.days || [], most = Math.max(.01, ...days.map(x => x.kwh));
    return `<div class="th-big ${p.phase === "run" ? "run" : ""}"><b>${p.w == null ? "–" : watt(p.w)}</b><span>${esc(p.says)}${p.left ? ` About ${span(p.left)} left, an estimate.` : p.left === 0 ? " It should finish soon, an estimate." : ""}</span></div>
      <div class="th-graph">${spark(v, "big")}<div class="th-ax"><span>24 hours ago</span><span>${top ? `most ${watt(top)}` : ""}</span><span>now</span></div></div>
      <div class="th-facts"><div><span>TODAY${p.whole_day ? "" : ", WHILE BUCS LOOKED"}</span><b>${p.today == null ? "–" : `${p.today} kWh`}</b><small>${p.counted === false ? "estimate from the watts" : "the plug's own counter"}</small></div>${p.cost != null ? `<div><span>COST TODAY</span><b>${p.cost.toFixed(2)} ${esc(d.money)}</b><small>at your price</small></div>` : ""}${p.standby ? `<div><span>WHEN UNUSED</span><b>${watt(p.standby.w)}</b><small>about ${p.standby.kwh_year} kWh a year, an estimate</small></div>` : ""}${p.runs && p.runs.length ? `<div><span>LAST RUN</span><b>${span(p.runs[0].end - p.runs[0].start)}</b><small>${when(p.runs[0].end)}${p.runs[0].wh ? ` · ${(p.runs[0].wh / 1000).toFixed(2)} kWh` : ""}</small></div>` : ""}</div>
      ${days.length > 1 ? `<div class="th-bars">${days.map(x => `<i style="--h:${Math.round(x.kwh / most * 100)}%" title="${esc(x.d)}: ${x.kwh} kWh"></i>`).join("")}</div>` : ""}
      ${p.kind === "cycle" ? (p.recording ? `<div class="th-rec"><i></i><p>Recording since ${clock(p.recording.since)}.</p>${p.recording.ending ? "" : btn("ready", "IT IS DONE", "", "th-main")}</div>` : `<div class="th-r">${btn("record", p.learned ? "LEARN IT AGAIN" : "RECORD A RUN", "", p.learned ? "" : "th-main")}</div>`) : ""}
      ${p.kind === "hot" ? `<form class="th-in" data-form="limit"><label class="th-lb">Remind me after</label><input name="limit" data-k="p-limit" type="number" min="1" max="1440" value="${p.limit}" aria-label="Minutes"><span class="th-lb">minutes</span><button class="cmd-btn" type="submit">KEEP</button></form>` : ""}
      <form class="th-in" data-form="price"><label class="th-lb">One kWh costs</label><input name="price" data-k="p-price" inputmode="decimal" value="${d.price == null ? "" : d.price}" placeholder="8.5" aria-label="Price of one kilowatt-hour"><input name="unit" data-k="p-unit" class="s" maxlength="6" value="${esc(d.money)}" placeholder="₹" aria-label="Currency"><button class="cmd-btn" type="submit">KEEP</button></form>
      <div class="th-r end">${p.on !== false && /^\d+$/.test(p.ch) && t.rule !== "read" ? btn("off", "SWITCH OFF", "", "bad") : ""}${btn("unplug", "STOP AND FORGET")}</div>`;
  }
  async function loadPlugs() { const r = await fetch("/api/things/plugs").then(x => x.ok ? x.json() : null).catch(() => null); plugs = r ? r.plugs : []; if (tab === "power") desk(); }

  /* ── its meter ── */
  function meter(t) {
    const m = t.meter;
    if (!m) return `<form class="th-form" data-form="meter"><label class="th-f"><span>What it counts</span><select name="kind" data-k="m-kind">${opts([["electricity", "Electricity, kWh"], ["water", "Water, m³"], ["gas", "Gas, m³"], ["other", "Something else"]])}</select></label>${field("unit", "Unit, if it is another one", "", 'maxlength="8"')}<div class="th-r wide"><button class="cmd-btn th-main" type="submit">THIS IS A METER</button></div></form>`;
    const rs = m.readings, last = rs[rs.length - 1], use = rs.slice(1).map((r, i) => r.new || r.t - rs[i].t < 3600 ? null : { t: r.t, v: (r.v - rs[i].v) / ((r.t - rs[i].t) / 86400) }).filter(Boolean).slice(-14), top = Math.max(.001, ...use.map(u => u.v)), f = x => +x.toFixed(x < 10 ? 2 : 1);
    return `<div class="th-count">${last ? `<b>${String(last.v).split("").map(c => `<i>${esc(c)}</i>`).join("")}</b><span>${esc(m.unit)} · ${when(last.t)}${last.by === "photo" ? " · from a photo you confirmed" : ""}</span>` : `<span>No reading yet. The second one shows what you use.</span>`}</div>
      ${d.full ? `<form class="th-in" data-form="reading"><input name="value" data-k="m-val" inputmode="decimal" placeholder="number on the meter" aria-label="Number on the meter" value="${photo && photo.pick ? photo.pick : ""}" required><button class="cmd-btn th-main" type="submit">KEEP</button><label class="cmd-btn th-cam">PHOTO<input type="file" accept="image/*" capture="environment" data-photo></label></form>` : ""}
      ${photo ? `<div class="th-photo"><img src="${photo.url}" alt="Your photo of the meter"><div>${photo.wait ? `<p class="th-p">Reading it on this PC…</p>` : `<p class="th-p">${esc(photo.note)}</p>${photo.guesses.map(g => chip("guess", `${g.value}`, `data-v="${g.value}"`, g.fits ? "good" : "")).join("")}`}${chip("nophoto", "AWAY WITH THE PHOTO")}<small>The photo is not stored.</small></div></div>` : ""}
      ${m.per_day != null ? `<div class="th-facts"><div><span>A DAY</span><b>${f(m.per_day)} ${esc(m.unit)}</b><small>between the last two</small></div><div><span>A MONTH LIKE THIS</span><b>${f(m.month)} ${esc(m.unit)}</b><small>estimate${m.cost != null && d.money ? `, ${m.cost.toFixed(0)} ${esc(d.money)}` : ""}</small></div><div><span>USUAL</span><b>${f(m.usual)} ${esc(m.unit)}</b><small>a day</small></div></div>` : ""}
      ${use.length > 1 ? `<div class="th-bars">${use.map(u => `<i style="--h:${Math.round(u.v / top * 100)}%" title="until ${date(u.t)}: ${f(u.v)} ${esc(m.unit)} a day"></i>`).join("")}</div>` : ""}
      ${rs.length ? `<ul class="th-log">${rs.slice(-5).reverse().map(r => `<li><time>${date(r.t)}</time>${r.v} ${esc(m.unit)}${r.new ? " · new meter" : ""}</li>`).join("")}</ul>` : ""}
      ${d.full ? `<div class="th-r end">${rs.length ? btn("undo", "TAKE BACK THE LAST") : ""}${btn("nometer", "NOT A METER", "", "bad")}</div>` : ""}`;
  }

  /* ── its label ── */
  function sticker(t) {
    if (!label || label.id !== t.id) { loadLabel(t.id); return `<p class="th-p">One moment…</p>`; }
    if (label.error) return `<p class="th-p">${esc(label.error)}</p>`;
    const l = label;
    return (l.qr ? `<div class="th-qr"><div class="th-pic">${l.qr}</div><div><strong>${esc(l.name)}</strong><p>Scan it with the phone's camera: the card opens, and nothing is switched. The phone has to be connected to BUCS.</p><code>${esc(l.code)}</code></div></div>
      <p class="th-p">${esc(l.note)}</p><p class="th-p"><b>NFC tag:</b> ${l.secure ? `open the card on an Android phone with Chrome and press WRITE TO A TAG there. The address needs ${l.nfc.bytes} bytes, so ${esc(l.nfc.fits || "it is too long for a usual tag")} will do.` : "writing one needs the https address of this PC. MOBILE COMMAND shows how to get it."}</p>`
      : `<p class="th-p">${esc(l.note)}</p>`) + `<div class="th-r end">${l.qr ? btn("sheet", "PRINT") + btn("copy", "COPY ADDRESS") : ""}${btn("relabel", "NEW LABEL")}</div>`;
  }
  async function loadLabel(id) {
    const r = await fetch(`/api/things/${encodeURIComponent(id)}/label`).then(x => x.json()).catch(() => null);
    label = r && r.ok ? { ...r.label, id, note: r.note, secure: r.secure } : { id, error: (r && r.error) || "BUCS does not answer." }; if (tab === "label" && cur === id) desk();
  }

  /* ── infrared boxes ── */
  function boxes() {
    return head("Infrared boxes", "They stand in the room and do the pressing") + `<div class="th-jobs">${d.boxes.map(b => `<div class="th-j ${b.online ? "ok" : b.online === false ? "late" : "soon"}"><i></i><div><b>${esc(b.name)}</b><small>${esc(b.detail)}</small></div></div>`).join("") || `<p class="th-p">None yet.</p>`}</div>
      ${d.host ? `<div class="th-r">${btn("findbox", "LOOK FOR A BROADLINK BOX")}</div>${found ? `<div class="th-jobs">${found.found.map(f => `<div class="th-j soon"><i></i><div><b>${esc(f.name)}</b><small>${esc(f.host)}${f.locked ? " · locked in its app" : ""}</small></div>${f.added ? "" : chip("addbox", "ADD", `data-host="${esc(f.host)}" data-name="${esc(f.name)}"`, "good")}</div>`).join("")}${found.note ? `<p class="th-p">${esc(found.note)}</p>` : ""}</div>` : ""}
      <form class="th-form" data-form="box">${field("name", "Name", "", 'maxlength="40" placeholder="Hall infrared box" required')}${field("host", "Its IP address", "", 'maxlength="120" placeholder="192.168.x.x" required')}${field("entity", "Only for Home Assistant: its remote", "", 'maxlength="140" placeholder="remote.living_room"')}${field("password", "Password, only if it has one", "", 'type="password" maxlength="200" autocomplete="new-password"')}
      <div class="th-r wide"><button class="cmd-btn th-main" type="submit">ADD THIS BOX</button></div></form><p class="th-p">BUCS finds out by itself whether it is a Broadlink, Tasmota, ESPHome or Home Assistant. A Home Assistant has to be under DEVICES already; its address goes here again, without its password.</p>` : `<p class="th-p">A new box is added at this PC.</p>`}${foot()}`;
  }

  /* ── orders ── */
  const own = (path, body, done) => go(`/${encodeURIComponent(cur)}${path}`, body, done);
  async function learn(body, what) {
    busy = "learn"; mode2 = { what }; say = null; desk();
    const r = await send("/ir/learn", body); busy = ""; mode2 = {};
    tell(r.ok ? r.button ? `${r.button.label} is learned.${r.sure === false ? " Home Assistant does not say whether it heard it, so press the new button to see." : ""}` : r.family ? `This is ${r.family_name}.` : r.note : r.error, !r.ok);
    await load(true); if (!r.ok && body.label) { const n = $("desk").querySelector("[name=label]"); if (n) n.value = body.label; const p = $("pure"); if (p) p.checked = !!body.off; } return r;
  }
  const A = {
    only: b => { only = only === b.dataset.f ? "" : b.dataset.f; if (["power", "today"].includes(only)) only = "power"; draw(); },
    open: b => { const same = cur === b.dataset.id; cur = same ? "" : b.dataset.id; const t = T(cur); mode = ""; edit = edit2 = paste = false; say = label = plugs = null; clean(); tab = t ? (t.power ? "power" : t.remote ? "remote" : t.meter ? "meter" : "card") : "card"; if (!d.full) tab = "card"; draw(true); if (cur && innerWidth < 900) see($("desk")); },
    tab: b => { tab = b.dataset.t; say = null; edit2 = paste = false; plugs = null; clean(); desk(); },
    close: () => { if (edit) edit = false; else if (mode) mode = ""; else cur = ""; say = null; draw(true); },
    new: () => { mode = "new"; edit = false; say = null; desk(); see($("desk")); const i = $("desk").querySelector("input"); if (i) i.focus({ preventScroll: true }); },
    boxes: () => { mode = "boxes"; edit = false; say = found = null; desk(); see($("desk")); },
    sheet: () => { window.open("/label#sheet" + (cur && tab === "label" ? "=" + cur : ""), "_blank", "noopener"); },
    edit: () => { edit = true; say = null; desk(); },
    remove: async () => { const t = T(cur); if (t && await sure(`remove ${t.name}`, "Its remote, readings, chores and its label go with it. This can't be undone.", "REMOVE IT")) { const r = await own("/remove", {}, ""); if (r.ok) { cur = ""; note("EVERYDAY THINGS", `${t.name} was removed.`); draw(true); } } },
    done: b => go(`/${b.dataset.id}/job/${b.dataset.job}/done`, {}, "Noted as done today."),
    nojob: async b => { const j = T(cur).jobs.find(x => x.id === b.dataset.job); if (await sure(`remove “${j.what}”`, "BUCS then no longer reminds you of it.")) own(`/job/${j.id}/remove`); },
    idea: b => own("/job", { what: b.dataset.what, every: +b.dataset.every }, "Added. Press DONE when you have done it."),
    ac: b => own("/press", { key: b.dataset.key, value: b.dataset.v === undefined ? null : b.dataset.v }),
    key: b => own("/press", { key: b.dataset.key }),
    nokey: b => go("/ir/button", { remote: T(cur).remote, button: b.dataset.key }, "The button was removed."),
    edit2: () => { edit2 = !edit2; desk(); }, paste: () => { paste = !paste; const v = ($("desk").querySelector("[name=label]") || {}).value; desk(); const n = $("desk").querySelector("[name=label]"); if (v && n) n.value = v; },
    stop: () => send("/ir/stop"),
    take: () => go("/ir/take", { remote: T(cur).remote }, "Its buttons are here."),
    try: () => { const f = $("desk").querySelector("form"); if (!f.family.value) return tell("Choose a maker first, or press FIND OUT WITH THE OLD REMOTE.", true); keep(f, () => go("/ir/try", { box: f.box.value, family: f.family.value })); },
    whichac: async () => { const f = $("desk").querySelector("form[data-form=remote]"), t = T(cur), rm = R(t), bx = f ? f.box.value : rm.box, r = await learn({ box: bx }, ""); if (!r.ok || !r.family) return; if (rm) go("/ir/family", { remote: rm.id, family: r.family }, `Set to ${r.family_name}.`); else if (await sure(`use ${r.family_name}`, "BUCS recognised the signal of this maker.", "USE IT")) go("/ir/remote", { box: bx, thing: cur, family: r.family }, "Ready. Press ON and listen for the beep."); },
    again: () => { plugs = null; desk(); }, record: () => own("/record", {}, "Recording. Start the machine now."), ready: () => own("/record", { done: true }, "Two more minutes, then BUCS has learned it."),
    off: () => own("/off", {}), unplug: async () => { if (await sure("stop watching this plug", "All its readings are deleted. This can't be undone.", "STOP AND FORGET")) { plugs = null; own("/plug", { remove: true }, "Not watched any more, and forgotten."); } },
    guess: b => { photo.pick = b.dataset.v; desk(); }, nophoto: () => { clean(); desk(); }, undo: () => own("/undo", {}, "The last reading is gone."),
    nometer: async () => { if (await sure("take the meter away", "All its readings are deleted. This can't be undone.")) own("/meter", { remove: true }); },
    copy: () => navigator.clipboard.writeText(label.url).then(() => tell("Copied."), () => tell("The browser did not allow it.", true)),
    relabel: async () => { if (await sure("give it a new label", "The old sticker then opens nothing any more.")) { label = null; own("/newlabel", {}, "A new label. Print it and take the old one off."); } },
    tell: b => go("/tell", { [b.dataset.k]: b.getAttribute("aria-pressed") !== "true" }), clear: () => go("/news/clear"),
    findbox: async b => { b.disabled = true; b.textContent = "LOOKING…"; const r = await send("/ir/find"); found = r.ok ? r : { found: [], note: r.error }; desk(); },
    addbox: b => addBox({ name: b.dataset.name, host: b.dataset.host }) };
  async function addBox(v) {
    tell("One moment…"); const r = await order("/api/devices", { kind: "irbox", ...v });
    if (r.ok) { found = null; const id = r.device && r.device.id; if (id) await fetch(`/api/devices/${encodeURIComponent(id)}/status`).catch(() => null); }
    tell(r.ok ? "Added. Now open a thing and give it a remote." : r.error, !r.ok); await load(r.ok);
  }
  const keep = async (f, fn) => { const v = [...f.querySelectorAll("select")].map(s => [s.name, s.value]); await fn(); for (const [n, x] of v) { const s = $("desk").querySelector(`select[name="${n}"]`); if (s) s.value = x; } };
  function clean() { if (photo) URL.revokeObjectURL(photo.url); photo = null; }

  box.addEventListener("click", e => { const b = e.target.closest("[data-a]"); if (b && box.contains(b) && A[b.dataset.a] && !b.disabled) { sent = ""; if (d) A[b.dataset.a](b); else note("EVERYDAY THINGS", $("sub").textContent); } });
  box.addEventListener("submit", async e => {
    e.preventDefault(); const f = e.target, v = Object.fromEntries(new FormData(f)), t = T(cur); sent = f.dataset.form;
    ({
      thing: async () => { const was = edit; const r = await go(was ? `/${cur}` : "", v, was ? "Kept." : "Added."); if (r.ok) { edit = false; mode = ""; if (!was) { cur = r.id; tab = "card"; } draw(true); } },
      job: () => own("/job", { what: v.what, every: +v.every || 0 }, "Added."),
      remote: () => go("/ir/remote", { box: v.box, thing: cur, table: v.table || "", family: v.family || "" }, v.family ? "Ready. Press ON and listen for the beep." : v.table ? "Ready. Try POWER." : "Now name the first button and press LEARN."),
      learn: () => { const p = $("pure"); return learn({ remote: t.remote, label: v.label, off: !!(p && p.checked) }, v.label.toUpperCase()); },
      paste: async () => { const n = $("desk").querySelector("[name=label]").value, p = $("pure"); if (!n) return tell("Give the button a name first.", true); const r = await go("/ir/paste", { remote: t.remote, label: n, text: v.text, off: !!(p && p.checked) }, "Kept. Press it to see whether it is the right one."); if (r.ok) { paste = false; desk(); } },
      plug: () => { const [dev, ch] = v.plug.split("|"); return own("/plug", { dev, ch, kind: v.kind }, "Watching it from now on."); },
      limit: () => own("/plug", { dev: t.power.dev, ch: t.power.ch, kind: "hot", limit: +v.limit }, "Kept."),
      price: () => go("/price", v, "Kept."), meter: () => own("/meter", v, "Type the first number now."),
      reading: async () => { const r = await own("/reading", { value: v.value, by: photo && photo.pick === v.value ? "photo" : "typed" }, "Kept."); if (r.ok) { clean(); desk(); } },
      box: () => addBox(Object.fromEntries(Object.entries(v).filter(([, x]) => x))) }[f.dataset.form] || (() => {}))();
  });
  box.addEventListener("change", async e => {
    if (e.target.dataset.photo === undefined) return; const f = e.target.files[0]; if (!f) return; const id = cur;
    clean(); photo = { url: URL.createObjectURL(f), wait: true, guesses: [], note: "" }; desk();
    let r; try { r = await (await fetch(`/api/things/${encodeURIComponent(id)}/photo`, { method: "POST", body: f, headers: { "content-type": "application/octet-stream" } })).json(); } catch (x) { r = { ok: false, error: "BUCS does not answer." }; }
    if (!photo || cur !== id) return; photo.wait = false; photo.guesses = r.guesses || []; photo.note = r.ok ? r.note : r.error; desk();
  });

  /* ── the data ── */
  function take(x, force) { if (x && x.ok && Array.isArray(x.things)) { d = x; if (cur && !T(cur)) cur = ""; draw(force); } }
  async function load(force) {
    const r = await fetch("/api/things").catch(() => null);
    if (r && r.ok) return take(await r.json().catch(() => null), force);
    if (!d) { $("sub").textContent = r && r.status === 404 ? "This part starts after BUCS itself has been restarted." : "BUCS does not answer at the moment."; $("desk").innerHTML = welcome(); }
  }
  load(true);
  if (window.bucsLine) window.bucsLine.watch("/api/things", 20, x => take(x), ["things", "devices"]);
  else setInterval(() => { if (!document.hidden && box.getBoundingClientRect().bottom > 0 && box.getBoundingClientRect().top < innerHeight) load(); }, 20000);
  addEventListener("bucs-msg", async e => { const m = e.detail || {}; if (m.type !== "things" || !m.news) return; const was = d && d.news[0] && d.news[0].t; await load(); if (d && d.full && d.news[0] && d.news[0].t !== was) note("EVERYDAY THINGS", d.news[0].text); });
  addEventListener("bucs-msg", e => { const m = e.detail || {}; if (m.type !== "sync" || m.topic !== "enterprise") return; clean(); label = null; d = null; for (const i of ["stats", "due", "grid", "news", "desk"]) $(i).innerHTML = ""; $("sub").textContent = "One moment…"; load(true); });      // another person may be sitting here now: what the last one could see goes at once
  window.bucsThings = { open(id, t) { if (!T(id)) return; cur = id; mode = ""; edit = false; tab = t || "card"; draw(true); see(box); }, add() { if (d) A.new(); }, boxes() { if (d) A.boxes(); } };
})();
