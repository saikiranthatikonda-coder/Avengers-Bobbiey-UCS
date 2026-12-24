/* HEADER TOOL ACTIONS · v9.6 — each header card's panel gets buttons that do the real job.
   AI DIAGNOSTICS   run a full self-test · start offline AI · download the recommended model · use offline AI
   FLEET UPLINK     show the pairing code for a new device · refresh node reports
   THREAT SCANNER   run a security scan (code-tamper sentinel + cyber analyst) · acknowledge all incidents
   MISSION BOARD    give any agent a mission (it runs through the same engine as voice)
   SECURITY LOGS    search the audit trail · export what you see as CSV (saved on this PC)
   NETWORK ACTIVITY latency test · which apps are online right now (+ the existing speed test)
   Results are measured when you press the button. */
(function () {
  "use strict";
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const j = async (url, opt) => { const r = await fetch(url, opt); let d = {}; try { d = await r.json(); } catch (e) {} if (!r.ok && !d.error) d.error = `HTTP ${r.status}`; return d; };
  const post = (url, body) => j(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  const ST = { ok: "✓", warn: "!", fail: "✕", info: "i" };

  function bar(host, buttons) {
    const box = document.createElement("div");
    box.className = "ta-box";
    box.innerHTML = `<div class="ta-head">ACTIONS</div><div class="ta-btns">${buttons.map(b =>
      `<button type="button" class="ta-btn${b.primary ? " primary" : ""}" data-ta="${esc(b.id)}" ${b.disabled ? "disabled" : ""} title="${esc(b.title || "")}">${esc(b.label)}</button>`).join("")}</div>
      <div class="ta-out" aria-live="polite"></div>`;
    host.prepend(box);
    const out = box.querySelector(".ta-out");
    box.addEventListener("click", async e => {
      const btn = e.target.closest("[data-ta]"); if (!btn) return;
      const def = buttons.find(b => b.id === btn.dataset.ta); if (!def) return;
      const label = btn.textContent;
      btn.disabled = true; btn.classList.add("busy"); btn.textContent = def.busy || "WORKING…";
      try { await def.run(out, btn); } catch (err) { out.innerHTML = `<div class="ta-err">✕ ${esc(err.message || err)}</div>`; }
      if (btn.isConnected) { btn.disabled = false; btn.classList.remove("busy"); btn.textContent = label; }
    });
    return { box, out };
  }

  async function offlineStatus() { try { return await j("/api/offline-ai"); } catch (e) { return null; } }

  function renderChecks(d) {
    return `<div class="ta-score">${d.ok} / ${d.total} checks passed · ${(d.took_ms / 1000).toFixed(1)} s</div>` + d.checks.map(c =>
      `<div class="ta-check ${esc(c.status)}"><b>${ST[c.status] || "·"}</b><span class="n">${esc(c.name)}</span><span class="d">${esc(c.detail)}</span>${c.fix ? `<span class="f">→ ${esc(c.fix)}</span>` : ""}</div>`).join("");
  }

  const MOUNT = {
    "ai-diagnostics": async (body, snap, rerender) => {
      const st = await offlineStatus();
      const step = st && st.next_step ? st.next_step : null;
      const rec = st && st.recommended;
      const pulling = st && Object.entries(st.pulls || {}).find(([, v]) => v.status === "downloading");
      const ui = bar(body, [
        { id: "test", label: "▶ RUN FULL SELF-TEST", primary: true, busy: "TESTING…", title: "Brain, voice, microphone, instant commands, reply speed",
          run: async out => { out.innerHTML = `<div class="ta-wait">testing brain, voice, microphone and commands…</div>`; out.innerHTML = renderChecks(await j("/api/diag/selftest")); } },
        { id: "start", label: "⏻ START OFFLINE AI", disabled: !st || st.running || !st.installed, busy: "STARTING…",
          run: async out => { const r = await post("/api/offline-ai/start"); out.innerHTML = r.ok ? `<div class="ta-ok">✓ offline AI running${r.took_s ? ` (started in ${r.took_s} s)` : ""}</div>` : `<div class="ta-err">✕ ${esc(r.error)}</div>`; setTimeout(rerender, 900); } },
        { id: "pull", label: rec ? `⬇ DOWNLOAD ${rec.name.toUpperCase()} (${rec.size_gb} GB)` : "⬇ DOWNLOAD MODEL", disabled: !st || !st.installed || !!pulling || (st.models || []).some(m => m.name === (rec || {}).name),
          busy: "STARTING DOWNLOAD…", title: rec ? rec.why : "",
          run: async out => { const r = await post("/api/offline-ai/pull", { model: rec.name }); out.innerHTML = r.ok ? `<div class="ta-ok">⬇ downloading ${esc(rec.name)}: progress shows here and in the event stream</div>` : `<div class="ta-err">✕ ${esc(r.error)}</div>`; watchPull(out, rec.name); } },
        { id: "use", label: st && st.offline_active ? "✓ OFFLINE AI ACTIVE" : "◆ USE OFFLINE AI", disabled: !st || st.offline_active || !(st.models || []).length, busy: "SWITCHING…",
          title: "Every agent answers on this PC, no internet needed",
          run: async out => { const r = await post("/api/offline-ai/use"); out.innerHTML = r.ok ? `<div class="ta-ok">✓ brain → offline. Agents now answer on this PC.</div>` : `<div class="ta-err">✕ ${esc(r.error)}</div>`; setTimeout(rerender, 900); } },
      ]);
      if (st && !st.installed) ui.out.innerHTML = `<div class="ta-warn">Offline AI needs Ollama (free). <a href="${esc(st.download_page)}" target="_blank" rel="noopener">Download Ollama</a>, install it, then reopen this panel.</div>`;
      else if (step) ui.out.innerHTML = `<div class="ta-info">OFFLINE AI · ${esc(step.say)} <span class="ta-dim">${st.models.length ? "installed: " + st.models.map(m => esc(m.name)).join(", ") : ""} · ${st.ram_gb} GB RAM</span></div>`;
      if (pulling) watchPull(ui.out, pulling[0]);
    },
    "satellite-feed": async (body, snap, rerender) => {
      bar(body, [
        { id: "pair", label: "＋ PAIR A NEW DEVICE", primary: true, busy: "LOADING…",
          run: async out => { const d = await j("/api/fleet/paircode");
            out.innerHTML = d.code ? `<div class="ta-info">Pairing code: <b class="ta-code">${esc(d.code)}</b> · this PC: ${esc(d.server || "")}<br><span class="ta-dim">On the other PC (BUCS installed), run:</span><code class="ta-cmd">python node_agent.py --pair --server http://${esc(d.server || "THIS-PC")}:8765 --code ${esc(d.code)}</code><span class="ta-dim">The node then reports here every few seconds. Remote access must be enabled on this PC (SECURITY LOGS shows the binding).</span></div>`
              : `<div class="ta-err">✕ ${esc(d.error || "pairing is available only on this PC")}</div>`; } },
        { id: "refresh", label: "↻ REFRESH NODES", run: async () => rerender() },
      ]);
    },
    "threat-scanner": async (body, snap, rerender) => {
      const open = ((snap.threats || {}).events || []).filter(e => e.stage === "active");
      bar(body, [
        { id: "scan", label: "▶ RUN SECURITY SCAN NOW", primary: true, busy: "SCANNING…", title: "DOOM Sentinel code-tamper check + Cyber Analyst scan",
          run: async out => {
            out.innerHTML = `<div class="ta-wait">checking BUCS code integrity and this PC's exposure…</div>`;
            const [a, b] = await Promise.all([post("/api/sentinel/scan"), post("/api/secagent/scan")]);
            const line = (n, r, txt, st) => r.error ? `<div class="ta-check fail"><b>✕</b><span class="n">${n}</span><span class="d">${esc(r.error)}</span></div>`
              : `<div class="ta-check ${st}"><b>${ST[st]}</b><span class="n">${n}</span><span class="d">${esc(txt)}</span></div>`;
            const ig = a.integrity || {};
            const igTxt = ig.verdict ? `code ${ig.verdict}${ig.perimeter_changed && ig.perimeter_changed.length ? " · changed: " + ig.perimeter_changed.join(", ") : ""}${(ig.modified || []).length ? ` · ${many(ig.modified.length, "modified file")} to review` : ""}` : "checked";
            const igSt = ig.verdict === "tampered" ? "fail" : ig.verdict === "review" ? "warn" : "ok";
            const bTxt = b.started ? `${b.started} scan running · results appear in the CYBER ANALYST panel` : "done";
            out.innerHTML = line("Code-tamper sentinel", a, igTxt, igSt) + line("Cyber analyst", b, bTxt, "ok") + `<div class="ta-dim">Full results: DOOM SENTINEL and CYBER ANALYST panels.</div>`;
          } },
        { id: "ack", label: `✓ ACKNOWLEDGE ALL (${open.length})`, disabled: !open.length, busy: "ACKNOWLEDGING…",
          run: async out => { let n = 0; for (const e of open) { const r = await post(`/api/threats/ack/${encodeURIComponent(e.id)}`); if (!r.error) n++; } out.innerHTML = `<div class="ta-ok">✓ ${many(n, "incident")} acknowledged</div>`; setTimeout(rerender, 700); } },
      ]);
    },
    "mission-files": async body => {
      const ui = bar(body, [
        { id: "go", label: "▶ ASSIGN MISSION", primary: true, busy: "SENDING…",
          run: async out => {
            const txt = body.querySelector("#ta-mission").value.trim(), ag = body.querySelector("#ta-agent").value;
            if (!txt) { out.innerHTML = `<div class="ta-warn">Type what the agent should do.</div>`; return; }
            const r = await post("/api/command", { text: txt, agent: ag || null, source: "ui" });
            out.innerHTML = r.ok ? `<div class="ta-ok">✓ ${esc((ag || "JARVIS").toUpperCase())} is on it · the reply streams into the event log and the agent's card</div>` : `<div class="ta-err">✕ ${esc(r.error)}</div>`;
            if (r.ok) body.querySelector("#ta-mission").value = "";
          } },
      ]);
      const form = document.createElement("div");
      form.className = "ta-form";
      form.innerHTML = `<input id="ta-mission" type="text" maxlength="400" placeholder="e.g. check my calendar for conflicts tomorrow · scan the network · brief me on the world" aria-label="Mission">
        <select id="ta-agent" aria-label="Agent"><option value="">JARVIS (picks the right agent)</option>${["captain", "stark", "widow", "hawkeye", "hulk", "thor", "vision", "doom", "bob"].map(a => `<option value="${a}">${a.toUpperCase()}</option>`).join("")}</select>`;
      ui.box.insertBefore(form, ui.box.querySelector(".ta-btns"));
      form.querySelector("input").addEventListener("keydown", e => { if (e.key === "Enter") ui.box.querySelector('[data-ta="go"]').click(); });
    },
    "security-logs": async (body, snap) => {
      const rec = (((snap.ent || {}).audit) || {}).recent || [];
      const ui = bar(body, [
        { id: "csv", label: "⇩ EXPORT CSV", busy: "EXPORTING…", title: "Saves the entries shown to this PC",
          run: async out => {
            const q = (body.querySelector("#ta-q").value || "").toLowerCase();
            const rows = rec.filter(e => !q || JSON.stringify(e).toLowerCase().includes(q));
            const csv = ["time,action,detail,operator,role", ...rows.map(e => [new Date(e.ts * 1000).toISOString(), e.action, e.detail, e.operator, e.role]
              .map(v => `"${String(v == null ? "" : v).replace(/"/g, '""')}"`).join(","))].join("\n");
            const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
            a.download = `bucs-audit-${new Date().toISOString().slice(0, 10)}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
            out.innerHTML = `<div class="ta-ok">✓ ${rows.length} entries exported</div>`;
          } },
      ]);
      const f = document.createElement("div"); f.className = "ta-form";
      f.innerHTML = `<input id="ta-q" type="search" placeholder="search the audit trail (action, detail, operator)…" aria-label="Search audit">`;
      ui.box.insertBefore(f, ui.box.querySelector(".ta-btns"));
      f.querySelector("input").addEventListener("input", e => {
        const q = e.target.value.toLowerCase();
        const hits = rec.filter(x => !q || JSON.stringify(x).toLowerCase().includes(q));
        ui.out.innerHTML = q ? `<div class="ta-dim">${hits.length} match(es)</div>` + hits.slice(0, 25).map(x =>
          `<div class="ta-check info"><b>·</b><span class="n">${esc(new Date(x.ts * 1000).toLocaleString())}</span><span class="d">${esc(x.action)} · ${esc((x.detail || "").slice(0, 120))}</span></div>`).join("") : "";
      });
    },
    "network-activity": async body => {
      bar(body, [
        { id: "ping", label: "▶ LATENCY TEST", primary: true, busy: "MEASURING…",
          run: async out => { const d = await post("/api/network/ping");
            out.innerHTML = `<div class="ta-score">Internet latency: <b>${esc(d.verdict)}</b> · best ${d.best_ms ?? "—"} ms · DNS lookup ${d.dns_ms ?? "—"} ms</div>` + (d.targets || []).map(t =>
              `<div class="ta-check ${t.ms == null ? "fail" : t.ms < 60 ? "ok" : "warn"}"><b>${t.ms == null ? "✕" : "✓"}</b><span class="n">${esc(t.name)} ${esc(t.ip)}</span><span class="d">${t.ms ?? "—"} ms · jitter ${t.jitter ?? "—"} ms · loss ${t.loss_pct}%</span></div>`).join("")
              + `<div class="ta-dim">${esc(d.method || "")}</div>`; } },
        { id: "apps", label: "◎ WHICH APPS ARE ONLINE", busy: "CHECKING…",
          run: async out => { const d = await j("/api/network/apps");
            out.innerHTML = d.error ? `<div class="ta-err">✕ ${esc(d.error)}</div>` : `<div class="ta-score">${d.total} open internet connections</div>` + d.apps.map(a =>
              `<div class="ta-check info"><b>·</b><span class="n">${esc(a.app)}</span><span class="d">${many(a.connections, "connection")} · ${many(a.remote_hosts, "remote host")}</span></div>`).join("") + `<div class="ta-dim">${esc(d.note)}</div>`; } },
      ]);
    },
  };

  let pullT = 0;
  function watchPull(out, model) {
    clearTimeout(pullT);
    const tick = async () => {
      if (!out.isConnected) return;
      const st = await offlineStatus(); const p = st && st.pulls && st.pulls[model];
      if (!p) return;
      if (p.status === "downloading") {
        out.innerHTML = `<div class="ta-info">⬇ ${esc(model)} · ${esc(p.phase || "downloading")} · ${p.pct ?? 0}%<div class="ta-prog"><i style="transform:scaleX(${(p.pct || 0) / 100})"></i></div></div>`;
        pullT = setTimeout(tick, 1500);
      } else if (p.status === "done") out.innerHTML = `<div class="ta-ok">✓ ${esc(model)} downloaded. Press USE OFFLINE AI.</div>`;
      else out.innerHTML = `<div class="ta-err">✕ download failed: ${esc(p.error)}</div>`;
    };
    pullT = setTimeout(tick, 800);
  }

  window.ToolActions = {
    mount(key, body, snap, rerender) { const f = MOUNT[key]; if (f && body) return f(body, snap || {}, rerender || (() => {})); },
  };
})();
