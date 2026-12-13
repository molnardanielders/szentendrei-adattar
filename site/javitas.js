// SPDX-License-Identifier: EUPL-1.2
// szentendrei.hu – Javítás: a térképek bizonytalan tételei és a gépileg nem azonosítható közterületnevek, egymás alatt,
// mindegyik saját térképpel és űrlappal.
// Adat: /api/v1/parkolasi-zonak.json („javitas”), /api/v1/kozterulet-nevek.json (a nem biztos tételek) és
// /api/v1/terkepalap.json. A beküldés: POST /api/v1/javaslat,
// amelyből a szerver e-mailt küld a projektnek; tárolás nincs. Külső szolgáltató nincs.
(() => {
  "use strict";
  const $ = (s) => document.getElementById(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const megnyitva = Date.now();
  const terkepek = [];

  function alapterkep(m, ta) {
    const vaszon = L.canvas({padding: 1});
    const st = {
      hatar: () => ({color: css("--t-hatar"), weight: 2, dashArray: "8 5", fill: false}),
      viz: () => ({stroke: false, fillColor: css("--t-viz"), fillOpacity: 1}),
      zold: () => ({stroke: false, fillColor: css("--t-zold"), fillOpacity: 1}),
      vasut: () => ({color: css("--t-vasut"), weight: 2, dashArray: "6 4"}),
      epulet: () => ({color: css("--t-epulet-vonal"), weight: 0.6, fillColor: css("--t-epulet"), fillOpacity: 1}),
      parkolo: () => ({color: css("--t-parkolo-vonal"), weight: 1, dashArray: "3 3", fillColor: css("--t-parkolo"), fillOpacity: 0.9})
    };
    const fo = (h) => ["primary", "secondary", "tertiary", "trunk"].includes(h);
    const utcak = ta.features.filter((f) => f.properties.f === "utca");
    L.geoJSON({type: "FeatureCollection", features: ta.features.filter((f) => st[f.properties.f])}, {renderer: vaszon, interactive: false, style: (f) => st[f.properties.f]()}).addTo(m);
    L.geoJSON({type: "FeatureCollection", features: utcak}, {renderer: vaszon, interactive: false, style: (f) => ({color: css("--surface"), weight: fo(f.properties.h) ? 8 : 5})}).addTo(m);
    L.geoJSON({type: "FeatureCollection", features: utcak}, {renderer: vaszon, interactive: false, style: (f) => ({color: css("--t-utca"), weight: fo(f.properties.h) ? 1.4 : 1})}).addTo(m);
    const hely = {};
    for (const f of utcak) { const c = f.geometry.coordinates; if (!hely[f.properties.n] || c.length > hely[f.properties.n].length) hely[f.properties.n] = c; }
    const nevek = L.layerGroup(Object.entries(hely).map(([n, c]) => { const k = c[Math.floor(c.length / 2)];
      return L.tooltip({permanent: true, direction: "center", className: "p-unev", interactive: false}).setLatLng([k[1], k[0]]).setContent(esc(n)); }));
    const kell = () => (m.getZoom() >= 16 ? nevek.addTo(m) : nevek.remove());
    m.on("zoomend", kell);
    return kell;
  }

  const urlapHtml = (lehetosegek, kerdes) => `<form class="j-urlap" novalidate>
        <fieldset><legend>${esc(kerdes)}</legend>
          ${lehetosegek.map((l) => `<label><input type="radio" name="valasz" value="${esc(l)}"> ${esc(l)}</label>`).join("")}
        </fieldset>
        <label class="j-blokk">Megjegyzés (nem kötelező)<textarea name="szoveg" maxlength="1500" rows="3"></textarea></label>
        <label class="j-blokk">E-mail-cím, ha választ kér (nem kötelező)<input type="email" name="email" maxlength="200" autocomplete="email"></label>
        <label class="j-hozza"><input type="checkbox" name="hozzajarulas"> Hozzájárulok, hogy az e-mail-címemet a válaszhoz használják (lásd: <a href="/adatkezeles">adatkezelés</a>).</label>
        <label class="j-csapda" aria-hidden="true">Weboldal<input name="weboldal" tabindex="-1" autocomplete="off"></label>
        <div class="j-gombok"><button class="btn" type="submit">Javaslat elküldése</button><span class="j-allapot" role="status" aria-live="polite"></span></div>
      </form>`;

  function ujTerkep(id, ta, cim) {
    const m = L.map(id, {scrollWheelZoom: false, minZoom: 12});
    m.attributionControl.setPrefix(false).addAttribution('© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>');
    m.on("click focus", () => m.scrollWheelZoom.enable());
    m.on("mouseout blur", () => m.scrollWheelZoom.disable());
    const nevekKell = alapterkep(m, ta);
    let pont = null, jel = null;
    m.on("click", (e) => {
      pont = [Number(e.latlng.lat.toFixed(6)), Number(e.latlng.lng.toFixed(6))];
      jel?.remove();
      jel = L.circleMarker(e.latlng, {radius: 9, color: "#fff", weight: 3, fillColor: css("--j-pont"), fillOpacity: 1}).addTo(m)
        .bindTooltip("Az Ön jelölése").openTooltip();
    });
    terkepek.push(m);
    return {m, nevekKell, pontKer: () => pont, pontTorol: () => { jel?.remove(); pont = null; }};
  }

  // Közterületnév, amelyet a saját szabályaink szerint gép nem tud biztosan azonosítani (pipeline/nevfeloldas.py).
  function nevKartya(t, i, ta) {
    const d = document.createElement("section");
    d.className = "j-tetel";
    d.id = `t-${t.id}`;
    const hol = (t.forrasok || []).map((h) => h.url ? `<a href="${esc(h.url)}">${esc(h.forras)}</a>` : esc(h.forras)).join("; ");
    const jeloltek = [...new Set([t.nev, ...(t.jeloltek || [])].filter(Boolean))];
    const kerdes = jeloltek.length
      ? `Pontosan ilyen nevű szentendrei közterületet nem ismerünk. Valószínűleg elírás vagy más névalak; a hozzá legközelebb álló létező ${jeloltek.length > 1 ? "nevek" : "név"}: ${jeloltek.join(", ")}. A térkép a forrásban megadott környéket is mutatja. Melyikről lehet szó?`
      : "Ilyen nevű szentendrei közterületet nem ismerünk, és hasonlót sem találtunk. Létezik ilyen hely?";
    const lehetosegek = [...jeloltek.map((j) => `${j}: erről van szó`), "Létező közterület, pontosan így hívják",
                         "Nem közterület (pl. dűlő, városrész, terület neve)", "Nem tudom"];
    d.innerHTML = `<h2><span class="j-szam">${i + 1}</span>„${esc(t.eredeti)}”</h2>
      <p class="j-sor">Hol szerepel: ${hol}</p>
      <p>${esc(kerdes)}</p>
      <div class="j-terkep" id="jt-${t.id}" role="region" aria-label="Térkép: ${esc(t.eredeti)}"></div>
      <ul class="j-jelmagy">${jeloltek.map((j) => `<li><i class="j-alt"></i>${esc(j)}</li>`).join("")}
        ${t.kozep ? '<li><i class="j-hatar"></i>Szaggatott kör: a környék, ahol a forrás szerint lennie kell (a körzet közepe)</li>' : ""}
        <li><i class="j-pont"></i>Ha tudja, hol van, kattintson a helyére a térképen.</li></ul>
      ${urlapHtml(lehetosegek, "Mit tud róla?")}`;
    $("jNevek").appendChild(d);
    const {m, nevekKell, pontKer, pontTorol} = ujTerkep(`jt-${t.id}`, ta);
    const kis = new Set(jeloltek.map((j) => j.toLowerCase()));
    const vonalak = ta.features.filter((f) => f.properties.f === "utca" && kis.has(String(f.properties.n || "").toLowerCase()));
    if (vonalak.length) {
      const r = L.geoJSON({type: "FeatureCollection", features: vonalak}, {style: () => ({color: css("--j-alt") || "#555", weight: 5, opacity: 0.95, dashArray: "8 6"}),
        onEachFeature: (f, l) => l.bindTooltip(esc(f.properties.n))}).addTo(m);
      const b = r.getBounds();
      if (t.kozep) b.extend([t.kozep[0], t.kozep[1]]);
      m.fitBounds(b.pad(0.6), {maxZoom: 17});
    } else if (t.kozep) {
      m.setView(t.kozep, 15);
    } else {
      m.setView([47.6655, 19.077], 13);
    }
    if (t.kozep) L.circle(t.kozep, {radius: 300, color: css("--j-fo") || "#555", weight: 1, dashArray: "4 4", fill: false, interactive: false}).addTo(m)
      .bindTooltip("A forrás szerint ezen a környéken");
    nevekKell();
    bekuld(d, t.id, pontKer, pontTorol);
  }

  function tetelKartya(t, i, ta) {
    const d = document.createElement("section");
    d.className = "j-tetel";
    d.id = `t-${t.id}`;
    const lehetosegek = [...t.jeloltek.filter((j) => j.properties.tipus !== "hatar").map((j) => j.properties.cim), "Egyik sem", "Nem tudom"];
    d.innerHTML = `<h2><span class="j-szam">${i + 1}</span>${esc(t.cim)}</h2>
      <p class="j-sor">${esc(t.rendelet)} rendelet, 1. melléklet: ${esc(t.sorok.join(", "))}</p>
      <p>${esc(t.kerdes)}</p>
      <div class="j-terkep" id="jt-${t.id}" role="region" aria-label="Térkép: ${esc(t.cim)}"></div>
      <ul class="j-jelmagy">${t.jeloltek.map((j) => `<li><i class="j-${esc(j.properties.tipus)}"></i>${esc(j.properties.cim)}</li>`).join("")}
        <li><i class="j-pont"></i>Kattintson a térképre, ha meg akar jelölni egy helyet.</li></ul>
      ${urlapHtml(lehetosegek, "Melyik a jó?")}`;
    $("jTetelek").appendChild(d);

    const {m, nevekKell, pontKer, pontTorol} = ujTerkep(`jt-${t.id}`, ta);
    const reteg = L.geoJSON({type: "FeatureCollection", features: t.jeloltek}, {style: (f) => {
      const tip = f.properties.tipus, szin = css(`--j-${tip}`) || "#555";
      return {color: szin, weight: tip === "fo" ? 6 : 4, opacity: 0.95, dashArray: tip === "alt" ? "8 6" : null, fillColor: szin, fillOpacity: tip === "fo" ? 0.4 : 0.2};
    }, onEachFeature: (f, l) => l.bindTooltip(esc(f.properties.cim))}).addTo(m);
    const fo = t.jeloltek.filter((j) => j.properties.tipus === "fo");
    if (t.jeloltek.length) {
      m.fitBounds(L.geoJSON({type: "FeatureCollection", features: fo.length ? fo : t.jeloltek}).getBounds().pad(1.2), {maxZoom: 17});
    } else {
      m.setView([47.6655, 19.077], 15);
    }
    nevekKell();
    bekuld(d, t.id, pontKer, pontTorol);
  }

  function bekuld(d, id, pontKer, pontTorol) {
    const urlap = d.querySelector("form");
    urlap.addEventListener("submit", async (e) => {
      e.preventDefault();
      const allapot = d.querySelector(".j-allapot");
      const gomb = urlap.querySelector("button");
      const ad = new FormData(urlap);
      const email = String(ad.get("email") || "").trim();
      if (email && !ad.get("hozzajarulas")) { allapot.textContent = "Ha választ kér, kérjük, pipálja be a hozzájárulást."; return; }
      const pont = pontKer();
      if (!ad.get("valasz") && !String(ad.get("szoveg") || "").trim() && !pont) { allapot.textContent = "Kérjük, válasszon, jelöljön a térképen, vagy írjon megjegyzést."; return; }
      gomb.disabled = true;
      allapot.textContent = "Küldés…";
      try {
        const v = await fetch("/api/v1/javaslat", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({
          tetel: id, valasz: ad.get("valasz") || "", szoveg: ad.get("szoveg") || "", pont, email,
          hozzajarulas: !!ad.get("hozzajarulas"), kitoltve_mp: Math.round((Date.now() - megnyitva) / 1000), weboldal: ad.get("weboldal") || ""})});
        const j = await v.json().catch(() => ({}));
        if (!v.ok) throw new Error(j.detail || "A küldés nem sikerült.");
        allapot.textContent = j.uzenet || "Köszönjük!";
        urlap.reset();
        pontTorol();
      } catch (err) {
        allapot.textContent = typeof err.message === "string" ? err.message : "A küldés nem sikerült. Kérjük, próbálja újra később.";
        gomb.disabled = false;
        return;
      }
      setTimeout(() => { gomb.disabled = false; }, 4000);
    });
  }

  async function indit() {
    if (!window.L || !$("jTetelek")) return;
    const tolt = (u) => fetch(u, {cache: "no-cache"}).then((r) => { if (!r.ok) throw new Error(u); return r.json(); });
    let ta;
    try {
      ta = await tolt("/api/v1/terkepalap.json");
    } catch (e) {
      $("jOsszegzes").textContent = "A tételek most nem tölthetők be. Kérjük, próbálja újra később.";
      return;
    }
    const [z, n] = await Promise.all([tolt("/api/v1/parkolasi-zonak.json").catch(() => null), tolt("/api/v1/kozterulet-nevek.json").catch(() => null)]);
    const tetelek = z?.javitas || [];
    const nevek = (n?.tetelek || []).filter((t) => !t.biztos && t.id);
    $("jOsszegzes").textContent = !z ? "A parkolási tételek most nem tölthetők be. Kérjük, próbálja újra később."
      : tetelek.length
        ? `${tetelek.length} tételben kérünk segítséget. Mindegyiknél egy térkép mutatja, hova tettük volna; válassza ki a jót, jelöljön a térképen, vagy írja meg, mit lát a helyszínen.`
        : "Most nincs bizonytalan tétel. Köszönjük, ha korábban segített!";
    tetelek.forEach((t, i) => tetelKartya(t, i, ta));
    $("jNevOsszegzes").textContent = !n ? "A közterületnevek most nem tölthetők be. Kérjük, próbálja újra később."
      : nevek.length
        ? `${nevek.length} közterületnevet nem tudunk biztosan azonosítani. Ha ismeri a helyet, segítsen!`
        : "Most minden közterületnevet azonosítottunk. Köszönjük, ha korábban segített!";
    nevek.forEach((t, i) => nevKartya(t, i, ta));
    if (location.hash) document.querySelector(location.hash)?.scrollIntoView();
  }
  document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", indit) : indit();
})();
