"""Steg 3: tar fram en reselista – vart, när och hur länge – med den lokala språkmodellen.

För varje resmapp (och varje lös fil i roten) samlas belägg ihop: schemafiler (Excel) i sin
helhet, omslag till fotoböcker, mappens och filernas namn och alla rader i dokumenten som
innehåller datum. Språkmodellen gör en lista av det. Datum som inte står någonstans i
underlaget stryks, och antalet dagar räknas sedan fram exakt ur datumen.

Resultat: data/resor.json. Det som redan är gjort sparas i data/resor_cache, så en ny körning
tar bara om de resor vars filer har ändrats.

Fel i listan rättas i config.json under "rattelser", t.ex.
  "rattelser": {"Vietnam2017": {"start": "2017-11-24", "slut": "2017-12-15"}}
"""
import datetime
import hashlib
import os
import re
import sys
import time
from collections import defaultdict

import resor

VERSION = 8  # ändra för att tvinga fram en ny genomgång av alla resor
MAX_TECKEN = 30000

MANADER = ("januari februari mars april maj juni juli augusti september oktober november december "
           "jan feb mar apr jun jul aug sep sept okt oct nov dec january february march may june july "
           "october december").split()
DATUM_RE = re.compile(
    r"\b(19|20)\d\d[-./](0?[1-9]|1[0-2])[-./](0?[1-9]|[12]\d|3[01])\b"          # 2018-11-16
    r"|\b(0?[1-9]|[12]\d|3[01])[-./](0?[1-9]|1[0-2])[-./]((19|20)?\d\d)\b"       # 16/11/2018
    r"|\b(0?[1-9]|[12]\d|3[01])(:e|st|nd|rd|th)?\s+(" + "|".join(MANADER) + r")\b"  # 16 nov
    r"|\b(" + "|".join(MANADER) + r")\s+(0?[1-9]|[12]\d|3[01])\b"                 # Nov 16
    r"|\b(19|20)\d\d(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\b",                     # 20181116
    re.IGNORECASE)
NYCKELORD_RE = re.compile(
    r"check.?in|check.?out|incheckning|utcheckning|avresa|hemresa|hemfärd|ankomst|ankommer|"
    r"landar|avgång|departure|arrival|flight|flyg|nätter|nights|natt|vecka|veckor|dagar|days|"
    r"bokning|booking|reservation|confirmation|bekräftelse", re.IGNORECASE)
GENERISKA_BILDNAMN = re.compile(r"^(dsc|img|csc|gopr|gp|dji|vid|mov|p)[_-]?\d+", re.IGNORECASE)
BILDER = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".mp4", ".mov", ".avi", ".heic"}

SYSTEM = """Du hjälper en familj att hålla ordning på sina resor. Du får underlag från en mapp
på datorn som hör till en resa (eller en resplan, en idé eller bara allmänna reseanteckningar).
Underlaget består av mappens namn, schemafiler, namnen på filer och undermappar, och utdrag ur dokumenten.

Ta fram de resor som underlaget beskriver. Oftast är det EN resa, men en mapp kan innehålla
flera (t.ex. en mapp per år), och en lös fil kan handla om flera resmål eller om ingen resa alls.

Regler:
- Hitta inte på. Ange bara datum som står i underlaget. Osäkert -> lämna start/slut tomma
  och beskriv i "ungefar" vad som går att säga (t.ex. "november 2018" eller "2015").
- "start" är första resdagen (avresa hemifrån) och "slut" sista (hemkomst), format ÅÅÅÅ-MM-DD.
  Ange dem bara om underlaget visar både avresa och hemkomst (schema, flyg tur och retur, hela
  hotellvistelsen). En enstaka utflykt, ett kvitto eller en bokning mitt i resan räcker inte –
  skriv då i "ungefar" vad som är känt, t.ex. "april 2025 (var i Edinburgh 22 april)".
- SCHEMAFILER (kalkylark med en rad per dag) är det säkraste belägget och går före allt annat:
  första raden är avresan och sista raden hemkomsten. Därefter kommer bokningar (in- och
  utcheckning, flyg, biljetter) och resedagböcker. Filnamn kan vara felskrivna.
- Datum i mappnamn som "20181118" brukar vara dagar då bilder togs under resan.
- Ett årtal i mappens namn (t.ex. "Barbados2018") anger oftast året för resan. "20xx" betyder
  att året är okänt – ofta en resa som bara planerats eller en idé.
- Ett OMSLAG TILL FOTOBOK betyder att det finns en fotobok från resan, alltså att resan blev av
  det året. Det säger inget om datum.
- Guider, tips och länkar säger inget om när resan gjordes – använd dem inte för datum.
  Datum då något köptes, skrevs eller sparades (kvitton, mejl, kommentarer) är inte resans start
  eller slut, men ett kvitto från resmålet visar att man var där den dagen.
- MEJL: datumet då ett mejl skickades är INTE ett resdatum (bokningar görs ofta månader innan).
  Resdatumen står i själva bokningsbekräftelsen: flygets avgång och hemresa ("Ticket for your trip
  on ...", "Stockholm - Cancun on ..."), hotellens "Checka in"/"Checka ut", färjor och tåg.
  Avresan är oftast första utresan och hemkomsten sista hemresan. Flera hotell i följd visar hela
  vistelsen. Bokningar som avbokats eller ändrats räknas inte.
- Packlistor och liknande kan säga hur lång resan var (t.ex. "tre veckor"); skriv det i "ungefar".
- "status": "genomförd" om resan har ägt rum (före dagens datum), "planerad" om den ligger i
  framtiden, "idé" om det bara är tips/planer utan tecken på att resan blev av,
  "ingen resa" om underlaget inte handlar om en resa (t.ex. medlemskort, allmänna tips).
- "resmal" är ett kort namn på svenska, t.ex. "Vietnam" eller "Berlin". "platser" är städer,
  öar eller orter som besöktes, "land" är länderna (på svenska).
- "sammanfattning": en eller två meningar på svenska om resan (hotell, platser, vad man gjorde).
- "belagg": kort, varifrån datumen kommer (filnamn).
Svara med JSON enligt schemat."""

SCHEMA = {
    "type": "object",
    "properties": {
        "resor": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "resmal": {"type": "string"},
                    "land": {"type": "array", "items": {"type": "string"}},
                    "platser": {"type": "array", "items": {"type": "string"}},
                    "start": {"type": "string"},
                    "slut": {"type": "string"},
                    "ungefar": {"type": "string"},
                    "status": {"type": "string", "enum": ["genomförd", "planerad", "idé", "ingen resa"]},
                    "sammanfattning": {"type": "string"},
                    "belagg": {"type": "string"},
                },
                "required": ["resmal", "land", "platser", "start", "slut", "ungefar", "status",
                             "sammanfattning", "belagg"],
            },
        }
    },
    "required": ["resor"],
}


def underlag(grupp, filnamn, dokument):
    """Bygger texten som språkmodellen får för en resmapp. Det viktigaste först,
    eftersom texten kortas av i slutet om den blir för lång."""
    topp = [f"MAPP: {grupp}"]
    mejl = sorted((d for d in dokument if d.get("mejl")), key=lambda d: d["mejl"]["datum"])
    if not filnamn and mejl:
        topp[0] = f"RESA SOM BARA FINNS I MEJL (mejlmappen heter {grupp})"
    elif filnamn and not any("/" in f for f in filnamn) and not any(f.lower().endswith("_header.docx") for f in filnamn):
        topp[0] = (f"LÖS FIL I ROTEN (ingen egen resmapp): {filnamn[0] if filnamn else grupp}\n"
                   "Lösa filer är oftast guider, tips eller anteckningar inför en möjlig resa. Säg att en resa är "
                   "genomförd bara om filen själv tydligt visar det (bokning, dagbok). Utgivningsdatum på en guide "
                   "betyder inte att någon reste.")
    omslag = [f for f in filnamn if f.lower().endswith("_header.docx")]
    for f in omslag:
        topp.append(f"OMSLAG TILL FOTOBOK: {os.path.splitext(f)[0][:-len('_header')]}")
    dokument = [d for d in dokument if d["fil"] not in omslag]

    # Schemafiler och korta kalkylark i sin helhet – schema först.
    ark = [d for d in dokument if d["fil"].lower().endswith(".xlsx") and d["ord"] < 1500]
    ark.sort(key=lambda d: (not re.search(r"schema|datum|hotell", d["fil"], re.I), d["fil"]))
    for dok in ark:
        topp.append(f"KALKYLARK {dok['fil']}:\n" + "\n".join(dok["stycken"])[:4000])

    # Resans mejl: när de skickades, från vem och om vad. Ger en bra överblick över bokningarna.
    def avsandare(fran):
        return re.sub(r"<[^>]*>", "", fran).strip(' "')[:40]
    if mejl:
        topp.append(("MEJL OM RESAN (skickat-datum | avsändare | ämne):\n" + "\n".join(
            f"{d['mejl']['datum']} | {avsandare(d['mejl']['fran'])} | {d['mejl']['amne'][:100]}"
            for d in mejl))[:5000])

    # Mappar och filnamn. Generiska bildnamn (DSC_1234.JPG) räknas bara.
    namn, antal_bilder, bilddatum = [], 0, defaultdict(int)
    for f in filnamn:
        bas = os.path.basename(f)
        stam, andelse = os.path.splitext(bas)
        siffror = len(re.sub(r"\D", "", stam))
        bokstaver = len(re.sub(r"[\d_\-\s()]", "", stam))
        if andelse.lower() in BILDER and (GENERISKA_BILDNAMN.match(bas) or (siffror >= 6 and bokstaver <= 3)):
            antal_bilder += 1
            m = re.search(r"(?<!\d)(20\d\d)(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)", stam)
            if m:
                bilddatum[f"{m.group(1)}-{m.group(2)}-{m.group(3)}"] += 1
            continue
        if f not in omslag:
            namn.append(f)
    if bilddatum:
        dagar = sorted(bilddatum)
        topp.append(f"DATUM I BILDERNAS FILNAMN (dagar då bilder togs): {dagar[0]} till {dagar[-1]}, "
                    f"{len(dagar)} olika dagar: " + ", ".join(dagar[:60]))
    mappar = sorted({os.path.dirname(f) for f in filnamn if "/" in f} - {"", grupp})
    if mappar:
        topp.append(("UNDERMAPPAR:\n" + "\n".join(mappar))[:2500])
    if namn or antal_bilder:
        topp.append(("FILER:\n" + "\n".join(namn))[:6000]
                    + (f"\n(+ {antal_bilder} bilder/filmer)" if antal_bilder else ""))

    # Rader med datum eller nyckelord. Guider (stora PDF:er) sist.
    def prioritet(dok):
        f = dok["fil"].lower()
        if re.search(r"dagbok|reseskildring|schema|bokning|booking|bekr|confirm|itiner|biljett|ticket|receipt|"
                     r"reservation|kvitto|e-ticket|boarding|check-in|incheckning", f):
            return 0
        if dok.get("mejl"):
            return 1
        if f.endswith((".txt", ".docx", ".rtf")) and dok["ord"] < 3000:
            return 1
        if f.endswith((".htm", ".html")):
            return 2
        return 3
    sedda = set()
    def utan_lankar(text):
        # Länkar (t.ex. sökningar på hotels.com med datum i adressen) är inte bokningar.
        return re.sub(r"(https?://|www\.)\S+", "[länk]", text)

    for dok in sorted((d for d in dokument if d not in ark), key=prioritet):
        if re.search(r"calendar|kalender", dok["fil"], re.I):
            continue  # tomma kalendermallar är fulla av datum som inte betyder något
        rader = []
        for st in dok["stycken"]:
            for rad in st.split("\n"):
                rad = utan_lankar(rad).strip()
                if len(rad) < 4 or rad in sedda or re.fullmatch(r"(\[länk\]\s*)+", rad):
                    continue
                if re.fullmatch(r"[A-Za-zåäö]{3,9}\.?\s+\d{1,2}|\d{1,2}\s+[A-Za-zåäö]{3,9}\.?", rad):
                    continue  # bara "Jan 1" – kalenderrutor
                if DATUM_RE.search(rad) or (prioritet(dok) <= 1 and NYCKELORD_RE.search(rad)):
                    sedda.add(rad)
                    rader.append(rad[:300])
        if rader:
            topp.append(f"UR {dok['fil']}:\n" + "\n".join(rader[:60]))
        # Början av resedagböcker och korta anteckningar säger ofta vad resan var.
        elif prioritet(dok) <= 1:
            topp.append(f"BÖRJAN AV {dok['fil']}:\n" + utan_lankar(" ".join(dok["stycken"]))[:400])

    return "\n\n".join(topp)[:MAX_TECKEN]


MANADSNUMMER = {m: i + 1 for i, m in enumerate("jan feb mar apr maj jun jul aug sep okt nov dec".split())}
MANADSNUMMER.update({"may": 5, "oct": 10})


def datum_i_text(text):
    """Alla (månad, dag) som nämns i texten, i de vanligaste skrivsätten."""
    funna = set()
    for m in re.finditer(r"(?<!\d)(?:19|20)\d\d[-./]?(0[1-9]|1[0-2])[-./]?(0[1-9]|[12]\d|3[01])(?!\d)", text):
        funna.add((int(m.group(1)), int(m.group(2))))
    for m in re.finditer(r"(?<!\d)(?:19|20)\d\d[-./]([1-9]|1[0-2])[-./]([1-9]|[12]\d|3[01])(?!\d)", text):
        funna.add((int(m.group(1)), int(m.group(2))))
    for m in re.finditer(r"(?<!\d)(0?[1-9]|[12]\d|3[01])[-./](0?[1-9]|1[0-2])(?:[-./](?:19|20)?\d\d)?(?!\d)", text):
        funna.add((int(m.group(2)), int(m.group(1))))
        funna.add((int(m.group(1)), int(m.group(2))))  # amerikanskt m/d
    for m in re.finditer(r"(?<!\d)(0?[1-9]|[12]\d|3[01])(?::e|st|nd|rd|th)?\.?\s+([a-zåäö]{3})", text, re.I):
        if m.group(2).lower() in MANADSNUMMER:
            funna.add((MANADSNUMMER[m.group(2).lower()], int(m.group(1))))
    for m in re.finditer(r"\b([a-zåäö]{3})[a-zåäö]*\.?\s+(0?[1-9]|[12]\d|3[01])(?!\d)", text, re.I):
        if m.group(1).lower() in MANADSNUMMER:
            funna.add((MANADSNUMMER[m.group(1).lower()], int(m.group(2))))
    return funna


def tolka_datum(s):
    try:
        return datetime.date.fromisoformat((s or "").strip()[:10])
    except ValueError:
        return None


def efterbehandla(resa, grupp, kanda_datum=None):
    start, slut = tolka_datum(resa.get("start")), tolka_datum(resa.get("slut"))
    if kanda_datum is not None:
        # Datum som inte står någonstans i underlaget är påhittade – stryk dem.
        if start and (start.month, start.day) not in kanda_datum:
            start = None
        if slut and (slut.month, slut.day) not in kanda_datum:
            slut = None
    if start and slut and slut < start:
        start, slut = slut, start
    if start and slut and (slut - start).days > 120:
        # Orimligt lång resa – troligen hopblandade datum. Behåll bara som ungefärlig tid.
        resa["ungefar"] = resa.get("ungefar") or f"{start.isoformat()} – {slut.isoformat()}"
        start = slut = None
    if start and slut and start == slut and not resa.get("rattad"):
        # Avresa och hemkomst samma dag är nästan alltid en enstaka händelse (kvitto, utflykt).
        resa["ungefar"] = resa.get("ungefar") or f"var där {start.isoformat()}"
        slut = None
    if bool(start) != bool(slut):
        # Bara ett av datumen håller: spara det som ungefärlig tid i stället.
        ett = start or slut
        resa["ungefar"] = resa.get("ungefar") or f"{'från' if start else 'till'} {ett.isoformat()}"
        start = slut = None
    if "20xx" in grupp.lower() and resa.get("status") == "genomförd" and not resa.get("rattad"):
        # Mappar med "20xx" i namnet är idéer och planer. Där finns ofta kopierade bloggar om
        # andras resor och hotellsökningar som aldrig blev av – lita inte på dem som resor.
        resa["status"] = "idé"
        if start and slut:
            resa["ungefar"] = f"underlaget nämner {start.isoformat()} – {slut.isoformat()}, men det är osäkert om resan blev av"
        start = slut = None
    if start and slut and resa.get("status") in ("genomförd", "planerad"):
        # Status följer datumen, inte språkmodellens gissning.
        resa["status"] = "genomförd" if start <= datetime.date.today() else "planerad"
    resa["start"] = start.isoformat() if start else ""
    resa["slut"] = slut.isoformat() if slut else ""
    resa["dagar"] = (slut - start).days + 1 if start and slut else None
    resa["natter"] = (slut - start).days if start and slut else None
    ar = re.search(r"(19|20)\d\d", grupp)
    if start:
        resa["ar"] = start.year
    elif ar:
        resa["ar"] = int(ar.group(0))
    else:
        m = re.search(r"(19|20)\d\d", resa.get("ungefar", ""))
        resa["ar"] = int(m.group(0)) if m else None
    resa["mapp"] = grupp
    return resa


def main():
    cfg = resor.las_config()
    data = resor.las_json(resor.DOKUMENT_JSON)
    idag = datetime.date.today().isoformat()

    filer_per_grupp = defaultdict(list)
    for f in data["filnamn"]:
        filer_per_grupp[resor.grupp_for(f)].append(f)
    dok_per_grupp = defaultdict(list)
    for d in data["dokument"]:
        if not d.get("ingen_resa"):  # t.ex. mejl från flygbolag utan koppling till en resa
            dok_per_grupp[d["grupp"]].append(d)

    # Lösa filer i roten utan text (bilder, genvägar) blir ingen egen resa.
    # Mejlmappar utan resmapp (t.ex. "Visby2020") blir egna resor.
    grupper = [g for g in sorted(set(filer_per_grupp) | set(dok_per_grupp), key=str.lower)
               if dok_per_grupp[g] or any("/" in f for f in filer_per_grupp[g])]
    if len(sys.argv) > 1:  # python reselista.py Vietnam2017  -> bara de namngivna
        grupper = [g for g in grupper if g in sys.argv[1:]]

    os.makedirs(resor.RESOR_CACHE, exist_ok=True)
    alla, start_tid = [], time.time()
    for i, grupp in enumerate(grupper, 1):
        text = underlag(grupp, filer_per_grupp[grupp], dok_per_grupp[grupp])
        nyckel = hashlib.sha1(f"{VERSION}|{cfg['chattmodell']}|{idag[:7]}|{text}".encode("utf-8")).hexdigest()[:16]
        cache = os.path.join(resor.RESOR_CACHE, f"{nyckel}.json")
        if os.path.exists(cache):
            svar = resor.las_json(cache)
            ny = ""
        else:
            meddelanden = [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"Dagens datum: {idag}\n\n{text}"},
            ]
            try:
                svar = resor.chatt(cfg, meddelanden, schema=SCHEMA, kontext=16384)
            except Exception as e:
                print(f"  ! {grupp}: {e}", flush=True)
                continue
            resor.skriv_json(cache, svar)
            ny = " (ny)"
        kanda = datum_i_text(text)
        nya = [efterbehandla(dict(resa), grupp, kanda) for resa in svar.get("resor", [])]
        alla.extend(nya)
        beskr = "; ".join(f"{r['resmal']} {r['start'] or r['ungefar']}–{r['slut']} [{r['status']}]" for r in nya)
        print(f"[{i}/{len(grupper)}] {grupp}{ny}: {beskr}", flush=True)

    if len(sys.argv) > 1 and os.path.exists(resor.RESOR_JSON):
        # Bara några resor gjordes om: behåll de övriga.
        gamla = [r for r in resor.las_json(resor.RESOR_JSON)["resor"] if r["mapp"] not in grupper]
        alla = gamla + alla

    # En lös fil i roten (t.ex. "Prag_Första Sidan.pdf") som har datum för en resa vars mapp
    # saknar datum: flytta datumen till mappens resa i stället för att visa resan två gånger.
    mappgrupper = {g for g, filer in filer_per_grupp.items() if any("/" in f for f in filer)}
    for los in [r for r in alla if r["mapp"] not in mappgrupper and r["start"]]:
        for r in alla:
            if (r["mapp"] in mappgrupper and not r["start"] and r.get("ar") == los["ar"]
                    and r["resmal"].lower() == los["resmal"].lower()):
                r.update(start=los["start"], slut=los["slut"], dagar=los["dagar"], natter=los["natter"],
                         status=los["status"], ungefar="",
                         belagg=f"{los['belagg']} ({los['mapp']})".strip())
                alla.remove(los)
                break

    # Rättelser från config.json går före det språkmodellen kom fram till.
    for mapp, andring in cfg.get("rattelser", {}).items():
        traff = [r for r in alla if r["mapp"] == mapp]
        if not traff:
            traff = [{"resmal": mapp, "land": [], "platser": [], "start": "", "slut": "", "ungefar": "",
                      "status": "genomförd", "sammanfattning": "", "belagg": "rättelse i config.json"}]
            alla.append(traff[0])
        traff[0].update(andring)
        traff[0]["rattad"] = True
        efterbehandla(traff[0], mapp)

    alla = [r for r in alla if r.get("status") != "ingen resa"
            and not (re.fullmatch(r"(okän[dt].*|)", r["resmal"].strip().lower()) and not r.get("rattad"))]
    alla.sort(key=lambda r: (r["start"] or f"{r['ar'] or 9999}-99", r["resmal"]))
    for nr, r in enumerate(alla):
        r["id"] = nr
        r.pop("varning", None)
    # Två genomförda resor samtidigt: minst en av dem har troligen fel datum.
    daterade = [r for r in alla if r["start"] and r["status"] == "genomförd"]
    for a in daterade:
        for b in daterade:
            if a is not b and a["start"] < b["slut"] and b["start"] < a["slut"]:
                a["varning"] = f"Krockar med {b['resmal']} ({b['start']} – {b['slut']}) – kontrollera datumen."
    resor.skriv_json(resor.RESOR_JSON, {"skapad": idag, "resor": alla})
    print(f"\n{len(alla)} resor på {time.time() - start_tid:.0f} s. Sparat i {resor.RESOR_JSON}")


if __name__ == "__main__":
    main()
