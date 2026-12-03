"""Pomiar P0 (sesja Rady 2026-10-20): czy model przelewa się z pamięci karty do RAM i ile daje llama.cpp.

To narzędzie pomiarowe, nie test - nie zmienia aplikacji. Uruchamiaj przy zamkniętym CzatAI
(model zajmowałby kartę dwa razy):

    .venv\\Scripts\\python narzedzia\\pomiar.py                      # A: obecny silnik (transformers)
    .venv\\Scripts\\python narzedzia\\pomiar.py --tylko-llama \\
        --llama-server C:\\...\\llama-server.exe --gguf C:\\...\\model.gguf    # B: llama-server

Wynik: tabela na ekranie i plik dane/pomiary/pomiar-<data>.json.
Kryteria decyzji (design.md): Shared > 100 MiB przy kontekście >= 1024 potwierdza przelew;
GGUF domyślny, jeśli tg >= 8 tok/s przy 4096 i spadek 512 -> 4096 < 25%.
"""
import argparse
import csv
import json
import os
import secrets
import socket
import statistics
import subprocess
import sys
import threading
import time
import urllib.request
from collections import deque
from datetime import datetime
from pathlib import Path

KATALOG = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KATALOG))

MIB = 1024**2
TEKST = ("Polska leży w Europie Środkowej, nad Morzem Bałtyckim. Jej stolicą jest Warszawa, a największe "
         "rzeki to Wisła i Odra. Klimat jest umiarkowany, z wyraźnymi porami roku. ") * 400
DLUGOSCI = (256, 1024, 2048, 4096)
NOWE_TOKENY = 128
POWTORZENIA = 3


class LicznikPamieciGPU:
    """Próbkuje liczniki Windows „GPU Process Memory” (Dedicated/Shared) dla jednego procesu.

    torch.cuda nie widzi przelewu do pamięci współdzielonej - robi go sterownik WDDM po cichu.
    Liczniki są per karta (LUID); kartę NVIDIA rozpoznajemy po największym zużyciu Dedicated.
    """

    def __init__(self, pid: int, co_ile_s: int = 1):
        self.pid, self.probki, self._proces = pid, [], None
        self.co_ile_s = co_ile_s

    def start(self):
        if os.name != "nt":
            return self
        liczniki = [r"\GPU Process Memory(*)\Dedicated Usage", r"\GPU Process Memory(*)\Shared Usage"]
        self._proces = subprocess.Popen(["typeperf", *liczniki, "-si", str(self.co_ile_s)], stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace")
        threading.Thread(target=self._czytaj, daemon=True).start()
        return self

    def _czytaj(self):
        naglowek = None
        for wiersz in csv.reader(self._proces.stdout):
            if len(wiersz) < 2:
                continue
            if naglowek is None:
                naglowek = wiersz
                continue
            karty: dict[str, dict] = {}
            for kolumna, wartosc in zip(naglowek[1:], wiersz[1:]):
                if f"(pid_{self.pid}_" not in kolumna:
                    continue
                luid = kolumna.split("_luid_")[1].split("_phys")[0]
                rodzaj = "dedykowana" if kolumna.endswith("Dedicated Usage") else "wspoldzielona"
                try:
                    karty.setdefault(luid, {})[rodzaj] = float(wartosc)
                except ValueError:
                    pass
            if karty:
                nvidia = max(karty.values(), key=lambda k: k.get("dedykowana", 0))
                self.probki.append((time.monotonic(), nvidia.get("dedykowana", 0), nvidia.get("wspoldzielona", 0)))

    def szczyt(self, od: float, do: float) -> dict:
        w = [p for p in self.probki if od - self.co_ile_s <= p[0] <= do + self.co_ile_s]
        if not w:
            return {"dedykowana_mib": None, "wspoldzielona_mib": None}
        return {"dedykowana_mib": round(max(p[1] for p in w) / MIB), "wspoldzielona_mib": round(max(p[2] for p in w) / MIB)}

    def stop(self):
        if self._proces:
            self._proces.kill()


def mediana(wyniki: list[dict], klucz: str):
    wartosci = [w[klucz] for w in wyniki if w.get(klucz) is not None]
    return round(statistics.median(wartosci), 2) if wartosci else None


# --- A: obecny silnik (transformers) ---

def pomiar_transformers(model_id: str | None, kwantyzacja: str) -> dict:
    import torch
    from transformers import StoppingCriteria

    import modele
    from silnik import Silnik

    folder_modeli = KATALOG / "modele"
    lokalne = modele.lista_lokalnych(folder_modeli)
    if not lokalne:
        raise SystemExit("Brak zainstalowanych modeli w folderze modele/.")
    model_id = model_id or lokalne[0]["id"]
    silnik = Silnik()
    print(f"A: ładowanie {model_id} ({kwantyzacja})...", flush=True)
    silnik.zaladuj_w_tle(model_id, modele.znajdz(folder_modeli, model_id), kwantyzacja)
    while silnik.stan == "laduje":
        time.sleep(0.5)
    if silnik.stan != "gotowy":
        raise SystemExit(f"Nie udało się załadować: {silnik.blad}")
    print(f"   kwantyzacja: {silnik.kwantyzacja}, część w RAM: {silnik.offload:.0%}, "
          f"kontekst aplikacji: {silnik.kontekst}", flush=True)

    class Czasy(StoppingCriteria):
        def __init__(self):
            self.chwile = []

        def __call__(self, input_ids, scores, **kwargs):
            self.chwile.append(time.perf_counter())
            return False

    ids_tekstu = silnik._tok(TEKST, add_special_tokens=False)["input_ids"]
    licznik = LicznikPamieciGPU(os.getpid()).start()
    time.sleep(2)
    wiersze = []
    for dlugosc in DLUGOSCI:
        wejscie = torch.tensor([ids_tekstu[:dlugosc]], device=silnik._model.device)
        proby = []
        for _ in range(POWTORZENIA):
            torch.cuda.reset_peak_memory_stats() if silnik.cuda else None
            czasy = Czasy()
            od = time.monotonic()
            t0 = time.perf_counter()
            try:
                with torch.inference_mode():
                    silnik._model.generate(input_ids=wejscie, attention_mask=torch.ones_like(wejscie),
                                           max_new_tokens=NOWE_TOKENY, min_new_tokens=NOWE_TOKENY, do_sample=False,
                                           stopping_criteria=[czasy],
                                           pad_token_id=silnik._tok.pad_token_id or silnik._tok.eos_token_id)
            except torch.cuda.OutOfMemoryError:
                proby.append({"blad": "brak pamięci GPU"})
                break
            ch = czasy.chwile
            proby.append({
                "ttft_s": ch[0] - t0,
                "tg_tok_s": (len(ch) - 1) / (ch[-1] - ch[0]) if len(ch) > 1 else None,
                "torch_szczyt_mib": round(torch.cuda.max_memory_allocated() / MIB) if silnik.cuda else None,
                **licznik.szczyt(od, time.monotonic()),
            })
        wiersz = {"kontekst": dlugosc, "proby": proby}
        for klucz in ("ttft_s", "tg_tok_s", "torch_szczyt_mib", "dedykowana_mib", "wspoldzielona_mib"):
            wiersz[klucz] = mediana(proby, klucz)
        wiersz["blad"] = next((p["blad"] for p in proby if "blad" in p), None)
        wiersze.append(wiersz)
        print(f"   {dlugosc:>5} tok: TTFT {wiersz['ttft_s']} s, {wiersz['tg_tok_s']} tok/s, "
              f"karta {wiersz['dedykowana_mib']} MiB, współdzielona {wiersz['wspoldzielona_mib']} MiB"
              + (f"  ({wiersz['blad']})" if wiersz["blad"] else ""), flush=True)
    licznik.stop()
    przelew = any((w["wspoldzielona_mib"] or 0) > 100 for w in wiersze if w["kontekst"] >= 1024)
    return {"model": model_id, "kwantyzacja": silnik.kwantyzacja, "offload": silnik.offload,
            "kontekst_aplikacji": silnik.kontekst, "wiersze": wiersze, "przelew_potwierdzony": przelew}


# --- B: llama-server ---

def wolny_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def zapytanie(url: str, klucz: str, dane: dict | None = None, limit_s: float = 600):
    zadanie = urllib.request.Request(url, data=json.dumps(dane).encode() if dane is not None else None,
                                     headers={"Authorization": f"Bearer {klucz}", "Content-Type": "application/json"})
    with urllib.request.urlopen(zadanie, timeout=limit_s) as odp:
        return json.loads(odp.read())


def pomiar_llama(exe: Path, gguf: Path, dodatkowe: list[str], nazwa: str) -> dict:
    port, klucz = wolny_port(), secrets.token_urlsafe(32)
    exe, gguf = exe.resolve(), gguf.resolve()  # serwer startuje z katalogiem binarki jako bieżącym
    polecenie = [str(exe), "-m", str(gguf), "--host", "127.0.0.1", "--port", str(port), "--no-webui",
                 "-c", str(max(DLUGOSCI) + NOWE_TOKENY + 64), "-np", "1", *dodatkowe]
    print(f"B[{nazwa}]: {' '.join(polecenie[1:])}", flush=True)
    start = time.monotonic()
    serwer = subprocess.Popen(polecenie, cwd=exe.parent, env={**os.environ, "LLAMA_API_KEY": klucz},
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace",
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    ogon = deque(maxlen=20)  # stderr czytany od razu - zapchany bufor zatrzymałby serwer w trakcie ładowania
    threading.Thread(target=lambda: ogon.extend(serwer.stderr), daemon=True).start()
    baza = f"http://127.0.0.1:{port}"
    try:
        while True:
            if serwer.poll() is not None:
                time.sleep(0.5)
                raise SystemExit(f"llama-server zakończył się z kodem {serwer.returncode}:\n{''.join(ogon)}")
            try:
                if zapytanie(f"{baza}/health", klucz, limit_s=2).get("status") == "ok":
                    break
            except OSError:
                pass
            time.sleep(0.5)
        czas_startu = time.monotonic() - start
        licznik = LicznikPamieciGPU(serwer.pid).start()
        ids = zapytanie(f"{baza}/tokenize", klucz, {"content": TEKST})["tokens"]
        wiersze = []
        for dlugosc in (512, *DLUGOSCI[1:]):
            proby = []
            for _ in range(POWTORZENIA):
                od = time.monotonic()
                w = zapytanie(f"{baza}/completion", klucz, {"prompt": ids[:dlugosc], "n_predict": NOWE_TOKENY,
                                                            "ignore_eos": True, "cache_prompt": False, "temperature": 0})
                t = w["timings"]
                proby.append({"ttft_s": t["prompt_ms"] / 1000, "pp_tok_s": t["prompt_per_second"],
                              "tg_tok_s": t["predicted_per_second"], **licznik.szczyt(od, time.monotonic())})
            wiersz = {"kontekst": dlugosc, "proby": proby}
            for klucz_m in ("ttft_s", "pp_tok_s", "tg_tok_s", "dedykowana_mib", "wspoldzielona_mib"):
                wiersz[klucz_m] = mediana(proby, klucz_m)
            wiersze.append(wiersz)
            print(f"   {dlugosc:>5} tok: TTFT {wiersz['ttft_s']} s, pp {wiersz['pp_tok_s']} tok/s, "
                  f"tg {wiersz['tg_tok_s']} tok/s, karta {wiersz['dedykowana_mib']} MiB, "
                  f"współdzielona {wiersz['wspoldzielona_mib']} MiB", flush=True)
        licznik.stop()
    finally:
        serwer.kill()
        serwer.wait()
    tg = {w["kontekst"]: w["tg_tok_s"] for w in wiersze}
    spadek = 1 - tg[4096] / tg[512] if tg.get(512) and tg.get(4096) else None
    return {"nazwa": nazwa, "flagi": dodatkowe, "czas_startu_s": round(czas_startu, 1), "wiersze": wiersze,
            "spadek_512_4096": round(spadek, 3) if spadek is not None else None,
            "spelnia_kryteria": bool(tg.get(4096) and tg[4096] >= 8 and spadek is not None and spadek < 0.25)}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", help="model do części A (domyślnie pierwszy zainstalowany)")
    p.add_argument("--kwantyzacja", default="auto", choices=("auto", "4bit", "8bit", "brak"))
    p.add_argument("--tylko-llama", action="store_true", help="pomiń część A")
    p.add_argument("--llama-server", type=Path, help="ścieżka do llama-server(.exe) - część B")
    p.add_argument("--gguf", type=Path, help="plik modelu GGUF - część B")
    p.add_argument("--konfiguracje", default="fit,kv-f16,bez-fa",
                   help="warianty B oddzielone przecinkami: fit (domyślne flagi Rady), kv-f16, bez-fa, ngl99, cpu")
    a = p.parse_args()

    wynik = {"data": datetime.now().isoformat(timespec="seconds")}
    if not a.tylko_llama:
        wynik["transformers"] = pomiar_transformers(a.model, a.kwantyzacja)
    if a.llama_server and a.gguf:
        import sprzet
        watki = ["-t", str(sprzet.rdzenie_wydajne()), "-tb", str(os.cpu_count())]
        warianty = {
            "fit": ["--fit", "on", "-ctk", "q8_0", "-ctv", "q8_0", "-fa", "on", *watki],
            "kv-f16": ["--fit", "on", "-fa", "on", *watki],
            "bez-fa": ["--fit", "on", "-fa", "off", *watki],
            "fit384": ["--fit", "on", "-fitt", "384", "-ctk", "q8_0", "-ctv", "q8_0", "-fa", "on", *watki],
            "fit384-bez-fa": ["--fit", "on", "-fitt", "384", "-ctk", "q8_0", "-ctv", "q8_0", "-fa", "off", *watki],
            "ngl99": ["-ngl", "99", "-ctk", "q8_0", "-ctv", "q8_0", "-fa", "on", *watki],
            "cpu": ["-ngl", "0", "-ctk", "q8_0", "-ctv", "q8_0", "-fa", "on", *watki],  # karta zajęta przez głos (M2)
        }
        wynik["llama_server"] = [pomiar_llama(a.llama_server, a.gguf, warianty[n], n)
                                 for n in a.konfiguracje.split(",") if n in warianty]

    folder = KATALOG / "dane" / "pomiary"
    folder.mkdir(parents=True, exist_ok=True)
    plik = folder / f"pomiar-{datetime.now():%Y%m%d-%H%M}.json"
    plik.write_text(json.dumps(wynik, ensure_ascii=False, indent=1), encoding="utf-8")

    print("\n=== Decyzja ===")
    if "transformers" in wynik:
        print("Przelew do pamięci współdzielonej (> 100 MiB przy >= 1024 tok.):",
              "TAK - hipoteza potwierdzona" if wynik["transformers"]["przelew_potwierdzony"] else "nie")
    for w in wynik.get("llama_server", []):
        print(f"llama-server [{w['nazwa']}]: tg@4096 = {w['wiersze'][-1]['tg_tok_s']} tok/s, spadek 512→4096 = "
              f"{w['spadek_512_4096']}, kryteria: {'SPEŁNIONE' if w['spelnia_kryteria'] else 'niespełnione'}")
    print(f"Zapisano: {plik}")


if __name__ == "__main__":
    main()
