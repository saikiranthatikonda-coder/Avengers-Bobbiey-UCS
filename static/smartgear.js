/* v11 · SMART DEVICES (smartgear.py, healthlink.py), drawn into #smartgear-mount.
   1 · GATT: the standard Bluetooth health services, read as numbers. Field order and units: the Bluetooth SIG's own GATT Specification Supplement
       (bitbucket.org/bluetooth-SIG/public/src/main/gss) and Pulse Oximeter Service 1.0.1, read 30 Dec 2026. Pure functions, tested without a page.
   2 · LINK: one connected device: numbers, "signal lost", reconnect.
   3 · the section: my devices, health, connect a device, privacy.
   A reading leaves this page only for BUCS on this PC, and only while KEEP READINGS is on. */
(() => {
  "use strict";

  // ═══ 1 · GATT ═══
  const cc = n => ("0000" + n.toString(16)).slice(-4), full = n => `0000${cc(n)}-0000-1000-8000-00805f9b34fb`;
  function sfloat(d, i) {                                    // IEEE 11073: 4 bits exponent, 12 bits mantissa, both signed; five values mean "no number"
    const x = d.getUint16(i, true); if ([0x7ff, 0x800, 0x7fe, 0x802, 0x801].includes(x)) return null;
    let m = x & 0xfff, e = x >> 12; if (m > 0x7ff) m -= 0x1000; if (e > 7) e -= 16; return +(m * Math.pow(10, e)).toPrecision(6);
  }
  function float32(d, i) {                                   // 8 bits exponent, 24 bits mantissa
    const x = d.getUint32(i, true); if ([0x7fffff, 0x800000, 0x7ffffe, 0x800002, 0x800001].includes(x)) return null;
    let m = x & 0xffffff, e = x >>> 24; if (m > 0x7fffff) m -= 0x1000000; if (e > 127) e -= 256; return +(m * Math.pow(10, e)).toPrecision(8);
  }
  function stamp(d, i) {                                     // the device's own clock, local time; 0 = it doesn't know
    const y = d.getUint16(i, true), mo = d.getUint8(i + 2), da = d.getUint8(i + 3); if (!y || !mo || !da) return null;
    return new Date(y, mo - 1, da, d.getUint8(i + 4), d.getUint8(i + 5), d.getUint8(i + 6)).getTime() / 1000;
  }
  const r2 = x => Math.round(x * 100) / 100;
  const READ = {
    0x2a37: d => {
      const f = d.getUint8(0), v = f & 1 ? d.getUint16(1, true) : d.getUint8(1), off = !!(f & 4) && !(f & 2);
      return { samples: v && !off ? [{ type: "heart_rate", value: v, unit: "bpm" }] : [], note: off ? "no skin contact" : "" };
    },
    0x2a5f: d => { const s = sfloat(d, 1), p = sfloat(d, 3); return { samples: [...(s ? [{ type: "spo2", value: s, unit: "%" }] : []), ...(p ? [{ type: "heart_rate", value: p, unit: "bpm" }] : [])], note: s ? "" : "measuring" }; },
    0x2a5e: d => { const s = sfloat(d, 1), p = sfloat(d, 3), t = d.getUint8(0) & 1 ? stamp(d, 5) : null; return { samples: [...(s ? [{ type: "spo2", value: s, unit: "%", t, one: true }] : []), ...(p ? [{ type: "heart_rate", value: p, unit: "bpm", t, one: true }] : [])] }; },
    0x2a1c: d => { const f = d.getUint8(0), v = float32(d, 1), t = f & 2 ? stamp(d, 5) : null; return { samples: v == null ? [] : [{ type: "body_temperature", value: v, unit: f & 1 ? "°F" : "°C", t, one: true }] }; },
    0x2a9d: d => { const f = d.getUint8(0), v = d.getUint16(1, true), t = f & 2 ? stamp(d, 3) : null; return { samples: v === 0xffff || !v ? [] : [{ type: "weight", value: r2(v * (f & 1 ? 0.01 : 0.005)), unit: f & 1 ? "lb" : "kg", t, one: true }] }; },
    0x2a9c: d => { const f = d.getUint16(0, true), v = d.getUint16(2, true), t = f & 2 ? stamp(d, 4) : null; return { samples: v === 0xffff || !v ? [] : [{ type: "body_fat", value: r2(v * 0.1), unit: "%", t, one: true }] }; },
    0x2a35: d => {
      const f = d.getUint8(0), u = f & 1 ? "kPa" : "mmHg", s = sfloat(d, 1), l = sfloat(d, 3); let i = 7, t = null, p = null;
      if (f & 2) { t = stamp(d, i); i += 7; } if (f & 4) p = sfloat(d, i);
      return { samples: [...(s ? [{ type: "bp_sys", value: s, unit: u, t, one: true }] : []), ...(l ? [{ type: "bp_dia", value: l, unit: u, t, one: true }] : []), ...(p ? [{ type: "heart_rate", value: p, unit: "bpm", t, one: true }] : [])] };
    },
    0x2a18: d => {
      const f = d.getUint8(0); let t = stamp(d, 3), i = 10; if (f & 1) { if (t) t += d.getInt16(i, true) * 60; i += 2; }
      const v = f & 2 ? sfloat(d, i) : null, kind = f & 2 && d.byteLength > i + 2 ? d.getUint8(i + 2) : 0;                  // kg/L or mol/L
      if ((kind & 15) === 10 || kind >> 4 === 10) return { samples: [] };                                                    // type 0xA: the control solution that tests the meter, not a person
      return { samples: v ? [{ type: "glucose", value: r2(v * (f & 4 ? 1000 : 100000)), unit: f & 4 ? "mmol/L" : "mg/dL", t, one: true }] : [] };
    },
  };
  const SERVICES = [[0x180d, [0x2a37]], [0x1822, [0x2a5f, 0x2a5e]], [0x1809, [0x2a1c]], [0x181d, [0x2a9d]], [0x181b, [0x2a9c]], [0x1810, [0x2a35]], [0x1808, [0x2a18]]];
  const OLDEST = 59 * 86400, UNSET = Date.UTC(2021, 0, 1) / 1000;    // seconds the store takes; a clock before 2021 was never set
  /* when a reading was made: the device's own time if it can be true. One without it was made just now, except what a meter had stored: that is left out, never dated today */
  const dated = (c, t, now) => t && t > now - OLDEST && t <= now + 300 ? t : c === 0x2a18 || t > UNSET && t <= now - OLDEST ? null : now;
  const ONGOING = new Set([0x2a37, 0x2a5f]);                  // these speak all the time; the others once per reading
  const view = v => v instanceof DataView ? v : new DataView(v.buffer || v);

  // ═══ 2 · LINK ═══
  const WAITS = [1, 2, 4, 8, 15, 30], GIVE_UP = 300, SILENT = 12;
  class Link {
    /* tell(link) after every change; send(link, samples) with what is new */
    constructor(dev, tell, send) { Object.assign(this, { dev, id: dev.id, name: dev.name || "Bluetooth device", tell, send, state: "joining", values: {}, battery: null, note: "", kinds: new Set(), trail: [], tries: 0, last: 0, closed: false, t: 0, ear: null }); }
    async open() {
      clearTimeout(this.t); this.closed = false; if (this.state !== "lost") this.state = "joining"; this.tell(this);
      if (!this.ear) { this.ear = () => this.lost(); this.dev.addEventListener("gattserverdisconnected", this.ear); }
      try {
        const g = await this.dev.gatt.connect(); let found = 0;
        for (const [s, chars] of SERVICES) {
          let srv; try { srv = await g.getPrimaryService(s); } catch (e) { continue; }
          for (const c of chars) try {
            const ch = await srv.getCharacteristic(c);
            ch.addEventListener("characteristicvaluechanged", e => this.heard(c, e.target.value));
            await ch.startNotifications(); found++; this.kinds.add(c);
            if (c === 0x2a18) { const box = await srv.getCharacteristic(0x2a52); await box.startNotifications(); await box.writeValue(new Uint8Array([1, 1])); }     // "report all stored records"
          } catch (e) { if (e && e.name === "SecurityError") this.note = "it wants to be paired first"; }
        }
        try { const b = await (await g.getPrimaryService(0x180f)).getCharacteristic(0x2a19); this.battery = view(await b.readValue()).getUint8(0); b.addEventListener("characteristicvaluechanged", e => { this.battery = view(e.target.value).getUint8(0); this.tell(this); }); await b.startNotifications().catch(() => {}); } catch (e) { /* tells no battery */ }
        if (!found) { this.closed = true; this.state = "nothing"; try { this.dev.gatt.disconnect(); } catch (e) {} this.tell(this); return false; }
        this.state = "live"; this.tries = 0; this.since = this.last = Date.now(); this.watch(); this.tell(this); return true;
      } catch (e) { if (this.closed) return false; this.why = e && e.name; this.lost(); return false; }
    }
    heard(c, value) {
      let r; try { r = READ[c](view(value)); } catch (e) { return; }                                  // a cut or broken packet is no reading
      const now = Date.now(); this.last = now; this.note = r.note || ""; if (this.state === "silent") this.state = "live";
      const out = r.samples.map(s => ({ ...s, t: dated(c, s.t, now / 1000) })).filter(s => s.t);
      if (out.length < r.samples.length) this.left = true; if (this.left && !this.note) this.note = "readings older than 59 days, or with an impossible date, were left out";
      for (const s of out) { const old = this.values[s.type]; if (!old || s.t >= old.t) this.values[s.type] = { v: s.value, unit: s.unit, t: s.t }; if (s.type === "heart_rate" && !s.one) { this.trail.push([now, s.value]); if (this.trail.length > 90) this.trail.shift(); } }
      if (out.length) this.send(this, out); this.tell(this);
    }
    get ongoing() { return [...this.kinds].some(k => ONGOING.has(k)); }
    watch() { clearInterval(this.eye); this.eye = setInterval(() => { if (this.state === "live" && this.ongoing && Date.now() - this.last > SILENT * 1000) { this.state = "silent"; this.tell(this); } }, 2000); }
    lost() {
      clearInterval(this.eye); clearTimeout(this.t); if (this.closed) return;
      if (this.kinds.size && !this.ongoing) { this.state = "asleep"; }                                // a scale goes to sleep after a reading; that is no fault
      else this.state = "lost";
      this.gone = this.gone || Date.now();
      if (Date.now() - this.gone > GIVE_UP * 1000) { this.state = "off"; this.gone = 0; this.tell(this); return; }
      this.next = WAITS[Math.min(this.tries++, WAITS.length - 1)]; this.tell(this);
      this.t = setTimeout(async () => { if (await this.open()) this.gone = 0; }, this.next * 1000);
    }
    close() { this.closed = true; this.state = "off"; clearTimeout(this.t); clearInterval(this.eye); if (this.ear) { this.dev.removeEventListener("gattserverdisconnected", this.ear); this.ear = null; } try { this.dev.gatt.disconnect(); } catch (e) {} this.tell(this); }
  }

  /* Brilliant Labs Halo: Lua over Bluetooth. docs.brilliant.xyz/halo/halo-sdk-bluetooth-specs and /halo-sdk-lua, read 30 Dec 2026. The round display has 256 × 256 dots, the font 8 per letter at size 16 × 1. */
  const HALO = { service: "7a230001-5475-a6a4-654c-8431f6ad49c4", tx: "7a230002-5475-a6a4-654c-8431f6ad49c4" };
  function haloLua(text, wide = 13) {
    const words = String(text).normalize("NFKD").replace(/[^\x20-\x7e]/g, "").trim().split(/\s+/).filter(Boolean), lines = [""];
    for (let w of words) { while (w.length > wide) { if (lines[lines.length - 1]) lines.push(""); lines[lines.length - 1] = w.slice(0, wide); w = w.slice(wide); lines.push(""); } const l = lines[lines.length - 1]; if (!l) lines[lines.length - 1] = w; else if ((l + " " + w).length <= wide) lines[lines.length - 1] = l + " " + w; else lines.push(w); }
    const show = lines.filter(Boolean).slice(0, 7), top = Math.round(128 - show.length * 12);
    return ["frame.display.clear()", "frame.display.set_font(1,16,1)", ...show.map((l, i) => `frame.display.text("${l.replace(/[\\"]/g, "\\$&")}",${Math.max(1, Math.round(128 - l.length * 8))},${top + i * 24})`)];
  }

  /* whose number stands large on a tile: the last reading and the days below can come from two sources */
  function whence(t) { const days = t.from ? t.from.source : "", a = t.how !== "mean" && t.today ? t.today.source || days : t.last ? t.last.source : days; return a && days && a !== days ? `${a}, the days from ${days}` : a || days; }

  if (typeof module !== "undefined" && module.exports) { module.exports = { whence, READ, sfloat, float32, stamp, Link, haloLua, SERVICES, WAITS }; return; }
  window.SmartGear = { READ, sfloat, float32, Link, haloLua };

  // ═══ 3 · the section ═══
  const mount = document.getElementById("smartgear-mount"); if (!mount) return;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const n1 = (n, w, ws) => `${n} ${+n === 1 ? w : ws || w + "s"}`;
  const link = u => typeof safeHttpUrl === "function" ? safeHttpUrl(u) : /^https:\/\/[^\s"'<>]+$/.test(u || "") ? u : null;                                             // eslint-disable-line no-undef
  const order = async (url, body) => { if (typeof bucsOrder === "function") return bucsOrder(url, body); const r = await fetch(url, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body || {}) }); let d = {}; try { d = await r.json(); } catch (e) {} return r.ok ? d : { ...d, ok: false }; };       // eslint-disable-line no-undef
  const log = (r, done, not) => { try { logOrder("smart devices", r, esc(done), esc(not)); } catch (e) {} };                                                                    // eslint-disable-line no-undef
  const go = k => { try { execDashCmd(k, "smart devices"); } catch (e) { location.hash = k; } };                                                                                // eslint-disable-line no-undef
  const I = p => `<svg class="sg-i" viewBox="0 0 24 24" aria-hidden="true">${p}</svg>`;
  const ICON = {
    heart: "<path d='M12 20s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7.2a4.3 4.3 0 0 1 7.5 2.6C19.500 15.400 12 20 12 20Z'/><path d='M5 12h4l1.500-3 2.500 5 1.500-2H19'/>", ring: "<circle cx='12' cy='13.500' r='6.500'/><circle cx='12' cy='13.500' r='4.300'/><path d='M9.500 7.500 12 4l2.500 3.500'/>",
    watch: "<rect x='6.500' y='6.500' width='11' height='11' rx='3'/><path d='M9 6.500 9.700 3h4.600l.7 3.500M9 17.500l.7 3.500h4.600l.7-3.500M12 9.500V12l1.800 1.300'/>", band: "<rect x='8.500' y='5' width='7' height='14' rx='3.500'/><path d='M10 5V2.500h4V5M10 19v2.500h4V19M10.500 12h3'/>",
    headset: "<rect x='3' y='8' width='18' height='9' rx='3.500'/><path d='M9.500 17 12 14.500 14.500 17M5.500 8c1-3 12-3 13 0'/>", glasses: "<circle cx='7' cy='13' r='3.700'/><circle cx='17' cy='13' r='3.700'/><path d='M10.700 12.500c.8-.8 1.800-.8 2.600 0M3.300 12 5 7M20.700 12 19 7'/>",
    ear: "<path d='M8 4a4 4 0 0 1 4 4v2a3 3 0 0 1-3 3v6.500a1.500 1.500 0 0 1-3 0V12a4 4 0 0 1-2-3.500V8a4 4 0 0 1 4-4ZM17 8.500a4 4 0 0 1 0 6M19.500 6a7.500 7.500 0 0 1 0 11'/>", speaker: "<rect x='6' y='3' width='12' height='18' rx='3'/><circle cx='12' cy='14' r='3.500'/><circle cx='12' cy='7' r='1'/>",
    scale: "<rect x='4' y='4' width='16' height='16' rx='4'/><path d='M8 9.500a5.500 5.500 0 0 1 8 0l-2.500 2.500h-3ZM12 12V9.500'/>", medical: "<rect x='4' y='4' width='16' height='16' rx='4'/><path d='M12 8v8M8 12h8'/>", sleep: "<path d='M19.500 14.500A8 8 0 1 1 9.500 4.500a6.500 6.500 0 0 0 10 10ZM15 5h4l-4 4.500h4'/>",
    home: "<path d='M4 11.500 12 5l8 6.500M6.500 10v9h11v-9M10.500 19v-5h3v5'/>", screen: "<rect x='3' y='5' width='18' height='12' rx='2'/><path d='M9 20h6M12 17v3'/>", car: "<path d='M4 16v-3.500L6 8h12l2 4.500V16ZM4 12.500h16'/><circle cx='7.500' cy='16.500' r='1.700'/><circle cx='16.500' cy='16.500' r='1.700'/>",
    sport: "<circle cx='6.500' cy='15.500' r='3.700'/><circle cx='17.500' cy='15.500' r='3.700'/><path d='M6.500 15.500 10 9h5l2.500 6.500M12 15.500 9.500 9M14 6.500h2.500'/>", other: "<circle cx='12' cy='12' r='7.500'/><path d='M12 8.500v4M12 15.500v.1'/>", phone: "<rect x='7' y='3' width='10' height='18' rx='2.500'/><path d='M11 18h2'/>", key: "<circle cx='8' cy='14.500' r='3.700'/><path d='M10.700 12 18 4.700M15 7.700l2.500 2.500'/>" };
  const WAY = { now: "DIRECTLY", key: "ONE KEY", phone: "THROUGH YOUR PHONE", home: "THROUGH HOME ASSISTANT", driver: "IN DEVICES", plug: "JUST PLUG IN", no: "CANNOT BE CONNECTED" };
  const DO = { bluetooth: "CONNECT BY BLUETOOTH", glance: "OPEN GLANCE ON A DEVICE", halo: "SEND A TEXT TO HALO", iphone: "CONNECT AN IPHONE", android: "CONNECT AN ANDROID PHONE", ultrahuman: "PASTE THE ULTRAHUMAN KEY", garmin: "PASTE THE GARMIN KEY", home: "CHOOSE FROM HOME ASSISTANT", devices: "OPEN DEVICES", mesh: "OPEN DEVICE MESH", audio: "OPEN AUDIO LINK", screens: "OPEN SCREEN LINK", connections: "OPEN CONNECTIONS HUB", mobile: "OPEN MOBILE COMMAND" };
  const PLACES = new Set(["devices", "mesh", "audio", "screens", "connections", "mobile"]);

  mount.innerHTML = `<div class="bs-card ft-card sg" id="sg-card">
    <div class="ft-head"><div class="ft-head-txt"><div class="ft-kicker">RINGS · WATCHES · GLASSES · HOME · CARS</div><div class="bs-title">SMART DEVICES</div><div class="bs-sub" id="sg-sub">Connect what you wear and own. Readings of your body stay on this PC.</div></div>
      <div class="ft-actions"><button type="button" class="cmd-btn sg-main" data-do="bluetooth">CONNECT BY BLUETOOTH</button><button type="button" class="cmd-btn" data-tab-go="find">FIND MY DEVICE</button></div></div>
    <div class="ft-stats sg-stats" id="sg-stats"></div>
    <div class="ft-tabs" role="tablist" id="sg-tabs">${[["mine", "MY DEVICES"], ["health", "HEALTH"], ["find", "CONNECT A DEVICE"], ["privacy", "PRIVACY"]].map(([k, l], i) => `<button type="button" role="tab" data-tab="${k}" class="${i ? "" : "on"}" aria-selected="${!i}">${l}</button>`).join("")}</div>
    <div class="sg-flow" id="sg-flow" hidden></div>
    <div class="sg-ask" id="sg-ask"></div>
    <div class="ft-pane" data-pane="mine"><div class="sg-grid" id="sg-mine"><div class="tf-empty">One moment…</div></div></div>
    <div class="ft-pane" data-pane="health" hidden><div id="sg-health"></div></div>
    <div class="ft-pane" data-pane="find" hidden>
      <div class="sg-find"><input type="search" id="sg-q" maxlength="60" autocomplete="off" placeholder="ring, watch, glasses, car, a maker or a model" aria-label="Find a device"><span class="sg-n" id="sg-n" role="status"></span></div>
      <div class="sg-chips" id="sg-ways" role="group" aria-label="How it connects"></div><div class="sg-chips sg-fams" id="sg-fams" role="group" aria-label="Family"></div>
      <div class="sg-list" id="sg-list"></div></div>
    <div class="ft-pane" data-pane="privacy" hidden><div id="sg-priv"></div></div></div>`;
  const $ = i => document.getElementById("sg-" + i);
  let data = null, health = null, cat = null, tab = "mine", way = "", fam = "", open = "", kind = "", refused = "";
  const links = new Map(), queue = new Map();

  // ── words ──
  const SAY = { joining: "connecting", live: "live", silent: "signal lost: the sensor sends nothing", lost: "signal lost", asleep: "asleep until the next reading", off: "not connected now", nothing: "it has none of the standard health services", ok: "connected", waiting: "waiting", trouble: "needs you" };
  const LABEL = { heart_rate: "Heart rate", spo2: "Blood oxygen", body_temperature: "Temperature", weight: "Weight", body_fat: "Body fat", bp_sys: "Blood pressure", bp_dia: "lower", glucose: "Glucose" };
  const num = (k, v) => k === "weight" || k === "body_temperature" || k === "body_fat" ? (+v).toFixed(1) : String(Math.round(v * 10) / 10);
  const ago = t => { const s = Math.max(0, Date.now() / 1000 - t); return s < 5 ? "now" : s < 60 ? `${Math.round(s)} s ago` : s < 3600 ? `${n1(Math.round(s / 60), "minute")} ago` : new Date(t * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }); };

  // ── my devices ──
  function vals(xs) {
    if (!xs.length) return "";
    const [a, ...more] = xs;
    return `<div class="sg-big"><b>${esc(a.text)}</b><span>${esc(a.unit)}</span></div><div class="sg-when">${esc(a.label)} · <time>${esc(a.ago)}</time></div>${more.length ? `<div class="sg-more">${more.map(x => `<span title="${esc(x.ago)}">${esc(x.label)} <b>${esc(x.text)}</b> ${esc(x.unit)}</span>`).join("")}</div>` : ""}`;
  }
  function own(l) {                                           // a device that this very page holds
    const order = ["heart_rate", "spo2", "bp_sys", "weight", "body_temperature", "glucose", "body_fat"], v = l.values;
    const xs = order.filter(k => v[k]).map(k => ({ label: LABEL[k], text: k === "bp_sys" && v.bp_dia ? `${num(k, v[k].v)}/${num(k, v.bp_dia.v)}` : num(k, v[k].v), unit: v[k].unit, ago: (l.state === "live" ? "" : "last value, ") + ago(v[k].t) }));
    const hr = v.heart_rate, beats = l.state === "live" && hr && Date.now() / 1000 - hr.t < 15;
    const say = l.state === "lost" ? `signal lost, next try in ${l.next} s` : l.note && l.state === "live" ? l.note : SAY[l.state] || l.state;
    return `<article class="sg-dev ${l.state}" data-id="${esc(l.id)}"><header>${I(ICON[hr ? "heart" : v.weight ? "scale" : "medical"])}<div><b>${esc(l.name)}</b><small>Bluetooth, in this page${l.battery == null ? "" : ` · battery ${l.battery}%`}</small></div><i class="sg-dot"></i></header>
      <p class="sg-state" role="status">${esc(say)}</p>${beats ? `<div class="sg-beat" style="--beat:${(60 / hr.v).toFixed(2)}s" aria-hidden="true">${I(ICON.heart)}</div>` : ""}${vals(xs)}${l.trail.length > 2 ? trail(l.trail) : ""}
      <footer>${["off", "nothing"].includes(l.state) ? `<button type="button" class="lo-b" data-re="${esc(l.id)}">RECONNECT</button>` : `<button type="button" class="lo-b" data-end="${esc(l.id)}">DISCONNECT</button>`}<button type="button" class="lo-b" data-forget="${esc(l.id)}">REMOVE</button></footer></article>`;
  }
  function trail(ts) {                                         // the last values as they came, nothing smoothed
    const a = ts[0][0], b = Math.max(ts[ts.length - 1][0], a + 1), vs = ts.map(x => x[1]), lo = Math.min(...vs) - 2, hi = Math.max(...vs) + 2; let d = "", old = 0;
    for (const [t, v] of ts) { d += `${old && t - old < 6000 ? "L" : "M"}${((t - a) / (b - a) * 200).toFixed(1)} ${(34 - (v - lo) / (hi - lo) * 30).toFixed(1)}`; old = t; }
    return `<svg class="sg-trail" viewBox="0 0 200 36" preserveAspectRatio="none" role="img" aria-label="Heart rate of the last ${Math.round((b - a) / 1000)} seconds, ${Math.min(...vs)} to ${Math.max(...vs)}"><path d="${d}"/></svg>`;
  }
  const KIND = { bluetooth: "heart", key: "ring", inbox: "phone", app: "phone", home: "home", glance: "glasses" };
  function theirs(c) {
    const b = c.kind === "key" ? `<button type="button" class="lo-b" data-sync="${esc(c.id)}">ASK NOW</button><button type="button" class="lo-b" data-do="${esc(c.id)}">NEW KEY</button><button type="button" class="lo-b" data-own data-unkey="${esc(c.id)}">DISCONNECT</button>`
      : c.kind === "inbox" ? `<button type="button" class="lo-b" data-own data-unbox="${esc(c.id.slice(3))}">REMOVE</button>` : c.kind === "home" ? `<button type="button" class="lo-b" data-do="home">CHOOSE READINGS</button><button type="button" class="lo-b" data-do="devices">DEVICES</button>`
      : c.kind === "glance" ? `${Object.entries(data.glance_cards).map(([k, l]) => `<button type="button" class="lo-b" data-own data-card="${esc(c.id.slice(3))}|${k}" aria-pressed="${c.cards.includes(k)}" title="Show this card there">${l}</button>`).join("")}<button type="button" class="lo-b" data-own data-unglance="${esc(c.id.slice(3))}">REMOVE</button>` : "";
    return `<article class="sg-dev ${esc(c.state)}"><header>${I(ICON[c.id === "garmin" ? "watch" : KIND[c.kind]])}<div><b>${esc(c.name)}</b><small>${esc(c.way)}</small></div><i class="sg-dot"></i></header><p class="sg-state">${esc(c.says)}${c.asked ? ` (asked ${esc(c.asked)})` : ""}</p>${vals(c.values || [])}<footer>${b}</footer></article>`;
  }
  const START = [["bluetooth", "heart", "WATCH, STRAP, CUFF OR SCALE", "Bluetooth, one click"], ["iphone", "phone", "APPLE WATCH OR IPHONE", "scan a code, make a Shortcut"], ["android", "phone", "RING, WATCH OR BAND ON ANDROID", "through Health Connect"], ["glance", "headset", "HEADSET OR GLASSES", "open a page, allow it"], ["ultrahuman", "key", "ULTRAHUMAN", "one key"], ["garmin", "watch", "GARMIN", "one key"]];
  const starts = () => `<div class="sg-start">${START.map(([d, i, t, s]) => `<button type="button" data-do="${d}">${I(ICON[i])}<b>${t}</b><small>${s}</small></button>`).join("")}</div>`;
  let sig = "";
  function mine() {
    if (tab !== "mine") return;
    const names = new Set([...links.values()].map(l => l.name));
    const server = data ? data.cards.filter(c => !(c.kind === "bluetooth" && names.has(c.name))) : [];
    const html = [...links.values()].map(own).join("") + server.map(theirs).join("") + remembered().filter(k => !links.has(k.id)).map(k => `<article class="sg-dev off"><header>${I(ICON.heart)}<div><b>${esc(k.name)}</b><small>Bluetooth, used here before</small></div><i class="sg-dot"></i></header><p class="sg-state">${SAY.off}</p><footer><button type="button" class="lo-b" data-re="${esc(k.id)}">RECONNECT</button><button type="button" class="lo-b" data-forget="${esc(k.id)}">REMOVE</button></footer></article>`).join("");
    const all = refused ? `<div class="sg-none"><p>${esc(refused)}</p></div>${html}` : html || `<div class="sg-none"><p>Nothing is connected yet. Choose what you have:</p>${starts()}</div>`;
    if (all === sig) return;
    const f = document.activeElement, at = f && $("mine").contains(f) ? [...$("mine").querySelectorAll("button")].indexOf(f) : -1;
    sig = all; $("mine").innerHTML = all; if (at >= 0) { const b = $("mine").querySelectorAll("button")[at]; if (b) b.focus({ preventScroll: true }); }
  }
  // the same again is not drawn again, and the button under the hand keeps the focus: the very same one, never the one that now stands in its place
  function put(i, h) {
    const e = $(i); if (e._h === h) return;
    const f = document.activeElement, key = b => JSON.stringify({ ...b.dataset, keep: "keep" in b.dataset, in: !!b.closest(".sg-kind") }), same = k => [...e.querySelectorAll("button")].filter(b => key(b) === k), was = f && f.matches("button") && e.contains(f) ? key(f) : "", at = was ? same(was).indexOf(f) : -1;
    e.innerHTML = e._h = h; if (was) { const b = same(was)[at]; if (b) b.focus({ preventScroll: true }); }
  }
  function ask() {
    const w = (data && data.waiting) || [];
    put("ask", w.map(x => `<div class="sg-wait" role="alert"><b>${esc(x.code)}</b><span><strong>${esc(x.name)}</strong> asks to open GLANCE. Allow it only if the same four digits stand there.</span><button type="button" class="cmd-btn sg-main" data-own data-allow="${esc(x.id)}">ALLOW</button><button type="button" class="cmd-btn" data-own data-deny="${esc(x.id)}">NO</button></div>`).join(""));
  }
  function stats() {
    const live = [...links.values()].filter(l => l.state === "live").length, cs = data ? data.cards : [], names = new Set([...links.values()].map(l => l.name));
    const others = cs.filter(c => !(c.kind === "bluetooth" && names.has(c.name))), up = others.filter(c => ["live", "ok"].includes(c.state)).length + live;
    const t = (go, v, l) => `<button type="button" class="ft-stat${v && v !== "–" && v !== "OFF" ? " ok" : ""}" data-tab-go="${go}"><b>${v}</b><span>${l}</span></button>`;
    put("stats", t("mine", data ? up : "–", "CONNECTED") + t("mine", live + others.filter(c => c.state === "live").length, "LIVE NOW") + t("health", health ? (health.keep ? health.readings.toLocaleString("en") : "OFF") : "–", "READINGS KEPT") + t("find", cat ? cat.items.filter(x => x.way !== "no").length : "–", "KINDS THAT CONNECT"));
  }

  // ── health ──
  function spark(t) {
    const ds = t.days, by = new Map(ds.map(d => [d.day, d])), days = []; const now = new Date();
    for (let i = 13; i >= 0; i--) { const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - i); days.push(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`); }
    return chart(days.map(d => by.get(d) || { day: d, v: null }), t.how, 40);
  }
  const dayName = d => new Date(d + "T12:00").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
  function chart(xs, how, h) {
    const vs = xs.filter(x => x.v != null); if (!vs.length) return `<div class="sg-nochart">no day in this time</div>`;
    const zero = how !== "mean", lo0 = Math.min(...vs.map(x => x.lo ?? x.v)), hi0 = Math.max(...vs.map(x => x.hi ?? x.v)), pad = (hi0 - lo0) * 0.1 || 1, lo = zero ? 0 : lo0 - pad, hi = zero ? hi0 || 1 : hi0 + pad, w = 100 / xs.length, y = v => h - (v - lo) / (hi - lo) * h;
    let line = "", on = false;
    const body = xs.map((x, i) => {
      if (x.v == null) { on = false; return ""; } const cx = (i + 0.5) * w;
      if (!zero) { line += `${on ? "L" : "M"}${cx.toFixed(2)} ${y(x.v).toFixed(2)}`; on = true; }
      const tip = `<title>${esc(dayName(x.day))}: ${esc(x.text)}${x.lo != null && x.lo !== x.hi ? `, from ${Math.round(x.lo * 10) / 10} to ${Math.round(x.hi * 10) / 10}` : ""}</title>`;
      return zero ? `<rect x="${(i * w + w * 0.18).toFixed(2)}" y="${y(x.v).toFixed(2)}" width="${(w * 0.64).toFixed(2)}" height="${Math.max(0.5, h - y(x.v)).toFixed(2)}">${tip}</rect>`
        : `<g><rect class="r${x.lo != null && x.lo !== x.hi ? "" : " p"}" x="${(cx - w * 0.2).toFixed(2)}" y="${y(x.hi ?? x.v).toFixed(2)}" width="${(w * 0.4).toFixed(2)}" height="${Math.max(1, y(x.lo ?? x.v) - y(x.hi ?? x.v)).toFixed(2)}"/><rect class="hit" x="${(i * w).toFixed(2)}" y="0" width="${w.toFixed(2)}" height="${h}">${tip}</rect></g>`;
    }).join("");
    return `<svg class="sg-chart" viewBox="0 0 100 ${h}" preserveAspectRatio="none" role="img" aria-label="${vs.length} days with readings">${body}${line ? `<path d="${line}"/>` : ""}</svg>`;
  }
  function drawHealth() {
    if (tab !== "health" || asking("health")) return;
    if (!health) { put("health", `<div class="tf-empty">${esc(refused || "One moment…")}</div>`); return; }
    if (!health.types.length) {
      put("health", `<div class="sg-none"><h4>${health.keep ? "No reading has arrived yet" : "Nothing is kept"}</h4><p>${health.keep ? "Connect something, and its values stand here with the time they were measured." : "BUCS keeps readings of your body only when you say so. They stay in one file on this PC, you can export or delete them at any time, and agents read them only if you allow it."}</p>${health.keep ? starts() : `<button type="button" class="cmd-btn sg-main" data-own data-keep="1">KEEP MY READINGS ON THIS PC</button>`}</div>`); return;
    }
    const low = health.types.find(t => t.key === "bp_dia"), xs = health.types.filter(t => t.key !== "bp_dia");
    put("health", `${health.keep ? "" : `<p class="sg-hint">New readings are not kept now. <button type="button" class="ft-link" data-own data-keep="1">KEEP THEM AGAIN</button></p>`}<div class="sg-health">${xs.map(t => {
      const bp = t.key === "bp_sys" && low && low.last && t.last && Math.abs(low.last.t - t.last.t) < 1, sum = t.how !== "mean", main = sum && t.today ? t.today : t.last, l = t.last;
      const when = sum && t.today ? `today, reported ${t.today.ago}` : l ? (l.tag === "day" ? `for ${dayName(new Date((l.t0 || l.t) * 1000).toLocaleDateString("en-CA"))}` : `${l.tag === "heard" ? "reported" : "measured"} ${l.ago}`) : "older days only";
      return `<button type="button" class="sg-m${kind === t.key ? " on" : ""}" data-kind="${t.key}" aria-expanded="${kind === t.key}"><span class="sg-l">${esc(bp ? "Blood pressure" : t.label)}</span><span class="sg-v"><b>${main ? esc(main.text) + (bp ? "/" + esc(low.last.text) : "") : "–"}</b> ${esc(t.unit)}</span><small>${esc(when)}${whence(t) ? " · " + esc(whence(t)) : ""}</small>${spark(t)}<small class="sg-t">${t.trend.ok ? esc(t.trend.text) : `A comparison of two weeks needs four days in each; there are ${t.trend.have[0]} and ${t.trend.have[1]}.`}</small></button>`;
    }).join("")}</div><div id="sg-kind" data-of="${esc(kind)}">${$("kind") && $("kind").dataset.of === kind ? $("kind").innerHTML : ""}</div><p class="sg-hint">Values as your devices sent them, with their time. The averages are plain arithmetic. BUCS does not judge them and gives no medical advice.</p>`);
    if (kind) loadKind();
  }
  async function loadKind() {
    const k = kind, box = $("kind"); if (!box) return; let d; try { d = await (await fetch(`/api/healthlink/type/${encodeURIComponent(k)}?days=60`)).json(); } catch (e) { return; }
    if (kind !== k || !$("kind")) return; const ds = d.days || [], vs = ds.map(x => x.v);
    const top = ds.find(x => x.v === Math.max(...vs)), low = ds.find(x => x.v === Math.min(...vs));
    put("kind", `<div class="sg-kind"><header><h4>${esc(d.label)}, the last 60 days</h4><button type="button" class="lo-b" data-own data-del-kind="${esc(k)}">DELETE THESE READINGS</button><button type="button" class="lo-b" data-kind="${esc(k)}">CLOSE</button></header>
      ${chart(ds, d.how, 60)}<div class="sg-axis"><span>${ds.length ? esc(dayName(ds[0].day)) : ""}</span><span>${top ? `highest day ${esc(top.text)} · lowest day ${esc(low.text)}` : ""}</span><span>${ds.length ? esc(dayName(ds[ds.length - 1].day)) : ""}</span></div>
      <div class="sg-rows">${(d.last || []).slice(0, 12).map(x => `<div><b>${esc(x.text)} ${d.how === "sleep" ? "" : esc(d.unit)}</b><span>${esc(new Date(x.t * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }))}</span><small>${esc([x.source, x.dev].filter((y, i, a) => y && a.indexOf(y) === i).join(" · "))}</small></div>`).join("")}</div></div>`);
  }

  // ── connect a device ──
  async function loadCat() { if (cat) return; try { const d = await (await fetch("/api/smartgear/catalog")).json(); if (d.ok) { cat = d; stats(); find(); } else if (d.detail === "Not Found") $("list").innerHTML = `<div class="tf-empty">${LATER}</div>`; } catch (e) { $("list").innerHTML = `<div class="tf-empty">The list could not be read.</div>`; } }
  const fold = s => String(s || "").toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, " ").trim();
  function hits() {
    const ws = fold($("q").value).split(" ").filter(w => w && !["my", "the", "a", "smart"].includes(w));
    return cat.items.map((g, i) => { const n = fold(g.name), all = `${n} ${fold(g.words)} ${fold(cat.families[g.family])} ${fold(g.gives)}`; return { g, i, s: ws.every(w => (" " + all).includes(" " + w)) ? ws.filter(w => n.includes(w)).length : -1 }; }).filter(x => x.s >= 0).sort((a, b) => b.s - a.s || a.i - b.i).map(x => x.g);
  }
  function find() {
    if (!cat) return; const all = hits(), byWay = all.filter(g => !fam || g.family === fam), xs = byWay.filter(g => !way || g.way === way);
    $("n").textContent = n1(xs.length, "kind");
    $("ways").innerHTML = Object.entries(WAY).map(([k, l]) => { const n = byWay.filter(g => g.way === k).length; return `<button type="button" class="lo-chip sg-w-${k}" data-way="${k}" aria-pressed="${way === k}" ${n || way === k ? "" : "disabled"}>${l} <b>${n}</b></button>`; }).join("");
    $("fams").innerHTML = Object.entries(cat.families).map(([k, l]) => `<button type="button" class="lo-chip" data-fam="${k}" aria-pressed="${fam === k}" ${all.some(g => g.family === k) || fam === k ? "" : "disabled"}>${esc(l)}</button>`).join("");
    $("list").innerHTML = xs.length ? xs.map(g => open === g.key ? whole(g) : `<button type="button" class="sg-e sg-w-${g.way}" data-open="${g.key}" aria-expanded="false">${I(ICON[g.family])}<span><b>${esc(g.name)}</b><small>${esc(g.gives || g.why)}</small></span><em>${WAY[g.way]}</em></button>`).join("")
      : `<div class="sg-none"><p>${way || fam ? "None with these filters." : "This name is not in the list."} ${way || fam ? `<button type="button" class="ft-link" data-clear>SHOW ALL</button>` : "Try the maker, or the kind of device. A device with standard Bluetooth health services connects in any case."}</p></div>`;
  }
  function whole(g) {
    const u = link(g.src);
    return `<div class="sg-e sg-w-${g.way} sg-open"><button type="button" class="sg-eh" data-open="${g.key}" aria-expanded="true">${I(ICON[g.family])}<span><b>${esc(g.name)}</b><small>${esc(g.gives || "")}</small></span><em>${WAY[g.way]}</em></button>
      <div class="sg-how">${g.why ? `<p>${esc(g.why)}</p>` : ""}<ol>${g.steps.map(s => `<li>${esc(s)}</li>`).join("")}</ol>${g.late ? `<p class="sg-late">${esc(g.late)}</p>` : ""}
      <div class="sg-do">${g.do.split(",").filter(Boolean).map((d, i) => `<button type="button" class="cmd-btn${i ? "" : " sg-main"}" data-do="${d}">${DO[d]}</button>`).join("")}</div>
      <p class="sg-src">${g.sure === "reported" ? "Reported by users or shops, not in the maker's own documentation. " : ""}Not tried by BUCS on the real device.${u ? ` <a href="${esc(u)}" target="_blank" rel="noopener noreferrer">Source</a>, read ${esc(cat.read)}.` : ""}</p></div></div>`;
  }

  // ── flows: one at a time, above the tabs' contents ──
  let gone = 0;
  function flow(title, html, cls) { clearInterval(gone); const f = $("flow"); f.className = "sg-flow " + (cls || ""); f.innerHTML = `<header><h4>${esc(title)}</h4><button type="button" class="lo-b" data-shut aria-label="Close">CLOSE</button></header>${html}<p class="sg-say" id="sg-say" role="status"></p>`; f.hidden = false; if (typeof goSee === "function") goSee(f); else f.scrollIntoView({ block: "nearest" }); }        // eslint-disable-line no-undef
  const say = (t, bad) => { const p = $("say"); if (p) { p.textContent = t; p.classList.toggle("bad", !!bad); } };
  const shut = () => { clearInterval(gone); $("flow").hidden = true; $("flow").innerHTML = ""; };
  const need = r => `<p>${esc(r.error)}</p>${r.need === "mobile" ? `<button type="button" class="cmd-btn sg-main" data-do="mobile">OPEN MOBILE COMMAND</button>` : ""}`;
  async function phoneFlow(k) {
    const mac = k === "iphone";
    flow(mac ? "CONNECT AN IPHONE" : "CONNECT AN ANDROID PHONE", `<div class="sg-two"><div><p>${mac ? "Apple Health opens only to apps on the iPhone. So the iPhone sends its readings to an address of this PC that can only take them in." : "Health Connect on your phone collects what your ring, watch or scale writes. A small app sends it to an address of this PC that can only take readings in."}</p>
      <ol><li>${mac ? "The iPhone needs the free Tailscale app, signed in to your account." : "The phone needs Tailscale, signed in to your account, as for the BUCS app."}</li><li>Press MAKE THE ADDRESS and scan the code with the phone's camera.</li><li>The page on the phone shows the steps and tests the connection.</li></ol>
      <p class="sg-hint">MAKE THE ADDRESS also switches KEEP READINGS on. The key is shown once; BUCS keeps only its fingerprint. You can remove it at any time.</p><button type="button" class="cmd-btn sg-main" data-own data-make="${k}">MAKE THE ADDRESS</button></div><div class="sg-qr" id="sg-qr"></div></div>`);
  }
  function keyFlow(k) {
    const g = k === "garmin";
    flow(g ? "GARMIN" : "ULTRAHUMAN", `<ol>${g ? `<li>Open <a href="https://connect.garmin.com/app/settings/personalApiToken" target="_blank" rel="noopener noreferrer">connect.garmin.com, Personal API key</a> and make a key. Garmin shows it once.</li><li>Paste it here. BUCS asks Garmin every two hours.</li>` : `<li>Open <a href="https://vision.ultrahuman.com/developer" target="_blank" rel="noopener noreferrer">vision.ultrahuman.com/developer</a> and make a token.</li><li>Paste it here. BUCS asks Ultrahuman once an hour.</li>`}</ol>
      <form class="sg-form" data-key="${k}"><input type="password" autocomplete="off" spellcheck="false" maxlength="4096" aria-label="Key" placeholder="paste the key"><button type="submit" class="cmd-btn sg-main">CONNECT</button></form>
      <p class="sg-hint">The key stays in a private file on this PC and is never shown again. Connecting switches KEEP READINGS on.${g ? " Garmin has not published the form of its answers, so BUCS may not find every figure." : ""} Not tried with a real account.</p>`);
    $("flow").querySelector("input").focus({ preventScroll: true });
  }
  async function homeFlow() {
    flow("READINGS FROM HOME ASSISTANT", `<div id="sg-offers" class="tf-empty">One moment…</div>`);
    let d; try { d = await (await fetch("/api/smartgear/home")).json(); } catch (e) { d = { ok: false, error: "BUCS did not answer." }; }
    const o = $("offers"); if (!o) return; o.className = "";
    if (!d.ok) { o.innerHTML = `<p>${esc(d.error)}</p>`; return; }
    if (!d.connected) { o.innerHTML = `<p>Home Assistant is not connected. Under DEVICES it needs its address and one token.</p><button type="button" class="cmd-btn sg-main" data-do="devices">OPEN DEVICES</button>`; return; }
    if (!d.items.length) { o.innerHTML = `<p>Home Assistant is connected, but has no figure that looks like a reading of the body. In its phone app switch the sensors on: Settings, Companion app, Manage sensors, Health Connect or Apple Health.</p>`; return; }
    o.innerHTML = `<p>These look like readings of the body. Tick only the ones that are yours.</p><form class="sg-ticks" data-home>${d.items.map(x => `<label><input type="checkbox" value="${esc(x.id)}" ${x.on ? "checked" : ""}><span><b>${esc(x.name)}</b><small>${esc(x.label)} · ${esc(x.value)}</small></span></label>`).join("")}<button type="submit" class="cmd-btn sg-main" data-own>KEEP THE TICKED ONES</button></form>`;
  }
  async function glanceFlow() {
    flow("GLANCE ON A HEADSET OR GLASSES", `<p>GLANCE is a page with large cards: time and weather, what is next, alerts, news. It only reads. Arrow keys, a swipe or a look and a pinch turn the cards.</p><div id="sg-gl" class="tf-empty">One moment…</div>`);
    const r = await order("/api/smartgear/glance/link"); const o = $("gl"); if (!o) return; o.className = "";
    if (!r.ok) { o.innerHTML = need(r) + `<p class="sg-hint">On this PC you can look at it now: <a href="/glance" target="_blank" rel="noopener">open GLANCE</a>.</p>`; return; }
    o.innerHTML = `<div class="sg-two"><div><ol><li>Type this into the device's browser:<br><code class="sg-code">${esc(r.url)}</code></li><li>It shows four digits. They appear here too: press ALLOW.</li><li>If the device can scan a code, scan this one instead. It works once, for ${r.minutes} minutes.</li></ol>${r.secure ? "" : `<p class="sg-late">This address is not encrypted. HEART stays away from it, and FLOAT needs the encrypted one.</p>`}<p class="sg-hint">Try it here first: <a href="/glance" target="_blank" rel="noopener">open GLANCE</a>.</p></div><div class="sg-qr">${r.qr}</div></div>`;
  }
  let halo = null;
  function haloFlow() {
    flow("A TEXT FOR HALO", `<form class="sg-form" data-halo><input type="text" maxlength="90" aria-label="Text" placeholder="what the glasses should show"><button type="submit" class="cmd-btn sg-main">SEND</button></form><p class="sg-hint">The first time your browser asks which glasses. The way is the one Brilliant Labs documents; BUCS was not tried on real ones.</p>`);
    $("flow").querySelector("input").focus({ preventScroll: true });
  }
  async function haloSend(text) {
    if (!navigator.bluetooth) return say(noBle(), true);
    try {
      if (!halo) { const d = await navigator.bluetooth.requestDevice({ filters: [{ services: [HALO.service] }], optionalServices: [HALO.service] }); halo = d; }
      say("Connecting…"); const g = halo.gatt.connected ? halo.gatt : await halo.gatt.connect(), tx = await (await g.getPrimaryService(HALO.service)).getCharacteristic(HALO.tx), enc = new TextEncoder();
      for (const l of haloLua(text)) await tx.writeValue(enc.encode(l)); say("Sent to the glasses. They do not confirm what they show.");
    } catch (e) { if (e.name === "NotFoundError") return say("No glasses were chosen."); halo = null; say("The glasses did not answer. Close the maker's app and try again.", true); }
  }
  const noBle = () => window.isSecureContext === false ? "Bluetooth works only at the PC itself or over the encrypted address." : "This browser has no Bluetooth for web pages. Open BUCS in Chrome or Edge.";

  // ── bluetooth ──
  const KNOWN = "bucs.gear.known.v1";
  const remembered = () => { try { const x = JSON.parse(localStorage.getItem(KNOWN) || "[]"); return Array.isArray(x) ? x.slice(0, 12) : []; } catch (e) { return []; } };
  const remember = (l, off) => { try { const x = remembered().filter(k => k.id !== l.id); if (!off) x.unshift({ id: l.id, name: l.name }); localStorage.setItem(KNOWN, JSON.stringify(x.slice(0, 12))); } catch (e) {} };
  let soon = 0;
  const redraw = () => { if (!soon) soon = setTimeout(() => { soon = 0; stats(); mine(); }, 120); };
  function out(l, samples) {
    if (!(health && health.keep) && !(data && data.keep)) return;
    const q = queue.get(l.name) || []; q.push(...samples.map(s => ({ type: s.type, value: s.value, unit: s.unit, time: s.t, ...(s.one ? { one: true } : {}) }))); queue.set(l.name, q.slice(-600)); flush();
  }
  let sent = 0, busy = false;
  async function flush(force) {
    if (busy || !force && Date.now() - sent < 3000) return; busy = true; sent = Date.now();
    for (const [name, q] of [...queue]) {
      const l = [...links.values()].find(x => x.name === name), part = q.splice(0); queue.delete(name);
      try { const r = await fetch("/api/healthlink/live", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ device: name, state: l ? ({ live: "live", joining: "live", asleep: "off", off: "off", nothing: "off" }[l.state] || "lost") : "off", battery: l ? l.battery : null, samples: part }) }); if (!r.ok && r.status >= 500) throw 0; }
      catch (e) { queue.set(name, [...part, ...(queue.get(name) || [])].slice(-600)); }                 // BUCS was away for a moment
    }
    busy = false;
  }
  function told(l) { if (l.was !== l.state) { l.was = l.state; if (l.state === "live") remember(l); if (["lost", "off", "silent", "asleep"].includes(l.state) && data && data.keep) { if (!queue.has(l.name)) queue.set(l.name, []); flush(true); } try { if (l.state === "lost") logEvent(`<span class="tag">[smart devices]</span> signal lost: ${esc(l.name)}`, "warn"); } catch (e) {} } redraw(); }       // eslint-disable-line no-undef
  async function choose(all, name) {
    if (!navigator.bluetooth) { flow("BLUETOOTH", `<p>${esc(noBle())}</p>`); return; }
    const opt = SERVICES.map(x => x[0]);
    let dev; try { dev = await navigator.bluetooth.requestDevice(name ? { filters: [{ name }], optionalServices: [...opt, 0x180f] } : all ? { acceptAllDevices: true, optionalServices: [...opt, 0x180f] } : { filters: opt.map(s => ({ services: [s] })), optionalServices: [...opt, 0x180f] }); }
    catch (e) {
      flow("BLUETOOTH", e.name === "NotFoundError" ? `<p>No device was chosen. If yours was not in the list: wake it, switch its broadcast on, and close the app that holds it. Many devices speak to one listener only.</p><button type="button" class="cmd-btn sg-main" data-every>SHOW EVERY DEVICE NEARBY</button>` : `<p>Windows or the browser did not allow Bluetooth. Is it switched on?</p>`); return;
    }
    await join(dev); }
  async function join(dev) {
    const old = links.get(dev.id); if (old) old.close(); const l = new Link(dev, told, out); links.set(dev.id, l); show("mine"); const ok = await l.open();
    if (l.state === "nothing") flow(l.name, `<p>This device offers none of the standard health services${l.note ? "; " + esc(l.note) : ""}. It speaks a language of its own, so the way goes through its app and your phone.</p><button type="button" class="cmd-btn sg-main" data-tab-go="find">FIND ITS WAY</button>`); else if (ok) shut();
  }
  async function again(id) {
    const l = links.get(id); if (l) { l.gone = 0; l.tries = 0; return void l.open(); }
    const k = remembered().find(x => x.id === id);
    if (navigator.bluetooth && navigator.bluetooth.getDevices) try { const d = (await navigator.bluetooth.getDevices()).find(x => x.id === id); if (d) return void join(d); } catch (e) { /* only some browsers have it */ }
    choose(false, k && k.name);
  }

  // ── privacy ──
  function privacy() {
    if (tab !== "privacy" || asking("privacy")) return; const h = health; if (!h) { put("priv", `<div class="tf-empty">${esc(refused || "One moment…")}</div>`); return; }
    const names = { bluetooth: "Bluetooth devices", iphone: "iPhone", android: "Android phone", app: "BUCS app on the phone", ultrahuman: "Ultrahuman", garmin: "Garmin", home: "Home Assistant" }, have = new Map(h.sources.map(s => [s.key, s]));
    const sw = (on, attr, t, s, off) => `<button type="button" class="sg-sw" role="switch" aria-checked="${!!on}" data-own ${attr} ${off ? "disabled" : ""}><i></i><span><b>${t}</b><small>${s}</small></span></button>`;
    put("priv", `<div class="sg-priv"><section><h4>KEEPING</h4>${sw(h.keep, `data-keep="${h.keep ? "" : 1}"`, "KEEP READINGS ON THIS PC", h.keep ? `${n1(h.readings, "line")} in one private file. Single readings stay ${h.raw_days} days, then one line a day for two years.` : "Off. Live values are shown here and forgotten.", !h.here)}
      <div class="sg-do"><a class="cmd-btn" href="/api/healthlink/export?form=csv" download>SAVE AS CSV</a><a class="cmd-btn" href="/api/healthlink/export?form=json" download>SAVE AS JSON</a><button type="button" class="cmd-btn sg-bad" data-own data-del-all ${h.readings ? "" : "disabled"}>DELETE EVERYTHING</button></div></section>
      <section><h4>AGENTS MAY READ</h4><p class="sg-hint">Off by default. When it is on and you ask about your health, the figures go to the AI model you use, which may be a cloud model. Your own question “what's my heart rate?” is answered on this PC without any model.</p>
      ${[...have.values()].map(s => `<div class="sg-line">${sw(s.agents, `data-agent="${s.key}"`, esc(names[s.key]), `${n1(s.readings, "reading")}${s.ago ? ", last " + esc(s.ago) : ""}`, !h.here)}<button type="button" class="lo-b" data-own data-del-src="${s.key}" data-name="${esc(names[s.key])}" ${h.here && s.readings ? "" : "disabled"}>DELETE</button></div>`).join("") || `<p>No source has sent anything yet.</p>`}</section>
      <section><h4>WRITE-ONLY ADDRESSES</h4>${h.inbox.map(x => `<div class="sg-row"><span><b>${esc(x.name)}</b><small>${x.last ? `${esc(x.said)}, ${esc(x.ago)}` : "nothing has arrived yet"}</small></span><button type="button" class="lo-b" data-own data-unbox="${esc(x.id)}">REMOVE</button></div>`).join("") || `<p>None. CONNECT AN IPHONE or AN ANDROID PHONE makes one.</p>`}</section>
      <section><h4>HOW IT IS HELD</h4><ul><li>Only you see readings: at this PC, and on a phone with FULL CONTROL over the encrypted address.</li><li>A phone's key can hand readings in. It opens nothing else.</li><li>Nothing goes to Ultrahuman, Garmin or anybody else; BUCS only fetches from them.</li><li>This is no medical device. Do not decide about medicine with it.</li></ul></section></div>`);
  }
  const asking = p => !!mount.querySelector(`[data-pane=${p}] .sg-sure`);                 // news must not wipe a question away
  function sure(b, text, yes) {                                 // asks once more, in place
    const old = mount.querySelector(".sg-sure"); if (old) old.remove();
    const s = document.createElement("div"); s.className = "sg-sure"; s.dataset.own = ""; s.setAttribute("role", "alertdialog"); s.innerHTML = `<b></b><button type="button" class="cmd-btn sg-bad" data-y="1">YES, DELETE</button><button type="button" class="cmd-btn" data-y="">NO</button>`; s.querySelector("b").textContent = text;
    s.addEventListener("click", e => { const x = e.target.closest("[data-y]"); if (!x) return; e.stopPropagation(); s.remove(); if (x.dataset.y) yes(); else draw(); });
    (b.closest("section, .sg-kind, .sg-dev") || b.parentElement).append(s); s.querySelector("[data-y='']").focus({ preventScroll: true });
  }

  // ── data ──
  function show(t) { tab = t; mount.querySelectorAll("#sg-tabs [data-tab]").forEach(b => { b.classList.toggle("on", b.dataset.tab === t); b.setAttribute("aria-selected", b.dataset.tab === t); }); mount.querySelectorAll("[data-pane]").forEach(p => { p.hidden = p.dataset.pane !== t; }); sig = ""; if (t === "find") loadCat(); draw(); if (t === "health" || t === "privacy") loadHealth(); }
  function draw() { stats(); ask(); mine(); drawHealth(); privacy(); if (tab === "find") find(); }
  const LATER = "This part starts after BUCS itself has been restarted.";
  const why = d => d.detail === "Not Found" ? LATER : d.error || "BUCS does not answer at the moment.";
  async function loadHealth() { try { const d = await (await fetch("/api/healthlink")).json(); if (d.ok) { health = d; refused = ""; } else { health = null; if (d.private || !data) refused = why(d); } } catch (e) { return; } stats(); drawHealth(); privacy(); }
  let hbeat = 0;
  function took(d) { if (!d) return; if (d.ok) { data = d; refused = ""; } else if (d.private) { data = null; refused = d.error; } else { if (data) return; refused = why(d); mine(); drawHealth(); privacy(); return; } stats(); ask(); mine(); clearTimeout(hbeat); hbeat = setTimeout(loadHealth, 200); }
  let stop = null, timer = 0;
  const pull = async () => { if (document.hidden) return; try { took(await (await fetch("/api/smartgear")).json()); } catch (e) {} };
  function near(on) {
    if (on && !stop) { if (window.bucsLine) stop = window.bucsLine.watch("/api/smartgear", 10, took, ["gear"]); else { timer = setInterval(pull, 10000); stop = () => clearInterval(timer); pull(); } loadCat(); }
    else if (!on && stop) { stop(); stop = null; }
  }
  if ("IntersectionObserver" in window) new IntersectionObserver(es => near(es[es.length - 1].isIntersecting), { rootMargin: "400px" }).observe(mount); else near(true);
  setInterval(() => { if (stop && !document.hidden && links.size && tab === "mine") redraw(); if (queue.size) flush(); }, 3000);          // "12 s ago" of an own device goes on, and what waits is sent
  addEventListener("pagehide", () => { for (const l of links.values()) l.close(); });

  const start = d => PLACES.has(d) ? go(d) : ({ bluetooth: () => choose(false), glance: glanceFlow, halo: haloFlow, iphone: () => phoneFlow("iphone"), android: () => phoneFlow("android"), ultrahuman: () => keyFlow("ultrahuman"), garmin: () => keyFlow("garmin"), home: homeFlow }[d] || (() => {}))();
  async function act(url, body, done, not) { const r = await order(url, body); log(r, done, not); if (!r.ok) { flow("NOT DONE", `<p>${esc(r.error || "BUCS did not answer.")}</p>`); } await Promise.all([pull(), loadHealth()]); return r; }
  mount.addEventListener("click", async e => {
    const b = e.target.closest("button, [data-tab-go]"); if (!b || b.disabled) return; const d = b.dataset;
    if (d.do) return start(d.do); if (d.tab) return show(d.tab); if (d.tabGo) return show(d.tabGo);
    if ("shut" in d) return shut(); if ("every" in d) return choose(true);
    if (d.open) { open = open === d.open ? "" : d.open; return find(); } if (d.way) { way = way === d.way ? "" : d.way; return find(); } if (d.fam) { fam = fam === d.fam ? "" : d.fam; return find(); } if ("clear" in d) { way = fam = ""; return find(); }
    if (d.kind) { kind = kind === d.kind ? "" : d.kind; return drawHealth(); }
    if (d.re) return again(d.re); if (d.end) return links.get(d.end).close();
    if (d.forget) { const l = links.get(d.forget); if (l) { l.close(); links.delete(d.forget); if (l.dev.forget) l.dev.forget().catch(() => {}); } remember({ id: d.forget }, true); sig = ""; return draw(); }
    if ("keep" in d) return act("/api/healthlink/settings", { keep: !!d.keep }, d.keep ? "readings are kept on this PC" : "readings are no longer kept; the old ones stay until you delete them", "Not changed");
    if (d.agent) return act("/api/healthlink/settings", { agents: { [d.agent]: b.getAttribute("aria-checked") !== "true" } }, "changed what agents may read", "Not changed");
    if (d.sync) { b.disabled = true; await act("/api/healthlink/sync", { source: d.sync }, "asked for new readings", "Not fetched"); b.disabled = false; return; }
    if (d.unkey) return act("/api/healthlink/key/remove", { source: d.unkey }, "disconnected; the readings stay until you delete them", "Not disconnected");
    if (d.unbox) return act("/api/healthlink/address/remove", { id: d.unbox }, "that address takes nothing any more", "Not removed");
    if (d.unglance) return act("/api/smartgear/glance/edit", { id: d.unglance, forget: true }, "that device can no longer open GLANCE", "Not removed");
    if (d.card) { const [i, k] = d.card.split("|"), c = data.cards.find(x => x.id === "gl:" + i); return act("/api/smartgear/glance/edit", { id: i, cards: c.cards.includes(k) ? c.cards.filter(x => x !== k) : [...c.cards, k] }, "cards changed", "Not changed"); }
    if (d.allow || d.deny) return act("/api/smartgear/glance/decide", { id: d.allow || d.deny, allow: !!d.allow }, d.allow ? "GLANCE allowed for that device" : "refused", "Not answered");
    if (d.delSrc) return sure(b, `Delete every reading from ${d.name}? This cannot be undone.`, () => act("/api/healthlink/delete", { source: d.delSrc }, "readings deleted", "Not deleted"));
    if ("delAll" in d) return sure(b, "Delete every reading on this PC? This cannot be undone.", () => act("/api/healthlink/delete", { all: true }, "all readings deleted", "Not deleted"));
    if (d.delKind) return sure(b, "Delete these readings? This cannot be undone.", () => { kind = ""; act("/api/healthlink/delete", { type: d.delKind }, "readings deleted", "Not deleted"); });
    if (d.make) {
      b.disabled = true; say("One moment…"); const r = await order("/api/healthlink/address", { kind: d.make, name: d.make === "iphone" ? "iPhone" : "Android phone" }); b.disabled = false; if (!$("qr")) return;
      if (!r.ok) { say(""); $("qr").innerHTML = need(r); return; }
      $("qr").innerHTML = `${r.qr}<small>Scan it with the phone's camera. The key is in it: do not photograph or share it.</small><button type="button" class="lo-b" data-copy="${esc(r.link)}">COPY THE LINK INSTEAD</button>`; say("Made. This card closes the code after ten minutes."); gone = setInterval(shut, 600000); pull(); return;
    }
    if (d.copy) { try { await navigator.clipboard.writeText(d.copy); b.textContent = "COPIED"; } catch (x) { say("The browser did not allow copying.", true); } }
  });
  mount.addEventListener("submit", async e => {
    e.preventDefault(); const f = e.target;
    if (f.dataset.key) { const i = f.querySelector("input"), b = f.querySelector("button"); if (!i.value.trim()) return say("Paste the key first.", true); b.disabled = true; say("Asking…"); const r = await order("/api/healthlink/key", { source: f.dataset.key, key: i.value.trim() }); i.value = ""; b.disabled = false; log(r, `${f.dataset.key} connected`, "Not connected"); if (r.ok) { say(r.said || "Connected."); pull(); loadHealth(); } else say(r.error || "BUCS did not answer.", true); }
    else if ("home" in f.dataset) { const r = await order("/api/healthlink/settings", { home: [...f.querySelectorAll("input:checked")].map(x => x.value) }); log(r, "readings chosen from Home Assistant", "Not changed"); say(r.ok ? "Kept from now on. The next value arrives within a minute." : r.error, !r.ok); pull(); loadHealth(); }
    else if ("halo" in f.dataset) { const t = f.querySelector("input").value.trim(); if (t) haloSend(t); }
  });
  $("q").addEventListener("input", () => { open = ""; find(); });
  stats();
  Object.assign(window.SmartGear, { show, start, links, choose });
})();
