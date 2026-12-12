// SPDX-License-Identifier: EUPL-1.2
// szentendrei.hu – hiánylista: a keresés módszertana, a tételek lépésenkénti naplóval, és a „Segítek!” űrlap.
// Adat: /api/v1/hianylista.json (pipeline/hianylista.py); az űrlap a POST /api/v1/segitek végpontra küld.
(() => {
  "use strict";
  const $ = (s) => document.getElementById(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const HONAPOK = ["január", "február", "március", "április", "május", "június", "július", "augusztus", "szeptember", "október", "november", "december"];
  const nap = (d) => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(d || ""); return m ? `${m[1]}. ${HONAPOK[+m[2] - 1]} ${+m[3]}.` : (d || ""); };
  const link = (u, szoveg) => /^https?:\/\//.test(u || "") ? `<a href="${esc(u)}" rel="noopener">${esc(szoveg || u)}</a>` : esc(szoveg || u);
  const ALLAPOT = {
    nem_talaltuk: ["Nem találtuk", "hl-nincs", "sehol nem találtuk a szövegét: adatigénylési jelölt"],
    emlites: ["Csak hivatkozás", "hl-nincs", "egy dokumentum hivatkozik rá a számával, de a szövegét nem közli"],
    csak_melleklet: ["Csak melléklete van fent", "hl-mell", "a sorszámával csak melléklet nevű fájl van a mappában"],
    jegyzokonyvben: ["Megvan a jegyzőkönyvben", "hl-megvan", "a jegyzőkönyv közli a szövegét; a hivatalos helyről hiányzik"]
  };
  let modszertan = {};
  const indulas = Date.now();

  function tetelHtml(t) {
    const [nev, osztaly] = ALLAPOT[t.allapot] || [t.allapot, ""];
    const datum = t.datum_idezetbol ? `a döntés napja (idézetből): ${nap(t.datum_idezetbol)}`
      : t.becsult_datum ? `a döntés napja legkorábban: ${nap(t.becsult_datum)}` : "";
    const lepesek = t.lepesek.map((l) => {
      const talalat = (l.talalatok || []).map((x) => x.id
        ? `<li><a href="/dokumentum/${encodeURIComponent(x.id)}">${esc(x.cim)}</a>${x.idezet ? `<span class="kt-idezet">„${esc(x.idezet)}”</span>` : ""}</li>`
        : `<li>${link(x.url, x.ut)}</li>`).join("");
      return `<li><b>${esc(modszertan[l.lepes] || l.lepes)}</b>${l.hol ? ` – ${link(l.hol, /^https?:/.test(l.hol) ? "megnyitom" : l.hol)}` : ""}${l.mikor ? ` <span class="kt-meta">(${esc(nap(l.mikor))})</span>` : ""}<br>${esc(l.eredmeny)}${talalat ? `<ul>${talalat}</ul>` : ""}</li>`;
    }).join("");
    return `<details class="hl-tetel" id="t-${esc(t.id)}"><summary><span class="hl-allapot ${osztaly}">${esc(nev)}</span> <b>${esc(t.szam)}.</b> ${esc(t.cim.replace(/^\d+\/\d+\.\s*Kt\.\s*határozat\s*–\s*/, ""))}</summary>
      <p class="kt-meta">${datum ? esc(datum) + " · " : ""}fájl nélkül észleljük: ${esc(nap(t.eszlelve))} óta · <a href="/dokumentum/${encodeURIComponent(t.id)}">a határozat oldala</a> · <a href="#segitek" data-tema="${esc(t.id)}" class="hl-segitek">Segítek!</a></p>
      <ol class="hl-lepesek">${lepesek}</ol></details>`;
  }

  async function betolt() {
    let adat;
    try {
      const r = await fetch("/api/v1/hianylista.json", {cache: "no-cache"});
      if (!r.ok) throw new Error(r.status);
      adat = await r.json();
    } catch {
      $("hlBetolt").textContent = "A lista most nem tölthető be. Kérjük, próbálja újra később.";
      return;
    }
    $("hlBetolt").hidden = true;
    modszertan = Object.fromEntries(adat.modszertan.map((m) => [m.lepes, m.nev]));
    $("hlModszertan").innerHTML = adat.modszertan.map((m) => `<li><b>${esc(m.nev)}.</b> ${esc(m.leiras)}</li>`).join("") +
      (adat.kezi_altalanos || []).map((k) => `<li>${link(k.hol)} (${esc(nap(k.mikor))}): ${esc(k.eredmeny)}</li>`).join("");
    const o = adat.osszesites;
    $("hlOsszesites").innerHTML = `<p class="hl-szamok">${adat.tetelek.length} határozat szövege hiányzik a város határozatoldaláról és fájlmegosztójáról: ` +
      Object.entries(ALLAPOT).map(([k, [nev, osztaly, magyar]]) => `<span class="hl-allapot ${osztaly}" title="${esc(magyar)}">${o[k] || 0} – ${esc(nev)}</span>`).join(" ") +
      ` <span class="kt-meta">Frissítve: ${esc(nap(adat.frissitve))}</span></p>`;
    const evek = [...new Set(adat.tetelek.map((t) => t.evfolyam))];
    $("hlLista").innerHTML = evek.map((ev) => {
      const s = adat.evfolyamok[ev] || {};
      const tetelek = adat.tetelek.filter((t) => t.evfolyam === ev);
      return `<section class="kt-resz"><h2>${esc(ev)}</h2><p class="kt-meta">Ebben az évfolyamban ${s.osszes ?? "?"} határozatból ${s.fajllal ?? "?"} szövege van fent a város fájlmegosztóján${s.mappa ? ` (<a href="https://ph.szentendre.hu/nextcloud/index.php/s/${esc(s.mappa)}" rel="noopener">a mappa</a>)` : ""}; ${tetelek.length} hiányzik.</p>${tetelek.map(tetelHtml).join("")}</section>`;
    }).join("") || `<p>Most nincs hiányzó dokumentum a listán.</p>`;
    const tema = $("hlTema");
    tema.insertAdjacentHTML("beforeend", adat.tetelek.map((t) => `<option value="${esc(t.id)}">${esc(t.szam)}. határozat</option>`).join(""));
    document.querySelectorAll(".hl-segitek").forEach((a) => a.addEventListener("click", () => { tema.value = a.dataset.tema; $("hlHol").focus(); }));
    if (location.hash.startsWith("#t-")) document.getElementById(location.hash.slice(1))?.setAttribute("open", "");
  }

  async function kuld(e) {
    e.preventDefault();
    const uz = $("hlUzenet");
    const gomb = e.target.querySelector("button[type=submit]");
    gomb.disabled = true;
    uz.hidden = false;
    uz.textContent = "Küldés…";
    try {
      const r = await fetch("/api/v1/segitek", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({
        tema: $("hlTema").value, hol: $("hlHol").value, szoveg: $("hlSzoveg").value, email: $("hlEmail").value,
        hozzajarulas: $("hlHozzajarulas").checked, weboldal: $("hlWeboldal").value,
        kitoltve_mp: Math.round((Date.now() - indulas) / 1000)})});
      const v = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof v.detail === "string" ? v.detail : "Kérjük, ellenőrizze a mezőket.");
      uz.textContent = v.uzenet || "Köszönjük!";
      e.target.reset();
    } catch (hiba) {
      uz.textContent = hiba.message || "Az üzenetet most nem sikerült elküldeni.";
    } finally {
      gomb.disabled = false;
    }
  }

  function indit() {
    if (!$("hlLista")) return;
    betolt();
    $("hlUrlap").addEventListener("submit", kuld);
  }
  document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", indit) : indit();
})();
