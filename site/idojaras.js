// SPDX-License-Identifier: EUPL-1.2
// Időjárás-oldal: a /api/v1/idojaras.json-ból (a pipeline/idojaras.py negyedóránként frissíti).
// Előrejelzés: Open-Meteo. Figyelmeztetés: HungaroMet, változtatás nélkül (a jelenség nevét és a fokozatot szó szerint).
// A tartalombiztonsági szabály (CSP) nem enged beágyazott style-t: a színek osztályokból, a méretek JS-ből jönnek.
(function () {
  "use strict";
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const NAPNEV = ["vasárnap", "hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat"];
  const HONAP = ["jan.", "febr.", "márc.", "ápr.", "máj.", "jún.", "júl.", "aug.", "szept.", "okt.", "nov.", "dec."];
  const fok = (x) => (x == null ? "–" : `${x < 0 ? "−" : ""}${Math.abs(x)}°`);
  const fokC = (x) => (x == null ? "–" : `${x < 0 ? "−" : ""}${String(Math.abs(x)).replace(".", ",")} °C`);

  // --- Égbolt-ikonok (lapos, vonalas rajz; a színek a style.css --i-* változóiból) ---
  const FELHO = "M20 52 h26 a9 9 0 0 0 1-18 a12 12 0 0 0-23-3 a9 9 0 0 0-4 21 z";
  const FELHO_FENT = "M14 36 h30 a9 9 0 0 0 1-18 a12 12 0 0 0-23-3 a9 9 0 0 0-8 21 z";
  const SUGAR = (cx, cy, r1, r2, db) => Array.from({length: db}, (_, k) => {
    const a = (Math.PI * 2 * k) / db;
    return `<line x1="${(cx + r1 * Math.cos(a)).toFixed(1)}" y1="${(cy + r1 * Math.sin(a)).toFixed(1)}" x2="${(cx + r2 * Math.cos(a)).toFixed(1)}" y2="${(cy + r2 * Math.sin(a)).toFixed(1)}"/>`;
  }).join("");
  const RAJZ = {
    "derult": `<g class="ik-sugar">${SUGAR(32, 32, 19, 26, 8)}</g><circle class="ik-nap" cx="32" cy="32" r="12"/>`,
    "reszben": `<g class="ik-sugar vekony">${SUGAR(24, 24, 14, 19, 8)}</g><circle class="ik-nap" cx="24" cy="24" r="10"/><path class="ik-felho" d="${FELHO}"/>`,
    "borult": `<path class="ik-felho hatso" d="M10 38 h24 a8 8 0 0 0 1-16 a11 11 0 0 0-21-3 a8 8 0 0 0-4 19 z"/><path class="ik-felho" d="${FELHO}"/>`,
    "kod": `<path class="ik-felho" d="M16 34 h28 a9 9 0 0 0 1-18 a12 12 0 0 0-23-3 a9 9 0 0 0-6 21 z"/><g class="ik-kod"><line x1="10" y1="42" x2="46" y2="42"/><line x1="18" y1="50" x2="54" y2="50"/><line x1="8" y1="58" x2="40" y2="58"/></g>`,
    "eso": `<path class="ik-felho" d="${FELHO_FENT}"/><g class="ik-eso"><line x1="20" y1="43" x2="17" y2="51"/><line x1="30" y1="43" x2="27" y2="51"/><line x1="40" y1="43" x2="37" y2="51"/><line x1="25" y1="53" x2="22" y2="61"/><line x1="35" y1="53" x2="32" y2="61"/></g>`,
    "ho": `<path class="ik-felho" d="${FELHO_FENT}"/><g class="ik-ho"><circle cx="19" cy="45" r="2.8"/><circle cx="31" cy="44" r="2.8"/><circle cx="43" cy="46" r="2.8"/><circle cx="25" cy="55" r="2.8"/><circle cx="38" cy="56" r="2.8"/></g>`,
    "zivatar": `<path class="ik-felho hatso" d="${FELHO_FENT}"/><path class="ik-villam" d="M33 38 l-8 12 h7 l-4 11 l12-15 h-7 l4-8 z"/><g class="ik-eso"><line x1="18" y1="43" x2="15" y2="51"/><line x1="48" y1="43" x2="45" y2="51"/></g>`,
    "derult-ejjel": `<path class="ik-hold" d="M36 10 a22 22 0 1 0 18 34 a17 17 0 0 1-18-34 z"/><g class="ik-csillag"><circle cx="50" cy="14" r="1.8"/><circle cx="56" cy="28" r="1.3"/><circle cx="44" cy="22" r="1.1"/></g>`,
    "felhos-ejjel": `<path class="ik-hold" d="M26 6 a18 18 0 1 0 15 28 a14 14 0 0 1-15-28 z"/><path class="ik-felho" d="M20 54 h26 a9 9 0 0 0 1-18 a12 12 0 0 0-23-3 a9 9 0 0 0-4 21 z"/>`,
  };
  const ikon = (tipus, meret, cimke) => `<svg class="i-ikon" viewBox="0 0 64 64" width="${meret}" height="${meret}" ${cimke ? `role="img" aria-label="${esc(cimke)}"` : 'aria-hidden="true"'}>${RAJZ[tipus] || RAJZ.borult}</svg>`;

  // --- Idő ---
  function napCimke(datum, i) {
    const d = new Date(datum + "T12:00:00");
    const nev = NAPNEV[d.getDay()];
    return {nap: i === 0 ? "Ma" : i === 1 ? "Holnap" : nev[0].toUpperCase() + nev.slice(1), datum: `${HONAP[d.getMonth()]} ${d.getDate()}.`};
  }
  const ora = (iso) => `${+iso.slice(11, 13)}:00`;
  const percek = (iso) => Math.round((Date.now() - new Date(iso).getTime()) / 6e4);
  const kor = (iso) => { const p = percek(iso); return p < 90 ? `${p} perce` : p < 48 * 60 ? `${Math.round(p / 60)} órája` : `${Math.round(p / 1440)} napja`; };
  const idopont = (iso) => `${iso.slice(0, 10).replaceAll("-", ". ")}. ${iso.slice(11, 16)}`;

  // --- Figyelmeztetés (HungaroMet, változtatás nélkül) ---
  function figyelmeztetes(f) {
    if (!f) return "";
    const tetelek = [
      ["riasztas", "Riasztás a Szentendrei járásra (a következő órákra)"],
      ["ma", "Figyelmeztető előrejelzés Pest megyére – ma"],
      ["holnap", "Figyelmeztető előrejelzés Pest megyére – holnap"],
    ].map(([k, cim]) => [k, cim, f[k]]).filter(([, , e]) => e);
    const vanok = tetelek.filter(([, , e]) => e.allapot === "van");
    const ismeretlen = tetelek.filter(([, , e]) => e.allapot === "ismeretlen");
    const forras = `<p class="i-f-forras">${esc(f.hivatkozas)} · <a href="${esc(f.oldal)}">A HungaroMet veszélyjelző oldala</a></p>`;
    let html = "";
    for (const [, cim, e] of vanok) {
      const max = Math.max(...e.esemenyek.map((x) => +x.fokozat || 1));
      html += `<div class="i-figy i-f${Math.min(max, 3)}" role="alert"><p class="i-f-cim">${esc(cim)}</p><ul>` +
        e.esemenyek.map((x) => `<li><b>${esc(x.jelenseg)}</b> – ${esc(x.fokozat_nev)}</li>`).join("") +
        `</ul><p class="i-f-kiadva">Kiadva: ${esc(e.kiadva)}</p>${forras}</div>`;
    }
    if (ismeretlen.length && !vanok.length) {
      html += `<div class="i-figy i-f1" role="alert"><p class="i-f-cim">A HungaroMet figyelmeztetést adott ki az ország egyes részeire.</p>
        <p>Hogy Szentendrét vagy Pest megyét érinti-e, a <a href="${esc(f.oldal)}">HungaroMet veszélyjelző oldalán</a> nézheti meg; a fájljukból ezt most nem tudtuk biztosan kiolvasni.</p>${forras}</div>`;
    }
    return html;
  }

  function szoveges(f) {
    const sz = f?.szoveges?.bekezdesek;
    if (!sz?.length) return "<p>A szöveges előrejelzés most nem érhető el.</p>";
    return `<div class="i-szoveges">${sz.map((b, i) => `<p${i === 0 ? ' class="i-sz-cim"' : ""}>${b.map(esc).join("<br>")}</p>`).join("")}</div>` +
      `<p class="i-f-forras">${esc(f.hivatkozas)} · <a href="${esc(f.szoveges.fajl)}">a forrásfájl</a></p>`;
  }

  // --- Előrejelzés ---
  function mostKartya(e) {
    const m = e.most;
    const reszletek = [
      ["Szél", m.szel_kmh == null ? "–" : `${m.szel_kmh} km/h${m.szelirany ? ", " + m.szelirany : ""}`],
      ["Széllökés", m.szellokes_kmh == null ? "–" : `${m.szellokes_kmh} km/h`],
      ["Csapadék ma", e.napok?.[0]?.csapadek_mm == null ? "–" : `${String(e.napok[0].csapadek_mm).replace(".", ",")} mm`],
      ["Páratartalom", m.paratartalom == null ? "–" : `${m.paratartalom} %`],
      ["Légnyomás", m.legnyomas_hpa == null ? "–" : `${m.legnyomas_hpa} hPa`],
      ["Napkelte / napnyugta", e.napok?.[0] ? `${e.napok[0].napkelte} / ${e.napok[0].napnyugta}` : "–"],
    ];
    return `<div class="i-most-fo">${ikon(m.ikon, 112)}
      <div><h2 id="iMostCim" class="i-most-cim">Most · ${esc(m.ido.slice(11, 16))}</h2>
      <p class="i-most-hom">${esc(fokC(m.hom))}</p><p class="i-most-leiras">${esc(m.leiras)}</p>
      <p class="i-halk">Hőérzet: ${esc(fokC(m.hoerzet))}</p></div></div>
      <dl class="i-most-reszlet">${reszletek.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>`;
  }

  function orak(e) {
    return `<div class="i-orak" tabindex="0" role="group" aria-label="Óránkénti előrejelzés, oldalra görgethető"><ol>` +
      e.orak.map((o, i) => `<li${i === 0 ? ' class="most"' : ""}><span class="i-ora">${i === 0 ? "Most" : esc(ora(o.ido))}</span>` +
        `${ikon(o.ikon, 40, o.leiras)}<span class="i-hom">${esc(fok(o.hom))}</span>` +
        `<span class="i-csap">${o.csap_esely ? esc(o.csap_esely) + "%" : "&nbsp;"}</span></li>`).join("") +
      `</ol></div><p class="u-megj">Az alsó szám a csapadék valószínűsége.</p>`;
  }

  function napok(e) {
    const lo = Math.min(...e.napok.map((n) => n.min)), hi = Math.max(...e.napok.map((n) => n.max));
    const span = Math.max(hi - lo, 1);
    return `<ul class="i-napok">` + e.napok.map((n, i) => {
      const c = napCimke(n.datum, i);
      return `<li><span class="i-nap"><b>${esc(c.nap)}</b><span class="i-halk">${esc(c.datum)}</span></span>` +
        `${ikon(n.ikon, 40, n.leiras)}<span class="i-leiras">${esc(n.leiras)}<span class="i-csap"> · ${esc(n.csap_esely ?? 0)}% csapadék${n.csapadek_mm ? ", " + esc(String(n.csapadek_mm).replace(".", ",")) + " mm" : ""}</span></span>` +
        `<span class="i-sav"><span class="i-min">${esc(fok(n.min))}</span><span class="i-sav-alap"><span class="i-sav-ertek" data-bal="${((n.min - lo) / span * 100).toFixed(1)}" data-szel="${Math.max((n.max - n.min) / span * 100, 2).toFixed(1)}"></span></span><span class="i-max">${esc(fok(n.max))}</span></span></li>`;
    }).join("") + "</ul>";
  }

  async function indul() {
    const allapot = document.getElementById("iBetolt");
    let adat;
    try {
      const r = await fetch("/api/v1/idojaras.json", {cache: "no-cache"});
      if (!r.ok) throw new Error(r.status);
      adat = await r.json();
    } catch (e) {
      allapot.textContent = "Az időjárás-adatok most nem tölthetők be. Próbálja újra később, vagy nézze meg a HungaroMet oldalát (met.hu).";
      return;
    }
    const f = adat.figyelmeztetes;
    document.getElementById("iFigyelmeztetes").innerHTML = figyelmeztetes(f);
    // A lap alján: mikor frissült, és ha nincs figyelmeztetés, azt is csak itt, halkan.
    const alul = [];
    const fAllapotok = f ? ["riasztas", "ma", "holnap"].map((k) => f[k]?.allapot).filter(Boolean) : [];
    if (fAllapotok.length && fAllapotok.every((a) => a === "nincs")) {
      alul.push(`Szentendrére és Pest megyére nincs érvényben HungaroMet-figyelmeztetés (ellenőrizve: ${esc(idopont(f.frissitve))}).`);
    }
    document.getElementById("iSzoveges").innerHTML = szoveges(adat.figyelmeztetes);
    const e = adat.elorejelzes;
    if (e?.most) {
      const most = document.getElementById("iMost");
      most.innerHTML = mostKartya(e);
      most.classList.toggle("ejjel", !e.most.nappal);
      most.hidden = false;
      document.getElementById("iOrak").innerHTML = orak(e);
      document.getElementById("iNapok").innerHTML = napok(e);
      document.querySelectorAll(".i-sav-ertek").forEach((s) => { s.style.left = s.dataset.bal + "%"; s.style.width = s.dataset.szel + "%"; });
      const p = percek(e.frissitve);
      alul.unshift(`Frissítve: ${esc(idopont(e.frissitve))} (${esc(kor(e.frissitve))}).`);
      if (p > 120) {
        // Hiba esetén felül is szólunk: a látogató ne higgye frissnek a régi adatot.
        allapot.textContent = `Az előrejelzés ${kor(e.frissitve)} nem frissült, ezért a legutóbbi adatot látja (${idopont(e.frissitve)}).`;
        allapot.classList.add("i-regi");
      } else {
        allapot.hidden = true;
      }
    } else {
      allapot.textContent = "Az előrejelzés most nem érhető el.";
    }
    document.getElementById("iFrissitve").innerHTML = alul.join(" ");
  }
  indul();
})();
