# SPDX-License-Identifier: EUPL-1.2
"""A HÉV-oldal adatai: a H5-ös HÉV szentendrei indulásai (és Budapestről a Szentendre felé indulók), a forgalmi
hírek és a város HÉV-ről szóló döntései.

Források (mind naponta, gépi úton):
  - menetrend: a BKK nyilvános GTFS-menetrendje (https://bkk.hu/gtfs/budapest_gtfs.zip; a HÉV-et a MÁV üzemelteti,
    de a BKK adatbázisában benne van). A ~70 MB-os fájlt csak akkor töltjük le, ha megváltozott (ETag), és csak a H5
    adatait őrizzük meg belőle (data/kozlekedes/h5.json);
  - hírek: a BKK forgalmi hírei (weboldal), a MÁVINFORM RSS-e és a város hírei, a H5-re és a szentendrei HÉV-re szűrve;
    ha a cím megnevezi az esemény napját („december 12-én”, „január 5–9.”), a hír a nap elmúltával lekerül;
  - döntések: a saját adattárunk, a HÉV-et a címében említő rendeletek, határozatok és ülésanyagok.

Nincs csendes kihagyás: ha egy forrás nem érhető el vagy a szerkezete megváltozott, a reggeli levél szól, és az előző
adat marad; ha a menetrend néhány napon belül lejár (a GTFS érvényessége véges), az is riasztás.

Kimenet: <adattár>/api/v1/hev.json (a weboldal /hev lapja ebből rajzol).
Futtatás kézzel: python -m pipeline.kozlekedes
"""
import csv
import datetime
import io
import json
import re
import sqlite3
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

from .common import DATA, DB_PATH, SITE_API, UA, ellenorzes_rogzit, http_get, log, read_json, setup_logging, write_json

GTFS_URL = "https://go.bkk.hu/api/static/v1/public-gtfs/budapest_gtfs.zip"
GTFS_OLDAL = "https://bkk.hu/bkk-partnerek/egyeb/gtfs-menetrendi-adatok-programozoknak/"
BKK_HIREK = "https://bkk.hu/menetrend-utazastervezes/forgalmi-hirek/"
MAVINFORM_RSS = "https://www.mavcsoport.hu/mavinform/rss.xml"
VAROS_HIREK = "https://szentendre.hu/hirek"
JARAT = "H5"
ALLOMASOK = ["Szentendre", "Pannóniatelep"]          # a H5 szentendrei megállói
# Szentendre felé a vonal minden megállójáról mutatjuk az indulásokat (2026-12-29), de csak a Szentendréig közlekedő
# meneteket: a Békásmegyerig járók nem visznek Szentendrére. A megállók sorrendje a vonal sorrendje (vonal_sorrend).
KOTELEZO_ALLOMASOK = ALLOMASOK + ["Batthyány tér"]   # ha ezek eltűnnek a menetrendből, a reggeli levél szól
NAPOK_ELORE = 8                                      # ennyi napra adjuk ki az indulásokat (ma + 7)
LEJARAT_FIGYELMEZTETES = 10                          # ha a menetrend ennyi napon belül lejár: riasztás
HIR_MINTA = re.compile(r"\bH5\b|szentendrei HÉV|HÉV.*Szentendr|Szentendr.*HÉV", re.I)
HIR_NAPOK = 45
HONAPOK = {n: i for i, n in enumerate(["január", "február", "március", "április", "május", "június", "július",
                                       "augusztus", "szeptember", "október", "november", "december"], 1)}
# „december 12-én”, „december 12.”, „január 5–9.”, „január 5-től 9-ig”, „március 3. és 4.”
NAP_MINTA = re.compile(r"\b(" + "|".join(HONAPOK) + r")\s+(\d{1,2})\.?(-[a-zéáóöőúüű]+)?"
                       r"(?:\s*(?:[-–]|és|,)\s*(\d{1,2})\.?(?:-[a-zéáóöőúüű]+)?|\s+(\d{1,2})-ig)?", re.I)

MAPPA = DATA / "kozlekedes"
H5_FAJL = MAPPA / "h5.json"
HIR_FAJL = MAPPA / "hirek.json"
KIMENET = SITE_API / "hev.json"
TZ = ZoneInfo("Europe/Budapest")


# --- Menetrend (GTFS) ---

def _csv(z: zipfile.ZipFile, nev: str):
    return csv.DictReader(io.TextIOWrapper(z.open(nev), encoding="utf-8-sig"))


def gtfs_kivonat(zip_utvonal, jarat: str = JARAT) -> dict:
    """A GTFS-ből csak egy járat adatai: megállók, menetek (megállósorrenddel) és a közlekedési napok."""
    with zipfile.ZipFile(zip_utvonal) as z:
        feed = next(_csv(z, "feed_info.txt"), {})
        if not any(r["route_id"] == jarat or r["route_short_name"] == jarat for r in _csv(z, "routes.txt")):
            raise ValueError(f"a(z) {jarat} járat nincs a menetrendben")
        trips = {r["trip_id"]: {"szolg": r["service_id"], "cel": r["trip_headsign"], "irany": r["direction_id"]}
                 for r in _csv(z, "trips.txt") if r["route_id"] == jarat}
        szolg = {t["szolg"] for t in trips.values()}
        napok = defaultdict(set)
        if "calendar.txt" in z.namelist():
            het = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
            for r in _csv(z, "calendar.txt"):
                if r["service_id"] in szolg:
                    d = datetime.date.fromisoformat(f"{r['start_date'][:4]}-{r['start_date'][4:6]}-{r['start_date'][6:]}")
                    v = datetime.date.fromisoformat(f"{r['end_date'][:4]}-{r['end_date'][4:6]}-{r['end_date'][6:]}")
                    while d <= v:
                        if r[het[d.weekday()]] == "1":
                            napok[r["service_id"]].add(d.strftime("%Y%m%d"))
                        d += datetime.timedelta(days=1)
        for r in _csv(z, "calendar_dates.txt"):
            if r["service_id"] in szolg:
                (napok[r["service_id"]].add if r["exception_type"] == "1" else napok[r["service_id"]].discard)(r["date"])
        megallok_id = set()
        menetek = defaultdict(list)
        with z.open("stop_times.txt") as f:
            olvaso = csv.reader(io.TextIOWrapper(f, encoding="utf-8-sig"))
            fej = next(olvaso)
            i_t, i_s, i_d, i_q = (fej.index(k) for k in ("trip_id", "stop_id", "departure_time", "stop_sequence"))
            for r in olvaso:
                if r[i_t] in trips:
                    menetek[r[i_t]].append((int(r[i_q]), r[i_s], r[i_d][:5]))
                    megallok_id.add(r[i_s])
        megallok = {r["stop_id"]: {"nev": r["stop_name"], "lat": float(r["stop_lat"]), "lon": float(r["stop_lon"])}
                    for r in _csv(z, "stops.txt") if r["stop_id"] in megallok_id}
    return {
        "verzio": feed.get("feed_version", ""), "ervenyes_tol": feed.get("feed_start_date", ""),
        "ervenyes_ig": feed.get("feed_end_date", ""),
        "megallok": megallok,
        "menetek": {t: {**trips[t], "megallok": [(s, d) for _, s, d in sorted(m)]} for t, m in menetek.items()},
        "napok": {s: sorted(d) for s, d in napok.items()},
    }


def indulasok(kivonat: dict, nap: datetime.date) -> dict:
    """Egy nap indulásai: {megálló: {irány: [{"ido", "cel"}]}} időrendben. A szentendrei megállókból mindkét irány,
    a vonal többi megállójáról csak a Szentendréig közlekedő, Szentendre felé induló menetek.

    Irány: „Budapest felé” (a végállomás felé haladó menetek, a cél a GTFS szerinti), illetve „Szentendre felé”.
    A végállomásra (Szentendre) érkező menet ott nem indulás."""
    kulcs = nap.strftime("%Y%m%d")
    ki = defaultdict(lambda: defaultdict(list))
    for a in ALLOMASOK:
        ki[a]
    for m in kivonat["menetek"].values():
        if kulcs not in kivonat["napok"].get(m["szolg"], ()):
            continue
        nevek = [kivonat["megallok"][s]["nev"] for s, _ in m["megallok"]]
        for i, (s, ido) in enumerate(m["megallok"]):
            nev = nevek[i]
            if i == len(nevek) - 1:                        # az utolsó megálló érkezés, nem indulás
                continue
            irany = "Szentendre felé" if nevek[-1] == "Szentendre" else "Budapest felé"
            if nev not in ALLOMASOK and irany != "Szentendre felé":
                continue                                   # budapesti megállóból csak a Szentendréig járók
            ki[nev][irany].append({"ido": ido, "cel": m["cel"] or nevek[-1]})
    return {a: {ir: sorted(l, key=lambda x: x["ido"]) for ir, l in sorted(iranyok.items())} for a, iranyok in ki.items()}


def vonal_sorrend(kivonat: dict) -> list[str]:
    """A megállók neve a vonal sorrendjében, Budapesttől Szentendréig (a leghosszabb Szentendre felé tartó menet
    szerint)."""
    menetek = [[kivonat["megallok"][s]["nev"] for s, _ in m["megallok"]] for m in kivonat["menetek"].values()]
    fele = [m for m in menetek if m and m[-1] == "Szentendre"]
    return max(fele or menetek or [[]], key=len)


def _napi_menetek(kivonat: dict) -> dict[str, list]:
    """{nap (ÉÉÉÉHHNN): a nap menetei tartalom szerint (megállók és idők) rendezve}: a menetazonosítók változatonként
    mások lehetnek, ezért a tartalmat vetjük össze."""
    napok = defaultdict(list)
    for m in kivonat.get("menetek", {}).values():
        tartalom = (m.get("cel") or "", tuple(tuple(x) for x in m["megallok"]))
        for nap in kivonat.get("napok", {}).get(m["szolg"], ()):
            napok[nap].append(tartalom)
    return {n: sorted(l) for n, l in napok.items()}


def valtozott_napok(regi: dict, uj: dict, ma: datetime.date) -> list[str]:
    """Azok a mai vagy későbbi napok, amelyeken a két változat menetrendje eltér (csak a mindkettőben szereplő napok:
    a lejárt és az újonnan hozzáadott napok nem változások)."""
    r, u = _napi_menetek(regi), _napi_menetek(uj)
    tol = ma.strftime("%Y%m%d")
    kozos = {n for n in (set(r) | set(u)) if n >= tol
             and _lefed(regi, n) and _lefed(uj, n)}
    return sorted(n for n in kozos if r.get(n, []) != u.get(n, []))


def _lefed(kivonat: dict, nap: str) -> bool:
    return (kivonat.get("ervenyes_tol") or "0") <= nap <= (kivonat.get("ervenyes_ig") or "9")


def _nap_kiir(nap: str) -> str:
    return f"{nap[:4]}. {nap[4:6]}. {nap[6:8]}." if len(nap) == 8 else nap


def menetrend_frissites(allapot: dict, gondok: dict, esemenyek: list, letolto=None) -> dict | None:
    """Letölti a GTFS-t, ha megváltozott (ETag/Last-Modified), és elmenti a H5 kivonatát. Visszaad: a kivonat."""
    kivonat = read_json(H5_FAJL)
    fej = {"User-Agent": UA}
    if kivonat and allapot.get("etag"):
        fej["If-None-Match"] = allapot["etag"]
    try:
        get = letolto or (lambda url, headers: requests.get(url, headers=headers, timeout=300, stream=True))
        r = get(GTFS_URL, headers=fej)
        if r.status_code == 304:
            return kivonat
        r.raise_for_status()
        MAPPA.mkdir(parents=True, exist_ok=True)
        ideiglenes = MAPPA / "gtfs.zip.tmp"
        with open(ideiglenes, "wb") as f:
            for darab in r.iter_content(1 << 20):
                f.write(darab)
        try:
            uj = gtfs_kivonat(ideiglenes)
        finally:
            ideiglenes.unlink(missing_ok=True)
        if not uj["menetek"]:
            raise ValueError("a menetrendben nincs egyetlen H5-ös menet sem")
        if kivonat and kivonat.get("verzio") != uj["verzio"]:
            # A BKK naponta új változatszámot ad ki akkor is, ha a H5 menetrendje nem változott: csak a tényleges
            # változás (más indulások egy napon, vagy más érvényességi vég) esemény.
            valtozott = valtozott_napok(kivonat, uj, datetime.datetime.now(TZ).date())
            if valtozott:
                esemenyek.append(f"HÉV: megváltozott a H5 menetrendje a BKK adatbázisában {len(valtozott)} napon, "
                                 f"pl. {', '.join(_nap_kiir(n) for n in valtozott[:5])} ({uj['verzio']}).")
            if kivonat.get("ervenyes_ig") and kivonat.get("ervenyes_ig") != uj["ervenyes_ig"]:
                esemenyek.append(f"HÉV: a BKK menetrendjének érvényessége {_nap_kiir(kivonat['ervenyes_ig'])} helyett "
                                 f"{_nap_kiir(uj['ervenyes_ig'])} ({uj['verzio']}).")
        write_json(H5_FAJL, uj, tomor=True)
        allapot["etag"] = r.headers.get("ETag")
        allapot["letoltve"] = datetime.datetime.now(TZ).isoformat(timespec="seconds")
        return uj
    except Exception as e:  # noqa: BLE001 – a régi kivonattal megyünk tovább
        log.warning("HÉV-menetrend: %s", e)
        gondok["hev:menetrend"] = f"HÉV-oldal: a menetrend nem frissült ({e}) – {GTFS_URL}"
        return kivonat


# --- Forgalmi hírek ---

def bkk_hirek(html: str) -> list[dict]:
    leves = BeautifulSoup(html, "html.parser")
    ki = []
    for a in leves.select("a[href]"):
        if not re.search(r"/forgalmi-hirek/[^/]+\.\d+/?$", a["href"]):
            continue
        cim = a.get("aria-label") or _szoveg(a.select_one(".tile-title"))
        datum = _szoveg(a.select_one(".tile-date"))
        m = re.search(r"(\d{4})\.(\d{2})\.(\d{2})", datum)
        if cim and m:
            ki.append({"cim": cim, "datum": f"{m[1]}-{m[2]}-{m[3]}", "url": a["href"], "kiado": "BKK"})
    if not ki:
        raise ValueError("egyetlen hírt sem találok a BKK forgalmi hírek oldalán")
    return ki


def mavinform_hirek(xml: str) -> list[dict]:
    gyoker = ET.fromstring(xml)
    ki = []
    for item in gyoker.iter("item"):
        cim = (item.findtext("title") or "").strip()
        try:
            datum = parsedate_to_datetime(item.findtext("pubDate") or "").astimezone(TZ).date().isoformat()
        except (TypeError, ValueError):
            continue
        ki.append({"cim": cim, "datum": datum, "url": (item.findtext("link") or "").strip(), "kiado": "MÁVINFORM"})
    return ki


def varos_hirek(html: str) -> list[dict]:
    from .ugyintezes import szentendre_hirek
    ki = [{"cim": h["szoveg"], "datum": h["datum"], "url": h["forras"], "kiado": "Szentendre Város"}
          for h in szentendre_hirek(html, ".", datetime.date.today(), 3650)]
    if not ki:
        raise ValueError("egyetlen hírt sem találok a város hírek oldalán")
    return ki


def _szoveg(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el else ""


def hirek_frissites(ma: datetime.date, gondok: dict, letolto=http_get) -> list[dict]:
    """A H5-öt érintő hírek összegyűjtése; a korábban látottakat is megtartjuk (a MÁVINFORM RSS-e csak a legutóbbi
    néhány hírt mutatja), és a HIR_NAPOK-nál régebbieket elengedjük."""
    regi = {h["url"]: h for h in read_json(HIR_FAJL, []) or []}
    for nev, url, feldolgozo in (("BKK", BKK_HIREK, bkk_hirek), ("MÁVINFORM", MAVINFORM_RSS, mavinform_hirek),
                                 ("Szentendre Város", VAROS_HIREK, varos_hirek)):
        try:
            for h in feldolgozo(letolto(url, timeout=60).text):
                if HIR_MINTA.search(h["cim"]):
                    regi.setdefault(h["url"], h)
        except Exception as e:  # noqa: BLE001
            log.warning("HÉV-hírek (%s): %s", nev, e)
            gondok[f"hev:hirek:{nev}"] = f"HÉV-oldal: a(z) {nev} forgalmi hírei nem frissültek ({e}) – {url}"
    hatar = (ma - datetime.timedelta(days=HIR_NAPOK)).isoformat()
    hirek = sorted((h for h in regi.values() if h["datum"] >= hatar), key=lambda h: h["datum"], reverse=True)
    write_json(HIR_FAJL, hirek)
    ki = []
    for h in hirek:                          # az elmúlt eseményről szóló hír nem kerül az oldalra
        vege = esemeny_vege(h["cim"], h["datum"])
        if vege and vege < ma.isoformat():
            continue
        ki.append({**h, "vege": vege} if vege else h)
    return ki


def esemeny_vege(cim: str, megjelent: str) -> str | None:
    """A címben megnevezett esemény utolsó napja (ÉÉÉÉ-HH-NN), vagy None, ha a cím nem nevez meg lezárt napot
    (pl. csak kezdőnapot: „december 12-től”). Az év a megjelenés évéből jön; ha a hónap jóval korábbi, a következő év."""
    pub = datetime.date.fromisoformat(megjelent)
    vegek = []
    for m in NAP_MINTA.finditer(cim):
        honap, nap, rag, nap2 = HONAPOK[m[1].lower()], int(m[2]), (m[3] or "").lower(), m[4] or m[5]
        if nap2:
            nap = int(nap2)
        elif rag in ("-tól", "-től", "-tol", "-tõl"):
            return None                      # nyitott vége: nem tudjuk, meddig tart
        ev = pub.year + (1 if honap < pub.month - 2 else 0)
        try:
            vegek.append(datetime.date(ev, honap, nap))
        except ValueError:
            continue
    return max(vegek).isoformat() if vegek else None


# --- A város döntései (saját adattár) ---

def dontesek(db=None, limit: int = 20) -> list[dict]:
    db = db or DB_PATH
    if not db.exists():
        return []
    with sqlite3.connect(db) as con:
        sorok = con.execute(
            "SELECT id, tipus, datum, cim FROM dokumentum WHERE tipus IN ('rendelet','hatarozat','ulesanyag') "
            "AND (cim LIKE '%HÉV%' OR cim LIKE '%H5%') ORDER BY datum DESC LIMIT ?", (limit,)).fetchall()
    return [{"id": i, "tipus": t, "datum": d, "cim": c, "url": f"/dokumentum/{i}"} for i, t, d, c in sorok]


# --- A futás ---

def run(ma: datetime.date | None = None, letolto=http_get, gtfs_letolto=None) -> dict:
    ma = ma or datetime.datetime.now(TZ).date()
    gondok, esemenyek = {}, []
    allapot = read_json(MAPPA / "allapot.json", {}) or {}
    kivonat = menetrend_frissites(allapot, gondok, esemenyek, gtfs_letolto)
    write_json(MAPPA / "allapot.json", allapot)
    elozo = read_json(KIMENET, {}) or {}

    if kivonat:
        napok = [ma + datetime.timedelta(days=i) for i in range(NAPOK_ELORE)]
        menetrend = {d.isoformat(): indulasok(kivonat, d) for d in napok}
        vege = kivonat.get("ervenyes_ig", "")
        if vege:
            vege_d = datetime.date(int(vege[:4]), int(vege[4:6]), int(vege[6:]))
            if (vege_d - ma).days <= LEJARAT_FIGYELMEZTETES:
                gondok["hev:lejar"] = (f"HÉV-oldal: a BKK menetrend-adatbázisa {vege_d.isoformat()}-ig érvényes, és nem "
                                       f"jelent meg újabb – {GTFS_OLDAL}")
        ures = [d for d, m in menetrend.items() if not any(m[a].get("Budapest felé") for a in ALLOMASOK)]
        if ures:
            gondok["hev:ures"] = f"HÉV-oldal: ezekre a napokra nincs H5-ös indulás a menetrendben: {', '.join(ures)}"
        sorrend = vonal_sorrend(kivonat)
        megallok = {}
        for s in kivonat["megallok"].values():
            megallok.setdefault(s["nev"], {"nev": s["nev"], "lat": s["lat"], "lon": s["lon"],
                                           "budapesti": s["nev"] not in ALLOMASOK})
        hianyzo = [a for a in KOTELEZO_ALLOMASOK if a not in megallok]
        if hianyzo:
            gondok["hev:allomas"] = f"HÉV-oldal: ezek a megállók nincsenek a menetrendben: {', '.join(hianyzo)}"
        menetrend_adat = {"napok": menetrend, "verzio": kivonat.get("verzio"), "ervenyes_ig": vege,
                          "allomasok": [megallok[a] for a in sorrend if a in megallok]}
    else:
        menetrend_adat = elozo.get("menetrend") or {}

    hirek = hirek_frissites(ma, gondok, letolto)
    try:
        dontes = dontesek()
    except sqlite3.Error as e:
        gondok["hev:dontesek"] = f"HÉV-oldal: a döntések listája nem készült el ({e})"
        dontes = elozo.get("dontesek", [])

    write_json(KIMENET, {
        "frissitve": ma.isoformat(), "jarat": JARAT, "menetrend": menetrend_adat, "hirek": hirek, "dontesek": dontes,
        "forrasok": {"menetrend": GTFS_OLDAL, "hirek": [BKK_HIREK, "https://www.mavcsoport.hu/mavinform", VAROS_HIREK]},
        "megjegyzes": "A menetrend a BKK nyilvános GTFS-adatbázisából, a hírek a BKK, a MÁVINFORM és a város oldaláról, "
                      "éjjelente frissítve. Valós idejű adat (késés) nincs benne.",
    }, tomor=True)
    ellenorzes_rogzit("hev", {"menetrend": menetrend_adat.get("verzio"), "hirek": len(hirek)})
    log.info("HÉV: menetrend %s, %s hír, %s döntés.", menetrend_adat.get("verzio"), len(hirek), len(dontes))
    return {"menetrend": menetrend_adat.get("verzio"), "hirek": len(hirek), "dontesek": len(dontes),
            "gondok": gondok, "esemenyek": esemenyek}


if __name__ == "__main__":
    setup_logging()
    print(json.dumps(run(), ensure_ascii=False, indent=2))
