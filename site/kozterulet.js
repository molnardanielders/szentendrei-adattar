// SPDX-License-Identifier: EUPL-1.2
// szentendrei.hu – közterület-oldal: a következő hulladékszállítási időpontok a böngészőben számolódnak (az oldal
// statikus, így nem kell naponta újragenerálni). Adat: a .kt-kovetkezo elem data-hulladek attribútuma.
(() => {
  "use strict";
  const HONAPOK = ["január", "február", "március", "április", "május", "június", "július", "augusztus", "szeptember", "október", "november", "december"];
  const NAPOK = ["vasárnap", "hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat"];
  function ma() {
    const [e, h, n] = new Intl.DateTimeFormat("en-CA", {timeZone: "Europe/Budapest"}).format(new Date()).split("-").map(Number);
    return new Date(e, h - 1, n);
  }
  const datum = (d) => `${HONAPOK[d.getMonth()]} ${d.getDate()}. (${NAPOK[d.getDay()]})`;
  function kovetkezok(evek, mezo, db = 3) {
    const tol = ma(), ki = [];
    for (const t of evek) for (const k of t.k) k[mezo].forEach((napok, h) => napok.forEach((n) => {
      const d = new Date(t.ev, h, n);
      if (d >= tol) ki.push([d, k.korzet]);
    }));
    ki.sort((a, b) => a[0] - b[0]);
    return ki.filter((x, i) => i === 0 || +x[0] !== +ki[i - 1][0]).slice(0, db);
  }
  // A teljes térkép (alaptérkép az épületekkel, vízzel, zölddel és utcanevekkel) a statikus rajz helyére.
  async function terkep() {
    const doboz = document.querySelector(".kt-terkep-doboz[data-vonalak]");
    if (!doboz || !window.L || !window.SzTerkep) return;
    let vonalak;
    try { vonalak = JSON.parse(doboz.dataset.vonalak); } catch { return; }
    try {
      const [ta] = await SzTerkep.json(["/api/v1/terkepalap.json"]);
      const div = document.createElement("div");
      div.className = "kt-terkep-elo";
      div.id = "ktTerkep";
      div.setAttribute("role", "region");
      div.setAttribute("aria-label", doboz.querySelector("svg")?.getAttribute("aria-label") || "Térkép");
      doboz.replaceChildren(div);
      const t = SzTerkep.uj("ktTerkep");
      SzTerkep.alap(t, ta);
      const stilus = () => ({color: SzTerkep.css("--danube"), weight: 6, opacity: 0.9, lineCap: "round", lineJoin: "round"});
      const reteg = L.geoJSON({type: "MultiLineString", coordinates: vonalak}, {style: stilus, interactive: false}).addTo(t);
      t.fitBounds(reteg.getBounds(), {padding: [40, 40], maxZoom: 17});
      SzTerkep.temaValtas(() => { SzTerkep.alap(t, ta); reteg.setStyle(stilus()); });
    } catch {
      // ha az alaptérkép nem tölthető be, marad a statikus rajz
    }
  }

  function indit() {
    terkep();
    const el = document.querySelector(".kt-kovetkezo[data-hulladek]");
    if (!el) return;
    let adat;
    try { adat = JSON.parse(el.dataset.hulladek); } catch { return; }
    if (!adat.length) return;
    const tobbKorzet = adat.some((t) => t.k.length > 1);
    const sor = (lista) => lista.length ? lista.map(([d, k]) => datum(d) + (tobbKorzet ? ` (${k})` : "")).join(", ") : "a naptárban már nincs";
    el.textContent = `Következő szelektív: ${sor(kovetkezok(adat, "szelektiv"))}. Következő zöldhulladék: ${sor(kovetkezok(adat, "zold"))}.`;
  }
  document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", indit) : indit();
})();
