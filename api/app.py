# SPDX-License-Identifier: EUPL-1.2
"""Az adattár élő végpontjai: keresés és kérdés (chat).

A statikus végpontokat (meta, rendeletek) közvetlenül a Caddy szolgálja ki a site/ mappából.
Adatvédelem: a kérdések szövegét nem naplózzuk és nem tároljuk.
"""
import os
import re
import sqlite3
import time
from collections import defaultdict, deque

import httpx
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from pipeline.common import DB_PATH, VERSION

MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")
API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
LIMIT_PER_PERC = int(os.environ.get("KERDES_LIMIT_PER_PERC", "6"))

app = FastAPI(title="szentendrei.hu API", version=VERSION, docs_url="/api/v1/docs", openapi_url="/api/v1/openapi.json")


def db() -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def fts_kifejezes(q: str) -> str:
    """Szabad szövegből biztonságos FTS5-lekérdezés: minden szó előtag-keresésként, VAGY kapcsolattal."""
    szavak = [s for s in re.findall(r"\w+", q.lower()) if len(s) > 2][:12]
    return " OR ".join(f'"{s[:6]}"*' if len(s) > 6 else f'"{s}"*' for s in szavak)


TIPUSOK = ("rendelet", "hatarozat", "tervezet", "hatalyos")


def keres(q: str, limit: int, tipus: str | None = None) -> list[dict]:
    kif = fts_kifejezes(q)
    if not kif:
        return []
    with db() as con:
        sorok = con.execute(
            """SELECT d.id, d.tipus, d.szam, d.datum, d.cim, d.url, d.mellekletek, d.temak,
                      snippet(kereso, 3, '[', ']', ' … ', 24) AS reszlet,
                      length(d.szoveg) > 0 AS van_szoveg
               FROM kereso JOIN dokumentum d ON d.id = kereso.id
               WHERE kereso MATCH ? AND (? IS NULL OR d.tipus = ?)
               ORDER BY bm25(kereso, 0, 5.0, 3.0, 1.0) LIMIT ?""",
            (kif, tipus, tipus, limit)).fetchall()
    return [dict(r) | {"mellekletek": [m for m in r["mellekletek"].split("\n") if m], "van_szoveg": bool(r["van_szoveg"])}
            for r in sorok]


@app.get("/api/v1/kereses")
def kereses(q: str, limit: int = 20, tipus: str | None = None):
    """Teljes szöveges keresés (ékezet nélkül is). tipus: rendelet, hatarozat, tervezet vagy hatalyos (elhagyva: mind)."""
    if tipus not in TIPUSOK:
        tipus = None
    return {"kerdes": q, "tipus": tipus, "talalatok": keres(q, max(1, min(limit, 50)), tipus)}


# --- kérdés (chat) -----------------------------------------------------------

_hivasok: dict[str, deque] = defaultdict(deque)


def korlat(ip: str) -> None:
    most = time.monotonic()
    q = _hivasok[ip]
    while q and most - q[0] > 60:
        q.popleft()
    if len(q) >= LIMIT_PER_PERC:
        raise HTTPException(429, "Túl sok kérdés egy perc alatt. Várj egy kicsit.")
    q.append(most)


class Kerdes(BaseModel):
    kerdes: str = Field(min_length=2, max_length=1000)
    elozmeny: list[dict] = Field(default_factory=list, max_length=8)  # [{"kerdes":..., "valasz":...}]


UTASITAS = """Te a szentendrei.hu keresője vagy: független, állampolgári kezdeményezés, amely Szentendre város nyilvános adatait teszi kereshetővé. Nem vagy az önkormányzat.
Szabályok:
- Kizárólag a megadott DOKUMENTUMOK alapján válaszolj. Ha a válasz nincs bennük, mondd ki, és írd le, hol lehetne megtalálni.
- Ne találj ki összeget, dátumot, részletet. Hivatkozz a rendelet számára és dátumára.
- Magyarul, tömören, tárgyilagosan válaszolj.
- A válasz legvégén külön sorban: FORRÁSOK: id1, id2 (ha egyiket sem használtad: FORRÁSOK: -)"""


@app.post("/api/v1/kerdes")
async def kerdes(k: Kerdes, request: Request):
    if not API_KEY:
        raise HTTPException(503, "A kérdés-végpont nincs beállítva.")
    korlat(request.headers.get("x-forwarded-for", request.client.host if request.client else "?").split(",")[0])
    talalatok = keres(k.kerdes, 15)
    with db() as con:
        szovegek = {r["id"]: r["szoveg"] for r in con.execute(
            f"SELECT id, szoveg FROM dokumentum WHERE id IN ({','.join('?' * len(talalatok))})",
            [t["id"] for t in talalatok])} if talalatok else {}
    dok = "\n\n".join(
        f"<dokumentum id=\"{t['id']}\" szam=\"{t['szam']}\" datum=\"{t['datum']}\">\n{t['cim']}\n"
        f"{(szovegek.get(t['id']) or '')[:6000]}\n</dokumentum>" for t in talalatok) or "(nincs találat)"
    uzenetek = []
    for e in k.elozmeny[-4:]:
        uzenetek += [{"role": "user", "content": str(e.get("kerdes", ""))[:1000]},
                     {"role": "assistant", "content": str(e.get("valasz", ""))[:4000]}]
    uzenetek.append({"role": "user", "content": f"DOKUMENTUMOK:\n{dok}\n\nKérdés: {k.kerdes}"})
    async with httpx.AsyncClient(timeout=90) as c:
        r = await c.post("https://api.anthropic.com/v1/messages",
                         headers={"x-api-key": API_KEY, "anthropic-version": "2023-06-01"},
                         json={"model": MODEL, "max_tokens": 1500, "system": UTASITAS, "messages": uzenetek})
    if r.status_code != 200:
        raise HTTPException(502, "A válasz most nem készült el. Próbáld újra.")
    szoveg = "".join(b.get("text", "") for b in r.json().get("content", []))
    m = re.search(r"FORRÁSOK:\s*(.*)\s*$", szoveg)
    ids = [x for x in re.split(r"[,\s]+", m.group(1)) if x and x != "-"] if m else []
    valasz = szoveg[: m.start()].strip() if m else szoveg.strip()
    return {"kerdes": k.kerdes, "valasz": valasz, "forrasok": [t for t in talalatok if t["id"] in ids],
            "verzio": VERSION, "modell": MODEL}


# --- szakértői jelentkezés ---------------------------------------------------

class Jelentkezes(BaseModel):
    nev: str = Field(min_length=2, max_length=120)
    szervezet: str = Field(default="", max_length=160)
    email: str = Field(min_length=5, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    terulet: list[str] = Field(default_factory=list, max_length=10)
    bemutatkozas: str = Field(default="", max_length=2000)
    hozzajarulas: bool
    weboldal: str = ""  # csapda a robotoknak: ember nem tölti ki


@app.post("/api/v1/szakerto")
def szakerto(j: Jelentkezes, request: Request):
    """A jelentkezést elmenti; jóváhagyás után kerül a továbbítási listára. Nem nyilvános adat."""
    from pipeline.adatigenyles import tarolo  # helyi import: az API többi része nélküle is fut
    korlat(request.headers.get("x-forwarded-for", request.client.host if request.client else "?").split(",")[0])
    if not j.hozzajarulas:
        raise HTTPException(422, "A jelentkezéshez a hozzájárulás szükséges.")
    if j.weboldal:
        return {"ok": True}
    con = tarolo.kapcsolat()
    con.execute("INSERT INTO szakerto (nev,szervezet,email,terulet,bemutatkozas,letrehozva,hozzajarulas) VALUES (?,?,?,?,?,?,?)",
                (j.nev.strip(), j.szervezet.strip(), j.email.strip().lower(), ",".join(j.terulet)[:300],
                 j.bemutatkozas.strip(), tarolo.most(), tarolo.most()))
    con.commit()
    con.close()
    return {"ok": True, "uzenet": "Köszönjük a jelentkezést! Jóváhagyás után e-mailben jelentkezünk."}
