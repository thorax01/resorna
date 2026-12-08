"""Läser mejlen i Thunderbirds resemapp (t.ex. "Alla_Resor") – bara läsning, ingenting ändras.

Varje undermapp kopplas till en resa: först via "mejl_koppling" i config.json, annars via namnet
("Costa Rica 2023" -> "CostaRica2023"). Undermappar som "Costa Rica 2023.sbd/Utskrivet" hör till
sin överordnade mapp. Mejlmappar utan matchande resmapp blir egna resor med mappens namn.
Mappar kopplade till "" (t.ex. flygbolag) blir sökbar text men ingen resa.

Ur varje mejl tas ämne, avsändare, datum, brödtext och text ur bifogade PDF:er.
Bilder och andra bilagor hoppas över.
"""
import email
import email.policy
import email.utils
import html
import io
import os
import re

ICKE_RESA = "Övriga resemejl"


def normalisera(namn):
    return re.sub(r"[\s_\-]", "", namn).lower()


def mejlmappar(rot):
    """Ger (relativ sökväg, fil) för varje mbox-fil under rot."""
    for mapp, undermappar, filer in os.walk(rot):
        undermappar.sort()
        for fil in sorted(filer):
            if os.path.splitext(fil)[1].lower() in (".msf", ".dat", ".json", ".html", ".sqlite"):
                continue
            full = os.path.join(mapp, fil)
            rel = os.path.relpath(full, rot).replace("\\", "/").replace(".sbd/", "/")
            yield rel, full


def koppla(rel, resmappar, koppling):
    """Vilken resa en mejlmapp hör till. None = ingen resa (bara sökbar text)."""
    topp = rel.split("/")[0]
    if topp in koppling:
        return koppling[topp] or None
    normer = {normalisera(m): m for m in resmappar}
    return normer.get(normalisera(topp), topp)


def dela_mbox(data):
    """Delar en mbox-fil i råa meddelanden (Thunderbird skriver 'From - ...' före varje)."""
    start = [m.start() for m in re.finditer(rb"(?m)^From ", data)]
    for i, s in enumerate(start):
        slut = start[i + 1] if i + 1 < len(start) else len(data)
        rad_slut = data.find(b"\n", s)
        yield data[rad_slut + 1:slut]


def ar_raderat(rad):
    m = re.search(rb"(?m)^X-Mozilla-Status: ([0-9A-Fa-f]{4})", rad[:4000])
    return bool(m and int(m.group(1), 16) & 0x0008)


def html_till_text(text):
    text = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", " ", text)
    text = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h\d|table)>", "\n", text)
    text = re.sub(r"(?i)</td>", " | ", text)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return text


def pdf_text(data, max_sidor=10):
    from pypdf import PdfReader
    try:
        lasare = PdfReader(io.BytesIO(data))
        return "\n".join((s.extract_text() or "") for s in lasare.pages[:max_sidor])
    except Exception:
        return ""


def stycken_ur(text):
    rader = []
    for rad in text.replace("\r", "").split("\n"):
        rad = re.sub(r"[ \t ​‌͏‍﻿]+", " ", rad)
        rad = re.sub(r"(\s*\|\s*)+", " | ", rad).strip(" |")  # tabellrester från HTML
        if rad.startswith(">"):
            continue  # citerade svar
        if rad:
            rader.append(rad)
    # Korta rader i följd (tabellceller) slås ihop till stycken på högst ~60 ord.
    stycken, aktuellt = [], []
    for rad in rader:
        aktuellt.append(rad)
        if sum(len(r.split()) for r in aktuellt) >= 60 or rad.endswith((".", "!", "?", ":")):
            stycken.append("\n".join(aktuellt))
            aktuellt = []
    if aktuellt:
        stycken.append("\n".join(aktuellt))
    return stycken


def las_meddelande(rad):
    msg = email.message_from_bytes(rad, policy=email.policy.default)
    amne = str(msg.get("Subject", "") or "").strip()
    fran = str(msg.get("From", "") or "").strip()
    try:
        datum = email.utils.parsedate_to_datetime(str(msg.get("Date", ""))).date().isoformat()
    except (TypeError, ValueError, IndexError):
        datum = ""
    text, html_text, bilagor = "", "", []
    for del_ in msg.walk():
        if del_.is_multipart():
            continue
        typ = del_.get_content_type()
        namn = del_.get_filename() or ""
        try:
            if typ == "application/pdf" or namn.lower().endswith(".pdf"):
                innehall = del_.get_payload(decode=True) or b""
                t = pdf_text(innehall)
                if t.strip():
                    bilagor.append((namn or "bilaga.pdf", t))
            elif del_.get_content_disposition() == "attachment":
                continue
            elif typ == "text/plain" and not text:
                text = del_.get_content()
            elif typ == "text/html" and not html_text:
                html_text = del_.get_content()
        except Exception:
            continue
    if html_text:
        # Textdelen är ibland bara "visa i webbläsaren" – ta den längre av de två.
        fran_html = html_till_text(html_text)
        if len(fran_html.split()) > 2 * len(text.split()):
            text = fran_html
    return amne, fran, datum, text, bilagor


def las(cfg, resmappar, rensa):
    """Ger en lista med dokument (samma form som las_in) och en lista med mejlmappar."""
    rot = cfg.get("mejlmapp")
    if not rot:
        return [], []
    if not os.path.isdir(rot):
        print(f"  ! hittar inte mejlmappen {rot}")
        return [], []
    koppling = cfg.get("mejl_koppling", {})
    dokument, mappar = [], []
    for rel, full in mejlmappar(rot):
        grupp = koppla(rel, resmappar, koppling)
        with open(full, "rb") as f:  # bara läsning
            data = f.read()
        antal = 0
        for nr, rad in enumerate(dela_mbox(data)):
            if not rad.strip() or ar_raderat(rad):
                continue
            try:
                amne, fran, datum, text, bilagor = las_meddelande(rad)
            except Exception:
                continue
            stycken = [f"Mejl: {amne} | Från: {fran} | Skickat: {datum}"]
            brod = stycken_ur(text)
            if sum(len(s.split()) for s in brod) > 4000:  # nyhetsbrev o.d.
                brod = brod[:60]
            stycken += brod
            for namn, t in bilagor:
                stycken.append(f"Bilaga {namn}:")
                stycken += stycken_ur(t)
            stycken = [rensa(s)[:4000] for s in stycken]
            stycken = [s for s in stycken if s]
            antal += 1
            dokument.append({
                "id": f"mejl:{rel}/{nr}",
                "grupp": grupp or ICKE_RESA,
                "fil": f"Mejl {rel}: {datum} {amne}"[:200],
                "mejl": {"mapp": rel, "amne": amne, "fran": fran, "datum": datum},
                "ingen_resa": grupp is None,
                "stycken": stycken,
                "ord": sum(len(s.split()) for s in stycken),
            })
        mappar.append((rel, grupp or ICKE_RESA, antal))
    return dokument, mappar
