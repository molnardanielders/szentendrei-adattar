# SPDX-License-Identifier: EUPL-1.2
"""Közterület-adat az MI-keresőnek: felismeri a kérdésben az utcaneveket, és mellé teszi,
amit róluk tudunk (létezik-e, mely utcákhoz csatlakozik, mit mond róla a parkolási rendelet).

Források: api/v1/kozteruletek.json (OpenStreetMap, ODbL + a város közterület-jegyzéke) és a parkolási
rendelet 1. melléklete a helyi adatbázisból: a 29/2018. rendeleté, és ha egy kihirdetett új rendelet felváltja
(pipeline/hatalyba.py), a hatályba lépésétől az újé, előtte mindkettő, a hatálybalépés napjával. A melléklet
pontjait szó szerint adjuk át: a következtetést (melyik zóna, kell-e fizetni) a modell vonja le, forrásmegjelöléssel.
"""
import datetime
import json
import re
import sqlite3
from zoneinfo import ZoneInfo

from pipeline.common import DB_PATH, SITE_API, read_json
from pipeline.kozteruletek import JELLEGEK, kulcs

PARKOLASI_DOK = "hatalyos-2018-29"  # a járművel történő várakozás rendjéről
ADAT_URL = "https://szentendrei.hu/api/v1/kozteruletek.json"
_tar: dict = {"mtime": None, "lista": [], "index": {}, "alapok": {}, "melleklet": {}}

# toldalékos alakok: utcában, utcai, utcán, téren, tere, közben, úton, útja … (ékezet nélküli kulcsokon)
_KIZAR = {"ut": "(?!ca|ja)", "koz": "(?!ott|ul|ep)", "ter": "(?!ul|v)", "sor": "(?!an|ra|on)", "park": "(?!ol)",
          "kert": "(?!es)", "part": "(?!i)", "hegy": "(?!i)", "telep": "(?!it)"}


_EREDETI = {kulcs(j): j for j in JELLEGEK}


def _jelleg_re(j: str) -> str:
    return re.escape(j) + _KIZAR.get(j, "") + r"\w*"


_JELLEG_MINTA = "(" + "|".join(_jelleg_re(j) for j in sorted({kulcs(j) for j in JELLEGEK}, key=len, reverse=True)) + ")"
# Ismeretlen utcanév: nagybetűs név + közterület-jelleg az eredeti (nem kulcsolt) kérdésben, pl. „a Lekvár utca”.
_NAGY = "A-ZÁÉÍÓÖŐÚÜŰ"
_ISMERETLEN_RE = re.compile(rf"\b([{_NAGY}][\w\-]+(?: [{_NAGY}][\w\-]+)?) ([a-záéíóöőúüű]+)")
_NEM_NEV = set("a az egy ez az ezen azon melyik milyen minden ebben abban egesz teljes mellett kozeli kozott masik "
               "uj regi fo kis nagy also felso belso kulso".split())


def _betolt() -> None:
    p = SITE_API / "kozteruletek.json"
    mtime = p.stat().st_mtime if p.exists() else None
    if mtime == _tar["mtime"]:
        return
    adat = read_json(p, {}) if mtime else {}
    lista = adat.get("kozteruletek", [])
    alapok: dict[str, list[dict]] = {}
    for t in lista:
        alapok.setdefault(" ".join(kulcs(t["nev"]).split()[:-1]), []).append(t)
    _tar.update(mtime=mtime, lista=lista, index={kulcs(t["nev"]): t for t in lista}, alapok=alapok, melleklet={})


def _dokumentum(azon: str) -> tuple[str, dict, str]:
    """(szöveg, extra mezők, szám) a helyi adatbázisból; ha nincs meg, üres."""
    try:
        with sqlite3.connect(DB_PATH) as con:
            oszlopok = {r[1] for r in con.execute("PRAGMA table_info(dokumentum)")}
            extra = "extra" if "extra" in oszlopok else "''"
            szam = "szam" if "szam" in oszlopok else "''"
            sor = con.execute(f"SELECT szoveg, {extra}, {szam} FROM dokumentum WHERE id = ?", (azon,)).fetchone()
    except sqlite3.Error:
        sor = None
    if not sor:
        return "", {}, ""
    return sor[0] or "", json.loads(sor[1]) if sor[1] else {}, sor[2] or ""


def _melleklet_pontjai(szoveg: str) -> list[dict]:
    """Számozott pontok („1.1.2. Bogdányi utca …”, a 29/2018. alakja): [{pont, zona, szoveg}]."""
    eleje = szoveg.find("1. melléklet a ")
    vege = szoveg.find("2. melléklet a ", eleje + 1)
    resz = szoveg[eleje:vege if vege > eleje else None] if eleje >= 0 else ""
    pontok, zona = [], ""
    for sor in resz.splitlines():
        m = re.match(r"^(\d+(?:\.\d+)*)\.(?:\[\d+\])?\s*(.+)$", sor.strip())
        if not m:
            continue
        pont, szov = m.group(1), m.group(2).strip()
        if szov.startswith("melléklet a "):  # a melléklet címsora
            continue
        z = re.search(r"\b(I{1,3}|IV)\. (védett övezet|parkoló zón)", szov)
        if z:  # fejléc, pl. „Az I. védett övezet:”, „Az I. parkoló zónába tartozó …”
            zona = f"{z.group(1)}. {'védett övezet' if 'védett' in z.group(2) else 'parkolózóna'}"
            if not re.search(r"\b(utca|tér|köz|út|korzó|part)", szov.split("terület:")[-1] if "terület:" in szov else ""):
                continue
        elif pont.count(".") == 0:
            zona = ""
        pontok.append({"pont": pont, "zona": zona, "szoveg": szov})
    return pontok


def _melleklet_tablazata(szoveg: str) -> list[dict]:
    """Táblázatos melléklet („3  Fő tér 10 perces korlát”, a 31/2026. alakja): sorszám, a zóna a fejlécsorból.
    A PDF-ből kinyert szövegben a sor több sorra törhet, és oldaltörés után lábjegyzetszám tapadhat a végére."""
    eleje = szoveg.find("1. melléklet a ")
    vege = szoveg.find("2. melléklet a ", eleje + 1)
    resz = szoveg[eleje:vege if vege > eleje else None] if eleje >= 0 else ""
    resz = re.sub(r"\f\d*", " ", resz)
    sorok: list[list] = []
    for sor in resz.splitlines():
        m = re.match(r"^(\d+)\s+(.*)$", sor.strip())
        if m:
            sorok.append([m.group(1), m.group(2)])
        elif sorok and sor.strip():
            sorok[-1][1] += " " + sor.strip()
    pontok, zona = [], ""
    for szam, szov in sorok:
        szov = re.sub(r"(?<=[a-záéíóöőúüű])\d{1,3}$", "", " ".join(szov.split()))  # tapadt lábjegyzetszám
        z = re.match(r"^(I{1,3}|IV)\s*\.\s*zóna(,\s*védett övezet)?$", szov)
        if z:
            zona = f"{z.group(1)}. zóna" + (", védett övezet" if z.group(2) else "")
            continue
        if not zona or not szov:
            continue  # a táblázat fejléce („kategória területi meghatározás megjegyzés”)
        pontok.append({"pont": f"{szam}. sor", "zona": zona, "szoveg": szov})
    return pontok


def _melleklet(azon: str = PARKOLASI_DOK) -> list[dict]:
    """A parkolási rendelet 1. mellékletének pontjai: [{pont, zona, szoveg}] (gyorsítótárban)."""
    if azon not in _tar["melleklet"]:
        szoveg = _dokumentum(azon)[0]
        pontok = _melleklet_pontjai(szoveg)
        _tar["melleklet"][azon] = pontok if len(pontok) >= 3 else _melleklet_tablazata(szoveg)
    return _tar["melleklet"][azon]


def parkolasi_rendeletek(ma: str | None = None) -> list[dict]:
    """A figyelembe veendő parkolási rendelet(ek): [{id, szam, mettol}]. Ha egy kihirdetett új rendelet felváltja a
    29/2018.-at, a hatályba lépésétől csak az új; előtte a régi és az új is (mettol: a hatálybalépés napja)."""
    ma = ma or datetime.datetime.now(ZoneInfo("Europe/Budapest")).date().isoformat()
    _, extra, szam = _dokumentum(PARKOLASI_DOK)
    regi = {"id": PARKOLASI_DOK, "szam": (szam or "29/2018").rstrip(".") + ".", "mettol": ""}
    uj_id, nap = extra.get("helyebe_id"), extra.get("hatalyat_veszti")
    if not uj_id or not nap:
        return [regi]
    uj = {"id": uj_id, "szam": extra.get("helyebe", ""), "mettol": nap}
    return [dict(uj, mettol="")] if nap <= ma else [regi, uj]


def _emlites(alap: str, jelleg: str | None, k: str) -> re.Match | None:
    """Az utca első említése a (kulcsolt) szövegben; jelleg nélkül bármilyen közterület-jelleggel.
    Ha a teljes név nincs meg, az utolsó névszó is elég (a rendelet „Bercsényi utcát” ír „Bercsényi Miklós utca” helyett)."""
    jel = _jelleg_re(jelleg) if jelleg else _JELLEG_MINTA
    for minta in dict.fromkeys((alap, alap.split()[-1])):
        m = re.search(r"\b" + re.escape(minta) + r" (" + jel + ")", k)
        if m:
            return m
    return None


def parkolas(nev: str, csatlakozik: list[str], azon: str = PARKOLASI_DOK) -> list[str]:
    """Az 1. melléklet rá vonatkozó pontjai, szó szerint, a szerepével."""
    _betolt()
    reszek = kulcs(nev).split()
    alap, jelleg = " ".join(reszek[:-1]), reszek[-1]
    if not alap:
        return []
    # Ha nincs más azonos nevű közterület (pl. Bolgár utca és Bolgár köz), a jelleg eltérését elnézzük:
    # a rendelet „Bogdányi utcát” ír, a térkép „Bogdányi utat”.
    egyedi = len(_tar["alapok"].get(alap, [])) <= 1
    sorok = []
    for p in _melleklet(azon):
        k = kulcs(p["szoveg"])
        m = _emlites(alap, None if egyedi else jelleg, k)
        if m:
            elso = re.search(r"\b\w+ (" + _JELLEG_MINTA + ")", k)
            elso_e = not elso or m.start() <= elso.start()
            utana = k[m.end(): m.end() + 70].split(",")[0]
            if re.search(r"kiveve\s+(a\s+)?$", k[max(0, m.start() - 15): m.start()]):
                szerep = "kivételként említve: erre a pont nem vonatkozik"
            elif "csatlakozo mellekutca" in k and elso_e:
                szerep = "a pont a hozzá csatlakozó mellékutcákról szól, nem magáról az utcáról"
            elif not elso_e and (re.search(r"(tol|ig)$", m.group(1)) or "kozott" in utana):
                szerep = "határolóként említve, nem feltétlenül tartozik ide"
            else:
                szerep = "érintett"
            pont = p["pont"] if p["pont"].endswith("sor") else f"{p['pont']}. pont"
            sorok.append(f"{pont} ({p['zona'] or 'egyéb'}; {szerep}): „{p['szoveg']}”")
        elif "csatlakozo mellekutca" in k:
            fo = re.search(r"\b(\w+) (" + _JELLEG_MINTA + ")", k)
            if fo and any(kulcs(c).startswith(fo.group(1) + " ") for c in csatlakozik):
                pont = p["pont"] if p["pont"].endswith("sor") else f"{p['pont']}. pont"
                sorok.append(f"{pont} ({p['zona']}): „{p['szoveg']}” – az utca a térkép szerint csatlakozik ehhez "
                             "az úthoz; hogy a megnevezett szakaszon-e, azt a térképadat alapján nem tudjuk biztosan eldönteni.")
    return sorok


def talal(kerdes: str) -> tuple[list[dict], list[str]]:
    """A kérdésben említett ismert közterületek, és a felismert, de ismeretlen utcanevek."""
    _betolt()
    k = " " + kulcs(kerdes) + " "
    ismert, foglalt = [], []

    def hozzaad(t: dict, m: re.Match) -> None:
        if t not in ismert:
            ismert.append(t)
        foglalt.append((m.start(), m.end()))

    for tk, t in sorted(_tar["index"].items(), key=lambda x: -len(x[0])):
        reszek = tk.split()
        if len(reszek) < 2:
            continue
        m = re.search(r"\b" + re.escape(" ".join(reszek[:-1])) + r" " + _jelleg_re(reszek[-1]), k)
        if m and not any(a <= m.start() < b for a, b in foglalt):
            hozzaad(t, m)
    ismeretlen = []
    jellegek = sorted({kulcs(x) for x in JELLEGEK}, key=len, reverse=True)
    for m in _ISMERETLEN_RE.finditer(kerdes):
        szo = kulcs(m.group(2))
        jelleg = next((j for j in jellegek if re.fullmatch(_jelleg_re(j), szo)), None)
        if not jelleg or not _tar["index"]:
            continue
        szavak = [s for s in kulcs(m.group(1)).split() if s not in _NEM_NEV]
        if not szavak:
            continue
        if any(t for t in ismert if kulcs(t["nev"]).startswith(szavak[-1] + " ") or (" " + szavak[-1] + " ") in kulcs(t["nev"])):
            continue  # már felismert közterület része
        for i in range(len(szavak)):  # „Bogdányi utca” a kérdésben, „Bogdányi út” a térképen: az egyetlen azonos nevűt vesszük
            jeloltek = _tar["alapok"].get(" ".join(szavak[i:]), [])
            if len(jeloltek) == 1:
                if jeloltek[0] not in ismert:
                    ismert.append(jeloltek[0])
                break
        else:
            nev = " ".join(w for w in m.group(1).split() if kulcs(w) not in _NEM_NEV)
            ismeretlen.append(f"{nev} {m.group(2) if szo == jelleg else _EREDETI.get(jelleg, jelleg)}")
    return ismert[:5], sorted(set(ismeretlen))[:3]


def fejlec() -> str:
    """A közterület-adat forrásai és értelmezése (az MI-nek, a sorok elé)."""
    rendeletek = parkolasi_rendeletek()
    leiras = " és ".join(f"a parkolási rendelet ({r['szam']})" + (f", hatályba lép: {_nap_hu(r['mettol'])}" if r["mettol"] else "")
                         for r in rendeletek)
    return ("Szentendrei közterület-adatok. Forrás: OpenStreetMap-közreműködők (ODbL), a város közterület-jegyzéke "
            f"(2/2019. rendelet 1. melléklete) és {leiras} 1. melléklete, amely a díjköteles várakozási területeket "
            "sorolja fel. Ami ott nem szerepel, az nem díjköteles várakozási terület, kivéve a „behajtani tilos – kivéve "
            "engedéllyel” táblával jelölt védett övezeteket. Az OpenStreetMap egyirányúsági adata önkéntesek rögzítése, "
            "nem hivatalos, és nem tartalmaz dátumot.")


def utca_sor(t: dict) -> str:
    """„- Tavasz utca: létező közterület (…). Csatlakozó közterületek: …” (a térkép és a jegyzék adata)."""
    hol = ", ".join(x for x, ok in (("OpenStreetMap", t.get("osm")), ("a város közterület-jegyzéke", t.get("varosi_jegyzek")),
                                    ("a választási címjegyzék", t.get("nvi"))) if ok)
    sor = f"- {t['nev']}: létező közterület ({hol})."
    if t.get("csatlakozik"):
        sor += " Csatlakozó közterületek: " + ", ".join(t["csatlakozik"][:12]) + "."
    if t.get("egyiranyu_osm"):
        sor += f" Egyirányú az OpenStreetMap szerint: {t['egyiranyu_osm']}."
    return sor


def parkolas_sorok(t: dict) -> list[str]:
    """A parkolási rendelet(ek) 1. mellékletének az utcára vonatkozó pontjai, rendeletenként (behúzva)."""
    sorok = []
    for r in parkolasi_rendeletek():
        fej = f"Parkolási rendelet ({r['szam']})" + (f", {_nap(r['mettol'])} hatályos" if r["mettol"] else "")
        park = parkolas(t["nev"], t.get("csatlakozik", []), r["id"])
        sorok.append((f"  {fej}, 1. melléklet:\n  " + "\n  ".join(park)) if park else
                     f"  {fej}: az 1. mellékletben (díjköteles várakozási területek) nem szerepel.")
    return sorok


def parkolas_rovid(t: dict) -> str:
    """Egy sor az utcalapba: a rendeletenkénti besorolás (zóna) röviden, a pontok szövege nélkül."""
    reszek = []
    for r in parkolasi_rendeletek():
        fej = f"{r['szam']} rendelet" + (f" ({_nap(r['mettol'])})" if r["mettol"] else "")
        park = parkolas(t["nev"], t.get("csatlakozik", []), r["id"])
        erintett = [p for p in park if "; érintett)" in p]
        if erintett:
            zonak = list(dict.fromkeys(re.search(r"\(([^;]+);", p).group(1) for p in erintett))
            reszek.append(f"{fej}: az 1. melléklet (a várakozási övezetek és zónák) besorolja: {', '.join(zonak)}")
        elif park:
            reszek.append(f"{fej}: a melléklet említi, de nem besorolásként (határoló, kivétel vagy csatlakozó út)")
        else:
            reszek.append(f"{fej}: a díjköteles várakozási területek között nem szerepel")
    return f"{t['nev']}: " + "; ".join(reszek) + "."


def ismeretlen_sor(nev: str) -> str:
    return (f"- „{nev}”: ilyen nevű közterület sem az OpenStreetMapben, sem a város közterület-jegyzékében nem "
            "található Szentendrén (lehet elírás vagy más település).")


def kontextus(kerdes: str) -> str:
    """Az MI-nek átadott szöveg; üres, ha a kérdésben nincs utcanév vagy nincs közterület-adatunk.
    (Az utcás kérdéseknél az utcalap (api/utcalap.py) ugyanezeket a sorokat használja.)"""
    ismert, ismeretlen = talal(kerdes)
    if not ismert and not ismeretlen:
        return ""
    sorok = [fejlec()]
    for t in ismert:
        sorok.append("\n".join([utca_sor(t)] + parkolas_sorok(t)))
    sorok += [ismeretlen_sor(n) for n in ismeretlen]
    return "\n".join(sorok)


def _nap_hu(nap: str) -> str:
    d = datetime.date.fromisoformat(nap)
    return _nap(nap).rsplit("-", 1)[0] + "."


def _nap(nap: str) -> str:
    """2027-01-01 → „2027. január 1-jétől” (a toldalék a nap számához igazodik)."""
    d = datetime.date.fromisoformat(nap)
    honap = ["január", "február", "március", "április", "május", "június", "július", "augusztus", "szeptember",
             "október", "november", "december"][d.month - 1]
    toldalek = {1: "jétől", 2: "ától", 3: "ától", 4: "étől", 5: "étől", 6: "ától", 7: "étől", 8: "ától", 9: "étől",
                0: "étől"}[d.day % 10]
    if d.day in (10, 20, 30):
        toldalek = {10: "étől", 20: "ától", 30: "ától"}[d.day]
    return f"{d.year}. {honap} {d.day}-{toldalek}"


def forras(n: int) -> dict:
    """A válasz forráslistájában megjelenő tétel."""
    return {"id": "kozteruletek", "tipus": "kozterulet", "szam": "", "datum": "", "n": n,
            "cim": "Szentendrei közterületek – OpenStreetMap-adatok, a város közterület-jegyzéke és a parkolási rendelet 1. melléklete",
            "url": ADAT_URL, "mellekletek": [], "temak": "", "helyek": []}
