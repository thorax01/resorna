"""Steg 1: går igenom resemappen och sparar texten ur alla dokument i data/dokument.json.

Bara resmapparna läses: lösa filer i resemappens rot och mappar med "xx" i namnet
(t.ex. "Paris20xx") hoppas över.

Läser Word (.docx), PDF, textfiler, Excel (.xlsx) och sparade webbsidor (.htm/.html).
Bilder och filmer hoppas över, men namnen på alla mappar och filer sparas, eftersom
de ofta säger var och när (t.ex. "Barbados2018/20181118").

Resemappen öppnas bara för läsning – ingenting där ändras.
"""
import datetime
import html
import logging
import os
import re
import zipfile

import resor

logging.getLogger("pypdf").setLevel(logging.ERROR)

TEXTFILER = {".docx", ".pdf", ".txt", ".xlsx", ".htm", ".html", ".rtf"}


def las_docx(sokvag):
    """Texten ur Word-filen, inklusive tabeller och textrutor (läser XML direkt)."""
    with zipfile.ZipFile(sokvag) as z:
        delar = [n for n in z.namelist()
                 if re.fullmatch(r"word/(document|header\d*|footer\d*|footnotes)\.xml", n)]
        stycken = []
        for n in sorted(delar, key=lambda n: n != "word/document.xml"):
            xml = z.read(n).decode("utf-8", "replace")
            for p in re.split(r"</w:p>", xml):
                p = re.sub(r"<w:tab/>|<w:br/>", " ", p)
                text = "".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", p))
                text = html.unescape(text).strip()
                if text:
                    stycken.append(text)
    # Textrutor finns ofta två gånger (för nya och gamla Word) – ta bort dubbletter i följd.
    ut = []
    for s in stycken:
        if not ut or ut[-1] != s:
            ut.append(s)
    return ut


def las_pdf(sokvag, max_sidor):
    from pypdf import PdfReader
    lasare = PdfReader(sokvag)
    stycken = []
    for sida in lasare.pages[:max_sidor]:
        try:
            text = sida.extract_text() or ""
        except Exception:
            continue
        stycken.extend(r.strip() for r in re.split(r"\n\s*\n", text) if r.strip())
    return stycken


def las_txt(sokvag):
    with open(sokvag, "rb") as f:
        rad = f.read()
    for kodning in ("utf-8-sig", "cp1252"):
        try:
            text = rad.decode(kodning)
            break
        except UnicodeDecodeError:
            continue
    return [s.strip() for s in re.split(r"\n\s*\n", text.replace("\r", "")) if s.strip()]


def las_xlsx(sokvag):
    import openpyxl
    wb = openpyxl.load_workbook(sokvag, read_only=True, data_only=True)
    stycken = []
    try:
        for ws in wb.worksheets:
            for rad in ws.iter_rows(values_only=True):
                varden = []
                for v in rad:
                    if v is None or str(v).strip() == "":
                        continue
                    if isinstance(v, datetime.datetime):
                        v = v.strftime("%Y-%m-%d") if v.time() == datetime.time() else v.strftime("%Y-%m-%d %H:%M")
                    elif isinstance(v, datetime.date):
                        v = v.isoformat()
                    varden.append(str(v).strip())
                if varden:
                    stycken.append(" | ".join(varden))
    finally:
        wb.close()
    return stycken


def las_htm(sokvag):
    with open(sokvag, "rb") as f:
        rad = f.read()
    text = rad.decode("utf-8", "replace")
    text = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", text)
    text = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h\d)>", "\n", text)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    rader = [re.sub(r"[ \t]+", " ", r).strip() for r in text.split("\n")]
    return [r for r in rader if len(r) > 1]


def las_rtf(sokvag):
    with open(sokvag, "rb") as f:
        text = f.read().decode("cp1252", "replace")
    text = re.sub(r"\\'([0-9a-f]{2})", lambda m: bytes([int(m.group(1), 16)]).decode("cp1252", "replace"), text)
    text = re.sub(r"\\par[d]?", "\n", text)
    text = re.sub(r"\\[a-z]+-?\d* ?|[{}]", "", text)
    return [r.strip() for r in text.split("\n") if r.strip()]


def las_fil(sokvag, cfg):
    andelse = os.path.splitext(sokvag)[1].lower()
    if andelse == ".docx":
        return las_docx(sokvag)
    if andelse == ".pdf":
        return las_pdf(sokvag, cfg.get("max_sidor_pdf", 40))
    if andelse == ".txt":
        return las_txt(sokvag)
    if andelse == ".xlsx":
        return las_xlsx(sokvag)
    if andelse in (".htm", ".html"):
        return las_htm(sokvag)
    if andelse == ".rtf":
        return las_rtf(sokvag)
    return []


def rensa(text):
    """Tar bort tecken som inte går att spara (trasiga PDF-tecken, styrtecken)."""
    text = text.encode("utf-8", "replace").decode("utf-8")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffd]", "", text)
    return text.strip()


def main():
    cfg = resor.las_config()
    rot = cfg["rotmapp"]
    if not os.path.isdir(rot):
        raise SystemExit(f"Hittar inte resemappen {rot}")
    hoppa = [h.lower() for h in cfg.get("hoppa_over_mappar", [])]
    hoppa_resmappar = [h.lower() for h in cfg.get("hoppa_over_resmappar_med", ["xx"])]

    dokument, filnamn, fel = [], [], []
    for mapp, undermappar, filer in os.walk(rot):
        undermappar[:] = sorted(m for m in undermappar if not any(m.lower().endswith(h) for h in hoppa))
        if os.path.samefile(mapp, rot):
            # Bara resmapparna räknas: lösa filer i roten hoppas över, liksom mappar
            # med "xx" i namnet (idéer och planer utan år, t.ex. "Paris20xx").
            undermappar[:] = [m for m in undermappar if not any(h in m.lower() for h in hoppa_resmappar)]
            continue
        for fil in sorted(filer):
            full = os.path.join(mapp, fil)
            rel = os.path.relpath(full, rot).replace("\\", "/")
            filnamn.append(rel)
            if os.path.splitext(fil)[1].lower() not in TEXTFILER or fil.startswith("~$"):
                continue
            try:
                stycken = las_fil(full, cfg)
            except Exception as e:
                fel.append(f"{rel}: {e.__class__.__name__}: {e}")
                continue
            # Stycken som bara är skräp (t.ex. tangentbordsfyllnad i omslag) tas bort.
            stycken = [rensa(s)[:4000] for s in stycken if not re.fullmatch(r"(qwertyuiop\w*)+", s)]
            stycken = [s for s in stycken if s]
            ord_ = sum(len(s.split()) for s in stycken)
            if ord_ == 0:
                continue
            dokument.append({
                "id": rel,
                "grupp": resor.grupp_for(rel),
                "fil": rel,
                "stycken": stycken,
                "ord": ord_,
            })

    grupper = sorted({d["grupp"] for d in dokument} | {resor.grupp_for(f) for f in filnamn})
    print(f"{len(filnamn)} filer i {len(grupper)} resmappar, text ur {len(dokument)} dokument, "
          f"{sum(d['ord'] for d in dokument)} ord")

    # Mejl från Thunderbirds resemapp (om "mejlmapp" finns i config.json).
    import las_mejl
    mejl, mejlmappar = las_mejl.las(cfg, grupper, rensa)
    if mejl:
        dokument += mejl
        for rel, grupp, antal in mejlmappar:
            print(f"  mejl {rel:<34} {antal:>4} st -> {grupp}{' (ny resa)' if grupp not in grupper and grupp != las_mejl.ICKE_RESA else ''}")
        print(f"{len(mejl)} mejl, {sum(d['ord'] for d in mejl)} ord")

    resor.skriv_json(resor.DOKUMENT_JSON, {"rotmapp": rot, "dokument": dokument, "filnamn": filnamn})
    for f in fel:
        print("  ! kunde inte läsa", f)
    print(f"Sparat i {resor.DOKUMENT_JSON}")


if __name__ == "__main__":
    main()
