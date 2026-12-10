# SPDX-License-Identifier: EUPL-1.2
"""A szentendrei hulladéknaptár éves cseréje, emberi beavatkozás nélkül, de semmit nem hagyva csendben.

A szolgáltató (MOHU) évente decemberben teszi közzé a következő évi naptárt (PDF). Ez a lépés minden éjjel:
  1. megnézi a szolgáltató oldalát; az új naptár PDF-jét letölti és archiválja (data/archiv);
  2. kiolvassa (pipeline/hulladeknaptar_kinyero.py) és gépileg ellenőrzi (dátum, hétköznap, hónapok, körzetek,
     utcák az előző évhez képest);
  3. ha hibátlan, elmenti a data/hulladek/ mappába: az MI-kereső január 1-jétől magától ezt használja (api/hulladek.py),
     és levél megy róla szúrópróbához; ha hibás, riasztás megy, és marad az előző naptár a figyelmeztetéssel;
  4. határidőt figyel: ha december 15-ig nem jelenik meg a következő évi naptár, vagy január 1-jén nincs feldolgozott
     idei naptár, riasztás megy.
Az emberi ellenőrzéssel készült naptár a pipeline/forrasok/ mappában van, és mindig elsőbbséget kap a gépivel szemben.
"""
import datetime
import re
import tempfile
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urljoin

from . import archiv
from .common import DATA, ellenorzes_rogzit, http_get, log, read_json, write_json
from .hulladeknaptar_kinyero import KiolvasasiHiba, ellenorzes, kinyer
from api.hulladek import FORRAS_MAPPA, GEPI_MAPPA, naptarfajlok

OLDAL = "https://mohubudapest.hu/szentendre"
HATARIDO = (12, 15)  # eddig várjuk a következő évi naptárt
ALLAPOT = DATA / "hulladek" / "_allapot.json"  # a gépileg nem elfogadott PDF-ek (hogy ne töltsük le minden éjjel)


def _url(u: str) -> str:
    """Összevetéshez: %-kódolás nélkül, egységes ékezetes alakban (a PDF-nevekben ékezet van)."""
    return unicodedata.normalize("NFC", unquote(u))


def _ev(url: str) -> int:
    evek = [int(e) for e in re.findall(r"20[2-9]\d", url)]
    return max(evek) if evek else 0


def feldolgoz(url: str, ev: int, elozo: dict | None, letolto=http_get) -> tuple[dict | None, list[str]]:
    """Letölti, archiválja, kiolvassa és ellenőrzi az új naptárt. Visszaad: (adat vagy None, hibák)."""
    tartalom = letolto(url, timeout=60).content
    archiv.ment(tartalom, azonosito=f"hulladeknaptar-szentendre-{ev}", url=url, forras="MOHU hulladéknaptár")
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(tartalom)
        f.flush()
        try:
            adat = kinyer(Path(f.name), ev, url, elozo)
        except KiolvasasiHiba as e:
            return None, [f"a PDF szerkezete nem a megszokott: {e}"]
    return adat, ellenorzes(adat, elozo)


def run(ma: datetime.date | None = None, letolto=http_get) -> dict:
    ma = ma or datetime.date.today()
    fajlok = naptarfajlok()                                       # {év: (útvonal, adat)}, az emberi elsőbbséggel
    ismert = {_url(a.get("forras", "")) for _, a in fajlok.values()}
    allapot = read_json(ALLAPOT, {})
    gondok, esemenyek, feldolgozva = {}, [], []

    html = letolto(OLDAL, timeout=30).text
    linkek = {_url(urljoin(OLDAL, h)) for h in re.findall(r'href="([^"]+\.pdf)"', html)}
    naptarak = sorted(u for u in linkek if re.search(r"napt[aá]r", u, re.I) and "szentendre" in u.lower())
    legujabb = max(fajlok, default=0)
    ujak = [u for u in naptarak if u not in ismert and _ev(u) >= max(legujabb, ma.year)]

    for u in ujak:
        ev = _ev(u)
        if ev in fajlok and fajlok[ev][0].parent == FORRAS_MAPPA:
            # az emberi ellenőrzéssel készült naptárt nem írjuk felül: a szolgáltató módosította, át kell nézni
            gondok[f"hulladeknaptar:modosult:{ev}"] = (f"A(z) {ev}. évi hulladéknaptárnak új változata jelent meg ({u}); "
                                                     f"a mi adatfájlunk a korábbiból készült: nézd át és frissítsd.")
            continue
        if u in allapot:  # már megpróbáltuk: nem töltjük le újra, de a gond fennáll
            gondok[f"hulladeknaptar:hibas:{ev}"] = allapot[u]["leiras"]
            continue
        elozo = fajlok[max(fajlok)][1] if fajlok else None
        try:
            adat, hibak = feldolgoz(u, ev, elozo, letolto)
        except Exception as e:  # noqa: BLE001 – a lépés többi része menjen tovább, de a gondról tudunk
            gondok[f"hulladeknaptar:hibas:{ev}"] = f"A(z) {ev}. évi hulladéknaptár nem dolgozható fel ({u}): {e}"
            continue
        if hibak:
            leiras = (f"A(z) {ev}. évi hulladéknaptár gépi ellenőrzése {len(hibak)} hibát talált, ezért nem lép életbe "
                      f"(marad az előző naptár, figyelmeztetéssel): {'; '.join(hibak[:6])}. PDF: {u}")
            allapot[u] = {"ev": ev, "datum": ma.isoformat(), "hibak": hibak, "leiras": leiras}
            write_json(ALLAPOT, allapot)
            gondok[f"hulladeknaptar:hibas:{ev}"] = leiras
            continue
        GEPI_MAPPA.mkdir(parents=True, exist_ok=True)
        write_json(GEPI_MAPPA / f"hulladeknaptar-szentendre-{ev}.json", adat)
        fajlok[ev] = (GEPI_MAPPA / f"hulladeknaptar-szentendre-{ev}.json", adat)
        feldolgozva.append(ev)
        esemenyek.append(f"Feldolgoztuk a(z) {ev}. évi hulladéknaptárt ({len(adat['korzetek'])} szelektív körzet, "
                         f"{sum(len(v) for v in adat.get('vegyes', {}).get('napok', {}).values())} utca a kommunális "
                         f"listákban); {ev}. január 1-jétől az MI-kereső ezt használja. Szúrópróba javasolt a PDF-fel: {u}")

    kovetkezo = ma.year + 1
    if (ma.month, ma.day) >= HATARIDO and kovetkezo not in fajlok and not any(_ev(u) == kovetkezo for u in naptarak):
        gondok[f"hulladeknaptar:hatarido:{kovetkezo}"] = (
            f"December 15-ig nem jelent meg a(z) {kovetkezo}. évi szentendrei hulladéknaptár a szolgáltató oldalán "
            f"({OLDAL}); január 1-jétől az MI-kereső a régi dátumokat adná, figyelmeztetéssel.")
    if ma.year not in fajlok and not any(ev == ma.year for ev in feldolgozva):
        gondok[f"hulladeknaptar:hianyzik:{ma.year}"] = (
            f"Nincs feldolgozott {ma.year}. évi hulladéknaptár; az MI-kereső a(z) {max(fajlok, default='?')}. évi "
            f"dátumokat adja, figyelmeztetéssel.")
    for g in gondok.values():
        log.warning("Hulladéknaptár: %s", g)
    ellenorzes_rogzit("hulladeknaptar", {"forras": OLDAL, "naptarak": len(naptarak), "uj": len(ujak)})
    return {"naptarak": len(naptarak), "uj": ujak, "feldolgozva": feldolgozva, "gondok": gondok,
            "esemenyek": esemenyek}
