/* v10.4 · DASHBOARD HANDS (dashhands.py): works the controls of a section by their names, for spoken orders and for the agents.
   One page answers one order: it asks the server first whether the order is its own, a page in the background a moment later. It reports what it did
   and read back, never what it hoped. Approvals, AUTOPILOT, every "are you sure" and private files are the operator's own click (`own`). */
(() => {
  "use strict";
  const KIND = "button, a[href], [role=button], [role=tab], [role=switch], [role=option], summary, input:not([type=hidden]):not([type=file]):not([type=password]), textarea, select, [contenteditable=true]";
  const words = s => String(s || "").toLowerCase().replace(/&/g, " and ").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  const place = t => (typeof DASH_TARGETS !== "undefined" && DASH_TARGETS[t] && document.querySelector(DASH_TARGETS[t])) || null;      // eslint-disable-line no-undef
  const boxOf = el => el && (el.closest("#weather-card") || el.closest(".ss-shell") || el.closest("section.panel, [id$='-mount'], .bs-card") || el);
  const seen = e => !e.disabled && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== "hidden" && !e.closest("[aria-hidden=true]");
  const OWN = /\b(approve|allow|authori[sz]e|grant|autopilot)\b/i, WEIGHTY = /\b(delete|remove|erase|clear|reset|wipe|send|pay|buy|purchase|publish|post|ship|deploy|install|uninstall|restart|reboot|shut ?down|log ?out|sign ?out|disconnect|revoke|unlink|call|dial|emergency|transfer|rotate|forget|unlock|disarm|print)\b/i;
  const labelOf = e => (e.labels && e.labels[0] && e.labels[0].innerText) || "";
  const shown = e => (e.innerText || "").replace(/\s+/g, " ").trim();
  function names(e) {
    const field = e.matches("input, textarea, select, [contenteditable=true]");
    return (field ? [e.getAttribute("aria-label"), labelOf(e), e.placeholder, e.title, e.name || e.id] : [shown(e), e.getAttribute("aria-label"), e.title]).map(x => String(x || "").replace(/\s+/g, " ").trim()).filter(Boolean);
  }
  // how it is called when BUCS speaks about it: the bold word of a card, without signs and explanations
  const called = e => { const b = !e.matches("input, textarea, select") && e.querySelector("b"), all = [b ? shown(b) : "", ...names(e)], n = all.find(x => /[\p{L}\p{N}]/u.test(x)) || "";      // a button that shows only a sign has its name in the label
     return n.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N})%?!.]+$/gu, "").replace(/\s*\([^)]*\)$/, "").slice(0, 48); };
  const kindOf = e => e.matches("select") ? "list" : e.matches("input[type=checkbox], input[type=radio], [role=switch], [aria-pressed], [aria-checked]") ? "switch" : e.matches("input, textarea, [contenteditable=true]") ? "field" : e.matches("a[href]") ? "link" : "button";
  const isOn = e => e.matches("input[type=checkbox], input[type=radio]") ? e.checked : ["aria-pressed", "aria-checked", "aria-selected"].map(a => e.getAttribute(a)).find(Boolean) === "true";
  // "Are you sure?" is asked of the person at the screen, in every section, old and new. Such a button is known by its frame (data-own, alertdialog), by the mark of a button that
  // waits for its second press, or by its words. A link only leads somewhere, so its words are a headline and no question. Private files go along with a question only when that person ticks them, and a question with such a tick is sent by that person
  const ASKS = /\b(?:sure|really|confirm|press (?:it )?again)\b|^(?:deny|refuse|reject|decline)\b|^(?:yes|no)(?:,|!|$)/i, PRIVATE = /\b(?:my|own|private) (?:own|files?|folders?|documents?|photos?|notes?)\b/i;
  const WH = /^(?:what|why|how|who|whom|whose|when|where|which|is|are|am|was|were|do|does|did|can|could|will|would|should|has|have|had|may|might)\b/i;
  const UNDO = /^(?:take|throw|switch|turn|drop|discard|stop|overwrite|replace|cancel|leave|empty)\b/i, turned = new WeakSet();      // turned: a press from here made it a question
  const plain = s => String(s || "").replace(/\s+/g, " ").replace(/^[^\p{L}\p{N}]+/u, "").trim();
  const says = e => e.matches("input, textarea, select, [contenteditable=true], a[href]:not([role=button])") ? [] : [shown(e), e.getAttribute("aria-label")].map(plain).filter(n => n && n.length < 60);
  const asks = e => !!e.closest("[role=alertdialog]") || e.matches("[data-sure='1'], [data-armed='1'], .sure") || says(e).some(n => ASKS.test(n) || /\?$/.test(n) && (turned.has(e) || !WH.test(n) && (WEIGHTY.test(n) || UNDO.test(n))));
  function own(e) {
    if (e.matches("label") && e.control) e = e.control;
    if (e.closest("[data-own], [role=alertdialog]") || asks(e) || says(e).some(n => OWN.test(n))) return true;
    if (kindOf(e) === "switch" && PRIVATE.test(names(e).join(" "))) return true;
    const near = e.closest("form") || e.parentElement; return !!near && e.matches("button, [role=button], input[type=submit]") && [...near.querySelectorAll("input[type=checkbox]")].some(x => x.checked && own(x));
  }
  const YOURS = n => `“${n}” is your own click: I don't press that one.`;
  // an order from another device (dashhands.py): never inside a card about keys, rights or money, also when it stands in the same row
  const FAR = /pass ?word|\bkeys?\b|token|permission|\bpair|\bupdate|shut ?down|auto ?pilot|full control|\ballow\b|approve|\bcode\b/i, AT_PC = "That is done at the PC itself: it is about keys, rights or money.";
  let shut = [];
  const closed = e => shut.some(x => x.contains(e));
  const controls = box => [...box.querySelectorAll(KIND)].filter(e => !closed(e) && (seen(e) || (e.matches("input[type=checkbox], input[type=radio]") && e.labels && e.labels[0] && seen(e.labels[0]))) && !e.closest(".ca-menu"));

  // one letter wrong in a long word is the same word
  function near(a, b) {
    if (a === b) return 1;
    if (Math.min(a.length, b.length) > 3 && (b.startsWith(a) || a.startsWith(b)) && Math.min(a.length, b.length) / Math.max(a.length, b.length) >= .55) return .85;
    if (Math.min(a.length, b.length) < 5 || Math.abs(a.length - b.length) > 1) return 0;
    let i = 0, j = 0, miss = 0;
    while (i < a.length && j < b.length) { if (a[i] === b[j]) { i++; j++; } else { if (++miss > 1) return 0; if (a.length > b.length) i++; else if (b.length > a.length) j++; else { i++; j++; } } }
    return .8;
  }
  const FILL = new Set(["the", "a", "an", "to", "of", "for", "my", "me", "now", "button", "and", "on", "it"]);
  function score(want, name) {
    const w = words(want), n = words(name); if (!w || !n) return 0;
    if (w === n) return 1;
    const a = w.split(" ").filter(x => !FILL.has(x)), b = n.split(" ").filter(x => !FILL.has(x)); if (!a.length || !b.length) return 0;
    if (a.join("") === b.join("")) return .97;
    let hit = 0; for (const x of a) hit += Math.max(0, ...b.map(y => near(x, y)));
    const cover = hit / a.length; if (cover < .74) return 0;
    return .5 + .3 * cover + .14 * Math.min(1, a.length / b.length) + (n.startsWith(w) ? .03 : 0);
  }
  // from another device nobody sees the page: of several controls with the same name none is guessed. The one that alone has the wanted name in full is no guess
  function several(all, e, want) {
    const me = words(called(e)); if (!me || all.filter(x => words(called(x)) === me).length < 2) return false;
    const exact = all.filter(x => names(x).some(n => words(n) === words(want)));
    return !(exact.length === 1 && exact[0] === e);
  }
  function find(box, want, kinds) {
    const all = controls(box).filter(e => !kinds || kinds.includes(kindOf(e))).map(e => {
      const n = names(e); let s = 0; n.forEach((x, i) => { s = Math.max(s, score(want, x.slice(0, 120)) - i * .02); });
      return { e, s, name: called(e) };
    }).filter(x => x.s > .62).sort((x, y) => y.s - x.s);
    if (!all.length) return null;
    const rival = all.find(x => all[0].s - x.s < .015 && words(x.name) !== words(all[0].name));
    return rival && all[0].s < .97 ? { ...all[0], rival: rival.name } : all[0];
  }
  let last = null;                                                                                // the field written into last
  const fieldIn = (box, want) => (!want && last && last.e.isConnected && box.contains(last.e) ? last : null) || find(box, want, ["field"]) || (() => {
    const f = controls(box).filter(e => kindOf(e) === "field" && !/^(checkbox|radio|range|color)$/.test(e.type));
    const s = f.filter(e => e.type === "search" || /search|find|filter|ask|type|say/i.test(names(e).join(" ")));
    const e = !want || /^(search|it|box|field|there)$/i.test(want) ? s[0] || f[0] : null;
    return e ? { e, s: .8, name: called(e) || "the field" } : null;
  })();
  function fill(e, text) {
    e.focus();
    if (e.isContentEditable) e.textContent = text;
    else { const p = e.matches("textarea") ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype; Object.getOwnPropertyDescriptor(p, "value").set.call(e, text); }
    e.dispatchEvent(new Event("input", { bubbles: true })); e.dispatchEvent(new Event("change", { bubbles: true }));
  }
  function option(e, want) {
    const o = [...e.options].map(x => ({ x, s: Math.max(score(want, x.text), score(want, x.value)) })).sort((a, b) => b.s - a.s)[0];
    return o && o.s > .62 ? o.x : null;
  }
  const flash = el => { el.classList.add("flash-target"); setTimeout(() => el.classList.remove("flash-target"), 1400); };
  const there = box => [...new Set(controls(box).filter(e => ["button", "switch", "list"].includes(kindOf(e)) && !e.closest(".ss-bar, .st-row, [data-own]")).map(called).filter(n => n && n.length < 34 && /\p{L}{2}/u.test(n)))].slice(0, 7).join(", ");
  const wait = ms => new Promise(r => setTimeout(r, ms));

  async function work(m) {
    shut = m.far ? (m.shut || []).map(place).filter(Boolean).map(x => x.closest(".bs-card") || x) : [];
    const el = place(m.target), box = m.target ? boxOf(el) : m.far ? null : document.body;
    if (el && closed(el)) return { ok: false, error: AT_PC };
    if (!box) return { ok: false, error: "That section isn't on this page." };
    try { const SS = window.SectionShell, sec = el && (el.closest(".ss-shell > section") || el); if (SS && sec) SS.collapse(sec, false); } catch (e) { /* no frame around it */ }
    if (m.do === "list") return { ok: true, items: controls(box).filter(e => kindOf(e) !== "link" && !(m.far && (e.closest("[data-own]") || FAR.test(called(e))))).slice(0, 90).map(e => {
      const k = kindOf(e), o = { kind: k, name: called(e) };
      if (k === "switch") o.on = !!isOn(e); if (k === "field") o.value = String(e.value || "").slice(0, 40); if (k === "list") o.options = [...e.options].slice(0, 20).map(x => x.text.slice(0, 30));
      return o; }).filter(o => o.name) };
    const pick = d => d === "type" || d === "enter" ? fieldIn(box, d === "type" ? m.name || "it" : m.name) : d === "choose" ? chosen(box, m) : d === "on" || d === "off" ? find(box, m.name, ["switch", "button"]) : d === "open" ? { e: box, s: 1, name: m.target } : find(box, m.name, ["button", "switch", "link"]) || find(box, m.name);
    if (m.do === "find") { const f = pick(m.text || "press"); return f ? { ok: true, name: f.name } : { ok: false, error: missing(box, m) }; }
    if (window.goSee) window.goSee(el || box);                                                    // the operator sees where it happens
    const f = pick(m.do);
    if (!f) return { ok: false, error: missing(box, m) };
    if (f.rival) return { ok: false, error: `Which one: ${f.name}, or ${f.rival}?` };
    const e = f.e;
    if (m.do === "open") { flash(box); return { ok: true, say: "Here it is." }; }
    const go = m.do === "enter" && e.closest("form") && e.closest("form").querySelector("button:not([type=button]):not([type=reset]), input[type=submit]");      // Enter presses the button of its form
    if (own(e) || OWN.test(f.name)) return { ok: false, error: YOURS(f.name) };
    if (go && own(go)) return { ok: false, error: YOURS(called(go)) };
    if (m.far && /^(press|on|off|choose)$/.test(m.do) && several(controls(box), e, m.name || m.text)) return { ok: false, error: `There are several “${f.name}” there. Press the right one at the PC.` };
    if (m.far && m.do !== "type" && FAR.test(names(e).join(" "))) return { ok: false, error: AT_PC };
    if ((m.do === "press" || m.do === "choose" && !e.matches("select")) && !m.sure && WEIGHTY.test(f.name)) return { ok: false, needs: f.name };
    await wait(140); if (!e.isConnected) return { ok: false, error: "The section was just redrawn. Say it again." };
    if (own(e)) return { ok: false, error: YOURS(called(e)) };                                    // it became a question in this very moment
    if (window.goSee && e.getClientRects().length) { const r = e.getBoundingClientRect(); if (r.top < 0 || r.bottom > innerHeight) window.goSee(e); }
    flash(e);
    if (m.do === "type") { fill(e, m.text); last = f; return { ok: true, name: f.name, say: `Typed it into ${f.name.toLowerCase()}.` }; }
    if (m.do === "enter") {
      const form = e.closest("form");
      if (form && form.requestSubmit) form.requestSubmit(); else for (const t of ["keydown", "keypress", "keyup"]) e.dispatchEvent(new KeyboardEvent(t, { key: "Enter", code: "Enter", keyCode: 13, bubbles: true, cancelable: true }));
      return { ok: true, name: f.name, say: "And confirmed." };
    }
    if (m.do === "choose" && e.matches("select")) {
      const o = option(e, m.text); if (!o) return { ok: false, error: `${f.name} has no “${m.text}”. It has ${[...e.options].slice(0, 6).map(x => x.text).join(", ")}.` };
      e.value = o.value; e.dispatchEvent(new Event("input", { bubbles: true })); e.dispatchEvent(new Event("change", { bubbles: true }));
      return { ok: true, name: f.name, say: `Chose ${o.text.trim()}.` };
    }
    if (m.do === "on" || m.do === "off") {
      if (kindOf(e) === "switch" && isOn(e) === (m.do === "on")) return { ok: true, name: f.name, say: `${f.name} is already ${m.do}.` };
      if (WEIGHTY.test(f.name) && !m.sure) return { ok: false, needs: f.name };
      const name = shown(e); e.click(); await wait(500); if (shown(e) !== name) turned.add(e);
      const now = e.isConnected ? e : (find(box, f.name) || {}).e;
      return now && kindOf(now) === "switch" && isOn(now) !== (m.do === "on") ? { ok: false, error: `I pressed ${f.name}, and it is still ${isOn(now) ? "on" : "off"}.` } : { ok: true, name: f.name, say: `${f.name}: ${m.do}.` };
    }
    // press: what the page says about it in the next moment belongs to the answer
    const note = document.getElementById("order-note"), was = note && !note.hidden ? note.innerText : "";
    const before = controls(box).filter(asks).map(called), name = shown(e);
    e.click(); await wait(420); if (shown(e) !== name) turned.add(e);
    const n2 = document.getElementById("order-note"), said = n2 && !n2.hidden && n2.innerText !== was ? n2.innerText.replace(/\s+/g, " ").trim() : "";
    if (!said && controls(box).some(x => asks(x) && !before.includes(called(x)))) return { ok: true, name: f.name, say: `Pressed ${f.name}. It asks once more, and that answer is your own click.` };
    return said ? { ok: false, name: f.name, error: `I pressed ${f.name}, and the page says: ${said}` } : { ok: true, name: f.name, say: `Pressed ${f.name}.` };
  }
  function chosen(box, m) {
    if (m.name) { const f = find(box, m.name, ["list"]); if (f) return f; }
    for (const e of controls(box)) if (e.matches("select") && option(e, m.text || m.name)) return { e, s: .9, name: called(e) || "the list" };
    return find(box, m.text || m.name, ["button", "switch"]);
  }
  const missing = (box, m) => { const h = there(box); return `There is no “${m.name || m.text}” in that section.${h ? ` It has ${h}.` : ""}`; };

  const post = (u, b) => fetch(u, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(b) }).then(r => r.json()).catch(() => ({}));
  addEventListener("bucs-msg", async ev => {
    const m = ev.detail || {}; if (m.type !== "dash-do" || !m.id) return;
    if (m.ts && Date.now() / 1000 - m.ts > 5) return;                                             // an old one, kept while the line was away
    if (document.hidden) await wait(260);
    if (!(await post("/api/dash/claim", { id: m.id })).yours) return;
    if (m.far) { window.bucsFor = m.id; clearTimeout(window.bucsForEnd); }                       // what this press sends is the other device's order (app.js, main.auth_gate)
    let r; try { r = await work(m); } catch (e) { r = { ok: false, error: "The section did not take it: " + e.message }; }
    if (m.far) window.bucsForEnd = setTimeout(() => { window.bucsFor = ""; }, 2500);
    post("/api/dash/answer", { id: m.id, ...r });
  });
  window.DashHands = { work, controls, names, score, find, own };
})();
