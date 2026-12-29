# SPDX-License-Identifier: EUPL-1.2
"""3. lépés: adattár (SQLite + teljes szöveges keresés) és statikus API építése.

Kimenet:
  data/adattar.sqlite            – a kereső és a chat ebből dolgozik
  <adattár>/api/v1/meta.json          – verzió, frissítés ideje, darabszámok
  <adattár>/api/v1/rendeletek.json    – minden rendelet metaadata
  <adattár>/api/v1/rendeletek/<id>.json – egy rendelet, teljes szöveggel
  <adattár>/api/v1/hatarozatok.json   – minden határozat metaadata
  <adattár>/api/v1/hatarozatok/<id>.json – egy határozat, szöveggel (ha a város közzétette)
  <adattár>/api/v1/cegdokumentumok.json – a városi cégek közzétett dokumentumai (pipeline/cegek)
  <adattár>/api/v1/ulesdokumentumok.json – a testületi és bizottsági ülések anyagai (pipeline/ulesdokumentumok)

Elrejtés: a data/rejtett.json-ban felsorolt dokumentumok (személyesadat-jelzés után, pipeline/rejtes.py) és azok az
ülésanyagok, amelyeket a város levett vagy nem érhetők el, nem kerülnek a nyilvános adattárba és API-ba; az
archívumban megmaradnak. A már kiírt, de elrejtett dokumentumok API-fájlja törlődik.
"""
import datetime
import json
import re
import sqlite3

from . import anonim, archiv, hatalyba
from .common import ADATOK, DATA, ROOT, DB_PATH, SITE_API, VERSION, log, read_json, setup_logging, write_json


# Mappa a statikus API-ban típusonként.
MAPPA = {"rendelet": "rendeletek", "hatarozat": "hatarozatok", "tervezet": "tervezetek", "hatalyos": "hatalyos",
         "cegdok": "cegdokumentumok",  # cegdok: a városi cégek közzétett dokumentumai (pipeline/cegek)
         "ulesanyag": "ulesdokumentumok",  # a testületi és bizottsági ülések anyagai (pipeline/ulesdokumentumok)
         "szervezet": "szervezetek"}  # a város intézményei és cégei (pipeline/forrasok/szervezetek-szentendre.json)
REJTETT = DATA / "rejtett.json"
SZERVEZETEK_FORRAS = ROOT / "pipeline" / "forrasok" / "szervezetek-szentendre.json"
ROMAI = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10, "XI": 11, "XII": 12}


def datum_szovegbol(szam: str, szoveg: str) -> str:
    """A határozat dátuma a szövegéből: „12/2026. (II. 17.) Kt. határozat” → 2026-02-17. Ha nincs, üres."""
    sorszam, ev = szam.split("/")
    m = re.search(rf"\b{sorszam}/{ev}\.?\s*\(\s*([IVX]+)\.?\s*(\d{{1,2}})\.?\s*\)", szoveg[:3000])
    if not m or m.group(1) not in ROMAI:
        return ""
    return f"{ev}-{ROMAI[m.group(1)]:02d}-{int(m.group(2)):02d}"


# A keresési találatban is kellő mezők a típus-közös oszlopokon túl (az SQLite „extra” oszlopa, JSON-ban).
EXTRA_MEZOK = ("forras_elerhetetlen", "szoveg_forras", "szoveg_idoallapot", "forrasbol_eltunt", "nincs_kozzeteve_ota", "becsult_datum", "nev_eltakarva", "nev_dontesre_var", "sajat_masolat", "testulet", "belso_ut", "ules_honap",
               # hatálybalépés és hatályon kívül helyezés (pipeline/hatalyba.py)
               "hatalyba_lep", "hatalyon_kivul_helyezi", "hatalyat_veszti", "helyebe", "helyebe_id")


def forras_allapot(t: dict, elerhetetlen: dict) -> dict:
    """Ha a forrás már nem érhető el, vagy a tétel eltűnt a forrás listájáról: jelzés és a saját másolatunk napja."""
    kulcs = t.get("fajl_id") or t["id"]  # az ülésanyagnál az archivált fájl (pl. a ZIP) azonosítója számít
    e = elerhetetlen.get(kulcs)
    if e:
        t["forras_elerhetetlen"] = e["elerhetetlen_ota"]
    if t.get("forras_elerhetetlen") or t.get("forrasbol_eltunt"):
        valt = archiv.valtozatok(kulcs)
        if valt:
            t["sajat_masolat"] = valt[-1]["letoltve"][:10]
    return t


def rejtve(t: dict, rejtett: dict) -> bool:
    """Nyilvánosan elrejtendő-e: jelzés miatt elrejtettük (azonosító vagy útvonal-minta szerint), biztonsági szempontból
    érzékeny épület tervrajza, automatikus karanténban van (pipeline/karanten.py: döntésre vár), vagy a város levette /
    nem érhető el az ülésanyag."""
    from . import karanten
    return rejtve_karanten_nelkul(t, rejtett) or karanten.karanten_alatt(t)


def rejtve_karanten_nelkul(t: dict, rejtett: dict) -> bool:
    """Végleges (nem karanténos) elrejtés."""
    if t["id"] in rejtett or (t.get("fajl_id") and t["fajl_id"] in rejtett):
        return True
    if minta_szerint_rejtett(t, rejtett) or erzekeny_tervrajz(t):
        return True
    return t["tipus"] == "ulesanyag" and bool(t.get("forrasbol_eltunt") or t.get("forras_elerhetetlen"))


def minta_szerint_rejtett(t: dict, rejtett: dict) -> bool:
    """A „minta:<reguláris kifejezés>” kulcsú elrejtés a ZIP-en belüli útvonalra illik (pl. egy teljes tervdokumentáció
    mappája): python -m pipeline.rejtes elrejt-minta <minta> --ok "…"."""
    ut = t.get("belso_ut") or ""
    if not ut:
        return False
    # A minta illeszkedhet az eredeti (ékezetes) útvonalra és az ékezet nélküli alakjára is: a „rejtes keres” ékezet
    # nélkül listáz, ezért a minta gyakran ékezet nélküli („peticio”), a fájlnév viszont ékezetes („petíció”).
    alakok = (ut, _ekezet_nelkul(ut, alahuzas=True))
    return any(re.search(k[6:], a, re.I) for k in rejtett if k.startswith("minta:") for a in alakok)


# Biztonsági szempontból érzékeny épületek tervrajza (alaprajz: bejáratok, helyiségek, rácsok): akkor sem tesszük közzé,
# ha a város igen. Az útvonalban vagy a fájlnévben keressük, ékezet nélkül; a fájl az archívumban megmarad.
ERZEKENY_EPULET = re.compile(r"(?<![a-z])(ovi|ovoda|ovod|bolcsode|bolcsi|iskola|isk|gimnazium|kollegium|idosek|idosotthon|"
                             r"szocialis otthon|rendor|rendorseg|polgaror|tuzolto|tuzoltosag|korhaz|rendelo|"
                             r"egeszseghaz|mentoallomas|borton)", re.I)
TERVRAJZ_KIT = (".dwg", ".dxf", ".dwf", ".dgn")


def _ekezet_nelkul(s: str, alahuzas: bool = False) -> str:
    """Kisbetűs, ékezet nélküli alak; alapból az aláhúzásból szóköz lesz (alahuzas=True: marad)."""
    import unicodedata
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s if alahuzas else s.replace("_", " ")


def erzekeny_tervrajz(t: dict) -> bool:
    """Érzékeny épület (óvoda, iskola, rendőrség …) tervrajza: a ZIP-en belüli útvonal vagy a cím szerint."""
    ut = t.get("belso_ut") or t.get("url") or ""
    if not ut.lower().endswith(TERVRAJZ_KIT):
        return False
    return bool(ERZEKENY_EPULET.search(_ekezet_nelkul(ut)) or ERZEKENY_EPULET.search(_ekezet_nelkul(t.get("cim", ""))))


def szervezet_dokumentumok() -> int:
    """A kézzel gondozott szervezetlista (intézmények, cégek) kereshető dokumentumokként: így az MI-kereső is tudja,
    milyen intézménye van a városnak (pl. óvodák, rendészet), és csak létező hivatalt nevez meg."""
    import hashlib

    adat = read_json(SZERVEZETEK_FORRAS, {})
    (ADATOK / "szoveg").mkdir(parents=True, exist_ok=True)
    tetelek = []
    for kulcs, fajta in (("koltsegvetesi_szervek", "költségvetési szerv (intézmény)"),
                         ("gazdasagi_tarsasagok", "gazdasági társaság (városi cég)")):
        for o in adat.get(kulcs, []):
            azon = "szervezet-" + hashlib.sha1(o["nev"].encode()).hexdigest()[:10]
            sorok = [f"{o['nev']} – Szentendre Város {fajta}.", f"Feladatai: {o.get('feladatok', '')}"]
            if o.get("tulajdon"):
                sorok.append(f"Tulajdonosa: {o['tulajdon']}")
            sorok.append(f"Honlap: {o['honlap']}")
            (ADATOK / "szoveg" / f"{azon}.txt").write_text("\n".join(sorok) + "\n", encoding="utf-8")
            tetelek.append({"id": azon, "tipus": "szervezet", "szam": "", "datum": adat.get("ellenorizve", ""),
                            "cim": o["nev"], "url": o["honlap"], "mellekletek": [], "temak": ["intézmény"],
                            "forras": (o.get("forras") or [o["honlap"]])[0]})
    write_json(ADATOK / "szervezetek" / "szentendre.json", tetelek)
    return len(tetelek)


def osszegyujt(rejtett_db: list | None = None) -> list[dict]:
    szervezet_dokumentumok()
    tetelek = []
    elerhetetlen = read_json(ADATOK / "figyelo" / "elerhetetlen.json", {})
    rejtett = read_json(REJTETT, {})
    # ha a szöveg nem a város fájljából, hanem pótlásként máshonnan (Jogszabálytár) való: pipeline/szovegek.py
    szoveg_allapot = read_json(ADATOK / "szoveg" / "_allapot.json", {})
    for mappa in MAPPA.values():
        for path in sorted((ADATOK / mappa).glob("*.json")):
            if path.name.startswith("_"):
                continue  # belső állapotfájl
            for t in read_json(path, []):
                txt = ADATOK / "szoveg" / f"{t['id']}.txt"
                t = dict(t, szoveg=txt.read_text(encoding="utf-8") if txt.exists() else "")
                sz = szoveg_allapot.get(t["id"])
                if isinstance(sz, dict) and sz.get("szoveg_forras"):
                    t["szoveg_forras"], t["szoveg_idoallapot"] = sz["szoveg_forras"], sz.get("szoveg_idoallapot", "")
                if not t.get("datum") and t["szoveg"] and "/" in t["szam"]:
                    t["datum"] = datum_szovegbol(t["szam"], t["szoveg"])
                t = forras_allapot(t, elerhetetlen)
                if rejtve(t, rejtett):
                    if rejtett_db is not None:
                        rejtett_db.append(t["id"])
                    continue
                tetelek.append(t)
    hatalyba.jelol(tetelek)  # mikor lép hatályba, és mit helyez hatályon kívül (a szövegből)
    szovegek_anonimizalasa(tetelek)
    return tetelek


# A magánügyes dokumentumok (cím: kérelem, bérlet, tartozás …) szövegében a magánszemélyek nevét eltakarjuk; a
# jogszabályok (rendelet, hatályos szöveg, tervezet) és a szervezetlista nem ilyen.
ANONIM_TIPUSOK = {"hatarozat", "ulesanyag", "cegdok"}


def szovegek_anonimizalasa(tetelek: list[dict]) -> int:
    """A magánügyes dokumentumok szövegében „magánszemély” áll a nevek helyén; a közfeladatot ellátók neve marad (az
    archívum összes szövegéből: aki valahol szerepkörrel áll). A szövegfájlt is felülírja, hogy az adattárolóba se
    kerüljön név. Visszaadja, hány dokumentumban takart el nevet."""
    hivatalos = anonim.hivatalos_nevek(t["szoveg"] for t in tetelek)
    db = 0
    for t in tetelek:
        if t["tipus"] not in ANONIM_TIPUSOK or not t["szoveg"] or not anonim.maganugy(t["cim"]):
            continue
        uj, cserek = anonim.szoveg_anonimizalasa(t["szoveg"], hivatalos)
        if not cserek:
            # Egy korábbi futás már kitakarta és visszaírta a szövegfájlt: a jelzés akkor is járjon a dokumentumnak.
            if anonim.CSERE in t["szoveg"]:
                t["nev_eltakarva"] = True
                db += 1
            continue
        t["szoveg"] = uj
        t["nev_eltakarva"] = True
        db += 1
        txt = ADATOK / "szoveg" / f"{t['id']}.txt"
        if txt.exists():
            txt.write_text(uj if uj.endswith("\n") else uj + "\n", encoding="utf-8")
    log.info("Névkitakarás a szövegekben: %d dokumentum (%d közfeladatot ellátó neve marad)", db, len(hivatalos))
    return db


def sqlite_epit(tetelek: list[dict]) -> None:
    tmp = DB_PATH.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.executescript("""
        CREATE TABLE dokumentum (
          id TEXT PRIMARY KEY, tipus TEXT, szam TEXT, datum TEXT, cim TEXT,
          url TEXT, mellekletek TEXT, temak TEXT, forras TEXT, szoveg TEXT,
          extra TEXT  -- JSON: EXTRA_MEZOK (forrásjelzés, ülésanyagnál testület és ZIP-beli útvonal), vagy üres
        );
        CREATE VIRTUAL TABLE kereso USING fts5(
          id UNINDEXED, cim, temak, szoveg, tokenize = 'unicode61 remove_diacritics 2'
        );
    """)
    for t in tetelek:
        jelzes = {k: t[k] for k in EXTRA_MEZOK if t.get(k)}
        con.execute("INSERT INTO dokumentum VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
            t["id"], t["tipus"], t["szam"], t["datum"], t["cim"], t["url"],
            "\n".join(t["mellekletek"]), " ".join(t["temak"]), t["forras"], t["szoveg"],
            json.dumps(jelzes, ensure_ascii=False) if jelzes else ""))
        con.execute("INSERT INTO kereso VALUES (?,?,?,?)", (t["id"], t["cim"], " ".join(t["temak"]), t["szoveg"]))
    con.commit()
    con.close()
    tmp.replace(DB_PATH)  # atomikus csere: a futó API sosem lát félkész adatbázist


def api_epit(tetelek: list[dict], rejtett_db: int = 0) -> bool:
    valtozott = False
    for tipus, mappa in MAPPA.items():
        sajat = [t for t in tetelek if t["tipus"] == tipus]
        lista = [{k: v for k, v in t.items() if k != "szoveg"} | {"van_szoveg": bool(t["szoveg"])} for t in sajat]
        valtozott |= write_json(SITE_API / f"{mappa}.json", lista)
        for t in sajat:
            valtozott |= write_json(SITE_API / mappa / f"{t['id']}.json", t)
        # Ami már nincs a nyilvános adatban (elrejtettük, vagy átnevezték), annak az API-fájlja se maradjon meg.
        megvan = {f"{t['id']}.json" for t in sajat}
        for f in (SITE_API / mappa).glob("*.json") if (SITE_API / mappa).exists() else []:
            if f.name not in megvan:
                f.unlink()
                valtozott = True
    rend = [t for t in tetelek if t["tipus"] == "rendelet"]
    hat = [t for t in tetelek if t["tipus"] == "hatarozat"]
    meta = {
        "verzio": VERSION,
        "rendeletek": len(rend),
        "teljes_szoveggel": sum(1 for t in rend if t["szoveg"]),
        "hatarozatok": len(hat),
        "hatarozatok_szoveggel": sum(1 for t in hat if t["szoveg"]),
        "tervezetek": sum(1 for t in tetelek if t["tipus"] == "tervezet"),
        "hatalyos": sum(1 for t in tetelek if t["tipus"] == "hatalyos"),
        "hatalyos_szoveggel": sum(1 for t in tetelek if t["tipus"] == "hatalyos" and t["szoveg"]),
        "cegdokumentumok": sum(1 for t in tetelek if t["tipus"] == "cegdok"),
        "cegdokumentumok_szoveggel": sum(1 for t in tetelek if t["tipus"] == "cegdok" and t["szoveg"]),
        "ulesanyagok": sum(1 for t in tetelek if t["tipus"] == "ulesanyag"),
        "ulesanyagok_szoveggel": sum(1 for t in tetelek if t["tipus"] == "ulesanyag" and t["szoveg"]),
        "rejtett": rejtett_db,
        "forrasok": sorted({t["forras"] for t in tetelek}),
        "licenc": "Az adattár adatai CC BY 4.0 licenccel, a forrás megjelölésével szabadon felhasználhatók; a kód licence EUPL-1.2.",
        "licenc_adat": "CC-BY-4.0",
        "licenc_kod": "EUPL-1.2",
    }
    regi = read_json(SITE_API / "meta.json", {})
    # A frissítés ideje csak akkor változik, ha az adat is: így nem lesz üres napi commit.
    if valtozott or {k: v for k, v in regi.items() if k != "frissitve"} != meta:
        meta["frissitve"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        valtozott = True
    else:
        meta["frissitve"] = regi.get("frissitve")
    write_json(SITE_API / "meta.json", meta)
    return valtozott


def run() -> dict:
    rejtett: list[str] = []
    tetelek = osszegyujt(rejtett)
    sqlite_epit(tetelek)
    valtozott = api_epit(tetelek, len(rejtett))
    log.info("Adattár: %s dokumentum (elrejtve %s), API változott: %s", len(tetelek), len(rejtett), valtozott)
    return {"dokumentumok": len(tetelek), "rejtett": len(rejtett), "api_valtozott": valtozott}


if __name__ == "__main__":
    setup_logging()
    run()
