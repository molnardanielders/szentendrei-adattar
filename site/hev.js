// SPDX-License-Identifier: EUPL-1.2
// HÉV-oldal: a /api/v1/hev.json-ból (a pipeline/kozlekedes.py éjjelente frissíti a BKK menetrendjéből és a hírekből).
// Az idő mindig budapesti idő szerint; a 24 óra utáni GTFS-időpont („24:14”) a következő nap hajnala.
(function () {
  "use strict";
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const NAPNEV = ["vasárnap", "hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat"];

  function budapest() {
    const r = {};
    new Intl.DateTimeFormat("en-CA", {timeZone: "Europe/Budapest", year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23"}).formatToParts(new Date()).forEach((p) => { r[p.type] = p.value; });
    return {datum: `${r.year}-${r.month}-${r.day}`, perc: (+r.hour) * 60 + (+r.minute)};
  }
  const percre = (ido) => { const [o, p] = ido.split(":").map(Number); return o * 60 + p; };
  const kiir = (ido) => { const [o, p] = ido.split(":").map(Number); return `${o % 24}:${String(p).padStart(2, "0")}`; };

  function napCimke(datum, ma) {
    const d = new Date(datum + "T12:00:00");
    const kul = Math.round((d - new Date(ma + "T12:00:00")) / 864e5);
    const nev = NAPNEV[d.getDay()];
    return kul === 0 ? `ma (${nev})` : kul === 1 ? `holnap (${nev})` : `${nev}, ${datum.slice(5).replace("-", ". ")}.`;
  }

  const IRANYOK = [["Budapest felé", "Szentendréről Budapestre"], ["Szentendre felé", "Budapestről Szentendrére"]];
  const TAROLO = "szentendrei-hev";
  // A választás a böngészőben megmarad (irány és irányonként a megálló); ha a tároló nem érhető el, nem baj.
  let adat, most, valasztas = {nap: null, irany: "Budapest felé", allomas: {"Budapest felé": "Szentendre", "Szentendre felé": "Batthyány tér"}};
  try { const t = JSON.parse(localStorage.getItem(TAROLO) || "null"); if (t && t.irany) valasztas = {...valasztas, irany: t.irany, allomas: {...valasztas.allomas, ...t.allomas}}; } catch (e) { /* nincs tároló */ }
  const ment = () => { try { localStorage.setItem(TAROLO, JSON.stringify({irany: valasztas.irany, allomas: valasztas.allomas})); } catch (e) { /* nincs tároló */ } };

  // Vezérlők: az irány szegmentált kapcsoló (két lehetőség, mindig látszik), a megálló és a nap lenyíló lista
  // (sok lehetőség, kevés hely). Mind felirattal, a választás azonnal érvényes.
  function vezerlok(iranyok, allomasok, napok) {
    const opcio = (ertek, szoveg, aktiv) => `<option value="${esc(ertek)}"${ertek === aktiv ? " selected" : ""}>${esc(szoveg)}</option>`;
    return `<div class="h-vezerlok">
      <div class="h-mezo h-mezo-irany"><span class="h-cimke" id="hIranyCimke">Irány</span>
        <div class="h-szegmens" role="radiogroup" aria-labelledby="hIranyCimke" id="hIrany">${iranyok.map(([ertek, szoveg]) =>
          `<button type="button" role="radio" data-ertek="${esc(ertek)}" aria-checked="${ertek === valasztas.irany}"${ertek === valasztas.irany ? "" : ' tabindex="-1"'}>${esc(szoveg)}</button>`).join("")}</div></div>
      <div class="h-mezo"><label class="h-cimke" for="hAllomas">Honnan indul?</label>
        <select id="hAllomas">${allomasok.map((a) => opcio(a, a, valasztas.allomas[valasztas.irany])).join("")}</select></div>
      <div class="h-mezo"><label class="h-cimke" for="hNap">Melyik nap?</label>
        <select id="hNap">${napok.map((d) => opcio(d, napCimke(d, most.datum), valasztas.nap)).join("")}</select></div>
    </div>`;
  }

  function rajzol() {
    const napok = Object.keys(adat.menetrend?.napok || {});
    if (!valasztas.nap || !napok.includes(valasztas.nap)) valasztas.nap = napok.includes(most.datum) ? most.datum : napok[0];
    const nap = adat.menetrend.napok[valasztas.nap] || {};
    // Előbb az irány (Szentendréről vagy Szentendrére), utána a megálló: Budapest felé a szentendrei megállók,
    // Szentendre felé elöl a budapesti felszállóhelyek (Batthyány tér, Békásmegyer), utánuk Pannóniatelep.
    const iranyok = IRANYOK.filter(([ir]) => Object.values(nap).some((m) => (m[ir] || []).length));
    if (!iranyok.some(([ir]) => ir === valasztas.irany)) valasztas.irany = iranyok[0]?.[0] || "Budapest felé";
    // A megállók a vonal sorrendjében: Szentendre felé Budapesttől, Budapest felé Szentendrétől.
    const allomasok = (adat.menetrend.allomasok || []).map((a) => a.nev).filter((a) => ((nap[a] || {})[valasztas.irany] || []).length);
    if (valasztas.irany === "Budapest felé") allomasok.reverse();
    if (!allomasok.includes(valasztas.allomas[valasztas.irany])) valasztas.allomas[valasztas.irany] = allomasok[0];
    const allomas = valasztas.allomas[valasztas.irany];
    const lista = (nap[allomas] || {})[valasztas.irany] || [];

    let kovetkezo = "";
    if (valasztas.nap === most.datum) {
      const kov = lista.filter((x) => percre(x.ido) >= most.perc).slice(0, 3);
      kovetkezo = kov.length
        ? `<p class="h-kov"><b>Következő indulások:</b> ${kov.map((x) => `<span class="h-ido">${esc(kiir(x.ido))}</span>`).join(" ")} <span class="h-cel">(${esc(kov[0].cel)} felé)</span></p>`
        : `<p class="h-kov">Ma innen már nem indul több szerelvény ebbe az irányba.</p>`;
    }
    const orak = new Map();
    lista.forEach((x) => { const o = Math.floor(percre(x.ido) / 60); if (!orak.has(o)) orak.set(o, []); orak.get(o).push(x); });
    const celok = [...new Set(lista.map((x) => x.cel))];
    const tabla = lista.length ? `<table class="h-tabla"><caption class="sr">Indulások óránként</caption>
      <thead><tr><th scope="col">Óra</th><th scope="col">Perc</th></tr></thead><tbody>` +
      [...orak.entries()].map(([o, l]) => `<tr><th scope="row">${o % 24}${o >= 24 ? "*" : ""}</th><td>${l.map((x) => {
        const mult = valasztas.nap === most.datum && percre(x.ido) < most.perc;
        return `<span class="${mult ? "h-mult" : ""}"${celok.length > 1 ? ` title="${esc(x.cel)}"` : ""}>${esc(x.ido.slice(3))}${celok.length > 1 && x.cel !== celok[0] ? "<sup>" + esc(x.cel[0]) + "</sup>" : ""}</span>`;
      }).join(" ")}</td></tr>`).join("") + "</tbody></table>" +
      ([...orak.keys()].some((o) => o >= 24) ? `<p class="u-megj">* éjfél után, a következő nap hajnalán.</p>` : "") +
      (celok.length > 1 ? `<p class="u-megj">Felső index: ${celok.slice(1).map((c) => `<sup>${esc(c[0])}</sup> = ${esc(c)} felé`).join(", ")}; a többi ${esc(celok[0])} felé.</p>` : `<p class="u-megj">Minden indulás ${esc(celok[0])} felé.</p>`)
      : `<p>Ezen a napon nincs indulás ebbe az irányba.</p>`;

    const fokusz = document.activeElement?.closest?.("#hIrany") ? "hIrany" : document.activeElement?.id;
    document.getElementById("hMenetrend").innerHTML = vezerlok(iranyok, allomasok, napok) +
      `<h3>${esc(allomas)} → ${esc(valasztas.irany)} · ${esc(napCimke(valasztas.nap, most.datum))} · ${lista.length} indulás</h3>` +
      kovetkezo + tabla;

    const iranyValt = (ertek) => { valasztas.irany = ertek; ment(); rajzol(); };
    const iranyGomb = document.getElementById("hIrany");
    iranyGomb.addEventListener("click", (e) => { const b = e.target.closest("button[data-ertek]"); if (b) iranyValt(b.dataset.ertek); });
    iranyGomb.addEventListener("keydown", (e) => {   // rádiócsoport: nyilakkal is váltható
      if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) return;
      e.preventDefault();
      const i = iranyok.findIndex(([ir]) => ir === valasztas.irany);
      iranyValt(iranyok[(i + (e.key === "ArrowLeft" || e.key === "ArrowUp" ? iranyok.length - 1 : 1)) % iranyok.length][0]);
    });
    document.getElementById("hAllomas").addEventListener("change", (e) => { valasztas.allomas[valasztas.irany] = e.target.value; ment(); rajzol(); });
    document.getElementById("hNap").addEventListener("change", (e) => { valasztas.nap = e.target.value; rajzol(); });
    // Újrarajzolás után a fókusz ott marad, ahol volt (billentyűzettel használóknak).
    if (fokusz === "hIrany") document.querySelector('#hIrany [aria-checked="true"]')?.focus();
    else if (fokusz === "hAllomas" || fokusz === "hNap") document.getElementById(fokusz)?.focus();
  }

  async function indul() {
    const allapot = document.getElementById("hBetolt");
    try {
      const r = await fetch("/api/v1/hev.json", {cache: "no-cache"});
      if (!r.ok) throw new Error(r.status);
      adat = await r.json();
    } catch (e) {
      allapot.textContent = "Az adatok most nem tölthetők be. Próbálja újra később.";
      return;
    }
    most = budapest();
    // Hírek: ami a címe szerint már lezajlott, az nem kell (a gyűjtő is kiszűri, de éjjel fut).
    const hirek = (adat.hirek || []).filter((h) => !h.vege || h.vege >= most.datum);
    if (hirek.length) {
      document.getElementById("hHirek").innerHTML = "<ul class=\"h-hirek\">" + hirek.map((h) => `<li><b>${esc(h.datum)}</b> – <a href="${esc(h.url)}">${esc(h.cim)}</a> <span class="h-kiado">(${esc(h.kiado)})</span></li>`).join("") + "</ul>";
      document.getElementById("hHirekResz").hidden = false;
    }
    // Döntések: az elmúlt egy év látszik, a korábbiak egy gombbal nyílnak.
    const evHatar = `${+most.datum.slice(0, 4) - 1}${most.datum.slice(4)}`;
    const dont = adat.dontesek || [];
    const friss = dont.filter((d) => d.datum >= evHatar), regi = dont.filter((d) => d.datum < evHatar);
    const elem = (d) => `<li><a href="${esc(d.url)}">${esc(d.cim)}</a> <span class="h-kiado">(${esc(d.datum)})</span></li>`;
    document.getElementById("hDontesek").innerHTML = !dont.length
      ? "<p>Nincs ilyen dokumentum az adattárban.</p>"
      : (friss.length ? `<ul class="h-dontesek">${friss.map(elem).join("")}</ul>`
                      : `<p class="h-csendes">Az elmúlt egy évben nem született HÉV-ről szóló döntés. A legutóbbi: ${esc(dont[0].datum.replaceAll("-", ". "))}.</p>`) +
        (regi.length ? `<details class="h-korabbi"><summary>Korábbi döntések (${regi.length})</summary><ul class="h-dontesek">${regi.map(elem).join("")}</ul></details>` : "");
    if (adat.menetrend?.napok) rajzol();
    else document.getElementById("hMenetrend").innerHTML = "<p>A menetrend most nem érhető el.</p>";
    // Frissítés: alul; felül csak akkor, ha baj van (régi adat, lejáró menetrend).
    const ig = adat.menetrend?.ervenyes_ig;
    const igDatum = ig ? `${ig.slice(0, 4)}-${ig.slice(4, 6)}-${ig.slice(6)}` : null;
    const pont = (d) => d.replaceAll("-", ". ") + ".";
    document.getElementById("hFrissitve").textContent = `Frissítve: ${pont(adat.frissitve)}` +
      (igDatum ? ` A menetrend-adatbázis ${igDatum.replaceAll("-", ". ")}-ig érvényes.` : "");
    const napja = Math.round((new Date(most.datum + "T12:00:00") - new Date(adat.frissitve + "T12:00:00")) / 864e5);
    const gond = [];
    if (napja >= 2) gond.push(`Az adatok ${napja} napja nem frissültek (utoljára: ${pont(adat.frissitve)}).`);
    if (igDatum && igDatum < most.datum) gond.push("A menetrend-adatbázis érvényessége lejárt, az indulások eltérhetnek.");
    if (gond.length) { allapot.textContent = gond.join(" ") + " Az aktuális menetrendet a BKK FUTÁR-ban is megnézheti."; allapot.classList.add("h-hiba"); }
    else allapot.hidden = true;
  }
  indul();
})();
