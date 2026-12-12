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
JELLEG = {"utca", "út", "útja", "tér", "tere", "köz", "sor", "sétány", "fasor", "dűlő", "körút", "lépcső", "part",
          "liget", "park", "lejtő", "domb", "udvar", "lakótelep", "sikátor"}
NEV = re.compile(rf"(?<![{NAGY}{KIS}])(?:(?:dr|ifj|id|özv)\.\s*)?({SZO})\s+({SZO})(?:\s+({SZO}))?(?![{KIS}])")


def _utonev(szo: str) -> bool:
    return szo in UTONEVEK or (szo.endswith("né") and (szo[:-2] in UTONEVEK or szo[:-2] + "a" in UTONEVEK))


def nevek_cserelese(szoveg: str) -> tuple[str, int]:
    """(új szöveg, cserék száma). Csak „Családnév Utónév( Utónév)” alakú, ismert utónevű neveket cserél."""
    db = 0

    def csere(m: re.Match) -> str:
        nonlocal db
        csaladi, uto1, uto2 = m.group(1), m.group(2), m.group(3)
        if not _utonev(uto1) or (uto2 and not _utonev(uto2)):
            return m.group(0)  # nem név, vagy intézmény („Móricz Zsigmond Gimnázium”: a harmadik szó nem utónév)
        utana = szoveg[m.end():m.end() + 30].lstrip()
        kov = re.match(rf"([{NAGY}{KIS}]+)", utana)
        if kov and (kov.group(1).lower() in JELLEG or kov.group(1)[0].isupper()):
            return m.group(0)  # közterület („Kossuth Lajos utca”) vagy intézmény
        db += 1
        return CSERE

    return NEV.sub(csere, szoveg), db


def cim_anonimizalasa(cim: str) -> tuple[str, bool]:
    """(cím, eltakart-e). Csak magánügy jellegű címben cserél."""
    if not cim or not MAGANUGY.search(cim):
        return cim, False
    uj, db = nevek_cserelese(cim)
    return uj, db > 0


def tetel_anonimizalasa(t: dict) -> dict:
    """A tétel címében eltakarja a magánszemélyek nevét; jelzi is („nev_eltakarva”), hogy az olvasó tudja."""
    uj, valtozott = cim_anonimizalasa(t.get("cim", ""))
    if valtozott:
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
                print(f"{t['id']}: {uj if v else t['cim']}")
    print(f"Összesen {db} cím.")
