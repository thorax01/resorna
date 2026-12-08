"""Steg 4: webbsidan. Startar en server som bara går att nå från den egna datorn:
http://localhost:8766
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import resor
from sok import Sok

PORT = 8766
WEB = os.path.join(resor.ROT, "web")
sok = None
dokument = {}
las = threading.Lock()


class Hanterare(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def skicka(self, kod, data, typ="application/json; charset=utf-8"):
        if isinstance(data, (dict, list)):
            data = json.dumps(data, ensure_ascii=False)
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlparse(self.path)
        fraga = parse_qs(url.query)
        if url.path == "/":
            with open(os.path.join(WEB, "index.html"), encoding="utf-8") as f:
                return self.skicka(200, f.read(), "text/html; charset=utf-8")
        if url.path == "/ikon.png":
            with open(os.path.join(resor.ROT, "ikon.png"), "rb") as f:
                return self.skicka(200, f.read(), "image/png")
        if url.path == "/api/info":
            return self.skicka(200, {
                "modell": sok.cfg["chattmodell"],
                "bitar": len(sok.delar),
                "dokument": len(dokument),
                "rotmapp": sok.cfg["rotmapp"],
            })
        if url.path == "/api/resor":
            sok.ladda_resor()  # läs om, ifall reselista.py har körts medan servern går
            filer = {}
            for d in dokument.values():
                filer.setdefault(d["grupp"], []).append({"id": d["id"], "fil": d["fil"], "ord": d["ord"],
                                                         "mejl": bool(d.get("mejl"))})
            return self.skicka(200, {"resor": sok.resor, "filer": filer})
        if url.path == "/api/dokument":
            d = dokument.get((fraga.get("id") or [""])[0])
            if not d:
                return self.skicka(404, {"fel": "okänt dokument"})
            return self.skicka(200, d)
        self.skicka(404, {"fel": "finns inte"})

    def do_POST(self):
        langd = int(self.headers.get("Content-Length", 0))
        indata = json.loads(self.rfile.read(langd) or b"{}")
        if self.path == "/api/avsluta":
            self.skicka(200, {"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        if self.path == "/api/visa-i-mappen":
            # Öppnar Utforskaren med filen markerad. Filen själv öppnas eller ändras inte.
            d = dokument.get(indata.get("id", ""))
            if d and not d.get("mejl"):
                full = os.path.normpath(os.path.join(sok.cfg["rotmapp"], d["fil"]))
                subprocess.Popen(["explorer", "/select,", full])
            return self.skicka(200, {"ok": bool(d)})
        if self.path != "/api/fraga":
            return self.skicka(404, {"fel": "finns inte"})
        fraga = (indata.get("fraga") or "").strip()
        if not fraga:
            return self.skicka(400, {"fel": "tom fråga"})
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

        def rad(obj):
            self.wfile.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
            self.wfile.flush()

        try:
            with las:  # en fråga i taget till grafikkortet
                sok.ladda_resor()
                passande, traffar = sok.forbered(fraga)
                rad({
                    "kallor": [{k: d[k] for k in ("id", "dok", "titel", "grupp", "stycke", "text", "poang")} for d in traffar],
                    "resor": [r["id"] for r in passande[1]],
                })
                for bit in resor.chatt_strom(sok.cfg, sok.meddelanden(fraga, traffar, passande)):
                    rad({"text": bit})
            rad({"klar": True})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            rad({"fel": str(e)})


def redan_igang():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def se_till_att_ollama_kor(cfg):
    """Startar Ollama i bakgrunden om det inte redan körs."""
    def svarar():
        try:
            urllib.request.urlopen(cfg["ollama"].rstrip("/") + "/api/version", timeout=2).close()
            return True
        except OSError:
            return False
    if svarar():
        return
    exe = shutil.which("ollama") or os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe")
    if not os.path.exists(exe):
        print("Hittar inte Ollama – starta det själv.")
        return
    subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for _ in range(30):
        if svarar():
            return
        time.sleep(0.5)


def main():
    global sok, dokument
    # Startad utan fönster (pythonw, t.ex. från skrivbordsikonen): skriv utskrifter till en loggfil.
    if sys.stdout is None:
        os.makedirs(resor.DATA, exist_ok=True)
        sys.stdout = sys.stderr = open(os.path.join(resor.DATA, "server.log"), "w", encoding="utf-8", buffering=1)
    url = f"http://localhost:{PORT}"
    if redan_igang():
        webbrowser.open(url)
        return
    if not os.path.exists(resor.INDEX_NPY):
        raise SystemExit("Indexet saknas – kör först python las_in.py och python indexera.py")
    sok = Sok()
    dokument = {d["id"]: d for d in resor.las_json(resor.DOKUMENT_JSON)["dokument"]}
    se_till_att_ollama_kor(sok.cfg)
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Hanterare)
    print(f"Resorna körs på {url}  (Ctrl+C eller knappen Avsluta på sidan stänger)")
    if "--ingen-webblasare" not in sys.argv:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
