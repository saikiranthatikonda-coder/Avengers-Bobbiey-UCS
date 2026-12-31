/* A page small enough for Node, for tests/test_v11_page.py: elements, selectors, events, forms and the focus. It draws nothing and knows no CSS; whatever depends on
   sizes is looked at in a real browser. Sections run in it unchanged: page(html, server) → { load(file), push(url, answer, status), asked } */
"use strict";
const fs = require("fs"), path = require("path");
const VOID = new Set(["br", "hr", "img", "input", "meta", "link"]), ENT = { amp: "&", lt: "<", gt: ">", quot: '"', "#39": "'", nbsp: " " };
const plain = s => s.replace(/&(amp|lt|gt|quot|#39|nbsp);/g, (_, k) => ENT[k]), kebab = k => "data-" + k.replace(/[A-Z]/g, c => "-" + c.toLowerCase()), camel = k => k.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
let doc;

function parse(html) {
  const top = [], open = [], put = n => { const p = open[open.length - 1]; if (p) { p.kids.push(n); n.parentElement = p; } else top.push(n); };
  const rx = /<!--[\s\S]*?-->|<\/([\w-]+)\s*>|<([\w-]+)((?:\s+[^\s=>\/]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?)*)\s*(\/?)>|[^<]+|</g;
  for (const m of html.matchAll(rx)) {
    if (m[1]) { const i = open.map(x => x.tag).lastIndexOf(m[1].toLowerCase()); if (i >= 0) open.length = i; }
    else if (m[2]) {
      const e = new El(m[2].toLowerCase()); for (const a of m[3].matchAll(/([^\s=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s]+)))?/g)) e.at[a[1]] = plain(a[2] ?? a[3] ?? a[4] ?? "");
      put(e); if (!m[4] && !VOID.has(e.tag)) open.push(e);
    } else if (!m[0].startsWith("<!--")) put({ text: plain(m[0]) });
  }
  return top;
}

// one simple selector part, then the chain to its left
function simple(e, s) {
  for (const m of s.matchAll(/:(is|not)\(((?:[^()]|\([^()]*\))*)\)|\[([\w-]+)(?:([\^$*]?=)["']?([^"'\]]*)["']?)?\]|#([\w-]+)|\.([\w-]+)|:([\w-]+)|([\w-]+)|\*/g)) {
    if (m[1]) { if (hit(e, m[2]) === (m[1] === "not")) return false; }
    else if (m[3]) { const v = e.getAttribute(m[3]); if (v === null || m[4] && !(m[4] === "=" ? v === m[5] : m[4] === "^=" ? v.startsWith(m[5]) : m[4] === "$=" ? v.endsWith(m[5]) : v.includes(m[5]))) return false; }
    else if (m[6]) { if (e.at.id !== m[6]) return false; } else if (m[7]) { if (!e.classList.contains(m[7])) return false; }
    else if (m[8]) { if (m[8] === "checked" ? !e.checked : m[8] === "disabled" ? !e.disabled : true) return false; }
    else if (m[9] && e.tag !== m[9].toLowerCase()) return false;
  }
  return true;
}
const cut = (s, rx) => { const out = [""]; let deep = 0; for (const c of s) { if ("([".includes(c)) deep++; if (")]".includes(c)) deep--; if (!deep && rx.test(c)) out.push(""); else out[out.length - 1] += c; } return out.map(x => x.trim()).filter(Boolean); };
function chain(e, parts) {
  const p = parts[parts.length - 1], rest = parts.slice(0, -1); if (!simple(e, p)) return false; if (!rest.length) return true;
  if (rest[rest.length - 1] === ">") return !!e.parentElement && chain(e.parentElement, rest.slice(0, -1));
  for (let q = e.parentElement; q; q = q.parentElement) if (chain(q, rest)) return true; return false;
}
const hit = (e, sel) => cut(sel, /,/).some(s => chain(e, cut(s.replace(/>/g, " > "), /\s/)));

class Target {
  constructor() { this.on = {}; }
  addEventListener(t, f, o) { (this.on[t] = this.on[t] || []).push([f, o === true || !!(o && o.capture)]); }
  removeEventListener(t, f) { this.on[t] = (this.on[t] || []).filter(x => x[0] !== f); }
  dispatchEvent(e) {
    e.target = e.target || this; const way = []; for (let n = this; n; n = n.parentElement) way.push(n); if (this instanceof El) way.push(doc, window);
    const run = (n, cap) => { for (const [f, c] of [...(n.on && n.on[e.type] || [])]) if (c === cap && !e.stop) { e.currentTarget = n; f.call(n, e); } };
    for (const n of [...way].reverse()) run(n, true); for (const n of e.bubbles === false ? way.slice(0, 1) : way) run(n, false); return !e.defaultPrevented;
  }
}
class Ev { constructor(type, o) { Object.assign(this, { type, defaultPrevented: false, stop: false }, o); } preventDefault() { this.defaultPrevented = true; } stopPropagation() { this.stop = true; } }

class El extends Target {
  constructor(tag) { super(); this.tag = tag; this.tagName = tag.toUpperCase(); this.at = {}; this.kids = []; this.parentElement = null; this.scrollTop = 0; this.clientWidth = 0; this.offsetTop = 0; this.style = { setProperty() {} }; }
  getAttribute(k) { return k in this.at ? this.at[k] : null; } setAttribute(k, v) { this.at[k] = String(v); } removeAttribute(k) { delete this.at[k]; } hasAttribute(k) { return k in this.at; }
  toggleAttribute(k, on = !(k in this.at)) { if (on) this.at[k] = ""; else delete this.at[k]; return on; }
  get attributes() { return Object.entries(this.at).map(([name, value]) => ({ name, value })); }
  get children() { return this.kids.filter(k => k instanceof El); } get firstChild() { return this.kids[0] || null; } get childNodes() { return this.kids; }
  get isConnected() { let n = this; while (n.parentElement) n = n.parentElement; return n === doc.documentElement; }
  get all() { return this.children.flatMap(k => [k, ...k.all]); }
  matches(s) { return hit(this, s); } closest(s) { for (let n = this; n; n = n.parentElement) if (hit(n, s)) return n; return null; } contains(x) { for (let n = x; n; n = n.parentElement) if (n === this) return true; return false; }
  querySelector(s) { return this.all.find(e => hit(e, s)) || null; } querySelectorAll(s) { return this.all.filter(e => hit(e, s)); }
  get textContent() { return this.kids.map(k => k instanceof El ? k.textContent : k.text).join(""); } set textContent(t) { this.fill([{ text: String(t) }]); }
  get innerText() { return this.kids.map(k => k instanceof El ? " " + k.innerText + " " : k.text).join("").replace(/\s+/g, " ").trim(); }
  get innerHTML() { return this.src || ""; } set innerHTML(h) { this.fill(parse(String(h))); this.src = String(h); }
  fill(kids) { for (const k of this.kids) k.parentElement = null; this.kids = []; this.src = undefined; this.append(...kids); }
  replaceChildren(...ks) { this.fill(ks); } append(...ks) { for (const k of ks) this.take(k, this.kids.length); } prepend(...ks) { ks.reverse().forEach(k => this.take(k, 0)); } appendChild(k) { this.append(k); return k; }
  take(k, i) { if (typeof k === "string") k = { text: k }; if (k.parentElement) k.remove(); k.parentElement = this; this.kids.splice(i, 0, k); this.names(); }
  names() { for (let n = this; n; n = n.parentElement) if (n.tag === "form") for (const c of n.all) if (c.at.name && !(c.at.name in n)) Object.defineProperty(n, c.at.name, { configurable: true, get: () => n.all.find(x => x.at.name === c.at.name) }); for (const f of this.all) if (f.tag === "form") f.names(); }
  insertAdjacentHTML(at, h) { const ks = parse(h); at === "afterbegin" ? this.prepend(...ks) : this.append(...ks); } insertAdjacentElement(at, e) { this.append(e); }
  remove() { const p = this.parentElement; if (p) p.kids.splice(p.kids.indexOf(this), 1); this.parentElement = null; }
  get dataset() { const e = this; return new Proxy({}, { get: (_, k) => typeof k === "string" && kebab(k) in e.at ? e.at[kebab(k)] : undefined, set: (_, k, v) => { e.at[kebab(k)] = String(v); return true; }, has: (_, k) => typeof k === "string" && kebab(k) in e.at, deleteProperty: (_, k) => delete e.at[kebab(k)], ownKeys: () => Object.keys(e.at).filter(k => k.startsWith("data-")).map(camel), getOwnPropertyDescriptor: (_, k) => typeof k === "string" && kebab(k) in e.at ? { value: e.at[kebab(k)], enumerable: true, configurable: true } : undefined }); }
  get className() { return this.at.class || ""; } set className(v) { this.at.class = v; }
  get classList() { const e = this, l = () => e.className.split(/\s+/).filter(Boolean); return { contains: c => l().includes(c), add: (...c) => { e.className = [...new Set([...l(), ...c])].join(" "); }, remove: (...c) => { e.className = l().filter(x => !c.includes(x)).join(" "); }, toggle: (c, on) => { const has = l().includes(c), want = on === undefined ? !has : !!on; e.className = l().filter(x => x !== c).concat(want ? c : []).join(" "); return want; } }; }
  get options() { return this.querySelectorAll("option"); } get selected() { const s = this.closest("select"); return s.options[s.selectedIndex] === this; } get defaultSelected() { return "selected" in this.at; } get text() { return this.textContent; }
  get selectedIndex() { return this._i ?? Math.max(0, this.options.findIndex(o => o.defaultSelected)); }
  get value() { if (this.tag === "select") { const o = this.options[this.selectedIndex]; return o ? o.value : ""; } if (this.tag === "option") return this.at.value ?? this.textContent; return this._v ?? this.defaultValue; }
  set value(v) { if (this.tag === "select") this._i = this.options.findIndex(o => o.value === String(v)); else this._v = String(v); } get defaultValue() { return this.tag === "textarea" ? this.textContent : this.at.value || ""; }
  get checked() { return this._c ?? "checked" in this.at; } set checked(v) { this._c = !!v; } get defaultChecked() { return "checked" in this.at; }
  get type() { return this.at.type || (this.tag === "button" ? "submit" : this.tag === "input" ? "text" : ""); } set type(v) { this.at.type = v; }
  get form() { return this.closest("form"); } get labels() { const l = this.closest("label"); return l ? [l] : []; } get control() { return this.querySelector("input, select, textarea"); }
  get isContentEditable() { return false; } get offsetParent() { return this.getClientRects().length ? this.parentElement : null; }
  getClientRects() { for (let n = this; n; n = n.parentElement) if (n.hidden) return []; return this.isConnected ? [this.getBoundingClientRect()] : []; }
  getBoundingClientRect() { return { top: 100, bottom: 140, left: 0, right: 0, width: 0, height: 0 }; }
  getContext() { return new Proxy(() => {}, { get: () => () => ({ addColorStop() {}, width: 0 }), set: () => true }); }
  get selectionStart() { return this._s ? this._s[0] : this.value.length; } get selectionEnd() { return this._s ? this._s[1] : this.value.length; } setSelectionRange(a, b) { this._s = [a, b]; }
  focus() { if (!this.disabled) doc.at = this; } blur() { if (doc.at === this) doc.at = null; } scrollIntoView() {} setPointerCapture() {} scrollTo() {}
  requestSubmit() { this.dispatchEvent(new Ev("submit", { bubbles: true })); }
  click() {
    if (this.disabled) return; if (/^(checkbox|radio)$/.test(this.at.type)) { this.checked = !this.checked; }
    const go = this.dispatchEvent(new Ev("click", { bubbles: true })); if (/^(checkbox|radio)$/.test(this.at.type)) this.dispatchEvent(new Ev("change", { bubbles: true }));
    if (go && this.tag === "button" && this.type === "submit" && this.form && this.isConnected) this.form.requestSubmit();
  }
}
for (const k of ["id", "title", "name", "placeholder", "htmlFor", "src_", "href", "min", "max"]) Object.defineProperty(El.prototype, k, { configurable: true, get() { return this.at[k] || ""; }, set(v) { this.at[k] = String(v); } });
for (const k of ["disabled", "hidden", "required"]) Object.defineProperty(El.prototype, k, { get() { return k in this.at; }, set(v) { if (v) this.at[k] = ""; else delete this.at[k]; } });
Object.defineProperty(El.prototype, "tabIndex", { get() { return 0; }, set() {} }); Object.defineProperty(El.prototype, "ariaLabel", { get() { return this.at["aria-label"]; } });

/** server(path, body or null) → an answer, [answer, status], or null for "no answer" */
exports.page = (html, server) => {
  globalThis.window = globalThis; globalThis.module = undefined; const w = new Target(); for (const k of ["addEventListener", "removeEventListener", "dispatchEvent"]) globalThis[k] = w[k].bind(w); globalThis.on = w.on;
  doc = new Target(); doc.documentElement = new El("html"); doc.body = new El("body"); doc.documentElement.append(doc.body); doc.hidden = false; doc.at = null; doc.body.innerHTML = html;
  Object.defineProperty(doc, "activeElement", { get: () => doc.at && doc.at.isConnected ? doc.at : doc.body });
  Object.assign(doc, { createElement: t => new El(t), getElementById: i => doc.documentElement.all.find(e => e.at.id === i) || null, querySelector: s => doc.documentElement.querySelector(s), querySelectorAll: s => doc.documentElement.querySelectorAll(s) });
  const eyes = new Map(), asked = [], lost = () => { throw new TypeError("Failed to fetch"); };
  const answer = async (p, body) => { asked.push(body === null ? p : [p, body]); const r = await server(p, body); if (r === null) lost(); const [d, s] = Array.isArray(r) ? r : [r, 200]; return { ok: s < 400, status: s, json: async () => JSON.parse(JSON.stringify(d)) }; };
  const set = o => { for (const [k, v] of Object.entries(o)) Object.defineProperty(globalThis, k, { value: v, configurable: true, writable: true }); };
  set({ document: doc, innerHeight: 900, innerWidth: 1536, devicePixelRatio: 1, Event: Ev, KeyboardEvent: Ev, CustomEvent: Ev, HTMLInputElement: El, HTMLTextAreaElement: El, Path2D: class {}, CSS: { escape: s => s }, location: { hostname: "127.0.0.1", search: "" },
    getComputedStyle: () => ({ visibility: "visible", getPropertyValue: () => "" }), matchMedia: () => ({ matches: false, addEventListener() {} }), requestAnimationFrame: () => 0, navigator: { clipboard: { writeText: async () => {} } },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} }, FormData: class { constructor(f) { this.f = f; } * [Symbol.iterator]() { for (const e of this.f.querySelectorAll("input, select, textarea")) if (e.at.name && (!/checkbox|radio/.test(e.type) || e.checked)) yield [e.at.name, e.value]; } },
    IntersectionObserver: class { constructor(f) { this.f = f; } observe(e) { setTimeout(() => this.f([{ isIntersecting: true, target: e }]), 0); } disconnect() {} }, ResizeObserver: class { observe() {} },
    fetch: (p, o) => answer(p, o && o.method === "POST" ? JSON.parse(o.body || "{}") : null),
    bucsOrder: async (p, b) => { try { const r = await answer(p, b || {}), d = await r.json(); return r.ok ? d : { ...d, ok: false }; } catch (e) { return { ok: false, error: "BUCS did not answer" }; } },
    logOrder: (_t, r) => !!r.ok, goSee() {}, many: (n, a, b) => `${n} ${n === 1 ? a : b || a + "s"}`, notes: [], orderNote: (a, b) => { notes.push([a, b]); }, note: (a, b) => { notes.push([a, b]); }, safeHttpUrl: u => u || null, logEvent() {},
    bucsLine: { watch: (p, _s, f) => { const l = eyes.get(p) || []; l.push(f); eyes.set(p, l); answer(p, null).then(async r => { if (l.includes(f)) f(await r.json(), r.status); }).catch(() => {}); return () => { l.splice(l.indexOf(f), 1); }; } } });
  return {
    asked, load: f => (0, eval)(fs.readFileSync(path.join(__dirname, "..", "static", f), "utf8")), key: (el, key) => { const e = new Ev("keydown", { bubbles: true, key }); el.dispatchEvent(e); return e; },
    push: (p, d, s = 200) => { for (const f of [...(eyes.get(p) || [])]) f(JSON.parse(JSON.stringify(d)), s); }, type: (el, t) => { el.focus(); el.value = t; el.dispatchEvent(new Ev("input", { bubbles: true })); },
  };
};
exports.wait = ms => new Promise(r => setTimeout(r, ms));
