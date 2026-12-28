// SPDX-License-Identifier: EUPL-1.2
// Javítás oldal (2026-12-28-tól magyarázó oldal): a „Most” doboz a mai állapotot mutatja a gépi adatokból
// (/api/v1/kozterulet-nevek.json, /api/v1/parkolasi-zonak.json), térkép nélkül. A feladatokat az /app/-ban lehet
// elvégezni; innen minden tétel oda mutat. Korábban minden tételhez külön térkép készült a teljes alaptérképpel,
// és 150 tétel fölött a böngésző kifogyott a memóriából (az oldal nem töltött be).
(function () {
  "use strict";
  const doboz = document.getElementById("jMost");
  if (!doboz) return;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const tolt = (u) => fetch(u, {cache: "no-cache"}).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const MOD = {elires: "elütés", jelleg: "más vagy hiányzó jelleg", alak: "rövid és hosszú alak", ismeretlen: "nem ismert név", kezi: "emberi döntés", telepulesresz: "településrész"};
  const appLink = (id) => `/app/#f-${encodeURIComponent(id)}`;
  // Egy biztos javítás jelölése (2026-12-28): mi volt a hiba (emberi döntésnél) vagy melyik gépi szabály javította,
  // hány hiteles listában szerepel a javított név (független források, egy forrás egy gépi megerősítés), és hány
  // emberi javítás erősítette meg. Pl. „elírás · a név 2 forrásban: városi jegyzék, OpenStreetMap · 1 emberi javítás”.
  const jeloles = (x) => {
    const g = x.gepi || {}, f = g.forrasok || [], r = [];
    if (x.emberi) r.push(String(x.indok || "").replace(/\s*\(\d+ emberi javítás\)$/, "") || MOD[x.mod] || "");
    else r.push(`gépi szabály: ${g.szabaly || x.indok || MOD[x.mod] || ""}`);
    if (f.length) r.push(`a név ${f.length} forrásban: ${f.join(", ")}`);
    if (x.emberi) r.push(`${x.emberi} emberi javítás`);
    return r.filter(Boolean).join(" · ");
  };

  Promise.all([tolt("/api/v1/kozterulet-nevek.json"), tolt("/api/v1/parkolasi-zonak.json")]).then(([nevek, zonak]) => {
    if (!nevek && !zonak) { doboz.innerHTML = "<h2>Most</h2><p>Az adatok most nem tölthetők be.</p>"; return; }
    const t = nevek?.tetelek || [], biztos = t.filter((x) => x.biztos), varo = t.filter((x) => !x.biztos && x.id);
    const kezi = biztos.filter((x) => x.emberi).length, emberek = biztos.reduce((n, x) => n + (x.emberi || 0), 0), park = (zonak?.javitas || []).filter((x) => x.id);
    const szerint = {};
    for (const x of varo) (szerint[x.mod] = szerint[x.mod] || []).push(x);
    const sor = (x) => `<li><a href="${appLink(x.id)}">„${esc(x.eredeti)}”</a>${x.nev ? ` – a gép javaslata: ${esc(x.nev)}` : ""}`
      + `<span class="j-indok"> (${esc(x.indok || MOD[x.mod] || "")}${x.forrasok?.length ? "; " + esc(x.forrasok[0].forras) : ""})</span></li>`;
    doboz.innerHTML = `<h2>Most</h2>
      <ul class="j-szamok">
        <li><b>${t.length}</b> közterületnév nem egyezik pontosan egy létező közterület nevével a forrásokban.</li>
        <li><b>${biztos.length}</b> név javítása biztos: ${kezi ? `${biztos.length - kezi} gépi szabály szerint, ${kezi} emberi javítás alapján (összesen ${emberek} emberi javítás; minél többen erősítik meg, annál megbízhatóbb)` : "gépi szabály szerint"}. Az eredeti alak mindenhol látszik.</li>
        <li><b>${varo.length}</b> név vár emberi döntésre, és <b>${park.length}</b> tétel a parkolási zónatérképen.</li>
      </ul>
      ${Object.entries(szerint).sort((a, b) => b[1].length - a[1].length).map(([mod, l]) =>
        `<details><summary>${esc(MOD[mod] || mod)}: ${l.length} név</summary><ul class="j-tetelek">${l.sort((a, b) => a.eredeti.localeCompare(b.eredeti, "hu")).map(sor).join("")}</ul></details>`).join("")}
      ${park.length ? `<details><summary>parkolási zónatérkép: ${park.length} tétel</summary><ul class="j-tetelek">${park.map((x) =>
        `<li><a href="${appLink(x.id)}">${esc(x.cim)}</a><span class="j-indok"> (${esc(x.rendelet)} rendelet, ${esc((x.sorok || []).join(", "))})</span></li>`).join("")}</ul></details>` : ""}
      ${biztos.length ? `<details><summary>biztos javítás: ${biztos.length} név</summary><ul class="j-tetelek">${biztos.sort((a, b) => a.eredeti.localeCompare(b.eredeti, "hu")).map((x) =>
        `<li>„${esc(x.eredeti)}”${x.nev ? ` → ${esc(x.nev)}` : ""}<span class="j-indok"> – ${esc(jeloles(x))}</span></li>`).join("")}</ul></details>` : ""}
      ${biztos.length ? `<p class="p-forras">A biztos javításoknál látszik, melyik gépi szabály vagy hány emberi javítás döntött, és hány hiteles forrásban (elnevező határozat, NVI címjegyzék, városi jegyzék, tankerületi körzetlista, OpenStreetMap) szerepel a javított név. Minél több forrás és ember erősíti meg, annál megbízhatóbb.</p>` : ""}
      <p class="p-forras">Egy tételre kattintva az alkalmazásban nyílik meg, ott javasolhat. A lista a napi gépi feldolgozásból jön.</p>`;
  });
})();
