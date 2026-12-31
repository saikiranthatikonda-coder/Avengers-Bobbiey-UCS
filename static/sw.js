/* v10.3 · MOBILE COMMAND's offline shell. It keeps the app's own page, letters and pictures, never an answer of /api: without the PC there is nothing to show. */
const NAME = "bucs-shell-11.1.0", SHELL = ["/static/icons/bucs-192.png"];
self.addEventListener("install", e => { e.waitUntil(caches.open(NAME).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener("activate", e => { e.waitUntil(caches.keys().then(k => Promise.all(k.filter(n => n !== NAME).map(n => caches.delete(n)))).then(() => self.clients.claim())); });
const AWAY = `<!DOCTYPE html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>BUCS</title><body style="margin:0;min-height:100vh;display:grid;place-content:center;justify-items:center;text-align:center;background:#02060d;color:#c8e6ff;font:17px system-ui;padding:24px"><img src="/static/icons/bucs-192.png" width="120" alt=""><h1 style="color:#00d9ff;letter-spacing:.2em;font-size:20px">BUCS</h1><p>Your PC does not answer. Check that it is on, BUCS runs, and Tailscale is connected on this phone.</p><button onclick="location.reload()" style="font:inherit;padding:14px 26px;border-radius:12px;border:1px solid #00d9ff;background:none;color:#00d9ff">TRY AGAIN</button>`;
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;
  if (e.request.mode === "navigate") e.respondWith(fetch(e.request).catch(() => new Response(AWAY, { headers: { "content-type": "text/html; charset=utf-8" } })));
  else if (SHELL.includes(u.pathname)) e.respondWith(caches.match(e.request).then(r => r || fetch(e.request)));
});
/* v11 · notifications (webpush.py). From iOS 18.4 the phone shows them by itself and this part is not asked; it is for iOS 16.4 to 18.3 and for Android's browsers.
   Every push is shown: Safari takes the permission away from a page that keeps one to itself. */
self.addEventListener("push", e => {
  let d = {}; try { d = e.data.json(); } catch (x) { /* then only that there is something */ }
  const n = d.notification || {}, count = Number(d.app_badge) || 0;
  e.waitUntil(Promise.all([self.registration.showNotification(String(n.title || "BUCS"), { body: String(n.body || ""), tag: String(n.tag || "bucs"), renotify: true, icon: SHELL[0], badge: SHELL[0], data: { url: String(n.navigate || "") } }),
    navigator.setAppBadge ? navigator.setAppBadge(count).catch(() => {}) : null]));
});
self.addEventListener("notificationclick", e => {
  e.notification.close(); let u; try { u = new URL(e.notification.data.url); } catch (x) { u = new URL("/m", location.origin); }
  if (u.origin !== location.origin) u = new URL("/m", location.origin);                        // never to another page, whatever the message says
  e.waitUntil(self.clients.matchAll({ type: "window" }).then(all => { const c = all.find(w => new URL(w.url).pathname === "/m"); if (!c) return self.clients.openWindow(u.href); c.postMessage({ open: u.hash.slice(1) }); return c.focus(); }));
});
