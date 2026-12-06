# SPDX-License-Identifier: EUPL-1.2
"""Hulladékszállítás az MI-keresőnek: a szolgáltató (MOHU Budapest Zrt.) szentendrei hulladéknaptára.

Ha a kérdés a hulladékról szól, a modell megkapja az általános tudnivalókat (kihelyezés, lomtalanítás,
hulladékudvar, ügyfélszolgálat), és ha utcanév is van benne, az utca körzetét, gyűjtési napját és a
következő szelektív és zöldhulladék-gyűjtési dátumokat. Forrás: pipeline/forrasok/hulladeknaptar-*.json,
amelyet a szolgáltató PDF-jéből nyertünk ki; évente frissítendő (a napi futás jelzi, ha új naptár jelent meg).
"""
import datetime
import difflib
import re
from pathlib import Path
from zoneinfo import ZoneInfo

from pipeline.common import read_json
from pipeline.kozteruletek import kulcs

FORRAS_MAPPA = Path(__file__).resolve().parents[1] / "pipeline" / "forrasok"
TZ = ZoneInfo("Europe/Budapest")
HONAPOK = ["január", "február", "március", "április", "május", "június", "július", "augusztus", "szeptember",
           "október", "november", "december"]
_KULCSSZO = re.compile(r"szemet|hulladek|szelektiv|zoldhul|zold hul|lomtalan|lomhul|kuka|fenyofa|edeny|komposzt|"
                       r"hulladekudvar|uveggyujt|papirgyujt|muanyag|mohu")
_tar: dict = {"ev": None, "adat": None, "nevek": []}


def _nev_kulcs(nev: str) -> str:
    """Összevetéshez: zárójeles megjegyzés nélkül, ékezet és szóköz nélkül (a PDF szóközhibái miatt)."""
    return kulcs(re.sub(r"\(.*?\)", "", nev)).replace(" ", "")


def betolt(ev: int | None = None) -> dict | None:
    ev = ev or datetime.datetime.now(TZ).year
    if _tar["ev"] != ev:
        f = FORRAS_MAPPA / f"hulladeknaptar-szentendre-{ev}.json"
        if not f.exists():  # az új évi naptár még nincs feldolgozva: a legutóbbit adjuk, figyelmeztetéssel
            regiek = sorted(FORRAS_MAPPA.glob("hulladeknaptar-szentendre-*.json"))
            f = regiek[-1] if regiek else f
        adat = read_json(f) if f.exists() else None
        nevek = []
        for k in (adat or {}).get("korzetek", []):
            for u in k["utcak"]:
                megj = re.search(r"\((.*?)\)", u)
                nevek.append((_nev_kulcs(u), u, megj.group(1) if megj else "", k))
        _tar.update(ev=ev, adat=adat, nevek=nevek)
    return _tar["adat"]


def hulladek_kerdes(kerdes: str) -> bool:
    return bool(_KULCSSZO.search(kulcs(kerdes)))


def utca_korzetei(nev: str) -> list[tuple[str, str, dict]]:
    """A naptár sorai, amelyek erre az utcára vonatkoznak: [(név a forrásban, szakasz-megjegyzés, körzet)]."""
    betolt()
    k = _nev_kulcs(nev)
    talalat = [(u, m, kz) for nk, u, m, kz in _tar["nevek"] if nk == k]
    if not talalat:  # elírás a forrásban (pl. „Móricz Zsigmnd utca”) vagy eltérő jelleg („Bogdányi út” / „utca”)
        alap = _nev_kulcs(" ".join(kulcs(nev).split()[:-1])) if len(nev.split()) > 1 else k
        for nk, u, m, kz in _tar["nevek"]:
            arany = difflib.SequenceMatcher(None, nk, k).ratio()
            if arany >= 0.9 or (alap and len(alap) >= 5 and nk.startswith(alap) and len(nk) - len(alap) <= 4):
                talalat.append((u, m, kz))
    return talalat


def vegyes_napjai(nev: str) -> list[str]:
    """A kommunális hulladék gyűjtési napja(i) az utcára (a korábbi szolgáltató 2025. II. félévi naptára szerint)."""
    adat = betolt() or {}
    k = _nev_kulcs(nev)
    napok = []
    for nap, utcak in adat.get("vegyes", {}).get("napok", {}).items():
        for u in utcak:
            for resz in u.split(","):
                nk = _nev_kulcs(resz)
                if nk and (nk == k or difflib.SequenceMatcher(None, nk, k).ratio() >= 0.92):
                    napok.append(nap.lower())
                    break
    return list(dict.fromkeys(napok))


def kovetkezo(honapok: list[list[int]], ma: datetime.date, db: int) -> list[datetime.date]:
    ev = (_tar["adat"] or {}).get("ev") or ma.year
    napok = [datetime.date(ev, h + 1, n) for h, lista in enumerate(honapok) for n in lista]
    return [d for d in napok if d >= ma][:db]


def _datumok(lista: list[datetime.date]) -> str:
    return ", ".join(f"{HONAPOK[d.month - 1]} {d.day}." for d in lista) or "a naptárban már nincs több."


def kontextus(kerdes: str, utcak: list[str], ma: datetime.date | None = None) -> str:
    """Az MI-nek átadott szöveg; üres, ha a kérdés nem a hulladékról szól, vagy nincs naptárunk."""
    if not hulladek_kerdes(kerdes):
        return ""
    adat = betolt()
    if not adat:
        return ""
    ma = ma or datetime.datetime.now(TZ).date()
    a = adat["altalanos"]
    sorok = [f"Szentendre hulladéknaptára, {adat['ev']}. Szolgáltató: {adat['szolgaltato']}. Ma: {ma.isoformat()}."
             + (f" Figyelem: a(z) {ma.year}. évi naptár még nincs feldolgozva; a dátumok a(z) {adat['ev']}. évre vonatkoznak, "
                "az ideieket a szolgáltató oldalán kell megnézni." if adat["ev"] < ma.year else ""),
             f"- Kihelyezés: {a['kihelyezes']}", f"- Vegyes (kommunális) hulladék: {a['vegyes']}",
             f"- Lomtalanítás: {a['lomtalanitas']}",
             f"- Zöldhulladék és fenyőfa: {a.get('zold', '')}", f"- Hulladékudvar: {a['hulladekudvar']}", f"- Ügyfélszolgálat: {a['ugyfelszolgalat']}"]
    for nev in utcak:
        vnap = vegyes_napjai(nev)
        if vnap:
            sorok.append(f"- {nev}: a kommunális (vegyes) hulladék gyűjtési napja: {' vagy '.join(vnap)}"
                         + (" (több napnál szerepel: utcaszakaszonként eltérhet, vagy heti kétszeri a gyűjtés)" if len(vnap) > 1 else "")
                         + " – a korábbi szolgáltató 2025. II. félévi naptára szerint; a MOHU szerint a nap 2026-ban nem változott.")
        elif adat.get("vegyes"):
            sorok.append(f"- {nev}: a kommunális hulladék utcalistájában nem találtuk; a napját az ügyfélszolgálat megmondja.")
        talalat = utca_korzetei(nev)
        if not talalat:
            sorok.append(f"- {nev}: a szelektív és zöldhulladék-naptár utcalistájában nem szerepel; az ügyfélszolgálat tud "
                         "segíteni.")
            continue
        for u, megj, kz in talalat:
            sorok.append(f"- {nev} ({'szakasz: ' + megj + '; ' if megj else ''}a naptárban: „{u}”): {kz['korzet']} körzet, "
                         f"gyűjtési nap: {kz['nap'].lower()}. Következő szelektív gyűjtés: "
                         f"{_datumok(kovetkezo(kz['szelektiv'], ma, 3))} Következő zöldhulladék-gyűjtés: "
                         f"{_datumok(kovetkezo(kz['zold'], ma, 2))}")
    return "\n".join(sorok)


def forras(n: int) -> dict:
    adat = betolt() or {}
    return {"id": "hulladeknaptar", "tipus": "hulladek", "szam": "", "datum": "", "n": n,
            "cim": f"Szentendre hulladéknaptára {adat.get('ev', '')} – {adat.get('szolgaltato', 'MOHU Budapest Zrt.')}",
            "url": adat.get("forras_oldal", "https://mohubudapest.hu/szentendre"), "mellekletek": [], "temak": "", "helyek": []}
