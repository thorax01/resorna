"""Frågor om resorna till den lokala språkmodellen.

Två källor används:
- reselistan (data/resor.json): vart, när och hur länge – ges alltid med i sin helhet,
  och resor som passar frågans månad, år eller resmål plockas fram särskilt;
- sökindexet (data/index.npy): de dokumentutdrag som passar frågan bäst.
"""
import datetime
import re
import sys

import numpy as np

import resor

SYSTEM = """Du är en noggrann assistent som håller reda på en familjs resor. Svara på svenska.
Du får:
1. RESELISTAN – alla resor, framtagna ur familjens resmappar (resmål, datum, antal dagar, status).
2. Ibland RESOR SOM PASSAR FRÅGAN – de resor i listan som stämmer med frågans tid eller plats.
3. UTDRAG ur familjens dokument och resemejl (schema, bokningar, dagböcker, anteckningar), numrerade [1], [2] ...

Så här svarar du:
- Frågor om VAR, NÄR och HUR LÄNGE: utgå från reselistan. Skriv av datum, årtal och antal dagar
  exakt som de står i listan (t.ex. "25 november 2017 – 15 december 2017, 21 dagar"). Räkna inte om dagarna själv.
- Passar flera resor frågan, nämn alla. Finns ingen resa som passar, säg det tydligt.
- Saknar en resa exakta datum, säg det och berätta vad som är känt (t.ex. bara året).
  En sådan resa passar en fråga om en viss månad bara på årtalet: säg att den KAN ha varit då,
  inte att den var det.
- Resor med status "idé" har inte blivit av – räkna inte dem som genomförda resor.
  Status "planerad" ligger i framtiden.
- Frågor om detaljer (hotell, platser, vad ni gjorde): använd utdragen och hänvisa med numret, t.ex. [3].
- Hitta aldrig på. Står det inte i underlaget, säg att du inte hittar det.
- Svara kort och direkt, i en ton som passar familjen ("ni" eller "vi" som i frågan)."""

MANADER = ["januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti",
           "september", "oktober", "november", "december"]

STOPPORD = set("""vart vilka vilken vilket var när hur länge åkte reste resa resor resan resorna
under sommaren vintern våren hösten julen påsken gång gången senast första sista många någon något
vara varit oss vårt våra dagar dagen veckor veckan månader året åren gjorde gjort besökte""".split())


def datum(s):
    try:
        return datetime.date.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def svenskt_datum(s):
    """2021-11-12 -> "12 november 2021" (skrivs av säkrare av språkmodellen än siffror)."""
    d = datum(s)
    return f"{d.day} {MANADER[d.month - 1]} {d.year}" if d else s


def rad_for(r):
    """En rad i reselistan som språkmodellen läser."""
    tid = (f"{svenskt_datum(r['start'])} – {svenskt_datum(r['slut'])} ({r['dagar']} dagar, {r['natter']} nätter)"
           if r.get("dagar") else f"exakta datum saknas; {r.get('ungefar') or r.get('ar') or 'okänt år'}")
    platser = ", ".join(r.get("platser") or [])
    land = ", ".join(r.get("land") or [])
    return (f"- {r['resmal']}" + (f" ({land})" if land and land != r["resmal"] else "")
            + f": {tid}. Status: {r['status']}." + (f" Platser: {platser}." if platser else "")
            + f" Mapp: {r['mapp']}." + (" OBS: datumen är osäkra." if r.get("varning") else ""))


class Sok:
    def __init__(self):
        self.cfg = resor.las_config()
        self.delar = resor.las_json(resor.DELAR_JSON)
        self.v = np.load(resor.INDEX_NPY)
        self.texter_lagre = [d["text"].lower() for d in self.delar]
        self.grupper = np.array([d["grupp"] for d in self.delar])
        self.ladda_resor()

    def ladda_resor(self):
        try:
            self.resor = resor.las_json(resor.RESOR_JSON)["resor"]
        except FileNotFoundError:
            self.resor = []

    # ---------- reselistan ----------

    def passande_resor(self, fraga):
        """Resor som stämmer med månad/år/plats i frågan. Ger (beskrivning, resor)."""
        q = fraga.lower()
        ar = [int(a) for a in re.findall(r"\b(19\d\d|20\d\d)\b", q)]
        manader = set()
        for o in re.findall(r"[a-zåäö]+", q):
            if o in ("jul", "julen", "julafton", "nyår", "nyåret", "nyårsafton"):
                manader.add(12)
                continue
            for i, m in enumerate(MANADER):
                if o.startswith(m) or o in (m[:3], m[:4]) and o not in ("mar", "maj") or o == m:
                    manader.add(i + 1)
        manader = sorted(manader)
        intervall = []
        for a in ar:
            if manader:
                for m in manader:
                    slut = datetime.date(a + (m == 12), m % 12 + 1, 1) - datetime.timedelta(days=1)
                    intervall.append((datetime.date(a, m, 1), slut, f"{MANADER[m - 1]} {a}"))
            else:
                intervall.append((datetime.date(a, 1, 1), datetime.date(a, 12, 31), str(a)))

        traffar, beskr = [], []
        for fran, till, namn in intervall:
            beskr.append(namn)
            for r in self.resor:
                s, e = datum(r.get("start")), datum(r.get("slut"))
                if s and e and s <= till and e >= fran:
                    traffar.append(r)
                elif not (s and e) and r.get("ar") == fran.year:
                    traffar.append(r)
        if manader and not ar:
            # "Vart åkte vi i augusti?" – alla år
            beskr.append("/".join(MANADER[m - 1] for m in manader) + " (alla år)")
            for r in self.resor:
                s, e = datum(r.get("start")), datum(r.get("slut"))
                if s and e:
                    dag = s
                    while dag <= e:
                        if dag.month in manader:
                            traffar.append(r)
                            break
                        dag = (dag.replace(day=1) + datetime.timedelta(days=32)).replace(day=1)

        # Plats: frågans ord mot resmål, land, platser och mappnamn ("Vietnams" hittar Vietnam).
        ord_ = [o for o in re.findall(r"[a-zåäöéü]+", q) if len(o) >= 4 and o not in STOPPORD
                and o not in MANADER]
        for r in self.resor:
            namn = [r["resmal"], r["mapp"], *(r.get("land") or []), *(r.get("platser") or [])]
            namn = [n.lower() for n in namn if n]
            for o in ord_:
                if any(n.startswith(o) or (o.startswith(n) and len(n) >= 4) or
                       re.sub(r"\d+|20xx", "", n) == o for n in namn):
                    traffar.append(r)
                    beskr.append(o)
                    break
        unika = []
        for r in traffar:
            if r not in unika:
                unika.append(r)
        return ", ".join(dict.fromkeys(beskr)), unika

    # ---------- dokumentsökning ----------

    def sok(self, fraga, antal=8, grupper=()):
        q = np.array(resor.embed(self.cfg, [fraga])[0], dtype=np.float32)
        q /= np.linalg.norm(q)
        poang = self.v @ q
        ord_ = [o for o in re.findall(r"\w+", fraga.lower()) if len(o) > 3 and o not in STOPPORD]
        if ord_:
            traff = np.array([sum(o in t for o in ord_) / len(ord_) for t in self.texter_lagre])
            poang = poang + 0.06 * traff
        if grupper:
            poang = poang + 0.05 * np.isin(self.grupper, list(grupper))
        basta = np.argsort(-poang)[:antal]
        return [dict(self.delar[i], poang=float(poang[i])) for i in basta]

    def meddelanden(self, fraga, traffar, passande=("", [])):
        idag = datetime.date.today().isoformat()
        lista = "\n".join(rad_for(r) for r in self.resor) or "(reselistan är inte framtagen än)"
        delar = [f"DAGENS DATUM: {idag}", f"RESELISTAN:\n{lista}"]
        beskr, passar = passande
        if beskr:
            if passar:
                delar.append(f"RESOR SOM PASSAR FRÅGAN ({beskr}):\n" + "\n".join(rad_for(r) for r in passar))
            else:
                delar.append(f"RESOR SOM PASSAR FRÅGAN ({beskr}): inga i reselistan.")
        utdrag = "\n\n".join(f"[{n}] ({d.get('titel', d['dok'])})\n{d['text'][:2500]}" for n, d in enumerate(traffar, 1))
        delar.append(f"UTDRAG UR DOKUMENTEN:\n\n{utdrag}")
        return [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": "\n\n".join(delar) + f"\n\nFRÅGA: {fraga}"},
        ]

    def forbered(self, fraga, antal=8):
        passande = self.passande_resor(fraga)
        traffar = self.sok(fraga, antal=antal, grupper={r["mapp"] for r in passande[1]})
        return passande, traffar


def main():
    if len(sys.argv) < 2:
        raise SystemExit('Användning: python sok.py "din fråga"')
    fraga = " ".join(sys.argv[1:])
    s = Sok()
    passande, traffar = s.forbered(fraga)
    if passande[0]:
        print(f"Passar ({passande[0]}):", ", ".join(f"{r['resmal']} {r['start']}" for r in passande[1]) or "inga")
    print("Källor:", ", ".join(f"[{n}] {d['dok']}" for n, d in enumerate(traffar, 1)))
    print()
    for bit in resor.chatt_strom(s.cfg, s.meddelanden(fraga, traffar, passande)):
        print(bit, end="", flush=True)
    print()


if __name__ == "__main__":
    main()
