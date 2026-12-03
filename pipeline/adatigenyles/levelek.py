# SPDX-License-Identifier: EUPL-1.2
"""Levélsablonok. Hangnem: udvarias, határozott, jogszabályra hivatkozó; soha nem fenyegető vagy sértő."""
import datetime
import re


def _datum(d) -> str:
    if isinstance(d, str):
        d = datetime.date.fromisoformat(d[:10])
    return f"{d.year}. {d.month:02d}. {d.day:02d}."


def _alairas(igenylo: dict) -> str:
    szerv = f"\n{igenylo['szervezet']}" if igenylo.get("szervezet") else ""
    return (f"Tisztelettel:\n{igenylo['nev']}{szerv}\n{igenylo['email']}\n\n"
            f"Ez a levél a szentendrei.hu adatigénylő rendszerével készült, az igénylő {igenylo['nev']} "
            f"jóváhagyásával. A válaszát kérem erre a címre küldje: {igenylo['email']}")


def uj_igenyles(azonosito: str, tetel: dict, igenylo: dict, megszolitas: str, idoszak: str) -> tuple[str, str]:
    pontok = "\n".join(f"{i}. {p.format(idoszak=idoszak)}" for i, p in enumerate(tetel["pontok"], 1))
    tablazat = ("\n- a táblázatos adatokat táblázatkezelő formátumban (xlsx, ods vagy csv);" if tetel.get("tablazat") else "")
    dontes = ("\n- az adatigénylés kizárólag már lezárt döntéshozatali eljárásokhoz tartozó iratokra vonatkozik;"
              if tetel.get("dontes_elokeszito") else "")
    targy = f"Közérdekű adatigénylés – {tetel['cim']} [{azonosito}]"
    szoveg = f"""{megszolitas}

Az információs önrendelkezési jogról és az információszabadságról szóló 2011. évi CXII. törvény (a továbbiakban: Infotv.) 28. § (1) bekezdése alapján a következő közérdekű, illetve közérdekből nyilvános adatok megismerését kérem:

{pontok}

Kérem, hogy
- az adatokat elektronikus úton, erre az e-mail címre küldjék meg, az Önöknél meglévő eredeti elektronikus formátumban (Infotv. 30. § (2) bekezdés): szöveges iratot kereshető PDF-ként vagy szerkeszthető dokumentumként;{tablazat} szkennelt másolatot csak olyan iratról, amely kizárólag papíron létezik;{dontes}
- az egyes pontokat egymástól függetlenül kezeljék: ha valamely pont teljesítését megtagadják, azt pontonként, a jogalap és az indokolás megjelölésével közöljék, a többi pont teljesítését ez ne késleltesse;
- ha valamely adatot nem Önök kezelnek, nevezzék meg az adatkezelőt;
- ha egy irat személyes adatot tartalmaz, a személyes adatok kitakarásával küldjék meg az irat többi részét; a közfeladatot ellátó személyek neve, feladatköre és a közfeladatuk ellátásával összefüggő adataik közérdekből nyilvánosak;
- a beérkezésről iktatószámmal ellátott visszaigazolást küldjenek.

Az adatokat elektronikus másolatban, elektronikus úton kérem, ezért költségtérítésre álláspontom szerint nincs ok. Ha mégis költségtérítést kívánnak megállapítani (Infotv. 29. § (3)–(5) bekezdés), kérem, ezt az adatok kiadása előtt, tételes számítással közöljék.

{_alairas(igenylo)}"""
    return targy, szoveg


def kovetes(fajta: str, azonosito: str, igenyles: dict, igenylo: dict, megszolitas: str, **adat) -> tuple[str, str]:
    """Követő levelek. Mindegyik fajtából igénylésenként legfeljebb egy megy ki; utána emberi döntés jön."""
    elkuldve = _datum(igenyles["elkuldve"]) if igenyles.get("elkuldve") else "korábban"
    hiv = f"{elkuldve} napján benyújtott, {azonosito} azonosítójú közérdekű adatigénylésemre" + (
        f" (iktatószám: {igenyles['iktatoszam']})" if igenyles.get("iktatoszam") else "")
    hiv_kapcs = hiv.replace("adatigénylésemre", "adatigénylésemmel") + " kapcsolatban"
    torzs = {
        "emlekezteto": lambda: (
            f"Emlékeztető – {igenyles['targy']}",
            (f"A {hiv_kapcs} jelzem, hogy a {_datum(adat['vallalt_ertesites'])} napján kelt értesítésükben "
             f"megjelölt {_datum(adat['hatarido'])} határidőig" if adat.get("vallalt_ertesites") else
             f"A {hiv_kapcs} jelzem, hogy az Infotv. 29. §-a szerinti {_datum(adat['hatarido'])} határidőig")
            + " a válasz nem érkezett meg hozzám.\n\n"
            "Elképzelhető, hogy az adatszolgáltatás elkészült, csak a megküldése maradt el; ebben az esetben kérem, "
            "küldjék meg most.\n\nHa az igénylés egyes pontjai még nincsenek készen, kérem, a már elkészült részeket "
            "küldjék meg előre, a többit pedig a várható időpont megjelölésével később.\n\nKöszönöm."),
        "formatum": lambda: (
            f"Hiánypótlás: eredeti formátum – {igenyles['targy']}",
            f"Köszönöm a {hiv} küldött választ. A megküldött irat(ok) ({adat['fajlok']}) szkennelt képként vagy olyan "
            f"minőségben érkeztek, amely a tartalom gépi feldolgozását akadályozza ({adat['okok']}).\n\nAz Infotv. 30. § (2) "
            f"bekezdése alapján az adatot az igénylő által kívánt formában kell rendelkezésre bocsátani, ha ez aránytalan "
            f"nehézség nélkül lehetséges. Ha az irat(ok) elektronikus formában is rendelkezésre állnak, kérem, küldjék meg az "
            f"eredeti elektronikus változatot (kereshető PDF, szerkeszthető dokumentum, illetve táblázatfájl)."),
        "indokolas": lambda: (
            f"Az elutasítás indokolása – {igenyles['targy']}",
            f"Köszönöm a {hiv} küldött választ. Az elutasítás az alábbi pont(ok)nál nem jelöl meg jogalapot, illetve "
            f"indokolást: {adat['pontok']}.\n\nKérem, hogy pontonként közöljék, mely jogszabályhely alapján és milyen indokból "
            f"tagadják meg az adatok kiadását, és – ha a megtagadás csak az irat egy részét érinti – a többi részt "
            f"kitakarással küldjék meg."),
        "hianyzo": lambda: (
            f"Hiányzó pontok – {igenyles['targy']}",
            f"Köszönöm a {hiv} küldött választ. A válasz a következő pont(ok)ra nem tér ki: {adat['pontok']}.\n\n"
            f"Kérem e pontok teljesítését, vagy ha valamelyiket megtagadják, a megtagadás jogalapjának és indokának közlését."),
        "kezelo": lambda: (
            f"Az adatkezelő megnevezése – {igenyles['targy']}",
            f"Köszönöm a {hiv} küldött választ, amely szerint a kért adatok egy részét nem Önök kezelik. Kérem, "
            f"nevezzék meg, mely szerv kezeli ezeket az adatokat, hogy hozzá fordulhassak."),
        "honlap": lambda: (
            f"Pontos hivatkozás – {igenyles['targy']}",
            f"Köszönöm a {hiv} küldött választ, amely a kért adatok elérhetőségeként a honlapra utal. A hivatkozott helyen "
            f"a kért adatokat nem találom. Kérem, adják meg az adatok pontos internetcímét, vagy küldjék meg az adatokat."),
    }
    if fajta not in torzs:
        raise ValueError(f"Ismeretlen követőlevél: {fajta}")
    targy, test = torzs[fajta]()
    targy = re.sub(r"\s*\[SZH-\d{4}-\d{4}\]", "", targy).replace("Közérdekű adatigénylés – ", "")
    return f"{targy} [{azonosito}]", f"{megszolitas}\n\n{test}\n\n{_alairas(igenylo)}"


def naih_bejelentes_tervezet(azonosito: str, igenyles: dict, esemenyek: list[dict], igenylo: dict) -> str:
    """Nem küldjük el: tervezet, amelyet az igénylő átnéz, és ő nyújt be a NAIH-hoz (vagy dönt a bírósági útról)."""
    lista = "\n".join(f"- {e['ts'][:10]}: {e['tipus']} {e['adat'].get('osszegzes', '')}".rstrip() for e in esemenyek)
    return f"""TERVEZET – nem került elküldésre

Bejelentés a Nemzeti Adatvédelmi és Információszabadság Hatósághoz (Infotv. 52. §)

Bejelentő: {igenylo['nev']} ({igenylo['email']})
Adatkezelő: {igenyles['cimzett']}
Adatigénylés: {igenyles['targy']} ({azonosito}), benyújtva: {igenyles.get('elkuldve') or '–'}

Az eljárás menete:
{lista}

Kérem a Hatóságot, hogy vizsgálja meg, az adatkezelő az Infotv. 28–31. §-ának megfelelően járt-e el.

Megjegyzés az igénylőnek: a bírósági út határideje az elutasítás közlésétől vagy a határidő eredménytelen elteltétől
számított 30 nap (Infotv. 31. §). A NAIH-eljárás ezt a határidőt nem hosszabbítja meg. Benyújtás előtt érdemes
jogásszal vagy jogsegélyszolgálattal (pl. TASZ, K-Monitor) átnézetni.
"""
