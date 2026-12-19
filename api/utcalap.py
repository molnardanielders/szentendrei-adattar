# SPDX-License-Identifier: EUPL-1.2
"""Utcalap: minden, amit egy szentendrei közterületről tudunk, egy helyen, az MI-keresőnek.

A probléma, amit megold (hibajegy, 2026-12-19): az MI-kereső eddig a kérdés *témája* szerint döntötte el, melyik
adatforrást teszi a modell elé (hulladékszó → hulladéknaptár, utcanév → parkolás). Ezért
  - a „Mit tudsz a Tavasz utcáról?” kérdésre nem kapta meg a hulladéknaptárt, mert nem volt benne hulladékszó;
  - a „Biztos nem tudod, mikor viszik a kukát?” visszakérdezésre nem kapta meg az utca adatát, mert az utcanév
    csak az előző kérdésben volt;
  - és minden új adatforráshoz külön kulcsszavas szabály kellett volna.

Az utcalap a kérdésben szereplő *közterületből* indul ki:
  1. Forrásnyilvántartás: minden közterületi adatforrás ugyanabban a formában jelentkezik be (Forras): egy rövid sort
     ad egy utcáról, és ha a kérdés róla szól, részletes blokkot. Új forrás = egy regisztrált Forras; onnantól minden
     utcás kérdésnél benne van, külön szabály nélkül (a tests/test_utcalap.py ezt minden forrásra ellenőrzi).
  2. Az utca a kiindulópont: a téma csak azt dönti el, melyik forrás részletes.
       - általános kérdés („Mit tudsz a … utcáról?”, „Mi van a … úton?”): minden forrás rövid sora;
       - témakérdés („Mikor viszik a kukát a … utcában?”): a témához tartozó forrás részletesen, a közterület sora
         röviden; a többi forrás csak a lefedettségi sorban (hogy van róla adat, de nem küldtük el);
       - mellékes említés (az utca csak cím egy másról szóló kérdésben): a közterület sora és a lefedettségi sor.
  3. Aktív utca: ha az új kérdésben nincs utcanév, rövid visszakérdezésnél („És a zöldhulladékot?”, „Biztos?”,
     „És ott?”) az előző kérdések utcája marad érvényben; ha az új kérdés más helyről vagy témáról szól („És mikor van
     nyitva az okmányiroda?”), nem öröklődik.
  4. Lefedettségi sor: az utcalap elején felsoroljuk, mely forrásokat néztük meg és miről van adat. Így a modell nem
     állítja biztosra, hogy valami nem létezik, csak mert nem kapta meg.
  5. A közterületet említő dokumentumok: a közterület-oldal adatlapjából (pipeline/kozterulet_oldalak.py,
     <adattár>/kozterulet/<slug>.json), vagyis az oldal és az MI ugyanazokat az említéseket látja.
  6. A hulladékszállítás a hulladéknaptár-térkép utca–körzet kötéséből jön (api/hulladek.py, terkep_utca), amelyből a
     közterület-oldal hulladék része is készül.

Részletes leírás: docs/utcalap.md.
"""
import datetime
import json
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Callable
from zoneinfo import ZoneInfo

from api import hulladek, kozterulet
from pipeline.common import ADATOK, read_json
from pipeline.kozterulet_oldalak import TIPUS_NEV, emlitesek_nevekkel, slug
from pipeline.kozteruletek import kulcs

TZ = ZoneInfo("Europe/Budapest")
ALAP = "https://szentendrei.hu"
MAX_UTCA = 3            # ennyi közterületről kerül adat egy kérdés mellé
BLOKK_KERET = 4000      # karakter forrásonként (a részletes parkolási melléklet hosszú lehet)
ELOZMENY_MELYSEG = 3    # az aktív utcát legfeljebb ennyi kérdéssel visszafelé keressük
ROVID_SZAVAK = 6        # ennyi szóig „rövid” a visszakérdezés


@dataclass
class Kornyezet:
    """Ami egy forrásnak a kérdésről kellhet."""
    kerdes: str
    ma: datetime.date
    utcak: list[dict] = field(default_factory=list)  # a kozteruletek.json tételei


@dataclass
class Forras:
    """Egy közterületi adatforrás bejelentkezése az utcalapba.

    azon:       rövid, állandó azonosító (tesztekben, naplóban)
    cim:        a forrás neve a lefedettségi sorban és a dokumentum jelzésében („hulladékszállítás”)
    tema:       a kérdés (kulcs() alakú) szövegére illő minta; ha illik, a forrás részletes blokkot ad
    rovid:      (utca, környezet) → egy sor az utcáról; üres, ha a forrásnak nincs róla adata
    reszletes:  (utcák, környezet) → a részletes blokk; None, ha a forrásnál a rövid sor a teljes adat
    hivatkozas: (utcák, környezet) → a válasz forráslistájának tétele (cím, link)
    utca_nelkul: (környezet) → blokk akkor is, ha a kérdésben nincs utca, de a témája illik (pl. lomtalanítás)
    megjegyzes: a rövid sorok után álló értelmezési megjegyzés (pl. a védett övezetek kivétele)
    """
    azon: str
    cim: str
    tema: re.Pattern | None
    rovid: Callable[[dict, Kornyezet], str]
    reszletes: Callable[[list[dict], Kornyezet], str] | None
    hivatkozas: Callable[[list[dict], Kornyezet], dict]
    utca_nelkul: Callable[[Kornyezet], str] | None = None
    utca_nelkul_tipus: str = ""  # az utca nélküli blokk jelzése (ha üres: a cim)
    megjegyzes: str = ""


FORRASOK: list[Forras] = []


def regisztral(f: Forras) -> Forras:
    """Új forrás bejelentkezése; azonos azonosítóval a régit cseréli (tesztekhez, újratöltéshez)."""
    for i, regi in enumerate(FORRASOK):
        if regi.azon == f.azon:
            FORRASOK[i] = f
            return f
    FORRASOK.append(f)
    return f


# --- közös segédek ---------------------------------------------------------------------------------------------------

def oldal_slug(t: dict) -> str:
    """A közterület-oldal azonosítója. Oldal az OpenStreetMap-utcáknak készül, az OSM-név szerint
    (ha a jegyzék más írásmódot használ, az a nev_osm mezőben van); jegyzékben szereplő, de OSM-ben nem lévő
    közterületnek nincs oldala: ilyenkor üres."""
    return slug(t.get("nev_osm") or t["nev"]) if t.get("osm") else ""


def oldal_url(t: dict) -> str:
    s = oldal_slug(t)
    return f"{ALAP}/kozterulet/{s}" if s else kozterulet.ADAT_URL


def mas_nevek(t: dict) -> tuple[str, ...]:
    return tuple(n for n in (t.get("nev_osm"),) if n and n != t["nev"])


def _hivatkozas(azon: str, tipus: str, cim: str, url: str) -> dict:
    return {"id": azon, "tipus": tipus, "szam": "", "datum": "", "n": 0, "cim": cim, "url": url,
            "mellekletek": [], "temak": "", "helyek": []}


def _vag(szoveg: str, keret: int = BLOKK_KERET) -> str:
    return szoveg if len(szoveg) <= keret else szoveg[:keret].rsplit("\n", 1)[0] + "\n[…]"


# --- a regisztrált források --------------------------------------------------------------------------------------------

def _kozterulet_rovid(t: dict, k: Kornyezet) -> str:
    sor = kozterulet.utca_sor(t).removeprefix("- ")
    if t.get("jegyzek_nev") and t["jegyzek_nev"] != t["nev"]:
        sor += f" A város közterület-jegyzékében: {t['jegyzek_nev']}."
    return sor


regisztral(Forras(
    azon="kozterulet", cim="közterület (térkép és jegyzék)", tema=None,
    rovid=_kozterulet_rovid, reszletes=None,
    hivatkozas=lambda utcak, k: _hivatkozas(
        "kozterulet-" + (oldal_slug(utcak[0]) or "jegyzek"), "kozterulet",
        f"{utcak[0]['nev']} – a közterület oldala a szentendrei.hu-n (OpenStreetMap, a város közterület-jegyzéke)"
        if oldal_slug(utcak[0]) else "Szentendrei közterületek – OpenStreetMap-adatok és a város közterület-jegyzéke",
        oldal_url(utcak[0]))))


PARKOLAS_TEMA = re.compile(r"parkol|varakoz|\bzona|behajt|potdij|parkolojegy|matrica|\bberlet|dijkotel|kell fizet|"
                           r"fizetni kell|fizetos|mobilparkol|rendszam")


def _parkolas_reszletes(utcak: list[dict], k: Kornyezet) -> str:
    return kozterulet.fejlec() + "\n" + "\n".join(
        f"- {t['nev']}:\n" + "\n".join(kozterulet.parkolas_sorok(t)) for t in utcak)


def _parkolas_hivatkozas(utcak: list[dict], k: Kornyezet) -> dict:
    r = kozterulet.parkolasi_rendeletek()[0]
    return _hivatkozas(r["id"], "hatalyos", f"Parkolási rendelet ({r['szam']}) 1. melléklete – a díjköteles várakozási "
                       "területek", f"{ALAP}/dokumentum/{r['id']}")


regisztral(Forras(
    azon="parkolas", cim="parkolás (a parkolási rendelet 1. melléklete)", tema=PARKOLAS_TEMA,
    rovid=lambda t, k: kozterulet.parkolas_rovid(t), reszletes=_parkolas_reszletes,
    hivatkozas=_parkolas_hivatkozas,
    megjegyzes="Ami a díjköteles várakozási területek között nem szerepel, az nem díjköteles, kivéve a „behajtani "
               "tilos – kivéve engedéllyel” táblával jelölt védett övezeteket."))


def _hulladek_reszletes(utcak: list[dict], k: Kornyezet) -> str:
    sorok = hulladek.altalanos_sorok(k.ma)
    for t in utcak:
        sorok += hulladek.utca_sorok(t["nev"], k.ma, mas_nevek(t))
    return "\n".join(sorok)


def _hulladek_hivatkozas(utcak: list[dict], k: Kornyezet) -> dict:
    return hulladek.forras(0)


regisztral(Forras(
    azon="hulladek", cim="hulladékszállítás (a szolgáltató naptára)", tema=hulladek._KULCSSZO,
    rovid=lambda t, k: hulladek.rovid(t["nev"], k.ma, mas_nevek(t)), reszletes=_hulladek_reszletes,
    hivatkozas=_hulladek_hivatkozas,
    utca_nelkul=lambda k: "\n".join(hulladek.altalanos_sorok(k.ma)), utca_nelkul_tipus="hulladéknaptár"))


DOKUMENTUM_TEMA = re.compile(r"\bdont|dontes|hatarozat|rendelet|eloterjeszt|testulet|bizottsag|\bules|palyaz|ingatlan|"
                             r"felujit|beruhaz|\bepit|epul|elad|berbead|berbe ad|szerzodes|kozbeszerz|\bterv|fejleszt|"
                             r"interpell|tortent|valtoz|uj\b|ujdonsag|hir\b|hirek")
_adatlap_tar: dict[str, tuple[float | None, dict]] = {}


def emlito_dokumentumok(t: dict, limit: int = 10) -> tuple[list[dict], int]:
    """A közterületet említő városi dokumentumok (a legújabbak) és a számuk. Elsőként a közterület-oldal adatlapjából
    (ugyanaz a lista, amit az oldal mutat); ha az még nem készült el (pl. új közterület, vagy a napi futás előtt),
    közvetlenül az adatbázisból, ugyanazzal a függvénnyel, amivel az oldal is készül."""
    s = oldal_slug(t)
    ut = ADATOK / "kozterulet" / f"{s}.json" if s else None
    if ut and ut.exists():
        mtime = ut.stat().st_mtime
        if _adatlap_tar.get(s, (None,))[0] != mtime:
            _adatlap_tar[s] = (mtime, read_json(ut, {}))
        adat = _adatlap_tar[s][1]
        return adat.get("dokumentumok", [])[:limit], int(adat.get("osszes", 0))
    try:
        with sqlite3.connect(f"file:{kozterulet.DB_PATH}?mode=ro", uri=True) as con:  # ugyanaz az adatbázis
            nevek = [t.get("nev_osm") or t["nev"]] + ([t["jegyzek_nev"]] if t.get("jegyzek_nev") else [])
            return emlitesek_nevekkel(con, nevek, limit)
    except sqlite3.Error:
        return [], 0


def _datum(d: dict) -> str:
    return d.get("datum") or ""


def _dokumentum_rovid(t: dict, k: Kornyezet) -> str:
    doks, osszes = emlito_dokumentumok(t, 3)
    if not osszes:
        return ""
    lista = "; ".join(f"{(d.get('cim') or '')[:110]}" + (f" ({_datum(d)})" if _datum(d) else "") for d in doks)
    return f"{t['nev']}: {osszes} városi dokumentum említi a nevével; a legújabbak: {lista}."


def _dokumentum_reszletes(utcak: list[dict], k: Kornyezet) -> str:
    sorok = ["A közterületet a nevével említő városi dokumentumok (határozatok, rendeletek, ülésanyagok, városi cégek "
             "dokumentumai), a legújabbak elöl, idézettel. Az idézet csak azt mutatja, hogy a dokumentum említi a "
             "közterületet; hogy mit döntöttek, azt a teljes dokumentum mondja meg."]
    for t in utcak:
        doks, osszes = emlito_dokumentumok(t, 6)
        if not osszes:
            sorok.append(f"- {t['nev']}: a feldolgozott dokumentumok egyike sem említi ezen a néven.")
            continue
        sorok.append(f"- {t['nev']}: {osszes} dokumentum említi" + (f"; itt a {len(doks)} legújabb" if osszes > len(doks) else "") + ":")
        for d in doks:
            fajta = TIPUS_NEV.get(d.get("tipus", ""), d.get("tipus", ""))
            sorok.append(f"  - {d.get('cim', '')} ({fajta}{', ' + _datum(d) if _datum(d) else ''}; "
                         f"{ALAP}/dokumentum/{d.get('id', '')}): „{d.get('idezet', '')}”")
    return "\n".join(sorok)


regisztral(Forras(
    azon="dokumentumok", cim="a közterületet említő városi dokumentumok", tema=DOKUMENTUM_TEMA,
    rovid=_dokumentum_rovid, reszletes=_dokumentum_reszletes,
    hivatkozas=lambda utcak, k: _hivatkozas(
        "kozterulet-dokumentumok-" + (oldal_slug(utcak[0]) or "jegyzek"), "kozterulet",
        f"{utcak[0]['nev']} – a közterületet említő városi dokumentumok a szentendrei.hu-n", oldal_url(utcak[0]))))


# --- a kérdés elemzése: melyik utca, öröklődik-e, mire kérdez ---------------------------------------------------------

# Erős utalás az előző kérdés helyére: ilyenkor más téma mellett is öröklődik az utca („És ott mikor viszik a szemetet?”).
EROS_UTALAS = re.compile(r"\b(ott|itt|oda|ide|onnan|innen|arra|erre|arrafele|abban|ebben|annal|ennel|arrol|errol|rola|"
                         r"rajta|benne|ugyanott|ugyanitt|ugyanoda|ugyanabban|annak|ennek|az utca\w*|ez az utca\w*|"
                         r"abban az utca\w*|ebben az utca\w*)\b")
# Gyenge utalás: folytatás vagy kétkedés („És a zöldhulladékot?”, „Biztos?”); csak akkor öröklődik, ha nincs új hely.
GYENGE_UTALAS = re.compile(r"^(es|meg|akkor|biztos|tenyleg|valoban|de|hat|na|megis)\b|\bbiztos|\btenyleg|\bmegis\b|"
                           r"\bakkor\b|\bmeg\b")
# Más helyre vagy témára terel: intézmény, közlekedés, testület, adó … – ilyenkor nem öröklődik (gyenge utalásnál sem).
MAS_TEMA = re.compile(r"\b(hivatal|okmany\w*|kormanyablak|varoshaz\w*|ugyfelszolgalat\w*|rendelo|orvos|ugyelet|posta|"
                      r"iskola|ovoda|bolcsode|hev\b|hevet|busz|vonat|muzeum|konyvtar|uszoda|temeto|piac|patika|"
                      r"gyogyszertar|testulet\w*|kepviselo|polgarmester|jegyzo|egeszsegterv|kolts\w*vetes|"
                      r"idojaras|adot\b|ado\b|adora)")
ALTALANOS = re.compile(r"\b(mit tudsz|mit tud|mit lehet tudni|mit erdemes tudni|mi van|mi a helyzet|mi tortenik|"
                       r"mindent|minden infor|informacio|adatok|adatai|reszlet|meselj|mutasd|ismertet|osszefoglal|"
                       r"tudnivalo|mit tudunk|mit tudhatok)")
_KITOLTO = set("a az egy es is meg mi mit mik ki hol mikor hogyan milyen mennyi van vannak lesz kell lehet tudsz tudom "
               "tudni nem igen ez az azt ezt rol rol arol errol rola szentendre szentendren szentendrei kerdes "
               "kerem szeretnek tudnek".split())
_NAGYBETUS = re.compile(r"(?<![.!?]\s)(?<!^)\b([A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]{2,})")


def _uj_hely(kerdes: str) -> bool:
    """Új helyet vagy más témát hoz-e a kérdés (nagybetűs név a mondat belsejében, vagy intézmény, testület …)."""
    return bool(MAS_TEMA.search(kulcs(kerdes)) or _NAGYBETUS.search(kerdes.strip()))


def orokolhet(kerdes: str) -> bool:
    """Visszakérdezés-e, amelyhez az előző kérdés utcája tartozik (a kérdésben magában nincs utcanév)."""
    k = kulcs(kerdes)
    if EROS_UTALAS.search(k):
        return True
    if _uj_hely(kerdes):
        return False
    if GYENGE_UTALAS.search(k):
        return True
    szavak = re.findall(r"\w+", k)
    return len(szavak) <= ROVID_SZAVAK and any(f.tema and f.tema.search(k) for f in FORRASOK)


_UTCA_UT = {"utca", "ut"}


def osszevon(t: dict) -> dict:
    """Ugyanaz az utca két tételként: a város jegyzékében „Bogdányi út”, az OpenStreetMapben „Bogdányi utca”. Ha a
    talált tétel csak a jegyzékben van, és pontosan egy azonos nevű, utca ↔ út jellegű OpenStreetMap-tétel van mellette,
    a kettő ugyanaz a közterület (a névfeloldó is biztosnak veszi az utca ↔ út cserét): a térképi tétellel dolgozunk,
    mert ahhoz tartozik a csatlakozás, a parkolási besorolás és a közterület-oldal."""
    if t.get("osm"):
        return t
    reszek = kulcs(t["nev"]).split()
    if len(reszek) < 2 or reszek[-1] not in _UTCA_UT:
        return t
    testverek = [x for x in kozterulet._tar["alapok"].get(" ".join(reszek[:-1]), [])
                 if x is not t and x.get("osm") and kulcs(x["nev"]).split()[-1] in _UTCA_UT]
    if len(testverek) != 1:
        return t
    return dict(testverek[0], varosi_jegyzek=True, jegyzek_nev=t["nev"])


def utcak(kerdes: str, elozmeny: list[dict] | None = None) -> tuple[list[dict], list[str], bool]:
    """(a kérdés közterületei, a felismert, de ismeretlen utcanevek, öröklődött-e az előző kérdésből)."""
    ismert, ismeretlen = kozterulet.talal(kerdes)
    ismert = list({t["nev"]: t for t in map(osszevon, ismert)}.values())
    if ismert or ismeretlen or not elozmeny or not orokolhet(kerdes):
        return ismert[:MAX_UTCA], ismeretlen, False
    for e in reversed(elozmeny[-ELOZMENY_MELYSEG:]):
        korabbi, _ = kozterulet.talal(str(e.get("kerdes", ""))[:1000])
        if korabbi:
            return list({t["nev"]: t for t in map(osszevon, korabbi)}.values())[:MAX_UTCA], [], True
    return [], [], False


def fokusz(kerdes: str, utcak_: list[dict]) -> tuple[str, list[str]]:
    """(„altalanos” | „tema” | „mellekes”, a témájukkal illő források azonosítói)."""
    k = kulcs(kerdes)
    illo = [f.azon for f in FORRASOK if f.tema and f.tema.search(k)]
    if ALTALANOS.search(k) and not illo:  # „Mit tudsz a … utcáról?”; de „Mit tudsz a … utca parkolásáról?” témakérdés
        return "altalanos", illo
    nevszavak = {w for t in utcak_ for w in kulcs(t["nev"]).split()}
    maradek = [w for w in re.findall(r"\w+", k) if w not in nevszavak and w not in _KITOLTO and len(w) > 2
               and not any(w.startswith(n[:5]) for n in nevszavak if len(n) >= 5)]  # ragozott alak: „utcarol”, „teren”
    if not illo and len(maradek) <= 1:
        return "altalanos", illo  # szinte csak az utca neve („Tavasz utca?”, „És a Bogdányi út?”)
    return ("tema" if illo else "mellekes"), illo


# --- az utcalap összeállítása ------------------------------------------------------------------------------------------

@dataclass
class Utcalap:
    utcak: list[dict]
    ismeretlen: list[str]
    orokolt: bool
    fokusz: str
    illo: list[str]
    blokkok: list[dict]  # [{tipus, szoveg, forras}] – mindegyik külön <dokumentum> a modell előtt

    @property
    def altalanos(self) -> bool:
        return bool(self.utcak) and self.fokusz == "altalanos"


def _lefedettseg(utcak_: list[dict], allapot: dict[str, str]) -> str:
    nevek = ", ".join(t["nev"] for t in utcak_)
    oldalak = ", ".join(oldal_url(t) for t in utcak_ if oldal_slug(t))
    return (f"Utcalap: {nevek}. Ellenőrzött források: "
            + "; ".join(f"{f.cim}: {allapot[f.azon]}" for f in FORRASOK) + "."
            + (f" Minden adat egy helyen, a közterület oldalán: {oldalak}" if oldalak else ""))


def osszeallit(kerdes: str, elozmeny: list[dict] | None = None, ma: datetime.date | None = None) -> Utcalap:
    """Az utcalap blokkjai a kérdéshez (üres lista, ha nincs közterület és témába vágó általános adat sem)."""
    ma = ma or datetime.datetime.now(TZ).date()
    ismert, ismeretlen, orokolt = utcak(kerdes, elozmeny)
    fok, illo = fokusz(kerdes, ismert)
    k = Kornyezet(kerdes, ma, ismert)
    blokkok: list[dict] = []
    if not ismert:
        for f in FORRASOK:  # utca nélkül: a témába vágó általános adat (pl. lomtalanítás, hulladékudvar)
            if f.utca_nelkul and f.azon in illo and (szoveg := f.utca_nelkul(k)):
                blokkok.append({"tipus": f.utca_nelkul_tipus or f.cim, "szoveg": _vag(szoveg), "forras": f.hivatkozas([], k)})
        if ismeretlen:
            blokkok.insert(0, {"tipus": "közterület-adat", "szoveg": "\n".join(kozterulet.ismeretlen_sor(n) for n in ismeretlen),
                               "forras": _hivatkozas("kozteruletek", "kozterulet", "Szentendrei közterületek – OpenStreetMap-"
                                                     "adatok és a város közterület-jegyzéke", kozterulet.ADAT_URL)})
        return Utcalap(ismert, ismeretlen, orokolt, fok, illo, blokkok)

    allapot: dict[str, str] = {}
    tartalom: list[tuple[Forras, str]] = []
    for f in FORRASOK:
        rovidek = [s for t in ismert if (s := f.rovid(t, k))]
        if not rovidek:
            allapot[f.azon] = "nincs adat erről a közterületről"
            continue
        if f.azon == "kozterulet" or fok == "altalanos":
            szoveg = "\n".join(f"- {s}" for s in rovidek) + (f"\n{f.megjegyzes}" if f.megjegyzes else "")
            allapot[f.azon] = "van adat, röviden lent"
            if fok != "altalanos" and f.reszletes and f.azon in illo:
                szoveg, allapot[f.azon] = f.reszletes(ismert, k), "van adat, részletesen lent"
        elif f.azon in illo:
            szoveg = f.reszletes(ismert, k) if f.reszletes else "\n".join(f"- {s}" for s in rovidek)
            allapot[f.azon] = "van adat, részletesen lent"
        else:
            allapot[f.azon] = "van adat, de nem küldtük el, mert a kérdés nem erről szól"
            continue
        tartalom.append((f, szoveg))
    for f, szoveg in tartalom:
        if f.azon == "kozterulet":
            szoveg = _lefedettseg(ismert, allapot) + ("\n(Az utcát a beszélgetés korábbi kérdéséből vettük: a mostani "
                                                      "kérdésben nincs utcanév.)" if orokolt else "") + "\n" + szoveg
            szoveg += "".join(f"\n{kozterulet.ismeretlen_sor(n)}" for n in ismeretlen)
        blokkok.append({"tipus": f"utcalap – {f.cim}", "szoveg": _vag(szoveg), "forras": f.hivatkozas(ismert, k)})
    return Utcalap(ismert, ismeretlen, orokolt, fok, illo, blokkok)


def osszefoglalo(lap: Utcalap) -> dict:
    """Naplóhoz és az összevető szkripthez: mit döntött az utcalap (szöveg nélkül)."""
    return {"utcak": [t["nev"] for t in lap.utcak], "orokolt": lap.orokolt, "fokusz": lap.fokusz,
            "illo": lap.illo, "blokkok": [b["tipus"] for b in lap.blokkok]}


if __name__ == "__main__":  # próba: python -m api.utcalap "Mit tudsz a Tavasz utcáról?"
    import sys
    lap = osszeallit(" ".join(sys.argv[1:]) or "Mit tudsz a Tavasz utcáról?")
    print(json.dumps(osszefoglalo(lap), ensure_ascii=False))
    for b in lap.blokkok:
        print(f"\n<{b['tipus']}> ({b['forras']['url']})\n{b['szoveg']}")
