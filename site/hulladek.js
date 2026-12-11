// SPDX-License-Identifier: EUPL-1.2
// szentendrei.hu – hulladéknaptár-térkép. Adat: /api/v1/hulladek-terkep.json (a szolgáltató naptárának körzetei és
// utcái az OpenStreetMap utcáin, pipeline/hulladek_terkep.py) és a közös alaptérkép (terkep.js).
(() => {
  "use strict";
  const $ = (s) => document.getElementById(s);
  const {esc, css, HONAPOK} = window.SzTerkep || {};
  const NAPOK = ["vasárnap", "hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat"];
  const NAPSZAM = {"hétfő": 1, "kedd": 2, "szerda": 3, "csütörtök": 4, "péntek": 5};

  let terkep, adat, ev = 0, mod = "korzet", utcaReteg, teruletReteg;
  const index = {};

  function uzenet(sz) { const u = $("hUzenet"); u.textContent = sz || ""; u.hidden = !sz; }

  // A naptár napja Budapesten (a böngésző órájától függetlenül).
  function ma() {
    const [e, h, n] = new Intl.DateTimeFormat("en-CA", {timeZone: "Europe/Budapest"}).format(new Date()).split("-").map(Number);
    return new Date(e, h - 1, n);
  }
  const datum = (d) => `${HONAPOK[d.getMonth()]} ${d.getDate()}. (${NAPOK[d.getDay()]})`;

  function kovetkezok(honapok, evszam, db = 3) {
    const tol = ma();
    const kezdet = evszam > tol.getFullYear() ? new Date(evszam, 0, 1) : tol;
    const ki = [];
    honapok.forEach((napok, h) => napok.forEach((n) => { const d = new Date(evszam, h, n); if (d >= kezdet) ki.push(d); }));
    return ki.sort((a, b) => a - b).slice(0, db);
  }

  const korzetSzin = (i) => css(`--h-${i}`) || "#666";
  const napSzin = (napok) => napok.length === 1 ? (css(`--n-${NAPSZAM[napok[0].toLowerCase()]}`) || "#666") : css("--muted");

  function stilus(f) {
    const p = f.properties, vastag = terkep.getZoom() >= 17 ? 5 : 3;
    if (mod === "vegyes") {
      return {color: p.v.length ? napSzin(p.v) : css("--t-utca"), weight: vastag, opacity: p.v.length ? 0.95 : 0.5,
              lineCap: "round", dashArray: (p.v.length > 1 || p.e) ? "8 6" : null};
    }
    const egy = p.k.length === 1 && !p.sz;
    return {color: egy ? korzetSzin(p.k[0]) : css("--muted"), weight: vastag, opacity: p.k.length ? 0.95 : 0.4,
            lineCap: "round", dashArray: (!egy || p.e) ? "8 6" : null};
  }

  function felugro(t, p) {
    const sorok = [`<b>${esc(p.n)}</b>`];
    if (p.k.length) {
      for (const i of p.k) {
        const k = t.korzetek[i];
        const szel = kovetkezok(k.szelektiv, t.ev), zold = kovetkezok(k.zold, t.ev);
        sorok.push(`<span class="h-chip h-${i}">${esc(k.korzet)}</span> szelektív és zöld: <b>${esc(k.nap.toLowerCase())}</b>` +
          `<br>Következő szelektív: ${szel.length ? szel.map(datum).join(", ") : "ebben az évben már nincs"}` +
          `<br>Következő zöldhulladék: ${zold.length ? zold.map(datum).join(", ") : "ebben az évben már nincs"}`);
        for (const f of t.figyelmeztetesek.filter((x) => x.korzet === k.korzet)) {
          sorok.push(`<span class="h-figy">Figyelem (${esc(HONAPOK[f.honap - 1])}): ${esc(f.szoveg)}</span>`);
        }
      }
      if (p.sz) sorok.push(`<small>Szakaszonként eltér: ${esc(p.sz)}</small>`);
    } else {
      sorok.push("A szelektív és zöldhulladék körzete a naptár szerint nem egyértelmű ennél a névnél.");
    }
    sorok.push(p.v.length
      ? `Kommunális (vegyes) hulladék: <b>${esc(p.v.map((x) => x.toLowerCase()).join(", "))}</b>${p.v.length > 1 ? " (utcaszakaszonként eltérhet)" : ""}`
      : "A kommunális hulladék napja ennél a névnél nincs a naptárban.");
    if (p.e) sorok.push(`<small>Névegyeztetés: ${esc(p.e)} – ellenőrizendő.</small>`);
    sorok.push(`<small>${esc(t.altalanos?.kihelyezes || "")} Forrás: <a href="${esc(t.forras)}" rel="noopener">a szolgáltató ${t.ev}. évi naptára</a>.</small>`);
    return sorok.join("<br>");
  }

  function rajzol() {
    const t = adat.evek[ev];
    [utcaReteg, teruletReteg].forEach((x) => x?.remove());
    Object.keys(index).forEach((k) => delete index[k]);
    if (mod === "korzet") {
      teruletReteg = L.geoJSON(t.teruletek, {interactive: false, style: (f) => ({color: korzetSzin(f.properties.k), weight: 1.5,
        opacity: 0.8, fillColor: korzetSzin(f.properties.k), fillOpacity: 0.22})}).addTo(terkep);
    }
    utcaReteg = L.geoJSON(t.utcak, {style: stilus, onEachFeature: (f, l) => {
      l.bindPopup(() => felugro(t, f.properties), {maxWidth: 320});
      l.bindTooltip(esc(f.properties.n), {sticky: true});
      (index[f.properties.n] ||= []).push(l);
    }}).addTo(terkep);
    $("hUtcalista").innerHTML = Object.keys(index).sort((a, b) => a.localeCompare(b, "hu")).map((n) => `<option value="${esc(n)}">`).join("");
    $("hAlcim").textContent = `A szolgáltató (${t.szolgaltato.split(" (")[0]}) ${t.ev}. évi naptára szerint. ` +
      (t.altalanos?.kihelyezes || "");
    const jm = mod === "korzet"
      ? t.korzetek.map((k, i) => `<div class="p-jm-elem"><i class="h-${i}"></i><div><b>${esc(k.korzet)} – ${esc(k.nap.toLowerCase())}</b><span>szelektív és zöldhulladék</span></div></div>`).join("") +
        `<div class="p-jm-elem"><i class="p-jm-szagg"></i><div><b>Szürke szaggatott</b><span>szakaszonként más körzet, vagy a név a naptárban eltér (ellenőrizendő)</span></div></div>`
      : [...new Set(t.utcak.features.flatMap((f) => f.properties.v))].sort((a, b) => NAPSZAM[a.toLowerCase()] - NAPSZAM[b.toLowerCase()])
        .map((n) => `<div class="p-jm-elem"><i class="n-${NAPSZAM[n.toLowerCase()]}"></i><div><b>${esc(n)}</b><span>kommunális (vegyes) hulladék</span></div></div>`).join("") +
        `<div class="p-jm-elem"><i class="p-jm-szagg"></i><div><b>Szürke szaggatott</b><span>az utca több napon is szerepel (szakaszonként eltér)</span></div></div>`;
    $("hJelmagyarazat").innerHTML = jm;
    $("hFigyelmeztetes").innerHTML = `<b>Tájékoztató térkép.</b> A körzeteket és a napokat a szolgáltató naptárából gép tette az ` +
      `OpenStreetMap utcáira; az irányadó a <a href="${esc(t.forras)}" rel="noopener">szolgáltató naptára</a>. Kérdés esetén: ` +
      `<a href="${esc(t.forras_oldal)}" rel="noopener">a szolgáltató szentendrei oldala</a>.` +
      (t.figyelmeztetesek.length ? `<br><b>A naptárban talált hibák:</b> ${t.figyelmeztetesek.map((f) => `${esc(f.korzet)}: ${esc(f.szoveg)}`).join(" ")}` : "");
    const nr = $("hNemRajzolt");
    nr.querySelector("summary").textContent = `A naptár utcái, amelyek nincsenek a térképen (${t.nem_rajzolt.length})`;
    nr.querySelector("ul").innerHTML = t.nem_rajzolt.map((x) => `<li><b>${esc(x.nev)}</b> (${esc(x.korzet)}) <small>– ${esc(x.ok)}</small></li>`).join("");
  }

  function kapcsolok() {
    const ek = $("hEv");
    ek.hidden = adat.evek.length < 2;
    ek.innerHTML = adat.evek.map((t, i) => `<button type="button" data-i="${i}" aria-pressed="${i === ev}">${t.ev}</button>`).join("");
    ek.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
      ev = Number(b.dataset.i);
      ek.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      rajzol();
    }));
    const mk = $("hMod");
    mk.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
      mod = b.dataset.mod;
      mk.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      rajzol();
    }));
  }

  function mutat(nev) {
    const kis = nev.toLowerCase();
    const kulcs = Object.keys(index).find((k) => k.toLowerCase() === kis) || Object.keys(index).find((k) => k.toLowerCase().startsWith(kis));
    if (!nev || !kulcs) {
      uzenet(nev ? `„${nev}” nincs a térképen – nézze meg a lenti listát (a naptár utcái, amelyek nincsenek a térképen), vagy a szolgáltató naptárát.` : "");
      return;
    }
    uzenet("");
    terkep.fitBounds(L.featureGroup(index[kulcs]).getBounds(), {maxZoom: 18, padding: [40, 40]});
    index[kulcs][0].openPopup();
  }

  async function indit() {
    if (!window.L || !window.SzTerkep || !$("hTerkep")) return;
    terkep = SzTerkep.uj("hTerkep", {nagyitas: 14});
    terkep.on("zoomend", () => utcaReteg?.setStyle(stilus));
    $("hHol").addEventListener("click", SzTerkep.helymeghatarozas(terkep, uzenet));
    try {
      const [h, ta] = await SzTerkep.json(["/api/v1/hulladek-terkep.json", "/api/v1/terkepalap.json"]);
      adat = h;
      const idei = ma().getFullYear();
      ev = Math.max(0, adat.evek.findIndex((t) => t.ev === idei));
      SzTerkep.alap(terkep, ta);
      kapcsolok();
      rajzol();
      SzTerkep.temaValtas(() => { SzTerkep.alap(terkep, ta); rajzol(); });
      const q = new URLSearchParams(location.search).get("utca");
      if (q) { $("hUtca").value = q; mutat(q); }
    } catch (e) {
      $("hAlcim").textContent = "A térkép adatai most nem tölthetők be. Kérjük, próbálja újra később.";
    }
    $("hKereso").addEventListener("submit", (e) => { e.preventDefault(); mutat($("hUtca").value.trim()); });
  }
  document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", indit) : indit();
})();
