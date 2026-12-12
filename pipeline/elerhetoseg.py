# SPDX-License-Identifier: EUPL-1.2
"""Elérhetőség-figyelő: megvannak-e még a forrásnál azok a fájlok, amelyeket archiváltunk.

A város honlapja és fájlmegosztója változik (a 2026-os megújításkor pl. a régi feltöltések az archiv.szentendre.hu-ra
költöztek). Ez a lépés az archívum minden városi forrás-URL-jét időnként megnézi, és naplózza, ha egy fájl eltűnik,
áthelyeződik vagy visszakerül. A napló bizonyíték: a mi példányunk lenyomata és letöltési dátuma mellett rögzíti, mikor
volt utoljára elérhető és mikor tűnt el.

Kímélet (a város szerverét terheljük): csak fejlécet kérünk (HEAD; ha a szerver nem engedi, egybájtos GET), kérésenként
legalább 5 másodperc szünettel, futásonként legfeljebb ELLENORZES_FUTASONKENT URL-t, a legrégebben nézettekkel kezdve;
ha a szerver bontja a kapcsolatot vagy lassításra kér (429, 503), az aznapi ellenőrzés leáll, és ezt nem eltűnésnek
vesszük. Csak a szentendre.hu tartomány URL-jeit nézzük.

A napló belső (data/elerhetoseg/, nem a nyilvános tárolóban): nyilvános „Eltűnt dokumentumok” oldal csak jogi átnézés után.
  data/elerhetoseg/allapot.json   – URL-enként: utoljára elérhető, utoljára nézve, állapot, új hely, a mi példányunk
  data/elerhetoseg/naplo.jsonl    – események, hozzáfűzve: eltűnt, áthelyezve, visszakerült
Futtatás kézzel: python -m pipeline.elerhetoseg [--lista]
"""
import datetime
import json
import os
import sys
import time
from urllib.parse import urlsplit, urlunsplit

import requests

from . import archiv
from .common import DATA, UA, log, read_json, setup_logging, write_json

MAPPA = DATA / "elerhetoseg"
ALLAPOT = MAPPA / "allapot.json"
NAPLO = MAPPA / "naplo.jsonl"
ELLENORZES_FUTASONKENT = int(os.environ.get("SZENTENDREI_ELERHETOSEG_DB", "300"))
SZUNET = float(os.environ.get("SZENTENDREI_ELERHETOSEG_SZUNET", "5"))  # másodperc két kérés között
UJRA_HIANYZO = 7  # nap: a hiányzót ennyi naponta nézzük újra (visszakerült-e)
TOMEGES_DB, TOMEGES_ARANY = 20, 0.05  # ennyi eltűnés egy futásban már rendkívüli riasztás
ARCHIV_GAZDA = "archiv.szentendre.hu"
LASSITAS = {429, 503}


def figyelt(url: str) -> bool:
    """A város tartománya (szentendre.hu és aldomainjei)."""
    gazda = (urlsplit(url).hostname or "").lower()
    return url.startswith(("http://", "https://")) and (gazda == "szentendre.hu" or gazda.endswith(".szentendre.hu"))


def archiv_hely(url: str) -> str | None:
    """A megújult honlap régi feltöltéseinek új helye: szentendre.hu/wp-content/uploads/… → archiv.szentendre.hu/…"""
    r = urlsplit(url)
    if (r.hostname or "").lower() in ("szentendre.hu", "www.szentendre.hu") and r.path.startswith("/wp-content/uploads/"):
        return urlunsplit((r.scheme, ARCHIV_GAZDA, r.path, r.query, ""))
    return None


class Lassitas(Exception):
    """A szerver bontotta a kapcsolatot vagy lassításra kért: az aznapi ellenőrzés leáll."""


def lekerdez(url: str, munkamenet=requests) -> int:
    """A forrás HTTP-állapota (csak fejléc). Kapcsolatbontás, 429, 503 → Lassitas; egyéb hálózati hiba → 0."""
    fej = {"User-Agent": UA}
    try:
        r = munkamenet.head(url, headers=fej, timeout=60, allow_redirects=True)
        if r.status_code in (403, 405, 501):  # van szerver, amely a HEAD-et nem engedi: egyetlen bájt GET-tel
            r = munkamenet.get(url, headers={**fej, "Range": "bytes=0-0"}, timeout=60, stream=True,
                               allow_redirects=True)
            r.close()
    except requests.ConnectionError as e:
        raise Lassitas(f"kapcsolat: {str(e)[:120]}") from e
    except requests.RequestException as e:
        log.warning("Elérhetőség: %s – %s", url, e)
        return 0
    if r.status_code in LASSITAS:
        raise Lassitas(f"HTTP {r.status_code}")
    return r.status_code


def _peldanyok() -> dict[str, dict]:
    """URL → a mi legutóbbi példányunk (lenyomat, letöltési dátum) az archívum indexéből."""
    ki: dict[str, dict] = {}
    for sor in archiv._betolt():
        url = sor.get("url") or ""
        if figyelt(url):
            regi = ki.get(url)
            if not regi or (sor.get("letoltve") or "") >= (regi.get("letoltve") or ""):
                ki[url] = {"sha256": sor["sha256"], "letoltve": sor.get("letoltve", "")}
    return ki


def _sorrend(urlek: list[str], allapot: dict, ma: datetime.date) -> list[str]:
    """Előbb a még soha nem nézettek, aztán a legrégebben nézettek; a hiányzót csak UJRA_HIANYZO naponta."""
    def kulcs(u):
        a = allapot.get(u) or {}
        return (bool(a), a.get("utoljara_nezve", ""))
    jeloltek = []
    for u in urlek:
        a = allapot.get(u) or {}
        if a.get("allapot") in ("hianyzik", "athelyezve") and a.get("utoljara_nezve"):
            if (ma - datetime.date.fromisoformat(a["utoljara_nezve"][:10])).days < UJRA_HIANYZO:
                continue
        jeloltek.append(u)
    return sorted(jeloltek, key=kulcs)


def _naploz(esemeny: dict) -> None:
    MAPPA.mkdir(parents=True, exist_ok=True)
    with NAPLO.open("a", encoding="utf-8") as f:
        f.write(json.dumps(esemeny, ensure_ascii=False) + "\n")


def run(munkamenet=requests, alvas=time.sleep) -> dict:
    MAPPA.mkdir(parents=True, exist_ok=True)
    allapot = read_json(ALLAPOT, {})
    peldanyok = _peldanyok()
    most = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    ma = datetime.date.today()
    sor = _sorrend(sorted(peldanyok), allapot, ma)[:ELLENORZES_FUTASONKENT]
    nezve, eltunt, athelyezve, visszajott, megallt = 0, [], [], [], ""
    for i, url in enumerate(sor):
        if i:
            alvas(SZUNET)
        a = allapot.setdefault(url, {})
        try:
            kod = lekerdez(url, munkamenet)
            uj_hely = None
            if kod in (404, 410) and (cel := archiv_hely(url)):
                alvas(SZUNET)
                if lekerdez(cel, munkamenet) == 200:
                    uj_hely = cel
        except Lassitas as e:
            # ezt az URL-t a sor végére tesszük (ha tartósan hibás, ne akassza meg minden nap az elejéről)
            a.update(utoljara_nezve=most, allapot=a.get("allapot") or "hiba")
            megallt = str(e)
            log.warning("Elérhetőség: a szerver lassításra kért (%s), az ellenőrzés mára leáll", e)
            break
        nezve += 1
        elozo = a.get("allapot")
        a.update(utoljara_nezve=most, http=kod, **peldanyok[url])
        if 200 <= kod < 400:
            a["allapot"], a["utoljara_elerheto"] = "elerheto", most
            if elozo in ("hianyzik", "athelyezve"):
                visszajott.append(url)
                _naploz({"datum": most, "esemeny": "visszakerült", "url": url, "http": kod, **peldanyok[url]})
        elif kod in (404, 410):
            uj = "athelyezve" if uj_hely else "hianyzik"
            if elozo != uj:
                a["elso_hiany"] = most if elozo not in ("hianyzik", "athelyezve") else a.get("elso_hiany", most)
                (athelyezve if uj_hely else eltunt).append(url)
                _naploz({"datum": most, "esemeny": "áthelyezve" if uj_hely else "eltűnt", "url": url, "http": kod,
                         "uj_hely": uj_hely, "utoljara_elerheto": a.get("utoljara_elerheto"), **peldanyok[url]})
            a["allapot"] = uj
            if uj_hely:
                a["uj_hely"] = uj_hely
        else:
            a["allapot"] = "hiba"  # 0, 5xx, 401 …: nem eltűnés; legközelebb újra
    write_json(ALLAPOT, allapot)

    osszesen = len(peldanyok)
    hianyzik = sum(1 for u in peldanyok if (allapot.get(u) or {}).get("allapot") == "hianyzik")
    athelyezett = sum(1 for u in peldanyok if (allapot.get(u) or {}).get("allapot") == "athelyezve")
    soha = sum(1 for u in peldanyok if not (allapot.get(u) or {}).get("utoljara_nezve"))
    e = {"figyelt": osszesen, "nezve": nezve, "uj_eltunt": len(eltunt), "uj_athelyezve": len(athelyezve),
         "visszakerult": len(visszajott), "hianyzik": hianyzik, "athelyezve": athelyezett, "meg_nem_nezett": soha,
         "megallt": megallt, "gondok": {}, "esemenyek": []}
    if eltunt and (len(eltunt) >= TOMEGES_DB or (nezve and len(eltunt) / nezve >= TOMEGES_ARANY and len(eltunt) >= 3)):
        e["gondok"]["elerhetoseg:tomeges"] = (
            f"Tömeges eltűnés a város forrásainál: ebben a futásban {len(eltunt)} fájl tűnt el a {nezve} megnézettből, "
            f"pl. {'; '.join(eltunt[:5])}. A teljes lista: python -m pipeline.elerhetoseg --lista")
    if eltunt:
        e["esemenyek"].append(f"Eltűnt a forrásnál ({len(eltunt)}; a mi példányunk archiválva): {', '.join(eltunt[:5])}")
    if athelyezve:
        e["esemenyek"].append(f"Áthelyezve az archiv.szentendre.hu-ra: {len(athelyezve)} fájl")
    if visszajott:
        e["esemenyek"].append(f"Visszakerült a forráshoz: {len(visszajott)} fájl")
    if megallt:
        e["esemenyek"].append(f"Az elérhetőség-ellenőrzés leállt ({megallt}); {nezve} fájlt nézett meg, holnap folytatja")
    log.info("Elérhetőség: %d figyelt URL, %d megnézve; új: %d eltűnt, %d áthelyezve, %d visszakerült; "
             "összesen hiányzik %d, áthelyezve %d, még nem nézett %d%s", osszesen, nezve, len(eltunt), len(athelyezve),
             len(visszajott), hianyzik, athelyezett, soha, f"; leállt: {megallt}" if megallt else "")
    return e


def lista() -> list[dict]:
    """A naplózott események, a legfrissebb elöl."""
    if not NAPLO.exists():
        return []
    return [json.loads(s) for s in reversed(NAPLO.read_text(encoding="utf-8").splitlines()) if s.strip()]


if __name__ == "__main__":
    setup_logging()
    if "--lista" in sys.argv:
        for ev in lista():
            print(ev["datum"][:16], ev["esemeny"], ev.get("http", ""), ev["url"], "→ " + ev["uj_hely"] if ev.get(
                "uj_hely") else "", "| nálunk:", (ev.get("letoltve") or "")[:10], (ev.get("sha256") or "")[:12])
    else:
        print({k: v for k, v in run().items() if k not in ("gondok", "esemenyek")})
