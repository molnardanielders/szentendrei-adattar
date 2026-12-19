# SPDX-License-Identifier: EUPL-1.2
"""Az MI-kereső modelljeinek összevetése ugyanazokon a kérdéseken (Claude Haiku / Sonnet / Opus, Mistral Large EU).

Futtatás a szerveren (az API-kulcsok az /etc/szentendrei/env fájlban):
    cd /srv/szentendrei/repo && set -a && . /etc/szentendrei/env && set +a
    .venv/bin/python -m tools.mi_osszevetes                           # minden modell, amihez van kulcs
    .venv/bin/python -m tools.mi_osszevetes --modellek haiku,mistral  # csak ezek
    .venv/bin/python -m tools.mi_osszevetes --kerdesek kerdesek.txt   # soronként egy kérdés
    .venv/bin/python -m tools.mi_osszevetes --kerdesek tools/kerdessor-utcalap.txt --csak-kontextus

A kérdésfájlban soronként egy kérdés; az üres sor beszélgetéseket választ el (egy beszélgetésen belül a kérdések
sorban, az előző kérdésekkel és válaszokkal mint előzménnyel, ahogy a weboldal küldi); a # kezdetű sor megjegyzés.
--csak-kontextus: modellhívás nélkül, ingyen: kérdésenként azt mutatja, mi kerülne a modell elé (a talált
dokumentumok, az utcalap döntése és blokkjai). Egy változtatás előtt és után futtatva a kettő összevethető.

Kimenet: data/osszevetes/<időpont>.html (belső munkaanyag, nem nyilvános). A költség a napi keretbe beszámít.
"""
import argparse
import asyncio
import datetime
import html
import re
import sys
import time

from api import app as mi
from pipeline.common import DATA

KERDESEK = [
    "Mennyibe kerül a parkolás a belvárosban?",
    "Milyen szabályok vonatkoznak a tűzijátékra Szentendrén?",
    "Hogyan számlázzák a távhőt, és mikor kell fizetni?",
    "Mire költ a város a legtöbbet idén?",
    "Hány kutyát vagy macskát tarthatok egy lakásban?",
    "Kivághatok-e egy fát a saját kertemben, és kell-e hozzá engedély?",
    "Mennyi az idegenforgalmi adó?",
    "Mit kell tennem, ha a járdán vagy a közterületen szeretnék kipakolni (közterület-használat)?",
    "Milyen színű lehet a házam homlokzata az óvárosban?",
    "Mit döntött a testület az egészségtervről?",
    "Hogyan működik a hulladékszállítás, és mi a lomtalanítás rendje?",
    "Milyen támogatást kaphatnak a civil szervezetek a várostól?",
    "Kik dönthetnek a város nevében két ülés között, és mikről?",
    "Mi a díszpolgári cím odaítélésének rendje?",
    "Mikor lehet véleményezni egy új rendelettervezetet, és hova kell küldeni?",
    "Van-e szabály a zajos kerti gépek (fűnyíró) használatára?",
    "Milyen gázbeszerzésről döntött a testület?",
    "Mennyibe kerül egy sírhely a köztemetőben?",
]


def beszelgetesek(ut: str) -> list[list[str]]:
    """A kérdésfájl beszélgetései: üres sor választja el őket, a # kezdetű sor megjegyzés."""
    ki, akt = [], []
    for sor in open(ut, encoding="utf-8"):
        sor = sor.strip()
        if sor.startswith("#"):
            continue
        if not sor:
            if akt:
                ki.append(akt)
            akt = []
            continue
        akt.append(sor)
    return ki + ([akt] if akt else [])


def utcalap_sor(e: dict) -> str:
    u = e.get("_utcalap") or {}
    if not u or not (u.get("utcak") or u.get("blokkok")):
        return ""
    return (f'<p class="m">Utcalap: {html.escape(", ".join(u["utcak"]) or "–")}'
            f'{" (az előző kérdésből)" if u.get("orokolt") else ""} · fókusz: {html.escape(u["fokusz"])}'
            f'{" (" + html.escape(", ".join(u["illo"])) + ")" if u.get("illo") else ""} · blokkok: '
            f'{html.escape("; ".join(u["blokkok"]))}</p>')


def kontextus_kartya(e: dict, uzenet: str) -> str:
    """A modell elé kerülő üzenet, olvasható formában (--csak-kontextus)."""
    dok = uzenet.split("\n\nKÉRDÉS:")[0].removeprefix("DOKUMENTUMOK:\n")
    reszek = re.findall(r'<dokumentum szam="(\d+)" tipus="([^"]*)"[^>]*>\n(.*?)</dokumentum>', dok, re.S)
    lista = "".join(
        f'<details{" open" if ("utcalap" in t or "közterület" in t or "hulladék" in t) else ""}><summary>[{n}] '
        f'{html.escape(t)}: {html.escape(sz.splitlines()[0][:120] if sz else "")}</summary><pre>{html.escape(sz.strip())}</pre></details>'
        for n, t, sz in reszek)
    return f'<div class="v">{utcalap_sor(e)}{lista}<p class="m">{len(uzenet)} karakter a modell előtt</p></div>'


def kartya(nev: str, e: dict | None, hiba: str, mp: float) -> str:
    if hiba:
        return f'<div class="v hiba"><h3>{html.escape(nev)}</h3><p>{html.escape(hiba)}</p></div>'
    tok = e.get("_token") or (0, 0)
    forrasok = "".join(f"<li>[{f['n']}] {html.escape(f['cim'])}</li>" for f in e.get("forrasok", []))
    return (f'<div class="v"><h3>{html.escape(nev)}</h3>'
            f'<pre>{html.escape(e["valasz"])}</pre><ol>{forrasok}</ol>'
            f'<p class="m">{mp:.1f} mp · {tok[0]} + {tok[1]} token · {e.get("_usd", 0) * 100:.3f} cent'
            f'{" · <b>CSONKA</b>" if e.get("_csonka") else ""}'
            f'{" · <b>VEGYES ÍRÁS:</b> " + html.escape(", ".join(e["_vegyes"])) if e.get("_vegyes") else ""}</p>'
            f'{utcalap_sor(e)}</div>')


async def egy(kerdes: str, modell: str, elozmeny: list[dict] | None = None) -> tuple[dict | None, str, float]:
    t = time.monotonic()
    try:
        return await mi.valaszol(mi.Kerdes(kerdes=kerdes, elozmeny=elozmeny or []), modell), "", time.monotonic() - t
    except Exception as e:  # noqa: BLE001
        return None, f"Hiba: {getattr(e, 'reszlet', '') or e}", time.monotonic() - t


async def csak_kontextus(beszelgetesek_: list[list[str]]) -> None:
    """Modellhívás nélkül: a modell elé kerülő üzenet kérdésenként (költség nélkül)."""
    elkuldott: dict = {}

    async def hamis_modell(uzenetek, modell):
        elkuldott["uzenet"] = uzenetek[-1]["content"]
        return "(nincs modellhívás)", 0, 0, "kontextus", False
    mi.modell_valasz = hamis_modell
    mi.keret.konyvel = lambda *a, **k: 0.0
    sorok, i = [], 0
    for b in beszelgetesek_:
        elozmeny: list[dict] = []
        for k in b:
            i += 1
            print(f"{i}. {k}", flush=True)
            e = await mi.valaszol(mi.Kerdes(kerdes=k, elozmeny=elozmeny), mi.NYILVANOS_MODELLEK[0])
            elotte = "".join(f"<li>{html.escape(x['kerdes'])}</li>" for x in elozmeny)
            sorok.append(f'<section><h2>{i}. {html.escape(k)}</h2>'
                         + (f'<p class="d">Előzmény:</p><ol class="d">{elotte}</ol>' if elotte else "")
                         + (kontextus_kartya(e, elkuldott.get("uzenet", "")) if e.get("modell") else
                            '<div class="v"><p>Nincs találat: a kereső modellhívás nélkül válaszol.</p></div>')
                         + "</section>")
            elozmeny = elozmeny + [{"kerdes": k, "valasz": "(az előző válasz itt nem készül el)"}]
    kiir("MI-kereső: a modell elé kerülő üzenet", f"{i} kérdés, modellhívás nélkül", "", sorok, 1)


def kiir(cim: str, alcim: str, osszesito: str, sorok: list[str], oszlop: int) -> None:
    most = datetime.datetime.now().strftime("%Y-%m-%d-%H%M")
    ki = DATA / "osszevetes" / f"{most}.html"
    ki.parent.mkdir(parents=True, exist_ok=True)
    ki.write_text(f"""<!doctype html><html lang="hu"><meta charset="utf-8"><title>{html.escape(cim)} {most}</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;max-width:1700px;margin:24px auto;padding:0 16px;color:#161616}}
h2{{font-size:18px;margin:28px 0 8px}}.g{{display:grid;grid-template-columns:repeat({oszlop},minmax(0,1fr));gap:12px}}
.v{{border:1px solid #DADAD4;border-radius:10px;padding:12px;background:#fff;font-size:14px}}.v h3{{margin:0 0 8px;font-size:14px}}
pre{{white-space:pre-wrap;font:inherit;margin:0}}ol{{font-size:12.5px;color:#5F5F5A}}summary{{cursor:pointer}}
.m,.d{{font-size:13px;color:#5F5F5A}}.hiba{{background:#F6DEDB}}table{{border-collapse:collapse;font-size:14px}}
td,th{{border-bottom:1px solid #DADAD4;padding:6px 10px;text-align:left}}</style>
<h1>{html.escape(cim)}</h1><p>{most} · {html.escape(alcim)} · dokumentumonként legfeljebb {mi.DOK_KERET} karakter, {mi.MAX_DOK} dokumentum</p>
{osszesito}
{''.join(sorok)}</html>""", encoding="utf-8")
    print(f"Kész: {ki}")


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--modellek", default="", help="vesszővel: " + ",".join(mi.MODELLEK))
    ap.add_argument("--kerdesek", default="", help="szövegfájl: soronként egy kérdés, üres sor a beszélgetések között")
    ap.add_argument("--csak-kontextus", action="store_true", help="modellhívás nélkül: mi kerülne a modell elé")
    arg = ap.parse_args()
    beszelgetesek_ = beszelgetesek(arg.kerdesek) if arg.kerdesek else [[k] for k in KERDESEK]
    if arg.csak_kontextus:
        await csak_kontextus(beszelgetesek_)
        return
    kert = [m for m in arg.modellek.replace(" ", "").split(",") if m] or list(mi.MODELLEK)
    modellek = [m for m in kert if m in mi.MODELLEK and mi.beallitva(m)]
    if kimaradt := [m for m in kert if m not in modellek]:
        print("Kimarad (ismeretlen vagy nincs kulcs):", ", ".join(kimaradt))
    if not modellek:
        sys.exit("Egyik modellhez sincs kulcs (ANTHROPIC_API_KEY, MISTRAL_API_KEY).")
    nev = {m: f'{mi.MODELLEK[m]["nev"]} ({mi.MODELLEK[m]["ceg"]})' for m in modellek}
    stat = {m: {"usd": 0.0, "mp": 0.0, "ok": 0, "csonka": 0, "hiba": 0} for m in modellek}
    sorok, n = [], 0
    for b in beszelgetesek_:
        elozmeny = {m: [] for m in modellek}  # modellenként a saját korábbi válaszai az előzmény
        for k in b:
            n += 1
            print(f"{n}. {k}", flush=True)
            eredmenyek = await asyncio.gather(*(egy(k, m, elozmeny[m]) for m in modellek))  # párhuzamosan
            kartyak = []
            for m, (e, hiba, mp) in zip(modellek, eredmenyek):
                st = stat[m]
                st["mp"] += mp
                if hiba:
                    st["hiba"] += 1
                    print(f"   {mi.MODELLEK[m]['nev']}: {hiba}", flush=True)
                else:
                    st["ok"] += 1
                    st["usd"] += e.get("_usd", 0)
                    st["csonka"] += bool(e.get("_csonka"))
                elozmeny[m] = elozmeny[m] + [{"kerdes": k, "valasz": (e or {}).get("valasz", "")}]
                kartyak.append(kartya(nev[m], e, hiba, mp))
            sorok.append(f'<section><h2>{n}. {html.escape(k)}</h2><div class="g">{"".join(kartyak)}</div>'
                         f'<p class="d">Melyik a legjobb? ☐ {" ☐ ".join(mi.MODELLEK[m]["nev"] for m in modellek)} ☐ egyforma</p></section>')
    osszesito = "<table><tr><th>Modell</th><th>Válaszolt</th><th>Csonka</th><th>Hiba</th><th>Átlagidő</th><th>Költség</th><th>Egy válasz</th></tr>" + "".join(
        f'<tr><td>{html.escape(nev[m])}</td><td>{st["ok"]} / {n}</td><td>{st["csonka"]}</td><td>{st["hiba"]}</td>'
        f'<td>{st["mp"] / n:.1f} mp</td><td>{st["usd"]:.4f} USD</td><td>{(st["usd"] / max(st["ok"], 1)) * 100:.3f} cent</td></tr>'
        for m, st in stat.items()) + "</table>"
    kiir("MI-kereső összevetés", f"{n} kérdés", osszesito, sorok, len(modellek))
    for m, st in stat.items():
        print(f"  {mi.MODELLEK[m]['nev']}: {st['ok']}/{n} válasz, {st['csonka']} csonka, {st['usd']:.4f} USD, átlag {st['mp'] / n:.1f} mp")


if __name__ == "__main__":
    asyncio.run(main())
