# SPDX-License-Identifier: EUPL-1.2
"""Közterületnevek feloldása: elütések, szövegfelismerési hibák és írásmód-változatok a hivatalos névlistára.

A város és a szolgáltatók dokumentumait emberek írják, a PDF-ekből gép olvassa ki a szöveget: mindkettő hibázhat
(„Barackis köz” → Barackos köz, „Piapcs utca” → Pipacs utca, „Szilvafa so r”). Ez a modul egy névről eldönti, melyik
létező szentendrei közterületre vonatkozik, mennyire biztosan, és miért.

A névlista (a „létező” közterületek): pipeline/kozteruletek.py kimenete, az OpenStreetMap utcái és a város saját
közterület-jegyzéke együtt. Az emberi döntések: pipeline/forrasok/kozterulet-nevek.json (ezek mindent felülírnak).

A szabályok, ebben a sorrendben (az első találat dönt):
  0. kézi döntés: a döntési fájl szerint (helyes név, vagy „valódi”: létező, csak a listánkból hiányzik, vagy
     „nem_kozterulet”: pl. dűlő, telep, külterület);
  1. pontos egyezés (kis- és nagybetű, rövidítés nélkül: „u.” → utca, „krt.” → körút, „ltp.” → lakótelep);
  2. ékezet- vagy írásjel-eltérés („LÉvai” → Lévai, „Jókai mór” → Jókai Mór): biztos;
  3. rövid és hosszú alak („Hunyadi János utca” ↔ Hunyadi utca, „Stromfeld utca” ↔ Stromfeld Aurél utca,
     „Ilosvai Varga I. utca” → Ilosvai Varga István utca): azonos vezetéknév és jelleg, egyetlen jelölt: biztos;
  3c. más vagy hiányzó jelleg („Dózsa György utca” → Dózsa György út, „Kölcsey Ferenc” → Kölcsey utca): biztos
     csak az utca ↔ út csere, egyetlen jelölttel, ha a környezet megerősíti; a köz, tér, sor, dűlő gyakran külön
     közterület ugyanazzal a névvel (Körte köz és Körte utca), ezért ott csak javaslat. A „Dr.” cím nem számít;
  4. elütés: azonos jelleg (utca, köz, tér…), ékezet nélkül legfeljebb 2 betű eltérés; a betűcsere is egynek
     számít („Piapcs” / „Pipacs”). Biztos, ha 1 betű az eltérés, a név legalább 6 betű, és nincs hozzá hasonlóan
     közeli másik jelölt; 2 betűnél csak akkor, ha a név legalább 8 betű, egyetlen jelölt van, és az a környezetébe
     (pl. a körzet többi utcája mellé) illik. Különben „valószínű” (ember dönt). 3 vagy több betű: nem javaslunk.
     A határok mérése (2026-12-13, 792 név, két véletlen hiba): 4–7 betűnél 26% több jelölt, 8 betűtől 3% alatt;
     rövid névből két hibával könnyen másik létező utca lesz (Bárány → Sármány, Bagoly → Fogoly);
  5. ha van környezet (pl. a hulladéknaptárban ugyanannak a körzetnek a pontosan azonosított utcái), a jelölt
     helye is számít: ha 1 km-en belül nincs a körzet egyetlen ismert utcája sem, nem biztos;
  1b. településrész a KSH helységnévtára szerint („Annavölgy”, „Külterület (Kőhegy)”): valódi hely, de nem
     közterület; biztos, ember nem kell hozzá;
  6. különben ismeretlen: lehet valódi, de hiányzik a listáinkból (új utca, külterület), vagy annyira elírt, hogy
     nem dönthető el. Ezek a reggeli levélbe kerülnek döntésre.
A javított név mellett mindig megmarad az eredeti („a forrásban: …”), hogy bárki ellenőrizhesse.

Futtatás kézzel (a döntésre váró nevek listája): python -m pipeline.nevfeloldas --lista
"""
import json
import math
import re
import sys
import unicodedata
from dataclasses import dataclass, field

from .common import ROOT, SITE_API, read_json

DONTESEK = ROOT / "pipeline" / "forrasok" / "kozterulet-nevek.json"
NEVLISTA = SITE_API / "kozteruletek.json"
JELENTES = SITE_API / "kozterulet-nevek.json"

EMBERI = SITE_API / "emberi-javitasok.json"  # a webapp felhasználóinak elfogadott javításai (api/fiok.py)


def emberi_dontesek() -> dict:
    """A webappból jött, elfogadott emberi javítások a döntési fájl alakjában (eredeti név → döntés).

    Ugyanarra a névre több ember is küldhet javítást: a döntés a legtöbbek által adott válasz, az „emberek” mező pedig
    azt mutatja, hányan erősítették meg. Nevet nem tárolunk: minél többen javítják, annál megbízhatóbb az adat.
    """
    szavazat: dict[str, dict[tuple, int]] = {}
    for t in (read_json(EMBERI, {}) or {}).get("javitasok", []):
        if t.get("tipus") != "nev" or not t.get("eredeti") or not t.get("dontes"):
            continue
        if t["dontes"] == "helyes" and t.get("kozterulet"):
            kulcs = ("helyes", t["kozterulet"])
        elif t["dontes"] in ("valodi", "nem_kozterulet"):
            kulcs = (t["dontes"], True)
        else:
            continue
        sz = szavazat.setdefault(t["eredeti"], {})
        sz[kulcs] = sz.get(kulcs, 0) + 1
    ki = {}
    for eredeti, sz in szavazat.items():
        (fajta, ertek), db = max(sz.items(), key=lambda x: x[1])
        ki[eredeti] = {fajta: ertek, "emberek": db}
    return ki


def osszevon(fajl: dict, app: dict) -> dict:
    """A kézi döntési fájl és a webapp döntései: a fájl az erősebb; ha egyeznek, az emberek száma összeadódik."""
    ki = {k: dict(v) for k, v in app.items()}
    for k, d in fajl.items():
        if k.startswith("_"):
            continue
        a = ki.get(k)
        egyezik = a and ((d.get("helyes") and d.get("helyes") == a.get("helyes")) or
                         (not d.get("helyes") and bool(d.get("nem_kozterulet")) == bool(a.get("nem_kozterulet"))))
        ki[k] = {**d, "emberek": int(d.get("emberek", 1)) + (a.get("emberek", 0) if egyezik else 0)}
    return ki


# A gépi megerősítés forrásai: a pipeline/kozteruletek.py jelzői. Csak szabadon használható, hiteles vagy nyílt
# listák; zárt térképszolgáltatót (Google, Apple, Azure/Bing) nem kérdezünk le: a feltételeik tiltják a tárolást és a
# származtatott adatbázist, és az OpenStreetMapnek sem adhatnánk vissza (2026-12-28). Egy forrás egy megerősítés.
LISTANEVEK = {"elnevezes": "elnevező határozat", "nvi": "NVI címjegyzék", "varosi_jegyzek": "városi jegyzék",
              "tankerulet": "tankerületi körzetlista", "osm": "OpenStreetMap"}

ALAPINDOK = {"kezi": "elírás", "valodi": "létező közterület", "nem_kozterulet": "nem közterület"}


def dontes_indok(d: dict, mod: str) -> str:
    """Az emberi döntés indoka a nyilvános adatban: mi volt a hiba, és hány ember javította (név nélkül)."""
    alap = re.sub(r"\s*\([^)]*döntése\)", "", d.get("indok") or "").strip() or ALAPINDOK.get(mod, "emberi döntés")
    return f"{alap} ({int(d.get('emberek', 1))} emberi javítás)"


JELLEGEK = ("utca", "út", "útja", "tér", "tere", "köz", "sor", "fasor", "sétány", "körút", "part", "korzó", "lépcső",
            "dűlő", "park", "liget", "átjáró", "ösvény", "udvar", "sánc", "hegy", "lejtő", "árok", "rakpart", "telep",
            "kert", "lakótelep", "sikátor", "domb")
ROVIDITES = {"u": "utca", "u.": "utca", "krt": "körút", "krt.": "körút", "ltp": "lakótelep", "ltp.": "lakótelep",
             "ú": "út", "ú.": "út", "stny": "sétány", "stny.": "sétány", "uca": "utca"}
# Gyakori magyar keresztnevek (ékezet nélkül): a rövid és hosszú alak csak akkor biztos, ha a két alak csak
# keresztnévben tér el („Hunyadi János utca” ↔ Hunyadi utca), és a megmaradó első szó maga nem keresztnév
# („György Aladár utca” nem a György utca; „Tegez-Táltos utca” két utca, nem a Tegez utca).
KERESZTNEVEK = set("""
abel adam adolf agoston akos aladar albert alfred andor andras antal arpad arnold attila balazs balint bela
benedek bence bertalan boldizsar dezso domokos denes elek elemer emil endre erno erik ferenc frigyes gabor
gaspar gedeon gellert geza gusztav gyorgy gyula henrik ignac imre istvan jakab jakov janos jeno jozsef kalman
karoly kazmer kelemen kristof laszlo lajos lorinc lukacs marton matyas mihaly miklos mor nandor norbert oszkar
otto pal peter rezso richard robert rudolf samuel sandor sebestyen szilard tamas tibor tihamer tivadar vazul
vencel viktor vilmos zoltan zsigmond demeter aurel ottokar barnabas ede orban szabolcs zsolt
agnes anna erzsebet eva ilona irma iren judit julia katalin klara margit maria piroska rozsa sara terez zsofia
""".split())
TAVOLSAG_KM = 2.0     # ha a környezet egyetlen pont (középpont): ennél messzebb eső jelölt nem biztos
KOZEL_KM = 1.0        # ha a környezet pontok listája (pl. a körzet azonosított utcái): a jelölt ennyin belül legyen
                      # a legközelebbihez. Ez a jobb mérce: egy nagy vagy összevont körzet közepe messze lehet a szélétől.


@dataclass
class Feloldas:
    eredeti: str
    nev: str | None            # a létező közterület neve, vagy None
    mod: str                   # pontos | kezi | irasmod | alak | jelleg | elires | ismeretlen | valodi | nem_kozterulet
                               # | telepulesresz
    biztos: bool
    indok: str = ""
    jeloltek: list = field(default_factory=list)
    emberi: int = 0            # hány ember erősítette meg (emberi döntésnél), név nélkül
    nev_forrasai: list = field(default_factory=list)  # a javított név mely hiteles listákban szerepel (gépi megerősítés)


def _ekezet_nelkul(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def tisztit(nev: str) -> str:
    """Zárójeles megjegyzés, felesleges szóköz nélkül, a rövidítések kiírva („Dunakanyar krt.” → Dunakanyar körút)."""
    nev = re.sub(r"\(.*?\)|\(.*$", "", nev)
    nev = re.sub(r"\s+", " ", nev).strip(" ,;")
    szavak = nev.split(" ")
    jellegek = {_ekezet_nelkul(j) for j in JELLEGEK}
    if len(szavak) >= 3 and len(szavak[-1]) == 1 and _ekezet_nelkul(szavak[-2] + szavak[-1]) in jellegek:
        szavak = szavak[:-2] + [szavak[-2] + szavak[-1]]   # szövegfelismerési hiba: „Szilvafa so r” → „Szilvafa sor”
    if szavak and szavak[-1].lower() in ROVIDITES:
        szavak[-1] = ROVIDITES[szavak[-1].lower()]
    return " ".join(szavak)


def _reszek(nev: str) -> tuple[list[str], str]:
    """(névszavak ékezet nélkül, jelleg ékezet nélkül) – „Bartók Béla utca” → (["bartok", "bela"], "utca")."""
    szavak = [_ekezet_nelkul(x).strip(".") for x in re.split(r"[\s\-–]+", tisztit(nev)) if x.strip(".")]
    if len(szavak) > 1 and (szavak[0] in ("dr", "ifj", "id") or re.fullmatch(r"[ivx]{1,4}", szavak[0])):
        szavak = szavak[1:]   # „Dr. Cséby Antal utca” = „Cséby Antal utca”, „II. Rákóczi Ferenc” = „Rákóczi Ferenc”
    jellegek = {_ekezet_nelkul(j) for j in JELLEGEK}
    if szavak and szavak[-1] in jellegek:
        return szavak[:-1], szavak[-1]
    return szavak, ""


def damerau(a: str, b: str, felso: int = 3) -> int:
    """Damerau–Levenshtein-távolság (a szomszédos betűk cseréje is egy lépés); felso fölött csak felso+1-et ad."""
    if abs(len(a) - len(b)) > felso:
        return felso + 1
    elozo2, elozo = None, list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        akt = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            akt[j] = min(elozo[j] + 1, akt[j - 1] + 1, elozo[j - 1] + (ca != cb))
            if elozo2 is not None and i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                akt[j] = min(akt[j], elozo2[j - 2] + 1)
        elozo2, elozo = elozo, akt
    return elozo[-1]


def _illik(kornyezet, p: tuple) -> tuple[bool, float]:
    """Illik-e a p pont a környezetbe? kornyezet: egy pont (középpont) vagy pontok listája. (illik, távolság km)."""
    if isinstance(kornyezet, list):
        pontok = [q for q in kornyezet if q]
        if not pontok:
            return True, 0.0
        d = min(_km(q, p) for q in pontok)
        return d <= KOZEL_KM, d
    d = _km(kornyezet, p)
    return d <= TAVOLSAG_KM, d


def _km(a: tuple, b: tuple) -> float:
    dy = (a[0] - b[0]) * 111.32
    dx = (a[1] - b[1]) * 111.32 * math.cos(math.radians(a[0]))
    return math.hypot(dx, dy)


class Nevtar:
    """A létező közterületek listája (név → középpont, ha ismert) és az emberi döntések."""

    def __init__(self, nevek: dict[str, tuple | None], dontesek: dict | None = None,
                 listak: dict[str, list[str]] | None = None, telepulesreszek: list[str] | None = None):
        self.nevek = dict(nevek)
        self.listak = dict(listak or {})   # név → mely forráslistákban szerepel (LISTANEVEK)
        # a KSH helységnévtárának településrészei (Annavölgy, Kőhegy…): valódi helyek, de nem közterületek
        self.telepulesreszek = {re.sub(r"[^a-z0-9]", "", _ekezet_nelkul(n)): n for n in (telepulesreszek or [])}
        self.pontos = {tisztit(n).lower(): n for n in self.nevek}
        self.ekezet = {}
        for n in self.nevek:
            self.ekezet.setdefault(re.sub(r"[^a-z0-9]", "", _ekezet_nelkul(tisztit(n))), []).append(n)
        self.reszek = {n: _reszek(n) for n in self.nevek}
        self.dontesek = {k.lower(): v for k, v in (dontesek or {}).items() if not k.startswith("_")}

    @classmethod
    def betolt(cls) -> "Nevtar":
        adat = read_json(NEVLISTA, {}) or {}
        lista = adat.get("kozteruletek", [])
        return cls({k["nev"]: tuple(k["kozeppont"]) if k.get("kozeppont") else None for k in lista},
                   osszevon(read_json(DONTESEK, {}) or {}, emberi_dontesek()),  # a kézi döntési fájl az erősebb
                   {k["nev"]: [cim for mezo, cim in LISTANEVEK.items() if k.get(mezo)] for k in lista},
                   [t["nev"] for t in adat.get("telepulesreszek", [])])

    def felold(self, nev: str, kozep: tuple | list | None = None) -> Feloldas:
        """Mint a _felold(), és a javított névhez hozzáírja, mely hiteles listákban szerepel."""
        f = self._felold(nev, kozep)
        if f.nev:
            f.nev_forrasai = list(self.listak.get(f.nev, []))
        return f

    def _felold(self, nev: str, kozep: tuple | list | None = None) -> Feloldas:
        """Melyik létező közterület ez a név? kozep: a környezet – egy középpont, vagy (jobb) a környezet ismert
        pontjainak listája, pl. a körzet pontosan azonosított utcáinak középpontjai."""
        t = tisztit(nev)
        if "/" in t and not (self.dontesek.get(t.lower()) or self.dontesek.get(nev.lower())):
            # „Réti u./sétány”: két írásmód egyben; ha pontosan az egyik létezik, az az
            elotte, _, utana = t.rpartition("/")
            alapszavak = elotte.split(" ")[:-1]
            valtozatok = [elotte, " ".join(alapszavak + [utana.strip()])]
            letezo = [self.pontos[tisztit(v).lower()] for v in valtozatok if tisztit(v).lower() in self.pontos]
            if len(set(letezo)) == 1:
                return self._hely(Feloldas(nev, letezo[0], "alak", True, "két írásmód egyben, az egyik létezik"), kozep)
        d = self.dontesek.get(t.lower()) or self.dontesek.get(nev.lower())
        if d:
            if d.get("helyes"):
                return Feloldas(nev, d["helyes"], "kezi", True, dontes_indok(d, "kezi"), emberi=int(d.get("emberek", 1)))
            mod = "nem_kozterulet" if d.get("nem_kozterulet") else "valodi"
            return Feloldas(nev, t if mod == "valodi" else None, mod, True, dontes_indok(d, mod), emberi=int(d.get("emberek", 1)))
        if t.lower() in self.pontos:
            return Feloldas(nev, self.pontos[t.lower()], "pontos", True)
        # településrész („Annavölgy”, „Külterület (Kőhegy)”): nem közterület, a KSH helységnévtára szerint létezik
        belso = re.sub(r"^\s*külterület\s*\((.+)\)\s*$", r"\1", nev, flags=re.IGNORECASE)
        belso = belso if belso != nev else t
        tr = self.telepulesreszek.get(re.sub(r"[^a-z0-9]", "", _ekezet_nelkul(belso)))
        if tr:
            return Feloldas(nev, None, "telepulesresz", True,
                            f"településrész ({tr}) a KSH helységnévtára szerint; nem közterület")
        kulcs = re.sub(r"[^a-z0-9]", "", _ekezet_nelkul(t))
        if len(self.ekezet.get(kulcs, [])) == 1:
            return Feloldas(nev, self.ekezet[kulcs][0], "irasmod", True, "ékezet- vagy írásjel-eltérés")
        szavak, jelleg = _reszek(t)
        if not szavak:
            return Feloldas(nev, None, "ismeretlen", False, "üres név")
        # 3. rövid és hosszú alak
        # rövidített szavak („Kossuth L.”, „Dózsa Gy.”): a pont előtti legfeljebb 3 betű, vagy egyetlen betű
        rovid_szo = {_ekezet_nelkul(x).rstrip(".") for x in t.split() if x.endswith(".") and len(x) <= 4}
        rovid_szo |= {x for x in szavak if len(x) == 1}
        alak, monogram = [], []
        for n, (nsz, nj) in self.reszek.items():
            if nj != jelleg or not nsz or nsz[0] != szavak[0]:
                continue
            if nsz == szavak:   # csak a cím tér el („Dr.”)
                alak.append(n)
                continue
            rovid, hosszu = (szavak, nsz) if len(szavak) < len(nsz) else (nsz, szavak)
            if len(szavak) == len(nsz) and all(a == b or (a in rovid_szo and b.startswith(a)) or (len(b) == 1 and a.startswith(b))
                                               for a, b in zip(szavak, nsz)):
                monogram.append(n)   # „Ilosvai Varga I.” ↔ „Ilosvai Varga István”, „Kossuth L.” ↔ „Kossuth Lajos”
            elif len(rovid) < len(hosszu) and _reszsorozat(rovid, hosszu):
                alak.append(n)
        if len(monogram) == 1:   # a kiírt rövidítés erősebb, mint a rövid alak („József A. utca”: József Attila, nem József)
            return self._hely(Feloldas(nev, monogram[0], "alak", True, "rövidítés kiírva"), kozep)
        alak += monogram
        if len(alak) == 1 and rovid_szo and len(self.reszek[alak[0]][0]) < len(szavak):
            # a rövidített szó elhagyásával illik csak („Toldi F. köz” → Toldi köz?): javaslat
            return Feloldas(nev, alak[0], "alak", False, "a rövidített szó nélkül illik; ember döntsön", alak)
        if len(alak) == 1:
            nsz = self.reszek[alak[0]][0]
            rovid, hosszu = (szavak, nsz) if len(szavak) < len(nsz) else (nsz, szavak)
            elter = [w for w in hosszu if w not in rovid]
            if elter and (rovid[0] in KERESZTNEVEK or not all(w in KERESZTNEVEK for w in elter)):
                return Feloldas(nev, alak[0], "alak", False, "rövid és hosszú alak, de nem csak keresztnévben tér el; "
                                                            "ember döntsön", alak)
            return self._hely(Feloldas(nev, alak[0], "alak", True, "rövid és hosszú alak"), kozep)
        if len(alak) > 1 and rovid_szo:
            return Feloldas(nev, alak[0], "alak", False, "rövidítés, több lehetséges név; ember döntsön", alak[:3])
        # 3c. más jelleg vagy hiányzó jelleg („Dózsa György utca” → Dózsa György út, „Kölcsey Ferenc” → Kölcsey utca):
        # biztos csak egyetlen jelölttel, és ha a környezet megerősíti; különben javaslat
        # Biztos csak az utca ↔ út csere lehet: a köz, tér, sor, dűlő gyakran külön közterület ugyanazzal a névvel
        # (Körte köz és Körte utca), amely a listáinkból is hiányozhat; a hiányzó jelleg és az eltérő szószám is csak
        # javaslat.
        masjelleg = []
        for n, (nsz, nj) in self.reszek.items():
            if nj == jelleg or not nsz or nsz[0] != szavak[0]:
                continue
            if nsz == szavak or (len(nsz) != len(szavak)
                                 and _reszsorozat(*((szavak, nsz) if len(szavak) < len(nsz) else (nsz, szavak)))):
                masjelleg.append(n)
        if masjelleg:
            n = masjelleg[0]
            p = self.nevek.get(n)
            ok = (len(masjelleg) == 1 and {jelleg, self.reszek[n][1]} == {"utca", "ut"} and self.reszek[n][0] == szavak
                  and kozep is not None and p is not None and _illik(kozep, p)[0])
            mi = "hiányzó jelleg" if not jelleg else "más jelleg (utca, út, köz…)"
            return Feloldas(nev, n, "jelleg", ok, mi + ("" if ok else "; nem egyértelmű, ember döntsön"), masjelleg[:3])
        # 3b. rövid-hosszú alak és elütés együtt („Apáti Abrakovics utca” → Apáti Abkarovics Béla utca): csak javaslat
        kozeli = [n for n, (nsz, nj) in self.reszek.items() if nj == jelleg and len(nsz) > len(szavak) >= 2
                  and nsz[0] == szavak[0] and all(any(_szo_kozel(a, b) for b in nsz[1:]) for a in szavak[1:])]
        if len(kozeli) == 1:
            return Feloldas(nev, kozeli[0], "alak", False, "rövid alak elütéssel; ember döntsön", kozeli)
        # 4. elütés (rövidített névnél nem: a „József A.” nem elütése a „József”-nek)
        if rovid_szo:
            return Feloldas(nev, None, "ismeretlen", False, "rövidített név, nincs hozzá illő létező név")
        alap = "".join(szavak)
        tav = []
        for n, (nsz, nj) in self.reszek.items():
            if nj != jelleg or not nsz:
                continue
            d_ = damerau(alap, "".join(nsz), 2)
            if d_ <= 2:
                tav.append((d_, n))
        tav.sort()
        if tav:
            # 1 betű: biztos, ha a név legalább 6 betű és egyetlen jelölt van;
            # 2 betű: biztos csak legalább 8 betűnél, egyetlen jelölttel ÉS ha a jelölt a környezetébe illik
            #   (a rövid neveknél két hibából könnyen másik létező utca lesz: Bárány → Sármány, Bagoly → Fogoly);
            # 3 vagy több betű: nem javaslunk (lásd lent).
            legjobb, n = tav[0]
            egyetlen = len(tav) == 1
            p = self.nevek.get(n)
            if legjobb == 1:
                biztos = len(alap) >= 6 and (egyetlen or tav[1][0] > 1)
            else:
                biztos = (len(alap) >= 8 and egyetlen and kozep is not None and p is not None
                          and _illik(kozep, p)[0])
            indok = f"elütés ({legjobb} betű eltérés)" + ("" if biztos else "; nem egyértelmű, ember döntsön")
            return self._hely(Feloldas(nev, n, "elires", biztos, indok, [x[1] for x in tav[:3]]), kozep)
        return Feloldas(nev, None, "ismeretlen", False, "nincs hasonló név a listákban (legfeljebb 2 betű eltéréssel)")

    def _hely(self, f: Feloldas, kozep: tuple | None) -> Feloldas:
        """A környezet (pl. körzet) közepétől messze eső jelölt nem biztos."""
        p = self.nevek.get(f.nev)
        if f.biztos and kozep and p:
            ok, d = _illik(kozep, p)
            if not ok:
                f.biztos = False
                f.indok += (f"; a jelölt {d:.1f} km-re esik a környezet legközelebbi ismert pontjától"
                            if isinstance(kozep, list) else f"; a jelölt {d:.1f} km-re esik a környezetétől")
        return f


def _szo_kozel(a: str, b: str) -> bool:
    return a == b or (len(a) >= 6 and damerau(a, b, 2) <= (2 if len(a) >= 9 else 1))


def _reszsorozat(rovid: list, hosszu: list) -> bool:
    """A rövid alak szavai sorrendben megvannak a hosszúban, az első és az utolsó egyezik („hunyadi” ⊂ „hunyadi janos”)."""
    if rovid[0] != hosszu[0]:
        return False
    it = iter(hosszu)
    return all(any(x == y for y in it) for x in rovid)


def kozeppont(pontok: list[tuple]) -> tuple | None:
    pontok = [p for p in pontok if p]
    if not pontok:
        return None
    return (sum(p[0] for p in pontok) / len(pontok), sum(p[1] for p in pontok) / len(pontok))


def jelentes_ir(tetelek: list[dict]) -> dict:
    """A nem pontos feloldások nyilvános jelentése és a döntésre várók összesítése (a reggeli levélhez).
    Egy név egy tétel; ha több helyen is szerepel, a „forrasok” mind felsorolja. A nem biztos tételek a /javitas
    oldalra kerülnek, ahol a látogatók segíthetnek eldönteni, melyik közterületről van szó."""
    from .common import ADATOK, read_json, write_json
    egyedi: dict = {}
    # a városi dokumentumok javaslatai (pipeline/nevkereso.py): a nem biztos, de létező jelölttel bíró nevek
    dok = [t for t in (read_json(ADATOK / "nevkereso" / "jelentes.json", {}) or {}).get("tetelek", [])
           if not t.get("biztos") and t.get("mod") != "ismeretlen" and t.get("nev")]
    dok_tetelek = [{"eredeti": t["eredeti"], "nev": t["nev"], "mod": t["mod"], "biztos": False, "indok": t["indok"],
                    "jeloltek": t.get("jeloltek", []), "kozep": None, "dok": True,
                    "forras": f"városi dokumentum: {c}", "forras_url": f"/dokumentum/{d}"}
                   for t in dok for d, c in zip(t.get("pelda", []), t.get("pelda_cim") or t.get("pelda", []))]
    for t in [*tetelek, *dok_tetelek]:
        e = egyedi.setdefault(t["eredeti"], {**t, "id": azonosito(t["eredeti"]), "forrasok": []})
        hely = {"forras": t["forras"], "url": t.get("forras_url", "")}
        if hely not in e["forrasok"]:
            e["forrasok"].append(hely)
    lista = sorted(egyedi.values(), key=lambda t: (t["biztos"], t["mod"], t["eredeti"]))
    for t in lista:
        t.pop("forras", None)
        t.pop("forras_url", None)
    write_json(JELENTES, {
        "leiras": "Közterületnevek a forrásokban, amelyek nem pontosan egyeznek egy létező szentendrei közterület nevével: "
                  "a javított név, a javítás módja és oka. A biztos javításokat alkalmazzuk (a forrás szövegét nem írjuk "
                  "át, az eredeti név mindig látszik); a többit ember dönti el, ehhez a /javitas oldalon a látogatók "
                  "segítségét kérjük (pipeline/nevfeloldas.py).",
        "tetelek": lista})
    varo = [t for t in lista if not t["biztos"] and not t.get("dok")]
    return {"javitva": sum(1 for t in lista if t["biztos"] and t["mod"] in ("irasmod", "alak", "jelleg", "elires", "kezi")),
            "dontesre_var": len(varo), "pelda": [t["eredeti"] for t in varo[:8]],
            "dokumentumbol": sum(1 for t in lista if t.get("dok"))}


def gepi(f: Feloldas) -> dict:
    """A gépi rész: a szabály (emberi döntésnél nincs), és a hiteles listák, amelyekben a javított név szerepel.
    Független forrásokat számolunk, nem lekérdezéseket: ugyanabból az adatból dolgozó szolgáltatók egynek számítanának."""
    return {"szabaly": None if f.mod in ("kezi", "valodi", "nem_kozterulet") else (f.indok or None),
            "forrasok": list(f.nev_forrasai)}


def tetel(f: Feloldas, forras: str, kozep: tuple | None = None, forras_url: str = "") -> dict:
    """Egy feloldás a jelentéshez: hol láttuk (forrás, link), és a környezet közepe (a /javitas oldal térképéhez)."""
    return {"eredeti": f.eredeti, "nev": f.nev, "mod": f.mod, "biztos": f.biztos, "indok": f.indok, "emberi": f.emberi,
            "gepi": gepi(f),
            "jeloltek": f.jeloltek, "forras": forras, "forras_url": forras_url,
            "kozep": (lambda k: [round(k[0], 5), round(k[1], 5)] if k else None)(
                kozeppont(kozep) if isinstance(kozep, list) else kozep)}


def azonosito(eredeti: str) -> str:
    """A tétel azonosítója a /javitas oldalon és a javaslat-végponton: „nev-” + ékezet nélküli, kötőjeles név."""
    a = unicodedata.normalize("NFKD", eredeti.lower())
    a = "".join(c for c in a if not unicodedata.combining(c))
    return ("nev-" + re.sub(r"[^a-z0-9]+", "-", a).strip("-"))[:80]


if __name__ == "__main__":
    adat = read_json(JELENTES, {}) or {}
    for t in adat.get("tetelek", []):
        if "--lista" in sys.argv and t["biztos"]:
            continue
        jel = "✓" if t["biztos"] else "?"
        hol = "; ".join(h["forras"] for h in t.get("forrasok", []))
        print(f"{jel} {t['eredeti']!r:45} → {t['nev'] or '–':35} {t['mod']:10} {t['indok']}  [{hol}]"
              + (f"  jelöltek: {', '.join(t['jeloltek'])}" if t.get("jeloltek") and not t["biztos"] else ""))
    print("\nDöntés: pipeline/forrasok/kozterulet-nevek.json – pl. "
          + json.dumps({"Barackis köz": {"helyes": "Barackos köz", "indok": "elütés", "datum": "2026-12-13"}}, ensure_ascii=False))
