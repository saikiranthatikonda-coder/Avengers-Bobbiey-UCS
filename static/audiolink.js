/* AUDIO LINK · v9.7 — connect a Bluetooth microphone and headphones and talk to the dashboard.
   Data: GET /api/audiolink (audiodevices.py), re-read every 8 s while the panel is on screen and the
   moment Windows reports a headset connecting ("audio-devices" hub event). The live meter is the
   voice listener's own level ("mic" hub event). Device names come from Windows on this PC; no
   audio is recorded here except the 2-second TEST MIC, which is measured and discarded. */
(function () {
  "use strict";
  const mount = document.getElementById("audio-mount");
  if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const j = async (url, opt) => { const r = await fetch(url, opt); let d = {}; try { d = await r.json(); } catch (e) {} if (!r.ok && !d.error) d.error = `HTTP ${r.status}`; return d; };
  const post = (url, body) => j(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  const ago = t => { const s = Math.max(0, Date.now() / 1000 - t); return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : `${(s / 3600).toFixed(1)} h ago`; };
  let data = null, visible = false, pollT = 0, busy = false;

  mount.innerHTML = `
  <div class="bs-card ft-card al-card">
    <div class="ft-head">
      <div class="ft-head-txt">
        <div class="ft-kicker">AUDIO LINK · TALK TO THE DASHBOARD · BLUETOOTH</div>
        <div class="bs-title" data-section="AUDIO LINK">BLUETOOTH MIC &amp; HEADPHONES</div>
        <div class="bs-sub" id="al-sub">reading audio devices…</div>
      </div>
      <div class="ft-actions">
        <button class="cmd-btn" type="button" data-al="pair" title="Open Windows Bluetooth settings to pair a new headset">PAIR NEW DEVICE</button>
        <button class="cmd-btn" type="button" data-al="sound" title="Open Windows sound settings">SOUND SETTINGS</button>
        <button class="cmd-btn" type="button" data-al="refresh">REFRESH</button>
      </div>
    </div>
    <div class="al-stats" id="al-stats"></div>
    <div class="al-main">
      <div class="al-col">
        <div class="al-h">BLUETOOTH HEADSETS</div>
        <div id="al-heads" class="al-heads"></div>
        <div class="al-h">LISTEN WITH</div>
        <select id="al-in" class="al-sel" aria-label="Microphone BUCS listens with"></select>
        <div class="al-h">REPLY THROUGH</div>
        <select id="al-out" class="al-sel" aria-label="Speaker or headphones BUCS replies through"></select>
        <div class="al-warn" id="al-warn" hidden></div>
      </div>
      <div class="al-col">
        <div class="al-h">LIVE MICROPHONE <span id="al-mic-name"></span></div>
        <div class="al-meter" aria-label="Live microphone level"><div class="al-fill" id="al-fill"></div><div class="al-trig" id="al-trig" title="speech trigger level"></div></div>
        <div class="al-meter-lab" id="al-meter-lab">waiting for the voice listener…</div>
        <div class="al-tests">
          <button class="cmd-btn" type="button" data-al="test-mic">TEST MIC (2 s)</button>
          <button class="cmd-btn" type="button" data-al="test-speaker">TEST SPEAKER</button>
        </div>
        <div class="al-result" id="al-result"></div>
        <div class="al-h">HOW TO CONNECT</div>
        <ol class="al-steps">
          <li>Put the headset in pairing mode, press <b>PAIR NEW DEVICE</b> and pair it in Windows (once).</li>
          <li>Choose <b>Bluetooth headset (automatic)</b> above, or say <i>"Jarvis, use my headset"</i>.</li>
          <li>Press <b>TEST MIC</b> and talk; then <b>TEST SPEAKER</b>. Say <i>"switch back to the laptop mic"</i> anytime.</li>
        </ol>
        <div class="al-h">ACTIVITY</div>
        <div class="al-events" id="al-events"></div>
      </div>
    </div>
    <div class="al-src" id="al-src"></div>
  </div>`;

  const $ = s => mount.querySelector(s);
  const pct = v => Math.max(0, Math.min(100, (Math.log10(Math.max(v, 100)) - 2) / (Math.log10(32767) - 2) * 100));

  function options(list, cur, flow) {
    const opts = [["system", "Windows default " + (flow === "input" ? "microphone" : "speaker")],
                  ["bluetooth", "Bluetooth headset (automatic)"]];
    list.filter(e => e.connected).forEach(e => opts.push([e.name, (e.bluetooth ? "ᛒ " : "") + e.name]));
    if (cur && !opts.some(o => o[0] === cur)) opts.push([cur, cur + " (not connected)"]);
    return opts.map(([v, l]) => `<option value="${esc(v)}"${v === cur ? " selected" : ""}>${esc(l)}</option>`).join("");
  }

  function render() {
    const d = data;
    if (!d) return;
    if (!d.supported) {
      $("#al-sub").textContent = "Bluetooth device switching is available on Windows. On this system, choose the headset in your sound settings.";
    } else {
      const live = d.headsets.filter(h => h.connected);
      $("#al-sub").textContent = live.length ? `${live.map(h => h.name).join(", ")} connected` : "no Bluetooth headset connected · pair one, or turn it on";
    }
    const st = [
      ["LISTENING WITH", d.in_use.input || "—", d.chosen.input ? "chosen" : "Windows default", d.in_use.input && /bluetooth|hands-free|headset/i.test(d.in_use.input) ? "bt" : ""],
      ["REPLYING THROUGH", d.in_use.output || "—", d.chosen.output ? "chosen" : "Windows default", d.in_use.output && /bluetooth|headphones|headset|hands-free/i.test(d.in_use.output) ? "bt" : ""],
      ["BLUETOOTH", String(d.headsets.filter(h => h.connected).length), `${d.headsets.length} paired audio device${d.headsets.length === 1 ? "" : "s"}`, d.headsets.some(h => h.connected) ? "bt" : ""],
      ["VOICE LISTENER", (d.voice_status || "off").split(":")[0], d.voice_status ? "hears every device change" : "set JARVIS_VOICE=1 to talk", d.voice_status && /error/.test(d.voice_status) ? "warn" : ""],
    ];
    $("#al-stats").innerHTML = st.map(([k, v, s, c]) => `<div class="al-stat ${c}"><span>${k}</span><b title="${esc(v)}">${esc(v)}</b><em>${esc(s)}</em></div>`).join("");
    $("#al-heads").innerHTML = d.headsets.length ? d.headsets.map(h => `
      <div class="al-head ${h.connected ? "on" : ""}">
        <i class="al-dot"></i>
        <div class="al-hn"><b>${esc(h.name)}</b><small>${h.connected ? "connected" : "paired · off or out of range"}
          ${h.mic ? " · <em>mic</em>" : ""}${h.stereo ? " · <em>stereo</em>" : ""}</small></div>
        ${h.connected ? `<button class="cmd-btn" type="button" data-use="${esc(h.name)}">USE FOR TALKING</button>` : ""}
      </div>`).join("") : `<div class="al-empty">No Bluetooth headset paired yet. Press <b>PAIR NEW DEVICE</b>.</div>`;
    const inSel = $("#al-in"), outSel = $("#al-out");
    if (document.activeElement !== inSel) inSel.innerHTML = options(d.inputs, d.pref.input, "input");
    if (document.activeElement !== outSel) outSel.innerHTML = options(d.outputs, d.pref.output, "output");
    const w = $("#al-warn");
    w.hidden = !d.warning; w.textContent = d.warning || "";
    $("#al-mic-name").textContent = d.in_use.input ? `· ${d.in_use.input}` : "";
    if (Date.now() - micAt > 10000) $("#al-meter-lab").textContent = d.in_use.input === "voice listener off"
      ? "the voice listener is off · JARVIS_VOICE=1 in .env switches it on" : "no sound level from the voice listener yet";
    $("#al-events").innerHTML = (d.events || []).length
      ? d.events.map(e => `<div class="al-ev"><span>${esc(ago(e.t))}</span>${esc(e.msg)}</div>`).join("")
      : `<div class="al-empty">Headsets connecting and disconnecting appear here. BUCS switches automatically.</div>`;
    $("#al-src").textContent = d.privacy || "";
  }

  async function load() {
    try { data = await j("/api/audiolink"); } catch (e) { return; }
    if (data && !data.error) render();
  }

  async function select(body) {
    if (busy) return;
    busy = true;
    const r = await post("/api/audiolink/select", body);
    busy = false;
    const out = $("#al-result");
    if (r.error) { out.className = "al-result bad"; out.textContent = r.error; return; }
    data = r; render();
    out.className = "al-result ok"; out.textContent = "Saved · the microphone re-opens on the new device within a second.";
  }

  mount.addEventListener("change", e => {
    if (e.target.id === "al-in") select({ input: e.target.value });
    if (e.target.id === "al-out") select({ output: e.target.value });
  });

  mount.addEventListener("click", async e => {
    const use = e.target.closest("[data-use]");
    if (use) return select({ input: "bluetooth", output: "bluetooth" });
    const b = e.target.closest("[data-al]");
    if (!b) return;
    const act = b.dataset.al, out = $("#al-result");
    if (act === "refresh") return load();
    if (act === "pair" || act === "sound") {
      const r = await post("/api/audiolink/open-settings", { page: act === "pair" ? "bluetooth" : "sound" });
      out.className = "al-result " + (r.ok ? "ok" : "bad");
      out.textContent = r.ok ? (act === "pair" ? "Windows Bluetooth settings opened: Add device → Bluetooth → choose your headset." : "Windows sound settings opened.") : r.error;
      return;
    }
    if (act === "test-mic") {
      b.disabled = true; out.className = "al-result"; out.textContent = "Recording 2 seconds: say something…";
      const r = await post("/api/audiolink/test-mic");
      b.disabled = false;
      out.className = "al-result " + (r.ok && r.verdict === "good" ? "ok" : r.ok ? "warn" : "bad");
      out.innerHTML = r.ok ? `<b>${esc(r.device)}</b> · peak ${r.peak_pct}% · ${esc(r.verdict)}` : esc(r.error);
      return;
    }
    if (act === "test-speaker") {
      b.disabled = true; out.className = "al-result"; out.textContent = "Speaking…";
      const r = await post("/api/audiolink/test-speaker");
      b.disabled = false;
      out.className = "al-result " + (r.ok ? "ok" : "bad");
      out.textContent = r.ok ? `Played on ${r.device}: "${r.said}"` : r.error;
    }
  });

  let micAt = 0;
  addEventListener("bucs-mic", e => {
    const m = e.detail || {};
    micAt = Date.now();
    $("#al-fill").style.width = pct(m.peak || 0) + "%";
    $("#al-trig").style.left = pct(m.trigger || 0) + "%";
    const p = Math.round(100 * (m.peak || 0) / 32768);
    $("#al-meter-lab").textContent = (m.peak || 0) < 200 ? "silent · is the microphone muted?"
      : p < 6 ? `quiet (${p}%) · speak up or raise the input volume`
      : (m.peak > (m.trigger || 1e9)) ? `hearing you (${p}%)` : `room sound (${p}%)`;
  });
  addEventListener("bucs-audio", () => { load(); });

  const io = "IntersectionObserver" in window ? new IntersectionObserver(es => {
    visible = es.some(x => x.isIntersecting);
    clearInterval(pollT);
    if (visible) { load(); pollT = setInterval(load, 8000); }
  }) : null;
  if (io) io.observe(mount); else { visible = true; load(); pollT = setInterval(load, 8000); }
  load();
  window.AudioLink = { load };
})();
