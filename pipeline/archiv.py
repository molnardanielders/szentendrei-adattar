# SPDX-License-Identifier: EUPL-1.2
"""Saját archívum a letöltött eredeti fájlokról (PDF, HTML), hogy akkor is megmaradjanak, ha a forrás törli vagy
kicseréli őket.

Elv: a fájl neve a tartalom SHA-256 lenyomata, és semmi nem íródik felül. Ha egy dokumentumot a forrás kicserél,
a régi és az új változat is megmarad. Az index (index.jsonl) soronként rögzíti, melyik dokumentumazonosítóhoz
melyik változat tartozik, honnan és mikor töltöttük le; csak hozzáírunk, nem módosítunk.

Hely: data/archiv/ (nem kerül gitbe, de benne van a napi titkosított mentésben: deploy/mentes.sh).
A nyilvános adattárba csak a kinyert szöveg és a forrás hivatkozása kerül.
"""
import datetime
import hashlib
import json
import os
from pathlib import Path

from .common import DATA, log

ARCHIV = DATA / "archiv"
_KITERJESZTES = [(b"%PDF", ".pdf"), (b"PK\x03\x04", ".zip"), (b"\xd0\xcf\x11\xe0", ".doc"), (b"\xff\xd8\xff", ".jpg"),
                 (b"\x89PNG", ".png"),
                (b"AC10", ".dwg"), (b"AC1.", ".dwg"), (b"AC2.", ".dwg")]
_index: dict = {"utvonal": None, "parok": None, "sorok": None}


def _index_utvonal() -> Path:
    return ARCHIV / "index.jsonl"


def kiterjesztes(tartalom: bytes) -> str:
    for kezdet, kit in _KITERJESZTES:
        if tartalom.startswith(kezdet):
            return kit
    eleje = tartalom[:512].lstrip().lower()
    if eleje.startswith((b"<!doctype html", b"<html")) or b"<html" in eleje:
        return ".html"
    return ".bin"


def _betolt() -> list[dict]:
    """Az index beolvasása (egyszer futásonként; ha az ARCHIV helye változik, pl. tesztben, újraolvassa)."""
    ut = _index_utvonal()
    if _index["utvonal"] != ut:
        sorok = []
        if ut.exists():
            for sor in ut.read_text(encoding="utf-8").splitlines():
                if sor.strip():
                    sorok.append(json.loads(sor))
        _index.update(utvonal=ut, sorok=sorok, parok={(s["azonosito"], s["sha256"]) for s in sorok})
    return _index["sorok"]


def fajl(sha256: str) -> Path | None:
    """Az archivált fájl útvonala a lenyomat alapján (bármilyen kiterjesztéssel), vagy None."""
    mappa = ARCHIV / sha256[:2]
    talalat = sorted(mappa.glob(f"{sha256}.*")) if mappa.exists() else []
    return talalat[0] if talalat else None


def ment(tartalom: bytes, *, azonosito: str, url: str = "", letoltve: str | None = None, forras: str = "") -> dict:
    """Elmenti a fájlt (ha még nincs meg), és rögzíti az indexben (ha ez a változat új ennél az azonosítónál).

    Visszaad: az index-rekord, kiegészítve azzal, hogy új változat volt-e (`uj_valtozat`)."""
    sorok = _betolt()
    sha = hashlib.sha256(tartalom).hexdigest()
    cel = fajl(sha)
    if cel is None:
        cel = ARCHIV / sha[:2] / f"{sha}{kiterjesztes(tartalom)}"
        cel.parent.mkdir(parents=True, exist_ok=True)
        ideiglenes = cel.with_suffix(cel.suffix + ".tmp")
        ideiglenes.write_bytes(tartalom)
        os.replace(ideiglenes, cel)  # atomi: félbeszakadt írás után sem marad csonka fájl a végleges néven
    rekord = {"azonosito": azonosito, "sha256": sha, "fajl": str(cel.relative_to(ARCHIV)), "meret": len(tartalom),
              "url": url, "letoltve": letoltve or datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
              "forras": forras}
    uj = (azonosito, sha) not in _index["parok"]
    if uj:
        regi = [s for s in sorok if s["azonosito"] == azonosito]
        if regi:
            log.info("Archívum: új változat – %s (%s. változat)", azonosito, len(regi) + 1)
        with _index_utvonal().open("a", encoding="utf-8") as f:
            f.write(json.dumps(rekord, ensure_ascii=False) + "\n")
        sorok.append(rekord)
        _index["parok"].add((azonosito, sha))
    return {**rekord, "uj_valtozat": uj}


MIN_SZABAD_GB = 10
MAX_FOGLALT = 85  # %


def lemez_engedi(meret: int = 0) -> bool:
    """Elfér-e még `meret` bájt úgy, hogy legalább MIN_SZABAD_GB szabad maradjon, és a lemez MAX_FOGLALT % alatt."""
    import shutil

    hely = ARCHIV if ARCHIV.exists() else ARCHIV.parent
    d = shutil.disk_usage(hely)
    return d.free - meret >= MIN_SZABAD_GB * 1e9 and 100 * (d.used + meret) / d.total <= MAX_FOGLALT


def ment_folyamkent(darabok, *, azonosito: str, url: str = "", forras: str = "", kit: str = "") -> dict:
    """Nagy fájl mentése memória nélkül: a darabok (bytes) egy ideiglenes fájlba mennek, közben lenyomatot számolunk.

    Ugyanaz az eredmény, mint a ment()-nél: tartalom-lenyomat a név, nincs felülírás, index-sor csak új változatnál.
    kit: a kiterjesztés (pl. ".zip"); ha üres, a fájl eleje alapján."""
    sorok = _betolt()
    ARCHIV.mkdir(parents=True, exist_ok=True)
    ideiglenes = ARCHIV / f".letoltes-{os.getpid()}.tmp"
    h, meret, eleje = hashlib.sha256(), 0, b""
    try:
        with ideiglenes.open("wb") as f:
            for d in darabok:
                if not d:
                    continue
                if len(eleje) < 512:
                    eleje += d[: 512 - len(eleje)]
                h.update(d)
                f.write(d)
                meret += len(d)
        sha = h.hexdigest()
        cel = fajl(sha)
        if cel is None:
            cel = ARCHIV / sha[:2] / f"{sha}{kit or kiterjesztes(eleje)}"
            cel.parent.mkdir(parents=True, exist_ok=True)
            os.replace(ideiglenes, cel)
    finally:
        ideiglenes.unlink(missing_ok=True)
    rekord = {"azonosito": azonosito, "sha256": sha, "fajl": str(cel.relative_to(ARCHIV)), "meret": meret, "url": url,
              "letoltve": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "forras": forras}
    uj = (azonosito, sha) not in _index["parok"]
    if uj:
        with _index_utvonal().open("a", encoding="utf-8") as f:
            f.write(json.dumps(rekord, ensure_ascii=False) + "\n")
        sorok.append(rekord)
        _index["parok"].add((azonosito, sha))
    return {**rekord, "uj_valtozat": uj}


def valtozatok(azonosito: str) -> list[dict]:
    """Egy dokumentum archivált változatai, a legrégebbitől a legújabbig."""
    return [s for s in _betolt() if s["azonosito"] == azonosito]


def legutobbi(azonosito: str) -> bytes | None:
    """A dokumentum legutóbb archivált változatának tartalma (letöltés nélküli újrafeldolgozáshoz)."""
    for s in reversed(valtozatok(azonosito)):
        f = fajl(s["sha256"])
        if f:
            return f.read_bytes()
    return None


def athoz_gyorsitotarbol(gyorsitotar: Path, urlek: dict[str, str]) -> int:
    """Egyszeri átállás: a régi data/cache/<azonosító>.bin fájlok átkerülnek az archívumba (a cache-t nem törli).

    A letöltés idejének a fájl módosítási ideje számít. Ismételt futtatáskor nem duplikál."""
    jelzo = ARCHIV / ".gyorsitotar_athozva"
    if jelzo.exists() or not gyorsitotar.exists():
        return 0
    db = 0
    for f in sorted(gyorsitotar.glob("*.bin")):
        ido = datetime.datetime.fromtimestamp(f.stat().st_mtime, datetime.timezone.utc).isoformat(timespec="seconds")
        if ment(f.read_bytes(), azonosito=f.stem, url=urlek.get(f.stem, ""), letoltve=ido, forras="gyorsítótár")["uj_valtozat"]:
            db += 1
    ARCHIV.mkdir(parents=True, exist_ok=True)
    jelzo.write_text(datetime.date.today().isoformat() + "\n", encoding="utf-8")
    log.info("Archívum: a régi gyorsítótárból átkerült %s fájl", db)
    return db
