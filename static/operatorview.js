/* BUCS · OPERATOR VIEW (v9.6)
   Docks the operator camera beside the dashboard so you can watch it while you scroll.
   The camera panel (#operator-cam, with its live <video>) is moved into a fixed dock on the right
   (top on phones); the dashboard is scaled to the remaining width so its desktop layout is kept.
   Drag the divider to resize (25–60 %); the split is remembered in this browser only.
   Voice: "operator view", "view from the camera", "close operator view". */
(function () {
  "use strict";
  const KEY = "bucs.opview.frac";
  let dock = null, holder = null, frac = 0.42, active = false;
  try { const v = parseFloat(localStorage.getItem(KEY)); if (v >= 0.25 && v <= 0.6) frac = v; } catch (e) {}

  const cam = () => document.getElementById("operator-cam");
  const narrow = () => innerWidth < 900;

  function apply() {
    const b = document.body;
    b.style.setProperty("--op-frac", String(frac));
    b.style.setProperty("--op-zoom", narrow() ? "1" : String(+(1 - frac).toFixed(3)));
    b.classList.toggle("op-narrow", narrow());
    dispatchEvent(new Event("resize"));                 // maps and canvases re-measure
  }

  function build() {
    dock = document.createElement("aside");
    dock.id = "op-dock";
    dock.setAttribute("aria-label", "Operator view: camera docked beside the dashboard");
    dock.innerHTML = `<div class="opd-bar"><span class="opd-title">◉ OPERATOR VIEW</span>
      <span class="opd-hint">dashboard keeps scrolling on the left · drag the edge to resize</span>
      <button type="button" class="opd-close" title="Close operator view (Esc)">✕ CLOSE</button></div>
      <div class="opd-body"></div><div class="opd-grip" title="drag to resize" role="separator" aria-orientation="vertical"></div>`;
    dock.querySelector(".opd-close").addEventListener("click", off);
    const grip = dock.querySelector(".opd-grip");
    grip.addEventListener("pointerdown", e => {
      if (narrow()) return;
      e.preventDefault(); grip.setPointerCapture(e.pointerId);
      const move = ev => { frac = Math.min(0.6, Math.max(0.25, 1 - ev.clientX / innerWidth)); apply(); };
      const up = () => { grip.removeEventListener("pointermove", move); grip.removeEventListener("pointerup", up);
        try { localStorage.setItem(KEY, String(frac)); } catch (e2) {} };
      grip.addEventListener("pointermove", move); grip.addEventListener("pointerup", up);
    });
    document.body.appendChild(dock);
  }

  function on() {
    const c = cam(); if (!c || active) return !!c;
    if (!dock) build();
    holder = document.createComment("operator-cam home");
    c.parentNode.insertBefore(holder, c);
    dock.querySelector(".opd-body").appendChild(c);
    c.classList.add("op-docked");
    active = true;
    document.body.classList.add("op-split");
    apply();
    const v = document.getElementById("cam-video");
    if (v && v.srcObject) v.play().catch(() => {});     // moving a <video> can pause it
    else if (!c.classList.contains("live")) { const t = document.getElementById("cam-toggle"); if (t) t.click(); }
    syncBtn();
    return true;
  }

  function off() {
    if (!active) return;
    const c = cam();
    if (c && holder && holder.parentNode) { holder.parentNode.insertBefore(c, holder); holder.remove(); }
    if (c) c.classList.remove("op-docked");
    holder = null; active = false;
    document.body.classList.remove("op-split", "op-narrow");
    dispatchEvent(new Event("resize"));
    const v = document.getElementById("cam-video"); if (v && v.srcObject) v.play().catch(() => {});
    syncBtn();
  }

  function syncBtn() {
    const b = document.getElementById("cam-dock");
    if (!b) return;
    // icon-only (the 190 px camera card has no room for a word; v9.8 alignment fix)
    b.textContent = "⧉";
    b.setAttribute("aria-pressed", active ? "true" : "false");
    b.setAttribute("aria-label", active ? "Undock the operator view" : "Dock the camera beside the dashboard");
    b.title = active ? "Undock the operator view (Esc)" : "Operator view: dock the camera beside the dashboard while you scroll";
  }

  function addButton() {
    const head = document.querySelector("#operator-cam .cam-head");
    if (!head || document.getElementById("cam-dock")) return;
    const b = document.createElement("button");
    b.type = "button"; b.id = "cam-dock"; b.className = "cam-dock";
    b.title = "Operator view: dock the camera beside the dashboard while you scroll";
    b.addEventListener("click", () => (active ? off() : on()));
    // keep the header a clean 3-column row: AI · title · [dock + camera] (no wrapping, no overlap)
    const tog = document.getElementById("cam-toggle");
    const grp = document.createElement("span");
    grp.className = "cam-head-r";
    head.insertBefore(grp, tog || null);
    grp.appendChild(b);
    if (tog) grp.appendChild(tog);
    syncBtn();
  }

  addEventListener("keydown", e => {
    if (e.key === "Escape" && !e.defaultPrevented && active && !document.fullscreenElement && !document.documentElement.classList.contains("ss-lock")) off();      // the lowest layer: last
  });
  addEventListener("resize", () => { if (active) { const z = narrow() ? "1" : String(+(1 - frac).toFixed(3));
    if (document.body.style.getPropertyValue("--op-zoom") !== z) apply(); } });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", addButton); else addButton();

  window.OperatorView = { on, off, toggle: () => (active ? off() : on()), get active() { return active; } };
})();
