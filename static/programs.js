/* PROGRAMS · v10.2 (programs.py) · every program of this computer by its name, wherever a command is typed.
   Command bar, SIDEKICK CORE and HYPERDRIVE: after "open …" or "switch to …" the matching programs appear at the field. ↑ ↓ choose, Enter opens, Tab only
   completes, Esc closes. COMMAND NEXUS (Ctrl+K) lists them between the sections.
   The names come from GET /api/programs, which answers on the computer itself and to a COMMANDER only; everywhere else nothing appears and
   typing works as before. What is chosen is sent as the sentence "open the … app": the same way as a spoken command, nothing else. */
(function () {
  "use strict";
  const ASK = /^\s*(?:please\s+)?(open|launch|start|fire up|switch to|bring up)\s+(?:the\s+|my\s+)?(\S[^\n]{0,40})$/i;
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const plain = s => String(s || "").toLowerCase().normalize("NFKD").replace(/[^\p{L}\p{N}+#]+/gu, " ").trim();
  const sentence = (verb, name) => `${verb} the ${name}${/\b(?:app|application|program)$/i.test(name) ? "" : " app"}`;
  let names = [], again = 0, busy = null, count = 0;

  function load() {
    if (Date.now() < again) return Promise.resolve();
    return busy = busy || fetch("/api/programs").then(r => r.json()).catch(() => ({})).then(d => {
      names = (d.names || []).map(n => ({ n, p: plain(n) }));
      again = Date.now() + (names.length ? 6e5 : 15e3);         // BUCS reads the list shortly after it has started
      busy = null;
    });
  }

  /* begins with it · a word begins with it · its first letters ("vsc" is Visual Studio Code) · contains it */
  function best(text, most = 6) {
    const w = plain(text), short = w.replace(/ /g, "");
    if (!w) return [];
    const how = p => p === w ? -1 : p.startsWith(w) ? 0 : p.includes(" " + w) ? 1
      : short.length > 1 && p.split(" ").map(x => x[0]).join("").startsWith(short) ? 2 : w.length > 2 && p.includes(w) ? 3 : 9;
    return names.map(x => [how(x.p), x]).filter(x => x[0] < 9).sort((a, b) => a[0] - b[0] || a[1].p.length - b[1].p.length || (a[1].p < b[1].p ? -1 : 1)).slice(0, most).map(x => x[1].n);
  }

  /* Open one and wait for the real answer: {ok, say} */
  async function open(name) {
    const seen = new Map();
    let id = null, tell;
    const answer = new Promise(r => { tell = r; });
    const on = e => {
      const m = e.detail || {};
      if (m.type !== "cmd" || !["done", "failed", "cancelled"].includes(m.stage)) return;
      seen.set(m.id, m);
      if (m.id === id) tell(m);
    };
    window.addEventListener("bucs-msg", on);
    try {
      const r = await fetch("/api/command", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ text: sentence("open", name), source: "ui", speak: false }) }).then(x => x.json());
      if (!r.ok) return { ok: false, say: r.error || "BUCS refused." };
      id = r.id;
      const m = seen.get(id) || await Promise.race([answer, new Promise(x => setTimeout(x, 15e3))]);
      return m ? { ok: m.stage === "done" && m.acted !== false, say: m.reply || m.error || m.stage } : { ok: false, say: "BUCS has not answered yet." };
    } catch (e) { return { ok: false, say: e.message }; }
    finally { window.removeEventListener("bucs-msg", on); }
  }

  function attach(input, down) {
    const field = input.form, box = document.createElement("ul"), id = "pg-" + (++count);
    let shown = [], on = -1, verb = "open";
    box.className = "pg-list" + (down ? " pg-down" : ""); box.id = id; box.hidden = true;
    box.setAttribute("role", "listbox"); box.setAttribute("aria-label", "Programs on this computer");
    field.classList.add("pg-field"); field.appendChild(box);
    input.setAttribute("aria-controls", id); input.setAttribute("aria-autocomplete", "list");
    const hide = () => { box.hidden = true; on = -1; shown = []; input.removeAttribute("aria-activedescendant"); };
    const mark = () => {
      box.querySelectorAll("li").forEach((li, i) => li.setAttribute("aria-selected", i === on));
      if (on < 0) input.removeAttribute("aria-activedescendant"); else input.setAttribute("aria-activedescendant", id + "-" + on);
    };
    async function show() {
      if (!ASK.test(input.value)) return hide();
      await load();
      const m = ASK.exec(input.value), list = m && document.activeElement === input ? best(m[2]) : [];
      if (!list.length) return hide();
      verb = m[1].toLowerCase(); shown = list; on = -1;
      box.innerHTML = list.map((n, i) => `<li role="option" id="${id}-${i}" data-i="${i}" aria-selected="false"><i aria-hidden="true">${esc([...n][0].toUpperCase())}</i><span>${esc(n)}</span></li>`).join("")
        + `<li class="pg-foot" role="presentation">PROGRAMS<span>↑ ↓ ENTER</span></li>`;
      box.hidden = false;
    }
    function take(i, send) {
      input.value = sentence(verb, shown[i]);
      hide();
      if (send) input.form.requestSubmit(); else input.focus();
    }
    input.addEventListener("input", show);
    input.addEventListener("blur", () => setTimeout(hide, 150));
    field.addEventListener("keydown", e => {                    // before the field's own Enter
      if (box.hidden || e.isComposing || e.target !== input) return;
      const n = shown.length, step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
      if (step) { on = on < 0 ? (step > 0 ? 0 : n - 1) : (on + step + n) % n; mark(); }
      else if (e.key === "Enter" && on >= 0 && !e.shiftKey) take(on, true);
      else if (e.key === "Tab" && !e.shiftKey) take(Math.max(0, on), false);
      else if (e.key === "Escape") { hide(); if (down) { e.preventDefault(); return; } }       // HYPERDRIVE: Esc twice stops everything, so this one has to count too
      else { if (e.key === "Enter") hide(); return; }
      e.preventDefault(); e.stopPropagation();
    }, true);
    box.addEventListener("pointerdown", e => e.preventDefault());        // the field keeps the cursor
    box.addEventListener("click", e => { const li = e.target.closest("li[data-i]"); if (li) take(+li.dataset.i, true); });
  }

  window.BucsPrograms = { load, best, open, same: (a, b) => plain(a) === plain(b), verb: ASK };
  const FIELDS = { "ask-input": false, "core-in": false, "hd-in": true };       // true: opens downwards, there is no room above
  // when a field is used for the first time, so also one that its section drew later; the first letter counts too, for a field that had the cursor already
  for (const use of ["focusin", "input"]) document.addEventListener(use, e => {
    const t = e.target;
    if (!Object.hasOwn(FIELDS, t.id) || !t.form || t.dataset.pg) return;
    t.dataset.pg = "1";
    attach(t, FIELDS[t.id]);
  }, true);                                                    // before the field itself hears it: the list sees that very letter
})();
