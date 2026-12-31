/* v10.8 · RUN IT ON MY PC. On a phone the whole dashboard is there, but some buttons work only at the PC itself. When such a button was pressed here and the PC refused it for that reason,
   this offers to press the same button there (POST /api/together/press). Nothing is pressed without that second press. It offers nothing for what the PC would refuse anyway (keys, rights, money),
   for a button whose name stands there twice, and where something was typed on the phone: the PC's page knows nothing of that text. */
(() => {
  "use strict";
  if (/^(127\.|localhost$|\[?::1)/.test(location.hostname) || typeof DASH_TARGETS !== "object") return;
  const SHUT = new Set(["mobile", "together", "decisions", "enterprise", "licence", "fleet", "connections", "phone", "brain", "evolution", "selfheal", "screens", "smartgear"]);      // dashhands.PC_ONLY
  const FAR = /pass ?word|\bkeys?\b|token|permission|\bpair|\bupdate|shut ?down|auto ?pilot|full control|\ballow\b|approve|\bcode\b/i;
  let last = null, box = null, gone = 0; const typed = new Set();
  const label = b => (b.getAttribute("aria-label") || b.innerText || b.title || "").replace(/\s+/g, " ").trim().slice(0, 100);
  const place = el => { let best = null; for (const [k, sel] of Object.entries(DASH_TARGETS)) { let s = null; try { s = document.querySelector(sel); } catch (e) { continue; } const m = s && (s.closest(".bs-card") || s); if (m && m.contains(el) && (!best || best.m.contains(m) && best.m !== m)) best = { k, m }; } return best; };
  addEventListener("click", e => {
    if (e.target.closest && e.target.closest(".far-box")) return; last = null;
    const b = e.target.closest && e.target.closest("button, [role=button]"); if (!b || b.closest("[data-own]")) return;
    const p = place(b), name = label(b); if (!p || !name || SHUT.has(p.k) || FAR.test(name)) return;
    const same = [...p.m.querySelectorAll("button, [role=button]")].filter(x => x.getClientRects().length && label(x) === name).length;
    last = { name, key: p.k, one: same < 2, typed: typed.has(p.k), t: performance.now() };
  }, true);
  for (const t of ["input", "change"]) addEventListener(t, e => { if (!e.isTrusted || !e.target.closest) return; last = null; const p = place(e.target); if (p) typed.add(p.k); }, true);
  function close() { clearTimeout(gone); if (box) box.remove(); box = null; }
  function offer(p, text) {
    close(); box = document.createElement("div"); box.className = "far-box"; box.setAttribute("role", "dialog"); box.setAttribute("aria-label", "Run it on my PC");
    const t = document.createElement("p"), go = document.createElement("button"), no = document.createElement("button"); t.textContent = text; go.type = no.type = "button"; go.className = "hd-chip go"; no.className = "hd-chip"; go.textContent = `PRESS “${p.name.toUpperCase()}” ON MY PC`; no.textContent = "NO"; box.append(t, go, no); document.body.append(box);
    no.addEventListener("click", close); let sure = false; const mine = box;
    go.addEventListener("click", async () => {
      go.disabled = true; t.textContent = "Your PC does it…"; const r = await bucsOrder("/api/together/press", { section: p.key, do: "press", name: p.name, sure }); if (box !== mine) return;
      if (!r.ok && r.needs && !["control", "https"].includes(r.needs)) { sure = true; go.disabled = false; go.textContent = "YES, PRESS IT"; t.textContent = `“${r.needs}” can't be undone. Press it on your PC?`; return; }
      t.textContent = r.ok ? r.say || "Pressed on your PC." : r.error; go.remove(); no.textContent = "OK"; gone = setTimeout(close, 9000);
    });
  }
  const send = window.fetch;
  window.fetch = async (...a) => {
    const p = last, r = await send(...a);
    if (r.status === 403 && p && p.one && !p.typed && performance.now() - p.t < 9000 && !String(a[0] && a[0].url || a[0]).includes("/api/together/"))
      r.clone().json().then(d => { if (d && !d.needs && /\b(?:host machine|this pc|at the pc|on the pc)\b/i.test(d.error || "")) { if (last === p) last = null; offer(p, "This button works only at your PC. BUCS can press it there for you."); } }).catch(() => {});
    return r;
  };
})();
