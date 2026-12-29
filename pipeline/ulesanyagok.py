# SPDX-License-Identifier: EUPL-1.2
"""A testületi és bizottsági ülések anyagainak archiválása a város fájlmegosztójáról.

Források (a szentendre.hu Testületi ülések és Bizottsági ülések oldalán hivatkozott nyilvános Nextcloud-megosztások):
  testuleti         – testületi ülések: meghívók és előterjesztések (2013-tól, ülésenként főleg ZIP)
  interpellaciok    – interpellációk
  jegyzokonyvek     – testületi jegyzőkönyvek (2016-tól)
  bizottsagi        – bizottsági ülések anyagai (2016-tól)
  bizottsagi_jkv    – bizottsági jegyzőkönyvek (2017-től)

Működés:
  1. Megosztásonként EGY listázó kérés (WebDAV PROPFIND, Depth: infinity): minden fájl útvonala, mérete, etagje.
     A jegyzék nyilvános: <adattár>/ulesanyagok/<gyűjtemény>.json (útvonal, méret, módosítás, link). Ami eltűnik a
     megosztásból, a jegyzékben megmarad „forrasbol_eltunt” jelzéssel; a fájl az archívumban megvan.
  2. Letöltés az archívumba (data/archiv, archiv.ment_folyamkent – nagy ZIP-nél sem kell memória): az új és a
     megváltozott (más etagű) fájlok, a legfrissebb évektől visszafelé, futásonként legfeljebb NAPI_GB gigabájt.
  3. Lemezvédelem (archiv.lemez_engedi): ha a letöltés után kevesebb maradna szabadon, mint 10 GB, vagy a lemez 85
     százaléka fölé menne, nem tölt le többet, és a forrásfigyelő riaszt (a lépés eredményében: „lemez_megallitotta”).

A fájlok szövegének kereshetővé tétele (ZIP kibontása, PDF-szöveg) külön lépés lesz; ez a modul az eredetik
megőrzéséről szól. Futtatás kézzel: python -m pipeline.ulesanyagok [--gb N] [gyűjtemény ...]
"""
import datetime
import hashlib
import os
import re
import sys
import time
from urllib.parse import quote, unquote

import requests

from . import archiv
from .common import ADATOK, UA, ellenorzes_rogzit, eltunteket_megtart, log, read_json, setup_logging, write_json

NEXTCLOUD = "https://ph.szentendre.hu/nextcloud"
GYUJTEMENYEK = {
    "testuleti": {"token": "Toft69YoTzerPoJ", "mappa": "Testületi ülések/", "nev": "Testületi ülések – meghívók, előterjesztések"},
    "interpellaciok": {"token": "Toft69YoTzerPoJ", "mappa": "Interpellációk/", "nev": "Interpellációk"},
    "jegyzokonyvek": {"token": "a4TmAYWK6tdtLKM", "mappa": "", "nev": "Testületi ülések jegyzőkönyvei"},
    "bizottsagi": {"token": "AAKKpq5BHkxSME2", "mappa": "", "nev": "Bizottsági ülések anyagai"},
    "bizottsagi_jkv": {"token": "tD3g2oJ29tAg3Ed", "mappa": "", "nev": "Bizottsági ülések jegyzőkönyvei"},
}
FORRAS_OLDAL = "https://szentendre.hu/varoshaza/onkormanyzat/kepviselo-testulet/testuleti-ulesek"
NAPI_GB = float(os.environ.get("ULESANYAG_NAPI_GB", "3"))
# Futtatható fájlt nem töltünk le. Kivétel az .exe: ez az ülésanyagoknál önkicsomagoló archívum szokott lenni, ezért
# letöltjük, de soha nem futtatjuk; a szövegkinyerő ZIP-ként bontja ki, ha az (pipeline/ulesdokumentumok.py).
KIHAGYOTT = (".msi", ".bat", ".cmd", ".com", ".scr")
SZUNET = 1.0
_PROPFIND = ('<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns"><d:prop>'
             '<d:getcontentlength/><d:getetag/><d:getlastmodified/><d:resourcetype/></d:prop></d:propfind>')


def dav_url(token: str, ut: str) -> str:
    return f"{NEXTCLOUD}/public.php/dav/files/{token}/{quote(ut)}"


def fajl_id(gyujtemeny: str, ut: str) -> str:
    return f"ules-{gyujtemeny}-{hashlib.sha1(ut.encode()).hexdigest()[:12]}"


def ev(ut: str) -> str:
    m = re.match(r"(?:[^/]*/)?(20\d\d)/", ut)
    return m.group(1) if m else ""


def feldolgoz_listat(xml: str, token: str, gyujtemeny: str) -> list[dict]:
    """A PROPFIND-válasz → fájlok (a mappák nélkül), a megosztáson belüli útvonallal."""
    ki = []
    for r in re.findall(r"<d:response>(.*?)</d:response>", xml, re.S):
        if "<d:collection" in r:
            continue
        href = unquote(re.search(r"<d:href>([^<]+)</d:href>", r).group(1))
        ut = href.split(f"/files/{token}/", 1)[-1]
        meret = re.search(r"<d:getcontentlength>(\d+)</d:getcontentlength>", r)
        etag = re.search(r"<d:getetag>&quot;([^&<]+)&quot;|<d:getetag>\"?([^<\"]+)\"?</d:getetag>", r)
        mod = re.search(r"<d:getlastmodified>([^<]+)</d:getlastmodified>", r)
        ki.append({"id": fajl_id(gyujtemeny, ut), "ut": ut, "nev": ut.rsplit("/", 1)[-1], "ev": ev(ut),
                   "meret": int(meret.group(1)) if meret else 0,
                   "etag": (etag.group(1) or etag.group(2)) if etag else "",
                   "modositva": mod.group(1) if mod else "", "url": dav_url(token, ut)})
    return sorted(ki, key=lambda f: f["id"])


def listaz(gy: dict, gyujtemeny: str) -> list[dict]:
    r = requests.request("PROPFIND", dav_url(gy["token"], gy["mappa"]), data=_PROPFIND, timeout=600,
                         headers={"User-Agent": UA, "Depth": "infinity", "Content-Type": "application/xml"})
    r.raise_for_status()
    return feldolgoz_listat(r.text, gy["token"], gyujtemeny)


def letolt(f: dict, gyujtemeny: str) -> dict:
    with requests.get(f["url"], headers={"User-Agent": UA}, stream=True, timeout=(30, 300)) as r:
        r.raise_for_status()
        kit = os.path.splitext(f["nev"])[1].lower()[:6]
        return archiv.ment_folyamkent(r.iter_content(1 << 20), azonosito=f["id"], url=f["url"],
                                      forras=f"városi fájlmegosztó ({gyujtemeny})", kit=kit)


def run(gyujtemenyek: list[str] | None = None, napi_gb: float = NAPI_GB) -> dict:
    allapot_ut = ADATOK / "ulesanyagok" / "_allapot.json"
    allapot = read_json(allapot_ut, {})  # azonosító → {etag, sha256, letoltve}
    ma = datetime.date.today().isoformat()
    keret = int(napi_gb * 1e9)
    eredmeny = {"gyujtemenyek": {}, "letoltve_db": 0, "letoltve_gb": 0.0, "hatravan_db": 0, "hatravan_gb": 0.0,
                "hibas": [], "lemez_megallitotta": False, "eltunt": [], "futtathato_kihagyva": []}
    teendo = []
    for nev in gyujtemenyek or list(GYUJTEMENYEK):
        gy = GYUJTEMENYEK[nev]
        path = ADATOK / "ulesanyagok" / f"{nev}.json"
        try:
            fajlok = listaz(gy, nev)
        except requests.RequestException as e:
            log.warning("Ülésanyagok (%s): a megosztás nem listázható (%s) – a korábbi jegyzék marad.", nev, e)
            eredmeny["gyujtemenyek"][nev] = {"hiba": str(e)}
            continue
        if not fajlok:
            log.warning("Ülésanyagok (%s): üres lista – a korábbi jegyzék marad.", nev)
            eredmeny["gyujtemenyek"][nev] = {"hiba": "üres lista"}
            continue
        lista, eltunt = eltunteket_megtart(read_json(path, []), fajlok, ma)
        eredmeny["eltunt"] += [f"{nev}: {x}" for x in eltunt]
        write_json(path, lista)
        eredmeny["gyujtemenyek"][nev] = {"fajl": len(fajlok), "gb": round(sum(f["meret"] for f in fajlok) / 1e9, 2),
                                         "eltunt": len(eltunt)}
        teendo += [(nev, f) for f in fajlok if allapot.get(f["id"], {}).get("etag") != f["etag"]
                   and not f["nev"].lower().endswith(KIHAGYOTT)]
        # A futtatható fájlt biztonsági okból szándékosan nem töltjük le; nem csendben: a futás eredménye felsorolja.
        eredmeny["futtathato_kihagyva"] += [f"{nev}: {f['ut']}" for f in fajlok if f["nev"].lower().endswith(KIHAGYOTT)]
        time.sleep(SZUNET)
    # A legfrissebb évek elöl, azon belül útvonal szerint (egy ülés anyagai együtt).
    teendo.sort(key=lambda x: (-int(x[1]["ev"] or 0), x[1]["ut"]))
    elkoltott = 0
    for nev, f in teendo:
        if elkoltott + f["meret"] > keret and elkoltott > 0:
            eredmeny["hatravan_db"] += 1
            eredmeny["hatravan_gb"] += f["meret"] / 1e9
            continue
        if not archiv.lemez_engedi(f["meret"]):
            eredmeny["lemez_megallitotta"] = True
            eredmeny["hatravan_db"] += 1
            eredmeny["hatravan_gb"] += f["meret"] / 1e9
            continue
        try:
            rek = letolt(f, nev)
        except (requests.RequestException, OSError) as e:
            log.warning("Ülésanyag nem tölthető le: %s (%s)", f["ut"], e)
            eredmeny["hibas"].append(f["ut"])
            continue
        allapot[f["id"]] = {"etag": f["etag"], "sha256": rek["sha256"], "letoltve": ma}
        elkoltott += rek["meret"]
        eredmeny["letoltve_db"] += 1
        write_json(allapot_ut, allapot)  # menet közben is: egy megszakadt futás munkája ne vesszen el
        time.sleep(SZUNET)
    write_json(allapot_ut, allapot)
    eredmeny["letoltve_gb"] = round(elkoltott / 1e9, 2)
    eredmeny["hatravan_gb"] = round(eredmeny["hatravan_gb"], 2)
    eredmeny["hibas"] = eredmeny["hibas"][:50]
    eredmeny["eltunt_db"], eredmeny["eltunt"] = len(eredmeny["eltunt"]), eredmeny["eltunt"][:50]
    ellenorzes_rogzit("ulesanyagok", {"forras": FORRAS_OLDAL, "archivalva": len(allapot),
                                      "hatravan": eredmeny["hatravan_db"]})
    if eredmeny["lemez_megallitotta"]:
        log.warning("Ülésanyagok: a lemezvédelem megállította a letöltést (hátravan %s GB).", eredmeny["hatravan_gb"])
    log.info("Ülésanyagok: letöltve %s fájl (%s GB), hátravan %s fájl (%s GB), hibás %s", eredmeny["letoltve_db"],
             eredmeny["letoltve_gb"], eredmeny["hatravan_db"], eredmeny["hatravan_gb"], len(eredmeny["hibas"]))
    return eredmeny


if __name__ == "__main__":
    setup_logging()
    args = sys.argv[1:]
    gb = NAPI_GB
    if "--gb" in args:
        i = args.index("--gb")
        gb = float(args[i + 1])
        del args[i:i + 2]
    print(run(args or None, gb))
