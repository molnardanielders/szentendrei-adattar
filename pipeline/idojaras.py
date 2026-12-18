# SPDX-License-Identifier: EUPL-1.2
"""Időjárás Szentendrén: előrejelzés az Open-Meteóból, figyelmeztetés a HungaroMet nyílt adattárából.

A szentendrei-idojaras.timer 15 percenként futtatja: python -m pipeline.idojaras
Kimenet: <adattár>/api/v1/idojaras.json (nem kerül a gitbe: percről percre változik, a napi adat-commitot ne zavarja).

Források és feltételek (2026-12-18):
- Előrejelzés: Open-Meteo (https://open-meteo.com), CC BY 4.0; nem kereskedelmi használatra ingyenes, napi 10 000
  kérés alatt. Futásonként egyetlen kérés (napi 96).
- Figyelmeztetés: HungaroMet Nonprofit Zrt., Meteorológiai Adattár (https://odp.met.hu). A feltételek szerint a
  figyelmeztető előrejelzést és a riasztást csak VÁLTOZTATÁS NÉLKÜL közölhetjük, a forrás megnevezésével:
  „Adatbázis: Meteorológiai Adattár, HungaroMet Nonprofit Zrt.” Ezért a jelenség nevét, a fokozatot és a szöveges
  előrejelzést szó szerint adjuk tovább, átfogalmazás nélkül.
  - wahx: riasztás a következő 3 órára, járási szinten (Szentendrei járás: 1314)
  - wbhx / wchx: megyei figyelmeztető előrejelzés mára / holnapra (Pest megye)
  - iRhh/txt: szöveges figyelmeztető előrejelzés az egész országra
  Az adattárban nincs „legfrissebb” fájl: a mappalistából a legnagyobb időbélyegű nevet vesszük, és csak akkor töltjük
  le, ha új. Egy aktív figyelmeztetés XML-szerkezetét még nem láttuk (2026-12-18-án sehol nem volt érvényben), ezért
  az értelmezés óvatos: ha a fájl szerint van figyelmeztetés (leveloverone=yes), de a mi területünkre nem tudjuk
  kiolvasni, az oldal ezt mondja meg és a HungaroMet oldalára mutat, nekünk pedig levél megy, hogy igazítsunk.

Riasztás (pipeline.riasztas): ha egy forrás egy óránál tovább nem válaszol, egyszer levél megy; amikor helyreáll,
még egy. A napi futás forrásfigyelője is jelzi, ha a kiesés még tart (napi_ellenorzes).
"""
import datetime
import io
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

from .common import DATA, SITE_API, http_get, log, read_json, setup_logging, write_json

TZ = ZoneInfo("Europe/Budapest")
MAPPA = DATA / "idojaras"
ALLAPOT = MAPPA / "allapot.json"
KIMENET = SITE_API / "idojaras.json"

HELY = {"nev": "Szentendre", "lat": 47.6694, "lon": 19.0757}  # a Fő tér környéke
OPEN_METEO = ("https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
              "&current=temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,"
              "wind_speed_10m,wind_direction_10m,wind_gusts_10m,pressure_msl,is_day"
              "&hourly=temperature_2m,precipitation_probability,precipitation,weather_code,is_day"
              "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,"
              "sunrise,sunset,wind_speed_10m_max&timezone=Europe%2FBudapest&forecast_days=7")
OPEN_METEO_OLDAL = "https://open-meteo.com/"
ODP = "https://odp.met.hu/weather/warnings/"
HUNGAROMET_OLDAL = "https://www.met.hu/idojaras/veszelyjelzes/"
HIVATKOZAS = "Adatbázis: Meteorológiai Adattár, HungaroMet Nonprofit Zrt."
JARAS_KOD, JARAS_NEV = "1314", "Szentendrei járás"
MEGYE_NEV = "Pest"
FIGYELMEZTETES_MAPPAK = {"riasztas": "wahx", "ma": "wbhx", "holnap": "wchx"}
SZOVEGES_MAPPA = "iRhh/txt"
KIESES_TURELEM = datetime.timedelta(hours=1)
ORAK = 24

# WMO időjáráskód → (ikon, leírás). Ikonok: derult, reszben, borult, kod, eso, ho, zivatar (+ éjjel: derult-ejjel,
# felhos-ejjel). A leírások a WMO 4677-es kódtábla Open-Meteo által használt részhalmazának magyar megfelelői.
WMO = {
    0: ("derult", "Derült"), 1: ("derult", "Többnyire derült"), 2: ("reszben", "Részben felhős"), 3: ("borult", "Borult"),
    45: ("kod", "Köd"), 48: ("kod", "Zúzmarás köd"),
    51: ("eso", "Gyenge szitálás"), 53: ("eso", "Szitálás"), 55: ("eso", "Erős szitálás"),
    56: ("eso", "Ónos szitálás"), 57: ("eso", "Erős ónos szitálás"),
    61: ("eso", "Gyenge eső"), 63: ("eso", "Eső"), 65: ("eso", "Erős eső"),
    66: ("eso", "Ónos eső"), 67: ("eso", "Erős ónos eső"),
    71: ("ho", "Gyenge havazás"), 73: ("ho", "Havazás"), 75: ("ho", "Erős havazás"), 77: ("ho", "Hószemcse"),
    80: ("eso", "Gyenge zápor"), 81: ("eso", "Zápor"), 82: ("eso", "Heves zápor"),
    85: ("ho", "Hózápor"), 86: ("ho", "Erős hózápor"),
    95: ("zivatar", "Zivatar"), 96: ("zivatar", "Zivatar jégesővel"), 99: ("zivatar", "Zivatar erős jégesővel"),
}
EJJEL = {"derult": "derult-ejjel", "reszben": "felhos-ejjel"}
SZELIRANY = ["északi", "északkeleti", "keleti", "délkeleti", "déli", "délnyugati", "nyugati", "északnyugati"]
# A HungaroMet fokozatai (a veszélyjelző rendszer leírása szerint: citrom, narancs, piros)
FOKOZAT = {"1": "citromsárga (1. fokozat)", "2": "narancs (2. fokozat)", "3": "piros (3. fokozat)"}


def most() -> datetime.datetime:
    return datetime.datetime.now(TZ)


# --- Előrejelzés ---

def ikon_leiras(kod, nappal: bool = True) -> tuple[str, str]:
    ikon, leiras = WMO.get(int(kod) if kod is not None else -1, ("borult", "Nincs adat"))
    return (ikon if nappal else EJJEL.get(ikon, ikon)), leiras


def szelirany(fok) -> str:
    return "" if fok is None else SZELIRANY[int((float(fok) % 360 + 22.5) // 45) % 8]


def _kerek(x, n=0):
    return None if x is None else (round(x) if n == 0 else round(x, n))


def elorejelzes_feldolgoz(om: dict, ido: datetime.datetime) -> dict:
    """Az Open-Meteo válaszából: most, a következő 24 óra és a 7 nap. Az idők budapesti helyi idők."""
    c = om["current"]
    nappal = bool(c.get("is_day", 1))
    ikon, leiras = ikon_leiras(c.get("weather_code"), nappal)
    most_adat = {
        "ido": c["time"], "hom": _kerek(c.get("temperature_2m"), 1), "hoerzet": _kerek(c.get("apparent_temperature"), 1),
        "paratartalom": c.get("relative_humidity_2m"), "csapadek_mm": c.get("precipitation"),
        "szel_kmh": _kerek(c.get("wind_speed_10m")), "szellokes_kmh": _kerek(c.get("wind_gusts_10m")),
        "szelirany_fok": c.get("wind_direction_10m"), "szelirany": szelirany(c.get("wind_direction_10m")),
        "legnyomas_hpa": _kerek(c.get("pressure_msl")), "kod": c.get("weather_code"), "ikon": ikon, "leiras": leiras,
        "nappal": nappal,
    }
    h = om["hourly"]
    kezdo = ido.strftime("%Y-%m-%dT%H:00")
    idx = next((i for i, t in enumerate(h["time"]) if t >= kezdo), 0)
    orak = []
    for i in range(idx, min(idx + ORAK, len(h["time"]))):
        ik, le = ikon_leiras(h["weather_code"][i], bool(h["is_day"][i]))
        orak.append({"ido": h["time"][i], "hom": _kerek(h["temperature_2m"][i]), "csap_esely": h["precipitation_probability"][i],
                     "csapadek_mm": h["precipitation"][i], "kod": h["weather_code"][i], "ikon": ik, "leiras": le})
    d = om["daily"]
    napok = []
    for i, nap in enumerate(d["time"]):
        ik, le = ikon_leiras(d["weather_code"][i], True)
        napok.append({"datum": nap, "kod": d["weather_code"][i], "ikon": ik, "leiras": le,
                      "min": _kerek(d["temperature_2m_min"][i]), "max": _kerek(d["temperature_2m_max"][i]),
                      "csapadek_mm": _kerek(d["precipitation_sum"][i], 1), "csap_esely": d["precipitation_probability_max"][i],
                      "szel_max_kmh": _kerek(d["wind_speed_10m_max"][i]),
                      "napkelte": d["sunrise"][i][11:16], "napnyugta": d["sunset"][i][11:16]})
    return {"most": most_adat, "orak": orak, "napok": napok,
            "modell_hely": {"lat": om.get("latitude"), "lon": om.get("longitude"), "magassag_m": om.get("elevation")}}


# --- Figyelmeztetés (HungaroMet) ---

def legujabb_fajl(lista_html: str, elotag: str, kiterjesztes: str) -> str | None:
    """A mappalistából a legfrissebb fájl neve (a nevében az időbélyeg: elotagÉÉÉÉHHNN_ÓÓPP)."""
    nevek = re.findall(rf"({re.escape(elotag)}\d{{8}}_\d{{4}}\.{re.escape(kiterjesztes)})", lista_html)
    return max(nevek) if nevek else None


def zipbol(tartalom: bytes) -> bytes:
    with zipfile.ZipFile(io.BytesIO(tartalom)) as z:
        nevek = [n for n in z.namelist() if not n.endswith("/")]
        if len(nevek) != 1 or z.getinfo(nevek[0]).file_size > 2_000_000:
            raise ValueError(f"Váratlan ZIP-tartalom: {nevek}")
        return z.read(nevek[0])


def _szoveg(b: bytes) -> str:
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("iso-8859-2")


def figyelmeztetes_ertelmez(xml: bytes, terulet_kodok: set[str], terulet_nev: str) -> dict:
    """Egy HungaroMet figyelmeztetés-XML: érinti-e a területet, és milyen jelenséggel, milyen fokozattal.

    allapot: "nincs" (a fájl szerint sehol nincs a küszöböt elérő jelenség, vagy a területünk nem érintett),
    "van" (kiolvastuk a jelenséget a területünkre), "ismeretlen" (van figyelmeztetés az országban, de a fájl szerkezetéből
    nem tudjuk biztosan megmondani, érinti-e a területet – ilyenkor a HungaroMet oldalára irányítunk)."""
    gyoker = ET.fromstring(xml)
    kiadva = (gyoker.findtext("issued") or "").strip()
    nevek = {e.get("code"): (e.text or "").strip() for e in gyoker.iter("eventtype")}
    tobb_mint_egy = (gyoker.findtext("leveloverone") or "").strip().lower() == "yes"
    alap = {"kiadva": kiadva, "megjegyzes": (gyoker.findtext("note") or "").strip(), "terulet": terulet_nev,
            "azonosito": (gyoker.findtext("identifier") or "").strip(), "esemenyek": []}

    def sajat(el) -> bool:
        kod = el.get("code") or el.get("area") or el.get("areacode") or ""
        return kod in terulet_kodok or any(k and (el.text or "").strip().startswith(k) for k in terulet_kodok if not k.isdigit())

    esemenyek = []
    for el in gyoker.iter():
        if el.tag in ("eventtypes", "eventtype", "msgImages", "msgImg"):
            continue
        if not sajat(el):
            continue
        # A területhez tartozó jelenség lehet attribútum (event/level) vagy gyermekelem; mindkettőt nézzük.
        jeloltek = [el, *list(el)]
        for j in jeloltek:
            kod = j.get("event") or j.get("eventtype") or (j.get("code") if j is not el else None)
            szint = j.get("level") or j.get("lvl") or j.get("degree")
            if kod and kod in nevek and szint and szint != "0":
                esemenyek.append({"jelenseg": nevek[kod], "kod": kod, "fokozat": szint,
                                  "fokozat_nev": FOKOZAT.get(szint, f"{szint}. fokozat")})
    if esemenyek:
        return {**alap, "allapot": "van", "esemenyek": esemenyek}
    if not tobb_mint_egy:
        return {**alap, "allapot": "nincs"}
    return {**alap, "allapot": "ismeretlen"}


def szoveges_ertelmez(b: bytes) -> dict:
    """A szöveges figyelmeztető előrejelzés szó szerint, bekezdésekre bontva (változtatás nélkül)."""
    sorok = [s.rstrip() for s in _szoveg(b).replace("\r\n", "\n").split("\n")]
    bekezdesek, akt = [], []
    for s in sorok:
        if s.strip():
            akt.append(s.strip())
        elif akt:
            bekezdesek.append(akt)
            akt = []
    if akt:
        bekezdesek.append(akt)
    return {"bekezdesek": bekezdesek}


def hungaromet_frissites(allapot: dict, letolto=http_get) -> tuple[dict, list[str]]:
    """Letölti a figyelmeztetések legfrissebb fájljait (csak ha újak), és visszaadja az értelmezést.
    Visszaad: (figyelmeztetés-adat, új „ismeretlen szerkezet” események a riasztáshoz)."""
    fajlok = allapot.setdefault("fajlok", {})
    tarolt = allapot.setdefault("figyelmeztetes", {})
    uj_ismeretlen = []
    for kulcs, mappa in FIGYELMEZTETES_MAPPAK.items():
        nev = legujabb_fajl(letolto(ODP + mappa + "/", timeout=30).text, mappa, "xml.zip")
        if not nev:
            raise ValueError(f"Üres vagy megváltozott mappalista: {ODP}{mappa}/")
        if fajlok.get(kulcs) != nev or kulcs not in tarolt:
            xml = zipbol(letolto(ODP + mappa + "/" + nev, timeout=30).content)
            if kulcs == "riasztas":
                e = figyelmeztetes_ertelmez(xml, {JARAS_KOD}, JARAS_NEV)
            else:
                e = figyelmeztetes_ertelmez(xml, {"13", MEGYE_NEV}, f"{MEGYE_NEV} megye")
            e["fajl"] = ODP + mappa + "/" + nev
            jelezve = allapot.setdefault("ismeretlen_jelezve", {})
            if e["allapot"] == "ismeretlen" and not jelezve.get(kulcs):  # fajtánként egyszer szólunk, amíg nem igazítunk
                jelezve[kulcs] = nev
                uj_ismeretlen.append(f"{kulcs}: {e['fajl']}")
            if e["allapot"] == "ismeretlen":
                MAPPA.mkdir(parents=True, exist_ok=True)
                (MAPPA / f"ismeretlen-{nev.removesuffix('.zip')}").write_bytes(xml)  # a szerkezet megismeréséhez
            tarolt[kulcs], fajlok[kulcs] = e, nev
    nev = legujabb_fajl(letolto(ODP + SZOVEGES_MAPPA + "/", timeout=30).text, "iRhh", "txt.zip")
    if nev and (fajlok.get("szoveges") != nev or "szoveges" not in tarolt):
        sz = szoveges_ertelmez(zipbol(letolto(ODP + SZOVEGES_MAPPA + "/" + nev, timeout=30).content))
        sz["fajl"] = ODP + SZOVEGES_MAPPA + "/" + nev
        tarolt["szoveges"], fajlok["szoveges"] = sz, nev
    return dict(tarolt), uj_ismeretlen


# --- Kiesésfigyelés és riasztás ---

def forras_eredmeny(allapot: dict, forras: str, hiba: str | None, ido: datetime.datetime) -> str | None:
    """Rögzíti egy forrás sikerét vagy hibáját. Visszaad: kiküldendő levél tárgya és szövege („tárgy\\nszöveg”), vagy None.
    Egy óránál hosszabb kiesésről egy levél megy, a helyreállásról még egy."""
    f = allapot.setdefault("forrasok", {}).setdefault(forras, {})
    iso = ido.isoformat(timespec="minutes")
    if hiba is None:
        level = None
        if f.get("riasztva"):
            level = (f"[szentendrei.hu] Időjárás: helyreállt a(z) {forras} forrás\n"
                     f"A(z) {forras} {f.get('hiba_ota')} óta nem válaszolt; {iso}-kor újra rendben.")
        f.update({"utolso_siker": iso, "hiba_ota": None, "hiba": None, "riasztva": False})
        return level
    f["hiba"] = hiba
    if not f.get("hiba_ota"):
        f["hiba_ota"] = iso
    kezdet = datetime.datetime.fromisoformat(f["hiba_ota"])
    if ido - kezdet >= KIESES_TURELEM and not f.get("riasztva"):
        f["riasztva"] = True
        return (f"[szentendrei.hu] Időjárás: a(z) {forras} forrás {f['hiba_ota']} óta nem válaszol\n"
                f"Utolsó hiba: {hiba}\nUtolsó sikeres letöltés: {f.get('utolso_siker') or 'még nem volt'}.\n"
                f"Az időjárás-oldal addig a legutóbbi adatot mutatja, a korát jelezve.")
    return None


def napi_ellenorzes(ido: datetime.datetime | None = None) -> dict:
    """A napi futás forrásfigyelőjének: a még tartó kiesések gondként, és hogy fut-e egyáltalán az időzítő."""
    ido = ido or most()
    allapot = read_json(ALLAPOT, {}) or {}
    gondok = {}
    for forras, f in (allapot.get("forrasok") or {}).items():
        if f.get("hiba_ota"):
            gondok[f"idojaras:{forras}"] = (f"Időjárás-oldal: a(z) {forras} {f['hiba_ota']} óta nem válaszol "
                                           f"({f.get('hiba')}). Az oldal a legutóbbi adatot mutatja.")
    utolso = allapot.get("utolso_futas")
    if not utolso or ido - datetime.datetime.fromisoformat(utolso) > datetime.timedelta(hours=3):
        gondok["idojaras:idozito"] = (f"Időjárás-oldal: a gyűjtő {utolso or 'még soha'} óta nem futott. Fut a "
                                      f"szentendrei-idojaras.timer? (systemctl list-timers 'szentendrei-*')")
    return {"gondok": gondok, "esemenyek": []}


# --- A futás ---

def run(ido: datetime.datetime | None = None, letolto=http_get, kuldo=None) -> dict:
    ido = ido or most()
    if kuldo is None:
        from .riasztas import kuld as kuldo
    allapot = read_json(ALLAPOT, {}) or {}
    elozo = read_json(KIMENET, {}) or {}
    levelek = []

    elorejelzes = elozo.get("elorejelzes")
    try:
        om = letolto(OPEN_METEO.format(**HELY), timeout=30).json()
        elorejelzes = {**elorejelzes_feldolgoz(om, ido), "frissitve": ido.isoformat(timespec="minutes")}
        hiba = None
    except Exception as e:  # noqa: BLE001 – a hiba ne vigye el a figyelmeztetéseket
        log.error("Időjárás, Open-Meteo: %s", e)
        hiba = str(e)[:300]
    levelek.append(forras_eredmeny(allapot, "Open-Meteo", hiba, ido))

    figyelmeztetes = elozo.get("figyelmeztetes")
    try:
        fig, ismeretlen = hungaromet_frissites(allapot, letolto)
        figyelmeztetes = {**fig, "frissitve": ido.isoformat(timespec="minutes"), "hivatkozas": HIVATKOZAS,
                          "oldal": HUNGAROMET_OLDAL}
        for i in ismeretlen:
            levelek.append(f"[szentendrei.hu] Időjárás: figyelmeztetés ismeretlen szerkezettel\n"
                           f"A HungaroMet figyelmeztetést adott ki, de a fájlból nem tudtuk kiolvasni, érinti-e a mi "
                           f"területünket ({i}). Az oldal most a HungaroMet oldalára irányít. A fájl másolata: "
                           f"{MAPPA}/ismeretlen-*.xml – az értelmezőt (pipeline/idojaras.py) ehhez kell igazítani.")
        hiba = None
    except Exception as e:  # noqa: BLE001
        log.error("Időjárás, HungaroMet: %s", e)
        hiba = str(e)[:300]
    levelek.append(forras_eredmeny(allapot, "HungaroMet", hiba, ido))

    allapot["utolso_futas"] = ido.isoformat(timespec="minutes")
    MAPPA.mkdir(parents=True, exist_ok=True)
    write_json(ALLAPOT, allapot)
    if elorejelzes or figyelmeztetes:
        write_json(KIMENET, {
            "hely": HELY, "frissitve": ido.isoformat(timespec="minutes"),
            "elorejelzes": elorejelzes, "figyelmeztetes": figyelmeztetes,
            "forrasok": {
                "elorejelzes": {"nev": "Open-Meteo", "url": OPEN_METEO_OLDAL, "licenc": "CC BY 4.0"},
                "figyelmeztetes": {"nev": "HungaroMet Nonprofit Zrt.", "url": HUNGAROMET_OLDAL, "hivatkozas": HIVATKOZAS},
            },
            "megjegyzes": "Az előrejelzés 15 percenként frissül (a modellek maguk 1–6 óránként). A figyelmeztetéseket a "
                          "HungaroMet változtatás nélkül közölt adataiból vesszük; vitás esetben a HungaroMet oldala "
                          "a mérvadó.",
        })
    for level in filter(None, levelek):
        targy, _, szoveg = level.partition("\n")
        kuldo(targy, szoveg, "szentendrei.hu időjárás-figyelő")
    return {"elorejelzes": bool(elorejelzes), "figyelmeztetes": bool(figyelmeztetes),
            "levelek": len([x for x in levelek if x])}


if __name__ == "__main__":
    setup_logging()
    print(json.dumps(run(), ensure_ascii=False, indent=2))
