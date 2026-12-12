// SPDX-License-Identifier: EUPL-1.2
// Ügyintézés oldal: a /api/v1/ugyintezes.json-ból rajzol (a pipeline/ugyintezes.py éjjelente frissíti a hivatalos
// forrásokból). A mai nap kiemelve, „most nyitva / zárva” jelzés – mindig budapesti idő szerint.
(function () {
  "use strict";
  const NAPOK = [["hetfo", "Hétfő"], ["kedd", "Kedd"], ["szerda", "Szerda"], ["csutortok", "Csütörtök"],
                 ["pentek", "Péntek"], ["szombat", "Szombat"], ["vasarnap", "Vasárnap"]];
  const HETNAP = ["vasarnap", "hetfo", "kedd", "szerda", "csutortok", "pentek", "szombat"];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));

  function budapest() {
    const r = {};
    new Intl.DateTimeFormat("en-CA", {timeZone: "Europe/Budapest", year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23", weekday: "short"})
      .formatToParts(new Date()).forEach((p) => { r[p.type] = p.value; });
    const het = {Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6}[r.weekday];
    return {datum: `${r.year}-${r.month}-${r.day}`, nap: HETNAP[het], perc: (+r.hour) * 60 + (+r.minute)};
  }

  const percre = (s) => { const t = s.trim().split(":"); return (+t[0]) * 60 + (+t[1] || 0); };
  const savok = (sz) => (sz || "").split(",").map((d) => d.split("–")).filter((t) => t.length === 2)
    .map((t) => [percre(t[0]), percre(t[1])]);

  function telLink(t) {
    const m = String(t).match(/^\+?\d[\d\s/-]*\d/);
    if (!m) return esc(t);
    const szam = m[0].replace(/[^\d+]/g, "");
    return `<a href="tel:${esc(szam)}">${esc(m[0])}</a>${esc(String(t).slice(m[0].length))}`;
  }

  function hely(h, most) {
    const nyitott = savok(h.nyitva?.[most.nap]).some((s) => most.perc >= s[0] && most.perc < s[1]);
    const sorok = NAPOK.map(([k, n]) =>
      `<tr${k === most.nap ? ' class="ma"' : ""}><th scope="row">${n}</th><td>${esc(h.nyitva?.[k] || "zárva")}</td></tr>`).join("")
      + (h.nyitva?.unnepnap ? `<tr><th scope="row">Ünnepnap</th><td>${esc(h.nyitva.unnepnap)}</td></tr>` : "");
    const el = [];
    if (h.telefon?.length) el.push("Telefon: " + h.telefon.map(telLink).join(", "));
    if (h.email) el.push(`E-mail: <a href="mailto:${esc(h.email)}">${esc(h.email)}</a>`);
    const megj = (h.megjegyzes_forras || []).map((m) => `<p class="u-megj">${esc(m)}</p>`).join("");
    const kieg = h.kiegeszites ? `<p class="u-megj">${h.kiegeszites}</p>` : "";  // saját, szerkesztett szöveg
    const regi = h.utoljara_frissult
      ? `<p class="u-figyelem">A forrás ma nem volt elérhető vagy megváltozott; ez az adat ${esc(h.utoljara_frissult)}-i.</p>` : "";
    const gazdanev = (u) => { try { return new URL(u).hostname; } catch (e) { return u; } };
    const gazda = gazdanev(h.forras);
    const nyitvaSzoveg = (n) => NAPOK.filter(([k]) => n?.[k]).map(([k, nev]) => `${nev} ${n[k]}`).join(", ") || "nincs nyitvatartás";
    const m = h.megerosites;
    let mJel = "";
    if (m?.allapot === "elteres") {
      mJel = m.forrasok.filter((f) => f.elter).map((f) => `<p class="u-figyelem"><b>Eltérés a források között.</b> A fenti adat forrása ${esc(h.forras_cimke || gazda)}; <a href="${esc(f.url)}">${esc(f.cimke || gazdanev(f.url))}</a> szerint ${
        [f.elter.cim ? `a cím: ${esc(f.elter.cim)}` : "", f.elter.nyitva ? `a nyitvatartás: ${esc(nyitvaSzoveg(f.elter.nyitva))}` : ""].filter(Boolean).join("; ")}. Indulás előtt érdemes telefonon ellenőrizni.</p>`).join("")
;
    }
    return `<article class="u-hely">
      <h3>${esc(h.nev)} <span class="u-most pill ${nyitott ? "be" : "terv"}">${nyitott ? "most nyitva" : "most zárva"}</span></h3>
      <p class="u-cim">${esc(h.cim)} · <a href="https://www.openstreetmap.org/search?query=${encodeURIComponent(h.cim)}">térkép</a></p>
      ${el.length ? `<p class="u-elerhetoseg">${el.join(" · ")}</p>` : ""}
      ${kieg}${megj}${regi}${mJel}
      <table class="u-nyitva"><caption class="sr">Nyitvatartás</caption>${sorok}</table>
      <p class="u-forras">Forrás: <a href="${esc(h.forras)}">${esc(gazda)}</a>, ellenőrizve: ${esc(h.ellenorizve)}</p>
    </article>`;
  }

  async function indul() {
    const doboz = document.getElementById("uTartalom");
    const allapot = document.getElementById("uBetolt");
    let adat;
    try {
      const r = await fetch("/api/v1/ugyintezes.json", {cache: "no-cache"});
      if (!r.ok) throw new Error(r.status);
      adat = await r.json();
    } catch (e) {
      allapot.textContent = "Az adatok most nem tölthetők be. Próbálja újra később.";
      return;
    }
    const most = budapest();
    const kozl = (adat.kozlemenyek || []).map((k) =>
      `<p class="u-kozlemeny">${k.datum ? `<b>${esc(k.datum)}</b> – ` : ""}${esc(k.szoveg)} <a href="${esc(k.forras)}">Forrás${k.kiado ? ": " + esc(k.kiado) : ""}</a></p>`).join("");
    const nav = (adat.csoportok || []).map((c) => `<a href="#${esc(c.azonosito)}">${esc(c.cim)}</a>`).join(" · ");
    const csop = (adat.csoportok || []).map((c) => `<section class="u-csoport" id="${esc(c.azonosito)}">
      <h2>${esc(c.cim)}</h2>${c.bevezeto ? `<p>${c.bevezeto}</p>` : ""}
      ${(c.helyek || []).map((h) => hely(h, most)).join("")}</section>`).join("");
    doboz.innerHTML = kozl + `<nav class="u-tartalom" aria-label="Az oldal részei">${nav}</nav>` + csop;
    allapot.textContent = `Frissítve: ${adat.frissitve}, a hivatalos forrásokból.`;
    if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
  }
  indul();
})();
