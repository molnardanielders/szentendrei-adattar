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
  function indit() {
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
