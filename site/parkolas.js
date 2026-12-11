// SPDX-License-Identifier: EUPL-1.2
// szentendrei.hu – parkolási zónák térképe. Adat: /api/v1/parkolasi-zonak.json (a rendelet 1. melléklete az
// OpenStreetMap utcáin, pipeline/parkolasi_zonak.py) és /api/v1/terkepalap.json (saját alaptérkép).
// Külső térképszolgáltató nincs: minden a saját tárhelyről jön. A színek a CSS-változókból (világos, sötét téma).
(() => {
  "use strict";
  const $ = (s) => document.getElementById(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const HONAPOK = ["január", "február", "március", "április", "május", "június", "július", "augusztus", "szeptember", "október", "november", "december"];
  const napHu = (d) => { const [e, h, n] = d.split("-").map(Number); return `${e}. ${HONAPOK[h - 1]} ${n}.`; };
  const TOLDALEK = {1: "jétől", 2: "ától", 3: "ától", 4: "étől", 5: "étől", 6: "ától", 7: "étől", 8: "ától", 9: "étől", 0: "étől"};
  const napTol = (d) => { const n = Number(d.split("-")[2]); return napHu(d).replace(/\.$/, "") + "-" + ({10: "étől", 20: "ától", 30: "ától"}[n] || TOLDALEK[n % 10]); };

  // zóna → színosztály (a CSS-ben: .z-vedett, .z-vedett2, .z-1 … .z-4) és a CSS-változó neve
  const osztaly = (z) => /II\. védett/.test(z) ? "vedett2" : /védett/.test(z) ? "vedett" : ({I: "1", II: "2", III: "3", IV: "4"}[z.match(/^[IV]+/)?.[0]] || "x");
  const szin = (z) => css(`--z-${osztaly(z)}`) || "#666";
  const romai = (z) => z.match(/^[IV]+/)?.[0] || "";

  let terkep, alap = [], zonaReteg, teruletReteg, cimkeReteg, nevek, pjelek, automatak, adat, aktiv = 0, hely = null;
  const index = {};

  function uzenet(sz) { const u = $("pUzenet"); u.textContent = sz || ""; u.hidden = !sz; }

  function alapterkep(ta) {
    alap.forEach((r) => r.remove());
    const pane = "alap";
    // Az alaptérkép vásznon (canvas) rajzolódik, a látható rész körül még két képernyőnyi ráhagyással: húzás közben
    // így a szomszédos részek is látszanak, és a város sok ezer épülete sem lassítja a böngészőt.
    const vaszon = L.canvas({pane, padding: 2});
    const stilus = {
      hatar: () => ({color: css("--t-hatar"), weight: 2, dashArray: "8 5", fill: false}),
      viz: () => ({stroke: false, fillColor: css("--t-viz"), fillOpacity: 1}),
      zold: () => ({stroke: false, fillColor: css("--t-zold"), fillOpacity: 1}),
      vasut: () => ({color: css("--t-vasut"), weight: 2, dashArray: "6 4"}),
      epulet: () => ({color: css("--t-epulet-vonal"), weight: 0.6, fillColor: css("--t-epulet"), fillOpacity: 1}),
      parkolo: () => ({color: css("--t-parkolo-vonal"), weight: 1, dashArray: "3 3", fillColor: css("--t-parkolo"), fillOpacity: 0.9})
    };
    const fv = (f) => ta.features.filter((x) => f(x.properties.f));
    const fo = (h) => ["primary", "secondary", "tertiary", "trunk"].includes(h);
    alap = [
      L.geoJSON({type: "FeatureCollection", features: fv((f) => stilus[f])}, {pane, renderer: vaszon, interactive: false, style: (x) => stilus[x.properties.f]()}),
      L.geoJSON({type: "FeatureCollection", features: fv((f) => f === "utca")}, {pane, renderer: vaszon, interactive: false, style: (x) => ({color: css("--surface"), weight: fo(x.properties.h) ? 7 : 4})}),
      L.geoJSON({type: "FeatureCollection", features: fv((f) => f === "utca")}, {pane, renderer: vaszon, interactive: false, style: (x) => ({color: css("--t-utca"), weight: fo(x.properties.h) ? 1.2 : 0.8})})
    ];
    alap.forEach((r) => r.addTo(terkep));
    // utcanevek: névenként a leghosszabb darab közepén, nagyobb nagyításnál
    const nevhely = {};
    for (const f of fv((x) => x === "utca")) {
      const c = f.geometry.coordinates, n = f.properties.n;
      if (!nevhely[n] || c.length > nevhely[n].length) nevhely[n] = c;
    }
    nevek = L.layerGroup(Object.entries(nevhely).map(([n, c]) => {
      const k = c[Math.floor(c.length / 2)];
      return L.tooltip({permanent: true, direction: "center", className: "p-unev", interactive: false}).setLatLng([k[1], k[0]]).setContent(esc(n));
    }));
    const fontos = (f) => f.properties.name || f.properties.fee === "yes";
    pjelek = L.layerGroup(fv((f) => f === "parkolo").filter(fontos).map((f) =>
      L.marker(L.geoJSON(f).getBounds().getCenter(), {keyboard: false, icon: L.divIcon({className: "", iconSize: null, html: '<span class="p-pjel">P</span>'})})
        .bindTooltip(esc(f.properties.name || "Parkoló") + (f.properties.fee === "yes" ? " – fizetős (OpenStreetMap)" : f.properties.fee === "no" ? " – ingyenes (OpenStreetMap)" : ""))));
    automatak = L.layerGroup(fv((f) => f === "automata").map((f) =>
      L.marker([f.geometry.coordinates[1], f.geometry.coordinates[0]], {keyboard: false, icon: L.divIcon({className: "", iconSize: null, html: '<span class="p-ajel"></span>'})})
        .bindTooltip("Parkolójegy-automata (OpenStreetMap)")));
    nagyitas();
  }

  function nagyitas() {
    if (!nevek) return;
    const z = terkep.getZoom();
    z >= 17 ? nevek.addTo(terkep) : nevek.remove();
    z >= 16 ? pjelek.addTo(terkep) : pjelek.remove();
    z >= 16 ? automatak.addTo(terkep) : automatak.remove();
    zonaReteg?.setStyle(stilus);
  }

  function stilus(f) {
    const p = f.properties;
    return {color: szin(p.zona), weight: terkep.getZoom() >= 17 ? 5 : 3, opacity: 0.95, lineCap: "round",
            dashArray: (p.egyeztetes || p.megjegyzes === "időkorlátos") ? "8 6" : null};
  }

  function felugro(r, p) {
    const leiras = r.info.zonak?.[p.zona] || "";
    const sor = p.sor.endsWith("sor") ? `mellékletének ${esc(p.sor)}a` : `mellékletének ${esc(p.sor)}. pontja`;
    return `<span class="p-zjel z-${osztaly(p.zona)}">${esc(p.zona)}</span><br><b>${esc(p.hely)}</b><br>${esc(leiras)}` +
      (p.megjegyzes ? `<br>Megjegyzés: ${esc(p.megjegyzes)}${p.megjegyzes === "időkorlátos" ? " (díjfizetés 6:30–9 óráig)" : ""}` : "") +
      `<br><small>A ${esc(r.rendelet)} rendelet ${sor}: „${esc(p.szoveg)}”` + (p.egyeztetes ? `<br>Névegyeztetés: ${esc(p.egyeztetes)}` : "") +
      `<br><a href="${esc(r.forras)}">A rendelet szövege</a></small>`;
  }

  function rajzol() {
    const r = adat.rendeletek[aktiv];
    [zonaReteg, teruletReteg, cimkeReteg].forEach((x) => x?.remove());
    Object.keys(index).forEach((k) => delete index[k]);
    const sorrend = (z) => /védett/.test(z) ? 0 : 1;
    teruletReteg = L.geoJSON({type: "FeatureCollection", features: [...r.teruletek.features].sort((a, b) => sorrend(a.properties.zona) - sorrend(b.properties.zona))},
      {interactive: false, style: (f) => ({color: szin(f.properties.zona), weight: 2, opacity: 0.9, fillColor: szin(f.properties.zona),
        fillOpacity: /védett/.test(f.properties.zona) ? 0.28 : 0.38})}).addTo(terkep);
    cimkeReteg = L.layerGroup(r.teruletek.features.flatMap((f) => {
      const poli = f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
      return poli.filter((p) => p[0].length > 12).slice(0, 3).map((p) => L.marker(
        L.polygon(p[0].map(([x, y]) => [y, x])).getBounds().getCenter(),
        {interactive: false, keyboard: false, icon: L.divIcon({className: "", iconSize: null, html: `<span class="p-zcimke z-${osztaly(f.properties.zona)}">${esc(romai(f.properties.zona))}</span>`})}));
    })).addTo(terkep);
    zonaReteg = L.geoJSON(r, {style: stilus, onEachFeature: (f, l) => {
      l.bindPopup(() => felugro(r, f.properties));
      l.bindTooltip(esc(f.properties.hely), {sticky: true});
      (index[f.properties.hely] ||= []).push(l);
    }}).addTo(terkep);

    $("pUtcalista").innerHTML = Object.keys(index).sort((a, b) => a.localeCompare(b, "hu")).map((n) => `<option value="${esc(n)}">`).join("");
    $("pAlcim").textContent = r.mettol
      ? `A ${r.rendelet} rendelet szerint, ${napTol(r.mettol)}. ${r.info.ido || ""}`
      : `A ma érvényes rend: a ${r.rendelet} rendelet. ${r.info.ido || ""}`;
    const zonak = Object.entries(r.info.zonak || {}).filter(([z]) => r.features.some((f) => f.properties.zona === z) || r.kezi.some((k) => k.zona === z));
    $("pJelmagyarazat").innerHTML = zonak.map(([z, l]) => `<div class="p-jm-elem"><i class="z-${osztaly(z)}"></i><div><b>${esc(z)}</b><span>${esc(l)}</span></div></div>`).join("") +
      `<div class="p-jm-elem"><i class="p-jm-p">P</i><div><b>P, kék pont</b><span>parkoló és parkolójegy-automata az OpenStreetMap szerint (nagyobb nagyításnál)</span></div></div>` +
      `<div class="p-jm-elem"><i class="p-jm-szagg"></i><div><b>Szaggatott utca</b><span>időkorlátos utca, vagy a név a térképen eltér a rendeletétől (ellenőrizendő). Az utcára kattintva: a rendelet sora.</span></div></div>`;
    $("pFigyelmeztetes").innerHTML = `<b>Tájékoztató térkép.</b> A zónákat a rendelet szövegéből gép rajzolta az OpenStreetMap utcáira; ` +
      `az irányadó a rendelet (${esc(r.info.forras || r.rendelet)}) és a helyszíni tábla. Ami nincs a térképen, az nem feltétlenül ingyenes: lásd lent a még nem ábrázolt tételeket.`;
    const kezi = $("pKezi");
    kezi.querySelector("summary").textContent = `A térképen még nem ábrázolt tételek (${r.kezi.length})`;
    kezi.querySelector("ul").innerHTML = r.kezi.map((k) => `<li><b>${esc(k.zona)}</b>: ${esc(k.hely || k.szoveg)} <small>– ${esc(k.ok)}</small></li>`).join("");
    // változások: az utolsó (újabb) rendeletben díjköteles, az elsőben nem
    const v = $("pValtozas");
    const tobb = adat.rendeletek.length > 1;
    v.hidden = !(tobb && aktiv === adat.rendeletek.length - 1);
    if (tobb) {
      const regi = new Set(adat.rendeletek[0].features.map((f) => f.properties.hely));
      const uj = [...new Set(r.features.map((f) => f.properties.hely))].filter((n) => n && !regi.has(n)).sort((a, b) => a.localeCompare(b, "hu"));
      v.querySelector("summary").textContent = `${r.mettol ? napTol(r.mettol)[0].toUpperCase() + napTol(r.mettol).slice(1) : "Az új rendelet szerint"} új díjköteles közterületek (${uj.length})`;
      v.querySelector("ul").innerHTML = uj.map((n) => `<li><a href="#" data-utca="${esc(n)}">${esc(n)}</a></li>`).join("");
    }
  }

  function kapcsolo() {
    const k = $("pKapcsolo");
    k.hidden = adat.rendeletek.length < 2;
    k.innerHTML = adat.rendeletek.map((r, i) => `<button type="button" data-i="${i}" aria-pressed="${i === aktiv}">${r.mettol ? esc(napTol(r.mettol)) : "Ma"} <small>(${esc(r.rendelet)})</small></button>`).join("");
    k.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
      aktiv = Number(b.dataset.i);
      k.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", x === b ? "true" : "false"));
      rajzol();
    }));
  }

  function mutat(nev) {
    const kulcs = Object.keys(index).find((k) => k.toLowerCase() === nev.toLowerCase()) || Object.keys(index).find((k) => k.toLowerCase().startsWith(nev.toLowerCase()));
    if (!nev || !kulcs) {
      uzenet(nev ? `„${nev}” a térkép szerint nem díjköteles terület, vagy még nincs ábrázolva – nézze meg a lenti, még nem ábrázolt tételeket is.` : "");
      return;
    }
    uzenet("");
    terkep.fitBounds(L.featureGroup(index[kulcs]).getBounds(), {maxZoom: 18, padding: [40, 40]});
    index[kulcs][0].openPopup();
  }

  async function indit() {
    if (!window.L || !$("pTerkep")) return;
    // Görgetéskor az oldal görögjön, ne a térkép nagyítson: az egérgörgős nagyítás csak a térképre kattintás után él,
    // és kikapcsol, ha az egér elhagyja a térképet.
    terkep = L.map("pTerkep", {zoomControl: true, scrollWheelZoom: false, minZoom: 12,
                               renderer: L.svg({padding: 1})}).setView([47.6655, 19.077], 16);
    terkep.on("click focus", () => terkep.scrollWheelZoom.enable());
    terkep.on("mouseout blur", () => terkep.scrollWheelZoom.disable());
    terkep.attributionControl.setPrefix(false).addAttribution('© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>');
    terkep.createPane("alap").style.zIndex = 250;
    terkep.on("zoomend", nagyitas);
    terkep.on("locationfound", (e) => {
      // A város határán kívül a térkép üres lenne: ilyenkor a városon maradunk, és szólunk.
      const keret = terkep.options.maxBounds;
      if (keret && !keret.contains(e.latlng)) {
        const km = Math.round(terkep.getCenter().distanceTo(e.latlng) / 1000);
        uzenet(`Ön most nem Szentendrén van (kb. ${km.toLocaleString("hu-HU")} km-re), ezért a térkép a várost mutatja tovább. Utcát a keresővel is kereshet.`);
        return;
      }
      uzenet("");
      hely?.remove();
      hely = L.circleMarker(e.latlng, {radius: 8, color: "#fff", weight: 3, fillColor: css("--danube"), fillOpacity: 1}).addTo(terkep);
      terkep.setView(e.latlng, Math.max(terkep.getZoom(), 17));
    });
    terkep.on("locationerror", () => uzenet("A helyzetét nem sikerült lekérni (a böngésző engedélye kell hozzá)."));
    try {
      const [z, ta] = await Promise.all(["/api/v1/parkolasi-zonak.json", "/api/v1/terkepalap.json"].map((u) => fetch(u, {cache: "no-cache"}).then((r) => { if (!r.ok) throw new Error(u); return r.json(); })));
      adat = z;
      aktiv = adat.rendeletek.length - 1;  // alapból a legújabb (a kihirdetett új rendelet)
      if (ta.keret) {  // a város határán túlra ne lehessen elkalandozni (egy kis ráhagyással)
        const [ny, d, k, e] = ta.keret;
        terkep.setMaxBounds(L.latLngBounds([d, ny], [e, k]).pad(0.15));
      }
      alapterkep(ta);
      kapcsolo();
      rajzol();
      // téma váltásakor (Megjelenés menü) újraszínezés
      new MutationObserver(() => { alapterkep(ta); rajzol(); }).observe(document.documentElement, {attributes: true, attributeFilter: ["data-theme"]});
      const q = new URLSearchParams(location.search).get("utca");  // közvetlen link: /parkolas?utca=Bükkös part
      if (q) { $("pUtca").value = q; mutat(q); }
    } catch (e) {
      $("pAlcim").textContent = "A térkép adatai most nem tölthetők be. Kérjük, próbálja újra később.";
    }
    $("pKereso").addEventListener("submit", (e) => { e.preventDefault(); mutat($("pUtca").value.trim()); });
    $("pValtozas").addEventListener("click", (e) => { const a = e.target.closest("a[data-utca]"); if (a) { e.preventDefault(); mutat(a.dataset.utca); } });
    $("pHol").addEventListener("click", () => terkep.locate({setView: false, maxZoom: 18}));
  }
  document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", indit) : indit();
})();
