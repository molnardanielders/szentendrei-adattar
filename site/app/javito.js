// SPDX-License-Identifier: EUPL-1.2
// szentendrei API webapp – javítási feladatok séta közben, kártyánként.
// Adat: /api/v1/feladatok.json (pipeline/feladatok.py) és a térképalap (/api/v1/terkepalap.json).
// Beküldés (2026-12-28-tól): belépés után POST /api/v1/javitas (api/fiok.py); a szerver tárolja, az adminisztrátor
// jóváhagyja, és az elfogadott javításért pont jár (választás 1, leírás 3, fotó 5). Belépés jelszó nélkül: e-mailben
// kapott link vagy kód, 30 napig érvényes munkamenet (a token a telefonon, localStorage). A látogató helyét csak a
// telefon használja (a legközelebbi feladathoz), a szerverre nem küldjük el; a fotó saját helyadatát (EXIF GPS) viszont
// a telefon kiolvassa és elküldi, mert ez bizonyítja, hol készült. A böngésző a fájlból gyakran kiveszi a helyadatot
// (iPhone, újabb Android); ezért ha a fotó az app kamerájával készül, és nincs benne helyadat, a fotózás pillanatában
// lekérdezzük a telefon helyét, és azt küldjük el a fotó helyeként, megjelölve. Külső szolgáltató nincs.
(() => {
  "use strict";
  const $ = (s) => document.getElementById(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const SZENTENDRE = [47.6655, 19.077];
  const KOZEL_M = 1000;
  const ALLAPOT_KULCS = "szentendrei-app-allapot", KIMENO_KULCS = "szentendrei-app-kimeno", MUNKAMENET_KULCS = "szentendrei-app-munkamenet";

  // --- a telefon emlékezete ---------------------------------------------------------------------------------------
  const olvas = (k, alap) => { try { return JSON.parse(localStorage.getItem(k)) ?? alap; } catch (e) { return alap; } };
  const ir = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch (e) { return false; /* privát mód vagy betelt */ } };
  let allapot = olvas(ALLAPOT_KULCS, {});          // {id: {a: "kuldve" | "var" | "kihagyva", t: időbélyeg}}
  let kimeno = olvas(KIMENO_KULCS, []);            // a még el nem ment javaslatok (net nélkül vagy korlát miatt)
  const jelol = (id, a) => { allapot[id] = {a, t: Date.now()}; ir(ALLAPOT_KULCS, allapot); };
  const allapotOf = (id) => allapot[id]?.a || "";

  let token = olvas(MUNKAMENET_KULCS, ""), en = null;  // a munkamenet és a bejelentkezett felhasználó adatai
  const fej = () => (token ? {"Authorization": `Bearer ${token}`} : {});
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
      if (!("geolocation" in navigator)) { helyJelzes("Hely: nincs"); ok(null); return; }
      if (hely && Date.now() - hely.t < 60000) { ok(hely); return; }
      helyJelzes("Hely…");
      let kesz = false;
      const vege = (h) => { if (!kesz) { kesz = true; ok(h); } };
      navigator.geolocation.getCurrentPosition((p) => { frissHely(p); vege(hely); }, (e) => {
        helyJelzes(e.code === 1 ? "Hely: tiltva" : "Hely: nincs");
        vege(null);
      }, {enableHighAccuracy: true, timeout: 20000, maximumAge: 30000});
      if (figyelo === null) figyelo = navigator.geolocation.watchPosition(frissHely, () => {}, {enableHighAccuracy: true, maximumAge: 15000});
    });
  }
  function frissHely(p) {
    hely = {lat: p.coords.latitude, lon: p.coords.longitude, pontossag: p.coords.accuracy, t: Date.now()};
    helyJelzes(`±${Math.round(hely.pontossag)} m`, true);
    if (aktualis && !$("nezetFeladat").hidden) { tavKiir(); helyRajz(); }
    if (!$("nezetKezdo").hidden) szamlaloKiir();
  }

  // --- nézetek (a hash a telefon Vissza gombjához) ----------------------------------------------------------------
  function mutat(nezet) {
    for (const n of ["nezetKezdo", "nezetFeladat", "nezetLista", "nezetFiok", "nezetJovahagyas"]) $(n).hidden = n !== nezet;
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
    if (h === "#fiok") { fiokMutat(); return; }
    if (h === "#jovahagyas") { jovaMutat(); return; }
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
    m.on("click", (e) => pontJelol(e.latlng));
    fetch("/api/v1/terkepalap.json").then((r) => (r.ok ? r.json() : Promise.reject())).then((ta) => { alapterkep(ta); alapKesz = true; })
      .catch(() => { /* alaptérkép nélkül is használható: a feladat vonalai látszanak */ });
    return m;
  }
  function pontJelol(latlng) {  // a látogató jelölése a térképen (koppintás vagy a félretett piszkozat)
    jeloltPont = [Number(Number(latlng.lat).toFixed(6)), Number(Number(latlng.lng).toFixed(6))];
    pontJel?.remove();
    pontJel = L.circleMarker(latlng, {radius: 10, color: "#fff", weight: 3, fillColor: css("--j-pont"), fillOpacity: 1}).addTo(m)
      .bindTooltip("Az Ön jelölése", {direction: "top"}).openTooltip();
    $("pontJel").textContent = "Megjelölte a helyét. Ha máshol van, koppintson oda.";
    $("pontJel").classList.add("van");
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
    const p = piszkozat(f.id);
    if (window.L) { terkepKell(); setTimeout(() => { m.invalidateSize(); feladatRajz(f); if (p?.pont) pontJelol({lat: p.pont[0], lng: p.pont[1]}); }, 0); }
    if (!hely) helyKell();
    if (p) piszkozatVissza(p);
  }

  // --- piszkozat: ha a beküldéskor derül ki, hogy be kell lépni, a kitöltött javítás nem vész el ------------------
  // A telefon félreteszi (választás, leírás, pont, fotók a kitakarással együtt), belépés után az app visszavisz a
  // feladathoz, minden kitöltve. 24 óráig él; sikeres beküldés után törlődik.
  const PISZKOZAT_KULCS = "szentendrei-app-piszkozat";
  function piszkozat(id) {
    const p = olvas(PISZKOZAT_KULCS, null);
    if (!p || Date.now() - p.t > 86400000) return null;
    return id === undefined || p.tetel === id ? p : null;
  }
  function piszkozatMent() {
    const ad = new FormData($("urlap"));
    const p = {tetel: aktualis.id, valasz: ad.get("valasz") || "", szoveg: ad.get("szoveg") || "", pont: jeloltPont, t: Date.now(),
      fotok: fotok.map((x) => x.kimenet()), hozzajarulas: !!ad.get("kep_hozzajarulas")};
    if (ir(PISZKOZAT_KULCS, p)) return true;
    p.fotok = []; p.fotoElmaradt = true;  // a fotó nem fér el a telefon tárhelyén: a többit így is eltesszük
    return ir(PISZKOZAT_KULCS, p);
  }
  const piszkozatTorol = () => { try { localStorage.removeItem(PISZKOZAT_KULCS); } catch (e) { /* mindegy */ } };
  async function piszkozatVissza(p) {
    if (p.pont) jeloltPont = p.pont;
    if (p.valasz) for (const r of document.querySelectorAll("#fLehetosegek input[name=valasz]")) r.checked = r.value === p.valasz;
    if (p.szoveg) $("urlap").elements.szoveg.value = p.szoveg;
    for (const x of p.fotok || []) {
      const kep = await new Promise((ok) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => ok(null); i.src = x.kep; });
      if (!kep) continue;
      const alap = document.createElement("canvas");
      alap.width = kep.naturalWidth; alap.height = kep.naturalHeight;
      alap.getContext("2d").drawImage(kep, 0, 0);
      const {kep: _, ...meta} = x;
      fotoHozzaad(alap, meta);
    }
    if (p.hozzajarulas && fotok.length) $("urlap").elements.kep_hozzajarulas.checked = true;
    const all = $("allapot");
    all.classList.remove("hiba");
    all.textContent = token ? "Visszatöltöttük, amit a belépés előtt kitöltött. Ha minden rendben, küldje be."
      : "Ezt a javítást a belépés előtt félretettük.";
    if (p.fotoElmaradt) all.textContent += " A fotót nem tudtuk eltenni (nem fért el a telefonon), kérjük, csatolja újra.";
  }
  function belepesUtan() {  // ha volt félretett javítás, oda megyünk vissza
    const p = piszkozat();
    if (p && feladatok.some((f) => f.id === p.tetel)) { megy(`#f-${encodeURIComponent(p.tetel)}`); return true; }
    return false;
  }

  async function bekuld(e) {
    e.preventDefault();
    const f = aktualis, ad = new FormData($("urlap")), all = $("allapot");
    all.classList.remove("hiba");
    if (!token) {  // a kitöltött javítást félretesszük, és belépés után visszahozzuk
      const elteve = piszkozatMent();
      all.innerHTML = `A beküldéshez be kell lépnie (e-mail-címmel, jelszó nélkül). ${elteve ? "Amit kitöltött, félretettük: belépés után visszavisszük ide, és csak be kell küldenie." : ""} <a href="#fiok">Belépek</a>`;
      all.classList.add("hiba");
      return;
    }
    if (!ad.get("valasz") && !String(ad.get("szoveg") || "").trim() && !jeloltPont && !fotok.length) {
      all.textContent = "Kérjük, válasszon, jelöljön a térképen, készítsen fotót, vagy írjon megjegyzést."; all.classList.add("hiba"); return;
    }
    if (fotok.length && !ad.get("kep_hozzajarulas")) {
      all.textContent = "A fotó küldéséhez kérjük, pipálja be a megerősítést (nincs rajta felismerhető ember vagy rendszám)."; all.classList.add("hiba"); return;
    }
    const adat = {tetel: f.id, valasz: ad.get("valasz") || "", szoveg: ad.get("szoveg") || "", pont: jeloltPont, honnan: "app"};
    if (fotok.length) { adat.fotok = fotok.map((x) => x.kimenet()); adat.kep_hozzajarulas = true; }
    $("kuldGomb").disabled = true;
    all.textContent = "Küldés…";
    const v = await kuld(adat);
    if (v.ok) {
      jelol(f.id, "kuldve");
      if (piszkozat(f.id)) piszkozatTorol();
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
      if (piszkozat(f.id)) piszkozatTorol();
      kesz(v.okSzoveg);
      utemez();
    } else {
      all.textContent = v.hiba; all.classList.add("hiba");
      $("kuldGomb").disabled = false;
    }
  }
  // A szerver hibaüzenete olvasható alakban: a saját üzeneteink szövegek, a mezőellenőrzésé (422) lista.
  function hibaSzoveg(detail, status) {
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && detail.length) {
      const mezo = String((detail[0].loc || []).slice(-1)[0] || "");
      if (mezo === "szoveg") return "A leírás túl hosszú (legfeljebb 1500 karakter).";
      if (mezo === "kep" || mezo === "fotok") return "Valamelyik fotó túl nagy, vagy túl sok a fotó (legfeljebb 3).";
    }
    return `A küldés nem sikerült (hibakód: ${status}). Kérjük, próbálja újra, vagy írjon nekünk.`;
  }
  // Egy javaslat elküldése. {ok} | {kesobb, okSzoveg}: eltesszük, és később magától elmegy | {hiba}: a látogató javítsa.
  async function kuld(adat) {
    let v;
    try {
      v = await fetch("/api/v1/javitas", {method: "POST", headers: {"Content-Type": "application/json", ...fej()}, body: JSON.stringify(adat)});
    } catch (e) {
      return {kesobb: true, okSzoveg: "Most nincs internet. A javaslatot eltettük, és elküldjük, amint lesz kapcsolat (amikor az app nyitva van)."};
    }
    const j = await v.json().catch(() => ({}));
    if (v.ok) return {ok: true, uzenet: j.uzenet};
    if (v.status === 401) { kijelentkezett(); return {hiba: "Lejárt a belépése. Kérjük, lépjen be újra (Fiók), és küldje el ismét.", belep: true}; }
    if (v.status === 429) return {kesobb: true, korlat: true, okSzoveg: "Sok javaslat érkezett egymás után. Eltettük, és kicsit később magától elküldjük. Köszönjük!"};
    if (v.status === 413) return {hiba: "A javaslat a fotókkal együtt túl nagy. Kérjük, küldjön kevesebb vagy kisebb fotót."};
    if (v.status >= 500) return {kesobb: true, okSzoveg: "A szerver most nem érhető el. A javaslatot eltettük, és később magától elküldjük."};
    return {hiba: hibaSzoveg(j.detail, v.status)};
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
      if (v.kesobb || v.belep) { if (v.korlat) szunetIg = Date.now() + 10 * 60000; break; }  // belépés után megy tovább
      kimeno.shift(); ir(KIMENO_KULCS, kimeno);
      jelol(adat.tetel, v.ok ? "kuldve" : "kihagyva");  // ha a tétel közben megoldódott (422), nem küldjük újra
    }
    kuldesben = false;
    szamlaloKiir();
    utemez();
  }

  // --- fotó: a telefon kicsinyíti és újrakódolja, kitakarás ujjal; a helyadatot az eredeti fájlból olvassuk ki ------
  // EXIF (JPEG APP1): GPS-szélesség/-hosszúság és a készítés ideje. A kép újrakódolva megy (metaadat nélkül), a helyadat
  // külön mezőben, így a szerveren is értelmezhető marad: „helyadatos fotó, itt és ekkor készült”.
  async function exifOlvas(fajl) {
    try {
      const b = new DataView(await fajl.slice(0, 256 * 1024).arrayBuffer());
      if (b.getUint16(0) !== 0xFFD8) return {};
      let o = 2;
      while (o + 4 < b.byteLength) {
        const jel = b.getUint16(o), hossz = b.getUint16(o + 2);
        if (jel === 0xFFE1 && b.getUint32(o + 4) === 0x45786966) return tiff(b, o + 10);
        if ((jel & 0xFF00) !== 0xFF00) break;
        o += 2 + hossz;
      }
    } catch (e) { /* nem olvasható: nincs helyadat */ }
    return {};
  }
  function tiff(b, t) {
    const kicsi = b.getUint16(t) === 0x4949, u16 = (o) => b.getUint16(o, kicsi), u32 = (o) => b.getUint32(o, kicsi);
    const ifd = (o) => { const n = u16(t + o), c = {}; for (let i = 0; i < n; i++) { const e = t + o + 2 + i * 12; c[u16(e)] = {tipus: u16(e + 2), db: u32(e + 4), ert: e + 8}; } return c; };
    const rac = (c) => { const o = t + u32(c.ert); return [0, 1, 2].map((i) => u32(o + i * 8) / (u32(o + i * 8 + 4) || 1)); };
    const szoveg = (c) => { const o = c.db > 4 ? t + u32(c.ert) : c.ert; let s = ""; for (let i = 0; i < c.db - 1; i++) s += String.fromCharCode(b.getUint8(o + i)); return s; };
    const ki = {}, f0 = ifd(u32(t + 4));
    if (f0[0x8769]) { const ex = ifd(u32(f0[0x8769].ert)); if (ex[0x9003]) ki.keszult = szoveg(ex[0x9003]); }
    if (f0[0x8825]) {
      const g = ifd(u32(f0[0x8825].ert));
      if (g[2] && g[4]) {
        const fok = (c) => { const [d, m, s] = rac(c); return d + m / 60 + s / 3600; };
        let lat = fok(g[2]), lon = fok(g[4]);
        if (g[1] && String.fromCharCode(b.getUint8(g[1].ert)) === "S") lat = -lat;
        if (g[3] && String.fromCharCode(b.getUint8(g[3].ert)) === "W") lon = -lon;
        if (Number.isFinite(lat) && Number.isFinite(lon) && (lat || lon)) { ki.lat = Number(lat.toFixed(6)); ki.lon = Number(lon.toFixed(6)); }
      }
    }
    return ki;
  }
  let fotok = [], kepBe = false, kepOldal = 1600, kepDb = 3;
  const FOTO_PONTOSSAG_M = 100;  // ennél pontatlanabb telefonhelyet nem küldünk el a fotó helyeként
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
  function fotoHozzaad(alap, meta = {}) {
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
      + '<span class="tipp" hidden>Húzza át az ujját azon, amit el akar homályosítani (arc, rendszám).</span>'
      + `<span class="tipp hely${meta.lat === undefined ? " nincs" : ""}">${fotoHelySzoveg(meta)}</span></figcaption>`;
    fig.prepend(vaszon);
    $("fotok").appendChild(fig);
    let kezd = null;
    const hely_ = (e) => { const r = vaszon.getBoundingClientRect(); return [(e.clientX - r.left) * vaszon.width / r.width, (e.clientY - r.top) * vaszon.height / r.height]; };
    vaszon.addEventListener("pointerdown", (e) => { if (!fig.classList.contains("kitakar")) return; kezd = hely_(e); vaszon.setPointerCapture(e.pointerId); e.preventDefault(); });
    vaszon.addEventListener("pointermove", (e) => { if (kezd) rajzol([...kezd, ...hely_(e)]); });
    vaszon.addEventListener("pointerup", (e) => { if (!kezd) return; const t = [...kezd, ...hely_(e)]; kezd = null; if (Math.abs(t[2] - t[0]) > 4 && Math.abs(t[3] - t[1]) > 4) takarasok.push(t); rajzol(); });
    const foto = {kimenet: () => ({kep: vaszon.toDataURL("image/jpeg", 0.82), ...meta})};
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
  // A fotó helyének magyarázata: a fájl saját helyadata, a telefon helye a fotózáskor, vagy egyik sem.
  function fotoHelySzoveg(meta) {
    if (meta.lat === undefined) return "Ebben a fotóban nincs helyadat. Kérjük, jelölje meg a helyet a térképen.";
    const hol = `${meta.lat.toFixed(5)}, ${meta.lon.toFixed(5)}`, mikor = meta.keszult ? ` (${esc(meta.keszult)})` : "";
    if (meta.hely_forras === "telefon")
      return `A telefon helye a fotózáskor: ${hol}${meta.pontossag ? ` (±${meta.pontossag} m)` : ""}. Ezt küldjük el a fotó helyeként.`;
    return `Helyadat a fotóban: ${hol}${mikor}. Ez bizonyítja, hol készült.`;
  }
  async function fotoValasztas(e) {
    const kamerabol = e.target.id === "fotoKamera";
    const fajlok = [...e.target.files].slice(0, kepDb - fotok.length);
    e.target.value = "";
    for (const fajl of fajlok) {
      try {
        const meta = await exifOlvas(fajl);
        if (meta.lat !== undefined) meta.hely_forras = "foto";
        else if (kamerabol) {  // a böngésző kivette a helyadatot: a telefon mostani helye, ha engedélyezi és elég pontos
          const h = await helyKell();
          if (h && h.pontossag <= FOTO_PONTOSSAG_M) Object.assign(meta, {lat: Number(h.lat.toFixed(6)), lon: Number(h.lon.toFixed(6)), hely_forras: "telefon", pontossag: Math.round(h.pontossag)});
        }
        fotoHozzaad(await kepBetolt(fajl), meta);
      } catch (err) { $("allapot").textContent = "Ezt a képet nem tudjuk megnyitni."; }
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
    for (const b of document.querySelectorAll(".a-ful[data-szuro]")) b.setAttribute("aria-pressed", b.dataset.szuro === szuro ? "true" : "false");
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

  // --- fiók: belépés e-mailes linkkel vagy kóddal (api/fiok.py) ---------------------------------------------------------
  const api = async (url, opts = {}) => {
    const r = await fetch(url, {...opts, headers: {"Content-Type": "application/json", ...fej(), ...(opts.headers || {})}});
    const j = await r.json().catch(() => ({}));
    if (r.status === 401 && token) kijelentkezett();
    if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "A művelet nem sikerült. Kérjük, próbálja újra.");
    return j;
  };
  function kijelentkezett() { token = ""; en = null; ir(MUNKAMENET_KULCS, ""); fiokGombKiir(); }
  function fiokGombKiir() { $("fiokGomb").textContent = en ? en.nev : "Belépés"; }
  async function linkesBelepes() {  // a levélben kapott link: /app/?belepes=<token>
    const t = new URLSearchParams(location.search).get("belepes");
    if (!t) return;
    history.replaceState(null, "", "/app/" + location.hash);
    try { const j = await api("/api/v1/fiok/megerosites", {method: "POST", body: JSON.stringify({token: t})}); token = j.token; ir(MUNKAMENET_KULCS, token); piszkozatUtan = true; if (!location.hash) location.hash = "#fiok"; }
    catch (e) { location.hash = "#fiok"; setTimeout(() => { $("belepAllapot").textContent = e.message; $("belepAllapot").classList.add("hiba"); }, 0); }
  }
  async function fiokFrissit() {
    if (!token) { en = null; fiokGombKiir(); return; }
    try { en = await api("/api/v1/fiok"); } catch (e) { if (!token) en = null; }
    fiokGombKiir();
  }
  let belepEmail = "";
  async function belepesKer(e) {
    e.preventDefault();
    const ad = new FormData($("belepUrlap")), all = $("belepAllapot");
    belepEmail = String(ad.get("email") || "").trim();
    all.classList.remove("hiba"); all.textContent = "Küldés…"; $("belepGomb").disabled = true;
    try {
      const j = await api("/api/v1/fiok/belepes", {method: "POST", body: JSON.stringify({email: belepEmail, weboldal: ad.get("weboldal") || ""})});
      all.textContent = j.uzenet; $("kodUrlap").hidden = false;
    } catch (err) { all.textContent = err.message; all.classList.add("hiba"); }
    $("belepGomb").disabled = false;
  }
  async function kodBelepes(e) {
    e.preventDefault();
    const all = $("belepAllapot");
    try {
      const j = await api("/api/v1/fiok/megerosites", {method: "POST", body: JSON.stringify({email: belepEmail, kod: new FormData($("kodUrlap")).get("kod")})});
      token = j.token; ir(MUNKAMENET_KULCS, token); await fiokFrissit(); kiurit();
      if (!belepesUtan()) fiokMutat();
    } catch (err) { all.textContent = err.message; all.classList.add("hiba"); }
  }
  const JALL = {var: "ellenőrzésre vár", elfogadva: "elfogadva", elvetve: "nem fogadtuk el"};
  async function fiokMutat() {
    mutat("nezetFiok");
    if (token) await fiokFrissit();  // mindig friss: pontok, döntések
    $("fiokKi").hidden = !!en; $("fiokBe").hidden = !en;
    $("piszkozatJel").hidden = !piszkozat() || !!en;
    if (!en) return;
    $("fiokPontok").innerHTML = `<b>${en.pont}</b> pont${en.fuggo_pont ? ` · még ${en.fuggo_pont} pont ellenőrzésre vár` : ""}<br>${en.javitasok_szama} beküldött javítás`;
    $("nevUrlap").elements.nev.value = en.nev;
    $("fiokEmail").textContent = `Belépve: ${en.email}`;
    $("jovaLink").hidden = !en.admin;
    $("sajatLista").innerHTML = en.javitasok.length ? en.javitasok.map((j) => `<li><button type="button" data-id="${esc(j.tetel)}"><span class="c">${esc(j.tetel_cim || j.tetel)}</span>`
      + `<span class="m"><span>${esc(j.valasz || "leírás vagy fotó")}${j.fotok ? ` · ${j.fotok} fotó` : ""} · ${j.pont} pont</span><span class="jel ${j.allapot === "elfogadva" ? "kuldve" : j.allapot === "var" ? "var" : "kihagyva"}">${JALL[j.allapot] || j.allapot}</span></span>`
      + `${j.dontes_megj ? `<span class="m">${esc(j.dontes_megj)}</span>` : ""}</button></li>`).join("") : '<li class="a-megj">Még nincs beküldött javítása.</li>';
    $("sajatLista").onclick = (ev) => { const b = ev.target.closest("button[data-id]"); if (b && feladatok.some((f) => f.id === b.dataset.id)) megy(`#f-${encodeURIComponent(b.dataset.id)}`); };
  }
  async function nevMent(e) {
    e.preventDefault();
    try { const j = await api("/api/v1/fiok/nev", {method: "POST", body: JSON.stringify({nev: $("nevUrlap").elements.nev.value})}); en.nev = j.nev; fiokGombKiir(); $("fiokEmail").textContent = `Mentve. Belépve: ${en.email}`; }
    catch (err) { $("fiokEmail").textContent = err.message; }
  }
  async function kilepes() { try { await api("/api/v1/fiok/kilepes", {method: "POST"}); } catch (e) { /* mindegy */ } kijelentkezett(); fiokMutat(); }

  // --- jóváhagyás (adminisztrátor): elfogad vagy elvet; a fotó csak itt látszik ------------------------------------
  let jovaAllapot = "var";
  async function jovaMutat() {
    mutat("nezetJovahagyas");
    for (const b of document.querySelectorAll(".a-ful[data-allapot]")) b.setAttribute("aria-pressed", b.dataset.allapot === jovaAllapot ? "true" : "false");
    const d = $("jovaLista");
    d.innerHTML = '<p class="a-megj">Betöltés…</p>';
    let l;
    try { l = (await api(`/api/v1/admin/javitasok?allapot=${jovaAllapot}`)).javitasok; } catch (e) { d.innerHTML = `<p class="a-allapot hiba">${esc(e.message)}</p>`; return; }
    const osm = (lat, lon) => `<a href="https://www.openstreetmap.org/?mlat=${lat}&mlon=${lon}#map=18/${lat}/${lon}">${Number(lat).toFixed(5)}, ${Number(lon).toFixed(5)}</a>`;
    d.innerHTML = l.length ? l.map((j) => `<article class="a-jova-elem" data-id="${j.id}">
      <h2>${esc(j.tetel_cim || j.tetel)}</h2>
      <p class="a-megj">${esc(j.bekuldo)} · ${esc((j.letrehozva || "").slice(0, 16).replace("T", " "))} · ${j.pont} pont</p>
      ${j.valasz ? `<p><b>Válasz:</b> ${esc(j.valasz)}</p>` : ""}${j.szoveg ? `<p><b>Leírás:</b> ${esc(j.szoveg)}</p>` : ""}
      ${j.lat ? `<p><b>Pont a térképen:</b> ${osm(j.lat, j.lon)}</p>` : ""}
      ${j.fotok.map((f) => `<figure>${f.van ? `<img alt="Beküldött fotó" data-foto="${f.id}">` : '<p class="a-megj">A fotó már törölve.</p>'}
        <figcaption>${f.helyadat ? `${f.hely_forras === "telefon" ? "A telefon helye a fotózáskor" : "Helyadat a fotóban"}: ${osm(f.lat, f.lon)}` : "Nincs helyadat"}${f.keszult ? ` · ${esc(f.keszult)}` : ""}</figcaption></figure>`).join("")}
      <p><a href="#f-${encodeURIComponent(j.tetel)}">A feladat a térképen</a></p>
      ${j.allapot === "var" ? `<label class="a-blokk">Megjegyzés a beküldőnek (nem kötelező)<input name="megj" maxlength="500"></label>
      <div class="a-also"><button type="button" class="btn masodlagos" data-dontes="elvetve">Elvetem</button><button type="button" class="btn" data-dontes="elfogadva">Elfogadom</button></div>`
      : `<p class="a-megj">${JALL[j.allapot]}${j.dontes_ido ? ` (${esc(j.dontes_ido.slice(0, 10))})` : ""}${j.dontes_megj ? `: ${esc(j.dontes_megj)}` : ""}</p>`}
    </article>`).join("") : '<p class="a-megj">Nincs ilyen javítás.</p>';
    for (const img of d.querySelectorAll("img[data-foto]")) {  // a fotó csak bejelentkezve tölthető le: blobként
      fetch(`/api/v1/admin/foto/${img.dataset.foto}`, {headers: fej()}).then((r) => (r.ok ? r.blob() : null)).then((b) => { if (b) img.src = URL.createObjectURL(b); });
    }
  }
  async function jovaDontes(e) {
    const g = e.target.closest("button[data-dontes]");
    if (!g) return;
    const el = g.closest(".a-jova-elem");
    g.disabled = true;
    try {
      await api(`/api/v1/admin/javitas/${el.dataset.id}`, {method: "POST", body: JSON.stringify({allapot: g.dataset.dontes, megjegyzes: el.querySelector("input[name=megj]")?.value || ""})});
      el.remove();
    } catch (err) {
      g.disabled = false;
      let h = el.querySelector(".a-allapot");
      if (!h) { h = document.createElement("p"); h.className = "a-allapot hiba"; el.appendChild(h); }
      h.textContent = err.message;
    }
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
  let piszkozatUtan = false;  // a levélben kapott linkkel lépett be: a feladatok betöltése után vissza a piszkozathoz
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
    if (!(piszkozatUtan && token && belepesUtan())) utvonal();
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
    for (const b of document.querySelectorAll(".a-ful[data-szuro]")) b.addEventListener("click", () => { szuro = b.dataset.szuro; listaMutat(); });
    for (const b of document.querySelectorAll(".a-ful[data-allapot]")) b.addEventListener("click", () => { jovaAllapot = b.dataset.allapot; jovaMutat(); });
    $("belepUrlap").addEventListener("submit", belepesKer);
    $("kodUrlap").addEventListener("submit", kodBelepes);
    $("nevUrlap").addEventListener("submit", nevMent);
    $("kilepGomb").addEventListener("click", kilepes);
    $("jovaLista").addEventListener("click", jovaDontes);
    window.addEventListener("hashchange", utvonal);
    window.addEventListener("online", kiurit);
    // ha korábban már engedélyezte, rögtön figyeljük a helyet (különben csak a gombnyomásra kérdezünk)
    navigator.permissions?.query({name: "geolocation"}).then((p) => { if (p.state === "granted") helyKell(); }).catch(() => {});
    if ("serviceWorker" in navigator) navigator.serviceWorker.register("/app/sw.js", {scope: "/app/"}).catch(() => {});
    telepitesJavaslat();
    $("fotoKamera").addEventListener("change", fotoValasztas);
    $("fotoGaleria").addEventListener("change", fotoValasztas);
    kepBeallitas();
    linkesBelepes().then(fiokFrissit).then(() => betolt()).then(kiurit);
  }
  document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", indit) : indit();
})();
