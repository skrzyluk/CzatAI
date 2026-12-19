"""Fałszywy serwer silnika do testów klasy Proces (D123): udaje llama-server, audiocpp_server i sd-server bez modeli.

Użycie: python falszywy_serwer.py <tryb> [argumenty silnika...]. Tryby: ok, oom (brak pamięci przy starcie),
cisza (nie odpowiada). Port z --port, --listen-port albo z pliku --config (JSON z polem "port").
Na początek logu wypisuje PATH, argumenty i obecność zmiennych środowiska - testy sprawdzają nimi czyste środowisko.
"""
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

WAV = b"RIFF\x04\x00\x00\x00WAVE"


def port(argumenty: list[str]) -> int:
    for flaga in ("--port", "--listen-port"):
        if flaga in argumenty:
            return int(argumenty[argumenty.index(flaga) + 1])
    with open(argumenty[argumenty.index("--config") + 1], encoding="utf-8") as f:
        return json.load(f)["port"]


class Obsluga(BaseHTTPRequestHandler):
    def _wyslij(self, dane: dict, status: int = 200):
        if os.environ.get("LLAMA_API_KEY") and self.headers.get("Authorization") != f"Bearer {os.environ['LLAMA_API_KEY']}":
            dane, status = {"error": "bez klucza"}, 401
        tresc = json.dumps(dane).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(tresc)))
        self.end_headers()
        self.wfile.write(tresc)

    def do_GET(self):  # noqa: N802
        self._wyslij({"/health": {"status": "ok"}, "/v1/models": {"data": [{"loaded": True}]}}.get(self.path, {}))

    def do_POST(self):  # noqa: N802
        dane = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if self.path == "/v1/embeddings":
            self._wyslij({"data": [{"index": i, "embedding": [1.0, float(i)]} for i in range(len(dane["input"]))]})
        elif self.path == "/tokenize":
            self._wyslij({"tokens": [1, 2, 3]})
        elif self.path == "/v1/audio/speech":  # audio.cpp: WAV wprost
            self.send_response(200)
            self.send_header("Content-Length", str(len(WAV)))
            self.end_headers()
            self.wfile.write(WAV)
        else:
            self._wyslij({})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    tryb, argumenty = sys.argv[1], sys.argv[2:]
    print(f"PATH={os.environ.get('PATH', '')}", flush=True)
    print(f"ARGUMENTY={' '.join(argumenty)}", flush=True)
    print(f"HF_TOKEN={'tak' if 'HF_TOKEN' in os.environ else 'nie'}", flush=True)
    if tryb == "oom":
        print("ggml_vulkan: Device memory allocation of size 1073741824 failed: ErrorOutOfDeviceMemory", flush=True)
        sys.exit(1)
    if tryb == "cisza":
        time.sleep(120)
        sys.exit(0)
    ThreadingHTTPServer(("127.0.0.1", port(argumenty)), Obsluga).serve_forever()
