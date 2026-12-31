/* v10 · LIVE LINE (liveline.py): every section's data over one open connection instead of six that queue.
   It sits underneath fetch(): GET /api/... goes through the line when it is up, and as a normal request when it is not, so
   sections need not know about it.
     bucsLine.watch("/api/x", seconds, fn, ["event", …])   fn(data) now and whenever it changes; returns a function that stops it
     bucsLine.stat()                                       what the line did, for the diagnosis */
(() => {
  "use strict";
  if (window.bucsLine || !("WebSocket" in window)) return;
  const native = window.fetch.bind(window), open = new Map(), kept = new Map(), odd = new Set(), eyes = new Map(), T0 = performance.now();
  const st = { asked: 0, same: 0, direct: 0, pushed: 0, drops: 0, ms: [] };
  let ws = null, up = false, ever = false, n = 0, tries = 0, timer = 0, out = [];
  const bare = p => p.split("?")[0];

  function send(m) { if (!out.length) queueMicrotask(() => { const b = out; out = []; if (up) ws.send(JSON.stringify(b)); }); out.push(m); }
  function connect() {
    clearTimeout(timer); timer = 0;
    if (ws || window._bucsStopping) return;
    let s; try { s = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/line`); } catch (e) { return; }
    ws = s;
    const slow = setTimeout(() => { if (!up && ws === s) s.close(); }, 6000);
    s.onopen = () => {
      clearTimeout(slow); up = ever = true; tries = 0; kept.clear();
      if (document.hidden) send({ v: 0 });
      for (const [i, q] of open) send({ i, p: q.p });                       // asked while the line was opening
      for (const [p, w] of eyes) send({ w: p, s: w.s, on: w.on });
    };
    s.onclose = () => {
      clearTimeout(slow); if (ws !== s) return;
      if (up) st.drops++;
      ws = null; up = false; out = [];
      for (const [i, q] of [...open]) { open.delete(i); direct(q); }          // nothing is lost: the rest goes the normal way
      timer = setTimeout(connect, ever || tries < 2 ? Math.min(15000, 700 * Math.pow(1.8, tries++)) : 600000);      // a server without the line (before v10) is asked again rarely
    };
    s.onerror = () => { try { s.close(); } catch (e) {} };
    s.onmessage = e => {
      const cut = e.data.indexOf("\n"), h = JSON.parse(e.data.slice(0, cut)), body = e.data.slice(cut + 1);
      if (h.w !== undefined) {
        const w = eyes.get(h.w); if (!w) return;
        if (h.n) return poll(h.w, w);
        st.pushed++; let d; try { d = JSON.parse(body); } catch (x) { return; }
        w.last = d; w.code = h.s; for (const f of [...w.fns]) try { f(d, h.s); } catch (x) { console.error(x); }
        return;
      }
      const q = open.get(h.i); if (!q) return; open.delete(h.i);
      if (h.n) { odd.add(bare(q.p)); return direct(q); }
      const text = h.e ? kept.get(q.p) : body;
      if (text === undefined) return direct(q);
      if (h.e) st.same++; else if (h.k) kept.set(q.p, body); else kept.delete(q.p);
      if (st.ms.push(Math.round(performance.now() - q.t)) > 400) st.ms.shift();
      const r = new Response([204, 205, 304].includes(h.s) ? null : text, { status: h.s, headers: { "content-type": h.t } });
      if (h.e) r.unchanged = true;
      q.ok(r);
    };
  }
  function direct(q) { st.direct++; native(q.p, q.init).then(q.ok, q.no); }
  function get(p, init) {
    return new Promise((ok, no) => {
      const q = { p, init, ok, no, t: performance.now() };
      if (odd.has(bare(p)) || !(up || (ws && !tries && q.t - T0 < 4000))) return direct(q);
      st.asked++; open.set(++n, q); if (up) send({ i: n, p, ...(kept.has(p) ? { k: 1 } : {}) });
    });
  }
  /* without the line a watched address is simply asked again and again */
  function poll(p, w) {
    if (w.t) return;
    const go = async () => { if (!document.hidden) try { const r = await native(p), d = await r.json(), s = JSON.stringify(d); if (s !== w.s0) { w.s0 = s; w.last = d; w.code = r.status; for (const f of [...w.fns]) f(d, r.status); } } catch (e) {} };
    w.t = setInterval(go, Math.max(1500, w.s * 1000)); go();
  }
  function watch(p, seconds, fn, on) {
    let w = eyes.get(p);
    if (w) { w.fns.add(fn); if (w.last !== undefined) fn(w.last, w.code || 200); }
    else {
      w = { fns: new Set([fn]), s: seconds, on: on || [], last: undefined, t: 0 }; eyes.set(p, w);
      if (up) send({ w: p, s: seconds, on: w.on });
      setTimeout(() => { if (w.last === undefined && !up) poll(p, w); }, 2500);
    }
    return () => { w.fns.delete(fn); if (!w.fns.size) { eyes.delete(p); clearInterval(w.t); if (up) send({ w: p, off: 1 }); } };
  }
  document.addEventListener("visibilitychange", () => { if (up) send({ v: document.hidden ? 0 : 1 }); else if (!document.hidden && ever) { tries = 0; connect(); } });
  for (const e of ["online", "pageshow"]) addEventListener(e, () => { if (!ws) { tries = 0; connect(); } });
  addEventListener("bucs-msg", e => { if (e.detail && e.detail.type === "snapshot" && !ws) { tries = 0; connect(); } });     // BUCS is back
  window.bucsLine = {
    get, watch, get up() { return up; },
    stat: () => { const m = [...st.ms].sort((a, b) => a - b); return { ...st, ms: undefined, up, waiting: open.size, watched: eyes.size, median: m[m.length >> 1], p90: m[Math.floor(m.length * 0.9)], worst: m[m.length - 1], odd: [...odd] }; },
  };
  connect();
})();
