# SPDX-License-Identifier: EUPL-1.2
"""Az Ügyintézés oldal adatai: kormányablak, járási hivatal, városháza, szakrendelő, ügyelet, gyógyszertárak.

Minden adat (cím, telefon, e-mail, nyitvatartás, közlemények) éjjelente a hivatalos forrásoldalról jön; kézzel csak a
csoportosítás, a sorrend és a kiegészítő szöveg van megadva (pipeline/forrasok/ugyintezes.json).

Nincs csendes kihagyás: ha egy forrás nem érhető el, vagy a szerkezete megváltozott (nem találjuk benne a helyet, a
címét vagy a nyitvatartását), az előző napi adat marad meg „utoljara_frissult” dátummal, és a reggeli levél szól.
Ha egy hely adata megváltozik (pl. új nyitvatartás), az esemény a levélbe kerül.

Kimenet: <adattár>/api/v1/ugyintezes.json (a weboldal /ugyintezes lapja ebből rajzol).
Futtatás kézzel: python -m pipeline.ugyintezes
"""
import datetime
import json
import re
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from .common import ROOT, SITE_API, ellenorzes_rogzit, http_get, log, read_json, setup_logging, write_json

BEALLITAS = ROOT / "pipeline" / "forrasok" / "ugyintezes.json"
KIMENET = SITE_API / "ugyintezes.json"

NAPOK = ["hetfo", "kedd", "szerda", "csutortok", "pentek", "szombat", "vasarnap"]
NAPNEV = {"hétfő": "hetfo", "kedd": "kedd", "szerda": "szerda", "csütörtök": "csutortok", "péntek": "pentek",
          "szombat": "szombat", "vasárnap": "vasarnap"}
CSOPORTNAP = [(re.compile(r"hétköznap", re.I), NAPOK[:5]),
              (re.compile(r"hétvég", re.I), ["szombat", "vasarnap"]),
              (re.compile(r"ünnep", re.I), ["unnepnap"])]
IDOSAV = re.compile(r"(\d{1,2})[:.](\d{2})\s*[-–—]\s*(\d{1,2})[:.](\d{2})")
NAP_MINTA = re.compile(r"(hétfő|kedd|szerda|csütörtök|péntek|szombat|vasárnap)\s*:?\s*", re.I)
CIMKE = {"cím": "cim", "telefon": "telefon", "telefonszám": "telefon", "tel": "telefon", "központ": "telefon",
         "e-mail": "email", "e-mail cím": "email", "email": "email"}


class SzerkezetHiba(Exception):
    """A forrásoldalon nem találjuk, amit eddig: a szerkezete megváltozott."""


def _szoveg(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).replace("\xa0", " ").strip() if el else ""


def savok(szoveg: str) -> str | None:
    """„08:00 - 12:00; 13:00 - 16:00” → „8:00–12:00, 13:00–16:00”; ha nincs benne idősáv: None (zárva)."""
    talalat = [f"{int(a)}:{b}–{int(c)}:{d}" for a, b, c, d in IDOSAV.findall(szoveg or "")]
    return ", ".join(talalat) or None


def _maradek(szoveg: str) -> str:
    """Az idősávokon kívüli szöveg (pl. „Sorszámosztás: 11:30-ig”, „csak elektronikus ügyintézés”)."""
    s = IDOSAV.sub("", szoveg or "")
    s = re.sub(r"^[\s,;:.–-]+|[\s,;:–-]+$", "", s)
    return "" if re.fullmatch(r"(zárva|óra között|-|–)?", s, re.I) else s


def nyitva_szovegbol(szoveg: str) -> tuple[dict, list[str]]:
    """Folyó szöveg („Hétfő: 8:00-18:00 Kedd: …”) → ({nap: idősáv}, [megjegyzések])."""
    darabok = NAP_MINTA.split(szoveg or "")
    nyitva, megj = {}, []
    for i in range(1, len(darabok) - 1, 2):
        nap, resz = NAPNEV[darabok[i].lower()], darabok[i + 1]
        sav = savok(resz)
        if sav:
            nyitva[nap] = sav
        maradek = _maradek(resz)
        if maradek:
            megj.append(f"{darabok[i].capitalize()}: {maradek}" if not sav else maradek)
    return nyitva, megj


def nyitva_sorokbol(sorok: list[tuple[str, str]]) -> tuple[dict, list[str]]:
    """(címke, érték) párok: a címke napnév vagy csoport („Hétköznapokon”, „Hétvégén és ünnepnapokon”)."""
    nyitva, megj = {}, []
    for cimke, ertek in sorok:
        c = cimke.strip().rstrip(":").lower()
        napok = [NAPNEV[c]] if c in NAPNEV else [n for minta, ns in CSOPORTNAP if minta.search(c) for n in ns]
        if not napok:
            continue
        sav = savok(ertek)
        for n in napok:
            if sav:
                nyitva[n] = sav
        maradek = _maradek(ertek)
        if maradek:
            megj.append(f"{cimke.strip().rstrip(':')}: {maradek}")
    return nyitva, megj


def _telefonok(szoveg: str) -> list[str]:
    return [t.strip() for t in re.split(r",|;", szoveg) if t.strip()]


# --- Kormányhivatal (kormanyhivatalok.hu) ---

def kh_kozlemeny(html: str) -> str:
    """A kormányhivatali oldal „rendkívüli közlemény” blokkja; a bekezdések mondatként összefűzve."""
    blokk = BeautifulSoup(html, "html.parser").select_one('[id^="block-views-block-rendkivuli-kozlemeny"]')
    if not blokk:
        return ""
    reszek = [_szoveg(el) for el in blokk.find_all(["p", "li"]) if _szoveg(el)] or [_szoveg(blokk)]
    return " ".join(r if re.search(r"[.!?:]$", r) else r + "." for r in reszek if r)


def kh_oldal(html: str) -> dict:
    """Egy kormányablak vagy ügyfélszolgálat saját oldala: „Alapadatok” és „Nyitvatartás” blokk."""
    leves = BeautifulSoup(html, "html.parser")
    adat = {"telefon": [], "megjegyzes_forras": []}
    for h2 in leves.find_all("h2"):
        cim = _szoveg(h2).lower()
        blokk = h2.find_parent(id=re.compile("^block-")) or h2.parent
        if "alapadatok" in cim:
            for sor in blokk.find_all("div"):
                cimke = sor.find("span", recursive=False)
                if not cimke:
                    continue
                mezo = CIMKE.get(_szoveg(cimke).rstrip(":").lower())
                ertek = _szoveg(sor)[len(_szoveg(cimke)):].strip()
                if mezo == "telefon":
                    adat["telefon"] += [_szoveg(d) for d in sor.find_all("div")] or _telefonok(ertek)
                elif mezo and ertek and mezo not in adat:
                    adat[mezo] = ertek
        elif cim == "nyitvatartás":
            sorok = []
            for d in blokk.find_all("div"):
                spanok = d.find_all("span", recursive=False)
                if spanok and _szoveg(spanok[0]).rstrip(": ").lower() in NAPNEV:
                    sorok.append((_szoveg(spanok[0]), " ".join(_szoveg(s) for s in spanok[1:])))
            adat["nyitva"], megj = nyitva_sorokbol(sorok)
            adat["megjegyzes_forras"] += _osszevont(megj)
            adat["megjegyzes_forras"] += [_szoveg(p) for p in blokk.find_all("p") if _szoveg(p)]
    if "nyitva" not in adat or "cim" not in adat:
        raise SzerkezetHiba("nincs „Alapadatok”/„Nyitvatartás” blokk, vagy hiányzik belőle a cím")
    return adat


def _osszevont(megj: list[str]) -> list[str]:
    """Az ismétlődő napi megjegyzések („Hétfő: Sorszámosztás: 11:30-ig” ×3) egyszer: „Sorszámosztás: 11:30-ig”."""
    ki, latott = [], set()
    for m in megj:
        tiszta = re.sub(r"^\w+: ", "", m) if m.split(":")[0].lower() in NAPNEV else m
        if tiszta not in latott:
            latott.add(tiszta)
            ki.append(tiszta)
    return ki


def kh_jarasi(html: str, egyseg: str) -> dict:
    """A járási hivatal oldalán a „Szervezeti egységek” lenyíló listájának egy tétele."""
    leves = BeautifulSoup(html, "html.parser")
    for gomb in leves.select("button[data-target]"):
        if egyseg.lower() not in _szoveg(gomb).lower():
            continue
        panel = leves.find(id=gomb["data-target"].lstrip("#"))
        if not panel:
            break
        mezok = {}
        for sor in panel.select(":scope > div > div"):
            cimke = sor.find("span", recursive=False)
            if cimke:
                ertek_el = cimke.find_next_sibling()
                mezok[_szoveg(cimke).rstrip(": ").lower()] = (_szoveg(ertek_el), ertek_el)
        cim_el = mezok.get("cím", ("", None))[1]
        reszek = [_szoveg(s) for s in cim_el.find_all("span")] if cim_el else []
        if len(reszek) >= 3:   # Város / utca / irányítószám / ország
            cim = f"{reszek[2]} {reszek[0]}, {reszek[1]}"
        else:
            cim = mezok.get("cím", ("",))[0]
        nyitva, megj = nyitva_szovegbol(mezok.get("egyéb információ", ("",))[0])
        if not cim or not nyitva:
            raise SzerkezetHiba(f"a(z) „{egyseg}” egységnél nincs cím vagy nyitvatartás")
        return {"cim": cim, "telefon": _telefonok(mezok.get("telefonszám", ("",))[0]),
                "email": mezok.get("e-mail cím", ("",))[0] or None, "nyitva": nyitva, "megjegyzes_forras": megj}
    raise SzerkezetHiba(f"nem találom a(z) „{egyseg}” egységet")


# --- Szentendre Város honlapja (szentendre.hu, szerkesztett „wysiwyg” tartalom) ---

def szentendre_szakaszok(html: str) -> list[dict]:
    """A szerkesztett tartalom szakaszokra bontva (minden h2/h3 új szakasz): címkés mezők, táblázat, kiemelt szöveg."""
    leves = BeautifulSoup(html, "html.parser")
    szakaszok, akt, fo = [], None, ""
    for tartalom in leves.select(".wysiwyg-content"):
        cimke = None
        for el in tartalom.find_all(recursive=False):
            if el.name in ("h2", "h3"):
                if el.name == "h2":
                    fo = _szoveg(el)
                akt = {"cim": _szoveg(el), "szint": el.name, "fo": fo, "mezok": {}, "sorok": [], "kiemelt": []}
                szakaszok.append(akt)
                cimke = None
                continue
            if akt is None:
                continue
            szoveg = _szoveg(el)
            for tr in el.find_all("tr"):
                cellak = [_szoveg(td) for td in tr.find_all(["td", "th"])]
                if len(cellak) >= 2:
                    akt["sorok"].append((cellak[0], cellak[1]))
            if el.name == "div" and "wysiwyg__line-left" in (el.get("class") or []):
                akt["kiemelt"].append(szoveg)
                continue
            if el.name != "p":
                continue
            kulcs = szoveg.rstrip(":").strip().lower()
            if kulcs in CIMKE or kulcs in ("web", "weboldal", "facebook", "ügyfélfogadás ideje", "nyitvatartás"):
                cimke = CIMKE.get(kulcs, kulcs)
                continue
            if not szoveg:
                cimke = None
                continue
            if cimke and not el.select_one("a.wysiwyg__button"):
                akt["mezok"].setdefault(cimke, []).append(szoveg)
    return szakaszok


def _szakaszbol(sz: dict, alapcim: str = "") -> dict:
    cim = ", ".join(sz["mezok"].get("cim", []))
    if alapcim and cim and not re.match(r"^\d{4} ", cim):
        cim = f"{alapcim}, {cim}"
    nyitva, megj = nyitva_sorokbol(sz["sorok"])
    telefon = [t for s in sz["mezok"].get("telefon", []) for t in _telefonok(s)]
    email = (sz["mezok"].get("email") or [None])[0]
    return {"cim": cim, "telefon": telefon, "email": email, "nyitva": nyitva,
            "megjegyzes_forras": megj + sz["kiemelt"]}


def szentendre_oldal(html: str, cimsor: str) -> dict:
    minta = re.compile(cimsor, re.I)
    for sz in szentendre_szakaszok(html):
        if minta.search(sz["cim"]):
            adat = _szakaszbol(sz)
            if not adat["cim"] or not adat["nyitva"]:
                raise SzerkezetHiba(f"a(z) „{sz['cim']}” szakaszban nincs cím vagy nyitvatartás")
            return adat
    raise SzerkezetHiba(f"nem találom a(z) „{cimsor}” szakaszt")


def szentendre_lista(html: str, alapcim: str = "") -> list[dict]:
    """A gyógyszertárak oldala: minden nyitvatartással közölt szakasz egy hely; a „0-24” cím alattiak éjjel-nappal."""
    helyek = []
    for sz in szentendre_szakaszok(html):
        nonstop = sz["szint"] == "h3" and re.search(r"0\s*-\s*24", sz["fo"])
        if not sz["sorok"] and not nonstop:
            continue
        adat = _szakaszbol(sz, alapcim if not nonstop else "")
        if nonstop:
            adat["nyitva"] = {n: "0:00–24:00" for n in NAPOK}
            adat["megjegyzes_forras"].append(sz["fo"])
        if not adat["cim"]:
            raise SzerkezetHiba(f"a(z) „{sz['cim']}” szakaszban nincs cím")
        helyek.append({"nev": sz["cim"], **adat})
    if not helyek:
        raise SzerkezetHiba("egyetlen helyet sem találok a listában")
    return helyek


def szentendre_hirek(html: str, minta: str, ma: datetime.date, napok: int) -> list[dict]:
    leves = BeautifulSoup(html, "html.parser")
    ki, re_minta = [], re.compile(minta, re.I)
    for art in leves.select("article"):
        a, ido = art.select_one("a[aria-label][href]"), art.select_one("time[datetime]")
        if not a or not ido:
            continue
        try:
            datum = datetime.date.fromisoformat(ido["datetime"][:10])
        except ValueError:
            continue
        if re_minta.search(a["aria-label"]) and (ma - datum).days <= napok:
            href = a["href"]
            ki.append({"szoveg": a["aria-label"], "datum": datum.isoformat(),
                       "forras": href if href.startswith("http") else "https://szentendre.hu" + href})
    return ki


# --- Szakrendelő (szeirendelo.hu) ---

def szei_kapcsolat(html: str) -> dict:
    leves = BeautifulSoup(html, "html.parser")
    mezok = {}
    for sor in leves.select(".szei-kapcsolat-adatsor"):
        c = sor.find("strong")
        mezok.setdefault(_szoveg(c).rstrip(":").lower(), _szoveg(sor)[len(_szoveg(c)):].strip())
    if "cím" not in mezok or "nyitvatartás" not in mezok:
        raise SzerkezetHiba("nincs cím vagy nyitvatartás a kapcsolati adatok között")
    nyitva, megj = nyitva_sorokbol([(mezok["nyitvatartás"].split(" ")[0], mezok["nyitvatartás"])])
    if not nyitva:
        raise SzerkezetHiba(f"a nyitvatartás nem értelmezhető: {mezok['nyitvatartás']}")
    return {"cim": mezok["cím"], "telefon": [mezok["központ"] + " (központ)"] if mezok.get("központ") else [],
            "email": None, "nyitva": nyitva, "megjegyzes_forras": []}


# --- A futás ---

def _letolt(url: str, gyorsitotar: dict, letolto) -> str:
    if url not in gyorsitotar:
        gyorsitotar[url] = letolto(url, timeout=60).text
    return gyorsitotar[url]


def _hely(beall: dict, html: str) -> dict:
    t = beall["tipus"]
    if t == "kh_oldal":
        return kh_oldal(html)
    if t == "kh_jarasi":
        return kh_jarasi(html, beall["egyseg"])
    if t == "szentendre_oldal":
        return szentendre_oldal(html, beall["cimsor"])
    if t == "szei_kapcsolat":
        return szei_kapcsolat(html)
    raise ValueError(f"ismeretlen forrástípus: {t}")


def _cim_kulcs(cim: str) -> str:
    """Összevetéshez: irányítószám, városnév, írásjelek és rövidítések nélkül („Dózsa György út 8.” → „dozsagyorgyut8”)."""
    import unicodedata
    c = (cim or "").split(",")[-1] if "," in (cim or "") else (cim or "")
    c = unicodedata.normalize("NFKD", c.lower())
    c = "".join(ch for ch in c if not unicodedata.combining(ch))
    c = re.sub(r"\bu\.", "utca", c)
    return re.sub(r"[^a-z0-9]", "", c)


def megerosites(fo: dict, tobbi: list[tuple[str, dict | None, str | None]], cimkek: dict | None = None) -> dict:
    """Egy hely adatának összevetése a további forrásokkal (cím és nyitvatartás).

    tobbi: [(forrás URL, kinyert adat vagy None, hiba)]. Állapot: „megerositett” (legalább egy további forrás
    mindenben egyezik, és egyik sem tér el), „elteres” (valamelyik forrás mást mond), „egy_forras”."""
    forrasok = []
    for url, adat, hiba in tobbi:
        if adat is None:
            forrasok.append({"url": url, "hiba": hiba, **({"cimke": cimkek[url]} if (cimkek or {}).get(url) else {})})
            continue
        elter = {}
        if _cim_kulcs(adat.get("cim")) != _cim_kulcs(fo.get("cim")):
            elter["cim"] = adat.get("cim")
        napok = lambda n: {k: v for k, v in (n or {}).items() if k != "unnepnap"}  # noqa: E731
        if napok(adat.get("nyitva")) != napok(fo.get("nyitva")):
            elter["nyitva"] = adat.get("nyitva")
        forrasok.append({"url": url, "egyezik": not elter, **({"elter": elter} if elter else {}),
                         **({"cimke": cimkek[url]} if (cimkek or {}).get(url) else {})})
    if any(f.get("elter") for f in forrasok):
        allapot = "elteres"
    elif any(f.get("egyezik") for f in forrasok):
        allapot = "megerositett"
    else:
        allapot = "egy_forras"
    return {"allapot": allapot, "forrasok": forrasok}


def _osszevet(regi: dict | None, uj: dict) -> list[str]:
    if not regi:
        return []
    return [m for m in ("cim", "telefon", "email", "nyitva") if regi.get(m) != uj.get(m)]


def run(ma: datetime.date | None = None, letolto=http_get) -> dict:
    ma = ma or datetime.datetime.now(ZoneInfo("Europe/Budapest")).date()
    beall = json.loads(BEALLITAS.read_text(encoding="utf-8"))
    elozo = read_json(KIMENET, {}) or {}
    regi_helyek = {(cs["azonosito"], h["nev"]): h for cs in elozo.get("csoportok", []) for h in cs.get("helyek", [])}
    gyorsitotar, gondok, esemenyek = {}, {}, []
    csoportok, frissult, hibas = [], 0, 0

    def kesz(cs_az: str, nev: str, forras: str, adat: dict | None, hiba: str | None, kieg: str | None = None) -> dict:
        nonlocal frissult, hibas
        regi = regi_helyek.get((cs_az, nev))
        if adat is not None:
            frissult += 1
            valtozott = _osszevet(regi, adat)
            if valtozott:
                esemenyek.append(f"Ügyintézés: megváltozott a(z) „{nev}” adata ({', '.join(valtozott)}) – {forras}")
            h = {"nev": nev, **adat, "forras": forras, "ellenorizve": ma.isoformat()}
        else:
            hibas += 1
            gondok[f"ugyintezes:{nev}"] = f"Ügyintézés oldal: a(z) „{nev}” adata nem frissült ({hiba}) – {forras}"
            if regi:
                h = dict(regi, utoljara_frissult=regi.get("utoljara_frissult") or regi.get("ellenorizve"))
                h["ellenorizve"] = ma.isoformat()
            else:
                return {}
        if kieg:
            h["kiegeszites"] = kieg
        return h

    for cs in beall["csoportok"]:
        helyek = []
        if "lista" in cs:
            l = cs["lista"]
            try:
                talalt = szentendre_lista(_letolt(l["url"], gyorsitotar, letolto), l.get("alapcim", ""))
                regi_nevek = {n for (az, n) in regi_helyek if az == cs["azonosito"]}
                for h in talalt:
                    nev = h.pop("nev")
                    helyek.append(kesz(cs["azonosito"], nev, l["url"], h, None))
                eltunt = regi_nevek - {h["nev"] for h in helyek}
                for nev in sorted(eltunt):
                    esemenyek.append(f"Ügyintézés: lekerült a forrásoldalról: „{nev}” – {l['url']}")
                uj = {h["nev"] for h in helyek} - regi_nevek
                if regi_nevek:
                    for nev in sorted(uj):
                        esemenyek.append(f"Ügyintézés: új hely a forrásoldalon: „{nev}” – {l['url']}")
            except Exception as e:  # noqa: BLE001 – egy forrás hibája ne állítsa meg a többit
                log.warning("Ügyintézés, %s: %s", l["url"], e)
                gondok[f"ugyintezes:lista:{cs['azonosito']}"] = (
                    f"Ügyintézés oldal: a(z) „{cs['cim']}” lista nem frissült ({e}) – {l['url']}")
                hibas += 1
                helyek = [dict(h, utoljara_frissult=h.get("utoljara_frissult") or h.get("ellenorizve"))
                          for (az, _), h in regi_helyek.items() if az == cs["azonosito"]]
        for hb in cs.get("helyek", []):
            try:
                adat, hiba = _hely(hb, _letolt(hb["url"], gyorsitotar, letolto)), None
            except Exception as e:  # noqa: BLE001
                log.warning("Ügyintézés, %s: %s", hb["nev"], e)
                adat, hiba = None, str(e)
            h = kesz(cs["azonosito"], hb["nev"], hb["url"], adat, hiba, hb.get("kiegeszites"))
            if h and adat is not None:
                tobbi = []
                for m in hb.get("megerosites", []):
                    try:
                        tobbi.append((m["url"], _hely(m, _letolt(m["url"], gyorsitotar, letolto)), None))
                    except Exception as e:  # noqa: BLE001
                        log.warning("Ügyintézés, %s megerősítése (%s): %s", hb["nev"], m["url"], e)
                        tobbi.append((m["url"], None, str(e)))
                        gondok[f"ugyintezes:megerosites:{hb['nev']}:{m['url']}"] = (
                            f"Ügyintézés oldal: a(z) „{hb['nev']}” megerősítő forrása nem olvasható ({e}) – {m['url']}")
                h["megerosites"] = megerosites(h, tobbi, {m["url"]: m.get("cimke") for m in hb.get("megerosites", [])})
                if hb.get("forras_cimke"):
                    h["forras_cimke"] = hb["forras_cimke"]
                for f in h["megerosites"]["forrasok"]:
                    if f.get("elter"):
                        gondok[f"ugyintezes:elteres:{hb['nev']}:{f['url']}"] = (
                            f"Ügyintézés oldal: a(z) „{hb['nev']}” adata eltér a források között ({', '.join(f['elter'])}): "
                            f"{hb['url']} és {f['url']}. Az oldalon mindkettő látszik; érdemes jelezni a forrás gazdájának.")
            elif h and h.get("megerosites"):
                h["megerosites"] = dict(h["megerosites"], regi=True)
            if h:
                helyek.append(h)
        csoportok.append({k: cs[k] for k in ("azonosito", "cim", "bevezeto") if k in cs} | {"helyek": helyek})

    kozlemenyek = []
    for k in beall.get("kozlemenyek", []):
        try:
            html = _letolt(k["url"], gyorsitotar, letolto)
            if k["tipus"] == "kh_kozlemeny":
                szoveg = kh_kozlemeny(html)
                if szoveg:
                    kozlemenyek.append({"szoveg": szoveg, "forras": k["url"], "kiado": k.get("kiado")})
            elif k["tipus"] == "szentendre_hirek":
                for h in szentendre_hirek(html, k["minta"], ma, k.get("napok", 30)):
                    kozlemenyek.append(h | {"kiado": k.get("kiado")})
        except Exception as e:  # noqa: BLE001
            log.warning("Ügyintézés, közlemény %s: %s", k["url"], e)
            gondok[f"ugyintezes:kozlemeny:{k['url']}"] = f"Ügyintézés oldal: a közlemények nem frissültek ({e}) – {k['url']}"

    write_json(KIMENET, {"frissitve": ma.isoformat(), "csoportok": csoportok, "kozlemenyek": kozlemenyek,
                         "megjegyzes": "Éjjelente a hivatalos forrásokból (minden hely mellett a forrása). CC BY 4.0."})
    ellenorzes_rogzit("ugyintezes", {"frissult": frissult, "hibas": hibas})
    log.info("Ügyintézés: %s hely frissült, %s nem; %s közlemény.", frissult, hibas, len(kozlemenyek))
    return {"frissult": frissult, "hibas": hibas, "kozlemenyek": len(kozlemenyek), "gondok": gondok, "esemenyek": esemenyek}


if __name__ == "__main__":
    setup_logging()
    e = run()
    print(json.dumps({k: v for k, v in e.items()}, ensure_ascii=False, indent=2))
