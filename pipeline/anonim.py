# SPDX-License-Identifier: EUPL-1.2
"""Magánszemélyek nevének eltakarása a dokumentumok címében.

Elvünk: a közfeladatot ellátók neve közölhető, a lakosságé nem. A város néhány határozat címében magánszemélyt
nevez meg (pl. „… bérlői tartozásból eredő részletfizetési kérelemről – Kovács János és Kovács Jánosné”). Ezekben a
nevet „magánszemély” szóra cseréljük, mielőtt az adat bárhová kerülne (adattár, API, kereső, dokumentumoldal).

Óvatosan: csak a magánügy jellegű címekben (kérelem, bérlő, részletfizetés, méltányosság, tartozás, kártérítés …),
és csak a „Családnév Utónév” alakú neveket, ahol az utónév egy ismert magyar utónév (vagy annak „-né” alakja).
Közterület („Kossuth Lajos utca”) és intézmény („Móricz Zsigmond Gimnázium”) neve nem cserélődik: ha a név után
közterület-jelleg vagy nagybetűs szó áll, kihagyjuk. A csere nem tökéletes: amit nem ismer fel, azt a „Személyes
adatot jelzek” gombbal lehet jelezni.
"""
import re

CSERE = "magánszemély"

# Magánügyre utaló szavak a címben (kisbetűsítve keresve).
MAGANUGY = re.compile(r"kérelm|bérlő|bérlet|részletfizet|méltányos|tartozás|kártérít|kártalanít|hagyaték|segély|"
                      r"tulajdonos|örökös|panasz|fellebbez|kifogás|hozzájárulás|lakás", re.I)

UTONEVEK = set("""
Ádám Adrián Ákos Albert Alex Alexandra Alfréd Alíz Amália Anasztázia András Andrea Anett Anikó Anita Anna Annamária
Antal Antónia Áron Árpád Attila Barbara Balázs Bálint Béla Bence Benedek Benjámin Bernadett Bertalan Boglárka Bori
Borbála Botond Brigitta Csaba Csilla Dalma Dániel Dávid Dénes Dezső Diána Dominik Dóra Dorina Dorottya Edina Edit
Elemér Elek Elemérné Elvira Emese Emil Emma Endre Enikő Erik Erika Ernő Erzsébet Eszter Éva Evelin Ferenc Flóra
Frigyes Gábor Gabriella Gáspár Gergely Gergő Géza Gizella Gréta Gusztáv Gyöngyi György Györgyi Gyula Hajnalka Hanna
Hédi Helga Henrietta Henrik Hilda Ibolya Ida Ildikó Ilona Imre Imréné Irén Irma István Iván Izabella Jácint Jakab
Jázmin Jenő Jolán Judit Julianna Júlia Jusztina Kálmán Kamilla Károly Katalin Kata Kinga Klára Klaudia Kornél Kornélia
Krisztián Krisztina Kristóf Lajos Lambert László Lázár Lea Lehel Lenke Levente Lili Lilla Lívia Lóránt Lőrinc Lujza
Luca Magdolna Mária Margit Márió Márk Márta Márton Máté Mátyás Melinda Menyhért Mihály Miklós Mira Mónika Nándor
Natália Nikolett Nikoletta Noémi Nóra Norbert Olivér Orsolya Ottó Pál Panna Patrik Péter Petra Piroska Rajmund Réka
Renáta Rezső Richárd Róbert Roland Rozália Rudolf Sándor Sára Sarolta Sebestyén Simon Szabina Szabolcs Szilárd
Szilvia Szófia Tamás Teréz Terézia Tibor Tihamér Tímea Tivadar Tünde Valéria Vanda Vencel Veronika Viktor Viktória
Vilma Vilmos Vince Virág Zita Zoltán Zsófia Zsolt Zsuzsanna Zsuzsa Zsigmond Ágnes Ágota Aladár Amanda Bea Beáta
János József Jenőné Ottília Rozi Erzsi Kató Teri Juli Benedikt Dorka Etelka Fanni Gertrúd Hermina Jolánta Kinga Laura Liliána Marianna Mariann Marcell Milán Nikolasz
""".split())

NAGY = "A-ZÁÉÍÓÖŐÚÜŰ"
KIS = "a-záéíóöőúüű"
SZO = rf"[{NAGY}][{KIS}]+(?:-[{NAGY}][{KIS}]+)?"
# Ami a név után állva közterületre utal (rövidítve is: „u.”, „krt.”), vagy jelzőként („utcai”).
JELLEG = {"utca", "u", "út", "útja", "tér", "tere", "köz", "sor", "sétány", "fasor", "dűlő", "körút", "krt", "lépcső",
          "part", "liget", "park", "lejtő", "domb", "udvar", "lakótelep", "sikátor", "utcai", "úti", "téri", "közi",
          "sori", "parti", "hrsz"}
SOR = re.compile(rf"(?:(?:dr|Dr|ifj|id|özv)\.\s*)?{SZO}(?:\s+{SZO})*")
SZAVAK = re.compile(SZO)


def _utonev(szo: str) -> bool:
    """Ismert utónév, vagy annak „-né” alakja (Jánosné, Gyuláné ← Gyula, Jenőné, Pálné)."""
    if szo in UTONEVEK:
        return True
    if not szo.endswith("né"):
        return False
    tovis = szo[:-2]
    return (tovis in UTONEVEK or tovis + "a" in UTONEVEK
            or (tovis.endswith("á") and tovis[:-1] + "a" in UTONEVEK)
            or (tovis.endswith("é") and tovis[:-1] + "e" in UTONEVEK))


# Gazdasági társaság neve: a szervezetnek nincsenek személyiségi jogai, a cégnév közölhető, akkor is, ha egy ember
# nevét viseli („Dr. Kiss Péter és Társa Bt.”). Az egyéni vállalkozó (e.v.) viszont magánszemély: az ő neve nem.
CEGFORMA = re.compile(r"\s*(?:(?:és|&)\s+Társa\s*)?(?:Bt|Kft|Zrt|Nyrt|Kkt|Rt|Kht|Nkft|Nonprofit)\b\.?")
# Szervezetre utaló szó a címben: ilyenkor a név lehet közfeladatot ellátó személyé (pl. egy városi cég ügyvezetője),
# ezért a gép nem dönt, hanem a tétel „döntésre vár” (a döntésig a név eltakarva marad: ez a visszafordítható irány).
SZERVEZET = re.compile(r"Kht|Kft|Zrt|Nonprofit|Alapítvány|Egyesület|Társaság|ügyvezető|igazgató|intézményvezető|"
                       r"\bpolgármester\b|\bjegyző\b|\bképviselő\b", re.I)  # a „polgármesteri döntés” nem az


def _hely_utana(szoveg: str, poz: int) -> bool:
    """A név után közterület-jelleg, házszám, cégforma vagy kötőjeles folytatás áll: nem magánszemély."""
    utana = szoveg[poz:poz + 30]
    if CEGFORMA.match(utana):
        return True
    if re.match(r"\s*[\d/]", utana):  # házszám: „… 6/a”, „… 12.”
        return True
    if re.match(rf"\s*[–-]\s*[{NAGY}]", utana):  # „… – Anna Margit Múzeum”
        return True
    m = re.match(rf"\s*([{NAGY}{KIS}]+)", utana)
    return bool(m and m.group(1).lower() in JELLEG)


def nev_talalatok(szoveg: str) -> list[tuple[int, int]]:
    """A szövegben talált személynevek helye (eleje, vége): a nagybetűs szósorokban „Családnév Utónév( Utónév)” és
    „Xné Családnév Utónév” alakú nevek (az utónév ismert magyar utónév); intézmény, közterület és ingatlan neve nem."""
    cserek: list[tuple[int, int]] = []
    for sor in SOR.finditer(szoveg):
        szavak = list(SZAVAK.finditer(sor.group(0)))
        i = 0
        while i < len(szavak) - 1:
            w = [x.group(0) for x in szavak]
            hossz = 0
            if i + 2 < len(w) and w[i].endswith("né") and _utonev(w[i + 2]) and not _utonev(w[i + 1]):
                hossz = 3  # „Horváthné Deli Mária”: asszonynév + családnév + utónév
            elif _utonev(w[i + 1]):
                hossz = 3 if i + 2 < len(w) and _utonev(w[i + 2]) else 2
            if hossz:
                vege = i + hossz
                if vege < len(w):  # utána még nagybetűs szó áll: intézmény („Móricz Zsigmond Gimnázium”)
                    i = vege
                    continue
                eleje_poz = sor.start() + szavak[i].start()
                vege_poz = sor.start() + szavak[vege - 1].end()
                elotag = re.search(r"(?:(?:dr|Dr|ifj|id|özv)\.\s*)$", szoveg[max(0, eleje_poz - 6):eleje_poz])
                if elotag:
                    eleje_poz -= len(elotag.group(0))
                if not _hely_utana(szoveg, vege_poz):
                    cserek.append((eleje_poz, vege_poz))
                i = vege
            else:
                i += 1
    return cserek


def _csere(szoveg: str, helyek: list[tuple[int, int]]) -> str:
    for eleje, vege in reversed(helyek):
        szoveg = szoveg[:eleje] + CSERE + szoveg[vege:]
    return szoveg


def nevek_cserelese(szoveg: str) -> tuple[str, int]:
    """(új szöveg, cserék száma): minden talált név helyére „magánszemély” kerül (a címekhez)."""
    helyek = nev_talalatok(szoveg)
    return _csere(szoveg, helyek), len(helyek)


# --- Teljes szöveg -------------------------------------------------------------------------------------------------
# A dokumentumok szövegében a nevek többsége közfeladatot ellátó személyé (aki aláír, előterjeszt, jegyzőkönyvet
# vezet): ezek maradnak. Közfeladatot ellátónak azt tekintjük, akinek a neve az archívum bármely szövegében szerepkörrel
# áll: utána tisztség („polgármester”, „jegyző”, „képviselő” …) vagy aláírás („s. k.”), előtte „Előadó:” és hasonló;
# felsorolásban is („Előadó: A B, C D és E F képviselők”). A magánügyes dokumentumokban minden más név eltakarva.
SZEREP = re.compile(r"(?:s\.\s*k\.|(?:al)?polgármester|(?:al)?jegyző(?:könyvvezető|könyv-hitelesítő)?|"
                    r"képviselő|tanácsnok|elnök|igazgató|ügyvezető|irodavezető|osztályvezető|ügyintéző|főépítész|"
                    r"intézményvezető|vezérigazgató|könyvvizsgáló|főjegyző|kormánymegbízott|országgyűlési)", re.I)
ELOTTE = re.compile(r"(?:Előadó|Előterjesztő|Ügyintéző|Készítette|Felelős|Jelen\s+vannak|Jelen\s+van|Elnök|"
                    r"Jegyzőkönyvvezető|Hitelesítő)k?\s*:\s*$", re.I)
_KOTO = re.compile(r"\s*(?:,|és|valamint)\s*$")


def nev_kulcs(nev: str) -> str:
    """Összevetéshez: „dr.  Kiss\nPéter” → „kiss péter”."""
    nev = re.sub(r"^(?:dr|ifj|id|özv)\.\s*", "", nev.strip(), flags=re.I)
    return " ".join(nev.split()).lower()


def _csoportok(szoveg: str, helyek: list[tuple[int, int]]) -> list[list[tuple[int, int]]]:
    """Felsorolások: az egymás után álló, csak vesszővel / „és”-sel elválasztott nevek egy csoport."""
    ki: list[list[tuple[int, int]]] = []
    for h in helyek:
        if ki and _KOTO.match(szoveg[ki[-1][-1][1]:h[0]]) and len(szoveg[ki[-1][-1][1]:h[0]]) < 15:
            ki[-1].append(h)
        else:
            ki.append([h])
    return ki


def _szerepben(szoveg: str, csoport: list[tuple[int, int]]) -> bool:
    utana = szoveg[csoport[-1][1]:csoport[-1][1] + 40]
    elotte = szoveg[max(0, csoport[0][0] - 40):csoport[0][0]]
    return bool(re.match(r"[\s,]*(?:dr\.\s*)?" + SZEREP.pattern, utana, re.I) or ELOTTE.search(elotte))


# Hivatása gyakorlása közben szereplő személy (értékbecslő, tervező, köztéri mű alkotója): a neve közölhető, mert a
# közvagyonnal való gazdálkodás vagy közügy része (Infotv. 27. § (3)), de CSAK ott, ahol a szakmája mellett áll. Nem
# kerül a „hivatalos” listára: máshol ugyanő lehet vevő vagy bérlő, és ott magánszemélyként védendő.
SZAKMA = re.compile(r"[\s,]*(?:ingatlan[\s-]*)?(?:értékbecslő|forgalmiérték-becslő|igazságügyi\s+szakértő|"
                    r"szakértő|tervező|építész|szobrász|festőművész|képzőművész|művész|restaurátor|fotográfus|"
                    r"közjegyző|végrehajtó|ügyvéd)", re.I)
MU = re.compile(r"\s*:\s*[^\n]{1,80}?\bcímű\b")  # „X: Dalmátok angyala című köztéri alkotása”


def _szakmaban(szoveg: str, csoport: list[tuple[int, int]]) -> bool:
    utana = szoveg[csoport[-1][1]:csoport[-1][1] + 100]
    return bool(SZAKMA.match(utana) or MU.match(utana))


def hivatalos_nevek(szovegek) -> set[str]:
    """Az archívum szövegeiből azok a nevek, amelyek valahol szerepkörrel állnak (közfeladatot ellátók)."""
    ki: set[str] = set()
    for szoveg in szovegek:
        if not szoveg:
            continue
        for cs in _csoportok(szoveg, nev_talalatok(szoveg)):
            if _szerepben(szoveg, cs):
                ki.update(nev_kulcs(szoveg[a:b]) for a, b in cs)
    return ki


def szoveg_anonimizalasa(szoveg: str, hivatalos: set[str] = frozenset()) -> tuple[str, int]:
    """(új szöveg, cserék száma): a magánügyes dokumentum szövegében eltakarja a neveket, kivéve a közfeladatot
    ellátókét (az archívumban szerepkörrel álló, vagy itt szerepkörrel álló nevek) és a hivatásuk gyakorlása közben,
    a szakmájuk mellett álló személyekét (értékbecslő, köztéri mű alkotója …)."""
    helyek = []
    for cs in _csoportok(szoveg, nev_talalatok(szoveg)):
        if _szerepben(szoveg, cs) or _szakmaban(szoveg, cs):
            continue
        helyek += [h for h in cs if nev_kulcs(szoveg[h[0]:h[1]]) not in hivatalos]
    return _csere(szoveg, helyek), len(helyek)


def maganugy(cim: str) -> bool:
    """A cím magánügyre utal (kérelem, bérlet, tartozás …): ilyenkor a nevek eltakarandók."""
    return bool(cim and MAGANUGY.search(cim))


def cim_anonimizalasa(cim: str) -> tuple[str, bool]:
    """(cím, eltakart-e). Csak magánügy jellegű címben cserél."""
    if not cim or not MAGANUGY.search(cim):
        return cim, False
    uj, db = nevek_cserelese(cim)
    return uj, db > 0


def ketes(cim: str) -> bool:
    """A cím magánügyre és szervezetre is utal: lehet, hogy a név közfeladatot ellátó személyé. Ember döntsön."""
    return bool(SZERVEZET.search(cim))


def dontesek() -> dict:
    """A kétes esetekben hozott döntések: azonosító → {dontes: „marad” | „eltakar”, indok, datum, ki}."""
    from .common import ROOT, read_json
    return {k: v for k, v in read_json(ROOT / "pipeline" / "forrasok" / "anonim-dontesek.json", {}).items()
            if not k.startswith("_")}


def tetel_anonimizalasa(t: dict, dontes: dict | None = None) -> dict:
    """A tétel címében eltakarja a magánszemélyek nevét, és jelzi („nev_eltakarva”). Kétes esetben a döntésig
    eltakarja, és „nev_dontesre_var” jelzést tesz rá; ha döntés van („marad”), a cím változatlan."""
    d = (dontes or {}).get(t.get("id", ""))
    if d and d.get("dontes") == "marad":
        t.pop("nev_eltakarva", None)
        t.pop("nev_dontesre_var", None)
        return t
    if d:
        t.pop("nev_dontesre_var", None)            # döntés született („eltakar”): már nem vár
    uj, valtozott = cim_anonimizalasa(t.get("cim", ""))
    if valtozott:
        if ketes(t["cim"]) and not d:
            t["nev_dontesre_var"] = True
        t["cim"] = uj
        t["nev_eltakarva"] = True
    return t

if __name__ == "__main__":
    # Próba: mely határozatcímekben takarna el nevet (az új címmel; az eredeti a forrásnál olvasható).
    from .common import ADATOK, read_json
    db = 0
    for path in sorted((ADATOK / "hatarozatok").glob("[!_]*.json")):
        for t in read_json(path, []):
            uj, v = cim_anonimizalasa(t.get("cim", ""))
            if v or t.get("nev_eltakarva"):
                db += 1
                jel = " [DÖNTÉSRE VÁR]" if (v and ketes(t["cim"])) or t.get("nev_dontesre_var") else ""
                print(f"{t['id']}{jel}: {uj if v else t['cim']}")
    print(f"Összesen {db} cím.")
