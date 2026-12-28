# SPDX-License-Identifier: EUPL-1.2
"""A napi futás: letöltés → szövegkinyerés → adattár és API építése.

Minden futásról összefoglaló kerül a <adattár>/futasok/<dátum>.json fájlba: ez a gépi napló.
Hiba esetén a korábbi adattár érintetlen marad, és a kilépési kód 1.
"""
import datetime
import resource
import shutil
import sys
import traceback

from . import (epites, forrasfigyelo, hatalyos, hatarozatok, hulladek_figyelo, kozteruletek, rendeletek, szovegek,
               tervezetek, ulesanyagok, ulesdokumentumok)
from .cegek import dokumentumok as cegdokumentumok
from .common import ADATOK, VERSION, ellenorzes_rogzit, log, setup_logging, write_json


def main() -> int:
    setup_logging()
    kezdes = datetime.datetime.now(datetime.timezone.utc)
    futas = {"verzio": VERSION, "kezdes": kezdes.isoformat(timespec="seconds"), "lepesek": {}, "siker": False}
    try:
        try:  # a webapp elfogadott emberi javításai: az API nem írhatja a nyilvános adattárat, ezért innen másoljuk ki,
            # még a névfeloldás és a közterület-oldalak előtt (api/fiok.py)
            from api import fiok
            futas["lepesek"]["emberi_javitasok"] = {"valtozott": fiok.kimasol()}
        except Exception as e:  # noqa: BLE001
            log.error("Emberi javítások: %s", e)
            futas["lepesek"]["emberi_javitasok"] = {"hiba": str(e)}
        futas["lepesek"]["rendeletek"] = rendeletek.run()
        try:
            futas["lepesek"]["hatarozatok"] = hatarozatok.run()
        except Exception as e:  # noqa: BLE001 – a határozatok hibája ne állítsa meg a rendeleteket
            log.error("Határozatok: %s", e)
            futas["lepesek"]["hatarozatok"] = {"hiba": str(e)}
        try:
            futas["lepesek"]["tervezetek"] = tervezetek.run()
        except Exception as e:  # noqa: BLE001
            log.error("Tervezetek: %s", e)
            futas["lepesek"]["tervezetek"] = {"hiba": str(e)}
        try:
            futas["lepesek"]["hatalyos"] = hatalyos.run()
        except Exception as e:  # noqa: BLE001
            log.error("Hatályos rendeletek: %s", e)
            futas["lepesek"]["hatalyos"] = {"hiba": str(e)}
        try:  # a városi cégek közzétett dokumentumai; egy cég honlapjának hibája ne állítsa meg a futást
            futas["lepesek"]["cegdokumentumok"] = cegdokumentumok.run()
        except Exception as e:  # noqa: BLE001
            log.error("Cégdokumentumok: %s", e)
            futas["lepesek"]["cegdokumentumok"] = {"hiba": str(e)}
        futas["lepesek"]["szovegek"] = szovegek.run()
        try:  # a testületi és bizottsági ülések anyagai az archívumba (futásonként néhány GB, lemezvédelemmel)
            futas["lepesek"]["ulesanyagok"] = ulesanyagok.run()
        except Exception as e:  # noqa: BLE001
            log.error("Ülésanyagok: %s", e)
            futas["lepesek"]["ulesanyagok"] = {"hiba": str(e)}
        try:  # ... és a szövegük (ZIP-kibontás, szövegkinyerés, OCR korlátozott oldalszámmal)
            futas["lepesek"]["ulesdokumentumok"] = ulesdokumentumok.run()
        except Exception as e:  # noqa: BLE001
            log.error("Ülésdokumentumok: %s", e)
            futas["lepesek"]["ulesdokumentumok"] = {"hiba": str(e)}
        try:  # automatikus karantén: a gyanús ülésanyagok (érzékeny épület tervei, fotói) döntésig nem nyilvánosak
            from . import karanten
            futas["lepesek"]["karanten"] = karanten.run()
        except Exception as e:  # noqa: BLE001
            log.error("Karantén: %s", e)
            futas["lepesek"]["karanten"] = {"hiba": str(e)}
        try:  # tervrajz- és térképfájlok (DWG, DXF, shapefile …) leltára, külön archiválva; a feldolgozás erre épül
            from . import tervrajzok
            futas["lepesek"]["tervrajzok"] = tervrajzok.run()
        except Exception as e:  # noqa: BLE001
            log.error("Tervrajzok: %s", e)
            futas["lepesek"]["tervrajzok"] = {"hiba": str(e)}
        try:  # megvannak-e még a forrásnál az archivált városi fájlok (kímélve: kevés, lassú fejléc-kérés)
            from . import elerhetoseg
            futas["lepesek"]["elerhetoseg"] = elerhetoseg.run()
        except Exception as e:  # noqa: BLE001
            log.error("Elérhetőség: %s", e)
            futas["lepesek"]["elerhetoseg"] = {"hiba": str(e)}
        futas["lepesek"]["epites"] = epites.run()
        try:  # a térképadat hetente frissül; hibája ne állítsa meg a futást
            futas["lepesek"]["kozteruletek"] = kozteruletek.run()
        except Exception as e:  # noqa: BLE001
            log.error("Közterületek: %s", e)
            futas["lepesek"]["kozteruletek"] = {"hiba": str(e)}
        try:  # a térképek alaptérképe (OpenStreetMap), hetente frissül; hibája ne állítsa meg a futást
            from . import terkepalap  # itt töltjük be: ha a shapely még nincs telepítve, csak ez a lépés hibázik
            futas["lepesek"]["terkepalap"] = terkepalap.run()
        except Exception as e:  # noqa: BLE001
            log.error("Alaptérkép: %s", e)
            futas["lepesek"]["terkepalap"] = {"hiba": str(e)}
        try:  # a parkolási zónák térképe (a rendelet melléklete az OSM-utcákon); hibája ne állítsa meg a futást
            from . import parkolasi_zonak
            futas["lepesek"]["parkolasi_zonak"] = parkolasi_zonak.run()
        except Exception as e:  # noqa: BLE001
            log.error("Parkolási zónák: %s", e)
            futas["lepesek"]["parkolasi_zonak"] = {"hiba": str(e)}
        try:  # csak jelez, ha a szolgáltató új hulladéknaptárt tett közzé
            futas["lepesek"]["hulladeknaptar"] = hulladek_figyelo.run()
        except Exception as e:  # noqa: BLE001
            log.error("Hulladéknaptár-figyelő: %s", e)
            futas["lepesek"]["hulladeknaptar"] = {"hiba": str(e)}
        try:  # közterületnevek a városi dokumentumokban (a javaslatok a névfeloldó jelentésébe és a /javitas oldalra)
            from . import nevkereso
            futas["lepesek"]["nevkereso"] = nevkereso.run()["osszesites"]
        except Exception as e:  # noqa: BLE001
            log.error("Névkereső: %s", e)
            futas["lepesek"]["nevkereso"] = {"hiba": str(e)}
        try:  # a hulladéknaptár térképe (a naptár körzetei és utcái az OSM-utcákon); hibája ne állítsa meg a futást
            from . import hulladek_terkep
            futas["lepesek"]["hulladek_terkep"] = hulladek_terkep.run()
        except Exception as e:  # noqa: BLE001
            log.error("Hulladéknaptár-térkép: %s", e)
            futas["lepesek"]["hulladek_terkep"] = {"hiba": str(e)}
        try:  # javítási feladatok kártyánként (a szentendrei API webapp adata): a parkolási tételek és a közterületnevek után
            from . import feladatok
            futas["lepesek"]["feladatok"] = feladatok.run()
        except Exception as e:  # noqa: BLE001
            log.error("Javítási feladatok: %s", e)
            futas["lepesek"]["feladatok"] = {"hiba": str(e)}
        try:  # az Ügyintézés oldal adatai (kormányablak, városháza, szakrendelő, ügyelet, gyógyszertárak) a forrásokból
            from . import ugyintezes
            futas["lepesek"]["ugyintezes"] = ugyintezes.run()
        except Exception as e:  # noqa: BLE001
            log.error("Ügyintézés: %s", e)
            futas["lepesek"]["ugyintezes"] = {"hiba": str(e)}
        try:  # tájékoztató szakaszok a parkolás- és a hulladékoldal alá (a város oldalairól, szó szerint)
            from . import tajekoztatok
            futas["lepesek"]["tajekoztatok"] = tajekoztatok.run()
        except Exception as e:  # noqa: BLE001
            log.error("Tájékoztatók: %s", e)
            futas["lepesek"]["tajekoztatok"] = {"hiba": str(e)}
        try:  # a HÉV-oldal adatai (BKK menetrend, forgalmi hírek, a város HÉV-ről szóló döntései); az adattár után
            from . import kozlekedes
            futas["lepesek"]["hev"] = kozlekedes.run()
        except Exception as e:  # noqa: BLE001
            log.error("HÉV: %s", e)
            futas["lepesek"]["hev"] = {"hiba": str(e)}
        try:  # az időjárás-gyűjtő külön, 15 percenként fut (szentendrei-idojaras.timer); itt csak az állapotát nézzük
            from . import idojaras
            futas["lepesek"]["idojaras"] = idojaras.napi_ellenorzes()
            ellenorzes_rogzit("idojaras", {"gondok": len(futas["lepesek"]["idojaras"]["gondok"])})
        except Exception as e:  # noqa: BLE001
            log.error("Időjárás: %s", e)
            futas["lepesek"]["idojaras"] = {"hiba": str(e)}
        try:  # nyilvános hiánylista: a közzé nem tett határozatok átfésülésének naplója
            from . import hianylista
            futas["lepesek"]["hianylista"] = hianylista.run()
        except Exception as e:  # noqa: BLE001
            log.error("Hiánylista: %s", e)
            futas["lepesek"]["hianylista"] = {"hiba": str(e)}
        try:  # közterületenként egy statikus oldal (a térképek és az adattár után, mert azokból dolgozik)
            from . import kozterulet_oldalak
            futas["lepesek"]["kozterulet_oldalak"] = kozterulet_oldalak.run()
        except Exception as e:  # noqa: BLE001
            log.error("Közterület-oldalak: %s", e)
            futas["lepesek"]["kozterulet_oldalak"] = {"hiba": str(e)}
        futas["siker"] = True
    except Exception as e:  # noqa: BLE001
        log.error("A napi futás megszakadt: %s", e)
        futas["hiba"] = "".join(traceback.format_exception_only(type(e), e)).strip()
    # A Python-folyamat memóriacsúcsa (a systemd által mutatott érték a lemezgyorsítótárat is tartalmazza).
    futas["memoria_csucs_mb"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    lemez = shutil.disk_usage(ADATOK if ADATOK.exists() else ".")  # a lemez telítettsége (archívum, adattár)
    futas["lemez"] = {"szabad_gb": round(lemez.free / 1e9, 1), "foglalt_szazalek": round(100 * lemez.used / lemez.total)}
    if futas["lemez"]["foglalt_szazalek"] >= 80:
        log.warning("A lemez %s%%-ig foglalt (%s GB szabad): ideje bővíteni vagy takarítani.",
                    futas["lemez"]["foglalt_szazalek"], futas["lemez"]["szabad_gb"])
    try:  # forrásfigyelő és riasztás: a futás hibáira is ez jelez, ezért a végén, a hibakezelésen kívül fut
        futas["lepesek"]["forrasfigyelo"] = forrasfigyelo.run(futas)
    except Exception as e:  # noqa: BLE001
        log.error("Forrásfigyelő: %s", e)
        futas["lepesek"]["forrasfigyelo"] = {"hiba": str(e)}
    futas["befejezes"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    write_json(ADATOK / "futasok" / f"{kezdes:%Y-%m-%d}.json", futas)
    return 0 if futas["siker"] else 1


if __name__ == "__main__":
    sys.exit(main())
