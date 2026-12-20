"""Instalacja programów z przypiętych wydań: llama-server (silnik GGUF, D39), audiocpp_server (mowa, D55)
i sd-server (grafika, D86).

Pobranie na kliknięcie, weryfikacja, odinstalowanie.

Warunki Rady: tylko przypięte wydanie z manifestu, SHA-256 archiwum i każdego pliku zapisane w kodzie,
bez automatycznych aktualizacji, rozpakowanie wyłącznie plików z listy (nie ma jak „wyjść” z folderu),
pliki sprawdzane ponownie przed każdym uruchomieniem.

Proces (D123): jeden cykl życia tych programów dla wszystkich silników - start w czystym środowisku, log,
gotowość, rozpoznanie braku pamięci, zatrzymanie.
"""
import hashlib
import http.client
import json
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import audio_manifest
import llama_manifest
import platforma
import sdcpp_manifest


class BladLlama(Exception):
    """Błąd z komunikatem dla użytkownika."""


@dataclass(frozen=True)
class Program:
    manifest: object  # moduł z WYDANIE i WARIANTY
    katalog: str      # podfolder w dane/
    exe: str
    nazwa: str        # do komunikatów: „Silnik GGUF”
    projekt: str      # „llama.cpp”
    gdzie: str        # „Ustawieniach → Silnik GGUF”
    wariant_win: str = "win-vulkan-x64"  # Vulkan: pomiar P0 - CUDA tylko +2%, a Vulkan działa też na AMD/Intel


LLAMA = Program(llama_manifest, "llama", "llama-server.exe", "Silnik GGUF", "llama.cpp", "Ustawieniach → Silnik GGUF")
MOWA = Program(audio_manifest, "audiocpp", "audiocpp_server.exe", "Silnik mowy", "audio.cpp", "Ustawieniach → Głos")
# D86: CUDA 12 - na karcie 4 GB z modelem w pamięci 1,2-3x szybciej niż Vulkan; Vulkan dla innych kart w sekcji 6.6
GRAFIKA = Program(sdcpp_manifest, "sdcpp", "sd-server.exe", "Silnik grafiki", "stable-diffusion.cpp",
                  "Studio (instaluje się razem z pierwszym modelem graficznym)", "win-cuda12-x64")


def wariant(program: Program = LLAMA) -> str | None:
    if sys.platform == "win32" and platform.machine().lower() in ("amd64", "x86_64"):
        return program.wariant_win
    return None  # shortcut: macOS (Metal) i Linux - do dopisania w manifeście


def archiwa(dane: dict) -> list[dict]:
    """Wariant z jednym archiwum (url, sha256, pliki) albo z listą „archiwa” (sd.cpp: program + biblioteki CUDA)."""
    return dane.get("archiwa", [dane])


def folder_wersji(folder_danych: Path, program: Program = LLAMA) -> Path:
    return Path(folder_danych) / program.katalog / f"{program.manifest.WYDANIE}-{wariant(program)}"


def _sha(plik: Path) -> str:
    h = hashlib.sha256()
    with open(plik, "rb") as f:
        while blok := f.read(1 << 20):
            h.update(blok)
    return h.hexdigest()


_sprawdzone: dict[Path, tuple] = {}  # folder -> (rozmiar, czas modyfikacji) plików po ostatniej weryfikacji


def sciezka_serwera(folder_danych: Path, program: Program = LLAMA) -> Path:
    """Ścieżka do programu po sprawdzeniu sum SHA-256 wszystkich plików; inaczej BladLlama."""
    nazwa = wariant(program)
    if nazwa is None:
        raise BladLlama(f"{program.nazwa} nie jest jeszcze dostępny na tym systemie.")
    folder = folder_wersji(folder_danych, program)
    pliki = {n: s for a in archiwa(program.manifest.WARIANTY[nazwa]) for n, s in a["pliki"].items()}
    if not (folder / program.exe).is_file():
        raise BladLlama(f"{program.nazwa} ({program.projekt}) nie jest zainstalowany. "
                        f"Zainstaluj go w {program.gdzie}.")
    try:
        odcisk = tuple((n, (folder / n).stat().st_size, (folder / n).stat().st_mtime_ns) for n in sorted(pliki))
    except OSError:
        raise BladLlama(f"Brakuje plików programu {program.projekt}. "
                        f"Zainstaluj go ponownie w {program.gdzie}.") from None
    if _sprawdzone.get(folder) != odcisk:
        for n, oczekiwana in pliki.items():
            if _sha(folder / n) != oczekiwana:
                raise BladLlama(f"Plik {n} programu {program.projekt} został zmieniony (inna suma SHA-256). "
                                f"Zainstaluj go ponownie w {program.gdzie}.")
        _sprawdzone[folder] = odcisk
    return folder / program.exe


class Instalator:
    """Jedna instalacja naraz, w tle; stan do pokazania w Ustawieniach."""

    def __init__(self, folder_danych: Path, program: Program = LLAMA):
        self.folder_danych = Path(folder_danych)
        self.program = program
        self._blokada = threading.Lock()
        self._stan = {"trwa": False, "pobrane": 0, "blad": None}

    def stan(self) -> dict:
        try:
            sciezka_serwera(self.folder_danych, self.program)
            zainstalowany, problem = True, None
        except BladLlama as e:
            zainstalowany, problem = False, str(e)
        nazwa, manifest = wariant(self.program), self.program.manifest
        dane = manifest.WARIANTY[nazwa] if nazwa else {}
        return {**self._stan, "zainstalowany": zainstalowany, "problem": problem, "wydanie": manifest.WYDANIE,
                "wariant": nazwa, "rozmiar": dane.get("rozmiar"), "adres": archiwa(dane)[0].get("url") if dane else None}

    def zainstaluj(self, plik: str | None = None) -> None:
        """`plik`: pełna ścieżka do archiwum pobranego ręcznie (instalacja bez internetu, D7); None = pobranie."""
        if wariant(self.program) is None:
            raise BladLlama(f"{self.program.nazwa} nie jest jeszcze dostępny na tym systemie.")
        if plik is not None and len(archiwa(self.program.manifest.WARIANTY[wariant(self.program)])) > 1:
            raise BladLlama(f"{self.program.nazwa} składa się z kilku archiwów - zainstaluj go przez internet.")
        if plik is not None:
            plik = plik.strip().strip('"')  # „Kopiuj jako ścieżkę” w Eksploratorze dodaje cudzysłowy
            if not Path(plik).is_absolute() or not Path(plik).is_file():
                raise BladLlama(f"Nie znaleziono pliku „{plik}”. Podaj pełną ścieżkę do archiwum zip.")
        with self._blokada:
            if self._stan["trwa"]:
                raise BladLlama("Instalacja silnika już trwa.")
            self._stan = {"trwa": True, "pobrane": 0, "blad": None}
        threading.Thread(target=self._praca, args=(plik,), name=f"instalacja-{self.program.katalog}", daemon=True).start()

    def _praca(self, plik=None):
        try:
            self._instaluj(plik)
            self._stan = {**self._stan, "trwa": False}
        except Exception as e:  # noqa: BLE001 - komunikat trafia do użytkownika
            tekst = str(e) if isinstance(e, BladLlama) else f"Instalacja silnika nie powiodła się: {e}"
            self._stan = {**self._stan, "trwa": False, "blad": tekst}

    def _instaluj(self, plik: str | None = None):
        cel = folder_wersji(self.folder_danych, self.program)
        cel.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cel.parent) as tymczasowy:
            rozpakowane = Path(tymczasowy) / "pliki"
            rozpakowane.mkdir()
            for dane in archiwa(self.program.manifest.WARIANTY[wariant(self.program)]):
                # plik lokalny przechodzi tę samą drogę co pobranie: limit rozmiaru i obie kontrole SHA-256
                zrodlo, opis = (Path(plik).as_uri(), "Wskazany") if plik else (dane["url"], "Pobrany")
                archiwum = Path(tymczasowy) / "program.zip"
                h, pobrane = hashlib.sha256(), 0
                with urllib.request.urlopen(zrodlo, timeout=60) as odp, open(archiwum, "wb") as wyjscie:
                    while blok := odp.read(1 << 20):
                        wyjscie.write(blok)
                        h.update(blok)
                        pobrane += len(blok)
                        self._stan = {**self._stan, "pobrane": self._stan["pobrane"] + len(blok)}
                        if pobrane > 2 * dane["rozmiar"]:
                            raise BladLlama(f"{opis} plik jest większy niż oczekiwany - instalacja przerwana.")
                if h.hexdigest() != dane["sha256"]:
                    raise BladLlama(f"{opis} plik ma inną sumę SHA-256 niż w aplikacji - instalacja przerwana. "
                                    f"Potrzebny jest plik {dane['url'].rsplit('/', 1)[-1]}.")
                with zipfile.ZipFile(archiwum) as z:
                    for nazwa, oczekiwana in dane["pliki"].items():  # tylko pliki z listy (nazwy z kodu) - bez zip-slip
                        zawartosc = z.read(nazwa)
                        if hashlib.sha256(zawartosc).hexdigest() != oczekiwana:
                            raise BladLlama(f"Plik {nazwa} w archiwum ma inną sumę SHA-256 - instalacja przerwana.")
                        (rozpakowane / nazwa).parent.mkdir(parents=True, exist_ok=True)
                        (rozpakowane / nazwa).write_bytes(zawartosc)
                archiwum.unlink()
            if cel.exists():
                shutil.rmtree(cel)
            rozpakowane.rename(cel)
        _sprawdzone.pop(cel, None)

    def odinstaluj(self) -> None:
        if self._stan["trwa"]:
            raise BladLlama("Trwa instalacja silnika.")
        folder = folder_wersji(self.folder_danych, self.program)
        if folder.exists() and folder.resolve().parent == (self.folder_danych / self.program.katalog).resolve():
            shutil.rmtree(folder)
        _sprawdzone.pop(folder, None)


# --- uruchomiony program (D123) ---

WZORZEC_PAMIECI = re.compile(r"out of memory|failed to allocate|cudaMalloc failed|OutOfDeviceMemory|mem_buffer != NULL", re.I)
_KOLORY = re.compile(r"\x1b\[[0-9;]*m")
_ZMIENNE = ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LOCALAPPDATA", "USERPROFILE", "NUMBER_OF_PROCESSORS",
            "PROCESSOR_ARCHITECTURE")  # TEMP: audio.cpp rozpakowuje tam GGUF


def wolny_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def czyste_zmienne(exe: Path, **dodatkowe: str) -> dict:
    """Środowisko z białej listy: bez PATH użytkownika (podmiana bibliotek DLL) i bez tokenów aplikacji."""
    system32 = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
    return {**{k: v for k, v in os.environ.items() if k.upper() in _ZMIENNE},
            "PATH": f"{Path(exe).parent}{os.pathsep}{system32}", **dodatkowe}


def _czas(s: float) -> str:
    minuty = round(s / 60)
    return "minuty" if minuty == 1 else f"{minuty} minut" if minuty else f"{s:g} s"


class Proces:
    """Serwer silnika w procesie potomnym (llama-server, audiocpp_server, sd-server).

    Tylko 127.0.0.1 na losowym porcie; klucz API (llama-server) tylko w zmiennej środowiskowej, nowy przy każdym
    starcie; log czytany do końca (pełny potok zablokowałby serwer); każda porażka startu kończy proces;
    proces ginie razem z aplikacją (platforma.koncz_z_aplikacja).
    """

    def __init__(self, nazwa: str, blad: type[Exception], pamiec: str, komunikaty: dict[str, str] | None = None,
                 przy_linii: Callable[[str], None] | None = None, linii: int = 200):
        self.nazwa, self.blad, self.pamiec = nazwa, blad, pamiec  # „Silnik grafiki”, wyjątek, komunikat braku pamięci
        self.komunikaty = komunikaty or {}  # fragment logu -> komunikat (np. nieznana architektura modelu)
        self.przy_linii = przy_linii
        self.log: deque = deque(maxlen=linii)
        self.port, self.klucz = 0, ""
        self._proces: subprocess.Popen | None = None
        self._blokada = threading.Lock()

    @property
    def dziala(self) -> bool:
        proces = self._proces
        return proces is not None and proces.poll() is None

    @property
    def pid(self) -> int | None:
        proces = self._proces
        return proces and proces.pid

    def uruchom(self, polecenie: Callable[[int], list[str]], exe: Path, gotowy: Callable[[], bool], limit_s: float,
                klucz: bool = False) -> None:
        """Start (polecenie dla wylosowanego portu) i czekanie, aż gotowy() zwróci True."""
        self.zatrzymaj()
        self.port, self.klucz = wolny_port(), secrets.token_urlsafe(32) if klucz else ""
        self.log.clear()
        try:
            proces = subprocess.Popen(polecenie(self.port), cwd=Path(exe).parent, stdin=subprocess.DEVNULL,
                                      env=czyste_zmienne(exe, **({"LLAMA_API_KEY": self.klucz} if klucz else {})),
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                      errors="replace", creationflags=platforma.BEZ_OKNA)
            self._proces = proces
            platforma.koncz_z_aplikacja(proces)  # osierocony serwer trzymałby pamięć karty
            czytnik = threading.Thread(target=self._czytaj, args=(proces,), name=f"log-{Path(exe).stem}", daemon=True)
            czytnik.start()
            koniec = time.monotonic() + limit_s
            while time.monotonic() < koniec:
                if proces.poll() is not None:
                    czytnik.join(1)  # dokończenie odczytu logu przed opisem błędu
                    raise self.blad(self.opis_bledu(f"{self.nazwa} zakończył pracę przy starcie"))
                try:
                    if gotowy():
                        return
                except (OSError, ValueError, KeyError, http.client.HTTPException, self.blad):
                    pass  # jeszcze nie słucha albo odpowiada 503 „Loading model”
                time.sleep(0.3)
            raise self.blad(f"{self.nazwa} nie uruchomił się w ciągu {_czas(limit_s)}.")
        except BaseException:
            self.zatrzymaj()
            raise

    def _czytaj(self, proces: subprocess.Popen) -> None:
        for linia in proces.stdout:
            linia = _KOLORY.sub("", linia.rstrip())
            self.log.append(linia)
            if self.przy_linii:
                self.przy_linii(linia)

    def opis_bledu(self, poczatek: str) -> str:
        log = "\n".join(self.log)
        if WZORZEC_PAMIECI.search(log):
            return self.pamiec
        if komunikat := next((k for fragment, k in self.komunikaty.items() if fragment in log), None):
            return komunikat
        bledy = [l for l in self.log if "[E]" in l or " E " in l or "error" in l.lower()]
        return f"{poczatek}: {(bledy or list(self.log) or ['nieznany błąd'])[-1][-300:]}"

    def zapytanie(self, metoda: str, sciezka: str, dane=None, limit_s: float = 120, tresc: bytes | None = None,
                  typ: str = "application/json") -> tuple[int, bytes]:
        naglowki = {"Content-Type": typ, **({"Authorization": f"Bearer {self.klucz}"} if self.klucz else {})}
        polaczenie = http.client.HTTPConnection("127.0.0.1", self.port, timeout=limit_s)
        try:
            polaczenie.request(metoda, sciezka, headers=naglowki, body=tresc if tresc is not None else
                               json.dumps(dane).encode("utf-8") if dane is not None else None)
            odp = polaczenie.getresponse()
            return odp.status, odp.read()
        finally:
            polaczenie.close()

    def zatrzymaj(self) -> None:
        """Można wołać wielokrotnie i z kilku wątków - proces kończy tylko jeden."""
        with self._blokada:
            proces, self._proces = self._proces, None
        if proces is not None and proces.poll() is None:
            platforma.zakoncz_drzewo(proces.pid)  # pamięć karty i RAM wracają razem z procesem


if __name__ == "__main__":  # instalator CzatAI (6.3.2): silnik GGUF od razu, tą samą drogą co w Ustawieniach
    try:
        if wariant() is None:
            raise BladLlama(f"{LLAMA.nazwa} nie jest jeszcze dostępny na tym systemie.")
        Instalator(Path(__file__).resolve().parent / "dane")._instaluj()
        print(f"{LLAMA.nazwa} ({LLAMA.projekt} {llama_manifest.WYDANIE}) zainstalowany i sprawdzony (SHA-256).")
    except Exception as e:  # noqa: BLE001 - komunikat dla instalatora
        print(f"Nie udało się zainstalować silnika GGUF: {e}")
        sys.exit(1)
