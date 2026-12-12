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


def nevek_cserelese(szoveg: str) -> tuple[str, int]:
    """(új szöveg, cserék száma). A nagybetűs szósorokban keres „Családnév Utónév( Utónév)” és „Xné Családnév Utónév”
    alakú neveket (az utónév ismert magyar utónév); intézmény, közterület és ingatlan neve nem cserélődik."""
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
    for eleje, vege in reversed(cserek):
        szoveg = szoveg[:eleje] + CSERE + szoveg[vege:]
    return szoveg, len(cserek)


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
