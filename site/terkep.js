// SPDX-License-Identifier: EUPL-1.2
// szentendrei.hu – közös térképalap a térképes oldalaknak (Leaflet a saját tárhelyről, /api/v1/terkepalap.json).
// Külső térképszolgáltató nincs. A színek a CSS-változókból jönnek (világos, sötét, nagy kontrasztú téma).
// Használat: const t = SzTerkep.uj("elemId"); SzTerkep.alap(t, terkepalap); – a téma váltásakor újra kell hívni.
(() => {
  "use strict";
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const HONAPOK = ["január", "február", "március", "április", "május", "június", "július", "augusztus", "szeptember", "október", "november", "december"];

  /** Új térkép a megadott elemben: az egérgörgő csak rákattintás után nagyít (különben az oldal görög). */
  function uj(elemId, {kozep = [47.6655, 19.077], nagyitas = 15} = {}) {
    const terkep = L.map(elemId, {zoomControl: true, scrollWheelZoom: false, minZoom: 12, renderer: L.svg({padding: 1})})
      .setView(kozep, nagyitas);
    terkep.on("click focus", () => terkep.scrollWheelZoom.enable());
    terkep.on("mouseout blur", () => terkep.scrollWheelZoom.disable());
    terkep.attributionControl.setPrefix(false).addAttribution('© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>');
    terkep.createPane("alap").style.zIndex = 250;
    terkep._sz = {retegek: [], nevek: null};
    terkep.on("zoomend", () => nevekMutat(terkep));
    return terkep;
  }

  /** Az alaptérkép (víz, zöld, épületek, vasút, utcák, városhatár, utcanevek) vásznon, ráhagyással rajzolva. */
  function alap(terkep, ta) {
    const sz = terkep._sz;
    sz.retegek.forEach((r) => r.remove());
    sz.nevek?.remove();
    const pane = "alap", vaszon = L.canvas({pane, padding: 2});
    const stilus = {
      hatar: () => ({color: css("--t-hatar"), weight: 2, dashArray: "8 5", fill: false}),
      viz: () => ({stroke: false, fillColor: css("--t-viz"), fillOpacity: 1}),
      zold: () => ({stroke: false, fillColor: css("--t-zold"), fillOpacity: 1}),
      vasut: () => ({color: css("--t-vasut"), weight: 2, dashArray: "6 4"}),
      epulet: () => ({color: css("--t-epulet-vonal"), weight: 0.6, fillColor: css("--t-epulet"), fillOpacity: 1}),
      parkolo: () => ({color: css("--t-parkolo-vonal"), weight: 0.6, fillColor: css("--t-parkolo"), fillOpacity: 0.6})
    };
    const fv = (f) => ({type: "FeatureCollection", features: ta.features.filter((x) => f(x.properties.f))});
    const fo = (h) => ["primary", "secondary", "tertiary", "trunk"].includes(h);
    sz.retegek = [
      L.geoJSON(fv((f) => stilus[f]), {pane, renderer: vaszon, interactive: false, style: (x) => stilus[x.properties.f]()}),
      L.geoJSON(fv((f) => f === "utca"), {pane, renderer: vaszon, interactive: false, style: (x) => ({color: css("--surface"), weight: fo(x.properties.h) ? 7 : 4})}),
      L.geoJSON(fv((f) => f === "utca"), {pane, renderer: vaszon, interactive: false, style: (x) => ({color: css("--t-utca"), weight: fo(x.properties.h) ? 1.2 : 0.8})})
    ];
    sz.retegek.forEach((r) => r.addTo(terkep));
    const nevhely = {};
    for (const f of fv((x) => x === "utca").features) {
      const c = f.geometry.coordinates, n = f.properties.n;
      if (!nevhely[n] || c.length > nevhely[n].length) nevhely[n] = c;
    }
    sz.nevek = L.layerGroup(Object.entries(nevhely).map(([n, c]) => {
      const k = c[Math.floor(c.length / 2)];
      return L.tooltip({permanent: true, direction: "center", className: "p-unev", interactive: false}).setLatLng([k[1], k[0]]).setContent(esc(n));
    }));
    if (ta.keret) {  // a város határán túlra ne lehessen elkalandozni (egy kis ráhagyással)
      const [ny, d, k, e] = ta.keret;
      terkep.setMaxBounds(L.latLngBounds([d, ny], [e, k]).pad(0.15));
    }
    nevekMutat(terkep);
  }

  function nevekMutat(terkep) {
    const n = terkep._sz?.nevek;
    if (n) terkep.getZoom() >= 17 ? n.addTo(terkep) : n.remove();
  }

  /** „Hol vagyok?”: a böngésző helymeghatározása, kék ponttal. uzenet(): tájékoztatás, ha nem sikerült, vagy ha a
   *  látogató nem Szentendrén van – ilyenkor a térkép a városon marad (a város határán kívül üres lenne). */
  function helymeghatarozas(terkep, uzenet) {
    let pont = null;
    terkep.on("locationfound", (e) => {
      const keret = terkep.options.maxBounds;
      if (keret && !keret.contains(e.latlng)) {
        const km = Math.round(terkep.getCenter().distanceTo(e.latlng) / 1000);
        uzenet(`Ön most nem Szentendrén van (kb. ${km.toLocaleString("hu-HU")} km-re), ezért a térkép a várost mutatja tovább. Utcát a keresővel is kereshet.`);
        return;
      }
      uzenet("");
      pont?.remove();
      pont = L.circleMarker(e.latlng, {radius: 8, color: "#fff", weight: 3, fillColor: css("--danube"), fillOpacity: 1}).addTo(terkep);
      terkep.setView(e.latlng, Math.max(terkep.getZoom(), 17));
    });
    terkep.on("locationerror", () => uzenet("A helyzetét nem sikerült lekérni (a böngésző engedélye kell hozzá)."));
    return () => terkep.locate({setView: false, maxZoom: 18});
  }

  /** Téma váltásakor (Megjelenés menü) újraszínezés. */
  const temaValtas = (fv) => new MutationObserver(fv).observe(document.documentElement, {attributes: true, attributeFilter: ["data-theme"]});

  const json = (urlek) => Promise.all(urlek.map((u) => fetch(u, {cache: "no-cache"}).then((r) => { if (!r.ok) throw new Error(u); return r.json(); })));

  window.SzTerkep = {uj, alap, helymeghatarozas, temaValtas, json, esc, css, HONAPOK};
})();
