/* v10.9 · THE BUTTONS OF A DEVICE, drawn once for every place that shows devices (DEVICES, ALL DEVICES).
   A control comes from /api/devices ("controls": what THIS device said it can do) and is pressed at /api/devices/{id}/press or /file.
   Nothing changes on the page before the device has answered. */
(() => {
  "use strict";
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const GROUPS = [["power", "POWER"], ["sound", "SOUND"], ["picture", "PICTURE"], ["input", "INPUT AND APPS"], ["play", "SHOW AND PLAY"], ["print", "PRINT"], ["keys", "REMOTE"], ["more", "MORE"]];
  const last = new Map();                       // what a device answered: it stays readable when the list is drawn again
  const PAD = ["up", "left", "ok", "right", "down"], ARROW = { up: "▲", down: "▼", left: "◀", right: "▶", ok: "OK" };
  const pad = k => (PAD.find(p => k === p || k === "key_" + p || k === "key:" + p) || "");
  const num = (v, u) => u === "s" ? `${Math.floor(v / 60)}:${String(Math.floor(v % 60)).padStart(2, "0")}` : `${v}${u && u !== "s" ? u : ""}`;
  const one = c => {
    const k = `data-ck="${esc(c.key)}"`, n = esc(c.label);
    if (c.type === "slider") return `<label class="dc-slide"><span>${n}</span><input type="range" ${k} min="${c.min ?? 0}" max="${c.max ?? 100}" step="${c.step ?? 1}" value="${c.value ?? c.min ?? 0}" aria-label="${n}" data-unit="${esc(c.unit || "")}"><output>${c.value == null ? "–" : num(c.value, c.unit)}</output></label>`;
    if (c.type === "toggle") return `<button type="button" class="cmd-btn dv-mini dc-t ${c.value ? "on" : ""}" ${k} data-on="${c.value ? 1 : 0}" aria-pressed="${!!c.value}">${n}<b>${c.value == null ? "–" : c.value ? "ON" : "OFF"}</b></button>`;
    if (c.type === "choice") return `<label class="dc-pick"><span>${n}</span><select class="dv-in" ${k} aria-label="${n}">${c.value == null || !(c.options || []).some(o => String(o[0]) === String(c.value)) ? `<option value="" selected disabled>choose…</option>` : ""}${(c.options || []).map(o => `<option value="${esc(o[0])}" ${String(o[0]) === String(c.value) ? "selected" : ""}>${esc(o[1])}</option>`).join("")}</select></label>`;
    if (c.type === "text") return `<form class="dc-text" ${k}${c.empty ? " data-empty" : ""}><input class="dv-in" value="${esc(c.value ?? "")}" maxlength="${c.max ?? 2000}" placeholder="${n}" aria-label="${n}"><button class="cmd-btn dv-mini" type="submit">${esc(c.go || "SEND")}</button></form>`;
    if (c.type === "media") return `<form class="dc-text dc-media" ${k}><label class="cmd-btn dv-mini">${n}<input type="file" ${c.accept ? `accept="${esc([].concat(c.accept).join(","))}"` : ""}></label>${c.url === false ? "" : `<input class="dv-in" maxlength="2000" placeholder="or an address: https://…" aria-label="Address"><button class="cmd-btn dv-mini" type="submit">SHOW IT</button>`}</form>`;
    if (c.href) return `<a class="cmd-btn dv-mini" href="${esc(c.href)}" target="_blank" rel="noopener noreferrer">${n}</a>`;
    return `<button type="button" class="cmd-btn dv-mini ${pad(c.key) ? "dc-" + pad(c.key) : ""}" ${k} title="${n}" aria-label="${n}">${ARROW[pad(c.key)] || n}</button>`;
  };
  const fresh = id => { const l = last.get(String(id)); return l && Date.now() - l.at < 20000 ? l : null; };
  /* short: only what one reaches for first (ALL DEVICES); otherwise everything, in groups */
  function html(d, short) {
    const cs = (d.controls || []).filter(c => !short || ["power", "sound"].includes(c.group) || c.key === "play" || c.key === "pause" || c.type === "media" || c.group === "print" && c.type !== "choice" && c.type !== "slider");
    if (!cs.length) return "";
    const by = g => cs.filter(c => (c.group || "power") === g);
    return `<div class="dc" data-dc="${esc(d.id)}" data-dn="${esc(d.name)}">${GROUPS.map(([g, t]) => {
      const x = by(g); if (!x.length) return "";
      const arrows = x.filter(c => pad(c.key)), rest = x.filter(c => !pad(c.key));
      return `<div class="dc-g dc-g-${g}"><span class="dc-h">${t}</span>${arrows.length > 3 ? `<div class="dc-pad">${arrows.map(one).join("")}</div>` : arrows.map(one).join("")}<div class="dc-r">${rest.map(one).join("")}</div></div>`;
    }).join("")}${(l => `<p class="dc-say${l && l.bad ? " bad" : ""}" role="status"${l ? "" : " hidden"}>${l ? esc(l.text) : ""}</p>`)(fresh(d.id))}</div>`;
  }
  const say = (box, t, bad) => { if (!box || !box.isConnected) return; const p = box.querySelector(".dc-say"); p.hidden = !t; p.textContent = t || ""; p.classList.toggle("bad", !!bad); };
  const post = async (url, body, head) => { try { const r = await fetch(url, { method: "POST", headers: head || { "content-type": "application/json" }, body: head ? body : JSON.stringify(body) }); const j = await r.json(); return j.ok === undefined ? { ...j, ok: r.ok } : j; } catch (e) { return { ok: false, error: "BUCS did not answer, so this may not have been done." }; } };
  /* asks once more, in place, when it matters; the words come from BUCS */
  function sure(box, q) {
    return new Promise(done => {
      box.querySelectorAll(".dc-sure").forEach(x => x.remove());
      const s = document.createElement("div"); s.className = "dc-sure"; s.setAttribute("role", "alertdialog"); s.setAttribute("data-own", "");      // the answer is a person's own click: no agent presses it (dashhands.js)
      s.innerHTML = `<b></b><span></span><button type="button" class="cmd-btn dv-mini" data-y="1">YES, DO IT</button><button type="button" class="cmd-btn dv-mini" data-y="">NO</button>`;
      s.querySelector("b").textContent = q.what.charAt(0).toUpperCase() + q.what.slice(1) + "?"; s.querySelector("span").textContent = `BUCS asks because ${q.why}.`;
      s.addEventListener("click", e => { const b = e.target.closest("[data-y]"); if (!b) return; e.stopPropagation(); s.remove(); done(!!b.dataset.y); });
      box.append(s); s.querySelector("[data-y='']").focus({ preventScroll: true });
    });
  }
  async function press(box, key, value, file) {
    const id = box.dataset.dc, u = `/api/devices/${encodeURIComponent(id)}`;
    if (box.dataset.busy) {                       // it waits its turn: of a slider, a list or a switch only the last wish counts
      if (file || box.querySelector(".dc-sure")) return say(box, file ? "This device is still busy. Choose the file again in a moment." : "Answer the question first.", true);
      const q = box.queue || (box.queue = []), same = value === undefined ? null : q.find(x => x[0] === key);
      if (same) same[1] = value; else if (q.length < 12) q.push([key, value]);
      return;
    }
    box.dataset.busy = "1"; box.classList.add("busy"); box.queue = [];
    let r;
    for (let x = [key, value, file]; x; x = r.ok && box.queue.shift()) {
      const [k, v, file] = x, go = yes => file ? post(`${u}/file?key=${encodeURIComponent(k)}${yes ? "&yes=1" : ""}`, file, { "content-type": "application/octet-stream", "X-Name": encodeURIComponent(file.name) }) : post(`${u}/press`, { key: k, value: v, yes });
      say(box, "One moment…"); r = await go(false);
      const c = box.querySelector(`[data-ck="${CSS.escape(k)}"]`);
      if (r.ask) { say(box, ""); r = await sure(box, r) ? (say(box, "One moment…"), await go(true)) : { ok: false, error: "Nothing was done.", no: true }; const f = c && (c.tagName === "FORM" ? c.querySelector("button") || c.querySelector("input") : c); if (f) f.focus({ preventScroll: true }); }
      if (r.ok && c && c.matches(".dc-text")) { const i = c.querySelector("input:not([type=file])"); if (i) { if ("empty" in c.dataset) i.defaultValue = i.value; else i.value = i.defaultValue; } }
    }
    delete box.dataset.busy; box.classList.remove("busy");
    const text = r.ok ? r.say || (r.sure === false ? "Sent. This device does not confirm it." : "Done.") : r.error || "It did not work.";
    last.set(id, { text, bad: !r.ok && !r.no, at: Date.now() });
    dispatchEvent(new CustomEvent("bucs-device", { detail: { id, device: r.device, ok: r.ok, text } }));
    const now = document.querySelectorAll(`[data-dc="${CSS.escape(id)}"]`); (now.length ? now : [box]).forEach(b => say(b, text, !r.ok && !r.no));
  }
  const of = e => { const c = e.target.closest("[data-ck]"), box = c && c.closest("[data-dc]"); return box ? [c, box] : []; };
  document.addEventListener("click", e => { const [c, box] = of(e); if (c && c.tagName === "BUTTON") press(box, c.dataset.ck, c.classList.contains("dc-t") ? c.dataset.on !== "1" : undefined); });
  document.addEventListener("input", e => { const [c] = of(e); if (c && c.type === "range") { c.dataset.was = "1"; c.nextElementSibling.textContent = num(+c.value, c.dataset.unit); } });
  document.addEventListener("change", e => {
    const [c, box] = of(e); if (!c) return;
    c.removeAttribute("data-was");
    if (e.target.type === "file") { e.target.removeAttribute("data-open"); const f = e.target.files[0]; e.target.value = ""; if (!f) return; if (f.size > 100 * 1048576) return say(box, "That file is larger than 100 MB.", true); press(box, c.dataset.ck, undefined, f); }
    else if (c.type === "range") press(box, c.dataset.ck, +c.value);
    else if (c.tagName === "SELECT") press(box, c.dataset.ck, c.value);
  });
  document.addEventListener("submit", e => {
    const [c, box] = of(e); if (!c || c.tagName !== "FORM") return; e.preventDefault();
    const v = c.querySelector("input:not([type=file])").value.trim(); if (!v && !("empty" in c.dataset)) return say(box, "Write something first.", true);
    press(box, c.dataset.ck, c.classList.contains("dc-media") ? { url: v } : v);
  });
  /* dragged out and back again: "input" came, "change" never does */
  let hand = null;                              // the slider under a finger or the mouse, also while it stands still
  document.addEventListener("pointerdown", e => { hand = e.target.matches && e.target.matches(".dc input[type=range]") ? e.target : null; }, true);
  for (const t of ["pointerup", "pointercancel"]) document.addEventListener(t, () => { hand = null; }, true);
  for (const t of ["pointerup", "pointercancel", "keyup", "focusout"]) document.addEventListener(t, () => setTimeout(() => document.querySelectorAll(".dc [data-was]").forEach(i => { if (i !== hand) i.removeAttribute("data-was"); }), 300));
  /* the window for choosing a file is open: the list waits */
  const picks = e => e.target.matches && e.target.matches(".dc-media input[type=file]");
  document.addEventListener("click", e => { if (picks(e)) e.target.dataset.open = "1"; }, true);
  document.addEventListener("cancel", e => { if (picks(e)) e.target.removeAttribute("data-open"); }, true);
  /* the page is drawn again every 30 s: not while somebody has a hand on it. That a slider or a list still has the focus is no hand */
  const open = a => { try { return a.matches(".dc select:open"); } catch (e) { return a.matches(".dc select"); } };
  const held = root => { const a = document.activeElement; return !!(root && (root.querySelector("[data-was], [data-open], .dc-sure, .dc.busy") || hand && root.contains(hand) || root.contains(a) && (a.matches(".dc-text input:not([type=file])") && a.value !== a.defaultValue || open(a)))); };
  /* draws a list again and leaves half-typed words and the place of the keyboard where they were */
  function redraw(list, draw) {
    const where = e => { const c = e.closest("[data-ck]"), b = c && c.closest("[data-dc]"); return b ? [b.dataset.dc, c.dataset.ck] : null; };
    const now = ([d, k]) => list.querySelector(`[data-dc="${CSS.escape(d)}"] [data-ck="${CSS.escape(k)}"]`), text = "input:not([type=file])";
    const typed = [...list.querySelectorAll(`.dc-text ${text}`)].filter(i => i.value !== i.defaultValue).map(i => [where(i), i.value]);
    const a = document.activeElement, at = list.contains(a) ? where(a) : null;
    draw();
    for (const [w, v] of typed) { const f = now(w), i = f && f.querySelector(text); if (i) i.value = v; }
    const f = at && now(at); if (f) (f.tagName === "FORM" ? f.querySelector(a.tagName === "BUTTON" ? "button" : a.type === "file" ? "input[type=file]" : text) : f).focus({ preventScroll: true });
  }
  window.bucsControls = { html, held, redraw, sure };
})();
