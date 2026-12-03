"""Studio (D48, etap M1, D86): serwer grafiki sd-server z modelem w pamięci i galeria wyników.

Serwer działa, dopóki pracujesz w Studio: kolejne obrazy liczą się bez wczytywania modelu (pomiar: SDXL-Turbo
3,8 s zamiast 12 s). Po wyjściu ze Studio albo po 5 min bez generowania serwer kończy pracę, a model czatu
wraca na kartę (D49) - to robi app.py. Wyniki: dane/media/obrazy/<id>.png z opisem <id>.json (powtórzenie wyniku).
"""
import base64
import http.client
import json
import os
import random
import re
import secrets
import subprocess
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import grafika
import llama_serwer
import mowa
import platforma

LIMIT_BEZCZYNNOSCI_S = 300  # decyzja użytkownika: model graficzny zwalnia kartę po 5 min bez generowania
MAKS_BOK = 2048
MAKS_KROKOW = 150
MAKS_OBRAZOW = 4
ID_OBRAZU = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{6}$")
SAMPLERY = ("euler", "euler_a", "heun", "dpm2", "dpm++2s_a", "dpm++2m", "dpm++2mv2", "ipndm", "ipndm_v", "lcm", "ddim_trailing", "tcd")


class SerwerGrafiki:
    def __init__(self, folder_danych: Path, folder_modeli: Path):
        self.folder_danych, self.folder_modeli = Path(folder_danych), Path(folder_modeli)
        self._proces: subprocess.Popen | None = None
        self._port = 0
        self.model: str | None = None  # repo załadowanego modelu; None - serwer tylko do powiększania (D120)
        self.z_powiekszaniem = False  # serwer uruchomiony z --hires-upscalers-dir
        self.powieksza = False
        self._log: deque = deque(maxlen=200)
        self._blokada = threading.Lock()
        self.ostatnia_praca = time.monotonic()
        self.zadanie: dict | None = None  # {"id", "opis", "start"} - jedno naraz (jedna karta)

    @property
    def katalog_lora(self) -> Path:
        """--lora-model-dir: dowiązania do zainstalowanych LoRA (M1b, D89)."""
        return self.folder_danych / llama_serwer.GRAFIKA.katalog / "lora"

    @property
    def dziala(self) -> bool:
        return self._proces is not None and self._proces.poll() is None

    def _zmienne(self, exe: Path) -> dict:
        # czyste środowisko jak dla silnika mowy: bez PATH użytkownika (podmiana bibliotek DLL)
        zmienne = {k: v for k, v in os.environ.items()
                   if k.upper() in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LOCALAPPDATA", "USERPROFILE",
                                    "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE")}
        system32 = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
        return {**zmienne, "PATH": f"{exe.parent}{os.pathsep}{system32}"}

    def katalog_powiekszania(self) -> Path | None:
        """Folder z modelem ESRGAN (D120): snapshot repozytorium z jednym plikiem - sd-server szuka modeli wprost w nim."""
        plik = grafika.sciezka(self.folder_modeli, grafika.POWIEKSZANIE["repo"], grafika.POWIEKSZANIE["plik"])
        return plik.parent if plik else None

    def polecenie(self, exe: Path, opis: dict | None) -> list[str]:
        """Argumenty sd-server dla zainstalowanego modelu (`opis` z grafika.zainstalowane); None - bez modelu,
        tylko do powiększania."""
        argumenty = [str(exe)]
        if opis is not None:
            glowny = grafika.sciezka(self.folder_modeli, opis["repo"], opis["plik"])
            if glowny is None:
                raise grafika.BladGrafiki("Brakuje pliku modelu. Zainstaluj go ponownie.")
            argumenty += [opis["flaga"], str(glowny)]
            for s in opis.get("skladniki", []):
                plik = grafika.sciezka(self.folder_modeli, s["repo"], s["plik"])
                if plik is None:
                    raise grafika.BladGrafiki(f"Brakuje składnika: {s['opis']}. Zainstaluj model ponownie.")
                argumenty += [s["flaga"], str(plik)]
            argumenty += list(opis.get("opcje", []))
        if katalog := self.katalog_powiekszania():
            argumenty += ["--hires-upscalers-dir", str(katalog)]
        return argumenty + ["--lora-model-dir", str(self.katalog_lora),
                            "--listen-ip", "127.0.0.1", "--listen-port", str(self._port)]

    def uruchom(self, opis: dict | None) -> None:
        """Start serwera z modelem `opis` (jeśli działa z innym - najpierw stop); None - tylko powiększanie (D120)."""
        with self._blokada:
            powiekszanie = self.katalog_powiekszania() is not None
            if self.dziala and self.model == (opis or {}).get("repo") and self.z_powiekszaniem == powiekszanie:
                return
            self.zwolnij()
            exe = llama_serwer.sciezka_serwera(self.folder_danych, llama_serwer.GRAFIKA)
            self._port = mowa._wolny_port()
            polecenie = self.polecenie(exe, opis)
            self.katalog_lora.mkdir(parents=True, exist_ok=True)
            self._log.clear()
            self._proces = subprocess.Popen(polecenie, cwd=exe.parent, env=self._zmienne(exe), stdin=subprocess.DEVNULL,
                                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                            encoding="utf-8", errors="replace", creationflags=platforma.BEZ_OKNA)
            platforma.koncz_z_aplikacja(self._proces)  # osierocony serwer trzymałby pamięć karty
            threading.Thread(target=self._czytaj_log, args=(self._proces,), name="grafika-log", daemon=True).start()
            self.model, self.z_powiekszaniem = (opis or {}).get("repo"), powiekszanie
            koniec = time.monotonic() + 120
            while time.monotonic() < koniec:
                if self._proces.poll() is not None:
                    raise grafika.BladGrafiki(self.opis_bledu("Silnik grafiki zakończył pracę przy starcie"))
                try:
                    if self._zapytanie("GET", "/sdcpp/v1/capabilities", limit_s=2)[0] == 200:
                        self.ostatnia_praca = time.monotonic()
                        return
                except (OSError, http.client.HTTPException):
                    pass
                time.sleep(0.3)
            self.zwolnij()
            raise grafika.BladGrafiki("Silnik grafiki nie uruchomił się w ciągu 2 minut.")

    def _czytaj_log(self, proces):
        for linia in proces.stdout:
            self._log.append(linia.rstrip())

    def opis_bledu(self, poczatek: str) -> str:
        log = "\n".join(self._log)
        if re.search(r"out of memory|failed to allocate|cudaMalloc failed|OutOfDeviceMemory", log, re.I):
            return "Za mało pamięci na ten model (karta i RAM). Zamknij inne programy albo wybierz mniejszy model."
        bledy = [l for l in self._log if "[E]" in l or "error" in l.lower()]
        return f"{poczatek}: {(bledy or list(self._log) or ['nieznany błąd'])[-1][-300:]}"

    def _zapytanie(self, metoda: str, sciezka: str, dane: dict | None = None, limit_s: float = 30):
        polaczenie = http.client.HTTPConnection("127.0.0.1", self._port, timeout=limit_s)
        try:
            polaczenie.request(metoda, sciezka, headers={"Content-Type": "application/json"},
                               body=json.dumps(dane).encode("utf-8") if dane is not None else None)
            odp = polaczenie.getresponse()
            return odp.status, odp.read()
        finally:
            polaczenie.close()

    def generuj(self, opis_modelu: dict, parametry: dict) -> dict:
        """Zleca obraz(y); zwraca zadanie {"id", ...}. Parametry już sprawdzone (sprawdz_parametry)."""
        if self.zadanie and self.zadanie.get("status") in ("queued", "generating"):
            raise grafika.BladGrafiki("Trwa generowanie. Poczekaj albo je anuluj.")
        if self.powieksza:
            raise grafika.BladGrafiki("Trwa powiększanie obrazu. Poczekaj, aż się skończy.")
        self.uruchom(opis_modelu)
        dane = {"prompt": parametry["opis"], "negative_prompt": parametry.get("negatyw", ""),
                "width": parametry["szerokosc"], "height": parametry["wysokosc"], "seed": parametry["ziarno"],
                "batch_count": parametry["liczba"], "preview": "proj", "preview_interval": 1, "output_format": "png",
                "sample_params": {"sample_method": parametry["sampler"], "sample_steps": parametry["kroki"],
                                  "guidance": {"txt_cfg": parametry["cfg"]}}}
        if parametry.get("lora"):  # [{"path", "multiplier"}] - pliki w katalogu --lora-model-dir (lora.przygotuj_katalog)
            dane["lora"] = parametry["lora"]
        if parametry.get("wejscie"):  # obraz wejściowy (image-to-image)
            dane["init_image"] = parametry["wejscie"]
            dane["strength"] = parametry.get("sila", 0.6)
        status, tresc = self._zapytanie("POST", "/sdcpp/v1/img_gen", dane)
        if status != 202:
            raise grafika.BladGrafiki(f"Silnik grafiki odrzucił zadanie ({status}): {tresc[:200].decode(errors='replace')}")
        odp = json.loads(tresc)
        self.zadanie = {"id": odp["id"], "status": odp["status"], "parametry": parametry, "model": opis_modelu,
                        "start": time.time()}
        self.ostatnia_praca = time.monotonic()
        return self.zadanie

    def powieksz(self, png: bytes) -> bytes:
        """Obraz PNG powiększony modelem ESRGAN (D120). Działający serwer z modelem Studio zostaje, jeśli zna już
        model powiększania; inaczej startuje sam serwer bez modelu (szybciej niż wczytywanie modelu obrazu)."""
        if self.zadanie and self.zadanie.get("status") in ("queued", "generating"):
            raise grafika.BladGrafiki("Trwa generowanie. Poczekaj albo je anuluj.")
        if self.powieksza:
            raise grafika.BladGrafiki("Trwa już powiększanie innego obrazu.")
        if self.katalog_powiekszania() is None:
            raise grafika.BladGrafiki(f"Brak modelu powiększania ({grafika.POWIEKSZANIE['nazwa']}).")
        self.powieksza = True
        try:
            if not (self.dziala and self.z_powiekszaniem):
                self.uruchom(None)
            status, tresc = self._zapytanie("POST", "/sdcpp/v1/upscale", {
                "image": base64.b64encode(png).decode(), "output_format": "png"}, limit_s=900)
        except (OSError, http.client.HTTPException) as e:
            raise grafika.BladGrafiki(self.opis_bledu("Silnik grafiki przestał działać przy powiększaniu")) from e
        finally:
            self.powieksza = False
            self.ostatnia_praca = time.monotonic()
        if status != 200:
            raise grafika.BladGrafiki(f"Powiększanie nie powiodło się ({status}): {tresc[:200].decode(errors='replace')}")
        return png_z_base64(json.loads(tresc)["images"][0]["b64_json"])

    def postep(self) -> dict | None:
        """Stan bieżącego zadania: status, krok, podgląd; po zakończeniu - obrazy (base64) w „obrazy”."""
        z = self.zadanie
        if z is None or z["status"] in ("completed", "failed", "cancelled", "odebrane"):
            return z and {k: v for k, v in z.items() if k not in ("model",)}
        if not self.dziala:
            z.update(status="failed", blad=self.opis_bledu("Silnik grafiki przestał działać"))
            return z
        try:
            status, tresc = self._zapytanie("GET", f"/sdcpp/v1/jobs/{z['id']}", limit_s=10)
        except (OSError, http.client.HTTPException):
            return z
        if status != 200:
            z.update(status="failed", blad=f"Nie udało się odczytać stanu zadania ({status}).")
            return z
        odp = json.loads(tresc)
        z["status"] = odp["status"]
        if p := odp.get("preview"):
            z.update(krok=p.get("step"), krokow=p.get("total_steps"), przebieg=p.get("pass"), podglad=p.get("b64_json"))
        if odp["status"] == "completed":
            z["obrazy"] = [o["b64_json"] for o in odp["result"]["images"]]
            z["czas_s"] = round((odp["completed"] - odp["started"]) / 1000, 1) if odp.get("started") else None
        elif odp["status"] == "failed":
            z["blad"] = self.opis_bledu((odp.get("error") or {}).get("message") or "Generowanie nie powiodło się")
        self.ostatnia_praca = time.monotonic()
        return z

    def anuluj(self) -> None:
        if self.zadanie and self.zadanie["status"] in ("queued", "generating") and self.dziala:
            try:
                self._zapytanie("POST", f"/sdcpp/v1/jobs/{self.zadanie['id']}/cancel", {})
            except (OSError, http.client.HTTPException):
                pass

    def bezczynny(self) -> bool:
        trwa = self.zadanie and self.zadanie.get("status") in ("queued", "generating")
        return self.dziala and not trwa and time.monotonic() - self.ostatnia_praca > LIMIT_BEZCZYNNOSCI_S

    def zwolnij(self) -> None:
        proces, self._proces = self._proces, None
        self.model = None
        if proces is not None and proces.poll() is None:
            platforma.zakoncz_drzewo(proces.pid)  # pamięć karty i RAM wracają razem z procesem


def sprawdz_parametry(p: dict, ustawienia: dict) -> dict:
    """Parametry z interfejsu w granicach; brakujące - z ustawień rodziny modelu. Ziarno losowe, ale zapisane."""
    bok = lambda v: max(64, min(MAKS_BOK, int(v) // 64 * 64))  # noqa: E731 - wymiary podzielne przez 64
    ziarno = int(p.get("ziarno") if p.get("ziarno") not in (None, "", -1) else random.randrange(2**31))
    sampler = p.get("sampler") or ustawienia.get("sampler", "euler")
    if sampler not in SAMPLERY:
        raise grafika.BladGrafiki(f"Nieznany sampler: {sampler}")
    return {"opis": str(p.get("opis", "")).strip()[:4000], "negatyw": str(p.get("negatyw", "")).strip()[:2000],
            "szerokosc": bok(p.get("szerokosc") or ustawienia["rozmiar"]), "wysokosc": bok(p.get("wysokosc") or ustawienia["rozmiar"]),
            "kroki": max(1, min(MAKS_KROKOW, int(p.get("kroki") or ustawienia["kroki"]))),
            "cfg": max(0.0, min(30.0, float(p.get("cfg") if p.get("cfg") is not None else ustawienia["cfg"]))),
            "sampler": sampler, "ziarno": max(0, min(2**32 - 1, ziarno)),
            "liczba": max(1, min(MAKS_OBRAZOW, int(p.get("liczba") or 1))),
            "wejscie": p.get("wejscie"), "sila": max(0.05, min(1.0, float(p.get("sila") or 0.6)))}


# --- galeria ---

class Galeria:
    """Pliki wyników z opisami JSON: obrazy PNG (M1) albo utwory WAV (M3, rozszerzenie=".wav")."""

    def __init__(self, folder: Path, rozszerzenie: str = ".png"):
        self.folder, self.rozszerzenie = Path(folder), rozszerzenie

    def zapisz(self, dane: bytes, opis: dict) -> str:
        naglowek = b"RIFF" if self.rozszerzenie == ".wav" else b"\x89PNG\r\n\x1a\n"
        if not dane.startswith(naglowek):
            raise grafika.BladGrafiki(f"Silnik zwrócił coś innego niż plik {self.rozszerzenie[1:].upper()}.")
        self.folder.mkdir(parents=True, exist_ok=True)
        id_ = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"
        (self.folder / f"{id_}{self.rozszerzenie}").write_bytes(dane)
        (self.folder / f"{id_}.json").write_text(json.dumps({**opis, "id": id_}, ensure_ascii=False, indent=1), encoding="utf-8")
        return id_

    def lista(self) -> list[dict]:
        wynik = []
        for p in sorted(self.folder.glob("*.json"), reverse=True):
            try:
                wynik.append(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        return wynik

    def plik(self, id_: str) -> Path:
        if not ID_OBRAZU.match(id_) or not (self.folder / f"{id_}{self.rozszerzenie}").is_file():
            raise grafika.BladGrafiki("Nie ma takiego pliku w galerii.")
        return self.folder / f"{id_}{self.rozszerzenie}"

    def usun(self, id_: str) -> None:
        plik = self.plik(id_)
        plik.unlink()
        plik.with_suffix(".json").unlink(missing_ok=True)


def png_z_base64(dane: str) -> bytes:
    return base64.b64decode(dane.split(",", 1)[-1])


def wymiary_png(dane: bytes) -> tuple[int, int]:
    """Szerokość i wysokość z nagłówka IHDR pliku PNG."""
    if not dane.startswith(b"\x89PNG\r\n\x1a\n") or dane[12:16] != b"IHDR":
        raise grafika.BladGrafiki("To nie jest plik PNG.")
    return int.from_bytes(dane[16:20], "big"), int.from_bytes(dane[20:24], "big")
