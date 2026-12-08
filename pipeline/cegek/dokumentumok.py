# SPDX-License-Identifier: EUPL-1.2
"""A városi cégek közzétételi listáinak dokumentumai: lista, letöltés az archívumba, szövegkinyerés.

Bemenet: pipeline/forrasok/cegek/<cég>.json (honlap, az oldalak ↔ Infotv.-pontok összerendelése).
Kimenet:
  <adattár>/cegdokumentumok/<cég>.json   – a dokumentumok listája (az epites.py ebből építi az adattárat és az API-t)
  <adattár>/cegdokumentumok/_allapot.json – URL → lenyomat, letöltés ideje, szöveghossz
  <adattár>/szoveg/<id>.txt               – a kinyert szöveg
  data/archiv/                            – az eredeti fájlok (archiv.py)

Kímélő: egy futás legfeljebb LETOLTES_KORLAT új fájlt tölt le; az első teljes letöltés így több éjszakára oszlik.
Egy egyszer letöltött fájlt nem töltünk le újra (a közzétett dokumentum ritkán változik; ha a cég kicseréli, új
URL-en szokta közzétenni). Futtatás kézzel: python -m pipeline.cegek.dokumentumok [vsz] [--korlat N]
"""
import datetime
import hashlib
import re
import sys
import time
from pathlib import Path

from .. import archiv
from ..common import ADATOK, ellenorzes_rogzit, eltunteket_megtart, http_get, log, read_json, setup_logging, write_json
from ..szovegek import kinyer
from . import wordpress

LEIROK = Path(__file__).resolve().parents[1] / "forrasok" / "cegek"
KIMENET = ADATOK / "cegdokumentumok"
LETOLTES_KORLAT = 60
_EV = re.compile(r"(?<!\d)(20[0-4]\d|199\d)(?!\d)")


def leiro(azonosito: str) -> dict:
    return read_json(LEIROK / f"{azonosito}.json")


def osszes_leiro() -> list[str]:
    return sorted(p.stem for p in LEIROK.glob("*.json"))


def kategoria(oldal_id: int, szulok: dict[int, int], kategoriak: dict) -> dict | None:
    """Az oldal kategóriája: a saját, vagy a legközelebbi olyan szülőé, amelynek van kategóriája."""
    latott = set()
    while oldal_id and oldal_id not in latott:
        latott.add(oldal_id)
        if str(oldal_id) in kategoriak:
            return kategoriak[str(oldal_id)]
        oldal_id = szulok.get(oldal_id, 0)
    return None


def ev_kitalal(cim: str, url: str) -> str:
    """A dokumentum éve: elsőként a linkszövegből, aztán a fájlnévből (a feltöltés útvonalát kihagyva)."""
    for forras in (cim, url.rsplit("/", 1)[-1]):
        talalat = _EV.findall(forras or "")
        if talalat:
            return talalat[-1]
    return ""


def dok_id(ceg: str, url: str) -> str:
    return f"{ceg}-{hashlib.sha1(url.encode()).hexdigest()[:10]}"


def lista(ceg: dict, oldal_lista: list[dict]) -> tuple[list[dict], list[str]]:
    """Az oldalak → dokumentumlista. Visszaad: (dokumentumok, besorolatlan oldalak címe)."""
    kategoriak = ceg["kategoriak"]
    szulok = {o["id"]: o.get("parent", 0) for o in oldal_lista}
    kihagy = [k.lower() for k in ceg.get("kihagyott_fajlnevek", [])]
    dokok, besorolatlan, latott = [], [], set()
    for o in sorted(oldal_lista, key=lambda x: x["id"]):
        kat = kategoria(o["id"], szulok, kategoriak)
        linkek = wordpress.fajl_linkek(o.get("content", {}).get("rendered", ""), ceg["honlap"])
        if kat is None:
            if linkek and "/kozerdeku-adatok" in o.get("link", ""):
                besorolatlan.append(wordpress.szoveg(o["title"]["rendered"]))
            continue
        if kat.get("kihagy"):
            continue
        for url, cim in linkek:
            fajlnev = url.rsplit("/", 1)[-1].lower()
            if url in latott or any(k in fajlnev for k in kihagy):
                continue
            latott.add(url)
            ev = ev_kitalal(cim, url)
            oldal_cim = wordpress.szoveg(o["title"]["rendered"])
            if not cim or len(cim) < 8 or cim.isdigit():
                teljes_cim = f"{oldal_cim} – {cim}" if cim else oldal_cim  # pl. „2016” → „5 millió … – 2016”
            elif oldal_cim.lower() in cim.lower():
                teljes_cim = cim
            else:
                teljes_cim = f"{cim} ({oldal_cim})"
            dokok.append({
                "id": dok_id(ceg["azonosito"], url), "tipus": "cegdok", "ceg": ceg["azonosito"], "ceg_nev": ceg["nev"],
                "szam": ev, "ev": ev, "datum": "",
                "cim": f"{ceg['rovid']}: {teljes_cim}",
                "url": url, "mellekletek": [], "temak": [ceg["rovid"], kat["cimke"]],
                "pont": kat["pont"], "kategoria": kat["nev"],
                "oldal": o.get("link", ""), "oldal_modositva": (o.get("modified") or "")[:10],
                "forras": urlparse_host(ceg["honlap"]),
            })
    return dokok, besorolatlan


def urlparse_host(honlap: str) -> str:
    return honlap.split("//", 1)[-1].rstrip("/").removeprefix("www.")


def letolt(dokok: list[dict], allapot: dict, korlat: int) -> dict:
    """Az új fájlok letöltése az archívumba és a szöveg kinyerése; legfeljebb `korlat` darab."""
    eredmeny = {"letoltve": 0, "hibas": [], "kep_vagy_mas": 0, "hatravan": 0}
    (ADATOK / "szoveg").mkdir(parents=True, exist_ok=True)
    for d in dokok:
        if d["url"] in allapot:
            continue
        if eredmeny["letoltve"] >= korlat:
            eredmeny["hatravan"] += 1
            continue
        try:
            tartalom = http_get(d["url"], timeout=120).content
        except Exception as e:  # noqa: BLE001
            log.warning("Cégdokumentum nem tölthető le: %s (%s)", d["url"], e)
            eredmeny["hibas"].append(d["url"])
            continue
        time.sleep(wordpress.SZUNET)
        rek = archiv.ment(tartalom, azonosito=d["id"], url=d["url"], forras=d["forras"])
        szoveg = kinyer(tartalom) if tartalom.startswith(b"%PDF") else None
        if szoveg:
            (ADATOK / "szoveg" / f"{d['id']}.txt").write_text(szoveg + "\n", encoding="utf-8")
        else:
            eredmeny["kep_vagy_mas"] += 1  # kép, Word/Excel vagy szkennelt PDF: szövegfelismerés később
        allapot[d["url"]] = {"id": d["id"], "sha256": rek["sha256"], "meret": rek["meret"],
                             "letoltve": datetime.date.today().isoformat(), "karakter": len(szoveg or "")}
        eredmeny["letoltve"] += 1
    return eredmeny


def run(cegek: list[str] | None = None, korlat: int = LETOLTES_KORLAT) -> dict:
    allapot_ut = KIMENET / "_allapot.json"
    allapot = read_json(allapot_ut, {})
    osszesen = {}
    for azon in cegek or osszes_leiro():
        ceg = leiro(azon)
        dokok, besorolatlan = lista(ceg, wordpress.oldalak(ceg["honlap"]))
        if besorolatlan:
            log.warning("%s: besorolatlan közérdekű oldal(ak): %s", ceg["rovid"], "; ".join(besorolatlan))
        eredm = letolt(dokok, allapot, korlat)
        write_json(allapot_ut, allapot)  # cégenként mentjük: egy későbbi hiba ne vesszen el a munka
        for d in dokok:
            d["van_szoveg"] = bool(allapot.get(d["url"], {}).get("karakter"))
        dokok, eltunt = eltunteket_megtart(read_json(KIMENET / f"{azon}.json", []), dokok, datetime.date.today().isoformat())
        if eltunt:
            log.warning("%s: %s dokumentum eltűnt a honlapról (nálunk megmarad).", ceg["rovid"], len(eltunt))
        write_json(KIMENET / f"{azon}.json", dokok)
        osszesen[azon] = {"dokumentum": len(dokok), "besorolatlan": besorolatlan, "eltunt": len(eltunt), **eredm}
        log.info("%s: %s dokumentum, letöltve most %s, hátravan %s", ceg["rovid"], len(dokok), eredm["letoltve"],
                 eredm["hatravan"])
        ellenorzes_rogzit(f"ceg-{azon}", {"forras": ceg["honlap"], "osszes": len(dokok), "besorolatlan": len(besorolatlan)})
    return osszesen


if __name__ == "__main__":
    setup_logging()
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    k = LETOLTES_KORLAT
    if "--korlat" in sys.argv:
        k = int(sys.argv[sys.argv.index("--korlat") + 1])
        args = [a for a in args if a != str(k)]
    print(run(args or None, k))
