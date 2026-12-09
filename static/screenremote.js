/* SCREEN LINK · touchpad control, receiver side (v9.12). Runs on the display page of a cast TV
   or a display window. The laptop's dashboard captures its touchpad (pointer lock) and sends
   relative moves, clicks, scrolling and keys here, over the cast connection (Presentation API)
   or postMessage from the window that opened this one. Only those two channels are accepted:
   both exist only between this display and the BUCS dashboard that started it.
   This page draws a cursor and replays the input on the live dashboard in the iframe (same
   origin), so the TV's dashboard can be used from the laptop's touchpad and keyboard. */
(function () {
  "use strict";
  const cur = document.createElement("div");
  cur.className = "dp-cursor"; cur.hidden = true;
  cur.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 2.5v17.2l4.7-4.4 3 6.6 2.9-1.3-3-6.5h6.6z"/></svg>`;
  document.body.appendChild(cur);
  const badge = document.createElement("div");
  badge.className = "dp-remote-badge"; badge.hidden = true; badge.textContent = "🖱 CONTROLLED FROM THE LAPTOP";
  document.body.appendChild(badge);

  let x = innerWidth / 2, y = innerHeight / 2, buttons = 0, hideT = 0, downAt = null, lastTarget = null;

  const frameWin = () => { const f = document.querySelector(".dp-iframe"); try { return f && f.contentWindow && f.contentDocument ? f : null; } catch (e) { return null; } };
  function at() {
    // the dashboard iframe fills the page, so its coordinates are the page's
    const f = frameWin();
    if (f) { const d = f.contentDocument, r = f.getBoundingClientRect(); const cx = x - r.left, cy = y - r.top; return { doc: d, win: f.contentWindow, el: d.elementFromPoint(cx, cy) || d.body, cx, cy }; }
    return { doc: document, win: window, el: document.elementFromPoint(x, y) || document.body, cx: x, cy: y };
  }
  function show() {
    cur.hidden = false; badge.hidden = false;
    cur.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
    clearTimeout(hideT); hideT = setTimeout(() => { cur.hidden = true; badge.hidden = true; }, 8000);
  }
  function fire(type, t, extra) {
    const W = t.win, base = { bubbles: true, cancelable: true, composed: true, clientX: t.cx, clientY: t.cy, screenX: t.cx, screenY: t.cy, view: W, buttons, ...extra };
    const isPtr = type.startsWith("pointer");
    const Ctor = isPtr && W.PointerEvent ? W.PointerEvent : W.MouseEvent;
    try { t.el.dispatchEvent(new Ctor(type, isPtr ? { pointerId: 1, pointerType: "mouse", isPrimary: true, ...base } : base)); } catch (e) {}
  }
  function hover(t) {
    if (t.el !== lastTarget) {
      if (lastTarget) { try { lastTarget.dispatchEvent(new t.win.MouseEvent("mouseout", { bubbles: true, relatedTarget: t.el })); } catch (e) {} }
      fire("pointerover", t); fire("mouseover", t); lastTarget = t.el;
    }
    fire("pointermove", t); fire("mousemove", t);
  }
  function scrollable(el, W, dy, dx) {
    // stop at <body>: the page itself scrolls through the window (body overflow goes to the viewport)
    for (let e = el; e && e !== e.ownerDocument.body && e !== e.ownerDocument.documentElement; e = e.parentElement) {
      const cs = W.getComputedStyle(e);
      if ((dy && /(auto|scroll)/.test(cs.overflowY) && e.scrollHeight > e.clientHeight + 1) ||
          (dx && /(auto|scroll)/.test(cs.overflowX) && e.scrollWidth > e.clientWidth + 1)) return e;
    }
    return null;
  }
  function typeText(doc, text) {
    const el = doc.activeElement;
    if (!el) return;
    if (el.isContentEditable) { doc.execCommand && doc.execCommand("insertText", false, text); return; }
    if (!("value" in el) || el.readOnly || el.disabled) return;
    const s = el.selectionStart ?? el.value.length, e = el.selectionEnd ?? el.value.length;
    try { el.setRangeText(text, s, e, "end"); } catch (x) { el.value += text; }
    el.dispatchEvent(new doc.defaultView.InputEvent("input", { bubbles: true, data: text, inputType: "insertText" }));
  }
  function key(m) {
    const t = at(), doc = t.doc, W = t.win, el = doc.activeElement || doc.body;
    const opts = { key: m.key, code: m.code || "", bubbles: true, cancelable: true, ctrlKey: !!m.ctrl, shiftKey: !!m.shift, altKey: !!m.alt, metaKey: !!m.meta };
    const ok = el.dispatchEvent(new W.KeyboardEvent("keydown", opts));
    if (ok && !m.ctrl && !m.alt && !m.meta) {
      if (m.key.length === 1) typeText(doc, m.key);
      else if (m.key === "Backspace" && "value" in el && !el.readOnly) {
        const s = el.selectionStart, e = el.selectionEnd;
        if (s != null) { el.setRangeText("", s === e ? Math.max(0, s - 1) : s, e, "end"); el.dispatchEvent(new W.InputEvent("input", { bubbles: true, inputType: "deleteContentBackward" })); }
      } else if (m.key === "Enter") {
        if (el.tagName === "TEXTAREA") typeText(doc, "\n");
        else if (el.form) { try { el.form.requestSubmit(); } catch (x) {} }
        else if (el.click && /^(BUTTON|A|SUMMARY)$/.test(el.tagName)) el.click();
      } else if (m.key === "Tab") {
        const f = [...doc.querySelectorAll("a[href],button,input,select,textarea,[tabindex]:not([tabindex='-1'])")].filter(n => !n.disabled && n.offsetParent);
        const i = f.indexOf(el); const n = f[(i + (m.shift ? -1 : 1) + f.length) % f.length]; n && n.focus();
      }
    }
    if (m.ctrl && m.key.toLowerCase() === "a" && "select" in el) el.select();
    el.dispatchEvent(new W.KeyboardEvent("keyup", opts));
  }
  function handle(m) {
    if (!m || typeof m !== "object" || m.bucsRemote !== 1) return;
    if (m.t === "move") {
      x = Math.max(0, Math.min(innerWidth - 2, x + (+m.dx || 0)));
      y = Math.max(0, Math.min(innerHeight - 2, y + (+m.dy || 0)));
      show(); hover(at());
      if (buttons && downAt) fire("mousemove", at());
    } else if (m.t === "down") {
      show(); const t = at(); buttons = m.button === 2 ? 2 : 1; downAt = { x, y };
      fire("pointerdown", t, { button: m.button || 0 }); fire("mousedown", t, { button: m.button || 0 });
      const fo = t.el.closest && t.el.closest("input,textarea,select,button,a,[tabindex],[contenteditable]");
      if (fo && fo.focus) fo.focus(); else if (t.doc.activeElement && t.doc.activeElement.blur) t.doc.activeElement.blur();
    } else if (m.t === "up") {
      show(); const t = at(); const b = m.button || 0; buttons = 0;
      fire("pointerup", t, { button: b }); fire("mouseup", t, { button: b });
      const moved = downAt ? Math.hypot(x - downAt.x, y - downAt.y) : 0; downAt = null;
      if (moved < 8) {
        if (b === 2) fire("contextmenu", t, { button: 2 });
        else {
          const sel = t.el.closest && t.el.closest("select");
          if (sel) { sel.focus(); try { sel.showPicker && sel.showPicker(); } catch (e) {} }
          else if (t.el.click) t.el.click();
        }
      }
    } else if (m.t === "dbl") {
      fire("dblclick", at());
    } else if (m.t === "wheel") {
      show(); const t = at(), dx = +m.dx || 0, dy = +m.dy || 0;
      const ok = t.el.dispatchEvent(new t.win.WheelEvent("wheel", { bubbles: true, cancelable: true, clientX: t.cx, clientY: t.cy, deltaX: dx, deltaY: dy, deltaMode: 0 }));
      if (ok) { const s = scrollable(t.el, t.win, dy, dx); if (s) s.scrollBy(dx, dy); else t.win.scrollBy(dx, dy); }
    } else if (m.t === "key") {
      key(m);
    } else if (m.t === "hello") {
      show();
    }
  }

  // channel 1: a cast session started from the BUCS dashboard
  try {
    const rcv = navigator.presentation && navigator.presentation.receiver;
    if (rcv) rcv.connectionList.then(list => {
      const hook = c => c.addEventListener("message", e => { try { handle(JSON.parse(e.data)); } catch (x) {} });
      list.connections.forEach(hook);
      list.addEventListener("connectionavailable", e => hook(e.connection));
    });
  } catch (e) {}
  // channel 2: the BUCS dashboard window that opened this display window
  addEventListener("message", e => {
    if (e.origin !== location.origin || !window.opener || e.source !== window.opener) return;
    handle(e.data);
  });
  window.BucsScreenRemote = { handle };       // tests
})();
