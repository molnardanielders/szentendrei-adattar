# SPDX-License-Identifier: EUPL-1.2
"""2. lépés: a rendeletek és határozatok dokumentumainak letöltése és a szöveg kinyerése.

A Nextcloud nyilvános megosztási linkjéből a /download végződéssel tölthető le a fájl.
Kimenet: <adattár>/szoveg/<id>.txt (gitben verziózva). Az eredeti fájl a saját archívumba kerül (data/archiv/,
nem kerül gitbe, de mentjük; lásd archiv.py): egy kicserélt dokumentum minden változata megmarad.
"""
import hashlib
import io
import sys

from pypdf import PdfReader

from . import archiv
from .common import ADATOK, CACHE, http_get, log, read_json, setup_logging, write_json

ALLAPOT = ADATOK / "szoveg" / "_allapot.json"  # azonosító -> a letöltött fájl SHA-256 lenyomata


def kinyer(tartalom: bytes) -> str | None:
    if not tartalom.startswith(b"%PDF"):
        return None
    reader = PdfReader(io.BytesIO(tartalom))
    oldalak = [(p.extract_text() or "").strip() for p in reader.pages]
    if not any(oldalak):
        return ""
    # Az oldalakat lapdobás (\f) választja el, így később megmondható, melyik oldalon van egy részlet.
    # Az üres oldalak is megmaradnak, hogy a számozás egyezzen a PDF-fel.
    return "\f".join(oldalak)


def run(force: bool = False, oldalak: bool = False) -> dict:
    """force: mindent újratölt; oldalak: a régi (oldalhatár nélküli) szövegeket újra kinyeri, lehetőleg az archívumból."""
    (ADATOK / "szoveg").mkdir(parents=True, exist_ok=True)
    allapot = read_json(ALLAPOT, {})
    eredmeny = {"frissitett": [], "hibas": [], "szkennelt": [], "uj_valtozat": []}
    listak = [p for mappa in ("rendeletek", "hatarozatok", "tervezetek", "hatalyos") for p in sorted((ADATOK / mappa).glob("*.json"))]
    urlek = {t["id"]: t.get("url", "") for path in listak if not path.name.startswith("_") for t in read_json(path, [])}
    eredmeny["athozva"] = archiv.athoz_gyorsitotarbol(CACHE, urlek)  # egyszeri átállás a régi data/cache/-ből
    for path in listak:
        if path.name.startswith("_"):
            continue
        for t in read_json(path, []):
            if "nextcloud" not in t.get("url", ""):
                continue  # nincs link, vagy nem a városi fájlmegosztó (pl. Jogszabálytár: hatalyos.py tölti le)
            txt = ADATOK / "szoveg" / f"{t['id']}.txt"
            if txt.exists() and not force and not oldalak:
                continue  # a kihirdetett rendelet/határozat szövege nem változik; --force újratölti
            if oldalak and txt.exists() and "\f" in txt.read_text(encoding="utf-8"):
                continue  # már oldalhatárokkal készült
            meglevo = archiv.legutobbi(t["id"]) if oldalak else None
            if meglevo is not None:
                tartalom = meglevo  # --oldalak: újrafeldolgozás az archivált fájlból, letöltés nélkül
            else:
                try:
                    tartalom = http_get(t["url"].split("?")[0].rstrip("/") + "/download", timeout=120).content
                except Exception as e:  # noqa: BLE001
                    log.warning("Nem tölthető le: %s (%s)", t["szam"], e)
                    eredmeny["hibas"].append(t["szam"])
                    continue
            lenyomat = hashlib.sha256(tartalom).hexdigest()
            if archiv.ment(tartalom, azonosito=t["id"], url=t["url"], forras="városi fájlmegosztó")["uj_valtozat"] \
                    and t["id"] in allapot and allapot[t["id"]].get("sha256") != lenyomat:
                eredmeny["uj_valtozat"].append(t["szam"])  # a forrás kicserélte a fájlt: a régi is megmarad
            szoveg = kinyer(tartalom)
            if szoveg is None:
                log.warning("Nem PDF (vagy mappa-megosztás): %s", t["szam"])
                eredmeny["hibas"].append(t["szam"])
                continue
            if len(szoveg) < 200:
                # Szkennelt PDF: OCR kell hozzá (következő verzió).
                eredmeny["szkennelt"].append(t["szam"])
            txt.write_text(szoveg + "\n", encoding="utf-8")
            allapot[t["id"]] = {"sha256": lenyomat, "karakter": len(szoveg)}
            eredmeny["frissitett"].append(t["szam"])
    write_json(ALLAPOT, allapot)
    log.info("Szövegek: frissítve %s, hibás %s, szkennelt %s",
             len(eredmeny["frissitett"]), eredmeny["hibas"], eredmeny["szkennelt"])
    return eredmeny


if __name__ == "__main__":
    setup_logging()
    run(force="--force" in sys.argv, oldalak="--oldalak" in sys.argv)
