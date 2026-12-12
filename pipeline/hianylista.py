# SPDX-License-Identifier: EUPL-1.2
"""Nyilvános hiánylista: dokumentumok, amelyekről tudjuk, hogy léteznek, de a szövegüket sehol nem találjuk.

Mielőtt bármit közérdekű adatigényléssel kérnénk ki, minden ismert helyen megkeressük; a lista ennek a keresésnek
az átlátható naplója. Tételenként és lépésenként rögzíti, hol, mikor és mit néztünk meg, és mit találtunk, így
egy adatigénylésben pontosan leírható, hol kerestük, és bárki ellenőrizheti, vagy segíthet (a „Segítek!” űrlappal).

Első köre a képviselő-testületi határozatok: a város közli a címüket, de a szövegük nincs a fájlmegosztón
(„nincs_kozzeteve_ota”, pipeline/hatarozatok.py). Az átfésülés lépései (MODSZERTAN):
  1. a város határozatoldala (a cím szerepel-e, van-e link);
  2. az évfolyam fájlmegosztó-mappája: minden fájl, amelynek a neve a sorszámmal kezdődik, bármi a neve többi része
     (így kerül elő, ha a határozat szövege pl. „Melleklet-01” néven van fent);
  3. a testületi és bizottsági ülésanyagok fájllistái (a város fájlmegosztóján, saját jegyzékünkből);
  4. a saját archívumunk teljes szövege: ülésanyagok, jegyzőkönyvek, más határozatok, amelyek a határozatot a
     számával és dátumával idézik („82/2026. (IV. 30.) Kt. határozat”) – a találatból a döntés napja is kiderül;
  5. kézi keresés hiteles helyeken (pipeline/forrasok/hianylista-kezi.json), dátummal és eredménnyel.

Állapotok: „nem találtuk” (adatigénylési jelölt); „csak hivatkozás” (egy dokumentum a számával és dátumával
hivatkozik rá, de a szövegét nem közli); „csak melléklete van fent” (a sorszámával csak melléklet nevű fájl van);
„megvan a jegyzőkönyvben” (a jegyzőkönyv közli a szövegét: nem kell kikérni, csak a hivatalos helyről hiányzik).
Kimenet: <adattár>/api/v1/hianylista.json (nyilvános, CC BY 4.0).
"""
import datetime
import json
import re
import sqlite3

MODSZERTAN = [
    {"lepes": "hatarozatoldal", "nev": "A város határozatoldala",
     "leiras": "A szentendre.hu évfolyamoldalán szerepel-e a határozat címe, és van-e hozzá fájl."},
    {"lepes": "evfolyam_mappa", "nev": "Az évfolyam fájlmegosztó-mappája",
     "leiras": "A város fájlmegosztóján az évfolyam határozatainak mappája: minden fájl, amelynek a neve a határozat "
               "sorszámával kezdődik (pl. „082-2026-…”), bármi a neve többi része."},
    {"lepes": "ulesanyag_fajlok", "nev": "Az ülésanyagok fájllistái",
     "leiras": "A testületi és bizottsági ülések anyagai a város fájlmegosztóján (több ezer fájl, ZIP-ek tartalmával "
               "együtt): van-e olyan fájl, amelynek a nevében a határozat száma szerepel."},
    {"lepes": "archivum_szoveg", "nev": "A saját archívum teljes szövege",
     "leiras": "Minden dokumentum szövege, amelyet a város közzétett, és mi archiváltunk (ülésanyagok, jegyzőkönyvek, "
               "határozatok, rendeletek): idézi-e valamelyik a határozatot a számával és a dátumával."},
    {"lepes": "kezi", "nev": "Kézi keresés hiteles helyeken",
     "leiras": "Webes keresés a város oldalain, a régi archiv.szentendre.hu-n, a városi lapban és korábbi "
               "adatigénylésekben (pl. KiMitTud); minden keresés dátummal és eredménnyel."},
]
IDEZET = 160  # karakter az idézet két oldalán
ALLAPOTOK = ("nem_talaltuk", "emlites", "csak_melleklet", "jegyzokonyvben")


def idezes_minta(szam: str) -> re.Pattern:
    """„82/2026” → a határozat számának idézése dátummal: „82/2026. (IV. 30.)”, „82/2026.(IV.30.) Kt.”."""
    n, ev = szam.split("/")[0], szam.split("/")[1][:4]
    # A dátum után a határozatra utaló szó kell („Kt.”, „sz. határozat”), mert ugyanazzal a számmal rendelet is van
    # („15/2025. (VI. 3.) önkormányzati rendelet” nem a 15/2025. határozat).
    return re.compile(rf"(?<![\d/]){n}/{ev}\.?\s*\(\s*([IVX]{{1,4}})\.?\s*(\d{{1,2}})\.?\s*\)"
                      rf"(?=\s*(?:Kt\.|KT\.|kt\.|sz(?:ámú|\.)\s*(?:Kt\.\s*)?határozat|határozat))")


def szoveget_kozli(szam: str, idezet: str) -> bool:
    """Az idézet maga a határozat szövege („… 82/2026. (IV.30.) Kt. sz. határozata: Szentendre Város …”), nem csak
    hivatkozás rá: a jegyzőkönyvek így közlik az elfogadott határozatot."""
    n, ev = szam.split("/")[0], szam.split("/")[1][:4]
    return bool(re.search(rf"(?<![\d/]){n}/{ev}\.?\s*\([^)]{{2,16}}\)\s*(?:Kt\.\s*)?(?:sz\.|számú)?\s*határozata?\s*:",
                          idezet, re.I))


ROMAI = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10, "XI": 11, "XII": 12}


def archivum_talalatok(con: sqlite3.Connection, t: dict, limit: int = 8) -> list[dict]:
    """A saját archívum dokumentumai, amelyek a határozatot a számával és dátumával idézik (a határozat maga nem)."""
    n, ev = t["szam"].split("/")[0], t["szam"].split("/")[1][:4]
    minta = idezes_minta(t["szam"])
    sorok = con.execute("""SELECT d.id, d.tipus, d.cim, d.datum, d.url, d.szoveg FROM kereso
                           JOIN dokumentum d ON d.id = kereso.id WHERE kereso MATCH ? AND d.id != ?""",
                        (f'"{n} {ev}"', t["id"])).fetchall()
    ki = []
    for azon, tipus, cim, datum, url, szoveg in sorok:
        m = minta.search(szoveg or "")
        if not m:
            continue
        eleje, vege = max(0, m.start() - IDEZET), min(len(szoveg), m.end() + IDEZET)
        honap, nap = ROMAI.get(m.group(1)), int(m.group(2))
        idezet = " ".join(szoveg[eleje:vege].replace("\f", " ").split())
        ki.append({"id": azon, "tipus": tipus, "cim": cim, "datum": datum or "", "url": url or "", "idezet": idezet,
                   "szoveg": szoveget_kozli(t["szam"], idezet),
                   "datum_idezetbol": f"{ev}-{honap:02d}-{nap:02d}" if honap and 1 <= nap <= 31 else ""})
    ki.sort(key=lambda x: (not x["szoveg"], x["tipus"] != "ulesanyag", x["datum"]))
    return ki[:limit]


def fajlnev_talalatok(t: dict, fajlok: list[tuple[str, str]], limit: int = 5) -> list[dict]:
    """Ülésanyag-fájlok (útvonal, link), amelyek nevében a határozat száma szerepel („82-2026”, „82_2026”, „082/2026”)."""
    n, ev = int(t["szam"].split("/")[0]), t["szam"].split("/")[1][:4]
    minta = re.compile(rf"(?<!\d)0*{n}[\s_./-]+{ev}(?!\d)")
    return [{"ut": ut, "url": url} for ut, url in fajlok if minta.search(ut.rsplit("/", 1)[-1])][:limit]


def tetel(t: dict, evfolyam: dict, con: sqlite3.Connection | None, ules_fajlok: list[tuple[str, str]],
          kezi: list[dict], ma: str) -> dict:
    mappa = evfolyam.get("mappa", "")
    mappa_url = f"https://ph.szentendre.hu/nextcloud/index.php/s/{mappa}" if mappa else ""
    lepesek = [{"lepes": "hatarozatoldal", "hol": t.get("forras", ""), "mikor": evfolyam.get("ellenorizve", ""),
                "eredmeny": "A címe szerepel, de nincs hozzá fájl."}]
    mell = t.get("mellekletek") or []
    lepesek.append({"lepes": "evfolyam_mappa", "hol": mappa_url, "mikor": evfolyam.get("ellenorizve", ""),
                    "eredmeny": (f"A határozat szövege nincs a mappában; a sorszámával {len(mell)} melléklet-nevű fájl van: "
                                 + ", ".join(m.rsplit("/", 1)[-1] for m in mell)) if mell else
                    "Nincs olyan fájl, amelynek a neve a sorszámával kezdődne.",
                    "talalatok": [{"url": m, "ut": m.rsplit("/", 1)[-1]} for m in mell]})
    fn = fajlnev_talalatok(t, ules_fajlok)
    lepesek.append({"lepes": "ulesanyag_fajlok", "hol": "a testületi és bizottsági ülésanyagok jegyzéke", "mikor": ma,
                    "eredmeny": f"{len(fn)} fájl nevében szerepel a száma." if fn else "Egyetlen fájl nevében sem szerepel a száma.",
                    "talalatok": fn})
    arch = archivum_talalatok(con, t) if con else []
    szoveges = [a for a in arch if a["szoveg"]]
    lepesek.append({"lepes": "archivum_szoveg", "hol": "a saját archívum (kb. 13 000 dokumentum teljes szövege)",
                    "mikor": ma,
                    "eredmeny": (f"A határozat szövege megvan: {szoveges[0]['cim']} közli („… határozata: …”)."
                                 if szoveges else
                                 f"{len(arch)} dokumentum hivatkozik rá a számával és a dátumával, de a szövegét nem közli."
                                 if arch else "Egyetlen dokumentum sem idézi a számával és a dátumával."),
                    "talalatok": arch})
    for k in kezi:
        lepesek.append({"lepes": "kezi", "hol": k.get("hol", ""), "mikor": k.get("mikor", ""),
                        "eredmeny": k.get("eredmeny", "")})
    datum_idezetbol = next((a["datum_idezetbol"] for a in arch if a["datum_idezetbol"]), "")
    allapot = ("jegyzokonyvben" if szoveges else "csak_melleklet" if mell else "emlites" if arch else "nem_talaltuk")
    return {"id": t["id"], "szam": t["szam"], "cim": t["cim"], "evfolyam": t["szam"].split("/")[1][:4],
            "eszlelve": t.get("nincs_kozzeteve_ota", ""), "becsult_datum": t.get("becsult_datum", ""),
            "datum_idezetbol": datum_idezetbol, "allapot": allapot, "lepesek": lepesek}


def run() -> dict:
    from .common import ADATOK, DB_PATH, ROOT, SITE_API, log, read_json, write_json
    from .hatarozatok import nem_kozzetettek
    ma = datetime.date.today()
    allapot = read_json(ADATOK / "hatarozatok" / "_allapot.json", {})
    kezi = read_json(ROOT / "pipeline" / "forrasok" / "hianylista-kezi.json", {})
    ules_fajlok: list[tuple[str, str]] = []
    for f in sorted((ADATOK / "ulesanyagok").glob("[!_]*.json")):
        ules_fajlok += [(x.get("ut", ""), x.get("url", "")) for x in read_json(f, [])]
    for f in sorted((ADATOK / "ulesdokumentumok").glob("[!_]*.json")):
        ules_fajlok += [(f"{x.get('ut', '')} / {x.get('belso_ut', '')}", x.get("url", "")) for x in read_json(f, [])]
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True) if DB_PATH.exists() else None
    tetelek, evfolyam_stat = [], {}
    try:
        for path in sorted((ADATOK / "hatarozatok").glob("[!_]*.json")):
            kulcs = path.stem
            lista = read_json(path, [])
            evfolyam_stat[kulcs] = {"osszes": len(lista), "fajllal": sum(1 for t in lista if t.get("url")),
                                    "mappa": allapot.get(kulcs, {}).get("mappa", "")}
            kesok = set(nem_kozzetettek(lista, ma))
            for t in lista:
                if t["szam"] in kesok:
                    tetelek.append(tetel(t, allapot.get(kulcs, {}), con, ules_fajlok,
                                         kezi.get(t["id"], []), ma.isoformat()))
    finally:
        if con:
            con.close()
    tetelek.sort(key=lambda x: (-int(x["evfolyam"]), int(x["szam"].split("/")[0])))
    osszes = {a: sum(1 for t in tetelek if t["allapot"] == a) for a in ALLAPOTOK}
    adat = {"frissitve": ma.isoformat(), "modszertan": MODSZERTAN, "kezi_altalanos": kezi.get("_altalanos", []),
            "evfolyamok": evfolyam_stat, "osszesites": osszes, "tetelek": tetelek,
            "licenc": "CC BY 4.0 (szentendrei.hu)"}
    valtozott = write_json(SITE_API / "hianylista.json", adat)
    log.info("Hiánylista: %s tétel %s, változott: %s", len(tetelek), osszes, valtozott)
    return {"tetelek": len(tetelek), **osszes, "valtozott": valtozott}


if __name__ == "__main__":
    from .common import setup_logging
    setup_logging()
    print(json.dumps(run(), ensure_ascii=False))
