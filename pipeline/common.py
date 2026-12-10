# SPDX-License-Identifier: EUPL-1.2
"""Közös beállítások és segédfüggvények a napi feldolgozáshoz."""
import json
import logging
import os
import pathlib
import time

import requests

ROOT = pathlib.Path(__file__).resolve().parents[1]
# Belső munkaadat (nem nyilvános, nem kerül gitbe): letöltési gyorsítótár, SQLite, adatigénylések állapota.
DATA = ROOT / "data"
CACHE = DATA / "cache"  # régi gyorsítótár; a fájlok átkerülnek a data/archiv/ alá (archiv.py)
DB_PATH = DATA / "adattar.sqlite"
# A nyilvános adattár: a szentendrei-adatok tároló klónja. Csak a szerver ír bele.
# A szerveren: SZENTENDREI_ADATOK=/srv/szentendrei/adatok (/etc/szentendrei/env); helyben alapból ./adatok.
ADATOK = pathlib.Path(os.environ.get("SZENTENDREI_ADATOK") or ROOT / "adatok")
SZERVER_BEALLITAS = "/etc/szentendrei/env"
# os.path.exists: ha a fájl nem látszik (a napi futás elzárva fut, InaccessiblePaths), hamisat ad, nem hibát.
if not os.environ.get("SZENTENDREI_ADATOK") and os.path.exists(SZERVER_BEALLITAS):
    # A szerveren beállítás nélkül egy üres ./adatok mappából épülne újra az éles kereső adatbázisa (2026-12-09).
    raise SystemExit("Hiányzik a SZENTENDREI_ADATOK beállítás. A szerveren így futtassa: "
                     "sudo -u szentendrei SZENTENDREI_ADATOK=/srv/szentendrei/adatok .venv/bin/python -m …")
SITE_API = ADATOK / "api" / "v1"
VERSION = (ROOT / "VERSION").read_text().strip()

UA = f"szentendrei.hu-adattar/{VERSION} (+https://szentendrei.hu; nyilt adat projekt)"

log = logging.getLogger("szentendrei")


def setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def http_get(url: str, *, timeout: int = 60, retries: int = 3):
    """Udvarias letöltés: saját User-Agent, újrapróbálás, szünet a kérések között."""
    last = None
    for i in range(retries):
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=timeout)
            r.raise_for_status()
            time.sleep(1)  # ne terheljük a város szerverét
            return r
        except requests.RequestException as e:
            last = e
            log.warning("Letöltési hiba (%s/%s) %s: %s", i + 1, retries, url, e)
            time.sleep(5 * (i + 1))
    raise last


def write_json(path: pathlib.Path, obj, tomor: bool = False) -> bool:
    """JSON kiírása; True, ha a tartalom változott (így a git csak valódi változást lát).
    tomor: szóközök és behúzás nélkül (nagy térképadathoz: a behúzás a méretet háromszorosára növeli)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    new = (json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True) if tomor
           else json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True)) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == new:
        return False
    path.write_text(new, encoding="utf-8")
    return True


def read_json(path: pathlib.Path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def ellenorzes_rogzit(forras: str, adat: dict | None = None) -> None:
    """Rögzíti, hogy egy forrást ma megnéztünk (<adattár>/api/v1/ellenorzes.json, „forrasok” alatt).

    Külön fájl, hogy a napi ellenőrzés ne számítson adatváltozásnak (a meta.json „frissitve” mezője). A felső szintű
    „<forrás>”: dátum kulcs a korábbi változattal való összhang miatt marad (a weboldal a határozatoknál ezt olvassa)."""
    import datetime as _dt
    from zoneinfo import ZoneInfo

    ma = _dt.datetime.now(ZoneInfo("Europe/Budapest")).date().isoformat()
    path = SITE_API / "ellenorzes.json"
    e = read_json(path, {})
    e.setdefault("forrasok", {})[forras] = {"ellenorizve": ma, **(adat or {})}
    e[forras] = ma
    write_json(path, e)



def eltunteket_megtart(regi: list[dict], uj: list[dict], ma: str) -> tuple[list[dict], list[str]]:
    """A forrás listájából eltűnt tételek nálunk megmaradnak, „forrasbol_eltunt”: <első nap, amikor hiányzott> jelzéssel.

    A város törölhet vagy átszervezhet egy oldalt; a már begyűjtött dokumentum ettől még közérdekű, és a szövege
    a saját archívumunkban megvan. Ha a tétel visszakerül a forrásba, a jelzés lekerül.
    Visszaad: (az összefésült lista azonosító szerint rendezve, a most eltűnt tételek száma/azonosítója)."""
    friss = {t["id"]: {k: v for k, v in t.items() if k != "forrasbol_eltunt"} for t in uj}
    most_eltunt = []
    for t in regi:
        if t["id"] in friss:
            continue
        if not t.get("forrasbol_eltunt"):
            t = dict(t, forrasbol_eltunt=ma)
            most_eltunt.append(t.get("szam") or t["id"])
        friss[t["id"]] = t
    return sorted(friss.values(), key=lambda t: t["id"]), most_eltunt
