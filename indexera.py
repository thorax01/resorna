"""Steg 2: delar upp dokumenten i bitar på ca 200 ord och räknar fram en vektor (embedding)
per bit med grafikkortet. Resultat: data/delar.json och data/index.npy.

Dokument med exakt samma text (kopior i "Utskrivet"-mappar o.d.) tas bara med en gång.
"""
import hashlib
import time

import numpy as np

import resor

MAL_ORD = 200      # ungefärlig storlek på en bit
OVERLAPP = 1       # så många stycken delas med föregående bit


def dela(dokument):
    delar, sedda = [], set()
    for dok in dokument:
        nyckel = hashlib.sha1("\n".join(dok["stycken"]).encode("utf-8")).hexdigest()
        if nyckel in sedda:
            continue
        sedda.add(nyckel)
        st = dok["stycken"]
        i = 0
        while i < len(st):
            j, ord_ = i, 0
            while j < len(st) and (ord_ < MAL_ORD or j == i):
                ord_ += len(st[j].split())
                j += 1
            delar.append({
                "id": len(delar),
                "dok": dok["id"],
                "titel": dok["fil"],
                "grupp": dok["grupp"],
                "stycke": i,
                "text": "\n".join(st[i:j]),
            })
            if j >= len(st):
                break
            i = max(i + 1, j - OVERLAPP)
    return delar


def main():
    cfg = resor.las_config()
    dokument = resor.las_json(resor.DOKUMENT_JSON)["dokument"]
    delar = dela(dokument)
    print(f"{len(delar)} bitar, räknar vektorer med {cfg['embeddingmodell']} ...")
    start = time.time()
    vektorer = []
    for i in range(0, len(delar), 32):
        grupp = delar[i:i + 32]
        # Resa och filnamn följer med så att sökningen vet var biten hör hemma.
        texter = [f"Resa: {d['grupp']} | {d['titel']}\n{d['text']}"[:6000] for d in grupp]
        vektorer.extend(resor.embed(cfg, texter))
        print(f"\r  {min(i + 32, len(delar))}/{len(delar)}", end="", flush=True)
    v = np.array(vektorer, dtype=np.float32)
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    np.save(resor.INDEX_NPY, v)
    resor.skriv_json(resor.DELAR_JSON, delar)
    print(f"\nKlart på {time.time() - start:.0f} s. Vektorer: {v.shape}")


if __name__ == "__main__":
    main()
