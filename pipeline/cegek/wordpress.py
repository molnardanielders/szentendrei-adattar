# SPDX-License-Identifier: EUPL-1.2
"""Általános, kímélő gyűjtő WordPress-honlapokhoz (a városi cégek oldalai mind WordPress-alapúak).

A nyilvános REST API-t használja (/wp-json/wp/v2/...), amely bejelentkezés nélkül adja az oldalakat a módosítási
dátummal; így nem kell HTML-oldalakat bejárni, és naponta néhány kérés elég. Saját User-Agent, szünet a kérések
között (a common.http_get ezt intézi, itt még egy kis plusz szünet).
"""
import html
import re
import time
from urllib.parse import unquote, urljoin, urlparse

from ..common import http_get, log

SZUNET = 1.0  # mp, a common.http_get saját 1 mp-es szünetén felül
OLDALANKENT = 100  # a WordPress API felső határa
_LINK = re.compile(r'<a\s[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.I | re.S)
_CIMKE = re.compile(r"<[^>]+>")
FAJL_KITERJESZTES = (".pdf", ".jpg", ".jpeg", ".png", ".doc", ".docx", ".xls", ".xlsx", ".odt", ".ods", ".zip")


def oldalak(honlap: str, mezok: str = "id,parent,link,title,modified,content") -> list[dict]:
    """A honlap összes oldala (lapozva), a megadott mezőkkel."""
    eredmeny, lap = [], 1
    while True:
        r = http_get(f"{honlap.rstrip('/')}/wp-json/wp/v2/pages?per_page={OLDALANKENT}&page={lap}&_fields={mezok}")
        adag = r.json()
        eredmeny.extend(adag)
        osszes_lap = int(r.headers.get("X-WP-TotalPages", "1") or 1)
        if lap >= osszes_lap or not adag:
            break
        lap += 1
        time.sleep(SZUNET)
    log.info("WordPress %s: %s oldal", honlap, len(eredmeny))
    return eredmeny


def szoveg(htm: str) -> str:
    """HTML-részlet → sima szöveg (link- és címszövegekhez)."""
    return " ".join(html.unescape(_CIMKE.sub(" ", htm or "")).split())


def fajl_linkek(tartalom: str, honlap: str) -> list[tuple[str, str]]:
    """Egy oldal tartalmában a feltöltött fájlokra mutató linkek: [(abszolút URL, linkszöveg)], ismétlés nélkül.

    Csak a honlap saját feltöltéseit (wp-content/uploads) és ismert fájlkiterjesztésű linkjeit veszi."""
    gazda = urlparse(honlap).netloc.removeprefix("www.")
    latott, ki = set(), []
    for href, belso in _LINK.findall(tartalom or ""):
        url = urljoin(honlap + "/", html.unescape(href.strip()))
        if url.startswith("http://"):
            url = "https://" + url[len("http://"):]
        p = urlparse(url)
        if p.netloc.removeprefix("www.") != gazda:
            continue
        ut = unquote(p.path).lower()
        if "/wp-content/uploads/" not in ut and not ut.endswith(FAJL_KITERJESZTES):
            continue
        # A www-s és www nélküli alak ugyanaz a fájl: egységesen a honlap alakjára hozzuk.
        url = url.replace(f"//{p.netloc}/", f"//{urlparse(honlap).netloc}/", 1)
        if url in latott:
            continue
        latott.add(url)
        ki.append((url, szoveg(belso)))
    return ki
