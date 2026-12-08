# SPDX-License-Identifier: EUPL-1.2
"""Figyeli, megjelent-e új szentendrei hulladéknaptár a szolgáltató oldalán.

A naptár adatait (pipeline/forrasok/hulladeknaptar-szentendre-<év>.json) évente egyszer, emberi ellenőrzéssel
nyerjük ki a PDF-ből. Ez a lépés csak jelez: ha a szolgáltató oldalán olyan naptárlink van, amelyet még nem
dolgoztunk fel, a napi futás naplójába kerül, és a következő munkamenetben frissíteni kell az adatfájlt.
"""
import re
from urllib.parse import unquote, urljoin

from .common import ellenorzes_rogzit, http_get, log, read_json
from api.hulladek import FORRAS_MAPPA

OLDAL = "https://mohubudapest.hu/szentendre"


def _ev(url: str) -> int:
    evek = [int(e) for e in re.findall(r"20[2-9]\d", url)]
    return max(evek) if evek else 0


def run() -> dict:
    ismert = {unquote(read_json(f, {}).get("forras", "")) for f in FORRAS_MAPPA.glob("hulladeknaptar-szentendre-*.json")}
    legujabb = max((_ev(u) for u in ismert), default=0)
    html = http_get(OLDAL, timeout=30).text
    linkek = {unquote(urljoin(OLDAL, h)) for h in re.findall(r'href="([^"]+\.pdf)"', html)}
    naptarak = sorted(u for u in linkek if re.search(r"napt[aá]r", u, re.I))
    ujak = [u for u in naptarak if u not in ismert and _ev(u) >= legujabb]
    if ujak:
        log.warning("Hulladéknaptár: új vagy módosított naptár a szolgáltató oldalán, frissíteni kell az adatfájlt: %s", ujak)
    ellenorzes_rogzit("hulladeknaptar", {"forras": OLDAL, "naptarak": len(naptarak), "uj": len(ujak)})
    return {"naptarak": len(naptarak), "uj": ujak}
