// SPDX-License-Identifier: EUPL-1.2
// A szentendrei API webapp service workere: a héj (oldal, stílus, betűk, térképkönyvtár) a telefonon marad, így az app
// net nélkül is megnyílik; a feladatlista és a térképalap mindig a hálózatról jön, ha van net, különben az utoljára
// letöltött változat. A beküldést (POST) nem érinti. Új változat: a VALTOZAT átírása.
const VALTOZAT = "szentendrei-app-1";
const HEJ = [
  "/app/", "/app/app.css", "/app/javito.js", "/app/tema.js", "/app/manifest.webmanifest", "/app/ikon-192.png",
  "/style.css", "/favicon.svg", "/vendor/leaflet-1.9.4/leaflet.css", "/vendor/leaflet-1.9.4/leaflet.js",
  "/fonts/public-sans-latin-400-normal.woff2", "/fonts/public-sans-latin-ext-400-normal.woff2",
  "/fonts/public-sans-latin-600-normal.woff2", "/fonts/public-sans-latin-ext-600-normal.woff2",
  "/fonts/public-sans-latin-700-normal.woff2", "/fonts/public-sans-latin-ext-700-normal.woff2",
  "/fonts/bricolage-grotesque-latin-700-normal.woff2", "/fonts/bricolage-grotesque-latin-ext-700-normal.woff2",
];
const ADAT = ["/api/v1/feladatok.json", "/api/v1/terkepalap.json"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(VALTOZAT).then((c) => c.addAll(HEJ.map((u) => new Request(u, {cache: "reload"})))
    // a feladatlista és a térképalap is, hogy az első megnyitás után net nélkül is legyen mit mutatni (ha nem sikerül, nem baj)
    .then(() => Promise.all(ADAT.map((u) => c.add(new Request(u, {cache: "reload"})).catch(() => {})))))
    .then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((k) => Promise.all(k.filter((n) => n.startsWith("szentendrei-app-") && n !== VALTOZAT).map((n) => caches.delete(n))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;
  if (ADAT.includes(u.pathname) || u.pathname.startsWith("/app/")) {
    // hálózat először (friss feladatok és friss app), siker esetén elmentjük; net nélkül a mentett változat
    e.respondWith(fetch(e.request).then((v) => {
      if (v.ok) { const masolat = v.clone(); caches.open(VALTOZAT).then((c) => c.put(e.request, masolat)); }
      return v;
    }).catch(() => caches.match(e.request, {ignoreSearch: true}).then((v) => v || (e.request.mode === "navigate" ? caches.match("/app/") : v))));
    return;
  }
  if (HEJ.includes(u.pathname)) {
    // a közös stílus, betűk, térképkönyvtár: a mentett változat azonnal, a háttérben frissítve
    e.respondWith(caches.match(e.request).then((mentett) => {
      const friss = fetch(e.request).then((v) => { if (v.ok) { const k = v.clone(); caches.open(VALTOZAT).then((c) => c.put(e.request, k)); } return v; });
      if (mentett) { e.waitUntil(friss.catch(() => {})); return mentett; }
      return friss;
    }));
  }
});
