// SPDX-License-Identifier: EUPL-1.2
// szentendrei.hu – közös oldalszkript: megjelenésváltó, verzió a láblécben, kereső, adatforrás-táblázat.
// Nincs süti, nincs külső szkript; a választott megjelenést csak a böngésző jegyzi meg (localStorage).
(function () {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => { try { const x = new URL(u, location.href); return /^https?:$/.test(x.protocol) ? x.href : "#"; } catch (e) { return "#"; } };
  const huDate = (iso) => {
    if (!iso) return "";
    const d = /^\d{4}-\d{2}-\d{2}$/.test(iso) ? new Date(iso + "T12:00:00") : new Date(iso);
    return isNaN(d) ? iso : d.toLocaleDateString("hu-HU", { year: "numeric", month: "long", day: "numeric" });
  };

  // --- új ablakban nyíló linkek ---
  // A külső oldalak (eredeti dokumentumok, források) és az adatfájlok (/api/) új lapon nyílnak, így a találati
  // lista megmarad. Az oldal saját menüje ugyanabban az ablakban marad. Képernyőolvasónak jelezzük.
  const ujAblakba = (a) => {
    if (a.dataset.ujAblak) return;
    let u;
    try { u = new URL(a.getAttribute("href"), location.href); } catch (e) { return; }
    if (!/^https?:$/.test(u.protocol)) return; // mailto: és társai maradnak
    if (a.hasAttribute("download") || a.dataset.szoveg) return; // letöltés: nem kell új lap
    if (u.origin === location.origin && !u.pathname.startsWith("/api/")) return;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.dataset.ujAblak = "1";
    const sr = document.createElement("span");
    sr.className = "sr";
    sr.textContent = " (új ablakban nyílik)";
    a.appendChild(sr);
  };
  const linkekJelolese = (gyoker) => gyoker.querySelectorAll?.("a[href]").forEach(ujAblakba);
  linkekJelolese(document);
  new MutationObserver((valtozasok) => valtozasok.forEach((v) => v.addedNodes.forEach((n) => {
    if (n.nodeType !== 1) return;
    if (n.matches("a[href]")) ujAblakba(n); else linkekJelolese(n);
  }))).observe(document.body, { childList: true, subtree: true });

  // --- letöltés: egy rendelet szövege .txt fájlként, fejléccel és forrással ---
  const letolt = (nev, tartalom, tipus) => {
    const url = URL.createObjectURL(new Blob([tartalom], { type: tipus }));
    const a = document.createElement("a");
    a.href = url; a.download = nev; a.dataset.ujAblak = "1";
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  document.addEventListener("click", async (ev) => {
    const a = ev.target.closest("a[data-szoveg]");
    if (!a) return;
    ev.preventDefault();
    try {
      const t = await (await fetch(a.href)).json();
      const fej = [
        t.cim,
        `Szám: ${t.szam} · ${t.tipus === "hatarozat" ? "Dátum" : "Kihirdetés"}: ${t.datum || "–"}`,
        `Eredeti dokumentum: ${t.url || "(a város oldalán még nincs link)"}`,
        ...(t.tipus === "hatalyos" ? [`Egységes szerkezetű szöveg, időállapot: ${t.idoallapot || "a város fájlmegosztóján közzétett változat"}`] : []),
        `Forrás: ${t.forras}`,
        "Letöltve a szentendrei.hu adattárából (CC BY 4.0). Gépi szövegkinyerés: vitás esetben az eredeti dokumentum az irányadó.",
        "", "".padEnd(72, "-"), "",
      ].join("\r\n");
      letolt(`${t.id}.txt`, "\uFEFF" + fej + (t.szoveg || "").replace(/\r?\n/g, "\r\n"), "text/plain;charset=utf-8");
    } catch (e) {
      location.href = a.href; // ha valami nem megy, legalább a JSON megnyílik
    }
  });

  // --- megjelenés: automatikus (a készülék szerint), világos vagy sötét ---
  function setTheme(t) {
    if (t !== "light" && t !== "dark") t = "auto";
    if (t === "auto") document.documentElement.removeAttribute("data-theme");
    else document.documentElement.setAttribute("data-theme", t);
    document.querySelectorAll("#themeSw button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.t === t ? "true" : "false"));
    return t;
  }
  let theme = "auto";
  try { theme = localStorage.getItem("szentendrei-tema") || "auto"; } catch (e) { /* privát mód */ }
  setTheme(theme);
  const sw = $("#themeSw");
  if (sw) sw.addEventListener("click", (ev) => {
    const b = ev.target.closest("button[data-t]");
    if (!b) return;
    const t = setTheme(b.dataset.t);
    try { localStorage.setItem("szentendrei-tema", t); } catch (e) { /* nem baj */ }
  });

  // --- aktuális oldal jelölése a lábléc menüjében ---
  const here = location.pathname.replace(/\.html$/, "").replace(/\/$/, "") || "/";
  document.querySelectorAll("nav.foot a").forEach((a) => {
    const p = new URL(a.href, location.href);
    if (p.origin === location.origin && (p.pathname.replace(/\/$/, "") || "/") === here) a.setAttribute("aria-current", "page");
  });

  // --- adattár állapota ---
  let meta = null;
  const metaP = fetch("/api/v1/meta.json", { cache: "no-cache" }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  metaP.then((m) => {
    meta = m;
    if (!m) return;
    document.querySelectorAll("[data-verzio]").forEach((el) => { el.textContent = "v" + m.verzio; });
    const st = $("#status");
    if (st) {
      const hat = (m.hatarozatok ? `<span class="ok">${esc(m.hatarozatok)} határozat, ebből ${esc(m.hatarozatok_szoveggel)} szöveggel</span>` : "") +
        (m.hatalyos ? `<span class="ok">${esc(m.hatalyos)} hatályos rendelet, a régiek is</span>` : "");
      st.innerHTML =
        `<span class="ok">${esc(m.rendeletek)} rendelet, ebből ${esc(m.teljes_szoveggel)} teljes szöveggel</span>` + hat +
        `<span class="ok">Frissítve: ${esc(huDate(m.frissitve))}</span>`;
    }
  });

  // Típusonként: a statikus API mappája és a megnevezés.
  const TIPUS = {
    rendelet: { mappa: "rendeletek", nev: "Rendelet" },
    hatarozat: { mappa: "hatarozatok", nev: "Határozat" },
    tervezet: { mappa: "tervezetek", nev: "Rendelettervezet" },
    hatalyos: { mappa: "hatalyos", nev: "Hatályos rendelet" },
  };
  // Véleményezési határidő: „2026-12-02T16:00” (budapesti idő) – lejárt-e, és hogyan írjuk ki.
  const hataridoSzoveg = (h) => {
    if (!h) return "";
    const [nap, ido] = h.split("T");
    return `${huDate(nap)}${ido && ido !== "23:59" ? ", " + ido : ""}`;
  };
  const nyitott = (t) => !!t.hatarido && new Date(t.hatarido) > new Date();
  const adatUrl = (t) => `/api/v1/${(TIPUS[t.tipus] || TIPUS.rendelet).mappa}/${encodeURIComponent(t.id)}.json`;
  const letoltoLinkek = (t, rovid) => {
    const u = adatUrl(t);
    return (t.van_szoveg ? `<a href="${u}" data-szoveg="${esc(t.id)}">${rovid ? "TXT" : "Szöveg letöltése (TXT)"}</a>${rovid ? " · " : ""}` : "") +
      `<a href="${u}" download="${esc(t.id)}.json">${rovid ? "JSON" : "Adat letöltése (JSON)"}</a>`;
  };
  const nincsLink = (t) => t.tipus === "hatarozat"
    ? "A város oldalán ennél a határozatnál üres a link"
    : "Az eredeti dokumentum linkje még nincs a város oldalán";

  // --- kereső (kezdőlap) ---
  const form = $("#keresoForm");
  if (form) {
    const input = $("#q"), out = $("#talalatok");
    const tipusMezo = () => document.querySelector('input[name="tipus"]:checked')?.value || "";
    const run = async (q, push) => {
      q = q.trim();
      const tipus = tipusMezo();
      if (push) {
        const u = new URL(location.href);
        if (q) u.searchParams.set("q", q); else u.searchParams.delete("q");
        if (tipus) u.searchParams.set("tipus", tipus); else u.searchParams.delete("tipus");
        history.pushState(null, "", u);
      }
      document.title = q ? `${q} – szentendrei.hu` : "szentendrei.hu – ami nyilvános, az kereshető";
      if (!q) { out.innerHTML = ""; return; }
      out.innerHTML = `<p class="sum">Keresés…</p>`;
      try {
        const r = await fetch(`/api/v1/kereses?q=${encodeURIComponent(q)}&limit=30${tipus ? "&tipus=" + tipus : ""}`);
        if (!r.ok) throw new Error(r.status);
        const d = await r.json();
        out.innerHTML = render(q, d.talalatok || []);
        out.querySelector(".sum")?.focus();
      } catch (e) {
        out.innerHTML = `<p class="err">A keresés most nem érhető el. Próbáld újra kicsit később.</p>`;
      }
    };
    const render = (q, list) => {
      if (!list.length) {
        return `<p class="sum" tabindex="-1">Nincs találat erre: <strong>${esc(q)}</strong>.</p>
          <div class="empty-box">Próbálj rövidebb vagy más szót (pl. „parkolás”, „költségvetés”). Egyelőre a 2026-os rendeletekben és határozatokban keresünk; az ülések később jönnek.</div>`;
      }
      const items = list.map((t) => {
        const snip = esc(t.reszlet || "").replace(/\[/g, "<mark>").replace(/\]/g, "</mark>");
        const temak = (t.temak || "").split(" ").filter(Boolean).map((x) => `<span class="tag">${esc(x)}</span>`).join("");
        const mell = (t.mellekletek || []).map((m, i) => `<a href="${esc(safeUrl(m))}" rel="noopener">Melléklet${t.mellekletek.length > 1 ? " " + (i + 1) : ""}</a>`).join("");
        const tip = (TIPUS[t.tipus] || TIPUS.rendelet).nev;
        return `<article class="hit">
          <h2>${esc(t.cim)}</h2>
          <div class="meta">${t.tipus === "tervezet"
            ? `${esc(tip)} · ülés: ${esc(huDate(t.datum))}`
            : t.tipus === "hatalyos"
            ? `${esc(tip)} · ${esc(t.szam)}${t.datum ? " · kihirdetve: " + esc(huDate(t.datum)) : ""}`
            : `${esc(tip)} · ${esc(t.szam)}${t.datum ? " · " + esc(huDate(t.datum)) : ""}`} ${temak}</div>
          ${snip ? `<p class="snip">${snip}</p>` : ""}
          <div class="links">
            ${t.url ? `<a href="${esc(safeUrl(t.url))}" rel="noopener">Eredeti dokumentum</a>` : `<span class="err">${nincsLink(t)}</span>`}
            ${mell}
            ${letoltoLinkek(t, false)}
          </div>
        </article>`;
      }).join("");
      return `<p class="sum" tabindex="-1">${list.length} találat erre: <strong>${esc(q)}</strong>. A pontos szöveg mindig az eredeti dokumentumban van.</p>${items}`;
    };
    form.addEventListener("submit", (ev) => { ev.preventDefault(); run(input.value, true); });
    document.querySelectorAll('input[name="tipus"]').forEach((r) => r.addEventListener("change", () => { if (input.value.trim()) run(input.value, true); }));
    document.querySelectorAll(".ideas a").forEach((a) => a.addEventListener("click", (ev) => {
      ev.preventDefault(); input.value = a.dataset.q; run(a.dataset.q, true);
    }));
    const fromUrl = () => {
      const u = new URL(location.href);
      const q = u.searchParams.get("q") || "";
      const tipus = u.searchParams.get("tipus") || "";
      const radio = document.querySelector(`input[name="tipus"][value="${TIPUS[tipus] ? tipus : ""}"]`);
      if (radio) radio.checked = true;
      input.value = q; run(q, false);
    };
    addEventListener("popstate", fromUrl);
    fromUrl();
  }

  // --- adatforrások oldal: az adattár tartalma ---
  const tablazat = (mappa, tbody, osszeg, nevelo) => {
    if (!tbody) return;
    fetch(`/api/v1/${mappa}.json`, { cache: "no-cache" }).then((r) => r.json()).then((list) => {
      list.sort((a, b) => b.id.localeCompare(a.id));
      tbody.innerHTML = list.map((t) => `<tr>
        <td>${esc(t.szam)}</td><td>${t.datum ? esc(huDate(t.datum)) : "–"}</td>
        <td>${t.url ? `<a href="${esc(safeUrl(t.url))}" rel="noopener">${esc(t.cim)}</a>` : esc(t.cim) + ` <span class="pill terv">nincs link</span>`}</td>
        <td>${letoltoLinkek(t, true)}</td></tr>`).join("");
      if (osszeg) osszeg.textContent = `${list.length} ${nevelo}, ebből ${list.filter((t) => t.van_szoveg).length} szöveggel.`;
    }).catch(() => { tbody.innerHTML = `<tr><td colspan="4" class="err">Az adattár most nem érhető el.</td></tr>`; });
  };
  tablazat("rendeletek", $("#rendeletekBody"), $("#rendeletekSum"), "rendelet");
  tablazat("hatarozatok", $("#hatarozatokBody"), $("#hatarozatokSum"), "határozat");
  tablazat("hatalyos", $("#hatalyosBody"), $("#hatalyosSum"), "hatályos rendelet");

  // --- rendelettervezetek: kezdőlapi doboz (ha most véleményezhető) és táblázat ---
  const tervezetSor = (t) => `<li><a href="${esc(safeUrl(t.url || t.forras))}" rel="noopener">${esc(t.cim.replace(/^Rendelettervezet – /, ""))}</a>
    <span class="src-what">Véleményezési határidő: <strong>${esc(hataridoSzoveg(t.hatarido))}</strong> · címzett: <a href="mailto:${esc(t.velemeny_email)}">${esc(t.velemeny_email)}</a> · tárgyalja a képviselő-testület: ${esc(huDate(t.datum))}</span></li>`;
  const doboz = $("#velemenyezheto");
  const tervBody = $("#tervezetekBody");
  if (doboz || tervBody) {
    fetch("/api/v1/tervezetek.json", { cache: "no-cache" }).then((r) => r.json()).then((list) => {
      const most = list.filter(nyitott);
      if (doboz && most.length) {
        doboz.innerHTML = `<h2>Most véleményezhető</h2><ul>${most.map(tervezetSor).join("")}</ul>
          <p class="hint">A város a szentendrei lakcímmel rendelkezők és a helyi szervezetek véleményét várja. <a href="https://szentendre.hu/varoshaza/onkormanyzat/rendeletek/tarsadalmi-vitara-bocsatott-rendelettervezetek" rel="noopener">A város oldalán</a></p>`;
        doboz.hidden = false;
      }
      if (tervBody) {
        tervBody.innerHTML = list.map((t) => `<tr>
          <td>${esc(huDate(t.datum))}</td><td>${esc(hataridoSzoveg(t.hatarido))} ${nyitott(t) ? `<span class="pill be">nyitott</span>` : `<span class="pill terv">lezárult</span>`}</td>
          <td>${t.url ? `<a href="${esc(safeUrl(t.url))}" rel="noopener">${esc(t.cim)}</a>` : esc(t.cim)}</td>
          <td>${letoltoLinkek(t, true)}</td></tr>`).join("");
        const s = $("#tervezetekSum");
        if (s) s.textContent = `${list.length} tervezet, ebből most véleményezhető: ${list.filter(nyitott).length}.`;
      }
    }).catch(() => { if (tervBody) tervBody.innerHTML = `<tr><td colspan="4" class="err">Az adattár most nem érhető el.</td></tr>`; });
  }
})();
