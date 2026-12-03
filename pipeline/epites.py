# SPDX-License-Identifier: EUPL-1.2
"""3. lépés: adattár (SQLite + teljes szöveges keresés) és statikus API építése.

Kimenet:
  data/adattar.sqlite            – a kereső és a chat ebből dolgozik
  <adattár>/api/v1/meta.json          – verzió, frissítés ideje, darabszámok
  <adattár>/api/v1/rendeletek.json    – minden rendelet metaadata
  <adattár>/api/v1/rendeletek/<id>.json – egy rendelet, teljes szöveggel
"""
import datetime
import sqlite3

from .common import ADATOK, DB_PATH, SITE_API, VERSION, log, read_json, setup_logging, write_json


def osszegyujt() -> list[dict]:
    tetelek = []
    for path in sorted((ADATOK / "rendeletek").glob("*.json")):
        for t in read_json(path, []):
            txt = ADATOK / "szoveg" / f"{t['id']}.txt"
            t = dict(t, szoveg=txt.read_text(encoding="utf-8") if txt.exists() else "")
            tetelek.append(t)
    return tetelek


def sqlite_epit(tetelek: list[dict]) -> None:
    tmp = DB_PATH.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.executescript("""
        CREATE TABLE dokumentum (
          id TEXT PRIMARY KEY, tipus TEXT, szam TEXT, datum TEXT, cim TEXT,
          url TEXT, mellekletek TEXT, temak TEXT, forras TEXT, szoveg TEXT
        );
        CREATE VIRTUAL TABLE kereso USING fts5(
          id UNINDEXED, cim, temak, szoveg, tokenize = 'unicode61 remove_diacritics 2'
        );
    """)
    for t in tetelek:
        con.execute("INSERT INTO dokumentum VALUES (?,?,?,?,?,?,?,?,?,?)", (
            t["id"], t["tipus"], t["szam"], t["datum"], t["cim"], t["url"],
            "\n".join(t["mellekletek"]), " ".join(t["temak"]), t["forras"], t["szoveg"]))
        con.execute("INSERT INTO kereso VALUES (?,?,?,?)", (t["id"], t["cim"], " ".join(t["temak"]), t["szoveg"]))
    con.commit()
    con.close()
    tmp.replace(DB_PATH)  # atomikus csere: a futó API sosem lát félkész adatbázist


def api_epit(tetelek: list[dict]) -> bool:
    valtozott = False
    lista = [{k: v for k, v in t.items() if k != "szoveg"} | {"van_szoveg": bool(t["szoveg"])} for t in tetelek]
    valtozott |= write_json(SITE_API / "rendeletek.json", lista)
    for t in tetelek:
        valtozott |= write_json(SITE_API / "rendeletek" / f"{t['id']}.json", t)
    meta = {
        "verzio": VERSION,
        "rendeletek": len(tetelek),
        "teljes_szoveggel": sum(1 for t in tetelek if t["szoveg"]),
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
    tetelek = osszegyujt()
    sqlite_epit(tetelek)
    valtozott = api_epit(tetelek)
    log.info("Adattár: %s dokumentum, API változott: %s", len(tetelek), valtozott)
    return {"dokumentumok": len(tetelek), "api_valtozott": valtozott}


if __name__ == "__main__":
    setup_logging()
    run()
