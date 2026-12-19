# SPDX-License-Identifier: EUPL-1.2
"""Hulladékszállítás az MI-keresőnek: a szolgáltató (MOHU Budapest Zrt.) szentendrei hulladéknaptára.

Ha a kérdés a hulladékról szól, a modell megkapja az általános tudnivalókat (kihelyezés, lomtalanítás,
hulladékudvar, ügyfélszolgálat), és ha utcanév is van benne, az utca körzetét, gyűjtési napját és a
következő szelektív és zöldhulladék-gyűjtési dátumokat. Forrás: pipeline/forrasok/hulladeknaptar-*.json (emberi
ellenőrzéssel) és data/hulladek/ (a napi futás gépi kiolvasása, pipeline/hulladek_figyelo.py),
a szolgáltató PDF-jéből; a kérdés napjának évére érvényes naptár számít.
"""
import datetime
import difflib
import re
from pathlib import Path
from zoneinfo import ZoneInfo

from pipeline.common import DATA, SITE_API, read_json
from pipeline.kozteruletek import kulcs

FORRAS_MAPPA = Path(__file__).resolve().parents[1] / "pipeline" / "forrasok"  # emberi ellenőrzéssel készült naptárak
GEPI_MAPPA = DATA / "hulladek"  # a napi futás által gépileg kiolvasott és ellenőrzött naptárak (pipeline/hulladek_figyelo.py)
TZ = ZoneInfo("Europe/Budapest")
HONAPOK = ["január", "február", "március", "április", "május", "június", "július", "augusztus", "szeptember",
           "október", "november", "december"]
_KULCSSZO = re.compile(r"szemet|hulladek|szelektiv|zoldhul|zold hul|lomtalan|lomhul|kuka|fenyofa|edeny|komposzt|"
                       r"hulladekudvar|uveggyujt|papirgyujt|muanyag|mohu")
_tar: dict = {"ev": None, "adat": None, "nevek": []}
_terkep_tar: dict = {"mtime": None, "adat": {}}  # a hulladéknaptár-térkép (a közterület-oldalakkal közös)


def _nev_kulcs(nev: str) -> str:
    """Összevetéshez: zárójeles megjegyzés nélkül, ékezet és szóköz nélkül (a PDF szóközhibái miatt)."""
    return kulcs(re.sub(r"\(.*?\)", "", nev)).replace(" ", "")


def naptarfajlok() -> dict[int, tuple[Path, dict]]:
    """{év: (fájl, adat)} minden ismert naptárról; ha egy évre emberi és gépi is van, az emberi számít."""
    ki: dict[int, tuple[Path, dict]] = {}
    for mappa in (GEPI_MAPPA, FORRAS_MAPPA):  # a második felülírja az elsőt
        for f in sorted(mappa.glob("hulladeknaptar-szentendre-*.json")) if mappa.exists() else []:
            adat = read_json(f, None)
            if adat and adat.get("ev"):
                ki[int(adat["ev"])] = (f, adat)
    return ki


def betolt(ev: int | None = None) -> dict | None:
    ev = ev or datetime.datetime.now(TZ).year
    if _tar["ev"] != ev:
        fajlok = naptarfajlok()
        # az idei naptár, vagy ha még nincs, a legutóbbi korábbi (figyelmeztetéssel, lásd kontextus())
        valaszthato = [e for e in fajlok if e <= ev] or list(fajlok)
        adat = fajlok[max(valaszthato)][1] if valaszthato else None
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
    if _tar["adat"] is None:  # a kontextus() már a kért napnak megfelelő évet töltötte be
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
    """A kommunális hulladék gyűjtési napja(i) az utcára (a naptárfájl vegyes.napok listái szerint)."""
    adat = _tar["adat"] or betolt() or {}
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


def _terkep() -> dict:
    """A hulladéknaptár-térkép (pipeline/hulladek_terkep.py, /api/v1/hulladek-terkep.json): ugyanebből a fájlból készül
    a közterület-oldal hulladék része is. Benne az utcák a névfeloldóval (és a kézi döntésekkel) már a térkép, vagyis
    az OpenStreetMap nevéhez vannak kötve; ezért az utcakeresés először itt néz, és csak ha itt nincs, a naptárfájlban."""
    p = SITE_API / "hulladek-terkep.json"
    mtime = p.stat().st_mtime if p.exists() else None
    if mtime != _terkep_tar["mtime"]:
        _terkep_tar.update(mtime=mtime, adat=read_json(p, {}) if mtime else {})
    return _terkep_tar["adat"]


def terkep_utca(nevek: list[str] | tuple[str, ...], ev: int) -> dict | None:
    """Az utca a térkép adott évi rétegében: {korzetek: [{korzet, nap, szelektiv, zold, megj}], vegyes: [nap], egyeztetes}.
    A nevek közül az első egyező számít (a közterület neve a jegyzék szerint, és ha eltér, az OpenStreetMap szerint)."""
    for t in _terkep().get("evek", []):
        if t.get("ev") != ev:
            continue
        for f in t.get("utcak", {}).get("features", []):
            p = f.get("properties", {})
            if p.get("n") not in nevek:
                continue
            megj = dict(re.findall(r"([A-Z]\d(?:/[A-Z]\d)*): ([^;]+)", p.get("sz", "")))
            korzetek = [dict(t["korzetek"][i], megj=megj.get(t["korzetek"][i]["korzet"], "")) for i in p.get("k", [])
                        if 0 <= i < len(t.get("korzetek", []))]
            return {"korzetek": korzetek, "vegyes": [v.lower() for v in p.get("v", [])], "egyeztetes": p.get("e", ""),
                    "szakasz": p.get("sz", "")}
    return None


def altalanos_sorok(ma: datetime.date) -> list[str]:
    """A naptár általános tudnivalói (kihelyezés, lomtalanítás, hulladékudvar, ügyfélszolgálat); üres, ha nincs naptár."""
    adat = betolt(ma.year)
    if not adat:
        return []
    a = adat["altalanos"]
    return [f"Szentendre hulladéknaptára, {adat['ev']}. Szolgáltató: {adat['szolgaltato']}. Ma: {ma.isoformat()}."
            + (f" Figyelem: a(z) {ma.year}. évi naptár még nincs feldolgozva; a dátumok a(z) {adat['ev']}. évre vonatkoznak, "
               "az ideieket a szolgáltató oldalán kell megnézni." if adat["ev"] < ma.year else ""),
            f"- Kihelyezés: {a['kihelyezes']}", f"- Vegyes (kommunális) hulladék: {a['vegyes']}",
            f"- Lomtalanítás: {a['lomtalanitas']}",
            f"- Zöldhulladék és fenyőfa: {a.get('zold', '')}", f"- Hulladékudvar: {a['hulladekudvar']}", f"- Ügyfélszolgálat: {a['ugyfelszolgalat']}"]


def _utca(nev: str, ma: datetime.date, mas_nevek: tuple[str, ...] = ()) -> tuple[list[str], list[tuple[str, str, dict]]]:
    """(a kommunális hulladék napjai, [(név a naptárban, szakasz, körzet)]) az utcára: először a térképről, ahol a
    névfeloldó már az utcához kötötte a naptár sorait, utána a naptárfájl saját (hasonlósági) névkeresésével."""
    adat = betolt(ma.year) or {}
    t = terkep_utca((nev, *mas_nevek), adat.get("ev", ma.year))
    if t and (t["korzetek"] or t["vegyes"]):
        kortalalat = [(nev if not t["egyeztetes"] else t["egyeztetes"].removeprefix("a naptárban: "), k["megj"], k)
                      for k in t["korzetek"]]
        return t["vegyes"], kortalalat
    return vegyes_napjai(nev), utca_korzetei(nev)


def utca_sorok(nev: str, ma: datetime.date, mas_nevek: tuple[str, ...] = ()) -> list[str]:
    """Az utca körzete, gyűjtési napja, a következő szelektív és zöldhulladék-gyűjtés, a kommunális nap."""
    adat = betolt(ma.year)
    if not adat:
        return []
    sorok = []
    vnap, talalat = _utca(nev, ma, mas_nevek)
    if vnap:
        sorok.append(f"- {nev}: a kommunális (vegyes) hulladék gyűjtési napja: {' vagy '.join(vnap)}"
                     + (" (több napnál szerepel: utcaszakaszonként eltérhet, vagy heti kétszeri a gyűjtés)" if len(vnap) > 1 else "")
                     + " – " + adat["vegyes"].get("forras_leiras", "a korábbi szolgáltató 2025. II. félévi naptára "
                                                  "szerint; a MOHU szerint a nap 2026-ban nem változott") + ".")
    elif adat.get("vegyes"):
        sorok.append(f"- {nev}: a kommunális hulladék utcalistájában nem találtuk; a napját az ügyfélszolgálat megmondja.")
    if not talalat:
        sorok.append(f"- {nev}: a szelektív és zöldhulladék-naptár utcalistájában nem szerepel; az ügyfélszolgálat tud "
                     "segíteni.")
        return sorok
    for u, megj, kz in talalat:
        sorok.append(f"- {nev} ({'szakasz: ' + megj + '; ' if megj else ''}a naptárban: „{u}”): {kz['korzet']} körzet, "
                     f"gyűjtési nap: {kz['nap'].lower()}. Következő szelektív gyűjtés: "
                     f"{_datumok(kovetkezo(kz['szelektiv'], ma, 3))} Következő zöldhulladék-gyűjtés: "
                     f"{_datumok(kovetkezo(kz['zold'], ma, 2))}")
        for fm in adat.get("figyelmeztetesek", []):  # a forrás ismert hibái (pl. rossz hétköznapra eső dátum)
            if fm.get("korzet") == kz["korzet"] and (adat["ev"] < ma.year or ma.month <= fm.get("honap", 12)):
                sorok.append(f"  Figyelem ({kz['korzet']}): {fm['szoveg']}")
    return sorok


def rovid(nev: str, ma: datetime.date, mas_nevek: tuple[str, ...] = ()) -> str:
    """Egy sor az utcalapba: körzet, nap, a következő szelektív gyűjtés, a kommunális nap; üres, ha nincs adat."""
    adat = betolt(ma.year)
    if not adat:
        return ""
    vnap, talalat = _utca(nev, ma, mas_nevek)
    reszek = []
    for _, megj, kz in talalat:
        kov = kovetkezo(kz["szelektiv"], ma, 1)
        reszek.append(f"szelektív és zöldhulladék: {kz['korzet']} körzet, {kz['nap'].lower()}"
                      + (f" ({megj})" if megj else "") + (f", a következő szelektív: {_datumok(kov)}" if kov else ""))
    if vnap:
        reszek.append(f"kommunális (vegyes): {' vagy '.join(vnap)} (a korábbi szolgáltató naptára szerint)")
    if not reszek:
        return ""
    return f"{nev}: " + "; ".join(reszek) + f" – {adat.get('szolgaltato', 'MOHU Budapest Zrt.')} {adat['ev']}. évi naptára."


def kontextus(kerdes: str, utcak: list[str], ma: datetime.date | None = None) -> str:
    """Az MI-nek átadott szöveg; üres, ha a kérdés nem a hulladékról szól, vagy nincs naptárunk.
    (Az utcás kérdéseknél az utcalap (api/utcalap.py) ugyanezeket a sorokat használja.)"""
    if not hulladek_kerdes(kerdes):
        return ""
    ma = ma or datetime.datetime.now(TZ).date()
    sorok = altalanos_sorok(ma)
    if not sorok:
        return ""
    for nev in utcak:
        sorok += utca_sorok(nev, ma)
    return "\n".join(sorok)


def forras(n: int) -> dict:
    adat = _tar["adat"] or betolt() or {}
    return {"id": "hulladeknaptar", "tipus": "hulladek", "szam": "", "datum": "", "n": n,
            "cim": f"Szentendre hulladéknaptára {adat.get('ev', '')} – {adat.get('szolgaltato', 'MOHU Budapest Zrt.')}",
            "url": adat.get("forras_oldal", "https://mohubudapest.hu/szentendre"), "mellekletek": [], "temak": "", "helyek": []}
