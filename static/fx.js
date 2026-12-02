/* BUCS · MOTION LAYER (v9.6) — smooth, cheap, accessible.
   · Panels below the fold glide in the first time they scroll into view (transform/opacity only,
     one IntersectionObserver, nothing hidden without JS, everything shown after 4 s regardless).
   · BUCSFX.countUp(el, to): numbers count up to their real value (the final value is always set).
   prefers-reduced-motion: all of it is skipped. */
(function () {
  "use strict";
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;

  function countUp(el, to, ms = 700) {
    if (!el || !isFinite(to)) return;
    if (reduce) { el.textContent = Math.round(to).toLocaleString(); return; }
    const from = parseFloat(String(el.dataset.fxv || "0")) || 0;
    el.dataset.fxv = to;
    if (from === to) { el.textContent = Math.round(to).toLocaleString(); return; }
    const t0 = performance.now();
    const step = t => {
      const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 3);
      el.textContent = Math.round(from + (to - from) * e).toLocaleString();
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
    setTimeout(() => { el.textContent = Math.round(to).toLocaleString(); }, ms + 120);
  }
  window.BUCSFX = { countUp };
  if (reduce) return;

  // 1 · glide-in for panels below the fold
  function reveal() {
    const blocks = [...document.querySelectorAll("body > section, body > main > *, .feature-row")];
    const fold = innerHeight * 1.05;
    const pending = blocks.filter(b => b.getBoundingClientRect().top > fold && !b.classList.contains("fx-in"));
    if (!pending.length || !("IntersectionObserver" in window) || navigator.webdriver) return;
    pending.forEach(b => b.classList.add("fx-pend"));
    let fired = false;
    const show = b => {                                   // animate in, then leave the element exactly as it was
      b.classList.add("fx-anim"); b.classList.remove("fx-pend");
      setTimeout(() => b.classList.remove("fx-anim"), 800);
    };
    const io = new IntersectionObserver(es => { fired = true; es.forEach(e => {
      if (!e.isIntersecting) return;
      show(e.target); io.unobserve(e.target);
    }); }, { rootMargin: "0px 0px -6% 0px", threshold: 0.04 });
    pending.forEach(b => io.observe(b));
    // safety net: if the observer never reports (a broken embed), nothing may stay hidden
    setTimeout(() => { if (!fired) { io.disconnect(); pending.forEach(b => b.classList.remove("fx-pend")); } }, 4000);
  }

  const go = () => requestAnimationFrame(reveal);
  if (document.readyState === "complete") go(); else addEventListener("load", go, { once: true });
})();
