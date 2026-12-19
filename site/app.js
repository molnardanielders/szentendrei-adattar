// SPDX-License-Identifier: EUPL-1.2
// szentendrei.hu – közös oldalszkript: megjelenésváltó, verzió a láblécben, kereső, adatforrás-táblázat.
// Nincs süti, nincs külső szkript; a megjelenést, a választott modellt és a tájékoztató elfogadását csak a böngésző jegyzi meg (localStorage).
(function () {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  // Kocka mód: JSON színezése kódszerkesztő módra (kulcs, szöveg, szám, írásjel); minden darab escape-elve.
  const jsonSzin = (obj) => {
    const json = JSON.stringify(obj, null, 2);
    let ki = "", utolso = 0;
    for (const m of json.matchAll(/("(?:\\.|[^"\\])*")(\s*:)?|\b(?:true|false|null)\b|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|[{}\[\],]/g)) {
      ki += esc(json.slice(utolso, m.index));
      const osztaly = m[1] ? (m[2] ? "kod-kulcs" : "kod-szoveg") : /^[{}\[\],]$/.test(m[0]) ? "kod-irasjel" : "kod-szam";
      ki += m[1] && m[2] ? `<span class="kod-kulcs">${esc(m[1])}</span><span class="kod-irasjel">${esc(m[2])}</span>`
                         : `<span class="${osztaly}">${esc(m[0])}</span>`;
      utolso = m.index + m[0].length;
    }
    return ki + esc(json.slice(utolso));
  };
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
        ...(t.tipus === "ulesanyag" ? [`${t.testulet || ""} ülésanyaga, a város által közzétett formában, változtatás nélkül${t.belso_ut ? "; a ZIP-ben: " + t.belso_ut : ""}`] : []),
        ...(forrasJelzes(t, true) ? [forrasJelzes(t, true)] : []),
        "Letöltve a szentendrei.hu adattárából (CC BY 4.0). Gépi szövegkinyerés: vitás esetben az eredeti dokumentum az irányadó.",
        "", "".padEnd(72, "-"), "",
      ].join("\r\n");
      // A PDF-ek oldalhatárát (\f) olvasható jelölésre cseréljük: „— 2. oldal —”.
      let oldal = 1;
      const szoveg = (t.szoveg || "").replace(/\f/g, () => `\n\n— ${++oldal}. oldal —\n\n`);
      letolt(`${t.id}.txt`, "\uFEFF" + fej + szoveg.replace(/\r?\n/g, "\r\n"), "text/plain;charset=utf-8");
    } catch (e) {
      location.href = a.href; // ha valami nem megy, legalább a JSON megnyílik
    }
  });

  // --- megjelenés: téma (automatikus, világos, sötét, nagy kontraszt), betűméret, kocka mód ---
  // Mindhárom a <html> elem attribútuma (data-theme, data-betu, data-kocka); a böngésző jegyzi meg.
  const MEGJELENES = {
    tema: { kulcs: "szentendrei-tema", ertekek: ["auto", "light", "dark", "kontraszt"], attr: "data-theme", alap: "auto" },
    betu: { kulcs: "szentendrei-betu", ertekek: ["normal", "nagy", "nagyobb"], attr: "data-betu", alap: "normal" },
  };
  const beallit = (nev, ertek, ment) => {
    const b = MEGJELENES[nev];
    if (!b.ertekek.includes(ertek)) ertek = b.alap;
    if (ertek === b.alap) document.documentElement.removeAttribute(b.attr);
    else document.documentElement.setAttribute(b.attr, ertek);
    document.querySelectorAll(`[data-beallitas="${nev}"] button`).forEach((g) => g.setAttribute("aria-pressed", g.dataset.ertek === ertek ? "true" : "false"));
    if (ment) try { localStorage.setItem(b.kulcs, ertek); } catch (e) { /* nem baj */ }
  };
  // Kiegészítők (bármelyik témával és betűmérettel együtt): kocka mód és jogász mód.
  const KIEGESZITOK = { kocka: "kockaMod", jogasz: "jogaszMod" };
  const kiegeszito = (nev, be, ment) => {
    if (be) document.documentElement.setAttribute(`data-${nev}`, ""); else document.documentElement.removeAttribute(`data-${nev}`);
    const k = document.getElementById(KIEGESZITOK[nev]); if (k) k.checked = be;
    if (nev === "jogasz" && !be) { const t = $("#tipus"); if (t) t.value = ""; } // rejtett szűrő ne maradjon bekapcsolva
    if (ment) try { localStorage.setItem(`szentendrei-${nev}`, be ? "1" : "0"); } catch (e) { /* nem baj */ }
    document.dispatchEvent(new CustomEvent("kiegeszito", { detail: { nev, be } })); // pl. a modellválasztó figyeli
  };
  for (const nev of Object.keys(MEGJELENES)) {
    let e = MEGJELENES[nev].alap;
    try { e = localStorage.getItem(MEGJELENES[nev].kulcs) || e; } catch (err) { /* privát mód */ }
    beallit(nev, e, false);
  }
  for (const nev of Object.keys(KIEGESZITOK)) {
    let be = false;
    try { be = localStorage.getItem(`szentendrei-${nev}`) === "1"; } catch (err) { /* privát mód */ }
    kiegeszito(nev, be, false);
  }
  const mGomb = $("#megjelenesGomb"), mPanel = $("#megjelenesPanel");
  if (mGomb && mPanel) {
    const nyit = (be) => { mPanel.hidden = !be; mGomb.setAttribute("aria-expanded", be); };
    mGomb.addEventListener("click", () => nyit(mPanel.hidden));
    document.addEventListener("click", (ev) => { if (!mPanel.hidden && !ev.target.closest(".megjelenes")) nyit(false); });
    document.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && !mPanel.hidden) { nyit(false); mGomb.focus(); } });
    mPanel.addEventListener("click", (ev) => {
      const g = ev.target.closest("[data-beallitas] button");
      if (g) beallit(g.closest("[data-beallitas]").dataset.beallitas, g.dataset.ertek, true);
    });
    for (const [nev, id] of Object.entries(KIEGESZITOK)) {
      document.getElementById(id)?.addEventListener("change", (ev) => kiegeszito(nev, ev.target.checked, true));
    }
  }
  const kockaModban = () => document.documentElement.hasAttribute("data-kocka");

  // --- aktuális oldal jelölése a lábléc menüjében ---
  const here = location.pathname.replace(/\.html$/, "").replace(/\/$/, "").replace(/^\/adattar\/.*/, "/adattar") || "/";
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
    kozterulet: { mappa: "kozteruletek", nev: "Közterület-adat" },
    hulladek: { mappa: "", nev: "Hulladéknaptár" },
    cegdok: { mappa: "cegdokumentumok", nev: "Városi cég dokumentuma" },
    ulesanyag: { mappa: "ulesdokumentumok", nev: "Ülésanyag" },
    szervezet: { mappa: "szervezetek", nev: "Városi intézmény / cég" },
  };
  // Ülésanyag: változtatás nélkül, ahogy a város közzétette; „Személyes adatot jelzek” – levél nekünk, kérésre
  // másolatban a jegyzőnek. A levelet a látogató saját levelezője küldi; az oldal nem küld és nem tárol semmit.
  const JELZES_CIM = "johogy@szentendrei.hu", VAROS_CIM = "jegyzo@szentendrei.hu";
  const jelzesLevel = (t, varos) => {
    const body = [
      "Személyes adat egy ülésanyagban – jelzés", "",
      `Dokumentum: ${t.cim}`, `Azonosító: ${t.id}`, `Eredeti: ${t.url}`,
      ...(t.belso_ut ? [`A ZIP-ben: ${t.belso_ut}`] : []),
      "Oldal (ha tudja): ", "Milyen adat, és miért nem kellene nyilvánosnak lennie: ", "", "",
      "—", "A levelet a szentendrei.hu „Személyes adatot jelzek” gombja készítette elő. A szentendrei.hu független",
      "kezdeményezés, nem az önkormányzat oldala; a dokumentumot a város közzétételéből, változtatás nélkül közli.",
    ].join("\r\n");
    return `mailto:${JELZES_CIM}?${varos ? "cc=" + encodeURIComponent(VAROS_CIM) + "&" : ""}subject=${encodeURIComponent("Személyes adat jelzése – " + t.id)}&body=${encodeURIComponent(body)}`;
  };
  const ulesBlokk = (t) => t.tipus !== "ulesanyag" ? "" : `
          <p class="src-what valtozatlan">A város által közzétett formában, változtatás nélkül.${t.belso_ut ? ` A ZIP-ben: <code>${esc(t.belso_ut)}</code>` : ""}</p>
          <details class="jelzes"><summary>Személyes adatot jelzek</summary>
            <p>Ha ebben a dokumentumban olyan személyes adat szerepel, amelynek nem kellene nyilvánosnak lennie, írjon nekünk: rövid határidőn belül levesszük a nyilvános oldalról, és ha kell, jelezzük az önkormányzatnak. A gomb a saját levelezőjében nyit egy előre kitöltött levelet; az oldal semmit nem küld el és nem tárol.</p>
            <label><input type="checkbox" data-jelzes-varos> Másolatban az önkormányzat jegyzője is kapja meg</label>
            <a class="btn" href="${esc(jelzesLevel(t, false))}" data-jelzes-level data-alap="${esc(jelzesLevel(t, false))}" data-varossal="${esc(jelzesLevel(t, true))}">Levél megnyitása</a>
          </details>`;
  document.addEventListener("change", (ev) => {
    const cb = ev.target.closest("[data-jelzes-varos]");
    const a = cb?.closest(".jelzes")?.querySelector("[data-jelzes-level]");
    if (a) a.href = cb.checked ? a.dataset.varossal : a.dataset.alap;
  });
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
  // Mikor néztük meg utoljára a város oldalát (api/v1/ellenorzes.json, a napi futás írja).
  let ellenorzes = null;
  fetch("/api/v1/ellenorzes.json", { cache: "no-cache" }).then((r) => (r.ok ? r.json() : null))
    .then((e) => {
      ellenorzes = e;
      // Adatforrások oldal: forrásonként a legutóbbi ellenőrzés napja.
      document.querySelectorAll("[data-ellenorzes]").forEach((el) => {
        const f = e?.forrasok?.[el.dataset.ellenorzes];
        if (f?.ellenorizve) el.textContent = `${el.dataset.cimke || "Utoljára ellenőrizve"}: ${huDate(f.ellenorizve)}`;
      });
    }).catch(() => {});
  // Ha a forrás eltűnt: a dokumentum szövege a saját archivált másolatunkból elérhető marad (forrasfigyelo.py).
  const forrasJelzes = (t, sima) => {
    const masolat = t.sajat_masolat ? `; a szöveg a saját, ${huDate(t.sajat_masolat)}-i másolatunkból származik` : "";
    const s = t.forras_elerhetetlen
      ? `Az eredeti dokumentum ${huDate(t.forras_elerhetetlen)} óta nem érhető el a forrásnál${masolat}.`
      : t.forrasbol_eltunt
        ? `A forrás ${huDate(t.forrasbol_eltunt)} óta nem sorolja fel ezt a dokumentumot${masolat}.`
        : "";
    return sima || !s ? s : `<span class="src-what forras-jelzes">⚠ ${esc(s)}</span>`;
  };
  // Saját oldala (/dokumentum/<azonosító>) az adattár dokumentumainak van; a közterület és a hulladéknaptár nem dokumentum.
  const sajatOldal = (t) => t.id && !["kozterulet", "hulladek"].includes(t.tipus);

  const nincsLink = (t) => {
    if (t.tipus !== "hatarozat") return "Az eredeti dokumentum linkje még nincs a város oldalán";
    const nap = ellenorzes?.hatarozatok;
    const mell = (t.mellekletek || []).length;
    return `A város nem tette közzé ennek a határozatnak a szövegét: a címét közli, de a fájlmegosztón ` +
      (mell ? `a határozat szövege nincs, csak ${mell === 1 ? "a melléklete" : "a mellékletei"}` : "nincs hozzá fájl") +
      (t.nincs_kozzeteve_ota ? ` (${esc(huDate(t.nincs_kozzeteve_ota))} óta észleljük` + (nap ? `, utoljára ellenőrizve: ${esc(huDate(nap))})` : ")")
        : nap ? ` (ellenőrizve: ${esc(huDate(nap))})` : "") +
      ` · <a href="${esc(safeUrl(t.forras))}" rel="noopener">a város oldala</a>`;
  };

  // --- kereső (kezdőlap) ---
  const form = $("#keresoForm");
  if (form) {
    const input = $("#q"), out = $("#talalatok");
    const tipusValaszto = $("#tipus");
    const tipusMezo = () => tipusValaszto?.value || "";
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
        const apiUrl = `/api/v1/kereses?q=${encodeURIComponent(q)}&limit=30${tipus ? "&tipus=" + tipus : ""}`;
        const t0 = performance.now();
        const r = await fetch(apiUrl);
        if (!r.ok) throw new Error(r.status);
        const d = await r.json();
        // Kocka mód: a nyers API-hívás és a válasz eleje (csak kocka módban látszik, CSS-sel)
        const kockaInfo = `<details class="kocka-info"><summary>&gt;_ API-hívás · ${Math.round(performance.now() - t0)} ms · ${(d.talalatok || []).length} találat</summary>`
          + `<pre><span class="kod-kulcs">GET</span> <a href="${esc(apiUrl)}">${esc(apiUrl)}</a>\n\n<span class="kod-irasjel">$</span> curl -s <span class="kod-szoveg">'https://szentendrei.hu${esc(apiUrl)}'</span>\n\n${jsonSzin((d.talalatok || []).slice(0, 2))}${(d.talalatok || []).length > 2 ? "\n…" : ""}</pre></details>`;
        out.innerHTML = kockaInfo + render(q, d.talalatok || []);
        out.querySelector(".sum")?.focus();
      } catch (e) {
        out.innerHTML = `<p class="err">A keresés most nem érhető el. Próbálja újra kicsit később.</p>`;
      }
    };
    const render = (q, list) => {
      if (!list.length) {
        return `<p class="sum" tabindex="-1">Nincs találat erre: <strong>${esc(q)}</strong>.</p>
          <div class="empty-box">Próbáljon rövidebb vagy más szót (pl. „parkolás”, „költségvetés”). A rendeletekben (a hatályosakban is), a határozatokban, a rendelettervezetekben, a testületi és bizottsági ülések anyagaiban és a városi cégek dokumentumaiban keresünk.</div>`;
      }
      const items = list.map((t) => {
        const snip = esc(t.reszlet || "").replace(/\[/g, "<mark>").replace(/\]/g, "</mark>");
        const temak = (t.temak || "").split(" ").filter(Boolean).map((x) => `<span class="tag">${esc(x)}</span>`).join("");
        const mell = (t.mellekletek || []).map((m, i) => `<a href="${esc(safeUrl(m))}" rel="noopener">Melléklet${t.mellekletek.length > 1 ? " " + (i + 1) : ""}</a>`).join("");
        const tip = (TIPUS[t.tipus] || TIPUS.rendelet).nev;
        return `<article class="hit">
          <h2>${sajatOldal(t) ? `<a href="/dokumentum/${encodeURIComponent(t.id)}">${esc(t.cim)}</a>` : esc(t.cim)}</h2>
          <div class="meta">${t.tipus === "tervezet"
            ? `${esc(tip)} · ülés: ${esc(huDate(t.datum))}`
            : t.tipus === "hatalyos"
            ? `${esc(tip)} · ${esc(t.szam)}${t.datum ? " · kihirdetve: " + esc(huDate(t.datum)) : ""}`
            : t.tipus === "ulesanyag"
            ? `${esc(tip)} · ${esc(t.testulet || "")} · ülés: ${esc(t.datum ? huDate(t.datum) : t.ules_honap || "–")}`
            : `${esc(tip)} · ${esc(t.szam)}${t.datum ? " · " + esc(huDate(t.datum)) : ""}`} ${temak}${forrasJelzes(t)}</div>
          ${snip ? `<p class="snip">${snip}</p>` : ""}
          <div class="links">
            ${t.url ? `<a href="${esc(safeUrl(t.url))}" rel="noopener">${t.belso_ut ? "Eredeti (ZIP a város fájlmegosztóján)" : "Eredeti dokumentum"}</a>` : `<span class="err">${nincsLink(t)}</span>`}
            ${mell}
            ${letoltoLinkek(t, false)}
          </div>${ulesBlokk(t)}
        </article>`;
      }).join("");
      return `<p class="sum" tabindex="-1">${list.length} találat erre: <strong>${esc(q)}</strong>. A pontos szöveg mindig az eredeti dokumentumban van.</p>${items}`;
    };
    form.addEventListener("submit", (ev) => { ev.preventDefault(); run(input.value, true); });
    tipusValaszto?.addEventListener("change", () => { if (input.value.trim()) run(input.value, true); });
    document.querySelectorAll(".ideas a").forEach((a) => a.addEventListener("click", (ev) => {
      ev.preventDefault(); input.value = a.dataset.q; run(a.dataset.q, true);
    }));
    const fromUrl = () => {
      const u = new URL(location.href);
      const q = u.searchParams.get("q") || "";
      const tipus = u.searchParams.get("tipus") || "";
      if (tipusValaszto) tipusValaszto.value = TIPUS[tipus] ? tipus : "";
      input.value = q; run(q, false);
    };
    addEventListener("popstate", fromUrl);
    fromUrl();
  }

  // --- „Kísérleti oldal” tájékoztató: első látogatáskor, amíg nem döntenek ---
  // Két döntés: "mind" (az MI-kereső is) vagy "mi-nelkul" (csak a kulcsszavas kereső). A böngésző megjegyzi,
  // verzióval. A kilépés sima link a város hivatalos oldalára. A lábléc linkje bármikor újra megnyitja.
  const kiserleti = $("#kiserleti");
  const KISERLETI_KULCS = "szentendrei-kiserleti";
  const kiserletiVerzio = kiserleti?.dataset.kiserletiVerzio || "1";
  let kiserletiMod = null;
  try {
    const [v, mod] = (localStorage.getItem(KISERLETI_KULCS) || "").split(":");
    if (v === kiserletiVerzio) kiserletiMod = mod === "mi-nelkul" ? "mi-nelkul" : "mind";
  } catch (e) { /* privát mód: minden oldalon megkérdezzük */ }
  const kiserletiDont = (mod) => {
    kiserletiMod = mod;
    try { localStorage.setItem(KISERLETI_KULCS, `${kiserletiVerzio}:${mod}`); } catch (e) { /* ebben a lapban így is érvényes */ }
    document.dispatchEvent(new CustomEvent("kiserleti-mod", { detail: mod }));
    kiserleti.close();
  };
  const kiserletiNyit = () => { if (kiserleti && !kiserleti.open && typeof kiserleti.showModal === "function") kiserleti.showModal(); };
  if (kiserleti && typeof kiserleti.showModal === "function") {
    // Esc-re csak akkor zárul, ha már döntöttek; különben döntést kérünk. (A böngésző egy idő után az Esc-et
    // nem engedi letiltani, ezért ha döntés nélkül bezárul, újra megnyitjuk.)
    kiserleti.addEventListener("cancel", (ev) => { if (!kiserletiMod) ev.preventDefault(); });
    kiserleti.addEventListener("close", () => { if (!kiserletiMod) kiserleti.showModal(); });
    $("#kiserletiIgen").addEventListener("click", () => kiserletiDont("mind"));
    $("#kiserletiMiNelkul").addEventListener("click", () => kiserletiDont("mi-nelkul"));
    $("#kiserletiBeallitas")?.addEventListener("click", (ev) => { ev.preventDefault(); kiserletiNyit(); });
    // Az adatkezelési tájékoztatót és az impresszumot a döntés előtt is el lehessen olvasni.
    const olvasnivalo = /^\/(adatkezeles|impresszum)/.test(location.pathname);
    if (!kiserletiMod && !olvasnivalo) kiserletiNyit();
  }

  // --- kezdőlap: MI-kereső (kérdés-válasz a dokumentumokból, forrásmegjelöléssel) ---
  // A beszélgetés csak ebben a lapban, a memóriában él; semmit nem mentünk el.
  const kerdezz = $("#kerdezz");
  if (kerdezz) {
    const urlap = $("#kerdesForm"), mezo = $("#kerdesMezo"), lista = $("#beszelgetes"), uj = $("#ujBeszelgetes");
    const gomb = urlap.querySelector('button[type="submit"]');
    let elozmeny = [], sorszam = 0;
    // A „Hibát jelzek” levélhez: a beszélgetés körei, csak ebben a lapban, a memóriában (az új beszélgetés törli).
    let korok = [];
    let modellek = [], alapModell = "";
    const HIBA_CIM = "johogy@szentendrei.hu", HIBA_TARGY = "Hibajegy – MI-kereső";
    // Biztonságos mini-formázó: előbb mindent escape-elünk, csak utána jön a **félkövér**, a felsorolás és a [n] hivatkozás.
    const formaz = (szoveg, kor, ervenyes) => {
      const sorok = String(szoveg || "").replace(/\r/g, "").split("\n");
      let html = "", lista = false, bek = [];
      const inline = (x) => esc(x)
        .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
        // A válaszban kiírt link (pl. a közterület oldala) kattintható, puszta címként és [szöveg](cím) alakban is.
        // A szöveg már escape-elt, a link csak http(s). Új lapon nyílik, hogy a beszélgetés megmaradjon.
        .replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)<]+)\)|\bhttps?:\/\/[^\s<]*[^\s<.,;:!?)\]”"]/g, (m, cim, url) => {
          const u = url || m, t = cim || m.replace(/^https?:\/\//, "");
          return `<a href="${u}" target="_blank" rel="nofollow noopener">${t}</a>`;
        })
        .replace(/\[(\d{1,2})\]([.,;:!?)]?)/g, (m, n, irasjel) => ervenyes.has(+n)
          ? `<span class="nw"><a class="ref" href="#f${kor}-${n}" aria-label="${n}. forrás">${n}</a>${irasjel}</span>` : irasjel);
      const zarBek = () => { if (bek.length) { html += `<p>${bek.map(inline).join("<br>")}</p>`; bek = []; } };
      for (const sor of sorok) {
        const t = sor.trim();
        if (/^[-*•]\s+/.test(t)) {
          zarBek();
          if (!lista) { html += "<ul>"; lista = true; }
          html += `<li>${inline(t.replace(/^[-*•]\s+/, ""))}</li>`;
          continue;
        }
        if (lista) { html += "</ul>"; lista = false; }
        if (!t) zarBek(); else bek.push(t.replace(/^#+\s*/, ""));
      }
      zarBek(); if (lista) html += "</ul>";
      return html;
    };
    // A releváns részek helye: „3., 7. és 9. oldal” (PDF) vagy „5. § és 7. §” (Jogszabálytár).
    const helyekSzoveg = (h) => {
      if (!h?.length) return "";
      if (h.every((x) => x.endsWith(" oldal"))) {
        const sz = h.map((x) => x.replace(" oldal", ""));
        return (sz.length > 1 ? sz.slice(0, -1).join(", ") + " és " + sz.at(-1) : sz[0]) + " oldal";
      }
      return h.length > 1 ? h.slice(0, -1).join(", ") + " és " + h.at(-1) : h[0];
    };
    const forrasSor = (t, kor) => `<li id="f${kor}-${t.n}"><span class="n">${t.n}</span>
      <span class="cim">${esc(t.cim)}${t.helyek?.length ? ` <span class="hely">· ${esc(helyekSzoveg(t.helyek))}</span>` : ""}</span>
      <span class="meta">${esc((TIPUS[t.tipus] || TIPUS.rendelet).nev)}${t.szam ? " · " + esc(t.szam) : ""}${t.datum ? " · " + esc(huDate(t.datum)) : ""} ·
        ${t.url ? `<a href="${esc(safeUrl(t.url))}" rel="noopener">${t.tipus === "kozterulet" ? "Adat (© OpenStreetMap-közreműködők)" : t.tipus === "hulladek" ? "A szolgáltató oldala" : "Eredeti dokumentum"}</a>` : `<span class="err">${nincsLink(t)}</span>`}</span></li>`;
    const kerdez = async (k, kertModell) => {
      k = k.trim();
      if (!k || gomb.disabled) return;
      const kor = ++sorszam;
      const modell = kertModell || $("#modellValaszto").value || "";
      const mInfo = modellek.find((m) => m.kulcs === modell);
      const doboz = document.createElement("div");
      doboz.className = "kor";
      doboz.innerHTML = `<div class="k">${esc(k)}</div><div class="v"><p class="var">A dokumentumokat olvasom</p>`
        + (mInfo?.lassu ? `<p class="var-megj">${esc(mInfo.nev)}: ez a modell lassabban válaszol, akár egy percig is eltarthat.</p>` : "")
        + `</div>`;
      lista.appendChild(doboz);
      const gorget = () => doboz.scrollIntoView({ block: "start", behavior: "smooth" }); // a kérdés és a válasz eleje látsszon
      gorget();
      const v = doboz.querySelector(".v");
      gomb.disabled = true; mezo.value = ""; mezo.style.height = "auto";
      const keres = { kerdes: k, elozmeny, modell };
      const t0 = performance.now();
      try {
        const r = await fetch("/api/v1/kerdes", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify(keres) });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(d.detail || "A válasz most nem készült el. Próbálja újra kicsit később.");
        const ervenyes = new Set((d.forrasok || []).map((t) => t.n));
        v.innerHTML = formaz(d.valasz, kor, ervenyes)
          + (d.forrasok?.length ? `<details class="forras-blokk"><summary>Források (${d.forrasok.length})</summary><ol class="forrasok">${d.forrasok.map((t) => forrasSor(t, kor)).join("")}</ol></details>` : "")
          + (d.tovabbi?.length ? `<details class="forras-blokk"><summary>További dokumentumok, amelyeket átnéztem (${d.tovabbi.length})</summary><ol class="forrasok">${d.tovabbi.map((t) => forrasSor(t, kor)).join("")}</ol></details>` : "")
          + (d.modell_nev ? `<p class="modell-jel">Válaszolt: ${esc(d.modell_nev)}</p>` : "")
          + `<div class="hibajegy"><button class="link-gomb" type="button" data-hiba="${kor}" aria-expanded="false">Hibát jelzek</button></div>`
          + `<details class="kocka-info"><summary>&gt;_ POST /api/v1/kerdes · ${Math.round(performance.now() - t0)} ms · ${esc(d.modell || "")}`
          + `${d.token ? ` · ${d.token.bemenet} + ${d.token.kimenet} token` : ""}</summary>`
          + `<pre><span class="kod-irasjel">// kérés</span>\n${jsonSzin({ ...keres, elozmeny: `[${keres.elozmeny.length} korábbi kérdés-válasz]` })}\n\n`
          + `<span class="kod-irasjel">// válasz (a szöveg nélkül)</span>\n${jsonSzin({ modell: d.modell, verzio: d.verzio, token: d.token, forrasok: (d.forrasok || []).map((t) => `[${t.n}] ${t.id}`), tovabbi: (d.tovabbi || []).map((t) => t.id) })}</pre></details>`;
        elozmeny = [...elozmeny, { kerdes: k, valasz: d.valasz }].slice(-4);
        korok.push({ kor, kerdes: k, valasz: d.valasz || "", modell_nev: d.modell_nev || "", modell: d.modell || "",
          verzio: d.verzio || "", token: d.token || null, ms: Math.round(performance.now() - t0),
          forrasok: (d.forrasok || []).map((t) => `[${t.n}] ${t.id}`), tovabbi: (d.tovabbi || []).map((t) => t.id),
          ido: new Date().toLocaleString("hu-HU", { dateStyle: "short", timeStyle: "short" }) });
        gorget();
        uj.hidden = false;
      } catch (e) {
        // Ha nem az alapmodell válaszolt (pl. a lassabb Mistral), egy gombbal ugyanez a kérdés mehet a Claude-nak.
        const alap = modellek.find((m) => m.kulcs === alapModell);
        v.innerHTML = `<p class="err">${esc(e.message)}</p>`
          + (alap && modell && modell !== alapModell
            ? `<p><button class="btn masodlagos" type="button" data-ujra="${esc(alapModell)}">Kérdezze meg a Claude-ot</button></p>` : "")
          + `<p>Addig is kereshet kulcsszóval: <a href="/?q=${encodeURIComponent(k)}">${esc(k)}</a></p>`;
        const ujra = v.querySelector("[data-ujra]");
        if (ujra) ujra.addEventListener("click", () => { doboz.remove(); kerdez(k, ujra.dataset.ujra); });
      } finally {
        gomb.disabled = false;
        mezo.focus();
      }
    };
    // --- „Hibát jelzek”: előre kitöltött levél a látogató saját levelezőjében. A szerver semmit nem kap és nem tárol. ---
    const rovidit = (x, n) => (x.length > n ? x.slice(0, n).trimEnd() + " […]" : x);
    const korSzoveg = (r, hossz) => {
      let t = `Kérdés: ${r.kerdes}\n\nVálasz${r.modell_nev ? ` (${r.modell_nev})` : ""}:\n${hossz ? rovidit(r.valasz, hossz) : r.valasz}\n`;
      if (r.forrasok.length) t += `\nForrások: ${r.forrasok.join(", ")}\n`;
      if (kockaModban()) {
        t += `\nTechnikai adatok: modell: ${r.modell || "–"}`
          + (r.token ? ` · token: ${r.token.bemenet} + ${r.token.kimenet}` : "") + ` · válaszidő: ${r.ms} ms`
          + (r.tovabbi.length ? `\nÁtnézett további dokumentumok: ${r.tovabbi.join(", ")}` : "") + "\n";
      }
      return t;
    };
    const hibaLevel = (kor, egesz, teljes) => {
      const valasztott = egesz ? korok : korok.filter((r) => r.kor === kor);
      // A levélhivatkozás hossza korlátos: a levélbe rövidített válasz kerül, a Másolás a teljes szöveget adja.
      const hossz = teljes ? 0 : Math.max(300, Math.floor(1500 / valasztott.length));
      const utolso = valasztott[valasztott.length - 1] || {};
      return "Mi a hiba?\n\n\n\n"
        + valasztott.map((r, i) => `--- ${valasztott.length > 1 ? `${i + 1}. kérdés-válasz ` : ""}(${r.ido}) ---\n${korSzoveg(r, hossz)}`).join("\n")
        + `\n---\nszentendrei.hu MI-kereső${utolso.verzio ? `, v${utolso.verzio}` : ""} · ${location.origin}\n`
        + (teljes ? "" : "(A válasz a levélben rövidítve szerepelhet; a teljes szöveget az oldal Másolás gombja adja.)\n");
    };
    const mailtoLink = (szoveg) => `mailto:${HIBA_CIM}?subject=${encodeURIComponent(HIBA_TARGY)}&body=${encodeURIComponent(szoveg.replace(/\n/g, "\r\n"))}`;
    const vagolapra = async (szoveg) => {
      try { await navigator.clipboard.writeText(szoveg); return true; } catch (e) { /* régebbi böngésző */ }
      const t = document.createElement("textarea");
      t.value = szoveg; t.setAttribute("readonly", ""); t.style.position = "fixed"; t.style.opacity = "0";
      document.body.appendChild(t); t.select();
      let ok = false; try { ok = document.execCommand("copy"); } catch (e) { /* nem sikerült */ }
      t.remove(); return ok;
    };
    const hibaPanel = (gombEl) => {
      const kor = +gombEl.dataset.hiba;
      const tarto = gombEl.closest(".hibajegy");
      let panel = tarto.querySelector(".hiba-panel");
      if (panel) { panel.hidden = !panel.hidden; gombEl.setAttribute("aria-expanded", !panel.hidden); return; }
      panel = document.createElement("div");
      panel.className = "hiba-panel";
      const tobb = korok.length > 1;
      panel.innerHTML = `<p>Ha a válasz hibás, hiányos vagy félrevezető, kérjük, írja meg nekünk. A gomb egy előre kitöltett levelet nyit meg
        az Ön levelezőprogramjában, a <strong>${HIBA_CIM}</strong> címre. A levél elküldése előtt mindent láthat és törölhet belőle;
        mi az oldalon semmit nem mentünk el.</p>`
        + (tobb ? `<fieldset class="hiba-mit"><legend>Mit küldjön el?</legend>
          <label><input type="radio" name="hiba-${kor}" value="egy" checked> Csak ezt a kérdést és választ</label>
          <label><input type="radio" name="hiba-${kor}" value="mind"> Az egész beszélgetést (${korok.length} kérdés)</label></fieldset>` : "")
        + `<p class="hiba-gombok"><a class="btn masodlagos" data-level href="#">Levél megnyitása</a>
          <button class="btn masodlagos" type="button" data-masol>Másolás</button> <span class="hiba-jel" role="status"></span></p>`;
      tarto.appendChild(panel);
      gombEl.setAttribute("aria-expanded", "true");
      const egesz = () => panel.querySelector(`input[name="hiba-${kor}"]:checked`)?.value === "mind";
      const level = panel.querySelector("[data-level]");
      const frissitLink = () => { level.href = mailtoLink(hibaLevel(kor, egesz(), false)); };
      frissitLink();
      panel.addEventListener("change", frissitLink);
      level.addEventListener("click", frissitLink); // a kocka mód közben változhatott
      panel.querySelector("[data-masol]").addEventListener("click", async () => {
        const ok = await vagolapra(`Címzett: ${HIBA_CIM}\nTárgy: ${HIBA_TARGY}\n\n${hibaLevel(kor, egesz(), true)}`);
        panel.querySelector(".hiba-jel").textContent = ok
          ? `Kimásolva. Illessze be egy új levélbe, és küldje a ${HIBA_CIM} címre.`
          : "A másolás nem sikerült; jelölje ki és másolja a választ kézzel.";
      });
    };
    // A [n] hivatkozás kinyitja az összecsukott forráslistát, és odagörget.
    lista.addEventListener("click", (ev) => {
      const hg = ev.target.closest("[data-hiba]");
      if (hg) { hibaPanel(hg); return; }
      const ref = ev.target.closest("a.ref");
      if (!ref) return;
      const cel = document.getElementById(ref.getAttribute("href").slice(1));
      if (!cel) return;
      ev.preventDefault();
      const blokk = cel.closest("details");
      if (blokk) blokk.open = true;
      cel.scrollIntoView({ block: "nearest", behavior: "smooth" });
      cel.classList.add("kiemelve");
      setTimeout(() => cel.classList.remove("kiemelve"), 1600);
    });
    urlap.addEventListener("submit", (ev) => { ev.preventDefault(); kerdez(mezo.value); });
    mezo.addEventListener("keydown", (ev) => { if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); kerdez(mezo.value); } });
    kerdezz.querySelectorAll("[data-k]").forEach((a) => a.addEventListener("click", (ev) => { ev.preventDefault(); kerdez(a.dataset.k); }));
    uj.addEventListener("click", () => { elozmeny = []; korok = []; lista.innerHTML = ""; uj.hidden = true; mezo.focus(); });
    // A beviteli mező a szöveggel együtt nő (legfeljebb kb. 6 sorig), mint egy csevegőablakban.
    const noveszt = () => { mezo.style.height = "auto"; mezo.style.height = Math.min(mezo.scrollHeight, 180) + "px"; };
    mezo.addEventListener("input", noveszt);
    fetch("/api/v1/kerdes/allapot", { cache: "no-store" }).then((r) => r.json()).then((a) => {
      if (!a.elerheto || !a.modellek?.length) return;
      // Modellválasztó a szövegmező alatt; a figyelmeztetés mindig a választott szolgáltatót nevezi meg.
      // Modellválasztó mindenkinek, ha legalább két modell elérhető; az alapmodell a Claude.
      const valaszto = $("#modellValaszto");
      modellek = a.modellek;
      alapModell = a.alapertelmezett || a.modellek[0].kulcs;
      valaszto.innerHTML = a.modellek.map((m) =>
        `<option value="${esc(m.kulcs)}">${esc(m.cimke || m.nev + (m.eu ? " (EU)" : ""))}</option>`).join("");
      try { const v = localStorage.getItem("modell"); if (a.modellek.some((m) => m.kulcs === v)) valaszto.value = v; } catch (e) {}
      const frissit = () => {
        const m = a.modellek.find((x) => x.kulcs === valaszto.value) || a.modellek[0];
        $("#miSzolgaltato").textContent = `${m.nev}, ${m.ceg}`;
      };
      valaszto.addEventListener("change", () => { frissit(); try { localStorage.setItem("modell", valaszto.value); } catch (e) {} });
      frissit();
      $("#modellDoboz").hidden = a.modellek.length < 2;
      // Egy felület, két mód: fülek a mező felett. MI nélküli módban csak a kulcsszavas kereső látszik,
      // alatta egy sor jelzi, hogyan kapcsolható be az MI. Kulcsszavas link (?q=) a kulcsszó fület nyitja.
      const valto = $("#modValto"), fulMi = $("#fulMi"), fulKulcs = $("#fulKulcs"), kulcsPanel = $("#kulcsPanel");
      const fulre = (mi, fokusz) => {
        fulMi.setAttribute("aria-selected", mi); fulKulcs.setAttribute("aria-selected", !mi);
        fulMi.tabIndex = mi ? 0 : -1; fulKulcs.tabIndex = mi ? -1 : 0;
        kerdezz.hidden = !mi; kulcsPanel.hidden = mi;
        $("#kerdesBevitel").hidden = !mi; $("#kulcsBevitel").hidden = mi;
        if (fokusz) (mi ? mezo : $("#q")).focus();
      };
      fulMi.addEventListener("click", () => fulre(true, true));
      fulKulcs.addEventListener("click", () => fulre(false, true));
      valto.addEventListener("keydown", (ev) => {
        if (ev.key === "ArrowRight" || ev.key === "ArrowLeft") { ev.preventDefault(); const mi = fulKulcs.getAttribute("aria-selected") === "true"; fulre(mi, false); (mi ? fulMi : fulKulcs).focus(); }
      });
      const mutat = () => {
        const ki = kiserletiMod === "mi-nelkul";
        valto.hidden = ki;
        if (ki) { fulre(false, false); $("#kerdesBevitel").hidden = true; }
        else fulre(!new URLSearchParams(location.search).get("q"), false);
      };
      document.addEventListener("kiserleti-mod", mutat);
      mutat();
    }).catch(() => {});
  }

  // --- kezdőlap: „Most véleményezhető” doboz ---
  const tervezetSor = (t) => `<li><a href="${esc(safeUrl(t.url || t.forras))}" rel="noopener">${esc(t.cim.replace(/^Rendelettervezet – /, ""))}</a>
    <span class="src-what">Véleményezési határidő: <strong>${esc(hataridoSzoveg(t.hatarido))}</strong> · címzett: <a href="mailto:${esc(t.velemeny_email)}">${esc(t.velemeny_email)}</a> · tárgyalja a képviselő-testület: ${esc(huDate(t.datum))}</span></li>`;
  const doboz = $("#velemenyezheto");
  if (doboz) {
    fetch("/api/v1/tervezetek.json", { cache: "no-cache" }).then((r) => r.json()).then((list) => {
      const most = list.filter(nyitott);
      if (!most.length) return;
      doboz.innerHTML = `<h2>Most véleményezhető</h2><ul>${most.map(tervezetSor).join("")}</ul>
        <p class="hint">A város a szentendrei lakcímmel rendelkezők és a helyi szervezetek véleményét várja. <a href="https://szentendre.hu/varoshaza/onkormanyzat/rendeletek/tarsadalmi-vitara-bocsatott-rendelettervezetek" rel="noopener">A város oldalán</a></p>`;
      doboz.hidden = false;
    }).catch(() => {});
  }

  // --- adatforrások: darabszámok az adattár linkjeinél ---
  metaP.then((m) => {
    if (!m) return;
    document.querySelectorAll("[data-darab]").forEach((a) => {
      const n = m[a.dataset.darab];
      if (n != null) a.textContent = `${n} dokumentum – megnézem`;
    });
  });

  // --- adattár: egy típus táblázata szűkítéssel és lapozással ---
  const adattar = $("section.adattar");
  if (adattar) {
    const tipus = adattar.dataset.tipus, mappa = adattar.dataset.mappa;
    const fej = adattar.querySelector("thead tr"), test = adattar.querySelector("tbody");
    const mezo = $("#szukit"), darab = adattar.querySelector(".darab"), tobb = adattar.querySelector(".tobb");
    const OSZLOP = tipus === "tervezet"
      ? ["Ülés", "Véleményezési határidő", "Tervezet (link az eredetire)", "Adat"]
      : [tipus === "hatarozat" ? "Szám" : "Szám", tipus === "hatarozat" ? "Dátum" : "Kihirdetés", "Tárgy (link az eredetire)", "Adat"];
    fej.innerHTML = OSZLOP.map((o) => `<th scope="col">${o}</th>`).join("");
    const LAP = 25;
    let mind = [], szurt = [], lathato = LAP;
    const norm = (x) => String(x || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    const cimCella = (t) => `<a href="/dokumentum/${encodeURIComponent(t.id)}">${esc(t.cim)}</a>` +
      (t.url ? "" : ` <span class="pill terv">nincs eredeti</span>`);
    const sor = (t) => tipus === "tervezet"
      ? `<tr><td>${esc(huDate(t.datum))}</td><td>${esc(hataridoSzoveg(t.hatarido))} ${nyitott(t) ? `<span class="pill be">nyitott</span>` : `<span class="pill terv">lezárult</span>`}</td><td>${cimCella(t)}</td><td>${letoltoLinkek(t, true)}</td></tr>`
      : `<tr><td>${esc(t.szam || "–")}</td><td>${t.datum ? esc(t.datum.replace(/-/g, ". ") + ".") : "–"}</td><td>${cimCella(t)}${t.idoallapot ? `<span class="src-what">Egységes szerkezet, időállapot: ${esc(huDate(t.idoallapot))}</span>` : ""}${forrasJelzes(t)}</td><td>${letoltoLinkek(t, true)}</td></tr>`;
    const rajzol = () => {
      test.innerHTML = szurt.slice(0, lathato).map(sor).join("") ||
        `<tr><td colspan="4">Nincs ilyen tétel. Próbáljon más szót, vagy keressen a teljes szövegben a <a href="/?q=${encodeURIComponent(mezo.value)}">Keresőben</a>.</td></tr>`;
      const szoveggel = mind.filter((t) => t.van_szoveg).length;
      darab.textContent = mezo.value.trim()
        ? `${szurt.length} találat a(z) ${mind.length} tételből`
        : `${mind.length} tétel, ebből ${szoveggel} szöveggel`;
      tobb.hidden = szurt.length <= lathato;
      tobb.textContent = `Még ${Math.min(LAP, szurt.length - lathato)} (összesen ${szurt.length})`;
    };
    const szukit = () => {
      const szavak = norm(mezo.value).split(/\s+/).filter(Boolean);
      szurt = mind.filter((t) => { const h = norm([t.szam, t.cim, (t.temak || []).join(" "), t.datum].join(" ")); return szavak.every((w) => h.includes(w)); });
      lathato = LAP; rajzol();
      try { const u = new URL(location.href); if (mezo.value.trim()) u.searchParams.set("szukit", mezo.value.trim()); else u.searchParams.delete("szukit"); history.replaceState(null, "", u); } catch (e) { /* nem baj */ }
    };
    fetch(`/api/v1/${mappa}.json`, { cache: "no-cache" }).then((r) => r.json()).then((list) => {
      // legújabb elöl: dátum, majd azonosító szerint
      // A határozatok és a 2026-os rendeletek sorszáma időrendi (a dátum nem mindig ismert); a többinél a dátum számít.
      mind = (tipus === "hatarozat" || tipus === "rendelet")
        ? list.sort((a, b) => b.id.localeCompare(a.id))
        : list.sort((a, b) => (b.datum || "").localeCompare(a.datum || "") || b.id.localeCompare(a.id));
      mezo.value = new URL(location.href).searchParams.get("szukit") || "";
      szukit();
    }).catch(() => { test.innerHTML = `<tr><td colspan="4" class="err">Az adattár most nem érhető el.</td></tr>`; darab.textContent = ""; });
    mezo.addEventListener("input", szukit);
    tobb.addEventListener("click", () => { lathato += LAP; rajzol(); });
    adattar.closest(".page")?.querySelector('.fulek [aria-current="page"]')?.scrollIntoView({ block: "nearest", inline: "center" });
  }
})();
