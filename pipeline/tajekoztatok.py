# SPDX-License-Identifier: EUPL-1.2
"""Tájékoztató szakaszok a térképes oldalak mellé (parkolás, hulladék), naponta a város hivatalos oldalairól.

A szentendre.hu szerkesztett oldalairól a megnevezett szakaszokat (címsortól a következő azonos szintű címsorig)
szó szerint átvesszük, csak a formázást egyszerűsítjük (bekezdés, lista, táblázat, link). Így a díjak, a
zónakódok, a regisztráció és az ügyfélfogadás mindig a forrás szerinti, kézzel semmit nem írunk át.
Mellette a téma friss városi hírei (pl. a hulladékudvar költözése), és figyeljük, megjelenik-e Szentendre a MOHU
hulladékudvar-listáján (onnantól az lesz a hulladékudvar elsődleges forrása).

Nincs csendes kihagyás: ha egy szakasz eltűnik vagy átnevezik, a reggeli levél szól, és az előző szöveg marad.
Kimenet: <adattár>/api/v1/tajekoztatok.json.  Futtatás kézzel: python -m pipeline.tajekoztatok
"""
import datetime
import json
import re
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup, NavigableString, Tag

from .common import DATA, SITE_API, ellenorzes_rogzit, http_get, log, read_json, setup_logging, write_json

KIMENET = SITE_API / "tajekoztatok.json"
HIR_FAJL = DATA / "tajekoztatok" / "hirek.json"
TZ = ZoneInfo("Europe/Budapest")
SZ = "https://szentendre.hu"

TEMAK = {
    "parkolas": {
        "cim": "Díjak, fizetés, kedvezményes regisztráció",
        "szakaszok": [
            (f"{SZ}/elet-a-varosban/kozlekedes-es-parkolas/parkolas/parkolasi-dijak-es-zonak",
             [r"^Aktuális parkolási díjak", r"^Jegyvásárlás és mobilparkolás"]),
            (f"{SZ}/elet-a-varosban/kozlekedes-es-parkolas/parkolas/parkolasi-kedvezmeny-szentendreieknek",
             [r"kedvezményes parkolás díjai", r"^Gépjármű-regisztráció", r"^Fontos tudnivalók", r"^Parkolási ügyfélszolgálat"]),
        ],
        "hirek": {"minta": r"parkol|behajt", "napok": 60, "oldalak": [f"{SZ}/hirek", f"{SZ}/hirek/kozlekedes"]},
    },
    "hulladek": {
        "cim": "Hulladékudvar, lom, zöldhulladék",
        "szakaszok": [
            (f"{SZ}/elet-a-varosban/zold-szentendre/hulladek-mit-hova",
             [r"^Mi legyen a lommal", r"^Zöldhulladék és fenyőfa", r"^Hová viheted"]),
        ],
        "hirek": {"minta": r"hulladék|\blom\b|lomtalan|szemét|\bkuka", "napok": 120, "oldalak": [f"{SZ}/hirek", f"{SZ}/hirek/zold-szentendre"]},
        "figyelo": {"url": "https://mohubudapest.hu/szelektiv-hulladekgyujto-udvarok.html", "minta": r"Szentendr",
                    "uzenet": "A MOHU hulladékudvar-listáján megjelent Szentendre: érdemes a hulladékudvar adatait "
                              "(cím, nyitvatartás) innen bekötni."},
    },
}

ENGEDETT = {"p", "ul", "ol", "li", "table", "thead", "tbody", "tr", "th", "td", "strong", "b", "em", "br", "a", "h4"}
SZINT = {"h2": 2, "h3": 3, "h4": 4}


def _szoveg(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).replace("\xa0", " ").strip() if el else ""


def _cimsor_szint(el: Tag) -> int | None:
    if el.name in SZINT:
        return SZINT[el.name]
    if el.name == "p":  # csak félkövér szövegből álló bekezdés: alcím
        tartalom = [c for c in el.contents if not (isinstance(c, NavigableString) and not c.strip())]
        if tartalom and all(isinstance(c, Tag) and c.name in ("strong", "b") for c in tartalom) and _szoveg(el):
            return 5
    return None


def tisztit(el: Tag) -> str:
    """Egy elem biztonságos HTML-je: csak az engedett címkék, attribútum nélkül (a link csak http(s) href-fel)."""
    def bejar(n) -> str:
        if isinstance(n, NavigableString):
            from html import escape
            return escape(str(n).replace("\xa0", " "))
        if not isinstance(n, Tag) or n.name in ("script", "style", "img", "svg", "iframe"):
            return ""
        belso = "".join(bejar(c) for c in n.contents)
        if n.name not in ENGEDETT:
            return belso
        if n.name == "a":
            href = (n.get("href") or "").strip()
            if href.startswith("/"):
                href = SZ + href
            href = re.sub(r"[?&]utm_[^&#]*", "", href)   # követőparaméter nélkül
            if not re.match(r"^https?://", href):
                return belso
            from html import escape
            return f'<a href="{escape(href)}">{belso}</a>'
        if n.name == "br":
            return "<br>"
        return f"<{n.name}>{belso}</{n.name}>"
    h = bejar(el)
    return re.sub(r"<p>\s*</p>|<(strong|b)>\s*</\1>", "", h).strip()


def szakasz(html: str, minta: str) -> dict:
    """A mintára illő címsorú szakasz: {"cim", "html"}; a következő azonos vagy magasabb szintű címsorig tart."""
    leves = BeautifulSoup(html, "html.parser")
    re_minta = re.compile(minta, re.I)
    for blokk in leves.select(".wysiwyg-content"):      # a szakasz a saját szerkesztett blokkjában marad
        talalat = _blokkbol(blokk.find_all(recursive=False), re_minta)
        if talalat:
            return talalat
    raise ValueError(f"nem találom a(z) „{minta}” szakaszt")


def _blokkbol(elemek: list, re_minta) -> dict | None:
    from html import escape
    for i, el in enumerate(elemek):
        szint = _cimsor_szint(el)
        if szint and re_minta.search(_szoveg(el)):
            darabok = []
            for kov in elemek[i + 1:]:
                k = _cimsor_szint(kov)
                if k and k <= szint:
                    break
                if k and kov.name in SZINT:   # valódi alcím a szakaszon belül
                    darabok.append(f"<h4>{escape(_szoveg(kov))}</h4>")
                    continue
                if kov.name == "div" and kov.find("table"):
                    darabok.append(tisztit(kov.find("table")))
                    continue
                d = tisztit(kov)
                if d and not re.fullmatch(r"<p>\s*</p>", d):
                    darabok.append(d if kov.name in ENGEDETT or kov.find("table") else f"<p>{d}</p>")
            tartalom = "\n".join(x for x in darabok if x and x != "<p></p>")
            if not tartalom:
                raise ValueError(f"a(z) „{_szoveg(el)}” szakasz üres")
            return {"cim": _szoveg(el), "html": tartalom}
    return None


def _hirek(tema: str, beall: dict, ma: datetime.date, gondok: dict, letolto) -> list[dict]:
    from .ugyintezes import szentendre_hirek
    regi = read_json(HIR_FAJL, {}) or {}
    latott = {(h["cim"], h["datum"]): h for h in regi.get(tema, [])}   # ugyanaz a hír több rovatban is megjelenhet
    for url in beall["oldalak"]:
        try:
            for h in szentendre_hirek(letolto(url, timeout=60).text, beall["minta"], ma, beall["napok"]):
                latott.setdefault((h["szoveg"], h["datum"]), {"cim": h["szoveg"], "datum": h["datum"], "url": h["forras"]})
        except Exception as e:  # noqa: BLE001
            gondok[f"tajekoztato:hirek:{tema}:{url}"] = f"Tájékoztatók ({tema}): a hírek nem frissültek ({e}) – {url}"
    hatar = (ma - datetime.timedelta(days=beall["napok"])).isoformat()
    lista = sorted((h for h in latott.values() if h["datum"] >= hatar), key=lambda h: h["datum"], reverse=True)
    regi[tema] = lista
    write_json(HIR_FAJL, regi)
    return lista


def run(ma: datetime.date | None = None, letolto=http_get) -> dict:
    ma = ma or datetime.datetime.now(TZ).date()
    elozo = read_json(KIMENET, {}) or {}
    gondok, esemenyek, ki = {}, [], {"frissitve": ma.isoformat(), "temak": {}}
    gyorsitotar = {}

    def letolt(url):
        if url not in gyorsitotar:
            gyorsitotar[url] = letolto(url, timeout=60).text
        return gyorsitotar[url]

    for kulcs, beall in TEMAK.items():
        regi_szak = {(s["forras"], s["minta"]): s for s in (elozo.get("temak", {}).get(kulcs, {}).get("szakaszok") or [])}
        szakaszok = []
        for url, mintak in beall["szakaszok"]:
            for minta in mintak:
                try:
                    s = szakasz(letolt(url), minta)
                    regi = regi_szak.get((url, minta))
                    if regi and regi.get("html") != s["html"]:
                        esemenyek.append(f"Tájékoztató változott a forrásoldalon: „{s['cim']}” – {url}")
                    szakaszok.append({**s, "forras": url, "minta": minta, "ellenorizve": ma.isoformat()})
                except Exception as e:  # noqa: BLE001 – az előző szöveg marad
                    log.warning("Tájékoztató (%s, %s): %s", kulcs, minta, e)
                    gondok[f"tajekoztato:{kulcs}:{minta}"] = f"Tájékoztató ({kulcs}): {e} – {url}"
                    if (url, minta) in regi_szak:
                        r = regi_szak[(url, minta)]
                        szakaszok.append(dict(r, utoljara_frissult=r.get("utoljara_frissult") or r.get("ellenorizve")))
        tema = {"cim": beall["cim"], "szakaszok": szakaszok}
        if beall.get("hirek"):
            tema["hirek"] = _hirek(kulcs, beall["hirek"], ma, gondok, letolto)
        f = beall.get("figyelo")
        if f:
            try:
                if re.search(f["minta"], BeautifulSoup(letolt(f["url"]), "html.parser").get_text(" ")):
                    gondok[f"tajekoztato:figyelo:{kulcs}"] = f"{f['uzenet']} – {f['url']}"
            except Exception as e:  # noqa: BLE001
                gondok[f"tajekoztato:figyelo:{kulcs}:hiba"] = f"Tájékoztató ({kulcs}): a figyelt oldal nem olvasható ({e}) – {f['url']}"
        ki["temak"][kulcs] = tema
    write_json(KIMENET, ki)
    db = sum(len(t["szakaszok"]) for t in ki["temak"].values())
    ellenorzes_rogzit("tajekoztatok", {"szakaszok": db})
    log.info("Tájékoztatók: %s szakasz.", db)
    return {"szakaszok": db, "gondok": gondok, "esemenyek": esemenyek}


if __name__ == "__main__":
    setup_logging()
    print(json.dumps(run(), ensure_ascii=False, indent=2))
