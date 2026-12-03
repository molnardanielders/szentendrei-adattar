# SPDX-License-Identifier: EUPL-1.2
"""A kapott iratok minőségvizsgálata: kereshető-e, milyen felbontású, nem szkennelték-e be a gépelt szöveget.

A gép csak tényeket mér; a „szándékosan rontott” minősítés emberi döntés.
"""
import io
import shutil

from pypdf import PdfReader

from . import metaadat

JO_FORMATUMOK = {".docx", ".odt", ".xlsx", ".ods", ".csv", ".txt", ".rtf", ".json", ".xml"}
SZOVEG_KUSZOB = 40       # ennyi karakter alatt az oldalt képesnek tekintjük
DPI_GYENGE, DPI_ROSSZ = 150, 100


def _ocr_probalkozas(kep):
    """Ha van Tesseract a szerveren, megnézzük, gépelt szöveg-e a kép. Visszaad: (karakterszám, átlagos biztonság) vagy None."""
    if not shutil.which("tesseract"):
        return None
    try:
        import pytesseract  # opcionális függőség
        d = pytesseract.image_to_data(kep, lang="hun", output_type=pytesseract.Output.DICT)
    except Exception:  # noqa: BLE001
        return None
    szavak = [(w, float(c)) for w, c in zip(d["text"], d["conf"]) if w.strip() and float(c) >= 0]
    if not szavak:
        return 0, 0.0
    return sum(len(w) for w, _ in szavak), sum(c for _, c in szavak) / len(szavak)


def vizsgal(fajlnev: str, tartalom: bytes, tablazatot_kertunk: bool = False) -> dict:
    kit = ("." + fajlnev.rsplit(".", 1)[-1].lower()) if "." in fajlnev else ""
    eredmeny = {"fajl": fajlnev, "formatum": kit, "oldalak": 0, "kepes_oldalak": 0, "min_dpi": None,
                "ocr": None, "jelzesek": [], "metaadat": metaadat.kinyer(fajlnev, tartalom)}
    jel = eredmeny["jelzesek"]
    if kit in JO_FORMATUMOK:
        return eredmeny
    if kit in {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".gif", ".bmp"}:
        jel.append({"kod": "kepfajl", "pont": 2, "ok": "Az irat képfájlként érkezett, nem dokumentumként."})
        return eredmeny
    if kit != ".pdf" and not tartalom.startswith(b"%PDF"):
        return eredmeny
    try:
        r = PdfReader(io.BytesIO(tartalom))
    except Exception as e:  # noqa: BLE001
        jel.append({"kod": "serult", "pont": 2, "ok": f"A PDF nem nyitható meg: {e}"})
        return eredmeny
    if r.is_encrypted:
        jel.append({"kod": "titkositott", "pont": 2, "ok": "A PDF jelszóval vagy korlátozással védett."})
        try:
            r.decrypt("")
        except Exception:  # noqa: BLE001
            return eredmeny
    eredmeny["oldalak"] = len(r.pages)
    dpik, legnagyobb_kep = [], None
    for oldal in r.pages:
        szoveg = (oldal.extract_text() or "").strip()
        try:
            kepek = list(oldal.images)
        except Exception:  # noqa: BLE001
            kepek = []
        if len(szoveg) < SZOVEG_KUSZOB and kepek:
            eredmeny["kepes_oldalak"] += 1
            szel_huvelyk = float(oldal.mediabox.width) / 72 or 1
            for k in kepek:
                try:
                    px = k.image.width
                    dpik.append(px / szel_huvelyk)
                    if legnagyobb_kep is None or px > legnagyobb_kep.width:
                        legnagyobb_kep = k.image
                except Exception:  # noqa: BLE001
                    continue
    if dpik:
        eredmeny["min_dpi"] = round(min(dpik))
    n, kepes = eredmeny["oldalak"], eredmeny["kepes_oldalak"]
    if n and kepes / n >= 0.5:
        if legnagyobb_kep is not None:
            eredmeny["ocr"] = _ocr_probalkozas(legnagyobb_kep)
        ocr = eredmeny["ocr"]
        if ocr and ocr[0] > 400 and ocr[1] > 75:
            jel.append({"kod": "szkennelt_gepelt", "pont": 3,
                        "ok": "Gépelt, elektronikusan készült szöveget küldtek beszkennelve, kereshetetlen képként."})
        else:
            jel.append({"kod": "kepes_pdf", "pont": 2, "ok": f"{kepes} / {n} oldal csak képet tartalmaz, kereshető szöveg nélkül."})
    if eredmeny["min_dpi"] is not None:
        if eredmeny["min_dpi"] < DPI_ROSSZ:
            jel.append({"kod": "felbontas", "pont": 3, "ok": f"Nagyon alacsony felbontás: kb. {eredmeny['min_dpi']} dpi."})
        elif eredmeny["min_dpi"] < DPI_GYENGE:
            jel.append({"kod": "felbontas", "pont": 1, "ok": f"Alacsony felbontás: kb. {eredmeny['min_dpi']} dpi."})
    if tablazatot_kertunk:
        jel.append({"kod": "tablazat_helyett", "pont": 2, "ok": "Táblázatfájlt kértünk, PDF érkezett."})
    return eredmeny
