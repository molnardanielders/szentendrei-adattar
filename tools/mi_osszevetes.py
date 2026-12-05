# SPDX-License-Identifier: EUPL-1.2
"""Az MI-kereső két szolgáltatójának összevetése ugyanazokon a kérdéseken (Claude Haiku ↔ Mistral Large, EU).

Futtatás a szerveren (mindkét API-kulcs az /etc/szentendrei/env fájlban):
    cd /srv/szentendrei/repo && set -a && . /etc/szentendrei/env && set +a
    .venv/bin/python -m tools.mi_osszevetes                 # a beépített kérdéslista
    .venv/bin/python -m tools.mi_osszevetes kerdesek.txt    # soronként egy kérdés

Kimenet: data/osszevetes/<időpont>.html (belső munkaanyag, nem nyilvános). A költség a napi keretbe beszámít.
"""
import asyncio
import datetime
import html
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


def kartya(nev: str, e: dict | None, hiba: str, mp: float) -> str:
    if hiba:
        return f'<div class="v hiba"><h3>{html.escape(nev)}</h3><p>{html.escape(hiba)}</p></div>'
    tok = e.get("_token") or (0, 0)
    forrasok = "".join(f"<li>[{f['n']}] {html.escape(f['cim'])}</li>" for f in e.get("forrasok", []))
    return (f'<div class="v"><h3>{html.escape(nev)} <small>{html.escape(str(e.get("modell")))}</small></h3>'
            f'<pre>{html.escape(e["valasz"])}</pre><ol>{forrasok}</ol>'
            f'<p class="m">{mp:.1f} mp · {tok[0]} + {tok[1]} token · {e.get("_usd", 0) * 100:.3f} cent'
            f'{" · <b>CSONKA</b>" if e.get("_csonka") else ""}</p></div>')


async def egy(kerdes: str, szolgaltato: str) -> tuple[dict | None, str, float]:
    t = time.monotonic()
    try:
        return await mi.valaszol(mi.Kerdes(kerdes=kerdes), szolgaltato), "", time.monotonic() - t
    except Exception as e:  # noqa: BLE001
        return None, f"Hiba: {getattr(e, 'reszlet', '') or e}", time.monotonic() - t


async def main() -> None:
    kerdesek = KERDESEK
    if len(sys.argv) > 1:
        kerdesek = [s.strip() for s in open(sys.argv[1], encoding="utf-8") if s.strip()]
    szolgaltatok = [s for s in ("anthropic", "mistral") if mi.beallitva(s)]
    if not szolgaltatok:
        sys.exit("Egyik szolgáltató kulcsa sincs beállítva (ANTHROPIC_API_KEY, MISTRAL_API_KEY).")
    nevek = {"anthropic": "Claude (Anthropic, USA)", "mistral": "Mistral (EU)"}
    sorok, osszeg = [], {s: 0.0 for s in szolgaltatok}
    for i, k in enumerate(kerdesek, 1):
        print(f"{i}/{len(kerdesek)} {k}", flush=True)
        kartyak = []
        for s in szolgaltatok:
            e, hiba, mp = await egy(k, s)
            if hiba:
                print(f"   {nevek[s]}: {hiba}", flush=True)
            osszeg[s] += (e or {}).get("_usd", 0)
            kartyak.append(kartya(nevek[s], e, hiba, mp))
        sorok.append(f'<section><h2>{i}. {html.escape(k)}</h2><div class="g">{"".join(kartyak)}</div>'
                     f'<p class="d">Melyik a jobb? ☐ {" ☐ ".join(nevek[s] for s in szolgaltatok)} ☐ egyforma</p></section>')
    most = datetime.datetime.now().strftime("%Y-%m-%d-%H%M")
    ki = DATA / "osszevetes" / f"{most}.html"
    ki.parent.mkdir(parents=True, exist_ok=True)
    koltes = " · ".join(f"{nevek[s]}: {osszeg[s]:.4f} USD" for s in szolgaltatok)
    ki.write_text(f"""<!doctype html><html lang="hu"><meta charset="utf-8"><title>MI-kereső összevetés {most}</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;max-width:1200px;margin:24px auto;padding:0 16px;color:#161616}}
h2{{font-size:18px;margin:28px 0 8px}}.g{{display:grid;grid-template-columns:repeat({len(szolgaltatok)},1fr);gap:12px}}
.v{{border:1px solid #DADAD4;border-radius:10px;padding:12px;background:#fff}}.v h3{{margin:0 0 8px;font-size:15px}}
.v small{{color:#5F5F5A;font-weight:400}}pre{{white-space:pre-wrap;font:inherit;margin:0}}ol{{font-size:13px;color:#5F5F5A}}
.m,.d{{font-size:13px;color:#5F5F5A}}.hiba{{background:#F6DEDB}}</style>
<h1>MI-kereső összevetés</h1><p>{most} · {len(kerdesek)} kérdés · költség: {koltes}</p>{''.join(sorok)}</html>""", encoding="utf-8")
    print(f"Kész: {ki}\nKöltség: {koltes}")


if __name__ == "__main__":
    asyncio.run(main())
