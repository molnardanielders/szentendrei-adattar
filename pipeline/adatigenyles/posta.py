# SPDX-License-Identifier: EUPL-1.2
"""Levelezés: küldés SMTP-n, fogadás IMAP-on. A hozzáférési adatok a szerver titkos env-fájljában vannak.

Biztonsági alapállás: ha AI_KULDES nem 1, semmi nem megy ki, a levél .eml fájlként a kimenő mappába kerül.
"""
import email
import email.policy
import imaplib
import os
import re
import smtplib
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from ..common import DATA

KIMENO = DATA / "adatigenyles" / "kimeno"
FAJLOK = DATA / "adatigenyles" / "fajlok"
AZONOSITO_RE = re.compile(r"\[(SZH-\d{4}-\d{4})\]")


def _env(k: str, alap: str | None = None) -> str:
    v = os.environ.get(k, alap)
    if v is None:
        raise RuntimeError(f"Hiányzó beállítás: {k} (az /etc/szentendrei/env fájlban)")
    return v


def kuld(cimzett: str, targy: str, szoveg: str, felado_nev: str, valasz_erre: str | None = None,
         tovabbi: list[tuple[str, bytes]] | None = None) -> str:
    """Elküldi (vagy éles küldés híján elmenti) a levelet. Visszaadja a Message-ID-t."""
    felado = _env("AI_EMAIL", "adatigenyles@szentendrei.hu")
    m = EmailMessage()
    m["From"] = f"{felado_nev} <{felado}>"
    m["To"] = cimzett
    m["Subject"] = targy
    m["Date"] = formatdate(localtime=True)
    m["Message-ID"] = make_msgid(domain=felado.split("@")[-1])
    if valasz_erre:
        m["In-Reply-To"] = valasz_erre
        m["References"] = valasz_erre
    m.set_content(szoveg)
    for nev, adat in tovabbi or []:
        m.add_attachment(adat, maintype="application", subtype="octet-stream", filename=nev)
    if os.environ.get("AI_KULDES") == "1":
        with smtplib.SMTP_SSL(_env("AI_SMTP_HOST"), int(_env("AI_SMTP_PORT", "465"))) as s:
            s.login(_env("AI_SMTP_USER", felado), _env("AI_SMTP_PASS"))
            s.send_message(m)
    else:
        KIMENO.mkdir(parents=True, exist_ok=True)
        (KIMENO / f"{m['Message-ID'].strip('<>').split('@')[0]}.eml").write_bytes(bytes(m))
    return m["Message-ID"]


def _szoveg(m) -> str:
    resz = m.get_body(preferencelist=("plain", "html"))
    if resz is None:
        return ""
    t = resz.get_content()
    if resz.get_content_type() == "text/html":
        t = re.sub(r"<[^>]+>", " ", t)
    return t


def beolvas() -> list[dict]:
    """Az olvasatlan leveleket letölti, a mellékleteket elmenti, a leveleket olvasottnak jelöli."""
    if not os.environ.get("AI_IMAP_HOST"):
        return []
    eredmeny = []
    with imaplib.IMAP4_SSL(_env("AI_IMAP_HOST")) as im:
        im.login(_env("AI_IMAP_USER", _env("AI_EMAIL", "adatigenyles@szentendrei.hu")), _env("AI_IMAP_PASS"))
        im.select("INBOX")
        _, ids = im.search(None, "UNSEEN")
        for num in ids[0].split():
            _, adat = im.fetch(num, "(RFC822)")
            m = email.message_from_bytes(adat[0][1], policy=email.policy.default)
            mellekletek = []
            for resz in m.iter_attachments():
                nev = resz.get_filename() or "melleklet.bin"
                mellekletek.append((nev, resz.get_payload(decode=True) or b""))
            eredmeny.append({"from": m["From"], "subject": m["Subject"] or "", "message_id": m["Message-ID"],
                             "in_reply_to": m["In-Reply-To"], "references": m["References"] or "",
                             "datum": m["Date"], "szoveg": _szoveg(m), "mellekletek": mellekletek})
            im.store(num, "+FLAGS", "\\Seen")
    return eredmeny
