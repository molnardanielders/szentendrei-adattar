// SPDX-License-Identifier: EUPL-1.2
// szentendrei API webapp – javítási feladatok séta közben, kártyánként.
// Adat: /api/v1/feladatok.json (pipeline/feladatok.py) és a térképalap (/api/v1/terkepalap.json).
// Beküldés: POST /api/v1/javaslat (ugyanaz, mint a /javitas oldalon), „honnan: app” jelöléssel; a szerver e-mailben
// továbbítja, nem tárolja. A látogató helyét csak a telefon használja (a legközelebbi feladat kiválasztásához),
// a szerverre nem küldjük el. Hogy mit végzett el, és a net nélkül beküldött, még el nem ment javaslatokat a telefon
// jegyzi meg (localStorage). Külső szolgáltató nincs.
(() => {
  "use strict";
  const $ = (s) => document.getElementById(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const SZENTENDRE = [47.6655, 19.077];
  const KOZEL_M = 1000;
  const ALLAPOT_KULCS = "szentendrei-app-allapot", KIMENO_KULCS = "szentendrei-app-kimeno";

  // --- a telefon emlékezete ---------------------------------------------------------------------------------------
  const olvas = (k, alap) => { try { return JSON.parse(localStorage.getItem(k)) ?? alap; } catch (e) { return alap; } };
  const ir = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch (e) { return false; /* privát mód vagy betelt */ } };
  let allapot = olvas(ALLAPOT_KULCS, {});          // {id: {a: "kuldve" | "var" | "kihagyva", t: időbélyeg}}
  let kimeno = olvas(KIMENO_KULCS, []);            // a még el nem ment javaslatok (net nélkül vagy korlát miatt)
  const jelol = (id, a) => { allapot[id] = {a, t: Date.now()}; ir(ALLAPOT_KULCS, allapot); };
  const allapotOf = (id) => allapot[id]?.a || "";

  let feladatok = [], hely = null, figyelo = null, aktualis = null, megnyitva = 0, jeloltPont = null, szuro = "hatra";

  // --- távolság és irány ------------------------------------------------------------------------------------------
  const tav = (a, b) => {
    const r = Math.PI / 180, dlat = (b[0] - a[0]) * r, dlon = (b[1] - a[1]) * r;
    const h = Math.sin(dlat / 2) ** 2 + Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin(dlon / 2) ** 2;
    return 2 * 6371000 * Math.asin(Math.sqrt(h));
  };
  const IRANYOK = ["északra", "északkeletre", "keletre", "délkeletre", "délre", "délnyugatra", "nyugatra", "északnyugatra"];
  const irany = (a, b) => {
    const r = Math.PI / 180, y = Math.sin((b[1] - a[1]) * r) * Math.cos(b[0] * r);
    const x = Math.cos(a[0] * r) * Math.sin(b[0] * r) - Math.sin(a[0] * r) * Math.cos(b[0] * r) * Math.cos((b[1] - a[1]) * r);
    return IRANYOK[Math.round(((Math.atan2(y, x) / r) + 360) % 360 / 45) % 8];
  };
  const tavSzoveg = (m) => m < 1000 ? `${Math.max(10, Math.round(m / 10) * 10)} m` : `${(m / 1000).toFixed(1).replace(".", ",")} km`;
  const tavolsag = (f) => (hely && f.pont ? tav([hely.lat, hely.lon], f.pont) : Infinity);
  const hatravan = (f) => !["kuldve", "var", "kihagyva"].includes(allapotOf(f.id));

  // --- helymeghatározás: csak a telefonon -------------------------------------------------------------------------
  function helyJelzes(szoveg, be) { const e = $("helyJel"); e.textContent = szoveg; e.classList.toggle("on", !!be); }
  function helyKell() {
    return new Promise((ok) => {
      if (!("geolocation" in navigator)) { helyJelzes("Nincs helymeghatározás"); ok(null); return; }
      if (hely && Date.now() - hely.t < 60000) { ok(hely); return; }
      helyJelzes("Hely keresése…");
      let kesz = false;
      const vege = (h) => { if (!kesz) { kesz = true; ok(h); } };
      navigator.geolocation.getCurrentPosition((p) => { frissHely(p); vege(hely); }, (e) => {
        helyJelzes(e.code === 1 ? "Hely: nincs engedélyezve" : "A hely most nem érhető el");
        vege(null);
      }, {enableHighAccuracy: true, timeout: 20000, maximumAge: 30000});
      if (figyelo === null) figyelo = navigator.geolocation.watchPosition(frissHely, () => {}, {enableHighAccuracy: true, maximumAge: 15000});
    });
  }
  function frissHely(p) {
    hely = {lat: p.coords.latitude, lon: p.coords.longitude, pontossag: p.coords.accuracy, t: Date.now()};
    helyJelzes(`Hely: ±${Math.round(hely.pontossag)} m`, true);
    if (aktualis && !$("nezetFeladat").hidden) { tavKiir(); helyRajz(); }
    if (!$("nezetKezdo").hidden) szamlaloKiir();
  }

  // --- nézetek (a hash a telefon Vissza gombjához) ----------------------------------------------------------------
  function mutat(nezet) {
    for (const n of ["nezetKezdo", "nezetFeladat", "nezetLista"]) $(n).hidden = n !== nezet;
    $("vissza").hidden = nezet === "nezetKezdo";
    window.scrollTo(0, 0);
  }
  function utvonal() {
    const h = location.hash;
    if (h.startsWith("#f-")) {
      const f = feladatok.find((x) => x.id === decodeURIComponent(h.slice(3)));
      if (f) { feladatMutat(f); return; }
    }
    if (h === "#lista") { listaMutat(); return; }
    mutat("nezetKezdo");
    szamlaloKiir();
  }
  const megy = (hash) => { if (location.hash === hash) utvonal(); else location.hash = hash; };

  // --- kezdőképernyő ----------------------------------------------------------------------------------------------
  function szamlaloKiir() {
    const e = $("szamlalo");
    if (!feladatok.length) return;
    const hatra = feladatok.filter(hatravan), kesz = feladatok.length - hatra.length;
    const kozel = hely ? hatra.filter((f) => tavolsag(f) <= KOZEL_M).length : null;
    const sajat = Object.values(allapot).filter((x) => x.a === "kuldve" || x.a === "var").length;
    e.innerHTML = `<b>${hatra.length}</b> feladat vár${kozel !== null ? `, ebből <b>${kozel}</b> egy kilométeren belül` : ""}.`
      + `<br>Ezen a telefonon eddig ${sajat} javaslatot küldött be${kimeno.length ? ` (${kimeno.length} még küldésre vár)` : ""}.`
      + `<div class="a-sav-kesz" role="img" aria-label="${kesz} / ${feladatok.length} kész"><i></i></div>`;
    e.querySelector(".a-sav-kesz i").style.width = `${Math.round(100 * kesz / feladatok.length)}%`;
  }
  async function kozeli() {
    const h = await helyKell();
    const jeloltek = feladatok.filter(hatravan);
    if (!jeloltek.length) { megy("#lista"); return; }
    if (!h) { megy("#lista"); $("listaMegj").textContent = "A helyét most nem ismerjük, ezért név szerint soroltuk a feladatokat. Válasszon egyet!"; return; }
    const kovetkezo = jeloltek.filter((f) => f.pont).sort((a, b) => tavolsag(a) - tavolsag(b))[0] || jeloltek[0];
    megy(`#f-${encodeURIComponent(kovetkezo.id)}`);
  }

  // --- térkép: egy térkép az egész appban, a feladatok rétege cserélődik ------------------------------------------
  let m = null, alapKesz = false, reteg = null, helyReteg = null, pontJel = null;
  function terkepKell() {
    if (m) { setTimeout(() => m.invalidateSize(), 0); return m; }
    m = L.map("terkep", {minZoom: 12, maxZoom: 19, zoomControl: true, tap: true});
    m.attributionControl.setPrefix(false).addAttribution('© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>');
    m.createPane("alap").style.zIndex = 250;
    m.setView(SZENTENDRE, 14);
    m.on("click", (e) => {
      jeloltPont = [Number(e.latlng.lat.toFixed(6)), Number(e.latlng.lng.toFixed(6))];
      pontJel?.remove();
      pontJel = L.circleMarker(e.latlng, {radius: 10, color: "#fff", weight: 3, fillColor: css("--j-pont"), fillOpacity: 1}).addTo(m)
        .bindTooltip("Az Ön jelölése", {direction: "top"}).openTooltip();
      $("pontJel").textContent = "Megjelölte a helyét. Ha máshol van, koppintson oda.";
      $("pontJel").classList.add("van");
    });
    fetch("/api/v1/terkepalap.json").then((r) => (r.ok ? r.json() : Promise.reject())).then((ta) => { alapterkep(ta); alapKesz = true; })
      .catch(() => { /* alaptérkép nélkül is használható: a feladat vonalai látszanak */ });
    return m;
  }
  function alapterkep(ta) {
    const vaszon = L.canvas({padding: 0.5, pane: "alap"});
    const st = {
      viz: () => ({stroke: false, fillColor: css("--t-viz"), fillOpacity: 1}),
      zold: () => ({stroke: false, fillColor: css("--t-zold"), fillOpacity: 1}),
      vasut: () => ({color: css("--t-vasut"), weight: 2, dashArray: "6 4"}),
      epulet: () => ({color: css("--t-epulet-vonal"), weight: 0.6, fillColor: css("--t-epulet"), fillOpacity: 1}),
      parkolo: () => ({color: css("--t-parkolo-vonal"), weight: 1, dashArray: "3 3", fillColor: css("--t-parkolo"), fillOpacity: 0.9}),
    };
    const fo = (h) => ["primary", "secondary", "tertiary", "trunk"].includes(h);
    const utcak = ta.features.filter((f) => f.properties.f === "utca");
    const opt = {renderer: vaszon, pane: "alap", interactive: false};
    L.geoJSON({type: "FeatureCollection", features: ta.features.filter((f) => st[f.properties.f])}, {...opt, style: (f) => st[f.properties.f]()}).addTo(m);
    L.geoJSON({type: "FeatureCollection", features: utcak}, {...opt, style: (f) => ({color: css("--surface"), weight: fo(f.properties.h) ? 9 : 6})}).addTo(m);
    L.geoJSON({type: "FeatureCollection", features: utcak}, {...opt, style: (f) => ({color: css("--t-utca"), weight: fo(f.properties.h) ? 1.4 : 1})}).addTo(m);
    const helyek = {};
    for (const f of utcak) { const c = f.geometry.coordinates; if (!helyek[f.properties.n] || c.length > helyek[f.properties.n].length) helyek[f.properties.n] = c; }
    const nevek = L.layerGroup(Object.entries(helyek).filter(([n]) => n).map(([n, c]) => { const k = c[Math.floor(c.length / 2)];
      return L.tooltip({permanent: true, direction: "center", className: "p-unev", interactive: false}).setLatLng([k[1], k[0]]).setContent(esc(n)); }));
    const kell = () => (m.getZoom() >= 16 ? nevek.addTo(m) : nevek.remove());
    m.on("zoomend", kell);
    kell();
  }
  function feladatRajz(f) {
    reteg?.remove();
    pontJel?.remove(); pontJel = null;
    reteg = L.featureGroup().addTo(m);
    const g = L.geoJSON({type: "FeatureCollection", features: f.jeloltek || []}, {style: (x) => {
      const tip = x.properties.tipus, szin = css(`--j-${tip}`) || "#555";
      return {color: szin, weight: tip === "fo" ? 7 : 5, opacity: 0.95, dashArray: tip === "alt" ? "8 6" : null, fillColor: szin, fillOpacity: tip === "fo" ? 0.4 : 0.2};
    }, onEachFeature: (x, l) => l.bindTooltip(esc(x.properties.cim))}).addTo(reteg);
    if (f.kornyek) L.circle(f.kornyek, {radius: 300, color: css("--j-fo"), weight: 1.5, dashArray: "4 4", fill: false, interactive: false}).addTo(reteg);
    let b = (f.jeloltek || []).length ? g.getBounds() : null;
    if (f.kornyek) b = b ? b.extend(L.latLng(f.kornyek).toBounds(600)) : L.latLng(f.kornyek).toBounds(600);
    if (!b && f.pont) b = L.latLng(f.pont).toBounds(400);
    if (hely && f.pont && tavolsag(f) < 700) (b = b || L.latLng(f.pont).toBounds(400)).extend([hely.lat, hely.lon]);
    if (b) m.fitBounds(b.pad(0.25), {maxZoom: 18}); else m.setView(SZENTENDRE, 14);
    helyRajz();
  }
  function helyRajz() {
    if (!m || !hely) return;
    helyReteg?.remove();
    helyReteg = L.layerGroup([
      L.circle([hely.lat, hely.lon], {radius: Math.min(hely.pontossag, 200), stroke: false, fillColor: "#2E8B57", fillOpacity: 0.15, interactive: false}),
      L.circleMarker([hely.lat, hely.lon], {radius: 7, color: "#fff", weight: 2.5, fillColor: "#2E8B57", fillOpacity: 1, interactive: false}),
    ]).addTo(m);
  }

  // --- egy feladat ------------------------------------------------------------------------------------------------
  function tavKiir() {
    const e = $("fTav");
    if (!aktualis?.pont) { e.textContent = ""; return; }
    const ut = /android/i.test(navigator.userAgent) ? `geo:${aktualis.pont[0]},${aktualis.pont[1]}?q=${aktualis.pont[0]},${aktualis.pont[1]}`
      : /iphone|ipad/i.test(navigator.userAgent) ? `https://maps.apple.com/?daddr=${aktualis.pont[0]},${aktualis.pont[1]}&dirflg=w`
        : `https://www.openstreetmap.org/?mlat=${aktualis.pont[0]}&mlon=${aktualis.pont[1]}#map=18/${aktualis.pont[0]}/${aktualis.pont[1]}`;
    const t = hely ? `Kb. ${tavSzoveg(tavolsag(aktualis))}-re, ${irany([hely.lat, hely.lon], aktualis.pont)}. ` : "";
    e.innerHTML = `${esc(t)}<a href="${esc(ut)}">Megnyitás a térképalkalmazásban</a>`;
  }
  function feladatMutat(f) {
    aktualis = f;
    megnyitva = Date.now();
    jeloltPont = null;
    mutat("nezetFeladat");
    $("fTipus").textContent = f.tipus === "parkolas" ? "Parkolási zónatérkép" : "Közterületnév";
    $("fCim").textContent = f.cim;
    const linkek = (f.forrasok || []).filter((h) => h.url).slice(0, 3);
    $("fHol").innerHTML = `Hol szerepel: ${esc(f.hol)}${linkek.length ? " – " + linkek.map((h, i) => `<a href="${esc(h.url)}">${i ? `${i + 1}. forrás` : "megnézem"}</a>`).join(", ") : ""}`;
    $("fKerdes").textContent = f.kerdes;
    $("fValaszKerdes").textContent = f.valaszkerdes || "Mit tud róla?";
    $("fLehetosegek").innerHTML = f.lehetosegek.map((l) => `<label class="a-lehetoseg"><input type="radio" name="valasz" value="${esc(l)}"><span>${esc(l)}</span></label>`).join("");
    const jm = [];
    const tipusok = new Set((f.jeloltek || []).map((j) => j.properties.tipus));
    if (tipusok.has("fo")) jm.push('<li><i class="j-fo"></i>ide tettük</li>');
    if (tipusok.has("alt")) jm.push(`<li><i class="j-alt"></i>${f.tipus === "nev" ? "hasonló nevű létező utca" : "másik lehetőség"}</li>`);
    if (tipusok.has("hatar")) jm.push('<li><i class="j-hatar"></i>a szakasz határa</li>');
    if (f.kornyek) jm.push('<li><i class="j-kor"></i>a forrás szerinti környék</li>');
    if (hely) jm.push('<li><i class="j-te"></i>Ön itt van</li>');
    $("fJelmagy").innerHTML = jm.join("");
    $("urlap").reset();
    fotokTorol();
    $("urlap").hidden = false;
    $("kesz").hidden = true;
    $("allapot").textContent = ""; $("allapot").classList.remove("hiba");
    $("kuldGomb").disabled = false;
    $("pontJel").textContent = "Ha tudja, hol van, koppintson a helyére a térképen."; $("pontJel").classList.remove("van");
    tavKiir();
    if (window.L) { terkepKell(); setTimeout(() => { m.invalidateSize(); feladatRajz(f); }, 0); }
    if (!hely) helyKell();
  }

  async function bekuld(e) {
    e.preventDefault();
    const f = aktualis, ad = new FormData($("urlap")), all = $("allapot");
    all.classList.remove("hiba");
    const email = String(ad.get("email") || "").trim();
    if (email && !ad.get("hozzajarulas")) { all.textContent = "Ha választ kér, kérjük, pipálja be a hozzájárulást."; all.classList.add("hiba"); return; }
    if (!ad.get("valasz") && !String(ad.get("szoveg") || "").trim() && !jeloltPont && !fotok.length) {
      all.textContent = "Kérjük, válasszon, jelöljön a térképen, készítsen fotót, vagy írjon megjegyzést."; all.classList.add("hiba"); return;
    }
    if (fotok.length && !ad.get("kep_hozzajarulas")) {
      all.textContent = "A fotó küldéséhez kérjük, pipálja be a megerősítést (nincs rajta felismerhető ember vagy rendszám)."; all.classList.add("hiba"); return;
    }
    const adat = {tetel: f.id, valasz: ad.get("valasz") || "", szoveg: ad.get("szoveg") || "", pont: jeloltPont, email,
      hozzajarulas: !!ad.get("hozzajarulas"), kitoltve_mp: Math.round((Date.now() - megnyitva) / 1000), weboldal: ad.get("weboldal") || "", honnan: "app"};
    if (fotok.length) { adat.kepek = fotok.map((x) => x.kimenet()); adat.kep_hozzajarulas = true; }
    $("kuldGomb").disabled = true;
    all.textContent = "Küldés…";
    const v = await kuld(adat);
    if (v.ok) {
      jelol(f.id, "kuldve");
      kesz(v.uzenet || "Köszönjük a javaslatot!");
    } else if (v.kesobb) {
      kimeno.push(adat);
      if (!ir(KIMENO_KULCS, kimeno)) {  // a fotó nem fér el a telefon tárhelyén: nem tesszük el, hogy el ne vesszen csendben
        kimeno.pop();
        all.textContent = "Most nincs kapcsolat, és a fotóval együtt nem tudjuk eltenni a javaslatot. Kérjük, küldje el, amikor lesz térerő, vagy fotó nélkül."; all.classList.add("hiba");
        $("kuldGomb").disabled = false;
        return;
      }
      jelol(f.id, "var");
      kesz(v.okSzoveg);
      utemez();
    } else {
      all.textContent = v.hiba; all.classList.add("hiba");
      $("kuldGomb").disabled = false;
    }
  }
  // Egy javaslat elküldése. {ok} | {kesobb, okSzoveg}: eltesszük, és később magától elmegy | {hiba}: a látogató javítsa.
  async function kuld(adat) {
    let v;
    try {
      v = await fetch("/api/v1/javaslat", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(adat)});
    } catch (e) {
      return {kesobb: true, okSzoveg: "Most nincs internet. A javaslatot eltettük, és elküldjük, amint lesz kapcsolat (amikor az app nyitva van)."};
    }
    const j = await v.json().catch(() => ({}));
    if (v.ok) return {ok: true, uzenet: j.uzenet};
    if (v.status === 429) return {kesobb: true, korlat: true, okSzoveg: "Sok javaslat érkezett egymás után. Eltettük, és kicsit később magától elküldjük. Köszönjük!"};
    if (v.status >= 500) return {kesobb: true, okSzoveg: "A szerver most nem érhető el. A javaslatot eltettük, és később magától elküldjük."};
    return {hiba: typeof j.detail === "string" ? j.detail : "A küldés nem sikerült. Kérjük, ellenőrizze a választ."};
  }
  function kesz(szoveg) {
    $("urlap").hidden = true;
    $("kesz").hidden = false;
    $("keszSzoveg").textContent = szoveg;
    const tobb = feladatok.filter(hatravan).length;
    $("kovetkezoGomb").hidden = !tobb;
    $("kesz").scrollIntoView({behavior: "smooth", block: "center"});
  }

  // A félretett javaslatok elküldése: indításkor, amikor visszajön a net, és percenként, amíg van mit.
  let utemezve = null, szunetIg = 0, kuldesben = false;
  function utemez() { if (!utemezve && kimeno.length) utemezve = setTimeout(() => { utemezve = null; kiurit(); }, 60000); }
  async function kiurit() {
    if (kuldesben || !kimeno.length || !navigator.onLine || Date.now() < szunetIg) { utemez(); return; }
    kuldesben = true;
    while (kimeno.length) {
      const adat = kimeno[0], v = await kuld(adat);
      if (v.kesobb) { if (v.korlat) szunetIg = Date.now() + 10 * 60000; break; }
      kimeno.shift(); ir(KIMENO_KULCS, kimeno);
      jelol(adat.tetel, v.ok ? "kuldve" : "kihagyva");  // ha a tétel közben megoldódott (422), nem küldjük újra
    }
    kuldesben = false;
    szamlaloKiir();
    utemez();
  }

  // --- fotó: a telefon kicsinyíti és újrakódolja (a helyadat így nem megy át), kitakarás ujjal ----------------------
  let fotok = [], kepBe = false, kepOldal = 1600, kepDb = 3;
  function fotokTorol() { fotok = []; $("fotok").innerHTML = ""; $("fotoHozza").hidden = true; fotoGombok(); }
  function fotoGombok() { for (const id of ["fotoKamera", "fotoGaleria"]) $(id).closest("label").hidden = fotok.length >= kepDb; }
  async function kepBetolt(fajl) {
    let forras;
    try { forras = await createImageBitmap(fajl, {imageOrientation: "from-image"}); } catch (e) {
      forras = await new Promise((ok, hiba) => { const i = new Image(); i.onload = () => ok(i); i.onerror = hiba; i.src = URL.createObjectURL(fajl); });
    }
    const w = forras.width, h = forras.height, k = Math.min(1, kepOldal / Math.max(w, h));
    const alap = document.createElement("canvas");
    alap.width = Math.round(w * k); alap.height = Math.round(h * k);
    alap.getContext("2d").drawImage(forras, 0, 0, alap.width, alap.height);
    return alap;
  }
  function fotoHozzaad(alap) {
    const vaszon = document.createElement("canvas"), ctx = vaszon.getContext("2d");
    vaszon.width = alap.width; vaszon.height = alap.height;
    const takarasok = [];
    const rajzol = (uj) => {
      ctx.drawImage(alap, 0, 0);
      for (const t of uj ? [...takarasok, uj] : takarasok) {
        const x = Math.min(t[0], t[2]), y = Math.min(t[1], t[3]), w = Math.abs(t[2] - t[0]), h = Math.abs(t[3] - t[1]);
        if (w < 4 || h < 4) continue;
        const blokk = Math.max(10, Math.round(Math.max(vaszon.width, vaszon.height) / 45));
        const kicsi = document.createElement("canvas");  // pixelezés: kicsinyítés, majd nagyítás simítás nélkül
        kicsi.width = Math.max(1, Math.round(w / blokk)); kicsi.height = Math.max(1, Math.round(h / blokk));
        kicsi.getContext("2d").drawImage(alap, x, y, w, h, 0, 0, kicsi.width, kicsi.height);
        ctx.imageSmoothingEnabled = false;
        ctx.drawImage(kicsi, 0, 0, kicsi.width, kicsi.height, x, y, w, h);
        ctx.imageSmoothingEnabled = true;
      }
    };
    rajzol();
    const fig = document.createElement("figure");
    fig.innerHTML = '<figcaption><button type="button" data-m="kitakar" aria-pressed="false">Kitakarás</button>'
      + '<button type="button" data-m="vissza">Visszavonás</button><button type="button" data-m="torol">Törlés</button>'
      + '<span class="tipp" hidden>Húzza át az ujját azon, amit el akar homályosítani (arc, rendszám).</span></figcaption>';
    fig.prepend(vaszon);
    $("fotok").appendChild(fig);
    let kezd = null;
    const hely_ = (e) => { const r = vaszon.getBoundingClientRect(); return [(e.clientX - r.left) * vaszon.width / r.width, (e.clientY - r.top) * vaszon.height / r.height]; };
    vaszon.addEventListener("pointerdown", (e) => { if (!fig.classList.contains("kitakar")) return; kezd = hely_(e); vaszon.setPointerCapture(e.pointerId); e.preventDefault(); });
    vaszon.addEventListener("pointermove", (e) => { if (kezd) rajzol([...kezd, ...hely_(e)]); });
    vaszon.addEventListener("pointerup", (e) => { if (!kezd) return; const t = [...kezd, ...hely_(e)]; kezd = null; if (Math.abs(t[2] - t[0]) > 4 && Math.abs(t[3] - t[1]) > 4) takarasok.push(t); rajzol(); });
    const foto = {kimenet: () => vaszon.toDataURL("image/jpeg", 0.82)};
    fig.querySelector("figcaption").addEventListener("click", (e) => {
      const m = e.target.closest("button")?.dataset.m;
      if (m === "kitakar") { const be = fig.classList.toggle("kitakar"); e.target.setAttribute("aria-pressed", be); fig.querySelector(".tipp").hidden = !be; }
      if (m === "vissza") { takarasok.pop(); rajzol(); }
      if (m === "torol") { fotok = fotok.filter((x) => x !== foto); fig.remove(); $("fotoHozza").hidden = !fotok.length; fotoGombok(); }
    });
    fotok.push(foto);
    $("fotoHozza").hidden = false;
    fotoGombok();
  }
  async function fotoValasztas(e) {
    const fajlok = [...e.target.files].slice(0, kepDb - fotok.length);
    e.target.value = "";
    for (const fajl of fajlok) {
      try { fotoHozzaad(await kepBetolt(fajl)); } catch (err) { $("allapot").textContent = "Ezt a képet nem tudjuk megnyitni."; }
    }
  }
  async function kepBeallitas() {  // be van-e kapcsolva a képküldés a szerveren (net nélkül a legutóbbi válasz)
    try {
      const r = await fetch("/api/v1/javaslat", {cache: "no-cache"});
      if (r.ok) { const j = await r.json(); kepBe = !!j.kep; kepOldal = j.kep_oldal || kepOldal; kepDb = j.kep_db || kepDb; ir("szentendrei-app-kep", kepBe); }
    } catch (e) { kepBe = !!olvas("szentendrei-app-kep", false); }
    $("fotoBlokk").hidden = !kepBe;
  }

  // --- lista ------------------------------------------------------------------------------------------------------
  const JEL = {kuldve: "beküldve", var: "küldésre vár", kihagyva: "kihagyva"};
  function listaMutat() {
    mutat("nezetLista");
    for (const b of document.querySelectorAll(".a-ful")) b.setAttribute("aria-pressed", b.dataset.szuro === szuro ? "true" : "false");
    let lista = feladatok.filter((f) => szuro === "mind" || (szuro === "kesz" ? !hatravan(f) : hatravan(f)));
    lista = hely ? lista.sort((a, b) => tavolsag(a) - tavolsag(b)) : lista.sort((a, b) => a.cim.localeCompare(b.cim, "hu"));
    if (!$("listaMegj").textContent || hely) $("listaMegj").textContent = hely ? "A legközelebbiek elöl." : "Név szerint; a helye ismeretében a legközelebbiek kerülnének előre.";
    $("lista").innerHTML = lista.length ? lista.map((f) => {
      const a = allapotOf(f.id), d = tavolsag(f);
      return `<li><button type="button" data-id="${esc(f.id)}"><span class="c">${esc(f.cim)}</span><span class="m">`
        + `<span>${f.tipus === "parkolas" ? "Parkolás" : "Közterületnév"}${Number.isFinite(d) ? " · " + tavSzoveg(d) : ""}</span>`
        + `${a ? `<span class="jel ${a}">${JEL[a]}</span>` : ""}</span></button></li>`;
    }).join("") : `<li class="a-megj">${szuro === "kesz" ? "Még nincs elvégzett feladat ezen a telefonon." : "Nincs több feladat. Köszönjük!"}</li>`;
  }

  // --- telepítés ----------------------------------------------------------------------------------------------------
  let telepito = null;
  function telepitesJavaslat() {
    const all = window.matchMedia("(display-mode: standalone)").matches || navigator.standalone;
    const e = $("telepitMegj");
    if (all) { e.hidden = true; return; }
    if (telepito) {
      e.innerHTML = 'Telepítheti a kezdőképernyőre, így egy koppintással elérhető. <button type="button" class="btn masodlagos" id="telepitGomb">Telepítés</button>';
      e.hidden = false;
      $("telepitGomb").addEventListener("click", async () => { telepito.prompt(); await telepito.userChoice.catch(() => null); telepito = null; e.hidden = true; });
    } else if (/iphone|ipad/i.test(navigator.userAgent)) {
      e.textContent = "iPhone-on: Safari → Megosztás → „Főképernyőhöz adás”, így egy koppintással elérhető.";
      e.hidden = false;
    }
  }
  window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); telepito = e; telepitesJavaslat(); });

  // --- indítás ------------------------------------------------------------------------------------------------------
  async function betolt() {
    try {
      const r = await fetch("/api/v1/feladatok.json", {cache: "no-cache"});
      if (!r.ok) throw new Error(r.status);
      const adat = await r.json();
      feladatok = adat.feladatok || [];
      if (!feladatok.length) $("szamlalo").textContent = "Most nincs javítási feladat. Köszönjük, ha korábban segített!";
    } catch (e) {
      $("szamlalo").textContent = "A feladatok most nem tölthetők be. Kérjük, ellenőrizze az internetkapcsolatot, és próbálja újra.";
    }
    $("kozeliGomb").disabled = $("listaGomb").disabled = !feladatok.length;
    utvonal();
  }
  function indit() {
    $("kozeliGomb").addEventListener("click", kozeli);
    $("listaGomb").addEventListener("click", () => megy("#lista"));
    $("vissza").addEventListener("click", () => (history.length > 1 && location.hash ? history.back() : megy("")));
    $("urlap").addEventListener("submit", bekuld);
    $("kihagyGomb").addEventListener("click", () => { jelol(aktualis.id, "kihagyva"); kozeli(); });
    $("kovetkezoGomb").addEventListener("click", kozeli);
    $("listabaGomb").addEventListener("click", () => megy("#lista"));
    $("lista").addEventListener("click", (e) => { const b = e.target.closest("button[data-id]"); if (b) megy(`#f-${encodeURIComponent(b.dataset.id)}`); });
    for (const b of document.querySelectorAll(".a-ful")) b.addEventListener("click", () => { szuro = b.dataset.szuro; listaMutat(); });
    window.addEventListener("hashchange", utvonal);
    window.addEventListener("online", kiurit);
    // ha korábban már engedélyezte, rögtön figyeljük a helyet (különben csak a gombnyomásra kérdezünk)
    navigator.permissions?.query({name: "geolocation"}).then((p) => { if (p.state === "granted") helyKell(); }).catch(() => {});
    if ("serviceWorker" in navigator) navigator.serviceWorker.register("/app/sw.js", {scope: "/app/"}).catch(() => {});
    telepitesJavaslat();
    $("fotoKamera").addEventListener("change", fotoValasztas);
    $("fotoGaleria").addEventListener("change", fotoValasztas);
    kepBeallitas();
    betolt().then(kiurit);
  }
  document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", indit) : indit();
})();
