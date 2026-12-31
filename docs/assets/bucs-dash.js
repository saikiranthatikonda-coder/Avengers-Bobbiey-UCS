/* v9.18 · website · THE DASHBOARD × THE AGENTS: every live section of the BUCS dashboard and the agent that
   leads it (taken from how BUCS routes questions; every agent can read every section). Hover or tap an
   agent to light its sections, or a section to see its agents and something you could ask. Deterministic. */
(function () {
  "use strict";
  const root = document.getElementById("dash-agents");
  if (!root) return;
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const AG = [
    ["jarvis", "JARVIS", "#00d9ff", "primary interface"], ["captain", "CAPTAIN", "#3b82f6", "schedules & briefings"],
    ["stark", "STARK", "#ff6b00", "your PC & devices"], ["widow", "BLACK WIDOW", "#c74545", "research & intel"],
    ["hawkeye", "HAWKEYE", "#a78bfa", "watch & surroundings"], ["hulk", "HULK", "#22c55e", "heavy compute"],
    ["thor", "THOR", "#facc15", "mail & announcements"], ["vision", "VISION", "#e879f9", "synthesis & sight"],
    ["doom", "DOOM", "#2bd46f", "cyber-defense & world"], ["bob", "BOB", "#f2c14e", "oversight & self-repair"],
  ];
  const COL = Object.fromEntries(AG.map(a => [a[0], a[2]]));
  const NAME = Object.fromEntries(AG.map(a => [a[0], a[1]]));
  const GROUPS = [
    ["COMMAND", [["Command Nexus", ["jarvis"], "open the threat matrix"], ["HYPERDRIVE", ["stark"], "open github and search for qwen"],
      ["Computer Use", ["stark"], "sort my downloads folder by date"], ["Agent Mind", ["jarvis"], "take me to agent mind"],
      ["AI Lens", ["vision"], "explain the truth engine"], ["Routine Forge", ["captain"], "every weekday at 8am brief me"]]],
    ["INTELLIGENCE", [["Mission Swarm", ["vision", "captain", "widow", "doom"], "plan my day around the weather"],
      ["AI Frontier", ["widow"], "what's new in AI this week?"], ["Model Arena", ["hulk"], "compare my models on this prompt"],
      ["Situation Brief", ["captain"], "brief me"], ["Open Intelligence", ["widow"], "what's happening in open data today?"],
      ["Extraordinary Intelligence", ["vision", "thor"], "what is the weak point of my day?"], ["News", ["widow"], "top headlines"]]],
    ["SECURITY", [["DOOM Sentinel", ["doom"], "doom, what's the threat level?"], ["Threat Matrix", ["widow", "doom"], "any threats right now?"],
      ["Cyber Analyst", ["doom"], "scan my exposure"], ["Privacy Shield", ["doom"], "what is leaving my PC?"],
      ["Self-Healing", ["bob"], "is anything broken?"], ["Evolution", ["bob", "doom"], "what did the agents improve today?"]]],
    ["WORLD", [["Global Map · Google 3D", ["doom", "hawkeye"], "show me Tokyo in 3D"], ["Disaster Response", ["hawkeye", "doom"], "anything dangerous near me?"],
      ["OSINT Theatre", ["doom", "widow"], "what's moving in my region?"], ["Radar & Watch Zones", ["hawkeye"], "what's around me?"],
      ["Tactical Analysis", ["doom", "hawkeye"], "what changed since I last looked?"], ["Movement Patterns", ["hawkeye"], "what is circling?"],
      ["Sky Window", ["hawkeye"], "what's in the sky tonight?"],
      ["Horizon · 24 h", ["captain"], "do I need an umbrella tomorrow?"], ["82 Futures", ["thor"], "best time for a run tomorrow"], ["Truth Engine", ["vision"], "can I trust the dashboard right now?"]]],
    ["LIFE & DEVICES", [["Agenda & Inbox", ["captain", "thor"], "what's on my agenda?"], ["Day Film", ["vision"], "make a film of my week"], ["Travel & GPS", ["jarvis"], "where am I?"],
      ["Phone Agent", ["jarvis"], "call the pharmacy and ask if they're open"], ["Device Mesh", ["stark"], "which devices are online?"],
      ["Fleet", ["bob"], "how are my other PCs?"], ["System Vitals", ["stark", "hawkeye"], "how is my system doing?"],
      ["Smart Devices", ["stark"], "how do I connect my Oura ring?"], ["Everyday Things", ["stark"], "is the washing machine done?"]]],
  ];
  const secs = [];
  root.innerHTML = `
    <div class="da-dash">
      <div class="da-dash-top"><span class="da-dot"></span><span class="da-dot"></span><span class="da-dot"></span><b>BUCS DASHBOARD</b><em>50+ LIVE SECTIONS · ONE SCREEN</em></div>
      <div class="da-groups">${GROUPS.map(([g, items]) => `<div class="da-g"><div class="da-gh">${g}</div>${items.map(([n, ags, ask]) => {
        const i = secs.push({ n, ags, ask }) - 1;
        return `<button type="button" class="da-s" data-s="${i}" style="--c:${COL[ags[0]]}"><span>${esc(n)}</span><i>${ags.map(a => `<b style="background:${COL[a]}"></b>`).join("")}</i></button>`;
      }).join("")}</div>`).join("")}</div>
    </div>
    <svg class="da-wires" aria-hidden="true"></svg>
    <div class="da-agents">${AG.map(([k, n, c, role]) => `<button type="button" class="da-a" data-a="${k}" style="--c:${c}"><b>${n}</b><span>${role}</span></button>`).join("")}</div>
    <div class="da-say" aria-live="polite"><span class="da-say-k">HOVER OR TAP</span><span class="da-say-t">an agent to light the sections it leads, or a section to see who answers it.</span></div>`;
  const svg = root.querySelector(".da-wires"), say = root.querySelector(".da-say");
  let user = false, auto = 0, idx = -1;

  function wires(pairs) {
    const R = root.getBoundingClientRect();
    if (getComputedStyle(svg).display === "none") return;
    svg.setAttribute("viewBox", `0 0 ${R.width.toFixed(0)} ${R.height.toFixed(0)}`);
    svg.innerHTML = pairs.map(([sEl, aEl, c]) => {
      const s = sEl.getBoundingClientRect(), a = aEl.getBoundingClientRect();
      const x1 = s.right - R.left, y1 = s.top + s.height / 2 - R.top, x2 = a.left - R.left, y2 = a.top + a.height / 2 - R.top;
      const mx = (x1 + x2) / 2;
      return `<path d="M${x1.toFixed(1)} ${y1.toFixed(1)}C${mx.toFixed(1)} ${y1.toFixed(1)} ${mx.toFixed(1)} ${y2.toFixed(1)} ${x2.toFixed(1)} ${y2.toFixed(1)}" style="--c:${c}"/>`;
    }).join("");
  }
  function clear() { root.querySelectorAll(".on,.dim").forEach(e => e.classList.remove("on", "dim")); svg.innerHTML = ""; }
  let last = null;
  function agent(k) {
    last = ["a", k];
    clear(); root.classList.add("da-focus");
    const aEl = root.querySelector(`[data-a="${k}"]`); aEl.classList.add("on");
    const mine = [];
    root.querySelectorAll(".da-s").forEach(el => { const s = secs[+el.dataset.s]; if (s.ags.includes(k)) { el.classList.add("on"); mine.push(el); } else el.classList.add("dim"); });
    root.querySelectorAll(".da-a").forEach(el => { if (el !== aEl) el.classList.add("dim"); });
    wires(mine.map(el => [el, aEl, COL[k]]));
    const led = mine.map(el => secs[+el.dataset.s]).filter(x => x.ags[0] === k);
    const first = led[0] || secs[+mine[0].dataset.s];
    say.innerHTML = `<span class="da-say-k" style="color:${COL[k]}">${NAME[k]} · ${mine.length} SECTION${mine.length > 1 ? "S" : ""}</span><span class="da-say-t">Try: “${esc(first.ask)}”</span>`;
  }
  function section(i) {
    last = ["s", i];
    clear(); root.classList.add("da-focus");
    const s = secs[i], sEl = root.querySelector(`[data-s="${i}"]`); sEl.classList.add("on");
    root.querySelectorAll(".da-s").forEach(el => { if (el !== sEl) el.classList.add("dim"); });
    const pairs = [];
    root.querySelectorAll(".da-a").forEach(el => { if (s.ags.includes(el.dataset.a)) { el.classList.add("on"); pairs.push([sEl, el, COL[el.dataset.a]]); } else el.classList.add("dim"); });
    wires(pairs);
    say.innerHTML = `<span class="da-say-k" style="color:${COL[s.ags[0]]}">${esc(s.n.toUpperCase())} · ${s.ags.map(a => NAME[a]).join(" + ")}</span><span class="da-say-t">Ask: “${esc(s.ask)}”</span>`;
  }
  root.addEventListener("mouseover", e => { const a = e.target.closest("[data-a]"), s = e.target.closest("[data-s]"); if (!a && !s) return; user = true; clearTimeout(auto); a ? agent(a.dataset.a) : section(+s.dataset.s); });
  root.addEventListener("click", e => { const a = e.target.closest("[data-a]"), s = e.target.closest("[data-s]"); if (!a && !s) return; user = true; clearTimeout(auto); a ? agent(a.dataset.a) : section(+s.dataset.s); });
  root.addEventListener("focusin", e => { const a = e.target.closest("[data-a]"), s = e.target.closest("[data-s]"); if (a) agent(a.dataset.a); else if (s) section(+s.dataset.s); });
  function cycle() { if (user) return; idx = (idx + 1) % AG.length; agent(AG[idx][0]); auto = setTimeout(cycle, 3200); }
  if ("IntersectionObserver" in window && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
    new IntersectionObserver(es => { clearTimeout(auto); if (es[0].isIntersecting && !user) auto = setTimeout(cycle, 600); }, { threshold: .2 }).observe(root);
  }
  let rT = 0;
  addEventListener("resize", () => { clearTimeout(rT); rT = setTimeout(() => last && (last[0] === "a" ? agent(last[1]) : section(last[1])), 150); }, { passive: true });
})();
