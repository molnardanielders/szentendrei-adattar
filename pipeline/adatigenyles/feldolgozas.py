# SPDX-License-Identifier: EUPL-1.2
"""A folyamat: tervezés, jóváhagyás, küldés, beolvasás, határidő-figyelés, követés, eszkaláció."""
import datetime
import hashlib
import json
import pathlib

from . import elemzo, hataridok, jelzesek, levelek, metaadat, minoseg, posta, tarolo

ITT = pathlib.Path(__file__).parent
KONFIG = json.loads((ITT / "konfig.json").read_text(encoding="utf-8"))
KATALOGUS = {t["id"]: t for t in json.loads((ITT / "katalogus.json").read_text(encoding="utf-8"))["tetelek"]}


def _ma() -> datetime.date:
    return datetime.date.today()


def _cimzett(tetel: dict) -> dict:
    return KONFIG["adatkezelok"][tetel["adatkezelo"]]


# --- 1. tervezés ---------------------------------------------------------------

def tervez(con, tetel_id: str, idoszak: str | None = None, kenyszer: bool = False) -> str:
    tetel = KATALOGUS[tetel_id]
    if tetel.get("tervezett") and _ma().isoformat() < tetel["tervezett"] and not kenyszer:
        raise RuntimeError(f"Ez a tétel tervezett funkció, {tetel['tervezett']}-tól kérhető (az útvonal szerint).")
    kezelo = _cimzett(tetel)
    if not kezelo.get("email"):
        raise RuntimeError(f"{tetel['adatkezelo']}: nincs ellenőrzött e-mail cím a konfig.json-ban.")
    egy_eve = (_ma() - datetime.timedelta(days=365)).isoformat()
    if con.execute("SELECT 1 FROM igenyles WHERE tetel=? AND COALESCE(elkuldve, letrehozva)>=?",
                   (tetel_id, egy_eve)).fetchone() and not kenyszer:
        raise RuntimeError("Ezt a tételt egy éven belül már kértük (Infotv. 29. § (1a)). Más időszakra --kenyszer kapcsolóval.")
    het = (_ma() - datetime.timedelta(days=7)).isoformat()
    friss = con.execute("SELECT COUNT(*) FROM igenyles WHERE letrehozva>=?", (het,)).fetchone()[0]
    if friss >= KONFIG["korlat"]["uj_igenyles_hetente"] and not kenyszer:
        raise RuntimeError(f"Heti korlát: {friss} új igénylés készült az elmúlt 7 napban. "
                           "A hivatal terhelése miatt várjunk, vagy --kenyszer.")
    azon = tarolo.uj_azonosito(con, _ma().year)
    idoszak = idoszak or KONFIG["alap_idoszak"]
    targy, szoveg = levelek.uj_igenyles(azon, tetel, KONFIG["igenylo"], kezelo["megszolitas"], idoszak)
    con.execute("INSERT INTO igenyles (id,tetel,cimzett,targy,szoveg,allapot,letrehozva) VALUES (?,?,?,?,?,?,?)",
                (azon, tetel_id, kezelo["email"], targy, szoveg, "jovahagyasra_var", tarolo.most()))
    _sorba(con, azon, "uj", kezelo["email"], targy, szoveg)
    tarolo.esemeny(con, azon, "tervezve", tetel=tetel_id, idoszak=idoszak)
    con.commit()
    return azon


def _sorba(con, igenyles: str, fajta: str, cimzett: str, targy: str, szoveg: str) -> None:
    con.execute("INSERT INTO kimeno (igenyles,fajta,cimzett,targy,szoveg,letrehozva) VALUES (?,?,?,?,?,?)",
                (igenyles, fajta, cimzett, targy, szoveg, tarolo.most()))


def _volt_mar(con, igenyles: str, fajta: str) -> bool:
    return bool(con.execute("SELECT 1 FROM kimeno WHERE igenyles=? AND fajta=?", (igenyles, fajta)).fetchone())


# --- 2. jóváhagyás és küldés ---------------------------------------------------------

def jovahagy(con, kimeno_id: int) -> str:
    k = con.execute("SELECT * FROM kimeno WHERE id=?", (kimeno_id,)).fetchone()
    if not k or k["allapot"] != "jovahagyasra_var":
        raise RuntimeError("Nincs ilyen jóváhagyásra váró levél.")
    ig = con.execute("SELECT * FROM igenyles WHERE id=?", (k["igenyles"],)).fetchone()
    msgid = posta.kuld(k["cimzett"], k["targy"], k["szoveg"], KONFIG["igenylo"]["nev"],
                       valasz_erre=ig["message_id"] if k["fajta"] != "uj" else None)
    most = tarolo.most()
    con.execute("UPDATE kimeno SET allapot='elkuldve', elkuldve=? WHERE id=?", (most, kimeno_id))
    if k["fajta"] == "uj":
        hat = hataridok.hatarido(_ma()).isoformat()
        con.execute("UPDATE igenyles SET allapot='elkuldve', elkuldve=?, hatarido=?, message_id=? WHERE id=?",
                    (most, hat, msgid, ig["id"]))
    con.execute("INSERT INTO level VALUES (?,?,?,?,?,?,1)",
                (ig["id"], "ki", most, KONFIG["igenylo"]["nev"], k["targy"], k["szoveg"]))
    tarolo.esemeny(con, ig["id"], f"kuldve:{k['fajta']}", message_id=msgid)
    con.commit()
    return msgid


def elvet(con, kimeno_id: int) -> None:
    con.execute("UPDATE kimeno SET allapot='elvetve' WHERE id=?", (kimeno_id,))
    con.commit()


# --- 3. beolvasás és elemzés ---------------------------------------------------------

def _igenyles_levelhez(con, lev: dict):
    m = posta.AZONOSITO_RE.search(lev["subject"])
    if m:
        return con.execute("SELECT * FROM igenyles WHERE id=?", (m.group(1),)).fetchone()
    for mid in filter(None, [lev.get("in_reply_to"), *lev.get("references", "").split()]):
        r = con.execute("SELECT * FROM igenyles WHERE message_id=?", (mid.strip(),)).fetchone()
        if r:
            return r
    return None


def feldolgoz_level(con, lev: dict) -> str | None:
    ig = _igenyles_levelhez(con, lev)
    if ig is None:
        return None  # nem a mi igénylésünkhöz tartozik; ember nézi meg a postafiókban
    azon, most = ig["id"], tarolo.most()
    tetel = KATALOGUS.get(ig["tetel"], {})
    con.execute("INSERT INTO level VALUES (?,?,?,?,?,?,0)",
                (azon, "be", most, lev.get("from"), lev.get("subject"), lev.get("szoveg")))
    mappa = posta.FAJLOK / azon
    mappa.mkdir(parents=True, exist_ok=True)

    # mellékletek: mentés és minőségvizsgálat
    rossz, vizsgalt = [], []
    for nev, adat in lev["mellekletek"]:
        h = hashlib.sha256(adat).hexdigest()
        (mappa / f"{h[:12]}-{nev}").write_bytes(adat)
        mv = minoseg.vizsgal(nev, adat, tablazatot_kertunk=bool(tetel.get("tablazat")))
        con.execute("INSERT INTO dokumentum VALUES (?,?,?,?)", (azon, nev, h, json.dumps(mv, ensure_ascii=False)))
        vizsgalt.append((nev, mv))
        for j in mv["jelzesek"]:
            jelzesek.rogzit(con, azon, f"atadas:{j['kod']}", j["pont"], f"{nev}: {j['ok']}", most)
            if j["pont"] >= 3:
                con.execute("UPDATE igenyles SET fontos=1 WHERE id=?", (azon,))
            rossz.append((nev, j["ok"]))

    # metaadat-megfigyelések: tények, értékelés és pontozás nélkül
    for nev, mv in vizsgalt:
        for m in metaadat.megfigyelesek(mv.get("metaadat") or {}, nev, ig["hatarido"], _ma()):
            tarolo.esemeny(con, azon, "megfigyeles", osszegzes=m)

    # a levél besorolása
    el = elemzo.besorol(ig["szoveg"], lev["szoveg"])
    tarolo.esemeny(con, azon, f"valasz:{el['fajta']}", osszegzes=el.get("osszegzes", ""), elemzes=el)
    if el.get("iktatoszam") and not ig["iktatoszam"]:
        con.execute("UPDATE igenyles SET iktatoszam=? WHERE id=?", (el["iktatoszam"], azon))
    korabbi = con.execute("SELECT COUNT(*) FROM esemeny WHERE igenyles=? AND tipus='valasz:pontositas_kerese'",
                          (azon,)).fetchone()[0] - (1 if el["fajta"] == "pontositas_kerese" else 0)
    for fajta, pont, ok in jelzesek.besorolasbol(el, korabbi, dontes_megszuletett=True):
        jelzesek.rogzit(con, azon, fajta, pont, ok, most)

    # állapot
    uj = {"hosszabbitas": "hosszabbitva", "teljesites": "teljesitve", "reszleges": "reszben",
          "elutasitas": "elutasitva"}.get(el["fajta"])
    if el["fajta"] == "hosszabbitas" and not ig["hosszabbitva"]:
        alap = datetime.date.fromisoformat(ig["hatarido"]) if ig["hatarido"] else _ma()
        uj_hat = el.get("vallalt_datum") or hataridok.hatarido(alap).isoformat()  # a szerv saját vállalása az irányadó
        con.execute("UPDATE igenyles SET hosszabbitva=1, hatarido=? WHERE id=?", (uj_hat, azon))
        tarolo.esemeny(con, azon, "vallalas", ertesites=_ma().isoformat(), vallalt_datum=uj_hat)
    if uj:
        con.execute("UPDATE igenyles SET allapot=? WHERE id=?", (uj, azon))

    # követőlevelek tervezete (mindegyik fajtából legfeljebb egy)
    ig = con.execute("SELECT * FROM igenyles WHERE id=?", (azon,)).fetchone()
    kezelo = _cimzett(tetel) if tetel else {"megszolitas": "Tisztelt Hivatal!"}
    def kovet(fajta, **adat):
        if not _volt_mar(con, azon, fajta):
            t, s = levelek.kovetes(fajta, azon, dict(ig), KONFIG["igenylo"], kezelo["megszolitas"], **adat)
            _sorba(con, azon, fajta, ig["cimzett"], t, s)
    if rossz:
        kovet("formatum", fajlok=", ".join(sorted({n for n, _ in rossz})), okok="; ".join(sorted({o.rstrip(".") for _, o in rossz})))
    if el["fajta"] in ("elutasitas", "reszleges") and not el.get("jogalap_megjelolve"):
        kovet("indokolas", pontok=", ".join(map(str, el.get("elutasitott_pontok") or [])) or "az elutasított pontok")
    if el.get("hianyzo_pontok"):
        kovet("hianyzo", pontok=", ".join(map(str, el["hianyzo_pontok"])))
    if el["fajta"] == "nem_kezeli" and el.get("kezelot_megnevezi") is False:
        kovet("kezelo")
    if el.get("honlapra_utal") and not el.get("pontos_link"):
        kovet("honlap")
    con.commit()
    return azon


def beolvas(con) -> list[str]:
    return [a for a in (feldolgoz_level(con, lev) for lev in posta.beolvas()) if a]


# --- 4. határidők és eszkaláció ---------------------------------------------------------

def ellenoriz(con) -> list[str]:
    """Lejárt határidők: jelzés, emlékeztető tervezete; ha az is eredménytelen, NAIH-tervezet emberi döntésre."""
    teendok, ma = [], _ma()
    for ig in con.execute("SELECT * FROM igenyles WHERE allapot IN ('elkuldve','hosszabbitva','reszben','lejart')"):
        if not ig["hatarido"] or ma <= datetime.date.fromisoformat(ig["hatarido"]):
            continue
        azon, most = ig["id"], tarolo.most()
        kezelo = _cimzett(KATALOGUS[ig["tetel"]])
        if ig["allapot"] != "lejart":
            con.execute("UPDATE igenyles SET allapot='lejart' WHERE id=?", (azon,))
            jelzesek.rogzit(con, azon, "hatarido_tullepes", *jelzesek.VISSZATARTAS["hatarido_tullepes"], most)
            tarolo.esemeny(con, azon, "hatarido_lejart", hatarido=ig["hatarido"],
                           per_hatarido=hataridok.per_hatarido(datetime.date.fromisoformat(ig["hatarido"])).isoformat())
        if not _volt_mar(con, azon, "emlekezteto"):
            vall = [e for e in tarolo.esemenyek(con, azon) if e["tipus"] == "vallalas"]
            t, s = levelek.kovetes("emlekezteto", azon, dict(ig), KONFIG["igenylo"], kezelo["megszolitas"],
                                   hatarido=ig["hatarido"], vallalt_ertesites=vall[-1]["adat"]["ertesites"] if vall else None)
            _sorba(con, azon, "emlekezteto", ig["cimzett"], t, s)
            teendok.append(f"{azon}: emlékeztető jóváhagyásra vár")
        elif ma > hataridok.hatarido(datetime.date.fromisoformat(ig["hatarido"]), 8) and ig["allapot"] != "eszkalalva":
            mappa = posta.FAJLOK / azon
            mappa.mkdir(parents=True, exist_ok=True)
            (mappa / "NAIH-bejelentes-TERVEZET.txt").write_text(
                levelek.naih_bejelentes_tervezet(azon, dict(ig), tarolo.esemenyek(con, azon), KONFIG["igenylo"]), encoding="utf-8")
            con.execute("UPDATE igenyles SET allapot='eszkalalva', fontos=1 WHERE id=?", (azon,))
            tarolo.esemeny(con, azon, "eszkalalva", osszegzes="NAIH-bejelentés tervezete elkészült, emberi döntésre vár.")
            teendok.append(f"{azon}: NAIH-bejelentés tervezete elkészült – a bírósági út határideje: "
                           f"{hataridok.per_hatarido(datetime.date.fromisoformat(ig['hatarido']))}")
    con.commit()
    return teendok
