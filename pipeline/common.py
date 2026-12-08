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


def write_json(path: pathlib.Path, obj) -> bool:
    """JSON kiírása; True, ha a tartalom változott (így a git csak valódi változást lát)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    new = json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == new:
        return False
    path.write_text(new, encoding="utf-8")
    return True


def read_json(path: pathlib.Path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default
