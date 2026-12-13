// SPDX-License-Identifier: EUPL-1.2
// Tájékoztató szakaszok a térképes oldalak alatt (parkolás, hulladék) a /api/v1/tajekoztatok.json-ból.
// A szakaszok a város oldaláról szó szerint jönnek; a HTML-t a pipeline (pipeline/tajekoztatok.py) már megtisztította:
// csak bekezdés, lista, táblázat, félkövér és http(s) link maradhat benne, attribútum nélkül.
(function () {
  "use strict";
  const doboz = document.getElementById("tajekoztato");
  if (!doboz) return;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const gazda = (u) => { try { return new URL(u).hostname; } catch (e) { return u; } };
  fetch("/api/v1/tajekoztatok.json", {cache: "no-cache"}).then((r) => r.ok ? r.json() : Promise.reject(r.status)).then((adat) => {
    const t = adat.temak?.[doboz.dataset.kulcs];
    if (!t) return;
    const hirek = (t.hirek || []).length
      ? `<div class="tj-hirek"><h3>Friss hírek a város oldaláról</h3><ul>${t.hirek.map((h) => `<li><b>${esc(h.datum)}</b> – <a href="${esc(h.url)}">${esc(h.cim)}</a></li>`).join("")}</ul></div>` : "";
    const szak = (t.szakaszok || []).map((s) => `<details class="tj-szakasz"><summary>${esc(s.cim)}</summary>
      <div class="tj-tartalom">${s.html}</div>
      <p class="u-forras">Forrás: <a href="${esc(s.forras)}">${esc(gazda(s.forras))}</a>, ellenőrizve: ${esc(s.ellenorizve)}${s.utoljara_frissult ? ` (a forrás ma nem volt olvasható; ez a szöveg ${esc(s.utoljara_frissult)}-i)` : ""}</p></details>`).join("");
    doboz.innerHTML = `<h2>${esc(t.cim)}</h2>` + hirek + szak;
    doboz.hidden = false;
  }).catch(() => {});
})();
