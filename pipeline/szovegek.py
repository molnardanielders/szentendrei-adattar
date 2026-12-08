# SPDX-License-Identifier: EUPL-1.2
"""2. lépés: a rendeletek és határozatok dokumentumainak letöltése és a szöveg kinyerése.

A Nextcloud nyilvános megosztási linkjéből a /download végződéssel tölthető le a fájl; a mappán belüli fájl (DAV) és
a régi honlap (archiv.szentendre.hu) feltöltései közvetlenül. Formátumok: PDF, DOCX (beépítve), DOC (antiword, ha nincs:
LibreOffice). Ami nem alakítható szöveggé (ZIP, kép, hiányzó átalakító), az is az archívumba kerül, és az állapotfájl
megjegyzi, hogy ne töltsük le minden éjjel újra.
Kimenet: <adattár>/szoveg/<id>.txt (gitben verziózva). Az eredeti fájl a saját archívumba kerül (data/archiv/,
nem kerül gitbe, de mentjük; lásd archiv.py): egy kicserélt dokumentum minden változata megmarad.
"""
import hashlib
import io
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from html import unescape

from pypdf import PdfReader

from . import archiv
from .common import ADATOK, CACHE, http_get, log, read_json, setup_logging, write_json

ALLAPOT = ADATOK / "szoveg" / "_allapot.json"  # azonosító -> a letöltött fájl SHA-256 lenyomata
MELLEKLET_KORLAT = 300  # futásonként ennyi melléklet kerül az archívumba (kb. 3150 melléklet: néhány éjszaka)
LETOLTES_KORLAT = 400  # futásonként ennyi új fájl: a korábbi évfolyamok (kb. 8500 határozat) így több éjszakára oszlanak


def kinyer(tartalom: bytes) -> str | None:
    if not tartalom.startswith(b"%PDF"):
        return None
    reader = PdfReader(io.BytesIO(tartalom))
    oldalak = [(p.extract_text() or "").strip() for p in reader.pages]
    if not any(oldalak):
        return ""
    # Az oldalakat lapdobás (\f) választja el, így később megmondható, melyik oldalon van egy részlet.
    # Az üres oldalak is megmaradnak, hogy a számozás egyezzen a PDF-fel.
    return "\f".join(oldalak)


def kinyer_docx(tartalom: bytes) -> str | None:
    try:
        with zipfile.ZipFile(io.BytesIO(tartalom)) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
    except (zipfile.BadZipFile, KeyError):
        return None
    bekezdesek = []
    for p in re.findall(r"<w:p[ >].*?</w:p>", xml, re.S):
        p = re.sub(r"<w:tab/>", "\t", p)
        bekezdesek.append(unescape("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p))))
    return "\n".join(b for b in bekezdesek).strip()


DOC_FEJ = "d0cf11e0"  # a régi Word (.doc) fájlok első négy bájtja


def doc_atalakito() -> bool:
    return bool(shutil.which("antiword") or shutil.which("soffice") or shutil.which("libreoffice"))


def kinyer_doc(tartalom: bytes) -> str | None:
    """Régi Word (.doc): antiword, ha nincs, LibreOffice; ha egyik sincs telepítve: None."""
    if shutil.which("antiword"):
        with tempfile.NamedTemporaryFile(suffix=".doc") as f:
            f.write(tartalom)
            f.flush()
            r = subprocess.run(["antiword", "-m", "UTF-8.txt", "-w", "0", f.name], capture_output=True, timeout=120)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.decode("utf-8", "replace").lstrip("\ufeff").strip()
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "be.doc").write_bytes(tartalom)
            subprocess.run([soffice, "--headless", "--convert-to", "txt:Text (encoded):UTF8", "--outdir", d,
                            str(Path(d) / "be.doc")], capture_output=True, timeout=180)
            ki = Path(d) / "be.txt"
            if ki.exists():
                return ki.read_text(encoding="utf-8", errors="replace").lstrip("\ufeff").strip()
    return None


def kinyer_xlsx(tartalom: bytes) -> str | None:
    """Excel-tábla (.xlsx) → szöveg, munkalaponként, soronként tabulátorral; külső csomag nélkül."""
    try:
        z = zipfile.ZipFile(io.BytesIO(tartalom))
        nevek = z.namelist()
        if "xl/workbook.xml" not in nevek:
            return None
        kozos = []
        if "xl/sharedStrings.xml" in nevek:
            xml = z.read("xl/sharedStrings.xml").decode("utf-8", "replace")
            kozos = [unescape("".join(re.findall(r"<t[^>]*>([^<]*)</t>", si)))
                     for si in re.findall(r"<si>(.*?)</si>", xml, re.S)]
        lapok = []
        for nev in sorted(n for n in nevek if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)):
            xml = z.read(nev).decode("utf-8", "replace")
            sorok = []
            for sor in re.findall(r"<row[^>]*>(.*?)</row>", xml, re.S):
                cellak = []
                for attr, belso in re.findall(r"<c([^>]*)>(.*?)</c>", sor, re.S):
                    v = re.search(r"<v>([^<]*)</v>", belso)
                    if 't="s"' in attr and v:
                        i = int(v.group(1))
                        cellak.append(kozos[i] if i < len(kozos) else "")
                    elif 't="inlineStr"' in attr:
                        cellak.append(unescape("".join(re.findall(r"<t[^>]*>([^<]*)</t>", belso))))
                    elif v:
                        cellak.append(unescape(v.group(1)))
                if any(c.strip() for c in cellak):
                    sorok.append("\t".join(cellak))
            lapok.append("\n".join(sorok))
        return "\f".join(lapok).strip()
    except (zipfile.BadZipFile, KeyError, ValueError):
        return None


OCR_ESZKOZOK = ("pdftoppm", "tesseract")


def ocr_elerheto() -> bool:
    return all(shutil.which(e) for e in OCR_ESZKOZOK)


def kinyer_ocr(tartalom: bytes, max_oldal: int) -> tuple[str, int]:
    """Szkennelt PDF szövegfelismeréssel (poppler + tesseract, magyar nyelv). Visszaad: (szöveg, feldolgozott oldalak).

    Legfeljebb max_oldal oldalt dolgoz fel; a gép kímélése miatt a hívó futásonként korlátozza az oldalszámot."""
    if not ocr_elerheto() or max_oldal <= 0:
        return "", 0
    oldalak = []
    with tempfile.TemporaryDirectory() as d:
        be = Path(d) / "be.pdf"
        be.write_bytes(tartalom)
        subprocess.run(["pdftoppm", "-r", "200", "-gray", "-png", "-l", str(max_oldal), str(be), str(Path(d) / "o")],
                       capture_output=True, timeout=1800)
        for kep in sorted(Path(d).glob("o-*.png"), key=lambda p: int(p.stem.split("-")[-1])):
            r = subprocess.run(["tesseract", str(kep), "-", "-l", "hun"], capture_output=True, timeout=600)
            oldalak.append(r.stdout.decode("utf-8", "replace").strip())
    return "\f".join(oldalak), len(oldalak)


def kinyer_barmi(tartalom: bytes) -> str | None:
    """PDF, DOCX, XLSX vagy DOC → szöveg; None, ha a formátum nem alakítható (vagy nincs hozzá átalakító)."""
    if tartalom.startswith(b"%PDF"):
        return kinyer(tartalom)
    if tartalom.startswith(b"PK"):
        szoveg = kinyer_docx(tartalom)
        return szoveg if szoveg is not None else kinyer_xlsx(tartalom)
    if tartalom.startswith(b"\xd0\xcf\x11\xe0"):
        return kinyer_doc(tartalom)
    return None


def letoltheto(url: str) -> bool:
    """A városi dokumentumok: a Nextcloud-megosztás és a régi honlap feltöltései (a Jogszabálytárat a hatalyos.py tölti)."""
    return "nextcloud" in url or "archiv.szentendre.hu/wp-content/uploads/" in url


def letoltesi_url(url: str) -> str:
    """A letöltési cím. A Nextcloud-megosztás linkje /download végződést kap; a mappán belüli fájl (public.php/dav/…)
    és a régi honlap feltöltései közvetlenül letölthetők."""
    if "/public.php/dav/" in url or "nextcloud" not in url:
        return url
    return url.split("?")[0].rstrip("/") + "/download"


def mellekletek_archivalasa(listak: list, allapot: dict, korlat: int = MELLEKLET_KORLAT) -> dict:
    """A rendeletek és határozatok mellékletei az archívumba (szöveg nélkül; a kereshetővé tétel külön lépés).

    Egy mellékletet egyszer töltünk le (az állapotfájl „_mellekletek” kulcsa: URL → lenyomat); a lemezvédelem
    (archiv.lemez_engedi) megállítja, ha fogy a hely."""
    kesz = allapot.setdefault("_mellekletek", {})
    e = {"letoltve": 0, "hibas": 0, "hatravan": 0, "lemez_megallitotta": False}
    for path in listak:
        if path.name.startswith("_"):
            continue
        for t in read_json(path, []):
            for i, url in enumerate(t.get("mellekletek") or [], 1):
                if url in kesz or not letoltheto(url):
                    continue
                if e["letoltve"] >= korlat:
                    e["hatravan"] += 1
                    continue
                if not archiv.lemez_engedi(50_000_000):
                    e["lemez_megallitotta"] = True
                    e["hatravan"] += 1
                    continue
                try:
                    r = http_get(letoltesi_url(url), timeout=300)
                    rek = archiv.ment(r.content, azonosito=f"{t['id']}-m{i:02d}", url=url,
                                      forras="városi fájlmegosztó" if "nextcloud" in url else "archiv.szentendre.hu")
                except Exception as ex:  # noqa: BLE001
                    log.warning("Melléklet nem tölthető le: %s (%s)", url, ex)
                    e["hibas"] += 1
                    continue
                kesz[url] = rek["sha256"]
                e["letoltve"] += 1
    if e["lemez_megallitotta"]:
        log.warning("Mellékletek: a lemezvédelem megállította a letöltést (hátravan %s).", e["hatravan"])
    return e


def run(force: bool = False, oldalak: bool = False, korlat: int = LETOLTES_KORLAT) -> dict:
    """force: mindent újratölt; oldalak: a régi (oldalhatár nélküli) szövegeket újra kinyeri, lehetőleg az archívumból."""
    (ADATOK / "szoveg").mkdir(parents=True, exist_ok=True)
    allapot = read_json(ALLAPOT, {})
    eredmeny = {"frissitett": [], "hibas": [], "szkennelt": [], "uj_valtozat": [], "hatravan": 0}
    # A legújabb évfolyamok elöl: a korlát miatt a friss dokumentumok mindig sorra kerülnek.
    listak = [p for mappa in ("rendeletek", "hatarozatok", "tervezetek", "hatalyos")
              for p in sorted((ADATOK / mappa).glob("*.json"), reverse=True)]
    letoltve = 0
    urlek = {t["id"]: t.get("url", "") for path in listak if not path.name.startswith("_") for t in read_json(path, [])}
    eredmeny["athozva"] = archiv.athoz_gyorsitotarbol(CACHE, urlek)  # egyszeri átállás a régi data/cache/-ből
    for path in listak:
        if path.name.startswith("_"):
            continue
        for t in read_json(path, []):
            if not letoltheto(t.get("url", "")):
                continue  # nincs link, vagy nem városi dokumentum (pl. Jogszabálytár: hatalyos.py tölti le)
            txt = ADATOK / "szoveg" / f"{t['id']}.txt"
            if txt.exists() and not force and not oldalak:
                continue  # a kihirdetett rendelet/határozat szövege nem változik; --force újratölti
            nincs = allapot.get(t["id"], {}).get("nincs_szoveg")
            ujraprobal = nincs == DOC_FEJ and doc_atalakito() and not allapot[t["id"]].get("atalakito_probalva")
            if nincs and not force and not ujraprobal:
                continue  # már letöltöttük (archívumban van), de nem alakítható szöveggé
            if oldalak and txt.exists() and "\f" in txt.read_text(encoding="utf-8"):
                continue  # már oldalhatárokkal készült
            meglevo = archiv.legutobbi(t["id"]) if (oldalak or ujraprobal) else None
            if meglevo is not None:
                tartalom = meglevo  # --oldalak: újrafeldolgozás az archivált fájlból, letöltés nélkül
            else:
                if letoltve >= korlat:
                    eredmeny["hatravan"] += 1
                    continue
                letoltve += 1
                try:
                    tartalom = http_get(letoltesi_url(t["url"]), timeout=120).content
                except Exception as e:  # noqa: BLE001
                    log.warning("Nem tölthető le: %s (%s)", t["szam"], e)
                    eredmeny["hibas"].append(t["szam"])
                    continue
            lenyomat = hashlib.sha256(tartalom).hexdigest()
            forras = "városi fájlmegosztó" if "nextcloud" in t["url"] else "archiv.szentendre.hu"
            if archiv.ment(tartalom, azonosito=t["id"], url=t["url"], forras=forras)["uj_valtozat"] \
                    and t["id"] in allapot and allapot[t["id"]].get("sha256") != lenyomat:
                eredmeny["uj_valtozat"].append(t["szam"])  # a forrás kicserélte a fájlt: a régi is megmarad
            szoveg = kinyer_barmi(tartalom)
            if szoveg is None:
                log.warning("Nem alakítható szöveggé (formátum vagy hiányzó átalakító): %s", t["szam"])
                eredmeny["hibas"].append(t["szam"])
                allapot[t["id"]] = {"sha256": lenyomat, "karakter": 0, "nincs_szoveg": tartalom[:4].hex(),
                                    "atalakito_probalva": doc_atalakito()}  # ha később lesz antiword, újrapróbáljuk
                continue
            if len(szoveg) < 200:
                # Szkennelt PDF: OCR kell hozzá (következő verzió).
                eredmeny["szkennelt"].append(t["szam"])
            txt.write_text(szoveg + "\n", encoding="utf-8")
            allapot[t["id"]] = {"sha256": lenyomat, "karakter": len(szoveg)}
            eredmeny["frissitett"].append(t["szam"])
    eredmeny["mellekletek"] = mellekletek_archivalasa(listak, allapot)
    write_json(ALLAPOT, allapot)
    log.info("Szövegek: frissítve %s, hibás %s, szkennelt %s, hátravan (korlát miatt) %s",
             len(eredmeny["frissitett"]), eredmeny["hibas"], eredmeny["szkennelt"], eredmeny["hatravan"])
    return eredmeny


if __name__ == "__main__":
    setup_logging()
    run(force="--force" in sys.argv, oldalak="--oldalak" in sys.argv)
