"""Gemensamt: inställningar, sökvägar och anrop till Ollama (bara standardbiblioteket)."""
import json
import os
import sys
import urllib.request

# Konsolen i Windows klarar inte alla tecken i filnamn – byt hellre ut dem än krascha.
for _strom in (sys.stdout, sys.stderr):
    if _strom is not None and hasattr(_strom, "reconfigure"):
        _strom.reconfigure(encoding="utf-8", errors="replace")

ROT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROT, "data")
DOKUMENT_JSON = os.path.join(DATA, "dokument.json")
DELAR_JSON = os.path.join(DATA, "delar.json")
INDEX_NPY = os.path.join(DATA, "index.npy")
RESOR_JSON = os.path.join(DATA, "resor.json")
RESOR_CACHE = os.path.join(DATA, "resor_cache")


def las_config():
    sokvag = os.path.join(ROT, "config.json")
    if not os.path.exists(sokvag):
        raise SystemExit("Hittar inte config.json – kopiera config.exempel.json och fyll i din resemapp.")
    with open(sokvag, encoding="utf-8") as f:
        return json.load(f)


def las_json(sokvag):
    with open(sokvag, encoding="utf-8") as f:
        return json.load(f)


def skriv_json(sokvag, data):
    # Skriver bara i projektets data-mapp, aldrig i resemappen.
    assert os.path.abspath(sokvag).startswith(DATA), sokvag
    os.makedirs(os.path.dirname(sokvag), exist_ok=True)
    tmp = sokvag + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, sokvag)


def _post(cfg, sokvag, kropp, timeout=600):
    req = urllib.request.Request(
        cfg["ollama"].rstrip("/") + sokvag,
        data=json.dumps(kropp).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    return urllib.request.urlopen(req, timeout=timeout)


def embed(cfg, texter):
    """Returnerar en lista med vektorer, en per text."""
    with _post(cfg, "/api/embed", {"model": cfg["embeddingmodell"], "input": texter}) as svar:
        return json.load(svar)["embeddings"]


def chatt(cfg, meddelanden, schema=None, temperatur=0.1, kontext=16384):
    """Ett helt svar på en gång. Med schema tvingas svaret till JSON och tolkas."""
    kropp = {
        "model": cfg["chattmodell"],
        "messages": meddelanden,
        "stream": False,
        "think": False,
        "options": {"temperature": temperatur, "num_ctx": kontext},
    }
    if schema:
        kropp["format"] = schema
    with _post(cfg, "/api/chat", kropp, timeout=1800) as svar:
        text = json.load(svar)["message"]["content"]
    return json.loads(text) if schema else text


def chatt_strom(cfg, meddelanden, temperatur=0.2, kontext=16384):
    """Ger svaret bit för bit (för webbsidan)."""
    kropp = {
        "model": cfg["chattmodell"],
        "messages": meddelanden,
        "stream": True,
        "think": False,
        "options": {"temperature": temperatur, "num_ctx": kontext},
    }
    with _post(cfg, "/api/chat", kropp, timeout=1800) as svar:
        for rad in svar:
            if not rad.strip():
                continue
            bit = json.loads(rad)
            if "error" in bit:
                raise RuntimeError(bit["error"])
            text = bit.get("message", {}).get("content", "")
            if text:
                yield text
            if bit.get("done"):
                break


def grupp_for(rel):
    """Resan en fil hör till: översta mappen, eller filnamnet för lösa filer i roten.
    Omslag till fotoböcker ("Barbados 2018_header.docx") hör till resans mapp ("Barbados2018");
    finns ingen sådan mapp blir omslaget en egen resa med samma namn."""
    delar = rel.split("/")
    if len(delar) > 1:
        return delar[0]
    stam = os.path.splitext(delar[0])[0]
    if stam.lower().endswith("_header"):
        return stam[:-len("_header")].replace(" ", "")
    return stam
